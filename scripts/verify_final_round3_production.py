"""Production verification of the final Round 3 fixes (real deployed API, no mocks).

Checks: server-side answer locking, partial submission + later submission, insufficient-answer
validation, responses vs resolved progress, readability of the regenerated brief, link expiry
metadata, and cleanup of the verification project.

Usage: python scripts/verify_final_round3_production.py [base_url]
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://briefready-ai-production.up.railway.app").rstrip("/")
TEXT = (
    "I need a mobile app for my yoga studio on Android and iOS using Flutter. Students should sign up with "
    "phone OTP, book classes, get push notifications and pay for classes through Razorpay. It needs to be "
    "fast and scalable. We also need an admin panel for the studio staff."
)
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))


def call(method: str, path: str, body=None, headers: dict | None = None, timeout: int = 180) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    h = dict(headers or {})
    if data is not None:
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def wait(owner: str, pid: str, pred, timeout: int = 180) -> dict:
    h = {"Authorization": f"Bearer {owner}"}
    deadline = time.time() + timeout
    state = {}
    while time.time() < deadline:
        _, state = call("GET", f"/api/projects/{pid}", headers=h)
        if pred(state):
            return state
        time.sleep(2)
    return state


def main() -> int:
    print(f"Target: {BASE}")
    status, state = call("POST", "/api/projects", {"text": TEXT})
    check("project created", status == 200 and bool(state.get("owner_key")), f"status={status}")
    if status != 200:
        return 1
    owner, pid = state["owner_key"], state["project"]["id"]
    H = {"Authorization": f"Bearer {owner}"}
    try:
        state = wait(owner, pid, lambda s: s.get("analysis_status") in ("completed", "failed"))
        check("analysis completed", state.get("analysis_status") == "completed", f"status={state.get('analysis_status')}")
        by_key = {}
        for q in state.get("questions", []):
            by_key.setdefault(q.get("related_decision_key"), q)
        targets = [by_key[k] for k in ("backend_data", "app_store", "budget_range", "timeline_deadline") if k in by_key]
        check("four decision questions available", len(targets) == 4, ",".join(q["related_decision_key"] for q in targets))
        if len(targets) < 4:
            return 1

        # --- Round 1: answer all four with insufficient answers -> 4/4 responses, 0/4 resolved.
        status, rnd = call("POST", f"/api/projects/{pid}/rounds", {"question_ids": [q["id"] for q in targets], "expires_in_days": 7}, H)
        check("round 1 created with 7-day validity metadata", status == 201 and rnd.get("share_token", {}).get("validity_days") == 7 and bool(rnd.get("server_time")), f"status={status}")
        token = rnd["token"]
        _, view = call("GET", f"/api/client/{token}")
        check("link expiry is server-timestamp based and consistent", view.get("validity_days") == 7 and view.get("expires_at") and (not view.get("server_time") or view["server_time"] <= view["expires_at"]), f"days={view.get('validity_days')}")
        insuff = [{"question_id": q["id"], "answer_text": text} for q, text in zip(targets, ["n.a", "TBD", "Not sure", "Maybe"], strict=True)]
        status, sub = call("POST", f"/api/client/{token}/answers", {"answers": insuff}, {"Idempotency-Key": f"final-bad-{int(time.time())}"})
        check("insufficient answers accepted as history", status == 202, f"status={status}")
        state = wait(owner, pid, lambda s: s.get("analysis_status") == "completed" and s.get("analysis_version", 0) >= 2)
        clar = state.get("clarification", {})
        check("responses 4/4 but resolved 0/4 after insufficient answers", clar.get("responses_received") == 4 and clar.get("questions_resolved") == 0, json.dumps(clar))
        check("status is further clarification required", clar.get("status") == "further_clarification_required", str(clar.get("status_label")))
        check("project state exposes pending brief readiness", state.get("brief_readiness", {}).get("ready") is False and "Clarification Pending" in state.get("brief_readiness", {}).get("label", ""), state.get("brief_readiness", {}).get("label", ""))
        r1 = next(r for r in state.get("rounds", []) if r["id"] == rnd["id"])
        r1p = r1.get("progress", {})
        check("round progress separates answered and resolved", r1p.get("answered") == 4 and r1p.get("resolved") == 0, json.dumps(r1p))

        # --- Immutability: modifying a submitted answer is refused server-side.
        status, locked = call("POST", f"/api/client/{token}/answers", {"answers": [{"question_id": targets[0]["id"], "answer_text": "Build a new FastAPI backend using PostgreSQL."}]}, {"Idempotency-Key": f"final-mod-{int(time.time())}"})
        check("submitted answer cannot be modified in the same round", status == 409 and locked.get("error", {}).get("code") == "answer_locked", f"status={status} code={locked.get('error', {}).get('code')}")
        check("no technical submission-key message exposed", "submission key" not in locked.get("error", {}).get("message", "").lower())

        # --- Round 2: valid answers resolve all four; history preserved; brief uses latest evidence.
        status, state2 = call("GET", f"/api/projects/{pid}", headers=H)
        follow = [q for q in state2.get("questions", []) if q.get("related_decision_key") in ("backend_data", "app_store", "budget_range", "timeline_deadline")]
        status, rnd2 = call("POST", f"/api/projects/{pid}/rounds", {"question_ids": [q["id"] for q in follow], "expires_in_days": 7}, H)
        check("round 2 created for unresolved decisions", status == 201 and rnd2.get("round_number") == 2, f"status={status}")
        _, view2 = call("GET", f"/api/client/{rnd2['token']}")
        # Map each shared question id to its decision via the owner-side round (the public client
        # view deliberately carries no decision identifiers).
        _, owner_round2 = call("GET", f"/api/projects/{pid}/rounds/{rnd2['id']}", headers=H)
        decision_by_qid = {q["question_id"]: q.get("related_decision_key", "") for q in owner_round2.get("questions", [])}
        valid = {
            "backend_data": "Build a new FastAPI backend using PostgreSQL.",
            "app_store": "Both developer accounts already exist. Include app store submission.",
            "budget_range": "The maximum budget is Rs 1,50,000.",
            "timeline_deadline": "The fixed launch deadline is 15 March 2027.",
        }
        answers = [{"question_id": q["question_id"], "answer_text": valid[decision_by_qid[q["question_id"]]]} for q in view2["questions"] if decision_by_qid.get(q["question_id"]) in valid]
        check("round 2 shared questions mapped to decisions", len(answers) == 4, f"{len(answers)} answer(s)")
        status, sub2 = call("POST", f"/api/client/{rnd2['token']}/answers", {"answers": answers}, {"Idempotency-Key": f"final-good-{int(time.time())}"})
        check("valid round 2 answers accepted", status == 202, f"status={status}")
        state3 = wait(owner, pid, lambda s: s.get("analysis_status") == "completed" and s.get("analysis_version", 0) >= 3)
        clar3 = state3.get("clarification", {})
        check("round 2 resolves all shared questions", clar3.get("questions_resolved") == 4 and clar3.get("responses_complete") is True, json.dumps(clar3))
        history = next(r for r in state3.get("rounds", []) if r["round_number"] == 1)
        check("round 1 answers remain intact in history", [q["answer_text"] for q in history["questions"] if q["answer_text"]] and "n.a" in [q["answer_text"] for q in history["questions"]], ",".join(q["answer_text"] for q in history["questions"]))
        brief = state3.get("current_brief", {}).get("markdown", "")
        check("brief has no internal clarification_answer term", "clarification_answer" not in brief)
        check("brief uses readable source labels", "Client clarification" in brief and "Original client request" in brief)
        check("regenerated brief reflects latest verified evidence", "1,50,000" in brief and "15 March 2027" in brief)
        active_answers = [s["text"] for s in state3.get("analysis", {}).get("sources", []) if s.get("kind") == "clarification_answer"]
        check("active evidence uses latest answers only", any("1,50,000" in t for t in active_answers) and "n.a" not in active_answers, f"{len(active_answers)} active answer source(s)")
        readiness = state3.get("brief_readiness", {})
        check("brief readiness uses dynamic real counts", readiness.get("label") in ("Ready for Final Review", "Draft Brief — Clarification Pending") and (readiness.get("ready") is True or readiness.get("unresolved_questions") == 0), json.dumps(readiness))
    finally:
        status, _ = call("DELETE", f"/api/projects/{pid}", headers=H)
        check("verification project cleaned up", status == 200, f"status={status}")

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} final Round 3 production checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
