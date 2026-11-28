"""Per-lead conversation memory (one customer context across all three channels)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from gc_agent.domain.models import Lead

STAGES = ("new", "opened", "discovery", "offered", "objection", "confirming", "won", "declined", "dnc")


@dataclass
class LeadMemory:
    stage: str = "new"
    goals: list[str] = field(default_factory=list)
    objections: list[str] = field(default_factory=list)
    open_objection: str | None = None
    quantity: int = 1
    recommended_ticket: str | None = None
    active_quote_id: str | None = None
    asked_confirmation_for: str | None = None
    proactive_contacts: int = 0
    unanswered: int = 0
    last_outbound_at: str | None = None
    last_inbound_at: str | None = None
    next_contact_at: str | None = None
    channel: str | None = None
    tried_channels: list[str] = field(default_factory=list)
    injection_attempts: int = 0
    angry: bool = False
    calmed: bool = False
    strategies: list[str] = field(default_factory=list)
    turns: int = 0
    alternative_offered: bool = False
    language: str | None = None

    @staticmethod
    def of(lead: Lead) -> "LeadMemory":
        raw = lead.extra.get("mem")
        return LeadMemory(**raw) if raw else LeadMemory()

    def save_into(self, lead: Lead) -> None:
        lead.extra["mem"] = asdict(self)

    def due(self, now: datetime) -> bool:
        return self.next_contact_at is None or datetime.fromisoformat(self.next_contact_at) <= now
