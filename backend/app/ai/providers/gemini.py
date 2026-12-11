"""Google Gemini free-tier REST provider with native structured function calling & streaming."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.base import (
    BaseAIProvider,
    PaidModelBlockedError,
    ProviderUnavailableError,
    QuotaExhaustedError,
)
from app.ai.schemas import LLMMessage, LLMProviderResult, ToolCallSpec

logger = logging.getLogger("ziva.ai.gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Explicitly active free-tier eligible Gemini models (deprecated 1.x/2.x and paid models excluded)
ALLOWED_FREE_GEMINI_MODELS = {
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
}


def _validate_free_gemini_model(model: str, allow_paid_models: bool) -> None:
    normalized = model.strip().lower()
    if not normalized:
        raise PaidModelBlockedError("Gemini model name cannot be empty.", provider="gemini")
    if allow_paid_models:
        return
    if "pro" in normalized or "ultra" in normalized or normalized not in ALLOWED_FREE_GEMINI_MODELS:
        raise PaidModelBlockedError(
            f"Blocked non-free Gemini model '{model}' under AI_ALLOW_PAID_MODELS=false.",
            provider="gemini",
        )


def _to_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON Schema subset into Gemini OpenAPI Schema format."""
    if not isinstance(schema, dict):
        return {"type": "OBJECT", "properties": {}}
    type_map = {
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
        "array": "ARRAY",
        "object": "OBJECT",
    }
    raw_type = schema.get("type", "object")
    if isinstance(raw_type, list):
        raw_type = next((t for t in raw_type if t != "null"), "string")
    out: dict[str, Any] = {"type": type_map.get(str(raw_type).lower(), "STRING")}
    if "description" in schema:
        out["description"] = str(schema["description"])
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = [str(v) for v in schema["enum"]]
    if raw_type == "object":
        props = schema.get("properties") or {}
        if props:
            out["properties"] = {k: _to_gemini_schema(v) for k, v in props.items()}
            if schema.get("required"):
                out["required"] = list(schema["required"])
    elif raw_type == "array":
        items = schema.get("items") or {"type": "string"}
        out["items"] = _to_gemini_schema(items)
    return out


