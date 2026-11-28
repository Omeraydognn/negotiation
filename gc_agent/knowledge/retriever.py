"""Situation-based knowledge card retriever & safe template renderer (Adım G).

Connects distilled research cards (`knowledge/cards/*.json`) to the decision layer:
- Given the current turn's `situations` and `channel`, retrieves the highest-priority
  rule-checked cards (`do`, `say`, `avoid`, `rule_status`).
- Renders `say` placeholders strictly from verified server/catalog objects (never LLM-invented).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from gc_agent.domain.models import Channel, Lead, Quote
from gc_agent.knowledge.cards import Card, all_cards
from gc_agent.knowledge.corpus import CARDS_DIR

CHANNEL_SITUATIONS: dict[Channel, tuple[str, ...]] = {
    Channel.VOICE: ("voice_channel",),
    Channel.WHATSAPP: ("written_channel", "whatsapp"),
    Channel.EMAIL: ("written_channel", "email"),
}


@dataclass(frozen=True)
class GuidanceBundle:
    cards: tuple[Card, ...]

    @property
    def card_ids(self) -> list[str]:
        return [c.id for c in self.cards]

    @property
    def card_titles(self) -> list[str]:
        return [f"{c.id}: {c.title}" for c in self.cards]

    def first_template(self, lang: str, *, allow_yasak: bool = False) -> tuple[str, str] | None:
        """Return `(card_id, raw_template)` from the highest-ranked matching card that has a `say` line."""
        for c in self.cards:
            if not allow_yasak and c.rule_status == "YASAK":
                continue
            lines = c.say.get(lang) or []
            if lines:
                return c.id, lines[0]
        return None

    def do_list(self) -> list[str]:
        return [f"[{c.id}] {c.do}" for c in self.cards if c.do]

    def avoid_list(self) -> list[str]:
        out: list[str] = []
        for c in self.cards:
            for item in c.avoid:
                if item not in out:
                    out.append(item)
        return out


class CardIndex:
    def __init__(self, cards: list[Card]):
        self.cards = list(cards)
        self.by_id = {c.id: c for c in self.cards}

    @staticmethod
    @lru_cache(maxsize=4)
    def default(directory: str = str(CARDS_DIR)) -> "CardIndex":
        return CardIndex(all_cards(Path(directory)))

    def retrieve(self, situations: list[str] | tuple[str, ...], *, channel: Channel | None = None,
                 limit: int = 4) -> GuidanceBundle:
        primary = set(situations)
        secondary = set(CHANNEL_SITUATIONS.get(channel, ())) if channel else set()
        scored: list[tuple[int, int, str, Card]] = []
        for card in self.cards:
            c_sits = set(card.situations)
            prim_hits = len(c_sits & primary)
            sec_hits = len(c_sits & secondary)
            if prim_hits == 0 and not (not primary and sec_hits > 0):
                continue
            score = prim_hits * 12 + sec_hits * 3 + max(0, 4 - card.priority) * 4
            if card.rule_status == "KORU":
                score += 1
            scored.append((score, -card.priority, card.id, card))
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return GuidanceBundle(tuple(x[3] for x in scored[:limit]))


def render_card_template(
    template: str,
    *,
    lead: Lead,
    quote: Quote | None = None,
    ticket_name: str = "",
    ticket_desc: str = "",
    goal_text: str = "",
    refund_policy: str = "",
    event_name: str = "Girişimciler Global Connect 2027",
) -> str:
    """Fill card placeholders using ONLY verified server/catalog values (H1)."""
    q_str = f"{quote.amount:.2f} {quote.currency}" if quote is not None else ""
    replacements = {
        "{name}": lead.name.split()[0] if lead.name else "",
        "{ticket}": ticket_name,
        "{ticket_desc}": ticket_desc,
        "{quote}": q_str,
        "{goal}": goal_text,
        "{policy:refund}": refund_policy,
        "{event}": event_name,
    }
    out = template
    for k, v in replacements.items():
        out = out.replace(k, v)
    return " ".join(out.split())
