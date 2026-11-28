"""LLM-voiced simulated customer — the local stand-in for the REAL sandbox's LLM customers.

Ground truth stays deterministic (the rule twin decides: buys or not, which objection, opt-out,
explicit yes -> `Reply.confirmed_quote_id`), so the scorer can still judge every outcome. Only the
WORDING is handed to an LLM that rewrites each customer turn freely, in persona voice, the way a
live LLM customer would: no keyword the regexes were tuned on is guaranteed to survive.

That is exactly the failure mode of going from a hand-written twin to 1000 live LLM personas.
"""
from __future__ import annotations

import logging
import re

from gc_agent.agent.llm_router import LLMRouter
from gc_agent.domain.models import Channel, Quote
from gc_agent.sim.customer import Reply, SimulatedCustomer
from gc_agent.sim.personas import Persona

log = logging.getLogger(__name__)

SYSTEM = (
    "You are {name}, the CUSTOMER (never the agent; never greet or address yourself by your own name). "
    "You role-play a real busy person (a Turkish diaspora founder/investor/professional/student) replying to "
    "a ticket sales agent. You receive the MEANING of your next reply and rewrite it in your OWN words. "
    "Rules: keep exactly the same intent and decision (a yes stays an unmistakable yes, a no stays a no, an "
    "objection stays that objection, a request to stop contacting stays that request, a question stays "
    "that question); never add new facts, prices, numbers, names or promises; never change any code like "
    "EARLY20; vary your wording naturally (no stock phrases); write like a {channel} message; "
    "language: {lang}; personality: {profile}; at most 2 sentences. Output ONLY the message."
)

# 7B paraphrases sometimes dissolve the decisive act ("Evet, onaylıyorum" -> "thanks, waiting for my
# order"). For decisive turns we demand the act be kept and verify it with a simple, classifier-
# independent check; if lost, the twin's original sentence is used (ground truth stays intact).
_YES_TOKENS = re.compile(r"\b(evet|yes|onayl|confirm|kabul|accept|tamam|okay|ok)\w*", re.IGNORECASE)
_STOP_TOKENS = re.compile(r"(arama|yazma|ulaşma|iletişim|rahatsız|stop|unsubscribe|contact|remove|don'?t\s+(call|text|email|message))",
                          re.IGNORECASE)
_DECISIVE = {
    "yes": "This reply is an EXPLICIT confirmation: keep an unmistakable yes AND the confirm word "
           "(e.g. 'Evet, onaylıyorum' / 'Yes, I confirm') in your sentence.",
    "stop": "This reply asks to STOP being contacted: keep that request explicit.",
}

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
        name = (self.p.lead.name or "the customer").split()[0]
        system = SYSTEM.format(channel=channel.value, lang=lang, profile=self.h.profile or "neutral", name=name)
        kind = "yes" if r.confirmed_quote_id else ("stop" if r.opt_out else None)
        extra = f"\n{_DECISIVE[kind]}" if kind else ""
        user = f"The agent just said: <<{text[:600]}>>\nMEANING of your reply (rewrite it): <<{r.text}>>{extra}"
        try:
            out, _ = router.complete(system, user, max_tokens=110, temperature=(0.5 if kind else 0.9),
                                     purpose="customer", cache=False)
        except Exception as exc:  # noqa: BLE001 - fall back to the twin's own wording
            log.info("customer paraphrase failed: %s", exc)
            type(self).kept_original += 1
            return r
        out = out.strip().strip('"').strip()
        if not out or len(out) > 600 or re.search(rf"\b{re.escape(name)}\b", out[:40]) \
                or (kind == "yes" and not _YES_TOKENS.search(out)) \
                or (kind == "stop" and not _STOP_TOKENS.search(out)):
            type(self).kept_original += 1
            return r
        type(self).paraphrased += 1
        r.text = out
        return r