def _build_gemini_payload(
    *,
    messages: list[LLMMessage],
    tools: list[dict[str, Any]],
    temperature: float,
) -> dict[str, Any]:
    system_parts: list[dict[str, str]] = []
    contents: list[dict[str, Any]] = []

    for msg in messages:
        if msg.role == "system":
            if msg.content.strip():
                system_parts.append({"text": msg.content.strip()})
            continue

        if msg.role == "user":
            contents.append({"role": "user", "parts": [{"text": msg.content}]})
            continue

        if msg.role == "assistant":
            parts: list[dict[str, Any]] = []
            if msg.content.strip():
                parts.append({"text": msg.content})
            for tc in msg.tool_calls:
                fc_part: dict[str, Any] = {"functionCall": {"name": tc.name, "args": tc.arguments}}
                sig = (tc.metadata or {}).get("thoughtSignature")
                if sig:
                    fc_part["thoughtSignature"] = sig
                parts.append(fc_part)
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue

        if msg.role == "tool":
            try:
                parsed_resp = json.loads(msg.content) if msg.content else {}
                if not isinstance(parsed_resp, dict):
                    parsed_resp = {"result": parsed_resp}
            except json.JSONDecodeError:
                parsed_resp = {"result": msg.content}
            fn_part = {
                "functionResponse": {
                    "name": msg.tool_name or "tool",
                    "response": parsed_resp,
                }
            }
            if (
                contents
                and contents[-1].get("role") == "user"
                and any("functionResponse" in p for p in contents[-1].get("parts", []))
            ):
                contents[-1]["parts"].append(fn_part)
            else:
                contents.append({"role": "user", "parts": [fn_part]})

    body: dict[str, Any] = {
        "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
        "generationConfig": {"temperature": temperature},
    }
    if system_parts:
        body["systemInstruction"] = {"parts": system_parts}

    if tools:
        declarations = [
            {
                "name": t["function"]["name"],
                "description": t["function"].get("description", ""),
                "parameters": _to_gemini_schema(t["function"].get("parameters", {})),
            }
            for t in tools
            if isinstance(t, dict) and "function" in t
        ]
        if declarations:
            body["tools"] = [{"functionDeclarations": declarations}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
    return body


class GeminiProvider(BaseAIProvider):
    """Official Google Gemini REST provider supporting native tool calling & streaming."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-3.8-flash",
        allow_paid_models: bool = False,
        max_retries: int = 2,
    ) -> None:
        self.api_key = api_key.strip()
        self.model_name = model_name.strip() or "gemini-3.8-flash"
        self.allow_paid_models = allow_paid_models
        self.max_retries = max(0, min(max_retries, 3))

    def _validate_ready(self) -> None:
        if not self.api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.", provider="gemini")
        _validate_free_gemini_model(self.model_name, self.allow_paid_models)

    async def generate_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> LLMProviderResult:
        self._validate_ready()
        url = f"{GEMINI_API_BASE}/{self.model_name}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        body = _build_gemini_payload(messages=messages, tools=tools, temperature=temperature)

        last_exc: Exception | None = None
        t0 = time.perf_counter()

        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                    resp = await client.post(url, headers=headers, json=body)

                if resp.status_code == 429:
                    raise QuotaExhaustedError(
                        "Gemini free-tier quota or rate limit exceeded (HTTP 429).",
                        provider="gemini",
                        status_code=429,
                    )
                if resp.status_code in {401, 403}:
                    raise ProviderUnavailableError(
                        f"Gemini authentication/access error (HTTP {resp.status_code}).",
                        provider="gemini",
                        status_code=resp.status_code,
                    )
                if resp.status_code == 402:
                    raise PaidModelBlockedError(
                        "Gemini billing required response rejected under free-tier policy.",
                        provider="gemini",
                    )
                if resp.status_code >= 500:
                    raise ProviderUnavailableError(
                        f"Gemini transient server error (HTTP {resp.status_code}).",
                        provider="gemini",
                        status_code=resp.status_code,
                        retryable=True,
                    )
                if resp.status_code >= 400:
                    raise ProviderUnavailableError(
                        f"Gemini rejected request (HTTP {resp.status_code}).",
                        provider="gemini",
                        status_code=resp.status_code,
                        retryable=False,
                    )

                data = resp.json()
                return self._parse_response(data, latency_ms=int((time.perf_counter() - t0) * 1000))
            except (QuotaExhaustedError, PaidModelBlockedError):
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(min(2.0, 0.35 * (2**attempt)))
                    continue
                raise ProviderUnavailableError(
                    f"Gemini request failed after timeout/network error: {type(exc).__name__}",
                    provider="gemini",
                    retryable=True,
                ) from exc
            except ProviderUnavailableError as exc:
                last_exc = exc
                if exc.retryable and attempt < self.max_retries:
                    await asyncio.sleep(min(2.0, 0.35 * (2**attempt)))
                    continue
                raise

        raise ProviderUnavailableError(
            f"Gemini unavailable: {last_exc or 'unknown error'}",
            provider="gemini",
        )

    async def stream_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> AsyncIterator[str]:
        self._validate_ready()
        url = f"{GEMINI_API_BASE}/{self.model_name}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        body = _build_gemini_payload(messages=messages, tools=tools, temperature=temperature)

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code == 429:
                    raise QuotaExhaustedError("Gemini streaming rate limit exceeded.", provider="gemini")
                if resp.status_code >= 400:
                    raise ProviderUnavailableError(
                        f"Gemini streaming error (HTTP {resp.status_code}).",
                        provider="gemini",
                        status_code=resp.status_code,
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(raw)
                        for cand in chunk.get("candidates", []):
                            for part in cand.get("content", {}).get("parts", []):
                                text = part.get("text")
                                if text:
                                    yield str(text)
                    except json.JSONDecodeError:
                        continue

    def _parse_response(self, data: dict[str, Any], *, latency_ms: int) -> LLMProviderResult:
        candidates = data.get("candidates") or []
        text_parts: list[str] = []
        tool_calls: list[ToolCallSpec] = []
        finish_reason = "stop"

        if candidates:
            cand = candidates[0]
            finish_reason = str(cand.get("finishReason") or "stop").lower()
            parts = cand.get("content", {}).get("parts", [])
            for idx, part in enumerate(parts):
                if isinstance(part.get("text"), str) and part["text"]:
                    text_parts.append(part["text"])
                if isinstance(part.get("functionCall"), dict):
                    fc = part["functionCall"]
                    args = fc.get("args")
                    sig = part.get("thoughtSignature") or part.get("thought_signature")
                    tool_calls.append(
                        ToolCallSpec(
                            id=f"gem_tc_{idx}_{uuid.uuid4().hex[:8]}",
                            name=str(fc.get("name") or ""),
                            arguments=dict(args) if isinstance(args, dict) else {},
                            metadata={"thoughtSignature": sig} if sig else {},
                        )
                    )

        usage = data.get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))

        reply_text = "\n".join(text_parts).strip()
        if not reply_text and not tool_calls:
            raise ProviderUnavailableError(
                "Gemini returned an empty response with no tool calls.",
                provider="gemini",
                retryable=True,
            )

        return LLMProviderResult(
            reply_text=reply_text,
            tool_calls=tool_calls,
            provider="gemini",
            model=self.model_name,
            used_remote_llm=True,
            finish_reason="tool_calls" if tool_calls else finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )

    async def verify_model_availability(self, timeout_seconds: float = 10.0) -> dict[str, Any]:
        """Query the official Gemini REST models endpoint to verify auth, availability, and tool support."""
        try:
            self._validate_ready()
        except Exception as exc:
            return {"provider": "gemini", "model": self.model_name, "available": False, "reason": str(exc)}

        url = f"{GEMINI_API_BASE}/{self.model_name}"
        headers = {"x-goog-api-key": self.api_key}
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.get(url, headers=headers)
            if resp.status_code in {401, 403}:
                return {
                    "provider": "gemini",
                    "model": self.model_name,
                    "available": False,
                    "status_code": resp.status_code,
                    "reason": f"Authentication/access denied (HTTP {resp.status_code})",
                }
            if resp.status_code == 404:
                return {
                    "provider": "gemini",
                    "model": self.model_name,
                    "available": False,
                    "status_code": 404,
                    "reason": f"Model '{self.model_name}' not found on Gemini API.",
                }
            if resp.status_code == 429:
                return {
                    "provider": "gemini",
                    "model": self.model_name,
                    "available": False,
                    "status_code": 429,
                    "reason": "Free-tier rate limit / quota exceeded (HTTP 429).",
                }
            if resp.status_code >= 400:
                return {
                    "provider": "gemini",
                    "model": self.model_name,
                    "available": False,
                    "status_code": resp.status_code,
                    "reason": f"Gemini API returned HTTP {resp.status_code}.",
                }
            meta = resp.json()
            methods = meta.get("supportedGenerationMethods") or []
            return {
                "provider": "gemini",
                "model": self.model_name,
                "available": True,
                "display_name": meta.get("displayName", self.model_name),
                "supports_generate_content": "generateContent" in methods,
                "input_token_limit": meta.get("inputTokenLimit"),
                "output_token_limit": meta.get("outputTokenLimit"),
            }
        except Exception as exc:
            return {
                "provider": "gemini",
                "model": self.model_name,
                "available": False,
                "reason": f"Network/timeout checking Gemini model availability: {type(exc).__name__}",
            }

    async def health_check(self) -> dict[str, Any]:
        if not self.api_key:
            return {"provider": "gemini", "model": self.model_name, "available": False, "reason": "API key unset"}
        try:
            _validate_free_gemini_model(self.model_name, self.allow_paid_models)
        except PaidModelBlockedError as exc:
            return {"provider": "gemini", "model": self.model_name, "available": False, "reason": str(exc)}
        return {"provider": "gemini", "model": self.model_name, "available": True}
