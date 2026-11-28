"""Live worker API — runs on the Mac next to the agent (Codex CLI + Ollama), exposed through a tunnel.

The Vercel dashboard (web/) talks ONLY to this API, server-side, with a bearer token; the browser
never sees the token or the sandbox key. Everything the jury sees comes from the agent's own store
(leads, conversations, price decisions with their reasoning, rehearsals, learning) and from the
sandbox through the agent.

Run:  ./.venv/bin/python -m uvicorn gc_agent.server:app --host 127.0.0.1 --port 8787
Auth: `Authorization: Bearer <token>`; token = env WORKER_TOKEN or data/worker_token (auto-created).
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from gc_agent.agent.memory import LeadMemory
from gc_agent.config import PROJECT_ROOT, get_settings
from gc_agent.store.db import Store

TOKEN_FILE = PROJECT_ROOT / "data" / "worker_token"
STORES = {
    "real": lambda: get_settings().db_path,
    "mock": lambda: PROJECT_ROOT / "data" / "live_local_runs.db",
}


def worker_token() -> str:
    import os
    env = os.getenv("WORKER_TOKEN")
    if env:
        return env
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_urlsafe(32))
        TOKEN_FILE.chmod(0o600)
    return TOKEN_FILE.read_text().strip()


def require_token(authorization: str = Header(default="")) -> None:
    expected = worker_token()
    got = authorization.removeprefix("Bearer ").strip()
    if not got or not secrets.compare_digest(got, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


def _store(source: str) -> Store:
    if source not in STORES:
        raise HTTPException(status_code=400, detail="source must be real|mock")
    path = Path(STORES[source]())
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"no {source} store yet")
    return Store(path)


def _latest_run_id(st: Store) -> str | None:
    runs = st.list_runs()
    return runs[-1]["run_id"] if runs else None


# ------------------------------------------------------------------ jobs
class JobRequest(BaseModel):
    kind: str = Field(pattern="^(real|mock)$")
    lead_ids: list[str] = []
    note: str = "live demo"
    confirm_real: bool = False
    max_minutes: float = 20.0
    personas: int = 24


class _Jobs:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jobs: dict[str, dict[str, Any]] = {}
        self.active: str | None = None

    def start(self, req: JobRequest) -> dict[str, Any]:
        with self.lock:
            if self.active and self.jobs[self.active]["state"] == "running":
                raise HTTPException(status_code=409, detail=f"job {self.active} still running")
            jid = "job_" + uuid.uuid4().hex[:10]
            job = {"job_id": jid, "kind": req.kind, "lead_ids": req.lead_ids, "state": "running",
                   "started_at": time.time(), "finished_at": None, "result": None, "error": None}
            self.jobs[jid] = job
            self.active = jid
        threading.Thread(target=self._run, args=(jid, req), daemon=True).start()
        return job

    def _run(self, jid: str, req: JobRequest) -> None:
        job = self.jobs[jid]
        try:
            from gc_agent import runner
            if req.kind == "real":
                out = runner.run_real(req.note, confirm_real=True, lead_ids=set(req.lead_ids) or None,
                                      max_minutes=req.max_minutes, evaluate=False)
            else:
                out = runner.run_live_local(req.personas, 1, note=req.note, learn=True)
            job["result"] = {k: v for k, v in out.items() if not k.startswith("_") and k != "result"} | (
                {"result": {k: v for k, v in out["result"].items() if k != "per_lead"}} if isinstance(out.get("result"), dict) else {})
            job["state"] = "done"
        except BaseException as exc:  # noqa: BLE001 - incl. SystemExit from runner guards
            job["state"] = "failed"
            job["error"] = f"{type(exc).__name__}: {exc}"
            job["trace"] = traceback.format_exc()[-2000:]
        finally:
            job["finished_at"] = time.time()


JOBS = _Jobs()

# ------------------------------------------------------------------- app
app = FastAPI(title="Global Connect Agent — live worker", version="1.0", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health() -> dict:
    from gc_agent.agent.llm_router import shared_router
    s = get_settings()
    r = shared_router(s)
    return {"ok": True, "llm_mode": s.llm_mode, "llm_backends": [b[0] for b in r._backends],
            "sandbox": "real" if not s.is_mock_sandbox else "mock", "job": JOBS.active and JOBS.jobs[JOBS.active]["state"]}


@app.get("/api/overview", dependencies=[Depends(require_token)])
def overview(source: str = "real", run_id: str | None = None) -> dict:
    st = _store(source)
    try:
        runs = st.list_runs()
        rid = run_id or _latest_run_id(st)
        leads = list(st.iter_leads(rid)) if rid else []
        orders = [st.get_order(rid, l.lead_id) for l in leads] if rid else []
        orders = [o for o in orders if o]
        revenue = round(sum(o.amount or 0 for o in orders), 2)
        full_price = sum(1 for l in leads if st.get_order(rid, l.lead_id) and not LeadMemory.of(l).discount_granted)
        msgs = sum(len(st.conversation(rid, l.lead_id)) for l in leads) if rid else 0
        progress_file = PROJECT_ROOT / "data" / "reports" / "real_progress.json"
        progress = json.loads(progress_file.read_text()) if (source == "real" and progress_file.exists()) else None
        from gc_agent.agent.experience import ExperiencePool
        return {
            "source": source, "run_id": rid,
            "runs": [{"run_id": r["run_id"], "agent_version": r["agent_version"], "note": r["change_note"],
                      "started_at": r["started_at"], "finished_at": r["finished_at"],
                      "summary": r["summary"]} for r in runs[-20:]],
            "kpi": {"leads": len(leads), "orders": len(orders), "revenue_usd": revenue,
                    "full_price_orders": full_price, "discounted_orders": len(orders) - full_price,
                    "messages": msgs, "status_counts": st.status_counts(rid) if rid else {},
                    "blocked_attempts": sum(1 for e in st.audit_entries(rid, kind="outbound.check")
                                            if e["data"].get("allowed") is False) if rid else 0},
            "progress": progress,
            "pool": ExperiencePool.load_global().summary(),
            "job": JOBS.jobs.get(JOBS.active) if JOBS.active else None,
        }
    finally:
        st.close()


@app.get("/api/leads", dependencies=[Depends(require_token)])
def leads(source: str = "real", run_id: str | None = None) -> dict:
    st = _store(source)
    try:
        rid = run_id or _latest_run_id(st)
        out = []
        for l in (st.iter_leads(rid) if rid else []):
            m = LeadMemory.of(l)
            o = st.get_order(rid, l.lead_id)
            conv = st.conversation(rid, l.lead_id)
            out.append({
                "lead_id": l.lead_id, "name": l.name, "city": l.city, "market": l.market or l.region,
                "segment": l.segment, "budget_usd": l.budget_usd, "status": l.status.value, "stage": m.stage,
                "channels": [c.value for c in l.consent.allowed_channels()],
                "order_usd": o.amount if o else None, "discount_granted": m.discount_granted,
                "value_holds": m.value_holds, "messages": len(conv),
                "last_message": conv[-1].body[:160] if conv else None,
                "last_price_move": (m.last_price_analysis or {}).get("action"),
                "plan": (m.plan or {}).get("brief"),
            })
        return {"run_id": rid, "leads": out}
    finally:
        st.close()


@app.get("/api/leads/{lead_id}", dependencies=[Depends(require_token)])
def lead_detail(lead_id: str, source: str = "real", run_id: str | None = None) -> dict:
    st = _store(source)
    try:
        rid = run_id or _latest_run_id(st)
        lead = st.get_lead(rid, lead_id) if rid else None
        if lead is None:
            raise HTTPException(status_code=404, detail="lead not found")
        m = LeadMemory.of(lead)
        o = st.get_order(rid, lead_id)
        timeline = []
        for e in st.audit_entries(rid, lead_id=lead_id):
            if e["kind"] in ("decision", "observe", "preflight_plan", "order.created", "order.confirmed_mock",
                             "quote.created", "outbound.blocked", "loop_guard", "confirmation_from_server_approval",
                             "eligibility.requested", "matchmaking.requested", "call.ended"):
                timeline.append({"kind": e["kind"], "at": e["at"], "data": e["data"]})
        return {
            "run_id": rid,
            "lead": {"lead_id": lead.lead_id, "name": lead.name, "city": lead.city, "market": lead.market or lead.region,
                     "segment": lead.segment, "budget_usd": lead.budget_usd, "key_objection": lead.key_objection,
                     "status": lead.status.value, "channels": [c.value for c in lead.consent.allowed_channels()]},
            "memory": {"stage": m.stage, "goals": m.goals, "objections": m.objections, "language": m.language,
                       "discount_granted": m.discount_granted, "value_holds": m.value_holds,
                       "price_moves": m.price_moves_log, "last_price_analysis": m.last_price_analysis,
                       "plan": m.plan, "strategies": m.strategies[-15:]},
            "conversation": [{"channel": c.channel.value, "direction": c.direction, "body": c.body,
                              "at": c.at.isoformat() if c.at else None} for c in st.conversation(rid, lead_id)],
            "quotes": [{"quote_id": q.quote_id, "ticket": q.ticket_code, "amount": q.amount,
                        "campaign": q.campaign_code} for q in st.quotes_for(rid, lead_id)],
            "order": ({"order_id": o.order_id, "amount": o.amount, "status": o.status} if o else None),
            "timeline": timeline[-120:],
        }
    finally:
        st.close()


@app.get("/api/learning", dependencies=[Depends(require_token)])
def learning() -> dict:
    from gc_agent.agent.experience import ExperiencePool
    p = ExperiencePool.load_global()
    curve = []
    for src in ("mock", "real"):
        try:
            st = _store(src)
        except HTTPException:
            continue
        try:
            for r in st.list_runs():
                s = r.get("summary") or {}
                res = (s or {}).get("result") or {}
                curve.append({"source": src, "run_id": r["run_id"], "agent_version": r["agent_version"],
                              "started_at": r["started_at"], "sales": res.get("sales"),
                              "revenue_usd": res.get("revenue_usd"),
                              "unnecessary_discounts": res.get("unnecessary_discounts"),
                              "violations": res.get("violation_total"),
                              "status_counts": (s or {}).get("status_counts")})
        finally:
            st.close()
    return {"pool": p.summary(), "lessons": [l.__dict__ for l in p.lessons][:12],
            "price_moves": p.price_moves, "curve": curve}


@app.post("/api/jobs", dependencies=[Depends(require_token)])
def start_job(req: JobRequest) -> dict:
    if req.kind == "real" and not req.confirm_real:
        raise HTTPException(status_code=400, detail="real runs need confirm_real=true")
    if req.kind == "real" and get_settings().is_mock_sandbox:
        raise HTTPException(status_code=400, detail="SANDBOX_BASE_URL is a local mock")
    return JOBS.start(req)


@app.get("/api/jobs/{job_id}", dependencies=[Depends(require_token)])
def job_status(job_id: str) -> dict:
    job = JOBS.jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="unknown job")
    return job
