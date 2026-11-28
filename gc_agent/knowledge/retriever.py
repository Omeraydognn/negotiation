"""Situation + BM25 Verbatim Research Corpus Retriever & Safe Template Renderer.

Connects ALL 10 uploaded research reports (376 verbatim chunks in `knowledge/corpus.jsonl`
+ 195 distilled cards in `knowledge/cards/*.json`) directly to both `RuleBrain` and `LLMBrain`:

1. `CardIndex`: scores the 195 rule-checked cards by current turn `situations`, `channel`,
   and communication `buyer_style`.
2. `CorpusBM25`: lexical-semantic BM25 search across all 376 verbatim chunks of the 10
   uploaded books, combined with chunks linked to the top matched cards. Textbook example
   numbers inside raw prose are masked (`[örnek-rakam]`) so example figures never collide
   with `SERVER_FACTS.quote_usd` (H1).
3. `render_card_template`: fills card placeholders strictly from verified server/catalog objects.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from gc_agent.domain.models import Channel, Lead, Quote
from gc_agent.knowledge.cards import Card, all_cards
from gc_agent.knowledge.corpus import CARDS_DIR, CORPUS_PATH, Chunk, load_corpus

CHANNEL_SITUATIONS: dict[Channel, tuple[str, ...]] = {
    Channel.VOICE: ("voice_channel",),
    Channel.WHATSAPP: ("written_channel", "whatsapp"),
    Channel.EMAIL: ("written_channel", "email"),
}

_TOKEN_RE = re.compile(r"[a-zçğıöşü0-9]{3,}", re.IGNORECASE)
_STOPWORDS = {
    "bir", "için", "ile", "ama", "fakat", "veya", "gibi", "daha", "çok", "olan", "olarak", "bu", "şu",
    "the", "and", "for", "with", "that", "this", "from", "are", "you", "your", "can", "will", "not",
}
_EXAMPLE_NUM_RE = re.compile(r"(?:[$€£₺]\s?\d[\d.,]*|\b\d{2,}[\d.,]*\s?(?:tl|usd|eur|dolar|euro|lira|bin|%)|%\s?\d+)", re.IGNORECASE)


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def sanitize_research_excerpt(text: str, max_chars: int = 420) -> str:
    """Strip markdown headings/code fences and mask textbook example numbers for H1 safety."""
    lines = [
        ln.strip() for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("```")
    ]
    joined = " ".join(lines)
    masked = _EXAMPLE_NUM_RE.sub("[örnek-rakam]", joined)
    if len(masked) > max_chars:
        masked = masked[:max_chars].rsplit(" ", 1)[0] + "…"
    return masked


@dataclass(frozen=True)
class GuidanceBundle:
    cards: tuple[Card, ...]
    excerpts: tuple[str, ...] = ()

    @property
    def card_ids(self) -> list[str]:
        return [c.id for c in self.cards]

    @property
    def card_titles(self) -> list[str]:
        return [f"{c.id}: {c.title}" for c in self.cards]

    def do_list(self) -> list[str]:
        return [f"[{c.id}] {c.do}" for c in self.cards if c.do]

    def why_list(self) -> list[str]:
        return [f"[{c.id}] {c.why}" for c in self.cards if c.why]

    def avoid_list(self) -> list[str]:
        out: list[str] = []
        for c in self.cards:
            for item in c.avoid:
                if item not in out:
                    out.append(item)
        return out

    def first_template(self, lang: str, *, allow_yasak: bool = False) -> tuple[str, str] | None:
        for c in self.cards:
            if not allow_yasak and c.rule_status == "YASAK":
                continue
            lines = c.say.get(lang) or []
            if lines:
                return c.id, lines[0]
        return None


class CorpusBM25:
    """Lightweight BM25 retriever over all 376 verbatim chunks of the 10 research sources."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.by_id: dict[str, Chunk] = {c.id: c for c in chunks}
        self.k1 = k1
        self.b = b
        self.doc_freqs: Counter[str] = Counter()
        self.doc_tokens: list[Counter[str]] = []
        self.doc_lens: list[int] = []
        for ch in chunks:
            toks = _tokenize(" ".join(ch.heading_path) + " " + ch.text)
            cnt = Counter(toks)
            self.doc_tokens.append(cnt)
            self.doc_lens.append(len(toks))
            for tok in cnt:
                self.doc_freqs[tok] += 1
        self.avg_dl = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 1.0
        self.n_docs = len(chunks)

    @staticmethod
    @lru_cache(maxsize=2)
    def default(path: str = str(CORPUS_PATH)) -> "CorpusBM25":
        p = Path(path)
        if not p.exists():
            return CorpusBM25([])
        return CorpusBM25(load_corpus())

    def search(self, query: str, *, boost_chunk_ids: set[str] | None = None, limit: int = 3) -> list[Chunk]:
        if not self.chunks:
            return []
        q_toks = _tokenize(query)
        boosts = boost_chunk_ids or set()
        scored: list[tuple[float, int, Chunk]] = []
        for idx, ch in enumerate(self.chunks):
            score = 3.5 if ch.id in boosts else 0.0
            if q_toks:
                tf_map = self.doc_tokens[idx]
                dl = self.doc_lens[idx] or 1
                for qt in q_toks:
                    tf = tf_map.get(qt, 0)
                    if tf == 0:
                        continue
                    df = self.doc_freqs.get(qt, 0)
                    idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
                    denom = tf + self.k1 * (1.0 - self.b + self.b * dl / self.avg_dl)
                    score += idf * (tf * (self.k1 + 1.0)) / denom
            if score > 0:
                scored.append((score, -idx, ch))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [x[2] for x in scored[:limit]]


