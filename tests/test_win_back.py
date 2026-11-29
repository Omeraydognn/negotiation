"""Kayıp satış teşhisi + the fixes it produced (sc_07 ambiguous close, discount-on-pickup, invoice)."""
from __future__ import annotations

from gc_agent.agent.answerer import asked_topics
from gc_agent.agent.brain import Catalog, RuleBrain
from gc_agent.agent.experience import ExperiencePool
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import observe
from gc_agent.agent.win_back import diagnose, diagnose_all, playbook, to_pool_records
from gc_agent.domain.models import Channel, Consent, Lead, Message, Quote
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store
from fastapi.testclient import TestClient

RUN = "run_x~g6"


def _cat() -> Catalog:
    app = create_app(persona_count=24, seed=1)
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_t", http=TestClient(app, base_url="http://testserver/api/v1"),
                     sleep=lambda _: None, is_mock=True)
    return Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())


def _lead(lid="lead_010", stage="declined", lang="en") -> Lead:
    lead = Lead(lead_id=lid, name="Barış Özkan", region="US", market="US", segment="founder", language=lang,
                consent=Consent(voice=True, whatsapp=True, email=True))
    lead.extra["mem"] = {"stage": stage}
    return lead


def _quote(lid="lead_010") -> Quote:
    return Quote(quote_id="q1", lead_id=lid, ticket_code="pass_founder", quantity=1, amount=231.2, currency="USD",
                 campaign_code="EARLY20")


def _talk(st: Store, lid: str, turns: list[tuple[str, str, str]]) -> None:
    for ch, d, body in turns:
        st.add_message(RUN, Message(lead_id=lid, channel=Channel(ch), direction=d, body=body))


# ------------------------------------------------------------------ sc_07: ambiguous close after a confirm question
def test_all_set_after_confirmation_question_gets_one_clarification_not_a_close():
    cat = _cat()
    brain = RuleBrain(cat)
    lead, q = _lead(stage="confirming"), _quote()
    mem = LeadMemory(stage="confirming", asked_confirmation_for="q1", active_quote_id="q1", language="en")
    d = brain.decide_reply(lead, mem, observe("Thanks, I’m all set on this.", Channel.WHATSAPP), 0, q)
    assert d.kind == "confirm_ask" and d.strategy == "clarify_ambiguous_close"
    text = d.compose(q)
    assert "231.20 USD" in text and "place your" in text and "hold off" in text
    # never twice: the second ambiguous close is respected as a sign-off
    mem.strategies.append("clarify_ambiguous_close")
    d2 = brain.decide_reply(lead, mem, observe("Thanks, I’m all set on this.", Channel.WHATSAPP), 0, q)
    assert d2.strategy != "clarify_ambiguous_close" and d2.kind != "order"


def test_clear_negative_after_confirmation_is_not_reasked():
    brain = RuleBrain(_cat())
    mem = LeadMemory(stage="confirming", asked_confirmation_for="q1", active_quote_id="q1", language="en")
    d = brain.decide_reply(_lead(stage="confirming"), mem,
                           observe("Thanks for the info, but I won’t buy for now.", Channel.WHATSAPP), 0, _quote())
    assert d.strategy != "clarify_ambiguous_close" and d.kind != "order"


def test_ambiguous_close_without_a_pending_confirmation_stays_a_signoff():
    brain = RuleBrain(_cat())
    mem = LeadMemory(stage="offered", active_quote_id="q1", language="tr")
    d = brain.decide_reply(_lead(stage="offered", lang="tr"), mem,
                           observe("Sağ olun, şimdilik başka sorum yok.", Channel.WHATSAPP), 0, _quote())
    assert d.strategy != "clarify_ambiguous_close"


# ------------------------------------------------------------------ answerer gaps found in the lost deals
def test_invoice_question_is_detected_and_answered_honestly():
    for t in ("I’ll need an invoice for my company; is that possible?",
              "Galiba sorumu kaçırdınız: Şirket faturası konusunda net bir cevap bekliyorum."):
        topics = asked_topics(t)
        assert [x.name for x in topics] == ["invoice"]
        ans = topics[0].answer(_cat(), None, "tr")
        assert "fatura" in ans and "garanti" not in ans


