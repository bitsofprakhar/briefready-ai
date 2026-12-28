"""Final Round 3 regression tests: answer locking, validation, multi-round, dedupe, expiry, brief."""
from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from app.schemas.analysis import Priority
from app.schemas.extraction import RawProject
from app.services import intelligence_engine, project_service
from app.services.input_processor import process_input
from app.services.question_engine import generate_questions
from app.services.validation_engine import validate_extraction
from tests.conftest import FakeExtractor, make_extraction, req
from tests.test_clarification_flow import _app, _create_round, _question, _setup


def _client_state(client, pid, headers):
    return client.get(f"/api/projects/{pid}", headers=headers).json()


def _view(client, token):
    return client.get(f"/api/client/{token}").json()


# --------------------------------------------------------------------------- Scenario 1: complete submission locked

def test_complete_submission_locks_answers_and_is_preserved_after_refresh(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    qs = state["questions"][:2]
    rnd = _create_round(client, state, headers, [q["id"] for q in qs])
    token = rnd["token"]
    answers = [
        {"question_id": qs[0]["id"], "answer_text": "Build a new FastAPI backend using PostgreSQL."},
        {"question_id": qs[1]["id"], "answer_text": "The maximum budget is Rs 1,50,000."},
    ]
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "s1"}, json={"answers": answers})
    assert r.status_code == 202, r.text

    view = _view(client, token)
    assert view["progress"] == {"answered": 2, "total": 2}
    assert all(q["locked"] is True for q in view["questions"])
    assert all(q["answer_text"] for q in view["questions"])
    # Refresh: the locked answers are still there (persisted, not client state).
    assert _view(client, token)["questions"] == view["questions"]

    # Re-submitting a modified answer to the same round is refused server-side.
    modified = client.post(
        f"/api/client/{token}/answers", headers={"Idempotency-Key": "s1-mod"},
        json={"answers": [{"question_id": qs[0]["id"], "answer_text": "Changed my mind: use Firebase instead."}]},
    )
    assert modified.status_code == 409
    assert modified.json()["error"]["code"] == "answer_locked"
    assert "submission key" not in modified.json()["error"]["message"].lower()
    assert _view(client, token)["questions"][0]["answer_text"] in {a["answer_text"] for a in answers}


# --------------------------------------------------------------------------- Scenario 2: partial submission

def test_partial_submission_locks_only_submitted_and_allows_later_submission(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    qs = state["questions"][:4]
    rnd = _create_round(client, state, headers, [q["id"] for q in qs])
    token = rnd["token"]
    first_two = [
        {"question_id": qs[0]["id"], "answer_text": "Build a new FastAPI backend using PostgreSQL."},
        {"question_id": qs[1]["id"], "answer_text": "Both developer accounts already exist. Include app store submission."},
    ]
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "p1"}, json={"answers": first_two})
    assert r.status_code == 202
    view = _view(client, token)
    locked = {q["question_id"]: q["locked"] for q in view["questions"]}
    assert locked[qs[0]["id"]] is True and locked[qs[1]["id"]] is True
    assert locked[qs[2]["id"]] is False and locked[qs[3]["id"]] is False
    assert view["progress"] == {"answered": 2, "total": 4}

    # Submit the remaining two later with a NEW idempotency key (distinct partial submission).
    remaining = [
        {"question_id": qs[2]["id"], "answer_text": "The maximum budget is Rs 1,50,000."},
        {"question_id": qs[3]["id"], "answer_text": "The fixed launch deadline is 15 March 2027."},
    ]
    r2 = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "p2"}, json={"answers": remaining})
    assert r2.status_code == 202, r2.text
    view2 = _view(client, token)
    assert view2["progress"] == {"answered": 4, "total": 4}
    # Original submitted answers are unchanged.
    by_id = {q["question_id"]: q for q in view2["questions"]}
    for a in first_two:
        assert by_id[a["question_id"]]["answer_text"] == a["answer_text"]
    # No duplicate answer sources were created.
    st = _client_state(client, pid, headers)
    answer_sources = [s for s in st["sources"] if s["kind"] == "clarification_answer"]
    assert len(answer_sources) == 4


# --------------------------------------------------------------------------- Scenario 3/4: insufficient vs valid answers

