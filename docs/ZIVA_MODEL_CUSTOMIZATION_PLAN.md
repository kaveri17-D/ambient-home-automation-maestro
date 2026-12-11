# Ziva Stage 6 — Dataset & Model Customization Strategy

## 1. Objective
Build a reproducible Ziva-specific Indian-language smart-home dataset and evaluate LoRA / QLoRA customization feasibility cleanly **without forcing unsustainable training onto 6 GB VRAM**.

---

## 2. Dataset Specification (`backend/benchmarks/dataset_ziva_stage6_synthetic.jsonl`)

Each record in the starter synthetic dataset (`18` representative multi-domain records created) captures realistic Ziva interactions:
- **Languages covered:** `en-IN`, `hi-IN` (Devanagari), `mr-IN` (Devanagari), `hi-en` (Hinglish Romanized & code-switched), `mr-en` (Marathi-English code-switched).
- **Capabilities covered:**
  - Smart-home device & room commands (`control_device`, `control_room`, `set_brightness`, `set_fan_speed`)
  - Pronoun resolution (`"Turn it off."`) & room carry-over (`"Ab wahan ki light bhi on kar do"`)
  - Target corrections (`"Actually bedroom ka kar do"`)
  - Multi-intent batch turns (`"Turn off the living room lights, set the bedroom fan speed to 2, and tell me the indoor temperature."`)
  - Safety confirmation gates (`"Unlock my front door."` / `"मेरा मेन दरवाजा अनलॉक कर दो"`)
  - Ambiguity handling (`"Turn on the light"` -> `request_clarification`)
  - Productivity (`create_reminder`, `create_timer`), arithmetic (`perform_calculation`), memory recall (`get_conversation_context`), empathetic inference (`"Aaj bahut garmi hai."`), and invalid capability error recovery.
- **Privacy Guarantee:** Zero private household data, emails, passwords, API tokens, or real unconsented recordings.

---

## 3. LoRA / QLoRA Feasibility Analysis (Workstation: Quadro P3200 6 GB VRAM, CUDA 13.0)

| Approach | Target Model | Est. VRAM Required | Feasibility on 6 GB P3200 | Recommendation |
| --- | --- | --- | --- | --- |
| **Full Fine-Tuning** | Qwen3-4B | `> 28–36 GB` (BF16 weights + AdamW states + gradients) | **Infeasible** | Do not attempt locally |
| **QLoRA (4-bit NF4)** | Qwen3-4B (`seq_len=1024`, `bs=1`, grad ckpt) | `~5.8 – 7.5 GB` + activation spikes | **Tight / High OOM risk** on Pascal SM 6.1 (no native BF16 Tensor Cores; FP16/FP32 overhead) | Marginal even at tiny batch size |
| **QLoRA (4-bit NF4)** | Qwen3-1.7B (`seq_len=1024`) | `~3.2 – 4.5 GB` | **Feasible for small pilot** (`<= 1k` examples) | Possible local smoke experiment |
| **Cloud GPU QLoRA (with approval)** | Qwen3-4B (1× L4/A10G 24 GB) | `~10 – 14 GB` | **Optimal** (~$0.35–$0.70/hr) | Only start after baseline benchmark gaps warrant it |
| **Prompt + Tool-Schema Engineering (Interim)** | Ollama `qwen3:4b` (Q4_K_M) | `~4.0 – 5.0 GB` inference only | **Recommended Immediately** | Zero training risk; iterate system prompt + 31 tool descriptions first |

---

## 4. Promotion Gate (Base vs. Fine-Tuned Evaluation)

No fine-tuned checkpoint will replace the base `qwen3:4b` model unless it outperforms `backend/benchmarks/stage6_local_benchmark_results.json` on:
1. Higher structured tool-call accuracy & zero unconfirmed security bypasses (`confirmation_required` preserved).
2. Improved Hindi/Marathi/Hinglish naturalness & lower `<think>` overhead.
3. Equal or lower inference latency on 6 GB VRAM (`Q4_K_M` GGUF export back to Ollama).
