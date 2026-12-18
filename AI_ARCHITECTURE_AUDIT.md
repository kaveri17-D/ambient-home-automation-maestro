# Ziva AI Architecture Audit

## 1. Architecture Overview
- **Orchestration & Agents:** [maestro_graph.py](file:///home/system/Desktop/AMBIENT/backend/app/agents/maestro_graph.py) (8-agent LangGraph workflow with bounded steps), [conversation_engine.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/conversation_engine.py) (unified turn processor for `/api/v1/ai/chat`, `/api/v1/voice/chat`, and `/ws/voice`).
- **Providers:** [gemini.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/gemini.py) (`gemini-3.5-flash-lite`), [ollama.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/ollama.py) (`qwen3:4b-instruct`), [openrouter.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/openrouter.py), and [deterministic.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/deterministic.py).
- **Tool Pipeline:** [tool_registry.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/tool_registry.py) (40 Pydantic-validated tools + `select_tools_for_turn` compact router) → [tool_executor.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/tool_executor.py) (ownership + capability + safety-confirmation enforcement).
- **Multilingual NLP & Deterministic Router:** [detector.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/language_detection/detector.py) + [router.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/tool_router/router.py).

## 2. Improvements Implemented in This Sprint
- Added curtain open/close (`position: 0/100`), floor-based room scoping (`downstairs`/`upstairs`), future-schedule/reminder guard (`after 30 minutes`, `aadhe ghante baad`, `remind me`, `11 pm`, `मिनट बाद`), unsupported device guard (`TV`, `fridge`, `washing machine`), and `last_device_id` pronoun resolution (`it`, `that`, `isko`) in [router.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/tool_router/router.py).
- Expanded Devanagari/Romanized normalization (`पंखे`, `स्पीड`, `हॉलमधली`, `हॉलमधला`, `hall`, `kholo`, `फ्रंट डोर`, `अनलॉक`, `चालू करो`, `पर्दे/पडदे`) in [detector.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/language_detection/detector.py).
- Fixed non-smart-home fallback intent classification in [deterministic.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/deterministic.py) so out-of-domain prompts return `intent="fallback"` instead of `status_query`.
