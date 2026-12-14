"""Free-tier request budget, token usage, latency, and quota exhaustion tracker."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from app.ai.context_manager import redact_sensitive_text
from app.core.logging import get_correlation_id

_telemetry_log = logging.getLogger("ziva.ai.telemetry")


def _today_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


class AIUsageTracker:
    """In-process safe usage & cost guard tracker with UTC daily rollover."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._day = _today_utc()
            self._requests_by_provider: dict[str, int] = defaultdict(int)
            self._requests_by_user: dict[int, int] = defaultdict(int)
            self._prompt_tokens_by_provider: dict[str, int] = defaultdict(int)
            self._completion_tokens_by_provider: dict[str, int] = defaultdict(int)
            self._errors_by_provider: dict[str, int] = defaultdict(int)
            self._last_error_by_provider: dict[str, str] = {}
            self._quota_cooldown_until: dict[str, float] = {}
            self._latency_totals_ms: dict[str, int] = defaultdict(int)
            self._latency_counts: dict[str, int] = defaultdict(int)
            self._last_provider: str | None = None
            self._last_model: str | None = None
        try:
            from app.ai.provider_factory import reset_provider_breakers

            reset_provider_breakers()
        except Exception:
            pass

    def _rollover_if_needed(self) -> None:
        today = _today_utc()
        if today != self._day:
            self._day = today
            self._requests_by_provider.clear()
            self._requests_by_user.clear()
            self._prompt_tokens_by_provider.clear()
            self._completion_tokens_by_provider.clear()
            self._errors_by_provider.clear()
            self._last_error_by_provider.clear()
            self._quota_cooldown_until.clear()
            self._latency_totals_ms.clear()
            self._latency_counts.clear()

    def can_use_provider(
        self,
        provider: str,
        *,
        user_id: int,
        daily_limit: int,
    ) -> tuple[bool, str | None]:
        with self._lock:
            self._rollover_if_needed()
            if provider == "deterministic":
                return True, None
            cooldown = self._quota_cooldown_until.get(provider, 0.0)
            if cooldown > time.monotonic():
                return False, f"{provider} free-tier quota cooldown active."
            total_remote_today = sum(
                cnt for prov, cnt in self._requests_by_provider.items() if prov != "deterministic"
            )
            if total_remote_today >= daily_limit:
                return False, f"Daily AI request budget reached ({daily_limit}/day)."
            # Cap single-user share in multi-tenant free tier if needed; still bounded by daily_limit
            if self._requests_by_user.get(user_id, 0) >= daily_limit:
                return False, f"User daily AI request limit reached ({daily_limit}/day)."
            return True, None

    def mark_success(
        self,
        *,
        provider: str,
        model: str,
        user_id: int,
        latency_ms: int,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        with self._lock:
            self._rollover_if_needed()
            self._requests_by_provider[provider] += 1
            if provider != "deterministic":
                self._requests_by_user[user_id] += 1
            self._prompt_tokens_by_provider[provider] += max(0, int(prompt_tokens))
            self._completion_tokens_by_provider[provider] += max(0, int(completion_tokens))
            self._latency_totals_ms[provider] += max(0, int(latency_ms))
            self._latency_counts[provider] += 1
            self._last_provider = provider
            self._last_model = model
        _telemetry_log.info(
            json.dumps(
                {
                    "event": "ai_success",
                    "correlation_id": get_correlation_id(),
                    "provider": provider,
                    "model": model,
                    "latency_ms": latency_ms,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                }
            )
        )

    def mark_error(
        self,
        *,
        provider: str,
        reason: str,
        quota_exhausted: bool = False,
        cooldown_seconds: float = 300.0,
    ) -> None:
        with self._lock:
            self._rollover_if_needed()
            self._errors_by_provider[provider] += 1
            self._last_error_by_provider[provider] = redact_sensitive_text(reason)[:240]
            if quota_exhausted:
                self._quota_cooldown_until[provider] = time.monotonic() + cooldown_seconds

    def get_snapshot(self, daily_limit: int) -> dict[str, Any]:
        with self._lock:
            self._rollover_if_needed()
            now = time.monotonic()
            total_remote_today = sum(
                cnt for prov, cnt in self._requests_by_provider.items() if prov != "deterministic"
            )
            avg_latency = {
                prov: round(self._latency_totals_ms[prov] / self._latency_counts[prov], 1)
                for prov in self._latency_counts
                if self._latency_counts[prov] > 0
            }
            return {
                "date_utc": self._day,
                "daily_request_limit": daily_limit,
                "remote_requests_today": total_remote_today,
                "remaining_budget_today": max(0, daily_limit - total_remote_today),
                "requests_by_provider": dict(self._requests_by_provider),
                "prompt_tokens_by_provider": dict(self._prompt_tokens_by_provider),
                "completion_tokens_by_provider": dict(self._completion_tokens_by_provider),
                "errors_by_provider": dict(self._errors_by_provider),
                "last_errors": dict(self._last_error_by_provider),
                "quota_exhausted_providers": [
                    prov for prov, ts in self._quota_cooldown_until.items() if ts > now
                ],
                "avg_latency_ms": avg_latency,
                "last_provider": self._last_provider,
                "last_model": self._last_model,
            }


usage_tracker = AIUsageTracker()
