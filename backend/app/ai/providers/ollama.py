"""Local Ollama provider for offline / local GPU & CPU inference (Qwen3-4B)."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.base import BaseAIProvider, ProviderUnavailableError
from app.ai.schemas import LLMMessage, LLMProviderResult, ToolCallSpec


def _is_private_local_url(base_url: str) -> bool:
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", "ollama", "host.docker.internal"}


def _clean_qwen_text(raw_text: str) -> str:
    """Strip Qwen3 `<think>...</think>` reasoning blocks so internal thoughts are never spoken."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL)
    # Handle truncated unclosed <think> tag safely
    cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<tool_call>.*?</tool_call>", "", cleaned, flags=re.DOTALL)
    return cleaned.strip()


def _extract_fallback_tool_calls(raw_text: str) -> list[ToolCallSpec]:
    """Recover Qwen XML `<tool_call>{...}</tool_call>` payloads if structured tool_calls are empty."""
    extracted: list[ToolCallSpec] = []
    for idx, match in enumerate(re.finditer(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", raw_text, flags=re.DOTALL)):
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and parsed.get("name"):
            args = parsed.get("arguments")
            extracted.append(
                ToolCallSpec(
                    id=f"ollama_xml_{idx}_{uuid.uuid4().hex[:8]}",
                    name=str(parsed["name"]),
                    arguments=dict(args) if isinstance(args, dict) else {},
                )
            )
    return extracted


class OllamaProvider(BaseAIProvider):
    """Local Ollama provider (`http://localhost:11434`, disabled cleanly on serverless)."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model_name: str = "qwen3:4b",
        is_serverless: bool = False,
        num_ctx: int = 8192,
        think_level: str = "low",
        num_predict: int = 1024,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.model_name = model_name.strip() or "qwen3:4b"
        self.is_serverless = is_serverless
        self.num_ctx = max(1024, int(num_ctx))
        self.think_level = think_level
        self.num_predict = max(128, int(num_predict))

    def _validate_ready(self) -> None:
        if self.is_serverless:
            raise ProviderUnavailableError(
                "Local Ollama is unavailable in serverless deployment.",
                provider="ollama",
            )
        if not self.base_url or not _is_private_local_url(self.base_url):
            raise ProviderUnavailableError(
                "Ollama base URL must remain strictly local/private.",
                provider="ollama",
            )

    def _build_ollama_messages(self, messages: list[LLMMessage]) -> list[dict[str, Any]]:
        ollama_msgs: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "tool":
                ollama_msgs.append({"role": "tool", "content": msg.content or "{}"})
            else:
                item: dict[str, Any] = {"role": msg.role, "content": msg.content}
                if msg.role == "assistant" and msg.tool_calls:
                    item["tool_calls"] = [
                        {"function": {"name": tc.name, "arguments": tc.arguments}}
                        for tc in msg.tool_calls
                    ]
                ollama_msgs.append(item)
        return ollama_msgs

    async def health_check(self) -> dict[str, Any]:
        if self.is_serverless:
            return {
                "provider": "ollama",
                "model": self.model_name,
                "available": False,
                "reason": "Disabled on serverless runtime",
            }
        if not self.base_url or not _is_private_local_url(self.base_url):
            return {
                "provider": "ollama",
                "model": self.model_name,
                "available": False,
                "reason": "Invalid non-local Ollama URL",
            }
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
            if resp.status_code != 200:
                return {
                    "provider": "ollama",
                    "model": self.model_name,
                    "available": False,
                    "reason": f"HTTP {resp.status_code}",
                }
            models = [str(m.get("name", "")) for m in resp.json().get("models", [])]
            has_model = any(
                m == self.model_name or m.startswith(f"{self.model_name}:") or self.model_name in m
                for m in models
            )
            return {
                "provider": "ollama",
                "model": self.model_name,
                "available": True,
                "model_pulled": has_model,
                "installed_models": models,
            }
        except Exception:
            return {
                "provider": "ollama",
                "model": self.model_name,
                "available": False,
                "reason": "Local Ollama daemon not reachable",
            }

    async def generate_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> LLMProviderResult:
        self._validate_ready()
        body: dict[str, Any] = {
            "model": self.model_name,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            },
            "messages": self._build_ollama_messages(messages),
        }
        if "instruct" not in self.model_name.lower():
            body["think"] = False if self.think_level == "off" else self.think_level
        if tools:
            body["tools"] = tools

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
            if resp.status_code == 400 and "think" in body:
                # Retry once cleanly without `think` parameter if model/version doesn't accept it
                body.pop("think", None)
                async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                    resp = await client.post(f"{self.base_url}/api/chat", json=body)
            if resp.status_code >= 400:
                raise ProviderUnavailableError(
                    f"Ollama returned HTTP {resp.status_code}.",
                    provider="ollama",
                    status_code=resp.status_code,
                )
            data = resp.json()
        except ProviderUnavailableError:
            raise
        except Exception as exc:
            raise ProviderUnavailableError(
                f"Local Ollama unavailable: {type(exc).__name__}",
                provider="ollama",
            ) from exc

        msg_out = data.get("message") or {}
        raw_content = str(msg_out.get("content") or "")
        reply_text = _clean_qwen_text(raw_content)

        tool_calls: list[ToolCallSpec] = []
        for idx, tc in enumerate(msg_out.get("tool_calls") or []):
            fn = tc.get("function") if isinstance(tc, dict) else None
            if not isinstance(fn, dict):
                continue
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(
                ToolCallSpec(
                    id=f"ollama_tc_{idx}_{uuid.uuid4().hex[:8]}",
                    name=str(fn.get("name") or ""),
                    arguments=dict(args) if isinstance(args, dict) else {},
                )
            )
        if not tool_calls and "<tool_call>" in raw_content:
            tool_calls = _extract_fallback_tool_calls(raw_content)

        if not reply_text and not tool_calls:
            raise ProviderUnavailableError(
                "Ollama returned empty output (thinking budget exhausted or truncated).",
                provider="ollama",
                status_code=502,
            )

        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        completion_tokens = int(data.get("eval_count") or 0)
        eval_ns = int(data.get("eval_duration") or 0)
        load_ns = int(data.get("load_duration") or 0)
        prompt_eval_ns = int(data.get("prompt_eval_duration") or 0)
        total_ns = int(data.get("total_duration") or 0)
        tps = round(completion_tokens / (eval_ns / 1e9), 2) if eval_ns > 0 and completion_tokens > 0 else 0.0

        return LLMProviderResult(
            reply_text=reply_text,
            tool_calls=tool_calls,
            provider="ollama",
            model=self.model_name,
            used_remote_llm=False,
            finish_reason="tool_calls" if tool_calls else "stop",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            latency_ms=int((time.perf_counter() - t0) * 1000),
            raw_metadata={
                "model_load_ms": round(load_ns / 1e6, 2),
                "prompt_eval_ms": round(prompt_eval_ns / 1e6, 2),
                "eval_ms": round(eval_ns / 1e6, 2),
                "total_duration_ms": round(total_ns / 1e6, 2),
                "tokens_per_second": tps,
            },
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
        body: dict[str, Any] = {
            "model": self.model_name,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            },
            "messages": self._build_ollama_messages(messages),
        }
        if "instruct" not in self.model_name.lower():
            body["think"] = False if self.think_level == "off" else self.think_level
        if tools:
            body["tools"] = tools

        in_think = False
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=body) as resp:
                if resp.status_code >= 400:
                    raise ProviderUnavailableError(
                        f"Ollama streaming error (HTTP {resp.status_code}).",
                        provider="ollama",
                        status_code=resp.status_code,
                    )
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    token = str((chunk.get("message") or {}).get("content") or "")
                    if not token:
                        continue
                    if "<think>" in token:
                        in_think = True
                        token = token.split("<think>", 1)[0]
                    if in_think:
                        if "</think>" in token:
                            in_think = False
                            token = token.split("</think>", 1)[1]
                        else:
                            continue
                    if token:
                        yield token
