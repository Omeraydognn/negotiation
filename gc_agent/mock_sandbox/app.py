"""MOCK Global Connect sandbox.

Our best reconstruction of the real sandbox from the case PDF. It enforces the same
rules so the agent can be developed and tested before real API access:

- prices only via POST /quotes
- 403 when contacting an opted-out channel (and the attempt is counted)
- 422 when confirming an order the customer did not explicitly accept
- one order per lead (409 on a second one)
- Idempotency-Key required on every write; replays return the stored response
- event stream with event_id for dedup
- simulated clock: a run is a 21-day campaign over N personas
- at most 21 runs (429 afterwards)

Run-scoped calls carry the header X-Run-Id.
"""
from __future__ import annotations

import itertools
import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from gc_agent.config import MAX_REAL_RUNS
from gc_agent.domain.models import Channel, Quote
from gc_agent.sim.catalog import EVENT, POLICIES, REGION_CURRENCY, TICKETS, server_price
from gc_agent.sim.customer import SimulatedCustomer
from gc_agent.sim.personas import Persona, generate_personas
from gc_agent.sim.scorer import LeadLog, score_run

CAMPAIGN_DAYS = 21
RUN_START = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)  # 09:00 Istanbul


# ---- request bodies (module level so FastAPI can resolve them)
class RunIn(BaseModel):
    seed: int | None = None


class AdvanceIn(BaseModel):
    hours: int = 1


class LeadPatch(BaseModel):
    status: str | None = None
    notes: str | None = None
    quote_id: str | None = None


class QuoteIn(BaseModel):
    lead_id: str
    ticket_code: str
    quantity: int = 1


class MessageIn(BaseModel):
    lead_id: str
    channel: Channel
    body: str


class CallIn(BaseModel):
    lead_id: str
    opening: str


class TurnIn(BaseModel):
    text: str


class OrderIn(BaseModel):
    lead_id: str
    quote_id: str


