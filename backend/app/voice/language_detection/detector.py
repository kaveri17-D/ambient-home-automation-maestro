"""Language detection, code-switching, wake phrase stripping, and Romanized normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

WAKE_PATTERNS = [
    r"^(?:(?:hello|hey|hi|ok|okay|arre|arey|oye|ae|a)\s*)?(?:ziva|zeva|zeeva|jiva|jeeva|hazieva|haziva|aziva)(?=$|[\s,:\-।?!.])[\s,:\-।?!.]*",
    r"^(?:नमस्ते|हाय|हेलो|अरे|ए|हे)?\s*(?:ज़ीवा|झिवा|झीवा|जीवा|जिवा|ज़िवा|सिवा|सिव्हा)(?=$|[\s,:\-।?!.])[\s,:\-।?!.]*",
]

MARATHI_DEVANAGARI_MARKERS = {
    "दिवे",
    "हॉलमधले",
    "बंद",
    "चालू",
    "केले",
    "कर",
    "पाऊस",
    "पडतोय",
    "झालं",
    "झाला",
    "आहे",
    "का",
    "खोली",
    "बेडरूमचा",
    "पंखा",
}

MARATHI_ONLY_MARKERS = {
    "दिवे",
    "दिवा",
    "हॉलमधले",
    "केले",
    "पाऊस",
    "पडतोय",
    "झालं",
    "झाला",
    "आहे",
    "आहेत",
    "बेडरूमचा",
    "पंख्याचा",
    "सगळे",
    "सगळी",
    "कोणते",
    "कोणता",
    "वेग",
    "लाव",
    "माझा",
    "तुझं",
    "खोलीतले",
}

HINDI_DEVANAGARI_MARKERS = {
    "पंखा",
    "बंद",
    "कर",
    "दो",
    "कम",
    "ज़्यादा",
    "थोड़ा",
    "बारिश",
    "होने",
    "वाली",
    "है",
    "हैं",
    "क्या",
    "अरे",
    "अभी",
    "भी",
    "जब",
    "मैं",
    "घर",
    "बत्ती",
    "बत्तियां",
    "बत्तियाँ",
    "लाइट",
    "एसी",
    "डिग्री",
    "तापमान",
    "सारी",
    "सारे",
    "सभी",
    "चालू",
    "कैसे",
    "मेरा",
    "कमरा",
    "बेडरूम",
    "हॉल",
    "की",
    "का",
    "को",
    "पर",
    "गुड",
    "नाइट",
    "सीन",
}

SHARED_DEVANAGARI_TOKENS = {"चालू", "बंद", "कर", "पंखा", "लाइट", "एसी", "बेडरूम", "हॉल", "तापमान"}

ROMAN_HINDI_TOKENS = {
    "kar",
    "karo",
    "karde",
    "kardo",
    "band",
    "chalu",
    "pankha",
    "batti",
    "thoda",
    "kam",
    "jyada",
    "zyada",
    "ab",
    "abhi",
    "bhi",
    "ghar",
    "aaj",
    "barish",
    "kya",
    "hai",
    "toh",
    "jab",
}

ROMAN_MARATHI_TOKENS = {
    "dive",
    "paus",
    "padtoy",
    "jevan",
    "zala",
    "zhala",
    "ka",
    "ahe",
    "kholi",
    "madhle",
    "madhe",
    "chalu",
    "band",
    "kar",
    "mala",
    "majhya",
    "maza",
    "gharatil",
    "mahiti",
    "chi",
    "cha",
    "che",
    "sanga",
    "kuthe",
}

ENGLISH_SMART_HOME_TOKENS = {
    "light",
    "lights",
    "fan",
    "fans",
    "ac",
    "plug",
    "curtain",
    "curtains",
    "lock",
    "bedroom",
    "living",
    "kitchen",
    "office",
    "hall",
    "room",
    "temperature",
    "temp",
    "on",
    "off",
    "turn",
    "switch",
    "set",
    "hot",
    "cool",
    "degrees",
    "sure",
    "please",
    "check",
    "weather",
}

# Maps regional Devanagari and Romanized terms to normalized smart-home concepts
# Uses Unicode-safe whitespace/punctuation boundaries because Python's \b breaks on Devanagari matras.
_BOUND_L = r"(?<!\S)"
_BOUND_R = r"(?=$|[\s,।?!.])"
NORMALIZATION_MAP: list[tuple[str, str]] = [
    (rf"{_BOUND_L}(?:pankha|पंखा|पंखे|पंख्याचा|पंख्याची|पंका|भंखा|फॅन|फैन){_BOUND_R}", "fan"),
    (rf"{_BOUND_L}(?:batti|dive|दिवे|दिवा|बत्ती|बत्तियां|बत्तियाँ|लाइट|लाइट्स|लाईट|लाईद|लायट|लैद){_BOUND_R}", "lights"),
    (rf"{_BOUND_L}(?:curtains?|blinds?|पर्दे|पर्दा|पडदे|पडदा){_BOUND_R}", "curtains"),
    (rf"{_BOUND_L}(?:एसी){_BOUND_R}", "ac"),
    (rf"{_BOUND_L}(?:टीवी){_BOUND_R}", "tv"),
    (rf"{_BOUND_L}(?:नीचे|खाली){_BOUND_R}", "downstairs"),
    (rf"{_BOUND_L}(?:kholo|khol(?:\s+do)?|खोलो|खोल|उघड|उघडा){_BOUND_R}", "open"),
    (rf"{_BOUND_L}(?:हॉलमधले|हॉलमधल्या|हॉलमधली|हॉलमधला|हॉलमध्ये|होलमधले|हूलमबले|हॉल|हन्मदले|हलुमद\s+ले|लिविंग\s+रूम|hall){_BOUND_R}", "living room"),
    (rf"{_BOUND_L}(?:बेडरूमचा|बेडरूमची|बेडरूमचे|बेडरूममधले|बेडरूम्जा|बेडरूम){_BOUND_R}", "bedroom"),
    (rf"{_BOUND_L}(?:किचनमधले|किचन){_BOUND_R}", "kitchen"),
    (rf"{_BOUND_L}(?:ऑफिस){_BOUND_R}", "office"),
    (rf"{_BOUND_L}(?:फ्रंट\s+डोर){_BOUND_R}", "front door"),
    (rf"{_BOUND_L}(?:अनलॉक(?:\s+(?:करो|कर\s+दो|कर|करा))?){_BOUND_R}", "unlock"),
    (rf"{_BOUND_L}(?:सगळे|सगळी|सर्व|सारी|सारे|सभी|सब|sagale|sarva|sab|saare){_BOUND_R}", "all"),
    (rf"{_BOUND_L}(?:वेग|स्पीड){_BOUND_R}", "speed"),
    (rf"{_BOUND_L}(?:डिग्री|डिगरी|दिग्री){_BOUND_R}", "degrees"),
    (rf"{_BOUND_L}(?:तापमान|टेंपरेचर|टेम्परेचर){_BOUND_R}", "temperature"),
    (rf"{_BOUND_L}(?:कोणते|कोणता|कौनसे|कौन){_BOUND_R}", "which"),
    (rf"{_BOUND_L}(?:चालू\s+आहेत|चालू\s+हैं){_BOUND_R}", "are on"),
    (rf"{_BOUND_L}(?:मूवी\s+नाइट){_BOUND_R}", "movie night"),
    (rf"{_BOUND_L}(?:गुड\s+नाइट|स्लीप){_BOUND_R}", "night"),
    (rf"{_BOUND_L}(?:सीन|मोड){_BOUND_R}", "mode"),
    (rf"{_BOUND_L}(?:तेज़|तेज|वेगवान){_BOUND_R}", "high"),
    (rf"{_BOUND_L}(?:मध्यम){_BOUND_R}", "medium"),
    (rf"{_BOUND_L}(?:धीमा|हळू){_BOUND_R}", "low"),
    (rf"{_BOUND_L}(?:chalu\s+kar(?:o|do|de)?|on\s+kar(?:\s+(?:do|de))?|चालू\s+कर(?:\s+(?:दो|दे))?|चालू\s+करो|चालू\s+करा|चालू\s+का|चालु\s+का|चालुक|चालुकर|ता\s+लुकर|लावा|लाव){_BOUND_R}", "turn on"),
    (rf"{_BOUND_L}(?:band\s+kar(?:o|do|de)?|off\s+kar(?:\s+(?:do|de))?|बंद\s+कर(?:\s+(?:दो|दे))?|बन्द\s+कर(?:\s+(?:दो|दे))?|बंद\s+करा|बन्द\s+करा|बंद\s+का|बन्द\s+का|बन\s+कर(?:\s+(?:दो|दे))?|बंद|बन्द){_BOUND_R}", "turn off"),
    (rf"{_BOUND_L}(?:कर\s+दो|करा|कर){_BOUND_R}", "set"),
    (rf"{_BOUND_L}(?:thoda\s+kam|थोड़ा\s+कम){_BOUND_R}", "decrease"),
    (rf"{_BOUND_L}(?:thoda\s+jyada|thoda\s+zyada){_BOUND_R}", "increase"),
    (rf"{_BOUND_L}(?:paus\s+padtoy\s+ka|बारिश\s+होने\s+वाली\s+है\s+क्या){_BOUND_R}", "weather rain check"),
]

LANGUAGE_REGISTRY: list[dict[str, Any]] = [
    {
        "code": "en-IN",
        "name": "English (India)",
        "native_name": "English",
        "scripts": ["Latin"],
        "stage1_status": "active",
        "asr_support": "hybrid_text_hint / indic-conformer",
        "code_switching_with_en": True,
    },
    {
        "code": "hi-IN",
        "name": "Hindi",
        "native_name": "हिन्दी",
        "scripts": ["Devanagari", "Latin (Romanized)"],
        "stage1_status": "active",
        "asr_support": "indic-conformer-600m / hybrid",
        "code_switching_with_en": True,
    },
    {
        "code": "mr-IN",
        "name": "Marathi",
        "native_name": "मराठी",
        "scripts": ["Devanagari", "Latin (Romanized)"],
        "stage1_status": "active",
        "asr_support": "indic-conformer-600m / hybrid",
        "code_switching_with_en": True,
    },
    {
        "code": "hi-en",
        "name": "Hinglish (Code-Switched)",
        "native_name": "Hinglish",
        "scripts": ["Latin", "Devanagari+Latin"],
        "stage1_status": "active",
        "asr_support": "code-switch normalizer + LLM",
        "code_switching_with_en": True,
    },
    {
        "code": "mr-en",
        "name": "Marathi-English (Code-Switched)",
        "native_name": "Marathi-English",
        "scripts": ["Latin", "Devanagari+Latin"],
        "stage1_status": "active",
        "asr_support": "code-switch normalizer + LLM",
        "code_switching_with_en": True,
    },
    {
        "code": "ta-IN",
        "name": "Tamil",
        "native_name": "தமிழ்",
        "scripts": ["Tamil"],
        "stage1_status": "planned",
        "asr_support": "Stage 6 expansion",
        "code_switching_with_en": True,
    },
    {
        "code": "te-IN",
        "name": "Telugu",
        "native_name": "తెలుగు",
        "scripts": ["Telugu"],
        "stage1_status": "planned",
        "asr_support": "Stage 6 expansion",
        "code_switching_with_en": True,
    },
    {
        "code": "bn-IN",
        "name": "Bengali",
        "native_name": "বাংলা",
        "scripts": ["Bengali"],
        "stage1_status": "planned",
        "asr_support": "Stage 6 expansion",
        "code_switching_with_en": True,
    },
    {
        "code": "gu-IN",
        "name": "Gujarati",
        "native_name": "ગુજરાતી",
        "scripts": ["Gujarati"],
        "stage1_status": "planned",
        "asr_support": "Stage 6 expansion",
        "code_switching_with_en": True,
    },
]


@dataclass(slots=True)
class LanguageAnalysis:
    detected_language: str
    code_switched: bool
    script_type: str
    dialect_hint: str
    wake_word_detected: bool
    command_text: str
    normalized_transcript: str


def _detect_script(text: str) -> str:
    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))
    has_latin = bool(re.search(r"[A-Za-z]", text))
    if has_devanagari and has_latin:
        return "mixed_devanagari_latin"
    if has_devanagari:
        return "devanagari"
    if has_latin:
        return "latin"
    return "unknown"


def _strip_wake_phrase(text: str) -> tuple[bool, str]:
    cleaned = text.strip()
    for pat in WAKE_PATTERNS:
        m = re.match(pat, cleaned, flags=re.IGNORECASE)
        if m:
            remainder = cleaned[m.end() :].strip(" ,.-")
            return True, remainder or cleaned
    return False, cleaned


def analyze_and_normalize_text(
    raw_text: str,
    *,
    preferred_language: str = "auto",
) -> LanguageAnalysis:
    """Detect Hindi/Marathi/English/code-switching and normalize Romanized smart-home commands."""
    raw = raw_text.strip()
    if not raw:
        return LanguageAnalysis(
            detected_language=preferred_language if preferred_language != "auto" else "en-IN",
            code_switched=False,
            script_type="unknown",
            dialect_hint="standard",
            wake_word_detected=False,
            command_text="",
            normalized_transcript="",
        )

    wake_detected, command_text = _strip_wake_phrase(raw)
    script_type = _detect_script(command_text)
    tokens = set(re.findall(r"[\w\u0900-\u097F]+", command_text.lower()))

    mr_score = len(tokens & MARATHI_ONLY_MARKERS) + (
        1 if any(w.endswith(("मधले", "चा", "ची", "चे", "तोय")) for w in tokens) else 0
    )
    hi_score = len(tokens & (HINDI_DEVANAGARI_MARKERS - SHARED_DEVANAGARI_TOKENS)) + (
        1 if any(w in {"दो", "है", "हैं", "करो", "बत्ती", "बत्तियां", "बत्तियाँ", "की", "का"} for w in tokens) else 0
    )
    has_mr_rom = bool(tokens & (ROMAN_MARATHI_TOKENS - {"chalu", "band", "kar"}))
    has_hi_rom = bool(tokens & ROMAN_HINDI_TOKENS)
    has_en = bool(tokens & ENGLISH_SMART_HOME_TOKENS)

    if script_type in {"devanagari", "mixed_devanagari_latin"}:
        if mr_score > hi_score:
            detected_lang = "mr-en" if script_type == "mixed_devanagari_latin" and has_en else "mr-IN"
            code_switched = script_type == "mixed_devanagari_latin"
        elif hi_score > 0 or bool(tokens & SHARED_DEVANAGARI_TOKENS):
            detected_lang = "hi-en" if script_type == "mixed_devanagari_latin" and has_en else "hi-IN"
            code_switched = script_type == "mixed_devanagari_latin"
        else:
            detected_lang = "hi-IN"
            code_switched = script_type == "mixed_devanagari_latin"
    else:
        if has_mr_rom:
            detected_lang = "mr-en" if has_en else "mr-IN"
            code_switched = has_en
        elif has_hi_rom:
            detected_lang = "hi-en" if has_en else "hi-IN"
            code_switched = has_en
        else:
            detected_lang = "en-IN"
            code_switched = False

    if preferred_language != "auto" and detected_lang == "en-IN" and script_type == "unknown":
        detected_lang = preferred_language

    normalized = command_text
    for pattern, replacement in NORMALIZATION_MAP:
        normalized = re.sub(pattern, replacement, normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    dialect_hint = "colloquial_pune_west" if "पडतोय" in command_text or "padtoy" in command_text.lower() else "standard"

    return LanguageAnalysis(
        detected_language=detected_lang,
        code_switched=code_switched,
        script_type=script_type,
        dialect_hint=dialect_hint,
        wake_word_detected=wake_detected,
        command_text=command_text,
        normalized_transcript=normalized,
    )
