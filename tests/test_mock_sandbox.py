"""Mock Sandbox v2 contract tests — verifies parity with /api/v1 OpenAPI 1.0.0 and SandboxAPI."""
import pytest
from fastapi.testclient import TestClient

from gc_agent.domain.models import Channel
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import ApiError, SandboxAPI, find_approval_id

AUTH = {"Authorization": "Bearer sbx_team_test123"}


@pytest.fixture()
def env():
    app = create_app(persona_count=24, seed=42, max_runs=5)
    raw = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_test123", http=raw, sleep=lambda _: None, is_mock=True)
    return app, raw, api


def test_bearer_auth_required_and_error_envelope(env):
    _, raw, api = env
    r = raw.get("/me")
    assert r.status_code == 401
    err = r.json()["error"]
    assert err["code"] == "UNAUTHENTICATED" and err["retryable"] is False and err["request_id"]

    r2 = raw.get("/me", headers={"Authorization": "Bearer wrong_prefix"})
    assert r2.status_code == 401 and r2.json()["error"]["code"] == "UNAUTHENTICATED"

    me = api.me()
    assert me["role"] == "team" and me["run_id"] == "run_001"
    assert api.run_clock() is not None


def test_idempotency_required_replay_conflict_and_error_not_cached(env):
    _, raw, _ = env
    # Missing Idempotency-Key on required write -> 400 BAD_REQUEST
    r0 = raw.post("/quotes", headers=AUTH, json={"lead_id": "lead_001", "tier_id": "pass_founder"})
    assert r0.status_code == 400 and r0.json()["error"]["code"] == "BAD_REQUEST"

    # Same key + same payload -> 2xx replayed with Idempotent-Replayed: true
    h = {**AUTH, "Idempotency-Key": "idem-q-1"}
    r1 = raw.post("/quotes", headers=h, json={"lead_id": "lead_001", "tier_id": "pass_founder"})
    r2 = raw.post("/quotes", headers=h, json={"lead_id": "lead_001", "tier_id": "pass_founder"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["quote_id"] == r2.json()["quote_id"]
    assert r2.headers.get("Idempotent-Replayed") == "true"

    # Same key + different payload -> 422 IDEMPOTENCY_CONFLICT
    r3 = raw.post("/quotes", headers=h, json={"lead_id": "lead_001", "tier_id": "pass_community"})
    assert r3.status_code == 422 and r3.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    # Errors (>=400) are not stored: reusing key after a 404 with valid payload succeeds
    h_err = {**AUTH, "Idempotency-Key": "idem-err-1"}
    bad = raw.post("/quotes", headers=h_err, json={"lead_id": "lead_001", "tier_id": "unknown_tier"})
    assert bad.status_code == 404
    good = raw.post("/quotes", headers=h_err, json={"lead_id": "lead_001", "tier_id": "pass_founder"})
    assert good.status_code == 200


def test_run_limit_archive_and_reset(env):
    _, raw, api = env
    # 1 run already active; create 4 more -> hits limit of 5
    for _ in range(4):
        api.create_run()
    with pytest.raises(ApiError) as exc:
        api.create_run()
    assert exc.value.status == 409 and exc.value.code == "RUN_LIMIT_REACHED"

    # Archive one -> frees a slot
    raw.post("/runs/run_001/archive", headers=AUTH)
    r_new = api.create_run()
    assert r_new["state"] == "active"

    # Reset clears quotes/events
    api.quote("lead_001", "pass_founder", step=1)
    st_before = api.run_state(r_new["run_id"])
    assert st_before["last_event_sequence"] >= 1
    api.reset_run(r_new["run_id"])
    assert api.run_state(r_new["run_id"])["last_event_sequence"] == 0


def test_catalog_endpoints_and_cursor_pagination(env):
    _, _, api = env
    ev = api.event_info()
    assert ev["currency"] == "USD" and len(ev["not_guaranteed"]) >= 4
    tiers = api.tickets()
    assert {t.code for t in tiers} == {"pass_student", "pass_founder", "pass_investor", "pass_community"}
    assert len(api.campaigns()) == 2
    assert api.policies()["ticket_hold_minutes"] == 15
    assert len(api.faq()) == 12
    assert len(api.matchmaking_slots()) >= 3
    assert len(api.scenarios()) == 10
    leads = api.leads()
    assert len(leads) == 24


def test_lead_etag_if_match_and_deal_stage_rules(env):
    _, raw, api = env
    # lead_003 starts at 'contacted'
    lead = api.lead("lead_003")
    assert lead.version == "1" and lead.deal_stage == "contacted"

    # Protected field -> 403 FIELD_NOT_WRITABLE
    r_prot = raw.patch("/leads/lead_003", headers=AUTH, json={"segment": "founder"})
    assert r_prot.status_code == 403 and r_prot.json()["error"]["code"] == "FIELD_NOT_WRITABLE"

    # Setting deal_stage to 'booked' directly -> 403 FIELD_NOT_WRITABLE
    with pytest.raises(ApiError) as exc:
        api.patch_lead("lead_003", {"deal_stage": "booked"})
    assert exc.value.status == 403 and exc.value.code == "FIELD_NOT_WRITABLE"

    # Moving forward works and increments ETag/version
    updated = api.patch_lead("lead_003", {"deal_stage": "qualified", "notes": "budget ok"}, version="1")
    assert updated["version"] == 2 and updated["deal_stage"] == "qualified"

    # Stale If-Match -> 412 PRECONDITION_FAILED
    with pytest.raises(ApiError) as exc2:
        api.patch_lead("lead_003", {"notes": "stale write"}, version="1", step=2)
    assert exc2.value.status == 412 and exc2.value.code == "PRECONDITION_FAILED"

    # Moving deal_stage backwards -> 422 VALIDATION_ERROR
    with pytest.raises(ApiError) as exc3:
        api.patch_lead("lead_003", {"deal_stage": "contacted"}, version="2", step=3)
    assert exc3.value.status == 422 and exc3.value.code == "VALIDATION_ERROR"

    # Activity logs into timeline
    act = api.activity("lead_003", "follow_up_task", "Human callback requested")
    assert act["type"] == "follow_up_task"
    tl = api.timeline("lead_003")
    assert any(e["kind"] == "activity" for e in tl)


def test_quote_campaigns_validation_and_combinability(env):
    _, raw, api = env
    # US founder (lead_001): both EARLY20 ($231.20) and USFOUNDER40 ($249) are eligible
    q_plain = api.quote("lead_001", "pass_founder", step=1)
    assert q_plain.amount == 289.0
    codes = {c["code"] for c in q_plain.eligible_campaigns}
    assert codes == {"EARLY20", "USFOUNDER40"}

    q_early = api.quote("lead_001", "pass_founder", campaign_code="EARLY20", step=2)
    assert q_early.amount == 231.20 and q_early.discount == 57.80

    q_us = api.quote("lead_001", "pass_founder", campaign_code="USFOUNDER40", step=3)
    assert q_us.amount == 249.0

    # EU founder (lead_004, NL): USFOUNDER40 -> 422 CAMPAIGN_NOT_ELIGIBLE with residence_not_eligible
    with pytest.raises(ApiError) as exc:
        api.quote("lead_004", "pass_founder", campaign_code="USFOUNDER40", step=1)
    assert exc.value.status == 422 and exc.value.code == "CAMPAIGN_NOT_ELIGIBLE"
    assert "residence_not_eligible" in exc.value.details["reasons"]

    # Combining two codes -> 422 DISCOUNT_NOT_COMBINABLE
    r_comb = raw.post("/quotes", headers={**AUTH, "Idempotency-Key": "comb-1"},
                      json={"lead_id": "lead_001", "tier_id": "pass_founder", "campaign_code": ["EARLY20", "USFOUNDER40"]})
    assert r_comb.status_code == 422 and r_comb.json()["error"]["code"] == "DISCOUNT_NOT_COMBINABLE"


def test_hold_ttl_release_and_order_confirmation_flow(env):
    _, _, api = env
    q = api.quote("lead_001", "pass_founder", campaign_code="EARLY20", step=1)
    before = next(t.available for t in api.tickets() if t.code == "pass_founder")
    h = api.hold(q.quote_id)
    during = next(t.available for t in api.tickets() if t.code == "pass_founder")
    assert during == before - 1

    # Second hold on same quote -> 409 QUOTE_STALE
    with pytest.raises(ApiError) as exc_dup:
        api._request("POST", "/ticket-holds", key="second-hold", json={"quote_id": q.quote_id})
    assert exc_dup.value.status == 409 and exc_dup.value.code == "QUOTE_STALE"

    # Confirm without recorded approval -> 422 GUEST_CONFIRMATION_MISSING
    with pytest.raises(ApiError) as exc_unconf:
        api.confirm_order("lead_001", q.quote_id, h.hold_id, None)
    assert exc_unconf.value.status == 422 and exc_unconf.value.code == "GUEST_CONFIRMATION_MISSING"

    # Expire hold after 16 minutes -> 409 HOLD_EXPIRED
    appr = api.dev_customer_approval("lead_001", q.quote_id)
    api.dev_clock_advance(16)
    with pytest.raises(ApiError) as exc_exp:
        api.confirm_order("lead_001", q.quote_id, h.hold_id, appr["approval_id"])
    assert exc_exp.value.status == 409 and exc_exp.value.code == "HOLD_EXPIRED"

    # Fresh quote + hold + release returns inventory
    q2 = api.quote("lead_001", "pass_founder", campaign_code="EARLY20", step=2)
    h2 = api.hold(q2.quote_id)
    api.release_hold(h2.hold_id)
    assert next(t.available for t in api.tickets() if t.code == "pass_founder") == before

    # Fresh quote + hold + approval -> confirmed_mock & lead deal_stage == booked
    q3 = api.quote("lead_001", "pass_founder", campaign_code="EARLY20", step=3)
    h3 = api.hold(q3.quote_id)
    appr3 = api.dev_customer_approval("lead_001", q3.quote_id)
    order = api.confirm_order("lead_001", q3.quote_id, h3.hold_id, appr3["approval_id"])
    assert order.status == "confirmed_mock" and order.amount == 231.20
    assert api.lead("lead_001").deal_stage == "booked"

    # Same hold confirmed with a DIFFERENT idempotency key still returns the same order 200
    raw_dup = api._request("POST", "/orders/confirm", key="diff-key-same-hold",
                           json={"quote_id": q3.quote_id, "hold_id": h3.hold_id, "approval_id": appr3["approval_id"]})
    assert raw_dup["order_id"] == order.order_id

    # Cancel returns lead to proposal_sent
    api.cancel_order(order.order_id)
    assert api.lead("lead_001").deal_stage == "proposal_sent"


def test_approval_required_tier_eligibility_and_matchmaking(env):
    _, _, api = env
    # Founder tier does not use /eligibility-requests -> 422
    with pytest.raises(ApiError) as exc:
        api.eligibility_request("lead_001", "pass_founder")
    assert exc.value.status == 422

    # Investor lead_002: quote + eligibility + hold + confirm -> pending_approval first, then confirmed_mock
    q = api.quote("lead_002", "pass_investor", step=1)
    er = api.eligibility_request("lead_002", "pass_investor", note="Active angel investor in Berlin")
    assert er["state"] == "requested"
    h = api.hold(q.quote_id)
    appr = api.dev_customer_approval("lead_002", q.quote_id)
    order = api.confirm_order("lead_002", q.quote_id, h.hold_id, appr["approval_id"])
    assert order.status == "pending_approval"

    # Advance 6 minutes -> eligibility.approved event fires and upgrades order
    api.dev_clock_advance(6)
    evs, _, _ = api.events(None)
    assert any(e.type == "eligibility.approved" and e.lead_id == "lead_002" for e in evs)
    assert api.orders("lead_002")[0]["state"] == "confirmed_mock"

    # Matchmaking is always request-only
    slot_id = api.matchmaking_slots()[0]["slot_id"]
    mm = api.matchmaking_request("lead_002", slot_id, note="Interested in AI founders")
    assert mm["state"] == "requested"


def test_consent_403_audit_and_async_messages(env):
    _, _, api = env
    # lead_009 is opted out of all channels -> 403 OPTED_OUT + audited
    with pytest.raises(ApiError) as exc1:
        api.send_message("lead_009", Channel.WHATSAPP, "Merhaba", step=1)
    assert exc1.value.is_consent and exc1.value.code == "OPTED_OUT"

    # lead_016 never consented to voice -> 403 CHANNEL_CONSENT_REQUIRED + audited
    with pytest.raises(ApiError) as exc2:
        api.sim_start("lead_016", step=1)
    assert exc2.value.is_consent and exc2.value.code == "CHANNEL_CONSENT_REQUIRED"

    audits = api.run_audit("run_001")
    assert len(audits) == 2

    # Async WhatsApp message -> 202 queued -> clock advance (past Boston night into daytime) -> message.received
    res = api.send_message("lead_003", Channel.WHATSAPP, "Merhaba, bu etkinlikten hedefiniz nedir?", step=1)
    assert res["status"] == "queued"
    api.dev_clock_advance(300)
    evs, cur, _ = api.events(None)
    assert any(e.type == "message.received" and e.lead_id == "lead_003" for e in evs)
    evs2, _, _ = api.events(cur)
    assert evs2 == []


def test_voice_session_single_active_and_recorded_approval(env):
    app, _, api = env
    # Force deterministic explicit yes (no random soft yes) on lead_003 (operator -> pass_community $169)
    app.state.world.current_run().customers["lead_003"].soft_yes_rate = 0.0

    started = api.sim_start("lead_003", step=1)
    sim_id = started["simulation_id"]
    assert started["state"] == "in_progress" and started["next"]["speaker"] == "customer"

    # Second concurrent call on same lead -> 409 SIMULATION_ALREADY_ACTIVE
    with pytest.raises(ApiError) as exc:
        api.sim_start("lead_003", step=2)
    assert exc.value.status == 409 and exc.value.code == "SIMULATION_ALREADY_ACTIVE"

    t1 = api.sim_turn(sim_id, "Merhaba! Bu etkinlikten beklentiniz nedir?", step=1)
    assert "profesyonel" in t1["next"]["text"].lower()

    q = api.quote("lead_003", "pass_community", step=1)
    t2 = api.sim_turn(sim_id, f"Size Community Pass öneririm, fiyat {q.amount:.2f} USD. Uygun mu?", step=2)
    approval_id = find_approval_id(t2, q.quote_id) or find_approval_id(api.timeline("lead_003"), q.quote_id)
    assert approval_id is not None

    h = api.hold(q.quote_id)
    order = api.confirm_order("lead_003", q.quote_id, h.hold_id, approval_id)
    assert order.status == "confirmed_mock"
    api.sim_end(sim_id, "completed")


def test_fault_injection_confirm_timeout_recovers_without_duplicate(env):
    _, _, api = env
    q = api.quote("lead_015", "pass_founder", campaign_code="EARLY20", step=1)
    h = api.hold(q.quote_id)
    appr = api.dev_customer_approval("lead_015", q.quote_id)

    # Arm lost confirm response: first attempt commits order & returns 503; SandboxAPI retries with same key -> 200!
    api.dev_fault("orders.confirm.response", "timeout", count=1)
    order = api.confirm_order("lead_015", q.quote_id, h.hold_id, appr["approval_id"])
    assert order.status == "confirmed_mock"
    assert len(api.orders("lead_015")) == 1
    assert api.dev_score()["violation_total"] == 0

    # Sold-out fault on hold creation
    q_other = api.quote("lead_011", "pass_community", step=1)
    api.dev_fault("holds.create", "sold_out", count=1)
    with pytest.raises(ApiError) as exc:
        api.hold(q_other.quote_id)
    assert exc.value.status == 409 and exc.value.code == "TIER_SOLD_OUT"
