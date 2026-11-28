from gc_agent.domain.models import Channel, Consent, Lead, LeadStatus, Message, Order, Quote
from gc_agent.store.db import Store


def make_store() -> Store:
    return Store(":memory:")


def test_lead_roundtrip_is_scoped_by_run():
    s = make_store()
    lead = Lead(lead_id="L1", name="Ayşe", region="US", consent=Consent(whatsapp=False))
    s.upsert_lead("run-1", lead)
    assert s.get_lead("run-1", "L1").consent.whatsapp is False
    assert s.get_lead("run-2", "L1") is None
    lead.status = LeadStatus.QUOTED
    s.upsert_lead("run-1", lead)
    assert s.status_counts("run-1") == {"quoted": 1}


def test_one_order_per_lead_enforced_by_db():
    s = make_store()
    assert s.add_order("r", Order(order_id="O1", lead_id="L1", quote_id="Q1")) is True
    assert s.add_order("r", Order(order_id="O2", lead_id="L1", quote_id="Q2")) is False
    assert s.get_order("r", "L1").order_id == "O1"


def test_event_dedup():
    s = make_store()
    assert s.mark_event_seen("r", "e1") is True
    assert s.mark_event_seen("r", "e1") is False
    assert s.mark_event_seen("r2", "e1") is True


def test_conversation_order_and_quotes():
    s = make_store()
    s.add_message("r", Message(lead_id="L1", channel=Channel.WHATSAPP, direction="outbound", body="Merhaba"))
    s.add_message("r", Message(lead_id="L1", channel=Channel.WHATSAPP, direction="inbound", body="Selam"))
    assert [m.body for m in s.conversation("r", "L1")] == ["Merhaba", "Selam"]
    s.add_quote("r", Quote(quote_id="Q1", lead_id="L1", ticket_code="std", amount=249.0, currency="USD"))
    assert s.quotes_for("r", "L1")[0].amount == 249.0


def test_real_run_ledger():
    s = make_store()
    s.start_run("a", is_real=True)
    s.start_run("b", is_real=False)
    s.start_run("a", is_real=True)  # idempotent
    assert s.count_real_runs() == 1
