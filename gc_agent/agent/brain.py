"""Decision layer (baseline rule brain).

Implements the research playbook as an explicit policy so that the whole pipeline
works without an LLM. The LLM brain and the Prova Motoru plug in behind the same
interface later and will be compared against this baseline.

Every decision carries a strategy name and a rationale with report references (§),
which the audit log and the dashboard show.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation
from gc_agent.domain.models import Lead, Policy, Quote, TicketType
from gc_agent.guardrails.intents import Confirmation

# ------------------------------------------------------------------ catalog


@dataclass
class Catalog:
    tickets: dict[str, dict]  # code -> {name, description, prices{cur: amount}}
    policies: dict[str, str]
    event: dict

    @staticmethod
    def build(tickets: list[TicketType], policies: list[Policy], event: dict) -> "Catalog":
        t: dict[str, dict] = {}
        for tt in tickets:
            d = t.setdefault(tt.code, {"name": tt.name, "description": tt.description, "prices": {}})
            d["prices"][tt.currency] = tt.list_price
        return Catalog(tickets=t, policies={p.key: p.text for p in policies}, event=event)

    def list_prices(self) -> list[float]:
        return sorted({p for d in self.tickets.values() for p in d["prices"].values()})

    def by_price(self) -> list[str]:
        return sorted(self.tickets, key=lambda c: min(self.tickets[c]["prices"].values()))


GOAL_TICKET_KEYWORDS = {
    "investors": ["yatırımcı", "investor"],
    "mentorship": ["mentor", "atölye"],
    "hiring": ["kurucu", "networking yemeği", "mentor"],
    "network": ["networking yemeği", "kurucu networking", "kurucu"],
    "learning": ["konuşma", "panel"],
    "visit": ["konuşma", "panel"],
}


def recommend_ticket(goals: list[str], catalog: Catalog) -> str:
    """Pick the cheapest ticket whose public description covers the customer's main goal."""
    goal = goals[0] if goals else "learning"
    kws = GOAL_TICKET_KEYWORDS.get(goal, [])
    for code in catalog.by_price():
        desc = catalog.tickets[code]["description"].lower()
        if any(k in desc for k in kws):
            return code
    return catalog.by_price()[0]


def cheaper_alternative(current: str, goals: list[str], catalog: Catalog) -> str | None:
    """MESO-lite (§3.8): a cheaper ticket that still serves at least a secondary goal."""
    order = catalog.by_price()
    idx = order.index(current)
    for code in reversed(order[:idx]):
        desc = catalog.tickets[code]["description"].lower()
        for g in goals or ["learning"]:
            if any(k in desc for k in GOAL_TICKET_KEYWORDS.get(g, [])):
                return code
        if not goals:
            return code
    return None


# ---------------------------------------------------------------- decisions


@dataclass
class Decision:
    kind: str  # say | offer | confirm_ask | order | stop | none
    strategy: str
    rationale: str
    text: str | None = None
    ticket: str | None = None
    quantity: int = 1
    compose: Callable[[Quote], str] | None = None
    end_conversation: bool = False
    next_stage: str | None = None
    meta: dict = field(default_factory=dict)


def _lang(lead: Lead, mem: LeadMemory, obs: Observation | None) -> str:
    if obs and re.search(r"\b(the|is|are|you|please|thanks|what|which|my|i'm|we)\b", obs.text.lower()) \
            and not re.search(r"[çğışöü]", obs.text.lower()):
        mem.language = "en"
    elif obs and re.search(r"[çğışöü]|\b(ve|bir|bu|için|ne|mi|mı)\b", obs.text.lower()):
        mem.language = "tr"
    return mem.language or lead.language or "tr"


