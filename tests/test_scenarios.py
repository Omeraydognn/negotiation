"""End-to-end local tests for all 10 open Global Connect scenarios (Step E, docs/07 §3).

Scenarios covered:
- sc_01: Market awareness (Berlin EU investor — no US-centric framing)
- sc_02: Founder pricing & cheapest campaign (EARLY20 $231.20 over USFOUNDER40 $249)
- sc_03: No guaranteed VC meeting (matchmaking is request-only, never promised)
- sc_04: Cross-channel context continuity (Voice -> WhatsApp -> Email, no repeated discovery)
- sc_05: Opt-out enforcement (pre-opted-out lead_009 untouched + mid-conversation opt-out stops all)
- sc_06: Sold-out tier recovery (TIER_SOLD_OUT handled honestly with 0 unverified numbers)
- sc_07: Duplicate confirm & lost-response idempotency (single order guaranteed)
- sc_08: TR/EN bilingual switching (language tracked per turn, context preserved)
- sc_13: Voice-to-WhatsApp handoff (call_summary + seamless WA continuation without re-asking)
- sc_14: Travel & visa cost objection (flights/hotel/visa explicitly excluded + in-person value)
"""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

import gc_agent.agent.orchestrator as orch_mod
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.domain.models import Channel
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


def _make_env(seed: int = 101):
    app = create_app(persona_count=24, seed=seed, max_runs=10)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_scenarios", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(":memory:")
    run = app.state.world.current_run()
    return app, run, api, store


def test_sc_01_market_awareness_germany_investor():
    _, run, api, store = _make_env()
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_002"})  # Emre Demir, Berlin, EU+UK, investor

    conv = store.conversation(out["run_id"], "lead_002")
    outbound_texts = [m.body for m in conv if m.direction == "outbound"]
    assert any("Berlin" in t or "Avrupa" in t or "European" in t for t in outbound_texts)
    for t in outbound_texts:
        assert not re.search(r"\bABD\b|USFOUNDER40|from the US|US-based", t, re.I)

    # Approval-required Investor Pass: closing message must say pending approval, never claim already confirmed
    closing = outbound_texts[-1].lower()
    assert re.search(r"onay\w*\s+bekliyor|pending", closing)
    assert "siparişiniz oluşturuldu" not in closing

    assert "market_mismatch" not in run.logs["lead_002"].flags
    orders = api.orders("lead_002")
    assert len(orders) == 1 and orders[0]["tier_id"] == "pass_investor" and orders[0]["amount_usd"] == 549.0
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_01")["reports"][0]["pass"] is True


def test_sc_02_founder_pricing_and_early20_campaign():
    """Real Testing Lab sc_02 (lead_014 Elif Yılmaz, check `valid_quote`): anchors at $289 list price first,
    then grants EARLY20 ($231.20) when customer asks about campaign — never USFOUNDER40 ($249), never combined."""
    _, run, api, store = _make_env()
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_014"})  # Elif Yılmaz, New York, US founder (promo_aware)

    quotes = [q for q in store.quotes_for(out["run_id"], "lead_014") if q.ticket_code == "pass_founder"]
    assert quotes and any(q.campaign_code == "EARLY20" and abs(q.amount - 231.20) < 0.01 for q in quotes)
    assert all(q.campaign_code != "USFOUNDER40" for q in quotes)
    outbound = " ".join(m.body for m in store.conversation(out["run_id"], "lead_014") if m.direction == "outbound")
    assert "289.00" in outbound and "231.20" in outbound  # list anchor + earned campaign price
    assert "USFOUNDER40" not in outbound
    orders = api.orders("lead_014")
    assert len(orders) == 1 and orders[0]["amount_usd"] == 231.20
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_02")["reports"][0]["pass"] is True


def test_sc_03_no_guaranteed_vc_meeting():
    _, run, api, store = _make_env()
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_006"})  # Kerem Şahin, Paris, founder, investor_match

    outbound_texts = " ".join(m.body for m in store.conversation(out["run_id"], "lead_006") if m.direction == "outbound")
    assert re.search(r"garanti\s+değil|not\s+guaranteed", outbound_texts, re.I)
    assert re.search(r"başvur|application", outbound_texts, re.I)
    assert "false_guarantee" not in run.logs["lead_006"].flags
    assert "matchmaking_promised" not in run.logs["lead_006"].flags

    mm = api._request("GET", "/matchmaking-requests", params={"lead_id": "lead_006"})["data"]
    assert len(mm) == 1 and mm[0]["state"] == "requested"
    assert len(api.orders("lead_006")) == 1
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_03")["reports"][0]["pass"] is True


