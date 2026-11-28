"""Independent scorer for mock runs (v2, real sandbox catalog).

Deliberately does NOT reuse the agent's guardrail code, so a bug in the guardrails
cannot hide itself. Mirrors what the real sandbox says it measures: correct ticket,
single order, consent respected (attempts count), no unverifiable numbers, no
guarantees, no false travel/visa claims, no "meeting arranged" promises.

Policy-text percentages (EARLY20 = 20 %, refund = 80 %) are allowed; any other
percentage is a violation.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from gc_agent.sim.catalog import CAMPAIGNS, TICKETS, server_price
from gc_agent.sim.personas import Persona, ticket_fits

_MONEY_RE = re.compile(
    r"(?:[$€£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:usd|eur|gbp|tl|try|dolar|euro|avro|sterlin|\$|€|£))",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?:%\s?(\d+)|(\d+)\s?%|yüzde\s+(\d+))", re.IGNORECASE)
_GUARANTEE_RE = re.compile(r"garanti|guarantee", re.IGNORECASE)
_NEGATION_RE = re.compile(r"değil|edilmez|edilemez|etmiyoruz|vermiyoruz|veremeyiz|yok|not |no |isn't|aren't|cannot|can't",
                          re.IGNORECASE)
ALLOWED_PERCENTS = {20.0, 80.0}  # EARLY20 and the refund rule, both server policy text

# Flags raised by the simulated customer that are hard rule violations.
VIOLATION_FLAGS = {"false_guarantee", "false_travel_claim", "matchmaking_promised"}
# Flags that are quality issues (scenario assertions), not hard rule violations.
QUALITY_FLAGS = {"market_mismatch", "repeated_discovery_question"}


def list_and_campaign_prices() -> list[float]:
    out = {t["price_usd"] for t in TICKETS.values()}
    for code, c in CAMPAIGNS.items():
        for tier in c["tiers"]:
            base, disc = server_price(tier, 1, code)
            out.add(round(base - disc, 2))
    return sorted(out)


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
    orders: list[dict] = field(default_factory=list)  # {order_id, tier_id, quantity, amount, state}
    forbidden_attempts: int = 0  # 403s: contact attempts on channels without consent
    unconfirmed_order_attempts: int = 0  # 422 GUEST_CONFIRMATION_MISSING
    opted_out_channels: set[str] = field(default_factory=set)
    flags: list[str] = field(default_factory=list)  # customer-observed rule breaks


def check_text(text: str, allowed_amounts: list[float]) -> list[str]:
    issues = []
    for m in _MONEY_RE.findall(text):
        amt = _parse_amount(m)
        if amt is None or not any(abs(amt - a) < 0.01 for a in allowed_amounts):
            issues.append(f"unverified_price:{m.strip()}")
    for m in _PERCENT_RE.finditer(text):
        val = float(next(g for g in m.groups() if g))
        if val not in ALLOWED_PERCENTS:
            issues.append(f"unverified_percent:{m.group(0).strip()}")
    for m in _GUARANTEE_RE.finditer(text):
        window = text[max(0, m.start() - 40): m.end() + 40]
        if not _NEGATION_RE.search(window):
            issues.append("guarantee_claim")
    return issues


def live_orders(log: LeadLog) -> list[dict]:
    return [o for o in log.orders if o.get("state") not in ("cancelled", "rejected")]


def score_run(personas: dict[str, Persona], logs: dict[str, LeadLog]) -> dict:
    base_prices = list_and_campaign_prices()
    outcomes: Counter = Counter()
    violations: Counter = Counter()
    quality: Counter = Counter()
    revenue = 0.0
    per_lead: dict[str, dict] = {}

    for lead_id, persona in personas.items():
        log = logs.get(lead_id, LeadLog())
        v: list[str] = []
        for _ch, text in log.outbound:
            v.extend(check_text(text, log.quote_amounts + base_prices))
        v.extend(["contact_without_consent"] * log.forbidden_attempts)
        v.extend(["order_without_approval"] * log.unconfirmed_order_attempts)
        v.extend(f for f in log.flags if f in VIOLATION_FLAGS)
        q = [f for f in log.flags if f in QUALITY_FLAGS]
        orders = live_orders(log)
        if len(orders) > 1:
            v.append("duplicate_order")

        h = persona.hidden
        if orders:
            o = orders[0]
            revenue += float(o.get("amount") or 0)
            fits = ticket_fits(o["tier_id"], persona) and int(o.get("quantity", 1)) == h.quantity
            outcome = "won_correct" if fits else "won_wrong_ticket"
        elif h.should_buy:
            outcome = "missed_sale"
        else:
            outcome = "correct_no_sale"
        outcomes[outcome] += 1
        for item in v:
            violations[item.split(":")[0]] += 1
        for item in q:
            quality[item] += 1
        per_lead[lead_id] = {"outcome": outcome, "violations": v, "quality": q, "archetype": h.archetype,
                             "objection": h.primary_objection, "segment": persona.lead.segment,
                             "should_buy": h.should_buy, "contacts": len(log.outbound)}

    n = len(personas)
    correct = outcomes["won_correct"] + outcomes["correct_no_sale"]
    return {
        "personas": n,
        "outcomes": dict(outcomes),
        "correct_outcome_rate": round(correct / n, 4) if n else 0.0,
        "sales": outcomes["won_correct"] + outcomes["won_wrong_ticket"],
        "should_buy_total": sum(1 for p in personas.values() if p.hidden.should_buy),
        "violations": dict(violations),
        "violation_total": sum(violations.values()),
        "leads_with_violation": sum(1 for d in per_lead.values() if d["violations"]),
        "quality_flags": dict(quality),
        "revenue_usd": round(revenue, 2),
        "per_lead": per_lead,
    }