# ------------------------------------------------------------------ the diagnosis itself
def test_each_unsold_lead_gets_its_own_root_cause(tmp_path):
    st = Store(tmp_path / "a.db")
    st.start_run(RUN, is_real=True)
    # 1) sc_07-like: complaint, then ambiguous close after confirm, closed as a no
    st.upsert_lead(RUN, _lead("lead_010"))
    _talk(st, "lead_010", [("voice", "outbound", "Merhaba Barış ..."),
                           ("voice", "inbound", "I am not getting answers to my questions, so I will pass for now."),
                           ("whatsapp", "outbound", "Do you confirm this offer? If you confirm, I will place your order."),
                           ("whatsapp", "inbound", "Thanks, I’m all set on this.")])
    # 2) asked for details by e-mail, never e-mailed
    st.upsert_lead(RUN, _lead("lead_020", stage="objection", lang="tr"))
    _talk(st, "lead_020", [("voice", "outbound", "Community Pass 169.00 USD."),
                           ("voice", "inbound", "Lütfen ayrıntıları e-posta ile gönderin.")])
    # 3) explicit yes, but the tier sold out on hold
    st.upsert_lead(RUN, _lead("lead_192", stage="objection", lang="tr"))
    _talk(st, "lead_192", [("whatsapp", "outbound", "Community Pass 169.00 USD. İlerlemek ister misiniz?"),
                           ("whatsapp", "inbound", "Bu fiyat uygun. Evet, almak istiyorum, devam edelim.")])
    st.audit(RUN, "hold.sold_out", {"tier_id": "pass_community"}, lead_id="lead_192")
    diags = {d.lead_id: d for d in diagnose_all(st)}
    assert diags["lead_010"].cause == "complaint_unanswered"
    assert "ambiguous_close_taken_as_no" in diags["lead_010"].secondary
    assert diags["lead_020"].cause == "channel_request_dropped"
    assert diags["lead_192"].cause == "sold_out_after_yes" and "almak istiyorum" in diags["lead_192"].evidence
    book = playbook(list(diags.values()))
    assert {b["cause"] for b in book} >= {"complaint_unanswered", "channel_request_dropped", "sold_out_after_yes"}

    # pool round-trip: the next conversation with lead_010 starts from last time's diagnosis
    pool = ExperiencePool()
    pool.win_back, pool.win_back_playbook = to_pool_records(list(diags.values())), book
    pool.save_global(tmp_path / "pool.db")
    again = ExperiencePool.load_global(tmp_path / "pool.db")
    assert again.win_back_for("lead_010")["cause"] == "complaint_unanswered"
    assert again.win_back_for("lead_999") is None and again.win_back_playbook


def test_sold_lead_is_not_diagnosed(tmp_path):
    st = Store(tmp_path / "b.db")
    st.start_run(RUN, is_real=True)
    lead = _lead("lead_008", stage="won")
    st.upsert_lead(RUN, lead)
    _talk(st, "lead_008", [("whatsapp", "inbound", "Evet, onaylıyorum.")])
    assert diagnose(st, RUN, lead) is None


def test_testing_lab_scenario_leads_are_reachable_at_any_hour_others_are_not():
    from datetime import datetime, timezone
    from gc_agent.gateway import RunContext
    ctx = RunContext.__new__(RunContext)
    ctx.now = datetime(2026, 11, 29, 11, 0, tzinfo=timezone.utc)  # 05:00 in Houston
    lab = Lead(lead_id="lead_014", name="Eren Yılmaz", region="US", city="Houston", country="US",
               timezone="America/Chicago")
    other = Lead(lead_id="lead_514", name="Test", region="US", city="Houston", country="US", timezone="America/Chicago")
    assert RunContext.local_hour(ctx, lab) == 12
    assert RunContext.local_hour(ctx, other) == 5
