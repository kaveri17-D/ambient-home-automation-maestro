"""Deterministic local fallback provider preserving Stage 3 & Stage 4 behavior."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.ai.base import BaseAIProvider
from app.ai.schemas import LLMMessage, LLMProviderResult
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Device, Room
from app.voice.llm.llm_adapter import DeterministicMultilingualLLMAdapter, _localize_reply
from app.voice.tool_router.router import _localized_msg, route_smart_home_tools


class DeterministicProvider(BaseAIProvider):
    """Rule-based multilingual smart-home fallback; never masquerades as an LLM."""

    provider_name = "deterministic"
    model_name = "deterministic_multilingual"

    async def generate_with_tools(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        temperature: float = 0.25,
    ) -> LLMProviderResult:
        # Used only if invoked via BaseAIProvider directly without DB context.
        last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return LLMProviderResult(
            reply_text=(
                "I'm running in deterministic fallback mode. Ask me to control rooms/devices, "
                "check sensors, run scenes, or check weather."
                if last_user
                else "Ready."
            ),
            tool_calls=[],
            provider="deterministic",
            model="deterministic_multilingual",
            used_remote_llm=False,
        )

    async def execute_deterministic_turn(
        self,
        db: Session,
        *,
        user_id: int,
        raw_utterance: str,
        normalized_utterance: str,
        response_language: str,
        code_switched: bool,
        rooms: list[Room],
        devices: list[Device],
        context_state: dict[str, Any],
        resolved_context: dict[str, Any],
        recent_turns: list[dict[str, str]],
        weather: dict[str, Any],
    ) -> dict[str, Any]:
        """Run Stage 4 smart-home tool router + Stage 3 deterministic multilingual planner."""
        rooms_snap = [
            {
                "id": r.id,
                "name": r.name,
                "is_occupied": r.is_occupied,
                "target_temp": r.target_temperature,
            }
            for r in rooms
        ]
        devices_snap = [
            {
                "id": d.id,
                "room_id": d.room_id,
                "name": d.name,
                "device_type": d.device_type,
                "is_on": d.is_on,
                "is_online": d.is_online,
                "state_payload": d.state_payload,
            }
            for d in devices
        ]

        tool_outcome = await route_smart_home_tools(
            db,
            user_id=user_id,
            raw_utterance=raw_utterance,
            normalized_utterance=normalized_utterance,
            response_language=response_language,
            context_state=context_state,
            resolved_context=resolved_context,
            rooms=rooms,
            devices=devices,
            mqtt_publisher=mqtt_bridge,
        )

        if tool_outcome.handled:
            if tool_outcome.reply_override is not None:
                reply_text = tool_outcome.reply_override
            else:
                reply_text = _localize_reply(
                    lang=response_language,
                    intent=tool_outcome.intent,
                    actions=tool_outcome.proposed_actions,
                    devices=devices_snap,
                    weather=weather,
                    rooms=rooms_snap,
                )
            return {
                "reply_text": reply_text,
                "intent": tool_outcome.intent,
                "proposed_actions": tool_outcome.proposed_actions,
                "resolved_context": dict(tool_outcome.resolved_context),
                "provider_label": "ziva_tool_router",
                "model_label": "deterministic_tool_router",
                "used_remote_llm": False,
                "pending_confirmation": tool_outcome.pending_confirmation,
                "clear_pending_confirmation": tool_outcome.clear_pending_confirmation,
                "pending_clarification": tool_outcome.pending_clarification,
                "clear_pending_clarification": tool_outcome.clear_pending_clarification,
            }

        fallback_res = await DeterministicMultilingualLLMAdapter("deterministic_multilingual").generate_turn(
            user_utterance=raw_utterance,
            normalized_utterance=normalized_utterance,
            response_language=response_language,
            code_switched=code_switched,
            rooms=rooms_snap,
            devices=devices_snap,
            context_state=context_state,
            recent_turns=recent_turns,
            weather=weather,
            resolved_context=resolved_context,
        )
        intent_out = fallback_res.intent
        reply_out = fallback_res.reply_text
        norm_low = normalized_utterance.lower()
        if (
            intent_out == "status_query"
            and not fallback_res.proposed_actions
            and not any(
                w in norm_low
                for w in (
                    "status", "room", "device", "light", "fan", "ac", "sensor", "temp",
                    "home", "active", "online", "offline", "weather", "rain", "which",
                    "how many", "क्या", "कितने", "कोणते",
                )
            )
        ):
            intent_out = "fallback"
            reply_out = _localized_msg(
                response_language,
                en="I'm Ziva, your smart-home assistant. That request isn't a supported smart-home action — try controlling a room/device, checking sensors, or setting a reminder.",
                hi="मैं ज़ीवा हूँ, आपकी स्मार्ट-होम सहायक। यह अनुरोध स्मार्ट-होम कार्य नहीं है — कृपया डिवाइस, सेंसर या रिमाइंडर से जुड़ा आदेश दें।",
                mr="मी झिवा आहे, तुमची स्मार्ट-होम सहाय्यक. ही विनंती स्मार्ट-होम कृती नाही — कृपया डिव्हाइस, सेन्सर किंवा आठवण संबंधित आज्ञा द्या.",
            )
        return {
            "reply_text": reply_out,
            "intent": intent_out,
            "proposed_actions": fallback_res.proposed_actions,
            "resolved_context": dict(fallback_res.resolved_context),
            "provider_label": fallback_res.provider,
            "model_label": "deterministic_multilingual",
            "used_remote_llm": False,
            "pending_confirmation": None,
            "clear_pending_confirmation": False,
            "pending_clarification": None,
            "clear_pending_clarification": False,
        }
