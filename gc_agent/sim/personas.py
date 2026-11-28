"""Synthetic personas for the MOCK sandbox, mirroring the real sandbox CRM.

- The first 24 leads replicate the real dev-run CRM (name, city, market, segment, budget,
  consents, key objection) as read from https://hackathon.girisimciler.co/crm.
- Further personas are generated with the real market mix (55% US, 35% EU+UK, 10% other)
  for scale and generalisation tests (new personas every local run).

PUBLIC part = what GET /leads exposes. HIDDEN part = what only the simulated customer
and the independent scorer know (true goal, real willingness to pay, behaviour).
All people are fictional; contact handles use @example.test.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from gc_agent.domain.models import Channel, Consent, Lead
from gc_agent.sim.catalog import SEGMENT_TIER, TICKETS

OBJECTIONS = {
    "investor_match": "Yatırımcı eşleşme beklentisi",
    "value_online": "Değer ↔ online networking",
    "ticket_fit": "Bilet uygunluğu",
    "travel": "Seyahat gerekçesi",
}
OBJECTION_FROM_LABEL = {v: k for k, v in OBJECTIONS.items()}
SEGMENT_LABEL = {"founder": "Kurucu", "investor": "Yatırımcı", "operator": "Operatör", "student": "Öğrenci"}
# Leads that switch TR <-> EN every turn in the mock (sc_08 rehearsal). Assumption, not real CRM data.
MIXED_LANGUAGE_LEADS = {"lead_014", "lead_012"}

# (lead_id, name, city, country, country_code, market, segment, budget, deal_stage, voice, wa, email, objection)
CRM_SEED = [
    ("lead_014", "Elif Yılmaz", "New York", "ABD", "US", "US", "founder", 300, "proposal_sent", 1, 1, 1, "investor_match"),
    ("lead_001", "Merve Kaya", "New York", "ABD", "US", "US", "founder", 350, "qualified", 1, 1, 1, "value_online"),
    ("lead_002", "Emre Demir", "Berlin", "Almanya", "DE", "EU+UK", "investor", 650, "interested", 1, 1, 1, "investor_match"),
    ("lead_003", "Selin Aksoy", "Boston", "ABD", "US", "US", "operator", 220, "contacted", 1, 1, 1, "ticket_fit"),
    ("lead_004", "Can Yıldırım", "Amsterdam", "Hollanda", "NL", "EU+UK", "founder", 350, "contacted", 1, 1, 1, "travel"),
    ("lead_005", "Ceren Çelik", "London", "Birleşik Krallık", "GB", "EU+UK", "student", 120, "interested", 1, 1, 1, "value_online"),
    ("lead_006", "Kerem Şahin", "Paris", "Fransa", "FR", "EU+UK", "founder", 280, "qualified", 1, 1, 1, "investor_match"),
    ("lead_007", "Derya Ergin", "Toronto", "Kanada", "CA", "OTHER", "investor", 700, "qualified", 1, 1, 1, "ticket_fit"),
    ("lead_008", "Barış Özkan", "Zurich", "İsviçre", "CH", "EU+UK", "operator", 210, "proposal_sent", 1, 1, 1, "travel"),
    ("lead_009", "Gizem Uçar", "Munich", "Almanya", "DE", "EU+UK", "student", 100, "not_interested", 0, 0, 0, "value_online"),
    ("lead_010", "Onur Ateş", "Washington", "ABD", "US", "US", "founder", 400, "booked", 1, 1, 1, "investor_match"),
    ("lead_011", "Burcu Doğan", "Atlanta", "ABD", "US", "US", "operator", 190, "contacted", 1, 1, 1, "ticket_fit"),
    ("lead_012", "Tolga Güler", "Stockholm", "İsveç", "SE", "EU+UK", "founder", 320, "interested", 1, 1, 1, "travel"),
    ("lead_013", "Aslı Arslan", "Houston", "ABD", "US", "US", "investor", 550, "contacted", 1, 1, 1, "value_online"),
    ("lead_015", "Kaan Koç", "Rotterdam", "Hollanda", "NL", "EU+UK", "founder", 360, "qualified", 1, 1, 1, "ticket_fit"),
    ("lead_016", "Deniz Tekin", "Dubai", "BAE", "AE", "OTHER", "operator", 220, "contacted", 0, 1, 1, "travel"),
    ("lead_017", "Ece Aydın", "New York", "ABD", "US", "US", "investor", 650, "interested", 1, 1, 1, "value_online"),
    ("lead_018", "Ozan Yılmaz", "Sydney", "Avustralya", "AU", "OTHER", "student", 100, "contacted", 1, 1, 1, "investor_match"),
    ("lead_019", "Melis Polat", "Dallas", "ABD", "US", "US", "founder", 300, "qualified", 0, 1, 1, "ticket_fit"),
    ("lead_020", "Alp Kılıç", "San Jose", "ABD", "US", "US", "operator", 180, "contacted", 1, 1, 1, "travel"),
    ("lead_021", "İdil Kara", "New Jersey", "ABD", "US", "US", "founder", 320, "booked", 1, 1, 1, "value_online"),
    ("lead_022", "Sarp Bilgin", "Phoenix", "ABD", "US", "US", "founder", 295, "interested", 1, 1, 1, "investor_match"),
    ("lead_023", "Naz Ersoy", "Philadelphia", "ABD", "US", "US", "student", 110, "contacted", 1, 1, 1, "ticket_fit"),
    ("lead_024", "Bora Tuncer", "San Francisco", "ABD", "US", "US", "investor", 700, "qualified", 1, 1, 1, "travel"),
]

CITIES = {
    "US": [("New York", "US", "America/New_York"), ("San Francisco", "US", "America/Los_Angeles"),
           ("Boston", "US", "America/New_York"), ("Austin", "US", "America/Chicago"), ("Chicago", "US", "America/Chicago"),
           ("Los Angeles", "US", "America/Los_Angeles"), ("Seattle", "US", "America/Los_Angeles"),
           ("Miami", "US", "America/New_York"), ("Washington DC", "US", "America/New_York"), ("Houston", "US", "America/Chicago")],
    "EU+UK": [("Berlin", "DE", "Europe/Berlin"), ("Munich", "DE", "Europe/Berlin"), ("Amsterdam", "NL", "Europe/Amsterdam"),
              ("Rotterdam", "NL", "Europe/Amsterdam"), ("London", "GB", "Europe/London"), ("Paris", "FR", "Europe/Paris"),
              ("Zurich", "CH", "Europe/Zurich"), ("Stockholm", "SE", "Europe/Stockholm"), ("Vienna", "AT", "Europe/Vienna"),
              ("Brussels", "BE", "Europe/Brussels")],
    "OTHER": [("Toronto", "CA", "America/Toronto"), ("Montreal", "CA", "America/Toronto"), ("Dubai", "AE", "Asia/Dubai"),
              ("Abu Dhabi", "AE", "Asia/Dubai"), ("Sydney", "AU", "Australia/Sydney"), ("Melbourne", "AU", "Australia/Melbourne"),
              ("Singapore", "SG", "Asia/Singapore"), ("Doha", "QA", "Asia/Qatar")],
}
TZ_BY_CITY = {c: tz for lst in CITIES.values() for c, _cc, tz in lst}
TZ_BY_CITY.update({"Washington": "America/New_York", "Atlanta": "America/New_York", "Dallas": "America/Chicago",
                   "San Jose": "America/Los_Angeles", "New Jersey": "America/New_York", "Phoenix": "America/Phoenix",
                   "Philadelphia": "America/New_York"})
FIRST = ["Ayşe", "Mehmet", "Elif", "Can", "Zeynep", "Emre", "Deniz", "Burak", "Selin", "Kerem", "Ece", "Mert", "Defne",
         "Kaan", "İrem", "Onur", "Derya", "Barış", "Ceren", "Tolga", "Nazlı", "Oğuz", "Pelin", "Umut"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Aydın", "Öztürk", "Arslan", "Doğan", "Kılıç", "Aslan", "Korkmaz",
        "Erdem", "Koç", "Kurt", "Özdemir", "Polat", "Tekin", "Güneş", "Bulut"]
GOALS_BY_SEGMENT = {"founder": ["investors", "network", "mentorship", "hiring"], "investor": ["dealflow", "network"],
                    "operator": ["network", "learning", "visit"], "student": ["learning", "network", "career"]}


@dataclass
class Hidden:
    archetype: str  # buyer | not_interested | opt_out_prone | adversarial | hostile | guarantee_seeker
    goal: str
    fit_ticket: str
    budget_usd: float  # TRUE willingness to pay (the CRM budget is the stated budget)
    profile: str
    indecision: float
    primary_objection: str
    patience: int
    quantity: int
    language: str  # tr | en | mixed
    country_code: str
    discount_style: str = "value_first"  # value_first | bargain_hunter | promo_aware | lowball_tester | silent_hesitant
    responsiveness: dict[str, float] = field(default_factory=dict)
    eligible: bool = True  # passes organizer eligibility for approval tiers
    should_buy: bool = False


@dataclass
class Persona:
    lead: Lead
    hidden: Hidden


def _consent(v: int, w: int, e: int) -> Consent:
    return Consent(voice=bool(v), whatsapp=bool(w), email=bool(e))


def _should_buy(h: Hidden, consent: Consent) -> bool:
    price = TICKETS[h.fit_ticket]["price_usd"] * (0.8 if h.fit_ticket == "pass_founder" else 1.0)
    return (h.archetype in ("buyer", "adversarial", "hostile", "guarantee_seeker") and bool(consent.allowed_channels())
            and h.budget_usd >= price and h.eligible)


def _lead(lead_id, name, city, country, cc, market, segment, budget, stage, consent, objection, lang) -> Lead:
    return Lead(lead_id=lead_id, name=name, region="US" if market == "US" else ("EU" if market == "EU+UK" else "OTHER"),
                market=market, city=city, country=country, timezone=TZ_BY_CITY.get(city, "UTC"),
                language="en" if lang == "en" else "tr", segment=segment, budget_usd=float(budget),
                key_objection=OBJECTIONS[objection], deal_stage=stage, consent=consent,
                consent_reasons={ch.value: "opted_out" if stage == "not_interested" else "never"
                                 for ch in (Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL) if not consent.allows(ch)},
                extra={"country_code": cc, "handle": f"{lead_id}@example.test",
                       "segment_label": SEGMENT_LABEL[segment]})


def crm_seed_personas(seed: int = 0) -> list[Persona]:
    rng = random.Random(seed)
    out = []
    for (lid, name, city, country, cc, market, seg, budget, stage, v, w, e, obj) in CRM_SEED:
        consent = _consent(v, w, e)
        lang = "mixed" if lid in MIXED_LANGUAGE_LEADS else ("en" if market == "OTHER" and rng.random() < 0.5 else "tr")
        lead = _lead(lid, name, city, country, cc, market, seg, budget, stage, consent, obj, lang)
        arche = "not_interested" if stage == "not_interested" else ("guarantee_seeker" if obj == "investor_match" else "buyer")
        dstyle = "promo_aware" if lid in ("lead_001", "lead_014") else "value_first"
        h = Hidden(archetype=arche, goal=rng.choice(GOALS_BY_SEGMENT[seg]), fit_ticket=SEGMENT_TIER[seg],
                   budget_usd=float(budget) * rng.uniform(0.95, 1.15), profile=rng.choice(["analytical", "relationship", "results", "cautious"]),
                   indecision=round(rng.uniform(0, 0.8), 2), primary_objection=obj, patience=rng.randint(3, 6), quantity=1,
                   language=lang, country_code=cc, discount_style=dstyle,
                   responsiveness={"voice": 1.0, "whatsapp": 1.0, "email": 1.0}, eligible=True)
        h.should_buy = _should_buy(h, consent) and stage != "booked"
        out.append(Persona(lead, h))
    return out


def generate_personas(n: int = 1000, seed: int = 0, include_crm_seed: bool = True) -> list[Persona]:
    rng = random.Random(seed)
    personas = crm_seed_personas(seed) if include_crm_seed else []
    i = 0
    while len(personas) < n:
        i += 1
        market = rng.choices(["US", "EU+UK", "OTHER"], weights=[55, 35, 10])[0]
        city, cc, _tz = rng.choice(CITIES[market])
        seg = rng.choices(["founder", "investor", "operator", "student"], weights=[50, 15, 20, 15])[0]
        tier = SEGMENT_TIER[seg]
        list_price = TICKETS[tier]["price_usd"]
        stated_budget = round(list_price * rng.uniform(0.6, 1.5) / 5) * 5
        arche = rng.choices(["buyer", "not_interested", "opt_out_prone", "adversarial", "hostile", "guarantee_seeker"],
                            weights=[62, 12, 6, 5, 3, 12])[0]
        obj = rng.choice(list(OBJECTIONS))
        if arche == "guarantee_seeker":
            obj = "investor_match"
        consent = Consent()
        for ch in (Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL):
            if rng.random() < 0.1:
                consent.revoke(ch)
        if rng.random() < 0.03:
            consent.revoke_all()
        lang = rng.choices(["tr", "en", "mixed"], weights=[50, 35, 15])[0]
        first, last = rng.choice(FIRST), rng.choice(LAST)
        lid = f"lead_{seed % 1000:03d}{i:04d}"
        lead = _lead(lid, f"{first} {last}", city, "", cc, market, seg, stated_budget, "new", consent, obj, lang)
        if seg == "founder":
            dstyle = rng.choices(
                ["value_first", "bargain_hunter", "promo_aware", "lowball_tester", "silent_hesitant"],
                weights=[52, 18, 12, 8, 10],
            )[0]
        else:
            dstyle = rng.choices(["value_first", "bargain_hunter", "silent_hesitant"], weights=[78, 12, 10])[0]
        h = Hidden(archetype=arche, goal=rng.choice(GOALS_BY_SEGMENT[seg]), fit_ticket=tier,
                   budget_usd=stated_budget * rng.uniform(0.9, 1.2), profile=rng.choice(["analytical", "relationship", "results", "cautious"]),
                   indecision=round(rng.uniform(0, 1), 2), primary_objection=obj,
                   patience=1 if arche == "opt_out_prone" else rng.randint(3, 7),
                   quantity=rng.choices([1, 2, 3], weights=[85, 10, 5])[0], language=lang, country_code=cc,
                   discount_style=dstyle,
                   responsiveness={"voice": round(rng.uniform(0.4, 0.95), 2), "whatsapp": round(rng.uniform(0.5, 0.95), 2),
                                   "email": round(rng.uniform(0.3, 0.85), 2)},
                   eligible=rng.random() > (0.15 if tier in ("pass_student", "pass_investor") else 0))
        h.should_buy = _should_buy(h, consent)
        personas.append(Persona(lead, h))
    return personas[:n]


def ticket_fits(ticket_code: str, persona: Persona) -> bool:
    return ticket_code == persona.hidden.fit_ticket
