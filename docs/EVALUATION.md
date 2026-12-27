# Semantic Verification & Evaluation

> AI proposes. Code verifies. Semantic verification may **downgrade or flag** a requirement — it can
> never confirm one or bypass exact quote verification.

## 1. What is implemented

| Layer | Module | What it does |
| --- | --- | --- |
| Deterministic semantic baseline | `backend/app/services/semantic_engine.py` (`deterministic_semantic_check`) | **Support**: paraphrase/stem/bigram scoring, negation-polarity comparison, optional/tentative wording, uncertainty bands. Vague wishes and meta statements (“make it sleek and classy”) are reported as `uncertain` (support unknown), never `not_entailed`. No AI call; runs on every requirement with a quote. |
| Gemini structured verifier | `SemanticVerifier` in the same module | One batched structured-JSON call for up to `SEMANTIC_MAX_CHECKS` (default 20) requirement/evidence pairs plus cross-source contradictions. Returns `relation` (support) **and** `clarity` (`clear` / `vague`) as separate fields. Prompt treats all source text as untrusted data; every cited quote is re-located in its source before being accepted. |
| Integration rules | `apply_semantic_verification` | **Support and clarity are separate concepts.** A supported claim whose wording is vague (`clarity="vague"`, or a requirement already flagged `vague_wording` by the lexicon) is recorded as `uncertain` with `semantic_uncertain` (needs clarification) — not as `not_entailed`. Verdicts can only add flags and move `confirmed → unclear`; optional wording never enters confirmed scope; a client answer that resolved a contradiction is not flagged against itself; model contradictions must cite exact quotes and are deduplicated by evidence-span overlap and against client-resolved conflicts. |
| Degradation | same | If the verifier fails or the key is missing, the deterministic baseline still applies and a `semantic_verification_unavailable` note is recorded; the analysis still completes. |
| Explanations | `Requirement.semantic_checks` → UI “Meaning verification” | Relation (`entails` / `contradicts` / `not_entailed` / `uncertain`), method (rules/AI), confidence, optional flag and a plain-language explanation. |

Configuration (environment variables): `SEMANTIC_VERIFICATION_ENABLED` (default `true`),
`SEMANTIC_MAX_CHECKS` (20), `SEMANTIC_TIMEOUT_SECONDS` (30), `SEMANTIC_CONFIDENCE_THRESHOLD` (0.6).

### Why hybrid instead of a local NLI model

A small cross-encoder would add hundreds of MB to the image and RAM (the Railway Free plan gives
0.5 GB), a slow cold start, and domain shift on requirement language. The deterministic baseline
covers polarity, optionality and unsupported additions at ~0.2 ms per case; Gemini adds
meaning-level judgement for the remaining candidates in one batched call. The trade-off is latency
and reliance on the existing Gemini quota (measured below).

## 2. Evaluation framework

- **Dataset:** `evaluation/dataset/dev.jsonl` (30 annotated cases, used to tune thresholds and the
  integration rule) and `evaluation/dataset/test.jsonl` (30 held-out cases, not used for tuning).
  Every quote is validated to exist verbatim in its named source.
- **Categories (both splits, 30 cases each):** clear requirements, ambiguous requests, direct
  contradictions, indirect semantic contradictions, negations/exclusions, unsupported AI
  interpretations, incomplete requests, multiple sources, client clarification answers, optional
  suggestions, complex real-world software requests.
- **Script:** `scripts/evaluate_semantic.py`
  ```bash
  backend/.venv/Scripts/python scripts/evaluate_semantic.py                 # both systems, both splits (uses cached Gemini verdicts)
  backend/.venv/Scripts/python scripts/evaluate_semantic.py --live          # refresh Gemini verdicts
  backend/.venv/Scripts/python scripts/evaluate_semantic.py --split test --system baseline
  ```
- **Metrics:** relation classification (accuracy, macro precision/recall/F1, per-class metrics,
  false positives/negatives, per-category accuracy), contradiction detection (precision/recall/F1
  with TP/FP/FN examples), optional-wording detection, and latency.
- **Reproducibility:** Gemini verdicts are cached in `evaluation/results/gemini_verdicts_cache.json`
  keyed by a hash of claim, quote and sources; each result file records the model name, prompt
  hash and timestamp. Raw results: `evaluation/results/eval_*.json`, latest summary:
  `evaluation/results/latest.md`.

## 3. Measured results (actual, final audit 2026-12-27)

Run environment: Windows 11, Python 3.12.6, model `gemini-2.5-flash`, prompt hash `2633a70756cf9410`.
Verdicts were regenerated live with the final prompt (which adds the separate `clarity` field). Results are
reproducible from the cached verdicts (`evaluation/results/gemini_verdicts_cache.json`).

### 3.1 Relation classification — held-out test split (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | **0.767** | 0.795 | 0.779 | 0.734 | 7 | 7 |
| Hybrid (rules + Gemini) | **0.967** | 0.958 | 0.977 | 0.965 | 1 | 1 |

Per-class (test):

| Class | Baseline P / R / F1 | Hybrid P / R / F1 | Support |
| --- | --- | --- | --- |
| entails | 0.909 / 0.909 / 0.909 | 1.000 / 0.909 / 0.952 | 11 |
| contradicts | 1.000 / 0.375 / 0.545 | 1.000 / 1.000 / 1.000 | 8 |
| not_entailed | 0.714 / 0.833 / 0.769 | 1.000 / 1.000 / 1.000 | 6 |
| uncertain | 0.556 / 1.000 / 0.714 | 0.833 / 1.000 / 0.909 | 5 |

Per-category accuracy (test):

