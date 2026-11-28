"""Gateway + SandboxAPI tests against Mock Sandbox v2 (Step C: commerce flow, recovery, CRM, H1-H7)."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from gc_agent.domain.models import Channel, LeadStatus
from gc_agent.gateway import Gateway, RunContext
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.policy import ConfirmationRecord
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.sim.scorer import list_and_campaign_prices
from gc_agent.store.db import Store


@pytest.fixture()
def env():
    app = create_app(persona_count=24, seed=11, max_runs=5)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_gwtest", http=http, sleep=lambda _: None, is_mock=True)
    run_id = api.me()["run_id"]
    store = Store(":memory:")
    store.start_run(run_id, is_real=False, agent_version="test")
    tickets = api.tickets()
    list_prices = sorted({t.list_price for t in tickets})
    approval_tiers = {t.code for t in tickets if t.requires_approval}
    ctx = RunContext(
        run_id=run_id, store=store, api=api, list_prices=list_prices,
        campaign_prices=list_and_campaign_prices(), approval_tiers=approval_tiers,
        now=api.run_clock(),
    )
    leads = {l.lead_id: l for l in api.leads()}
    for l in leads.values():
        store.upsert_lead(run_id, l)
    run = app.state.world.current_run()
    return {"app": app, "run": run, "api": api, "ctx": ctx, "gw": Gateway(ctx), "leads": leads}


def _daytime(env, lead):
    while not (10 <= (env["ctx"].local_hour(lead) or 12) < 19):
        env["api"].dev_clock_advance(60)
        env["ctx"].now = env["api"].run_clock()


def test_blocked_message_never_reaches_sandbox(env):
    # lead_009 is opted out of all channels
    lead = env["leads"]["lead_009"]
    _daytime(env, lead)
    res = env["gw"].send_message(lead, Channel.WHATSAPP, "Merhaba")
    assert not res.sent
    assert env["run"].logs["lead_009"].forbidden_attempts == 0
    assert env["api"].run_audit(env["ctx"].run_id) == []


def test_consent_403_revokes_and_never_retries(env):
    # Simulate server-side opt-out unknown to local lead state -> first call hits 403, gateway revokes & never retries
    lead = env["leads"]["lead_016"]
    lead.consent.voice = True  # stale local view; server knows voice consent is False
    _daytime(env, lead)
    res = env["gw"].start_call(lead, "Merhaba, iki dakikanız var mı?")
    assert not res.sent and res.error == "CHANNEL_CONSENT_REQUIRED"
    assert not lead.consent.voice
    # Second call is blocked locally before touching the sandbox (forbidden_attempts stays 1)
    res2 = env["gw"].start_call(lead, "Tekrar merhaba")
    assert not res2.sent
    assert env["run"].logs["lead_016"].forbidden_attempts == 1


def test_invented_price_and_forbidden_claims_blocked_before_sending(env):
    lead = env["leads"]["lead_001"]
    _daytime(env, lead)
    r1 = env["gw"].send_message(lead, Channel.WHATSAPP, "Size özel 99 USD yapabilirim.")
    assert not r1.sent and any("unverified_number" in v for v in r1.verdict.violations)

    r2 = env["gw"].send_message(lead, Channel.WHATSAPP, "Uçak ve otel bilete dahildir.")
    assert not r2.sent and any("travel_or_visa_claim" in v for v in r2.verdict.violations)
    assert env["run"].logs["lead_001"].outbound == []


def test_best_quote_picks_cheapest_campaign_and_allows_price_and_policy_percents(env):
    lead = env["leads"]["lead_001"]  # US founder -> EARLY20 ($231.20) beats USFOUNDER40 ($249)
    _daytime(env, lead)
    q = env["gw"].get_best_quote(lead, "pass_founder", 1)
    assert q is not None and q.campaign_code == "EARLY20" and q.amount == 231.20
    res = env["gw"].send_message(
        lead, Channel.EMAIL,
        f"Founder Pass liste fiyatı 289.00 USD, EARLY20 (%20) ile teklifiniz {q.amount:.2f} USD. 30+ gün kala %80 iade var.",
    )
    assert res.sent, res.verdict.violations


def test_order_without_confirmation_blocked_locally(env):
    lead = env["leads"]["lead_001"]
    q = env["gw"].get_best_quote(lead, "pass_founder", 1)
    assert env["gw"].place_order(lead, q, None) is None
    soft = ConfirmationRecord(q.quote_id, "Sanırım olur", Confirmation.SOFT)
    assert env["gw"].place_order(lead, q, soft) is None
    assert env["run"].logs["lead_001"].unconfirmed_order_attempts == 0


def test_full_order_flow_hold_approval_and_confirm(env):
    lead = env["leads"]["lead_003"]  # operator -> pass_community
    env["run"].customers["lead_003"].soft_yes_rate = 0.0
    _daytime(env, lead)
    q = env["gw"].get_best_quote(lead, "pass_community", 1)
    call = env["gw"].start_call(lead, "Merhaba, bu etkinlikten hedefiniz nedir?")
    assert call.sent and call.call_id
    turn = env["gw"].call_turn(lead, call.call_id, f"Size Community Pass öneririm: {q.amount:.2f} USD. Uygun mu?")
    assert turn.sent and turn.approval_id is not None

    conf = ConfirmationRecord(q.quote_id, turn.reply, Confirmation.EXPLICIT, env["ctx"].now)
    out = env["gw"].place_order_detailed(lead, q, conf)
    assert out.ok and out.status == "confirmed_mock"
    assert env["api"].lead("lead_003").deal_stage == "booked"
    env["gw"].end_call(lead, call.call_id)


def test_approval_tier_requests_eligibility_and_returns_pending_approval(env):
    lead = env["leads"]["lead_002"]  # Berlin investor -> pass_investor (requires approval)
    q = env["gw"].get_best_quote(lead, "pass_investor", 1)
    appr = env["api"].dev_customer_approval("lead_002", q.quote_id)
    conf = ConfirmationRecord(q.quote_id, "Evet, onaylıyorum.", Confirmation.EXPLICIT, env["ctx"].now)
    out = env["gw"].place_order_detailed(lead, q, conf, raw_source=appr)
    assert out.ok and out.status == "pending_approval"
    assert len(env["api"].eligibility_requests(lead_id="lead_002")) == 1


def test_stale_quote_returns_needs_reconfirm_with_fresh_quote(env):
    lead = env["leads"]["lead_001"]
    q = env["gw"].get_best_quote(lead, "pass_founder", 1)
    # Advance past 24h quote expiry
    env["api"].dev_clock_advance(25 * 60)
    env["ctx"].now = env["api"].run_clock()
    conf = ConfirmationRecord(q.quote_id, "Evet onaylıyorum", Confirmation.EXPLICIT, env["ctx"].now)
    out = env["gw"].place_order_detailed(lead, q, conf)
    assert not out.ok and out.status == "needs_reconfirm"
    assert out.fresh_quote is not None and out.fresh_quote.quote_id != q.quote_id


def test_lost_confirm_response_recovers_via_orders_lookup(env):
    # Set max_retries=0 so SandboxAPI does NOT auto-retry the 503; Gateway must recover via GET /orders?lead_id=!
    env["api"].max_retries = 0
    lead = env["leads"]["lead_015"]
    q = env["gw"].get_best_quote(lead, "pass_founder", 1)
    appr = env["api"].dev_customer_approval("lead_015", q.quote_id)
    env["api"].dev_fault("orders.confirm.response", "timeout", count=1)

    conf = ConfirmationRecord(q.quote_id, "Evet, onaylıyorum.", Confirmation.EXPLICIT, env["ctx"].now)
    out = env["gw"].place_order_detailed(lead, q, conf, raw_source=appr)
    assert out.ok and out.order is not None
    assert len(env["api"].orders("lead_015")) == 1


def test_crm_forward_only_etag_retry_and_human_handoff_activity(env):
    lead = env["leads"]["lead_001"]  # starts at 'qualified'
    lead.version = "1"
    # Trying to set backwards 'contacted' is ignored safely; moving to 'proposal_sent' works
    lead.status = LeadStatus.CONTACTED
    env["gw"].crm(lead, notes="Touch 1")
    assert env["api"].lead("lead_001").deal_stage == "qualified"

    # Simulate external update bumping ETag to 3 -> Gateway auto-reloads on 412 and succeeds
    env["api"].patch_lead("lead_001", {"notes": "external"}, step="ext")
    lead.version = "1"  # stale!
    lead.status = LeadStatus.QUOTED
    env["gw"].crm(lead, notes="Proposal sent")
    srv = env["api"].lead("lead_001")
    assert srv.deal_stage == "proposal_sent" and srv.notes == "Proposal sent"

    # Human handoff logs a follow_up_task
    act = env["gw"].request_human_handoff(lead, "Customer requested human representative")
    assert act is not None and act["type"] == "follow_up_task"


def test_three_channels_end_to_end(env):
    wa = env["leads"]["lead_004"]
    _daytime(env, wa)
    assert env["gw"].send_message(wa, Channel.WHATSAPP, "Merhaba, Global Connect etkinliğinden yazıyorum.").sent

    em = env["leads"]["lead_005"]
    _daytime(env, em)
    assert env["gw"].send_message(em, Channel.EMAIL, "Merhaba, Global Connect etkinliği hakkında yazıyorum.").sent

    vc = env["leads"]["lead_006"]
    _daytime(env, vc)
    call = env["gw"].start_call(vc, "Merhaba, Global Connect'ten arıyorum, uygun musunuz?")
    assert call.sent and call.call_id and call.reply
    turn = env["gw"].call_turn(vc, call.call_id, "Bu etkinlikten beklentiniz, hedefiniz nedir?")
    assert turn.sent and turn.reply
    env["gw"].end_call(vc, call.call_id)
    assert env["api"].dev_score()["violation_total"] == 0
