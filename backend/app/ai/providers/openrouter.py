"""OpenRouter free-tier OpenAI-compatible LLM provider (`:free` models only)."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import httpx

from app.ai.base import (
    BaseAIProvider,
    PaidModelBlockedError,
    ProviderUnavailableError,
    QuotaExhaustedError,
)
from app.ai.schemas import LLMMessage, LLMProviderResult, ToolCallSpec

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


def _to_openai_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    formatted: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            formatted.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "call_0",
                    "name": msg.tool_name or "tool",
                    "content": msg.content or "{}",
                }
            )
            continue
        item: dict[str, Any] = {"role": msg.role, "content": msg.content}
        if msg.role == "assistant" and msg.tool_calls:
            item["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                }
                for tc in msg.tool_calls
            ]
        formatted.append(item)
    return formatted


class OpenRouterProvider(BaseAIProvider):
    """OpenRouter secondary fallback provider enforcing `:free` models only."""

    provider_name = "openrouter"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        allow_paid_models: bool = False,
        max_retries: int = 1,
    ) -> None:
        self.api_key = api_key.strip()
        self.model_name = model_name.strip()
        self.allow_paid_models = allow_paid_models
        self.max_retries = max(0, min(max_retries, 2))

    def _validate_ready(self) -> None:
        if not self.api_key:
            raise ProviderUnavailableError(
                "OPENROUTER_API_KEY is not configured.", provider="openrouter"
            )
        if not self.model_name:
            raise PaidModelBlockedError(
                "OPENROUTER_MODEL must explicitly specify a ':free' model.", provider="openrouter"
            )
        if not self.allow_paid_models and not self.model_name.endswith(":free"):
            raise PaidModelBlockedError(
                f"Blocked OpenRouter model '{self.model_name}': only ':free' models are allowed.",
                provider="openrouter",
            )

    async def generate_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> LLMProviderResult:
        self._validate_ready()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://ambient-home-automation-maestro.vercel.app",
            "X-Title": "Ambient Home Automation Maestro (Ziva)",
        }
        body: dict[str, Any] = {
            "model": self.model_name,
            "temperature": temperature,
            "messages": _to_openai_messages(messages),
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        t0 = time.perf_counter()
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                    resp = await client.post(OPENROUTER_CHAT_URL, headers=headers, json=body)

                if resp.status_code == 401:
                    raise ProviderUnavailableError(
                        "OpenRouter authentication failed (HTTP 401).",
                        provider="openrouter",
                        status_code=401,
                    )
                if resp.status_code == 402:
                    raise PaidModelBlockedError(
                        "OpenRouter returned HTTP 402 Payment Required; never purchasing credits.",
                        provider="openrouter",
                    )
                if resp.status_code == 429:
                    raise QuotaExhaustedError(
                        "OpenRouter free-tier rate/quota limit reached (HTTP 429).",
                        provider="openrouter",
                        status_code=429,
                    )
                if resp.status_code >= 500:
                    raise ProviderUnavailableError(
                        f"OpenRouter server error (HTTP {resp.status_code}).",
                        provider="openrouter",
                        status_code=resp.status_code,
                        retryable=True,
                    )
                if resp.status_code >= 400:
                    # Some OpenRouter :free endpoints reject `tools`; retry once without tools if 400/404
                    if "tools" in body and attempt == 0 and resp.status_code in {400, 404, 422}:
                        body.pop("tools", None)
                        body.pop("tool_choice", None)
                        continue
                    raise ProviderUnavailableError(
                        f"OpenRouter rejected request (HTTP {resp.status_code}).",
                        provider="openrouter",
                        status_code=resp.status_code,
                    )

                data = resp.json()
                return self._parse_response(data, latency_ms=int((time.perf_counter() - t0) * 1000))
            except (QuotaExhaustedError, PaidModelBlockedError):
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                raise ProviderUnavailableError(
                    f"OpenRouter request timed out/failed: {type(exc).__name__}",
                    provider="openrouter",
                    retryable=True,
                ) from exc
            except ProviderUnavailableError as exc:
                last_exc = exc
                if exc.retryable and attempt < self.max_retries:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                raise

        raise ProviderUnavailableError(
            f"OpenRouter unavailable: {last_exc or 'unknown error'}",
            provider="openrouter",
        )

    def _parse_response(self, data: dict[str, Any], *, latency_ms: int) -> LLMProviderResult:
        choices = data.get("choices") or []
        msg = choices[0].get("message", {}) if choices else {}
        finish_reason = str((choices[0].get("finish_reason") if choices else None) or "stop")
        reply_text = str(msg.get("content") or "").strip()

        tool_calls: list[ToolCallSpec] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    parsed_args = {}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}
            tool_calls.append(
                ToolCallSpec(
                    id=str(tc.get("id") or f"or_tc_{idx}_{uuid.uuid4().hex[:8]}"),
                    name=str(fn.get("name") or ""),
                    arguments=parsed_args if isinstance(parsed_args, dict) else {},
                )
            )

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))

        if not reply_text and not tool_calls:
            raise ProviderUnavailableError(
                "OpenRouter returned an empty response with no tool calls.",
                provider="openrouter",
                retryable=True,
            )

        return LLMProviderResult(
            reply_text=reply_text,
            tool_calls=tool_calls,
            provider="openrouter",
            model=self.model_name,
            used_remote_llm=True,
            finish_reason=finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> dict[str, Any]:
        if not self.api_key:
            return {"provider": "openrouter", "model": self.model_name, "available": False, "reason": "API key unset"}
        if not self.allow_paid_models and not self.model_name.endswith(":free"):
            return {"provider": "openrouter", "model": self.model_name, "available": False, "reason": "Non-free model blocked"}
        return {"provider": "openrouter", "model": self.model_name, "available": True}
