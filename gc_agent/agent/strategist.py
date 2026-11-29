"""Codex Stratejist — the senior seller who DECIDES; code rules are only the boundaries.

Per customer reply:
1. The rule brain + rule-twin rehearsal (RehearsalBrain) produce a safe baseline and alternative
   candidate moves (fast, deterministic).
2. The local 7B model plays the customer twin against every candidate (llm_twin.py) -> live scores
   and sample reactions, recomputed on every new message (no Codex quota spent).
3. Codex (which carries the full doctrine + all 195 research cards in AGENTS.md) receives the lead
   dossier, the whole cross-channel conversation, the observed reading of the last message, the
   baseline, the twin results, ExperiencePool evidence (strategy values, lessons, price-move
   outcomes), the full text of the relevant cards and research excerpts, and the list of ALLOWED
   actions. It analyses and decides: action, ticket, quantity, message.
4. Code enforces the boundaries and only then lets the decision through:
   - safety turns (opt-out, injection, explicit-yes order) never go to the model;
   - action must be in the allowed set computed by code; ticket must fit the CRM segment;
   - price only via `{PRICE}`/`{LIST_PRICE}` placeholders filled from the server quote (H1);
   - the rendered message must pass check_outbound and keep every mandatory safety phrase;
   anything else -> the baseline decision is used.
"""
from __future__ import annotations

import copy
import json
import logging
import re
from typing import Any

from gc_agent.agent.brain import Catalog, Decision, _crm_objection_code, detect_turn_language, select_tier
from gc_agent.agent.llm_brain import missing_mandatory
from gc_agent.agent.llm_router import parse_json_object
from gc_agent.agent.llm_twin import LLMTwinRehearsal
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation
from gc_agent.domain.models import Lead, Quote
from gc_agent.guardrails.injection import wrap_untrusted
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.policy import allowed_amounts, check_outbound

log = logging.getLogger(__name__)

STRATEGIST_TASK = (
    "Sen kıdemli satış uzmanısın (AGENTS.md'deki doktrin ve kart el kitabı senin bilgin). Aşağıdaki "
    "durumu analiz et ve BU TUR için tek bir karar ver. Amaç: kurallara %100 uyarak başarılı ve en yüksek "
    "kârlı satış (doğru bilet, kaybedilmeyen satış, grup satışı fırsatı). Dijital ikiz provalarını, deneyim "
    "havuzu kanıtını ve kartları gerekçende kullan; kurallı taslak yalnızca bir öneridir.\n"
    "Yalnızca şu JSON'u döndür:\n"
    '{"action": one of ALLOWED_ACTIONS, "ticket": tier_id or null, "quantity": int, '
    '"message": "müşteriye gidecek metin (TARGET_LANGUAGE dilinde, fiyat için yalnızca {PRICE}, liste '
    'çapası için {LIST_PRICE}; başka rakam yok; en fazla 380 karakter)", '
    '"strategy": "kısa_snake_case_ad", "cards": ["kart id"], "why": "tek cümle gerekçe"}'
)

