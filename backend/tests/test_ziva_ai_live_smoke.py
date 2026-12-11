"""Optional Live Provider Smoke Test (executes ONLY when real provider credentials are set)."""

from __future__ import annotations

import asyncio
import os

import pytest

from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.ollama import OllamaProvider
from app.ai.providers.openrouter import OpenRouterProvider
from app.ai.schemas import LLMMessage
from app.core.config import get_settings


def _gemini_key() -> str:
    return (os.getenv("GEMINI_API_KEY", "") or get_settings().GEMINI_API_KEY).strip()


@pytest.mark.skipif(
    not _gemini_key() or os.getenv("RUN_LIVE_AI_SMOKE") != "1",
    reason="Requires live GEMINI_API_KEY and RUN_LIVE_AI_SMOKE=1.",
)
def test_live_gemini_smoke() -> None:
    prov = GeminiProvider(
        api_key=_gemini_key(),
        model_name=(os.getenv("GEMINI_MODEL") or get_settings().effective_gemini_model or "gemini-3.5-flash"),
        allow_paid_models=False,
    )
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="Reply with one short friendly sentence in Hindi.")],
            tools=[],
            timeout_seconds=20.0,
        )
    )
    assert res.used_remote_llm is True
    assert bool(res.reply_text.strip())


@pytest.mark.skipif(
    not os.getenv("OPENROUTER_API_KEY", "").strip() or os.getenv("RUN_LIVE_AI_SMOKE") != "1",
    reason="Requires live OPENROUTER_API_KEY and RUN_LIVE_AI_SMOKE=1.",
)
def test_live_openrouter_smoke() -> None:
    model = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    prov = OpenRouterProvider(
        api_key=os.environ["OPENROUTER_API_KEY"],
        model_name=model,
        allow_paid_models=False,
    )
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="Say hello in one short sentence.")],
            tools=[],
            timeout_seconds=20.0,
        )
    )
    assert res.used_remote_llm is True
    assert res.model.endswith(":free")
    assert bool(res.reply_text.strip())


@pytest.mark.skipif(
    os.getenv("OLLAMA_ENABLED") != "true" or os.getenv("RUN_LIVE_AI_SMOKE") != "1",
    reason="Requires local Ollama running with OLLAMA_ENABLED=true and RUN_LIVE_AI_SMOKE=1.",
)
def test_live_ollama_smoke() -> None:
    prov = OllamaProvider(
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        model_name=os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct"),
        is_serverless=False,
    )
    hc = asyncio.run(prov.health_check())
    assert hc["available"] is True
    assert hc["model_pulled"] is True
    res = asyncio.run(
        prov.generate_with_tools(
            messages=[LLMMessage(role="user", content="Reply in one short friendly sentence as Ziva.")],
            tools=[],
            timeout_seconds=60.0,
        )
    )
    assert res.used_remote_llm is False
    assert bool(res.reply_text.strip())