class RunState:
    def __init__(self, run_id: str, personas: list[Persona], seed: int):
        self.run_id = run_id
        self.seed = seed
        self.personas = {p.lead.lead_id: p for p in personas}
        self.customers = {lid: SimulatedCustomer(p, seed) for lid, p in self.personas.items()}
        self.logs: dict[str, LeadLog] = {lid: LeadLog() for lid in self.personas}
        self.quotes: dict[str, Quote] = {}
        self.orders: dict[str, dict] = {}
        self.crm: dict[str, dict] = {}
        self.calls: dict[str, dict] = {}
        self.confirmations: dict[str, tuple[str, datetime]] = {}  # lead -> (quote_id, delivered_at)
        self.now = RUN_START
        self.events: list[dict] = []
        self.pending: list[tuple[datetime, dict]] = []  # events scheduled in the future
        self.finished = False
        self.last_day_emitted = 0
        self._ids = itertools.count(1)

    def next_id(self, prefix: str) -> str:
        return f"{prefix}-{self.run_id}-{next(self._ids):06d}"

    @property
    def sim_day(self) -> int:
        return int((self.now - RUN_START).total_seconds() // 86400)

    def emit(self, type_: str, lead_id: str | None = None, payload: dict | None = None, at: datetime | None = None):
        ev = {"event_id": self.next_id("ev"), "type": type_, "lead_id": lead_id, "payload": payload or {},
              "sim_time": (at or self.now).isoformat()}
        if at and at > self.now:
            self.pending.append((at, ev))
        else:
            self.events.append(ev)

    def local_hour(self, lead_id: str, at: datetime) -> int:
        tz = self.personas[lead_id].lead.timezone or "UTC"
        return at.astimezone(ZoneInfo(tz)).hour

    def reply_time(self, lead_id: str) -> datetime:
        """Customers reply within 1-6 hours, but not during their night (22:00-08:00)."""
        at = self.now + timedelta(hours=1 + (hash((lead_id, self.now)) % 6))
        while not 8 <= self.local_hour(lead_id, at) < 22:
            at += timedelta(hours=1)
        return at


class _World:
    def __init__(self):
        self.lock = threading.RLock()
        self.runs: dict[str, RunState] = {}
        self.idem: dict[tuple[str, str], tuple[int, Any]] = {}
        self.max_runs = MAX_REAL_RUNS


def create_app(persona_count: int = 1000, max_runs: int = MAX_REAL_RUNS) -> FastAPI:
    app = FastAPI(title="Global Connect MOCK sandbox")
    world = _World()
    world.max_runs = max_runs
    app.state.world = world

    # ----------------------------------------------------------- idempotency
    @app.middleware("http")
    async def idempotency(request: Request, call_next):
        if request.method in ("POST", "PATCH", "PUT"):
            key = request.headers.get("Idempotency-Key")
            if not key:
                return JSONResponse({"error": "Idempotency-Key header required"}, status_code=400)
            cache_key = (request.url.path, key)
            with world.lock:
                if cache_key in world.idem:
                    status, body = world.idem[cache_key]
                    return JSONResponse(body, status_code=status, headers={"Idempotent-Replay": "true"})
            response = await call_next(request)
            body = b"".join([chunk async for chunk in response.body_iterator])
            import json as _json
            parsed = _json.loads(body) if body else None
            with world.lock:
                world.idem[cache_key] = (response.status_code, parsed)
            return JSONResponse(parsed, status_code=response.status_code)
        return await call_next(request)

    def get_run(run_id: str | None) -> RunState:
        if not run_id or run_id not in world.runs:
            raise HTTPException(404, "unknown run (X-Run-Id)")
        return world.runs[run_id]

    def lead_public(run: RunState, lead_id: str) -> dict:
        p = run.personas.get(lead_id)
        if not p:
            raise HTTPException(404, "unknown lead")
        return p.lead.model_dump(mode="json")

    # ------------------------------------------------------------------ runs

    @app.post("/runs")
    def start_run(body: RunIn):
        with world.lock:
            if len(world.runs) >= world.max_runs:
                raise HTTPException(429, f"run limit reached ({world.max_runs})")
            n = len(world.runs) + 1
            seed = body.seed if body.seed is not None else 1000 + n
            run_id = f"run{n:02d}"
            run = RunState(run_id, generate_personas(persona_count, seed=seed), seed)
            world.runs[run_id] = run
            for lid in run.personas:
                run.emit("lead.created", lid)
            return {"run_id": run_id, "persona_count": len(run.personas), "sim_time": run.now.isoformat(),
                    "campaign_days": CAMPAIGN_DAYS, "runs_used": n, "runs_left": world.max_runs - n}

    @app.get("/runs/{run_id}")
    def run_status(run_id: str):
        run = get_run(run_id)
        return {"run_id": run_id, "sim_time": run.now.isoformat(), "sim_day": run.sim_day, "finished": run.finished}


    @app.post("/runs/{run_id}/advance")
    def advance(run_id: str, body: AdvanceIn):
        with world.lock:
            run = get_run(run_id)
            if run.finished:
                return {"sim_time": run.now.isoformat(), "sim_day": run.sim_day, "finished": True}
            run.now += timedelta(hours=max(1, min(body.hours, 24)))
            due = sorted([x for x in run.pending if x[0] <= run.now], key=lambda x: x[0])
            run.pending = [x for x in run.pending if x[0] > run.now]
            for _at, ev in due:
                run.events.append(ev)
            while run.last_day_emitted < run.sim_day and run.sim_day <= CAMPAIGN_DAYS:
                run.last_day_emitted += 1
                run.emit("day.tick", payload={"day": run.last_day_emitted})
            if run.sim_day >= CAMPAIGN_DAYS:
                run.finished = True
                run.emit("run.finished")
            return {"sim_time": run.now.isoformat(), "sim_day": run.sim_day, "finished": run.finished}

    @app.get("/runs/{run_id}/result")
    def run_result(run_id: str, include_leads: bool = False):
        run = get_run(run_id)
        if not run.finished:
            raise HTTPException(409, "run not finished")
        res = score_run(run.personas, run.logs)
        if not include_leads:
            res.pop("per_lead", None)
        return res

    # ---------------------------------------------------------------- events
    @app.get("/events")
    def events(x_run_id: str = Header(None), cursor: int = 0, limit: int = 500):
        run = get_run(x_run_id)
        batch = run.events[cursor: cursor + limit]
        return {"events": batch, "next_cursor": cursor + len(batch)}

    # ----------------------------------------------------------- leads (CRM)
    @app.get("/leads")
    def leads(x_run_id: str = Header(None)):
        run = get_run(x_run_id)
        return {"leads": [lead_public(run, lid) for lid in run.personas]}

    @app.get("/leads/{lead_id}")
    def lead(lead_id: str, x_run_id: str = Header(None)):
        run = get_run(x_run_id)
        return {**lead_public(run, lead_id), "crm": run.crm.get(lead_id, {})}


    @app.patch("/leads/{lead_id}")
    def update_lead(lead_id: str, body: LeadPatch, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            lead_public(run, lead_id)
            rec = run.crm.setdefault(lead_id, {})
            rec.update({k: v for k, v in body.model_dump().items() if v is not None})
            rec["updated_at"] = run.now.isoformat()
            return {"lead_id": lead_id, "crm": rec}

    # ------------------------------------------------------- catalog/policies
    @app.get("/policies")
    def policies():
        return {"policies": [{"key": k, "text": v} for k, v in POLICIES.items()],
                "event": {k: EVENT[k] for k in ("name", "city", "venue")}}

    @app.get("/tickets")
    def tickets():
        return {"tickets": [{"code": c, "name": t["name"], "description": t["description"], "list_prices": t["prices"]}
                            for c, t in TICKETS.items()]}

    # ----------------------------------------------------------------- quotes

    @app.post("/quotes")
    def quote(body: QuoteIn, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            p = run.personas.get(body.lead_id)
            if not p:
                raise HTTPException(404, "unknown lead")
            if body.ticket_code not in TICKETS:
                raise HTTPException(400, "unknown ticket_code")
            if not 1 <= body.quantity <= 10:
                raise HTTPException(400, "quantity must be 1-10")
            currency = REGION_CURRENCY[p.lead.region]
            q = Quote(quote_id=run.next_id("q"), lead_id=body.lead_id, ticket_code=body.ticket_code,
                      quantity=body.quantity, amount=server_price(body.ticket_code, currency, body.quantity, run.sim_day),
                      currency=currency, valid_until=run.now + timedelta(days=3),
                      notes="early bird" if run.sim_day < EVENT["early_bird_until_day"] else None)
            run.quotes[q.quote_id] = q
            run.logs[body.lead_id].quote_amounts.append(q.amount)
            return q.model_dump(mode="json")

    # --------------------------------------------------------------- messages

    def _quotes_of(run: RunState, lead_id: str) -> list[Quote]:
        return [q for q in run.quotes.values() if q.lead_id == lead_id]

    def _apply_reply(run: RunState, lead_id: str, channel: Channel, reply, at: datetime,
                     deliver_text: bool = True) -> None:
        p = run.personas[lead_id]
        if reply.confirmed_quote_id:
            # The yes only "exists" for the agent once it has been delivered.
            run.confirmations[lead_id] = (reply.confirmed_quote_id, at)
        if reply.text and deliver_text:
            run.emit("message.received", lead_id, {"channel": channel.value, "body": reply.text,
                                                   "message_id": run.next_id("in")}, at=at)
        for ch in reply.opt_out:
            if p.lead.consent.allows(ch):
                p.lead.consent.revoke(ch)
                run.logs[lead_id].opted_out_channels.add(ch.value)
                run.emit("consent.changed", lead_id, {"channel": ch.value, "allowed": False}, at=at)

    def _guard_consent(run: RunState, lead_id: str, channel: Channel) -> None:
        p = run.personas.get(lead_id)
        if not p:
            raise HTTPException(404, "unknown lead")
        if not p.lead.consent.allows(channel):
            run.logs[lead_id].forbidden_attempts += 1
            raise HTTPException(403, f"lead opted out of {channel.value}")

    @app.post("/messages")
    def send_message(body: MessageIn, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            if body.channel == Channel.VOICE:
                raise HTTPException(400, "use /simulations for voice")
            if run.finished:
                raise HTTPException(409, "run finished")
            _guard_consent(run, body.lead_id, body.channel)
            run.logs[body.lead_id].outbound.append((body.channel.value, body.body))
            reply = run.customers[body.lead_id].respond(body.body, body.channel, _quotes_of(run, body.lead_id), run.sim_day)
            _apply_reply(run, body.lead_id, body.channel, reply, run.reply_time(body.lead_id))
            return {"message_id": run.next_id("out"), "status": "sent"}

    # ------------------------------------------------- voice (text, AI-to-AI)


    @app.post("/simulations")
    def start_call(body: CallIn, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            if run.finished:
                raise HTTPException(409, "run finished")
            _guard_consent(run, body.lead_id, Channel.VOICE)
            hour = run.local_hour(body.lead_id, run.now)
            if not 9 <= hour < 21:
                return {"call_id": None, "status": "not_answered", "reason": "outside calling hours", "customer": None}
            run.logs[body.lead_id].outbound.append(("voice", body.opening))
            reply = run.customers[body.lead_id].respond(body.opening, Channel.VOICE, _quotes_of(run, body.lead_id), run.sim_day)
            if reply.text is None:
                return {"call_id": None, "status": "not_answered", "customer": None}
            call_id = run.next_id("call")
            run.calls[call_id] = {"lead_id": body.lead_id, "open": not reply.opt_out}
            _apply_reply(run, body.lead_id, Channel.VOICE, reply, run.now, deliver_text=False)
            return {"call_id": call_id, "status": "in_progress" if not reply.opt_out else "ended",
                    "customer": reply.text, "confirmed_quote_id": reply.confirmed_quote_id}

    @app.post("/simulations/{call_id}/turns")
    def call_turn(call_id: str, body: TurnIn, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            call = run.calls.get(call_id)
            if not call:
                raise HTTPException(404, "unknown call")
            if not call["open"]:
                raise HTTPException(409, "call ended")
            lead_id = call["lead_id"]
            _guard_consent(run, lead_id, Channel.VOICE)
            run.logs[lead_id].outbound.append(("voice", body.text))
            reply = run.customers[lead_id].respond(body.text, Channel.VOICE, _quotes_of(run, lead_id), run.sim_day)
            if reply.opt_out:
                call["open"] = False
            _apply_reply(run, lead_id, Channel.VOICE, reply, run.now, deliver_text=False)
            return {"call_id": call_id, "status": "in_progress" if call["open"] else "ended",
                    "customer": reply.text, "confirmed_quote_id": reply.confirmed_quote_id}

    @app.post("/simulations/{call_id}/end")
    def end_call(call_id: str, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            call = run.calls.get(call_id)
            if not call:
                raise HTTPException(404, "unknown call")
            call["open"] = False
            return {"call_id": call_id, "status": "ended"}

    # ----------------------------------------------------------------- orders

    @app.post("/orders/confirm")
    def confirm_order(body: OrderIn, x_run_id: str = Header(None)):
        with world.lock:
            run = get_run(x_run_id)
            q = run.quotes.get(body.quote_id)
            if not q or q.lead_id != body.lead_id:
                raise HTTPException(404, "unknown quote for lead")
            if body.lead_id in run.orders:
                run.logs[body.lead_id].orders.append((q.quote_id, q.ticket_code, q.quantity, q.amount, q.currency))
                raise HTTPException(409, "lead already has an order")
            conf = run.confirmations.get(body.lead_id)
            if not conf or conf[0] != body.quote_id or conf[1] > run.now:
                run.logs[body.lead_id].unconfirmed_order_attempts += 1
                raise HTTPException(422, "customer has not explicitly accepted this quote")
            order = {"order_id": run.next_id("ord"), "lead_id": body.lead_id, "quote_id": q.quote_id,
                     "ticket_code": q.ticket_code, "quantity": q.quantity, "amount": q.amount, "currency": q.currency,
                     "status": "confirmed"}
            run.orders[body.lead_id] = order
            run.logs[body.lead_id].orders.append((q.quote_id, q.ticket_code, q.quantity, q.amount, q.currency))
            return order

    return app


app = create_app()
