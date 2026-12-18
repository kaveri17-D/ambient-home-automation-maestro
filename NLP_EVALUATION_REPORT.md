# Ziva 100-Case Multilingual NLP Evaluation Report

Benchmark script: [nlp_100_benchmark.py](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/nlp_100_benchmark.py)  
Raw results: [nlp_100_deterministic_results.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/nlp_100_deterministic_results.json)

## 1. Deterministic Parser Results (Before vs After Sprint Fixes)
| Metric | Initial Run | Final Run |
|---|---:|---:|
| Total Cases | 100 | 100 |
| Passed | 80 | **98** |
| Intent & Execution Accuracy | 80.0% | **98.0%** |
| Language ID Accuracy | 100.0% | **100.0%** |
| Entity Extraction Accuracy | 70.37% | **96.30%** |
| False Execution Count | 1 | **0** |
| Average Latency | 0.26 ms | **0.37 ms** |

## 2. Per-Category Breakdown (Final Run)
- `english_20`: **20/20**
- `hindi_20`: **20/20**
- `marathi_20`: **20/20**
- `contextual_10`: **10/10**
- `invalid_10`: **10/10**
- `hinglish_20`: **18/20** (`HG-14` Kitchen light and `HG-20` Hall fan returned `0` actions honestly because the seeded home has no Kitchen light or Living Room fan).
