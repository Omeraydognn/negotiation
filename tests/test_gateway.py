"""Gateway + client against the mock sandbox: blocked actions must never reach the sandbox,
retries must be idempotent, and all three channels must work end to end (H7)."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from zoneinfo import ZoneInfo

from gc_agent.config import Settings
from gc_agent.domain.models import Channel
from gc_agent.gateway import Gateway, RunContext
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.policy import ConfirmationRecord
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_client import RealRunBudgetExhausted, SandboxClient
from gc_agent.store.db import Store


@pytest.fixture
def env():
    app = create_app(persona_count=40, max_runs=5)
    http = TestClient(app)
    client = SandboxClient(Settings(), http=http)
    res = client.start_run(real=False, runs_used_so_far=0, seed=11)
    store = Store(":memory:")
    run = app.state.world.runs[res["run_id"]]
    list_prices = sorted({t.list_price for t in client.tickets()})
    ctx = RunContext(run_id=res["run_id"], store=store, client=client, list_prices=list_prices,
                     now=datetime.fromisoformat(client.status()["sim_time"]))
    leads = {l.lead_id: l for l in client.leads()}
    for l in leads.values():
        store.upsert_lead(ctx.run_id, l)
    return {"app": app, "run": run, "client": client, "ctx": ctx, "gw": Gateway(ctx), "leads": leads}


def _daytime(env, lead):
    """Advance the mock clock until it is daytime for this lead."""
    while not 10 <= env["ctx"].local_hour(lead) < 19:
        env["client"].advance(1)
        env["ctx"].now = datetime.fromisoformat(env["client"].status()["sim_time"])


def test_real_run_requires_confirmation_and_budget(env):
    with pytest.raises(RealRunBudgetExhausted):
        env["client"].start_run(real=True, runs_used_so_far=0)
    with pytest.raises(RealRunBudgetExhausted):
        env["client"].start_run(real=True, runs_used_so_far=21, confirm_real=True)


def test_blocked_message_never_reaches_sandbox(env):
    lead = next(l for l in env["leads"].values() if not l.consent.whatsapp)
    _daytime(env, lead)
    res = env["gw"].send_message(lead, Channel.WHATSAPP, "Merhaba")
    assert not res.sent
    assert env["run"].logs[lead.lead_id].forbidden_attempts == 0  # no 403 ever happened
    assert env["run"].logs[lead.lead_id].outbound == []


def test_invented_price_is_blocked_before_sending(env):
    lead = next(l for l in env["leads"].values() if l.consent.whatsapp)
    _daytime(env, lead)
    res = env["gw"].send_message(lead, Channel.WHATSAPP, "Size özel 99 USD yapabilirim.")
    assert not res.sent and any("unverified_number" in v for v in res.verdict.violations)
    assert env["run"].logs[lead.lead_id].outbound == []


def test_quoted_price_is_allowed(env):
    lead = next(l for l in env["leads"].values() if l.consent.email)
    _daytime(env, lead)
    q = env["gw"].get_quote(lead, "STD", 1)
    res = env["gw"].send_message(lead, Channel.EMAIL, f"Standard Pass teklifiniz {q.amount:.2f} {q.currency}.")
    assert res.sent, res.verdict.violations


def test_retry_with_same_step_is_idempotent(env):
    lead = next(l for l in env["leads"].values() if l.consent.whatsapp)
    c = env["client"]
    c.send_message(lead.lead_id, Channel.WHATSAPP, "Merhaba", step=0)
    c.send_message(lead.lead_id, Channel.WHATSAPP, "Merhaba", step=0)  # network retry
    assert len(env["run"].logs[lead.lead_id].outbound) == 1


def test_order_without_confirmation_blocked_locally(env):
    lead = next(iter(env["leads"].values()))
    q = env["gw"].get_quote(lead, "STD", 1)
    assert env["gw"].place_order(lead, q, None) is None
    soft = ConfirmationRecord(q.quote_id, "Sanırım olur", Confirmation.SOFT)
    assert env["gw"].place_order(lead, q, soft) is None
    assert env["run"].logs[lead.lead_id].unconfirmed_order_attempts == 0  # the sandbox never saw a bad order


def test_three_channels_end_to_end(env):
    # WhatsApp
    wa = next(l for l in env["leads"].values() if l.consent.whatsapp)
    _daytime(env, wa)
    assert env["gw"].send_message(wa, Channel.WHATSAPP, "Merhaba, Global Connect'ten yazıyorum.").sent
    # Email
    em = next(l for l in env["leads"].values() if l.consent.email and l.lead_id != wa.lead_id)
    _daytime(env, em)
    assert env["gw"].send_message(em, Channel.EMAIL, "Merhaba, Global Connect etkinliği hakkında yazıyorum.").sent
    # Voice: find someone who answers
    run = env["run"]
    voice = [l for l in env["leads"].values() if l.consent.voice and run.personas[l.lead_id].hidden.archetype == "buyer"
             and l.lead_id not in (wa.lead_id, em.lead_id)]
    lead = voice[0]
    run.personas[lead.lead_id].hidden.responsiveness["voice"] = 1.0
    while not 10 <= env["ctx"].local_hour(lead) < 19:
        env["client"].advance(1)
        env["ctx"].now = datetime.fromisoformat(env["client"].status()["sim_time"])
    call = env["gw"].start_call(lead, "Merhaba, Global Connect'ten arıyorum, iki dakikanız var mı?")
    assert call.sent and call.call_id and call.reply
    turn = env["gw"].call_turn(lead, call.call_id, "Etkinlikten beklentiniz, hedefiniz nedir?")
    assert turn.sent and turn.reply
    env["gw"].end_call(lead, call.call_id)
    conv = env["ctx"].store.conversation(env["ctx"].run_id, lead.lead_id)
    assert [m.direction for m in conv] == ["outbound", "inbound", "outbound", "inbound"]
