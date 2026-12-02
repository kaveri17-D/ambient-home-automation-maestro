"""Provider-agnostic Multilingual LLM adapters for Ziva Stage 3 Conversation."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.agents.maestro_graph import _deterministic_intent, _deterministic_plan
from app.core.config import get_settings

logger = logging.getLogger("ziva.llm")


@dataclass(slots=True)
class MultilingualLLMResult:
    reply_text: str
    intent: str
    proposed_actions: list[dict[str, Any]]
    provider: str
    used_remote_llm: bool
    target_language: str
    resolved_context: dict[str, Any] = field(default_factory=dict)


class BaseVoiceLLMAdapter(ABC):
    """Replaceable multilingual LLM interface (Gemini / HF / vLLM / Deterministic fallback)."""

    @abstractmethod
    async def generate_turn(
        self,
        *,
        user_utterance: str,
        normalized_utterance: str,
        response_language: str,
        code_switched: bool,
        rooms: list[dict[str, Any]],
        devices: list[dict[str, Any]],
        context_state: dict[str, Any],
        recent_turns: list[dict[str, str]],
        weather: dict[str, Any],
        resolved_context: dict[str, Any],
    ) -> MultilingualLLMResult:
        """Generate structured smart-home actions and natural multilingual reply."""


def _format_param_suffix(payload: dict[str, Any], lang: str) -> str:
    parts: list[str] = []
    if "brightness" in payload:
        parts.append(f"{payload['brightness']}%")
    if "target_temp" in payload:
        parts.append(f"{payload['target_temp']}°C")
    if "speed" in payload:
        parts.append(f"speed {payload['speed']}" if lang == "en-IN" else f"स्पीड {payload['speed']}")
    return f" ({', '.join(parts)})" if parts else ""


def _localize_reply(
    *,
    lang: str,
    intent: str,
    actions: list[dict[str, Any]],
    devices: list[dict[str, Any]],
    weather: dict[str, Any],
    rooms: list[dict[str, Any]],
) -> str:
    dev_map = {d["id"]: d["name"] for d in devices}
    if actions:
        first = actions[0]
        param_suffix = _format_param_suffix(dict(first.get("state_payload") or {}), lang)
        names = ", ".join(dev_map.get(int(a["device_id"]), f"Device #{a['device_id']}") for a in actions)
        all_on = all(bool(a.get("is_on", True)) for a in actions)
        all_off = all(not bool(a.get("is_on", True)) for a in actions)

        if lang == "mr-IN":
            state_mr = "चालू केले आहे" if all_on else "बंद केले आहे" if all_off else "अपडेट केले आहे"
            return f"हो, {names} {state_mr}{param_suffix}."
        if lang == "mr-en":
            state_mren = "on केले आहे" if all_on else "off केले आहे" if all_off else "update केले आहे"
            return f"Done! {names} {state_mren}{param_suffix}."
        if lang == "hi-IN":
            state_hi = "चालू कर दिया है" if all_on else "बंद कर दिया है" if all_off else "अपडेट कर दिया है"
            return f"ठीक है, {names} {state_hi}{param_suffix}।"
        if lang == "hi-en":
            state_hien = "on kar diya hai" if all_on else "off kar diya hai" if all_off else "update kar diya hai"
            return f"Sure! {names} {state_hien}{param_suffix}."
        if len(actions) == 1:
            return f"Done, {names} is now {'ON' if first.get('is_on') else 'OFF'}{param_suffix}."
        return f"Done, updated {names}{param_suffix}."

    if intent == "weather_query":
        temp = weather.get("temperature_c", 27.0)
        cond = weather.get("condition", "Clear")
        hum = weather.get("humidity_pct", 60)
        if lang in {"mr-IN", "mr-en"}:
            return f"आज बाहेर तापमान {temp}°C आणि आर्द्रता {hum}% आहे ({cond})."
        if lang == "hi-IN":
            return f"आज बाहर तापमान {temp}°C और नमी {hum}% है ({cond})।"
        if lang == "hi-en":
            return f"Aaj bahar temperature {temp}°C hai aur humidity {hum}% ({cond})."
        return f"Outside weather is {temp}°C with {hum}% humidity ({cond})."

    if intent == "status_query":
        active_cnt = sum(1 for d in devices if d.get("is_on"))
        if lang in {"mr-IN", "mr-en"}:
            return f"घरात सध्या {len(rooms)} खोल्या आणि {active_cnt} उपकरणे चालू आहेत."
        if lang in {"hi-IN", "hi-en"}:
            return f"घर में अभी {len(rooms)} कमरे और {active_cnt} स्मार्ट डिवाइस चालू हैं।"
        return f"Your home currently has {len(rooms)} rooms with {active_cnt} active devices."

    # General multilingual conversation fallback
    if lang == "mr-IN":
        return "मी झिवा आहे! तुम्ही दिवे, पंखा, एसी किंवा हवामानाबद्दल सांगू शकता."
    if lang == "mr-en":
        return "Me Ziva ahe! Tumhi lights, fan, AC kiva weather baddal sanga."
    if lang == "hi-IN":
        return "मैं ज़ीवा हूँ! आप लाइट, पंखा, एसी या मौसम के बारे में पूछ सकते हैं।"
    if lang == "hi-en":
        return "Main Ziva hoon! Aap lights, fan, AC ya weather ke baare mein bol sakte hain."
    return "I'm Ziva. Ask me to control lights, fans, AC, scenes, or check weather and home status."


class DeterministicMultilingualLLMAdapter(BaseVoiceLLMAdapter):
    """Offline-capable Stage 3 multilingual planner & localized reply generator."""

    def __init__(self, provider_name: str = "deterministic_multilingual") -> None:
        self.provider_name = provider_name

    async def generate_turn(
        self,
        *,
        user_utterance: str,
        normalized_utterance: str,
        response_language: str,
        code_switched: bool,
        rooms: list[dict[str, Any]],
        devices: list[dict[str, Any]],
        context_state: dict[str, Any],
        recent_turns: list[dict[str, str]],
        weather: dict[str, Any],
        resolved_context: dict[str, Any],
    ) -> MultilingualLLMResult:
        # Filter target devices if coreference resolved a specific device or room
        scoped_devices = devices
        resolved_dev_id = resolved_context.get("resolved_device_id")
        resolved_room_id = resolved_context.get("resolved_room_id")

        intent = _deterministic_intent(normalized_utterance)
        proposed_actions: list[dict[str, Any]] = []

        if resolved_dev_id is not None and intent in {"device_control", "status_query"}:
            lower = normalized_utterance.lower()
            target_on: bool | None = None
            if any(w in lower for w in ("turn off", "off", "band", "बंद")):
                target_on = False
            elif any(w in lower for w in ("turn on", "on", "chalu", "चालू")):
                target_on = True
            if target_on is not None:
                intent = "device_control"
                proposed_actions = [
                    {"device_id": int(resolved_dev_id), "is_on": target_on, "state_payload": {}}
                ]

        if not proposed_actions:
            if resolved_room_id is not None:
                room_devs = [d for d in devices if d["room_id"] == int(resolved_room_id)]
                if room_devs:
                    scoped_devices = room_devs
            proposed_actions, _ = _deterministic_plan(
                normalized_utterance, intent, rooms, scoped_devices
            )

        reply = _localize_reply(
            lang=response_language,
            intent=intent,
            actions=proposed_actions,
            devices=devices,
            weather=weather,
            rooms=rooms,
        )
        return MultilingualLLMResult(
            reply_text=reply,
            intent=intent,
            proposed_actions=proposed_actions,
            provider=self.provider_name,
            used_remote_llm=False,
            target_language=response_language,
            resolved_context=resolved_context,
        )


def _parse_llm_json(content: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class GeminiVoiceLLMAdapter(BaseVoiceLLMAdapter):
    """Gemini 2.5 Flash multilingual conversation adapter with deterministic fallback."""

    def __init__(self, api_key: str, model_name: str) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self._fallback = DeterministicMultilingualLLMAdapter("deterministic_fallback")

    async def generate_turn(
        self,
        *,
        user_utterance: str,
        normalized_utterance: str,
        response_language: str,
        code_switched: bool,
        rooms: list[dict[str, Any]],
        devices: list[dict[str, Any]],
        context_state: dict[str, Any],
        recent_turns: list[dict[str, str]],
        weather: dict[str, Any],
        resolved_context: dict[str, Any],
    ) -> MultilingualLLMResult:
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            from langchain_google_genai import ChatGoogleGenerativeAI

            llm = ChatGoogleGenerativeAI(
                model=self.model_name,
                google_api_key=self.api_key,
                temperature=0.2,
                max_retries=1,
            )
            sys_prompt = (
                "You are Ziva, an Indian multilingual smart-home voice assistant. "
                "Respond naturally in target_language (English, Hindi, Marathi, Hinglish, or Marathi-English). "
                "Output STRICT JSON: "
                '{"intent": "device_control|scene_plan|weather_query|status_query|general", '
                '"reply_text": "...", '
                '"actions": [{"device_id": int, "is_on": bool, "state_payload": {}}]}. '
                "Only propose device_id integers present in the devices list."
            )
            payload = {
                "user_utterance": user_utterance,
                "normalized_utterance": normalized_utterance,
                "target_language": response_language,
                "resolved_context": resolved_context,
                "recent_turns": recent_turns[-3:],
                "rooms": rooms,
                "devices": devices,
                "weather": weather,
            }
            resp = await llm.ainvoke(
                [SystemMessage(content=sys_prompt), HumanMessage(content=json.dumps(payload))]
            )
            parsed = _parse_llm_json(str(resp.content))
            if parsed and isinstance(parsed.get("reply_text"), str):
                raw_actions = parsed.get("actions")
                actions = raw_actions if isinstance(raw_actions, list) else []
                return MultilingualLLMResult(
                    reply_text=str(parsed["reply_text"]).strip(),
                    intent=str(parsed.get("intent", "general")),
                    proposed_actions=actions,
                    provider=f"gemini:{self.model_name}",
                    used_remote_llm=True,
                    target_language=response_language,
                    resolved_context=resolved_context,
                )
        except Exception as exc:
            logger.warning("GeminiVoiceLLMAdapter fallback triggered: %s", exc)

        return await self._fallback.generate_turn(
            user_utterance=user_utterance,
            normalized_utterance=normalized_utterance,
            response_language=response_language,
            code_switched=code_switched,
            rooms=rooms,
            devices=devices,
            context_state=context_state,
            recent_turns=recent_turns,
            weather=weather,
            resolved_context=resolved_context,
        )


class RemoteEndpointVoiceLLMAdapter(BaseVoiceLLMAdapter):
    """OpenAI-compatible / Hugging Face Router adapter for Qwen3 / Dhee-Qwen3-Indic."""

    def __init__(self, endpoint: str, model: str, bearer_token: str = "", provider: str = "endpoint") -> None:
        self.endpoint = endpoint
        self.model = model
        self.bearer_token = bearer_token
        self.provider = provider
        self._fallback = DeterministicMultilingualLLMAdapter("deterministic_fallback")

    async def generate_turn(
        self,
        *,
        user_utterance: str,
        normalized_utterance: str,
        response_language: str,
        code_switched: bool,
        rooms: list[dict[str, Any]],
        devices: list[dict[str, Any]],
        context_state: dict[str, Any],
        recent_turns: list[dict[str, str]],
        weather: dict[str, Any],
        resolved_context: dict[str, Any],
    ) -> MultilingualLLMResult:
        headers = {"Authorization": f"Bearer {self.bearer_token}"} if self.bearer_token else {}
        body = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are Ziva, an Indian multilingual smart home assistant. Reply strictly in JSON: "
                        '{"intent":"...","reply_text":"...","actions":[{"device_id":int,"is_on":bool,"state_payload":{}}]}. '
                        f"Respond naturally in {response_language}."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "utterance": user_utterance,
                            "normalized": normalized_utterance,
                            "resolved_context": resolved_context,
                            "recent_turns": recent_turns[-3:],
                            "rooms": rooms,
                            "devices": devices,
                            "weather": weather,
                        }
                    ),
                },
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(self.endpoint, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = _parse_llm_json(str(content))
                if parsed and isinstance(parsed.get("reply_text"), str):
                    raw_actions = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
                    actions: list[dict[str, Any]] = []
                    for act in raw_actions:
                        if isinstance(act, dict) and "device_id" in act:
                            try:
                                actions.append(
                                    {
                                        "device_id": int(act["device_id"]),
                                        "is_on": bool(act.get("is_on", True)),
                                        "state_payload": dict(act.get("state_payload") or {}),
                                    }
                                )
                            except (TypeError, ValueError):
                                continue
                    return MultilingualLLMResult(
                        reply_text=str(parsed["reply_text"]).strip(),
                        intent=str(parsed.get("intent", "general")),
                        proposed_actions=actions,
                        provider=f"{self.provider}:{self.model}",
                        used_remote_llm=True,
                        target_language=response_language,
                        resolved_context=resolved_context,
                    )
        except Exception as exc:
            logger.warning("Remote LLM (%s) fallback triggered: %s", self.provider, exc)

        return await self._fallback.generate_turn(
            user_utterance=user_utterance,
            normalized_utterance=normalized_utterance,
            response_language=response_language,
            code_switched=code_switched,
            rooms=rooms,
            devices=devices,
            context_state=context_state,
            recent_turns=recent_turns,
            weather=weather,
            resolved_context=resolved_context,
        )


def get_voice_llm_adapter() -> BaseVoiceLLMAdapter:
    settings = get_settings()
    mode = settings.VOICE_LLM_PROVIDER

    if mode == "fallback":
        return DeterministicMultilingualLLMAdapter()
    if mode == "endpoint" and settings.VOICE_LLM_ENDPOINT.strip():
        return RemoteEndpointVoiceLLMAdapter(
            endpoint=settings.VOICE_LLM_ENDPOINT.strip(),
            model=settings.VOICE_LLM_MODEL,
            bearer_token=settings.HF_TOKEN.strip(),
            provider="endpoint",
        )
    if mode == "gemini" and settings.gemini_configured:
        return GeminiVoiceLLMAdapter(settings.GEMINI_API_KEY.strip(), settings.GEMINI_FLASH_MODEL)
    if mode == "huggingface_http" and settings.HF_TOKEN.strip():
        return RemoteEndpointVoiceLLMAdapter(
            endpoint="https://router.huggingface.co/v1/chat/completions",
            model=settings.VOICE_LLM_MODEL,
            bearer_token=settings.HF_TOKEN.strip(),
            provider="huggingface_http",
        )

    # Auto selection priority: dedicated endpoint -> Gemini -> HF Router -> local deterministic
    if settings.VOICE_LLM_ENDPOINT.strip():
        return RemoteEndpointVoiceLLMAdapter(
            endpoint=settings.VOICE_LLM_ENDPOINT.strip(),
            model=settings.VOICE_LLM_MODEL,
            bearer_token=settings.HF_TOKEN.strip(),
            provider="endpoint",
        )
    if settings.gemini_configured:
        return GeminiVoiceLLMAdapter(settings.GEMINI_API_KEY.strip(), settings.GEMINI_FLASH_MODEL)
    if settings.HF_TOKEN.strip():
        return RemoteEndpointVoiceLLMAdapter(
            endpoint="https://router.huggingface.co/v1/chat/completions",
            model=settings.VOICE_LLM_MODEL,
            bearer_token=settings.HF_TOKEN.strip(),
            provider="huggingface_http",
        )
    return DeterministicMultilingualLLMAdapter()