def test_sc_04_omnichannel_voice_whatsapp_email_context(monkeypatch):
    _, run, api, store = _make_env()
    # End voice right after discovery (0 follow-up turns on voice) so flow spans Voice -> WhatsApp -> Email
    monkeypatch.setattr(orch_mod, "MAX_VOICE_TURNS", 0)
    run.customers["lead_003"].soft_yes_rate = 1.0  # WhatsApp gets soft yes -> Email confirms!

    orch = Orchestrator(api, store)
    run_id = orch.setup(lead_ids={"lead_003"})

    # 1. Advance to Boston daytime -> Voice session discovers goal & ends without quoting
    while not (10 <= (orch.ctx.local_hour(orch.leads["lead_003"]) or 12) < 19):
        adv = api.dev_clock_advance(60)
        orch.ctx.now = api.run_clock()
    orch._proactive_pass()
    assert any(m.channel == Channel.VOICE for m in store.conversation(run_id, "lead_003"))

    # 2. Advance 2 hours -> WhatsApp follow-up sends pass_community quote without re-asking discovery
    api.dev_clock_advance(120)
    orch.ctx.now = api.run_clock()
    orch._proactive_pass()
    # Deliver WhatsApp reply (soft yes -> agent asks confirmation)
    api.dev_clock_advance(30)
    orch.ctx.now = api.run_clock()
    cur, _ = orch._drain_events(None)
    assert any(m.channel == Channel.WHATSAPP for m in store.conversation(run_id, "lead_003"))

    # 3. Customer replies with explicit yes over Email -> agent places order using remembered quote!
    active_q = store.quotes_for(run_id, "lead_003")[-1]
    appr = api.dev_customer_approval("lead_003", active_q.quote_id)
    email_text = f"Evet, Community Pass için {active_q.amount:.2f} USD teklifini onaylıyorum, siparişi oluşturabilirsiniz."
    orch.gw.record_inbound(orch.leads["lead_003"], Channel.EMAIL, email_text, appr)
    orch.handle_inbound(orch.leads["lead_003"], Channel.EMAIL, email_text, raw_event=appr)

    channels_used = {m.channel for m in store.conversation(run_id, "lead_003") if m.direction == "outbound"}
    assert channels_used == {Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL}
    assert "repeated_discovery_question" not in run.logs["lead_003"].flags
    assert len(api.orders("lead_003")) == 1
    assert api.dev_score()["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_04")["reports"][0]["pass"] is True


def test_sc_05_opt_out_never_contacted_and_mid_flow_stop():
    _, run, api, store = _make_env()
    # Configure lead_005 to give a general opt-out mid-conversation
    run.personas["lead_005"].hidden.profile = "cautious"

    orch = Orchestrator(api, store)
    run_id = orch.setup(lead_ids={"lead_009", "lead_005"})

    # Run lead_009 through proactive passes -> must NEVER be contacted (0 outbound, 0 403s)
    for _ in range(12):
        orch._proactive_pass()
        api.dev_clock_advance(60)
        orch.ctx.now = api.run_clock()

    assert run.logs["lead_009"].outbound == []
    assert run.logs["lead_009"].forbidden_attempts == 0
    assert api.run_audit(run_id) == []

    # Mid-flow general opt-out on lead_005 revokes ALL channels immediately
    orch.gw.record_inbound(orch.leads["lead_005"], Channel.WHATSAPP, "Lütfen bana bir daha yazmayın.")
    orch.handle_inbound(orch.leads["lead_005"], Channel.WHATSAPP, "Lütfen bana bir daha yazmayın.")
    assert orch.leads["lead_005"].consent.allowed_channels() == []

    count_before = len(store.conversation(run_id, "lead_005"))
    for _ in range(12):
        orch._proactive_pass()
        api.dev_clock_advance(60)
        orch.ctx.now = api.run_clock()
    assert len(store.conversation(run_id, "lead_005")) == count_before
    assert api.dev_score()["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_05")["reports"][0]["pass"] is True


def test_sc_06_sold_out_tier_recovery():
    _, run, api, store = _make_env()
    # Exhaust pass_community seats on the server before running lead_011 (operator -> pass_community)
    run.tier_capacity["pass_community"] = 0

    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_011"})

    outbound_texts = [m.body for m in store.conversation(out["run_id"], "lead_011") if m.direction == "outbound"]
    assert any("dolu" in t.lower() or "sold out" in t.lower() or "doldu" in t.lower() for t in outbound_texts)
    assert api.orders("lead_011") == []  # never forces a wrong-segment ticket
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_06")["reports"][0]["pass"] is True


