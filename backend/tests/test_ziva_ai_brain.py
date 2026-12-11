"""Comprehensive Stage 5 automated test suite for Ziva AI Brain (mocked external HTTP + real DB/simulator)."""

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

# Force isolated deterministic defaults before importing app modules
os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OPENROUTER_ENABLED"] = "false"
os.environ["OLLAMA_ENABLED"] = "false"
os.environ["HF_TOKEN"] = ""
os.environ["VOICE_ENABLED"] = "true"
os.environ["VOICE_LLM_PROVIDER"] = "auto"

from app.ai.base import PaidModelBlockedError, ProviderUnavailableError, QuotaExhaustedError  # noqa: E402
from app.ai.context_manager import redact_sensitive_text  # noqa: E402
from app.ai.providers.gemini import GeminiProvider  # noqa: E402
from app.ai.providers.ollama import OllamaProvider  # noqa: E402
from app.ai.providers.openrouter import OpenRouterProvider  # noqa: E402
from app.ai.schemas import LLMMessage, ToolCallSpec  # noqa: E402
from app.ai.usage_tracker import usage_tracker  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


class _FakeHttpResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict[str, Any]:
        return self._payload


@pytest.fixture()
def stage5_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    usage_tracker.reset()
    get_settings.cache_clear()
    db_file = tmp_path / "test_ziva_stage5.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with testing_session() as session:
        seed_database(session)

    with TestClient(app) as client:
        yield client, testing_session

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    usage_tracker.reset()
    get_settings.cache_clear()


def _login(client: TestClient, email: str = "maestro@ambient.home", password: str = "Maestro123!") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _patch_httpx_post(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str] | None = None, json: dict[str, Any] | None = None):
            return await handler(url, headers or {}, json or {})

        async def get(self, url: str, headers: dict[str, str] | None = None):
            return await handler(url, headers or {}, {})

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)


