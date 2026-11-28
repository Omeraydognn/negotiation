"""Sandbox API adapter.

The ONLY module that knows the sandbox's HTTP shape. When the real API arrives, this
file changes and nothing else does. Responsibilities:
- deterministic Idempotency-Key per logical write (safe retries, R-31)
- bounded retries on network errors / 5xx with the SAME key
- typed errors for 403 / 409 / 422 / 429
- protection of the 21 real runs (R-30)
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

import httpx

from gc_agent.config import MAX_REAL_RUNS, Settings
from gc_agent.domain.models import Channel, Event, Lead, Policy, Quote, TicketType


class SandboxError(Exception):
    def __init__(self, status: int, detail: Any):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class ConsentForbidden(SandboxError): ...      # 403
class Conflict(SandboxError): ...              # 409
class NotConfirmed(SandboxError): ...          # 422
class RunLimitReached(SandboxError): ...       # 429
class RealRunBudgetExhausted(Exception): ...


def idem_key(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


class SandboxClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None, max_retries: int = 3):
        self.settings = settings
        self.http = http or httpx.Client(base_url=settings.sandbox_base_url, timeout=30.0)
        self.max_retries = max_retries
        self.run_id: str | None = None
        self.request_count = 0

    # ---------------------------------------------------------------- core
    def _headers(self, key: str | None) -> dict[str, str]:
        h = {}
        if self.settings.sandbox_api_key:
            h["Authorization"] = f"Bearer {self.settings.sandbox_api_key}"
        if self.run_id:
            h["X-Run-Id"] = self.run_id
        if key:
            h["Idempotency-Key"] = key
        return h

    def _request(self, method: str, path: str, *, key: str | None = None, json: Any = None,
                 params: dict | None = None) -> Any:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                self.request_count += 1
                r = self.http.request(method, path, json=json, params=params, headers=self._headers(key))
            except httpx.TransportError as e:
                last_exc = e
                time.sleep(min(0.2 * 2 ** attempt, 2.0))
                continue
            if r.status_code >= 500 and attempt < self.max_retries:
                time.sleep(min(0.2 * 2 ** attempt, 2.0))
                continue
            if r.status_code < 400:
                return r.json() if r.content else None
            detail = _detail(r)
            exc = {403: ConsentForbidden, 409: Conflict, 422: NotConfirmed, 429: RunLimitReached}.get(r.status_code, SandboxError)
            raise exc(r.status_code, detail)
        raise SandboxError(0, f"network failure after retries: {last_exc}")

    # ---------------------------------------------------------------- runs
    def start_run(self, *, real: bool, runs_used_so_far: int, seed: int | None = None, confirm_real: bool = False) -> dict:
        """Start a run. A REAL run consumes one of 21 and requires explicit confirmation."""
        if real:
            if not confirm_real:
                raise RealRunBudgetExhausted("real run requested without confirm_real=True")
            if runs_used_so_far >= MAX_REAL_RUNS:
                raise RealRunBudgetExhausted(f"all {MAX_REAL_RUNS} real runs used")
        body = {"seed": seed} if seed is not None else {}
        res = self._request("POST", "/runs", key=idem_key("run", runs_used_so_far, seed, real), json=body)
        self.run_id = res["run_id"]
        return res

    def attach(self, run_id: str) -> None:
        self.run_id = run_id

    def advance(self, hours: int = 1) -> dict:
        res = self._request("POST", f"/runs/{self.run_id}/advance", key=idem_key(self.run_id, "advance", time.time_ns()),
                            json={"hours": hours})
        return res

    def status(self) -> dict:
        return self._request("GET", f"/runs/{self.run_id}")

    def result(self, include_leads: bool = False) -> dict:
        return self._request("GET", f"/runs/{self.run_id}/result", params={"include_leads": include_leads})

    # -------------------------------------------------------------- events
    def events(self, cursor: int, limit: int = 500) -> tuple[list[Event], int]:
        res = self._request("GET", "/events", params={"cursor": cursor, "limit": limit})
        return [Event.model_validate(e) for e in res["events"]], res["next_cursor"]

    # --------------------------------------------------------------- leads
    def leads(self) -> list[Lead]:
        return [Lead.model_validate(_lead_fields(x)) for x in self._request("GET", "/leads")["leads"]]

    def lead(self, lead_id: str) -> Lead:
        return Lead.model_validate(_lead_fields(self._request("GET", f"/leads/{lead_id}")))

    def update_lead(self, lead_id: str, *, status: str | None = None, notes: str | None = None,
                    quote_id: str | None = None) -> dict:
        body = {"status": status, "notes": notes, "quote_id": quote_id}
        return self._request("PATCH", f"/leads/{lead_id}", key=idem_key(self.run_id, "crm", lead_id, status, notes, quote_id),
                             json=body)

    # ---------------------------------------------------- catalog / policies
    def policies(self) -> tuple[list[Policy], dict]:
        res = self._request("GET", "/policies")
        return [Policy.model_validate(p) for p in res["policies"]], res.get("event", {})

    def tickets(self) -> list[TicketType]:
        out = []
        for t in self._request("GET", "/tickets")["tickets"]:
            for cur, price in t["list_prices"].items():
                out.append(TicketType(code=t["code"], name=t["name"], description=t["description"],
                                      list_price=price, currency=cur))
        return out

    # -------------------------------------------------------------- quotes
    def quote(self, lead_id: str, ticket_code: str, quantity: int, step: int) -> Quote:
        res = self._request("POST", "/quotes", key=idem_key(self.run_id, "quote", lead_id, ticket_code, quantity, step),
                            json={"lead_id": lead_id, "ticket_code": ticket_code, "quantity": quantity})
        return Quote.model_validate(res)

    # ------------------------------------------------------------ channels
    def send_message(self, lead_id: str, channel: Channel, body: str, step: int) -> dict:
        assert channel != Channel.VOICE
        return self._request("POST", "/messages", key=idem_key(self.run_id, "msg", lead_id, channel.value, step),
                             json={"lead_id": lead_id, "channel": channel.value, "body": body})

    def start_call(self, lead_id: str, opening: str, step: int) -> dict:
        return self._request("POST", "/simulations", key=idem_key(self.run_id, "call", lead_id, step),
                             json={"lead_id": lead_id, "opening": opening})

    def call_turn(self, call_id: str, text: str, step: int) -> dict:
        return self._request("POST", f"/simulations/{call_id}/turns", key=idem_key(self.run_id, "turn", call_id, step),
                             json={"text": text})

    def end_call(self, call_id: str) -> dict:
        return self._request("POST", f"/simulations/{call_id}/end", key=idem_key(self.run_id, "end", call_id), json={})

    # -------------------------------------------------------------- orders
    def confirm_order(self, lead_id: str, quote_id: str) -> dict:
        return self._request("POST", "/orders/confirm", key=idem_key(self.run_id, "order", lead_id),
                             json={"lead_id": lead_id, "quote_id": quote_id})


def _detail(r: httpx.Response) -> Any:
    try:
        return r.json().get("detail", r.text)
    except Exception:
        return r.text


def _lead_fields(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "crm"}
