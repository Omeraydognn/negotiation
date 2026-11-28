"""Command line entry points.

Local rehearsal run (in-process mock sandbox, no network, does NOT consume real runs):
    ./.venv/bin/python -m gc_agent.runner local --personas 1000 --seed 1001

Real run (consumes 1 of 21; requires the real sandbox in .env and an explicit flag):
    ./.venv/bin/python -m gc_agent.runner real --confirm-real --note "what changed"
"""
from __future__ import annotations

import argparse
import json
import sys

from fastapi.testclient import TestClient

from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.config import PROJECT_ROOT, get_settings
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_client import SandboxClient
from gc_agent.store.db import Store


def run_local(personas: int = 1000, seed: int = 1001, db_path: str | None = None, note: str = "") -> dict:
    settings = get_settings()
    app = create_app(persona_count=personas, max_runs=1000)
    client = SandboxClient(settings, http=TestClient(app))
    store = Store(db_path or str(PROJECT_ROOT / "data" / "local_runs.db"))
    orch = Orchestrator(client, store)
    out = orch.run(real=False, seed=seed, change_note=note)
    out["_app"] = app
    return out


def run_real(note: str, confirm_real: bool) -> dict:
    settings = get_settings()
    if settings.is_mock_sandbox:
        sys.exit("SANDBOX_BASE_URL points to a local mock; refusing to count this as a real run.")
    client = SandboxClient(settings)
    store = Store(settings.db_path)
    used = store.count_real_runs()
    print(f"Real runs used so far: {used}/21")
    orch = Orchestrator(client, store)
    return orch.run(real=True, change_note=note, confirm_real=confirm_real)


def _print(out: dict) -> None:
    out = {k: v for k, v in out.items() if not k.startswith("_")}
    res = out.get("result", {})
    print(json.dumps({"run_id": out["run_id"], "stats": out["stats"], "status_counts": out["status_counts"],
                      "result": {k: v for k, v in res.items() if k != "per_lead"}}, indent=2, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("local")
    lp.add_argument("--personas", type=int, default=1000)
    lp.add_argument("--seed", type=int, default=1001)
    lp.add_argument("--note", default="")
    rp = sub.add_parser("real")
    rp.add_argument("--confirm-real", action="store_true")
    rp.add_argument("--note", required=True)
    args = ap.parse_args()
    if args.cmd == "local":
        _print(run_local(args.personas, args.seed, note=args.note))
    else:
        _print(run_real(args.note, args.confirm_real))


if __name__ == "__main__":
    main()
