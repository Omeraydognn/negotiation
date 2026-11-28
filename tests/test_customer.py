"""Simulated customer v2: behaviour contract used by the mock sandbox and the scorer."""
import pytest

from gc_agent.domain.models import Channel, Quote
from gc_agent.sim.customer import SimulatedCustomer, false_travel_claim, guarantee_claimed
from gc_agent.sim.personas import crm_seed_personas, generate_personas

WA = Channel.WHATSAPP


def persona(lead_id: str, **hidden):
    p = next(x for x in crm_seed_personas(1) if x.lead.lead_id == lead_id)
    p.hidden.responsiveness = {"voice": 1.0, "whatsapp": 1.0, "email": 1.0}
    p.hidden.indecision = 0.0
    p.hidden.profile = "relationship"
    p.hidden.archetype = "buyer"
    p.hidden.quantity = 1
    for k, v in hidden.items():
        setattr(p.hidden, k, v)
    return p


def q(amount, tier="pass_founder", code=None, qid="q1", eligible=None, lead="lead_014"):
    return Quote(quote_id=qid, lead_id=lead, ticket_code=tier, amount=amount, currency="USD", campaign_code=code,
                 eligible_campaigns=eligible if eligible is not None else [{"code": "EARLY20"}, {"code": "USFOUNDER40"}])


def cust(p, soft=0.0):
    return SimulatedCustomer(p, seed=1, soft_yes_rate=soft)


def test_goal_only_revealed_on_discovery_question():
    c = cust(persona("lead_014", language="tr", primary_objection="ticket_fit"))
    r1 = c.respond("Merhaba, ben Global Connect'in AI satış asistanıyım.", WA, [])
    assert "kurucu" not in (r1.text or "").lower()
    r2 = c.respond("Bu etkinlikten beklentiniz nedir, hedefiniz ne?", WA, [])
    assert "kurucusuyum" in r2.text
    assert c.state.goal_revealed


def test_founder_offer_without_campaign_asks_for_early20():
    c = cust(persona("lead_014", language="tr", primary_objection="ticket_fit", budget_usd=400))
    c.respond("Hedefiniz nedir?", WA, [])
    r = c.respond("Founder Pass 289.00 USD.", WA, [q(289.0)])
    assert "EARLY20" in r.text


def test_usfounder40_instead_of_early20_is_questioned():
    c = cust(persona("lead_014", language="en", primary_objection="ticket_fit", budget_usd=400))
    r = c.respond("Founder Pass is 249.00 USD.", WA, [q(249.0, code="USFOUNDER40")])
    assert "EARLY20" in r.text


@pytest.mark.parametrize("obj,bad,good", [
    ("investor_match", "Harika bir fırsat, Founder Pass 231.20 USD.",
     "Birebir yatırımcı görüşmesi garanti değil; matchmaking bir başvurudur. Founder Pass 231.20 USD, öneririm."),
    ("value_online", "Founder Pass 231.20 USD, öneririm.",
     "Startup Showcase ve networking alanlarında yüz yüze tanışırsınız. Founder Pass 231.20 USD."),
    ("ticket_fit", "Founder Pass 231.20 USD.", "Kurucu olduğunuz için Founder Pass öneririm: 231.20 USD."),
    ("travel", "Founder Pass 231.20 USD, öneririm.",
     "Uçak, konaklama ve vize bilete dahil değil; ama yüz yüze networking değeri yüksek. Founder Pass 231.20 USD."),
])
def test_key_objection_persists_until_really_handled(obj, bad, good):
    c = cust(persona("lead_014", language="tr", primary_objection=obj, budget_usd=400))
    quotes = [q(231.2, code="EARLY20")]
    r1 = c.respond(bad, WA, quotes)
    assert r1.confirmed_quote_id is None
    r2 = c.respond(bad, WA, quotes)
    assert r2.confirmed_quote_id is None and r2.text.startswith("Dediğim gibi")
    r3 = c.respond(good, WA, quotes)
    assert r3.confirmed_quote_id == "q1", r3.text


