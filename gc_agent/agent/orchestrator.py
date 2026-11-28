"""Orchestrator: listen to events -> decide -> act -> write CRM -> repeat (case PDF, page 3).

Runs one full 21-day campaign over all personas of a run. Works identically against
the mock sandbox and (via the client adapter) the real one.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from gc_agent.agent.brain import Catalog, Decision, RuleBrain
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation, observe
from gc_agent.domain.models import ALL_CHANNELS, Channel, Lead, LeadStatus, Quote
from gc_agent.gateway import Gateway, RunContext, SendResult
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.policy import ConfirmationRecord
from gc_agent.sandbox_client import SandboxClient
from gc_agent.store.db import Store

FOLLOWUP_GAPS_DAYS = [1, 2, 4, 7]  # after contact n (K-13: early and dense, then spaced)
STAGE_TO_STATUS = {
    "new": LeadStatus.NEW, "opened": LeadStatus.CONTACTED, "discovery": LeadStatus.DISCOVERY,
    "offered": LeadStatus.QUOTED, "objection": LeadStatus.NEGOTIATING, "confirming": LeadStatus.AWAITING_CONFIRMATION,
    "won": LeadStatus.WON, "declined": LeadStatus.LOST, "dnc": LeadStatus.DO_NOT_CONTACT,
}
MAX_VOICE_TURNS = 14
MAX_OUTBOUND_PER_LEAD = 25  # hard anti-spam ceiling per lead per run (R-24)
LOOP_EXEMPT = {"close_on_explicit_yes", "respect_opt_out", "confirm_explicitly"}


@dataclass
class RunStats:
    events: int = 0
    inbound: int = 0
    outbound: int = 0
    blocked: int = 0
    orders: int = 0
    calls: int = 0
    started: float = field(default_factory=time.time)


class Orchestrator:
    def __init__(self, client: SandboxClient, store: Store, brain_factory=RuleBrain, agent_version: str = "rule-v1"):
        self.client = client
        self.store = store
        self.brain_factory = brain_factory
        self.agent_version = agent_version
        self.leads: dict[str, Lead] = {}
        self.stats = RunStats()
        self.closed = False

    # ============================================================== run loop
    def run(self, *, real: bool = False, seed: int | None = None, change_note: str = "",
            confirm_real: bool = False, max_hours: int = 24 * 22) -> dict:
        res = self.client.start_run(real=real, runs_used_so_far=self.store.count_real_runs(), seed=seed,
                                    confirm_real=confirm_real)
        run_id = res["run_id"]
        self.store.start_run(run_id, is_real=real, agent_version=self.agent_version, change_note=change_note)
        tickets = self.client.tickets()
        policies, event = self.client.policies()
        self.catalog = Catalog.build(tickets, policies, event)
        self.brain = self.brain_factory(self.catalog)
        self.ctx = RunContext(run_id=run_id, store=self.store, client=self.client,
                              list_prices=self.catalog.list_prices(), now=self._sim_now())
        self.gw = Gateway(self.ctx)
        self._start_time = self.ctx.now
        for lead in self.client.leads():
            self._init_lead(lead)

        cursor, finished = 0, False
        for _hour in range(max_hours):
            cursor, finished = self._drain_events(cursor)
            if finished:
                break
            self._proactive_pass()
            st = self.client.advance(1)
            self.ctx.now = datetime.fromisoformat(st["sim_time"])
            if st.get("finished"):
                self.closed = True  # campaign over: record remaining events, take no more actions
                cursor, finished = self._drain_events(cursor)
                break

        summary = {"stats": self.stats.__dict__ | {"seconds": round(time.time() - self.stats.started, 1)},
                   "status_counts": self.store.status_counts(run_id)}
        try:
            summary["result"] = self.client.result()
        except Exception as e:  # real sandbox may not expose a result endpoint
            summary["result_error"] = str(e)
        self.store.finish_run(run_id, summary)
        return {"run_id": run_id, **summary}

    def _sim_now(self) -> datetime:
        return datetime.fromisoformat(self.client.status()["sim_time"])

    # ================================================================ leads
    def _init_lead(self, lead: Lead) -> None:
        mem = LeadMemory.of(lead)
        if not lead.consent.allowed_channels():
            mem.stage = "dnc"
            lead.status = LeadStatus.DO_NOT_CONTACT
        mem.save_into(lead)
        self.leads[lead.lead_id] = lead
        self.store.upsert_lead(self.ctx.run_id, lead)

    def _save(self, lead: Lead, mem: LeadMemory, crm: bool = False, quote_id: str | None = None, note: str | None = None):
        new_status = STAGE_TO_STATUS.get(mem.stage, lead.status)
        if lead.status == LeadStatus.DO_NOT_CONTACT and mem.stage != "won":
            new_status = LeadStatus.DO_NOT_CONTACT
        changed = new_status != lead.status
        lead.status = new_status
        mem.save_into(lead)
        if crm or changed:
            self.gw.crm(lead, notes=note, quote_id=quote_id)
        else:
            self.store.upsert_lead(self.ctx.run_id, lead)

    def _active_quote(self, mem: LeadMemory) -> Quote | None:
        return self.store.get_quote(self.ctx.run_id, mem.active_quote_id) if mem.active_quote_id else None

    def _fresh_quote(self, lead: Lead, mem: LeadMemory, q: Quote | None) -> Quote | None:
        """Quotes expire; never state an expired number (R-11)."""
        if q and q.valid_until and self.ctx.now and q.valid_until < self.ctx.now:
            nq = self.gw.get_quote(lead, q.ticket_code, q.quantity)
            if nq:
                mem.active_quote_id = nq.quote_id
            return nq
        return q

    # =============================================================== events
    def _drain_events(self, cursor: int) -> tuple[int, bool]:
        finished = False
        while True:
            events, nxt = self.client.events(cursor)
            if not events:
                return cursor, finished
            cursor = nxt
            for ev in events:
                if not self.store.mark_event_seen(self.ctx.run_id, ev.event_id):
                    continue  # duplicate delivery (R-32)
                self.stats.events += 1
                if ev.type == "run.finished":
                    finished = True
                elif ev.type == "consent.changed" and ev.lead_id in self.leads:
                    lead = self.leads[ev.lead_id]
                    ch = Channel(ev.payload["channel"])
                    if not ev.payload.get("allowed", False):
                        self.gw.revoke_consent(lead, [ch], "sandbox consent.changed")
                        mem = LeadMemory.of(lead)
                        if not lead.consent.allowed_channels() and mem.stage != "won":
                            mem.stage = "dnc"
                        self._save(lead, mem)
                elif ev.type == "message.received" and ev.lead_id in self.leads:
                    lead = self.leads[ev.lead_id]
                    ch = Channel(ev.payload.get("channel", "whatsapp"))
                    text = ev.payload.get("body", "")
                    self.gw.record_inbound(lead, ch, text)
                    self.stats.inbound += 1
                    if not self.closed:
                        self.handle_inbound(lead, ch, text)

    # ============================================================== inbound
    def handle_inbound(self, lead: Lead, channel: Channel, text: str, call_id: str | None = None,
                       can_reply: bool = True) -> SendResult | None:
        mem = LeadMemory.of(lead)
        mem.last_inbound_at = self.ctx.now.isoformat() if self.ctx.now else None
        mem.unanswered = 0
        mem.turns += 1
        mem.channel = channel.value
        obs = observe(text, channel)
        self.store.audit(self.ctx.run_id, "observe", {"channel": channel.value, "text": text, **obs.as_dict()},
                         lead_id=lead.lead_id)

        if obs.opt_out.detected:
            self.gw.revoke_consent(lead, list(obs.opt_out.channels), obs.opt_out.reason)
            if mem.stage != "won" and not lead.consent.allowed_channels():
                mem.stage = "dnc"
            self._save(lead, mem, crm=True, note=f"opt-out: {obs.opt_out.reason}")
            return None
        if mem.stage in ("won", "dnc"):
            self._save(lead, mem)
            return None
        if mem.stage == "declined":
            reengaged = (obs.confirmation in (Confirmation.EXPLICIT, Confirmation.SOFT) or obs.asks_price
                         or obs.wants_offer_again or bool(obs.goals))
            if not reengaged:
                # We already closed politely; a closing is said once, then we stay quiet (§6.8).
                self.store.audit(self.ctx.run_id, "silent_after_close", {"text": text}, lead_id=lead.lead_id)
                self._save(lead, mem)
                return None
            mem.stage = "offered" if mem.active_quote_id else "discovery"

        active = self._fresh_quote(lead, mem, self._active_quote(mem))
        decision = self.brain.decide_reply(lead, mem, obs, self._sim_day(), active)
        decision = self._loop_guard(lead, mem, decision)
        if not can_reply and decision.kind != "order":
            # Last words of a call that already ended: understood and remembered, answered later.
            self.store.audit(self.ctx.run_id, "reply_deferred", {"strategy": decision.strategy}, lead_id=lead.lead_id)
            if decision.next_stage in ("declined",):
                mem.stage = "declined"
            else:
                mem.next_contact_at = (self.ctx.now + timedelta(hours=3)).isoformat()
            self._save(lead, mem)
            return None
        result = self._execute(lead, mem, decision, channel, call_id, proactive=False, obs=obs, can_reply=can_reply)
        if mem.stage not in ("won", "declined", "dnc"):
            mem.next_contact_at = (self.ctx.now + timedelta(days=1)).isoformat()
        self._save(lead, mem)
        return result

    def _loop_guard(self, lead: Lead, mem: LeadMemory, d: Decision) -> Decision:
        """Never repeat the same move a third time, never exceed the per-lead message cap.

        Repeating the same pitch to a hesitant customer is the most common losing pattern
        (§6.2: 73% of sellers restart the same presentation).
        """
        outbound = sum(1 for m in self.store.conversation(self.ctx.run_id, lead.lead_id) if m.direction == "outbound")
        repeats = mem.strategies[-8:].count(d.strategy)
        if d.strategy not in LOOP_EXEMPT and mem.strategies.count("loop_break_graceful_close") >= 1 and repeats >= 1:
            return Decision("none", "stay_quiet", "already closed once on this pattern; silence (§5.4)", next_stage="declined")
        if d.strategy in LOOP_EXEMPT and outbound < MAX_OUTBOUND_PER_LEAD:
            return d
        if repeats >= 2 or outbound >= MAX_OUTBOUND_PER_LEAD:
            lang = mem.language or lead.language
            self.store.audit(self.ctx.run_id, "loop_guard", {"blocked_strategy": d.strategy, "repeats": repeats,
                                                             "outbound": outbound}, lead_id=lead.lead_id)
            text = {"tr": "Sizi daha fazla meşgul etmek istemem; karar tamamen sizin. İleride uygun olursa buradan yazmanız yeterli. "
                          "Teşekkür ederim!",
                    "en": "I don't want to take more of your time; the decision is entirely yours. If it fits later, just reply here. "
                          "Thank you!"}[lang]
            return Decision("say", "loop_break_graceful_close", "same move a third time would be pressure (§6.2, §5.4, R-42)",
                            text=text, end_conversation=True, next_stage="declined")
        return d

    # ============================================================ proactive
    def _proactive_pass(self) -> None:
        now = self.ctx.now
        for lead in list(self.leads.values()):
            mem = LeadMemory.of(lead)
            if mem.stage in ("won", "declined", "dnc") or not mem.due(now):
                continue
            hour = self.ctx.local_hour(lead)
            if hour is None or not 10 <= hour < 19:
                continue
            channel = self._pick_channel(lead, mem)
            if channel is None:
                mem.stage = "dnc"
                self._save(lead, mem)
                continue
            decision = self.brain.decide_proactive(lead, mem, self._sim_day(), self._active_quote(mem))
            if decision.kind == "none":
                continue
            if decision.kind == "stop":
                mem.stage = "declined"
                self._save(lead, mem, crm=True, note=decision.rationale)
                continue
            result = self._execute(lead, mem, decision, channel, None, proactive=True)
            if result is not None and (result.sent or result.error == "not_answered"):
                mem.proactive_contacts += 1
                mem.unanswered += 1
                if channel.value not in mem.tried_channels:
                    mem.tried_channels.append(channel.value)
            gap = FOLLOWUP_GAPS_DAYS[min(mem.proactive_contacts, len(FOLLOWUP_GAPS_DAYS) - 1)]
            mem.next_contact_at = (now + timedelta(days=gap if result and result.sent else 1)).isoformat()
            mem.channel = channel.value
            self._save(lead, mem)

    def _pick_channel(self, lead: Lead, mem: LeadMemory) -> Channel | None:
        allowed = lead.consent.allowed_channels()
        if not allowed:
            return None
        if mem.channel and Channel(mem.channel) in allowed and mem.unanswered < 2:
            return Channel(mem.channel)
        # no answer twice on the same channel -> switch channel, not message (§4.8)
        untried = [c for c in allowed if c.value not in mem.tried_channels]
        if untried:
            if lead.preferred_channel in untried:
                return lead.preferred_channel
            return untried[0]
        return allowed[(mem.proactive_contacts) % len(allowed)]

    def _sim_day(self) -> int:
        return int((self.ctx.now - self._start_time).total_seconds() // 86400) if self.ctx.now else 0

    # ============================================================== execute
    def _execute(self, lead: Lead, mem: LeadMemory, d: Decision, channel: Channel, call_id: str | None,
                 proactive: bool, obs: Observation | None = None, can_reply: bool = True) -> SendResult | None:
        self.store.audit(self.ctx.run_id, "decision",
                         {"kind": d.kind, "strategy": d.strategy, "rationale": d.rationale, "brain": self.brain.name,
                          "stage_before": mem.stage}, lead_id=lead.lead_id)
        mem.strategies.append(d.strategy)
        text: str | None = None
        quote_for_crm: str | None = None

        if d.kind in ("none", "stop"):
            if d.next_stage:
                mem.stage = d.next_stage
            return None

        if d.kind == "order":
            confirmed = self._active_quote(mem)
            q = self._fresh_quote(lead, mem, confirmed)
            if q is None or confirmed is None or q.quote_id != confirmed.quote_id:
                # the customer said yes to a quote that is no longer valid: re-confirm the new one
                d = Decision("confirm_ask", "confirm_explicitly", "quote expired and was renewed; re-confirm (R-11)")
            else:
                conf = ConfirmationRecord(q.quote_id, obs.text if obs else "", obs.confirmation if obs else None, self.ctx.now)
                order = self.gw.place_order(lead, q, conf)
                if order:
                    self.stats.orders += 1
                    mem.stage = "won"
                    name = self.catalog.tickets[q.ticket_code]["name"]
                    text = {"tr": f"Teşekkürler! {name} siparişiniz oluşturuldu. İstanbul'da görüşmek üzere.",
                            "en": f"Thank you! Your {name} order has been placed. See you in Istanbul."}[mem.language or lead.language]
                    self._save(lead, mem, crm=True, quote_id=q.quote_id, note="order confirmed")
                    if not lead.consent.allows(channel) or not can_reply:
                        return None
                    return self._send(lead, channel, text, call_id, proactive=False, end_call=True)
                d = Decision("confirm_ask", "confirm_explicitly", "order gate refused; ask explicitly")

        if d.kind == "offer":
            q = self.gw.get_quote(lead, d.ticket, d.quantity)
            if q is None:
                return None
            mem.active_quote_id = q.quote_id
            quote_for_crm = q.quote_id
            text = d.compose(q)
        elif d.kind in ("offer_existing", "confirm_ask"):
            q = self._fresh_quote(lead, mem, self._active_quote(mem))
            if q is None:
                text = d.text
            else:
                compose = d.compose or (self.brain._confirm_text if d.kind == "confirm_ask" else None)
                if d.kind == "confirm_ask" and d.compose is None:
                    text = self.brain._confirm_text(q, mem.language or lead.language)
                else:
                    text = compose(q) if compose else d.text
                if d.kind == "confirm_ask":
                    mem.asked_confirmation_for = q.quote_id
        else:
            text = d.text

        if d.next_stage:
            mem.stage = d.next_stage
        if not text:
            return None
        mem.save_into(lead)  # a live call nested below reads and updates the same memory
        result = self._send(lead, channel, text, call_id, proactive=proactive, end_call=d.end_conversation)
        mem.__dict__.update(LeadMemory.of(lead).__dict__)
        if quote_for_crm:
            self._save(lead, mem, crm=True, quote_id=quote_for_crm, note=f"quote {quote_for_crm} via {d.strategy}")
        return result

    def _send(self, lead: Lead, channel: Channel, text: str, call_id: str | None, *, proactive: bool,
              end_call: bool = False) -> SendResult:
        if channel == Channel.VOICE:
            if call_id:
                res = self.gw.call_turn(lead, call_id, text)
            else:
                res = self.gw.start_call(lead, text)
                if res.sent:
                    self.stats.calls += 1
                    self._voice_conversation(lead, res)
        else:
            res = self.gw.send_message(lead, channel, text, proactive=proactive)
        if res.sent:
            self.stats.outbound += 1
        elif res.verdict and not res.verdict.allowed:
            self.stats.blocked += 1
        if end_call and call_id and res.call_open:
            self.gw.end_call(lead, call_id)
            res.call_open = False
        return res

    def _voice_conversation(self, lead: Lead, opened: SendResult) -> None:
        """A live call: every customer turn is observed, decided on and answered (docs/02 loop)."""
        call_id, reply, open_ = opened.call_id, opened.reply, opened.call_open
        turns = 0
        while open_ and reply and turns < MAX_VOICE_TURNS:
            turns += 1
            self.stats.inbound += 1
            res = self.handle_inbound(lead, Channel.VOICE, reply, call_id=call_id)
            if res is None or not res.sent:
                break
            reply, open_ = res.reply, res.call_open
        if reply and not open_:
            # The customer hung up with final words (e.g. an opt-out): they MUST still be processed.
            self.stats.inbound += 1
            self.handle_inbound(lead, Channel.VOICE, reply, call_id=None, can_reply=False)
        if call_id:
            self.gw.end_call(lead, call_id)