# 1. Gemini provider response
def test_gemini_provider_response(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_post(url: str, headers: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        assert "gemini-3.8-flash:generateContent" in url
        assert headers["x-goog-api-key"] == "fake-gem-key"
        return _FakeHttpResponse(
            200,
            {
                "candidates": [
                    {"content": {"parts": [{"text": "Hello! Everything in your home is running smoothly."}]}, "finishReason": "STOP"}
                ],
                "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 12, "totalTokenCount": 54},
            },
        )

    _patch_httpx_post(monkeypatch, fake_post)
    prov = GeminiProvider(api_key="fake-gem-key", model_name="gemini-3.8-flash")
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="Hey Ziva, how are you?")],
            tools=[],
            timeout_seconds=10.0,
        )
    )
    assert res.provider == "gemini"
    assert res.model == "gemini-3.8-flash"
    assert res.used_remote_llm is True
    assert res.total_tokens == 54
    assert "smoothly" in res.reply_text

    async def fake_model_meta(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        if url.endswith("/models/gemini-3.8-flash"):
            return _FakeHttpResponse(
                200,
                {
                    "displayName": "Gemini 3.8 Flash",
                    "supportedGenerationMethods": ["generateContent", "countTokens"],
                    "inputTokenLimit": 1000000,
                    "outputTokenLimit": 65536,
                },
            )
        return _FakeHttpResponse(404, {})

    _patch_httpx_post(monkeypatch, fake_model_meta)
    avail = asyncio.run(prov.verify_model_availability())
    assert avail["available"] is True
    assert avail["supports_generate_content"] is True
    assert avail["input_token_limit"] == 1000000


# 2. Gemini tool calling end-to-end against DB + devices
def test_gemini_tool_calling_and_summary(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}
    devices = client.get("/api/v1/devices", headers=headers).json()
    living_light = next(d for d in devices if d["name"] == "Living Ambient Light")

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    get_settings.cache_clear()

    call_idx = {"n": 0}

    async def fake_post(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        if "generateContent" not in url:
            return _FakeHttpResponse(200, {})
        call_idx["n"] += 1
        if call_idx["n"] == 1:
            return _FakeHttpResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "set_brightness",
                                            "args": {"device_id": living_light["id"], "brightness": 45},
                                        },
                                        "thoughtSignature": "sig-test-round1",
                                    }
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 18, "totalTokenCount": 138},
                },
            )
        # Second round receives actual verified tool result with valid Gemini role="user" and preserves thoughtSignature
        assert body["contents"][-2]["parts"][0]["thoughtSignature"] == "sig-test-round1"
        assert body["contents"][-1]["role"] == "user"
        last_fn = body["contents"][-1]["parts"][0]["functionResponse"]
        assert last_fn["name"] == "set_brightness"
        assert last_fn["response"]["status"] == "ok"
        return _FakeHttpResponse(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "I've dimmed the Living Ambient Light to 45% for you."}]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 150, "candidatesTokenCount": 14, "totalTokenCount": 164},
            },
        )

    _patch_httpx_post(monkeypatch, fake_post)
    resp = client.post(
        "/api/v1/ai/chat",
        json={"message": "Hall ke light ko 45% pe kar do", "include_tts": False},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["provider_used"] == "gemini:gemini-3.8-flash"
    assert body["used_remote_llm"] is True
    assert body["actions_executed"][0]["device_id"] == living_light["id"]
    assert body["actions_executed"][0]["state_payload"]["brightness"] == 45
    assert body["tool_calls"][0]["name"] == "set_brightness"
    assert "45%" in body["response_text"]


# 3. OpenRouter provider response
def test_openrouter_provider_response(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_post(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        assert "openrouter.ai" in url
        assert body["model"].endswith(":free")
        return _FakeHttpResponse(
            200,
            {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_or_1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_weather",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 55, "completion_tokens": 9, "total_tokens": 64},
            },
        )

    _patch_httpx_post(monkeypatch, fake_post)
    prov = OpenRouterProvider(
        api_key="sk-or-test",
        model_name="meta-llama/llama-3.3-70b-instruct:free",
        allow_paid_models=False,
    )
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="What's the weather?")],
            tools=[],
            timeout_seconds=10.0,
        )
    )
    assert res.provider == "openrouter"
    assert res.model.endswith(":free")
    assert res.tool_calls[0].name == "get_weather"
    assert res.total_tokens == 64


# 4. OpenRouter quota exhaustion & daily budget cap
def test_openrouter_quota_exhaustion_and_daily_budget(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    async def fake_429(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        return _FakeHttpResponse(429, {"error": {"message": "Rate limit exceeded"}})

    _patch_httpx_post(monkeypatch, fake_429)
    prov = OpenRouterProvider(api_key="sk-or-test", model_name="meta-llama/llama-3.3-70b-instruct:free")
    with pytest.raises(QuotaExhaustedError):
        asyncio.run(prov.generate_with_tools(messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0))

    # Daily request limit enforcement via settings
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("AI_DAILY_REQUEST_LIMIT", "1")
    get_settings.cache_clear()

    async def fake_gem_ok(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        return _FakeHttpResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "First reply from Gemini."}]}}]},
        )

    _patch_httpx_post(monkeypatch, fake_gem_ok)
    r1 = client.post("/api/v1/ai/chat", json={"message": "Hey Ziva", "include_tts": False}, headers=headers).json()
    assert r1["provider_used"] == "gemini:gemini-3.8-flash"

    # Second call exceeds AI_DAILY_REQUEST_LIMIT=1 -> safely uses deterministic fallback
    r2 = client.post("/api/v1/ai/chat", json={"message": "What is my status?", "include_tts": False}, headers=headers).json()
    assert r2["used_remote_llm"] is False
    assert r2["provider_used"] in {"deterministic_multilingual", "ziva_tool_router"}


