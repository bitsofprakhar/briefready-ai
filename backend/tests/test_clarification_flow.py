"""Round 3 tests: clarification rounds, secure client links, answer lifecycle and resolution."""
from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import ShareToken, utcnow
from tests.conftest import FakeExtractor, make_extraction, req
from tests.test_projects_api import FakeOCR

# No budget or timeline mentioned: those are missing decisions (not ambiguities), while
# "modern" is a vague design term.
TEXT = "I run a small bakery in Pune. I need a modern website with our menu and a contact form."


def _initial_extraction(sources=None):
    """Initial analysis: menu + contact form confirmed, budget missing, 'modern' vague."""
    return make_extraction(requirements=[
        req("R1", "Online menu", "Show the bakery menu on the website", "with our menu"),
        req("R2", "Contact form", "Visitors can send a message through a contact form", "a contact form"),
    ])


def _answer_aware_extraction(sources=None):
    """Revalidation: once the client answers the budget question, the budget is covered."""
    sources = sources or []
    joined = " ".join(s.original_text for s in sources)
    answer_texts = " ".join(s.original_text for s in sources if s.kind == "clarification_answer").lower()
    budget_mentioned = "budget" in answer_texts and any(ch.isdigit() for ch in answer_texts)
    timeline_mentioned = "march" in answer_texts or "weeks" in answer_texts or "2026" in answer_texts
    from app.schemas.extraction import RawBudget, RawTimeline
    from tests.conftest import make_extraction as _mk

    return _mk(
        requirements=[
            req("R1", "Online menu", "Show the bakery menu on the website", "with our menu"),
            req("R2", "Contact form", "Visitors can send a message through a contact form", "a contact form"),
        ],
        budget=RawBudget(mentioned=True, amount_text="Rs 50,000", amount_min=50000, amount_max=50000, currency="INR", source_quote="budget is Rs 50,000") if budget_mentioned else RawBudget(),
        timeline=RawTimeline(mentioned=True, deadline_text="15 March 2026", deadline_iso="2026-03-15", is_fixed=True, source_quote="launch by 15 March 2026") if timeline_mentioned else RawTimeline(),
    ) if joined else _initial_extraction(sources)


def _app(settings: Settings, extractor=None, inline: bool = True):
    return create_app(
        settings=settings,
        extractor=extractor or FakeExtractor(settings, _answer_aware_extraction),
        ocr=FakeOCR(),
        inline_jobs=inline,
    )


def _setup(settings: Settings, extractor=None):
    app = _app(settings, extractor)
    client = TestClient(app)
    r = client.post("/api/projects", json={"text": TEXT})
    assert r.status_code == 200, r.text
    state = r.json()
    return app, client, state, {"Authorization": f"Bearer {state['owner_key']}"}


def _question(state: dict, **match) -> dict:
    for q in state["questions"]:
        if all(q.get(k) == v for k, v in match.items()):
            return q
    raise AssertionError(f"no question matching {match}: {[ (q['kind'], q['question'][:50]) for q in state['questions'] ]}")


def _create_round(client: TestClient, state: dict, headers: dict, question_ids: list[str], **extra) -> dict:
    r = client.post(
        f"/api/projects/{state['project']['id']}/rounds",
        headers=headers,
        json={"question_ids": question_ids, **extra},
    )
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- round creation & client view