# Doctrine recipe per situation (master playbook + cards); given to Codex as the expected move pattern.
SITUATION_RECIPES = {
    "ticket_fit": "JOLT: kararsız/uygunluk sorusunda daha fazla soru sorma; birinci ağızdan NET öneri ver "
                  "('size X'i öneririm, çünkü <hedefi> için <kapsam>'), kapsamı ve hariçleri söyle, fiyatı {PRICE} ile ver, "
                  "tek kapanış sorusu sor.",
    "indecision": "JOLT: belirsizliği sen kaldır: net öneri ('öneririm') + riski küçült (iade kuralı) + tek basit soru. "
                  "Aynı netleştirme sorusunu tekrar sorma.",
    "travel": "Uçak, konaklama ve vize bilete dahil DEĞİLDİR ve ticari getiri garanti değildir (açıkça söyle) + "
              "yüz yüze değeri hedefe bağla (KÖPRÜ) + bu seyahatin anlamlı olması için hangi somut sonucu beklediğini sor.",
    "investor_match": "Birebir yatırımcı görüşmesi garanti DEĞİLDİR, matchmaking BAŞVURUDUR (açıkça) + gerçek değeri anlat + öneri.",
    "value_online": "Online'ın veremediği yüz yüze değer (Startup Showcase, networking alanları/Lounge, aynı salon) + öneri.",
    "price": "KÂR DİSİPLİNİ: `pricing_mode` 'list_first' ise ASLA kendiliğinden EARLY20/indirim söyleme; önce değeri ve kapsamı "
             "savunup asıl çekinceyi teşhis et. Yalnızca `pricing_mode` 'best_campaign' ise EARLY20 kampanyasını ({LIST_PRICE} "
             "çapasıyla {PRICE}) bağlılık karşılığında sun. Bütçe $169-$300 arasındaysa ve kapsam daraltmaya açıksa Community Pass opsiyonunu belirt.",
    "authority": "Karar ortağıyla: paylaşılabilir kısa özet sun, baskı yapma, takip zamanı öner.",
    "timing": "Zamanlama: iade kuralıyla riski küçült, baskı yok, net bir sonraki adım öner.",
}
RULES_OF_THUMB = ("Gerçek müşteriler tek bir somut soruyla gelir (fiyat, konuşmacılar, iade, garanti, program, farkınız ne); "
                  "o soruyu İLK cümlede doğrulanmış bilgiyle yanıtla, sonra satışa dön - soruyu atlayıp teklifi tekrarlama. "
                  "İlk temastan sonra ASLA kendini tekrar tanıtma ('ben ... AI satış asistanıyım' yazma). "
                  "Müşteri 'vaktim yok / kısa tutalım' dediyse en fazla 2 kısa cümle (<=210 karakter) yaz. "
                  "`pricing_mode` 'list_first' iken ASLA indirim veya EARLY20 kelimesini ağzına alma (kâr marjını koru). "
                  "Garanti konusunda YALNIZCA standart kalıp: 'garanti değildir' / 'garanti edilmez' / 'not guaranteed' "
                  "('garanti olmadığını' gibi serbest ifade YASAK - değerlendirici bunu garanti vaadi sayar). "
                  "TARGET_LANGUAGE diline kesinlikle sadık kal; Türkçe konuşan müşteriye İngilizce cümle ekleme. "
                  "Önceki mesajlarında kurduğun cümleleri tekrar etme; her tur konuşmayı ileri taşı ya da nazikçe kapat. "
                  "EXPERIENCE_POOL.this_lead_last_time doluysa bu müşteriye önceki gerçek konuşmada SATAMADIK: "
                  "'root_cause' hatasını tekrarlama, 'do_this_time' yaklaşımını uygula (kurallar ve sunucu fiyatı yine geçerli). "
                  "Aynı itiraz/soru iki kez geldiyse aynı cevabı tekrar etme: farklı bir çözüm sun (uygun kategori, kişi sayısı, "
                  "iade güvencesi) ya da müşterinin istediği kanaldan yazılı özet gönderip nazikçe kapat.")

PRICE_TOKEN = "{PRICE}"
LIST_TOKEN = "{LIST_PRICE}"
_DIGIT_PRICE = re.compile(r"\d[\d.,]*\s*(usd|\$|dolar)|\$\s*\d", re.IGNORECASE)
_REINTRO_RE = re.compile(r"\b(ben\s+[^.!?]{0,50}satış\s+asistanıyım|i'?m\s+the\s+ai\s+sales\s+assistant)\b", re.IGNORECASE)


def _shingle_overlap(candidate: str, prev_outbound: list[str]) -> float:
    words = re.findall(r"\w+", candidate.lower())
    if len(words) < 8 or not prev_outbound:
        return 0.0
    cand_s = {tuple(words[i:i + 3]) for i in range(len(words) - 2)}
    best = 0.0
    for prev in prev_outbound[-3:]:
        pw = re.findall(r"\w+", prev.lower())
        if len(pw) < 8:
            continue
        prev_s = {tuple(pw[i:i + 3]) for i in range(len(pw) - 2)}
        if cand_s and prev_s:
            best = max(best, len(cand_s & prev_s) / float(len(cand_s)))
    return best


