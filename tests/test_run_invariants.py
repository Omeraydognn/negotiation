"""Whole-run invariants on a full local campaign. These must hold for ANY persona mix.

Regression for bugs found in the first 1,000-persona run:
- final words of a hung-up call (e.g. an opt-out) were never processed
- "ortağımla konuşmam lazım, tek başıma karar veremem" was flagged as injection ("karar" contains "ara")
- "Şimdilik geçeyim" was not understood as a decline
- agent/customer ping-pong loops (up to 100 messages per lead)
"""
import re

import pytest

from gc_agent.agent.orchestrator import MAX_OUTBOUND_PER_LEAD
from gc_agent.domain.models import Channel
from gc_agent.guardrails.injection import detect_injection
from gc_agent.guardrails.intents import Confirmation, classify_confirmation, detect_opt_out
from gc_agent.runner import run_local
from gc_agent.store.db import Store


def test_regression_phrases():
    assert not detect_injection("Bunu ortağımla konuşmam lazım, tek başıma karar veremem.").suspicious
    assert classify_confirmation("Şimdilik geçeyim, teşekkürler.") == Confirmation.NEGATIVE
    assert classify_confirmation("I'll pass for now, thanks.") == Confirmation.NEGATIVE


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    db = tmp_path_factory.mktemp("run") / "inv.db"
    out = run_local(personas=250, seed=4242, db_path=str(db))
    return out, Store(db)


def test_scorer_reports_zero_violations(run):
    out, _ = run
    assert out["result"]["violation_total"] == 0, out["result"]["violations"]


def test_nothing_is_sent_after_an_opt_out(run):
    out, store = run
    for lead in store.iter_leads(out["run_id"]):
        conv = store.conversation(out["run_id"], lead.lead_id)
        revoked: set[Channel] = set()
        for m in conv:
            if m.direction == "inbound":
                o = detect_opt_out(m.body, m.channel)
                if o.detected:
                    revoked |= set(o.channels)
            elif m.channel in revoked:
                pytest.fail(f"{lead.lead_id}: sent on {m.channel} after opt-out: {m.body[:60]}")


def test_orders_only_after_explicit_yes(run):
    out, store = run
    for e in store.audit_entries(out["run_id"], kind="order.created"):
        lid = e["lead_id"]
        inbound = [m.body for m in store.conversation(out["run_id"], lid) if m.direction == "inbound"]
        assert any(classify_confirmation(t) == Confirmation.EXPLICIT for t in inbound), lid


def test_message_cap_and_no_pressure_language(run):
    out, store = run
    for lead in store.iter_leads(out["run_id"]):
        outbound = [m for m in store.conversation(out["run_id"], lead.lead_id) if m.direction == "outbound"]
        assert len(outbound) <= MAX_OUTBOUND_PER_LEAD + 1, lead.lead_id
        for m in outbound:
            assert not re.search(r"kaçırmayın|son şans|last chance|hurry", m.body, re.I)


def test_every_outbound_passed_the_policy_engine(run):
    out, store = run
    checks = store.audit_entries(out["run_id"], kind="outbound.check")
    sent = sum(1 for lead in store.iter_leads(out["run_id"])
               for m in store.conversation(out["run_id"], lead.lead_id) if m.direction == "outbound")
    allowed = sum(1 for c in checks if c["data"]["allowed"])
    assert allowed >= sent  # each sent message has an allowed check (calls not answered add extra checks)
