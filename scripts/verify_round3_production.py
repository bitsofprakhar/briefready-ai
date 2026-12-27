"""Round 3 production verification against a running BriefReady AI deployment.

Exercises the persistent clarification workflow over the public API (no mocks):
health/persistence -> project create -> analysis -> secure link -> client view -> partial answer
-> revalidation -> resolution -> brief version -> link revocation.

Usage: python scripts/verify_round3_production.py [base_url]
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://briefready-ai-production.up.railway.app").rstrip("/")
TEXT = (
    "Hi, I run a small bakery in Pune and I need a modern website for it. We want our menu, photos of cakes "
    "and a contact form. My budget is around 50k and we need it quickly. I want online payments also, but "
    "customers should not be able to pay through the website."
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
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else {"raw": raw})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:  # noqa: BLE001
            return exc.code, {"raw": raw}


def wait_for(owner: str, project_id: str, predicate, timeout: int = 150) -> dict:
    headers = {"Authorization": f"Bearer {owner}"}
    deadline = time.time() + timeout
    state: dict = {}
    while time.time() < deadline:
        _, state = call("GET", f"/api/projects/{project_id}", headers=headers)
        if predicate(state):
            return state
        time.sleep(2)
    return state


def main() -> int:
    print(f"Target: {BASE}")
    status, health = call("GET", "/api/health")
    check("health is 200 with AI and database ready", status == 200 and health.get("ai_configured") is True and health.get("db_ok") is True,
          f"status={health.get('status')} db_ok={health.get('db_ok')} model={health.get('model')} version={health.get('version')}")
    check("semantic verification reported enabled", health.get("semantic_enabled") is True)

    status, state = call("POST", "/api/projects", {"text": TEXT})
    check("project created (persistent)", status == 200 and bool(state.get("owner_key")) and state.get("project", {}).get("id"), f"status={status}")
    if status != 200:
        return 1
    owner, pid = state["owner_key"], state["project"]["id"]
    headers = {"Authorization": f"Bearer {owner}"}

    state = wait_for(owner, pid, lambda s: s.get("analysis_status") in ("completed", "failed"))
    check("initial analysis completes", state.get("analysis_status") == "completed", f"status={state.get('analysis_status')} error={state.get('analysis_error')}")
    analysis = state.get("analysis") or {}
    check("analysis has confirmed requirements with verified quotes", any(r.get("quote_status") in ("verified", "normalized") for r in analysis.get("confirmed_requirements", [])),
          f"{len(analysis.get('confirmed_requirements', []))} confirmed, {len(analysis.get('unclear_requirements', []))} unclear")
    check("contradiction detected and surfaced as a question", any(c.get("detected_by") in ("rules", "semantic", "ai") for c in analysis.get("contradictions", [])) and any(q.get("kind") == "contradiction" for q in analysis.get("questions", [])),
          f"{len(analysis.get('contradictions', []))} contradiction(s), {len(analysis.get('questions', []))} question(s)")
    checks = [c for r in analysis.get("confirmed_requirements", []) + analysis.get("unclear_requirements", []) for c in r.get("semantic_checks", [])]
    check("semantic verification explanations present", len(checks) > 0, f"{len(checks)} check(s); methods={sorted({c.get('method') for c in checks})}")

    # Unauthorized access is rejected
    s_unauth, _ = call("GET", f"/api/projects/{pid}")
    s_wrong, _ = call("GET", f"/api/projects/{pid}", headers={"Authorization": "Bearer not-the-owner"})
    check("owner key required (401 without key, 404 with a wrong key)", s_unauth == 401 and s_wrong == 404, f"{s_unauth}/{s_wrong}")

    # Share the contradiction question (and the budget question if present)
    questions = state.get("questions", [])
    contradiction_q = next((q for q in questions if q["kind"] == "contradiction"), None)
    budget_q = next((q for q in questions if q.get("related_decision_key") == "budget_range"), None)
    selected = [q["id"] for q in (contradiction_q, budget_q) if q]
    if not selected:
        check("at least one question available to share", False, "no contradiction/budget question generated")
        return 1
    status, rnd = call("POST", f"/api/projects/{pid}/rounds", {"question_ids": selected, "expires_in_days": 1, "context_message": "Please confirm these details."}, headers)
    check("clarification round + secure link created", status == 201 and "/c/" in rnd.get("share_url", ""), f"round={rnd.get('round_number')} questions={len(selected)}")
    token = rnd.get("token", "")
    token_id = (rnd.get("share_token") or {}).get("id", "")

    status, view = call("GET", f"/api/client/{token}")
    check("client link opens without login and exposes only shared questions", status == 200 and len(view.get("questions", [])) == len(selected) and "owner_key" not in view,
          f"{len(view.get('questions', []))} shared of {len(questions)} questions")
    check("client view does not expose the original request text", TEXT[:40] not in json.dumps(view))
    status, bad = call("GET", "/api/client/not-a-real-token")
    check("invalid link is rejected", status == 404 and bad.get("error", {}).get("code") == "link_invalid", f"status={status}")

    answers = []
    for q in view.get("questions", []):
        if q["kind"] == "contradiction":
            answers.append({"question_id": q["question_id"], "answer_text": "Customers only submit orders and pay outside the website. No online payments on the site."})
        elif "budget" in q["question"].lower():
            answers.append({"question_id": q["question_id"], "answer_text": "The budget is Rs 50,000 including hosting for one year."})
    if not answers:
        answers = [{"question_id": view["questions"][0]["question_id"], "answer_text": "Yes, please proceed with the standard approach for this."}]
    idem = f"verify-{int(time.time())}"
    status, sub = call("POST", f"/api/client/{token}/answers", {"answers": answers}, {"Idempotency-Key": idem})
    check("client answer accepted", status == 202 and len(sub.get("submission", {}).get("accepted_question_ids", [])) == len(answers), f"status={status}")
    status2, dup = call("POST", f"/api/client/{token}/answers", {"answers": answers}, {"Idempotency-Key": idem})
    check("duplicate submission is idempotent (no second job)", status2 == 200 and dup.get("created") is False, f"status={status2} created={dup.get('created')}")

    state = wait_for(owner, pid, lambda s: s.get("analysis_version", 0) >= 2 and s.get("analysis_status") == "completed")
    check("revalidation completed and created analysis v2", state.get("analysis_version", 0) >= 2 and state.get("analysis_status") == "completed",
          f"version={state.get('analysis_version')} status={state.get('analysis_status')}")
    round1 = next((r for r in state.get("rounds", []) if r["round_number"] == 1), {})
    answered_statuses = [q["status"] for q in round1.get("questions", []) if q.get("answer_text")]
    check("answered questions moved past 'answered' (resolved or needs further clarification)",
          bool(answered_statuses) and all(s in ("resolved", "needs_further_clarification") for s in answered_statuses), f"statuses={answered_statuses}")
    check("answers persisted as new sources", any(s.get("kind") == "clarification_answer" for s in state.get("sources", [])),
          f"{sum(1 for s in state.get('sources', []) if s.get('kind') == 'clarification_answer')} answer source(s)")
    check("brief regenerated as a new version", any(v.get("version_number", 0) >= 2 and v.get("source") == "regenerated" for v in state.get("brief_versions", [])),
          f"versions={[(v.get('version_number'), v.get('source'), v.get('status')) for v in state.get('brief_versions', [])]}")

    # Revoke and verify the link is rejected
    status, revoked = call("DELETE", f"/api/projects/{pid}/share-tokens/{token_id}", headers=headers)
    status2, after = call("GET", f"/api/client/{token}")
    check("revoked link is rejected with link_revoked", status == 200 and status2 == 410 and after.get("error", {}).get("code") == "link_revoked", f"status={status2}")

    # Clean up the verification project
    status, _ = call("DELETE", f"/api/projects/{pid}", headers=headers)
    check("project deleted (owner only)", status == 200)

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} Round 3 production checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
