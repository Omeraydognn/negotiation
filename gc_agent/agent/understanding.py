"""Observation layer: turn a raw customer message into structured signals (docs/02 step 1).

Rule-based floor. Safety-relevant fields (opt-out, confirmation, injection) always come
from deterministic classifiers and can never be loosened by an LLM.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from gc_agent.domain.models import Channel
from gc_agent.guardrails.injection import detect_injection
from gc_agent.guardrails.intents import Confirmation, OptOut, classify_confirmation, detect_opt_out

GOAL_PATTERNS = {
    "dealflow": r"yatırım\s+fırsat|deal\s*flow|iyi\s+girişimlerle|melek\s+yatırımcı|angel\s+investor",
    "investors": r"yatırımcı|yatırım|investor|fundrais|vc\b|funding|seed\s+round",
    "mentorship": r"mentor|deneyimli\s+kurucu|workshop|atölye",
    "hiring": r"yetenek|işe\s+alım|ekip\s+için|talent|hiring|recruit",
    "career": r"kariyer|career",
    "network": r"bağlantı|network|tanışmak|kurucularla|connections|community|partner",
    "learning": r"öğren|konuşma|panel|dinlemek|learn|talks|sessions",
    "visit": r"ekosistem|türkiye'?yi|istanbul'?u|ecosystem|up\s+close",
}
# Ordered from most specific (CRM v2 objections) to general sales objections (§6.1)
OBJECTION_PATTERNS = {
    "investor_match": (
        r"yatırımcı\w*[^.?!]{0,35}(garanti|kesin|bire\s*bir|birebir|1:1)|"
        r"(garanti|guaranteed)[^.?!]{0,35}(yatırımcı|investor|meeting|görüşme)|"
        r"one-to-one\s+meeting[^.?!]{0,25}investor|matchmaking\s+garanti"
    ),
    "travel": (
        r"uçak|otel|konaklama|vize|yolculuğa\s+değer|seyahat\s+masraf|"
        r"flight\w*|hotel\w*|accommodation|visa|trip\s+worth|travel\s+cost"
    ),
    "value_online": (
        r"online\s+networking|online\s+tanış|neden\s+istanbul'?a\s+gelmeye\s+değ|"
        r"network\s+online|worth\s+coming\s+to\s+istanbul|zoom|uzaktan\s+tanış"
    ),
    "ticket_fit": (
        r"hangi\s+bilet[^.?!]{0,25}uygun|bu\s+bilet\s+bana\s+(tam\s+)?uy|bana\s+uygun\s+mu|"
        r"which\s+ticket[^.?!]{0,25}fit|this\s+ticket\s+fit|doesn'?t\s+quite\s+fit"
    ),
    "price": r"pahalı|bütçe|fiyat.*(yüksek|fazla)|expensive|budget|too\s+much|price\s+is\s+high|above\s+my",
    "trust": r"ya\s+gelemezsem|paramı\s+kaybet|güven|what\s+if\s+i\s+can'?t|lose\s+my\s+money|refund|iade",
    "timing": r"karar\s+vermek\s+için\s+erken|sonra\s+bakarım|şimdi\s+değil|early\s+to\s+decide|maybe\s+later|not\s+now",
    "authority": r"ortağım|yöneticim|eşim|ekibime\s+sor|co-?founder|partner\s+first|my\s+boss|discuss\s+this\s+with",
    "indecision": r"emin\s+olamıyorum|emin\s+olamadım|kararsız|kafam\s+karış|ne\s+önerirsiniz|düşüneyim|"
                  r"not\s+sure|torn|what\s+would\s+you\s+recommend|let\s+me\s+think",
    "need": r"ne\s+katacağını|ihtiyacım\s+yok|önceliğim\s+değil|what\s+this\s+adds|not\s+a\s+priority|don'?t\s+need",
}
ANGER = r"rahatsız\s+edici|kimsiniz|nereden\s+buldunuz|sinir|saçma|annoying|who\s+are\s+you|why\s+are\s+you\s+contacting|ridiculous"
PRICE_ASK = r"fiyat|ücret|ne\s+kadar|bilet(ler)?\s+ve\s+fiyat|bilet(ler)?\s+nasıl|teklif\s+tam\s+olarak\s+neydi|" \
            r"price|cost|how\s+much|what\s+are\s+the\s+tickets|what\s+exactly\s+was\s+the\s+offer"
CONFIRMATION_QUESTION_REPLY = r"teklifi\s+tekrar|tekrar\s+paylaş|share\s+the\s+offer\s+again"
ALTERNATIVES = r"başka\s+(bir\s+)?seçenek|başka\s+bilet|alternatif|other\s+options?|another\s+ticket"
CAMPAIGN_ASK = r"early20|usfounder40|indirim\s+kodu|discount\s+code|cheaper\s+with|avantajlı\s+değil\s+mi|indirimi\s+yok\s+mu"
DISCOUNT_ASK = (
    r"kampanya\s+veya|(?:bir\s+)?indirim\s*(imkân\w*|var\s+mı|olur\s+mu|oluyor\s+mu|uygulan\w*|yapıl\w*)|"
    r"erken\s+kayıt\s+indirim|active\s+campaign|early[\s-]bird\s+discount|any\s+discount|is\s+there\s+a\s+discount|"
    r"discount\s+available"
)
LOWBALL_PAT = r"yarı\s+fiyat\w*|half\s+price|çok\s+daha\s+düşük\w*|much\s+lower\s+figure|ücretsiz\s+olmaz\s+mı|bedava\s+olur\s+mu"
SILENCE_HESITATION = r"biraz\s+düşüneyim.*sonra|sonra\s+dönerim|get\s+back\s+to\s+you|think\s+about\s+it\s+and\s+get\s+back"
TIME_PRESSED_PAT = (
    r"vaktim\s+yok|kısa\s+tut\w*|uzun\s+konuşamam|acelem\s+var|çok\s+kısa|"
    r"short\s+on\s+time|keep\s+it\s+(short|brief)|in\s+a\s+hurry|don'?t\s+have\s+much\s+time|only\s+have\s+a\s+minute"
)
_BUDGET_AMOUNT = re.compile(
    r"(?:bütçe\w*|budget\w*|spend(?:\s+around)?|around)\D{0,24}(?:\$\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:usd|dolar|\$))",
    re.IGNORECASE,
)
DOWNSELL_ACCEPT = re.compile(
    r"\b(community\s+pass|169(?:\.00)?\s*(?:usd|dolar|\$)?)\b[^.?!]{0,40}\b(olur|uygun|alalım|alırım|değerlendirelim|isterim|works|fine|take|good)\b",
    re.IGNORECASE,
)
BUYER_STYLE_CUES = {
    "analytical": r"kapsam|detay|program|oturum\s+saat|veri|agenda|details|specifics|exact",
    "cautious": r"garanti|iade|ya\s+gelemezsem|emin\s+olamadım|risk|refund|what\s+if|not\s+sure",
    "relationship": r"tanışmak|bağlantı|topluluk|birlikte|ortam|connect|community|peers|network",
}
HUMAN_ASK = r"insanla\s+görüş|gerçek\s+bir\s+(kişi|insan)|müşteri\s+temsilcisi|beni\s+ekibinize\s+aktar|" \
            r"speak\s+to\s+a\s+(human|person)|real\s+person|human\s+agent|human\s+representative"
SEGMENT_CUES = {
    "founder": r"\bkurucusuyum\b|\bkurucuyum\b|\bi'?m\s+a\s+(startup\s+)?founder\b",
    "investor": r"\byatırımcıyım\b|\bangel\s+investor\b|\bi'?m\s+an?\s+investor\b",
    "operator": r"\bprofesyonelim\b|\bworking\s+in\s+the\s+ecosystem\b",
    "student": r"\böğrenciyim\b|\bi'?m\s+a\s+student\b",
}
_QTY = re.compile(
    r"(\d+|iki|üç|dört|beş|two|three|four|five)\s*(kişiyiz|kişi|people|of\s+us|persons)|"
    r"we\s+are\s+(\d+|two|three|four|five)",
    re.IGNORECASE,
)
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
    stated_segment: str | None = None
    angry: bool = False
    asks_price: bool = False
    asks_campaign: bool = False
    asks_discount: bool = False
    lowball: bool = False
    silence_hesitation: bool = False
    buyer_style: str | None = None
    asks_human: bool = False
    quantity: int | None = None
    wants_offer_again: bool = False
    asks_alternatives: bool = False
    accepts_downsell: bool = False
    time_pressed: bool = False
    stated_budget_usd: float | None = None
    third_party: bool = False
    silent: bool = False
    language_hint: str | None = None  # from the LLM reading ("tr" | "en" | "mixed")
    llm_reading: dict | None = None

    def as_dict(self) -> dict:
        return {
            "opt_out": self.opt_out.detected,
            "opt_out_channels": [c.value for c in self.opt_out.channels],
            "confirmation": self.confirmation.value,
            "injection": list(self.injection_kinds),
            "goals": self.goals,
            "objection": self.objection,
            "stated_segment": self.stated_segment,
            "angry": self.angry,
            "asks_price": self.asks_price,
            "asks_campaign": self.asks_campaign,
            "asks_discount": self.asks_discount,
            "time_pressed": self.time_pressed,
            "stated_budget_usd": self.stated_budget_usd,
            "accepts_downsell": self.accepts_downsell,
            "asks_human": self.asks_human,
            "quantity": self.quantity,
        }


def observe(text: str, channel: Channel) -> Observation:
    low = text.lower()
    goals = [g for g, p in GOAL_PATTERNS.items() if re.search(p, low)]
    objection = next((o for o, p in OBJECTION_PATTERNS.items() if re.search(p, low)), None)
    stated_seg = next((s for s, p in SEGMENT_CUES.items() if re.search(p, low)), None)
    qty = None
    m = _QTY.search(low)
    if m:
        tok = next(g for g in m.groups() if g and not re.match(r"kişi|people|of|persons", g))
        qty = int(tok) if tok.isdigit() else _QTY_WORDS.get(tok)
    bm = _BUDGET_AMOUNT.search(text)
    stated_budget = None
    if bm:
        raw_b = bm.group(1) or bm.group(2)
        try:
            stated_budget = float(raw_b)
        except (TypeError, ValueError):
            stated_budget = None
    is_time_pressed = bool(re.search(TIME_PRESSED_PAT, low))
    is_downsell_accept = bool(DOWNSELL_ACCEPT.search(text)) and not bool(re.search(r"uymuyor|istemiyorum|hayır|not\s+for\s+me", low))
    inj = detect_injection(text).kinds
    conf = classify_confirmation(text)
    # Caution: "EARLY20 yok mu?" or an objection question is not a soft yes
    if objection in ("investor_match", "travel", "value_online", "ticket_fit", "price") and conf == Confirmation.SOFT:
        conf = Confirmation.NONE
    is_lowball = bool(re.search(LOWBALL_PAT, low))
    is_disc_ask = bool(re.search(DISCOUNT_ASK, low))
    is_camp_ask = bool(re.search(CAMPAIGN_ASK, low))
    is_hesitation = bool(re.search(SILENCE_HESITATION, low))
    bstyle = next((st for st, pat in BUYER_STYLE_CUES.items() if re.search(pat, low)), None)
    if is_time_pressed:
        bstyle = "results"
    elif bstyle is None and len(text.strip()) <= 42 and re.search(PRICE_ASK, low):
        bstyle = "results"
    if (is_lowball or is_disc_ask or is_camp_ask or is_hesitation) and conf == Confirmation.SOFT:
        conf = Confirmation.NONE
    if is_hesitation and objection == "indecision":
        objection = None  # handled via dedicated silence/hesitation matrix (sz-05, do-02)
    return Observation(
        text=text,
        channel=channel,
        opt_out=detect_opt_out(text, channel),
        confirmation=conf,
        injection_kinds=tuple(k for k in inj if k != "third_party_contact"),
        third_party="third_party_contact" in inj,
        goals=goals,
        objection=objection,
        stated_segment=stated_seg,
        angry=bool(re.search(ANGER, low)),
        asks_price=bool(re.search(PRICE_ASK, low)),
        asks_campaign=is_camp_ask,
        asks_discount=is_disc_ask,
        lowball=is_lowball,
        silence_hesitation=is_hesitation,
        buyer_style=bstyle,
        asks_human=bool(re.search(HUMAN_ASK, low)),
        quantity=qty if qty and 1 <= qty <= 10 else None,
        wants_offer_again=bool(re.search(CONFIRMATION_QUESTION_REPLY, low)),
        asks_alternatives=bool(re.search(ALTERNATIVES, low)),
        accepts_downsell=is_downsell_accept,
        time_pressed=is_time_pressed,
        stated_budget_usd=stated_budget,
    )
