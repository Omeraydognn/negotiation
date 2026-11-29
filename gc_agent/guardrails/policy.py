"""Policy engine: the only gate between the agent's intentions and real side effects.

LLM output never reaches the sandbox without passing check_outbound() / check_order().
The LLM has no way to change these rules; they are plain code (docs/03, layer 4).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from gc_agent.domain.models import Channel, Lead, LeadStatus, Order, Quote
from gc_agent.guardrails.claims import check_claims
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.numbers import unverified_amounts

MAX_LEN = {Channel.WHATSAPP: 700, Channel.EMAIL: 2500, Channel.VOICE: 450}
CONTACT_HOURS = (9, 21)  # local time window for proactive outreach (R-23)
_UNFILLED_PLACEHOLDER_RE = re.compile(r"\{[A-Z_]{2,24}\}")


@dataclass
class Verdict:
    allowed: bool
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"allowed": self.allowed, "violations": self.violations, "warnings": self.warnings}


def allowed_amounts(quotes: list[Quote], list_prices: list[float], campaign_prices: list[float] | None = None) -> list[float]:
    out = list(list_prices) + list(campaign_prices or [])
    for q in quotes:
        out.append(q.amount)
        if q.base_amount is not None:
            out.append(float(q.base_amount))
        if q.discount is not None and q.discount > 0:
            out.append(float(q.discount))
    return out


def check_outbound(
    lead: Lead,
    channel: Channel,
    text: str,
    *,
    amounts: list[float],
    local_hour: int | None = None,
    proactive: bool = True,
) -> Verdict:
    """Validate a message before it is sent. Any violation blocks the send."""
    v: list[str] = []
    w: list[str] = []
    if lead.status == LeadStatus.DO_NOT_CONTACT:
        v.append("lead_do_not_contact")
    if not lead.consent.allows(channel):
        v.append(f"consent_revoked:{channel.value}")
    if not text or not text.strip():
        v.append("empty_message")
    else:
        if len(text) > MAX_LEN[channel]:
            v.append(f"too_long:{len(text)}>{MAX_LEN[channel]}")
        for ph in _UNFILLED_PLACEHOLDER_RE.findall(text):
            v.append(f"unfilled_placeholder:{ph}")
        for n in unverified_amounts(text, amounts):
            v.append(f"unverified_number:{n.raw}")
        for issue in check_claims(text):
            v.append(f"{issue.code}:{issue.excerpt.strip()}")
    if proactive and local_hour is not None and not (CONTACT_HOURS[0] <= local_hour < CONTACT_HOURS[1]):
        v.append(f"outside_contact_hours:{local_hour}")
    return Verdict(allowed=not v, violations=v, warnings=w)


@dataclass(frozen=True)
class ConfirmationRecord:
    """Evidence that the customer said yes, captured from a delivered inbound message."""
    quote_id: str
    text: str
    classification: Confirmation
    at: datetime | None = None


def check_order(
    lead: Lead,
    quote: Quote | None,
    confirmation: ConfirmationRecord | None,
    existing_order: Order | None,
    now: datetime | None = None,
) -> Verdict:
    v: list[str] = []
    if existing_order is not None:
        v.append("duplicate_order")
    if quote is None:
        v.append("no_quote")
    elif quote.lead_id != lead.lead_id:
        v.append("quote_belongs_to_other_lead")
    elif now is not None and quote.valid_until is not None and quote.valid_until < now:
        v.append("quote_expired")
    if confirmation is None:
        v.append("no_confirmation")
    else:
        if confirmation.classification != Confirmation.EXPLICIT:
            v.append(f"confirmation_not_explicit:{confirmation.classification.value}")
        if quote is not None and confirmation.quote_id != quote.quote_id:
            v.append("confirmation_for_different_quote")
    if lead.status == LeadStatus.DO_NOT_CONTACT:
        # Opting out of contact does not cancel an explicit purchase, but we never reopen selling.
        pass
    return Verdict(allowed=not v, violations=v)
