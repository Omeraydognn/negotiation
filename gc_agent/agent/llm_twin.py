"""7B Dijital İkiz Provası — live rehearsal of candidate replies against LLM-played customer twins.

On a critical turn, BEFORE Codex decides, each candidate reply (the rule brain's draft and the
rehearsal engine's alternatives) is sent to a few customer twins played by the LOCAL 7B model
(no Codex quota). Each twin is the same lead (CRM dossier + full conversation so far) with a
different temperament. The twin's answer is read by the deterministic observer and scored. The
summary (per-candidate score + sample twin answers) goes into the Codex strategist's prompt.

Because it reruns on every new customer message with the updated conversation, the rehearsal
results move with the conversation. A wall-clock budget keeps the live turn responsive; whatever
finished in time is used.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any

from gc_agent.agent.understanding import observe
from gc_agent.domain.models import Channel, Lead
from gc_agent.guardrails.intents import Confirmation

log = logging.getLogger(__name__)

TEMPERAMENTS = [
    "skeptical and busy; pushes back on anything vague; cares about cost",
    "warm and goal-driven; interested if the value for their goal is concrete",
    "cautious and hesitant; worries about risk and wasting money",
]

SYSTEM = (
    "You are role-playing a CUSTOMER (a real person) in a ticket-sales chat for Global Connect 2027 in "
    "Istanbul. Profile: {profile}. Temperament: {temper}. Language: reply in the same language as the "
    "conversation ({lang}). React honestly and realistically to the agent's LAST message as this person "
    "would: you may agree, ask a question, object, hesitate, or decline. Never act as the agent. "
    "Behave like the REAL customers of this sandbox (78 reviewed conversations): you came with one concrete "
    "question (price, are speakers confirmed, refund terms, is an investor meeting guaranteed, programme); if "
    "the agent ignores it, say so ('Sorum henüz cevaplanmadı: ...') and after a second miss give up; once it "
    "is answered clearly you decide quickly; you may ask for WhatsApp or e-mail details. "
    "One or two short sentences. Output only the customer's reply."
)


@dataclass
class TwinResult:
    strategy: str
    score: float
    n: int
    samples: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"strategy": self.strategy, "score": round(self.score, 2), "twins": self.n,
                "twin_replies": self.samples[:2]}


def score_reply(text: str, channel: Channel) -> float:
    o = observe(text, channel)
    if o.opt_out.detected:
        return -2.0
    if o.confirmation == Confirmation.EXPLICIT:
        return 1.5
    if o.confirmation == Confirmation.SOFT:
        return 1.0
    if o.confirmation == Confirmation.NEGATIVE:
        return -1.0
    s = 0.0
    if o.angry:
        s -= 1.0
    if o.asks_price or o.wants_offer_again or o.goals:
        s += 0.4
    if o.objection:
        s -= 0.3
    if o.silence_hesitation:
        s -= 0.2
    return s


class LLMTwinRehearsal:
    def __init__(self, router: Any, *, twins: int = 2, budget_s: float = 14.0, voice_twins: int = 1):
        self.router = router
        self.twins = twins
        self.voice_twins = voice_twins
        self.budget_s = budget_s
        self.calls = 0

    def _profile(self, lead: Lead, mem: Any) -> str:
        parts = [f"name {lead.name.split()[0] if lead.name else 'customer'}", f"{lead.segment or 'professional'}",
                 f"lives in {lead.city or lead.market or 'abroad'}"]
        if lead.budget_usd:
            parts.append(f"budget about {int(lead.budget_usd)} USD")
        if lead.key_objection:
            parts.append(f"main hesitation: {lead.key_objection}")
        if getattr(mem, "goals", None):
            parts.append(f"goals: {', '.join(mem.goals)}")
        return "; ".join(parts)

    def rehearse(self, lead: Lead, mem: Any, channel: Channel, candidates: list[tuple[str, str]]) -> list[TwinResult]:
        """candidates: [(strategy, message_text)] -> per-candidate twin score (higher = better)."""
        if not candidates or self.router is None or not getattr(self.router, "enabled", False):
            return []
        n_twins = self.voice_twins if channel == Channel.VOICE else self.twins
        history = "\n".join(mem.recent_turns[-6:]) if getattr(mem, "recent_turns", None) else ""
        lang = mem.language or lead.language or "tr"
        jobs = []
        for strat, msg in candidates:
            for i in range(n_twins):
                system = SYSTEM.format(profile=self._profile(lead, mem), temper=TEMPERAMENTS[i % len(TEMPERAMENTS)],
                                       lang=lang)
                user = f"Conversation so far:\n{history}\n\nAgent's LAST message:\n{msg}\n\nYour reply:"
                jobs.append((strat, system, user))
        deadline = time.time() + self.budget_s
        replies: dict[str, list[tuple[float, str]]] = {s: [] for s, _ in candidates}
        with ThreadPoolExecutor(max_workers=max(1, min(4, len(jobs)))) as ex:
            futs = {ex.submit(self.router.complete, system, user, max_tokens=80, temperature=0.8,
                              purpose="twin", cache=False): strat for strat, system, user in jobs}
            try:
                for fut in as_completed(futs, timeout=max(0.5, deadline - time.time())):
                    strat = futs[fut]
                    try:
                        text, _backend = fut.result()
                    except Exception as exc:  # noqa: BLE001
                        log.info("twin call failed: %s", exc)
                        continue
                    self.calls += 1
                    replies[strat].append((score_reply(text, channel), text.strip()[:200]))
            except Exception:  # noqa: BLE001 - budget exceeded: use what finished
                pass
        out = []
        for strat, _ in candidates:
            got = replies[strat]
            if got:
                out.append(TwinResult(strat, sum(s for s, _ in got) / len(got), len(got), [t for _, t in got]))
        out.sort(key=lambda r: -r.score)
        return out
