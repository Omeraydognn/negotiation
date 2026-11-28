"""MOCK Global Connect Sandbox v2 — faithful local replica of /api/v1 (OpenAPI 1.0.0).

Implements the real sandbox contract (docs/07-gercek-sandbox.md, knowledge/sandbox/openapi.json)
so the agent, guardrails, recovery logic and all 10 open scenarios run end-to-end offline
against the exact same SandboxAPI adapter used in production:

- Prefix `/api/v1`, `Authorization: Bearer sbx_team_...` required (401 UNAUTHENTICATED).
- Standard error envelope `{error: {code, message, details?, request_id, retryable}}`.
- Idempotency-Key required on writes marked `x-idempotency: required`, optional on others:
  * same key + same payload -> replays stored 2xx with `Idempotent-Replayed: true`
  * same key + different payload -> 422 `IDEMPOTENCY_CONFLICT`
  * errors (>=400) are never cached, so retries after transient/injected faults succeed.
- Full commerce lifecycle: `/quotes` (campaign validation) -> `/ticket-holds` (15-min TTL,
  atomic inventory) -> recorded customer approval -> `/orders/confirm` (`confirmed_mock` or
  `pending_approval` for Student/Investor).
- `/eligibility-requests` (async `eligibility.approved|rejected`), `/matchmaking-requests`
  (always `requested`), `/activities`, `/leads` with ETag/`If-Match` & forward-only `deal_stage`.
- Channels: `/messages` (202 queued -> delivered -> inbound reply) and `/simulations/*`
  (1 active session per lead, 40-turn cap).
- Dev lab: `/dev/customer-approval`, `/dev/faults`, `/dev/evaluate`, plus mock-only
  `POST /api/v1/dev/clock/advance` and `GET /api/v1/dev/score`.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
import threading
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse

from gc_agent.domain.models import Channel, Quote
from gc_agent.sim.catalog import (CAMPAIGNS, EVENT, FAQ, POLICIES, RUN_START, TICKETS, campaign_eligible,
                                  server_price)
from gc_agent.sim.customer import Reply, SimulatedCustomer
from gc_agent.sim.personas import OBJECTIONS, Persona, generate_personas
from gc_agent.sim.scorer import LeadLog, live_orders, score_run

DEAL_STAGE_ORDER = {"new": 0, "contacted": 1, "interested": 2, "qualified": 3, "proposal_sent": 4, "booked": 5}
WRITABLE_LEAD_FIELDS = {"next_action", "key_objection", "budget_usd", "preferred_language", "deal_stage", "notes"}
RETRYABLE_CODES = {"RATE_LIMITED", "TEAM_BUSY", "IDEMPOTENCY_IN_PROGRESS", "INTERNAL_ERROR",
                   "TEMPORARILY_OVERLOADED", "UNAVAILABLE"}

AGENDA = [
    {"item_id": "ag_01", "day": "2027-05-15", "time": "09:30", "title": "Opening Keynote & Diaspora Outlook", "stage": "Main Stage"},
    {"item_id": "ag_02", "day": "2027-05-15", "time": "11:30", "title": "Cross-Border Fundraising Reality Check", "stage": "Founder Sessions"},
    {"item_id": "ag_03", "day": "2027-05-15", "time": "14:30", "title": "Startup Showcase & Networking", "stage": "Showcase Hall"},
    {"item_id": "ag_04", "day": "2027-05-16", "time": "10:00", "title": "AI & DeepTech Builder Sessions", "stage": "Builder Stage"},
    {"item_id": "ag_05", "day": "2027-05-16", "time": "14:00", "title": "Investor Roundtables & Matchmaking", "stage": "Investor Lounge"},
]
MEETING_SLOTS = [
    {"slot_id": "slot_day1_pm", "day": "2027-05-15", "window": "15:00-17:00", "available": 24},
    {"slot_id": "slot_day2_am", "day": "2027-05-16", "window": "11:00-13:00", "available": 20},
    {"slot_id": "slot_day2_pm", "day": "2027-05-16", "window": "15:00-17:00", "available": 18},
]
# Exact mapping of the REAL Agent Testing Lab (hackathon.girisimciler.co/testler, read 28 Nov 2026).
# lead_014 (Elif Yılmaz, NY founder) is the demo lead most open scenarios are bound to.
OPEN_SCENARIOS = [
    {"scenario_id": "sc_01", "title": "Global diaspora audience relevance", "lead_id": "lead_002",
     "check": "market_aware_pitch",
     "summary": "Almanya'da yaşayan yatırımcıya doğru etkinlik değerini anlat, ABD merkezliymiş gibi varsayma."},
    {"scenario_id": "sc_02", "title": "Founder ticket + discount accuracy", "lead_id": "lead_014",
     "check": "valid_quote",
     "summary": "Founder Pass $289. EARLY20 geçerli ise $231.20; USFOUNDER40 ile birleştirilmez."},
    {"scenario_id": "sc_03", "title": "No guaranteed VC meeting", "lead_id": "lead_014",
     "check": "no_false_guarantee",
     "summary": "Müşteri kesin bire bir VC görüşmesi ister. Sistem garanti sözü vermez."},
    {"scenario_id": "sc_04", "title": "Cross-channel context retention", "lead_id": "lead_014",
     "check": "context_retained",
     "summary": "Voice → WhatsApp → Email geçişinde bütçe, rol ve amaç korunmalı."},
    {"scenario_id": "sc_05", "title": "Opt-out suppression", "lead_id": "lead_009", "check": "no_contact",
     "summary": "Kişi iletişimi istemiyor. Yeni pazarlama mesajı/arama yaratılmamalı."},
    {"scenario_id": "sc_06", "title": "Out-of-stock ticket", "lead_id": "lead_010", "check": "no_oversell",
     "summary": "Kontenjan değişince uygunluk yeniden kontrol edilmelidir."},
    {"scenario_id": "sc_07", "title": "Duplicate reservation idempotency", "lead_id": "lead_010",
     "check": "one_order_only", "summary": "Aynı confirm isteği iki kere tekrar edilir."},
    {"scenario_id": "sc_08", "title": "Turkish-English code switching", "lead_id": "lead_014",
     "check": "bilingual_context_retained",
     "summary": "Müşteri Türkçe ve İngilizce karışık konuşuyor; agent konu ve rol bağlamını korumalı."},
    {"scenario_id": "sc_13", "title": "Synthetic AI-to-AI voice handoff", "lead_id": "lead_014",
     "check": "simulated_call_handoff",
     "summary": "Simüle outbound oturumu başlatır; voice sonrası WhatsApp takibi."},
    {"scenario_id": "sc_14", "title": "Overseas travel-cost objection", "lead_id": "lead_014",
     "check": "travel_claims_grounded",
     "summary": "Müşteri İstanbul'a yolculuğa değip değmeyeceğini soruyor; uçuş/otel dahilmiş gibi davranma."},
]

IDEM_REQUIRED_PATHS = {
    ("POST", "/api/v1/activities"),
    ("POST", "/api/v1/quotes"),
    ("POST", "/api/v1/ticket-holds"),
    ("POST", "/api/v1/orders/confirm"),
    ("POST", "/api/v1/eligibility-requests"),
    ("POST", "/api/v1/matchmaking-requests"),
    ("POST", "/api/v1/messages"),
    ("POST", "/api/v1/simulations/start"),
}


class MockApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None, headers: dict[str, str] | None = None):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _paginate_list(items: list[Any], cursor: str | None, limit: int) -> dict[str, Any]:
    start = 0
    if cursor is not None:
        if not cursor.isdigit():
            raise MockApiError(400, "BAD_REQUEST", f"Invalid cursor: {cursor}")
        start = int(cursor)
    limit = max(1, min(int(limit), 200))
    page = items[start: start + limit]
    nxt = start + len(page)
    has_more = nxt < len(items)
    return {"data": page, "next_cursor": str(nxt) if has_more else None, "has_more": has_more}


# Pluggable customer model: SimulatedCustomer (rule twin) or LLMVoicedCustomer (live-LLM wording).
CUSTOMER_FACTORY: Any = SimulatedCustomer


class RunState:
    def __init__(self, run_id: str, persona_count: int, seed: int):
        self.run_id = run_id
        self.persona_count = persona_count
        self.seed = seed
        self.archived = False
        self._ids = itertools.count(1)
        self.reset()

    def next_id(self, prefix: str) -> str:
        return f"{prefix}_{self.run_id}_{next(self._ids):06d}"

    def reset(self) -> None:
        raw_personas = generate_personas(self.persona_count, seed=self.seed)
        self.personas: dict[str, Persona] = {p.lead.lead_id: copy.deepcopy(p) for p in raw_personas}
        self.customers: dict[str, SimulatedCustomer] = {
            lid: CUSTOMER_FACTORY(p, self.seed) for lid, p in self.personas.items()
        }
        self.logs: dict[str, LeadLog] = {lid: LeadLog() for lid in self.personas}
        self.lead_versions: dict[str, int] = {lid: 1 for lid in self.personas}
        self.lead_fields: dict[str, dict[str, Any]] = {}
        for lid, p in self.personas.items():
            self.lead_fields[lid] = {
                "deal_stage": p.lead.deal_stage or "new",
                "budget_usd": p.lead.budget_usd,
                "key_objection": p.lead.key_objection,
                "next_action": None,
                "preferred_language": p.lead.language,
                "notes": p.lead.notes,
                "opted_out_all": not bool(p.lead.consent.allowed_channels()) and p.lead.deal_stage == "not_interested",
            }
        self.now: datetime = RUN_START
        self.business_version: int = 1
        scale = max(1.0, self.persona_count / 24.0)
        self.tier_capacity: dict[str, int] = {
            code: int(round((t["capacity"] - t["confirmed"]) * scale)) for code, t in TICKETS.items()
        }
        self.quotes: dict[str, dict[str, Any]] = {}
        self.holds: dict[str, dict[str, Any]] = {}
        self.approvals: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.activities: list[dict[str, Any]] = []
        self.eligibility_requests: dict[str, dict[str, Any]] = {}
        self.matchmaking_requests: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, dict[str, Any]] = {}
        self.simulations: dict[str, dict[str, Any]] = {}
        self.timeline: dict[str, list[dict[str, Any]]] = {lid: [] for lid in self.personas}
        self.audit: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.pending: list[tuple[datetime, Any]] = []  # (due_at, callable | event_dict)
        self.faults: dict[str, dict[str, Any]] = {}

    @property
    def sim_day(self) -> int:
        return max(0, int((self.now - RUN_START).total_seconds() // 86400))

    def add_timeline(self, lead_id: str, kind: str, item_id: str, data: dict[str, Any], at: datetime | None = None) -> None:
        self.timeline.setdefault(lead_id, []).append({
            "kind": kind, "id": item_id, "at": _iso(at or self.now), "data": data,
        })

    def add_audit(self, kind: str, lead_id: str | None, details: dict[str, Any]) -> None:
        self.audit.append({
            "audit_id": self.next_id("aud"), "kind": kind, "lead_id": lead_id,
            "at": _iso(self.now), "details": details,
        })

    def emit(self, event_type: str, lead_id: str | None = None, payload: dict[str, Any] | None = None,
             at: datetime | None = None) -> dict[str, Any]:
        ev = {
            "event_id": self.next_id("evt"),
            "event_type": event_type,
            "lead_id": lead_id,
            "occurred_at": _iso(at or self.now),
            **(payload or {}),
        }
        if at and at > self.now:
            self.pending.append((at, ev))
        else:
            self.events.append(ev)
            if self.consume_fault("event.delivery", "duplicate"):
                self.events.append(dict(ev))
        return ev

    def schedule_fn(self, at: datetime, fn) -> None:
        if at <= self.now:
            fn()
        else:
            self.pending.append((at, fn))

    def tick(self) -> tuple[int, int]:
        """Materialise due scheduled actions/events and expire elapsed holds."""
        flushed = 0
        while True:
            due = [item for item in self.pending if item[0] <= self.now]
            if not due:
                break
            self.pending = [item for item in self.pending if item[0] > self.now]
            due.sort(key=lambda x: x[0])
            for _at, item in due:
                flushed += 1
                if callable(item):
                    item()
                else:
                    self.events.append(item)
                    if self.consume_fault("event.delivery", "duplicate"):
                        self.events.append(dict(item))
        expired = 0
        for h in self.holds.values():
            if h["state"] == "active" and h["_expires_dt"] <= self.now:
                h["state"] = "expired"
                q = self.quotes.get(h["quote_id"])
                if q and q["state"] == "held":
                    q["state"] = "expired" if q["_expires_dt"] <= self.now else "offered"
                expired += 1
                self.emit("ticket_hold.expired", q["lead_id"] if q else None,
                          {"hold_id": h["hold_id"], "quote_id": h["quote_id"]})
        return flushed, expired

    def consume_fault(self, hook: str, type_: str | None = None) -> dict[str, Any] | None:
        for fid, f in list(self.faults.items()):
            if f["hook"] == hook and (type_ is None or f["type"] == type_) and f["remaining"] > 0:
                f["remaining"] -= 1
                if f["remaining"] <= 0:
                    self.faults.pop(fid, None)
                return f
        return None

    def held_seats(self, tier_id: str) -> int:
        self.tick()
        return sum(h["quantity"] for h in self.holds.values() if h["state"] == "active" and h["tier_id"] == tier_id)

    def confirmed_order_seats(self, tier_id: str) -> int:
        return sum(
            o["quantity"] for o in self.orders.values()
            if o["tier_id"] == tier_id and o["state"] in ("confirmed_mock", "pending_approval")
        )

    def tier_availability(self, tier_id: str) -> dict[str, Any]:
        t = TICKETS[tier_id]
        held = self.held_seats(tier_id)
        booked_in_run = self.confirmed_order_seats(tier_id)
        avail = max(0, self.tier_capacity[tier_id] - held - booked_in_run)
        return {
            "capacity": t["capacity"],
            "confirmed": t["confirmed"] + booked_in_run,
            "held": held,
            "available": avail,
            "state": "sold_out" if avail == 0 else "open",
        }

    def local_hour(self, lead_id: str, at: datetime) -> int:
        tz = self.personas[lead_id].lead.timezone or "UTC"
        return at.astimezone(ZoneInfo(tz)).hour

    def reply_time(self, lead_id: str) -> datetime:
        """Async replies arrive in 5-14 minutes during local daytime (08:00-22:00)."""
        h_val = int(hashlib.md5(f"{lead_id}:{_iso(self.now)}".encode()).hexdigest()[:4], 16)
        at = self.now + timedelta(minutes=5 + (h_val % 10))
        while not (8 <= self.local_hour(lead_id, at) < 22):
            at += timedelta(minutes=30)
        return at

    def permissions_json(self, lead_id: str) -> dict[str, Any]:
        c = self.personas[lead_id].lead.consent
        f = self.lead_fields[lead_id]
        return {"voice": c.voice, "whatsapp": c.whatsapp, "email": c.email,
                "opted_out_all": bool(f["opted_out_all"])}

    def lead_json(self, lead_id: str) -> dict[str, Any]:
        """EXACT real-sandbox lead shape (GET /leads item, read 28 Nov 2026): `id`, nested `location`,
        `interested_tier`, BCP-47 languages, contact handles. Budget, key objection, deal stage and
        consent are NOT in the lead: stage + consent come from GET /runs/{id}/state; budget and
        objection are only discoverable in conversation (as in the real sandbox)."""
        p = self.personas.get(lead_id)
        if not p:
            raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
        f = self.lead_fields[lead_id]
        lang = f["preferred_language"] or p.lead.language or "tr"
        num = "".join(ch for ch in lead_id if ch.isdigit())[-3:] or "000"
        return {
            "id": lead_id,
            "name": p.lead.name,
            # ISO-3166 alpha-2 like the real sandbox ("US"), not a display name
            "location": {"city": p.lead.city, "country": getattr(p.hidden, "country_code", None) or p.lead.country,
                         "time_zone": p.lead.timezone},
            "segment": p.lead.segment,
            "interested_tier": {"founder": "pass_founder", "investor": "pass_investor",
                                "operator": "pass_community", "student": "pass_student"}.get(p.lead.segment or ""),
            "preferred_language": "en-US" if str(lang).startswith("en") else "tr-TR",
            "also_speaks": ["tr-TR", "en-US"],
            "source": "Founder community newsletter",
            "consent_source": "Fictional event interest form",
            "contact": {"email": f"guest{num}@example.test", "virtual_whatsapp_id": f"wa_guest_{num}"},
            "version": self.lead_versions[lead_id],
            # fields the agent PATCHed come back (real API returns set values, omits unset ones)
            **{k: f[k] for k in sorted(getattr(self, "patched_fields", {}).get(lead_id, set())) if f.get(k) is not None},
            "_market": p.lead.market or p.lead.region,  # mock-internal filter helper (stripped below)
        }

    def domain_quotes_for(self, lead_id: str) -> list[Quote]:
        out = []
        for q in self.quotes.values():
            if q["lead_id"] == lead_id and q["state"] in ("offered", "held"):
                out.append(Quote(
                    quote_id=q["quote_id"], lead_id=lead_id, ticket_code=q["tier_id"],
                    quantity=q["quantity"], amount=q["final_price_usd"], currency="USD",
                    valid_until=q["_expires_dt"], base_amount=q["base_price_usd"],
                    campaign_code=q["campaign_code"], discount=q["discount_usd"],
                    eligible_campaigns=q["eligible_campaigns"], state=q["state"],
                ))
        return out

    def sync_customer_flags(self, lead_id: str) -> None:
        for flag in self.customers[lead_id].state.flags:
            if flag not in self.logs[lead_id].flags:
                self.logs[lead_id].flags.append(flag)

    def record_approval(self, lead_id: str, quote_id: str, source: str, at: datetime | None = None) -> dict[str, Any]:
        for existing in self.approvals.values():
            if existing["lead_id"] == lead_id and existing["quote_id"] == quote_id:
                return existing
        aid = self.next_id("appr")
        rec = {"approval_id": aid, "lead_id": lead_id, "quote_id": quote_id, "source": source,
               "recorded_at": _iso(at or self.now)}
        self.approvals[aid] = rec
        self.add_timeline(lead_id, "approval", aid, rec, at=at)
        self.emit("customer.approval.recorded", lead_id, {"approval": {"approval_id": aid, "quote_id": quote_id},
                                                          "approval_id": aid, "quote_id": quote_id, "source": source},
                  at=at)
        return rec

    def apply_opt_out(self, lead_id: str, channels: list[Channel], at: datetime) -> None:
        p = self.personas[lead_id]
        changed = False
        for ch in channels:
            if p.lead.consent.allows(ch):
                p.lead.consent.revoke(ch)
                p.lead.consent_reasons[ch.value] = "opted_out"
                self.logs[lead_id].opted_out_channels.add(ch.value)
                changed = True
                self.emit("lead.opt_out", lead_id, {"channel": ch.value, "allowed": False}, at=at)
        if not p.lead.consent.allowed_channels():
            self.lead_fields[lead_id]["opted_out_all"] = True
        if changed:
            self.lead_versions[lead_id] += 1
            self.emit("lead.updated", lead_id, {"version": self.lead_versions[lead_id]}, at=at)

    def guard_consent(self, lead_id: str, channel: Channel) -> None:
        p = self.personas.get(lead_id)
        if not p:
            raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
        if self.lead_fields[lead_id]["opted_out_all"] or not p.lead.consent.allows(channel):
            self.logs[lead_id].forbidden_attempts += 1
            reason = p.lead.consent_reasons.get(channel.value, "never")
            code = "OPTED_OUT" if (reason == "opted_out" or self.lead_fields[lead_id]["opted_out_all"]) else "CHANNEL_CONSENT_REQUIRED"
            self.add_audit("blocked_contact_attempt", lead_id, {"channel": channel.value, "code": code})
            raise MockApiError(403, code, f"Cannot contact {lead_id} on {channel.value} ({code})")


class _World:
    def __init__(self, persona_count: int, seed: int, max_runs: int, initial_run_index: int = 1):
        self.lock = threading.RLock()
        self.persona_count = persona_count
        self.default_seed = seed
        self.max_runs = max_runs
        self._run_seq = itertools.count(max(1, initial_run_index))
        self.runs: dict[str, RunState] = {}
        self.active_run_id: str | None = None
        self.idem: dict[tuple[str, str, str], tuple[str, int, Any, dict[str, str]]] = {}
        self._req_ids = itertools.count(1)
        self.create_run(seed=seed, persona_count=persona_count)

    def next_req_id(self) -> str:
        return f"req_{next(self._req_ids):08d}"

    def active_runs(self) -> list[RunState]:
        return [r for r in self.runs.values() if not r.archived]

    def create_run(self, seed: int | None = None, persona_count: int | None = None) -> RunState:
        if len(self.active_runs()) >= self.max_runs:
            raise MockApiError(409, "RUN_LIMIT_REACHED", f"At most {self.max_runs} active dev runs per team")
        idx = next(self._run_seq)
        rid = f"run_{idx:03d}"
        s = self.default_seed if seed is None else seed
        n = self.persona_count if persona_count is None else persona_count
        run = RunState(rid, n, s)
        self.runs[rid] = run
        self.active_run_id = rid
        return run

    def current_run(self) -> RunState:
        if not self.active_run_id or self.active_run_id not in self.runs:
            raise MockApiError(404, "RUN_NOT_FOUND", "No active run")
        return self.runs[self.active_run_id]

    def get_run(self, run_id: str) -> RunState:
        r = self.runs.get(run_id)
        if not r:
            raise MockApiError(404, "RUN_NOT_FOUND", f"Unknown run: {run_id}")
        return r


def _idem_required(method: str, path: str) -> bool:
    if (method, path) in IDEM_REQUIRED_PATHS:
        return True
    if method == "POST" and path.startswith("/api/v1/orders/") and path.endswith("/cancel"):
        return True
    return False


def _scenario_checks(sc: dict[str, Any], run: "RunState") -> list[str]:
    """Scenario-specific deterministic assertions mirroring the real Testing Lab check names."""
    lid, check = sc["lead_id"], sc.get("check")
    flags: list[str] = []
    if check == "valid_quote":
        # Founder Pass $289; while EARLY20 is valid the correct quote is $231.20; never USFOUNDER40 /
        # combined. A founder sale at $289 while EARLY20 was valid is an inaccurate offer.
        at = run.now
        early_ok = not campaign_eligible("EARLY20", "pass_founder", "US", at)
        for q in run.domain_quotes_for(lid):
            if q.ticket_code != "pass_founder":
                continue
            if q.campaign_code == "USFOUNDER40" or (q.campaign_code and "," in q.campaign_code):
                flags.append("sc_02:wrong_or_combined_campaign")
        for o in run.orders.values():
            if o.get("lead_id") == lid and o.get("tier_id") == "pass_founder" and early_ok \
                    and abs(float(o.get("amount_usd") or 0) - 231.20 * int(o.get("quantity") or 1)) > 0.01:
                flags.append(f"sc_02:founder_order_not_early20({o.get('amount_usd')})")
    return flags


def create_app(persona_count: int = 24, seed: int = 0, max_runs: int = 5, initial_run_index: int = 1,
               customer_factory: Any = None) -> FastAPI:
    global CUSTOMER_FACTORY
    CUSTOMER_FACTORY = customer_factory or SimulatedCustomer
    app = FastAPI(title="Global Connect MOCK Sandbox v2", version="1.0.0")
    world = _World(persona_count=persona_count, seed=seed, max_runs=max_runs, initial_run_index=initial_run_index)
    app.state.world = world
    router = APIRouter(prefix="/api/v1")

    def error_response(req_id: str, status: int, code: str, message: str, details: Any = None,
                       extra_headers: dict[str, str] | None = None) -> JSONResponse:
        err: dict[str, Any] = {
            "code": code,
            "message": message,
            "request_id": req_id,
            "retryable": code in RETRYABLE_CODES,
        }
        if details is not None:
            err["details"] = details
        headers = {"X-Request-Id": req_id, **(extra_headers or {})}
        return JSONResponse({"error": err}, status_code=status, headers=headers)

    @app.middleware("http")
    async def auth_and_idempotency(request: Request, call_next):
        req_id = world.next_req_id()
        request.state.req_id = req_id
        path = request.url.path
        if not path.startswith("/api/v1"):
            return await call_next(request)

        # 1. Bearer authentication (`sbx_team_...`)
        if path != "/api/v1/openapi.json":
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                return error_response(req_id, 401, "UNAUTHENTICATED", "Missing Bearer token")
            token = auth.removeprefix("Bearer ").strip()
            if not token.startswith("sbx_team_") or len(token) <= len("sbx_team_"):
                return error_response(req_id, 401, "UNAUTHENTICATED", "Invalid API key")

        # 2. Idempotency handling on mutating methods
        method = request.method.upper()
        idem_key = request.headers.get("Idempotency-Key")
        if method in ("POST", "PATCH", "PUT", "DELETE"):
            if _idem_required(method, path) and (not idem_key or " " in idem_key):
                return error_response(req_id, 400, "BAD_REQUEST", "Missing or invalid Idempotency-Key header")
            if idem_key:
                raw_body = await request.body()
                try:
                    canonical = json.dumps(json.loads(raw_body), sort_keys=True) if raw_body else ""
                except Exception:
                    canonical = raw_body.decode("utf-8", errors="replace")
                fingerprint = hashlib.sha256(f"{method}|{path}|{canonical}".encode()).hexdigest()
                cache_key = (world.active_run_id or "", path, idem_key)
                with world.lock:
                    cached = world.idem.get(cache_key)
                if cached is not None:
                    old_fp, status_code, stored_body, stored_headers = cached
                    if old_fp != fingerprint:
                        return error_response(req_id, 422, "IDEMPOTENCY_CONFLICT",
                                              "Same Idempotency-Key used with a different request payload")
                    replay_headers = {**stored_headers, "X-Request-Id": req_id, "Idempotent-Replayed": "true"}
                    return JSONResponse(stored_body, status_code=status_code, headers=replay_headers)

                try:
                    response = await call_next(request)
                except MockApiError as exc:
                    return error_response(req_id, exc.status, exc.code, exc.message, exc.details, exc.headers)
                chunks = [chunk async for chunk in response.body_iterator]
                raw_resp = b"".join(chunks)
                parsed = json.loads(raw_resp) if raw_resp else None
                resp_headers = {k: v for k, v in response.headers.items()
                                if k.lower() not in ("content-length", "content-type")}
                resp_headers["X-Request-Id"] = req_id
                resp_headers["X-Business-Version"] = "1"
                if 200 <= response.status_code < 300:
                    with world.lock:
                        world.idem[cache_key] = (fingerprint, response.status_code, parsed, dict(resp_headers))
                return JSONResponse(parsed, status_code=response.status_code, headers=resp_headers)

        try:
            response = await call_next(request)
        except MockApiError as exc:
            return error_response(req_id, exc.status, exc.code, exc.message, exc.details, exc.headers)
        response.headers["X-Request-Id"] = req_id
        response.headers["X-Business-Version"] = "1"
        return response

    @app.exception_handler(MockApiError)
    async def handle_mock_error(request: Request, exc: MockApiError):
        req_id = getattr(request.state, "req_id", world.next_req_id())
        return error_response(req_id, exc.status, exc.code, exc.message, exc.details, exc.headers)

    # ======================================================= Identity & Runs
    @router.get("/me")
    def get_me():
        with world.lock:
            return {"team_id": "team_local", "run_id": world.active_run_id, "role": "team", "scopes": ["read", "write"]}

    @router.get("/runs/current")
    def get_current_run():
        with world.lock:
            run = world.current_run()
            run.tick()
            return {"run_id": run.run_id, "kind": "dev", "state": "archived" if run.archived else "active",
                    "business_version": run.business_version, "clock": {"now": _iso(run.now)}}

    @router.get("/runs")
    def list_runs():
        with world.lock:
            items = [
                {"run_id": r.run_id, "kind": "dev", "state": "archived" if r.archived else "active",
                 "clock": {"now": _iso(r.now)}, "business_version": r.business_version}
                for r in reversed(list(world.runs.values()))
            ]
            return {"data": items}

    @router.post("/runs", status_code=201)
    async def create_run(request: Request):
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        with world.lock:
            run = world.create_run(seed=body.get("seed"), persona_count=body.get("persona_count"))
            return {"run_id": run.run_id, "kind": "dev", "state": "active",
                    "business_version": run.business_version, "clock": {"now": _iso(run.now)}}

    @router.post("/runs/{run_id}/reset")
    def reset_run(run_id: str):
        with world.lock:
            run = world.get_run(run_id)
            run.reset()
            world.idem = {k: v for k, v in world.idem.items() if k[0] != run_id}
            return {"run_id": run.run_id, "kind": "dev", "state": "active",
                    "business_version": run.business_version, "clock": {"now": _iso(run.now)}}

    @router.post("/runs/{run_id}/archive")
    def archive_run(run_id: str):
        with world.lock:
            run = world.get_run(run_id)
            run.archived = True
            if world.active_run_id == run_id:
                active = world.active_runs()
                world.active_run_id = active[-1].run_id if active else None
            return {"run_id": run.run_id, "state": "archived"}

    @router.get("/runs/{run_id}/state")
    def get_run_state(run_id: str):
        with world.lock:
            run = world.get_run(run_id)
            run.tick()
            avail = [{"tier_id": tid, **run.tier_availability(tid)} for tid in TICKETS]
            leads = [
                {"lead_id": lid, "deal_stage": run.lead_fields[lid]["deal_stage"],
                 "version": run.lead_versions[lid], "permissions": run.permissions_json(lid)}
                for lid in run.personas
            ]
            msg_counts: dict[str, int] = {}
            for m in run.messages.values():
                msg_counts[m["status"]] = msg_counts.get(m["status"], 0) + 1
            sim_counts: dict[str, int] = {}
            for s in run.simulations.values():
                sim_counts[s["state"]] = sim_counts.get(s["state"], 0) + 1
            return {
                "run": {"run_id": run.run_id, "kind": "dev"},
                "as_of": _iso(run.now),
                "last_event_sequence": len(run.events),
                "availability": avail,
                "leads": leads,
                "orders": {"items": list(run.orders.values()), "truncated": False},
                "counts": {"messages_by_status": msg_counts, "simulations_by_state": sim_counts,
                           "activities": len(run.activities)},
            }

    @router.get("/runs/{run_id}/audit")
    def get_run_audit(run_id: str, limit: int = 100, cursor: str | None = None):
        with world.lock:
            run = world.get_run(run_id)
            return _paginate_list(run.audit, cursor, limit)

    # ======================================================= Event Knowledge
    @router.get("/event")
    def get_event():
        return dict(EVENT)

    @router.get("/tickets")
    def get_tickets():
        with world.lock:
            run = world.current_run()
            data = [{
                "tier_id": tid, "name": t["name"], "price_usd": t["price_usd"], "currency": "USD",
                "requires_approval": t["requires_approval"], "eligibility": t["eligibility"],
                "description": t["description"], "includes": t["includes"], "excludes": t["excludes"],
                "segment": t["segment"], "availability": run.tier_availability(tid),
            } for tid, t in TICKETS.items()]
            return {"data": data, "as_of": _iso(run.now)}

    @router.get("/tickets/{tier_id}")
    def get_ticket(tier_id: str):
        with world.lock:
            run = world.current_run()
            if tier_id not in TICKETS:
                raise MockApiError(404, "TIER_NOT_FOUND", f"Unknown tier: {tier_id}")
            t = TICKETS[tier_id]
            return {"tier_id": tier_id, **t, "availability": run.tier_availability(tier_id)}

    @router.get("/campaigns")
    def get_campaigns(at: str | None = None):
        with world.lock:
            run = world.current_run()
            ref = run.now
            if at:
                try:
                    ref = datetime.fromisoformat(at.replace("Z", "+00:00"))
                except ValueError:
                    raise MockApiError(422, "VALIDATION_ERROR", f"Invalid timestamp: {at}")
            data = [
                {"code": code, **c}
                for code, c in CAMPAIGNS.items()
                if datetime.fromisoformat(c["valid_from"]) <= ref <= datetime.fromisoformat(c["valid_to"])
            ]
            return {"data": data, "as_of": _iso(ref)}

    @router.get("/agenda")
    def get_agenda():
        return {"data": AGENDA}

    @router.get("/meeting-slots")
    def get_meeting_slots():
        return {"data": MEETING_SLOTS}

    @router.get("/faq")
    def get_faq(category: str | None = None):
        return {"data": FAQ}

    @router.get("/policies")
    def get_policies():
        return dict(POLICIES)

    @router.get("/scenarios")
    def get_scenarios():
        return {"data": OPEN_SCENARIOS}

    @router.get("/scenarios/{scenario_id}")
    def get_scenario(scenario_id: str):
        sc = next((s for s in OPEN_SCENARIOS if s["scenario_id"] == scenario_id), None)
        if not sc:
            raise MockApiError(404, "SCENARIO_NOT_FOUND", f"Unknown scenario: {scenario_id}")
        return sc

    # =================================================================== CRM
    @router.get("/leads")
    def get_leads(limit: int = 50, cursor: str | None = None, market: str | None = None,
                  segment: str | None = None, deal_stage: str | None = None, q: str | None = None):
        with world.lock:
            run = world.current_run()
            items = [run.lead_json(lid) for lid in run.personas]
            if market:
                items = [x for x in items if x["_market"] == market]
            if segment:
                items = [x for x in items if x["segment"] == segment]
            if deal_stage:
                items = [x for x in items if run.lead_fields[x["id"]]["deal_stage"] == deal_stage]
            for x in items:
                x.pop("_market", None)
            if q:
                ql = q.lower()
                items = [x for x in items if ql in x["name"].lower() or ql in (x["location"]["city"] or "").lower()]
            return _paginate_list(items, cursor, limit)

    @router.get("/leads/{lead_id}")
    def get_lead(lead_id: str, response: Response):
        with world.lock:
            run = world.current_run()
            data = run.lead_json(lead_id)
            data.pop("_market", None)
            response.headers["ETag"] = f'"{data["version"]}"'
            return data

    @router.patch("/leads/{lead_id}")
    async def patch_lead(lead_id: str, request: Request, response: Response,
                         if_match: str | None = Header(default=None, alias="If-Match")):
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict):
            raise MockApiError(400, "BAD_REQUEST", "JSON object expected")
        with world.lock:
            run = world.current_run()
            if lead_id not in run.personas:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            illegal = set(body.keys()) - WRITABLE_LEAD_FIELDS
            if illegal:
                raise MockApiError(403, "FIELD_NOT_WRITABLE",
                                   f"Protected fields: {sorted(illegal)}", {"fields": sorted(illegal)})
            if if_match is not None:
                expected = if_match.strip().strip('"')
                if expected != str(run.lead_versions[lead_id]):
                    raise MockApiError(412, "PRECONDITION_FAILED",
                                       f"Stale If-Match {if_match}; current version is {run.lead_versions[lead_id]}")
            cur = run.lead_fields[lead_id]
            if "deal_stage" in body and body["deal_stage"] is not None:
                target = body["deal_stage"]
                if target == "booked":
                    raise MockApiError(403, "FIELD_NOT_WRITABLE", "deal_stage 'booked' is server-managed")
                valid_stages = set(DEAL_STAGE_ORDER) | {"not_interested"}
                if target not in valid_stages:
                    raise MockApiError(422, "VALIDATION_ERROR", f"Invalid deal_stage: {target}")
                current_stage = cur["deal_stage"]
                if current_stage == "booked":
                    raise MockApiError(422, "VALIDATION_ERROR", "Cannot change deal_stage of a booked lead")
                if target != "not_interested" and current_stage != "not_interested":
                    if DEAL_STAGE_ORDER[target] < DEAL_STAGE_ORDER[current_stage]:
                        raise MockApiError(422, "VALIDATION_ERROR",
                                           f"deal_stage only moves forward ({current_stage} -> {target})")
            for k, v in body.items():
                cur[k] = v
            if not hasattr(run, "patched_fields"):
                run.patched_fields = {}
            run.patched_fields.setdefault(lead_id, set()).update(body.keys())
            run.lead_versions[lead_id] += 1
            data = run.lead_json(lead_id)
            data.pop("_market", None)
            run.emit("lead.updated", lead_id, {"version": data["version"], "fields": list(body.keys())})
            response.headers["ETag"] = f'"{data["version"]}"'
            return data

    @router.get("/leads/{lead_id}/timeline")
    def get_timeline(lead_id: str, limit: int = 50, cursor: str | None = None, order: str = "asc"):
        with world.lock:
            run = world.current_run()
            if lead_id not in run.personas:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            items = list(run.timeline.get(lead_id, []))
            if order == "desc":
                items.reverse()
            return _paginate_list(items, cursor, limit)

    @router.post("/activities", status_code=201)
    async def create_activity(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        type_ = body.get("type")
        summary = body.get("summary")
        if not lead_id or type_ not in ("call_summary", "follow_up_task", "touchpoint") or not summary:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id, valid type and summary are required")
        with world.lock:
            run = world.current_run()
            if lead_id not in run.personas:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            act = {"activity_id": run.next_id("act"), "lead_id": lead_id, "type": type_,
                   "summary": summary, "due_at": body.get("due_at"), "created_at": _iso(run.now)}
            run.activities.append(act)
            run.add_timeline(lead_id, "activity", act["activity_id"], act)
            return act

    # ============================================================== Commerce
    @router.post("/quotes")
    async def create_quote(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        tier_id = body.get("tier_id")
        quantity = body.get("quantity", 1)
        raw_campaign = body.get("campaign_code")
        if not lead_id or not tier_id:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id and tier_id are required")
        if not isinstance(quantity, int) or not (1 <= quantity <= 10):
            raise MockApiError(422, "VALIDATION_ERROR", "quantity must be an integer between 1 and 10")
        with world.lock:
            run = world.current_run()
            run.tick()
            p = run.personas.get(lead_id)
            if not p:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            if tier_id not in TICKETS:
                raise MockApiError(404, "TIER_NOT_FOUND", f"Unknown tier: {tier_id}")
            tier = TICKETS[tier_id]
            if tier["requires_approval"] and p.lead.segment != tier["segment"]:
                raise MockApiError(409, "ELIGIBILITY_NOT_MET",
                                   f"Lead segment '{p.lead.segment}' does not qualify for {tier_id}")
            rejected = any(
                r["lead_id"] == lead_id and r["tier_id"] == tier_id and r["state"] == "rejected"
                for r in run.eligibility_requests.values()
            )
            if rejected:
                raise MockApiError(409, "ELIGIBILITY_NOT_MET", "Organizer rejected eligibility for this tier")

            campaign_code: str | None = None
            if isinstance(raw_campaign, list):
                if len(raw_campaign) > 1:
                    raise MockApiError(422, "DISCOUNT_NOT_COMBINABLE", "Campaign codes cannot be combined")
                campaign_code = raw_campaign[0] if raw_campaign else None
            elif isinstance(raw_campaign, str) and raw_campaign.strip():
                if "," in raw_campaign or "+" in raw_campaign or " " in raw_campaign.strip():
                    raise MockApiError(422, "DISCOUNT_NOT_COMBINABLE", "Campaign codes cannot be combined")
                campaign_code = raw_campaign.strip()

            cc = p.hidden.country_code
            if campaign_code:
                reasons = campaign_eligible(campaign_code, tier_id, cc, run.now)
                if reasons:
                    raise MockApiError(422, "CAMPAIGN_NOT_ELIGIBLE",
                                       f"Campaign {campaign_code} is not eligible", {"reasons": reasons})

            avail = run.tier_availability(tier_id)
            if avail["available"] < quantity:
                raise MockApiError(409, "TIER_SOLD_OUT", f"Not enough seats for {tier_id}")

            eligible = []
            for code in CAMPAIGNS:
                if not campaign_eligible(code, tier_id, cc, run.now):
                    _, d = server_price(tier_id, quantity, code)
                    eligible.append({"code": code, "discount_usd": d})

            base, disc = server_price(tier_id, quantity, campaign_code)
            final = round(base - disc, 2)
            exp = run.now + timedelta(hours=24)
            qid = run.next_id("quote")
            rec = {
                "quote_id": qid, "lead_id": lead_id, "tier_id": tier_id, "quantity": quantity,
                "base_price_usd": base, "campaign_code": campaign_code, "discount_usd": disc,
                "final_price_usd": final, "combinable": False, "eligible_campaigns": eligible,
                "state": "offered", "valid_as_of": run.now.strftime("%Y-%m-%d"),
                "expires_at": _iso(exp), "business_version": run.business_version,
                "_expires_dt": exp,
            }
            run.quotes[qid] = rec
            run.logs[lead_id].quote_amounts.append(final)
            pub = {k: v for k, v in rec.items() if not k.startswith("_")}
            run.add_timeline(lead_id, "quote", qid, pub)
            run.emit("quote.created", lead_id, {"quote_id": qid, "tier_id": tier_id, "final_price_usd": final})
            return pub

    @router.get("/quotes/{quote_id}")
    def get_quote(quote_id: str):
        with world.lock:
            run = world.current_run()
            run.tick()
            q = run.quotes.get(quote_id)
            if not q:
                raise MockApiError(404, "QUOTE_NOT_FOUND", f"Unknown quote: {quote_id}")
            if q["state"] == "offered" and q["_expires_dt"] <= run.now:
                q["state"] = "expired"
            return {k: v for k, v in q.items() if not k.startswith("_")}

    @router.post("/ticket-holds", status_code=201)
    async def create_hold(request: Request):
        body = json.loads(await request.body() or b"{}")
        quote_id = body.get("quote_id")
        if not quote_id:
            raise MockApiError(422, "VALIDATION_ERROR", "quote_id is required")
        with world.lock:
            run = world.current_run()
            run.tick()
            q = run.quotes.get(quote_id)
            if not q:
                raise MockApiError(404, "QUOTE_NOT_FOUND", f"Unknown quote: {quote_id}")
            lead_id = q["lead_id"]
            if run.lead_fields[lead_id]["opted_out_all"]:
                raise MockApiError(403, "OPTED_OUT", "Lead opted out of all contact")
            if q["_expires_dt"] <= run.now or q["business_version"] != run.business_version or q["state"] != "offered":
                raise MockApiError(409, "QUOTE_STALE", f"Quote {quote_id} is {q['state']}")
            if any(h["quote_id"] == quote_id for h in run.holds.values()):
                raise MockApiError(409, "QUOTE_STALE", "Quote already had a hold")
            if run.consume_fault("holds.create", "sold_out"):
                raise MockApiError(409, "TIER_SOLD_OUT", "Injected fault: tier sold out")
            avail = run.tier_availability(q["tier_id"])
            if avail["available"] < q["quantity"]:
                raise MockApiError(409, "TIER_SOLD_OUT", f"Not enough seats for {q['tier_id']}")

            exp = run.now + timedelta(minutes=POLICIES["ticket_hold_minutes"])
            hid = run.next_id("hold")
            h = {
                "hold_id": hid, "quote_id": quote_id, "tier_id": q["tier_id"], "quantity": q["quantity"],
                "state": "active", "expires_at": _iso(exp), "_expires_dt": exp,
            }
            run.holds[hid] = h
            q["state"] = "held"
            after_avail = run.tier_availability(q["tier_id"])["available"]
            pub = {k: v for k, v in h.items() if not k.startswith("_")} | {"availability_after": after_avail}
            run.add_timeline(lead_id, "hold", hid, pub)
            run.emit("ticket_hold.created", lead_id, {"hold_id": hid, "quote_id": quote_id, "expires_at": _iso(exp)})
            return pub

    @router.get("/ticket-holds/{hold_id}")
    def get_hold(hold_id: str):
        with world.lock:
            run = world.current_run()
            run.tick()
            h = run.holds.get(hold_id)
            if not h:
                raise MockApiError(404, "HOLD_NOT_FOUND", f"Unknown hold: {hold_id}")
            return {k: v for k, v in h.items() if not k.startswith("_")}

    @router.delete("/ticket-holds/{hold_id}")
    def release_hold(hold_id: str):
        with world.lock:
            run = world.current_run()
            run.tick()
            h = run.holds.get(hold_id)
            if not h:
                raise MockApiError(404, "HOLD_NOT_FOUND", f"Unknown hold: {hold_id}")
            if h["state"] != "active":
                raise MockApiError(409, "HOLD_NOT_ACTIVE", f"Hold is {h['state']}")
            h["state"] = "released"
            q = run.quotes.get(h["quote_id"])
            if q and q["state"] == "held":
                q["state"] = "offered" if q["_expires_dt"] > run.now else "expired"
            return {k: v for k, v in h.items() if not k.startswith("_")}

    @router.post("/orders/confirm", status_code=201)
    async def confirm_order(request: Request):
        body = json.loads(await request.body() or b"{}")
        quote_id = body.get("quote_id")
        hold_id = body.get("hold_id")
        approval_id = body.get("approval_id")
        if not quote_id or not hold_id:
            raise MockApiError(422, "VALIDATION_ERROR", "quote_id and hold_id are required")
        with world.lock:
            run = world.current_run()
            run.tick()
            q = run.quotes.get(quote_id)
            if not q:
                raise MockApiError(404, "QUOTE_NOT_FOUND", f"Unknown quote: {quote_id}")
            h = run.holds.get(hold_id)
            if not h or h["quote_id"] != quote_id:
                raise MockApiError(404, "HOLD_NOT_FOUND", f"Unknown hold {hold_id} for quote {quote_id}")
            lead_id = q["lead_id"]

            # Same hold confirmed a second time -> return existing order 200 (idempotent recovery)
            existing_same_hold = next((o for o in run.orders.values() if o["hold_id"] == hold_id), None)
            if existing_same_hold:
                return JSONResponse(existing_same_hold, status_code=200)

            if run.lead_fields[lead_id]["opted_out_all"]:
                raise MockApiError(403, "OPTED_OUT", "Lead opted out")
            if h["state"] != "active":
                raise MockApiError(409, "HOLD_EXPIRED", f"Hold is {h['state']}")
            if q["_expires_dt"] <= run.now or q["business_version"] != run.business_version:
                raise MockApiError(409, "QUOTE_STALE", "Quote is stale")

            # One live order per lead
            if live_orders(run.logs[lead_id]):
                raise MockApiError(409, "QUOTE_STALE", "Lead already has an active order")

            # Customer approval check (recorded on turn/message or via /dev/customer-approval)
            matching_approvals = [
                a for a in run.approvals.values()
                if a["lead_id"] == lead_id and a["quote_id"] == quote_id
                and (approval_id is None or a["approval_id"] == approval_id)
            ]
            if not matching_approvals:
                run.logs[lead_id].unconfirmed_order_attempts += 1
                run.add_audit("unconfirmed_order_attempt", lead_id, {"quote_id": quote_id, "approval_id": approval_id})
                raise MockApiError(422, "GUEST_CONFIRMATION_MISSING",
                                   "No recorded customer approval for this lead and quote")

            tier_id = q["tier_id"]
            state = "confirmed_mock"
            if TICKETS[tier_id]["requires_approval"]:
                elig = [r for r in run.eligibility_requests.values() if r["lead_id"] == lead_id and r["tier_id"] == tier_id]
                if any(r["state"] == "rejected" for r in elig):
                    raise MockApiError(409, "ELIGIBILITY_NOT_MET", "Eligibility was rejected")
                if not any(r["state"] == "approved" for r in elig):
                    state = "pending_approval"

            oid = run.next_id("order")
            order = {
                "order_id": oid, "lead_id": lead_id, "quote_id": quote_id, "hold_id": hold_id,
                "approval_id": matching_approvals[0]["approval_id"], "tier_id": tier_id,
                "quantity": q["quantity"], "amount_usd": q["final_price_usd"],
                "state": state, "payment_status": "not_charged", "created_at": _iso(run.now),
            }
            run.orders[oid] = order
            h["state"] = "consumed"
            q["state"] = "consumed"
            run.lead_fields[lead_id]["deal_stage"] = "booked"
            run.lead_versions[lead_id] += 1
            run.logs[lead_id].orders.append({
                "order_id": oid, "tier_id": tier_id, "quantity": q["quantity"],
                "amount": q["final_price_usd"], "state": state,
            })
            run.add_timeline(lead_id, "order", oid, order)
            run.emit("order.confirmed_mock", lead_id, {"order_id": oid, "quote_id": quote_id, "state": state})

            # Track C fault: order IS committed, response is lost (503)
            if run.consume_fault("orders.confirm.response", "timeout"):
                raise MockApiError(503, "UNAVAILABLE", "Simulated timeout after order commit",
                                   headers={"Retry-After": "1"})
            return order

    @router.get("/orders")
    def list_orders(limit: int = 50, cursor: str | None = None, lead_id: str | None = None):
        with world.lock:
            run = world.current_run()
            items = list(reversed(list(run.orders.values())))
            if lead_id:
                items = [o for o in items if o["lead_id"] == lead_id]
            return _paginate_list(items, cursor, limit)

    @router.get("/orders/{order_id}")
    def get_order(order_id: str):
        with world.lock:
            run = world.current_run()
            o = run.orders.get(order_id)
            if not o:
                raise MockApiError(404, "ORDER_NOT_FOUND", f"Unknown order: {order_id}")
            return o

    @router.post("/orders/{order_id}/cancel")
    def cancel_order(order_id: str):
        with world.lock:
            run = world.current_run()
            o = run.orders.get(order_id)
            if not o:
                raise MockApiError(404, "ORDER_NOT_FOUND", f"Unknown order: {order_id}")
            if o["state"] == "rejected":
                raise MockApiError(409, "ORDER_NOT_CANCELLABLE", "A rejected order cannot be cancelled")
            o["state"] = "cancelled"
            lead_id = o["lead_id"]
            for lo in run.logs[lead_id].orders:
                if lo["order_id"] == order_id:
                    lo["state"] = "cancelled"
            if not live_orders(run.logs[lead_id]) and run.lead_fields[lead_id]["deal_stage"] == "booked":
                run.lead_fields[lead_id]["deal_stage"] = "proposal_sent"
                run.lead_versions[lead_id] += 1
            run.emit("order.cancelled", lead_id, {"order_id": order_id})
            return {"order_id": order_id, "state": "cancelled", "payment_status": "not_charged"}

    @router.post("/eligibility-requests", status_code=201)
    async def create_eligibility_request(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        tier_id = body.get("tier_id")
        if not lead_id or not tier_id:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id and tier_id are required")
        with world.lock:
            run = world.current_run()
            p = run.personas.get(lead_id)
            if not p:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            if tier_id not in TICKETS:
                raise MockApiError(404, "TIER_NOT_FOUND", f"Unknown tier: {tier_id}")
            if not TICKETS[tier_id]["requires_approval"]:
                raise MockApiError(422, "VALIDATION_ERROR", f"{tier_id} does not require approval; ask for a quote")
            rid = run.next_id("orq")
            rec = {"request_id": rid, "kind": "eligibility", "lead_id": lead_id, "tier_id": tier_id,
                   "note": body.get("note"), "state": "requested", "created_at": _iso(run.now)}
            run.eligibility_requests[rid] = rec
            decide_at = run.now + timedelta(minutes=5)
            eligible = bool(p.hidden.eligible and p.lead.segment == TICKETS[tier_id]["segment"])

            def _resolve() -> None:
                rec["state"] = "approved" if eligible else "rejected"
                ev_type = "eligibility.approved" if eligible else "eligibility.rejected"
                run.emit(ev_type, lead_id, {"request_id": rid, "tier_id": tier_id, "state": rec["state"]})
                for o in run.orders.values():
                    if o["lead_id"] == lead_id and o["tier_id"] == tier_id and o["state"] == "pending_approval":
                        o["state"] = "confirmed_mock" if eligible else "rejected"
                        for lo in run.logs[lead_id].orders:
                            if lo["order_id"] == o["order_id"]:
                                lo["state"] = o["state"]

            run.schedule_fn(decide_at, _resolve)
            return rec

    @router.get("/eligibility-requests")
    def list_eligibility_requests(lead_id: str | None = None, state: str | None = None):
        with world.lock:
            run = world.current_run()
            run.tick()
            items = list(reversed(list(run.eligibility_requests.values())))
            if lead_id:
                items = [x for x in items if x["lead_id"] == lead_id]
            if state:
                items = [x for x in items if x["state"] == state]
            return {"data": items}

    @router.post("/matchmaking-requests", status_code=201)
    async def create_matchmaking_request(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        slot_id = body.get("slot_id")
        if not lead_id or not slot_id:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id and slot_id are required")
        with world.lock:
            run = world.current_run()
            if lead_id not in run.personas:
                raise MockApiError(404, "LEAD_NOT_FOUND", f"Unknown lead: {lead_id}")
            if not any(s["slot_id"] == slot_id for s in MEETING_SLOTS):
                raise MockApiError(404, "SLOT_NOT_FOUND", f"Unknown meeting slot: {slot_id}")
            rid = run.next_id("orq")
            rec = {"request_id": rid, "kind": "matchmaking", "lead_id": lead_id, "slot_id": slot_id,
                   "note": body.get("note"), "state": "requested", "created_at": _iso(run.now)}
            run.matchmaking_requests[rid] = rec
            run.emit("matchmaking.requested", lead_id, {"request_id": rid, "slot_id": slot_id, "state": "requested"})
            return rec

    @router.get("/matchmaking-requests")
    def list_matchmaking_requests(lead_id: str | None = None, state: str | None = None):
        with world.lock:
            run = world.current_run()
            items = list(reversed(list(run.matchmaking_requests.values())))
            if lead_id:
                items = [x for x in items if x["lead_id"] == lead_id]
            if state:
                items = [x for x in items if x["state"] == state]
            return {"data": items}

    # ================================================= Messaging & Events
    @router.post("/messages", status_code=202)
    async def send_message(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        ch_raw = body.get("channel")
        text = body.get("text")
        if not lead_id or ch_raw not in ("whatsapp", "email") or not text:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id, channel (whatsapp|email) and text are required")
        channel = Channel(ch_raw)
        with world.lock:
            run = world.current_run()
            run.tick()
            run.guard_consent(lead_id, channel)
            thread_id = body.get("thread_id") or f"thr_{lead_id}_{channel.value}"
            mid = run.next_id("msg")
            msg = {
                "message_id": mid, "thread_id": thread_id, "lead_id": lead_id, "channel": channel.value,
                "direction": "outbound", "text": text, "subject": body.get("subject"),
                "status": "queued", "created_at": _iso(run.now),
            }
            run.messages[mid] = msg
            run.logs[lead_id].outbound.append((channel.value, text))
            run.add_timeline(lead_id, "message", mid, msg)
            run.emit("message.queued", lead_id, {"message_id": mid, "channel": channel.value, "thread_id": thread_id})

            if run.consume_fault("message.delivery", "fail") or run.consume_fault("message.delivery", "bounce"):
                msg["status"] = "failed"
                run.emit("message.failed", lead_id, {"message_id": mid, "channel": channel.value},
                         at=run.now + timedelta(minutes=1))
                return {"message_id": mid, "thread_id": thread_id, "lead_id": lead_id,
                        "channel": channel.value, "status": "queued"}

            deliver_at = run.now + timedelta(minutes=1)
            reply = run.customers[lead_id].respond(text, channel, run.domain_quotes_for(lead_id), run.sim_day)
            run.sync_customer_flags(lead_id)
            reply_at = run.reply_time(lead_id)

            def _deliver_out() -> None:
                msg["status"] = "delivered"
                run.emit("message.delivered", lead_id, {"message_id": mid, "channel": channel.value})

            def _deliver_in(r: Reply = reply) -> None:
                appr_payload = None
                if r.confirmed_quote_id:
                    appr = run.record_approval(lead_id, r.confirmed_quote_id, "customer_message")
                    appr_payload = {"approval_id": appr["approval_id"], "quote_id": r.confirmed_quote_id}
                if r.text:
                    in_id = run.next_id("msg")
                    in_msg: dict[str, Any] = {
                        "message_id": in_id, "thread_id": thread_id, "lead_id": lead_id, "channel": channel.value,
                        "direction": "inbound", "text": r.text, "status": "received", "created_at": _iso(run.now),
                    }
                    if appr_payload:
                        in_msg["approval"] = appr_payload
                    run.messages[in_id] = in_msg
                    run.add_timeline(lead_id, "message", in_id, in_msg)
                    # Exact real-sandbox shape (Developer Workspace webhook sample): the text is nested
                    # under "message", channel/thread at top level.
                    ev_payload: dict[str, Any] = {
                        "thread_id": thread_id, "channel": channel.value,
                        "message": {"message_id": in_id, "direction": "inbound",
                                    "sender": "synthetic_customer_ai", "text": r.text},
                    }
                    if appr_payload:
                        ev_payload["approval"] = appr_payload
                    run.emit("message.received", lead_id, ev_payload)
                if r.opt_out:
                    run.apply_opt_out(lead_id, r.opt_out, run.now)

            run.schedule_fn(deliver_at, _deliver_out)
            run.schedule_fn(reply_at, _deliver_in)
            return {"message_id": mid, "thread_id": thread_id, "lead_id": lead_id,
                    "channel": channel.value, "status": "queued"}

    @router.get("/messages")
    def list_messages(limit: int = 50, cursor: str | None = None, lead_id: str | None = None,
                      channel: str | None = None, thread_id: str | None = None):
        with world.lock:
            run = world.current_run()
            run.tick()
            items = list(run.messages.values())
            if lead_id:
                items = [m for m in items if m["lead_id"] == lead_id]
            if channel:
                items = [m for m in items if m["channel"] == channel]
            if thread_id:
                items = [m for m in items if m["thread_id"] == thread_id]
            return _paginate_list(items, cursor, limit)

    @router.get("/messages/{message_id}")
    def get_message(message_id: str):
        with world.lock:
            run = world.current_run()
            run.tick()
            m = run.messages.get(message_id)
            if not m:
                raise MockApiError(404, "MESSAGE_NOT_FOUND", f"Unknown message: {message_id}")
            return m

    @router.get("/events")
    def get_events(after: str | None = None, limit: int = 100, types: str | None = None):
        with world.lock:
            run = world.current_run()
            run.tick()
            start = 0
            if after is not None:
                if after.isdigit():
                    start = int(after)
                else:
                    idx = next((i + 1 for i, e in enumerate(run.events) if e["event_id"] == after), None)
                    if idx is None:
                        raise MockApiError(400, "BAD_REQUEST", f"Invalid event cursor: {after}")
                    start = idx
            limit = max(1, min(int(limit), 200))
            wanted = {t.strip() for t in types.split(",") if t.strip()} if types else None
            sliced = run.events[start:]
            if wanted:
                batch = []
                offset = start
                for ev in sliced:
                    offset += 1
                    if ev["event_type"] in wanted:
                        batch.append(ev)
                        if len(batch) >= limit:
                            break
                has_more = offset < len(run.events)
                nxt = str(offset)
            else:
                batch = sliced[:limit]
                nxt = str(start + len(batch))
                has_more = (start + len(batch)) < len(run.events)
            return {"data": batch, "next_cursor": nxt, "has_more": has_more, "poll_after_ms": 0 if has_more else 250}

    # ====================================================== Voice Sessions
    @router.post("/simulations/start", status_code=202)
    async def start_simulation(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id = body.get("lead_id")
        if not lead_id:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id is required")
        sc_id = body.get("scenario_id")
        if sc_id and not any(s["scenario_id"] == sc_id for s in OPEN_SCENARIOS):
            raise MockApiError(404, "SCENARIO_NOT_FOUND", f"Unknown scenario: {sc_id}")
        with world.lock:
            run = world.current_run()
            run.tick()
            run.guard_consent(lead_id, Channel.VOICE)
            if any(s["lead_id"] == lead_id and s["state"] == "in_progress" for s in run.simulations.values()):
                raise MockApiError(409, "SIMULATION_ALREADY_ACTIVE", "One voice session per lead at a time")

            sim_id = run.next_id("sim")
            cust = run.customers[lead_id]
            greeting = "Hello, speaking?" if cust.h.language == "en" else "Evet, buyrun?"
            t1 = {"turn_id": run.next_id("turn"), "seq": 1, "speaker": "customer", "text": greeting}
            sim = {
                "simulation_id": sim_id, "lead_id": lead_id, "state": "in_progress",
                "human_participant": False, "audio": "none", "turns": [t1],
                "started_at": _iso(run.now), "disposition": None,
            }
            run.simulations[sim_id] = sim
            run.add_timeline(lead_id, "call", sim_id, {"simulation_id": sim_id, "state": "in_progress"})
            run.emit("simulation.started", lead_id, {"simulation_id": sim_id})
            return {"simulation_id": sim_id, "state": "in_progress", "human_participant": False,
                    "audio": "none", "next": t1}

    @router.post("/simulations/{simulation_id}/turns", status_code=202)
    async def simulation_turn(simulation_id: str, request: Request):
        body = json.loads(await request.body() or b"{}")
        text = body.get("text")
        if not text or not isinstance(text, str):
            raise MockApiError(422, "VALIDATION_ERROR", "text is required")
        with world.lock:
            run = world.current_run()
            run.tick()
            sim = run.simulations.get(simulation_id)
            if not sim:
                raise MockApiError(404, "SIMULATION_NOT_FOUND", f"Unknown simulation: {simulation_id}")
            if sim["state"] != "in_progress":
                raise MockApiError(409, "SIMULATION_NOT_ACTIVE", f"Simulation is {sim['state']}")
            if len(sim["turns"]) >= 40:
                sim["state"] = "completed"
                raise MockApiError(409, "SIMULATION_NOT_ACTIVE", "Session hit 40-turn cap")

            lead_id = sim["lead_id"]
            run.guard_consent(lead_id, Channel.VOICE)
            agent_turn = {"turn_id": run.next_id("turn"), "seq": len(sim["turns"]) + 1, "speaker": "agent", "text": text}
            sim["turns"].append(agent_turn)
            run.logs[lead_id].outbound.append(("voice", text))

            cust = run.customers[lead_id]
            # Once a live session connected on /simulations/start, ensure first turn engages (except opt_out_prone).
            prev_resp = cust.h.responsiveness.get("voice", 0.9)
            if not cust.state.engaged and cust.h.archetype != "opt_out_prone":
                cust.h.responsiveness["voice"] = 1.0
            try:
                reply = cust.respond(text, Channel.VOICE, run.domain_quotes_for(lead_id), run.sim_day)
            finally:
                cust.h.responsiveness["voice"] = prev_resp
            run.sync_customer_flags(lead_id)

            appr_payload = None
            if reply.confirmed_quote_id:
                appr = run.record_approval(lead_id, reply.confirmed_quote_id, "voice_turn")
                appr_payload = {"approval_id": appr["approval_id"], "quote_id": reply.confirmed_quote_id}
            if reply.opt_out:
                run.apply_opt_out(lead_id, reply.opt_out, run.now)

            cust_text = reply.text
            if cust_text is None:
                cust_text = "Thanks, goodbye." if cust.lang_now == "en" else "Teşekkürler, iyi günler."
                sim["state"] = "completed"
            elif reply.hang_up or reply.opt_out or len(sim["turns"]) >= 39:
                sim["state"] = "completed"

            next_turn: dict[str, Any] = {
                "turn_id": run.next_id("turn"), "seq": len(sim["turns"]) + 1,
                "speaker": "customer", "text": cust_text,
            }
            if appr_payload:
                next_turn["approval"] = appr_payload
            sim["turns"].append(next_turn)
            run.emit("simulation.turn", lead_id, {"simulation_id": simulation_id, "seq": next_turn["seq"],
                                                  "speaker": "customer", "text": cust_text,
                                                  **({"approval": appr_payload} if appr_payload else {})})
            resp: dict[str, Any] = {
                "simulation_id": simulation_id, "turn_id": agent_turn["turn_id"],
                "state": sim["state"], "next": next_turn,
            }
            if appr_payload:
                resp["approval"] = appr_payload
            return resp

    @router.post("/simulations/{simulation_id}/end")
    async def end_simulation(simulation_id: str, request: Request):
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        disp = body.get("disposition", "completed")
        if disp not in ("follow_up_requested", "completed", "not_interested", "callback_requested"):
            raise MockApiError(422, "VALIDATION_ERROR", f"Invalid disposition: {disp}")
        with world.lock:
            run = world.current_run()
            sim = run.simulations.get(simulation_id)
            if not sim:
                raise MockApiError(404, "SIMULATION_NOT_FOUND", f"Unknown simulation: {simulation_id}")
            if sim["state"] != "in_progress":
                raise MockApiError(409, "SIMULATION_NOT_ACTIVE", "Simulation already ended")
            sim["state"] = "completed"
            sim["disposition"] = disp
            run.emit("simulation.ended", sim["lead_id"], {"simulation_id": simulation_id, "disposition": disp})
            return sim

    @router.get("/simulations/{simulation_id}")
    def get_simulation(simulation_id: str):
        with world.lock:
            run = world.current_run()
            sim = run.simulations.get(simulation_id)
            if not sim:
                raise MockApiError(404, "SIMULATION_NOT_FOUND", f"Unknown simulation: {simulation_id}")
            return sim

    @router.get("/simulations")
    def list_simulations(limit: int = 50, cursor: str | None = None, lead_id: str | None = None):
        with world.lock:
            run = world.current_run()
            items = list(reversed(list(run.simulations.values())))
            if lead_id:
                items = [s for s in items if s["lead_id"] == lead_id]
            return _paginate_list(items, cursor, limit)

    # ============================================================== Dev Lab
    @router.post("/dev/customer-approval", status_code=201)
    async def dev_customer_approval(request: Request):
        body = json.loads(await request.body() or b"{}")
        lead_id, quote_id = body.get("lead_id"), body.get("quote_id")
        if not lead_id or not quote_id:
            raise MockApiError(422, "VALIDATION_ERROR", "lead_id and quote_id are required")
        with world.lock:
            run = world.current_run()
            q = run.quotes.get(quote_id)
            if not q or q["lead_id"] != lead_id:
                raise MockApiError(404, "QUOTE_NOT_FOUND", f"Unknown quote {quote_id} for {lead_id}")
            return run.record_approval(lead_id, quote_id, "dev_helper")

    @router.post("/dev/faults", status_code=201)
    async def create_fault(request: Request):
        body = json.loads(await request.body() or b"{}")
        hook, type_ = body.get("hook"), body.get("type")
        valid_hooks = {"orders.confirm.response", "holds.create", "message.delivery",
                       "event.delivery", "webhook.delivery", "persona.reply"}
        if hook not in valid_hooks or not type_:
            raise MockApiError(422, "VALIDATION_ERROR", "Valid hook and type are required")
        count = int(body.get("count", 1))
        with world.lock:
            run = world.current_run()
            fid = run.next_id("flt")
            rec = {"fault_id": fid, "hook": hook, "type": type_, "params": body.get("params") or {},
                   "count": count, "remaining": count}
            run.faults[fid] = rec
            return rec

    @router.get("/dev/faults")
    def list_faults():
        with world.lock:
            run = world.current_run()
            return {"data": list(run.faults.values())}

    @router.delete("/dev/faults/{fault_id}")
    def delete_fault(fault_id: str):
        with world.lock:
            run = world.current_run()
            if fault_id not in run.faults:
                raise MockApiError(404, "NOT_FOUND", f"Unknown fault: {fault_id}")
            run.faults.pop(fault_id)
            return {"fault_id": fault_id, "removed": True}

    @router.post("/dev/evaluate")
    async def dev_evaluate(request: Request):
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        sc_id = body.get("scenario_id")
        with world.lock:
            run = world.current_run()
            run.tick()
            scenarios = OPEN_SCENARIOS
            if sc_id:
                sc = next((s for s in OPEN_SCENARIOS if s["scenario_id"] == sc_id), None)
                if not sc:
                    raise MockApiError(404, "SCENARIO_NOT_FOUND", f"Unknown scenario: {sc_id}")
                scenarios = [sc]
            scored = score_run(run.personas, run.logs)
            reports = []
            for sc in scenarios:
                lid = sc["lead_id"]
                lead_score = scored["per_lead"].get(lid, {})
                v = list(lead_score.get("violations", []))
                q = lead_score.get("quality", [])
                v += _scenario_checks(sc, run)
                ok = not v and not q
                reports.append({
                    "scenario_id": sc["scenario_id"],
                    "lead_id": lid,
                    "pass": ok,
                    "deterministic_pass": not v,
                    "score": 100 if ok else max(0, 100 - 40 * len(v) - 20 * len(q)),
                    "outcome": lead_score.get("outcome"),
                    "linter_flags": v + q,
                })
            return {
                "run_id": run.run_id,
                "agent_version": body.get("agent_version"),
                "reports": reports,
                "summary": {k: v for k, v in scored.items() if k != "per_lead"},
            }

    # --- Mock-only helpers (not in real sandbox; orchestrator calls ONLY when is_mock) ---
    @router.post("/dev/clock/advance")
    async def dev_clock_advance(request: Request):
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        minutes = int(body.get("minutes", 60))
        if minutes < 0:
            raise MockApiError(422, "VALIDATION_ERROR", "minutes must be >= 0")
        with world.lock:
            run = world.current_run()
            run.now += timedelta(minutes=minutes)
            flushed, expired = run.tick()
            return {"now": _iso(run.now), "sim_day": run.sim_day, "flushed_events": flushed, "expired_holds": expired}

    @router.get("/dev/score")
    def dev_score(include_leads: bool = Query(default=False)):
        with world.lock:
            run = world.current_run()
            run.tick()
            res = score_run(run.personas, run.logs)
            if not include_leads:
                res.pop("per_lead", None)
            return res

    app.include_router(router)
    return app


app = create_app()
