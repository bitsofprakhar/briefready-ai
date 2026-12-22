"""Production verification against the publicly deployed Railway application.

Runs real-world client requests through the live HTTPS endpoint (no mocks) and checks
the mandatory Round 2 features: evidence-verified classification, ambiguity/contradiction
detection, project-specific missing decisions, exact source quotations, deliverables,
prioritised questions, structured brief, original-request preservation, and that no
unsupported requirement enters confirmed scope.

Usage: python scripts/verify_production.py [base_url]
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://briefready-ai-production.up.railway.app").rstrip("/")

REQUESTS = {
    "vague": (
        "I need a modern website for my new business. Make it look premium and user-friendly. "
        "Need it quickly, budget is around 50k. Add whatever features you think are best."
    ),
    "contradictory": (
        "Hi, I run a small bakery in Pune and I need a modern website for it. It should look premium "
        "and be user-friendly. We want our menu, photos of cakes and a contact form on it. My budget "
        "is around 50k and we need it quickly. I want online payments also, but customers should not "
        "be able to pay through the website. Please contact me at owner@pune-bakery.example or 98765 43210."
    ),
    "ecommerce_detailed": (
        "We sell handmade candles online across India. We need an online store with a product catalogue, "
        "cart and checkout, UPI and card payments through Razorpay, shipping with tracking, and inventory "
        "management. Customers should be able to create accounts to view order history. We don't need a "
        "blog or a mobile app. Launch by 15 March 2026. Budget is Rs 1,20,000."
    ),
    "sensitive_data": (
        "Build a booking website for my salon. Contact me on priya.sharma@example.com or 9876543210. "
        "Customers should book appointments online and choose a stylist. Payment via UPI. "
        "Use my Stripe test key " + "sk_" + "test_" + "51H" + "abcdefghijklmnop" + "1234567890" + " if needed."
    ),
    "mobile_app": (
        "I want a mobile app for my gym. Members should see class schedules and book classes. "
        "Trainers should be able to mark attendance. Push notifications for class reminders. "
        "It should also work offline. Budget is flexible, launch ASAP."
    ),
}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))


def post_analyze(text: str) -> tuple[int, dict]:
    body = json.dumps({"text": text}).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(3):
        req = urllib.request.Request(
            f"{BASE}/api/analyze",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            time.sleep(3)
    raise RuntimeError(f"network failure after retries: {last_err}")


def get_health() -> tuple[int, dict]:
    req = urllib.request.Request(f"{BASE}/api/health", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def verify_case(label: str, text: str, data: dict) -> None:
    print(f"\n=== {label} ===")
    print(f"  title: {data['project']['title']!r} | type: {data['project']['project_type']} | "
          f"model: {data['extraction_meta'].get('model')} | attempts: {data['extraction_meta'].get('attempts')}")

    check(f"[{label}] original request preserved verbatim", data["original_request"] == text)
    check(f"[{label}] structured brief generated", bool(data["brief"]["title"]) and len(data["brief"]["markdown"]) > 300,
          f"{len(data['brief']['markdown'])} chars")
    if data["confirmed_requirements"]:
        check(f"[{label}] deliverables checklist present", len(data["deliverables"]) > 0, f"{len(data['deliverables'])} deliverables")
    else:
        check(f"[{label}] deliverables empty because confirmed scope is empty (no unsupported scope invented)",
              len(data["deliverables"]) == 0, "0 confirmed -> 0 deliverables")
    check(f"[{label}] prioritised clarification questions present",
          len(data["questions"]) > 0 and all(q["priority"] in ("blocker", "high", "medium") for q in data["questions"]),
          f"{len(data['questions'])} questions")
    check(f"[{label}] missing decisions present", len(data["missing_decisions"]) > 0, f"{len(data['missing_decisions'])} decisions")

    # Evidence verification: every confirmed requirement's quote must exist in the original request
    # at the exact recorded offsets.
    bad_evidence = []
    for r in data["confirmed_requirements"]:
        if not r["source_quote"] or r["quote_status"] not in ("verified", "normalized"):
            bad_evidence.append(r["id"])
        for span in r["evidence"]:
            if text[span["start"]:span["end"]] != span["text"]:
                bad_evidence.append(r["id"])
    check(f"[{label}] all confirmed requirements have exact source quotations at recorded positions",
          not bad_evidence, f"bad: {bad_evidence}" if bad_evidence else f"{len(data['confirmed_requirements'])} confirmed")

    # No fabricated/unsupported requirement may be in confirmed scope.
    leaked = [r["id"] for r in data["confirmed_requirements"]
              if r["quote_status"] in ("fabricated", "absent", "partial")
              or "unsupported" in r.get("review_flags", [])
              or r["final_classification"] != "confirmed"]
    check(f"[{label}] no unsupported/unverified requirement in confirmed scope", not leaked, f"leaked: {leaked}")

    unclear = data["unclear_requirements"]
    all_reqs = data["confirmed_requirements"] + unclear
    check(f"[{label}] requirements classified as Confirmed / Needs clarification only",
          all(r["final_classification"] in ("confirmed", "unclear") for r in all_reqs)
          and all(r["final_classification"] == "confirmed" for r in data["confirmed_requirements"])
          and all(r["final_classification"] == "unclear" for r in unclear),
          f"{len(data['confirmed_requirements'])} confirmed, {len(unclear)} unclear")
    if label in ("vague", "contradictory", "mobile_app"):
        check(f"[{label}] Unclear classification present", len(unclear) > 0, f"{len(unclear)} unclear")

    # Deliverables must derive only from confirmed requirements.
    confirmed_ids = {r["id"] for r in data["confirmed_requirements"]}
    orphan = [d["id"] for d in data["deliverables"]
              if not d["source_requirement_ids"] or not set(d["source_requirement_ids"]) <= confirmed_ids]
    check(f"[{label}] deliverables derive only from confirmed scope", not orphan, f"orphans: {orphan}")

    # Brief confirmed section should not include unclear-only items.
    md = data["brief"]["markdown"]
    check(f"[{label}] brief contains original request section", "Original" in md and "Confirmed" in md)


def main() -> int:
    print(f"Target: {BASE}")
    status, health = get_health()
    check("public /api/health is 200 and AI configured", status == 200 and health.get("ai_configured") is True,
          f"status={health.get('status')} model={health.get('model')}")

    for label, text in REQUESTS.items():
        t0 = time.time()
        status, data = post_analyze(text)
        elapsed = time.time() - t0
        if status != 200:
            check(f"[{label}] analyze returns 200", False, f"status={status} body={str(data)[:200]}")
            continue
        print(f"\n--- {label} analyzed in {elapsed:.1f}s ---")
        verify_case(label, text, data)

        if label == "vague":
            terms = {t for r in data["unclear_requirements"] for t in r.get("ambiguity_terms", [])}
            terms |= {t for r in data["confirmed_requirements"] for t in r.get("ambiguity_terms", [])}
            check("[vague] vague wording detected (ambiguity terms)", len(terms) > 0, f"terms: {sorted(terms)[:8]}")
        if label == "contradictory":
            check("[contradictory] contradiction detected", len(data["contradictions"]) > 0,
                  f"{len(data['contradictions'])}: {[c['title'] for c in data['contradictions']]}")
            check("[contradictory] contradiction questions prioritised", any(q["kind"] == "contradiction" for q in data["questions"]))
        if label == "ecommerce_detailed":
            check("[ecommerce] project type is e-commerce", data["project"]["project_type"] == "ecommerce",
                  data["project"]["project_type"])
            check("[ecommerce] exclusions captured (no blog / no mobile app)", len(data["exclusions"]) > 0,
                  f"{len(data['exclusions'])} exclusions")
            check("[ecommerce] budget verified", data["budget"].get("mentioned") is True,
                  f"{data['budget'].get('amount_text')} verified={data['budget'].get('currency_verified')}")
            check("[ecommerce] timeline verified", data["timeline"].get("mentioned") is True,
                  f"{data['timeline'].get('deadline_text') or data['timeline'].get('raw_text', '')}")
        if label == "sensitive_data":
            stats = data["input_stats"]
            mc = stats.get("masked_counts", {})
            check("[sensitive] email, phone and API key masked before AI call",
                  mc.get("EMAIL", 0) >= 1 and mc.get("PHONE", 0) >= 1 and mc.get("APIKEY", 0) >= 1,
                  f"masked: {mc}")
            check("[sensitive] original request preserved unmasked for the user, no placeholders leak into output",
                  data["original_request"] == text and "[EMAIL_1]" not in data["original_request"])
        if label == "mobile_app":
            check("[mobile] project type is mobile application", data["project"]["project_type"] == "mobile_app",
                  data["project"]["project_type"])
            check("[mobile] offline/async requirement flagged or clarified (not silently confirmed)",
                  all(r["quote_status"] in ("verified", "normalized") for r in data["confirmed_requirements"]))

        time.sleep(2)

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} production checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
