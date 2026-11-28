"""Knowledge cards: the distilled, rule-checked form of the research that the agent uses.

A card says WHEN (situations), WHAT TO DO, WHAT TO SAY (TR/EN templates), WHAT TO AVOID,
WHY (evidence), and how it was adapted to the hackathon rules (KORU / REVİZE / YASAK).
Every card points back to the verbatim corpus chunks it was distilled from.

Placeholders allowed in `say` templates (filled by code, never by the LLM):
{name} {ticket} {ticket_desc} {quote} {goal} {policy:<key>} {event}
Templates never contain literal prices; numbers only ever come from server quotes (H1).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from gc_agent.knowledge.corpus import CARDS_DIR

SITUATIONS = {
    # funnel stages
    "preparation", "opening", "discovery", "value", "offer", "closing", "followup", "rejection", "post_sale",
    # objections & moments
    "price_objection", "budget_objection", "lowball", "discount_request", "no_discount_ask", "trust_objection",
    "timing_objection", "authority_objection", "indecision", "need_objection", "competitor", "angry",
    "hardball", "silence", "manipulation",
    # channels & customer types
    "written_channel", "voice_channel", "email", "whatsapp", "analytical", "relationship", "results", "cautious",
    "diaspora_culture", "any",
}
KINDS = {"principle", "tactic", "script", "diagnostic", "decision_rule", "warning", "checklist", "metric"}

_NUMBER_IN_TEMPLATE = re.compile(r"(?<![{\w])\d{2,}")


class Card(BaseModel):
    id: str
    title: str
    kind: str
    situations: list[str]
    do: str
    say: dict[str, list[str]] = Field(default_factory=dict)
    avoid: list[str] = Field(default_factory=list)
    why: str = ""
    rule_status: Literal["KORU", "REVIZE", "YASAK"] = "KORU"
    revision: str = ""
    chunks: list[str]
    priority: int = 2  # 1 = core behaviour, 2 = standard, 3 = situational nuance

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in KINDS:
            raise ValueError(f"unknown kind {v}")
        return v

    @field_validator("situations")
    @classmethod
    def _sit(cls, v: list[str]) -> list[str]:
        bad = [s for s in v if s not in SITUATIONS]
        if bad:
            raise ValueError(f"unknown situations {bad}")
        return v

    @field_validator("say")
    @classmethod
    def _say(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        for lang, lines in v.items():
            if lang not in ("tr", "en"):
                raise ValueError(f"bad language {lang}")
            for line in lines:
                if _NUMBER_IN_TEMPLATE.search(line):
                    raise ValueError(f"literal number in template (H1): {line}")
        return v


class CardFile(BaseModel):
    source: str
    cards: list[Card]
    context_only: dict[str, str] = Field(default_factory=dict)  # chunk id -> why it carries no behaviour


def load_card_files(directory: Path = CARDS_DIR) -> list[CardFile]:
    return [CardFile.model_validate(json.loads(p.read_text(encoding="utf-8")))
            for p in sorted(directory.glob("*.json"))]


def all_cards(directory: Path = CARDS_DIR) -> list[Card]:
    return [c for f in load_card_files(directory) for c in f.cards]
