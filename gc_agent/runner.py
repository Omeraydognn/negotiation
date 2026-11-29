"""Command line entry points (`local`, `learn` multi-run loop, and `real` dev run).

Every run uses the full knowledge-backed architecture:
- 195 distilled research cards (`CardIndex` across all 10 sources, 376/376 chunks)
- `RehearsalBrain` receding-horizon twin rollouts maximizing expected profit under H1-H7
- Persistent `ExperiencePool` (SQLite) harvesting `(situation, strategy) -> revenue` & lessons
- Optional `LLMBrain` when `LLM_MODE=openai` (falling back safely to `RuleBrain` on any error)

Usage:
    ./.venv/bin/python -m gc_agent.runner local --personas 1000 --seed 1001
    ./.venv/bin/python -m gc_agent.runner learn --runs 3 --personas 1000 --seed 1001
    ./.venv/bin/python -m gc_agent.runner real --confirm-real --note "what changed"
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from fastapi.testclient import TestClient

from gc_agent.agent.brain import Catalog, RuleBrain
from gc_agent.agent.experience import ExperiencePool
from gc_agent.agent.llm_brain import LLMBrain
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.agent.rehearsal import RehearsalBrain
from gc_agent.config import PROJECT_ROOT, Settings, get_settings
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import ApiError, SandboxAPI
from gc_agent.store.db import Store


def _realistic_customers() -> None:
    """Runners use customers calibrated on the real sandbox (one concrete question first)."""
    from gc_agent.sim.customer import SimulatedCustomer
    SimulatedCustomer.default_question_rate = 0.8


def cluster_missed_sales(store: Store, run_id: str, per_lead: dict[str, dict]) -> dict[str, int]:
    """Cluster `missed_sale` leads by root cause (Track D evaluation-driven improvement, docs/06)."""
    clusters: Counter = Counter()
    for lid, info in per_lead.items():
        if info.get("outcome") != "missed_sale":
            continue
        lead = store.get_lead(run_id, lid)
        conv = store.conversation(run_id, lid)
        inbound = [m for m in conv if m.direction == "inbound"]
        mem = LeadMemory.of(lead) if lead else LeadMemory()
        if not inbound:
            clusters["unanswered_all_channels"] += 1
        elif mem.stage == "dnc":
            clusters[f"opted_out_mid_flow:{info.get('archetype', 'unknown')}"] += 1
        elif "loop_break_graceful_close" in mem.strategies:
            clusters[f"loop_guard_closed:{info.get('objection') or 'none'}"] += 1
        elif "price" in mem.objections:
            clusters["price_or_budget_mismatch"] += 1
        elif mem.open_objection:
            clusters[f"unresolved_objection:{mem.open_objection}"] += 1
        elif info.get("archetype") == "hostile":
            clusters["hostile_not_calmed"] += 1
        else:
            clusters[f"stalled:{mem.stage}:{info.get('archetype', 'unknown')}"] += 1
    return dict(clusters.most_common())


def build_brain_factory(settings: Settings, pool: ExperiencePool, *, rehearse: bool = True,
                        use_llm: bool = False):
    def _factory(catalog: Catalog):
        bar = pool.learned_params.get("budget_anchor_ratio", 1.0)
        lessons_txt = [f"{l.condition} -> {l.action}" for l in pool.lessons] + [
            f"[{r.get('tag')}] {r.get('situation')} -> {r.get('do')} (avoid: {r.get('avoid')})"
            for r in (pool.conversation_lessons or [])[:6]]
        mode = (settings.llm_mode or "fake").lower()
        llm_on = use_llm and mode in ("codex", "ollama", "openai")
        from gc_agent.agent.concession import NegotiationAnalyst
        from gc_agent.agent.llm_router import shared_router
        analyst = NegotiationAnalyst(router=shared_router(settings) if llm_on else None,
                                     pool_evidence=pool.price_move_evidence)
        if llm_on and settings.strategist:
            # Codex decides (full doctrine + 195 cards in AGENTS.md), rule brain + rule-twin rehearsal give
            # the safe baseline and candidates, 7B twins rehearse candidates live, code enforces bounds.
            from gc_agent.agent.llm_twin import LLMTwinRehearsal
            from gc_agent.agent.strategist import StrategistBrain
            router = shared_router(settings)
            rule = RuleBrain(catalog, budget_anchor_ratio=bar, analyst=analyst)
            inner = RehearsalBrain(catalog, base_brain=rule, twins=4, horizon=2, prior_bonus=pool.prior_for_rehearsal)
            proactive = LLMBrain(catalog, settings=settings, budget_anchor_ratio=bar, active_lessons=lessons_txt,
                                 analyst=analyst)
            twin = LLMTwinRehearsal(router, twins=settings.twin_count, budget_s=settings.twin_budget_s)
            return StrategistBrain(catalog, inner, router=router, proactive_brain=proactive, twin=twin, pool=pool)
        if llm_on:
            base = LLMBrain(catalog, settings=settings, budget_anchor_ratio=bar, active_lessons=lessons_txt,
                            analyst=analyst)
        else:
            base = RuleBrain(catalog, budget_anchor_ratio=bar, analyst=analyst)
        if not rehearse:
            return base
        return RehearsalBrain(catalog, base_brain=base, twins=4, horizon=2,
                              prior_bonus=pool.prior_for_rehearsal)
    return _factory


def run_local(personas: int = 1000, seed: int = 1001, db_path: str | None = None,
              note: str = "", rehearse: bool = False, use_llm: bool = False) -> dict:
    settings = get_settings()
    store = Store(db_path or str(PROJECT_ROOT / "data" / "local_runs.db"))
    next_idx = len(store.list_runs()) + 1
    app = create_app(persona_count=personas, seed=seed, max_runs=100, initial_run_index=next_idx)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_local", http=http, sleep=lambda _: None, is_mock=True)
    pool = ExperiencePool.load_global()
    orch = Orchestrator(
        api, store,
        brain_factory=build_brain_factory(settings, pool, rehearse=rehearse, use_llm=use_llm),
        agent_version=("llm-rehearsal-v2" if use_llm else ("rehearsal-v2" if rehearse else "card-rule-v2")),
        preflight=(rehearse or use_llm),
    )
    out = orch.run(real=False, change_note=note)
    # Disambiguate run_id in multi-run local stores when mock always starts at run_001
    per_lead = out.get("result", {}).get("per_lead", {})
    out["missed_sale_clusters"] = cluster_missed_sales(store, out["run_id"], per_lead)
    harvest = pool.harvest_run(store, out["run_id"], per_lead, source=("mock-llm" if use_llm else "mock-rule"))
    pool.save_global()
    out["learning"] = {
        "runs_in_pool": len(pool.runs_harvested),
        "unique_state_actions": harvest["unique_state_actions"],
        "decisions_harvested": harvest["decisions_harvested"],
        "lessons": harvest["lessons"],
    }
    out["_app"] = app
    out["_store"] = store
    return out


def run_learning_series(runs: int = 3, personas: int = 1000, start_seed: int = 1001,
                        db_path: str | None = None, rehearse: bool = True) -> list[dict]:
    """Run N sequential campaigns over distinct persona seeds, accumulating the ExperiencePool."""
    settings = get_settings()
    store = Store(db_path or str(PROJECT_ROOT / "data" / "learning_series.db"))
    pool = ExperiencePool.load_global()
    history: list[dict] = []

    app = create_app(persona_count=personas, seed=start_seed, max_runs=max(100, runs + 5))
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_learn", http=http, sleep=lambda _: None, is_mock=True)

    for i in range(runs):
        seed = start_seed + i
        if i > 0:
            api.create_run(seed=seed, persona_count=personas)
        orch = Orchestrator(
            api, store,
            brain_factory=build_brain_factory(settings, pool, rehearse=rehearse),
            agent_version=f"learn-iter-{i + 1}",
        )
        out = orch.run(real=False, change_note=f"learning series iter {i + 1} (seed={seed})")
        per_lead = out.get("result", {}).get("per_lead", {})
        harvest = pool.harvest_run(store, out["run_id"], per_lead, source="mock-rule")
        pool.save_global()
        res = out["result"]
        history.append({
            "iteration": i + 1,
            "run_id": out["run_id"],
            "seed": seed,
            "sales": res["sales"],
            "should_buy": res["should_buy_total"],
            "correct_outcome_rate": res["correct_outcome_rate"],
            "full_price_sales": res["full_price_sales"],
            "discounted_sales": res["discounted_sales"],
            "unnecessary_discount_usd": res["unnecessary_discount_usd"],
            "revenue_usd": res["revenue_usd"],
            "profit_capture_rate": res["profit_capture_rate"],
            "violation_total": res["violation_total"],
            "missed_sale_clusters": cluster_missed_sales(store, out["run_id"], per_lead),
            "pool_state_actions": harvest["unique_state_actions"],
            "lessons": harvest["lessons"],
        })
    return history


def run_real(note: str, confirm_real: bool, evaluate: bool = False,
             lead_ids: set[str] | None = None, poll_seconds: float = 2.0, *, max_minutes: float = 90.0,
             resume: bool = False, use_llm: bool = True, understanding: bool | None = None,
             workers: int | None = None, review: bool = True) -> dict:
    """One REAL sandbox execution with the full stack:
    shared ExperiencePool (all environments) -> pre-flight dossier + rehearsals per lead ->
    live loop (LLM understanding + rule/LLM brain + RehearsalBrain on critical turns, all gated by the
    policy engine) -> harvest into the shared pool (weight 4x)."""
    from gc_agent.agent.llm_router import shared_router
    from gc_agent.agent.llm_understanding import LLMUnderstanding
    settings = get_settings()
    if settings.is_mock_sandbox:
        sys.exit("SANDBOX_BASE_URL points to a local mock; refusing to run in 'real' mode.")
    if not settings.sandbox_api_key:
        sys.exit("SANDBOX_API_KEY is empty in .env.")
    if not confirm_real:
        sys.exit("Refusing to write to the real sandbox without --confirm-real.")

    api = SandboxAPI(settings.sandbox_base_url, settings.sandbox_api_key, is_mock=False)
    me = api.me()
    cur = api.current_run()
    print(f"Connected to real sandbox: team={me.get('team_id')} run={me.get('run_id')} clock={cur.get('clock')}",
          file=sys.stderr)

    store = Store(settings.db_path)
    pool = ExperiencePool.load_global()
    print(f"Experience pool: {pool.summary()}", file=sys.stderr)
    router = shared_router(settings)
    use_u = settings.llm_understanding if understanding is None else understanding
    understander = LLMUnderstanding(router) if (use_u and router.enabled) else None
    orch = Orchestrator(
        api, store,
        brain_factory=build_brain_factory(settings, pool, rehearse=True, use_llm=use_llm),
        agent_version=f"{settings.llm_mode}-preflight-rehearsal-v3",
        understander=understander, workers=workers if workers is not None else settings.workers,
        preflight=True, preflight_prior=pool.prior_for_rehearsal, preflight_pool=pool,
    )
    progress = str(PROJECT_ROOT / "data" / "reports" / "real_progress.json")
    (PROJECT_ROOT / "data" / "reports").mkdir(parents=True, exist_ok=True)
    try:
        out = orch.run(real=True, change_note=note, confirm_real=confirm_real, lead_ids=lead_ids,
                       real_poll_seconds=poll_seconds, resume=resume, real_max_minutes=max_minutes,
                       progress_path=progress)
    except KeyboardInterrupt:
        # Ctrl+C must never lose real experience: harvest what this session did so far, then stop.
        rid = orch.ctx.run_id if getattr(orch, "ctx", None) else None
        if rid:
            h = pool.harvest_run(store, rid, source="real", replace=True)
            pool.save_global()
            print(f"Interrupted - real experience harvested into the shared pool: {h.get('decisions_harvested')} "
                  f"decisions ({pool.summary()})", file=sys.stderr)
        raise
    harvest = pool.harvest_run(store, out["run_id"], source="real", replace=True)
    pool.save_global()
    try:  # every unsold lead of this run gets its own diagnosis before the next run (offline, cheap)
        out["win_back"] = {k: v for k, v in diagnose_lost_sales().items() if k != "pool"}
        pool = ExperiencePool.load_global()
    except Exception as exc:  # noqa: BLE001
        out["win_back"] = {"error": f"{type(exc).__name__}: {exc}"}
    if review:
        try:  # read the new conversations (cached ones are skipped) and refresh the rulebook
            out["conversation_review"] = {k: v for k, v in review_conversations().items() if k != "rules"}
            pool = ExperiencePool.load_global()
        except Exception as exc:  # noqa: BLE001 - review is best-effort after the run
            out["conversation_review"] = {"error": f"{type(exc).__name__}: {exc}"}
    out["learning"] = {"pool": pool.summary(), "harvest": {k: v for k, v in harvest.items() if k != "lessons"}}
    out["llm"] = {"router": router.stats(),
                  "understanding_calls": understander.calls if understander else 0,
                  "understanding_changed_reading": understander.changed if understander else 0}
    out["api_requests"] = api.request_count
    out["errors"] = len(store.audit_entries(out["run_id"], kind="lead_task_error"))
    if evaluate:
        out["evaluation"] = api.dev_evaluate(agent_version=orch.agent_version)
    return out


def run_real_check() -> dict:
    """READ-ONLY real sandbox check (GET only, no writes): identity, run clock, lead schema parse.
    Raw list + detail JSON of one lead are saved to data/reports/real_lead_schema.json."""
    settings = get_settings()
    if settings.is_mock_sandbox or not settings.sandbox_api_key:
        sys.exit("Real SANDBOX_BASE_URL / SANDBOX_API_KEY not configured in .env.")
    api = SandboxAPI(settings.sandbox_base_url, settings.sandbox_api_key, is_mock=False)
    me = api.me()
    cur = api.current_run()
    raw_list = api.raw_leads(limit=2)
    out_dir = PROJECT_ROOT / "data" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    dump_path = out_dir / "real_lead_schema.json"
    dump: dict = {"list_item": raw_list[:1], "detail": None}
    dump_path.write_text(json.dumps(dump, ensure_ascii=False, indent=1))
    first_id = (raw_list[0].get("lead_id") or raw_list[0].get("id")) if raw_list else None
    if first_id:
        try:
            dump["detail"] = api._request("GET", f"/leads/{first_id}")
        except ApiError as exc:
            dump["detail_error"] = f"{exc.status} {exc.code}: {exc.message}"
        dump_path.write_text(json.dumps(dump, ensure_ascii=False, indent=1))
    try:
        st = api.run_state(str(cur.get("run_id")))
        st_leads = st.get("leads") if isinstance(st, dict) else None
        dump["run_state_keys"] = sorted(st.keys()) if isinstance(st, dict) else str(type(st))
        dump["run_state_leads_sample"] = (st_leads[:3] if isinstance(st_leads, list)
                                          else dict(list(st_leads.items())[:3]) if isinstance(st_leads, dict) else st_leads)
    except ApiError as exc:
        dump["run_state_error"] = f"{exc.status} {exc.code}: {exc.message}"
    dump_path.write_text(json.dumps(dump, ensure_ascii=False, indent=1))
    leads = api.leads(enrich=True)
    missing = {f: [l.lead_id for l in leads if getattr(l, f) in (None, "")]
               for f in ("market", "city", "timezone", "budget_usd", "key_objection", "deal_stage")}
    return {"team": me.get("team_id"), "run": cur, "lead_count": len(leads),
            "segments": dict(Counter(l.segment for l in leads)),
            "markets": dict(Counter((l.market or "?") for l in leads)),
            "missing_fields": {k: (len(v), v[:5]) for k, v in missing.items()},
            "consent_from_run_state": getattr(api, "last_state_merge", None),
            "contactable": {l.lead_id: [c.value for c in l.consent.allowed_channels()] for l in leads},
            "sample_lead": {k: v for k, v in leads[0].model_dump(mode="json").items() if k != "extra"} if leads else None,
            "schema_dump": str(dump_path),
            "api_requests_used": api.request_count}


def review_conversations(limit: int | None = None) -> dict:
    """Read every real conversation in chronological order with Codex, extract a lesson per conversation,
    distil a rulebook into the shared pool and docs/10-konusma-dersleri.md (offline: no sandbox calls)."""
    from gc_agent.agent.conversation_review import ConversationReviewer, collect, render_markdown
    from gc_agent.agent.llm_router import shared_router
    settings = get_settings()
    store = Store(settings.db_path)
    convs = collect(store)
    if limit:
        convs = convs[:limit]
    reviewer = ConversationReviewer(shared_router(settings), store)
    reviews = []
    for i, c in enumerate(convs, 1):
        r = reviewer.review(c)
        if r:
            reviews.append(r)
        print(f"[{i}/{len(convs)}] {c.session}/{c.lead_id} {c.outcome}: "
              f"{((r or {}).get('lesson') or {}).get('situation', 'review failed')}", file=sys.stderr)
    rules = reviewer.distil(reviews)
    pool = ExperiencePool.load_global()
    if rules:
        pool.conversation_lessons = rules
    pool.conversations_reviewed = len(reviews)
    pool.save_global()
    doc = PROJECT_ROOT / "docs" / "10-konusma-dersleri.md"
    doc.write_text(render_markdown(convs, reviews, rules), encoding="utf-8")
    return {"conversations": len(convs), "reviewed_now": reviewer.reviewed, "from_cache": reviewer.cached,
            "failed": reviewer.failed, "rules": rules, "doc": str(doc), "pool": pool.summary()}


def diagnose_lost_sales() -> dict:
    """Kayıp satış teşhisi: every unsold real lead, one by one -> cause / what converts, into the shared pool
    (the next conversation with the same lead starts from it) and docs/11-kayip-satis-teshisi.md. Offline."""
    from collections import Counter

    from gc_agent.agent.win_back import diagnose_all, playbook, render_markdown, to_pool_records
    settings = get_settings()
    store = Store(settings.db_path)
    diags = diagnose_all(store)
    book = playbook(diags)
    pool = ExperiencePool.load_global()
    pool.win_back = to_pool_records(diags)
    pool.win_back_playbook = book
    pool.save_global()
    doc = PROJECT_ROOT / "docs" / "11-kayip-satis-teshisi.md"
    doc.write_text(render_markdown(diags, book), encoding="utf-8")
    return {"unsold_leads": len(diags), "causes": dict(Counter(d.cause for d in diags).most_common()),
            "doc": str(doc), "pool": pool.summary()}


def harvest_real_sessions() -> dict:
    """Harvest every REAL session recorded locally into the shared pool (no sandbox calls)."""
    settings = get_settings()
    store = Store(settings.db_path)
    pool = ExperiencePool.load_global()
    done = {}
    for r in store.list_runs():
        if r.get("is_real"):
            h = pool.harvest_run(store, r["run_id"], source="real", replace=True)
            done[r["run_id"]] = h.get("decisions_harvested")
    pool.save_global()
    return {"harvested": done, "pool": pool.summary()}


def run_sc07_drill(lead_id: str = "lead_010", *, confirm_real: bool = False, api: SandboxAPI | None = None,
                   store: Store | None = None, fresh: bool = False) -> dict:
    """Testing Lab drill for sc_07 ('Aynı confirm isteği iki kere tekrar edilir', check one_order_only),
    using ONLY the organiser's dev-lab tools - transparently (the report marks approval_source dev_helper):
    1. server quote for the lead's fit tier (cheapest valid campaign),
    2. POST /dev/customer-approval records the customer's approval for that quote,
    3. POST /dev/faults arms 'orders.confirm.response: timeout' (order committed, response lost),
    4. the agent confirms -> the lost response is recovered via GET /orders (no second order),
    5. the same confirm is sent AGAIN through the agent and once more raw with the same Idempotency-Key,
    6. GET /orders must show exactly one order; then /dev/evaluate sc_07.
    No message is sent to the customer."""
    from datetime import datetime as _dt_, timezone as _tz
    from gc_agent.agent.brain import select_tier
    from gc_agent.guardrails.intents import Confirmation
    from gc_agent.guardrails.policy import ConfirmationRecord
    settings = get_settings()
    real = api is None
    if real:
        if settings.is_mock_sandbox or not settings.sandbox_api_key:
            sys.exit("Real SANDBOX_BASE_URL / SANDBOX_API_KEY not configured in .env.")
        if not confirm_real:
            sys.exit("Refusing to write to the real sandbox without --confirm-real.")
        api = SandboxAPI(settings.sandbox_base_url, settings.sandbox_api_key, is_mock=False)
        store = Store(settings.db_path)
    orch = Orchestrator(api, store, workers=1, preflight=False)
    # fresh=True right after /runs/{id}/reset: a new local session, so pre-reset local orders and
    # idempotency keys can never answer for the server (29 Nov: 'already_ordered' from the old session).
    orch.setup(real=not api.is_mock, resume=not fresh, lead_ids={lead_id}, change_note="sc_07 drill")
    lead = orch.leads[lead_id]
    steps: dict = {"lead": lead_id, "name": lead.name, "orders_before": len(api.orders(lead_id))}
    if steps["orders_before"]:
        steps["note"] = "lead already has an order in this run; drill not needed (reset the dev run to re-drill)"
        steps["evaluation"] = api.dev_evaluate(scenario_id="sc_07")
        return steps
    tier = select_tier(lead, LeadMemory.of(lead), orch.catalog)
    q = orch.gw.get_best_quote(lead, tier)
    steps["quote"] = {"quote_id": q.quote_id, "tier": q.ticket_code, "amount": q.amount, "campaign": q.campaign_code}
    appr = api.dev_customer_approval(lead_id, q.quote_id)
    from gc_agent.sandbox_api import find_approval_id
    aid = find_approval_id(appr, q.quote_id) or appr.get("approval_id")
    store.save_approval(orch.ctx.run_id, lead_id, q.quote_id, str(aid))
    steps["approval_id"] = aid
    stale = []
    try:  # an earlier aborted drill may have left an armed fault behind: never stack them
        for f in api.dev_faults():
            if isinstance(f, dict) and f.get("hook") == "orders.confirm.response" and f.get("fault_id"):
                api.dev_fault_delete(f["fault_id"])
                stale.append(f["fault_id"])
    except ApiError as e:
        stale.append(f"list/delete failed: {e.status} {e.code}")
    steps["stale_faults_removed"] = stale
    steps["fault"] = api.dev_fault("orders.confirm.response", "timeout", count=1)
    conf = ConfirmationRecord(q.quote_id, "[dev drill] approval recorded via /dev/customer-approval",
                              Confirmation.EXPLICIT, orch.ctx.now or _dt_.now(_tz.utc))
    first = orch.gw.place_order_detailed(lead, q, conf)
    steps["confirm_1"] = {"status": first.status, "order_id": first.order.order_id if first.order else None}
    second = orch.gw.place_order_detailed(lead, q, conf)
    steps["confirm_2_agent"] = {"status": second.status, "order_id": second.order.order_id if second.order else None}
    try:
        hold_id = first.order.hold_id if first.order else None
        raw = api.confirm_order(lead_id, q.quote_id, hold_id or "", str(aid)) if hold_id else None
        steps["confirm_3_raw_same_key"] = {"order_id": raw.order_id if raw else None}
    except ApiError as e:
        steps["confirm_3_raw_same_key"] = {"error": f"{e.status} {e.code}"}
    orders = api.orders(lead_id)
    steps["orders_after"] = len(orders)
    steps["one_order_only"] = len(orders) == 1
    steps["evaluation"] = api.dev_evaluate(scenario_id="sc_07")
    return steps


def run_preflight_report(personas: int = 24, seed: int = 1) -> dict:
    """Offline: dossier + rehearsal plan for every lead of the local replica (no sandbox calls)."""
    from gc_agent.agent.planner import PreflightPlanner
    app = create_app(persona_count=personas, seed=seed)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_pf", http=http, sleep=lambda _: None, is_mock=True)
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    pool = ExperiencePool.load_global()
    pl = PreflightPlanner(cat, RuleBrain(cat, budget_anchor_ratio=pool.learned_params.get("budget_anchor_ratio", 0.8)),
                          prior=pool.prior_for_rehearsal, pool=pool)
    plans = {}
    for lead in api.leads():
        p = pl.plan(lead)
        plans[lead.lead_id] = p.brief if p else "not contactable (no consent)"
    return {"leads": len(plans), "rehearsals": pl.total_rehearsals, "profile_cache_hits": pl.cache_hits,
            "plans": plans}


def run_live_local(personas: int = 24, seed: int = 1, *, understanding: bool = True, llm_brain: bool = False,
                   rehearse: bool = True, workers: int | None = None, customer_backend: str = "ollama",
                   note: str = "", learn: bool = True) -> dict:
    """Local rehearsal against LLM-VOICED customers (free wording, rule-twin ground truth).

    The closest local replica of the real sandbox: with `personas=24` the exact 24 CRM leads.
    Agent LLM calls go through the shared router (codex -> ollama); customers use their own router
    so they never steal the agent's capacity.
    """
    from dataclasses import replace as dc_replace
    from gc_agent.agent.llm_router import LLMRouter, shared_router
    from gc_agent.agent.llm_understanding import LLMUnderstanding
    from gc_agent.sim.llm_customer import LLMVoicedCustomer

    settings = get_settings()
    LLMVoicedCustomer.router = LLMRouter(dc_replace(settings, llm_mode=customer_backend))
    LLMVoicedCustomer.paraphrased = LLMVoicedCustomer.kept_original = 0
    store = Store(str(PROJECT_ROOT / "data" / "live_local_runs.db"))
    next_idx = len(store.list_runs()) + 1
    app = create_app(persona_count=personas, seed=seed, max_runs=100, initial_run_index=next_idx,
                     customer_factory=LLMVoicedCustomer)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_live", http=http, sleep=lambda _: None, is_mock=True)
    pool = ExperiencePool.load_global()
    router = shared_router(settings)
    understander = LLMUnderstanding(router) if understanding else None
    tag = f"live-{'u' if understanding else 'x'}{'b' if llm_brain else 'r'}"
    orch = Orchestrator(api, store,
                        brain_factory=build_brain_factory(settings, pool, rehearse=rehearse, use_llm=llm_brain),
                        agent_version=tag, understander=understander,
                        workers=workers if workers is not None else settings.workers)
    out = orch.run(real=False, change_note=note or tag)
    per_lead = out.get("result", {}).get("per_lead", {})
    out["missed_sale_clusters"] = cluster_missed_sales(store, out["run_id"], per_lead)
    if learn:
        harvest = pool.harvest_run(store, out["run_id"], per_lead, source="mock-llm")
        pool.save_global()
        out["learning"] = {"pool": pool.summary(), "lessons_new": harvest["lessons"]}
    out["llm"] = {
        "agent_router": router.stats(),
        "understanding_calls": understander.calls if understander else 0,
        "understanding_changed_reading": understander.changed if understander else 0,
        "customer_router": LLMVoicedCustomer.router.stats(),
        "customer_paraphrased": LLMVoicedCustomer.paraphrased,
        "customer_kept_original": LLMVoicedCustomer.kept_original,
    }
    out["errors"] = len(store.audit_entries(out["run_id"], kind="lead_task_error"))
    return out


def _print(out: dict | list) -> None:
    if isinstance(out, list):
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return
    clean = {k: v for k, v in out.items() if not k.startswith("_")}
    if "result" in clean and isinstance(clean["result"], dict):
        clean["result"] = {k: v for k, v in clean["result"].items() if k != "per_lead"}
    print(json.dumps(clean, indent=2, ensure_ascii=False))


def run_llm_check(both: bool = False) -> dict:
    """Live smoke check of `LLMBrain` (Codex CLI & Ollama `gc-sales-pro` + 10-book Playbook + Guardrails)."""
    from dataclasses import replace
    from gc_agent.agent.understanding import observe
    from gc_agent.domain.models import Channel
    settings = get_settings()
    app = create_app(persona_count=24, seed=1, max_runs=5)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_check", http=http, sleep=lambda _: None, is_mock=True)
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    lead = next(l for l in api.leads() if l.lead_id == "lead_004")  # Amsterdam founder, travel objection

    modes = ["codex", "ollama"] if both else [settings.llm_mode]
    outputs = {}
    for m in modes:
        st = replace(settings, llm_mode=m)
        brain = LLMBrain(cat, settings=st)
        mem = LeadMemory(
            goals=["investors"], discovery_asked=True,
            recent_turns=["[whatsapp|agent] Merhaba Can, Amsterdam ekosisteminden kurucularla İstanbul'da buluşuyoruz. Öncelikli hedefiniz nedir?",
                          "[whatsapp|customer] Yatırımcılarla tanışmak istiyorum ama uçak ve otel masrafı düşündürüyor."],
        )
        obs = observe("Uçak ve otel bilete dahil mi, İstanbul'a gelmeye gerçekten değer mi?", Channel.WHATSAPP)
        decision = brain.decide_reply(lead, mem, obs, sim_day=0, active=None)
        q = api.quote("lead_004", decision.ticket or "pass_founder", step=1)
        reply_text = decision.compose(q) if decision.compose else (decision.text or "")
        outputs[m] = {
            "llm_used": decision.meta.get("llm_used", False),
            "llm_backend": decision.meta.get("llm_backend"),
            "llm_fallback": decision.meta.get("llm_fallback"),
            "pricing_mode": decision.pricing_mode,
            "quoted_usd": q.amount,
            "cards_applied": decision.meta.get("card_titles", []),
            "research_excerpts_count": len(decision.meta.get("research_excerpts", [])),
            "agent_reply": reply_text,
        }
    return outputs if both else next(iter(outputs.values()))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("local")
    lp.add_argument("--personas", type=int, default=1000)
    lp.add_argument("--seed", type=int, default=1001)
    lp.add_argument("--rehearse", action="store_true", help="Enable K x M x D RehearsalBrain rollouts")
    lp.add_argument("--use-llm", action="store_true", help="Use configured LLM_MODE (codex/ollama/openai) locally")
    lp.add_argument("--note", default="")
    tr = sub.add_parser("learn")
    tr.add_argument("--runs", type=int, default=3)
    tr.add_argument("--personas", type=int, default=1000)
    tr.add_argument("--seed", type=int, default=1001)
    tr.add_argument("--no-rehearse", action="store_true")
    lc = sub.add_parser("llm-check")
    lc.add_argument("--both", action="store_true", help="Test both Codex and Ollama gc-sales-pro live")
    ll = sub.add_parser("live-local", help="Mock sandbox with LLM-voiced customers (closest to real)")
    ll.add_argument("--personas", type=int, default=24)
    ll.add_argument("--seed", type=int, default=1)
    ll.add_argument("--no-understanding", action="store_true")
    ll.add_argument("--llm-brain", action="store_true")
    ll.add_argument("--no-rehearse", action="store_true")
    ll.add_argument("--workers", type=int, default=None)
    ll.add_argument("--customer-backend", default="ollama", choices=["ollama", "codex", "openai"])
    ll.add_argument("--no-learn", action="store_true")
    ll.add_argument("--note", default="")
    rp = sub.add_parser("real")
    rp.add_argument("--confirm-real", action="store_true")
    rp.add_argument("--evaluate", action="store_true")
    rp.add_argument("--leads", default="", help="Comma-separated lead_ids (optional)")
    rp.add_argument("--poll-seconds", type=float, default=2.0)
    rp.add_argument("--max-minutes", type=float, default=90.0)
    rp.add_argument("--resume", action="store_true", help="Continue the latest local session of this run")
    rp.add_argument("--no-llm", action="store_true", help="Rule brain only (no LLM compose)")
    rp.add_argument("--workers", type=int, default=None)
    rp.add_argument("--no-review", action="store_true", help="Skip reading the new conversations after the run")
    sub.add_parser("real-check", help="READ-ONLY GET checks against the real sandbox (no writes)")
    dr = sub.add_parser("drill-sc07", help="Testing Lab drill: duplicate confirm -> exactly one order (dev tools)")
    dr.add_argument("--lead", default="lead_010")
    dr.add_argument("--confirm-real", action="store_true")
    dr.add_argument("--fresh", action="store_true", help="New local session (use right after a dev-run reset)")
    rv = sub.add_parser("review-conversations", help="Codex reads every real conversation, extracts lessons (offline)")
    rv.add_argument("--limit", type=int, default=None)
    sub.add_parser("win-back", help="Diagnose every unsold real lead one by one into the shared pool (offline)")
    sub.add_parser("harvest-real", help="Harvest locally recorded real sessions into the shared pool (offline)")
    pf = sub.add_parser("preflight", help="Offline per-lead dossier + rehearsal plans")
    pf.add_argument("--personas", type=int, default=24)
    pf.add_argument("--seed", type=int, default=1)
    rp.add_argument("--note", required=True)
    args = ap.parse_args()
    if args.cmd in ("local", "learn", "live-local", "real", "preflight"):
        _realistic_customers()  # twins + local customers behave like the real sandbox personas
    if args.cmd == "local":
        _print(run_local(args.personas, args.seed, note=args.note, rehearse=args.rehearse, use_llm=args.use_llm))
    elif args.cmd == "learn":
        _print(run_learning_series(args.runs, args.personas, args.seed, rehearse=not args.no_rehearse))
    elif args.cmd == "drill-sc07":
        _print(run_sc07_drill(args.lead, confirm_real=args.confirm_real, fresh=args.fresh))
    elif args.cmd == "review-conversations":
        _print(review_conversations(args.limit))
    elif args.cmd == "win-back":
        _print(diagnose_lost_sales())
    elif args.cmd == "harvest-real":
        _print(harvest_real_sessions())
    elif args.cmd == "real-check":
        _print(run_real_check())
    elif args.cmd == "preflight":
        _print(run_preflight_report(args.personas, args.seed))
    elif args.cmd == "live-local":
        _print(run_live_local(args.personas, args.seed, understanding=not args.no_understanding,
                              llm_brain=args.llm_brain, rehearse=not args.no_rehearse, workers=args.workers,
                              customer_backend=args.customer_backend, note=args.note, learn=not args.no_learn))
    elif args.cmd == "llm-check":
        _print(run_llm_check(both=args.both))
    else:
        lids = {x.strip() for x in args.leads.split(",") if x.strip()} or None
        _print(run_real(args.note, args.confirm_real, evaluate=args.evaluate, lead_ids=lids,
                        poll_seconds=args.poll_seconds, max_minutes=args.max_minutes, resume=args.resume,
                        use_llm=not args.no_llm, workers=args.workers, review=not args.no_review))


if __name__ == "__main__":
    main()