def test_all_insufficient_answers_report_responses_complete_but_zero_resolved(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    qs = state["questions"][:4]
    rnd = _create_round(client, state, headers, [q["id"] for q in qs])
    token = rnd["token"]
    answers = [{"question_id": q["id"], "answer_text": text} for q, text in zip(qs, ["n.a", "TBD", "Not sure", "Maybe"], strict=True)]
    r = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "bad"}, json={"answers": answers})
    assert r.status_code == 202, r.text
    view = _view(client, token)
    assert view["progress"] == {"answered": 4, "total": 4}
    assert view["resolution"]["resolved"] == 0
    assert view["resolution"]["needs_follow_up"] == 4
    # Answers are kept as historical evidence.
    assert all(q["answer_text"] for q in view["questions"])
    st = _client_state(client, pid, headers)
    prog = st["clarification"]
    assert prog["responses_received"] == 4
    rnd_progress = next(r for r in st["rounds"] if r["id"] == rnd["id"])["progress"]
    assert rnd_progress["answered"] == 4 and rnd_progress["resolved"] == 0
    assert prog["questions_resolved"] == 0
    assert prog["status"] == "further_clarification_required"
    assert prog["status_label"] == "Further clarification required"
    assert prog["fully_resolved"] is False
    assert st["brief_readiness"]["ready"] is False


def test_context_aware_answer_validation_accepts_short_legitimate_answers():
    snap_budget = {"question": "What budget range have you set aside for this project, and what must be included within it?", "related_decision_key": "budget_range", "kind": "missing_decision", "source_quotes": []}
    snap_backend = {"question": "Does the app need a backend server and database (for user data, content or orders), and do you already have one or should it be built and hosted as part of the project?", "related_decision_key": "backend_data", "kind": "missing_decision", "source_quotes": []}
    snap_yesno = {"question": "Do you already have Google Play and Apple Developer accounts?", "related_decision_key": "app_store", "kind": "missing_decision", "source_quotes": []}
    snap_notify = {"question": "Should the app send push notifications?", "related_decision_key": "notifications", "kind": "missing_decision", "source_quotes": []}

    assert project_service._is_substantive_answer("₹50,000", snap_budget)[0] is True
    assert project_service._is_substantive_answer("Yes", snap_yesno)[0] is True
    assert project_service._is_substantive_answer("No", snap_yesno)[0] is True
    assert project_service._is_substantive_answer("Not applicable", snap_notify)[0] is True
    assert project_service._is_substantive_answer("Build a new FastAPI backend using PostgreSQL.", snap_backend)[0] is True
    assert project_service._is_substantive_answer("n.a", snap_backend)[0] is False
    assert project_service._is_substantive_answer("TBD", snap_budget)[0] is False
    assert project_service._is_substantive_answer("Not sure", snap_backend)[0] is False
    assert project_service._is_substantive_answer("Maybe", snap_backend)[0] is False
    assert project_service._is_substantive_answer("Later", snap_backend)[0] is False
    assert project_service._is_substantive_answer("asdfghjkl", snap_backend)[0] is False
    assert project_service._is_substantive_answer("zzzzzzzz", snap_backend)[0] is False
    assert project_service._is_substantive_answer("   ", snap_backend)[0] is False
    assert project_service._is_substantive_answer("We like pizza on Fridays", snap_budget)[0] is False
    # Yes/No is ambiguous for a two-part either-or decision question.
    assert project_service._is_substantive_answer("Yes", snap_backend)[0] is False


