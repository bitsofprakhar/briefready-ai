# Semantic evaluation results — 2026-12-27T11:10:08+00:00

- Model: `gemini-2.5-flash` · prompt hash `fb0bcc340b0219e0` · live Gemini refresh: False
- Dataset: `evaluation/dataset/` (dev = tuning, test = held-out)

## Split: dev (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN | Latency mean / p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.7 | 0.742 | 0.652 | 0.617 | 9 | 9 | 0.16 / 0.22 |
| hybrid | 0.9 | 0.953 | 0.85 | 0.867 | 3 | 3 | 0.24 / 0.34 |

### dev — baseline per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.8 | 0.923 | 0.857 | 13 |
| contradicts | 1.0 | 0.286 | 0.444 | 7 |
| not_entailed | 0.5 | 1.0 | 0.667 | 5 |
| uncertain | 0.667 | 0.4 | 0.5 | 5 |

- Contradiction detection: precision 1.0, recall 0.25, F1 0.4 (TP 1, FP 0, FN 3)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### dev — hybrid per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.812 | 1.0 | 0.897 | 13 |
| contradicts | 1.0 | 1.0 | 1.0 | 7 |
| not_entailed | 1.0 | 1.0 | 1.0 | 5 |
| uncertain | 1.0 | 0.4 | 0.571 | 5 |

- Contradiction detection: precision 0.667, recall 0.5, F1 0.571 (TP 2, FP 1, FN 2)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### dev — by category (accuracy)

| Category | n | baseline | hybrid |
| --- | --- | --- | --- |
| ambiguous_request | 3 | 0.0 | 0.0 |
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

### dev — failures (3)

- `dev-004` (ambiguous_request): expected `uncertain`, got `entails`
- `dev-005` (ambiguous_request): expected `uncertain`, got `entails`
- `dev-006` (ambiguous_request): expected `uncertain`, got `entails`

## Split: test (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN | Latency mean / p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.667 | 0.682 | 0.629 | 0.614 | 10 | 10 | 0.15 / 0.23 |
| hybrid | 0.9 | 0.947 | 0.85 | 0.863 | 3 | 3 | 0.24 / 0.35 |

### test — baseline per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.769 | 0.909 | 0.833 | 11 |
| contradicts | 1.0 | 0.375 | 0.545 | 8 |
| not_entailed | 0.625 | 0.833 | 0.714 | 6 |
| uncertain | 0.333 | 0.4 | 0.364 | 5 |

- Contradiction detection: precision 0.0, recall 0.0, F1 0.0 (TP 0, FP 1, FN 5)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### test — hybrid per-class relation metrics

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| entails | 0.786 | 1.0 | 0.88 | 11 |
| contradicts | 1.0 | 1.0 | 1.0 | 8 |
| not_entailed | 1.0 | 1.0 | 1.0 | 6 |
| uncertain | 1.0 | 0.4 | 0.571 | 5 |

- Contradiction detection: precision 0.833, recall 1.0, F1 0.909 (TP 5, FP 1, FN 0)
- Optional wording: precision 1.0, recall 1.0, F1 1.0 (TP 2, FP 0, FN 0)

### test — by category (accuracy)

| Category | n | baseline | hybrid |
| --- | --- | --- | --- |
| ambiguous_request | 3 | 0.0 | 0.0 |
| clear_requirement | 3 | 1.0 | 1.0 |
| client_clarification_answer | 3 | 1.0 | 1.0 |
| complex_real_world | 5 | 0.8 | 1.0 |
| direct_contradiction | 3 | 0.333 | 1.0 |
| incomplete_request | 2 | 1.0 | 1.0 |
| indirect_semantic_contradiction | 2 | 0.0 | 1.0 |
| multiple_sources | 2 | 1.0 | 1.0 |
| negation_exclusion | 2 | 0.5 | 1.0 |
| optional_suggestion | 2 | 1.0 | 1.0 |
| unsupported_interpretation | 3 | 0.667 | 1.0 |

### test — failures (3)

- `test-004` (ambiguous_request): expected `uncertain`, got `entails`
- `test-005` (ambiguous_request): expected `uncertain`, got `entails`
- `test-006` (ambiguous_request): expected `uncertain`, got `entails`