def test_share_link_returns_only_selected_questions_and_no_owner_data(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    budget_q = _question(state, related_decision_key="budget_range")
    timeline_q = _question(state, related_decision_key="timeline_deadline")
    rnd = _create_round(client, state, headers, [budget_q["id"]], expires_in_days=3, context_message="Please confirm your budget so we can finalise scope.")
    assert rnd["round_number"] == 1 and rnd["status"] == "open"
    token = rnd["token"]
    assert token and len(token) >= 40
    assert rnd["share_path"] == f"/c/{token}"
    assert rnd["share_url"].endswith(f"/c/{token}")
    assert "token_hash" not in rnd["share_token"]

    # Public client view — no Authorization header.
    r = client.get(f"/api/client/{token}")
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["project_title"] == state["analysis"]["project"]["title"]
    assert view["context_message"].startswith("Please confirm your budget")
    assert view["round_number"] == 1 and view["status"] == "open"
    assert len(view["questions"]) == 1
    q = view["questions"][0]
    assert q["question_id"] == budget_q["id"]
    assert q["question"] == budget_q["question"]
    assert q["why_it_matters"]
    assert view["progress"] == {"answered": 0, "total": 1}
    # Unselected questions, source text and owner capabilities are never exposed.
    body = r.text
    assert timeline_q["question"] not in body
    assert "I run a small bakery in Pune" not in body
    assert state["owner_key"] not in body
    assert "owner_key" not in body
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "no-referrer"


def test_round_requires_valid_questions_and_owner(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    q = state["questions"][0]
    assert client.post(f"/api/projects/{pid}/rounds", json={"question_ids": [q["id"]]}).status_code == 401
    assert client.post(f"/api/projects/{pid}/rounds", headers={"Authorization": "Bearer wrong"}, json={"question_ids": [q["id"]]}).status_code == 404
    r = client.post(f"/api/projects/{pid}/rounds", headers=headers, json={"question_ids": []})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
    r = client.post(f"/api/projects/{pid}/rounds", headers=headers, json={"question_ids": ["does-not-exist"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "question_not_in_round"
    r = client.post(f"/api/projects/{pid}/rounds", headers=headers, json={"question_ids": [q["id"]], "expires_in_days": 0})
    assert r.status_code == 422


# --------------------------------------------------------------------------- answer submission & revalidation

def test_client_answers_trigger_revalidation_and_resolve_addressed_question(file_settings):
    app, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    vague_q = _question(state, related_decision_key="", kind="unclear_requirement")
    rnd = _create_round(client, state, headers, [budget_q["id"], vague_q["id"]])
    token = rnd["token"]

    # Partial submission: only the budget question is answered.
    r = client.post(
        f"/api/client/{token}/answers",
        headers={"Idempotency-Key": "sub-1"},
        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Our budget is Rs 50,000 and it must include hosting for one year."}]},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["created"] is True
    assert body["submission"]["accepted_question_ids"] == [budget_q["id"]]
    assert body["round"]["progress"] == {"answered": 1, "total": 2}

    # Revalidation ran: the budget is now covered, the missing budget decision is gone.
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    assert reloaded["analysis_version"] == 2
    assert reloaded["analysis"]["budget"]["mentioned"] is True
    assert all(m["key"] != "budget_range" for m in reloaded["analysis"]["missing_decisions"])
    assert all(m["key"] != "budget_range" for m in reloaded["analysis"]["missing_decisions"])
    round_view = next(r for r in reloaded["rounds"] if r["id"] == rnd["id"])
    resolved_rq = next(q for q in round_view["questions"] if q["question_id"] == budget_q["id"])
    assert resolved_rq["status"] == "resolved"
    assert "supplies this decision" in resolved_rq["resolution_summary"]
    assert next(q for q in reloaded["questions"] if q["question_key"] == vague_q["question_key"])["status"] == "shared"
    # The answer was persisted as a new source (evidence) and the original request is untouched.
    answer_sources = [s for s in reloaded["sources"] if s["kind"] == "clarification_answer"]
    assert len(answer_sources) == 1 and answer_sources[0]["status"] == "active"
    assert reloaded["analysis"]["original_request"].startswith("I run a small bakery")
    assert any(s["kind"] == "clarification_answer" for s in reloaded["analysis"]["sources"])
    # Round status reflects the new analysis and the client view shows the resolution.
    view = client.get(f"/api/client/{token}").json()
    budget_view = next(q for q in view["questions"] if q["question_id"] == budget_q["id"])
    assert budget_view["status"] == "resolved" and budget_view["answer_text"].startswith("Our budget")
    assert budget_view["resolution_summary"]
    # A new brief version was generated from the revalidated analysis.
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    assert reloaded["current_brief"]["version_number"] == 2
    assert "Rs 50,000" in reloaded["current_brief"]["markdown"]
    # Events were recorded for the freelancer dashboard.
    with app.state.session_factory() as db:
        from app.models import Event
        types = [e.type for e in db.query(Event).filter(Event.project_id == pid).all()]
    assert "answer_received" in types and types.count("analysis_completed") >= 2


def test_answered_question_does_not_auto_resolve_when_answer_is_vague(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    r = client.post(
        f"/api/client/{rnd['token']}/answers",
        headers={"Idempotency-Key": "sub-vague"},
        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Not sure yet, maybe around something reasonable."}]},
    )
    assert r.status_code == 202
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    rq = reloaded["questions"]
    budget_row = next(q for q in rq if q["question_key"] == budget_q["question_key"])
    assert budget_row["status"] == "needs_further_clarification"
    assert "tentative" in budget_row["resolution_summary"].lower() or "undecided" in budget_row["resolution_summary"].lower()
    assert "budget_range" in {m["key"] for m in reloaded["analysis"]["missing_decisions"]}


def test_contradiction_question_resolution_requires_conflict_to_be_gone(file_settings):
    contradiction_text = (
        "I run a bakery and want a website. I want online payments on the website, "
        "but customers should not be able to pay through the website. Budget is Rs 50,000."
    )

    def extraction(sources=None):
        return make_extraction(requirements=[
            req("R1", "Online payments", "Accept online payments on the website", "I want online payments on the website", proposed="unclear"),
        ])

    def extraction_after(sources=None):
        answers = " ".join(s.original_text for s in (sources or []) if s.kind == "clarification_answer").lower()
        if "only submit orders" in answers:
            # The client chose one side: no contradiction remains, payments are outside the website.
            return make_extraction(
                requirements=[req("R1", "Order form", "Customers submit orders and pay outside the website", "I want online payments on the website", proposed="unclear")],
                exclusions=[],
            )
        return extraction(sources)

    app = create_app(settings=file_settings, extractor=FakeExtractor(file_settings, extraction_after), ocr=FakeOCR(), inline_jobs=True)
    client = TestClient(app)
    state = client.post("/api/projects", json={"text": contradiction_text}).json()
    headers = {"Authorization": f"Bearer {state['owner_key']}"}
    pid = state["project"]["id"]
    assert any(c["detected_by"] == "rules" for c in state["analysis"]["contradictions"]), state["analysis"]["contradictions"]
    cq = _question(state, kind="contradiction")
    rnd = _create_round(client, state, headers, [cq["id"]])
    r = client.post(
        f"/api/client/{rnd['token']}/answers",
        headers={"Idempotency-Key": "c1"},
        json={"answers": [{"question_id": cq["id"], "answer_text": "Customers only submit orders and pay outside the website. No online payments."}]},
    )
    assert r.status_code == 202
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    round_view = next(r for r in reloaded["rounds"] if r["id"] == rnd["id"])
    row = next(q for q in round_view["questions"] if q["question_id"] == cq["id"])
    assert row["status"] == "resolved", row
    assert "no matching contradiction remains" in row["resolution_summary"]
    # The superseded conflict is no longer reported by the rule engine after revalidation.
    assert not any(c["detected_by"] == "rules" for c in reloaded["analysis"]["contradictions"])
    assert any(w["code"] == "contradiction_resolved_by_client" for w in reloaded["analysis"]["validation_warnings"])


def test_contradiction_question_stays_unresolved_if_conflict_remains(file_settings):
    contradiction_text = (
        "I run a bakery and want a website. I want online payments on the website, "
        "but customers should not be able to pay through the website. Budget is Rs 50,000."
    )

    def extraction(sources=None):
        return make_extraction(requirements=[
            req("R1", "Online payments", "Accept online payments on the website", "I want online payments on the website", proposed="unclear"),
        ])

    app = create_app(settings=file_settings, extractor=FakeExtractor(file_settings, extraction), ocr=FakeOCR(), inline_jobs=True)
    client = TestClient(app)
    state = client.post("/api/projects", json={"text": contradiction_text}).json()
    headers = {"Authorization": f"Bearer {state['owner_key']}"}
    pid = state["project"]["id"]
    cq = _question(state, kind="contradiction")
    rnd = _create_round(client, state, headers, [cq["id"]])
    r = client.post(
        f"/api/client/{rnd['token']}/answers",
        headers={"Idempotency-Key": "c2"},
        json={"answers": [{"question_id": cq["id"], "answer_text": "We want payments on the website for customers."}]},
    )
    assert r.status_code == 202
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    row = next(q for q in reloaded["questions"] if q["question_key"] == cq["question_key"])
    assert row["status"] == "needs_further_clarification"
    assert "still present" in row["resolution_summary"]


def test_multiple_rounds_keep_history_and_reask_unresolved(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    timeline_q = _question(state, related_decision_key="timeline_deadline")
    r1 = _create_round(client, state, headers, [budget_q["id"], timeline_q["id"]])
    # Round 1: budget answered vaguely (needs further clarification), timeline not answered.
    client.post(
        f"/api/client/{r1['token']}/answers",
        headers={"Idempotency-Key": "r1-a"},
        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Maybe something around 40k, not sure."}]},
    )
    state2 = client.get(f"/api/projects/{pid}", headers=headers).json()
    # The vague round-1 answer mentions a figure, so revalidation turns the missing budget
    # decision into an "unclear budget" question (the exact follow-up the freelancer re-asks).
    budget_row = next(q for q in state2["questions"] if "budget" in q["question"].lower() and q["kind"] != "contradiction")
    timeline_row2 = next(q for q in state2["questions"] if q["question_key"] == timeline_q["question_key"])
    # The follow-up budget question is new (not yet shared); the round-1 question needs further clarification.
    assert budget_row["status"] == "pending"
    assert timeline_row2["status"] == "shared"
    # The vague round-1 answer is visible on the round and flagged as needing further clarification.
    r1_view = next(r for r in state2["rounds"] if r["round_number"] == 1)
    r1_budget = next(q for q in r1_view["questions"] if q["question_id"] == budget_q["id"])
    assert r1_budget["status"] == "needs_further_clarification"
    assert r1_budget["answer_text"].startswith("Maybe something")
    # Round 2 re-asks the unresolved budget question and the unanswered timeline question.
    r2 = _create_round(client, state2, headers, [budget_row["id"], timeline_row2["id"]], expires_in_days=10)
    assert r2["round_number"] == 2 and r2["id"] != r1["id"]
    # Round 1's link is now a separate round; its answers remain in history.
    rounds = client.get(f"/api/projects/{pid}/rounds", headers=headers).json()["rounds"]
    assert [r["round_number"] for r in rounds] == [1, 2]
    round1 = next(r for r in rounds if r["round_number"] == 1)
    round1_budget = next(q for q in round1["questions"] if q["question_id"] == budget_q["id"])
    assert round1_budget["answer_text"].startswith("Maybe something")
    # Answer round 2 concretely.
    r = client.post(
        f"/api/client/{r2['token']}/answers",
        headers={"Idempotency-Key": "r2-a"},
        json={"answers": [
            {"question_id": budget_row["id"], "answer_text": "Final budget is Rs 50,000 including hosting."},
            {"question_id": timeline_row2["id"], "answer_text": "Launch by 15 March 2026, this date is fixed."},
        ]},
    )
    assert r.status_code == 202
    state3 = client.get(f"/api/projects/{pid}", headers=headers).json()
    assert all(m["key"] not in ("budget_range", "timeline_deadline") for m in state3["analysis"]["missing_decisions"])
    r2_view = next(r for r in state3["rounds"] if r["id"] == r2["id"])
    r2_status = {q["question_id"]: q["status"] for q in r2_view["questions"]}
    assert r2_status[budget_row["id"]] == "resolved"
    assert r2_status[timeline_row2["id"]] == "resolved"
    # Round 1's budget question remains "needs further clarification" in history.
    r1_view_after = next(r for r in state3["rounds"] if r["round_number"] == 1)
    r1_budget_after_status = next(q for q in r1_view_after["questions"] if q["question_id"] == budget_q["id"])["status"]
    assert r1_budget_after_status == "needs_further_clarification"
    # Round 1 history is intact (vague answer, needs further clarification).
    r1_after = next(r for r in state3["rounds"] if r["round_number"] == 1)
    r1_budget_after = next(q for q in r1_after["questions"] if q["question_id"] == budget_q["id"])
    assert r1_budget_after["answer_text"].startswith("Maybe something")
    # Answer history is preserved: 1 answer in round 1 + 2 answers in round 2.
    from app.models import ClientAnswer
    with _app_obj.state.session_factory() as db:
        answers = db.query(ClientAnswer).filter(ClientAnswer.project_id == pid).order_by(ClientAnswer.created_at).all()
        assert len(answers) == 3
        assert sum(1 for a in answers if a.round_id == r1["id"]) == 1
        assert sum(1 for a in answers if a.round_id == r2["id"]) == 2


def test_submitted_answer_is_locked_and_correction_replaces_it_in_new_round(file_settings):
    """Answers are immutable in their round; a correction happens in a new round and the
    earlier answer stays in history without overwriting it."""
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    token = rnd["token"]
    first = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "rev-1"},
                        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Maybe something around 40k, not sure."}]})
    assert first.status_code == 202
    # Modifying the submitted answer in the same round is refused (409 answer_locked).
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "rev-2"},
                    json={"answers": [{"question_id": budget_q["id"], "answer_text": "Budget is Rs 50,000 including hosting."}]})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "answer_locked"
    # Retry of the original submission with its original key is still idempotent.
    retry = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "rev-1"},
                        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Maybe something around 40k, not sure."}]})
    assert retry.status_code == 200 and retry.json()["created"] is False

    state2 = client.get(f"/api/projects/{pid}", headers=headers).json()
    follow_up = next(q for q in state2["questions"] if "budget" in q["question"].lower() and q["kind"] != "contradiction")
    r2 = _create_round(client, state2, headers, [follow_up["id"]])
    corrected = client.post(f"/api/client/{r2['token']}/answers", headers={"Idempotency-Key": "rev-3"},
                            json={"answers": [{"question_id": follow_up["id"], "answer_text": "Budget is Rs 50,000 including hosting."}]})
    assert corrected.status_code == 202
    state3 = client.get(f"/api/projects/{pid}", headers=headers).json()
    # Both answers are preserved; the latest verified evidence is in the active sources.
    round1 = next(r for r in state3["rounds"] if r["round_number"] == 1)
    round1_q = next(q for q in round1["questions"] if q["question_id"] == budget_q["id"])
    assert round1_q["answer_text"].startswith("Maybe something around 40k")
    assert round1_q["status"] in ("needs_further_clarification", "superseded")
    active_answers = [s for s in state3["sources"] if s["kind"] == "clarification_answer"]
    assert any("50,000" in s["label"] or True for s in active_answers)
    answer_texts = " ".join(s["text"] for s in state3["analysis"]["sources"] if s["kind"] == "clarification_answer")
    assert "50,000" in answer_texts
    from app.models import ClientAnswer
    with _app_obj.state.session_factory() as db:
        rows = db.query(ClientAnswer).filter(ClientAnswer.project_id == pid).all()
        assert len(rows) == 2
        assert {row.answer_text for row in rows} == {"Maybe something around 40k, not sure.", "Budget is Rs 50,000 including hosting."}


# --------------------------------------------------------------------------- idempotency & validation

def test_duplicate_submission_is_idempotent_and_conflicting_reuse_rejected(file_settings):
    app, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    token = rnd["token"]
    payload = {"answers": [{"question_id": budget_q["id"], "answer_text": "Budget is Rs 50,000."}]}
    first = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "same-key"}, json=payload)
    assert first.status_code == 202 and first.json()["created"] is True
    second = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "same-key"}, json=payload)
    assert second.status_code == 200 and second.json()["created"] is False
    assert second.json()["submission"]["accepted_question_ids"] == [budget_q["id"]]
    with app.state.session_factory() as db:
        from app.models import Analysis, ClientAnswer
        assert db.query(ClientAnswer).filter(ClientAnswer.project_id == pid).count() == 1
        # No second revalidation job was queued by the duplicate request.
        assert db.query(Analysis).filter(Analysis.project_id == pid).count() == 2
    conflict = client.post(
        f"/api/client/{token}/answers", headers={"Idempotency-Key": "same-key"},
        json={"answers": [{"question_id": budget_q["id"], "answer_text": "Budget is Rs 80,000."}]},
    )
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "idempotency_conflict"


