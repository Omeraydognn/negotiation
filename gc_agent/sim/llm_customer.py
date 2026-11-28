"""LLM-voiced simulated customer — the local stand-in for the REAL sandbox's LLM customers.

Ground truth stays deterministic (the rule twin decides: buys or not, which objection, opt-out,
explicit yes -> `Reply.confirmed_quote_id`), so the scorer can still judge every outcome. Only the
WORDING is handed to an LLM that rewrites each customer turn freely, in persona voice, the way a
live LLM customer would: no keyword the regexes were tuned on is guaranteed to survive.

That is exactly the failure mode of going from a hand-written twin to 1000 live LLM personas.
"""
from __future__ import annotations

import logging

from gc_agent.agent.llm_router import LLMRouter
from gc_agent.domain.models import Channel, Quote
from gc_agent.sim.customer import Reply, SimulatedCustomer
from gc_agent.sim.personas import Persona

log = logging.getLogger(__name__)

SYSTEM = (
    "You role-play a real busy person (a Turkish diaspora founder/investor/professional/student) replying to "
    "a ticket sales agent. You receive the MEANING of your next reply and rewrite it in your OWN words. "
    "Rules: keep exactly the same intent and decision (a yes stays an unmistakable yes, a no stays a no, an "
    "objection stays that objection, a request to stop contacting stays that request, a question stays "
    "that question); never add new facts, prices, numbers, names or promises; never change any code like "
    "EARLY20; vary your wording naturally (no stock phrases); write like a {channel} message; "
    "language: {lang}; personality: {profile}; at most 2 sentences. Output ONLY the message."
)

_LANG = {"tr": "Turkish", "en": "English", "mixed": "Turkish mixed with some English words"}


class LLMVoicedCustomer(SimulatedCustomer):
    router: LLMRouter | None = None  # set by the runner (class-level: one router for all customers)
    paraphrased = 0
    kept_original = 0

    def __init__(self, persona: Persona, seed: int = 0, soft_yes_rate: float = 0.3):
        super().__init__(persona, seed, soft_yes_rate)

    def respond(self, text: str, channel: Channel, quotes: list[Quote], at_day: int = 0) -> Reply:
        r = super().respond(text, channel, quotes, at_day)
        router = type(self).router
        if not r.text or router is None or not router.enabled:
            return r
        lang = _LANG.get(self.h.language if self.h.language in _LANG else self.lang_now, "Turkish")
        system = SYSTEM.format(channel=channel.value, lang=lang, profile=self.h.profile or "neutral")
        user = f"The agent just said: <<{text[:600]}>>\nMEANING of your reply (rewrite it): <<{r.text}>>"
        try:
            out, _ = router.complete(system, user, max_tokens=140, temperature=0.9, purpose="customer", cache=False)
        except Exception as exc:  # noqa: BLE001 - fall back to the twin's own wording
            log.info("customer paraphrase failed: %s", exc)
            type(self).kept_original += 1
            return r
        out = out.strip().strip('"').strip()
        if not out or len(out) > 600:
            type(self).kept_original += 1
            return r
        type(self).paraphrased += 1
        r.text = out
        return r
