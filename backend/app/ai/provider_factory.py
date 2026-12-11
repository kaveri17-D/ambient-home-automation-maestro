"""Multi-provider orchestration, free-tier enforcement, and fallback routing."""

from __future__ import annotations

import logging
from typing import Any

from app.ai.base import (
    BaseAIProvider,
    PaidModelBlockedError,
    ProviderError,
    ProviderUnavailableError,
    QuotaExhaustedError,
)
from app.ai.providers import (
    DeterministicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenRouterProvider,
)
from app.ai.schemas import LLMMessage, LLMProviderResult
from app.ai.usage_tracker import usage_tracker
from app.core.config import Settings, get_settings

logger = logging.getLogger("ziva.ai.factory")


class ProviderManager:
    """Manages provider instantiation, free-tier policy guards, daily budget, and failover."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_provider(self, name: str) -> BaseAIProvider | None:
        s = self.settings
        if name == "gemini":
            if not s.gemini_configured:
                return None
            return GeminiProvider(
                api_key=s.GEMINI_API_KEY,
                model_name=s.effective_gemini_model,
                allow_paid_models=s.AI_ALLOW_PAID_MODELS,
            )
        if name == "openrouter":
            if not s.openrouter_configured:
                return None
            return OpenRouterProvider(
                api_key=s.OPENROUTER_API_KEY,
                model_name=s.OPENROUTER_MODEL,
                allow_paid_models=s.AI_ALLOW_PAID_MODELS,
            )
        if name == "ollama":
            if not s.ollama_configured:
                return None
            return OllamaProvider(
                base_url=s.OLLAMA_BASE_URL,
                model_name=s.OLLAMA_MODEL,
                is_serverless=s.is_vercel,
                num_ctx=s.OLLAMA_NUM_CTX,
                think_level=s.OLLAMA_THINK_LEVEL,
            )
        if name == "deterministic":
            return DeterministicProvider()
        return None

    def get_ordered_provider_names(self, *, operating_mode: str = "hybrid") -> list[str]:
        s = self.settings
        if s.VOICE_LLM_PROVIDER == "fallback":
            return ["deterministic"]

        if operating_mode == "local":
            candidates = [s.AI_LOCAL_PROVIDER, "deterministic"]
        elif operating_mode == "cloud":
            candidates = ["gemini", "openrouter", "deterministic"]
        else:
            # Hybrid mode
            if s.AI_PRIMARY_PROVIDER == "ollama":
                candidates = ["ollama"]
                if s.AI_CLOUD_FALLBACK_ENABLED:
                    candidates.extend(["gemini", "openrouter"])
                candidates.append("deterministic")
            else:
                candidates = [
                    s.AI_PRIMARY_PROVIDER,
                    s.AI_FALLBACK_PROVIDER,
                    s.AI_LOCAL_PROVIDER,
                    "deterministic",
                ]
            if s.VOICE_LLM_PROVIDER == "gemini" and operating_mode != "local" and "gemini" in candidates:
                candidates = ["gemini", *[c for c in candidates if c != "gemini"]]

        ordered: list[str] = []
        for item in candidates:
            if item not in ordered:
                ordered.append(item)
        if "deterministic" not in ordered:
            ordered.append("deterministic")
        return ordered

    def get_llm_candidates(self, *, operating_mode: str = "hybrid") -> list[BaseAIProvider]:
        """Return configured non-deterministic LLM providers in priority order."""
        providers: list[BaseAIProvider] = []
        for name in self.get_ordered_provider_names(operating_mode=operating_mode):
            if name == "deterministic":
                continue
            prov = self.build_provider(name)
            if prov is not None:
                providers.append(prov)
        return providers

    async def call_first_available_llm(
        self,
        *,
        user_id: int,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        operating_mode: str = "hybrid",
        temperature: float = 0.25,
    ) -> tuple[LLMProviderResult | None, list[dict[str, str]]]:
        """Try active LLM providers in priority order; returns `(result, skipped_reasons)`."""
        s = self.settings
        candidates = self.get_llm_candidates(operating_mode=operating_mode)
        errors: list[dict[str, str]] = []

        for prov in candidates:
            allowed, limit_reason = usage_tracker.can_use_provider(
                prov.provider_name,
                user_id=user_id,
                daily_limit=s.AI_DAILY_REQUEST_LIMIT,
            )
            if not allowed:
                errors.append({"provider": prov.provider_name, "reason": limit_reason or "budget_limit"})
                continue

            try:
                req_timeout = (
                    s.OLLAMA_TIMEOUT_SECONDS
                    if prov.provider_name == "ollama"
                    else s.AI_REQUEST_TIMEOUT_SECONDS
                )
                result = await prov.generate_with_tools(
                    messages=messages,
                    tools=tools,
                    timeout_seconds=req_timeout,
                    temperature=temperature,
                )
                usage_tracker.mark_success(
                    provider=prov.provider_name,
                    model=prov.model_name,
                    user_id=user_id,
                    latency_ms=result.latency_ms,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                )
                return result, errors
            except QuotaExhaustedError as exc:
                logger.warning("Provider %s quota exhausted: %s", prov.provider_name, exc)
                usage_tracker.mark_error(
                    provider=prov.provider_name,
                    reason=str(exc),
                    quota_exhausted=True,
                )
                errors.append({"provider": prov.provider_name, "reason": str(exc)})
            except PaidModelBlockedError as exc:
                logger.warning("Paid model blocked on %s: %s", prov.provider_name, exc)
                usage_tracker.mark_error(provider=prov.provider_name, reason=str(exc))
                errors.append({"provider": prov.provider_name, "reason": str(exc)})
            except (ProviderUnavailableError, ProviderError) as exc:
                logger.warning("Provider %s failed, trying next fallback: %s", prov.provider_name, exc)
                usage_tracker.mark_error(provider=prov.provider_name, reason=str(exc))
                errors.append({"provider": prov.provider_name, "reason": str(exc)})
            except Exception as exc:  # pragma: no cover - defensive guard
                logger.warning("Unexpected provider error on %s: %s", prov.provider_name, type(exc).__name__)
                usage_tracker.mark_error(provider=prov.provider_name, reason=type(exc).__name__)
                errors.append({"provider": prov.provider_name, "reason": type(exc).__name__})

        return None, errors

    async def get_status_report(self) -> dict[str, Any]:
        """Return non-secret provider readiness & free-tier usage snapshot."""
        s = self.settings
        checks: dict[str, Any] = {}
        for name in ("gemini", "openrouter", "ollama", "deterministic"):
            prov = self.build_provider(name)
            if prov is None:
                checks[name] = {
                    "provider": name,
                    "configured": False,
                    "available": False,
                }
            else:
                res = await prov.health_check()
                checks[name] = {"configured": True, **res}

        return {
            "primary_provider": s.AI_PRIMARY_PROVIDER,
            "fallback_provider": s.AI_FALLBACK_PROVIDER,
            "local_provider": s.AI_LOCAL_PROVIDER,
            "local_model": s.OLLAMA_MODEL,
            "cloud_model": s.effective_gemini_model,
            "cloud_fallback_enabled": s.AI_CLOUD_FALLBACK_ENABLED,
            "allow_paid_models": s.AI_ALLOW_PAID_MODELS,
            "request_timeout_seconds": s.AI_REQUEST_TIMEOUT_SECONDS,
            "ollama_timeout_seconds": s.OLLAMA_TIMEOUT_SECONDS,
            "providers": checks,
            "usage": usage_tracker.get_snapshot(s.AI_DAILY_REQUEST_LIMIT),
        }


def get_provider_manager() -> ProviderManager:
    return ProviderManager(get_settings())
