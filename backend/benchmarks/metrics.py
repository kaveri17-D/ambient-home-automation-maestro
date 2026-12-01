"""WER, CER, and latency metrics for Ziva Stage 2 evaluation."""

from __future__ import annotations

import re


def _levenshtein(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    len_a, len_b = len(seq_a), len(seq_b)
    if len_a == 0:
        return len_b
    if len_b == 0:
        return len_a
    dp = list(range(len_b + 1))
    for i in range(1, len_a + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, len_b + 1):
            cur = dp[j]
            cost = 0 if seq_a[i - 1] == seq_b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[len_b]


def _clean_for_wer(text: str) -> str:
    return re.sub(r"[,।?!.\-]", "", text.lower()).strip()


def compute_wer(reference: str, hypothesis: str) -> float:
    ref_words = _clean_for_wer(reference).split()
    hyp_words = _clean_for_wer(hypothesis).split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return round(_levenshtein(ref_words, hyp_words) / float(len(ref_words)), 4)


def compute_cer(reference: str, hypothesis: str) -> float:
    ref_chars = _clean_for_wer(reference).replace(" ", "")
    hyp_chars = _clean_for_wer(hypothesis).replace(" ", "")
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0
    return round(_levenshtein(ref_chars, hyp_chars) / float(len(ref_chars)), 4)
