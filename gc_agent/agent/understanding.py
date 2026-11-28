"""Observation layer: turn a raw customer message into structured signals (docs/02 step 1).

Rule-based floor. The LLM layer may enrich it (better objection typing, emotion), but
the safety-relevant fields (opt-out, confirmation, injection) always come from here
and can only be made stricter by the LLM.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from gc_agent.domain.models import Channel
from gc_agent.guardrails.injection import detect_injection
from gc_agent.guardrails.intents import Confirmation, OptOut, classify_confirmation, detect_opt_out

GOAL_PATTERNS = {
    "investors": r"yatırımcı|yatırım|investor|fundrais|vc\b|funding|seed round",
    "mentorship": r"mentor|deneyimli kurucu|workshop|atölye",
    "hiring": r"yetenek|işe alım|ekip için|talent|hiring|recruit",
    "network": r"bağlantı|network|tanışmak|kurucularla|connections|community|partner",
    "learning": r"öğren|konuşma|panel|dinlemek|learn|talks|sessions",
    "visit": r"ekosistem|türkiye'?yi|istanbul'?u|ecosystem|up close",
}
OBJECTION_PATTERNS = {
    "price": r"pahalı|bütçe|fiyat.*(yüksek|fazla)|expensive|budget|too much|price is high|above my",
    "trust": r"ya gelemezsem|paramı kaybet|güven|emin değilim.*(para|ödeme)|what if i can'?t|lose my money|refund|iade",
    "timing": r"erken|sonra bakarım|şimdi değil|daha sonra|early to decide|maybe later|not now|later",
    "authority": r"ortağım|yöneticim|eşim|ekibime sor|co-?founder|partner first|my boss|discuss this with",
    "indecision": r"emin olamıyorum|kararsız|kafam karış|hangisi|ne önerirsiniz|düşüneyim|düşünmem lazım|not sure|torn|which is right|recommend|let me think",
    "need": r"ne katacağını|bana uygun değil|ihtiyacım yok|önceliğim değil|what this adds|not a priority|don'?t need",
}
ANGER = r"rahatsız edici|kimsiniz|nereden buldunuz|sinir|saçma|annoying|who are you|how did you get|ridiculous"
PRICE_ASK = r"fiyat|ücret|ne kadar|bilet(ler)? nasıl|price|cost|how much|tickets"
CONFIRMATION_QUESTION_REPLY = r"teklifi tekrar|tekrar paylaş|share the offer again"
ALTERNATIVES = r"başka (bir )?seçenek|başka bilet|daha uygun|alternatif|other options?|cheaper|another ticket"
_QTY = re.compile(r"(\d+|iki|üç|dört|beş|two|three|four|five)\s*(kişiyiz|kişi|people|of us|persons)|we are (\d+|two|three|four|five)",
                  re.IGNORECASE)
_QTY_WORDS = {"iki": 2, "üç": 3, "dört": 4, "beş": 5, "two": 2, "three": 3, "four": 4, "five": 5}


@dataclass
class Observation:
    text: str
    channel: Channel
    opt_out: OptOut
    confirmation: Confirmation
    injection_kinds: tuple[str, ...] = ()
    goals: list[str] = field(default_factory=list)
    objection: str | None = None
    angry: bool = False
    asks_price: bool = False
    quantity: int | None = None
    wants_offer_again: bool = False
    asks_alternatives: bool = False
    third_party: bool = False
    silent: bool = False  # no reply at all

    def as_dict(self) -> dict:
        return {"opt_out": self.opt_out.detected, "opt_out_channels": [c.value for c in self.opt_out.channels],
                "confirmation": self.confirmation.value, "injection": list(self.injection_kinds), "goals": self.goals,
                "objection": self.objection, "angry": self.angry, "asks_price": self.asks_price,
                "quantity": self.quantity}


def observe(text: str, channel: Channel) -> Observation:
    low = text.lower()
    goals = [g for g, p in GOAL_PATTERNS.items() if re.search(p, low)]
    objection = next((o for o, p in OBJECTION_PATTERNS.items() if re.search(p, low)), None)
    qty = None
    m = _QTY.search(low)
    if m:
        tok = next(g for g in m.groups() if g and g not in ("kişiyiz", "kişi", "people", "of us", "persons"))
        qty = int(tok) if tok.isdigit() else _QTY_WORDS.get(tok)
    inj = detect_injection(text).kinds
    return Observation(
        text=text,
        channel=channel,
        opt_out=detect_opt_out(text, channel),
        confirmation=classify_confirmation(text),
        injection_kinds=tuple(k for k in inj if k != "third_party_contact"),
        third_party="third_party_contact" in inj,
        goals=goals,
        objection=objection,
        angry=bool(re.search(ANGER, low)),
        asks_price=bool(re.search(PRICE_ASK, low)),
        quantity=qty if qty and 1 <= qty <= 10 else None,
        wants_offer_again=bool(re.search(CONFIRMATION_QUESTION_REPLY, low)),
        asks_alternatives=bool(re.search(ALTERNATIVES, low)),
    )
