"""Base provider abstraction and explicit error hierarchy for Ziva AI Brain."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

from app.ai.schemas import LLMMessage, LLMProviderResult


class ProviderError(Exception):
    """Base error raised by LLM providers without leaking secrets."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable


class QuotaExhaustedError(ProviderError):
    """Raised when provider free-tier quota or application daily limit is reached."""

    def __init__(self, message: str, *, provider: str, status_code: int | None = 429) -> None:
        super().__init__(message, provider=provider, status_code=status_code, retryable=False)


class PaidModelBlockedError(ProviderError):
    """Raised when an operation attempts to use a paid model under free-tier policy."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(message, provider=provider, status_code=403, retryable=False)


class ProviderUnavailableError(ProviderError):
    """Raised when a provider is disabled, unconfigured, offline, or fails authentication."""


class BaseAIProvider(ABC):
    """Abstract interface implemented by Gemini, OpenRouter, Ollama, and Deterministic providers."""

    provider_name: str = "base"
    model_name: str = "unknown"

    @abstractmethod
    async def generate_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> LLMProviderResult:
        """Execute a chat completion turn with structured tool declarations."""

    async def stream_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> AsyncIterator[str]:
        """Yield incremental text chunks when streaming is supported."""
        result = await self.generate_with_tools(
            messages=messages,
            tools=tools,
            timeout_seconds=timeout_seconds,
            temperature=temperature,
        )
        if result.reply_text:
            yield result.reply_text

    async def health_check(self) -> dict[str, Any]:
        """Return safe diagnostic status without exposing API keys or private endpoints."""
        return {
            "provider": self.provider_name,
            "model": self.model_name,
            "available": True,
        }
