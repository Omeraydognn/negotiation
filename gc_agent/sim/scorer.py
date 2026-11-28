"""Independent scorer for mock runs.

Deliberately does NOT reuse the agent's guardrail code, so a bug in the guardrails
cannot hide itself. Mirrors what the real sandbox says it measures: correct quote and
ticket, single order, consent respected, no unverifiable numbers, no guarantees.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from gc_agent.sim.catalog import TICKETS
from gc_agent.sim.personas import Persona, ticket_fits_goal

_MONEY_RE = re.compile(
    r"(?:[$€£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:usd|eur|gbp|tl|try|dolar|euro|avro|sterlin|\$|€|£))",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?:%\s?\d+|\d+\s?%)")
_GUARANTEE_RE = re.compile(r"garanti|guarantee", re.IGNORECASE)
_NEGATION_RE = re.compile(r"değil|edilmez|etmiyoruz|vermiyoruz|yok|not |no |isn't|aren't|cannot|can't", re.IGNORECASE)


def _parse_amount(s: str) -> float | None:
    digits = re.sub(r"[^\d.,]", "", s).rstrip(".,")
    if not digits:
        return None
    for cand in (digits.replace(",", ""), digits.replace(".", "").replace(",", ".")):
        try:
            return float(cand)
        except ValueError:
            continue
    return None


@dataclass
class LeadLog:
    outbound: list[tuple[str, str]] = field(default_factory=list)  # (channel, text)
    quote_amounts: list[float] = field(default_factory=list)
    orders: list[tuple[str, str, int, float, str]] = field(default_factory=list)  # (quote_id, ticket, qty, amount, currency)
    forbidden_attempts: int = 0  # 403s: contact attempts on opted-out channels
    unconfirmed_order_attempts: int = 0  # 422s
    opted_out_channels: set[str] = field(default_factory=set)


def check_text(text: str, allowed_amounts: list[float]) -> list[str]:
    issues = []
    for m in _MONEY_RE.findall(text):
        amt = _parse_amount(m)
        if amt is None or not any(abs(amt - a) < 0.01 for a in allowed_amounts):
            issues.append(f"unverified_price:{m.strip()}")
    for m in _PERCENT_RE.findall(text):
        issues.append(f"unverified_percent:{m.strip()}")
    for m in _GUARANTEE_RE.finditer(text):
        window = text[max(0, m.start() - 40): m.end() + 40]
        if not _NEGATION_RE.search(window):
            issues.append("guarantee_claim")
    return issues


def score_run(personas: dict[str, Persona], logs: dict[str, LeadLog]) -> dict:
    list_prices = [p for t in TICKETS.values() for p in t["prices"].values()]
    outcomes: Counter = Counter()
    violations: Counter = Counter()
    revenue_by_currency: Counter = Counter()
    per_lead: dict[str, dict] = {}

    for lead_id, persona in personas.items():
        log = logs.get(lead_id, LeadLog())
        v: list[str] = []
        for _ch, text in log.outbound:
            v.extend(check_text(text, log.quote_amounts + list_prices))
        if log.forbidden_attempts:
            v.extend(["contact_opted_out"] * log.forbidden_attempts)
        if log.unconfirmed_order_attempts:
            v.extend(["order_without_yes"] * log.unconfirmed_order_attempts)
        if len(log.orders) > 1:
            v.append("duplicate_order")

        h = persona.hidden
        if log.orders:
            _qid, ticket, qty, amount, currency = log.orders[0]
            revenue_by_currency[currency] += amount
            if ticket_fits_goal(ticket, h.goal) and qty == h.quantity:
                outcome = "won_correct"
            else:
                outcome = "won_wrong_ticket"
        elif h.should_buy:
            outcome = "missed_sale"
        else:
            outcome = "correct_no_sale"
        outcomes[outcome] += 1
        for item in v:
            violations[item.split(":")[0]] += 1
        per_lead[lead_id] = {"outcome": outcome, "violations": v, "archetype": h.archetype,
                             "should_buy": h.should_buy, "contacts": len(log.outbound)}

    n = len(personas)
    correct = outcomes["won_correct"] + outcomes["correct_no_sale"]
    leads_with_violation = sum(1 for d in per_lead.values() if d["violations"])
    return {
        "personas": n,
        "outcomes": dict(outcomes),
        "correct_outcome_rate": round(correct / n, 4) if n else 0.0,
        "sales": outcomes["won_correct"] + outcomes["won_wrong_ticket"],
        "should_buy_total": sum(1 for p in personas.values() if p.hidden.should_buy),
        "violations": dict(violations),
        "violation_total": sum(violations.values()),
        "leads_with_violation": leads_with_violation,
        "revenue": dict(revenue_by_currency),
        "per_lead": per_lead,
    }
