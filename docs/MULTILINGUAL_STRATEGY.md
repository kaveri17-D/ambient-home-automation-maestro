# Ziva (built on Ambient) — Multilingual & Dialect Strategy (`MULTILINGUAL_STRATEGY.md`)

**Status:** Stage 0 Planning Deliverable (No implementation started)  
**Core Principle:** Ziva's differentiator is not merely listing 22 languages on paper — it is understanding **how Indians actually speak at home** across native scripts, Romanized transliteration, code-switching, and regional dialects.

---

## 1. Language vs. Dialect Distinction

Supporting a standardized written language does **not** solve spoken home commands:
- **Language Support:** Phonetic ASR, script handling, intent parsing, and TTS synthesis for standardized forms (e.g., Standard Hindi, Standard Marathi, Standard Tamil).
- **Dialect & Colloquial Support:** Understanding regional vocabulary, cadence, contractions, and mixed English appliance terms (e.g., *"हॉलमधले दिवे"*, *"अरे ज़ीवा, पंखा बंद कर"*, *"Light on kar do"*, *"Paus padtoy ka?"*).

---

## 2. Phased Language Rollout Matrix

### Tier 1 — Foundation (Weeks 2–4: Deep Quality First)
Focus exclusively on achieving high reliability before horizontal expansion:
1. **English (Indian English accents)** — `en-IN`
2. **Hindi** — `hi-IN` (Devanagari + Romanized Hinglish)
3. **Marathi** — `mr-IN` (Devanagari + Romanized Marathish/Minglish)

### Tier 2 — Major Regional Expansion (Week 6)
Add after Tier 1 hits target ASR, tool-call, and latency gates:
- **Southern:** Tamil (`ta-IN`), Telugu (`te-IN`), Kannada (`kn-IN`), Malayalam (`ml-IN`)
- **Western:** Gujarati (`gu-IN`), Konkani (`kok-IN`)
- **Eastern:** Bengali (`bn-IN`), Odia (`or-IN`), Assamese (`as-IN`)
- **Central/North:** Punjabi (`pa-IN`), Urdu (`ur-IN`)

### Tier 3 — Full 22 Scheduled Languages Registry (Progressive Coverage)
Maintain an explicit registry tracking real per-language capability (never fake support):
- Kashmiri (`ks`), Sindhi (`sd`), Sanskrit (`sa`), Bodo (`brx`), Dogri (`doi`), Maithili (`mai`), Manipuri (`mni`), Nepali (`ne`), Santali (`sat`).

Each language entry in the planned `language_registry` explicitly declares:
`code`, `name`, `native_name`, `scripts`, `asr_provider`, `llm_tier`, `tts_provider`, `translation_fallback`, `evaluation_status` (`untested` | `benchmarking` | `tier1_verified` | `tier2_verified`).

---

## 3. Code-Switching & Roman-Script Strategy

Indian households naturally mix English smart-home nouns (`light`, `fan`, `AC`, `plug`, `curtain`, `bedroom`, `hall`, `temperature`, `timer`) inside Indian sentence grammar:

| Input Pattern | Script / Mix | Expected Normalization & Intent |
|---|---|---|
| `"Ziva, light on kar do"` | Romanized Hinglish | `lang=hi-en`, intent=`CONTROL_DEVICE`, target=`light`, action=`on` |
| `"अरे ज़ीवा, पंखा बंद कर"` | Devanagari Hindi | `lang=hi-IN`, intent=`CONTROL_DEVICE`, target=`fan`, action=`off` |
| `"झिवा, हॉलमधले दिवे बंद कर"` | Devanagari Marathi | `lang=mr-IN`, room=`Living Room/Hall`, target=`light`, action=`off` |
| `"Paus padtoy ka?"` | Romanized Marathi | `lang=mr-en`, intent=`WEATHER_QUERY` -> Marathi weather response |
| `"Jevan zala ka?"` | Romanized Marathi | `lang=mr-en`, intent=`CONVERSATION` -> natural friendly Marathi reply |
| `"Ziva, bedroom light on kar"` → `"Ab fan bhi chalu kar"` | Multi-turn Hinglish | Context retains `room=Bedroom`; second turn resolves `Bedroom Ceiling Fan -> ON` |

### Processing Rules
1. **Preserve Original Transcript:** Never force-translate the raw user utterance before logging or intent hints; keep `raw_transcript`, `detected_language`, `code_switch_tags`, and `dialect_hint`.
2. **Lexicon & Phonetic Mapping Layer:** Maintain a domain-specific smart-home glossary mapping regional terms (`दिवे`/`batti`/`light`, `पंखा`/`pankha`/`fan`, `हॉल`/`living room`, `थंडा`/`cool`, `चालू`/`on`, `बंद`/`off`) so even smaller or offline models resolve appliances accurately.
3. **Response Language Lock / Mirroring:**
   - Default policy (`mirror`): Respond in the user's spoken language/mix (e.g., Marathi query → Marathi reply; Hinglish query → natural Hinglish/Hindi reply).
   - User override (`preferred_language`): Respect explicit settings from `PUT /api/v1/voice/preferences`.
4. **Script Selection for TTS:** Convert Romanized Indian responses into native script (Devanagari/Tamil/etc.) prior to TTS synthesis where required by TTS checkpoints (`Indic-Speak`, `Maya 2 Native`, `IndicF5`) so pronunciation remains natural rather than anglicized.

---

## 4. Regional Dialect Roadmap (Starting with Marathi & Hindi)

| Language | Priority Dialects to Evaluate | Known Challenges |
|---|---|---|
| **Marathi (`mr-IN`)** | Standard Marathi, Puneri, Varhadi, Kolhapuri, Malvani, Ahirani/Khandeshi | Verb endings (`पाऊस पडतोय` vs `पडत आहे` vs `पडू रायला`), local terms for rooms/switches, prosody differences in ASR. |
| **Hindi (`hi-IN`)** | Standard Hindi, Bhojpuri, Awadhi, Braj, Haryanvi, Bundeli | Negation placement, aspirated consonant variation, heavy English noun mixing. |

### Dialect Improvement Loop (Privacy-First)
1. **Benchmark Datasets (Baseline):**
   - `ai4bharat/Kathbath` — multi-lingual Indic ASR validation baseline.
   - `ai4bharat/Svarah` — Indic-accented English across Indian states/districts.
   - `ai4bharat/IndicCMix` — Indic-English code-mixing text/multimodal benchmark.
2. **Home-Domain Evaluation Set (Internal):** Build 500–1,000 manually verified smart-home & assistant utterances across Hindi, Marathi, Hinglish, and Marathi-English before any fine-tuning.
3. **Consent-Gated Correction Feedback:** Allow users to flag misrecognized transcripts or wrong device targets (`correction_feedback`); store anonymized/consent-approved examples only when `consent_for_dataset=True`.
4. **No Premature Fine-Tuning:** Benchmark zero-shot/prompted adapters on the curated evaluation set first; fine-tune LoRA/ASR adapters only after failure modes are quantified.