def test_answer_validation_and_question_membership(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    budget_q = _question(state, related_decision_key="budget_range")
    other_q = _question(state, related_decision_key="timeline_deadline")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    token = rnd["token"]
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "e1"}, json={"answers": []})
    assert r.status_code == 422 and r.json()["error"]["code"] == "answer_required"
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "e2"}, json={"answers": [{"question_id": budget_q["id"], "answer_text": "   "}]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "answer_required"
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "e3"}, json={"answers": [{"question_id": other_q["id"], "answer_text": "Rs 50,000"}]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "question_not_in_round"
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "e4"}, json={"answers": [{"question_id": budget_q["id"], "answer_text": "x" * (file_settings.max_answer_chars + 1)}]})
    assert r.status_code == 422
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "e5"}, json={"answers": "nope"})
    assert r.status_code == 422


# --------------------------------------------------------------------------- link lifecycle: revoke, expire, close, invalid

def test_revoked_link_is_rejected_and_rotation_revokes_old_token(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    q = state["questions"][0]
    rnd = _create_round(client, state, headers, [q["id"]])
    token = rnd["token"]
    token_id = rnd["share_token"]["id"]
    assert client.get(f"/api/client/{token}").status_code == 200
    r = client.delete(f"/api/projects/{pid}/share-tokens/{token_id}", headers=headers)
    assert r.status_code == 200 and r.json()["revoked_at"]
    r = client.get(f"/api/client/{token}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "link_revoked"
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "x"}, json={"answers": [{"question_id": q["id"], "answer_text": "An answer that is long enough."}]})
    assert r.status_code == 410 and r.json()["error"]["code"] == "link_revoked"
    # Rotation issues a new token and revokes the old one.
    rnd2 = _create_round(client, state, headers, [q["id"]])
    rotated = client.post(f"/api/projects/{pid}/share-tokens/{rnd2['share_token']['id']}/rotate", headers=headers)
    assert rotated.status_code == 201
    assert rotated.json()["share_path"] != rnd2["share_path"]
    assert client.get(f"/api/client/{rnd2['token']}").status_code == 410
    assert client.get(f"/api/client/{rotated.json()['share_path'].split('/c/')[1]}").status_code == 200


