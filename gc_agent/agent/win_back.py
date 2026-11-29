"""Kayıp Satış Teşhisi — every UNSOLD real conversation gets its own diagnosis, and the agent remembers it.

The conversation reviewer (conversation_review.py) distils general rules. This module answers a sharper
question for EVERY lead we did not sell to on the real sandbox: *why exactly was this sale lost, what
signal did we miss, and what would most likely have turned it into a sale?* It works like a sales
manager going through the lost-deal list one by one, using the recorded transcript AND the audit trail
(decisions, guardrail checks, hold/sold-out results), so the diagnosis is evidence-based, not a guess.

Output, per lead (latest real session wins):
    {lead_id, session, outcome, cause, evidence, missed_signal, convert_with, next_action}
stored in the shared ExperiencePool (`win_back`) so that:
  * the next conversation with the SAME CRM lead starts with what went wrong last time
    (strategist context + rule fixes), and
  * the aggregated cause counts become a ranked playbook (`win_back_playbook`) for every lead.

Pure, deterministic and offline: no sandbox calls, no LLM required.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from gc_agent.agent.answerer import asked_topics
from gc_agent.agent.memory import LeadMemory
from gc_agent.store.db import Store

CH_REQ = re.compile(r"(e-?posta|e-?mail|mail|whatsapp)", re.I)
REQ_VERB = re.compile(r"gönder|yaz|ilet|yolla|paylaş|send|write|share|details|ayrıntı|detay|özet", re.I)
PARTNER = re.compile(r"ortağım|ekibimle|ekibim|eşimle|partner|co-?founder|my team|with my team", re.I)
BUDGET = re.compile(r"bütçe\w*[^.]{0,40}?\$?\s?(\d{2,4})|budget[^.]{0,40}?\$?\s?(\d{2,4})", re.I)
COMPLAINT = re.compile(r"cevap\s+alamad|yanıt\s+alamad|cevaplanmadı|not\s+getting\s+answers|didn'?t\s+get\s+(an\s+)?answer|"
                       r"beklediğim\s+cevap|tekrar\s+edeyim|hâlâ\s+belirsiz", re.I)
EXPLICIT_YES = re.compile(r"\b(evet|almak\s+istiyorum|devam\s+edelim|onaylıyorum|yes|let'?s\s+proceed|i'?d\s+like\s+to\s+buy)\b", re.I)
AMBIG_DONE = re.compile(r"all\s+set|başka\s+sorum\s+yok|no\s+(more|other)\s+questions|that'?s\s+all", re.I)
STOP = re.compile(r"iletişime\s+geçmeyin|aramayın|yazmayın|don'?t\s+contact|stop\s+(messaging|contacting)|unsubscribe", re.I)

# cause -> (what we missed, what would most likely convert, concrete next action). Ordered by sales impact.
PLAYBOOK: dict[str, tuple[str, str, str]] = {
    "sold_out_after_yes": (
        "Müşteri net 'evet' dedi ama bilet kategorisi hold anında tükenmişti.",
        "Teklif ve onay sorusundan ÖNCE canlı stok kontrolü; tükenen kategori asla teklif edilmez. "
        "Tükendiyse dürüst bekleme listesi + CRM takip görevi; profil başka uygun kategoriye gerçekten uyuyorsa "
        "(ör. kurucu → Founder Pass) gerekçesiyle o seçenek sunulur, segment dışı itme yapılmaz.",
        "Stok yenile → uygun kategoride yeni quote → onay iste.",
    ),
    "channel_request_dropped": (
        "Müşteri ayrıntıları belirli bir kanaldan (e-posta/WhatsApp) istedi; o kanaldan hiç yazılmadı.",
        "Kanal talebi bir satın alma sinyalidir: aynı dakikada istenen kanaldan tam yazılı özet (bilet, kapsam, "
        "resmi fiyat, iade, hariçler) + tek net sonraki adım ('Onaylarsanız siparişi oluşturuyorum').",
        "İstenen kanaldan yazılı özet + net kapanış sorusu.",
    ),
    "question_ignored": (
        "Müşterinin sorduğu soru (fiyat/indirim/uygunluk/garanti...) cevaplanmadan keşif sorusuna geçildi.",
        "Önce sorunun doğrulanmış cevabı (indirim sorusunda sunucu quote'u ile EARLY20 durumu), sonra tek soru.",
        "Sorulan konuyu ilk cümlede cevapla.",
    ),
    "complaint_unanswered": (
        "Müşteri 'sorularıma cevap alamadım' dedi; sorusu hiç adlandırılmadan konuşma kapandı.",
        "Özür + en olası soruların (fiyat, kapsam, garanti yok, iade) kısa net cevapları + 'hangi sorunuz kaldı?'. "
        "Müşterinin dilinde (CRM dili İngilizce ise İngilizce) ve kısa.",
        "Kısa, cevap-önce mesaj; müşterinin dilinde.",
    ),
    "ambiguous_close_taken_as_no": (
        "Onay sorusuna belirsiz bir kapanış ('I'm all set', 'başka sorum yok') geldi ve ret sayıldı.",
        "Belirsiz kapanışta tek seferlik nazik netleştirme: 'Siparişi oluşturayım mı, yoksa şimdilik beklemek mi "
        "istersiniz?' Kesin 'evet' gelmeden sipariş yok (H4).",
        "Bir kez netleştir; ret gelirse saygıyla kapat.",
    ),
    "partner_decision": (
        "Karar ortak/ekip ile veriliyor; özet istendi, sonra kapanış yapılmadı.",
        "Ortağa iletilebilir 4-5 satırlık özet (fiyat, kapsam, iade, son geçerlilik) + 'Ortağınızla konuştuktan sonra "
        "buradan tek 'evet' yeterli' + gerekirse 2 kişilik quote seçeneği.",
        "Karar verici özeti + sonraki temas zamanı + çoklu bilet seçeneği.",
    ),
    "budget_gap": (
        "Müşterinin söylediği bütçe resmi fiyatın altında kaldı.",
        "Bütçe farkı için uydurma indirim yok; uygun daha düşük kategori (uygunluk varsa) veya sunucunun kabul ettiği "
        "kampanya; değer çerçevesi (iade %80 >30 gün) ve bütçe esnekliği sorusu.",
        "Uygun kampanya/kategori ara; yoksa değeri ve iade güvencesini anlat, bütçe esnekliğini sor.",
    ),
    "opted_out": (
        "Müşteri iletişimi durdurmamızı istedi.",
        "Rıza her şeyden önce gelir; tekrar temas yok. Ders: ilk mesajda baskı/uzunluk azaltılmalı.",
        "Temas yok.",
    ),
    "explicit_decline": (
        "Müşteri net olarak ilgilenmediğini söyledi.",
        "Retten önce gerçek itirazı (fiyat/değer/seyahat/zaman) keşfetmek; ret gelince saygıyla kapatıp kapıyı açık bırakmak.",
        "Saygılı kapanış; yeni temas yok.",
    ),
    "unanswered_inbound": (
        "Müşterinin son mesajı cevapsız kaldı (koşu durdu ya da yanıt üretilemedi).",
        "Her gelen mesaj aynı turda cevaplanmalı; LLM meşgulse kural tabanlı doğrulanmış cevap gönderilir.",
        "Kalan soruyu cevapla ve kapanışı dene.",
    ),
    "awaiting_reply": (
        "Teklif/özet gönderildi, müşteri cevap vermedi.",
        "Zamanlanmış tek takip: yeni bilgi (teklif geçerlilik tarihi, iade güvencesi) + tek soru, farklı izinli kanalda.",
        "Tek değer katan takip mesajı.",
    ),
    "other": ("Belirgin tek kök neden yok.", "Konuşmayı tek tek oku.", "Manuel inceleme."),
}


@dataclass
class Diagnosis:
    lead_id: str
    session: str
    name: str
    segment: str | None
    language: str | None
    outcome: str
    cause: str
    evidence: str
    missed_signal: str
    convert_with: str
    next_action: str
    secondary: list[str] = field(default_factory=list)
    quote: str = ""


def _audit(store: Store, run_id: str, lead_id: str) -> list[tuple[str, dict[str, Any]]]:
    rows = store._rows("SELECT kind, data FROM audit_log WHERE run_id=? AND lead_id=? ORDER BY id", (run_id, lead_id))
    out = []
    for r in rows:
        try:
            out.append((r["kind"], json.loads(r["data"])))
        except (TypeError, ValueError):
            out.append((r["kind"], {}))
    return out


def diagnose(store: Store, run_id: str, lead) -> Diagnosis | None:  # noqa: ANN001 - Lead
    """Root cause of one unsold conversation (None when the lead was sold or never talked to)."""
    msgs = store.conversation(run_id, lead.lead_id)
    if not msgs or store.get_order(run_id, lead.lead_id) is not None:
        return None
    mem = LeadMemory.of(lead)
    if mem.stage == "won":
        return None
    audit = _audit(store, run_id, lead.lead_id)
    kinds = [k for k, _ in audit]
    inbound = [m for m in msgs if m.direction == "inbound"]
    causes: list[tuple[str, str]] = []

    def after(i: int) -> list:
        return msgs[i + 1:]

    # 1) explicit yes but the hold failed on stock
    if "hold.sold_out" in kinds:
        yes = next((m.body for m in reversed(inbound) if EXPLICIT_YES.search(m.body)), "")
        causes.append(("sold_out_after_yes", yes or "hold.sold_out"))
    # 2) channel requested, never served on that channel
    for i, m in enumerate(msgs):
        if m.direction != "inbound":
            continue
        ch = CH_REQ.search(m.body)
        if ch and REQ_VERB.search(m.body):
            want = "whatsapp" if "whatsapp" in ch.group(0).lower() else "email"
            if not any(x.direction == "outbound" and x.channel.value == want for x in after(i)):
                causes.append(("channel_request_dropped", m.body))
                break
    # 3) customer complained about unanswered questions
    comp = next((m.body for m in inbound if COMPLAINT.search(m.body)), None)
    if comp:
        causes.append(("complaint_unanswered", comp))
    # 4) a concrete question whose verified answer never followed
    for i, m in enumerate(msgs):
        if m.direction != "inbound":
            continue
        topics = asked_topics(m.body)
        if not topics:
            continue
        nxt = next((x for x in after(i) if x.direction == "outbound"), None)
        if nxt is None:
            continue
        missed = [t.name for t in topics if not t.covered.search(nxt.body)]
        # price asked before a quote existed is legitimately answered later; discount/eligibility must be answered now
        missed = [n for n in missed if n != "price" or "USD" not in nxt.body]
        if missed:
            causes.append(("question_ignored", f"{m.body} → cevapsız: {', '.join(missed)}"))
            break
    # 5) ambiguous close after a confirmation question treated as a no
    for i, m in enumerate(msgs):
        if m.direction == "inbound" and AMBIG_DONE.search(m.body) and i > 0:
            prev = next((x for x in reversed(msgs[:i]) if x.direction == "outbound"), None)
            if prev and re.search(r"onaylıyor musunuz|confirm|ilerleyelim mi|proceed", prev.body, re.I) \
                    and mem.stage == "declined":
                causes.append(("ambiguous_close_taken_as_no", m.body))
                break
    # 6) partner / team decision
    part = next((m.body for m in inbound if PARTNER.search(m.body)), None)
    if part:
        causes.append(("partner_decision", part))
    # 7) budget below the offer
    for m in inbound:
        b = BUDGET.search(m.body)
        if b:
            causes.append(("budget_gap", m.body))
            break
    if lead.status.value == "do_not_contact" or any(STOP.search(m.body) for m in inbound):
        causes.append(("opted_out", next((m.body for m in inbound if STOP.search(m.body)), "consent revoked")))
    if msgs[-1].direction == "inbound" and not causes:
        causes.append(("unanswered_inbound", msgs[-1].body))
    if mem.stage == "declined" and not causes:
        causes.append(("explicit_decline", inbound[-1].body if inbound else ""))
    if not causes:
        causes.append(("awaiting_reply" if msgs[-1].direction == "outbound" else "other", msgs[-1].body))

    order = list(PLAYBOOK)
    causes.sort(key=lambda c: order.index(c[0]))
    if causes[0][0] == "opted_out" and len(causes) > 1:
        causes.append(causes.pop(0))  # opt-out is the consequence; the earlier mistake is the cause
    cause, ev = causes[0]
    miss, conv, nxt = PLAYBOOK[cause]
    outcome = {"declined": "lost", "dnc": "opted_out"}.get(mem.stage, "open")
    qs = store.quotes_for(run_id, lead.lead_id)
    return Diagnosis(lead.lead_id, run_id.rsplit("~", 1)[-1], lead.name, lead.segment, lead.language, outcome,
                     cause, ev[:220], miss, conv, nxt, secondary=[c for c, _ in causes[1:]],
                     quote=(f"{qs[-1].ticket_code} {qs[-1].amount:.2f} USD" if qs else ""))


def diagnose_all(store: Store, sessions: list[str] | None = None) -> list[Diagnosis]:
    """Latest real session per lead wins (that is the persona state the next run meets)."""
    runs = sorted((r for r in store.list_runs() if r.get("is_real")), key=lambda r: r["started_at"])
    if sessions:
        runs = [r for r in runs if r["run_id"].rsplit("~", 1)[-1] in sessions]
    latest: dict[str, Diagnosis] = {}
    for r in runs:
        for lead in store.iter_leads(r["run_id"]):
            d = diagnose(store, r["run_id"], lead)
            if d is not None:
                latest[lead.lead_id] = d
            elif store.get_order(r["run_id"], lead.lead_id) is not None:
                latest.pop(lead.lead_id, None)
    return sorted(latest.values(), key=lambda d: d.lead_id)


def playbook(diags: list[Diagnosis]) -> list[dict[str, Any]]:
    cnt = Counter(d.cause for d in diags)
    out = []
    for cause, n in cnt.most_common():
        miss, conv, nxt = PLAYBOOK[cause]
        ex = next((d.evidence for d in diags if d.cause == cause), "")
        out.append({"tag": "win_back", "cause": cause, "situation": miss, "do": conv, "next_action": nxt,
                    "evidence": n, "example": ex})
    return out


def render_markdown(diags: list[Diagnosis], book: list[dict[str, Any]]) -> str:
    lines = ["# Kayıp Satış Teşhisi — satılamayan her gerçek müşteri tek tek", "",
             f"Satılamayan lead: **{len(diags)}** (her lead'in en son gerçek oturumu). Kaynak: konuşma kaydı + audit izi.", "",
             "## Kök nedenlere göre oyun kitabı (ajan her kararda görür)", "",
             "| Kök neden | Lead | Kaçırılan sinyal | Satışa çevirecek olan |", "|---|---|---|---|"]
    for b in book:
        lines.append(f"| `{b['cause']}` | {b['evidence']} | {b['situation']} | {b['do']} |")
    lines += ["", "## Lead bazında teşhis", "",
              "| Lead | Oturum | Segment | Sonuç | Kök neden | Kanıt (müşteri) | Sonraki adım |", "|---|---|---|---|---|---|---|"]
    for d in diags:
        ev = d.evidence.replace("|", "/").replace("\n", " ")
        lines.append(f"| {d.lead_id} {d.name} | {d.session} | {d.segment} | {d.outcome} | `{d.cause}`"
                     + (f" (+{', '.join(d.secondary)})" if d.secondary else "") + f" | {ev} | {d.next_action} |")
    return "\n".join(lines) + "\n"


def to_pool_records(diags: list[Diagnosis]) -> dict[str, dict[str, Any]]:
    return {d.lead_id: {k: v for k, v in asdict(d).items() if k not in ("name",)} for d in diags}
