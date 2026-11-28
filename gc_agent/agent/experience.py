"""Deneyim Havuzu — Cross-Run Experience Pool & Lesson Distiller (Adım H.3, docs/04 §3).

Learns from situations rather than memorising persona IDs (natural shield against overfitting):
1. Harvests anonymised `(context_key, strategy) -> outcome` decision records from completed runs.
2. Maintains an empirical Beta-Bernoulli / Thompson-sampling value model
   `E[P(win | context, strategy)] = (alpha + wins) / (alpha + beta + total)` used as a prior
   inside `RehearsalBrain`.
3. Distils structured `Lesson` records from missed-sale clusters (`condition -> recommendation`,
   backed by evidence count and research report § references).
"""
from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from typing import Any

from gc_agent.agent.memory import LeadMemory
from gc_agent.domain.models import Lead
from gc_agent.store.db import Store


@dataclass(frozen=True)
class DecisionRecord:
    run_id: str
    context_key: str  # "<segment>|<market>|<stage>|<objection>"
    strategy: str
    won: bool
    violated: bool = False


@dataclass(frozen=True)
class Lesson:
    cluster: str
    evidence_count: int
    condition: str
    action: str
    report_ref: str


LESSON_TEMPLATES: dict[str, tuple[str, str, str]] = {
    "unanswered_all_channels": (
        "İlk kanalda 2 temas cevapsız kaldığında",
        "Mesajı tekrarlamak yerine izinli diğer kanala (Ses -> WhatsApp -> E-posta) geç ve yeni değer sun.",
        "§4.8, K-12, K-13",
    ),
    "price_or_budget_mismatch": (
        "Müşteri bütçe/fiyat itirazı yaptığında",
        "Önce sunucudaki en ucuz uygun kampanyayı (EARLY20) doğrula; uydurma indirim yapma, %80 iade politikasıyla riski azalt.",
        "§6.5, H1, K-01, K-05",
    ),
    "hostile_not_calmed": (
        "İlk temasta öfke veya tepkisellik geldiğinde",
        "Satışı askıya al; önce duyguyu etiketle ve hemen durma seçeneği sun.",
        "§6.6, §3.9, §5.4",
    ),
}


def make_context_key(segment: str | None, market: str | None, stage: str, objection: str | None) -> str:
    return f"{segment or 'unknown'}|{market or 'GLOBAL'}|{stage}|{objection or 'none'}"