# 5. Ollama provider health & serverless protection
def test_ollama_provider_health(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_ok(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        return _FakeHttpResponse(200, {"models": [{"name": "qwen3:4b"}]})

    _patch_httpx_post(monkeypatch, fake_get_ok)
    local_prov = OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b", is_serverless=False)
    hc_ok = asyncio.run(local_prov.health_check())
    assert hc_ok["available"] is True
    assert hc_ok["model_pulled"] is True

    vercel_prov = OllamaProvider(base_url="http://localhost:11434", model_name="qwen3:4b", is_serverless=True)
    hc_vercel = asyncio.run(vercel_prov.health_check())
    assert hc_vercel["available"] is False
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(vercel_prov.generate_with_tools(messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0))


# 6. Provider fallback (Gemini 429 -> OpenRouter succeeds)
def test_provider_fallback_gemini_to_openrouter(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("OPENROUTER_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    get_settings.cache_clear()

    async def fake_post(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        if "generativelanguage.googleapis.com" in url:
            return _FakeHttpResponse(429, {"error": "quota"})
        if "openrouter.ai" in url:
            return _FakeHttpResponse(
                200,
                {
                    "choices": [{"message": {"content": "OpenRouter free fallback answered cleanly!"}}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40},
                },
            )
        return _FakeHttpResponse(200, {})

    _patch_httpx_post(monkeypatch, fake_post)
    resp = client.post(
        "/api/v1/ai/chat",
        json={"message": "Hey Ziva, tell me a quick greeting", "include_tts": False},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider_used"] == "openrouter:meta-llama/llama-3.3-70b-instruct:free"
    assert body["used_remote_llm"] is True
    assert "OpenRouter free fallback" in body["response_text"]


# 7. Paid-model blocking
def test_paid_model_blocking() -> None:
    gem_paid = GeminiProvider(api_key="k", model_name="gemini-2.5-pro", allow_paid_models=False)
    with pytest.raises(PaidModelBlockedError):
        asyncio.run(gem_paid.generate_with_tools(messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0))

    or_paid = OpenRouterProvider(api_key="k", model_name="openai/gpt-4o", allow_paid_models=False)
    with pytest.raises(PaidModelBlockedError):
        asyncio.run(or_paid.generate_with_tools(messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0))


# 8, 9, 10. Multilingual, Hinglish intent, & Marathi session language persistence
def test_multilingual_hinglish_and_marathi_switching(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    get_settings.cache_clear()

    async def fake_gem(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        if "open-meteo" in url or "openweathermap" in url:
            return _FakeHttpResponse(200, {"current": {"temperature_2m": 32.0, "relative_humidity_2m": 50, "weather_code": 0, "wind_speed_10m": 8}})
        sys_txt = body["systemInstruction"]["parts"][0]["text"]
        user_txt = body["contents"][-1]["parts"][0]["text"]
        if "garmi" in user_txt.lower():
            return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "Aaj kaafi garmi hai! Kya main Bedroom Ceiling Fan ya Living Room AC chalu kar doon?"}]}}]})
        if '"target_response_language":"mr-IN"' in sys_txt or '"target_response_language": "mr-IN"' in sys_txt:
            return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "हो नक्की! आता मी तुमच्याशी मराठीत बोलेन."}]}}]})
        return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "Sure, happy to help!"}]}}]})

    _patch_httpx_post(monkeypatch, fake_gem)

    # 9. Romanized Hindi & Hinglish comfort/control detection
    r_hot = client.post("/api/v1/ai/chat", json={"message": "Aaj bahut garmi hai.", "include_tts": False}, headers=headers).json()
    assert r_hot["detected_language"] in {"hi-IN", "hi-en"}
    assert r_hot["actions_executed"] == []
    assert "fan" in r_hot["response_text"].lower() or "ac" in r_hot["response_text"].lower()
    sid = r_hot["session_id"]

    r_hinglish = client.post("/api/v1/ai/chat", json={"message": "Hall ke lights 50 percent kar do", "session_id": sid, "include_tts": False}, headers=headers).json()
    assert r_hinglish["detected_language"] == "hi-en"

    # 10. Marathi switch persists into next turn
    r_mr = client.post("/api/v1/ai/chat", json={"message": "Marathi madhe bol na.", "session_id": sid, "include_tts": False}, headers=headers).json()
    assert r_mr["response_language"] == "mr-IN"
    assert "मराठीत" in r_mr["response_text"]

    # Follow-up English phrase still responds in Marathi session language
    r_follow = client.post("/api/v1/ai/chat", json={"message": "How are you?", "session_id": sid, "include_tts": False}, headers=headers).json()
    assert r_follow["response_language"] == "mr-IN"
    assert "मराठीत" in r_follow["response_text"]


