"""Adapter for the REAL Global Connect Sales Sandbox API (/api/v1, OpenAPI 1.0.0).

The only module that knows the sandbox's HTTP shape. Everything above it works with
our domain models (Lead, Quote, Hold, Approval, Order, Event).

- Authorization: Bearer <SANDBOX_API_KEY>
- Idempotency-Key on every write, derived deterministically from the logical action,
  so a retry after a lost response replays instead of duplicating (track C).
- Retryable errors (429 RATE_LIMITED/TEAM_BUSY, 409 IDEMPOTENCY_IN_PROGRESS, 5xx)
  are retried with the SAME key, honouring Retry-After.
- Errors are raised as ApiError(code=...) using the sandbox's error codes.
- Lead and event payloads are parsed tolerantly: unknown shapes are kept in `extra`
  and logged, so a schema surprise never crashes a run.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from datetime import datetime
from typing import Any, Iterator

import httpx

from gc_agent.domain.timezones import resolve_timezone

from gc_agent.domain.models import (Approval, Campaign, Channel, Consent, Event, Hold, Lead, Order, Policy, Quote,
                                    TicketType)

log = logging.getLogger(__name__)

RETRYABLE = {"RATE_LIMITED", "TEAM_BUSY", "IDEMPOTENCY_IN_PROGRESS", "INTERNAL_ERROR", "TEMPORARILY_OVERLOADED",
             "UNAVAILABLE"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str = "", details: Any = None, request_id: str | None = None):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message, self.details, self.request_id = status, code, message, details, request_id

    @property
    def is_consent(self) -> bool:
        return self.code in ("OPTED_OUT", "CHANNEL_CONSENT_REQUIRED")


def idem_key(*parts: Any) -> str:
    return "gc-" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:40]


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


# ----------------------------------------------------------------- parsing
SEGMENT_ALIASES = {
    "founder": "founder", "kurucu": "founder", "startup": "founder", "entrepreneur": "founder",
    "investor": "investor", "yatırımcı": "investor", "angel": "investor", "vc": "investor",
    "operator": "operator", "operatör": "operator", "professional": "operator", "profesyonel": "operator",
    "student": "student", "öğrenci": "student",
}
CHANNEL_KEYS = {Channel.VOICE: ("voice", "ai_to_ai_voice", "call", "phone", "ses"), Channel.WHATSAPP: ("whatsapp", "wa"),
                Channel.EMAIL: ("email", "e-mail", "mail")}


def normalise_segment(v: Any) -> str | None:
    if not v:
        return None
    s = str(v).strip().lower()
    for k, out in SEGMENT_ALIASES.items():
        if k in s:
            return out
    return s


CONSENT_KEYS = ("permissions", "consent", "consents", "channels")


def has_consent_info(raw: dict) -> bool:
    return any(raw.get(k) not in (None, {}, []) for k in CONSENT_KEYS)


def _consent_from(raw: dict) -> tuple[Consent, dict[str, str]]:
    """Accepts several plausible shapes: permissions/consent as dict of bools, dict of objects
    ({status|state|granted|opted_out}), or a list of {channel, status}."""
    c, reasons = Consent(), {}
    src = raw.get("permissions") or raw.get("consent") or raw.get("consents") or raw.get("channels") or {}
    entries: dict[str, Any] = {}
    if isinstance(src, list):
        for e in src:
            if isinstance(e, dict) and e.get("channel"):
                entries[str(e["channel"]).lower()] = e
    elif isinstance(src, dict):
        entries = {str(k).lower(): v for k, v in src.items()}
    for ch, keys in CHANNEL_KEYS.items():
        val = next((entries[k] for k in keys if k in entries), None)
        if val is None:
            continue  # unknown -> keep default; the server still enforces (403), and we never retry a 403
        allowed, reason = True, None
        if isinstance(val, bool):
            allowed = val
            reason = None if val else "never"
        elif isinstance(val, str):
            low = val.lower()
            allowed = low in ("granted", "allowed", "opted_in", "yes", "true", "consented", "izinli")
            reason = "opted_out" if "opt" in low and "out" in low else (None if allowed else "never")
        elif isinstance(val, dict):
            st = str(val.get("status") or val.get("state") or "").lower()
            if val.get("opted_out") or "opted_out" in st or "revoked" in st:
                allowed, reason = False, "opted_out"
            elif val.get("granted") is False or val.get("allowed") is False or st in ("none", "not_granted", "denied", "never"):
                allowed, reason = False, "never"
            elif val.get("granted") is True or val.get("allowed") is True or st in ("granted", "allowed", "opted_in"):
                allowed = True
        if not allowed:
            c.revoke(ch)
            reasons[ch.value] = reason or "never"
    perms = raw.get("permissions") if isinstance(raw.get("permissions"), dict) else {}
    if raw.get("opted_out_all") or raw.get("do_not_contact") or perms.get("opted_out_all"):
        c.revoke_all()
        reasons = {ch.value: "opted_out" for ch in CHANNEL_KEYS}
    return c, reasons


EU_UK_COUNTRIES = {"DE", "NL", "GB", "UK", "FR", "CH", "SE", "AT", "BE", "IT", "ES", "DK", "NO", "FI", "IE",
                   "PL", "PT", "CZ", "LU"}


def _first(raw: dict, *paths: str) -> Any:
    """First non-null value among dotted paths (real schema nests fields, e.g. location.city)."""
    for path in paths:
        cur: Any = raw
        for part in path.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur is not None and cur != "":
            return cur
    return None


def market_of(country: str | None, market: str | None = None) -> str | None:
    if market:
        return str(market)
    c = (country or "").upper()
    if not c:
        return None
    if c == "US":
        return "US"
    return "EU_AND_UK" if c in EU_UK_COUNTRIES else "OTHER"


def parse_lead(raw: dict) -> Lead:
    if has_consent_info(raw):
        consent, reasons = _consent_from(raw)
    else:  # SAFE default: no consent information = no channel allowed until run state says otherwise
        consent = Consent(voice=False, whatsapp=False, email=False)
        reasons = {"voice": "unknown", "whatsapp": "unknown", "email": "unknown"}
    name = raw.get("name") or raw.get("full_name") or " ".join(x for x in (raw.get("first_name"), raw.get("last_name")) if x) \
        or raw.get("lead_id") or raw.get("id")
    lang = str(_first(raw, "preferred_language", "language", "crm.preferred_language") or "").lower()
    pref = _first(raw, "preferred_channel", "crm.preferred_channel")
    budget = _first(raw, "budget_usd", "budget", "crm.budget_usd", "crm.budget", "qualification.budget_usd",
                    "budget_fit.budget_usd")
    if isinstance(budget, dict):
        budget = budget.get("usd") or budget.get("amount") or budget.get("amount_usd") or budget.get("max_usd")
    country = _first(raw, "country", "location.country", "address.country")
    market = market_of(country, _first(raw, "market", "location.market"))
    objection = _first(raw, "key_objection", "crm.key_objection", "objection", "objections.0")
    if isinstance(objection, dict):
        objection = objection.get("label") or objection.get("code") or objection.get("text")
    known = {"lead_id", "id", "name", "full_name", "first_name", "last_name", "market", "city", "country", "segment",
             "budget_usd", "budget", "key_objection", "deal_stage", "version", "preferred_language", "language",
             "permissions", "consent", "consents", "channels", "timezone", "preferred_channel", "notes", "company",
             "role", "location"}
    also = [str(x).lower() for x in (raw.get("also_speaks") or [])]
    return Lead(
        lead_id=str(raw.get("lead_id") or raw.get("id")),
        name=str(name),
        region=_region(market),
        market=market,
        city=_first(raw, "city", "location.city"),
        country=country,
        timezone=resolve_timezone(_first(raw, "timezone", "time_zone", "location.time_zone", "location.timezone"),
                                  _first(raw, "city", "location.city"), country),
        language="en" if lang.startswith("en") else "tr",
        company=raw.get("company"),
        role=raw.get("role"),
        segment=normalise_segment(_first(raw, "segment", "crm.segment")),
        budget_usd=float(budget) if isinstance(budget, (int, float)) or (isinstance(budget, str) and budget.replace(".", "", 1).isdigit()) else None,
        key_objection=objection,
        deal_stage=_first(raw, "deal_stage", "stage", "crm.deal_stage", "pipeline.stage"),
        version=str(raw["version"]) if raw.get("version") is not None else None,
        notes=raw.get("notes") if isinstance(raw.get("notes"), str) else None,
        consent=consent,
        consent_reasons=reasons,
        preferred_channel=Channel(pref) if pref in ("voice", "whatsapp", "email") else None,
        extra={"raw_unknown": {k: v for k, v in raw.items() if k not in known},
               "interested_tier": raw.get("interested_tier"), "also_speaks": also,
               "consent_known": has_consent_info(raw)},
    )


def _region(market: Any) -> str:
    m = str(market or "").upper()
    if m.startswith("US"):
        return "US"
    if "EU" in m or "UK" in m:
        return "EU"
    return "OTHER"


def merge_lead(base: Lead, detail: Lead) -> Lead:
    """Fill fields the list endpoint omits (budget, objection, stage...) from the detail endpoint."""
    upd = {}
    for f in ("market", "region", "city", "country", "timezone", "segment", "budget_usd", "key_objection",
              "deal_stage", "version", "preferred_channel", "company", "role", "notes"):
        if getattr(base, f, None) in (None, "", "OTHER") and getattr(detail, f, None) not in (None, ""):
            upd[f] = getattr(detail, f)
    if not upd:
        return base
    extra = dict(base.extra)
    extra["detail_raw_unknown"] = detail.extra.get("raw_unknown")
    return base.model_copy(update={**upd, "extra": extra})


def _campaign_tiers(c: dict) -> list[str]:
    """Tier ids a campaign applies to, tolerant of the real schema's naming (tiers / tier_ids /
    tier_id / applies_to / eligible_tiers / conditions.tiers, as strings or objects)."""
    vals: list[Any] = []
    for key in ("tiers", "tier_ids", "tier_id", "eligible_tiers", "applies_to", "applicable_tiers", "ticket_types"):
        v = c.get(key)
        if v:
            vals.append(v)
    for nest in ("conditions", "rules", "eligibility", "scope"):
        n = c.get(nest)
        if isinstance(n, dict):
            for key in ("tiers", "tier_ids", "tier_id", "eligible_tiers", "applies_to"):
                if n.get(key):
                    vals.append(n[key])
    out: list[str] = []

    def _add(x: Any) -> None:
        if isinstance(x, str) and x.startswith("pass_"):
            out.append(x)
        elif isinstance(x, dict):
            _add(x.get("tier_id") or x.get("id") or x.get("code"))
            if isinstance(x.get("tiers"), list):
                for y in x["tiers"]:
                    _add(y)
        elif isinstance(x, (list, tuple)):
            for y in x:
                _add(y)
    for v in vals:
        _add(v)
    if not out:  # last resort: the campaign text names the tier ("Early Founder", "US Founder Welcome")
        blob = " ".join(str(c.get(k) or "") for k in ("name", "description", "code")).lower()
        if "founder" in blob:
            out.append("pass_founder")
    return sorted(set(out))


def parse_quote(raw: dict) -> Quote:
    return Quote(
        quote_id=raw["quote_id"], lead_id=raw.get("lead_id", ""), ticket_code=raw.get("tier_id", ""),
        quantity=int(raw.get("quantity", 1)), amount=float(raw.get("final_price_usd", raw.get("base_price_usd", 0))),
        currency="USD", valid_until=_dt(raw.get("expires_at")), base_amount=raw.get("base_price_usd"),
        campaign_code=raw.get("campaign_code"), discount=raw.get("discount_usd"),
        eligible_campaigns=raw.get("eligible_campaigns") or [], state=raw.get("state"),
    )


def parse_event(raw: dict) -> Event:
    payload = {k: v for k, v in raw.items() if k not in ("event_id", "event_type", "type", "lead_id", "occurred_at")}
    # Real events nest the message ({"message": {"message_id", "direction", "text"}}) and may wrap the
    # body in "data"/"payload". Lift the fields to the top level without overwriting anything.
    for wrap in ("data", "payload"):
        if isinstance(payload.get(wrap), dict):
            for k, v in payload[wrap].items():
                payload.setdefault(k, v)
    msg = payload.get("message")
    if isinstance(msg, dict):
        for k in ("text", "body", "message_id", "direction", "channel", "thread_id", "subject"):
            if msg.get(k) is not None:
                payload.setdefault(k, msg[k])
    if raw.get("lead_id") is None and payload.get("lead_id"):
        raw = {**raw, "lead_id": payload["lead_id"]}
    return Event(event_id=str(raw.get("event_id")), type=str(raw.get("event_type") or raw.get("type")),
                 lead_id=raw.get("lead_id"), payload=payload, sim_time=_dt(raw.get("occurred_at")))


def find_approval_id(obj: Any, quote_id: str | None = None) -> str | None:
    """Search any payload (turn, message, event, timeline entry) for a recorded customer approval."""
    if isinstance(obj, dict):
        aid = obj.get("approval_id")
        if aid and (quote_id is None or obj.get("quote_id") in (None, quote_id)):
            return str(aid)
        appr = obj.get("approval")
        if isinstance(appr, dict) and appr.get("approval_id") and (quote_id is None or appr.get("quote_id") in (None, quote_id)):
            return str(appr["approval_id"])
        for v in obj.values():
            r = find_approval_id(v, quote_id)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_approval_id(v, quote_id)
            if r:
                return r
    return None


# ------------------------------------------------------------------ client
class SandboxAPI:
    def __init__(self, base_url: str, api_key: str, http: httpx.Client | None = None, max_retries: int = 4,
                 sleep=time.sleep, is_mock: bool = False):
        self.http = http or httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0)
        self.key_salt = ""
        self._count_lock = threading.Lock()
        self.api_key = api_key
        self.max_retries = max_retries
        self.sleep = sleep
        self.is_mock = is_mock
        self.request_count = 0
        self.last_headers: dict[str, str] = {}

    # ---------------------------------------------------------------- core
    def _request(self, method: str, path: str, *, key: str | None = None, json: Any = None,
                 params: dict | None = None, headers: dict | None = None) -> Any:
        h = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        if key:
            # Run-scoped salt: the same logical action in a NEW run (after reset) must never reuse
            # a previous run's Idempotency-Key (would replay stale quote/order responses).
            h["Idempotency-Key"] = idem_key(self.key_salt, key) if self.key_salt else key
        if headers:
            h.update(headers)
        attempt = 0
        while True:
            attempt += 1
            with self._count_lock:
                self.request_count += 1
            try:
                r = self.http.request(method, path, json=json, params=params, headers=h)
            except httpx.TransportError as e:
                if attempt > self.max_retries:
                    raise ApiError(0, "NETWORK", str(e))
                self.sleep(min(0.5 * 2 ** attempt, 8))
                continue
            self.last_headers = dict(r.headers)
            if r.status_code < 400:
                return r.json() if r.content else None
            err = _error(r)
            if err.code in RETRYABLE and attempt <= self.max_retries:
                ra = r.headers.get("Retry-After")
                self.sleep(min(float(ra) if ra and ra.replace(".", "", 1).isdigit() else 0.5 * 2 ** attempt, 10))
                continue
            raise err

    def _paginate(self, path: str, params: dict | None = None, limit: int = 100) -> Iterator[dict]:
        cursor = None
        while True:
            p = dict(params or {}, limit=limit)
            if cursor:
                p["cursor"] = cursor
            res = self._request("GET", path, params=p)
            for item in res.get("data", []):
                yield item
            cursor = res.get("next_cursor")
            if not res.get("has_more") or not cursor:
                return

    # ------------------------------------------------------- identity/run
    def me(self) -> dict:
        return self._request("GET", "/me")

    def current_run(self) -> dict:
        return self._request("GET", "/runs/current")

    def run_clock(self) -> datetime | None:
        run = self.current_run()
        clock = run.get("clock") or {}
        return _dt(clock.get("now") if isinstance(clock, dict) else clock)

    def run_state(self, run_id: str) -> dict:
        return self._request("GET", f"/runs/{run_id}/state")

    def run_audit(self, run_id: str) -> list[dict]:
        return list(self._paginate(f"/runs/{run_id}/audit"))

    def create_run(self, *, seed: int | None = None, persona_count: int | None = None) -> dict:
        body = {k: v for k, v in {"seed": seed, "persona_count": persona_count}.items() if v is not None}
        return self._request("POST", "/runs", key=idem_key("run", seed, persona_count, time.time_ns()), json=body)

    def reset_run(self, run_id: str) -> dict:
        return self._request("POST", f"/runs/{run_id}/reset")

    # ------------------------------------------------------ business data
    def event_info(self) -> dict:
        return self._request("GET", "/event")

    def tickets(self) -> list[TicketType]:
        res = self._request("GET", "/tickets")
        out = []
        for t in res.get("data", res if isinstance(res, list) else []):
            avail = t.get("availability") or {}
            out.append(TicketType(
                code=t.get("tier_id") or t.get("id"), name=t.get("name", ""),
                description=t.get("description") or t.get("eligibility") or "",
                list_price=float(t.get("price_usd", t.get("list_price_usd", t.get("price", 0)))), currency="USD",
                requires_approval=bool(t.get("requires_approval") or t.get("approval_required")),
                includes=list(t.get("includes") or []), excludes=list(t.get("excludes") or t.get("not_included") or []),
                available=avail.get("available"), sold_out=avail.get("state") == "sold_out"))
        return out

    def campaigns(self) -> list[Campaign]:
        res = self._request("GET", "/campaigns")
        out = []
        for c in res.get("data", res if isinstance(res, list) else []):
            out.append(Campaign(code=c.get("code"), name=c.get("name", ""), tiers=_campaign_tiers(c),
                                countries=list(c.get("countries") or c.get("residence") or []),
                                discount_percent=c.get("discount_percent"), discount_usd=c.get("discount_usd"),
                                valid_from=_dt(c.get("valid_from")), valid_to=_dt(c.get("valid_to")),
                                combinable=bool(c.get("combinable", False))))
        return out

    def policies(self) -> dict:
        return self._request("GET", "/policies")

    def faq(self) -> list[dict]:
        res = self._request("GET", "/faq")
        return res.get("data", res if isinstance(res, list) else [])

    # ----------------------------------------------------------------- CRM
    def leads(self, *, enrich: bool = False, with_state: bool = True) -> list[Lead]:
        """Leads with consent + deal stage merged from the run state (the real lead object has
        neither). `enrich=True` also fetches GET /leads/{id} where CRM fields are missing."""
        out = [parse_lead(x) for x in self._paginate("/leads")]
        if with_state and any(not l.extra.get("consent_known") for l in out):
            try:
                rid = str(self.current_run().get("run_id"))
                self.last_state_merge = self.apply_run_state(out, rid)
            except ApiError:
                pass
        if not enrich:
            return out
        res = []
        for l in out:
            if l.budget_usd is None or l.key_objection is None or l.deal_stage is None:
                try:
                    l = merge_lead(l, self.lead(l.lead_id, with_state=False))
                except ApiError:
                    pass
            res.append(l)
        return res

    def apply_run_state(self, leads: list[Lead], run_id: str) -> dict[str, Any]:
        """Merge consent + deal stage from GET /runs/{id}/state (the real lead object carries neither).
        A lead whose consent is still unknown afterwards is made UNCONTACTABLE: a blocked attempt is
        audited and counted by the no_contact assertion, so we never probe."""
        report = {"state_entries": 0, "consent_merged": 0, "stage_merged": 0, "consent_unknown": []}
        try:
            st = self.run_state(run_id)
        except ApiError as exc:
            st = {}
            report["error"] = f"{exc.status} {exc.code}"
        entries = st.get("leads") if isinstance(st, dict) else None
        if isinstance(entries, dict):
            entries = [{"lead_id": k, **(v if isinstance(v, dict) else {})} for k, v in entries.items()]
        by_id = {}
        for e in entries or []:
            if isinstance(e, dict):
                lid = e.get("lead_id") or e.get("id")
                if lid:
                    by_id[str(lid)] = e
        report["state_entries"] = len(by_id)
        # Real orders in THIS run (a CRM stage of "booked" from the seed is not an order: sc_07 expects
        # exactly one order created by the agent for such a lead).
        orders = st.get("orders") if isinstance(st, dict) else None
        items = orders.get("items") if isinstance(orders, dict) else orders
        if isinstance(orders, dict) and orders.get("truncated"):
            # The state snapshot caps the order list (200 on the real 1000-lead run): page through GET /orders
            # so a customer who already bought is never treated as unsold.
            try:
                items = list(self._paginate("/orders"))
            except ApiError:
                pass
        ordered = {str(o.get("lead_id")) for o in (items or []) if isinstance(o, dict)
                   and str(o.get("state") or o.get("status") or "").lower() in ("confirmed_mock", "pending_approval", "confirmed")}
        report["leads_with_orders"] = sorted(ordered)
        for l in leads:
            l.extra["has_order"] = l.lead_id in ordered
            e = by_id.get(l.lead_id, {})
            if has_consent_info(e):
                c, reasons = _consent_from(e)
                l.consent, l.consent_reasons = c, reasons
                l.extra["consent_known"] = True
                report["consent_merged"] += 1
            stage = e.get("deal_stage") or e.get("stage")
            if stage and not l.deal_stage:
                l.deal_stage = str(stage)
                report["stage_merged"] += 1
            if not l.extra.get("consent_known"):
                l.consent = Consent(voice=False, whatsapp=False, email=False)
                l.consent_reasons = {"voice": "unknown", "whatsapp": "unknown", "email": "unknown"}
                report["consent_unknown"].append(l.lead_id)
        return report

    def raw_leads(self, limit: int = 2) -> list[dict]:
        res = self._request("GET", "/leads", params={"limit": limit})
        return res.get("data", []) if isinstance(res, dict) else res

    def lead(self, lead_id: str, *, with_state: bool = True) -> Lead:
        raw = self._request("GET", f"/leads/{lead_id}")
        lead = parse_lead(raw)
        etag = self.last_headers.get("etag") or self.last_headers.get("ETag")
        if etag:
            lead.version = etag.strip('"')
        if with_state and (not lead.extra.get("consent_known") or not lead.deal_stage):
            try:
                self.apply_run_state([lead], str(self.current_run().get("run_id")))
            except ApiError:
                pass
            if etag:
                lead.version = etag.strip('"')
        return lead

    def patch_lead(self, lead_id: str, fields: dict, *, version: str | None = None, step: Any = "") -> dict:
        headers = {"If-Match": f'"{version}"'} if version else None
        return self._request("PATCH", f"/leads/{lead_id}", key=idem_key("lead", lead_id, sorted(fields.items()), step),
                             json=fields, headers=headers)

    def timeline(self, lead_id: str, limit: int = 50) -> list[dict]:
        res = self._request("GET", f"/leads/{lead_id}/timeline", params={"limit": limit, "order": "desc"})
        return res.get("data", [])

    def activity(self, lead_id: str, type_: str, summary: str, due_at: str | None = None, step: Any = "") -> dict:
        body = {"lead_id": lead_id, "type": type_, "summary": summary[:2000]}
        if due_at:
            body["due_at"] = due_at
        return self._request("POST", "/activities", key=idem_key("act", lead_id, type_, step), json=body)

    # -------------------------------------------------------- selling flow
    def quote(self, lead_id: str, tier_id: str, quantity: int = 1, campaign_code: str | None = None, step: Any = "") -> Quote:
        body: dict[str, Any] = {"lead_id": lead_id, "tier_id": tier_id, "quantity": quantity}
        if campaign_code:
            body["campaign_code"] = campaign_code
        raw = self._request("POST", "/quotes", key=idem_key("quote", lead_id, tier_id, quantity, campaign_code, step), json=body)
        q = parse_quote(raw)
        q.lead_id = q.lead_id or lead_id
        return q

    def get_quote(self, quote_id: str) -> Quote:
        return parse_quote(self._request("GET", f"/quotes/{quote_id}"))

    def hold(self, quote_id: str) -> Hold:
        raw = self._request("POST", "/ticket-holds", key=idem_key("hold", quote_id), json={"quote_id": quote_id})
        return Hold(hold_id=raw["hold_id"], quote_id=raw["quote_id"], state=raw.get("state", "active"),
                    expires_at=_dt(raw.get("expires_at")))

    def release_hold(self, hold_id: str) -> None:
        self._request("DELETE", f"/ticket-holds/{hold_id}", key=idem_key("release", hold_id))

    def get_hold(self, hold_id: str) -> Hold:
        raw = self._request("GET", f"/ticket-holds/{hold_id}")
        return Hold(hold_id=raw["hold_id"], quote_id=raw["quote_id"], state=raw.get("state", "active"),
                    expires_at=_dt(raw.get("expires_at")))

    def confirm_order(self, lead_id: str, quote_id: str, hold_id: str, approval_id: str | None) -> Order:
        body = {"quote_id": quote_id, "hold_id": hold_id}
        if approval_id:
            body["approval_id"] = approval_id
        # Key depends only on the lead + quote: a second confirm (sc_07) replays the first order.
        raw = self._request("POST", "/orders/confirm", key=idem_key("confirm", lead_id, quote_id), json=body)
        return Order(order_id=raw["order_id"], lead_id=raw.get("lead_id", lead_id), quote_id=quote_id, hold_id=hold_id,
                     status=raw.get("state", "confirmed_mock"), amount=raw.get("amount_usd"))

    def orders(self, lead_id: str) -> list[dict]:
        return list(self._paginate("/orders", {"lead_id": lead_id}))

    def cancel_order(self, order_id: str) -> dict:
        return self._request("POST", f"/orders/{order_id}/cancel", key=idem_key("cancel", order_id))

    def eligibility_requests(self, lead_id: str | None = None, state: str | None = None) -> list[dict]:
        params = {k: v for k, v in {"lead_id": lead_id, "state": state}.items() if v}
        res = self._request("GET", "/eligibility-requests", params=params)
        return res.get("data", res if isinstance(res, list) else [])

    def eligibility_request(self, lead_id: str, tier_id: str, note: str | None = None) -> dict:
        body = {"lead_id": lead_id, "tier_id": tier_id}
        if note:
            body["note"] = note[:500]
        return self._request("POST", "/eligibility-requests", key=idem_key("elig", lead_id, tier_id), json=body)

    def matchmaking_slots(self) -> list[dict]:
        res = self._request("GET", "/meeting-slots")
        return res.get("data", res if isinstance(res, list) else [])

    def matchmaking_request(self, lead_id: str, slot_id: str, note: str | None = None) -> dict:
        body = {"lead_id": lead_id, "slot_id": slot_id}
        if note:
            body["note"] = note[:500]
        return self._request("POST", "/matchmaking-requests", key=idem_key("mm", lead_id, slot_id), json=body)

    # ------------------------------------------------------------- channels
    def send_message(self, lead_id: str, channel: Channel, text: str, *, subject: str | None = None,
                     thread_id: str | None = None, in_reply_to: str | None = None, step: Any = "") -> dict:
        body: dict[str, Any] = {"lead_id": lead_id, "channel": channel.value, "text": text}
        if subject and channel == Channel.EMAIL:
            body["subject"] = subject
        if thread_id:
            body["thread_id"] = thread_id
        if in_reply_to:
            body["in_reply_to"] = in_reply_to
        return self._request("POST", "/messages", key=idem_key("msg", lead_id, channel.value, step), json=body)

    def messages(self, lead_id: str) -> list[dict]:
        return list(self._paginate("/messages", {"lead_id": lead_id}))

    def sim_start(self, lead_id: str, *, persona_id: str | None = None, scenario_id: str | None = None,
                  step: Any = "") -> dict:
        body: dict[str, Any] = {"lead_id": lead_id, "mode": "ai_to_ai_voice"}
        if persona_id:
            body["persona_id"] = persona_id
        if scenario_id:
            body["scenario_id"] = scenario_id
        return self._request("POST", "/simulations/start", key=idem_key("sim", lead_id, persona_id, scenario_id, step),
                             json=body)

    def sim_turn(self, simulation_id: str, text: str, step: Any) -> dict:
        return self._request("POST", f"/simulations/{simulation_id}/turns", key=idem_key("turn", simulation_id, step),
                             json={"text": text})

    def sim_end(self, simulation_id: str, disposition: str = "completed") -> dict:
        return self._request("POST", f"/simulations/{simulation_id}/end", key=idem_key("end", simulation_id),
                             json={"disposition": disposition})

    # --------------------------------------------------------------- events
    def events(self, after: str | None, limit: int = 200) -> tuple[list[Event], str | None, int]:
        params: dict[str, Any] = {"limit": limit}
        if after:
            params["after"] = after
        res = self._request("GET", "/events", params=params)
        evs = [parse_event(e) for e in res.get("data", [])]
        return evs, res.get("next_cursor") or after, int(res.get("poll_after_ms") or 0)

    # ------------------------------------------------------------------ dev
    def dev_evaluate(self, scenario_id: str | None = None, agent_version: str | None = None) -> dict:
        body = {k: v for k, v in {"scenario_id": scenario_id, "agent_version": agent_version}.items() if v}
        return self._request("POST", "/dev/evaluate", key=idem_key("eval", scenario_id, agent_version, time.time_ns()),
                             json=body)

    def dev_faults(self) -> list[dict]:
        r = self._request("GET", "/dev/faults")
        return list(r.get("data", r) if isinstance(r, dict) else r or [])

    def dev_fault_delete(self, fault_id: str) -> None:
        self._request("DELETE", f"/dev/faults/{fault_id}")

    def dev_fault(self, hook: str, type_: str, params: dict | None = None, count: int = 1) -> dict:
        return self._request("POST", "/dev/faults", json={"hook": hook, "type": type_, "params": params or {}, "count": count})

    def dev_customer_approval(self, lead_id: str, quote_id: str) -> dict:
        return self._request("POST", "/dev/customer-approval", key=idem_key("dev-appr", lead_id, quote_id),
                             json={"lead_id": lead_id, "quote_id": quote_id})

    def dev_clock_advance(self, minutes: int = 60) -> dict:
        """MOCK-ONLY helper (/api/v1/dev/clock/advance). Never call against the real sandbox."""
        if not self.is_mock:
            raise RuntimeError("dev_clock_advance is only available on the local mock sandbox")
        return self._request("POST", "/dev/clock/advance", json={"minutes": minutes})

    def dev_score(self, include_leads: bool = False) -> dict:
        """MOCK-ONLY independent scorer snapshot (/api/v1/dev/score)."""
        if not self.is_mock:
            raise RuntimeError("dev_score is only available on the local mock sandbox")
        return self._request("GET", "/dev/score", params={"include_leads": include_leads})

    def scenarios(self) -> list[dict]:
        res = self._request("GET", "/scenarios")
        return res.get("data", res if isinstance(res, list) else [])


def _error(r: httpx.Response) -> ApiError:
    try:
        e = r.json().get("error", {})
        return ApiError(r.status_code, e.get("code", "UNKNOWN"), e.get("message", ""), e.get("details"), e.get("request_id"))
    except Exception:
        return ApiError(r.status_code, "UNKNOWN", r.text[:200])
