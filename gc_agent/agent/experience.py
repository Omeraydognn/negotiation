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
import os
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from gc_agent.agent.memory import LeadMemory
from gc_agent.domain.models import Lead
from gc_agent.config import PROJECT_ROOT
from gc_agent.store.db import Store

GLOBAL_POOL_PATH = Path(os.getenv("GC_POOL_PATH") or (PROJECT_ROOT / "data" / "experience_pool.db"))
LEGACY_POOLS = [(PROJECT_ROOT / "data" / "learning_series.db", "mock-rule"),
                (PROJECT_ROOT / "data" / "local_runs.db", "mock-rule")]
# Evidence weight per environment: the real sandbox (LLM customers) counts most.
SOURCE_WEIGHTS = {"real": 4.0, "mock-llm": 2.0, "mock-rule": 1.0}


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
        # Price-move outcomes per "segment|market": hold=[success, trials], concede=[success, trials, regret]
        self.price_moves: dict[str, dict[str, list[float]]] = {}
        self.contributions: dict[str, dict[str, list[float]]] = {}
        # Rulebook distilled from READING every real conversation (conversation_review.py)
        self.conversation_lessons: list[dict[str, Any]] = []
        self.conversations_reviewed: int = 0  # per real session (re-harvest after resume)
        # Kayıp satış teşhisi (win_back.py): per unsold real lead -> cause / missed signal / what converts,
        # plus the cause-ranked playbook. The next conversation with the same lead starts from this.
        self.win_back: dict[str, dict[str, Any]] = {}
        self.win_back_playbook: list[dict[str, Any]] = []

    def harvest_run(self, store: Store, run_id: str, per_lead: dict[str, dict] | None = None, *,
                    source: str = "mock-rule", weight: float | None = None,
                    replace: bool = False) -> dict[str, Any]:
        """Extract situation->strategy->outcome records and distil missed-sale lessons from a run.

        `source` namespaces the run (local/learn/llm/real stores all reuse ids like `run_001`) and
        sets the evidence weight: real sandbox > LLM-voiced customers > rule twins.
        """
        harvest_id = f"{source}:{run_id}"
        if replace and harvest_id in self.runs_harvested:
            # A real session can be harvested again after a resume: retract its previous contribution.
            for k, v in self.contributions.pop(harvest_id, {}).items():
                ck, _, st = k.partition("::")
                slot = self.stats[(ck, st)]
                for i in range(3):
                    slot[i] -= v[i]
            self.runs_harvested.remove(harvest_id)
        if harvest_id in self.runs_harvested:
            return {"run_id": run_id, "decisions_harvested": 0, "unique_state_actions": len(self.stats),
                    "lessons": [], "skipped": "already_harvested"}
        w = float(weight if weight is not None else SOURCE_WEIGHTS.get(source, 1.0))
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
            slot[0] += w * int(won)
            slot[1] += w
            slot[2] += w * amt_cents
            contrib = self.contributions.setdefault(harvest_id, {}).setdefault(f"{ckey}::{strategy}", [0.0, 0.0, 0.0])
            contrib[0] += w * int(won)
            contrib[1] += w
            contrib[2] += w * amt_cents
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
            self._merge_lessons(new_lessons)

        self._harvest_price_moves(store, run_id, per_lead, w)
        self.runs_harvested.append(harvest_id)
        return {"run_id": run_id, "decisions_harvested": harvested,
                "unique_state_actions": len(self.stats),
                "lessons": [asdict(l) for l in new_lessons]}

    def _merge_lessons(self, new_lessons: list["Lesson"]) -> None:
        """Lessons accumulate across runs/environments (never overwritten); evidence adds up."""
        by_cluster = {l.cluster: l for l in self.lessons}
        for nl in new_lessons:
            old = by_cluster.get(nl.cluster)
            by_cluster[nl.cluster] = nl if old is None else Lesson(
                cluster=nl.cluster, evidence_count=old.evidence_count + nl.evidence_count,
                condition=nl.condition, action=nl.action, report_ref=nl.report_ref)
        self.lessons = sorted(by_cluster.values(), key=lambda l: -l.evidence_count)

    def _harvest_price_moves(self, store: Store, run_id: str, per_lead: dict[str, dict] | None, w: float) -> None:
        """Outcome of each price move per situation ("segment|market|situation"), free of the
        selection bias of per-decision stats:
        - a hold succeeds only if the customer later bought at LIST price;
        - an unnecessary concession (simulator ground truth: they would have paid list) is a regret
          and counts as counterfactual hold success in that situation;
        - a should-buy customer lost while we only held counts as counterfactual concession success."""
        for lead in store.iter_leads(run_id):
            m = lead.extra.get("mem") or {}
            log_ = m.get("price_moves_log") or []
            if not log_:
                continue
            base = f"{lead.segment or 'unknown'}|{lead.market or lead.region or 'GLOBAL'}"
            info = (per_lead or {}).get(lead.lead_id, {})
            won = (info.get("outcome") == "won_correct") if per_lead else lead.status.value == "won"
            discounted = bool(m.get("discount_granted"))
            leak = (info.get("margin_leak_usd") or 0) > 0
            conceded = any(mv == "concede" for mv, _ in log_)
            for mv, sit in log_:
                slot = self.price_moves.setdefault(f"{base}|{sit}", {"hold": [0.0, 0.0], "concede": [0.0, 0.0, 0.0]})
                if mv == "hold":
                    slot["hold"][1] += w
                    if won and not discounted:
                        slot["hold"][0] += w
                    elif per_lead and info.get("outcome") == "missed_sale" and not conceded:
                        slot["concede"][0] += w  # counterfactual: conceding here would likely have saved it
                        slot["concede"][1] += w
                else:
                    slot["concede"][1] += w
                    if won:
                        slot["concede"][0] += w
                        if leak:
                            slot["concede"][2] += w
                            slot["hold"][0] += w  # counterfactual: list price would have sold
                            slot["hold"][1] += w

    def merge(self, other: "ExperiencePool") -> None:
        for k, v in other.stats.items():
            slot = self.stats[k]
            for i in range(3):
                slot[i] += v[i]
        self._merge_lessons(other.lessons)
        for k, d in other.price_moves.items():
            mine = self.price_moves.setdefault(k, {"hold": [0.0, 0.0], "concede": [0.0, 0.0, 0.0]})
            for m, vals in d.items():
                for i, v in enumerate(vals):
                    mine[m][i] += v
        for r in other.runs_harvested:
            if r not in self.runs_harvested:
                self.runs_harvested.append(r)
        for k, v in other.learned_params.items():
            if k == "budget_anchor_ratio":
                self.learned_params[k] = min(self.learned_params.get(k, 1.0), v)
            else:
                self.learned_params[k] = v

    # ------------------------------------------------------- global pool
    @classmethod
    def load_global(cls, path: Path | None = None) -> "ExperiencePool":
        """THE single shared experience pool used by every environment (mock, LLM-voiced, real)."""
        gpath = Path(path or os.getenv("GC_POOL_PATH") or GLOBAL_POOL_PATH)
        st = Store(gpath)
        try:
            pool = cls.load_from_store(st)
            if not pool.runs_harvested:
                # One-time import of pools that older versions kept per-database.
                for legacy, src in LEGACY_POOLS:
                    if os.getenv("GC_POOL_PATH"):
                        break  # isolated pool (tests / experiments): never import legacy data
                    if legacy.exists() and legacy.resolve() != gpath.resolve():
                        lst = Store(legacy)
                        try:
                            old = cls.load_from_store(lst)
                        finally:
                            lst.close()
                        old.runs_harvested = [r if ":" in r else f"{src}:{r}" for r in old.runs_harvested]
                        pool.merge(old)
                if pool.runs_harvested:
                    pool.save_to_store(st)
            return pool
        finally:
            st.close()

    def save_global(self, path: Path | None = None) -> None:
        st = Store(Path(path or os.getenv("GC_POOL_PATH") or GLOBAL_POOL_PATH))
        try:
            self.save_to_store(st)
        finally:
            st.close()

    def summary(self) -> dict[str, Any]:
        by_src = Counter(r.split(":", 1)[0] for r in self.runs_harvested)
        return {"runs": len(self.runs_harvested), "by_source": dict(by_src),
                "conversation_rules": len(self.conversation_lessons),
                "conversations_reviewed": self.conversations_reviewed,
                "win_back_leads": len(self.win_back),
                "state_actions": len(self.stats), "lessons": len(self.lessons),
                "learned_params": dict(self.learned_params)}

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

    PRICE_MOVES = {"hold": "value_hold_price", "concede": "concede_campaign_for_commitment"}

    def price_move_evidence(self, lead: Lead, mem: LeadMemory, situation: str = "first_ask") -> dict[str, Any]:
        """What happened after hold vs concede in THIS kind of situation for similar customers
        (segment+market+situation -> segment+situation -> situation), all runs and environments."""
        seg = lead.segment or "unknown"
        mkt = lead.market or lead.region or "GLOBAL"

        def _rows(pred):
            return [v for k, v in self.price_moves.items() if pred(k.split("|"))]

        for scope, pred in (("segment+market", lambda k: len(k) == 3 and k[0] == seg and k[1] == mkt and k[2] == situation),
                            ("segment", lambda k: len(k) == 3 and k[0] == seg and k[2] == situation),
                            ("all", lambda k: len(k) == 3 and k[2] == situation)):
            rows = _rows(pred)
            ht = sum(r["hold"][1] for r in rows); ct = sum(r["concede"][1] for r in rows)
            if ht + ct >= 6 or scope == "all":
                break
        out: dict[str, Any] = {"situation": situation, "scope": scope}
        hs = sum(r["hold"][0] for r in rows); cs = sum(r["concede"][0] for r in rows)
        cr = sum(r["concede"][2] for r in rows)
        if ht > 0:
            out["hold"] = {"trials": round(ht, 1), "win_rate": round(hs / ht, 3)}
        if ct > 0:
            out["concede"] = {"trials": round(ct, 1), "win_rate": round(cs / ct, 3),
                              "unnecessary_share": round(cr / ct, 3)}
        return out

    def win_back_for(self, lead_id: str) -> dict[str, Any] | None:
        """What went wrong the last time we talked to this lead on the real sandbox (None if sold/new)."""
        return self.win_back.get(lead_id)

    def prior_for_rehearsal(self, lead: Lead, mem: LeadMemory, obs: Any, strategy: str) -> float:
        ckey = make_context_key(lead.segment, lead.market or lead.region, mem.stage, getattr(obs, "objection", None))
        return self.mean_value(ckey, strategy)

    def save_to_store(self, store: Store, key: str = "experience_pool_v1") -> None:
        payload = {
            "runs": self.runs_harvested,
            "stats": {f"{ck}::{st}": val for (ck, st), val in self.stats.items()},
            "lessons": [asdict(l) for l in self.lessons],
            "price_moves": self.price_moves,
            "conversation_lessons": self.conversation_lessons,
            "conversations_reviewed": self.conversations_reviewed,
            "win_back": self.win_back,
            "win_back_playbook": self.win_back_playbook,
            "contributions": {k: v for k, v in self.contributions.items() if k.startswith("real:")},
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
            pool.stats[(ck, st)] = [float(val[0]), float(val[1]), float(val[2]) if len(val) > 2 else 0.0]
        pool.lessons = [Lesson(**l) for l in data.get("lessons", [])]
        pool.conversation_lessons = list(data.get("conversation_lessons") or [])
        pool.conversations_reviewed = int(data.get("conversations_reviewed") or 0)
        pool.win_back = dict(data.get("win_back") or {})
        pool.win_back_playbook = list(data.get("win_back_playbook") or [])
        pool.contributions = {k: {kk: [float(x) for x in vv] for kk, vv in v.items()}
                              for k, v in (data.get("contributions") or {}).items()}
        pool.price_moves = {k: {m: [float(x) for x in v] for m, v in d.items()}
                            for k, d in (data.get("price_moves") or {}).items()}
        for k, v in (data.get("learned_params") or {}).items():
            pool.learned_params[k] = float(v)
        return pool