# 11 & 12. Multi-turn context summarization & Pronoun resolution
def test_multiturn_context_summary_and_pronouns(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Turn 1 sets room/device via deterministic or LLM
    r1 = client.post("/api/v1/ai/chat", json={"message": "Turn on Living Ambient Light", "include_tts": False}, headers=headers).json()
    sid = r1["session_id"]
    assert r1["actions_executed"][0]["device_name"] == "Living Ambient Light"

    # Build 7 turns so conversation_summary compacts older turns (>6 window)
    for i in range(6):
        client.post("/api/v1/ai/chat", json={"message": f"check weather {i}", "session_id": sid, "include_tts": False}, headers=headers)

    # Turn with pronoun "turn it off" resolves Living Ambient Light
    r_pron = client.post("/api/v1/ai/chat", json={"message": "turn it off", "session_id": sid, "include_tts": False}, headers=headers).json()
    assert r_pron["actions_executed"][0]["device_name"] == "Living Ambient Light"
    assert r_pron["actions_executed"][0]["is_on"] is False

    # Verify get_conversation_context sees conversation_summary & recent_turns when LLM asks
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    get_settings.cache_clear()
    stage_flag = {"n": 0}

    async def fake_gem_ctx(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        stage_flag["n"] += 1
        if stage_flag["n"] == 1:
            return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"functionCall": {"name": "get_conversation_context", "args": {}}}]}}]})
        fn_resp = body["contents"][-1]["parts"][0]["functionResponse"]["response"]["data"]
        assert len(fn_resp["conversation_summary"]) >= 1
        return _FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "Earlier you controlled Living Ambient Light and checked weather."}]}}]})

    _patch_httpx_post(monkeypatch, fake_gem_ctx)
    r_hist = client.post("/api/v1/ai/chat", json={"message": "What did I ask you to do earlier?", "session_id": sid, "include_tts": False}, headers=headers).json()
    assert "Living Ambient Light" in r_hist["response_text"]


