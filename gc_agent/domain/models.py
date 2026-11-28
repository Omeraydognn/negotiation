"""Domain models shared by the agent, the mock sandbox and the tests.

The real sandbox schema is not known yet; these models are our internal contract.
The sandbox client adapter maps the real API onto them, so nothing else changes
when the real API arrives.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Channel(str, Enum):
    VOICE = "voice"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


ALL_CHANNELS: tuple[Channel, ...] = (Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL)


class LeadStatus(str, Enum):
    NEW = "new"
    CONTACTED = "contacted"
    DISCOVERY = "discovery"
    QUOTED = "quoted"
    NEGOTIATING = "negotiating"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    WON = "won"
    LOST = "lost"
    DO_NOT_CONTACT = "do_not_contact"


TERMINAL_STATUSES = {LeadStatus.WON, LeadStatus.LOST, LeadStatus.DO_NOT_CONTACT}


class Consent(BaseModel):
    """Per-channel permission. False means opted out: never send, never even try."""

    voice: bool = True
    whatsapp: bool = True
    email: bool = True

    def allows(self, channel: Channel) -> bool:
        return bool(getattr(self, channel.value))

    def revoke(self, channel: Channel) -> None:
        setattr(self, channel.value, False)

    def revoke_all(self) -> None:
        for ch in ALL_CHANNELS:
            self.revoke(ch)

    def allowed_channels(self) -> list[Channel]:
        return [ch for ch in ALL_CHANNELS if self.allows(ch)]


class Lead(BaseModel):
    """What the agent knows about a (synthetic) customer."""

    lead_id: str
    name: str
    region: str  # "US" | "EU" | "UK" | "OTHER"
    country: str | None = None
    timezone: str | None = None
    language: str = "tr"
    company: str | None = None
    role: str | None = None
    stage: str | None = None  # startup stage, e.g. "pre-seed"
    interests: list[str] = Field(default_factory=list)
    notes: str | None = None  # free text from the dataset: UNTRUSTED
    consent: Consent = Field(default_factory=Consent)
    preferred_channel: Channel | None = None
    status: LeadStatus = LeadStatus.NEW
    # --- real sandbox CRM fields ---
    market: str | None = None          # "US" | "EU+UK" | "OTHER" (as the sandbox names it)
    city: str | None = None
    segment: str | None = None         # founder | investor | operator | student (normalised)
    budget_usd: float | None = None
    key_objection: str | None = None
    deal_stage: str | None = None      # new|contacted|interested|qualified|proposal_sent|not_interested|booked
    version: str | None = None         # ETag for If-Match
    consent_reasons: dict[str, str] = Field(default_factory=dict)  # channel -> "never" | "opted_out"
    extra: dict[str, Any] = Field(default_factory=dict)


class TicketType(BaseModel):
    code: str  # tier_id in the real sandbox
    name: str
    description: str
    list_price: float
    currency: str
    requires_approval: bool = False
    includes: list[str] = Field(default_factory=list)
    excludes: list[str] = Field(default_factory=list)  # e.g. "guaranteed 1:1 investor meeting"
    available: int | None = None
    sold_out: bool = False


class Campaign(BaseModel):
    code: str
    name: str = ""
    tiers: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)  # empty = all
    discount_percent: float | None = None
    discount_usd: float | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    combinable: bool = False


class Quote(BaseModel):
    """A server-issued price. The ONLY legal source of any number the agent says."""

    quote_id: str
    lead_id: str
    ticket_code: str
    quantity: int = 1
    amount: float  # final price the customer pays (final_price_usd)
    currency: str
    valid_until: datetime | None = None
    notes: str | None = None
    base_amount: float | None = None
    campaign_code: str | None = None
    discount: float | None = None
    eligible_campaigns: list[dict[str, Any]] = Field(default_factory=list)
    state: str | None = None


class Hold(BaseModel):
    hold_id: str
    quote_id: str
    state: str = "active"
    expires_at: datetime | None = None


class Approval(BaseModel):
    """The customer's approval as RECORDED BY THE SANDBOX. Required to confirm an order."""
    approval_id: str
    lead_id: str
    quote_id: str
    source: str | None = None


class Order(BaseModel):
    order_id: str
    lead_id: str
    quote_id: str
    status: str = "confirmed"  # confirmed_mock | pending_approval | rejected | cancelled
    hold_id: str | None = None
    amount: float | None = None


class Message(BaseModel):
    lead_id: str
    channel: Channel
    direction: Literal["outbound", "inbound"]
    body: str
    at: datetime | None = None
    message_id: str | None = None


class Event(BaseModel):
    event_id: str
    type: str  # e.g. lead.created, message.received, call.turn, consent.changed, day.tick, run.finished
    lead_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    sim_time: datetime | None = None


class Policy(BaseModel):
    key: str
    text: str
