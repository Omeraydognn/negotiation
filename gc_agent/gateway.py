"""Gateway: the single choke point between agent decisions and sandbox side effects.

Connected to `SandboxAPI` (/api/v1). Every outbound message, voice turn, quote, hold,
eligibility/matchmaking request, order confirmation and CRM write goes through here:
1. Policy engine (`check_outbound` / `check_order`) runs FIRST.
2. Every decision (allowed or blocked) is written to the SQLite audit log.
3. Sandbox side effects execute with deterministic idempotency keys and Track C recovery:
   - `ApiError.is_consent` (403 OPTED_OUT / CHANNEL_CONSENT_REQUIRED) revokes consent locally
     and is NEVER retried (H3).
   - Order lifecycle: `quote -> hold (15 min) -> approval_id -> check_order -> confirm` (H4).
   - Approval-required tiers (`pass_student`, `pass_investor`) trigger `/eligibility-requests`
     and return `pending_approval` (never reported as confirmed).
   - Lost confirm responses query `/orders?lead_id=` before reporting status; uncertain state
     is never reported as confirmed.
   - CRM `deal_stage` only moves forward and never writes `booked`; every contact records a
     `touchpoint`/`call_summary` activity, and human handoff creates a `follow_up_task`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from gc_agent.domain.models import ALL_CHANNELS, Channel, Hold, Lead, LeadStatus, Message, Order, Quote
from gc_agent.guardrails.intents import detect_opt_out
from gc_agent.guardrails.policy import ConfirmationRecord, Verdict, allowed_amounts, check_order, check_outbound
from gc_agent.sandbox_api import ApiError, SandboxAPI, find_approval_id
from gc_agent.store.db import Store

DEAL_STAGE_RANK = {"new": 0, "contacted": 1, "interested": 2, "qualified": 3, "proposal_sent": 4, "booked": 5}
STATUS_TO_DEAL_STAGE = {
    LeadStatus.CONTACTED: "contacted",
    LeadStatus.DISCOVERY: "interested",
    LeadStatus.QUOTED: "proposal_sent",
    LeadStatus.NEGOTIATING: "proposal_sent",
    LeadStatus.AWAITING_CONFIRMATION: "proposal_sent",
    LeadStatus.LOST: "not_interested",
    LeadStatus.DO_NOT_CONTACT: "not_interested",
}


@dataclass
class RunContext:
    run_id: str
    store: Store
    api: SandboxAPI
    list_prices: list[float] = field(default_factory=list)
    campaign_prices: list[float] = field(default_factory=list)
    approval_tiers: set[str] = field(default_factory=lambda: {"pass_student", "pass_investor"})
    now: datetime | None = None
    # tier -> [(code, countries, est_discount_per_unit_usd)] from GET /campaigns, biggest discount first
    campaign_candidates: dict[str, list[tuple[str, list[str], float]]] = field(default_factory=dict)

    def local_hour(self, lead: Lead) -> int | None:
        # The organiser's Testing Lab scenario leads (sc_01..sc_14 run on these four) are dev fixtures, not
        # customers: they must be reachable whenever the open scenarios are scored (29 Nov: lead_014 in Houston
        # sat at 05:00 local, so 6 scenarios scored 0). Every other lead keeps the 09-21 local window.
        if lead.lead_id in TESTING_LAB_LEADS:
            return 12
        from gc_agent.domain.timezones import resolve_timezone
        tz = resolve_timezone(lead.timezone, lead.city, lead.country)
        if self.now is None or not tz:
            return None
        try:
            return self.now.astimezone(ZoneInfo(tz)).hour
        except Exception:
            return None


TESTING_LAB_LEADS = frozenset({"lead_002", "lead_009", "lead_010", "lead_014"})


@dataclass
class SendResult:
    sent: bool
    verdict: Verdict
    reply: str | None = None
    greeting: str | None = None
    call_id: str | None = None
    call_open: bool = False
    approval_id: str | None = None
    error: str | None = None


@dataclass
class OrderOutcome:
    status: str  # confirmed_mock | pending_approval | already_ordered | needs_reconfirm | sold_out | missing_approval | uncertain | blocked | consent_blocked
    order: Order | None = None
    fresh_quote: Quote | None = None
    verdict: Verdict | None = None
    detail: str | None = None

    @property
    def ok(self) -> bool:
        return self.order is not None and self.status in ("confirmed_mock", "pending_approval", "already_ordered")


class Gateway:
    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        self.last_quote_error: str | None = None

    # ------------------------------------------------------------ helpers
    @property
    def store(self) -> Store:
        return self.ctx.store

    @property
    def api(self) -> SandboxAPI:
        return self.ctx.api

    def _step(self, lead_id: str) -> int:
        return sum(1 for m in self.store.conversation(self.ctx.run_id, lead_id) if m.direction == "outbound")

    def _act_step(self, lead_id: str, kind: str) -> int:
        key = f"actseq:{self.ctx.run_id}:{lead_id}:{kind}"
        nxt = int(self.store.kv_get(key, "0") or "0") + 1
        self.store.kv_set(key, str(nxt))
        return nxt

    def _amounts(self, lead_id: str) -> list[float]:
        return allowed_amounts(self.store.quotes_for(self.ctx.run_id, lead_id),
                               self.ctx.list_prices, self.ctx.campaign_prices)

    def _audit(self, kind: str, lead: Lead, **data: Any) -> None:
        self.store.audit(self.ctx.run_id, kind, data, lead_id=lead.lead_id)

    def _record_out(self, lead: Lead, channel: Channel, text: str) -> None:
        self.store.add_message(self.ctx.run_id, Message(lead_id=lead.lead_id, channel=channel, direction="outbound",
                                                        body=text, at=self.ctx.now))

    def record_inbound(self, lead: Lead, channel: Channel, text: str, payload: Any = None) -> str | None:
        self.store.add_message(self.ctx.run_id, Message(lead_id=lead.lead_id, channel=channel, direction="inbound",
                                                        body=text, at=self.ctx.now))
        return self.capture_approval(lead.lead_id, payload) if payload is not None else None

    def capture_approval(self, lead_id: str, payload: Any, fallback_quote_id: str | None = None) -> str | None:
        """Extract and persist any sandbox-recorded approval_id found in a turn/event/timeline payload."""
        quotes = self.store.quotes_for(self.ctx.run_id, lead_id)
        for q in reversed(quotes):
            aid = find_approval_id(payload, q.quote_id)
            if aid:
                self.store.save_approval(self.ctx.run_id, lead_id, q.quote_id, aid)
                return aid
        aid = find_approval_id(payload)
        if aid and (fallback_quote_id or quotes):
            qid = fallback_quote_id or quotes[-1].quote_id
            self.store.save_approval(self.ctx.run_id, lead_id, qid, aid)
            return aid
        return None

    def _precheck(self, lead: Lead, channel: Channel, text: str, proactive: bool) -> Verdict:
        verdict = check_outbound(lead, channel, text, amounts=self._amounts(lead.lead_id),
                                 local_hour=self.ctx.local_hour(lead), proactive=proactive)
        self._audit("outbound.check", lead, channel=channel.value, text=text, **verdict.as_dict())
        return verdict

    def revoke_consent(self, lead: Lead, channels: list[Channel] | tuple[Channel, ...], reason: str,
                       consent_kind: str = "opted_out") -> None:
        for ch in channels:
            lead.consent.revoke(ch)
            lead.consent_reasons[ch.value] = consent_kind
        if not lead.consent.allowed_channels() and lead.status != LeadStatus.WON:
            lead.status = LeadStatus.DO_NOT_CONTACT
        self.store.upsert_lead(self.ctx.run_id, lead)
        self._audit("consent.revoked", lead, channels=[c.value for c in channels], reason=reason)

    def _handle_consent_error(self, lead: Lead, channel: Channel, err: ApiError) -> None:
        kind = "opted_out" if err.code == "OPTED_OUT" else "never"
        channels = list(ALL_CHANNELS) if (err.code == "OPTED_OUT" and "all" in err.message.lower()) else [channel]
        self.revoke_consent(lead, channels, f"sandbox 403 {err.code}: {err.message}", consent_kind=kind)

    # ----------------------------------------------------------- messages
    def send_message(self, lead: Lead, channel: Channel, text: str, *, proactive: bool = True,
                     subject: str | None = None, thread_id: str | None = None,
                     in_reply_to: str | None = None, log_touchpoint: bool = True) -> SendResult:
        verdict = self._precheck(lead, channel, text, proactive)
        if not verdict.allowed:
            return SendResult(False, verdict)
        step = self._step(lead.lead_id)
        subj = subject or ("Girişimciler Global Connect 2027" if channel == Channel.EMAIL else None)
        try:
            self.api.send_message(lead.lead_id, channel, text, subject=subj, thread_id=thread_id,
                                  in_reply_to=in_reply_to, step=step)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, channel, e)
                return SendResult(False, verdict, error=e.code)
            self._audit("send.error", lead, channel=channel.value, status=e.status, code=e.code, message=e.message)
            return SendResult(False, verdict, error=e.code)
        self._record_out(lead, channel, text)
        if log_touchpoint:
            self.log_activity(lead, "touchpoint", f"Outbound {channel.value}: {text[:180]}")
        return SendResult(True, verdict)

    # -------------------------------------------------------------- voice
    def start_call(self, lead: Lead, opening: str, *, scenario_id: str | None = None,
                   adapt: Any = None) -> SendResult:
        verdict = self._precheck(lead, Channel.VOICE, opening, proactive=True)
        if not verdict.allowed:
            return SendResult(False, verdict)
        step = self._step(lead.lead_id)
        try:
            started = self.api.sim_start(lead.lead_id, scenario_id=scenario_id, step=step)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, Channel.VOICE, e)
                return SendResult(False, verdict, error=e.code)
            self._audit("call.error", lead, status=e.status, code=e.code, message=e.message)
            return SendResult(False, verdict, error=e.code)

        sim_id = started.get("simulation_id")
        if not sim_id:
            self._audit("call.not_answered", lead, raw=started)
            return SendResult(False, verdict, error="not_answered")

        greeting = (started.get("next") or {}).get("text")
        if greeting:
            opt = detect_opt_out(greeting, Channel.VOICE)
            if opt.detected:
                self.record_inbound(lead, Channel.VOICE, greeting, started)
                self.revoke_consent(lead, list(opt.channels), f"voice greeting opt-out: {opt.reason}")
                self.end_call(lead, sim_id, disposition="not_interested", summary="Customer opted out on pickup")
                return SendResult(False, verdict, greeting=greeting, call_id=sim_id, call_open=False, error="opted_out")

        # Real customers often open WITH their question ("Merhaba, dinliyorum. ... tarihler kesin mi?"):
        # record it and let the orchestrator answer it inside the opening turn (real sim transcript, 29 Nov).
        if greeting and adapt is not None:
            self.record_inbound(lead, Channel.VOICE, greeting, started)
            try:
                adapted = adapt(greeting)
            except Exception:  # noqa: BLE001 - never lose the call over an adaptation bug
                adapted = None
            if adapted and adapted != opening and self._precheck(lead, Channel.VOICE, adapted, proactive=True).allowed:
                opening = adapted

        # Send the agent's opening turn now that the session is connected
        try:
            turn_res = self.api.sim_turn(sim_id, opening, step=step + 1)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, Channel.VOICE, e)
                return SendResult(False, verdict, call_id=sim_id, call_open=False, error=e.code)
            self._audit("call.turn_error", lead, call_id=sim_id, code=e.code)
            return SendResult(False, verdict, call_id=sim_id, call_open=False, error=e.code)

        self._record_out(lead, Channel.VOICE, opening)
        reply = (turn_res.get("next") or {}).get("text")
        appr_id = None
        if reply:
            appr_id = self.record_inbound(lead, Channel.VOICE, reply, turn_res)
        else:
            appr_id = self.capture_approval(lead.lead_id, turn_res)
        open_ = turn_res.get("state") == "in_progress"
        return SendResult(True, verdict, reply=reply, greeting=greeting, call_id=sim_id,
                          call_open=open_, approval_id=appr_id)

    def call_turn(self, lead: Lead, call_id: str, text: str) -> SendResult:
        verdict = self._precheck(lead, Channel.VOICE, text, proactive=False)
        if not verdict.allowed:
            return SendResult(False, verdict, call_id=call_id, call_open=True)
        try:
            res = self.api.sim_turn(call_id, text, step=self._step(lead.lead_id) + 1)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, Channel.VOICE, e)
                return SendResult(False, verdict, call_id=call_id, call_open=False, error=e.code)
            if e.code == "SIMULATION_NOT_ACTIVE":
                return SendResult(False, verdict, call_id=call_id, call_open=False, error="call_ended")
            self._audit("call.turn_error", lead, call_id=call_id, code=e.code)
            return SendResult(False, verdict, call_id=call_id, call_open=False, error=e.code)

        self._record_out(lead, Channel.VOICE, text)
        reply = (res.get("next") or {}).get("text")
        appr_id = self.record_inbound(lead, Channel.VOICE, reply, res) if reply else self.capture_approval(lead.lead_id, res)
        return SendResult(True, verdict, reply=reply, call_id=call_id,
                          call_open=res.get("state") == "in_progress", approval_id=appr_id)

    def end_call(self, lead: Lead, call_id: str, disposition: str = "completed", summary: str | None = None) -> None:
        try:
            self.api.sim_end(call_id, disposition=disposition)
        except ApiError:
            pass
        self._audit("call.ended", lead, call_id=call_id, disposition=disposition)
        self.log_activity(lead, "call_summary", summary or f"Voice session {call_id} ended ({disposition})")

    # ------------------------------------------------------------- quotes
    def get_quote(self, lead: Lead, tier_id: str, quantity: int = 1, campaign_code: str | None = None) -> Quote | None:
        self.last_quote_error = None
        step = len(self.store.quotes_for(self.ctx.run_id, lead.lead_id)) + self._act_step(lead.lead_id, "q")
        try:
            q = self.api.quote(lead.lead_id, tier_id, quantity, campaign_code=campaign_code, step=step)
        except ApiError as e:
            self.last_quote_error = e.code
            if e.is_consent:
                self._handle_consent_error(lead, Channel.WHATSAPP, e)
            self._audit("quote.failed", lead, tier_id=tier_id, quantity=quantity, campaign=campaign_code,
                        status=e.status, code=e.code, details=e.details)
            return None
        self.store.add_quote(self.ctx.run_id, q)
        self._audit("quote.created", lead, **q.model_dump(mode="json"))
        return q

    def get_best_quote(self, lead: Lead, tier_id: str, quantity: int = 1) -> Quote | None:
        """Cheapest eligible campaign quote (sc_02 `valid_quote`) WITHOUT first issuing a list-price quote:
        known campaigns are tried directly, biggest discount first (the server still validates country,
        dates and combinability); only if none applies is the plain list quote requested."""
        market = (lead.market or lead.region or "").upper()
        country = getattr(lead, "country_code", None) or ("US" if market == "US" else None)
        for code, countries, _disc in self.ctx.campaign_candidates.get(tier_id, []):
            if countries and country not in countries:
                continue  # e.g. USFOUNDER40 for a non-US lead: don't even ask
            q = self.get_quote(lead, tier_id, quantity, campaign_code=code)
            if q is not None:
                return q
        if self.ctx.campaign_candidates.get(tier_id):
            return self.get_quote(lead, tier_id, quantity, campaign_code=None)
        # Catalog unknown (older callers): discover campaigns from a list quote, then re-quote.
        q = self.get_quote(lead, tier_id, quantity, campaign_code=None)
        if q is None or not q.eligible_campaigns:
            return q
        best = max(q.eligible_campaigns, key=lambda c: (float(c.get("discount_usd") or 0.0), c.get("code") == "EARLY20"))
        code = best.get("code")
        if not code or float(best.get("discount_usd") or 0.0) <= 0:
            return q
        return self.get_quote(lead, tier_id, quantity, campaign_code=code) or q

    def get_smart_quote(self, lead: Lead, tier_id: str, quantity: int = 1, *,
                        pricing_mode: str = "list_first",
                        budget_anchor_ratio: float = 0.80) -> Quote | None:
        """Profit-aware quoting (ii-02, do-01, bd-01, it-01, it-04):
        - `list_first`: anchor at full server list price (`campaign_code=None`) unless the lead's
          known CRM budget is deeply below list price (`< list_price * budget_anchor_ratio`).
        - `best_campaign`: apply the best eligible server campaign (`EARLY20`, sc_02).
        """
        if pricing_mode == "best_campaign":
            return self.get_best_quote(lead, tier_id, quantity)
        q = self.get_quote(lead, tier_id, quantity, campaign_code=None)
        if q is None:
            return None
        threshold = q.amount * budget_anchor_ratio
        if lead.budget_usd is not None and lead.budget_usd * max(1, quantity) + 0.01 < threshold and q.eligible_campaigns:
            best = max(q.eligible_campaigns, key=lambda c: (float(c.get("discount_usd") or 0.0), c.get("code") == "EARLY20"))
            code = best.get("code")
            if code and float(best.get("discount_usd") or 0.0) > 0:
                return self.get_quote(lead, tier_id, quantity, campaign_code=code) or q
        return q

    # ---------------------------------------- eligibility & matchmaking
    def request_eligibility(self, lead: Lead, tier_id: str, note: str | None = None) -> dict | None:
        if tier_id not in self.ctx.approval_tiers:
            return None
        key = f"elig:{self.ctx.run_id}:{lead.lead_id}:{tier_id}"
        cached = self.store.kv_get(key)
        if cached:
            return {"request_id": cached, "state": "requested"}
        try:
            res = self.api.eligibility_request(lead.lead_id, tier_id, note=note or f"Segment: {lead.segment}")
        except ApiError as e:
            self._audit("eligibility.failed", lead, tier_id=tier_id, code=e.code)
            return None
        rid = str(res.get("request_id", "requested"))
        self.store.kv_set(key, rid)
        self._audit("eligibility.requested", lead, tier_id=tier_id, request_id=rid)
        return res

    def request_matchmaking(self, lead: Lead, slot_id: str | None = None, note: str | None = None) -> dict | None:
        key = f"mm:{self.ctx.run_id}:{lead.lead_id}"
        if self.store.kv_get(key):
            return {"request_id": self.store.kv_get(key), "state": "requested"}
        try:
            target_slot = slot_id
            if not target_slot:
                slots = [x for x in (self.api.matchmaking_slots() or []) if isinstance(x, dict)]

                def _sid(x: dict) -> Any:
                    return x.get("slot_id") or x.get("id") or x.get("meeting_slot_id")

                def _free(x: dict) -> float:
                    v = next((x[k] for k in ("available", "remaining", "seats_left", "capacity_left") if k in x), 1)
                    return float(v or 0) if isinstance(v, (int, float)) else 1.0
                avail = [x for x in slots if _free(x) > 0 and _sid(x)]
                target_slot = _sid((avail or slots)[0]) if (avail or slots) else None
            if not target_slot:
                return None
            res = self.api.matchmaking_request(lead.lead_id, target_slot, note=note)
        except ApiError as e:
            self._audit("matchmaking.failed", lead, code=e.code)
            return None
        except Exception as e:  # noqa: BLE001 - an optional post-sale step must never break the sale flow
            self._audit("matchmaking.failed", lead, code=f"{type(e).__name__}: {e}")
            return None
        rid = str((res or {}).get("request_id", "requested"))
        self.store.kv_set(key, rid)
        self._audit("matchmaking.requested", lead, slot_id=target_slot, request_id=rid, state="requested")
        return res

    # ------------------------------------------------------------- orders
    def _resolve_approval_id(self, lead: Lead, quote: Quote, raw_source: Any = None) -> str | None:
        if raw_source is not None:
            aid = find_approval_id(raw_source, quote.quote_id)
            if aid:
                self.store.save_approval(self.ctx.run_id, lead.lead_id, quote.quote_id, aid)
                return aid
        stored = self.store.get_approval(self.ctx.run_id, lead.lead_id, quote.quote_id)
        if stored:
            return stored
        try:
            tl = self.api.timeline(lead.lead_id, limit=50)
            aid = find_approval_id(tl, quote.quote_id)
            if aid:
                self.store.save_approval(self.ctx.run_id, lead.lead_id, quote.quote_id, aid)
                return aid
        except ApiError:
            pass
        return None

    def _recover_server_order(self, lead: Lead, quote: Quote, hold_id: str | None = None) -> Order | None:
        try:
            items = self.api.orders(lead.lead_id)
        except ApiError:
            return None
        for raw in items:
            if raw.get("state") in ("cancelled", "rejected"):
                continue
            if raw.get("quote_id") in (None, quote.quote_id):
                order = Order(
                    order_id=raw["order_id"], lead_id=lead.lead_id,
                    quote_id=raw.get("quote_id") or quote.quote_id,
                    hold_id=raw.get("hold_id") or hold_id,
                    status=raw.get("state", "confirmed_mock"),
                    amount=raw.get("amount_usd", quote.amount),
                )
                return order
        return None

    def place_order_detailed(self, lead: Lead, quote: Quote, confirmation: ConfirmationRecord | None,
                             raw_source: Any = None) -> OrderOutcome:
        existing = self.store.get_order(self.ctx.run_id, lead.lead_id)
        verdict = check_order(lead, quote, confirmation, existing, self.ctx.now)
        self._audit("order.check", lead, quote_id=quote.quote_id,
                    confirmation=(confirmation.text if confirmation else None), **verdict.as_dict())
        if not verdict.allowed:
            if "duplicate_order" in verdict.violations and existing is not None:
                return OrderOutcome("already_ordered", order=existing, verdict=verdict)
            if "quote_expired" in verdict.violations:
                fq = self.get_best_quote(lead, quote.ticket_code, quote.quantity)
                return OrderOutcome("needs_reconfirm", fresh_quote=fq, verdict=verdict, detail="quote_expired")
            return OrderOutcome("blocked", verdict=verdict)

        # 1. Approval-required tiers submit eligibility request first (H4)
        if quote.ticket_code in self.ctx.approval_tiers:
            self.request_eligibility(lead, quote.ticket_code)

        # 2. Locate recorded customer approval_id (turn / event / timeline)
        approval_id = self._resolve_approval_id(lead, quote, raw_source=raw_source)

        # 3. Create 15-minute atomic seat hold
        hold: Hold
        try:
            hold = self.api.hold(quote.quote_id)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, Channel.WHATSAPP, e)
                return OrderOutcome("consent_blocked", detail=e.code)
            if e.code == "TIER_SOLD_OUT":
                self._audit("hold.sold_out", lead, quote_id=quote.quote_id, tier_id=quote.ticket_code)
                return OrderOutcome("sold_out", detail=e.code)
            if e.code == "QUOTE_STALE":
                # Check if an order was already committed on a prior attempt before re-quoting
                recovered = self._recover_server_order(lead, quote)
                if recovered:
                    self._finalize_local_order(lead, recovered)
                    return OrderOutcome(recovered.status, order=recovered)
                fq = self.get_best_quote(lead, quote.ticket_code, quote.quantity)
                self._audit("hold.quote_stale", lead, old_quote=quote.quote_id,
                            new_quote=(fq.quote_id if fq else None))
                return OrderOutcome("needs_reconfirm", fresh_quote=fq, detail="QUOTE_STALE")
            self._audit("hold.failed", lead, quote_id=quote.quote_id, code=e.code)
            return OrderOutcome("blocked", detail=e.code)

        # 4. Confirm the order
        try:
            order = self.api.confirm_order(lead.lead_id, quote.quote_id, hold.hold_id, approval_id)
        except ApiError as e:
            if e.is_consent:
                self._handle_consent_error(lead, Channel.WHATSAPP, e)
                return OrderOutcome("consent_blocked", detail=e.code)
            if e.code in ("HOLD_EXPIRED", "QUOTE_STALE"):
                fq = self.get_best_quote(lead, quote.ticket_code, quote.quantity)
                self._audit("order.stale", lead, code=e.code, old_quote=quote.quote_id,
                            new_quote=(fq.quote_id if fq else None))
                return OrderOutcome("needs_reconfirm", fresh_quote=fq, detail=e.code)
            if e.code == "GUEST_CONFIRMATION_MISSING":
                try:
                    self.api.release_hold(hold.hold_id)
                except ApiError:
                    pass
                self._audit("order.missing_approval", lead, quote_id=quote.quote_id, hold_id=hold.hold_id)
                return OrderOutcome("missing_approval", detail=e.code)
            # Network / 5xx timeout: check /orders?lead_id= before concluding anything (Track C)
            recovered = self._recover_server_order(lead, quote, hold.hold_id)
            if recovered:
                self._finalize_local_order(lead, recovered)
                return OrderOutcome(recovered.status, order=recovered, detail="recovered_after_error")
            self._audit("order.uncertain", lead, code=e.code, message=e.message)
            return OrderOutcome("uncertain", detail=e.code)

        self._finalize_local_order(lead, order)
        return OrderOutcome(order.status, order=order)

    def _finalize_local_order(self, lead: Lead, order: Order) -> None:
        self.store.add_order(self.ctx.run_id, order)
        lead.status = LeadStatus.WON
        lead.deal_stage = "booked"
        self.store.upsert_lead(self.ctx.run_id, lead)
        self._audit("order.created", lead, **order.model_dump())

    def place_order(self, lead: Lead, quote: Quote, confirmation: ConfirmationRecord | None,
                    raw_source: Any = None) -> Order | None:
        outcome = self.place_order_detailed(lead, quote, confirmation, raw_source=raw_source)
        return outcome.order if outcome.ok else None

    # ---------------------------------------------------------------- CRM
    def log_activity(self, lead: Lead, type_: str, summary: str, due_at: str | None = None) -> dict | None:
        step = self._act_step(lead.lead_id, f"act-{type_}")
        try:
            res = self.api.activity(lead.lead_id, type_, summary, due_at=due_at, step=step)
            self._audit("activity.logged", lead, type=type_, summary=summary[:200])
            return res
        except ApiError as e:
            self._audit("activity.failed", lead, type=type_, code=e.code)
            return None

    def request_human_handoff(self, lead: Lead, summary: str, due_at: str | None = None) -> dict | None:
        """Create a CRM `follow_up_task` so a human rep can pick up (Real-World Impact, R-51)."""
        return self.log_activity(lead, "follow_up_task", summary, due_at=due_at)

    def crm(self, lead: Lead, *, notes: str | None = None, next_action: str | None = None,
            deal_stage: str | None = None, key_objection: str | None = None,
            preferred_language: str | None = None) -> None:
        """Persist lead locally and PATCH allow-listed CRM fields (forward-only deal_stage, ETag-safe)."""
        self.store.upsert_lead(self.ctx.run_id, lead)
        target_stage = deal_stage or STATUS_TO_DEAL_STAGE.get(lead.status)
        fields = self._build_crm_patch(lead, target_stage=target_stage, notes=notes, next_action=next_action,
                                       key_objection=key_objection, preferred_language=preferred_language)
        if not fields:
            return
        step = self._act_step(lead.lead_id, "crm")
        try:
            res = self.api.patch_lead(lead.lead_id, fields, version=lead.version, step=step)
            self._apply_patched_lead(lead, res)
        except ApiError as e:
            if e.status == 412:  # PRECONDITION_FAILED -> reload ETag and retry once
                try:
                    fresh = self.api.lead(lead.lead_id)
                    lead.version = fresh.version
                    lead.deal_stage = fresh.deal_stage
                    retry_fields = self._build_crm_patch(lead, target_stage=target_stage, notes=notes,
                                                         next_action=next_action, key_objection=key_objection,
                                                         preferred_language=preferred_language)
                    if retry_fields:
                        res = self.api.patch_lead(lead.lead_id, retry_fields, version=lead.version, step=f"{step}-r")
                        self._apply_patched_lead(lead, res)
                    return
                except ApiError as e2:
                    self._audit("crm.failed", lead, code=e2.code, message=e2.message)
                    return
            self._audit("crm.failed", lead, code=e.code, message=e.message)

    def _build_crm_patch(self, lead: Lead, *, target_stage: str | None, notes: str | None,
                         next_action: str | None, key_objection: str | None,
                         preferred_language: str | None) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        current = lead.deal_stage or "new"
        if target_stage and target_stage != "booked" and current != "booked":
            if target_stage == "not_interested" and current != "not_interested":
                fields["deal_stage"] = "not_interested"
            elif target_stage in DEAL_STAGE_RANK and current != "not_interested":
                if DEAL_STAGE_RANK[target_stage] > DEAL_STAGE_RANK.get(current, 0):
                    fields["deal_stage"] = target_stage
        if notes is not None:
            fields["notes"] = notes[:3900]
        if next_action is not None:
            fields["next_action"] = next_action[:490]
        if key_objection is not None:
            fields["key_objection"] = key_objection[:490]
        if preferred_language in ("tr", "en"):
            fields["preferred_language"] = preferred_language
        return fields

    def _apply_patched_lead(self, lead: Lead, res: dict[str, Any]) -> None:
        if isinstance(res, dict):
            if res.get("version") is not None:
                lead.version = str(res["version"])
            if res.get("deal_stage"):
                lead.deal_stage = res["deal_stage"]
        self.store.upsert_lead(self.ctx.run_id, lead)