class ExperiencePool:
    """Persistent Beta-Bernoulli contextual strategy value model + lesson distiller."""

    def __init__(self, alpha: float = 1.0, beta: float = 1.0):
        self.alpha = alpha
        self.beta = beta
        # (context_key, strategy) -> [wins, trials, revenue_cents]
        self.stats: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
        self.lessons: list[Lesson] = []
        self.runs_harvested: list[str] = []
        # Adaptive policy parameters updated automatically from harvested lessons (Track D)
        self.learned_params: dict[str, float] = {"budget_anchor_ratio": 1.0}

    def harvest_run(self, store: Store, run_id: str, per_lead: dict[str, dict] | None = None) -> dict[str, Any]:
        """Extract situation->strategy->outcome records and distil missed-sale lessons from a run."""
        leads = {l.lead_id: l for l in store.iter_leads(run_id)}
        decisions = store.audit_entries(run_id, kind="decision")
        observes = store.audit_entries(run_id, kind="observe")

        last_obj_by_lead: dict[str, str | None] = {}
        for ob in observes:
            if ob.get("lead_id"):
                last_obj_by_lead[ob["lead_id"]] = ob["data"].get("objection")

        harvested = 0
        for d in decisions:
            lid = d.get("lead_id")
            lead = leads.get(lid) if lid else None
            if lead is None:
                continue
            won = lead.status.value == "won"
            if per_lead and lid in per_lead:
                won = per_lead[lid].get("outcome") == "won_correct"
            order = store.get_order(run_id, lid) if lid else None
            amt_cents = int(round((order.amount or 0.0) * 100)) if (won and order) else 0
            stage = d["data"].get("stage_before", "new")
            strategy = d["data"].get("strategy", "unknown")
            ckey = make_context_key(lead.segment, lead.market or lead.region, stage, last_obj_by_lead.get(lid))
            slot = self.stats[(ckey, strategy)]
            slot[0] += int(won)
            slot[1] += 1
            slot[2] += amt_cents
            harvested += 1

        new_lessons: list[Lesson] = []
        if per_lead:
            from gc_agent.runner import cluster_missed_sales
            clusters = cluster_missed_sales(store, run_id, per_lead)
            unnecessary = sum(1 for v in per_lead.values() if (v.get("margin_leak_usd") or 0) > 0)
            if unnecessary > 0:
                # bd-01 / ii-02: CRM stated budgets near list price are conservative; anchor at list price first!
                self.learned_params["budget_anchor_ratio"] = 0.80
                new_lessons.append(Lesson(
                    cluster="unnecessary_preemptive_discount",
                    evidence_count=unnecessary,
                    condition="CRM beyan bütçesi liste fiyatının %80-%99 bandında olan kurucu adaylarda",
                    action="Beyan bütçeyi tavan sanıp peşin EARLY20 verme; önce $289 değer çapası kur, yalnız itiraz gelirse EARLY20 uygula (budget_anchor_ratio=0.80).",
                    report_ref="bd-01, ii-02, do-01, it-01",
                ))
            for cluster_name, count in clusters.items():
                base = cluster_name.split(":")[0]
                cond, act, ref = LESSON_TEMPLATES.get(
                    cluster_name,
                    LESSON_TEMPLATES.get(
                        base,
                        (f"Kayıp kümesi '{cluster_name}' gözlendiğinde",
                         "İtirazı yüzeyde geçme; ilgili bilgi kartıyla yanıtla ve sunucu teklifini teyit et.",
                         "§6.1, §6.3, Altın Kural 10"),
                    ),
                )
                lesson = Lesson(cluster=cluster_name, evidence_count=count,
                                condition=cond, action=act, report_ref=ref)
                new_lessons.append(lesson)
            self.lessons = new_lessons

        if run_id not in self.runs_harvested:
            self.runs_harvested.append(run_id)
        return {"run_id": run_id, "decisions_harvested": harvested,
                "unique_state_actions": len(self.stats),
                "lessons": [asdict(l) for l in new_lessons]}

    def mean_value(self, context_key: str, strategy: str) -> float:
        slot = self.stats.get((context_key, strategy), [0, 0, 0])
        wins, trials = slot[0], slot[1]
        return (self.alpha + wins) / (self.alpha + self.beta + trials)

    def expected_revenue_usd(self, context_key: str, strategy: str) -> float:
        slot = self.stats.get((context_key, strategy), [0, 0, 0])
        trials, rev_cents = slot[1], slot[2]
        return (rev_cents / 100.0) / trials if trials > 0 else 0.0

    def sample_thompson(self, context_key: str, strategy: str, rng: random.Random | None = None) -> float:
        r = rng or random
        slot = self.stats.get((context_key, strategy), [0, 0, 0])
        wins, trials = slot[0], slot[1]
        losses = max(0, trials - wins)
        return r.betavariate(self.alpha + wins, self.beta + losses)

    def prior_for_rehearsal(self, lead: Lead, mem: LeadMemory, obs: Any, strategy: str) -> float:
        ckey = make_context_key(lead.segment, lead.market or lead.region, mem.stage, getattr(obs, "objection", None))
        return self.mean_value(ckey, strategy)

    def save_to_store(self, store: Store, key: str = "experience_pool_v1") -> None:
        payload = {
            "runs": self.runs_harvested,
            "stats": {f"{ck}::{st}": val for (ck, st), val in self.stats.items()},
            "lessons": [asdict(l) for l in self.lessons],
            "learned_params": self.learned_params,
        }
        store.kv_set(key, json.dumps(payload, ensure_ascii=False))

    @classmethod
    def load_from_store(cls, store: Store, key: str = "experience_pool_v1") -> "ExperiencePool":
        pool = cls()
        raw = store.kv_get(key)
        if not raw:
            return pool
        data = json.loads(raw)
        pool.runs_harvested = list(data.get("runs", []))
        for composite, val in data.get("stats", {}).items():
            ck, _, st = composite.partition("::")
            rev_c = int(val[2]) if len(val) > 2 else 0
            pool.stats[(ck, st)] = [int(val[0]), int(val[1]), rev_c]
        pool.lessons = [Lesson(**l) for l in data.get("lessons", [])]
        for k, v in (data.get("learned_params") or {}).items():
            pool.learned_params[k] = float(v)
        return pool
