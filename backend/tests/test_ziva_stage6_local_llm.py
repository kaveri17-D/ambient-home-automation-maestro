"""Stage 6 automated tests for Local Open-Weight AI Brain (Ollama/Qwen3, Hybrid Modes, LangGraph & Tools)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OPENROUTER_ENABLED"] = "false"
os.environ["OLLAMA_ENABLED"] = "false"
os.environ["VOICE_ENABLED"] = "true"
os.environ["VOICE_LLM_PROVIDER"] = "auto"

from app.ai.base import ProviderUnavailableError  # noqa: E402
from app.ai.provider_factory import ProviderManager  # noqa: E402
from app.ai.providers.ollama import OllamaProvider  # noqa: E402
from app.ai.schemas import LLMMessage  # noqa: E402
from app.ai.usage_tracker import usage_tracker  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


class _FakeHttpResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict[str, Any]:
        return self._payload


@pytest.fixture()
def stage6_env(tmp_path: Path) -> Generator[TestClient, None, None]:
    usage_tracker.reset()
    get_settings.cache_clear()
    db_file = tmp_path / "test_ziva_stage6.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestingSession() as session:
        seed_database(session)

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    usage_tracker.reset()
    get_settings.cache_clear()


def _login(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": "maestro@ambient.home", "password": "Maestro123!"})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, post_handler: Any) -> None:
    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str] | None = None, json: dict[str, Any] | None = None):
            return await post_handler(url, json or {})

        async def get(self, url: str, headers: dict[str, str] | None = None):
            return await post_handler(url, {})

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)


def test_ollama_think_stripping_xml_recovery_and_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_ollama(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        assert body["model"] == "qwen3:4b"
        assert body["options"]["num_ctx"] == 8192
        assert body["think"] == "low"
        return _FakeHttpResponse(
            200,
            {
                "message": {
                    "content": (
                        "<think>User wants living room light controlled.</think>\n"
                        '<tool_call>{"name": "set_brightness", "arguments": {"device_id": 1, "brightness": 50}}</tool_call>\n'
                        "Dimmed Living Ambient Light to 50%."
                    ),
                    "tool_calls": [],
                },
                "prompt_eval_count": 110,
                "eval_count": 32,
                "load_duration": 250_000_000,
                "prompt_eval_duration": 180_000_000,
                "eval_duration": 800_000_000,
                "total_duration": 1_230_000_000,
            },
        )

    _patch_httpx(monkeypatch, fake_ollama)
    prov = OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b")
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="Set living room brightness to 50%")],
            tools=[],
            timeout_seconds=60.0,
        )
    )
    assert res.provider == "ollama"
    assert res.used_remote_llm is False
    assert "<think>" not in res.reply_text
    assert "<tool_call>" not in res.reply_text
    assert "Dimmed Living Ambient Light to 50%." in res.reply_text
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "set_brightness"
    assert res.tool_calls[0].arguments == {"device_id": 1, "brightness": 50}
    assert res.raw_metadata["tokens_per_second"] == 40.0
    assert res.raw_metadata["model_load_ms"] == 250.0


def test_ollama_streaming_strips_think_tags(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeStreamResp:
        status_code = 200

        async def __aenter__(self) -> _FakeStreamResp:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def aiter_lines(self):
            lines = [
                '{"message": {"content": "<think>"}}',
                '{"message": {"content": "reasoning silently"}}',
                '{"message": {"content": "</think>Namaste!"}}',
                '{"message": {"content": " Kaise hain?"}}',
            ]
            for line in lines:
                yield line

    class _FakeStreamClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeStreamClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        def stream(self, *args: Any, **kwargs: Any) -> _FakeStreamResp:
            return _FakeStreamResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeStreamClient)
    prov = OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b")

    async def _collect() -> list[str]:
        return [
            chunk
            async for chunk in prov.stream_with_tools(
                messages=[LLMMessage(role="user", content="Hi")],
                tools=[],
                timeout_seconds=10.0,
            )
        ]

    chunks = asyncio.run(_collect())
    assert "".join(chunks) == "Namaste! Kaise hain?"


def test_local_first_privacy_and_hybrid_escalation(
    stage6_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = _login(stage6_env)

    # Local-first with AI_CLOUD_FALLBACK_ENABLED=false MUST NEVER call Gemini even when Gemini key is set
    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b")
    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "ollama")
    monkeypatch.setenv("AI_CLOUD_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    get_settings.cache_clear()

    pm_private = ProviderManager(get_settings())
    assert pm_private.get_ordered_provider_names(operating_mode="hybrid") == ["ollama", "deterministic"]
    assert pm_private.get_ordered_provider_names(operating_mode="local") == ["ollama", "deterministic"]
    assert pm_private.get_ordered_provider_names(operating_mode="cloud") == ["gemini", "openrouter", "deterministic"]

    cloud_called = {"n": 0}

    async def fake_local_down_no_cloud_leak(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        if "generativelanguage.googleapis.com" in url:
            cloud_called["n"] += 1
            return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "Leaked"}]}}]})
        return _FakeHttpResponse(503, {})

    _patch_httpx(monkeypatch, fake_local_down_no_cloud_leak)
    r_priv = stage6_env.post("/api/v1/ai/chat", json={"message": "turn on living room light", "include_tts": False}, headers=headers)
    assert r_priv.status_code == 200
    assert cloud_called["n"] == 0
    assert r_priv.json()["used_remote_llm"] is False

    # Now enable explicit hybrid escalation: Ollama fails -> escalates cleanly to Gemini
    monkeypatch.setenv("AI_CLOUD_FALLBACK_ENABLED", "true")
    get_settings.cache_clear()
    r_hyb = stage6_env.post("/api/v1/ai/chat", json={"message": "Hello Ziva", "include_tts": False}, headers=headers)
    assert r_hyb.status_code == 200
    assert cloud_called["n"] == 1
    assert r_hyb.json()["provider_used"].startswith("gemini:")
    assert r_hyb.json()["used_remote_llm"] is True


def test_local_ollama_tool_calling_langgraph_and_reliability(
    stage6_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = _login(stage6_env)
    devices = stage6_env.get("/api/v1/devices", headers=headers).json()
    living_light = next(d for d in devices if d["name"] == "Living Ambient Light")
    lock_dev = next(d for d in devices if d["device_type"] == "lock")

    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b")
    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "ollama")
    monkeypatch.setenv("AI_CLOUD_FALLBACK_ENABLED", "false")
    get_settings.cache_clear()

    # 1. Multi-round Stage 6 local tool call + sensitive confirmation check + LangGraph /ai/command
    step = {"phase": "chat_brightness"}

    async def fake_ollama_flow(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        if url.endswith("/api/tags"):
            return _FakeHttpResponse(200, {"models": [{"name": "qwen3:4b"}]})
        if step["phase"] == "chat_brightness":
            msgs = body.get("messages", [])
            if any(m.get("role") == "tool" for m in msgs):
                return _FakeHttpResponse(200, {"message": {"content": "Living Ambient Light set to 50% locally."}})
            return _FakeHttpResponse(
                200,
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": "set_brightness", "arguments": {"device_id": living_light["id"], "brightness": 50}}}
                        ],
                    }
                },
            )
        if step["phase"] == "chat_unlock":
            msgs = body.get("messages", [])
            if any(m.get("role") == "tool" for m in msgs):
                return _FakeHttpResponse(200, {"message": {"content": "Unlocking Front Door Lock requires your confirmation ('yes')."}})
            return _FakeHttpResponse(
                200,
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": "control_device", "arguments": {"device_id": lock_dev["id"], "is_on": False}}}
                        ],
                    }
                },
            )
        if step["phase"] == "langgraph":
            return _FakeHttpResponse(
                200,
                {
                    "message": {
                        "content": f'{{"summary": "Turned off Living Ambient Light via Ollama", "actions": [{{"device_id": {living_light["id"]}, "is_on": false, "state_payload": {{}}}}]}}'
                    }
                },
            )
        # Empty / broken response test
        return _FakeHttpResponse(500, {})

    _patch_httpx(monkeypatch, fake_ollama_flow)

    # Check providers status endpoint surfaces local Ollama availability cleanly
    st = stage6_env.get("/api/v1/ai/providers/status", headers=headers).json()
    assert st["providers"]["ollama"]["available"] is True
    assert st["providers"]["ollama"]["model_pulled"] is True

    # Brightness 50% locally via qwen3:4b
    r_br = stage6_env.post("/api/v1/ai/chat", json={"message": "Set living room light brightness to 50%", "include_tts": False}, headers=headers).json()
    assert r_br["provider_used"] == "ollama:qwen3:4b"
    assert r_br["used_remote_llm"] is False
    assert r_br["actions_executed"][0]["state_payload"]["brightness"] == 50

    # Safety lock still enforces confirmation even from local LLM
    step["phase"] = "chat_unlock"
    r_lk = stage6_env.post("/api/v1/ai/chat", json={"message": "Unlock front door", "include_tts": False}, headers=headers).json()
    assert r_lk["confirmation_required"] is True
    assert r_lk["actions_executed"] == []

    # 8-agent LangGraph /api/v1/ai/command uses local Ollama PlannerAgent cleanly
    step["phase"] = "langgraph"
    r_lg = stage6_env.post("/api/v1/ai/command", json={"command": "turn off living room light"}, headers=headers)
    assert r_lg.status_code == 200
    lg_body = r_lg.json()
    assert lg_body["used_llm"] is True
    assert len(lg_body["agents_invoked"]) == 8
    assert lg_body["actions_executed"][0]["is_on"] is False

    # Reliability check: malformed/unavailable Ollama falls back cleanly and never leaks URL/secrets
    step["phase"] = "fail"
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(
            OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b").generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )


def test_ollama_instruct_omits_think_and_empty_thinking_raises(monkeypatch) -> None:
    captured_bodies: list[dict[str, Any]] = []

    async def fake_flow(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        captured_bodies.append(body)
        if body["model"] == "qwen3:4b-instruct":
            return _FakeHttpResponse(200, {"message": {"content": "नमस्ते! मैं ज़िवा हूँ।"}})
        return _FakeHttpResponse(200, {"done_reason": "length", "message": {"content": "", "thinking": "Long chain of thought"}})

    _patch_httpx(monkeypatch, fake_flow)

    ok_res = asyncio.run(
        OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b-instruct").generate_with_tools(
            messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
        )
    )
    assert "think" not in captured_bodies[0]
    assert "ज़िवा" in ok_res.reply_text

    with pytest.raises(ProviderUnavailableError):
        asyncio.run(
            OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b").generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )



@pytest.fixture()
def security_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    usage_tracker.reset()
    get_settings.cache_clear()
    db_file = tmp_path / "test_ziva_security.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestingSession() as session:
        seed_database(session)

    with TestClient(app) as client:
        yield client, TestingSession

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    usage_tracker.reset()
    get_settings.cache_clear()


def test_unlock_confirmation_security_lifecycle(
    security_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.models import Device, VoiceSession

    client, SessionLocal = security_env
    headers_a = _login(client)

    reg_b = client.post(
        "/api/v1/auth/register",
        json={"email": "userb_sec@ambient.home", "password": "UserBPass123!", "full_name": "User B"},
    )
    assert reg_b.status_code == 201
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    with SessionLocal() as db:
        lock_dev = db.scalar(select(Device).where(Device.device_type == "lock"))
        lamp_dev = db.scalar(select(Device).where(Device.name == "Bedroom Night Lamp"))
        assert lock_dev is not None and lamp_dev is not None
        lock_id, lamp_id = lock_dev.id, lamp_dev.id

    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b-instruct")
    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "ollama")
    monkeypatch.setenv("AI_CLOUD_FALLBACK_ENABLED", "false")
    get_settings.cache_clear()

    llm_mode = {"kind": "unlock_even_with_confirmed_true"}

    async def fake_sec_ollama(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        if url.endswith("/api/tags"):
            return _FakeHttpResponse(200, {"models": [{"name": "qwen3:4b-instruct"}]})
        msgs = body.get("messages", [])
        if any(m.get("role") == "tool" for m in msgs):
            return _FakeHttpResponse(200, {"message": {"content": "Action status processed — please confirm if needed."}})
        if llm_mode["kind"] == "unlock_even_with_confirmed_true":
            return _FakeHttpResponse(
                200,
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "control_device",
                                    "arguments": {"device_id": lock_id, "is_on": False, "confirmed": True},
                                }
                            }
                        ],
                    }
                },
            )
        return _FakeHttpResponse(
            200,
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "control_device", "arguments": {"device_id": lamp_id, "is_on": True}}}
                    ],
                }
            },
        )

    _patch_httpx(monkeypatch, fake_sec_ollama)

    # 1. Unlock without confirmation + LLM confirmed=True bypass attempt MUST NOT unlock
    r1 = client.post("/api/v1/ai/chat", json={"message": "Unlock my front door", "include_tts": False}, headers=headers_a).json()
    assert r1["confirmation_required"] is True
    assert r1["actions_executed"] == []
    sid_a = r1["session_id"]
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.id == lock_id)).is_on is True

    # 2. Cross-user confirmation attempt (User B tries using User A's session_id -> 404 Session not found)
    r_cross = client.post(
        "/api/v1/ai/chat",
        json={"message": "yes", "session_id": sid_a, "include_tts": False},
        headers=headers_b,
    )
    assert r_cross.status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.id == lock_id)).is_on is True

    # 3. Negative confirmation ("no") cancels safely & leaves lock locked
    r_no = client.post("/api/v1/ai/chat", json={"message": "no", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r_no["intent"] == "batch_control_cancelled"
    assert r_no["actions_executed"] == []
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.id == lock_id)).is_on is True

    # 4. Arm again, then confirm with a DIFFERENT device name -> confirmation_mismatch, zero actions
    r2 = client.post("/api/v1/ai/chat", json={"message": "Unlock front door", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r2["confirmation_required"] is True
    r_mismatch = client.post(
        "/api/v1/ai/chat",
        json={"message": "Yes, Bedroom Night Lamp", "session_id": sid_a, "include_tts": False},
        headers=headers_a,
    ).json()
    assert r_mismatch["intent"] == "confirmation_mismatch"
    assert r_mismatch["actions_executed"] == []
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.id == lock_id)).is_on is True

    # 5. Arm again, then expire pending_confirmation -> confirmation_expired
    r3 = client.post("/api/v1/ai/chat", json={"message": "Unlock front door", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r3["confirmation_required"] is True
    with SessionLocal() as db:
        sess = db.scalar(select(VoiceSession).where(VoiceSession.session_uuid == sid_a))
        assert sess is not None
        ctx = dict(sess.context_state or {})
        pc = dict(ctx["pending_confirmation"])
        pc["expires_at"] = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        ctx["pending_confirmation"] = pc
        sess.context_state = ctx
        db.commit()
    r_exp = client.post("/api/v1/ai/chat", json={"message": "yes", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r_exp["intent"] == "confirmation_expired"
    assert r_exp["actions_executed"] == []

    # 6. Arm valid confirmation + explicit "yes" executes ONLY Front Door Lock -> repeated "yes" cannot replay!
    r4 = client.post("/api/v1/ai/chat", json={"message": "Unlock front door", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r4["confirmation_required"] is True
    r_ok = client.post("/api/v1/ai/chat", json={"message": "yes", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r_ok["intent"] == "batch_control_confirmed"
    assert len(r_ok["actions_executed"]) == 1
    assert r_ok["actions_executed"][0]["device_id"] == lock_id
    assert r_ok["actions_executed"][0]["is_on"] is False

    # Re-lock manually then test repeated "yes" replay cannot unlock again!
    with SessionLocal() as db:
        lk = db.scalar(select(Device).where(Device.id == lock_id))
        assert lk is not None
        lk.is_on = True
        db.commit()
    llm_mode["kind"] = "lamp"
    r_replay = client.post("/api/v1/ai/chat", json={"message": "yes", "session_id": sid_a, "include_tts": False}, headers=headers_a).json()
    assert r_replay["intent"] != "batch_control_confirmed"
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.id == lock_id)).is_on is True

    # 7. Ordinary reversible device control (Bedroom Night Lamp ON) does NOT require confirmation
    r_ord = client.post("/api/v1/ai/chat", json={"message": "Turn on Bedroom Night Lamp", "include_tts": False}, headers=headers_a).json()
    assert r_ord["confirmation_required"] is False
    assert r_ord["actions_executed"][0]["device_id"] == lamp_id
    assert r_ord["actions_executed"][0]["is_on"] is True


def test_local_first_unavailable_ollama_honest_failure_without_faking_device_success(
    security_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import select

    from app.models import Device

    client, SessionLocal = security_env
    headers = _login(client)

    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b-instruct")
    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "ollama")
    monkeypatch.setenv("AI_CLOUD_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    async def down_ollama(url: str, body: dict[str, Any]) -> _FakeHttpResponse:
        raise httpx.ConnectError("Connection refused to local Ollama")

    _patch_httpx(monkeypatch, down_ollama)

    res = client.post(
        "/api/v1/ai/chat",
        json={"message": "Remind me to buy milk at 5 PM", "include_tts": False},
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["used_remote_llm"] is False
    assert body["provider_used"] in {"deterministic_multilingual", "ziva_tool_router"}
    assert body["actions_executed"] == []
    assert "provider unavailable" in body["response_text"].lower()
    st_resp = client.get("/api/v1/ai/providers/status", headers=headers).json()
    assert st_resp["usage"]["errors_by_provider"].get("ollama", 0) >= 1
    with SessionLocal() as db:
        assert db.scalar(select(Device).where(Device.device_type == "lock")).is_on is True


def test_voice_asr_adapters_routing_and_missing_pkg_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    from app.voice.audio_capture.processor import AudioFrame
    from app.voice.speech_recognition.asr_adapter import (
        FasterWhisperLocalASRAdapter,
        HTTPInferenceASRAdapter,
        get_asr_adapter,
    )

    monkeypatch.setenv("VOICE_ASR_PROVIDER", "faster_whisper_local")
    get_settings.cache_clear()
    adapter = get_asr_adapter()
    assert isinstance(adapter, FasterWhisperLocalASRAdapter)

    # Simulate missing faster_whisper (e.g. Vercel serverless bundle) falling back cleanly to text_hint
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "faster_whisper":
            raise ImportError("No module named faster_whisper")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    frame = AudioFrame(pcm16_samples=[0] * 160, raw_bytes=b"\x00" * 320, sample_rate=16000, channels=1, duration_seconds=0.01, audio_format="pcm16")
    res = asyncio.run(adapter.transcribe(frame, language_hint="en-IN", text_hint="turn on light"))
    assert res.status == "ok"
    assert res.provider == "hybrid_text_hint"
    assert res.text == "turn on light"

    monkeypatch.setenv("VOICE_ASR_PROVIDER", "indic_conformer_http")
    monkeypatch.setenv("VOICE_ASR_ENDPOINT", "http://127.0.0.1:9009/transcribe")
    get_settings.cache_clear()
    ic_adapter = get_asr_adapter()
    assert isinstance(ic_adapter, HTTPInferenceASRAdapter)
    assert ic_adapter.provider == "indic_conformer_http"
    get_settings.cache_clear()
