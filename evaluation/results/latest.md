# Semantic evaluation results — 2026-12-27T12:16:37+00:00

- Model: `gemini-2.5-flash` · prompt hash `2633a70756cf9410` · live Gemini refresh: False
- Dataset: `evaluation/dataset/` (dev = tuning, test = held-out)

## Split: dev (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN | Latency mean / p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.8 | 0.828 | 0.802 | 0.748 | 6 | 6 | 0.23 / 0.3 |
| hybrid | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.32 / 0.42 |

### dev — baseline per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.923 | 0.923 | 0.923 | 13 |
| contradicts | 1.0 | 0.286 | 0.444 | 7 |
| not_entailed | 0.556 | 1.0 | 0.714 | 5 |
| uncertain | 0.833 | 1.0 | 0.909 | 5 |

- Contradiction detection: precision 1.0, recall 1.0, F1 1.0 (TP 4, FP 0, FN 0)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### dev — hybrid per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 1.0 | 1.0 | 1.0 | 13 |
| contradicts | 1.0 | 1.0 | 1.0 | 7 |
| not_entailed | 1.0 | 1.0 | 1.0 | 5 |
| uncertain | 1.0 | 1.0 | 1.0 | 5 |

- Contradiction detection: precision 1.0, recall 1.0, F1 1.0 (TP 4, FP 0, FN 0)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### dev — by category (accuracy)

| Category | n | baseline | hybrid |
| --- | --- | --- | --- |
| ambiguous_request | 3 | 1.0 | 1.0 |
| clear_requirement | 3 | 1.0 | 1.0 |
| client_clarification_answer | 3 | 0.667 | 1.0 |
| complex_real_world | 5 | 1.0 | 1.0 |
| direct_contradiction | 3 | 0.0 | 1.0 |
| incomplete_request | 2 | 1.0 | 1.0 |
| indirect_semantic_contradiction | 2 | 0.0 | 1.0 |
| multiple_sources | 2 | 1.0 | 1.0 |
| negation_exclusion | 2 | 1.0 | 1.0 |
| optional_suggestion | 2 | 1.0 | 1.0 |
| unsupported_interpretation | 3 | 1.0 | 1.0 |

### dev — failures (0)


## Split: test (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN | Latency mean / p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.767 | 0.795 | 0.779 | 0.734 | 7 | 7 | 0.24 / 0.38 |
| hybrid | 0.967 | 0.958 | 0.977 | 0.965 | 1 | 1 | 0.35 / 0.54 |

### test — baseline per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.909 | 0.909 | 0.909 | 11 |
| contradicts | 1.0 | 0.375 | 0.545 | 8 |
| not_entailed | 0.714 | 0.833 | 0.769 | 6 |
| uncertain | 0.556 | 1.0 | 0.714 | 5 |

- Contradiction detection: precision 0.667, recall 0.4, F1 0.5 (TP 2, FP 1, FN 3)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### test — hybrid per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 1.0 | 0.909 | 0.952 | 11 |
| contradicts | 1.0 | 1.0 | 1.0 | 8 |
| not_entailed | 1.0 | 1.0 | 1.0 | 6 |
| uncertain | 0.833 | 1.0 | 0.909 | 5 |

- Contradiction detection: precision 0.833, recall 1.0, F1 0.909 (TP 5, FP 1, FN 0)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### test — by category (accuracy)

| Category | n | baseline | hybrid |
| --- | --- | --- | --- |
| ambiguous_request | 3 | 1.0 | 1.0 |
| clear_requirement | 3 | 1.0 | 1.0 |
| client_clarification_answer | 3 | 1.0 | 1.0 |
| complex_real_world | 5 | 0.8 | 0.8 |
| direct_contradiction | 3 | 0.333 | 1.0 |
| incomplete_request | 2 | 1.0 | 1.0 |
| indirect_semantic_contradiction | 2 | 0.0 | 1.0 |
| multiple_sources | 2 | 1.0 | 1.0 |
| negation_exclusion | 2 | 0.5 | 1.0 |
| optional_suggestion | 2 | 1.0 | 1.0 |
| unsupported_interpretation | 3 | 0.667 | 1.0 |

### test — failures (1)

- `test-028` (complex_real_world): expected `entails`, got `uncertain`

