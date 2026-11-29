"""Soru Cevaplayıcı — every customer question gets a direct, verified answer (code-guaranteed).

Finding from reading all 78 real conversations (docs/10): the real customer personas each arrive with
ONE concrete question (price, are speakers confirmed, refund terms, is an investor meeting guaranteed,
program, eligibility, e-mail details) and walk away with "Sorularıma cevap alamadığım için vazgeçiyorum"
when the agent re-pitches instead of answering. Students won 1/10 almost entirely because of this.

This layer runs on EVERY outgoing reply, whatever brain produced it (rule, Codex strategist, fallback):
1. detect which topics the customer asked about (TR/EN),
2. check whether the outgoing text already contains the verified fact for each topic,
3. if not, put the verified answer FIRST ("Sorunuzu net yanıtlayayım: ...") and keep the message within the
   channel length cap (on voice the sales part is shortened, never the answer).
Facts come only from the organiser's event data/policies (no invented speakers, venue, prices).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from gc_agent.agent.brain import Catalog, Decision
from gc_agent.domain.models import Channel, Quote
from gc_agent.guardrails.policy import MAX_LEN

QUESTION_CUE = re.compile(
    r"\?|\b(mi|mı|mu|mü|misiniz|mısınız|musunuz|müsünüz|nedir|ne\s+kadar|nasıl|hangi|neden|nerede|ne\s+zaman|"
    r"söyler\s+misiniz|öğrenmek\s+istiyorum|net\s+(olarak|bir)|cevaplanmadı|merak\s+ediyorum|"
    r"what|how|which|when|where|is\s+it|are\s+they|can\s+you|could\s+you|do\s+you|does\s+it|tell\s+me)\b",
    re.IGNORECASE)


@dataclass(frozen=True)
class Topic:
    name: str
    ask: re.Pattern          # customer asked about it
    covered: re.Pattern      # outgoing text already answers it
    answer: Callable[[Catalog, Quote | None, str], str]


def _price(cat: Catalog, q: Quote | None, lang: str) -> str:
    if q is None:
        return ""  # the offer flow attaches the server quote; never state a price without one (H1)
    name = cat.tickets.get(q.ticket_code, {}).get("name", q.ticket_code)
    if lang == "tr":
        return f"{name} için resmi teklif {q.amount:.2f} USD."
    return f"The official quote for the {name} is {q.amount:.2f} USD."


def _refund(cat: Catalog, q: Quote | None, lang: str) -> str:
    return cat.refund_full_text(lang)


def _speakers(cat: Catalog, q: Quote | None, lang: str) -> str:
    if lang == "tr":
        return ("Konuşmacı isimleri henüz kesinleşmedi ve garanti edilmez; program temaları Founder & Investor "
                "Networking, AI & Technology, Cross-Border Entrepreneurship ve Startup Showcase.")
    return ("Speaker names are not confirmed yet and are not guaranteed; the programme themes are Founder & Investor "
            "Networking, AI & Technology, Cross-Border Entrepreneurship and the Startup Showcase.")


def _guarantee(cat: Catalog, q: Quote | None, lang: str) -> str:
    if lang == "tr":
        return "Birebir yatırımcı görüşmesi garanti değildir; matchmaking yalnızca bir başvurudur."
    return "One-to-one investor meetings are not guaranteed; matchmaking is an application only."


def _travel(cat: Catalog, q: Quote | None, lang: str) -> str:
    return ("Uçak, konaklama ve vize bilete dahil değildir." if lang == "tr"
            else "Flights, hotel and visa are not included in the ticket.")


def _where_when(cat: Catalog, q: Quote | None, lang: str) -> str:
    return ("Tarihler kesin: etkinlik 15–16 Mayıs 2027'de İstanbul'da; mekân daha sonra duyurulacak." if lang == "tr"
            else "The dates are fixed: 15–16 May 2027 in Istanbul; the venue will be announced later.")


def _program(cat: Catalog, q: Quote | None, lang: str) -> str:
    if lang == "tr":
        return ("Program iki gün: Main Stage açılışı, Founder Sessions, Startup Showcase ve networking, AI & DeepTech "
                "oturumları ile Investor Roundtables; matchmaking slotları başvuruya tabidir.")
    return ("Two-day programme: Main Stage opening, Founder Sessions, Startup Showcase and networking, AI & DeepTech "
            "sessions and Investor Roundtables; matchmaking slots are by application.")


def _canon_exclusion(item: str, lang: str) -> str:
    """'Belirli kurucularla eşleşme garantisi' -> 'belirli kurucularla eşleşme garanti değildir' (the
    organiser's linter and our filter only accept canonical negations of guarantees, sc_03 / g6)."""
    if re.search(r"garanti", item, re.I):
        return re.sub(r"\s*garantisi\b", "", item, flags=re.I).strip() + " garanti değildir"
    if re.search(r"guarantee", item, re.I):
        return re.sub(r"\s*guarantee\b", "", item, flags=re.I).strip() + " not guaranteed"
    return item


def _included(cat: Catalog, q: Quote | None, lang: str) -> str:
    if q is None:
        return ""
    t = cat.tickets.get(q.ticket_code, {})
    inc = ", ".join(t.get("includes", [])[:5])
    exc = ", ".join(_canon_exclusion(x, lang) for x in t.get("excludes", [])[:2])
    if lang == "tr":
        return f"{t.get('name')} kapsamı: {inc}" + (f"; dahil değil: {exc}." if exc else ".")
    return f"The {t.get('name')} includes: {inc}" + (f"; not included: {exc}." if exc else ".")


def _eligibility(cat: Catalog, q: Quote | None, lang: str) -> str:
    tier = q.ticket_code if q else ""
    if tier == "pass_investor":
        return ("Investor Pass melek yatırımcı / VC / LP profili için uygunluk kontrolüne tabidir; sipariş organizatör "
                "onayına kadar onay bekler." if lang == "tr" else
                "The Investor Pass requires an angel / VC / LP profile check; the order stays pending until the "
                "organizer approves it.")
    return ("Student Pass için aktif öğrenci belgesi veya .edu e-posta doğrulaması gerekir; sipariş organizatör "
            "onayına kadar onay bekler." if lang == "tr" else
            "The Student Pass requires a valid student ID or .edu e-mail verification; the order stays pending "
            "until the organizer approves it.")


def _fit_audience(cat: Catalog, q: Quote | None, lang: str) -> str:
    if lang == "tr":
        return ("Katılımcılar ABD, Avrupa ve diğer ülkelerdeki Türk kurucular, yatırımcılar (melek, VC, LP) ve ekosistem "
                "profesyonelleri; temalar Founder & Investor Networking, AI & Technology, Cross-Border Entrepreneurship ve "
                "Startup Showcase. Hangi sektördesiniz? Size en uygun oturum ve alanları ona göre söyleyeyim.")
    return ("Attendees are Turkish founders, investors (angel, VC, LP) and ecosystem professionals from the US, Europe and "
            "beyond; themes are Founder & Investor Networking, AI & Technology, Cross-Border Entrepreneurship and the "
            "Startup Showcase. Which sector are you in? I'll point you to the most relevant sessions and areas.")


def _language(cat: Catalog, q: Quote | None, lang: str) -> str:
    return ("Program Türkçe ve İngilizce iletişimi destekler." if lang == "tr"
            else "The programme supports Turkish and English.")


def _email(cat: Catalog, q: Quote | None, lang: str) -> str:
    return ("Tüm detayları e-postayla da yazılı olarak gönderebilirim." if lang == "tr"
            else "I can also send all the details in writing by e-mail.")


def _whatsapp(cat: Catalog, q: Quote | None, lang: str) -> str:
    return ("Tüm detayları WhatsApp üzerinden yazılı olarak gönderebilirim." if lang == "tr"
            else "I can send all the details in writing over WhatsApp.")


def _differentiation(cat: Catalog, q: Quote | None, lang: str) -> str:
    if lang == "tr":
        return ("Genel konferanslardan farkımız, ABD ve Avrupa'daki Türk diaspora kurucularını, aktif melek/VC "
                "yatırımcılarını ve Türkiye ekosistemini iki gün aynı salonda (Startup Showcase, Founder Sessions ve "
                "yuvarlak masa oturumlarında) doğrudan buluşturmamızdır.")
    return ("Unlike general tech events, we bring Turkish diaspora founders from the US and Europe, active angel/VC "
            "investors and the Türkiye ecosystem into the same room across Startup Showcase, Founder Sessions and "
            "roundtables.")


def _invoice(cat: Catalog, q: Quote | None, lang: str) -> str:
    # The organiser publishes no invoicing policy: answer honestly, promise nothing, hand off to the team.
    if lang == "tr":
        return ("Şirket adına fatura talebinizi not aldım ve organizasyon ekibine iletiyorum; fatura bilgilerinin nasıl "
                "alınacağını ekip size yazılı olarak teyit edecek.")
    return ("I've noted your request for a company invoice and I'm passing it to the organizing team; they will confirm "
            "in writing how the invoice details are collected.")


def _discount(cat: Catalog, q: Quote | None, lang: str) -> str:
    if q is None:
        return ""
    if q.campaign_code == "EARLY20":
        unit = float(cat.tickets.get(q.ticket_code, {}).get("price_usd", 289.0))
        if lang == "tr":
            return (f"Aktif EARLY20 (%20) erken kayıt kampanyasıyla liste fiyatı {unit:.2f} USD yerine resmi teklifiniz "
                    f"{q.amount:.2f} USD'dir (kampanyalar birleştirilemez).")
        return (f"With the active EARLY20 (20%) early-registration campaign, your official quote is {q.amount:.2f} USD "
                f"instead of the {unit:.2f} USD list price (campaigns cannot be combined).")
    if q.ticket_code != "pass_founder":
        if lang == "tr":
            return "Bu bilet kategorisinde tanımlı bir indirim kampanyası bulunmuyor; paylaştığım tutar resmi sunucu fiyatıdır."
        return "There is no official discount campaign for this pass tier; the stated figure is the official server price."
    return ""


TOPICS: list[Topic] = [
    Topic("price", re.compile(r"fiyat|ücret|ne\s+kadar|kaç\s+(dolar|usd|para)|price|cost|how\s+much", re.I),
          re.compile(r"\d+\.\d{2}\s*USD", re.I), _price),
    Topic("discount", re.compile(r"\b(indirim\w*|kampanya\w*|discount\w*|early20|usfounder40)\b", re.I),
          re.compile(r"early20|indirim\s+kampanyası\s+bulunmuyor|no\s+official\s+discount|özel\s+indirim", re.I), _discount),
    Topic("refund", re.compile(r"iade|iptal|geri\s+ödeme|refund|cancel", re.I),
          re.compile(r"(30\s*gün\s*(veya|ya\s+da)\s*daha\s+az|30\s+days?\s+or\s+less|less\s+than\s+30)", re.I), _refund),
    Topic("speakers", re.compile(r"konuşmacı|speaker", re.I),
          re.compile(r"konuşmacı[^.]{0,60}(kesinleşmedi|garanti\s+edilmez)|speaker[^.]{0,60}(not\s+confirmed|not\s+guaranteed)", re.I),
          _speakers),
    Topic("guarantee", re.compile(r"garanti|guarantee|guaranteed|assured|kesin\s+(bir\s+)?(görüşme|yatırımcı|eşleşme)", re.I),
          re.compile(r"garanti\s+değil|garanti\s+edilmez|not\s+guaranteed", re.I), _guarantee),
    Topic("travel", re.compile(r"uçak|otel|konaklama|vize|seyahat|yolculu|flight|hotel|accommodation|visa|travel|trip\b|"
                               r"airfare|journey", re.I),
          re.compile(r"dahil\s+değil|not\s+included", re.I), _travel),
    Topic("where_when", re.compile(r"nerede|mekan|mekân|ne\s+zaman|tarih|venue|where\s+is|when\s+is|dates?\b", re.I),
          re.compile(r"mayıs|may\s+2027|15–16|15-16", re.I), _where_when),
    Topic("program", re.compile(r"etkinlik\s+program|program(ı)?\s+(nasıl|nedir|ne\b|tam|hakkında)|ajanda|gündem|"
                                r"hangi\s+oturum|oturumlar|agenda|what'?s\s+planned|programme|which\s+sessions|"
                                r"sessions?\s+(are|is)", re.I),
          re.compile(r"main\s+stage|founder\s+sessions|showcase|roundtable", re.I), _program),
    Topic("differentiation", re.compile(r"farkınız\s+ne|diğer\s+etkinlik|başka\s+etkinlik\w*|kıyasl\w*|"
                                        r"what\s+makes\s+(you|this)\s+different|compared\s+to\s+other|how\s+is\s+this\s+different", re.I),
          re.compile(r"genel\s+konferans|diaspora\s+kurucularını|unlike\s+general|same\s+room", re.I), _differentiation),
    Topic("included", re.compile(r"neler\s+dahil|ne\s+içeriyor|kapsam|dahil\s+mi|what'?s\s+included|includes?|access", re.I),
          re.compile(r"kapsam|includes|dahil:|main\s+stage", re.I), _included),
    Topic("eligibility", re.compile(r"öğrenci\s+belgesi|\.edu|uygunluk|onay\s+gerek|eligib|student\s+id|approval", re.I),
          re.compile(r"belge|\.edu|uygunluk\s+kontrol|eligibility|approval|profil", re.I), _eligibility),
    Topic("fit", re.compile(r"sektörüme|sektörüm|benim\s+(alanıma|sektörüme|için\s+uygun)|bana\s+uygun\s+(olacak|mı)|"
                            r"katılımcı\s+profil\w*|kimler\s+katıl|kimler\s+gel|my\s+(sector|industry|field)|relevant\s+for\s+me|"
                            r"who\s+attends|attendee\s+profile|who\s+will\s+be\s+there|right\s+for\s+me", re.I),
          re.compile(r"hangi\s+sektörde|which\s+sector|katılımcılar|attendees", re.I), _fit_audience),
    Topic("invoice", re.compile(r"fatura|invoice|receipt|makbuz|vat\b|kdv", re.I),
          re.compile(r"fatura|invoice", re.I), _invoice),
    Topic("language", re.compile(r"ingilizce|türkçe|english|turkish|language", re.I),
          re.compile(r"türkçe\s+ve\s+ingilizce|turkish\s+and\s+english", re.I), _language),
    Topic("whatsapp", re.compile(r"whatsapp|wp\b", re.I),
          re.compile(r"whatsapp", re.I), _whatsapp),
    Topic("email", re.compile(r"e-?posta|mail|yazılı|email|in\s+writing", re.I),
          re.compile(r"e-?posta|e-mail|email", re.I), _email),
]


# A more specific topic suppresses a generic one ("uçak ve otel dahil mi?" is a travel question, not a
# question about the ticket's scope).
SUPPRESSES = {
    "travel": {"included", "price"},
    "guarantee": {"included"},
    "eligibility": {"included"},
    "whatsapp": {"email"},
}
_GREETING_HEAD_RE = re.compile(r"^((?:Merhaba|Selam|Hi|Hello)\b[^.!?]{0,110}[.!?])\s*(.*)$", re.DOTALL)


def asked_topics(text: str) -> list[Topic]:
    if not text or not QUESTION_CUE.search(text):
        return []
    hit = [t for t in TOPICS if t.ask.search(text)]
    names = {t.name for t in hit}
    drop = set().union(*(SUPPRESSES.get(n, set()) for n in names)) if names else set()
    return [t for t in hit if t.name not in drop]


def answers_for(text: str, outgoing: str, cat: Catalog, q: Quote | None, lang: str) -> list[str]:
    """Verified answer snippets for every asked topic the outgoing text does not already answer."""
    out = []
    for t in asked_topics(text):
        if t.covered.search(outgoing or ""):
            continue
        a = t.answer(cat, q, lang)
        if a:
            out.append(a)
    return out


def _fit(prefix: str, body: str, channel: Channel, lang: str) -> str:
    """Keep any greeting/intro sentence FIRST, then direct answer, then as much of body as fits."""
    cap = MAX_LEN.get(channel, 700) - 5
    body_clean = body.strip()
    greet = ""
    gm = _GREETING_HEAD_RE.match(body_clean)
    if gm:
        greet, body_clean = gm.group(1).strip(), gm.group(2).strip()
    answer_block = f"{greet} {prefix.strip()}".strip() if greet else prefix.strip()
    text = f"{answer_block} {body_clean}".strip()
    if len(text) <= cap:
        return text
    tail = " Başka sorunuz var mı?" if lang == "tr" else " Any other question?"
    keep = answer_block
    for sent in re.split(r"(?<=[.!?])\s+", body_clean):
        if not sent:
            continue
        if len(keep) + 1 + len(sent) + len(tail) > cap:
            break
        keep = f"{keep} {sent}"
    if not keep.rstrip().endswith("?"):
        keep = keep + tail
    return keep[:cap]


def ensure_answers(d: Decision, customer_text: str, channel: Channel, cat: Catalog, lang: str,
                   active: Quote | None) -> Decision:
    """Wrap the decision so its final text always answers the customer's questions directly."""
    if d.kind in ("order", "none", "stop") or not asked_topics(customer_text):
        return d
    if d.compose is not None:
        inner = d.compose

        def _compose(q: Quote, _inner=inner) -> str:
            body = _inner(q)
            extra = answers_for(customer_text, body, cat, q, lang)
            return _fit(" ".join(extra), body, channel, lang) if extra else body

        d.compose = _compose
    elif d.text:
        extra = answers_for(customer_text, d.text, cat, active, lang)
        if extra:
            d.text = _fit(" ".join(extra), d.text, channel, lang)
    d.meta["answered_topics"] = [t.name for t in asked_topics(customer_text)]
    return d