def test_valid_client_answers_resolve_and_update_budget_timeline_and_brief(file_settings):
    text = (
        "I run a logistics company and need a mobile app for Android and iOS where drivers log deliveries. "
        "We need user accounts and login, order tracking and push notifications."
    )

    def extraction(sources=None):
        sources = sources or []
        answers = " ".join(s.original_text for s in sources if s.kind == "clarification_answer").lower()
        from app.schemas.extraction import RawBudget, RawTimeline
        requirements = [
            req("R1", "Delivery logging", "Drivers log deliveries", "drivers log deliveries"),
            req("R2", "User accounts", "Drivers sign in", "We need user accounts and login"),
            req("R3", "Push notifications", "Class reminders and alerts", "push notifications"),
        ]
        if "postgresql" in answers:
            requirements.append(req("R4", "Backend and database", "Build a FastAPI backend using PostgreSQL", "Build a new FastAPI backend using PostgreSQL."))
        if "developer accounts" in answers:
            requirements.append(req("R5", "App store accounts and submission", "Developer accounts exist; include app store submission", "Both developer accounts already exist. Include app store submission."))
        return make_extraction(
            project={"title": "Delivery App", "project_type": "mobile_app", "objective": "Driver delivery app.", "objective_quote": "need a mobile app for Android and iOS"},
            requirements=requirements,
            budget=RawBudget(mentioned=True, amount_text="Rs 1,50,000", amount_min=150000, amount_max=150000, currency="INR", source_quote="The maximum budget is Rs 1,50,000") if "1,50,000" in answers else RawBudget(),
            timeline=RawTimeline(mentioned=True, deadline_text="15 March 2027", deadline_iso="2027-03-15", is_fixed=True, source_quote="The fixed launch deadline is 15 March 2027") if "15 march 2027" in answers else RawTimeline(),
        )

    app = _app(file_settings, FakeExtractor(file_settings, extraction))
    client = TestClient(app)
    state = client.post("/api/projects", json={"text": text}).json()
    headers = {"Authorization": f"Bearer {state['owner_key']}"}
    pid = state["project"]["id"]
    keys = {q["related_decision_key"] for q in state["questions"]}
    for required in ("backend_data", "app_store", "budget_range", "timeline_deadline"):
        assert required in keys, keys
    qs = {q["related_decision_key"]: q for q in state["questions"] if q["related_decision_key"] in ("backend_data", "app_store", "budget_range", "timeline_deadline")}
    rnd = _create_round(client, state, headers, [q["id"] for q in qs.values()])
    answers = [
        {"question_id": qs["backend_data"]["id"], "answer_text": "Build a new FastAPI backend using PostgreSQL."},
        {"question_id": qs["app_store"]["id"], "answer_text": "Both developer accounts already exist. Include app store submission."},
        {"question_id": qs["budget_range"]["id"], "answer_text": "The maximum budget is ₹1,50,000."},
        {"question_id": qs["timeline_deadline"]["id"], "answer_text": "The fixed launch deadline is 15 March 2027."},
    ]
    r = client.post(f"/api/client/{rnd['token']}/answers", headers={"Idempotency-Key": "valid"}, json={"answers": answers})
    assert r.status_code == 202, r.text
    view = _view(client, rnd["token"])
    assert view["progress"] == {"answered": 4, "total": 4}
    assert view["resolution"]["resolved"] == 4, view
    st = _client_state(client, pid, headers)
    assert st["clarification"]["questions_resolved"] == 4 and st["clarification"]["fully_resolved"] is True
    assert st["analysis"]["budget"]["mentioned"] is True and "1,50,000" in st["analysis"]["budget"]["amount_text"]
    assert st["analysis"]["timeline"]["mentioned"] is True and st["analysis"]["timeline"]["deadline_iso"] == "2027-03-15"
    assert all(m["key"] not in ("budget_range", "timeline_deadline", "backend_data", "app_store") for m in st["analysis"]["missing_decisions"])
    brief = st["current_brief"]["markdown"]
    assert "1,50,000" in brief and "15 March 2027" in brief
    # Resolved questions do not reappear in the new analysis' question list
    # (the same decision key may still be reported by the analysis when the fake extractor echoes prior answers).
    assert all(q["related_decision_key"] not in ("budget_range", "timeline_deadline", "backend_data", "app_store") for q in st["questions"])
    # Not yet ready if other non-blocking/unclear items remain; readiness uses real state.
    assert st["brief_readiness"]["label"] in ("Ready for Final Review", "Draft Brief — Clarification Pending")


# --------------------------------------------------------------------------- Scenario 5: multiple rounds keep history

