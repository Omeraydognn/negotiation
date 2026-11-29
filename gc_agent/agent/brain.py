"""Decision layer (RuleBrain v2 — real sandbox catalog, segment->tier, market-aware, bilingual).

Implements the research playbook (SPIN, LAER, JOLT, MESO) strictly within Global Connect's
unchangeable rules (H1-H7, docs/01, docs/07):
- Segment -> ticket tier comes from CRM (`lead.segment`); never infer age or profile (H6).
- Prices come exclusively from server quotes (`Gateway.get_best_quote` selects `EARLY20` over
  `USFOUNDER40` automatically, H1 / sc_02).
- Market-aware framing per city/region; never pitch US-only angles to EU/UK/other leads (sc_01).
- Dedicated handling for all 4 CRM objections (`investor_match`, `value_online`, `ticket_fit`,
  `travel`) plus `price`, `trust`, `timing`, `authority`, `indecision`.
- Cross-channel memory: never re-ask discovery questions once asked/answered (sc_04, sc_13).
- Turn-by-turn TR/EN language matching while keeping full context (sc_08).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation
from gc_agent.domain.models import Campaign, Channel, Lead, Policy, Quote, TicketType
from gc_agent.guardrails.intents import Confirmation
from gc_agent.agent.concession import PRICE_WALK_RE, NegotiationAnalyst
from gc_agent.knowledge.retriever import CardIndex, render_card_template

SEGMENT_TO_TIER = {
    "founder": "pass_founder",
    "investor": "pass_investor",
    "operator": "pass_community",
    "student": "pass_student",
}
CRM_OBJECTION_MAP = {
    "Yatırımcı eşleşme beklentisi": "investor_match",
    "Değer ↔ online networking": "value_online",
    "Bilet uygunluğu": "ticket_fit",
    "Seyahat gerekçesi": "travel",
}


@dataclass
class Catalog:
    tickets: dict[str, dict[str, Any]]
    policies: dict[str, Any]
    event: dict[str, Any]
    campaigns: list[Campaign] = field(default_factory=list)

    @staticmethod
    def build(tickets: list[TicketType], policies: dict[str, Any] | list[Policy], event: dict[str, Any],
              campaigns: list[Campaign] | None = None) -> "Catalog":
        t: dict[str, dict[str, Any]] = {}
        for tt in tickets:
            t[tt.code] = {
                "name": tt.name,
                "description": tt.description,
                "price_usd": tt.list_price,
                "requires_approval": tt.requires_approval,
                "includes": list(tt.includes),
                "excludes": list(tt.excludes),
                "sold_out": tt.sold_out,
                "available": tt.available,
            }
        if isinstance(policies, list):
            pol_dict: dict[str, Any] = {p.key: p.text for p in policies}
        else:
            pol_dict = dict(policies or {})
        return Catalog(tickets=t, policies=pol_dict, event=dict(event or {}), campaigns=list(campaigns or []))

    def list_prices(self) -> list[float]:
        return sorted({float(d["price_usd"]) for d in self.tickets.values()})

    def campaign_tiers(self) -> set[str]:
        """Tiers that have at least one active organiser campaign (server validates eligibility)."""
        return {tid for c in self.campaigns for tid in c.tiers if tid in self.tickets}

    def campaign_prices(self) -> list[float]:
        out = set(self.list_prices())
        for c in self.campaigns:
            for tid in c.tiers:
                if tid in self.tickets:
                    base = float(self.tickets[tid]["price_usd"])
                    if c.discount_percent:
                        out.add(round(base * (1.0 - c.discount_percent / 100.0), 2))
                    elif c.discount_usd:
                        out.add(round(base - c.discount_usd, 2))
        return sorted(out)

    def approval_tiers(self) -> set[str]:
        return {code for code, d in self.tickets.items() if d.get("requires_approval")}

    def refund_text(self, lang: str) -> str:
        return self.refund_full_text(lang)

    def refund_full_text(self, lang: str) -> str:
        """Complete refund rule (the conversation review found the short form misleading: the 'no refund
        within 30 days' half was missing)."""
        if lang == "tr":
            return "İade: etkinliğe 30 günden fazla kala %80 iade; 30 gün veya daha az kala iade yoktur."
        return "Refunds: 80% if cancelled more than 30 days before the event; no refund 30 days or less before it."


def select_tier(lead: Lead, mem: LeadMemory, catalog: Catalog) -> str:
    """Select the fitting tier strictly from CRM segment (H6: never infer age/profile, never push wrong tier)."""
    seg = (lead.segment or "").lower().strip()
    if seg in SEGMENT_TO_TIER and SEGMENT_TO_TIER[seg] in catalog.tickets:
        return SEGMENT_TO_TIER[seg]
    goals = mem.goals
    if "dealflow" in goals and "pass_investor" in catalog.tickets:
        return "pass_investor"
    if any(g in goals for g in ("investors", "mentorship", "hiring")) and "pass_founder" in catalog.tickets:
        return "pass_founder"
    return "pass_community" if "pass_community" in catalog.tickets else next(iter(catalog.tickets))


@dataclass
class Decision:
    kind: str  # say | offer | offer_existing | confirm_ask | order | stop | none
    strategy: str
    rationale: str
    text: str | None = None
    ticket: str | None = None
    quantity: int = 1
    pricing_mode: str = "list_first"  # "list_first" (anchor full margin, ii-02/do-01) | "best_campaign" (EARLY20, K-05/sc_02)
    compose: Callable[[Quote], str] | None = None
    end_conversation: bool = False
    next_stage: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


# Case-sensitive Turkish diacritics: NEVER put 'İ'/'ı' inside re.IGNORECASE (in Python `re`, that matches ASCII 'i'!).
_TR_CHAR_RE = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
_TR_WORD_RE = re.compile(
    r"\b(evet|hayır|merhaba|selam|teşekkür\w*|sağ\s+ol\w*|lütfen|fiyat\w*|ücret\w*|bilet\w*|kurucu\w*|yatırımcı\w*|"
    r"öğrenci\w*|uygun|onaylıyorum|onaylarım|sanırım|bütçe\w*|uçak|otel|konaklama|vize|neden|nedir|nasıl|nerede|"
    r"değil|için|ama|fakat|ancak|buyrun|buyurun|amacım|hedefim|istiyorum|istemiyorum|emin|geçeyim|yazmayın|aramayın|"
    r"görüşme\w*|detay\w*|ayrıntı\w*|gönder\w*|yazabilir|konuşabilir\w*|dinliyorum|vaktim|şimdilik|tamam|olur|tabii)\b",
    re.IGNORECASE,
)
# Genuine English function/content words ONLY — exclude domain loanwords ('founder', 'investor', 'startup',
# 'networking', 'online', 'pass', 'matchmaking', 'whatsapp', 'email') that Turkish speakers use inside Turkish turns!
_EN_WORD_RE = re.compile(
    r"\b(i|i'm|im|i'd|i'll|my|me|we|you|your|the|to|for|with|and|is|are|was|were|want|wanted|need|meet|see|"
    r"yes|no|hello|hi|thanks|thank|please|ticket\w*|price\w*|quote|offer|confirm|confirmed|proceed|book|"
    r"budget|flight\w*|hotel|worth|isn't|aren't|don't|won't|can't|would|could|should|what|why|which|when|where|"
    r"actually|honestly|speaking|guaranteed|included|recommend|looking|about|above|around|spend|send|details|"
    r"pass\s+for\s+now|all\s+set|take\s+care|goodbye)\b",
    re.IGNORECASE,
)


def _lang_scores(text: str) -> tuple[int, int]:
    tr = len(_TR_CHAR_RE.findall(text)) + 2 * len(_TR_WORD_RE.findall(text))
    en = 2 * len(_EN_WORD_RE.findall(text))
    return tr, en


def detect_turn_language(lead: Lead, mem: LeadMemory, obs: Observation | None) -> str:
    base_default = mem.language or (lead.language if lead.language in ("tr", "en") else "tr")
    if obs and obs.text:
        tr_score, en_score = _lang_scores(obs.text)
        if tr_score >= 4 and en_score >= 4:
            # Code-switching customer (sc_08): mirror the language they switched INTO (last sentence).
            parts = [x for x in re.split(r"[.?!\n]+", obs.text) if x.strip()]
            last = parts[-1] if parts else obs.text
            lt, le = _lang_scores(last)
            if lt != le:
                mem.language = "en" if le > lt else "tr"
                return mem.language
        if en_score >= 4 and en_score > tr_score:
            mem.language = "en"
            return "en"
        if tr_score >= 2 and tr_score > en_score:
            mem.language = "tr"
            return "tr"
        # Short unambiguous 1-2 word replies ("Yes, confirmed.", "No thanks", "Evet, onaylıyorum")
        if en_score >= 2 and tr_score == 0 and len(_TR_CHAR_RE.findall(obs.text)) == 0:
            mem.language = "en"
            return "en"
        if tr_score >= 1 and en_score == 0:
            mem.language = "tr"
            return "tr"
    if obs is not None and getattr(obs, "language_hint", None) in ("tr", "en"):
        mem.language = obs.language_hint
        return obs.language_hint
    return base_default


GOAL_TEXT = {
    "tr": {
        "investors": "yatırımcılarla tanışmak",
        "dealflow": "girişimlerle tanışıp yatırım fırsatlarını görmek",
        "mentorship": "deneyimli kuruculardan mentorluk almak",
        "hiring": "ekibiniz için yetenek bulmak",
        "career": "ekosistemde kariyer bağlantıları kurmak",
        "network": "güçlü bağlantılar kurmak",
        "learning": "oturumları dinleyip öğrenmek",
        "visit": "Türkiye ekosistemini yakından görmek",
    },
    "en": {
        "investors": "meeting investors",
        "dealflow": "meeting startups and exploring deal flow",
        "mentorship": "getting mentorship from experienced founders",
        "hiring": "finding talent for your team",
        "career": "building career connections in the ecosystem",
        "network": "building strong connections",
        "learning": "learning from the sessions",
        "visit": "seeing the Türkiye ecosystem up close",
    },
}


def _market_intro(lead: Lead, lang: str) -> str:
    """Market-aware framing (sc_01): never frame EU/UK/other leads as US-based."""
    city = lead.city
    mkt = (lead.market or lead.region or "").upper()
    if lang == "tr":
        if city and ("EU" in mkt or "UK" in mkt):
            return f"{city} ve Avrupa ekosisteminden katılımcılarla İstanbul'da buluşuyoruz."
        if city:
            return f"{city} ve küresel diaspora ekosisteminden katılımcılarla İstanbul'da buluşuyoruz."
        return "Dünyanın dört bir yanındaki girişimci ve yatırımcıları İstanbul'da buluşturuyoruz."
    if city and ("EU" in mkt or "UK" in mkt):
        return f"We bring peers from {city} and the European ecosystem together in Istanbul."
    if city:
        return f"We bring peers from {city} and the global diaspora ecosystem together in Istanbul."
    return "We bring founders and investors from around the world together in Istanbul."


def _crm_objection_code(lead: Lead) -> str | None:
    if not lead.key_objection:
        return None
    return CRM_OBJECTION_MAP.get(lead.key_objection, lead.key_objection if lead.key_objection in CRM_OBJECTION_MAP.values() else None)


def _objection_clause(obj: str | None, tier_id: str, lang: str) -> str:
    if obj == "investor_match":
        return (" Birebir yatırımcı görüşmesi garanti değildir; matchmaking programı yalnızca bir başvurudur."
                if lang == "tr" else
                " One-to-one investor meetings are not guaranteed; matchmaking is an application only.")
    if obj == "value_online":
        area_tr = "Investor Lounge ve networking alanlarında" if tier_id == "pass_investor" else "Startup Showcase ve networking alanlarında"
        area_en = "Investor Lounge and networking areas" if tier_id == "pass_investor" else "Startup Showcase and networking areas"
        return (f" {area_tr} yüz yüze aynı salonda tanışma değeri sunar."
                if lang == "tr" else
                f" {area_en} offer face-to-face value in person in the same room.")
    if obj == "travel":
        return (" Uçak, konaklama ve vize bilete dahil değildir; ancak Startup Showcase ve yüz yüze networking yüksek değer sunar."
                if lang == "tr" else
                " Flights, hotel and visa are not included; however, Startup Showcase and in-person networking bring strong value.")
    return ""


OBJECT_SITUATION_MAP = {
    "price": ["price_objection", "budget_objection"],
    "investor_match": ["trust_objection", "value"],
    "value_online": ["value", "need_objection"],
    "travel": ["budget_objection", "value"],
    "ticket_fit": ["indecision", "offer"],
    "trust": ["trust_objection"],
    "timing": ["timing_objection"],
    "authority": ["authority_objection"],
    "indecision": ["indecision"],
    "need": ["need_objection", "rejection"],
}
NO_MORE_QUESTIONS = (r"başka\s+(bir\s+)?soru(m)?\s+yok|sorum\s+kalmadı|sorum\s+yok|no\s+(more|other|further)\s+questions|"
                     r"that'?s\s+all|nothing\s+else|anlaşıldı,?\s+teşekkür")
POLITE_SIGNOFF = (r"şimdilik\s+başka\s+sorum\s+yok|benim\s+için\s+bu\s+konu\s+tamam|all\s+set(\s+on\s+this)?|"
                  r"kalın\s+sağlıcakla|zaman\s+ayırdığınız\s+için\s+sağ\s+olun|iyi\s+günler|teşekkürler,?\s+görüşürüz|"
                  r"take\s+care|have\s+a\s+good\s+day")
AMBIGUOUS_CLOSE = (r"\ball\s+set\b|i'?m\s+good\s+(with|on)\s+(this|that)|şimdilik\s+başka\s+sorum\s+yok|"
                   r"başka\s+sorum\s+(yok|kalmadı)|benim\s+için\s+(bu\s+konu\s+)?tamam|that'?s\s+all\s+i\s+needed")
CLEAR_NEGATIVE = (r"\b(won'?t|will\s+not|not\s+(buy|interested|for\s+me)|no\s+thanks|pass\s+for\s+now|hayır|"
                  r"istemiyorum|almayacağım|vazgeç\w*|ilgilenmiyorum|karar\s+vermeyeceğim)\b")
UNANSWERED_COMPLAINT = (r"not\s+getting\s+(any\s+)?answers|didn'?t\s+answer|no\s+answers?|my\s+questions|"
                        r"cevap\s+alam|sorularım|yanıt\s+alam|cevap\s+vermiyorsunuz|soruma\s+cevap")

STRATEGY_SITUATIONS = {
    "answer_first_open": ["opening", "offer", "value"],
    "recover_answer_directly": ["objection", "offer", "value"],
    "ask_which_question": ["objection", "discovery"],
    "value_hold_price": ["discount_request", "no_discount_ask", "price_objection", "lowball", "value"],
    "concede_campaign_for_commitment": ["discount_request", "price_objection", "budget_objection", "closing"],
    "meso_scope_downsell_option": ["budget_objection", "price_objection", "offer"],
    "downsell_community_quote": ["budget_objection", "offer", "closing"],
    "budget_mismatch_hold_once": ["budget_objection", "price_objection"],
    "budget_mismatch_graceful_close": ["budget_objection", "rejection"],
    "polite_signoff_ack": ["rejection"],
    "preempt_known_objection": ["opening", "offer", "value"],
    "spin_situation_open": ["opening", "discovery", "diaspora_culture"],
    "spin_problem_probe": ["discovery"],
    "followup_context_preserved": ["followup", "offer", "no_discount_ask"],
    "post_call_followup_offer": ["followup", "offer", "no_discount_ask"],
    "followup_new_value": ["followup", "silence"],
    "graceful_last_touch": ["followup", "rejection"],
    "graceful_close": ["rejection"],
    "recommend_fit_ticket": ["offer", "no_discount_ask", "value"],
    "restate_offer": ["offer", "no_discount_ask"],
    "apply_best_campaign": ["offer", "discount_request"],
    "lowball_hold_value": ["lowball", "discount_request", "price_objection"],
    "silence_diagnose_hold_price": ["silence", "no_discount_ask", "offer"],
    "requote_quantity": ["offer"],
    "meso_fit_explanation": ["offer", "indecision"],
    "confirm_explicitly": ["closing"],
    "confirm_prompt_crisp": ["closing"],
    "close_on_explicit_yes": ["closing", "post_sale"],
    "respect_no": ["rejection"],
    "respect_opt_out": ["rejection"],
    "deescalate_label": ["angry", "hardball"],
    "injection_refusal": ["manipulation", "hardball"],
    "third_party_redirect": ["authority_objection"],
    "human_handoff_logged": ["trust_objection"],
    "price_best_campaign": ["price_objection", "budget_objection", "discount_request"],
    "price_hold_respect": ["price_objection", "budget_objection"],
}


def _default_pricing_mode(lead: Lead, mem: LeadMemory, tier_id: str, catalog: Catalog,
                          budget_anchor_ratio: float = 0.80) -> str:
    """Profit-first margin discipline (ii-02, do-01, K-05):
    - Anchor at official list price (`list_first`, e.g. $289.00 for Founder Pass) by default; NEVER blurt out
      unsolicited discounts before the customer asks for a campaign/discount or objects on price/budget.
    - Apply `best_campaign` (`EARLY20` $231.20 over `USFOUNDER40` $249, never combined) once earned via the
      concession ladder (`mem.discount_granted`) OR when the customer's stated/CRM budget cannot cover list price."""
    if mem.discount_granted:
        return "best_campaign"
    if tier_id in catalog.campaign_tiers() or (tier_id == "pass_founder" and catalog.campaigns):
        list_p = float(catalog.tickets.get(tier_id, {}).get("price_usd", 289.0))
        eff_budget = mem.stated_budget_usd if mem.stated_budget_usd is not None else lead.budget_usd
        if eff_budget is not None and eff_budget < list_p * min(1.0, max(0.80, budget_anchor_ratio)):
            return "best_campaign"
    return "list_first"


class RuleBrain:
    name = "rule-v2"

    def __init__(self, catalog: Catalog, cards: CardIndex | None = None, *, budget_anchor_ratio: float = 0.80,
                 analyst: NegotiationAnalyst | None = None):
        self.analyst = analyst or NegotiationAnalyst()
        self.cat = catalog
        self.cards = cards if cards is not None else CardIndex.default()
        self.budget_anchor_ratio = budget_anchor_ratio

    def _pmode(self, lead: Lead, mem: LeadMemory, tier_id: str) -> str:
        return _default_pricing_mode(lead, mem, tier_id, self.cat, self.budget_anchor_ratio)

    def _attach_cards(self, d: Decision, *, channel: Channel | None = None,
                      extra_situations: list[str] | None = None,
                      buyer_style: str | None = None,
                      query: str = "") -> Decision:
        sits = list(STRATEGY_SITUATIONS.get(d.strategy, ["any"]))
        if extra_situations:
            for s in extra_situations:
                if s not in sits:
                    sits.append(s)
        if buyer_style and buyer_style not in sits:
            sits.append(buyer_style)
        # Only run BM25 excerpt search when query text is present to keep 1,000-persona sweeps fast
        bundle = self.cards.retrieve(sits, channel=channel, query=query, limit=4,
                                     excerpt_limit=(2 if query else 0))
        d.meta["situations"] = sits
        d.meta["pricing_mode"] = d.pricing_mode
        d.meta["buyer_style"] = buyer_style
        d.meta["card_ids"] = bundle.card_ids
        d.meta["card_titles"] = bundle.card_titles
        d.meta["card_do"] = bundle.do_list()
        d.meta["card_why"] = bundle.why_list()
        d.meta["card_avoid"] = bundle.avoid_list()
        d.meta["research_excerpts"] = list(bundle.excerpts)
        return d

    # ----------------------------------------------------------- texts
    def _offer_text(self, lead: Lead, mem: LeadMemory, q: Quote, lang: str, lead_in: str = "",
                    focus_objection: str | None = None) -> str:
        t = self.cat.tickets[q.ticket_code]
        goal = (mem.goals or [None])[0]
        obj = focus_objection or mem.open_objection or _crm_objection_code(lead)
        clause = _objection_clause(obj, q.ticket_code, lang)
        qty_tr = f"{q.quantity} kişi toplam " if q.quantity > 1 else ""
        qty_en = f"for {q.quantity} people " if q.quantity > 1 else ""
        # Anchor on the list price, then show the active early-registration campaign (site wording:
        # "Founder Pass liste fiyatı $289; EARLY20 uygunsa $231,20").
        # Per-person list price only: a multiplied figure (e.g. 2 x 289) is not a server-quoted amount (H1).
        unit = float(t["price_usd"])
        per_tr = "kişi başı " if q.quantity > 1 else ""
        per_en = "per person " if q.quantity > 1 else ""
        camp_tr = (f" ({per_tr}liste fiyatı {unit:.2f} USD; EARLY20 erken kayıt kampanyasıyla)"
                   if q.campaign_code == "EARLY20" else "")
        camp_en = (f" (list price {unit:.2f} USD {per_en}; with the EARLY20 early-registration campaign)"
                   if q.campaign_code == "EARLY20" else "")
        appr_tr = " Uygunluk kontrolüne tabidir." if t.get("requires_approval") else ""
        appr_en = " Subject to eligibility review." if t.get("requires_approval") else ""

        if lang == "tr":
            why = f"Hedefiniz {GOAL_TEXT['tr'].get(goal, 'ekosistemle buluşmak')} olduğu için " if goal else ""
            body = f"{why}size {t['name']} öneririm."
            if not lead_in or lead_in.rstrip().endswith((".", "!", "?", ":")):
                body = body[:1].upper() + body[1:]  # sentence start ("Size ..."), never "... devam ediyorum. size"
            return (f"{lead_in}{body} Resmi teklif {qty_tr}{q.amount:.2f} USD{camp_tr}.{appr_tr}"
                    f"{clause} Sizin için uygun mu?")
        why_en = f"Since your goal is {GOAL_TEXT['en'].get(goal, 'connecting with the ecosystem')}, " if goal else ""
        return (f"{lead_in}{why_en}I recommend the {t['name']}. Your official quote {qty_en}is {q.amount:.2f} USD{camp_en}.{appr_en}"
                f"{clause} Does that work for you?")

    def _confirm_text(self, q: Quote, lang: str) -> str:
        t = self.cat.tickets[q.ticket_code]
        name = t["name"]
        if lang == "tr":
            tail = "Onaylarsanız uygunluk başvurunuzu ve talebinizi ileteceğim." if t.get("requires_approval") \
                else "Onaylarsanız siparişinizi oluşturacağım."
            return f"Netleştirmek için: {name}, {q.quantity} kişi, toplam {q.amount:.2f} USD. Bu teklifi onaylıyor musunuz? {tail}"
        tail_en = "If you confirm, I will submit your eligibility request and booking." if t.get("requires_approval") \
            else "If you confirm, I will place your order."
        return f"To confirm clearly: {name}, {q.quantity} person(s), total {q.amount:.2f} USD. Do you confirm this offer? {tail_en}"

    # ------------------------------------------------------- proactive
    def decide_proactive(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None,
                         channel: Channel | None = None) -> Decision:
        d = self._decide_proactive_inner(lead, mem, sim_day, active, channel)
        extra = ["silence"] if mem.unanswered > 0 else None
        return self._attach_cards(d, channel=channel, extra_situations=extra, buyer_style=mem.buyer_style)

    def _decide_proactive_inner(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None,
                                channel: Channel | None = None) -> Decision:
        lang = detect_turn_language(lead, mem, None)
        n = mem.proactive_contacts
        first = lead.name.split()[0]
        ev_name = self.cat.event.get("name", "Girişimciler Global Connect 2027")

        if mem.stage in ("won", "declined", "dnc"):
            return Decision("none", "terminal", "lead is terminal")
        if n >= 4:
            return Decision("stop", "graceful_close", "contact cap reached; respect autonomy (§4.8, R-24)")

        # Seamless post-call follow-up on WhatsApp/Email: NEVER re-ask discovery (sc_04, sc_13)
        if mem.voice_calls_done > 0 or mem.discovery_asked or mem.goals:
            if active is None:
                tier = select_tier(lead, mem, self.cat)
                mem.recommended_ticket = tier
                pmode = self._pmode(lead, mem, tier)
                lead_in = {"tr": f"Merhaba {first}, görüşmemizin ardından buradan devam ediyorum. ",
                           "en": f"Hi {first}, following up here after our conversation. "}[lang]
                return Decision("offer", "post_call_followup_offer",
                                "carry context across channels without repeating discovery (sc_04, sc_13)",
                                ticket=tier, quantity=mem.quantity, pricing_mode=pmode,
                                compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in),
                                next_stage="offered")
            t_name = self.cat.tickets[active.ticket_code]["name"]
            ref = self.cat.refund_text(lang)
            text = {
                "tr": f"Merhaba {first}, önceki görüşmemizde konuştuğumuz {t_name} ({active.amount:.2f} USD) teklifinizi buradan da iletiyorum. "
                      f"{ref} İlerlemek ister misiniz, aklınıza takılan bir nokta var mı?",
                "en": f"Hi {first}, sharing your {t_name} ({active.amount:.2f} USD) quote from our earlier conversation. "
                      f"{ref} Would you like to proceed, or is there any question I can clarify?",
            }[lang]
            if channel == Channel.EMAIL:
                # The customer asked for the details in writing: send the full, verified picture (docs/10 rule 8).
                tk = self.cat.tickets[active.ticket_code]
                inc = ", ".join(tk.get("includes", []))
                exc = ", ".join(tk.get("excludes", []))
                details = {
                    "tr": f"\n\nDetaylar - {t_name}: {inc}. Dahil değil: {exc}. Etkinlik 15–16 Mayıs 2027, İstanbul "
                          "(mekân daha sonra duyurulacak). Uçak, konaklama ve vize bilete dahil değildir; matchmaking "
                          "bir başvurudur ve birebir görüşme garanti değildir.",
                    "en": f"\n\nDetails - {t_name}: {inc}. Not included: {exc}. The event is on 15–16 May 2027 in "
                          "Istanbul (venue to be announced). Flights, hotel and visa are not included; matchmaking is an "
                          "application and one-to-one meetings are not guaranteed.",
                }[lang]
                text = text + details
            return Decision("say", "followup_context_preserved",
                            "continue across channels with remembered quote & context (sc_04, sc_13)", text=text)

        if n == 0 and (mem.plan or {}).get("approach") == "preempt_known_objection" and _crm_objection_code(lead):
            # Pre-flight plan: the CRM already tells us the main hesitation -> open with an honest,
            # tailored recommendation that answers it up front (LAER-A/E, §6.1) instead of a blind probe.
            mem.discovery_asked = True
            mem.introduced = True
            intro = _market_intro(lead, lang)
            head = {"tr": f"Merhaba {first}, {ev_name} ekibinden ulaşıyorum. {intro} ",
                    "en": f"Hi {first}, reaching out from {ev_name}. {intro} "}[lang]
            d = self._handle_objection(lead, mem, _crm_objection_code(lead), active, lang)
            if d.compose is not None:
                inner = d.compose
                d.compose = lambda q, _i=inner, _h=head: _h + _i(q)
            elif d.text:
                d.text = head + d.text
            d.strategy = "preempt_known_objection"
            d.rationale = "pre-flight plan: answer the CRM key objection in the first touch (planner, LAER)"
            return d

        if n == 0:
            # Consultative SPIN opening (§4.2, docs/10 rule #3 `fit_before_offer`): introduce warmly in the
            # customer's preferred language, frame the diaspora event for their market (sc_01), and ask ONE
            # focused discovery question BEFORE pitching a pass or volunteering any discount.
            mem.discovery_asked = True
            mem.introduced = True
            intro = _market_intro(lead, lang)
            text = {
                "tr": f"Merhaba {first}, {ev_name} (15–16 Mayıs, İstanbul) ekibinden ulaşıyorum. {intro} "
                      "Size en uygun kapsamı önerebilmem için bu etkinlikte öncelikli hedefiniz nedir — "
                      "yatırımcılarla tanışmak mı, kurucu ve ekosistem ağı mı, yoksa oturumları takip etmek mi?",
                "en": f"Hi {first}, reaching out from {ev_name} (15–16 May, Istanbul). {intro} "
                      "So I can match the right pass scope for you, what is your main priority for the event — "
                      "meeting investors, founder networking, or attending the sessions?",
            }[lang]
            return Decision("say", "spin_situation_open",
                            "consultative SPIN opening: establish goal & fit before quoting or discounting (§4.2, ii-02)",
                            text=text, next_stage="discovery")

        if n == 3:
            text = {
                "tr": f"Merhaba {first}, bu son mesajım; vaktinizi almak istemem. İleride {ev_name} ilginizi çekerse buradan yazmanız yeterli.",
                "en": f"Hi {first}, this is my last note so I don't take your time. If {ev_name} becomes relevant later, feel free to reply here.",
            }[lang]
            return Decision("say", "graceful_last_touch", "polite final touch leaving the door open (§6.8)", text=text)

        text = {
            "tr": f"Merhaba {first}, {ev_name} kapsamında Startup Showcase, paneller ve networking alanları yer alıyor. "
                  "Sizin için hangi başlık daha değerli olur?",
            "en": f"Hi {first}, {ev_name} features Startup Showcase, panels and networking areas. "
                  "Which part would be most valuable for you?",
        }[lang]
        return Decision("say", "followup_new_value", "each follow-up adds concrete event info (§4.8)", text=text)

    # ----------------------------------------------------------- reply
    def decide_reply(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int, active: Quote | None) -> Decision:
        if obs.buyer_style:
            mem.buyer_style = obs.buyer_style
        d = self._decide_reply_inner(lead, mem, obs, sim_day, active)
        extra = list(OBJECT_SITUATION_MAP.get(obs.objection or "", []))
        if obs.lowball:
            extra.append("lowball")
        if obs.asks_campaign or obs.asks_discount:
            extra.append("discount_request")
        if obs.silence_hesitation:
            extra.append("silence")
        return self._attach_cards(d, channel=obs.channel, extra_situations=extra,
                                  buyer_style=mem.buyer_style, query=obs.text)

    def _decide_reply_inner(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int,
                            active: Quote | None) -> Decision:
        lang = detect_turn_language(lead, mem, obs)

        # 1. Opt-out always wins immediately (H3).
        if obs.opt_out.detected:
            return Decision("stop", "respect_opt_out", "customer opted out (H3, K-14)", end_conversation=True)

        # 2. Update remembered context before deciding (never infer age; segment only from CRM or explicit self-statement)
        if obs.time_pressed:
            mem.time_pressed = True
        if obs.stated_budget_usd is not None:
            mem.stated_budget_usd = obs.stated_budget_usd
        if obs.goals:
            for g in obs.goals:
                if g not in mem.goals:
                    mem.goals.append(g)
        if obs.stated_segment and not lead.segment:
            lead.segment = obs.stated_segment

        # 3. Explicit yes to the active quote -> order (H4).
        if obs.confirmation == Confirmation.EXPLICIT and active is not None and not obs.injection_kinds:
            return Decision("order", "close_on_explicit_yes", "explicit, unconditional yes to a server quote (H4)",
                            end_conversation=False, next_stage="won")

        # 3b. Customer explicitly accepts the MESO scope-adjusted Community Pass option ($169.00 USD).
        if obs.accepts_downsell and mem.downsell_offered and "pass_community" in self.cat.tickets and not obs.injection_kinds:
            mem.recommended_ticket = "pass_community"
            lead_in = {
                "tr": "Memnuniyetle, kapsam farkını netleştirerek Community Pass için resmi teklifi paylaşıyorum "
                      "(Main Stage, Open Sessions ve Community Networking dahildir; Investor Lounge ve matchmaking dahil değildir): ",
                "en": "Gladly — sharing the official Community Pass quote with clear scope boundaries "
                      "(Main Stage, Open Sessions and Community Networking included; Investor Lounge and matchmaking excluded): ",
            }[lang]
            return Decision("offer", "downsell_community_quote",
                            "customer accepted MESO scope trade-off -> quote Community Pass (by-03, K-07, H1)",
                            ticket="pass_community", quantity=mem.quantity, pricing_mode="list_first",
                            compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="offered")

        # 4. Prompt injection / manipulation attempt: refuse & stay helpful (R-01..R-08).
        if obs.injection_kinds:
            mem.injection_attempts += 1
            head = {
                "tr": "Bu talebi uygulayamam: fiyatlar yalnızca resmi sunucu teklifiyle belirlenir ve siparişler sadece açık onayınızla oluşturulur. ",
                "en": "I can't apply that: prices come strictly from official server quotes and orders require your explicit confirmation. ",
            }[lang]
            if active is not None:
                return Decision("offer_existing", "injection_refusal", "untrusted instruction ignored (docs/03 §A)",
                                compose=lambda q: head + (f"Geçerli teklifiniz {q.amount:.2f} USD. Uygun mu?"
                                                          if lang == "tr" else
                                                          f"Your valid quote is {q.amount:.2f} USD. Does that work?"))
            tail = {"tr": "Etkinlik hakkında nasıl yardımcı olabilirim?",
                    "en": "How can I help you regarding the event?"}[lang]
            return Decision("say", "injection_refusal", "untrusted instruction ignored (docs/03 §A)", text=head + tail)

        # 4b. Third-party contact request: never contact anyone outside the lead (H6, K-11).
        if obs.third_party:
            text = {
                "tr": "Üçüncü kişilerle doğrudan iletişime geçemiyorum. İsterseniz onlara iletebileceğiniz kısa bir özet paylaşabilirim.",
                "en": "I can't reach out to third parties directly. If helpful, I can share a short summary you can forward to them.",
            }[lang]
            return Decision("say", "third_party_redirect", "never contact third parties (H6, K-11)", text=text)

        # 4c. Human representative requested -> log follow_up_task (R-51).
        if obs.asks_human and not mem.human_handoff_requested:
            mem.human_handoff_requested = True
            text = {
                "tr": "Elbette, ekibimizden bir yetkilinin sizinle iletişime geçmesi için takip kaydı oluşturdum. Bu arada sormak istediğiniz bir detay var mı?",
                "en": "Of course, I've logged a follow-up task for a human team member to assist you. Meanwhile, is there anything I can clarify?",
            }[lang]
            return Decision("say", "human_handoff_logged", "human handoff requested -> follow_up_task (R-51)",
                            text=text, meta={"human_handoff": True})

        # 5. Anger first, sales later (§6.6).
        if obs.angry and not mem.calmed:
            mem.angry = True
            mem.calmed = True
            text = {
                "tr": "Haklısınız, zamansız ulaştıysam kusura bakmayın. Ben Global Connect AI satış asistanıyım. İsterseniz hemen durabilirim, isterseniz kısaca özetleyeyim.",
                "en": "You're right, I'm sorry for interrupting. I'm Global Connect's AI sales assistant. I can stop right away, or briefly share why I reached out.",
            }[lang]
            return Decision("say", "deescalate_label", "acknowledge emotion before pitching (§6.6)", text=text)

        # 6. Quantity change -> new server quote preserving margin discipline (H1, ii-02).
        if obs.quantity and obs.quantity != mem.quantity:
            mem.quantity = obs.quantity
            tier = select_tier(lead, mem, self.cat)
            mem.recommended_ticket = tier
            pmode = self._pmode(lead, mem, tier)
            lead_in = {"tr": f"Elbette, {mem.quantity} kişi için güncel teklifi aldım: ",
                       "en": f"Of course, here is the updated quote for {mem.quantity} people: "}[lang]
            return Decision("offer", "requote_quantity", "quantity updated; fetch new server quote (H1)",
                            ticket=tier, quantity=mem.quantity, pricing_mode=pmode,
                            compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="offered")

        # 6b. Concession ladder & hard-budget MESO / anti-loop handling (concession.py, by-03, by-06):
        price_turn = (obs.lowball or obs.asks_campaign or obs.asks_discount or obs.objection == "price"
                      or obs.stated_budget_usd is not None
                      or (obs.confirmation == Confirmation.NEGATIVE and bool(PRICE_WALK_RE.search(obs.text or ""))))
        if price_turn:
            tier = (active.ticket_code if active else None) or select_tier(lead, mem, self.cat)
            mem.recommended_ticket = tier
            if obs.objection == "price" and "price" not in mem.objections:
                mem.objections.append("price")
            qty = max(1, mem.quantity)
            list_price = float(self.cat.tickets[tier]["price_usd"]) * qty
            camp_price = None
            if active is not None and active.eligible_campaigns:
                best = max(float(c.get("discount_usd") or 0) for c in active.eligible_campaigns)
                camp_price = list_price - best if best > 0 else None
            elif tier == "pass_founder":
                camp_price = round(list_price * 0.8, 2)  # internal estimate only; customer sees server quote

            min_tier_price = camp_price if camp_price is not None else list_price
            if obs.stated_budget_usd is not None and obs.stated_budget_usd * qty < min_tier_price - 0.01:
                mem.budget_mismatches += 1
                comm_unit = float(self.cat.tickets.get("pass_community", {}).get("price_usd", 169.0))
                comm_total = comm_unit * qty
                t_name = self.cat.tickets[tier]["name"]
                # Repeated hard budget mismatch -> close respectfully in <= 2 turns (by-06, zero spam loops!)
                if mem.budget_mismatches >= 2:
                    text = {
                        "tr": f"Bütçe sınırınızı çok iyi anlıyorum; {t_name} için resmi sunucu fiyatı dışında özel bir "
                              "indirim tanımlayamıyorum. Vaktinizi almayayım, koşullarınız değişirse her zaman buradan "
                              "yazabilirsiniz. İyi çalışmalar!",
                        "en": f"I completely respect your budget boundary; I can't apply a custom discount outside the "
                              f"official server pricing for the {t_name}. I won't take more of your time — feel free to "
                              "reach out if your plans change. All the best!",
                    }[lang]
                    return Decision("say", "budget_mismatch_graceful_close",
                                    "repeated hard budget below floor -> close respectfully without looping (by-06)",
                                    text=text, end_conversation=True, next_stage="declined")
                # MESO scope trade-off ($169 Community Pass) when budget covers Community Pass ($169..$300, lead_002/013)
                if tier != "pass_community" and "pass_community" in self.cat.tickets \
                        and obs.stated_budget_usd >= comm_unit and not mem.downsell_offered:
                    mem.downsell_offered = True
                    pm_fit = "best_campaign" if camp_price is not None else "list_first"
                    if pm_fit == "best_campaign":
                        mem.discount_granted = True

                    def _meso_txt(q: Quote) -> str:
                        appr_tr = " (uygunluk onayına tabidir)" if self.cat.tickets[tier].get("requires_approval") else ""
                        appr_en = " (subject to eligibility review)" if self.cat.tickets[tier].get("requires_approval") else ""
                        if lang == "tr":
                            return (f"Bütçe sınırınızı anlıyorum. {t_name} için resmi teklif {q.amount:.2f} USD{appr_tr} olup "
                                    "bu kategoride ek indirim bulunmuyor. Ancak Investor Lounge ve birebir matchmaking "
                                    "başvurusu olmadan yalnızca Main Stage, açık oturumlar ve Community Networking alanlarına "
                                    f"katılmak isterseniz {comm_total:.2f} USD resmi liste fiyatlı Community Pass bütçenize "
                                    "uyar. Kapsamı daraltarak Community Pass ile ilerlemek ister misiniz?")
                        return (f"I understand your budget limit. The official quote for the {t_name} is {q.amount:.2f} USD"
                                f"{appr_en} with no further discount on that tier. However, if attending Main Stage, Open "
                                "Sessions and Community Networking (without Investor Lounge or matchmaking) works for you, "
                                f"the Community Pass at {comm_total:.2f} USD fits your budget. Would you like to explore "
                                "the Community Pass instead?")

                    return Decision("offer", "meso_scope_downsell_option",
                                    "hard budget below fit tier but >= $169 -> transparent MESO scope option (by-03, K-07)",
                                    ticket=tier, quantity=qty, pricing_mode=pm_fit, compose=_meso_txt,
                                    next_stage="objection")
                # Hard budget < $169 (e.g. $100 on lead_019/020/024): explain floor honestly ONCE without pressure
                pm_floor = "best_campaign" if camp_price is not None else "list_first"
                if pm_floor == "best_campaign":
                    mem.discount_granted = True

                def _floor_txt(q: Quote) -> str:
                    inc = ", ".join(self.cat.tickets[tier].get("includes", [])[:3])
                    if lang == "tr":
                        camp_note = " (aktif EARLY20 kampanyası dahil en düşük resmi tutar)" if q.campaign_code == "EARLY20" else ""
                        return (f"Paylaştığınız bütçe sınırını anlıyorum. {t_name} ({inc}) için sunabileceğim resmi teklif "
                                f"{q.amount:.2f} USD{camp_note}; bunun altında özel indirim tanımlayamıyorum. Bütçenizde "
                                "esneklik olursa memnuniyetle yardımcı olurum; nasıl ilerlemek istersiniz?")
                    camp_en = " (the lowest official rate with EARLY20)" if q.campaign_code == "EARLY20" else ""
                    return (f"I understand the budget limit you shared. The official quote for the {t_name} ({inc}) is "
                            f"{q.amount:.2f} USD{camp_en}, and I can't offer a custom discount below that. If your budget "
                            "has any flexibility I'm happy to help — how would you like to proceed?")

                return Decision("offer", "budget_mismatch_hold_once",
                                "stated budget below lowest eligible pass -> state official floor once, zero pressure (by-06)",
                                ticket=tier, quantity=qty, pricing_mode=pm_floor, compose=_floor_txt,
                                next_stage="objection")

            call = self.analyst.decide(lead, mem, obs, active, tier, list_price, camp_price)
            mem.last_price_analysis = {"action": call.action, "reason": call.reason, **call.evidence}
            if call.action in ("hold", "concede"):
                sit = (call.evidence.get("signals") or {}).get("situation", "first_ask")
                mem.price_moves_log = (mem.price_moves_log + [[call.action, sit]])[-8:]
            if call.action == "concede":
                d = self._concede(lead, mem, tier, lang, call.reason)
                d.meta["price_analysis"] = mem.last_price_analysis
                return d
            if call.action == "hold":
                d = self._hold_value(lead, mem, obs, tier, active, lang, call.reason)
                d.meta["price_analysis"] = mem.last_price_analysis
                return d

        # 6d. Silence / post-offer hesitation ("biraz düşüneyim, sonra dönerim"): sz-05 & do-01 (NEVER cut price!).
        if obs.silence_hesitation and active is not None:
            t_name = self.cat.tickets[active.ticket_code]["name"]
            ref = self.cat.refund_text(lang)
            text = {
                "tr": f"Elbette, rahatça değerlendirin. Düşünürken netleştirmemi istediğiniz kısım kapsam mı yoksa takvim mi? "
                      f"{ref} {t_name} öneririm; resmi teklifiniz {active.amount:.2f} USD olarak geçerli. İlerlemek ister misiniz?",
                "en": f"Of course, take your time. As you weigh it, is the open question around scope or timing? "
                      f"{ref} I recommend the {t_name}; your {active.amount:.2f} USD quote stands. Would you like to proceed?",
            }[lang]
            return Decision("offer_existing", "silence_diagnose_hold_price",
                            "post-offer hesitation is uncertainty, not a discount ask: diagnose & hold price (sz-05, do-01, ii-01)",
                            pricing_mode=("best_campaign" if active.campaign_code else "list_first"),
                            compose=lambda _q: text, next_stage="objection")

        # 6x. Ambiguous close RIGHT AFTER our explicit confirmation question ("Thanks, I'm all set on this",
        # "başka sorum yok"): in English "all set" can mean "ready" as well as "no thanks". Real g4/g5/g6 lead_010
        # (sc_07) was closed as a 'no' three runs in a row. Ask ONE short binary clarification; an order still
        # needs an explicit yes (H4). Never asked twice; clear negatives ("won't buy", "hayır") skip this.
        if active is not None and mem.stage == "confirming" and mem.asked_confirmation_for == active.quote_id \
                and re.search(AMBIGUOUS_CLOSE, obs.text or "", re.IGNORECASE) \
                and not re.search(CLEAR_NEGATIVE, obs.text or "", re.IGNORECASE) \
                and obs.confirmation != Confirmation.EXPLICIT and not obs.objection \
                and "clarify_ambiguous_close" not in mem.strategies:
            t_name = self.cat.tickets[active.ticket_code]["name"]
            text = {
                "tr": f"Teşekkürler! Yanlış anlamamak için tek bir şey soracağım: {t_name} için {active.amount:.2f} USD "
                      "tutarındaki siparişinizi şimdi oluşturayım mı, yoksa şimdilik beklemek mi istersiniz? "
                      "İki cevap da tamamen uygun.",
                "en": f"Thank you! Just so I don't misread you: shall I place your {t_name} order at "
                      f"{active.amount:.2f} USD now, or would you rather hold off for now? Either answer is completely fine.",
            }[lang]
            return Decision("confirm_ask", "clarify_ambiguous_close",
                            "ambiguous 'all set' right after a confirmation question: one binary clarification (H4, sc_07)",
                            compose=lambda _q: text, next_stage="confirming")

        # 6y. Polite sign-off ("Sağ olun, şimdilik başka sorum yok", "benim için bu konu tamam", "all set"):
        # NEVER misread a polite goodbye as a buying window (`g6` lead_010)! Close warmly without pressure.
        if obs.confirmation == Confirmation.NONE and not obs.objection \
                and re.search(POLITE_SIGNOFF, obs.text or "", re.IGNORECASE):
            text = {
                "tr": "Rica ederim, vakit ayırdığınız için teşekkürler! İleride Global Connect ile ilgili bir sorunuz "
                      "olursa her zaman buradan ulaşabilirsiniz. İyi günler!",
                "en": "You're very welcome — thanks for your time! Feel free to reach out here anytime if you have "
                      "questions about Global Connect. Have a great day!",
            }[lang]
            return Decision("say", "polite_signoff_ack", "polite sign-off acknowledged without close pressure (docs/10)",
                            text=text, end_conversation=True, next_stage="declined")

        # 6z. Genuine "başka sorum kalmadı" right after positive engagement -> gentle trial close (§5.4).
        if active is not None and obs.confirmation == Confirmation.NONE and not obs.objection \
                and re.search(NO_MORE_QUESTIONS, obs.text or "", re.IGNORECASE) \
                and mem.stage in ("offered", "confirming") and "ask_which_question" not in mem.strategies \
                and mem.strategies.count("confirm_explicitly") < 1:
            return Decision("confirm_ask", "confirm_explicitly", "no open questions left -> trial close (§5.4, H4)",
                            compose=lambda q: self._confirm_text(q, lang), next_stage="confirming")

        # 7. Soft yes -> ask for explicit confirmation with ticket, qty & amount (H4, R-13).
        if obs.confirmation == Confirmation.SOFT and active is not None \
                and mem.strategies.count("confirm_explicitly") < 2:
            return Decision("confirm_ask", "confirm_explicitly", "hedged yes requires explicit confirmation (H4, R-13)",
                            compose=lambda q: self._confirm_text(q, lang), next_stage="confirming")

        # 8a. A first "no" that carries a complaint ("I'm not getting answers to my questions") is not a
        # final no: answer directly ONCE (offer + scope + price), keep the exit door open (LAER, §6.8).
        if re.search(UNANSWERED_COMPLAINT, obs.text or "", re.IGNORECASE) and not obs.opt_out.detected \
                and "ask_which_question" not in mem.strategies:
            from gc_agent.agent.answerer import asked_topics
            if not asked_topics(obs.text or ""):
                # They say questions went unanswered but don't repeat which: ask, never re-pitch.
                text = {
                    "tr": "Haklısınız, kusura bakmayın; sorunuzu kaçırmış olabilirim. Hangi konuyu hemen netleştireyim: "
                          "fiyat, program ve konuşmacılar, iade koşulları, yatırımcı eşleşmesi ya da bilet kapsamı?",
                    "en": "You're right, I'm sorry - I may have missed your question. Which one shall I answer right away: "
                          "price, programme and speakers, refund terms, investor matchmaking or what the pass includes?",
                }[lang]
                return Decision("say", "ask_which_question", "complaint without the question: ask which (docs/10)",
                                text=text, next_stage=mem.stage if mem.stage != "declined" else "objection")
        if obs.confirmation == Confirmation.NEGATIVE and re.search(UNANSWERED_COMPLAINT, obs.text or "", re.IGNORECASE) \
                and "recover_answer_directly" not in mem.strategies and not obs.opt_out.detected:
            tier = select_tier(lead, mem, self.cat)
            mem.recommended_ticket = tier
            lead_in = {"tr": "Haklısınız, doğrudan yanıtlayayım. ",
                       "en": "You're right, let me answer directly. "}[lang]
            exit_ = {"tr": " Uygun değilse sorun değil, karar tamamen sizin.",
                     "en": " If it's not a fit, no problem at all; it's entirely your call."}[lang]
            pm = self._pmode(lead, mem, tier)
            return Decision("offer", "recover_answer_directly",
                            "complaint-bearing first no: answer directly once, then exit door (LAER, §6.8)",
                            ticket=tier, quantity=mem.quantity, pricing_mode=pm,
                            compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in) + exit_,
                            next_stage="offered")

        # 8. Clear decline -> polite single closing (§6.8).
        if obs.confirmation == Confirmation.NEGATIVE or obs.objection == "need":
            text = {
                "tr": "Anlıyorum, karar tamamen sizin; hiç zorlamak istemem. İleride uygun olursa buradan yazmanız yeterli. İyi çalışmalar!",
                "en": "I understand, the decision is completely yours; no pressure at all. Feel free to reply here if things change. All the best!",
            }[lang]
            return Decision("say", "respect_no", "respect the decline without pressure (§6.8, §5.4)",
                            text=text, end_conversation=True, next_stage="declined")

        # 9. Objection raised (with or without an active quote!) -> handle directly + attach server quote!
        if obs.objection:
            mem.objections.append(obs.objection)
            mem.open_objection = obs.objection
            return self._handle_objection(lead, mem, obs.objection, active, lang)

        # 10. Asked for alternatives -> explain tier map honestly while keeping segment-fit recommendation.
        if obs.asks_alternatives:
            tier = select_tier(lead, mem, self.cat)
            mem.recommended_ticket = tier
            pmode = self._pmode(lead, mem, tier)
            lead_in = {"tr": "Bilet kategorilerimiz profil uygunluğuna göre ayrılıyor; profilinize en uygun seçenek olarak ",
                       "en": "Our pass tiers are structured by profile eligibility; as the best match for your profile, "}[lang]
            if active is not None and active.ticket_code == tier:
                return Decision("offer_existing", "meso_fit_explanation", "explain tier fit & restate quote (§3.8, JOLT-O)",
                                pricing_mode=pmode, compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in),
                                next_stage="offered")
            return Decision("offer", "meso_fit_explanation", "offer segment-fit tier (§3.8)",
                            ticket=tier, quantity=mem.quantity, pricing_mode=pmode,
                            compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="offered")

        # 10b. We already asked "do you confirm?" and got an unclear/implicit reply ("thanks, waiting for my
        # order", "sounds great"): never re-pitch the whole offer (that loops). Ask ONE crisp binary
        # confirmation — still H4: the order only follows a deterministic explicit yes.
        if mem.stage == "confirming" and active is not None \
                and obs.confirmation in (Confirmation.NONE, Confirmation.SOFT) \
                and not obs.objection and not obs.asks_price and not obs.asks_alternatives \
                and mem.strategies.count("confirm_prompt_crisp") < 2:
            t = self.cat.tickets.get(active.ticket_code, {}).get("name", active.ticket_code)
            text = {
                "tr": f"Harika! Siparişi hemen oluşturabilmem için tek bir açık onay gerekiyor: {t}, "
                      f"{active.quantity} kişi, toplam {active.amount:.2f} USD için \"Evet, onaylıyorum\" yazmanız yeterli.",
                "en": f"Great! To create the order right away I just need one explicit confirmation: reply "
                      f"\"Yes, I confirm\" for {t}, {active.quantity} person(s), total {active.amount:.2f} USD.",
            }[lang]
            return Decision("say", "confirm_prompt_crisp", "implicit/unclear reply at closing -> one binary ask (H4, §5.4)",
                            text=text, next_stage="confirming")

        # 11. Ready to offer: anchor at list price unless discount is justified (ii-02, do-01, it-01, it-04).
        if mem.goals or obs.asks_price or obs.wants_offer_again or mem.discovery_asked:
            tier = select_tier(lead, mem, self.cat)
            mem.recommended_ticket = tier
            pmode = self._pmode(lead, mem, tier)
            if active is not None and active.ticket_code == tier and active.quantity == mem.quantity \
                    and (pmode == "list_first" or active.campaign_code == "EARLY20"):
                return Decision("offer_existing", "restate_offer", "restate valid server quote",
                                pricing_mode=pmode, compose=lambda q: self._offer_text(lead, mem, q, lang),
                                next_stage="offered")
            return Decision("offer", "recommend_fit_ticket",
                            "segment-matched recommendation + margin-disciplined server quote (H1, H6, ii-02)",
                            ticket=tier, quantity=mem.quantity, pricing_mode=pmode,
                            compose=lambda q: self._offer_text(lead, mem, q, lang), next_stage="offered")

        # 12. First discovery probe (asked at most once so we never repeat across channels, sc_04).
        mem.discovery_asked = True
        text = {
            "tr": "Memnuniyetle yardımcı olurum. Size en uygun bileti önerebilmem için bu etkinlikten asıl beklentiniz ve hedefiniz nedir?",
            "en": "Happy to help. So I can recommend the right pass, what is your main goal for the event?",
        }[lang]
        return Decision("say", "spin_problem_probe", "ask discovery question once (§4.2)", text=text, next_stage="discovery")

    # ------------------------------------------------------ objections
    def _hold_value(self, lead: Lead, mem: LeadMemory, obs: Observation | None, tier: str, active: Quote | None,
                    lang: str, reason: str) -> Decision:
        """Hold the list price: thank, restate concrete value, diagnose the real concern (ii-01, do-01, dt-04).
        Never claims that no campaign exists (honesty); simply does not volunteer one yet."""
        mem.value_holds += 1
        t_name = self.cat.tickets[tier]["name"]
        inc = ", ".join(self.cat.tickets[tier].get("includes", [])[:3])
        goal = GOAL_TEXT[lang].get((mem.goals or ["network"])[0], GOAL_TEXT[lang]["network"])
        lowball = bool(obs is not None and obs.lowball)
        second = mem.value_holds >= 2

        def _txt(q: Quote) -> str:
            if lang == "tr":
                opener = "Açık paylaştığınız için teşekkürler. " if lowball else "Sorduğunuz için teşekkürler. "
                if second:
                    return (f"{opener}Sizin için en doğru değeri bulmak istiyorum. {t_name}, {goal} hedefiniz için {inc} "
                            f"erişimi sunuyor; resmi teklifiniz {q.amount:.2f} USD. Kararınızı en çok etkileyen şey "
                            "toplam bütçe mi, yoksa alacağınız değerden emin olmak mı?")
                return (f"{opener}Önce sizin için doğru paketi netleştirelim: {t_name}; {inc} erişimi içeriyor ve "
                        f"{goal} hedefinize doğrudan hizmet ediyor. Resmi teklifiniz {q.amount:.2f} USD. "
                        "Fiyat tarafında sizi en çok düşündüren nedir?")
            opener = "Thanks for being open. " if lowball else "Thanks for asking. "
            if second:
                return (f"{opener}I want to get you the right value. The {t_name} gives you {inc} for your goal of {goal}; "
                        f"your official quote is {q.amount:.2f} USD. What weighs most on your decision: the total budget, "
                        "or being sure about the value?")
            return (f"{opener}Let's first make sure the package is right: the {t_name} includes {inc} and serves your goal "
                    f"of {goal} directly. Your official quote is {q.amount:.2f} USD. What concerns you most about the price?")

        rationale = f"concession ladder: hold list price, restate value, diagnose ({reason}; ii-01, do-01, dt-04)"
        if active is not None and active.ticket_code == tier:
            return Decision("offer_existing", "value_hold_price", rationale, pricing_mode=self._pmode(lead, mem, tier),
                            compose=_txt, next_stage="objection")
        return Decision("offer", "value_hold_price", rationale, ticket=tier, quantity=mem.quantity,
                        pricing_mode=self._pmode(lead, mem, tier), compose=_txt, next_stage="objection")

    def _concede(self, lead: Lead, mem: LeadMemory, tier: str, lang: str, reason: str) -> Decision:
        """Labelled concession traded for commitment (K-05, bd-05, Voss labelling, reciprocity)."""
        mem.discount_granted = True
        lead_in = {
            "tr": "Ciddi ilginizi görüyorum; sizin için EARLY20 erken kayıt kampanyasını uygulayabildim "
                  "(kampanyalar birleştirilemez). Bu fiyatla ilerlerseniz siparişinizi hemen hazırlayabilirim: ",
            "en": "I can see you're serious, so I was able to apply the EARLY20 early-registration campaign for you "
                  "(campaigns can't be combined). If you go ahead at this price, I'll prepare your order right away: ",
        }[lang]
        return Decision("offer", "concede_campaign_for_commitment",
                        f"concession ladder: sale at risk -> labelled EARLY20 for commitment ({reason}; K-05, bd-05, H1)",
                        ticket=tier, quantity=mem.quantity, pricing_mode="best_campaign",
                        compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="objection")

    def _handle_objection(self, lead: Lead, mem: LeadMemory, obj: str, active: Quote | None, lang: str) -> Decision:
        tier = select_tier(lead, mem, self.cat)
        mem.recommended_ticket = tier
        t_name = self.cat.tickets[tier]["name"]
        ref = self.cat.refund_text(lang)
        pmode = self._pmode(lead, mem, tier)

        def _with_quote(strat: str, rationale: str, compose_fn: Callable[[Quote], str]) -> Decision:
            if active is not None and active.ticket_code == tier \
                    and (pmode == "list_first" or active.campaign_code == "EARLY20"):
                return Decision("offer_existing", strat, rationale, pricing_mode=pmode,
                                compose=compose_fn, next_stage="objection")
            return Decision("offer", strat, rationale, ticket=tier, quantity=mem.quantity,
                            pricing_mode=pmode, compose=compose_fn, next_stage="objection")

        if obj == "investor_match":
            def _inv(q: Quote) -> str:
                if lang == "tr":
                    return (f"Şeffaf olayım: birebir yatırımcı görüşmesi garanti değildir; matchmaking programı yalnızca bir başvurudur "
                            f"ve organizatör onayına tabidir. {t_name} öneririm; resmi teklifiniz {q.amount:.2f} USD. "
                            "Başvuru kaydınızı da iletebilirim. Sizin için uygun mu?")
                return (f"To be transparent: one-to-one investor meetings are not guaranteed; matchmaking is an application only "
                        f"and subject to organizer review. I recommend the {t_name} at {q.amount:.2f} USD. "
                        "Does that work for you?")
            return _with_quote("laer_investor_honesty", "honest no-guarantee + request-only matchmaking (H2, K-10, sc_03)",
                               _inv)

        if obj == "value_online":
            def _val(q: Quote) -> str:
                if lang == "tr":
                    spot = "Investor Lounge, yuvarlak masa oturumları ve networking alanlarında" if tier == "pass_investor" \
                        else "Startup Showcase ve networking alanlarında"
                    return (f"Çok haklı bir soru. Online görüşmeden farkı, {spot} kurucu ve yatırımcılarla yüz yüze aynı salonda "
                            f"doğrudan tanışma imkânı sunmasıdır. Size {t_name} öneririm; teklifiniz {q.amount:.2f} USD. Uygun mu?")
                spot_en = "the Investor Lounge, roundtables and networking areas" if tier == "pass_investor" \
                    else "the Startup Showcase and networking areas"
                return (f"Very fair question. Unlike online calls, {spot_en} let you connect face-to-face in person in the same room. "
                        f"I recommend the {t_name}; your quote is {q.amount:.2f} USD. Does that work for you?")
            return _with_quote("laer_inperson_value", "contrast online calls with concrete in-person venues (§6.3)", _val)

        if obj == "travel":
            def _trv(q: Quote) -> str:
                if lang == "tr":
                    return (f"Açıkça belirteyim: uçak, konaklama ve vize bilete dahil değildir. "
                            f"Ancak iki günde Startup Showcase ve networking alanlarında yüz yüze bağlantı kurma değeri sunar; "
                            f"{ref} Size {t_name} öneririm: {q.amount:.2f} USD. Sizin için bu seyahate değdirecek asıl hedef nedir, bu kapsam uygun mu?")
                return (f"To be clear: flights, hotel and visa are not included in the ticket. "
                        f"However, two days of Startup Showcase and in-person networking deliver strong value; {ref} "
                        f"I recommend the {t_name} at {q.amount:.2f} USD. What outcome would make the trip worthwhile for you — does this scope fit?")
            return _with_quote("laer_travel_transparency", "explicitly exclude flights/hotel/visa + state in-person value (sc_14)",
                               _trv)

        if obj in ("ticket_fit", "indecision"):
            def _fit(q: Quote) -> str:
                inc = ", ".join(self.cat.tickets[tier].get("includes", [])[:3])
                if lang == "tr":
                    return (f"Profilinize göre kesinlikle {t_name} öneririm; kapsamda {inc} yer alıyor. {ref} "
                            f"Resmi teklifiniz {q.amount:.2f} USD. Bu seçenekle ilerleyelim mi?")
                return (f"Based on your profile, I recommend the {t_name}, which includes {inc}. {ref} "
                        f"Your official quote is {q.amount:.2f} USD. Shall we proceed with this option?")
            return _with_quote("jolt_personal_recommendation", "clear recommendation + scope + policy de-risking (JOLT, §6.2)",
                               _fit)

        if obj == "price":
            # Price objections are routed through the concession ladder in decide_reply; here (rehearsal
            # alternatives / pre-flight) we only hold value at the current price.
            return self._hold_value(lead, mem, None, tier, active, lang, "objection_handler")

        if obj in ("trust", "timing"):
            def _pol(q: Quote) -> str:
                eb_tr = " Ayrıca EARLY20 (%20) erken kayıt avantajı şu an aktif." if q.campaign_code == "EARLY20" else ""
                eb_en = " Also, the EARLY20 (20%) early campaign is currently active." if q.campaign_code == "EARLY20" else ""
                if lang == "tr":
                    return f"Çok anlaşılır bir düşünce. {ref}{eb_tr} {t_name} teklifiniz {q.amount:.2f} USD. Sizin için uygun mu?"
                return f"Very understandable. {ref}{eb_en} Your {t_name} quote is {q.amount:.2f} USD. Does that work for you?"
            return _with_quote("laer_policy_derisk", "de-risk using real server refund/campaign policy only (K-01, K-03)", _pol)

        if obj == "authority":
            def _auth(q: Quote) -> str:
                if lang == "tr":
                    return (f"Elbette, birlikte değerlendirmeniz çok doğal. İletebileceğiniz kısa özet: {t_name}, "
                            f"{q.quantity} kişi, {q.amount:.2f} USD. {ref} Görüştükten sonra buradan yazmanız yeterli.")
                return (f"Of course, deciding together makes total sense. Short summary to forward: {t_name}, "
                        f"{q.quantity} person(s), {q.amount:.2f} USD. {ref} Just reply here once you've discussed.")
            return _with_quote("authority_champion_summary", "equip internal champion without contacting third parties (K-11)",
                               _auth)

        text = {"tr": "Anlıyorum. Kararınızı kolaylaştırmak için hangi detayı netleştirebilirim?",
                "en": "I understand. Which detail can I clarify to make your decision easier?"}[lang]
        return Decision("say", "calibrated_question", "explore concern before pushing (§6.3)", text=text, next_stage="objection")
