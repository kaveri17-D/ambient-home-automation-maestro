# Contextual Memory Audit

## 1. Capabilities Verified
- **Short-Term & Cross-Turn Coreference:** `last_device_id`, `last_device_name`, `last_room_id`, and `recent_turns` resolve `"it"`, `"that"`, `"isko"`, and room carry-over (`30/30` in `contextual_30` of `nlp_300_benchmark.py`, plus `test_multiturn_language_switching_and_coreference`).
- **Long-Term Durable Memory CRUD:** `save_memory`, `get_memories`, `update_memory` (by `memory_id` OR `memory_key`), and `delete_memory` in [tool_executor.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/tool_executor.py) & [memory_service.py](file:///home/system/Desktop/AMBIENT/backend/app/services/memory_service.py).
- **Ambiguity Guardrail:** Multi-room device ambiguity triggers `clarification_required` (`25/25` in `ambiguous_25`) instead of guessing an arbitrary device.
- **Multi-User Isolation:** Verified in `test_memory_update_by_key_and_cross_user_isolation` and `test_persistent_memory_crud_tool_injection_and_isolation` — User B cannot read, update, or delete User A's memories.
