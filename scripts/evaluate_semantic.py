"""Reproducible semantic-verification evaluation: deterministic baseline vs hybrid (rules + Gemini).

Usage (from the repository root):
    backend/.venv/Scripts/python scripts/evaluate_semantic.py              # evaluate both systems on dev + test
    backend/.venv/Scripts/python scripts/evaluate_semantic.py --live       # refresh cached Gemini verdicts
    backend/.venv/Scripts/python scripts/evaluate_semantic.py --split test --system baseline

What is measured
- Requirement/evidence relation: predicted in {entails, contradicts, not_entailed, uncertain}
  vs the annotated expected relation (macro and per-class precision/recall/F1, accuracy).
- Contradiction detection: annotated cross-source contradictions vs predicted contradictions
  (precision/recall/F1, false positives, false negatives).
- Optional wording: precision/recall for optional=true.
- Latency: deterministic baseline per case; hybrid adds one batched Gemini semantic call per case
  (cached verdicts are reused unless --live).

The annotated dataset lives in evaluation/dataset/{dev,test}.jsonl. `test` is a held-out set
that was not used to tune the rules. Results are written to evaluation/results/ with a timestamp,
the model name and the prompt hash so the run can be reproduced. Actual numbers are reported as
measured; failures are listed, not hidden.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.schemas.analysis import (  # noqa: E402
    AnalysisResponse,
    Contradiction,
    EvidenceSpan,
    FinalClassification,
    Priority,
    QuoteStatus,
    Requirement,
)
from app.services.evidence import locate_quote_in_sources  # noqa: E402
from app.services.input_processor import process_source  # noqa: E402
from app.services.semantic_engine import (  # noqa: E402
    SEMANTIC_SYSTEM_INSTRUCTION,
    SemanticVerifier,
    deterministic_semantic_check,
)
from app.services.validation_engine import detect_rule_contradictions_multi  # noqa: E402

DATASET_DIR = ROOT / "evaluation" / "dataset"
RESULTS_DIR = ROOT / "evaluation" / "results"
RELATIONS = ["entails", "contradicts", "not_entailed", "uncertain"]
PROMPT_HASH = hashlib.sha256(SEMANTIC_SYSTEM_INSTRUCTION.encode()).hexdigest()[:16]


def load_split(split: str) -> list[dict]:
    path = DATASET_DIR / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _requirement_from_case(case: dict) -> tuple[Requirement, list]:
    settings = get_settings()
    sources = []
    for s in case["sources"]:
        sources.append(process_source(s["id"], s.get("kind", "text"), s.get("label", s["id"]), s["text"], settings, min_chars=1, mask_prefix=f"{s['id']}_"))
    req = Requirement(
        id=case["id"],
        title=case["claim"].split(" — ")[0] if " — " in case["claim"] else case["claim"][:40],
        description=case["claim"].split(" — ", 1)[1] if " — " in case["claim"] else case["claim"],
        category="functional",
        proposed_classification="confirmed",
        final_classification=FinalClassification.CONFIRMED,
        source_quote=case["quote"],
        quote_status=QuoteStatus.VERIFIED,
        source_id=case["source_id"],
    )
    status, spans, _src = locate_quote_in_sources(case["quote"], sources, case["source_id"])
    if status in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED):
        req.evidence = spans
    return req, sources


def _predict_baseline(case: dict) -> dict:
    req, sources = _requirement_from_case(case)
    source_by_id = {s.source_id: s for s in sources}
    src_text = source_by_id[case["source_id"]].original_text
    check = deterministic_semantic_check(f"{req.description} {req.title}", req.source_quote, src_text, check_id=req.id, source_id=req.source_id)
    predicted = check.relation
    optional = check.optional
    if not optional and any(w in f"{req.title} {req.description} {req.source_quote}".lower() for w in ("maybe", "perhaps", "possibly", "if possible", "optional", "nice to have", "might", "could add")):
        optional = True
    # Same deterministic rule engine as the product: within-source + cross-source rule contradictions.
    contradictions = detect_rule_contradictions_multi(sources)
    return {"relation": predicted, "optional": optional, "confidence": check.confidence, "contradictions": [(c.quote_a, c.quote_b, c.source_a_id, c.source_b_id) for c in contradictions], "explanation": check.explanation}


async def _predict_hybrid(case: dict, verifier: SemanticVerifier, live: bool, cache: dict) -> dict:
    base = _predict_baseline(case)
    req, sources = _requirement_from_case(case)
    cache_key = hashlib.sha256(
        json.dumps({"claim": case["claim"], "quote": case["quote"], "sources": [(s["id"], s["text"]) for s in case["sources"]]}, sort_keys=True).encode()
    ).hexdigest()
    verdict = None
    if not live and cache_key in cache:
        verdict = cache[cache_key]
    else:
        try:
            checks, raw_contra, model = await verifier.verify([req], sources)
            check = checks.get(req.id)
            verdict = {
                "relation": check.relation if check else base["relation"],
                "optional": bool(check.optional) if check else base["optional"],
                "clarity": getattr(check, "clarity", "clear") if check else "clear",
                "confidence": float(check.confidence) if check else 0.0,
                "explanation": (check.explanation if check else "")[:300],
                "contradictions": [
                    {"quote_a": c.quote_a, "quote_b": c.quote_b, "source_a": c.source_a, "source_b": c.source_b, "confidence": c.confidence, "explanation": c.explanation}
                    for c in raw_contra
                ],
                "model": model,
            }
        except Exception as exc:  # noqa: BLE001
            verdict = {"relation": base["relation"], "optional": base["optional"], "confidence": 0.0, "explanation": f"verifier failed: {type(exc).__name__}", "contradictions": [], "model": "error"}
        cache[cache_key] = verdict
    # Hybrid integration rule (same as the pipeline): deterministic baseline can override only when
    # it is certain (contradicts/not_entailed with confidence >= 0.8) or optional; AI verdict is
    # accepted for meaning-level cases and verified against the exact quote.
    relation = verdict["relation"]
    optional = bool(verdict.get("optional") or base["optional"])
    vague_clarity = verdict.get("clarity") == "vague"
    # Integration rule (mirrors the pipeline): when the AI verifier is uncertain but the deterministic
    # baseline found a high-confidence contradiction (negation polarity mismatch), keep the
    # deterministic verdict. The AI handles meaning-level cases (paraphrase, indirect conflicts).
    base_conf = float(base.get("confidence", 0.0))
    if relation == "uncertain" and base["relation"] == "contradicts" and base_conf >= 0.7:
        relation = "contradicts"
    # Support and clarity are separate: a supported claim whose wording is vague (clarity="vague")
    # is not actionable, so it is reported as uncertain (needs clarification) rather than entailed.
    if vague_clarity and relation == "entails":
        relation = "uncertain"
    if optional:
        relation = "uncertain"
    contradictions = list(base["contradictions"])
    for c in verdict.get("contradictions", []):
        # Verify every cited quote exists in a source before accepting it.
        sa, _, _ = locate_quote_in_sources(c["quote_a"], sources, c.get("source_a") or "")
        sb, _, _ = locate_quote_in_sources(c["quote_b"], sources, c.get("source_b") or "")
        if sa in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED) and sb in (QuoteStatus.VERIFIED, QuoteStatus.NORMALIZED):
            contradictions.append((c["quote_a"], c["quote_b"], c.get("source_a", ""), c.get("source_b", "")))
    return {"relation": relation, "optional": optional, "contradictions": contradictions, "explanation": verdict.get("explanation", ""), "model": verdict.get("model", "")}


def _contradiction_match(pred: tuple, expected: dict) -> bool:
    """A predicted conflict matches an annotated pair when both sides refer to the same two
    statements (either order) and, when the annotation names sources, they are the same sources."""
    qa, qb = pred[0].strip().lower(), pred[1].strip().lower()
    ea, eb = expected["quote_a"].strip().lower(), expected["quote_b"].strip().lower()
    same_order = (qa in eb or eb in qa) and (qb in ea or ea in qb)
    swapped = (qa in ea or ea in qa) and (qb in eb or eb in qb)
    if not (same_order or swapped):
        return False
    if expected.get("source_a") and pred[2] and pred[2] != expected["source_a"]:
        return False
    if expected.get("source_b") and pred[3] and pred[3] != expected["source_b"]:
        return False
    return True


def _metrics(pairs: list[tuple[str, str]]) -> dict:
    total = len(pairs)
    correct = sum(1 for p, e in pairs if p == e)
    per_class = {}
    for cls in RELATIONS:
        tp = sum(1 for p, e in pairs if p == cls and e == cls)
        fp = sum(1 for p, e in pairs if p == cls and e != cls)
        fn = sum(1 for p, e in pairs if p != cls and e == cls)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_class[cls] = {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3), "support": sum(1 for _, e in pairs if e == cls), "tp": tp, "fp": fp, "fn": fn}
    macro_f1 = sum(v["f1"] for v in per_class.values()) / len(RELATIONS)
    macro_p = sum(v["precision"] for v in per_class.values()) / len(RELATIONS)
    macro_r = sum(v["recall"] for v in per_class.values()) / len(RELATIONS)
    return {
        "cases": total,
        "accuracy": round(correct / total, 3) if total else 0.0,
        "macro_precision": round(macro_p, 3),
        "macro_recall": round(macro_r, 3),
        "macro_f1": round(macro_f1, 3),
        "per_class": per_class,
        "false_positives": sum(v["fp"] for v in per_class.values()),
        "false_negatives": sum(v["fn"] for v in per_class.values()),
    }


def _contradiction_metrics(preds: list[list[tuple]], cases: list[dict]) -> dict:
    tp = fp = fn = 0
    fp_examples: list[dict] = []
    fn_examples: list[dict] = []
    for pred, case in zip(preds, cases, strict=False):
        expected = case.get("expected_contradictions", [])
        matched_expected: set[int] = set()
        # Report each distinct predicted conflict once (duplicate detector outputs are not
        # separate false positives; the pipeline dedupes them before display).
        seen_pred: list[tuple] = []
        for p in pred:
            key = (str(p[0]).strip().lower(), str(p[1]).strip().lower())
            if any((key[0] in s[0] or s[0] in key[0]) and (key[1] in s[1] or s[1] in key[1]) for s in seen_pred):
                continue
            seen_pred.append(key)
            hit = next((i for i, e in enumerate(expected) if i not in matched_expected and _contradiction_match(p, e)), None)
            if hit is not None:
                matched_expected.add(hit)
                tp += 1
            else:
                fp += 1
                fp_examples.append({"id": case["id"], "category": case["category"], "quote_a": str(p[0])[:120], "quote_b": str(p[1])[:120]})
        for i, e in enumerate(expected):
            if i not in matched_expected:
                fn += 1
                fn_examples.append({"id": case["id"], "category": case["category"], "quote_a": e["quote_a"][:120], "quote_b": e["quote_b"][:120]})
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn, "fp_examples": fp_examples[:12], "fn_examples": fn_examples[:12]}


def _optional_metrics(preds: list[bool], cases: list[dict]) -> dict:
    tp = fp = fn = 0
    for p, c in zip(preds, cases, strict=False):
        e = bool(c.get("expected_optional"))
        if p and e:
            tp += 1
        elif p and not e:
            fp += 1
        elif not p and e:
            fn += 1
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn}


def _category_breakdown(cases: list[dict], preds: list[str]) -> dict:
    out: dict[str, dict] = {}
    for c, p in zip(cases, preds, strict=False):
        cat = c["category"]
        entry = out.setdefault(cat, {"n": 0, "correct": 0})
        entry["n"] += 1
        if p == c["expected_relation"]:
            entry["correct"] += 1
    for v in out.values():
        v["accuracy"] = round(v["correct"] / v["n"], 3) if v["n"] else 0.0
    return out


async def evaluate(split: str, live: bool, cache: dict, verifier: SemanticVerifier | None) -> dict:
    cases = load_split(split)
    base_preds, hybrid_preds, base_lat, hybrid_lat = [], [], [], []
    base_opt, hybrid_opt, base_contra, hybrid_contra = [], [], [], []
    details = []
    for case in cases:
        t0 = time.perf_counter()
        b = _predict_baseline(case)
        base_lat.append((time.perf_counter() - t0) * 1000)
        base_preds.append(b["relation"])
        base_opt.append(bool(b["optional"]))
        base_contra.append(b["contradictions"])
        if verifier is not None:
            t1 = time.perf_counter()
            h = await _predict_hybrid(case, verifier, live, cache)
            hybrid_lat.append((time.perf_counter() - t1) * 1000)
            hybrid_preds.append(h["relation"])
            hybrid_opt.append(bool(h["optional"]))
            hybrid_contra.append(h["contradictions"])
            details.append({
                "id": case["id"], "category": case["category"], "expected": case["expected_relation"],
                "baseline": b["relation"], "hybrid": h["relation"], "hybrid_optional": bool(h["optional"]),
                "hybrid_model": h.get("model", ""), "explanation": h.get("explanation", ""),
                "correct_baseline": b["relation"] == case["expected_relation"],
                "correct_hybrid": h["relation"] == case["expected_relation"],
            })
    result = {
        "split": split,
        "cases": len(cases),
        "baseline": {
            "relation": _metrics(list(zip(base_preds, [c["expected_relation"] for c in cases], strict=False))),
            "contradiction": _contradiction_metrics(base_contra, cases),
            "optional": _optional_metrics(base_opt, cases),
            "latency_ms": {"mean": round(sum(base_lat) / len(base_lat), 2) if base_lat else 0, "p95": round(sorted(base_lat)[int(len(base_lat) * 0.95) - 1], 2) if base_lat else 0},
            "by_category": _category_breakdown(cases, base_preds),
        },
    }
    if verifier is not None:
        result["hybrid"] = {
            "relation": _metrics(list(zip(hybrid_preds, [c["expected_relation"] for c in cases], strict=False))),
            "contradiction": _contradiction_metrics(hybrid_contra, cases),
            "optional": _optional_metrics(hybrid_opt, cases),
            "latency_ms": {"mean": round(sum(hybrid_lat) / len(hybrid_lat), 2) if hybrid_lat else 0, "p95": round(sorted(hybrid_lat)[int(len(hybrid_lat) * 0.95) - 1], 2) if hybrid_lat else 0},
            "by_category": _category_breakdown(cases, hybrid_preds),
            "failures": [d for d in details if not d["correct_hybrid"]],
        }
    result["baseline_failures"] = [d for d in details if not d["correct_baseline"]] if details else [
        {"id": c["id"], "category": c["category"], "expected": c["expected_relation"], "baseline": p}
        for c, p in zip(cases, base_preds, strict=False) if p != c["expected_relation"]
    ]
    return result


def _markdown(summary: dict) -> str:
    lines = [f"# Semantic evaluation results — {summary['generated_at']}", ""]
    lines.append(f"- Model: `{summary['model']}` · prompt hash `{summary['prompt_hash']}` · live Gemini refresh: {summary['live']}")
    lines.append(f"- Dataset: `evaluation/dataset/` (dev = tuning, test = held-out)")
    lines.append("")
    for split in ("dev", "test"):
        if split not in summary["results"]:
            continue
        r = summary["results"][split]
        lines.append(f"## Split: {split} ({r['cases']} cases)")
        lines.append("")
        lines.append("| System | Accuracy | Macro precision | Macro recall | Macro F1 | FP | FN | Latency mean / p95 (ms) |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for sys_name in ("baseline", "hybrid"):
            if sys_name not in r:
                continue
            m = r[sys_name]["relation"]
            lat = r[sys_name]["latency_ms"]
            lines.append(f"| {sys_name} | {m['accuracy']} | {m['macro_precision']} | {m['macro_recall']} | {m['macro_f1']} | {m['false_positives']} | {m['false_negatives']} | {lat['mean']} / {lat['p95']} |")
        lines.append("")
        for sys_name in ("baseline", "hybrid"):
            if sys_name not in r:
                continue
            lines.append(f"### {split} — {sys_name} per-class relation metrics")
            lines.append("")
            lines.append("| Class | Precision | Recall | F1 | Support |")
            lines.append("| --- | --- | --- | --- | --- |")
            for cls, v in r[sys_name]["relation"]["per_class"].items():
                lines.append(f"| {cls} | {v['precision']} | {v['recall']} | {v['f1']} | {v['support']} |")
            c = r[sys_name]["contradiction"]
            o = r[sys_name]["optional"]
            lines.append("")
            lines.append(f"- Contradiction detection: precision {c['precision']}, recall {c['recall']}, F1 {c['f1']} (TP {c['tp']}, FP {c['fp']}, FN {c['fn']})")
            lines.append(f"- Optional wording: precision {o['precision']}, recall {o['recall']}, F1 {o['f1']} (TP {o['tp']}, FP {o['fp']}, FN {o['fn']})")
            lines.append("")
        lines.append(f"### {split} — by category (accuracy)")
        lines.append("")
        cats = sorted({k for s in ("baseline", "hybrid") if s in r for k in r[s]["by_category"]})
        lines.append("| Category | n | baseline | hybrid |")
        lines.append("| --- | --- | --- | --- |")
        for cat in cats:
            b = r["baseline"]["by_category"].get(cat, {})
            h = r.get("hybrid", {}).get("by_category", {}).get(cat, {})
            lines.append(f"| {cat} | {b.get('n', '')} | {b.get('accuracy', '')} | {h.get('accuracy', '')} |")
        lines.append("")
        failures = r.get("hybrid", {}).get("failures") if "hybrid" in r else r["baseline_failures"]
        lines.append(f"### {split} — failures ({len(failures or [])})")
        lines.append("")
        for f in failures or []:
            lines.append(f"- `{f['id']}` ({f['category']}): expected `{f['expected']}`, got `{f.get('hybrid', f.get('baseline'))}`")
        lines.append("")
    return "\n".join(lines) + "\n"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate semantic verification: deterministic baseline vs hybrid")
    parser.add_argument("--live", action="store_true", help="Refresh Gemini verdicts instead of using the cached verdicts")
    parser.add_argument("--split", choices=["dev", "test", "both"], default="both")
    parser.add_argument("--system", choices=["both", "baseline", "hybrid"], default="both")
    args = parser.parse_args()

    settings = get_settings()
    cache_path = RESULTS_DIR / "gemini_verdicts_cache.json"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    cache: dict = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    use_hybrid = args.system in ("both", "hybrid")
    verifier = SemanticVerifier(settings) if use_hybrid and settings.gemini_api_key.strip() else None
    if use_hybrid and verifier is None:
        print("GEMINI_API_KEY not configured — evaluating the deterministic baseline only.", file=sys.stderr)

    splits = ["dev", "test"] if args.split == "both" else [args.split]
    results = {}
    for split in splits:
        t0 = time.perf_counter()
        results[split] = await evaluate(split, args.live, cache, verifier)
        print(f"[{split}] evaluated {results[split]['cases']} cases in {time.perf_counter() - t0:.1f}s")

    cache_path.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
    now = datetime.now(UTC)
    summary = {
        "generated_at": now.isoformat(timespec="seconds"),
        "model": settings.gemini_model,
        "prompt_hash": PROMPT_HASH,
        "live": bool(args.live),
        "results": results,
    }
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    (RESULTS_DIR / f"eval_{stamp}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (RESULTS_DIR / "latest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    md = _markdown(summary)
    (RESULTS_DIR / "latest.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