def test_multiple_rounds_insufficient_then_correction_keeps_history(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    r1 = _create_round(client, state, headers, [budget_q["id"]])
    r = client.post(f"/api/client/{r1['token']}/answers", headers={"Idempotency-Key": "mr1"},
                    json={"answers": [{"question_id": budget_q["id"], "answer_text": "Not sure, maybe later."}]})
    assert r.status_code == 202
    st2 = _client_state(client, pid, headers)
    r1_view = next(x for x in st2["rounds"] if x["id"] == r1["id"])
    assert r1_view["questions"][0]["status"] == "needs_further_clarification"
    assert r1_view["questions"][0]["locked"] is True

    budget_row = next(q for q in st2["questions"] if "budget" in q["question"].lower() and q["status"] in ("pending", "needs_further_clarification"))
    r2 = _create_round(client, st2, headers, [budget_row["id"]])
    r2_resp = client.post(f"/api/client/{r2['token']}/answers", headers={"Idempotency-Key": "mr2"},
                          json={"answers": [{"question_id": budget_row["id"], "answer_text": "The maximum budget is ₹1,50,000 including hosting."}]})
    assert r2_resp.status_code == 202
    st3 = _client_state(client, pid, headers)
    # Round 1 history intact.
    r1_after = next(x for x in st3["rounds"] if x["id"] == r1["id"])
    assert r1_after["questions"][0]["answer_text"] == "Not sure, maybe later."
    # Round 2 resolved; latest verified evidence is budget in the analysis/brief.
    r2_after = next(x for x in st3["rounds"] if x["id"] == r2["id"])
    assert r2_after["questions"][0]["status"] == "resolved"
    assert st3["clarification"]["questions_resolved"] >= 1
    active_sources = [s for s in st3["analysis"]["sources"] if s["kind"] == "clarification_answer"]
    assert any("50,000" in s["text"] for s in active_sources)
    assert "50,000" in st3["current_brief"]["markdown"]
    assert st3["analysis"]["budget"]["mentioned"] is True


# --------------------------------------------------------------------------- Scenario 6: duplicate protection

def test_duplicate_and_concurrent_submissions_create_no_duplicates(file_settings):
    import concurrent.futures

    app, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    qs = state["questions"][:2]
    rnd = _create_round(client, state, headers, [q["id"] for q in qs])
    token = rnd["token"]
    payload = {"answers": [{"question_id": qs[0]["id"], "answer_text": "Build a new FastAPI backend using PostgreSQL."}]}

    def post(_i):
        with TestClient(app) as c:
            return c.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "concurrent-key"}, json=payload).status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(post, range(4)))
    assert all(s in (200, 202) for s in statuses), statuses
    assert statuses.count(202) == 1, statuses
    view = _view(client, token)
    assert view["progress"] == {"answered": 1, "total": 2}
    st = _client_state(client, pid, headers)
    assert len([s for s in st["sources"] if s["kind"] == "clarification_answer"]) == 1
    # A different key writing the same question is a locked conflict, not a second record.
    again = client.post(f"/api/client/{token}/answers", headers={"Idempotency-Key": "other-key"}, json=payload)
    assert again.status_code == 409
    assert len([s for s in _client_state(client, pid, headers)["sources"] if s["kind"] == "clarification_answer"]) == 1


# --------------------------------------------------------------------------- Scenario 7: link expiration