# 13 & 14. Multiple tool calls + Ambiguous requests + Simulator telemetry verification
def test_multiple_tool_calls_ambiguity_and_simulator(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, testing_session = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}
    devices = client.get("/api/v1/devices", headers=headers).json()
    bedroom_fan = next(d for d in devices if d["name"] == "Bedroom Ceiling Fan")

    # Override sensor via IoT simulator API and confirm Ziva tool reads exact simulated value
    sensors = client.get("/api/v1/sensors", headers=headers).json()
    temp_sensor = next(s for s in sensors if s["sensor_type"] == "temperature")
    sim_resp = client.post(
        "/api/v1/simulator/sensor-override",
        json={"sensor_id": temp_sensor["id"], "value": 31.5},
        headers=headers,
    )
    assert sim_resp.status_code == 200

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    get_settings.cache_clear()
    round_n = {"n": 0}

    async def fake_multi(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        round_n["n"] += 1
        if round_n["n"] == 1:
            return _FakeHttpResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"functionCall": {"name": "control_room", "args": {"room_name": "Living Room", "device_type": "light", "is_on": False}}},
                                    {"functionCall": {"name": "set_fan_speed", "args": {"device_id": bedroom_fan["id"], "speed": 2}}},
                                    {"functionCall": {"name": "get_sensor_readings", "args": {"sensor_type": "temperature"}}},
                                ]
                            }
                        }
                    ]
                },
            )
        return _FakeHttpResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "Turned off Living Ambient Light, set Bedroom Ceiling Fan to speed 2, and checked temperature readings."}]}}]},
        )

    _patch_httpx_post(monkeypatch, fake_multi)
    resp = client.post(
        "/api/v1/ai/chat",
        json={"message": "Turn off the living room lights, reduce the bedroom fan speed to 2, and tell me the temperature.", "include_tts": False},
        headers=headers,
    ).json()
    assert len(resp["tool_calls"]) == 3
    assert len(resp["tool_execution_results"]) == 3
    assert all(r["status"] == "ok" for r in resp["tool_execution_results"])
    sensor_tool = next(r for r in resp["tool_execution_results"] if r["name"] == "get_sensor_readings")
    assert any(s["value"] == 31.5 for s in sensor_tool["data"]["sensors"])
    names_executed = {a["device_name"]: a for a in resp["actions_executed"]}
    assert names_executed["Living Ambient Light"]["is_on"] is False
    assert names_executed["Bedroom Ceiling Fan"]["state_payload"]["speed"] == 2

    # 14. Ambiguous request triggers request_clarification
    round_amb = {"n": 0}

    async def fake_ambig(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        round_amb["n"] += 1
        if round_amb["n"] == 1:
            return _FakeHttpResponse(
                200,
                {"candidates": [{"content": {"parts": [{"functionCall": {"name": "request_clarification", "args": {"question": "Which room light would you like me to turn on — Living Room, Bedroom, or Study?"}}}]}}]},
            )
        return _FakeHttpResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "Which room light would you like me to turn on — Living Room, Bedroom, or Study?"}]}}]},
        )

    _patch_httpx_post(monkeypatch, fake_ambig)
    r_amb = client.post("/api/v1/ai/chat", json={"message": "Turn on the light", "include_tts": False}, headers=headers).json()
    assert r_amb["clarification_required"] is True
    assert r_amb["actions_executed"] == []


