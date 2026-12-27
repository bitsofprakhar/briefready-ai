# Semantic Verification & Evaluation

> AI proposes. Code verifies. Semantic verification may **downgrade or flag** a requirement — it can
> never confirm one or bypass exact quote verification.

## 1. What is implemented

| Layer | Module | What it does |
| --- | --- | --- |
| Deterministic semantic baseline | `backend/app/services/semantic_engine.py` (`deterministic_semantic_check`) | Paraphrase/stem/bigram support scoring, negation-polarity comparison, optional/tentative wording detection, uncertainty bands, explanation text. No AI call; runs on every requirement with a quote. |
| Gemini structured verifier | `SemanticVerifier` in the same module | One batched structured-JSON call for up to `SEMANTIC_MAX_CHECKS` (default 20) requirement/evidence pairs plus cross-source contradictions. Prompt treats all source text as untrusted data; every cited quote is re-located in its source before being accepted. |
| Integration rules | `apply_semantic_verification` | Verdicts can only add flags and move `confirmed → unclear`; optional wording never enters confirmed scope; model contradictions must cite exact quotes and are deduplicated by evidence-span overlap and against client-resolved conflicts. |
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

## 3. Measured results (actual, 2026-12-27)

Run environment: Windows 11, Python 3.12.6, model `gemini-2.5-flash`, prompt hash
`fb0bcc340b0219e0`. The test split was evaluated **once, live**, with the integration rule and
dataset frozen before the run.

### 3.1 Relation classification — held-out test split (30 cases)

| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | **0.667** | 0.682 | 0.629 | 0.614 | 10 | 10 |
| Hybrid (rules + Gemini) | **0.900** | 0.947 | 0.850 | 0.863 | 3 | 3 |

Per-class F1 (test):

| Class | Baseline P / R / F1 | Hybrid P / R / F1 | Support |
| --- | --- | --- | --- |
| entails | 0.769 / 0.909 / 0.833 | 0.786 / 1.000 / 0.880 | 11 |
| contradicts | 1.000 / 0.375 / 0.545 | 1.000 / 1.000 / 1.000 | 8 |
| not_entailed | 0.625 / 0.833 / 0.714 | 1.000 / 1.000 / 1.000 | 6 |
| uncertain | 0.333 / 0.400 / 0.364 | 1.000 / 0.400 / 0.571 | 5 |

Per-category accuracy (test):

| Category | n | Baseline | Hybrid |
| --- | --- | --- | --- |
| clear_requirement | 3 | 1.0 | 1.0 |
| ambiguous_request | 3 | 0.0 | 0.0 |
| direct_contradiction | 3 | 0.333 | 1.0 |
| indirect_semantic_contradiction | 2 | 0.0 | 1.0 |
| negation_exclusion | 2 | 0.5 | 1.0 |
| unsupported_interpretation | 3 | 0.667 | 1.0 |
| incomplete_request | 2 | 1.0 | 1.0 |
| multiple_sources | 2 | 1.0 | 1.0 |
| client_clarification_answer | 3 | 1.0 | 1.0 |
| optional_suggestion | 2 | 1.0 | 1.0 |
| complex_real_world | 5 | 0.8 | 1.0 |

### 3.2 Contradiction detection (test split, 5 annotated pairs)

| System | Precision | Recall | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic baseline | 0.000 | 0.000 | 0.000 | 0 | 1 | 5 |
| Hybrid | 0.833 | 1.000 | 0.909 | 5 | 1 | 0 |

The one hybrid false positive is `test-022`: the client answer “Customers pay online by UPI on the
website” conflicts with the original “Customers should not be able to pay through the website”.
This is a real conflict between two sources that the dataset labelled as a resolved clarification
rather than as a contradiction; it is counted as a false positive here, not hidden.

### 3.3 Optional wording (test split)

Both systems: precision 1.0, recall 1.0, F1 1.0 (2/2). Optional cues are lexical
(`maybe`, `if possible`, `optional`, `nice to have`, …) and handled deterministically.

### 3.4 Latency

| System | Test split mean / p95 | Dev split mean / p95 |
| --- | --- | --- |
| Deterministic baseline | 0.31 / 0.49 ms | 0.34 / 0.51 ms |
| Hybrid — live Gemini call per case | **4,119 / 5,633 ms** | **2,196 / 4,463 ms** |
| Hybrid — cached verdicts (re-run) | 0.24 / 0.41 ms | 0.28 / 0.42 ms |

In the product the verifier is one batched call per analysis (candidate-capped at 20), not one per
requirement, so the per-analysis overhead is one Gemini round-trip (typically 1–5 s, more under
provider load) on top of extraction.

### 3.5 Dev split (tuning set) — for completeness

| System | Accuracy | Macro F1 | FP | FN |
| --- | --- | --- | --- | --- |
| Deterministic baseline | 0.700 | 0.617 | 9 | 9 |
| Hybrid | 0.900 | 0.867 | 3 | 3 |

## 4. Failures and limitations (stated honestly)

1. **Ambiguous quality words are not downgraded by the hybrid.** All three `ambiguous_request`
   failures (`sleek and classy`, `user-friendly`, `affordable`) were rated `entails` by the Gemini
   verifier even though the dataset expects `uncertain`. The pipeline still handles this class via
   the deterministic vague-term lexicon (which marks these words unclear), so the product is not
   broken, but the semantic verifier itself does not reliably detect vague subjective wording.
   Candidate fix (future): include the lexicon's ambiguity flags in the verifier prompt.
2. **Small dataset.** 30 dev + 30 held-out cases, written for this project; it is a curated
   benchmark, not a claim of general accuracy. Results on a single run with a non-deterministic
   model can vary; the cache preserves the exact verdicts that produced these numbers.
3. **The contradiction annotation is judgment-based.** A client answer that conflicts with an
   earlier statement can be labelled either a contradiction or a resolved clarification; the
   dataset labels the resolving-answer case as a clarification, which is why `test-022` is counted
   as a hybrid false positive.
4. **Latency and quota.** The live hybrid adds seconds per analysis and consumes Gemini quota.
   Verdict caching (in-process LRU + `semantic_cache` table) limits repeated cost.
5. **No local NLI model** was evaluated; the comparison is deterministic rules vs rules + Gemini.

## 5. Production note (2026-12-27)

Semantic verification is enabled in production (`SEMANTIC_VERIFICATION_ENABLED=true`, `OCR_ENABLED=true`). The
production API verification confirmed semantic checks from both methods (`rules` and `ai`) in live analyses
(12–14 checks per request on the bakery sample), and the evaluation numbers above were reproduced from the cached
Gemini verdicts after deployment (`scripts/evaluate_semantic.py --split both --system hybrid`). The held-out test
split was evaluated live once; it was not re-tuned after deployment.

## 6. Reproducing the numbers

```bash
cd <repo>
backend/.venv/Scripts/python scripts/evaluate_semantic.py --split both --system hybrid            # cached verdicts → same numbers
backend/.venv/Scripts/python scripts/evaluate_semantic.py --split test --system hybrid --live    # fresh Gemini run (varies slightly)
```
