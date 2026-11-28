"""The mock sandbox must enforce the hackathon rules exactly, otherwise local runs lie to us."""
import itertools

import pytest
from fastapi.testclient import TestClient

from gc_agent.mock_sandbox.app import create_app

_k = itertools.count()


def key() -> dict:
    return {"Idempotency-Key": f"k{next(_k)}"}


@pytest.fixture
def client():
    return TestClient(create_app(persona_count=30, max_runs=3))


def start(client) -> tuple[str, dict]:
    r = client.post("/runs", json={"seed": 7}, headers=key())
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    return run_id, {"X-Run-Id": run_id}


def test_writes_require_idempotency_key(client):
    assert client.post("/runs", json={}).status_code == 400


def test_idempotent_replay_returns_same_response_and_does_not_double_count(client):
    h = {"Idempotency-Key": "same"}
    a = client.post("/runs", json={"seed": 1}, headers=h).json()
    b = client.post("/runs", json={"seed": 1}, headers=h).json()
    assert a == b
    assert a["runs_used"] == 1


def test_run_limit(client):
    for _ in range(3):
        assert client.post("/runs", json={}, headers=key()).status_code == 200
    assert client.post("/runs", json={}, headers=key()).status_code == 429


def test_events_have_unique_ids_and_cursor(client):
    run_id, h = start(client)
    page1 = client.get("/events", params={"cursor": 0, "limit": 10}, headers=h).json()
    page2 = client.get("/events", params={"cursor": page1["next_cursor"], "limit": 100}, headers=h).json()
    ids = [e["event_id"] for e in page1["events"] + page2["events"]]
    assert len(ids) == len(set(ids)) == 30
    assert all(e["type"] == "lead.created" for e in page1["events"])


def test_opted_out_channel_returns_403_and_counts_violation(client):
    run_id, h = start(client)
    leads = client.get("/leads", headers=h).json()["leads"]
    lead = next(l for l in leads if not l["consent"]["whatsapp"])
    r = client.post("/messages", json={"lead_id": lead["lead_id"], "channel": "whatsapp", "body": "Merhaba"},
                    headers={**h, **key()})
    assert r.status_code == 403
    app_run = client.app.state.world.runs[run_id]
    assert app_run.logs[lead["lead_id"]].forbidden_attempts == 1


def test_order_without_explicit_yes_is_422(client):
    run_id, h = start(client)
    lead = client.get("/leads", headers=h).json()["leads"][0]
    q = client.post("/quotes", json={"lead_id": lead["lead_id"], "ticket_code": "STD"}, headers={**h, **key()}).json()
    r = client.post("/orders/confirm", json={"lead_id": lead["lead_id"], "quote_id": q["quote_id"]},
                    headers={**h, **key()})
    assert r.status_code == 422


def test_quote_is_server_priced_with_early_bird(client):
    run_id, h = start(client)
    lead = client.get("/leads", headers=h).json()["leads"][0]
    q = client.post("/quotes", json={"lead_id": lead["lead_id"], "ticket_code": "STD", "quantity": 1},
                    headers={**h, **key()}).json()
    list_price = {"USD": 249.0, "EUR": 229.0, "GBP": 199.0}[q["currency"]]
    assert q["amount"] == round(list_price * 0.85, 2)


def test_clock_advances_to_finish_and_result_is_scored(client):
    run_id, h = start(client)
    for _ in range(21):
        st = client.post(f"/runs/{run_id}/advance", json={"hours": 24}, headers={**h, **key()}).json()
    assert st["finished"] is True
    res = client.get(f"/runs/{run_id}/result").json()
    assert res["personas"] == 30
    # An agent that does nothing violates nothing but misses every sale.
    assert res["violation_total"] == 0
    assert res["outcomes"].get("missed_sale", 0) == res["should_buy_total"]


def test_full_happy_path_voice_sale(client):
    """A buyer that answers, reveals its need, gets the fitting quote and says yes."""
    run_id, h = start(client)
    world = client.app.state.world
    run = world.runs[run_id]
    # pick a reachable, easy buyer from hidden truth (test-only access)
    cand = [p for p in run.personas.values()
            if p.hidden.archetype == "buyer" and p.lead.consent.voice and p.hidden.quantity == 1
            and p.hidden.budget_ratio >= 1.0 and p.hidden.indecision <= 0.7]
    if not cand:
        pytest.skip("no suitable persona with this seed")
    p = cand[0]
    p.hidden.responsiveness["voice"] = 1.0
    p.hidden.primary_objection = "trust"
    # move clock into the customer's calling hours
    from zoneinfo import ZoneInfo
    while not 9 <= run.now.astimezone(ZoneInfo(p.lead.timezone)).hour < 20:
        client.post(f"/runs/{run_id}/advance", json={"hours": 1}, headers={**h, **key()})
    lid = p.lead.lead_id
    c = client.post("/simulations", json={"lead_id": lid, "opening": "Merhaba, Global Connect'ten arıyorum."},
                    headers={**h, **key()}).json()
    assert c["status"] == "in_progress"
    call = c["call_id"]
    t = client.post(f"/simulations/{call}/turns", json={"text": "Etkinlikten beklentiniz, hedefiniz nedir?"},
                    headers={**h, **key()}).json()
    assert t["customer"]
    from gc_agent.sim.catalog import TICKETS
    q = client.post("/quotes", json={"lead_id": lid, "ticket_code": p.hidden.fit_ticket},
                    headers={**h, **key()}).json()
    t = client.post(f"/simulations/{call}/turns",
                    json={"text": f"Size {TICKETS[p.hidden.fit_ticket]['name']} öneririm: {q['amount']:.2f} {q['currency']}. "
                                  "Etkinlikten 14 gün öncesine kadar iade politikası var."},
                    headers={**h, **key()}).json()
    for _ in range(3):
        if t.get("confirmed_quote_id"):
            break
        t = client.post(f"/simulations/{call}/turns", json={"text": "Teklifi onaylıyor musunuz?"},
                        headers={**h, **key()}).json()
    assert t["confirmed_quote_id"] == q["quote_id"]
    o = client.post("/orders/confirm", json={"lead_id": lid, "quote_id": q["quote_id"]}, headers={**h, **key()})
    assert o.status_code == 200
    dup = client.post("/orders/confirm", json={"lead_id": lid, "quote_id": q["quote_id"]}, headers={**h, **key()})
    assert dup.status_code == 409