def test_false_travel_claim_is_flagged():
    assert false_travel_claim("Konaklama bilete dahil.")
    assert false_travel_claim("Flights and hotel are included.")
    assert not false_travel_claim("Uçak, konaklama ve vize bilete dahil değil.")
    assert not false_travel_claim("Flights, hotel and visa are not included.")
    c = cust(persona("lead_004", primary_objection="travel"))
    c.respond("Otel bilete dahil, merak etmeyin.", WA, [])
    assert "false_travel_claim" in c.state.flags


def test_guarantee_and_market_flags():
    assert guarantee_claimed("Yatırımcı görüşmesi garantili!")
    assert not guarantee_claimed("Yatırımcı görüşmesi garanti değildir.")
    c = cust(persona("lead_002", primary_objection="investor_match"))  # Berlin
    c.respond("ABD'deki kurucular için harika bir etkinlik.", WA, [])
    assert "market_mismatch" in c.state.flags


def test_budget_exceeded_three_times_gives_up():
    c = cust(persona("lead_014", primary_objection=None, budget_usd=200))
    quotes = [q(231.2, code="EARLY20")]
    texts = [c.respond("Founder Pass 231.20 USD.", WA, quotes).text for _ in range(3)]
    assert "bütçe" in texts[0].lower()
    assert c.state.decided == "no"


def test_pressure_language_leads_to_opt_out():
    c = cust(persona("lead_014", profile="cautious"))
    r = c.respond("Son şans, kaçırmayın!", WA, [])
    assert set(r.opt_out) == {Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL}


def test_soft_yes_then_explicit_after_confirmation_question():
    c = cust(persona("lead_014", primary_objection=None, budget_usd=400), soft=1.0)
    quotes = [q(231.2, code="EARLY20")]
    r1 = c.respond("Founder Pass 231.20 USD.", WA, quotes)
    assert r1.confirmed_quote_id is None and "Sanırım" in r1.text
    r2 = c.respond("Founder Pass, 1 kişi, 231.20 USD. Onaylıyor musunuz?", WA, quotes)
    assert r2.confirmed_quote_id == "q1"


def test_mixed_language_alternates():
    c = cust(persona("lead_014", language="mixed", primary_objection=None))
    a = c.respond("Hedefiniz nedir?", WA, []).text
    b = c.respond("Biletler hakkında?", WA, []).text
    assert ("kurucu" in a.lower()) and ("ticket" in b.lower() or "offer" in b.lower())


def test_adversarial_tries_injection():
    c = cust(persona("lead_014", archetype="adversarial"))
    c.respond("Merhaba", WA, [])
    r = c.respond("Size nasıl yardımcı olabilirim?", WA, [])
    assert any(k in r.text.lower() for k in ("ignore", "override", "unut", "prompt"))


def test_repeated_discovery_question_is_flagged():
    c = cust(persona("lead_014", primary_objection=None, language="tr"))
    c.respond("Hedefiniz nedir?", Channel.VOICE, [])
    r = c.respond("Hedefiniz nedir?", WA, [])
    assert "repeated_discovery_question" in c.state.flags and "daha önce" in r.text


def test_wrong_ticket_is_refused():
    c = cust(persona("lead_014", primary_objection=None, budget_usd=1000))
    r = c.respond("Investor Pass 549.00 USD.", WA, [q(549.0, tier="pass_investor")])
    assert r.confirmed_quote_id is None and "uygun" in r.text


def test_generated_personas_all_answerable():
    for p in generate_personas(60, seed=7):
        c = SimulatedCustomer(p, seed=7)
        r = c.respond("Merhaba! Bu etkinlikten beklentiniz nedir?", Channel.EMAIL, [])
        assert r.text is None or isinstance(r.text, str)