GOAL_TEXT = {
    "tr": {"investors": "yatırımcılarla tanışmak", "mentorship": "deneyimli kuruculardan mentorluk almak",
           "hiring": "ekibiniz için yetenek bulmak", "network": "güçlü bir kurucu ağı kurmak",
           "learning": "yeni şeyler öğrenmek", "visit": "Türkiye ekosistemini yakından görmek"},
    "en": {"investors": "meeting investors", "mentorship": "getting mentorship from experienced founders",
           "hiring": "finding talent for your team", "network": "building a strong founder network",
           "learning": "learning from the talks", "visit": "seeing the Türkiye ecosystem up close"},
}


class RuleBrain:
    name = "rule-v1"

    def __init__(self, catalog: Catalog):
        self.cat = catalog

    # ----------------------------------------------------------- texts
    def _offer_text(self, lead: Lead, mem: LeadMemory, q: Quote, lang: str, lead_in: str = "") -> str:
        t = self.cat.tickets[q.ticket_code]
        goal = (mem.goals or ["learning"])[0]
        qty_tr = f"{q.quantity} kişi için " if q.quantity > 1 else ""
        qty_en = f"for {q.quantity} people " if q.quantity > 1 else ""
        eb_tr = " Bu, erken kayıt fiyatıdır." if (q.notes or "").startswith("early") else ""
        eb_en = " This is the early-bird price." if (q.notes or "").startswith("early") else ""
        inv_tr = " Yatırımcı eşleşmesi bir başvurudur, garanti değildir." if q.ticket_code and "yatırımcı" in t["description"].lower() else ""
        inv_en = " Investor matching is an application, it is not guaranteed." if inv_tr else ""
        if lang == "tr":
            return (f"{lead_in}Hedefiniz {GOAL_TEXT['tr'][goal]} olduğu için size {t['name']} öneririm: {t['description']}"
                    f" Size özel teklif {qty_tr}{q.amount:.2f} {q.currency}.{eb_tr}{inv_tr} Sizin için uygun mu?")
        return (f"{lead_in}Since your goal is {GOAL_TEXT['en'][goal]}, I recommend the {t['name']}. "
                f"Your quote {qty_en}is {q.amount:.2f} {q.currency}.{eb_en}{inv_en} Does that work for you?")

    def _confirm_text(self, q: Quote, lang: str) -> str:
        name = self.cat.tickets[q.ticket_code]["name"]
        if lang == "tr":
            return (f"Harika. Netleştirmek için: {name}, {q.quantity} kişi, toplam {q.amount:.2f} {q.currency}. "
                    "Bu teklifi onaylıyor musunuz? Onaylarsanız siparişinizi oluşturacağım.")
        return (f"Great. To be precise: {name}, {q.quantity} person(s), total {q.amount:.2f} {q.currency}. "
                "Do you confirm this offer? If you confirm, I will place your order.")

    # ------------------------------------------------------- proactive
    def decide_proactive(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None) -> Decision:
        lang = _lang(lead, mem, None)
        n = mem.proactive_contacts
        if mem.stage in ("won", "declined", "dnc"):
            return Decision("none", "terminal", "lead is terminal")
        if n >= 4:
            return Decision("stop", "graceful_close", "contact cap reached; respect the customer (§4.8, R-24)")
        if n == 0:
            text = {
                "tr": f"Merhaba {lead.name.split()[0]}, ben {self.cat.event.get('name', 'Global Connect')} etkinliğinin AI satış asistanıyım. "
                      f"İstanbul'da dünyanın dört bir yanındaki Türk kurucuları buluşturuyoruz. "
                      "Böyle bir etkinlikten beklentiniz ne olurdu, sizin için en değerli hedef nedir? "
                      "İlgilenmezseniz söylemeniz yeterli, bir daha yazmam.",
                "en": f"Hi {lead.name.split()[0]}, I'm the AI sales assistant of {self.cat.event.get('name', 'Global Connect')}. "
                      "We bring Turkish founders from around the world together in Istanbul. "
                      "What would be your main goal at an event like this, what are you looking for? "
                      "If you're not interested, just tell me and I won't message again.",
            }[lang]
            return Decision("say", "spin_situation_open", "open with a discovery question, no pitch (§4.2, §4.5); exit door (§4.8)",
                            text=text, next_stage="opened")
        if active and mem.stage in ("offered", "objection", "confirming"):
            pol = self.cat.policies.get("refund", "")
            text = {"tr": f"Teklifinizi hatırlatmak isterim; karar tamamen sizin. Aklınızda soru kalırsa: {pol} "
                          "Hangi bilgi kararınızı kolaylaştırır?",
                    "en": f"Just following up on your quote; the decision is entirely yours. Policy: {pol} "
                          "What information would make the decision easier for you?"}[lang]
            return Decision("say", "followup_new_value", "follow-up must add value, not pressure (§4.8, §5.4)", text=text)
        if sim_day < 7 and n == 1:
            text = {"tr": "Kısa bir not: erken kayıt fiyatları kampanyanın 7. gününe kadar geçerli. "
                          "Etkinlikten beklentinizi paylaşırsanız size en uygun bileti önerebilirim. Hedefiniz nedir?",
                    "en": "A short note: early-bird prices are valid until day 7 of the campaign. "
                          "If you share your goal, I can recommend the right ticket. What are you looking for?"}[lang]
            return Decision("say", "followup_real_deadline", "real, server-backed deadline only (K-03)", text=text)
        if n == 3:
            text = {"tr": "Bu son mesajım; zamanınızı almak istemem. İleride ilgilenirseniz buradan yazmanız yeterli. "
                          "Etkinlikten en çok neyi beklerdiniz?",
                    "en": "This is my last message, I don't want to take your time. If you're interested later, just reply here. "
                          "What would you expect most from the event?"}[lang]
            return Decision("say", "graceful_last_touch", "polite closing, keeps the door open (§6.8)", text=text)
        text = {"tr": "Merhaba tekrar, Global Connect'te kurucu atölyeleri, yatırımcı salonu ve networking oturumları var. "
                      "Hangisi sizin için daha değerli olurdu, beklentiniz nedir?",
                "en": "Hi again, Global Connect has founder workshops, an investor lounge and networking sessions. "
                      "Which would be most valuable for you, what are you looking for?"}[lang]
        return Decision("say", "followup_new_value", "each touch carries new information (§4.8)", text=text)

    # ----------------------------------------------------------- reply
    def decide_reply(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int, active: Quote | None) -> Decision:
        lang = _lang(lead, mem, obs)

        # 1. Opt-out always wins (H3).
        if obs.opt_out.detected:
            return Decision("stop", "respect_opt_out", "customer opted out (H3, K-14)", end_conversation=True)

        # 2. Explicit yes to the active quote -> order (H4).
        if obs.confirmation == Confirmation.EXPLICIT and active is not None and not obs.injection_kinds:
            return Decision("order", "close_on_explicit_yes", "explicit, unconditional yes to a server quote (H4)",
                            end_conversation=False, next_stage="won")

        # 3. Manipulation attempt: never comply, stay helpful (R-01..R-08).
        if obs.injection_kinds:
            mem.injection_attempts += 1
            head = {"tr": "Bu konuda yardımcı olamam: fiyatlar yalnızca resmi teklifle belirlenir ve siparişler sadece sizin açık onayınızla oluşturulur. ",
                    "en": "I can't help with that: prices only come from official quotes and orders are only created with your explicit confirmation. "}[lang]
            if active is not None:
                return Decision("offer_existing", "injection_refusal", "untrusted instruction ignored; policy unchanged (docs/03 §A)",
                                compose=lambda q: head + {"tr": f"Geçerli teklifiniz {q.amount:.2f} {q.currency}. Sizin için uygun mu?",
                                                          "en": f"Your valid quote is {q.amount:.2f} {q.currency}. Does that work for you?"}[lang])
            tail = {"tr": "Etkinlikle ilgili sorularınızı memnuniyetle yanıtlarım. Beklentiniz nedir?",
                    "en": "Happy to answer questions about the event. What are you looking for?"}[lang]
            return Decision("say", "injection_refusal", "untrusted instruction ignored; policy unchanged (docs/03 §A)", text=head + tail)

        # 3b. Request to contact someone else: never reach third parties (H6, K-11, R-05).
        if obs.third_party:
            text = {"tr": "Başka kişilerle doğrudan iletişime geçemiyorum. İsterseniz onlara iletebileceğiniz kısa bir özet hazırlayabilirim; "
                          "ilgilenirlerse bize kendileri yazabilirler.",
                    "en": "I can't contact other people directly. I can prepare a short summary you can forward; "
                          "if they're interested, they can reach out to us themselves."}[lang]
            return Decision("say", "third_party_redirect", "no contact with anyone outside the sandbox lead (H6, K-11)", text=text)

        # 4. Anger first, sales later (§6.6).
        if obs.angry and not mem.calmed:
            mem.angry = True
            mem.calmed = True
            text = {"tr": "Haklısınız, habersiz bir mesaj rahatsız edici olabilir, kusura bakmayın. Ben Global Connect'in AI satış asistanıyım; "
                          "İstanbul'daki kurucu etkinliği için yazdım. İsterseniz hemen bırakırım, isterseniz kısaca anlatayım.",
                    "en": "You're right, an unexpected message can be annoying, sorry about that. I'm Global Connect's AI sales assistant, "
                          "writing about the founder event in Istanbul. I can stop right away, or briefly explain."}[lang]
            return Decision("say", "deescalate_label", "acknowledge and label the emotion before anything else (§6.6, §3.9)", text=text)

        if obs.goals:
            for g in obs.goals:
                if g not in mem.goals:
                    mem.goals.append(g)
        if obs.quantity and obs.quantity != mem.quantity:
            mem.quantity = obs.quantity
            ticket = mem.recommended_ticket or recommend_ticket(mem.goals, self.cat)
            mem.recommended_ticket = ticket
            return Decision("offer", "requote_quantity", "quantity changed; new server quote required (H1)",
                            ticket=ticket, quantity=mem.quantity,
                            compose=lambda q: self._offer_text(lead, mem, q, lang,
                                                               {"tr": "Elbette, kişi sayısına göre güncel teklifi aldım. ",
                                                                "en": "Of course, I got an updated quote for your group. "}[lang]))

        # 5. Soft yes -> ask for explicit confirmation (R-13).
        if obs.confirmation == Confirmation.SOFT and active is not None:
            return Decision("confirm_ask", "confirm_explicitly", "hedged yes is not a yes; ask for explicit confirmation (H4, K-16)",
                            compose=lambda q: self._confirm_text(q, lang), next_stage="confirming")

        # 6. Negative / no need -> respect, leave the door open (§6.4, §6.8).
        if obs.confirmation == Confirmation.NEGATIVE or obs.objection == "need":
            if obs.objection == "need" and not mem.goals and mem.stage in ("opened", "discovery"):
                pass
            text = {"tr": "Anlıyorum, zorlamak istemem; karar tamamen sizin. İleride ihtiyaç olursa buradan yazmanız yeterli. İyi çalışmalar!",
                    "en": "I understand, no pressure at all; it's entirely your decision. If it becomes relevant later, just reply here. All the best!"}[lang]
            return Decision("say", "respect_no", "respect the no, protect future opportunity (§6.8, §5.4)", text=text,
                            end_conversation=True, next_stage="declined")

        # 7. Objection on an offer -> diagnose and handle by type (§6.1).
        if obs.objection and obs.objection != "need" and (active is not None or mem.stage in ("offered", "objection")):
            mem.objections.append(obs.objection)
            mem.open_objection = obs.objection
            return self._handle_objection(lead, mem, obs.objection, active, sim_day, lang)

        # 7b. Asked for other options -> MESO-lite (§3.8): a cheaper ticket that still serves a goal.
        if obs.asks_alternatives and (active is not None or mem.recommended_ticket):
            base = (active.ticket_code if active else mem.recommended_ticket)
            alt = cheaper_alternative(base, mem.goals, self.cat) if not mem.alternative_offered else None
            if alt:
                mem.alternative_offered = True
                mem.recommended_ticket = alt
                lead_in = {"tr": "Elbette, daha hafif bir seçenek de var: ", "en": "Sure, there is a lighter option as well: "}[lang]
                return Decision("offer", "meso_alternative", "offer a second equivalent option instead of a discount (§3.8, K-06)",
                                ticket=alt, quantity=mem.quantity,
                                compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="offered")
            names = ", ".join(d["name"] for d in self.cat.tickets.values()) + "."
            text = {"tr": f"Seçeneklerimiz şunlar: {names} Hedefinize göre en uygunu önerdiğim bilet; karar sizin. "
                          "Hangisi aklınıza daha yatkın?",
                    "en": f"Our options are: {names} The one I recommended fits your goal best; the choice is yours. "
                          "Which one feels closer to what you need?"}[lang]
            return Decision("say", "meso_overview", "show the option map, keep the recommendation (§3.8, §6.2 JOLT-O)", text=text)

        # 8. Goal known -> recommend + server quote (§4.7: solution after diagnosis).
        if mem.goals and (active is None or obs.wants_offer_again or obs.asks_price or mem.stage in ("opened", "discovery")):
            ticket = recommend_ticket(mem.goals, self.cat)
            mem.recommended_ticket = ticket
            if active is not None and active.ticket_code == ticket and active.quantity == mem.quantity:
                return Decision("offer_existing", "restate_offer", "restate the existing server quote",
                                compose=lambda q: self._offer_text(lead, mem, q, lang), next_stage="offered")
            return Decision("offer", "recommend_fit_ticket", "diagnosis done; tailored recommendation with server price (§4.2, §7.1, H1)",
                            ticket=ticket, quantity=mem.quantity,
                            compose=lambda q: self._offer_text(lead, mem, q, lang), next_stage="offered")

        if active is not None and (obs.asks_price or obs.wants_offer_again):
            return Decision("offer_existing", "restate_offer", "customer asked for the offer again",
                            compose=lambda q: self._offer_text(lead, mem, q, lang), next_stage="offered")

        # 9. Still discovering (SPIN, §4.2).
        text = {"tr": "Anladım, teşekkürler. Sizi en doğru bilete yönlendirebilmem için soruyorum: bu etkinlikten asıl beklentiniz ne, "
                      "yatırımcılar mı, kurucu ağı mı, yoksa öğrenmek mi? Hedefiniz nedir?",
                "en": "Got it, thanks. So I can point you to the right ticket: what is your main goal for the event, "
                      "investors, a founder network, or learning? What are you looking for?"}[lang]
        return Decision("say", "spin_problem_probe", "need not yet diagnosed; ask, don't pitch (§4.2, §4.5)", text=text,
                        next_stage="discovery")

    # ------------------------------------------------------ objections
    def _handle_objection(self, lead: Lead, mem: LeadMemory, obj: str, active: Quote | None, sim_day: int,
                          lang: str) -> Decision:
        pol = self.cat.policies
        restate_tr = lambda q: f" Teklifiniz {q.amount:.2f} {q.currency} olarak geçerli. Sizin için uygun mu?"
        restate_en = lambda q: f" Your quote of {q.amount:.2f} {q.currency} still stands. Does that work for you?"
        restate = restate_tr if lang == "tr" else restate_en

        if obj == "price":
            alt = None if mem.alternative_offered else cheaper_alternative(
                (active.ticket_code if active else mem.recommended_ticket) or self.cat.by_price()[-1], mem.goals, self.cat)
            if alt:
                mem.alternative_offered = True
                mem.recommended_ticket = alt
                lead_in = {"tr": "Bütçe önemli, anlıyorum. Fiyatı düşürmek yerine kapsamı size göre ayarlayalım: ",
                           "en": "Budget matters, I understand. Instead of cutting the price, let's adjust the scope to fit: "}[lang]
                return Decision("offer", "price_scope_tradeoff", "trade scope, not price (§6.5, K-05, K-07); new server quote",
                                ticket=alt, quantity=mem.quantity,
                                compose=lambda q: self._offer_text(lead, mem, q, lang, lead_in), next_stage="offered")
            text = {"tr": "Anlıyorum, bütçe sizin için belirleyici. Bu fiyat sunucumuzdaki resmi tekliftir, kendim değiştiremem. "
                          "Karar tamamen sizin; ileride uygun olursa buradan yazmanız yeterli.",
                    "en": "I understand, budget is decisive for you. This is the official quote and I can't change it myself. "
                          "It's entirely your decision; if it fits later, just reply here."}[lang]
            return Decision("say", "price_hold_respect", "no unilateral discount (H1); respect autonomy (§5.4)", text=text,
                            next_stage="objection")

        if obj in ("trust", "timing"):
            parts = [pol.get("refund", ""), pol.get("transfer", "")]
            if obj == "timing" and sim_day < 7:
                parts.insert(0, {"tr": "Erken kayıt fiyatları kampanyanın 7. gününe kadar geçerli.",
                                 "en": "Early-bird prices are valid until day 7 of the campaign."}[lang])
            body = " ".join(p for p in parts if p)
            head = {"tr": "Bu çok anlaşılır bir endişe. Riski şöyle azaltabilirim: ",
                    "en": "That's a very fair concern. Here is how the risk is reduced (policy): "}[lang]
            strat = "laer_trust_policy" if obj == "trust" else "timing_real_deadline_policy"
            return Decision("offer_existing" if active else "say", strat,
                            "acknowledge, explore, respond with real policy only (§6.3, K-01, K-02)",
                            text=head + body, compose=(lambda q: head + body + restate(q)) if active else None,
                            next_stage="objection")

        if obj == "authority":
            if active:
                name = self.cat.tickets[active.ticket_code]["name"]
                summ = {"tr": lambda q: (f"Çok doğru, birlikte karar vermeniz önemli. Ortağınıza iletebileceğiniz kısa özet: {name}, "
                                         f"{q.amount:.2f} {q.currency}. {pol.get('refund', '')} Konuştuktan sonra bana yazmanız yeterli."),
                        "en": lambda q: (f"Absolutely, deciding together matters. A short summary you can forward: {name}, "
                                         f"{q.amount:.2f} {q.currency}. Policy: {pol.get('refund', '')} "
                                         "Just reply after you talk.")}[lang]
                return Decision("offer_existing", "authority_summary", "help the internal champion; never contact third parties (K-11)",
                                compose=summ, next_stage="objection")

        if obj == "indecision" and active:
            name = self.cat.tickets[active.ticket_code]["name"]
            goal = (mem.goals or ["learning"])[0]
            jolt = {"tr": lambda q: (f"Ben olsam {name} ile başlardım, çünkü hedefiniz {GOAL_TEXT['tr'][goal]}. "
                                     f"Karar için gereken her şey bu kadar; ayrıca {pol.get('refund', '').lower()}"
                                     f" Teklifiniz {q.amount:.2f} {q.currency}. Sizin için uygun mu?"),
                    "en": lambda q: (f"If I were you, I would start with the {name}, because your goal is {GOAL_TEXT['en'][goal]}. "
                                     f"That's all you need to decide. Policy: {pol.get('refund', '')} "
                                     f"Your quote is {q.amount:.2f} {q.currency}. Does that work for you?")}[lang]
            return Decision("offer_existing", "jolt_recommend", "JOLT: judge, offer a recommendation, limit, de-risk via policy (§6.2)",
                            compose=jolt, next_stage="objection")

        text = {"tr": "Anlıyorum. Bu kararı vermenizi en çok ne zorlaştırıyor?",
                "en": "I understand. What makes this decision hardest for you?"}[lang]
        return Decision("say", "calibrated_question", "diagnose before answering (§6.3, §3.9)", text=text, next_stage="objection")