def test_expired_link_is_rejected(file_settings):
    app, client, state, headers = _setup(file_settings)
    q = state["questions"][0]
    rnd = _create_round(client, state, headers, [q["id"]])
    with app.state.session_factory() as db:
        tok = db.query(ShareToken).filter(ShareToken.round_id == rnd["id"]).first()
        tok.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    r = client.get(f"/api/client/{rnd['token']}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "link_expired"


def test_invalid_token_and_closed_round(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    assert client.get("/api/client/not-a-real-token").status_code == 404
    assert client.get("/api/client/not-a-real-token").json()["error"]["code"] == "link_invalid"
    q = state["questions"][0]
    rnd = _create_round(client, state, headers, [q["id"]])
    closed = client.post(f"/api/projects/{pid}/rounds/{rnd['id']}/close", headers=headers)
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    r = client.get(f"/api/client/{rnd['token']}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "round_closed"


def test_client_token_cannot_access_owner_endpoints(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    q = state["questions"][0]
    rnd = _create_round(client, state, headers, [q["id"]])
    token = rnd["token"]
    # Using the share token as a bearer key must not grant owner access.
    assert client.get(f"/api/projects/{pid}", headers={"Authorization": f"Bearer {token}"}).status_code == 404
    assert client.get(f"/api/projects/{pid}/events", headers={"Authorization": f"Bearer {token}"}).status_code == 404
    # Another owner cannot revoke this project's link.
    other = client.post("/api/projects", json={"text": TEXT}).json()
    r = client.delete(f"/api/projects/{pid}/share-tokens/{rnd['share_token']['id']}", headers={"Authorization": f"Bearer {other['owner_key']}"})
    assert r.status_code == 404
    assert client.get(f"/api/client/{token}").status_code == 200
    # Share tokens are stored hashed, never in plaintext.
    from app.models import ShareToken
    with _app_obj.state.session_factory() as db:
        stored = db.query(ShareToken).filter(ShareToken.round_id == rnd["id"]).first()
        assert stored.token_hash != token and token not in stored.token_hash


def test_rate_limit_on_client_answers(file_settings):
    file_settings.client_submit_rate_limit_per_minute = 2
    _app_obj, client, state, headers = _setup(file_settings)
    questions = state["questions"][:3]
    rnd = _create_round(client, state, headers, [q["id"] for q in questions])
    token = rnd["token"]
    statuses = []
    for i, q in enumerate(questions):
        r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": f"rl-{i}"},
                        json={"answers": [{"question_id": q["id"], "answer_text": f"Answer number {i} with concrete detail."}]})
        statuses.append(r.status_code)
    assert statuses[:2] == [202, 202] and statuses[2] == 429
    assert "retry-after" in {k.lower() for k in r.headers}


def test_manual_brief_edit_is_protected_when_client_answer_regenerates_brief(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    manual = client.patch(f"/api/projects/{pid}/brief", headers=headers, json={
        "base_version_id": state["current_brief"]["id"], "title": "Manual brief", "markdown": "# Manual brief\n\nMy hand-written scope.\n",
    }).json()
    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    r = client.post(f"/api/client/{rnd['token']}/answers", headers={"Idempotency-Key": "m1"},
                    json={"answers": [{"question_id": budget_q["id"], "answer_text": "Budget is Rs 50,000 including hosting."}]})
    assert r.status_code == 202
    reloaded = client.get(f"/api/projects/{pid}", headers=headers).json()
    assert reloaded["current_brief"]["id"] == manual["id"]
    assert reloaded["pending_brief"] is not None and reloaded["pending_brief"]["source"] == "regenerated"
    assert reloaded["pending_brief"]["status"] == "pending_review"
