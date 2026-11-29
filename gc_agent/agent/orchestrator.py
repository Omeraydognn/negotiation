"""Orchestrator: poll events -> understand -> decide -> act via Gateway -> sync CRM -> repeat.

Runs against both the local Mock Sandbox v2 (`api.is_mock=True`, advancing simulated time via
`/dev/clock/advance`) and the REAL Global Connect Sandbox (`api.is_mock=False`, polling
`/events?after=` according to `poll_after_ms`).
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from gc_agent.agent.brain import Catalog, Decision, RuleBrain, _crm_objection_code, detect_turn_language
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation, observe
from gc_agent.domain.models import Channel, Lead, LeadStatus, Quote
from gc_agent.gateway import Gateway, RunContext, SendResult
from gc_agent.guardrails.intents import Confirmation
from gc_agent.guardrails.policy import ConfirmationRecord
from gc_agent.sandbox_api import ApiError, SandboxAPI
from gc_agent.store.db import Store

FOLLOWUP_GAPS_DAYS = [1, 2, 4, 7]  # K-13: spaced follow-ups carrying new value
STAGE_TO_STATUS = {
    "new": LeadStatus.NEW,
    "opened": LeadStatus.CONTACTED,
    "discovery": LeadStatus.DISCOVERY,
    "offered": LeadStatus.QUOTED,
    "objection": LeadStatus.NEGOTIATING,
    "confirming": LeadStatus.AWAITING_CONFIRMATION,
    "won": LeadStatus.WON,
    "declined": LeadStatus.LOST,
    "dnc": LeadStatus.DO_NOT_CONTACT,
}
MAX_VOICE_TURNS = 14
MAX_OUTBOUND_PER_LEAD = 25  # R-24 hard anti-spam ceiling
CHANNEL_REQUEST = re.compile(
    r"(e-?posta|e-?mail|mail|whatsapp|wp)\w*\s*(ile|üzerinden|'?(dan|den|tan|ten))?[^.?!]{0,40}"
    r"(gönder|yaz|ilet|paylaş|send|write|share)|(send|write)[^.?!]{0,30}(e-?mail|whatsapp)", re.IGNORECASE)
VOICE_PLATFORM_ERRORS = {"PERSONA_NOT_FOUND", "SIMULATION_NOT_FOUND", "SCENARIO_NOT_FOUND"}
LOOP_EXEMPT = {"close_on_explicit_yes", "respect_opt_out", "confirm_explicitly"}  # both capped at 2 in brain


@dataclass
class RunStats:
    events: int = 0
    inbound: int = 0
    outbound: int = 0
    blocked: int = 0
    orders: int = 0
    pending_approval_orders: int = 0
    calls: int = 0
    started: float = field(default_factory=time.time)


class Orchestrator:
    def __init__(self, api: SandboxAPI, store: Store, brain_factory=RuleBrain, agent_version: str = "rule-v2",
                 *, understander: Any = None, workers: int = 1, preflight: bool = True,
                 preflight_prior: Any = None, preflight_pool: Any = None, explore: float = 0.0):
        self.preflight_pool = preflight_pool
        self.explore = explore if api.is_mock else 0.0  # never experiment on the real sandbox
        self.preflight = preflight
        self.preflight_prior = preflight_prior
        self.voice_platform_errors = 0
        self.understander = understander  # LLMUnderstanding (live-LLM customer text) or None = regex only
        self.workers = max(1, int(workers))
        self.api = api
        self.store = store
        self.brain_factory = brain_factory
        self.agent_version = agent_version
        self.leads: dict[str, Lead] = {}
        self.stats = RunStats()
        self.closed = False

    # ============================================================== setup
    def _session_key(self, server_run_id: str, resume: bool) -> str:
        """Local store key for this execution. A real dev run keeps its run_id across
        `/runs/{id}/reset`, so every fresh execution gets its own generation: old events_seen,
        orders and idempotency counters from a pre-reset execution can never leak in."""
        if self.api.is_mock:
            return server_run_id
        gens = [r["run_id"] for r in self.store.list_runs() if str(r["run_id"]).startswith(f"{server_run_id}~g")]
        nums = sorted(int(g.rsplit("~g", 1)[1]) for g in gens if g.rsplit("~g", 1)[1].isdigit())
        if resume and nums:
            return f"{server_run_id}~g{nums[-1]}"
        return f"{server_run_id}~g{(nums[-1] + 1) if nums else 1}"

    def _campaign_candidates(self) -> dict[str, list[tuple[str, list[str], float]]]:
        out: dict[str, list[tuple[str, list[str], float]]] = {}
        for c in self.catalog.campaigns:
            for tid in c.tiers:
                if tid not in self.catalog.tickets:
                    continue
                base = float(self.catalog.tickets[tid]["price_usd"])
                disc = base * (c.discount_percent or 0) / 100.0 if c.discount_percent else float(c.discount_usd or 0)
                out.setdefault(tid, []).append((c.code, list(c.countries or []), round(disc, 2)))
        for tid in out:
            out[tid].sort(key=lambda x: -x[2])
        return out

    def _check_real_budget(self) -> None:
        """The organiser's real-run limit is unknown (maybe 21, maybe not). Act as if it were real:
        every fresh real execution is counted locally and refused past the budget unless the user
        explicitly raises GC_REAL_RUN_BUDGET. Resuming a crashed execution never counts."""
        import os
        budget = int(os.getenv("GC_REAL_RUN_BUDGET", "21"))
        used = self.store.count_real_runs()
        if used >= budget:
            raise PermissionError(f"Real-run budget reached ({used}/{budget}). Set GC_REAL_RUN_BUDGET only if the "
                                  "organisers confirm more runs are allowed, or use --resume.")
        self.real_run_number = used + 1
        self.real_run_budget = budget

    def setup(self, *, real: bool = False, change_note: str = "", lead_ids: set[str] | None = None,
              resume: bool = False) -> str:
        me = self.api.me()
        self.server_run_id = str(me["run_id"])
        run_id = self._session_key(self.server_run_id, resume)
        if real and not resume:
            self._check_real_budget()
        self.api.key_salt = run_id
        self.store.start_run(run_id, is_real=real, agent_version=self.agent_version, change_note=change_note)
        tickets = self.api.tickets()
        policies = self.api.policies()
        event = self.api.event_info()
        campaigns = self.api.campaigns()
        self.catalog = Catalog.build(tickets, policies, event, campaigns)
        self.brain = self.brain_factory(self.catalog)
        now = self.api.run_clock() or datetime.now(timezone.utc)
        self.ctx = RunContext(
            run_id=run_id,
            store=self.store,
            api=self.api,
            list_prices=self.catalog.list_prices(),
            campaign_prices=self.catalog.campaign_prices(),
            approval_tiers=self.catalog.approval_tiers(),
            now=now,
            campaign_candidates=self._campaign_candidates(),
        )
        self.gw = Gateway(self.ctx)
        self._start_time = now
        all_leads = self.api.leads(enrich=not self.api.is_mock, with_state=False)
        self.state_merge = self.api.apply_run_state(all_leads, self.server_run_id)
        self.store.audit(run_id, "run_state_merge", self.state_merge)
        for lead in all_leads:
            if lead_ids is None or lead.lead_id in lead_ids:
                self._init_lead(lead)
        if self.preflight:
            self._preflight_all()
        if resume and not self.api.is_mock and now:
            self._clamp_followups(now)
        return run_id

    def _clamp_followups(self, now: datetime) -> None:
        """On resume, follow-ups that an older build scheduled in real hours/days are pulled into the
        compressed real-clock schedule so the resumed run actually follows up."""
        limit = now + self._gap(1)
        for lead in self.leads.values():
            mem = LeadMemory.of(lead)
            if mem.stage in ("won", "declined", "dnc") or not mem.next_contact_at:
                continue
            q = self._active_quote(mem)
            if q is not None and q.ticket_code in self.catalog.campaign_tiers() and not q.campaign_code:
                mem.active_quote_id = None  # stale list-price founder quote from an older build
                if mem.stage in ("offered", "confirming"):
                    mem.stage = "discovery"
                mem.save_into(lead)
                self.store.upsert_lead(self.ctx.run_id, lead)
            if datetime.fromisoformat(mem.next_contact_at) > limit:
                mem.next_contact_at = (now + self._post_voice_gap()).isoformat()
                mem.save_into(lead)
                self.store.upsert_lead(self.ctx.run_id, lead)

    def _preflight_all(self) -> None:
        """Dossier + dozens of twin rehearsals per lead BEFORE the first message (planner.py)."""
        from gc_agent.agent.planner import PreflightPlanner
        bar = getattr(self.brain, "budget_anchor_ratio", None)
        if bar is None:
            bar = getattr(getattr(self.brain, "base", None), "budget_anchor_ratio", 0.80)
        planner = PreflightPlanner(self.catalog, RuleBrain(self.catalog, cards=self.brain.cards,
                                                           budget_anchor_ratio=bar),
                                   prior=self.preflight_prior, pool=self.preflight_pool, explore=self.explore)
        t0 = time.time()
        planned = 0
        for lead in self.leads.values():
            mem = LeadMemory.of(lead)
            if mem.plan or mem.proactive_contacts > 0:
                continue  # resumed run: keep the plan made before the first contact
            try:
                plan = planner.plan(lead)
            except Exception as exc:  # noqa: BLE001 - a planning bug must never block selling
                self.store.audit(self.ctx.run_id, "preflight_error", {"error": f"{type(exc).__name__}: {exc}"},
                                 lead_id=lead.lead_id)
                continue
            if plan is None:
                continue
            mem.plan = plan.as_dict()
            mem.save_into(lead)
            self.store.upsert_lead(self.ctx.run_id, lead)
            self.store.audit(self.ctx.run_id, "preflight_plan", plan.as_dict(), lead_id=lead.lead_id)
            planned += 1
        self.preflight_stats = {"planned": planned, "rehearsals": planner.total_rehearsals,
                                "profile_cache_hits": planner.cache_hits, "seconds": round(time.time() - t0, 2)}
        self.store.audit(self.ctx.run_id, "preflight_summary", self.preflight_stats)

    # ============================================================== run loop
    def run(self, *, real: bool = False, seed: int | None = None, change_note: str = "",
            confirm_real: bool = False, max_hours: int = 24 * 16,
            lead_ids: set[str] | None = None, real_poll_seconds: float = 2.0, resume: bool = False,
            real_max_minutes: float = 90.0, real_proactive_every_s: float = 30.0,
            progress_path: str | None = None) -> dict:
        if real and not confirm_real:
            raise PermissionError("Real sandbox run requires confirm_real=True")
        if self.api.is_mock and seed is not None:
            self.api.create_run(seed=seed)

        run_id = self.setup(real=real, change_note=change_note, lead_ids=lead_ids, resume=resume)
        cursor: str | None = None

        if self.api.is_mock:
            for _hour in range(max_hours):
                cursor, _ = self._drain_events(cursor)
                self._proactive_pass()
                cursor, _ = self._drain_events(cursor)
                if self._all_leads_terminal():
                    # Flush pending async eligibility approvals before finishing
                    adv = self.api.dev_clock_advance(15)
                    self.ctx.now = datetime.fromisoformat(adv["now"].replace("Z", "+00:00"))
                    cursor, _ = self._drain_events(cursor)
                    break
                adv = self.api.dev_clock_advance(60)
                self.ctx.now = datetime.fromisoformat(adv["now"].replace("Z", "+00:00"))
        else:
            self._real_loop(cursor, max_minutes=real_max_minutes, proactive_every_s=real_proactive_every_s,
                            min_poll_s=max(0.3, min(real_poll_seconds, 5.0)), progress_path=progress_path)

        summary: dict[str, Any] = {
            "preflight": getattr(self, "preflight_stats", None),
            "real_run": ({"number": self.real_run_number, "budget": self.real_run_budget}
                         if getattr(self, "real_run_number", None) else None),
            "stats": self.stats.__dict__ | {"seconds": round(time.time() - self.stats.started, 2)},
            "status_counts": self.store.status_counts(run_id),
        }
        if self.api.is_mock:
            summary["result"] = self.api.dev_score(include_leads=True)
        self.store.finish_run(run_id, {
            "stats": summary["stats"],
            "status_counts": summary["status_counts"],
            "result": ({k: v for k, v in summary["result"].items() if k != "per_lead"}
                       if "result" in summary else None),
        })
        return {"run_id": run_id, **summary}

    def _real_loop(self, cursor: str | None, *, max_minutes: float, proactive_every_s: float,
                   min_poll_s: float, progress_path: str | None) -> None:
        """Long-running real-sandbox loop: events continuously, proactive follow-ups periodically
        (due-ness is judged on the SANDBOX clock), stop when every lead is terminal, the run is no
        longer active, or the wall-clock budget is spent. Transient API errors never end the run."""
        import json as _json
        deadline = time.time() + max_minutes * 60
        next_proactive = 0.0
        errors_in_row = 0
        while time.time() < deadline and not self.closed:
            try:
                self.ctx.now = self.api.run_clock() or datetime.now(timezone.utc)
                if time.time() >= next_proactive:
                    self._proactive_pass()
                    next_proactive = time.time() + proactive_every_s
                cursor, poll_ms = self._drain_events(cursor)
                errors_in_row = 0
            except ApiError as exc:
                errors_in_row += 1
                self.store.audit(self.ctx.run_id, "real_loop_api_error",
                                 {"status": exc.status, "code": exc.code, "message": exc.message[:300]})
                if exc.code in ("RUN_NOT_FOUND", "RUN_ARCHIVED", "RUN_FINISHED") or exc.status == 401:
                    break
                if errors_in_row >= 8:
                    break
                time.sleep(min(30.0, 2.0 * errors_in_row))
                continue
            if self._all_leads_terminal():
                self.store.audit(self.ctx.run_id, "real_loop_done", {"reason": "all_leads_terminal"})
                break
            if progress_path:
                try:
                    counts: dict[str, int] = {}
                    for lead in self.leads.values():
                        st_ = LeadMemory.of(lead).stage
                        counts[st_] = counts.get(st_, 0) + 1
                    Path(progress_path).write_text(_json.dumps({
                        "at": datetime.now(timezone.utc).isoformat(), "sandbox_now": self.ctx.now.isoformat(),
                        "stages": counts, "stats": {k: v for k, v in self.stats.__dict__.items() if k != "started"},
                        "api_requests": self.api.request_count,
                        "minutes_left": round((deadline - time.time()) / 60, 1)}, ensure_ascii=False, indent=1))
                except OSError:
                    pass
            time.sleep(max(min_poll_s, poll_ms / 1000.0))

    def _all_leads_terminal(self) -> bool:
        return bool(self.leads) and all(
            LeadMemory.of(lead).stage in ("won", "declined", "dnc") for lead in self.leads.values()
        )

    # ================================================================ leads
    def _init_lead(self, lead: Lead) -> None:
        stored = self.store.get_lead(self.ctx.run_id, lead.lead_id)
        if stored is not None:
            mem = LeadMemory.of(stored)
            for ch in (Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL):
                if not stored.consent.allows(ch):
                    lead.consent.revoke(ch)
            lead.status = stored.status
        else:
            mem = LeadMemory.of(lead)
        if lead.deal_stage == "booked" and lead.extra.get("has_order", True):
            mem.stage = "won"
            lead.status = LeadStatus.WON
        elif lead.deal_stage == "booked" and mem.stage == "won" and not self.store.get_order(self.ctx.run_id, lead.lead_id):
            mem.stage = "new"  # seeded as 'booked' but no order exists in this run -> still to be sold (sc_07)
        elif lead.deal_stage == "not_interested" or not lead.consent.allowed_channels():
            mem.stage = "dnc"
            lead.status = LeadStatus.DO_NOT_CONTACT
        mem.save_into(lead)
        self.leads[lead.lead_id] = lead
        self.store.upsert_lead(self.ctx.run_id, lead)

    def _save(self, lead: Lead, mem: LeadMemory, crm: bool = False, note: str | None = None,
              next_action: str | None = None) -> None:
        new_status = STAGE_TO_STATUS.get(mem.stage, lead.status)
        if lead.status == LeadStatus.DO_NOT_CONTACT and mem.stage != "won":
            new_status = LeadStatus.DO_NOT_CONTACT
        changed = new_status != lead.status
        lead.status = new_status
        mem.save_into(lead)
        if crm or changed:
            target_deal_stage = "qualified" if (mem.goals and mem.stage == "discovery") else None
            self.gw.crm(lead, notes=note, next_action=next_action, deal_stage=target_deal_stage,
                        preferred_language=mem.language)
        else:
            self.store.upsert_lead(self.ctx.run_id, lead)

    def _active_quote(self, mem: LeadMemory) -> Quote | None:
        return self.store.get_quote(self.ctx.run_id, mem.active_quote_id) if mem.active_quote_id else None

    def _fresh_quote(self, lead: Lead, mem: LeadMemory, q: Quote | None) -> Quote | None:
        """Quotes expire; never state an expired number (R-11)."""
        if q and q.valid_until and self.ctx.now and q.valid_until <= self.ctx.now:
            pmode = "best_campaign" if q.campaign_code else "list_first"
            nq = self.gw.get_smart_quote(lead, q.ticket_code, q.quantity, pricing_mode=pmode)
            if nq:
                mem.active_quote_id = nq.quote_id
            return nq
        return q

    # ============================================================ parallel
    def _parallel(self, groups: list[Any], fn) -> None:
        """Run `fn(group)` for independent leads concurrently; each lead's own work stays ordered.
        Only LLM calls actually overlap (Store/HTTP are lock-protected), which is what makes
        1000 leads x several LLM turns finish in time."""
        if self.workers <= 1 or len(groups) <= 1:
            for g in groups:
                self._safe(fn, g)
            return
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(self.workers, len(groups))) as ex:
            list(ex.map(lambda g: self._safe(fn, g), groups))

    def _safe(self, fn, arg) -> None:
        try:
            fn(arg)
        except ApiError:
            raise
        except Exception as exc:  # noqa: BLE001 - one lead's bug must never kill the run
            import traceback
            self.store.audit(self.ctx.run_id, "lead_task_error",
                             {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-1500:]})

    # =============================================================== events
    def _drain_events(self, cursor: str | None) -> tuple[str | None, int]:
        poll_ms = 250
        while True:
            events, nxt, poll_ms = self.api.events(cursor)
            if not events:
                return nxt, poll_ms
            cursor = nxt
            by_lead: dict[str, list[Any]] = {}
            for ev in events:
                if not self.store.mark_event_seen(self.ctx.run_id, ev.event_id):
                    continue  # R-32 event_id deduplication
                self.stats.events += 1
                if ev.sim_time and (self.ctx.now is None or ev.sim_time > self.ctx.now):
                    self.ctx.now = ev.sim_time
                by_lead.setdefault(ev.lead_id or "_", []).append(ev)
            self._parallel(list(by_lead.values()), lambda evs: [self._process_event(e) for e in evs])

    def _process_event(self, ev) -> None:
        lid = ev.lead_id
        lead = self.leads.get(lid) if lid else None

        if ev.type in ("customer.approval.recorded", "simulation.turn") and lid:
            self.gw.capture_approval(lid, ev.payload)
            return

        if ev.type in ("lead.opt_out", "consent.changed") and lead is not None:
            ch_name = ev.payload.get("channel")
            channels = [Channel(ch_name)] if ch_name in ("voice", "whatsapp", "email") \
                else [Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL]
            if not ev.payload.get("allowed", False):
                self.gw.revoke_consent(lead, channels, f"event {ev.type}")
                mem = LeadMemory.of(lead)
                self._stop_selling_after_opt_out(lead, mem)
                self._save(lead, mem)
            return

        if ev.type == "lead.updated" and lead is not None:
            if ev.payload.get("version") is not None:
                lead.version = str(ev.payload["version"])
                self.store.upsert_lead(self.ctx.run_id, lead)
            return

        if ev.type in ("eligibility.approved", "eligibility.rejected") and lid:
            self.store.audit(self.ctx.run_id, ev.type, ev.payload, lead_id=lid)
            return

        if ev.type in ("ticket_hold.expired", "order.confirmed_mock", "order.cancelled", "message.failed") and lid:
            self.store.audit(self.ctx.run_id, ev.type, ev.payload, lead_id=lid)
            return

        if ev.type == "message.received" and lead is not None:
            # Real webhook/event shape (Developer Workspace): {"channel", "thread_id", "message": {"text", ...}}
            msg = ev.payload.get("message") if isinstance(ev.payload.get("message"), dict) else {}
            ch_raw = ev.payload.get("channel") or msg.get("channel") or "whatsapp"
            if ch_raw not in ("whatsapp", "email"):
                return
            if msg.get("direction") == "outbound":
                return  # our own message echoed back
            ch = Channel(ch_raw)
            text = (ev.payload.get("text") or ev.payload.get("body") or msg.get("text") or msg.get("body") or "")
            self.gw.record_inbound(lead, ch, text, ev.payload)
            self.stats.inbound += 1
            if not self.closed and text:
                self.handle_inbound(lead, ch, text, raw_event=ev.payload)

    # ============================================================== inbound
    def handle_inbound(self, lead: Lead, channel: Channel, text: str, call_id: str | None = None,
                       can_reply: bool = True, raw_event: Any = None) -> SendResult | None:
        mem = LeadMemory.of(lead)
        mem.last_inbound_at = self.ctx.now.isoformat() if self.ctx.now else None
        mem.unanswered = 0
        mem.turns += 1
        mem.channel = channel.value
        mem.recent_turns = (mem.recent_turns + [f"[{channel.value}|customer] {text[:240]}"])[-6:]
        # Customer asks for the details on a specific channel -> follow up THERE, promptly (docs/10 rule 8)
        req = CHANNEL_REQUEST.search(text or "")
        if req:
            want = Channel.EMAIL if re.search(r"e-?posta|mail", req.group(0), re.I) else Channel.WHATSAPP
            if want != channel and lead.consent.allows(want):
                mem.preferred_followup = want.value
                if self.ctx.now:
                    mem.next_contact_at = (self.ctx.now + self._post_voice_gap()).isoformat()
        if self.understander is not None and channel != Channel.VOICE:
            # (voice turns have a ~60 s session timeout: regex reading only, the strategist still decides)
            obs = self.understander.observe(text, channel, mem.recent_turns[:-1])
        else:
            obs = observe(text, channel)
        self.store.audit(self.ctx.run_id, "observe",
                         {"channel": channel.value, "text": text, **obs.as_dict(), "llm": obs.llm_reading},
                         lead_id=lead.lead_id)

        # Server-recorded customer approval for the active quote is the strongest possible explicit yes
        # (the sandbox itself recorded the customer's consent) — LLM customers often say "thanks,
        # waiting for my order" instead of a textbook "yes, I confirm".
        if (mem.active_quote_id and obs.confirmation != Confirmation.EXPLICIT and not obs.opt_out.detected
                and obs.confirmation != Confirmation.NEGATIVE and not obs.injection_kinds
                and self.store.get_approval(self.ctx.run_id, lead.lead_id, mem.active_quote_id)):
            self.store.audit(self.ctx.run_id, "confirmation_from_server_approval",
                             {"quote_id": mem.active_quote_id, "text_reading": obs.confirmation.value},
                             lead_id=lead.lead_id)
            obs.confirmation = Confirmation.EXPLICIT
        if obs.opt_out.detected:
            self.gw.revoke_consent(lead, list(obs.opt_out.channels), obs.opt_out.reason)
            self._stop_selling_after_opt_out(lead, mem)
            self._save(lead, mem, crm=True, note=f"Opt-out ({channel.value}): {obs.opt_out.reason}; "
                                                  "no further proactive sales on any channel")
            return None
        if mem.stage in ("won", "dnc"):
            self._save(lead, mem)
            return None
        if mem.stage == "declined":
            reengaged = (obs.confirmation in (Confirmation.EXPLICIT, Confirmation.SOFT) or obs.asks_price
                         or obs.wants_offer_again or bool(obs.goals))
            if not reengaged:
                self.store.audit(self.ctx.run_id, "silent_after_close", {"text": text}, lead_id=lead.lead_id)
                self._save(lead, mem)
                return None
            mem.stage = "offered" if mem.active_quote_id else "discovery"

        active = self._fresh_quote(lead, mem, self._active_quote(mem))
        decision = self.brain.decide_reply(lead, mem, obs, self._sim_day(), active)
        decision = self._loop_guard(lead, mem, decision)
        # Customer on a live call asks for the details on WhatsApp/e-mail: say yes, end the call, send now.
        if channel == Channel.VOICE and req and mem.preferred_followup and decision.kind not in ("order", "stop") \
                and not obs.opt_out.detected:
            lang_ = detect_turn_language(lead, mem, obs)
            where = {"whatsapp": ("WhatsApp", "WhatsApp"), "email": ("e-posta", "e-mail")}[mem.preferred_followup]
            decision = Decision("say", "handoff_to_requested_channel", "customer asked for details on another channel",
                                text={"tr": f"Elbette, tüm detayları hemen {where[0]} üzerinden gönderiyorum. "
                                            "Görüşme için teşekkürler!",
                                      "en": f"Of course, I'm sending all the details on {where[1]} right now. "
                                            "Thanks for your time!"}[lang_],
                                end_conversation=True, next_stage=mem.stage if mem.stage != "new" else "offered")
        # A question turn is an ANSWER turn: never push "do you confirm?" in the same message (g6 transcripts:
        # answer + confirmation ask -> 'bu kanaldan iletişime geçmeyin').
        from gc_agent.agent.answerer import asked_topics as _asked
        if decision.kind == "confirm_ask" and _asked(text or "") and obs.confirmation != Confirmation.SOFT:
            lang_ = detect_turn_language(lead, mem, obs)
            decision = Decision("say", "answer_then_check", "answer the question, then a light check (no close push)",
                                text={"tr": "Başka merak ettiğiniz bir konu var mı?",
                                      "en": "Is there anything else you'd like to know?"}[lang_],
                                next_stage=mem.stage)
        # Every customer question gets a direct verified answer first (answerer.py, docs/10 finding #1)
        from gc_agent.agent.answerer import ensure_answers
        decision = ensure_answers(decision, text, channel, self.catalog,
                                  detect_turn_language(lead, mem, obs), active)
        if not can_reply and decision.kind != "order":
            self.store.audit(self.ctx.run_id, "reply_deferred", {"strategy": decision.strategy}, lead_id=lead.lead_id)
            if decision.next_stage == "declined":
                mem.stage = "declined"
            elif self.ctx.now:
                mem.next_contact_at = (self.ctx.now + self._post_voice_gap()).isoformat()
            self._save(lead, mem)
            return None

        result = self._execute(lead, mem, decision, channel, call_id, proactive=False, obs=obs,
                               can_reply=can_reply, raw_event=raw_event)
        if mem.stage not in ("won", "declined", "dnc") and self.ctx.now:
            mem.next_contact_at = (self.ctx.now + self._gap(1)).isoformat()
        self._save(lead, mem)
        return result

    def _loop_guard(self, lead: Lead, mem: LeadMemory, d: Decision) -> Decision:
        outbound = sum(1 for m in self.store.conversation(self.ctx.run_id, lead.lead_id) if m.direction == "outbound")
        repeats = mem.strategies[-8:].count(d.strategy)
        if d.strategy not in LOOP_EXEMPT and mem.strategies.count("loop_break_graceful_close") >= 1 and repeats >= 1:
            return Decision("none", "stay_quiet", "already closed once; stay silent (§5.4)", next_stage="declined")
        if d.strategy in LOOP_EXEMPT and outbound < MAX_OUTBOUND_PER_LEAD:
            return d
        if repeats >= 2 or outbound >= MAX_OUTBOUND_PER_LEAD:
            lang = mem.language or lead.language or "tr"
            self.store.audit(self.ctx.run_id, "loop_guard",
                             {"blocked_strategy": d.strategy, "repeats": repeats, "outbound": outbound},
                             lead_id=lead.lead_id)
            text = {
                "tr": "Sizi daha fazla meşgul etmek istemem; karar tamamen sizin. İleride uygun olursa buradan yazmanız yeterli. Teşekkürler!",
                "en": "I don't want to take more of your time; the decision is completely yours. Feel free to reply here anytime. Thank you!",
            }[lang]
            return Decision("say", "loop_break_graceful_close", "prevent repetitive pressure (§6.2, R-42)",
                            text=text, end_conversation=True, next_stage="declined")
        return d

    # ============================================================ proactive
    def _proactive_pass(self) -> None:
        now = self.ctx.now
        if now is None:
            return
        due = [l for l in list(self.leads.values())
               if LeadMemory.of(l).stage not in ("won", "declined", "dnc") and LeadMemory.of(l).due(now)
               and not LeadMemory.of(l).opted_out_once]
        self._parallel(due, lambda lead: self._proactive_one(lead, now))

    def _proactive_one(self, lead: Lead, now: datetime) -> None:
        mem = LeadMemory.of(lead)
        if True:
            hour = self.ctx.local_hour(lead)
            if hour is not None and not (10 <= hour < 19):
                return
            channel = self._pick_channel(lead, mem)
            if channel is None:
                if not lead.consent.allowed_channels():
                    mem.stage = "dnc"  # no consented channel at all
                self._save(lead, mem)
                return
            active = self._fresh_quote(lead, mem, self._active_quote(mem))
            decision = self.brain.decide_proactive(lead, mem, self._sim_day(), active, channel=channel)
            if decision.kind == "none":
                return
            if decision.kind == "stop":
                mem.stage = "declined"
                self._save(lead, mem, crm=True, note=decision.rationale)
                return
            result = self._execute(lead, mem, decision, channel, None, proactive=True)
            # Re-read memory in case a nested voice session completed the sale or opted out
            mem = LeadMemory.of(lead)
            if mem.stage in ("won", "declined", "dnc"):
                self._save(lead, mem)
                return
            if channel == Channel.VOICE and result is not None and not result.sent \
                    and result.error not in (None, "not_answered") and lead.consent.allows(Channel.VOICE):
                # Voice session could not start (e.g. PERSONA_NOT_FOUND on a pre-persona dev run): never
                # leave the lead waiting a day - switch to WhatsApp/e-mail right away; after repeated
                # platform errors stop trying voice in this execution (no wasted calls).
                mem.voice_failed = True
                if result.error in VOICE_PLATFORM_ERRORS:
                    self.voice_platform_errors += 1
                mem.next_contact_at = now.isoformat()
                mem.channel = None
                self._save(lead, mem)
                return
            if result is not None and (result.sent or result.error == "not_answered"):
                mem.proactive_contacts += 1
                if channel != Channel.VOICE:
                    mem.unanswered += 1
                if channel.value not in mem.tried_channels:
                    mem.tried_channels.append(channel.value)
            if mem.preferred_followup and channel == Channel.VOICE:
                # Post-voice WhatsApp follow-up within 2 hours (sc_13)
                mem.next_contact_at = (now + self._post_voice_gap()).isoformat()
            else:
                gap = FOLLOWUP_GAPS_DAYS[min(mem.proactive_contacts, len(FOLLOWUP_GAPS_DAYS) - 1)]
                mem.next_contact_at = (now + self._gap(gap if result and result.sent else 1)).isoformat()
            mem.channel = channel.value
            self._save(lead, mem)

    def _gap(self, days: float) -> timedelta:
        """Follow-up spacing. On a real-time sandbox clock (no clock control) a 'day' of the campaign is
        compressed to GC_REAL_DAY_MINUTES real minutes, otherwise no follow-up would ever happen in a run."""
        if self.api.is_mock:
            return timedelta(days=days)
        import os
        return timedelta(minutes=days * float(os.getenv("GC_REAL_DAY_MINUTES", "20")))

    def _bilingual_receipt(self, lead: Lead, mem: LeadMemory, q: Quote, status: str, lang: str,
                           channel: Channel) -> None:
        """After a sale held in Turkish, send ONE English order summary (diaspora customers often need an
        English copy; the programme is TR/EN). Transactional, sent once, written channel only, consent-gated."""
        if lang != "tr" or mem.bilingual_receipt:
            return
        ch = Channel.EMAIL if lead.consent.allows(Channel.EMAIL) else (
            channel if channel != Channel.VOICE and lead.consent.allows(channel) else
            (Channel.WHATSAPP if lead.consent.allows(Channel.WHATSAPP) else None))
        if ch is None:
            return
        name = self.catalog.tickets[q.ticket_code]["name"]
        camp = " with the EARLY20 early-registration campaign" if q.campaign_code == "EARLY20" else ""
        state = ("pending organizer approval (not yet confirmed)" if status == "pending_approval"
                 else "placed (mock booking)")
        text = (f"Order summary (English copy): {name}, {q.quantity} person(s), total {q.amount:.2f} USD{camp}. "
                f"Status: {state}. Flights, hotel and visa are not included; matchmaking is an application and "
                f"meetings are not guaranteed. You can reply in Turkish or English anytime.")
        try:
            if ch == Channel.EMAIL:
                r = self.gw.send_message(lead, ch, text, proactive=False,
                                         subject="Global Connect 2027 - order summary / sipariş özeti")
            else:
                r = self._send(lead, ch, text, None, proactive=False)
        except Exception as exc:  # noqa: BLE001 - a receipt must never break the sale flow
            self.store.audit(self.ctx.run_id, "receipt.failed", {"error": str(exc)[:200]}, lead_id=lead.lead_id)
            return
        if r is not None and getattr(r, "sent", False):
            mem.bilingual_receipt = True
            mem.save_into(lead)
            self.store.upsert_lead(self.ctx.run_id, lead)

    def _stop_selling_after_opt_out(self, lead: Lead, mem: LeadMemory) -> None:
        """Any opt-out, even for one channel, ends PROACTIVE selling on every channel (user decision,
        backed by 22 real conversations: switching channels after 'bu kanaldan aramayın' reads as pushy).
        Consent for the other channels stays as recorded; the agent simply never initiates again and only
        answers if the customer writes first (stage 'declined' re-engages on a real buying signal)."""
        mem.opted_out_once = True
        if mem.stage == "won":
            return
        mem.stage = "dnc" if not lead.consent.allowed_channels() else "declined"
        mem.next_contact_at = None

    def _post_voice_gap(self) -> timedelta:
        """Post-call WhatsApp follow-up (sc_13). 2 h of campaign time; on a real-time sandbox clock a few
        real minutes so the hand-off actually happens inside the run."""
        if self.api.is_mock:
            return timedelta(hours=2)
        import os
        return timedelta(minutes=float(os.getenv("GC_REAL_POST_VOICE_MINUTES", "5")))

    def _pick_channel(self, lead: Lead, mem: LeadMemory) -> Channel | None:
        allowed = lead.consent.allowed_channels()
        if getattr(mem, "voice_failed", False) or self.voice_platform_errors >= 3:
            allowed = [c for c in allowed if c != Channel.VOICE]
        if not allowed:
            return None
        if mem.preferred_followup:
            pref = Channel(mem.preferred_followup)
            mem.preferred_followup = None
            if pref in allowed:
                return pref
        # Avoid starting a second cold voice call if we already had a voice call; switch to WA/Email (sc_04, sc_13)
        if mem.voice_calls_done > 0:
            non_voice = [c for c in allowed if c != Channel.VOICE]
            if non_voice:
                untried_nv = [c for c in non_voice if c.value not in mem.tried_channels]
                return untried_nv[0] if untried_nv else non_voice[mem.proactive_contacts % len(non_voice)]
        if mem.channel and Channel(mem.channel) in allowed and mem.unanswered < 2 and mem.channel != "voice":
            return Channel(mem.channel)
        untried = [c for c in allowed if c.value not in mem.tried_channels]
        if untried:
            if lead.preferred_channel in untried:
                return lead.preferred_channel
            return untried[0]
        return allowed[mem.proactive_contacts % len(allowed)]

    def _sim_day(self) -> int:
        return int((self.ctx.now - self._start_time).total_seconds() // 86400) if self.ctx.now else 0

    # ============================================================== execute
    def _execute(self, lead: Lead, mem: LeadMemory, d: Decision, channel: Channel, call_id: str | None,
                 proactive: bool, obs: Observation | None = None, can_reply: bool = True,
                 raw_event: Any = None) -> SendResult | None:
        self.store.audit(
            self.ctx.run_id, "decision",
            {"kind": d.kind, "strategy": d.strategy, "pricing_mode": d.pricing_mode,
             "rationale": d.rationale, "brain": self.brain.name, "stage_before": mem.stage,
             "buyer_style": d.meta.get("buyer_style"), "card_ids": d.meta.get("card_ids", []),
             "rehearsal": d.meta.get("rehearsal"), "price_analysis": d.meta.get("price_analysis"),
             "card_titles": d.meta.get("card_titles", [])[:3], "llm_backend": d.meta.get("llm_backend"),
             "channel": channel.value},
            lead_id=lead.lead_id,
        )
        mem.strategies.append(d.strategy)
        lang = detect_turn_language(lead, mem, obs)
        text: str | None = None
        crm_note: str | None = None

        if d.meta.get("human_handoff"):
            self.gw.request_human_handoff(lead, f"Customer requested human follow-up on {channel.value}")

        if d.kind in ("none", "stop"):
            if d.next_stage:
                mem.stage = d.next_stage
            return None

        if d.kind == "order":
            confirmed = self._active_quote(mem)
            q = self._fresh_quote(lead, mem, confirmed)
            if q is None or confirmed is None or q.quote_id != confirmed.quote_id:
                if q is not None:
                    mem.active_quote_id = q.quote_id
                d = Decision("confirm_ask", "confirm_explicitly", "quote expired & renewed; re-confirm (R-11)")
            else:
                conf = ConfirmationRecord(q.quote_id, obs.text if obs else "",
                                          obs.confirmation if obs else Confirmation.NONE, self.ctx.now)
                out = self.gw.place_order_detailed(lead, q, conf, raw_source=raw_event)
                if out.ok and out.order is not None:
                    self.stats.orders += 1
                    mem.stage = "won"
                    name = self.catalog.tickets[q.ticket_code]["name"]
                    if out.status == "pending_approval":
                        self.stats.pending_approval_orders += 1
                        text = {
                            "tr": f"Teşekkürler! {name} ({q.amount:.2f} USD) talebiniz ve uygunluk başvurunuz iletildi; "
                                  "siparişiniz şu an organizatör onayı bekliyor, henüz onaylanmış değildir.",
                            "en": f"Thank you! Your {name} ({q.amount:.2f} USD) booking and eligibility request have been "
                                  "submitted; your order is pending organizer approval and is not yet confirmed.",
                        }[lang]
                        crm_note = f"Order {out.order.order_id} pending_approval"
                    else:
                        mm_note_tr, mm_note_en = "", ""
                        wanted_mm = ("investor_match" in mem.objections or _crm_objection_code(lead) == "investor_match"
                                     or "investors" in mem.goals or "dealflow" in mem.goals)
                        if wanted_mm and q.ticket_code in ("pass_founder", "pass_investor"):
                            if self.gw.request_matchmaking(lead, note=f"Requested after {q.ticket_code} order"):
                                mm_note_tr = " Matchmaking başvurunuz da iletildi (görüşme garanti değildir)."
                                mm_note_en = " Your matchmaking request was also submitted (meetings are not guaranteed)."
                        text = {
                            "tr": f"Teşekkürler! {name} ({q.amount:.2f} USD) siparişiniz oluşturuldu.{mm_note_tr} İstanbul'da görüşmek üzere!",
                            "en": f"Thank you! Your {name} ({q.amount:.2f} USD) order has been placed.{mm_note_en} See you in Istanbul!",
                        }[lang]
                        crm_note = f"Order {out.order.order_id} confirmed_mock"
                    self._save(lead, mem, crm=True, note=crm_note)
                    if not lead.consent.allows(channel) or not can_reply:
                        self._bilingual_receipt(lead, mem, q, out.status, lang, channel)
                        return None
                    res = self._send(lead, channel, text, call_id, proactive=False, end_call=True)
                    self._bilingual_receipt(lead, mem, q, out.status, lang, channel)
                    return res

                if out.status == "sold_out":
                    self.catalog.tickets[q.ticket_code]["sold_out"] = True
                    mem.active_quote_id = None
                    name = self.catalog.tickets[q.ticket_code]["name"]
                    text = {
                        "tr": f"Üzgünüm, {name} kontenjanı az önce doldu. Kontenjan açılırsa size haber vermemi ister misiniz?",
                        "en": f"I'm sorry, {name} just sold out. Would you like me to notify you if seats open up?",
                    }[lang]
                    d = Decision("say", "sold_out_recovery", "tier sold out on hold; recover honestly (sc_06)",
                                 text=text, end_conversation=True, next_stage="declined")
                elif out.status == "needs_reconfirm" and out.fresh_quote is not None:
                    mem.active_quote_id = out.fresh_quote.quote_id
                    d = Decision("confirm_ask", "confirm_explicitly", "hold/quote expired; ask confirmation on fresh quote")
                elif out.status == "uncertain":
                    text = {
                        "tr": "Talebinizi ilettim ancak sunucu yanıtı henüz doğrulanmadı; durumu kontrol edip net bilgi paylaşacağım.",
                        "en": "I submitted your request, though the server response is not yet verified; I will check and update you shortly.",
                    }[lang]
                    d = Decision("say", "order_status_uncertain", "never claim confirmed when uncertain (Track C)",
                                 text=text, next_stage="confirming")
                else:
                    d = Decision("confirm_ask", "confirm_explicitly", "missing recorded approval; ask explicitly")

        if d.kind == "offer":
            bar = getattr(self.brain, "budget_anchor_ratio", getattr(getattr(self.brain, "base", None), "budget_anchor_ratio", 0.80))
            q = self.gw.get_smart_quote(lead, d.ticket, d.quantity, pricing_mode=d.pricing_mode, budget_anchor_ratio=bar)
            if q is None:
                if self.gw.last_quote_error == "TIER_SOLD_OUT" and d.ticket in self.catalog.tickets:
                    self.catalog.tickets[d.ticket]["sold_out"] = True
                    name = self.catalog.tickets[d.ticket]["name"]
                    text = {
                        "tr": f"Üzgünüm, {name} kontenjanı şu an dolu görünüyor. Kontenjan açılırsa bilgi vermemi ister misiniz?",
                        "en": f"I'm sorry, {name} is currently sold out. Would you like me to follow up if seats become available?",
                    }[lang]
                    mem.stage = "declined"
                else:
                    mem.stage = "declined"
                    return None
            else:
                mem.active_quote_id = q.quote_id
                crm_note = f"Quote {q.quote_id} ({q.ticket_code}, {q.amount:.2f} USD)"
                text = d.compose(q)
        elif d.kind in ("offer_existing", "confirm_ask"):
            q = self._fresh_quote(lead, mem, self._active_quote(mem))
            if q is None:
                text = d.text
            else:
                if d.kind == "confirm_ask" and d.compose is None:
                    text = self.brain._confirm_text(q, lang)
                else:
                    text = d.compose(q) if d.compose else d.text
                if d.kind == "confirm_ask":
                    mem.asked_confirmation_for = q.quote_id
                    if obs is not None and text:
                        from gc_agent.agent.answerer import _fit, answers_for
                        extra = answers_for(obs.text, text, self.catalog, q, lang)
                        if extra:
                            lead_in = "Sorunuzu net yanıtlayayım: " if lang == "tr" else "To answer your question directly: "
                            text = _fit(lead_in + " ".join(extra), text, channel, lang)
        else:
            text = d.text

        if d.next_stage:
            mem.stage = d.next_stage
        if not text:
            return None
        mem.recent_turns = (mem.recent_turns + [f"[{channel.value}|agent] {text[:240]}"])[-6:]
        mem.save_into(lead)
        result = self._send(lead, channel, text, call_id, proactive=proactive, end_call=d.end_conversation)
        mem.__dict__.update(LeadMemory.of(lead).__dict__)
        if crm_note:
            self._save(lead, mem, crm=True, note=crm_note)
        return result

    def _send(self, lead: Lead, channel: Channel, text: str, call_id: str | None, *, proactive: bool,
              end_call: bool = False) -> SendResult:
        if channel == Channel.VOICE:
            if call_id:
                res = self.gw.call_turn(lead, call_id, text)
            else:
                res = self.gw.start_call(lead, text, adapt=lambda g: self._adapt_opening(lead, g, text))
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
            self.gw.end_call(lead, call_id, disposition="completed")
            res.call_open = False
        return res

    def _adapt_opening(self, lead: Lead, greeting: str, opening: str) -> str:
        """Answer the question the customer asked in the pickup greeting first, then the planned opening."""
        from gc_agent.agent.answerer import _fit, answers_for
        mem = LeadMemory.of(lead)
        mem.recent_turns = (mem.recent_turns + [f"[voice|customer] {greeting[:240]}"])[-6:]
        mem.save_into(lead)
        lang = detect_turn_language(lead, mem, None)
        extra = answers_for(greeting, opening, self.catalog, self._active_quote(mem), lang)
        if not extra:
            return opening
        lead_in = "Hemen yanıtlayayım: " if lang == "tr" else "Let me answer that right away: "
        return _fit(lead_in + " ".join(extra), opening, Channel.VOICE, lang)

    def _voice_conversation(self, lead: Lead, opened: SendResult) -> None:
        """Drive a live AI-to-AI voice session turn by turn and hand off to WhatsApp if unfinished (sc_13)."""
        call_id, reply, open_ = opened.call_id, opened.reply, opened.call_open
        turns = 0
        while open_ and reply and turns < MAX_VOICE_TURNS:
            turns += 1
            self.stats.inbound += 1
            res = self.handle_inbound(lead, Channel.VOICE, reply, call_id=call_id)
            if res is None or not res.sent:
                reply = None
                break
            reply, open_ = res.reply, res.call_open
        if reply:
            # Final customer turn (either customer hung up or we hit MAX_VOICE_TURNS cap): MUST be processed!
            self.stats.inbound += 1
            self.handle_inbound(lead, Channel.VOICE, reply, call_id=None, can_reply=False)

        mem = LeadMemory.of(lead)
        mem.voice_calls_done += 1
        disp = ("completed" if mem.stage == "won"
                else "not_interested" if mem.stage in ("declined", "dnc")
                else "follow_up_requested")
        if call_id:
            self.gw.end_call(lead, call_id, disposition=disp,
                             summary=f"Call finished at stage={mem.stage}, goals={mem.goals}")
        if mem.stage not in ("won", "declined", "dnc") and not mem.preferred_followup \
                and lead.consent.allows(Channel.WHATSAPP):
            mem.preferred_followup = Channel.WHATSAPP.value
        mem.save_into(lead)
        self.store.upsert_lead(self.ctx.run_id, lead)