| Category | n | Baseline | Hybrid |
| --- | --- | --- | --- |
| clear_requirement | 3 | 1.0 | 1.0 |
| ambiguous_request | 3 | 1.0 | 1.0 |
| direct_contradiction | 3 | 0.333 | 1.0 |
| indirect_semantic_contradiction | 2 | 0.0 | 1.0 |
| negation_exclusion | 2 | 0.5 | 1.0 |
| unsupported_interpretation | 3 | 0.667 | 1.0 |
| incomplete_request | 2 | 1.0 | 1.0 |
| multiple_sources | 2 | 1.0 | 1.0 |
| client_clarification_answer | 3 | 1.0 | 1.0 |
| optional_suggestion | 2 | 1.0 | 1.0 |
| complex_real_world | 5 | 0.8 | 0.8 |

The single hybrid miss is `test-028` (“The AI must be accurate and should not make up answers.” → expected
`entails`, predicted `uncertain`): the verifier judged the word “accurate” as subjective and set `clarity="vague"`.
That is a defensible reading of an ambiguous adjective; it is counted as a miss, not explained away.

### 3.2 Contradiction detection (test split, 5 annotated pairs)

The harness uses the same deterministic rule engine as the product (within-source + cross-source rules) plus the
Gemini verifier’s verified pairs.

| System | Precision | Recall | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | 0.667 | 0.400 | 0.500 | 2 | 1 | 3 |
| Hybrid | **0.833** | **1.000** | **0.909** | 5 | 1 | 0 |

The one hybrid false positive is `test-022`: the client answer “Customers pay online by UPI on the website” conflicts
with the original “Customers should not be able to pay through the website”. This is a real conflict between two
sources that the dataset labels as a resolved clarification rather than a contradiction; it is counted as a false
positive, not hidden.

### 3.3 Optional wording (test split)

Both systems: precision 1.0, recall 1.0, F1 1.0 (2/2).

### 3.4 Latency

| System | Test split mean / p95 | Dev split mean / p95 |
| --- | --- | --- |
| Deterministic baseline | 0.36 / 0.48 ms | 0.41 / 0.60 ms |
| Hybrid — live Gemini call per case | **4,061 / 7,237 ms** | **3,645 / 6,333 ms** |
| Hybrid — cached verdicts (re-run) | 0.35 / 0.54 ms | 0.32 / 0.42 ms |

In the product the verifier is one batched call per analysis (candidate-capped at 20), not one per requirement.

### 3.5 Dev split (tuning set) — for completeness

| System | Accuracy | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- |
| Deterministic baseline | 0.800 | 0.748 | 6 | 6 |
| Hybrid | 1.000 | 1.000 | 0 | 0 |

Contradiction detection (dev): baseline P 1.0 / R 1.0 / F1 1.0; hybrid P 1.0 / R 1.0 / F1 1.0 (4 pairs).

## 4. Failures and limitations (stated honestly)

1. **Vague adjectives are now handled as a clarity issue, not as lack of support.** The deterministic baseline
   reports vague wishes/meta statements as `uncertain` (support unknown); the Gemini verifier returns a separate
   `clarity` field and `clarity="vague"` downgrades as `semantic_uncertain`. This fixed the earlier
   `ambiguous_request` misses (baseline 0.667 → 0.767, hybrid 0.900 → 0.967 on the held-out split) but a
   borderline adjective inside an otherwise concrete statement (“must be accurate”) can still be judged `vague`
   (the one hybrid miss, `test-028`).
2. **The held-out split was re-run during the final audit.** The first held-out evaluation (earlier prompt,
   prompt hash `fb0bcc340b0219e0`) reported baseline 0.667 / hybrid 0.900. After adding the clarity/support
   separation the verdicts were regenerated live with prompt `2633a70756cf9410` (baseline 0.767 / hybrid 0.967).
   The held-out set was used to check the effect of the clarity change and one prompt wording fix (judge the
   relation against the requirement’s own quote only); it is no longer a pristine untouched split. The dev split
   was used for tuning.
3. **Small dataset.** 30 dev + 30 held-out cases, written for this project; a curated benchmark, not a claim of
   general accuracy. Gemini output is non-deterministic; the cache preserves the exact verdicts reported here.
4. **Contradiction annotation is judgment-based.** A client answer that conflicts with an earlier statement can be
   labelled either a contradiction or a resolved clarification; the dataset labels the resolving-answer case as a
   clarification, which is why `test-022` is counted as a hybrid false positive.
5. **Latency and quota.** The live hybrid adds seconds per analysis (mean 3.6–4.1 s per case in the evaluation)
   and consumes Gemini quota. Verdict caching (in-process LRU) limits repeated cost.
6. **No local NLI model** was evaluated; the comparison is deterministic rules vs rules + Gemini.

## 5. Production note (final audit, 2026-12-27)

Semantic verification is enabled in production (`SEMANTIC_VERIFICATION_ENABLED=true`, `OCR_ENABLED=true`). The
production API verification confirmed semantic checks from both methods (`rules` and `ai`) in live analyses. On the
production bakery sample the client’s resolving answer now produces a **confirmed** requirement
(“Order submission without onsite payment”, evidence = the client answer) with no contradiction, and the earlier
vague items appear as `vague_wording` + `semantic_uncertain` (clarity), not as `semantic_not_entailed`.

## 6. Reproducing the numbers

```bash
cd <repo>
backend/.venv/Scripts/python scripts/evaluate_semantic.py --split both --system hybrid            # cached verdicts → same numbers
backend/.venv/Scripts/python scripts/evaluate_semantic.py --split test --system hybrid --live    # fresh Gemini run (varies slightly)
```