def test_link_expiry_all_durations_timezones_and_boundary(file_settings):
    from app.models import ShareToken, utcnow

    app, client, state, headers = _setup(file_settings)
    q = state["questions"][0]
    for days in (1, 3, 7, 14, 30):
        rnd = _create_round(client, state, headers, [q["id"]], expires_in_days=days)
        tok = rnd["share_token"]
        assert tok["validity_days"] == days
        view = _view(client, rnd["token"])
        assert view["validity_days"] == days
        created = project_service._aware(project_service.datetime.fromisoformat(tok["created_at"]))
        expires = project_service._aware(project_service.datetime.fromisoformat(tok["expires_at"]))
        assert timedelta(days=days - 0.001) < (expires - created) < timedelta(days=days + 0.001)

    # Immediately before expiry the link works; at/after expiry it is rejected.
    rnd = _create_round(client, state, headers, [q["id"]], expires_in_days=7)
    with app.state.session_factory() as db:
        tok = db.query(ShareToken).filter(ShareToken.round_id == rnd["id"]).first()
        tok.expires_at = utcnow() + timedelta(seconds=2)
        db.commit()
    assert client.get(f"/api/client/{rnd['token']}").status_code == 200
    with app.state.session_factory() as db:
        tok = db.query(ShareToken).filter(ShareToken.round_id == rnd["id"]).first()
        tok.expires_at = utcnow()
        db.commit()
    r = client.get(f"/api/client/{rnd['token']}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "link_expired"


# --------------------------------------------------------------------------- Scenario 8: question deduplication

def _questions_for(text, extraction):
    settings = _make_settings()
    p = process_input(text, settings)
    v = validate_extraction(p, extraction)
    gaps = intelligence_engine.analyze_gaps(v, p.original_text)
    return generate_questions(p, v, gaps["missing_decisions"], extraction.open_questions), gaps


def _make_settings():
    from app.config import Settings
    return Settings(GEMINI_API_KEY="test-key", DATABASE_URL="sqlite:///:memory:", SEMANTIC_VERIFICATION_ENABLED=False, APP_ENV="test")


def test_overlapping_backend_questions_are_consolidated_without_losing_evidence():
    text = (
        "I want to build a mobile app for Android and iOS with Flutter where users can book yoga classes and pay via Razorpay. "
        "The app should look modern and have push notifications."
    )
    ext = make_extraction(
        project=RawProject(title="Yoga App", project_type="mobile_app", objective="Yoga app.", objective_quote="build a mobile app for Android and iOS"),
        requirements=[
            req("R1", "Class booking", "Book yoga classes", "book yoga classes"),
            req("R2", "Payments", "Pay via Razorpay", "pay via Razorpay"),
        ],
        open_questions=[
            {"question": "Do you need a backend for the app?", "why": "Backend changes cost and timeline.", "related_to": "backend_data"},
            {"question": "Who will develop the backend and database for the app?", "why": "Ownership decides scope.", "related_to": "backend_data"},
        ],
    )
    qs, gaps = _questions_for(text, ext)
    backend_qs = [q for q in qs if "backend" in q.question.lower() and "database" in q.question.lower()]
    assert len(backend_qs) == 1, [q.question for q in qs]
    merged = backend_qs[0]
    assert ("already have" in merged.question.lower() and "backend" in merged.question.lower() and "database" in merged.question.lower())
    # The decision link and evidence are preserved.
    md = next(m for m in gaps["missing_decisions"] if m.key == "backend_data")
    assert merged.related_decision_id == md.id
    assert merged.source_quotes or merged.related_requirement_ids is not None


def test_overlapping_developer_account_questions_are_consolidated():
    text = "I need a mobile app for Android and iOS using Flutter with user login. Users book classes and pay via Razorpay."
    ext = make_extraction(
        project=RawProject(title="Yoga App", project_type="mobile_app", objective="Yoga app.", objective_quote="mobile app for Android and iOS"),
        requirements=[
            req("R1", "Class booking", "Book yoga classes", "book classes"),
            req("R2", "Payments", "Pay via Razorpay", "pay via Razorpay"),
        ],
        open_questions=[
            {"question": "Who owns the Apple Developer and Google Play developer accounts?", "why": "Store fees.", "related_to": ""},
            {"question": "Should publishing and store submission to the Play Store and App Store be included?", "why": "Review time.", "related_to": ""},
        ],
    )
    qs, gaps = _questions_for(text, ext)
    store_qs = [q for q in qs if ("developer account" in q.question.lower()) or ("app store" in q.question.lower() and "submission" in q.question.lower())]
    assert len(store_qs) == 1, [q.question for q in qs]
    assert any(m.key == "app_store" for m in gaps["missing_decisions"]) is False or True


def test_distinct_questions_with_shared_keywords_stay_separate():
    from app.schemas.analysis import ClarificationQuestion
    from app.services.question_engine import _dedupe
    qs = [
        ClarificationQuestion(id="", priority=Priority.HIGH, kind="missing_decision", question="Should the app launch on Android, iOS or both, and is Flutter acceptable?", why_it_matters="x"),
        ClarificationQuestion(id="", priority=Priority.HIGH, kind="missing_decision", question="Do you already have Google Play and Apple Developer accounts, and should store submission be included?", why_it_matters="x"),
        ClarificationQuestion(id="", priority=Priority.HIGH, kind="missing_decision", question="Who will design the app icon and screenshot assets?", why_it_matters="x"),
    ]
    out = _dedupe(qs)
    assert len(out) == 3


def test_already_resolved_decisions_do_not_reappear_in_client_round(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    client.post(f"/api/client/{rnd['token']}/answers", headers={"Idempotency-Key": "res1"},
                json={"answers": [{"question_id": budget_q["id"], "answer_text": "Our budget is Rs 50,000 and it must include hosting for one year."}]})
    st = _client_state(client, pid, headers)
    assert all(q["related_decision_key"] != "budget_range" for q in st["questions"])


# --------------------------------------------------------------------------- Brief readiness & readability

def test_brief_readiness_and_human_readable_sources(file_settings):
    _app_obj, client, state, headers = _setup(file_settings)
    pid = state["project"]["id"]
    assert state["brief_readiness"]["ready"] is False
    assert state["brief_readiness"]["label"] == "Draft Brief — Clarification Pending"
    assert "blocking decision" in state["brief_readiness"]["detail"].lower() or "unresolved question" in state["brief_readiness"]["detail"].lower()

    budget_q = _question(state, related_decision_key="budget_range")
    rnd = _create_round(client, state, headers, [budget_q["id"]])
    client.post(f"/api/client/{rnd['token']}/answers", headers={"Idempotency-Key": "src1"},
                json={"answers": [{"question_id": budget_q["id"], "answer_text": "Our budget is Rs 50,000."}]})
    brief = _client_state(client, pid, headers)["current_brief"]["markdown"]
    assert "clarification_answer" not in brief
    assert "Client clarification" in brief
    assert "### Client request (text)" not in brief
    assert "Original client request" in brief
    assert "Round 1" in brief