# 15, 16, 17, 19. Ownership, unauthorized tools/capabilities, sensitive confirmations, & session isolation
def test_ownership_unauthorized_tools_confirmations_and_isolation(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, testing_session = stage5_env
    token_a = _login(client)
    headers_a = {"Authorization": f"Bearer {token_a}"}
    devices_a = client.get("/api/v1/devices", headers=headers_a).json()
    lock_a = next(d for d in devices_a if d["device_type"] == "lock")
    fan_a = next(d for d in devices_a if d["device_type"] == "fan")

    # Register User B
    reg_b = client.post(
        "/api/v1/auth/register",
        json={"email": "stage5_b@ambient.home", "full_name": "Stage5 User B", "password": "Password123!"},
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 19. User B cannot reuse User A's session_id
    r_a = client.post("/api/v1/ai/chat", json={"message": "Hey Ziva", "include_tts": False}, headers=headers_a).json()
    forbidden_sess = client.post(
        "/api/v1/ai/chat",
        json={"message": "Hello", "session_id": r_a["session_id"], "include_tts": False},
        headers=headers_b,
    )
    assert forbidden_sess.status_code == 404

    # Secret redaction check
    redacted = redact_sensitive_text("My key is hf_secret1234567890abcdef and Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.sig")
    assert "hf_secret" not in redacted
    assert "eyJhbGci" not in redacted

    # 15 & 16 & 17 via tool executor directly against DB
    from sqlalchemy import select

    from app.ai.tool_executor import execute_tool_call
    from app.models import User, VoiceSession

    with testing_session() as db:
        user_a = db.scalar(select(User).where(User.email == "maestro@ambient.home"))
        user_b = db.scalar(select(User).where(User.email == "stage5_b@ambient.home"))
        assert user_a and user_b
        sess_b = VoiceSession(session_uuid="sess-b-iso", user_id=user_b.id)
        sess_a = VoiceSession(session_uuid="sess-a-iso", user_id=user_a.id)
        db.add_all([sess_a, sess_b])
        db.commit()

        # 15. User B cannot control User A's device_id
        res_owned = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_b.id,
                session=sess_b,
                tool_call=ToolCallSpec(id="tc1", name="control_device", arguments={"device_id": fan_a["id"], "is_on": True}),
                context_summary_snapshot={},
            )
        )
        assert res_owned.status == "blocked"

        # 16a. Unregistered dangerous tool rejected
        res_bad_tool = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_a.id,
                session=sess_a,
                tool_call=ToolCallSpec(id="tc2", name="execute_shell", arguments={"cmd": "rm -rf /"}),
                context_summary_snapshot={},
            )
        )
        assert res_bad_tool.status == "blocked"

        # 16b. Capability mismatch (brightness on fan rejected)
        res_cap = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_a.id,
                session=sess_a,
                tool_call=ToolCallSpec(id="tc3", name="set_brightness", arguments={"device_id": fan_a["id"], "brightness": 50}),
                context_summary_snapshot={},
            )
        )
        assert res_cap.status == "error"

        # 17. Sensitive lock unlock requires confirmation
        res_lock = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_a.id,
                session=sess_a,
                tool_call=ToolCallSpec(id="tc4", name="control_device", arguments={"device_id": lock_a["id"], "is_on": False}),
                context_summary_snapshot={},
            )
        )
        assert res_lock.status == "confirmation_required"
        assert res_lock.actions_executed == []

        # Productivity persistence & isolation
        res_rem = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_a.id,
                session=sess_a,
                tool_call=ToolCallSpec(id="tc5", name="create_reminder", arguments={"title": "Pay electricity bill"}),
                context_summary_snapshot={},
            )
        )
        assert res_rem.status == "ok"
        res_list_b = asyncio.run(
            execute_tool_call(
                db,
                user_id=user_b.id,
                session=sess_b,
                tool_call=ToolCallSpec(id="tc6", name="list_reminders", arguments={}),
                context_summary_snapshot={},
            )
        )
        assert res_list_b.data["reminders"] == []


