"""Pydantic schemas and internal contracts for Stage 5 Ziva AI Brain."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolCallSpec(BaseModel):
    """Normalized function/tool call emitted by any LLM provider."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionResult(BaseModel):
    """Verified outcome returned to the LLM after backend tool execution."""

    tool_call_id: str
    name: str
    status: Literal["ok", "error", "confirmation_required", "clarification_required", "blocked"]
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    actions_executed: list[dict[str, Any]] = Field(default_factory=list)


class LLMMessage(BaseModel):
    """Provider-neutral conversation message used inside multi-turn tool loops."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCallSpec] = Field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None


class LLMProviderResult(BaseModel):
    """Structured response returned by an AI provider adapter."""

    reply_text: str = ""
    tool_calls: list[ToolCallSpec] = Field(default_factory=list)
    provider: str
    model: str
    used_remote_llm: bool
    finish_reason: str = "stop"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0
    streamed: bool = False
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class AIChatRequest(BaseModel):
    """Stage 5 conversational AI endpoint payload."""

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)
    language: str | None = Field(default=None, max_length=24)
    context_ref: str | None = Field(default=None, max_length=120)
    include_tts: bool = True


class AIChatResponse(BaseModel):
    """Stage 5 conversational AI endpoint response."""

    response_text: str
    detected_language: str
    response_language: str
    code_switched: bool = False
    provider_used: str
    model_used: str
    used_remote_llm: bool
    intent: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    tool_execution_results: list[dict[str, Any]] = Field(default_factory=list)
    actions_executed: list[dict[str, Any]] = Field(default_factory=list)
    clarification_required: bool = False
    confirmation_required: bool = False
    session_id: str
    turn_id: int
    latency_ms: int
    tts_provider: str = "none"
    tts_audio_base64: str | None = None
    tts_mime_type: str | None = None
    created_at: datetime