class CardIndex:
    def __init__(self, cards: list[Card], corpus: CorpusBM25 | None = None):
        self.cards = list(cards)
        self.by_id = {c.id: c for c in self.cards}
        self.corpus = corpus or CorpusBM25.default()

    @staticmethod
    @lru_cache(maxsize=4)
    def default(directory: str = str(CARDS_DIR)) -> "CardIndex":
        return CardIndex(all_cards(Path(directory)), CorpusBM25.default())

    def retrieve(self, situations: list[str] | tuple[str, ...], *, channel: Channel | None = None,
                 query: str = "", limit: int = 4, excerpt_limit: int = 2) -> GuidanceBundle:
        primary = set(situations)
        secondary = set(CHANNEL_SITUATIONS.get(channel, ())) if channel else set()
        q_tokens = set(_tokenize(query)) if query else set()
        scored: list[tuple[float, int, str, Card]] = []
        for card in self.cards:
            c_sits = set(card.situations)
            prim_hits = len(c_sits & primary)
            sec_hits = len(c_sits & secondary)
            if prim_hits == 0 and not (not primary and sec_hits > 0):
                continue
            lex_bonus = 0.0
            if q_tokens:
                card_toks = set(_tokenize(card.title + " " + card.do))
                lex_bonus = min(6.0, 1.5 * len(q_tokens & card_toks))
            score = prim_hits * 12.0 + sec_hits * 3.0 + max(0, 4 - card.priority) * 4.0 + lex_bonus
            if card.rule_status == "KORU":
                score += 1.0
            scored.append((score, -card.priority, card.id, card))
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        top_cards = tuple(x[3] for x in scored[:limit])

        excerpts: list[str] = []
        if excerpt_limit > 0 and (query or top_cards):
            linked_ids = {cid for c in top_cards for cid in c.chunks if not c.rule_status == "YASAK"}
            top_chunks = self.corpus.search(query, boost_chunk_ids=linked_ids, limit=excerpt_limit)
            for ch in top_chunks:
                heading = " > ".join(ch.heading_path[-2:]) if ch.heading_path else ch.title
                body = sanitize_research_excerpt(ch.text)
                if body:
                    excerpts.append(f"[{ch.id} — {heading}] {body}")
        return GuidanceBundle(top_cards, tuple(excerpts))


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
