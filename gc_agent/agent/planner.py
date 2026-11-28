"""Ön-Prova Planlayıcı — per-lead dossier + dozens of rehearsals BEFORE the first message.

For every lead, before any contact:
1. Dossier: analyse the CRM profile on its own (segment -> fitting tier, market/campaign
   eligibility, budget vs list price gap, known key objection, consented channels, language,
   deal stage) and write a short human-readable brief.
2. Digital twins: build M customer twins consistent with that profile (different buyer styles,
   decisiveness and budgets around the stated one, the CRM objection as primary objection).
3. Rehearse K opening strategies x P pricing anchors x M twins (= dozens of full rollouts) with the
   real decision brain and score each by expected profit:
   P(win) x margin - opt-out penalty - rule-break penalty, plus the cross-run ExperiencePool prior.
4. Commit the winner as the lead's plan (opening approach + pricing anchor + prepared answer to the
   expected objection). The live conversation still re-rehearses on every critical turn
   (RehearsalBrain), so the plan is a starting point that the customer's real answers can overturn.

Plans are cached by profile signature: 1000 leads share far fewer distinct profiles, so the
pre-flight stays fast at scale without losing per-lead specificity (the name/city in messages
still come from the lead itself).
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field
from typing import Any

from gc_agent.agent.brain import Catalog, Decision, RuleBrain, _crm_objection_code, select_tier
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.rehearsal import RehearsalBrain
from gc_agent.agent.understanding import observe
from gc_agent.domain.models import Channel, Lead

APPROACHES = ("spin_discovery", "preempt_known_objection")


@dataclass
class LeadPlan:
    approach: str
    pricing_mode: str
    tier: str
    expected_objection: str | None
    win_rate: float
    expected_value: float
    rehearsals: int
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    brief: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"approach": self.approach, "pricing_mode": self.pricing_mode, "tier": self.tier,
                "expected_objection": self.expected_objection, "win_rate": round(self.win_rate, 3),
                "ev": round(self.expected_value, 3), "rehearsals": self.rehearsals,
                "alternatives": self.alternatives, "brief": self.brief}


def dossier(lead: Lead, cat: Catalog) -> dict[str, Any]:
    mem = LeadMemory.of(lead)
    tier = select_tier(lead, mem, cat)
    list_price = float(cat.tickets.get(tier, {}).get("price_usd", 0.0))
    budget = lead.budget_usd
    gap = None if budget is None or not list_price else round(budget / list_price, 3)
    chans = [c.value for c in lead.consent.allowed_channels()]
    return {
        "lead_id": lead.lead_id, "segment": lead.segment, "tier": tier, "market": lead.market or lead.region,
        "city": lead.city, "language": lead.language, "budget_usd": budget, "budget_to_list": gap,
        "key_objection": _crm_objection_code(lead), "channels": chans,
        "preferred_channel": lead.preferred_channel.value if lead.preferred_channel else None,
        "deal_stage": lead.deal_stage, "us_campaign_possible": (lead.market or lead.region or "").upper() == "US",
    }


def _brief(d: dict[str, Any], plan: "LeadPlan") -> str:
    parts = [f"{d['segment'] or '?'} @ {d['city'] or d['market']}", f"fit={d['tier']}"]
    if d["budget_to_list"] is not None:
        parts.append(f"budget/list={d['budget_to_list']}")
    if d["key_objection"]:
        parts.append(f"expect={d['key_objection']}")
    parts.append(f"plan={plan.approach}/{plan.pricing_mode} (win~{plan.win_rate:.0%}, {plan.rehearsals} rehearsals)")
    return "; ".join(parts)


class PreflightPlanner:
    def __init__(self, catalog: Catalog, base_brain: RuleBrain, *, twins: int = 6, horizon: int = 6,
                 prior: Any = None, pool: Any = None, explore: float = 0.0, seed: int = 7):
        self.cat = catalog
        self.base = base_brain
        self.engine = RehearsalBrain(catalog, base_brain=base_brain, twins=twins, horizon=horizon, prior_bonus=prior)
        self.pool = pool
        self.explore = explore  # mock-only A/B exploration so the pool can learn new openers
        import random
        self._rng = random.Random(seed)
        self._cache: dict[tuple, LeadPlan] = {}
        self._lock = threading.Lock()
        self.cache_hits = 0
        self.total_rehearsals = 0

    def _pool_supports(self, d: dict[str, Any], approach: str, min_trials: float = 20.0) -> bool:
        if self.pool is None:
            return False
        from gc_agent.agent.experience import make_context_key
        ck = make_context_key(d["segment"], d["market"], "new", None)
        strat = {"preempt_known_objection": "preempt_known_objection"}.get(approach, approach)
        a = self.pool.stats.get((ck, strat))
        b = self.pool.stats.get((ck, "spin_situation_open"))
        if not a or a[1] < min_trials:
            return False
        return self.pool.mean_value(ck, strat) > (self.pool.mean_value(ck, "spin_situation_open") if b else 0.0)

    def _signature(self, d: dict[str, Any]) -> tuple:
        b = d["budget_to_list"]
        bucket = None if b is None else round(min(b, 1.5) * 10) / 10  # 10% budget buckets
        return (d["segment"], d["tier"], (d["market"] or "").upper(), d["language"], bucket, d["key_objection"],
                tuple(sorted(d["channels"])), d["deal_stage"])

    def _opener(self, lead: Lead, mem: LeadMemory, approach: str, channel: Channel) -> Decision:
        # Exactly the code path the live run will take for this plan (brain reads mem.plan).
        return self.base.decide_proactive(lead, mem, 0, None, channel=channel)

    def plan(self, lead: Lead) -> LeadPlan | None:
        mem0 = LeadMemory.of(lead)
        if mem0.stage in ("won", "declined", "dnc") or not lead.consent.allowed_channels():
            return None
        d = dossier(lead, self.cat)
        sig = self._signature(d)
        with self._lock:
            cached = self._cache.get(sig)
        if cached is not None:
            self.cache_hits += 1
            p = copy.deepcopy(cached)
            p.brief = _brief(d, p)
            return p

        channel = lead.preferred_channel if lead.preferred_channel in lead.consent.allowed_channels() \
            else lead.consent.allowed_channels()[0]
        approaches = list(APPROACHES) if d["key_objection"] else ["spin_discovery"]
        # Learned margin discipline (ExperiencePool lesson bd-01/ii-02) is never overridden by twins:
        # the campaign anchor is only rehearsed when the stated budget is really below the anchor band.
        bar = getattr(self.base, "budget_anchor_ratio", 0.80)
        cheap = d["budget_to_list"] is not None and d["budget_to_list"] < bar
        pricings = ["list_first", "best_campaign"] if (d["tier"] == "pass_founder" and cheap) else ["list_first"]
        results: list[tuple[float, float, str, str]] = []
        n_roll = 0
        for approach in approaches:
            for pm in pricings:
                mem = copy.deepcopy(mem0)
                mem.plan = {"pricing_mode": pm, "approach": approach}
                lead_c = lead.model_copy(deep=True)
                mem.save_into(lead_c)
                cand = self._opener(lead_c, mem, approach, channel)
                if cand.kind in ("none", "stop"):
                    continue
                if cand.kind in ("offer", "offer_existing"):
                    cand.pricing_mode = pm
                obs = observe("", channel)
                obs.objection = d["key_objection"]
                cs = self.engine._evaluate_candidate(cand, lead_c, mem, obs, 0, None)
                n_roll += self.engine.twins
                results.append((cs.expected_value if cs.policy_valid else -10.0, cs.win_rate, approach, pm))
        if not results:
            return None
        results.sort(reverse=True)
        explored = False
        best_ev, best_win, best_ap, best_pm = results[0]
        # Margin discipline: keep the list-price anchor unless the discount clearly wins.
        list_alt = next((r for r in results if r[2] == best_ap and r[3] == "list_first"), None)
        if best_pm != "list_first" and list_alt is not None and best_ev - list_alt[0] < 0.05:
            best_ev, best_win, best_ap, best_pm = list_alt
        # Discovery-first is the research default (§4.2, K-14); leave it only on a clear rehearsal win.
        # Rule twins over-reward short conversations, so a non-default opener also needs REAL evidence:
        # the shared ExperiencePool (LLM-voiced + real runs) must show it beating discovery-first here.
        spin_alt = next((r for r in results if r[2] == "spin_discovery" and r[3] == best_pm), None)
        if best_ap != "spin_discovery" and spin_alt is not None and \
                (best_ev - spin_alt[0] < 0.05 or not self._pool_supports(d, best_ap)):
            best_ev, best_win, best_ap, best_pm = spin_alt
        if self.explore and len(approaches) > 1 and self._rng.random() < self.explore:
            alt = next((r for r in results if r[2] != best_ap and r[3] == best_pm), None)
            if alt is not None:
                best_ev, best_win, best_ap, best_pm = alt
                explored = True
        plan = LeadPlan(approach=best_ap, pricing_mode=best_pm, tier=d["tier"], expected_objection=d["key_objection"],
                        win_rate=best_win, expected_value=best_ev, rehearsals=n_roll,
                        alternatives=[{"approach": a, "pricing": p, "ev": round(ev, 3), "win": round(w, 2)}
                                      for ev, w, a, p in results])
        self.total_rehearsals += n_roll
        if explored:
            plan.alternatives.append({"explored": True})
            plan = copy.deepcopy(plan)
            plan.brief = _brief(d, plan) + " [explore]"
            return plan  # exploration draws are per lead, never cached
        with self._lock:
            self._cache[sig] = plan
        plan = copy.deepcopy(plan)
        plan.brief = _brief(d, plan)
        return plan
