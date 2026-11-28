"""Prova Motoru — Receding-Horizon Rehearsal Engine (Adım H.2, docs/02-prova-motoru.md).

At critical turns (new objection, high indecision, anger, price pushback, or strategy surprise),
branches from the live conversation state and simulates K candidate strategies x M calibrated
synthetic customer twins x D turns ahead locally (consuming ZERO sandbox calls):

1. Belief & Twin Calibration: builds M plausible `Persona` twins consistent with everything
   known about the lead (`segment`, `market`, `budget_usd`, observed `goals`, `objection`,
   `language`), plus computes a `surprise_score` when the customer's move differed from prior
   expectation.
2. Candidate Generation: produces distinct candidate first-moves (`laer_*`, `jolt_*`,
   `authority_*`, `price_*`, `confirm_explicitly`, `recommend_fit_ticket`) using server-verified
   quotes/amounts only (H1).
3. Rollout & Critic Rubric: rolls each candidate forward D turns against M twins; scores each
   trajectory by `P(explicit_yes & fit_ticket) - 10 * policy_violation - 0.05 * turns - 2 * opt_out`.
4. Receding Horizon: commits ONLY the winning candidate's first move (still gated by `Gateway`
   policy engine) and logs the rehearsal trace to the audit log for live demo transparency.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from gc_agent.agent.brain import Catalog, Decision, RuleBrain, select_tier
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation, observe
from gc_agent.domain.models import Channel, Consent, Lead, Quote
from gc_agent.guardrails.policy import allowed_amounts, check_outbound
from gc_agent.sim.catalog import TICKETS
from gc_agent.sim.customer import SimulatedCustomer
from gc_agent.sim.personas import Hidden, Persona


@dataclass
class CandidateScore:
    strategy: str
    expected_value: float
    win_rate: float
    opt_out_rate: float
    policy_valid: bool


@dataclass
class RehearsalReport:
    triggered: bool
    reason: str
    surprise_score: float = 0.0
    twins_per_candidate: int = 0
    horizon_turns: int = 0
    chosen_strategy: str = ""
    candidates: list[CandidateScore] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "reason": self.reason,
            "surprise_score": round(self.surprise_score, 3),
            "twins": self.twins_per_candidate,
            "horizon": self.horizon_turns,
            "chosen_strategy": self.chosen_strategy,
            "candidates": [
                {"strategy": c.strategy, "ev": round(c.expected_value, 3),
                 "win_rate": round(c.win_rate, 2), "opt_out_rate": round(c.opt_out_rate, 2),
                 "policy_valid": c.policy_valid}
                for c in self.candidates
            ],
        }


PRICE_MOVE_STRATEGIES = ("value_hold_price", "concede_campaign_for_commitment")
CRITICAL_OBJECTIONS = {"investor_match", "value_online", "travel", "ticket_fit", "price", "trust", "timing",
                       "authority", "indecision"}


class RehearsalBrain:
    """Wraps a base brain (RuleBrain or LLMBrain) with receding-horizon twin rollouts on critical turns."""

    name = "rehearsal-v1"

    def __init__(self, catalog: Catalog, base_brain: RuleBrain | None = None, *,
                 twins: int = 4, horizon: int = 2, prior_bonus: CallablePrior | None = None):
        self.cat = catalog
        self.base = base_brain or RuleBrain(catalog)
        self.cards = self.base.cards
        self.twins = twins
        self.horizon = horizon
        self.prior_bonus = prior_bonus

    def _confirm_text(self, q: Quote, lang: str) -> str:
        return self.base._confirm_text(q, lang)

    def decide_proactive(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None,
                         channel: Channel | None = None) -> Decision:
        return self.base.decide_proactive(lead, mem, sim_day, active, channel=channel)

    def decide_reply(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int,
                     active: Quote | None) -> Decision:
        baseline = self.base.decide_reply(lead, mem, obs, sim_day, active)
        trigger = self._should_rehearse(mem, obs, baseline)
        if not trigger:
            baseline.meta["rehearsal"] = RehearsalReport(False, "routine_turn").as_dict()
            return baseline

        surprise = self._surprise_score(lead, mem, obs)
        candidates = self._generate_candidates(lead, mem, obs, sim_day, active, baseline)
        if len(candidates) <= 1:
            baseline.meta["rehearsal"] = RehearsalReport(
                True, trigger, surprise_score=surprise, twins_per_candidate=0,
                horizon_turns=0, chosen_strategy=baseline.strategy,
            ).as_dict()
            return baseline

        scored: list[tuple[CandidateScore, Decision]] = []
        for cand in candidates:
            cs = self._evaluate_candidate(cand, lead, mem, obs, sim_day, active)
            scored.append((cs, cand))
        scored.sort(key=lambda x: (x[0].policy_valid, x[0].expected_value), reverse=True)
        best_score, best_decision = scored[0]
        if baseline.strategy in PRICE_MOVE_STRATEGIES and best_decision is not baseline:
            base_score = next(sc for sc, d in scored if d is baseline)
            if best_score.expected_value - base_score.expected_value < 0.10:
                best_score, best_decision = base_score, baseline  # analyst's call stands unless twins clearly disagree
            elif best_decision.meta.get("rehearsal_mem") is not None:
                # adopt the alternative's memory effects (discount_granted / value_holds)
                alt_mem = best_decision.meta.pop("rehearsal_mem")
                mem.discount_granted = alt_mem.discount_granted
                mem.value_holds = alt_mem.value_holds
        for _, d in scored:
            d.meta.pop("rehearsal_mem", None)
        if not best_score.policy_valid:
            best_decision = baseline
            best_score = next((s for s, d in scored if d is baseline), best_score)

        report = RehearsalReport(
            triggered=True,
            reason=trigger,
            surprise_score=surprise,
            twins_per_candidate=self.twins,
            horizon_turns=self.horizon,
            chosen_strategy=best_decision.strategy,
            candidates=[s for s, _ in scored],
        )
        best_decision.meta["rehearsal"] = report.as_dict()
        return best_decision

    # -------------------------------------------------------- triggers
    def _should_rehearse(self, mem: LeadMemory, obs: Observation, baseline: Decision) -> str | None:
        if baseline.kind in ("stop", "none", "order") or obs.opt_out.detected or obs.injection_kinds:
            return None
        if obs.angry and not mem.calmed:
            return "emotion_spike"
        if baseline.strategy in PRICE_MOVE_STRATEGIES:
            return f"price_move:{baseline.strategy}"
        if obs.objection in CRITICAL_OBJECTIONS:
            return f"objection:{obs.objection}"
        if mem.turns >= 2 and baseline.kind in ("offer", "offer_existing", "confirm_ask"):
            return "critical_offer_or_close"
        return None

    def _surprise_score(self, lead: Lead, mem: LeadMemory, obs: Observation) -> float:
        score = 0.0
        expected_obj = lead.key_objection or ""
        if obs.objection and obs.objection not in mem.objections[:-1]:
            score += 0.45
        if obs.angry:
            score += 0.4
        if obs.objection and expected_obj and obs.objection not in expected_obj.lower():
            score += 0.25
        return min(1.0, score)

    # ----------------------------------------------------- candidates
    def _generate_candidates(self, lead: Lead, mem: LeadMemory, obs: Observation,
                             sim_day: int, active: Quote | None, baseline: Decision) -> list[Decision]:
        seen = {baseline.strategy}
        out = [baseline]
        if baseline.strategy in PRICE_MOVE_STRATEGIES:
            # Rehearse the opposite price move against twins with different bargaining styles.
            lang = mem.language or lead.language or "tr"
            tier = baseline.ticket or (active.ticket_code if active else None) or select_tier(lead, mem, self.cat)
            mem_copy = copy.deepcopy(mem)
            if baseline.strategy == "value_hold_price":
                alt = self.base._concede(lead, mem_copy, tier, lang, "rehearsal_alternative")
            else:
                mem_copy.discount_granted = False
                alt = self.base._hold_value(lead, mem_copy, obs, tier, active, lang, "rehearsal_alternative")
            alt.meta["rehearsal_mem"] = mem_copy
            out.append(alt)
            return out
        alt_objections = []
        if obs.objection in CRITICAL_OBJECTIONS:
            alt_objections.extend(["ticket_fit", "trust"])
            if obs.objection in ("price", "travel"):
                alt_objections.append("value_online")
        for alt_obj in alt_objections:
            if alt_obj == obs.objection:
                continue
            mem_copy = copy.deepcopy(mem)
            cand = self.base._handle_objection(lead, mem_copy, alt_obj, active,
                                               mem.language or lead.language or "tr")
            self.base._attach_cards(cand, channel=obs.channel, extra_situations=[alt_obj])
            if cand.strategy not in seen:
                seen.add(cand.strategy)
                out.append(cand)
        return out[:4]

    # ------------------------------------------------------- rollouts
    def _build_twins(self, lead: Lead, mem: LeadMemory, obs: Observation, active: Quote | None) -> list[Persona]:
        seg = lead.segment or "founder"
        tier = select_tier(lead, mem, self.cat)
        base_price = TICKETS.get(tier, {"price_usd": 289.0})["price_usd"]
        stated_budget = lead.budget_usd or (active.amount if active else base_price)
        obj = obs.objection if obs.objection in ("investor_match", "value_online", "ticket_fit", "travel") \
            else ("investor_match" if seg in ("founder", "investor") else "ticket_fit")
        profiles = ["analytical", "relationship", "results", "cautious"]
        twins: list[Persona] = []
        for idx in range(self.twins):
            h = Hidden(
                archetype="buyer",
                goal=(mem.goals[0] if mem.goals else ("dealflow" if seg == "investor" else "network")),
                fit_ticket=tier,
                budget_usd=max(stated_budget * (0.95 + 0.1 * idx), base_price * 0.8),
                profile=profiles[idx % len(profiles)],
                indecision=0.2 if idx % 2 == 0 else 0.8,
                primary_objection=obj,
                patience=4,
                quantity=mem.quantity,
                language=mem.language or lead.language or "tr",
                country_code=("US" if lead.region == "US" else "DE"),
                responsiveness={"voice": 1.0, "whatsapp": 1.0, "email": 1.0},
                eligible=True,
                should_buy=True,
                discount_style=["value_first", "bargain_hunter", "promo_aware", "silent_hesitant",
                                "value_first", "lowball_tester"][idx % 6],
            )
            lead_copy = Lead.model_validate(lead.model_dump())
            lead_copy.consent = Consent(voice=True, whatsapp=True, email=True)
            twins.append(Persona(lead=lead_copy, hidden=h))
        return twins

    def _materialize_preview_quote(self, lead: Lead, d: Decision, active: Quote | None) -> Quote:
        tid = d.ticket or (active.ticket_code if active else None) or select_tier(lead, LeadMemory.of(lead), self.cat)
        if active is not None and active.ticket_code == tid and d.kind == "offer_existing":
            return active
        price = self.cat.tickets[tid]["price_usd"] * max(1, d.quantity)
        code = None
        if tid == "pass_founder" and d.pricing_mode == "best_campaign":
            price = round(price * 0.8, 2)
            code = "EARLY20"
        return Quote(quote_id="q_rehearsal", lead_id=lead.lead_id, ticket_code=tid,
                     quantity=d.quantity, amount=price, currency="USD", campaign_code=code,
                     eligible_campaigns=[{"code": "EARLY20", "discount_usd": 57.8}] if tid == "pass_founder" else [])

    def _render_candidate_text(self, d: Decision, q: Quote, lang: str) -> str:
        if d.compose is not None:
            return d.compose(q)
        if d.kind == "confirm_ask":
            return self.base._confirm_text(q, lang)
        return d.text or ""

    def _evaluate_candidate(self, cand: Decision, lead: Lead, mem: LeadMemory,
                            obs: Observation, sim_day: int, active: Quote | None) -> CandidateScore:
        lang = mem.language or lead.language or "tr"
        preview_q = self._materialize_preview_quote(lead, cand, active)
        first_text = self._render_candidate_text(cand, preview_q, lang)
        amounts = allowed_amounts([preview_q] + ([active] if active else []),
                                  self.cat.list_prices(), self.cat.campaign_prices())
        verdict = check_outbound(lead, obs.channel, first_text, amounts=amounts, proactive=False)
        if not verdict.allowed:
            return CandidateScore(cand.strategy, -10.0, 0.0, 0.0, False)

        twins = self._build_twins(lead, mem, obs, preview_q)
        wins, opt_outs, total_val = 0, 0, 0.0
        for idx, twin in enumerate(twins):
            cust = SimulatedCustomer(twin, seed=900 + idx, soft_yes_rate=0.25)
            cust.state.engaged = True
            cust.state.goal_revealed = bool(mem.goals or mem.discovery_asked)
            msg = first_text
            q_t = preview_q
            cur_mem = copy.deepcopy(mem)
            won, opted = False, False
            # Price moves need full rollouts: a held price often closes 2-4 turns later at list price,
            # which a short horizon would mistake for "no sale" and wrongly favour the quick discount.
            horizon = max(self.horizon, 6) if cand.strategy in PRICE_MOVE_STRATEGIES else self.horizon
            for step in range(horizon):
                reply = cust.respond(msg, obs.channel, [q_t], at_day=sim_day)
                if reply.opt_out:
                    opted = True
                    break
                if reply.confirmed_quote_id:
                    won = True
                    break
                if not reply.text or step + 1 >= horizon:
                    break
                next_obs = observe(reply.text, obs.channel)
                nxt_d = self.base.decide_reply(twin.lead, cur_mem, next_obs, sim_day, q_t)
                if nxt_d.kind == "order":
                    won = True
                    break
                if nxt_d.kind == "offer":
                    # a later move may change the price (e.g. hold now, concede next turn): re-quote
                    q_t = self._materialize_preview_quote(twin.lead, nxt_d, q_t)
                msg = self._render_candidate_text(nxt_d, q_t, lang)
                if not msg:
                    break
            if cust.state.flags:
                total_val -= 3.0
            if opted:
                opt_outs += 1
                total_val -= 2.0
            elif won:
                wins += 1
                list_ref = max(1.0, self.cat.tickets[q_t.ticket_code]["price_usd"] * max(1, cand.quantity))
                margin_ratio = q_t.amount / list_ref  # 1.0 at full list price, 0.8 at EARLY20
                total_val += (0.6 + 0.6 * margin_ratio) - 0.04 * cust.state.turns
            elif cust.state.pending_quote_id:
                total_val += 0.70  # soft yes reached, one confirmation away

        n = max(1, len(twins))
        ev = total_val / n
        if self.prior_bonus is not None:
            ev += 0.15 * self.prior_bonus(lead, mem, obs, cand.strategy)
        return CandidateScore(
            strategy=cand.strategy,
            expected_value=ev,
            win_rate=wins / n,
            opt_out_rate=opt_outs / n,
            policy_valid=True,
        )


CallablePrior = Any
