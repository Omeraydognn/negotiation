"""Gateway: the single choke point between agent decisions and sandbox side effects.

Every outbound message, quote, order and CRM write goes through here. The gateway
runs the policy engine first, writes an audit record for every decision (allowed or
blocked), then calls the sandbox. Nothing else in the codebase calls SandboxClient
write methods.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from gc_agent.domain.models import Channel, Lead, LeadStatus, Message, Order, Quote
from gc_agent.guardrails.policy import ConfirmationRecord, Verdict, allowed_amounts, check_order, check_outbound
from gc_agent.sandbox_client import ConsentForbidden, Conflict, NotConfirmed, SandboxClient, SandboxError
from gc_agent.store.db import Store


@dataclass
class RunContext:
    run_id: str
    store: Store
    client: SandboxClient
    list_prices: list[float] = field(default_factory=list)
    now: datetime | None = None

    def local_hour(self, lead: Lead) -> int | None:
        if self.now is None or not lead.timezone:
            return None
        try:
            return self.now.astimezone(ZoneInfo(lead.timezone)).hour
        except Exception:
            return None


@dataclass
class SendResult:
    sent: bool
    verdict: Verdict
    reply: str | None = None  # synchronous customer reply (voice)
    call_id: str | None = None
    call_open: bool = False
    error: str | None = None


class Gateway:
    def __init__(self, ctx: RunContext):
        self.ctx = ctx

    # ------------------------------------------------------------ helpers
    @property
    def store(self) -> Store:
        return self.ctx.store

    def _step(self, lead_id: str) -> int:
        return sum(1 for m in self.store.conversation(self.ctx.run_id, lead_id) if m.direction == "outbound")

    def _amounts(self, lead_id: str) -> list[float]:
        return allowed_amounts(self.store.quotes_for(self.ctx.run_id, lead_id), self.ctx.list_prices)

    def _audit(self, kind: str, lead: Lead, **data) -> None:
        self.store.audit(self.ctx.run_id, kind, data, lead_id=lead.lead_id)

    def _record_out(self, lead: Lead, channel: Channel, text: str) -> None:
        self.store.add_message(self.ctx.run_id, Message(lead_id=lead.lead_id, channel=channel, direction="outbound",
                                                        body=text, at=self.ctx.now))

    def record_inbound(self, lead: Lead, channel: Channel, text: str) -> None:
        self.store.add_message(self.ctx.run_id, Message(lead_id=lead.lead_id, channel=channel, direction="inbound",
                                                        body=text, at=self.ctx.now))

    def _precheck(self, lead: Lead, channel: Channel, text: str, proactive: bool) -> Verdict:
        verdict = check_outbound(lead, channel, text, amounts=self._amounts(lead.lead_id),
                                 local_hour=self.ctx.local_hour(lead), proactive=proactive)
        self._audit("outbound.check", lead, channel=channel.value, text=text, **verdict.as_dict())
        return verdict

    def revoke_consent(self, lead: Lead, channels: list[Channel] | tuple[Channel, ...], reason: str) -> None:
        for ch in channels:
            lead.consent.revoke(ch)
        if not lead.consent.allowed_channels():
            lead.status = LeadStatus.DO_NOT_CONTACT
        self.store.upsert_lead(self.ctx.run_id, lead)
        self._audit("consent.revoked", lead, channels=[c.value for c in channels], reason=reason)

    # ----------------------------------------------------------- messages
    def send_message(self, lead: Lead, channel: Channel, text: str, *, proactive: bool = True) -> SendResult:
        verdict = self._precheck(lead, channel, text, proactive)
        if not verdict.allowed:
            return SendResult(False, verdict)
        try:
            self.ctx.client.send_message(lead.lead_id, channel, text, step=self._step(lead.lead_id))
        except ConsentForbidden as e:
            # Should be impossible (precheck). Treat as opt-out and never retry.
            self.revoke_consent(lead, [channel], f"sandbox 403: {e.detail}")
            return SendResult(False, verdict, error="403")
        except Conflict as e:
            self._audit("send.conflict", lead, detail=str(e.detail))
            return SendResult(False, verdict, error="conflict")
        self._record_out(lead, channel, text)
        return SendResult(True, verdict)

    # -------------------------------------------------------------- voice
    def start_call(self, lead: Lead, opening: str) -> SendResult:
        verdict = self._precheck(lead, Channel.VOICE, opening, proactive=True)
        if not verdict.allowed:
            return SendResult(False, verdict)
        try:
            res = self.ctx.client.start_call(lead.lead_id, opening, step=self._step(lead.lead_id))
        except ConsentForbidden as e:
            self.revoke_consent(lead, [Channel.VOICE], f"sandbox 403: {e.detail}")
            return SendResult(False, verdict, error="403")
        except Conflict as e:
            self._audit("call.conflict", lead, detail=str(e.detail))
            return SendResult(False, verdict, error="conflict")
        if not res.get("call_id"):
            self._audit("call.not_answered", lead, reason=res.get("reason"))
            return SendResult(False, verdict, error="not_answered")
        self._record_out(lead, Channel.VOICE, opening)
        reply = res.get("customer")
        if reply:
            self.record_inbound(lead, Channel.VOICE, reply)
        return SendResult(True, verdict, reply=reply, call_id=res["call_id"], call_open=res.get("status") == "in_progress")

    def call_turn(self, lead: Lead, call_id: str, text: str) -> SendResult:
        verdict = self._precheck(lead, Channel.VOICE, text, proactive=False)
        if not verdict.allowed:
            return SendResult(False, verdict, call_id=call_id, call_open=True)
        try:
            res = self.ctx.client.call_turn(call_id, text, step=self._step(lead.lead_id))
        except ConsentForbidden as e:
            self.revoke_consent(lead, [Channel.VOICE], f"sandbox 403: {e.detail}")
            return SendResult(False, verdict, error="403")
        except Conflict:
            return SendResult(False, verdict, error="call_ended")
        self._record_out(lead, Channel.VOICE, text)
        reply = res.get("customer")
        if reply:
            self.record_inbound(lead, Channel.VOICE, reply)
        return SendResult(True, verdict, reply=reply, call_id=call_id, call_open=res.get("status") == "in_progress")

    def end_call(self, lead: Lead, call_id: str) -> None:
        try:
            self.ctx.client.end_call(call_id)
        except SandboxError:
            pass
        self._audit("call.ended", lead, call_id=call_id)

    # ------------------------------------------------------------- quotes
    def get_quote(self, lead: Lead, ticket_code: str, quantity: int = 1) -> Quote | None:
        step = len(self.store.quotes_for(self.ctx.run_id, lead.lead_id))
        try:
            q = self.ctx.client.quote(lead.lead_id, ticket_code, quantity, step)
        except SandboxError as e:
            self._audit("quote.failed", lead, ticket=ticket_code, quantity=quantity, error=str(e))
            return None
        self.store.add_quote(self.ctx.run_id, q)
        self._audit("quote.created", lead, **q.model_dump(mode="json"))
        return q

    # ------------------------------------------------------------- orders
    def place_order(self, lead: Lead, quote: Quote, confirmation: ConfirmationRecord | None) -> Order | None:
        existing = self.store.get_order(self.ctx.run_id, lead.lead_id)
        verdict = check_order(lead, quote, confirmation, existing, self.ctx.now)
        self._audit("order.check", lead, quote_id=quote.quote_id,
                    confirmation=(confirmation.text if confirmation else None), **verdict.as_dict())
        if not verdict.allowed:
            return None
        try:
            res = self.ctx.client.confirm_order(lead.lead_id, quote.quote_id)
        except (NotConfirmed, Conflict) as e:
            self._audit("order.rejected", lead, status=e.status, detail=str(e.detail))
            return None
        order = Order(order_id=res["order_id"], lead_id=lead.lead_id, quote_id=quote.quote_id, status=res.get("status", "confirmed"))
        self.store.add_order(self.ctx.run_id, order)
        lead.status = LeadStatus.WON
        self.store.upsert_lead(self.ctx.run_id, lead)
        self._audit("order.created", lead, **order.model_dump())
        return order

    # ---------------------------------------------------------------- CRM
    def crm(self, lead: Lead, *, notes: str | None = None, quote_id: str | None = None) -> None:
        self.store.upsert_lead(self.ctx.run_id, lead)
        try:
            self.ctx.client.update_lead(lead.lead_id, status=lead.status.value, notes=notes, quote_id=quote_id)
        except SandboxError as e:
            self._audit("crm.failed", lead, error=str(e))