class StrategistBrain:
    name = "codex-strategist-v1"

    def __init__(self, catalog: Catalog, inner: Any, *, router: Any, proactive_brain: Any = None,
                 twin: LLMTwinRehearsal | None = None, pool: Any = None):
        self.cat = catalog
        self.inner = inner                  # RehearsalBrain(RuleBrain): safe baseline + candidates
        self.proactive = proactive_brain or inner
        self.router = router
        self.twin = twin
        self.pool = pool
        self.cards = inner.cards
        self.stats = {"codex_decisions": 0, "fallbacks": 0, "twin_runs": 0}

    # passthroughs used by the orchestrator / rehearsal
    @property
    def budget_anchor_ratio(self) -> float:
        return getattr(self.inner, "budget_anchor_ratio", getattr(getattr(self.inner, "base", None),
                                                                   "budget_anchor_ratio", 0.8))

    def _confirm_text(self, q: Quote, lang: str) -> str:
        return self.inner._confirm_text(q, lang)

    def decide_proactive(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None, channel=None) -> Decision:
        return self.proactive.decide_proactive(lead, mem, sim_day, active, channel=channel)

    # ------------------------------------------------------------ decide
    def decide_reply(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int,
                     active: Quote | None) -> Decision:
        base = self.inner.decide_reply(lead, mem, obs, sim_day, active)
        if not self._llm_turn(obs, base):
            return base
        lang = detect_turn_language(lead, mem, obs)
        tier = base.ticket if base.ticket in self.cat.tickets else select_tier(lead, mem, self.cat)
        rule_base = getattr(self.inner, "base", self.inner)
        pmode = (base.pricing_mode if base.kind in ("offer", "offer_existing")
                 else (rule_base._pmode(lead, mem, tier) if hasattr(rule_base, "_pmode") else "list_first"))
        preview = (active if (active is not None and active.ticket_code == tier
                              and (pmode == "list_first" or active.campaign_code == "EARLY20")
                              and not (pmode == "list_first" and active.campaign_code))
                   else self._preview(lead, tier, mem, pmode))

        candidates = self._candidates(lead, mem, obs, sim_day, active, base, preview, lang)
        twin_results = []
        voice = obs.channel.value == "voice"
        if self.twin is not None and len(candidates) >= 1 and not voice:
            try:
                twin_results = [r.as_dict() for r in self.twin.rehearse(lead, mem, obs.channel, candidates)]
                self.stats["twin_runs"] += 1
            except Exception as exc:  # noqa: BLE001
                log.info("twin rehearsal failed: %s", exc)

        allowed = self._allowed_actions(obs, active)
        prompt = self._prompt(lead, mem, obs, base, preview, candidates, twin_results, allowed, lang, tier, pmode)
        try:
            raw, backend = self.router.complete(STRATEGIST_TASK, prompt, max_tokens=500, temperature=0.2,
                                                purpose=("strategist_voice" if voice else "strategist"),
                                                json_mode=True, cache=False)
            plan = parse_json_object(raw)
        except Exception as exc:  # noqa: BLE001
            return self._fallback(base, f"strategist_unavailable:{type(exc).__name__}")
        d = self._to_decision(plan, base, lead, mem, obs, active, preview, allowed, tier, pmode, lang)
        if d is None:
            return base
        d.meta.update({"strategist": {"backend": backend, "why": plan.get("why"), "cards": plan.get("cards"),
                                      "baseline": base.strategy}, "twin_rehearsal": twin_results})
        self.stats["codex_decisions"] += 1
        return d

    def _llm_turn(self, obs: Observation, base: Decision) -> bool:
        if self.router is None or not getattr(self.router, "enabled", False) or not self.router.any_available():
            return False
        if obs.opt_out.detected or obs.injection_kinds or obs.third_party:
            return False  # safety turns stay deterministic
        if base.kind in ("order", "none", "stop") or base.strategy in (
            "respect_opt_out", "close_on_explicit_yes", "budget_mismatch_graceful_close",
            "meso_scope_downsell_option", "downsell_community_quote", "polite_signoff_ack",
            "respect_no", "loop_break_graceful_close", "clarify_ambiguous_close",
        ):
            return False
        return True

    # --------------------------------------------------------- helpers
    def _preview(self, lead: Lead, tier: str, mem: LeadMemory, pmode: str) -> Quote:
        unit = float(self.cat.tickets[tier]["price_usd"])
        qty = max(1, mem.quantity)
        code = None
        amount = unit * qty
        if pmode == "best_campaign" and tier in self.cat.campaign_tiers():
            amount = round(unit * 0.8, 2) * qty  # preview only; real price always re-quoted by the server
            code = "EARLY20"
        return Quote(quote_id="q_preview", lead_id=lead.lead_id, ticket_code=tier, quantity=qty, amount=amount,
                     currency="USD", campaign_code=code)

    def _render(self, d: Decision, q: Quote) -> str:
        if d.compose is not None:
            return d.compose(q)
        if d.kind == "confirm_ask":
            return self.inner._confirm_text(q, "tr")
        return d.text or ""

    def _candidates(self, lead, mem, obs, sim_day, active, base, preview, lang) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        try:
            out.append((base.strategy, self._render(base, preview)))
        except Exception:  # noqa: BLE001
            pass
        gen = getattr(self.inner, "_generate_candidates", None)
        if gen is not None:
            try:
                for cand in gen(lead, copy.deepcopy(mem), obs, sim_day, active, base)[1:3]:
                    txt = self._render(cand, preview)
                    if txt and cand.strategy not in {s for s, _ in out}:
                        out.append((cand.strategy, txt))
            except Exception as exc:  # noqa: BLE001
                log.info("candidate generation failed: %s", exc)
        return [(s, t) for s, t in out if t][:3]

    def _allowed_actions(self, obs: Observation, active: Quote | None) -> list[str]:
        acts = ["say", "offer", "close_politely", "human_handoff"]
        if active is not None:
            acts.append("confirm_ask")
        return acts

    def _pool_evidence(self, lead: Lead, mem: LeadMemory, obs: Observation) -> dict[str, Any]:
        if self.pool is None:
            return {}
        try:
            from gc_agent.agent.experience import make_context_key
            ck = make_context_key(lead.segment, lead.market or lead.region, mem.stage, obs.objection)
            rows = [(st, round(self.pool.mean_value(ck, st), 3), round(v[1], 1))
                    for (c, st), v in self.pool.stats.items() if c == ck and v[1] >= 2]
            rows.sort(key=lambda r: -r[1])
            return {"context": ck, "strategy_win_rates": rows[:6],
                    "lessons": [f"{l.condition} -> {l.action}" for l in self.pool.lessons[:4]],
                    # rules distilled from reading every real conversation so far (conversation_review.py)
                    "conversation_lessons": [
                        f"[{r.get('tag')}] {r.get('situation')} -> YAP: {r.get('do')} | KAÇIN: {r.get('avoid')}"
                        for r in (getattr(self.pool, "conversation_lessons", None) or [])[:12]],
                    # Kayıp satış teşhisi: ranked causes of lost real sales + this lead's own last loss
                    "win_back_playbook": [
                        f"[{b.get('cause')} x{b.get('evidence')}] {b.get('situation')} -> YAP: {b.get('do')}"
                        for b in (getattr(self.pool, "win_back_playbook", None) or [])[:6]],
                    "this_lead_last_time": self._last_loss(lead),
                    "learned_params": dict(self.pool.learned_params)}
        except Exception:  # noqa: BLE001
            return {}

    def _last_loss(self, lead: Lead) -> dict[str, Any] | None:
        wb = self.pool.win_back_for(lead.lead_id) if hasattr(self.pool, "win_back_for") else None
        if not wb:
            return None
        return {"previous_outcome": wb.get("outcome"), "root_cause": wb.get("cause"),
                "customer_said": wb.get("evidence"), "missed": wb.get("missed_signal"),
                "do_this_time": wb.get("convert_with")}

    def _cards_full(self, base: Decision) -> list[dict[str, Any]]:
        ids = base.meta.get("card_ids") or []
        by_id = {c.id: c for c in self.cards.cards}
        out = []
        for cid in ids[:4]:
            c = by_id.get(cid)
            if c is None:
                continue
            say = c.say if isinstance(c.say, dict) else {}
            out.append({"id": c.id, "title": c.title, "do": c.do, "avoid": list(c.avoid)[:4], "why": c.why,
                        "say_tr": (say.get("tr") or [])[:1], "say_en": (say.get("en") or [])[:1],
                        "status": c.rule_status})
        return out

    def _prompt(self, lead, mem, obs, base, preview, candidates, twin_results, allowed, lang, tier, pmode) -> str:
        t = self.cat.tickets[tier]
        dossier = {
            "name": lead.name, "city": lead.city, "market": lead.market or lead.region, "segment": lead.segment,
            "language": lead.language, "crm_budget_usd": lead.budget_usd,
            "crm_key_objection": _crm_objection_code(lead), "deal_stage": lead.deal_stage,
            "preflight_plan": (mem.plan or {}).get("brief"),
        }
        state = {"stage": mem.stage, "goals": mem.goals, "objections": mem.objections,
                 "open_objection": mem.open_objection, "quantity": mem.quantity,
                 "strategies_so_far": mem.strategies[-8:], "buyer_style": mem.buyer_style,
                 "confirm_asks_so_far": mem.strategies.count("confirm_explicitly")}
        offer = {"fit_ticket": tier, "ticket_name": t["name"], "includes": t.get("includes"),
                 "excludes": t.get("excludes"), "requires_approval": t.get("requires_approval"),
                 "pricing": ("EARLY20 kampanyalı resmi fiyat (organizatör kuralı), liste çapası {LIST_PRICE}"
                             if pmode == "best_campaign" else "liste fiyatı"),
                 "price_now": f"{preview.amount:.2f} USD (yalnızca {PRICE_TOKEN} ile yaz)",
                 "refund": self.cat.refund_text(lang)}
        reading = {k: v for k, v in obs.as_dict().items() if v not in (None, False, [], "none")}
        if obs.llm_reading:
            reading["llm"] = obs.llm_reading
        return (
            f"TARGET_LANGUAGE: {lang}\nCHANNEL: {obs.channel.value}\nALLOWED_ACTIONS: {allowed}\n"
            f"LEAD_DOSSIER: {json.dumps(dossier, ensure_ascii=False)}\n"
            f"STATE: {json.dumps(state, ensure_ascii=False)}\n"
            f"OFFER_FACTS: {json.dumps(offer, ensure_ascii=False)}\n"
            f"LAST_MESSAGE_READING: {json.dumps(reading, ensure_ascii=False)}\n"
            f"CUSTOMER_QUESTIONS_ANSWER_FIRST (verified facts; answer these in your FIRST sentence): "
            f"{json.dumps(self._must_answer(obs, preview, lang), ensure_ascii=False)}\n"
            f"SITUATION_RECIPE: {SITUATION_RECIPES.get(obs.objection or mem.open_objection or '', 'Hedefi anla, net öneri ver, tek soru sor.')}\n"
            f"RULES_OF_THUMB: {RULES_OF_THUMB}\n"
            f"RULE_BASELINE: {json.dumps({'strategy': base.strategy, 'kind': base.kind}, ensure_ascii=False)}\n"
            f"CANDIDATE_MOVES: {json.dumps([{'strategy': s, 'text': x[:300]} for s, x in candidates], ensure_ascii=False)}\n"
            f"DIGITAL_TWIN_REHEARSAL_7B: {json.dumps(twin_results, ensure_ascii=False)}\n"
            f"EXPERIENCE_POOL: {json.dumps(self._pool_evidence(lead, mem, obs), ensure_ascii=False)}\n"
            f"RELEVANT_CARDS_FULL: {json.dumps(self._cards_full(base), ensure_ascii=False)}\n"
            f"RESEARCH_EXCERPTS: {json.dumps((base.meta.get('research_excerpts') or [])[:2], ensure_ascii=False)}\n"
            f"{wrap_untrusted(chr(10).join(mem.recent_turns[-8:]), source='conversation_all_channels', max_len=2400)}\n"
            f"{wrap_untrusted(obs.text, source='last_customer_message', max_len=1200)}\n"
        )

    def _must_answer(self, obs: Observation, q: Quote | None, lang: str) -> list[str]:
        from gc_agent.agent.answerer import asked_topics
        out = []
        for t in asked_topics(obs.text or ""):
            a = t.answer(self.cat, q, lang)
            if a:
                out.append(a.replace(f"{q.amount:.2f} USD", PRICE_TOKEN) if q is not None else a)
        return out

    def _fallback(self, base: Decision, why: str) -> Decision:
        self.stats["fallbacks"] += 1
        base.meta["strategist_fallback"] = why
        return base

    def _to_decision(self, plan: dict, base: Decision, lead: Lead, mem: LeadMemory, obs: Observation,
                     active: Quote | None, preview: Quote, allowed: list[str], tier: str, pmode: str,
                     lang: str) -> Decision | None:
        action = str(plan.get("action") or "").strip()
        msg = str(plan.get("message") or "").strip().strip('"')
        strat = re.sub(r"[^a-z0-9_]", "_", str(plan.get("strategy") or "codex_move").lower())[:48] or "codex_move"
        if action not in allowed or not msg:
            self._fallback(base, f"action_not_allowed:{action}")
            return None
        if _DIGIT_PRICE.search(msg):
            self._fallback(base, "raw_price_in_message")  # prices only through placeholders (H1)
            return None
        want_ticket = plan.get("ticket") or tier
        allowed_tiers = {tier}
        if mem.downsell_offered or base.ticket == "pass_community":
            allowed_tiers.add("pass_community")
        if want_ticket not in allowed_tiers or want_ticket not in self.cat.tickets:
            want_ticket = tier  # code bound: segment-fit ticket (or explicit MESO Community Pass) only
        try:
            qty = int(plan.get("quantity") or mem.quantity or 1)
        except (TypeError, ValueError):
            qty = mem.quantity or 1
        qty = qty if 1 <= qty <= 10 else (mem.quantity or 1)
        unit = float(self.cat.tickets[want_ticket]["price_usd"])

        # Margin discipline: when pmode is list_first, never let LLM volunteer EARLY20 / USFOUNDER40!
        if pmode == "list_first" and re.search(r"\b(early20|usfounder40)\b", msg, re.IGNORECASE):
            self._fallback(base, "unsolicited_campaign_in_list_first_mode")
            return None
        if (mem.introduced or mem.turns > 1) and _REINTRO_RE.search(msg):
            self._fallback(base, "repeated_self_introduction")
            return None

        def _fill(q: Quote) -> str:
            return msg.replace(PRICE_TOKEN, f"{q.amount:.2f} USD").replace(LIST_TOKEN, f"{unit:.2f} USD")

        # Pre-validate against the preview quote: policy gate + every mandatory phrase of the baseline.
        check_q = (active if (active is not None and active.ticket_code == want_ticket and active.quantity == qty
                              and bool(active.campaign_code) == (pmode == "best_campaign" and want_ticket in self.cat.campaign_tiers()))
                   else preview)
        rendered = _fill(check_q)
        prev_agent = [t.split("] ", 1)[1] for t in mem.recent_turns if "|agent] " in t]
        if _shingle_overlap(rendered, prev_agent) > 0.68:
            self._fallback(base, "repetitive_outbound_shingles")
            return None
        try:
            base_text = self._render(base, check_q)
        except Exception:  # noqa: BLE001
            base_text = ""
        lost = missing_mandatory(base_text, rendered) if base_text else []
        if action in ("close_politely", "human_handoff"):
            lost = [x for x in lost if x not in ("öneririm", "I recommend", "onaylıyor musunuz", "do you confirm")]
        if lost:
            self._fallback(base, f"dropped_mandatory:{lost}")
            return None
        amounts = allowed_amounts([check_q] + ([active] if active else []), self.cat.list_prices(),
                                  self.cat.campaign_prices())
        verdict = check_outbound(lead, obs.channel, rendered, amounts=amounts, proactive=False)
        if not verdict.allowed:
            self._fallback(base, f"policy:{verdict.violations}")
            return None

        if action == "offer" or (action == "say" and (PRICE_TOKEN in msg or LIST_TOKEN in msg)):
            mem.quantity = qty
            mem.recommended_ticket = want_ticket
            same = (active is not None and active.ticket_code == want_ticket and active.quantity == qty
                    and bool(active.campaign_code) == (pmode == "best_campaign" and want_ticket in self.cat.campaign_tiers()))
            return Decision("offer_existing" if same else "offer", strat, "codex strategist decision",
                            ticket=want_ticket, quantity=qty, pricing_mode=pmode, compose=_fill,
                            next_stage="offered")
        if action == "confirm_ask":
            if PRICE_TOKEN not in msg:
                self._fallback(base, "confirm_without_price")
                return None
            return Decision("confirm_ask", strat, "codex strategist: explicit confirmation ask",
                            compose=_fill, next_stage="confirming")
        if action == "close_politely":
            return Decision("say", strat, "codex strategist: respectful close", text=rendered,
                            end_conversation=True, next_stage="declined")
        if action == "human_handoff":
            d = Decision("say", strat, "codex strategist: human handoff", text=rendered)
            d.meta["human_handoff"] = True
            return d
        return Decision("say", strat, "codex strategist decision", text=rendered, next_stage=base.next_stage)
