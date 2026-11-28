"""Live worker API: token auth, read endpoints over a real agent store, job guards."""
from fastapi.testclient import TestClient

from gc_agent import server
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


def _seed_store(path):
    app = create_app(persona_count=24, seed=101, max_runs=10)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_srv", http=http, sleep=lambda _: None, is_mock=True)
    st = Store(path)
    out = Orchestrator(api, st).run(lead_ids={"lead_001", "lead_004", "lead_009"})
    st.close()
    return out["run_id"]


def test_worker_api_auth_and_reads(tmp_path, monkeypatch):
    db = tmp_path / "mock.db"
    rid = _seed_store(db)
    monkeypatch.setitem(server.STORES, "mock", lambda: db)
    monkeypatch.setenv("WORKER_TOKEN", "t0k")
    c = TestClient(server.app)
    assert c.get("/health").json()["ok"] is True
    assert c.get("/api/overview?source=mock").status_code == 401
    assert c.get("/api/overview?source=mock", headers={"Authorization": "Bearer wrong"}).status_code == 401
    h = {"Authorization": "Bearer t0k"}
    ov = c.get("/api/overview?source=mock", headers=h).json()
    assert ov["run_id"] == rid and ov["kpi"]["leads"] == 3 and ov["kpi"]["orders"] >= 1
    leads = c.get("/api/leads?source=mock", headers=h).json()["leads"]
    assert {l["lead_id"] for l in leads} == {"lead_001", "lead_004", "lead_009"}
    d = c.get("/api/leads/lead_001?source=mock", headers=h).json()
    assert d["conversation"] and any(t["kind"] == "decision" for t in d["timeline"])
    assert c.get("/api/leads/nope?source=mock", headers=h).status_code == 404
    assert "pool" in c.get("/api/learning", headers=h).json()
    # real run must be explicitly confirmed
    r = c.post("/api/jobs", headers=h, json={"kind": "real", "lead_ids": ["lead_014"]})
    assert r.status_code == 400
