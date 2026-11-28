"""Command line entry points (`local` mock v2 rehearsal + missed-sale clustering, `real` dev run).

Local rehearsal run (in-process Mock Sandbox v2, 0 network calls):
    ./.venv/bin/python -m gc_agent.runner local --personas 1000 --seed 1001

Real sandbox run (requires SANDBOX_API_KEY in .env and explicit --confirm-real):
    ./.venv/bin/python -m gc_agent.runner real --confirm-real --note "what changed"
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from fastapi.testclient import TestClient

from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.config import PROJECT_ROOT, get_settings
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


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


def run_local(personas: int = 1000, seed: int = 1001, db_path: str | None = None, note: str = "") -> dict:
    app = create_app(persona_count=personas, seed=seed, max_runs=100)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_local", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(db_path or str(PROJECT_ROOT / "data" / "local_runs.db"))
    orch = Orchestrator(api, store)
    out = orch.run(real=False, change_note=note)
    per_lead = out.get("result", {}).get("per_lead", {})
    out["missed_sale_clusters"] = cluster_missed_sales(store, out["run_id"], per_lead)
    out["_app"] = app
    out["_store"] = store
    return out


def run_real(note: str, confirm_real: bool, evaluate: bool = False,
             lead_ids: set[str] | None = None, poll_seconds: float = 15.0) -> dict:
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
    orch = Orchestrator(api, store)
    out = orch.run(real=True, change_note=note, confirm_real=confirm_real,
                   lead_ids=lead_ids, real_poll_seconds=poll_seconds)
    if evaluate:
        out["evaluation"] = api.dev_evaluate(agent_version=orch.agent_version)
    return out


def _print(out: dict) -> None:
    clean = {k: v for k, v in out.items() if not k.startswith("_")}
    if "result" in clean and isinstance(clean["result"], dict):
        clean["result"] = {k: v for k, v in clean["result"].items() if k != "per_lead"}
    print(json.dumps(clean, indent=2, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("local")
    lp.add_argument("--personas", type=int, default=1000)
    lp.add_argument("--seed", type=int, default=1001)
    lp.add_argument("--note", default="")
    rp = sub.add_parser("real")
    rp.add_argument("--confirm-real", action="store_true")
    rp.add_argument("--evaluate", action="store_true")
    rp.add_argument("--leads", default="", help="Comma-separated lead_ids (optional)")
    rp.add_argument("--poll-seconds", type=float, default=15.0)
    rp.add_argument("--note", required=True)
    args = ap.parse_args()
    if args.cmd == "local":
        _print(run_local(args.personas, args.seed, note=args.note))
    else:
        lids = {x.strip() for x in args.leads.split(",") if x.strip()} or None
        _print(run_real(args.note, args.confirm_real, evaluate=args.evaluate,
                        lead_ids=lids, poll_seconds=args.poll_seconds))


if __name__ == "__main__":
    main()