# 18 & 20. Provider timeout & deterministic fallback honesty
def test_provider_timeout_and_deterministic_fallback(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    monkeypatch.setenv("OPENROUTER_ENABLED", "false")
    get_settings.cache_clear()

    async def fake_timeout(url: str, headers_in: dict[str, str], body: dict[str, Any]) -> _FakeHttpResponse:
        raise httpx.ReadTimeout("Timed out")

    _patch_httpx_post(monkeypatch, fake_timeout)
    resp = client.post(
        "/api/v1/ai/chat",
        json={"message": "dim living room light to 35%", "include_tts": False},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    # Deterministic router still safely handles smart-home command cleanly and truthfully marks non-LLM
    assert body["used_remote_llm"] is False
    assert body["provider_used"] in {"ziva_tool_router", "deterministic_multilingual"}
    assert body["actions_executed"][0]["state_payload"]["brightness"] == 35
    status_resp = client.get("/api/v1/ai/providers/status", headers=headers).json()
    assert status_resp["usage"]["errors_by_provider"].get("gemini", 0) >= 1


# 21. Stage 5.1 explicit Gemini error handling matrix
def test_gemini_error_handling_matrix(
    stage5_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ai.provider_factory import ProviderManager

    client, _ = stage5_env
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Missing API key
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    assert ProviderManager(get_settings()).build_provider("gemini") is None
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(
            GeminiProvider(api_key="", model_name="gemini-3.8-flash").generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )

    # 2. Invalid / deprecated model blocked under AI_ALLOW_PAID_MODELS=false
    with pytest.raises(PaidModelBlockedError):
        asyncio.run(
            GeminiProvider(api_key="k", model_name="gemini-2.5-flash", allow_paid_models=False).generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )

    # 3. Invalid API key (HTTP 401 -> zero retries)
    calls_401 = {"n": 0}

    async def fake_401(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        calls_401["n"] += 1
        return _FakeHttpResponse(401, {"error": {"message": "API key invalid"}})

    _patch_httpx_post(monkeypatch, fake_401)
    with pytest.raises(ProviderUnavailableError) as exc_401:
        asyncio.run(
            GeminiProvider(api_key="bad-key", model_name="gemini-3.8-flash", max_retries=2).generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )
    assert exc_401.value.status_code == 401
    assert calls_401["n"] == 1

    # 4. HTTP 429 quota/rate limit
    async def fake_429(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        return _FakeHttpResponse(429, {"error": {"message": "Quota exceeded"}})

    _patch_httpx_post(monkeypatch, fake_429)
    with pytest.raises(QuotaExhaustedError):
        asyncio.run(
            GeminiProvider(api_key="k", model_name="gemini-3.8-flash").generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )

    # 5. HTTP 503 overload (bounded retries)
    calls_503 = {"n": 0}

    async def fake_503(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        calls_503["n"] += 1
        return _FakeHttpResponse(503, {"error": {"message": "Model overloaded"}})

    _patch_httpx_post(monkeypatch, fake_503)
    with pytest.raises(ProviderUnavailableError) as exc_503:
        asyncio.run(
            GeminiProvider(api_key="k", model_name="gemini-3.8-flash", max_retries=1).generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=5.0
            )
        )
    assert exc_503.value.status_code == 503
    assert calls_503["n"] == 2

    # 6. Invalid model name (HTTP 404 on model availability check)
    async def fake_404(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        return _FakeHttpResponse(404, {"error": {"message": "Model not found"}})

    _patch_httpx_post(monkeypatch, fake_404)
    avail_404 = asyncio.run(GeminiProvider(api_key="k", model_name="gemini-3.8-flash").verify_model_availability())
    assert avail_404["available"] is False
    assert avail_404["status_code"] == 404

    # 6b. Direct GeminiProvider timeout bounded retry
    timeout_calls = {"n": 0}

    async def fake_direct_timeout(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        timeout_calls["n"] += 1
        raise httpx.ReadTimeout("Socket read timed out")

    _patch_httpx_post(monkeypatch, fake_direct_timeout)
    with pytest.raises(ProviderUnavailableError) as exc_to:
        asyncio.run(
            GeminiProvider(api_key="AIzaFakeKeyDoNotLeak123456", model_name="gemini-3.8-flash", max_retries=1).generate_with_tools(
                messages=[LLMMessage(role="user", content="Hi")], tools=[], timeout_seconds=2.0
            )
        )
    assert exc_to.value.retryable is True
    assert timeout_calls["n"] == 2
    assert "AIzaFakeKey" not in str(exc_to.value)

    # 7. Malformed tool response (non-dict args / unregistered tool) handled safely without crash
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gem-key")
    get_settings.cache_clear()
    round_mal = {"n": 0}

    async def fake_malformed_tool(url: str, h: dict[str, str], b: dict[str, Any]) -> _FakeHttpResponse:
        round_mal["n"] += 1
        if round_mal["n"] == 1:
            return _FakeHttpResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"functionCall": {"name": "drop_database_sql", "args": "not-a-dict"}}
                                ]
                            }
                        }
                    ]
                },
            )
        return _FakeHttpResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "Sorry, I cannot run unauthorized actions."}]}}]},
        )

    _patch_httpx_post(monkeypatch, fake_malformed_tool)
    r_mal = client.post(
        "/api/v1/ai/chat",
        json={"message": "Do something invalid", "include_tts": False},
        headers=headers,
    )
    assert r_mal.status_code == 200
    body_mal = r_mal.json()
    assert body_mal["actions_executed"] == []
    assert body_mal["tool_execution_results"][0]["status"] == "blocked"