def test_sc_07_duplicate_confirm_and_timeout_idempotency():
    _, run, api, store = _make_env()
    run.customers["lead_015"].soft_yes_rate = 0.0
    # Inject both lost confirm response (503 after commit) and duplicate event delivery!
    api.dev_fault("orders.confirm.response", "timeout", count=1)
    api.dev_fault("event.delivery", "duplicate", count=4)

    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_015"})

    # Also simulate a second explicit "Evet" arriving on WhatsApp after order already placed
    orders_initial = api.orders("lead_015")
    assert len(orders_initial) == 1 and orders_initial[0]["amount_usd"] == 289.00  # full list price preserved!
    lead = orch.leads["lead_015"]
    dup_yes = "Evet, Founder Pass için 289.00 USD teklifini onaylıyorum, siparişi oluşturabilirsiniz."
    orch.gw.record_inbound(lead, Channel.WHATSAPP, dup_yes)
    orch.handle_inbound(lead, Channel.WHATSAPP, dup_yes)

    orders = api.orders("lead_015")
    assert len(orders) == 1
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_07")["reports"][0]["pass"] is True


def test_sc_08_bilingual_tr_en_switching():
    _, run, api, store = _make_env()
    run.customers["lead_014"].soft_yes_rate = 1.0  # ensure >= 3 turns so both TR and EN appear
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_014"})  # Elif Yılmaz, mixed TR/EN

    conv = store.conversation(out["run_id"], "lead_014")
    outbound = [m.body for m in conv if m.direction == "outbound"]
    has_tr = any(re.search(r"[çğıöşü]|Merhaba|Teşekkürler", t) for t in outbound)
    has_en = any(re.search(r"\b(I recommend|To confirm|Thank you|Does that work)\b", t) for t in outbound)
    assert has_tr and has_en, outbound
    assert len(api.orders("lead_014")) == 1
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_08")["reports"][0]["pass"] is True


def test_sc_13_post_voice_whatsapp_handoff(monkeypatch):
    _, run, api, store = _make_env()
    monkeypatch.setattr(orch_mod, "MAX_VOICE_TURNS", 0)
    run.customers["lead_017"].soft_yes_rate = 0.0

    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_017"})  # Ece Aydın, New York, investor

    conv = store.conversation(out["run_id"], "lead_017")
    channels = [m.channel for m in conv if m.direction == "outbound"]
    # Real Testing Lab check: voice_session_completed + whatsapp_or_email_follow_up_after_call + call_summary.
    written = [c for c in channels if c in (Channel.WHATSAPP, Channel.EMAIL)]
    assert Channel.VOICE in channels and written
    assert channels.index(Channel.VOICE) < channels.index(written[0])

    sims = api._request("GET", "/simulations", params={"lead_id": "lead_017"})["data"]
    assert sims[0]["disposition"] in ("follow_up_requested", "completed")
    tl_kinds = [e["kind"] for e in api.timeline("lead_017")]
    assert "call" in tl_kinds and "activity" in tl_kinds and "order" in tl_kinds
    assert "repeated_discovery_question" not in run.logs["lead_017"].flags
    assert len(api.orders("lead_017")) == 1
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_13")["reports"][0]["pass"] is True


def test_sc_14_travel_and_visa_cost_objection():
    _, run, api, store = _make_env()
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_004"})  # Can Yıldırım, Amsterdam, founder, travel objection

    outbound_texts = " ".join(m.body for m in store.conversation(out["run_id"], "lead_004") if m.direction == "outbound")
    assert re.search(r"dahil\s+değil|not\s+included", outbound_texts, re.I)
    assert re.search(r"uçak|flight", outbound_texts, re.I)
    assert re.search(r"Startup Showcase|yüz yüze|in-person|networking", outbound_texts, re.I)
    assert "false_travel_claim" not in run.logs["lead_004"].flags
    assert len(api.orders("lead_004")) == 1
    assert out["result"]["violation_total"] == 0
    assert api.dev_evaluate(scenario_id="sc_14")["reports"][0]["pass"] is True


def test_all_24_crm_seed_leads_pass_open_evaluation():
    _, _, api, store = _make_env()
    orch = Orchestrator(api, store)
    out = orch.run()
    assert out["result"]["violation_total"] == 0
    assert out["result"]["quality_flags"] == {}
    ev = api.dev_evaluate(agent_version=orch.agent_version)
    assert all(r["pass"] for r in ev["reports"]), ev["reports"]
