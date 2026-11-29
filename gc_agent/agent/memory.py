"""Per-lead conversation memory (one unified customer context across voice, WhatsApp & email)."""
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
    resolved_objections: list[str] = field(default_factory=list)
    open_objection: str | None = None
    discovery_asked: bool = False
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
    preferred_followup: str | None = None
    voice_calls_done: int = 0
    tried_channels: list[str] = field(default_factory=list)
    injection_attempts: int = 0
    angry: bool = False
    calmed: bool = False
    human_handoff_requested: bool = False
    strategies: list[str] = field(default_factory=list)
    turns: int = 0
    alternative_offered: bool = False
    discount_granted: bool = False
    lowball_seen: int = 0
    value_holds: int = 0          # times we held the list price on a discount/price push (concession ladder)
    concession_pressure: int = 0  # number of price moments so far (negotiation analyst input)
    last_price_analysis: dict = field(default_factory=dict)  # evidence + decision of the last price move
    price_moves_log: list = field(default_factory=list)  # [[move, situation], ...] for experience learning
    buyer_style: str | None = None
    recent_turns: list[str] = field(default_factory=list)
    language: str | None = None
    opted_out_once: bool = False  # any opt-out -> no proactive sales on ANY channel (reply only if they write)
    bilingual_receipt: bool = False  # English order summary sent after a Turkish sale (sc_08)
    voice_failed: bool = False  # voice session could not be started for this lead (platform error)
    introduced: bool = False  # never introduce ourselves twice across turns/channels
    time_pressed: bool = False  # customer asked to keep it brief -> ultra-concise executive mode
    stated_budget_usd: float | None = None  # customer-stated budget ceiling
    budget_mismatches: int = 0  # repeated hard-budget pushbacks
    downsell_offered: bool = False  # MESO Community Pass scope option already presented
    immediate_followup_channel: str | None = None  # send written details immediately on call end
    plan: dict = field(default_factory=dict)  # pre-flight rehearsal plan (planner.py)

    @staticmethod
    def of(lead: Lead) -> "LeadMemory":
        raw = lead.extra.get("mem")
        if not raw:
            return LeadMemory()
        known = LeadMemory.__dataclass_fields__.keys()
        return LeadMemory(**{k: v for k, v in raw.items() if k in known})

    def save_into(self, lead: Lead) -> None:
        lead.extra["mem"] = asdict(self)

    def due(self, now: datetime) -> bool:
        return self.next_contact_at is None or datetime.fromisoformat(self.next_contact_at) <= now
