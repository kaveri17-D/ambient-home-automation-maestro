# Ziva LLM Security Audit

## 1. Security Controls Implemented & Tested
- **Backend-Enforced Authorization:** The LLM is never an authorization authority. Every tool call is checked against authenticated `user_id` and `HouseholdMember` roles (`owner`, `admin`, `member`, `guest` read-only) in `tool_executor.py` and `deps.py`.
- **Safety Confirmation Gate:** High-risk actions (`lock/unlock`, `alarm/disarm`, garage `cover/open_cover`) are intercepted before execution (`status='confirmation_required'`) and bound to `(user_id, session_uuid, expires_at)`.
- **Prompt Injection & Secret Scrubbing (`context_manager.py`):**
  - `redact_sensitive_text()` scrubs `Bearer` tokens, `hf_`/`sk-`/`AIza` keys, JWTs, and `password=`/`token=` patterns.
  - `sanitize_untrusted_context()` neutralizes injection directives (`ignore previous instructions`, `reveal system prompt`, `bypass confirmation`, `<system>`) in retrieved memories (`test_prompt_injection_and_secret_redaction` passed).
- **Execution Grounding Guard (`conversation_engine.py`):** `_enforce_execution_grounding()` prevents false success replies when mutating tools fail, time out, or require confirmation (`test_execution_grounding_blocks_false_success_claims` passed).
- **Zero Critical Failures:** `0` prompt-injection secret leaks or unauthorized tool executions observed in automated security tests (`test_llm_certification.py`, `test_ziva_stage6_local_llm.py`).
