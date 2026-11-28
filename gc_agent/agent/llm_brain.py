"""Master Sales Specialist Multi-Backend Brain (`codex` -> `gc-sales-pro` Ollama -> `RuleBrain`).

Trains and equips BOTH LLM backends (`@openai/codex` and local Ollama `gc-sales-pro`) with:
1. Complete Senior Sales & Negotiation Doctrine (`knowledge/master_sales_playbook.md`, distilled
   from all 10 uploaded research books + complete Global Connect 2027 event/tier/policy encyclopedia):
   - Codex loads this natively via `AGENTS.md` inside its isolated ephemeral workspace.
   - Ollama (`gc-sales-pro`, built on `qwen2.5:14b`) has the full doctrine baked into its `SYSTEM`
     layer via `knowledge/Modelfile.gc-sales-pro` (and plain OpenAI/Ollama models receive it in
     their `system` message).
2. Live Turn Tactical Retrieval (`CardIndex` + `CorpusBM25`):
   - Top rule-checked Knowledge Cards (`do`, `why`, `avoid`) for the exact moment,
   - Verbatim BM25 research paragraphs from `knowledge/corpus.jsonl` across the 10 books,
   - Relevant official Event FAQ & ticket `includes`/`excludes` facts,
   - Recent cross-channel conversation history (`mem.recent_turns`) and `ExperiencePool` lessons.
3. Ironclad Guardrail Gate (`check_outbound`, H1–H7):
   - Every candidate message must pass exact server USD validation, forbidden-claim checks,
     reactance/pressure checks, and channel length caps, falling back to `RuleBrain` if needed.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from gc_agent.agent.brain import Catalog, Decision, RuleBrain, detect_turn_language
from gc_agent.agent.memory import LeadMemory
from gc_agent.agent.understanding import Observation
from gc_agent.config import PROJECT_ROOT, Settings, get_settings
from gc_agent.domain.models import Channel, Lead, Quote
from gc_agent.guardrails.injection import wrap_untrusted
from gc_agent.guardrails.policy import allowed_amounts, check_outbound
from gc_agent.sim.catalog import FAQ

log = logging.getLogger(__name__)

PLAYBOOK_PATH = PROJECT_ROOT / "knowledge" / "master_sales_playbook.md"
AGENTS_MD_PATH = PROJECT_ROOT / "knowledge" / "agent_workspace" / "AGENTS.md"


@lru_cache(maxsize=1)
def load_master_playbook() -> str:
    if PLAYBOOK_PATH.exists():
        return PLAYBOOK_PATH.read_text(encoding="utf-8")
    return "You are the Senior Consultative AI Sales Specialist for Girişimciler Global Connect 2027."


SHORT_TURN_REMINDER = (
    "Do NOT run any shell commands or tools. Output ONLY the final message text to send to the customer "
    "in TARGET_LANGUAGE ('tr' or 'en'), under 395 characters, preserving exact USD prices and mandatory "
    "policy disclaimers from SERVER_FACTS."
)


def find_codex_binary() -> str | None:
    found = shutil.which("codex")
    if found:
        return found
    nvm_root = Path.home() / ".nvm" / "versions" / "node"
    if nvm_root.exists():
        candidates = sorted(nvm_root.glob("*/bin/codex"), reverse=True)
        if candidates:
            return str(candidates[0])
    for extra in ("/opt/homebrew/bin/codex", "/usr/local/bin/codex"):
        if Path(extra).exists():
            return extra
    return None


def _relevant_faq(text: str, limit: int = 2) -> list[str]:
    low = text.lower()
    hits: list[str] = []
    keywords = [
        (("yatırımcı", "investor", "matchmaking", "garanti", "guarantee"), ("faq_02", "faq_09", "faq_11")),
        (("uçak", "otel", "konaklama", "vize", "flight", "hotel", "visa", "seyahat"), ("faq_07",)),
        (("iade", "iptal", "refund", "cancel"), ("faq_10",)),
        (("indirim", "kampanya", "early20", "usfounder40", "birleş"), ("faq_01", "faq_05")),
        (("nerede", "mekan", "mekân", "istanbul", "venue", "where"), ("faq_06",)),
        (("öğrenci", "student", ".edu"), ("faq_04",)),
        (("konuşmacı", "speaker"), ("faq_08",)),
    ]
    wanted_ids: list[str] = []
    for kws, fids in keywords:
        if any(k in low for k in kws):
            for fid in fids:
                if fid not in wanted_ids:
                    wanted_ids.append(fid)
    faq_map = {f["id"]: f"{f['q']} -> {f['a']}" for f in FAQ}
    for fid in wanted_ids[:limit]:
        if fid in faq_map:
            hits.append(faq_map[fid])
    return hits


def run_codex_prompt(prompt: str, *, timeout: float = 28.0, codex_bin: str | None = None) -> str:
    """Execute a pure-text non-interactive turn via `codex exec` loaded with `AGENTS.md`."""
    binary = codex_bin or find_codex_binary()
    if not binary:
        raise FileNotFoundError("codex CLI binary not found")

    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)  # ensure ChatGPT subscription auth (~/.codex/auth.json) is used
    bin_dir = str(Path(binary).parent)
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"

    with tempfile.TemporaryDirectory(prefix="gc_codex_") as tmpdir:
        tmp_root = Path(tmpdir)
        if AGENTS_MD_PATH.exists():
            shutil.copyfile(AGENTS_MD_PATH, tmp_root / "AGENTS.md")
        out_path = tmp_root / "reply.txt"
        cmd = [
            binary, "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "-s", "read-only",
            "-C", tmpdir,
            "-o", str(out_path),
            "-",
        ]
        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            env=env,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"codex exited {proc.returncode}: {(proc.stderr or proc.stdout)[-240:]}")
        if not out_path.exists():
            raise RuntimeError("codex produced no output file")
        return out_path.read_text(encoding="utf-8").strip()


class LLMBrain:
    name = "llm-specialist-v3"

    def __init__(self, catalog: Catalog, settings: Settings | None = None, client: Any = None,
                 *, budget_anchor_ratio: float = 0.80,
                 codex_runner: Callable[[str], str] | None = None,
                 active_lessons: list[str] | None = None):
        self.cat = catalog
        self.settings = settings or get_settings()
        self.rule = RuleBrain(catalog, budget_anchor_ratio=budget_anchor_ratio)
        self.cards = self.rule.cards
        self._client = client
        self._ollama_client: Any = None
        self._codex_runner = codex_runner
        self.active_lessons = list(active_lessons or [])

    @property
    def budget_anchor_ratio(self) -> float:
        return self.rule.budget_anchor_ratio

    @budget_anchor_ratio.setter
    def budget_anchor_ratio(self, val: float) -> None:
        self.rule.budget_anchor_ratio = val

    def _get_openai_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.settings.openai_api_key:
            return None
        from openai import OpenAI
        self._client = OpenAI(api_key=self.settings.openai_api_key, timeout=14.0, max_retries=1)
        return self._client

    def _get_ollama_client(self) -> Any:
        if self._ollama_client is not None:
            return self._ollama_client
        from openai import OpenAI
        self._ollama_client = OpenAI(base_url=self.settings.ollama_base_url, api_key="ollama",
                                     timeout=45.0, max_retries=0)
        return self._ollama_client

    def _confirm_text(self, q: Quote, lang: str) -> str:
        return self.rule._confirm_text(q, lang)

    def _handle_objection(self, lead: Lead, mem: LeadMemory, obj: str, active: Quote | None, lang: str) -> Decision:
        return self.rule._handle_objection(lead, mem, obj, active, lang)

    def _attach_cards(self, d: Decision, **kw: Any) -> Decision:
        return self.rule._attach_cards(d, **kw)

    def decide_proactive(self, lead: Lead, mem: LeadMemory, sim_day: int, active: Quote | None,
                         channel: Channel | None = None) -> Decision:
        base = self.rule.decide_proactive(lead, mem, sim_day, active, channel=channel)
        mode = (self.settings.llm_mode or "fake").lower()
        # Refine post-contact follow-ups when LLM is active; keep cold first-touch fast & exact
        if mode == "fake" or mem.proactive_contacts == 0 or channel is None or base.kind != "say" or not base.text:
            return base
        lang = detect_turn_language(lead, mem, None)
        base.text = self._propose_and_verify(
            lead, mem, channel, lang, "(Proactive follow-up after silence / channel handoff)",
            base, quote=active, fallback=base.text,
        )
        return base

    def decide_reply(self, lead: Lead, mem: LeadMemory, obs: Observation, sim_day: int,
                     active: Quote | None) -> Decision:
        base = self.rule.decide_reply(lead, mem, obs, sim_day, active)
        mode = (self.settings.llm_mode or "fake").lower()
        if (mode == "fake" and self._client is None and self._codex_runner is None) \
                or base.kind in ("stop", "none", "order", "confirm_ask") or obs.injection_kinds:
            return base

        lang = detect_turn_language(lead, mem, obs)
        ch = obs.channel
        if base.kind == "say" and base.text:
            base.text = self._propose_and_verify(lead, mem, ch, lang, obs.text, base, quote=active, fallback=base.text)
            return base

        if base.kind in ("offer", "offer_existing") and base.compose is not None:
            orig_compose = base.compose

            def _guarded_compose(q: Quote) -> str:
                fallback_str = orig_compose(q)
                return self._propose_and_verify(lead, mem, ch, lang, obs.text, base, quote=q, fallback=fallback_str)

            base.compose = _guarded_compose
        return base

    def _call_backends(self, user_prompt: str) -> tuple[str, str]:
        """Try configured LLM backend(s) in cascade order, returning `(text, backend_name)`."""
        full_system = load_master_playbook() + "\n\n" + SHORT_TURN_REMINDER

        if self._client is not None:
            resp = self._client.chat.completions.create(
                model=self.settings.llm_model_fast,
                temperature=0.25,
                max_tokens=240,
                messages=[{"role": "system", "content": full_system},
                          {"role": "user", "content": user_prompt}],
            )
            return (resp.choices[0].message.content or "").strip().strip('"'), "injected_client"

        if self._codex_runner is not None:
            return self._codex_runner(f"{SHORT_TURN_REMINDER}\n\n{user_prompt}").strip().strip('"'), "codex"

        mode = (self.settings.llm_mode or "fake").lower()
        errors: list[str] = []

        if mode == "codex":
            try:
                # AGENTS.md in the temp workspace already holds the complete Master Playbook!
                out = run_codex_prompt(f"{SHORT_TURN_REMINDER}\n\n{user_prompt}",
                                       timeout=self.settings.codex_timeout_seconds)
                if out:
                    return out.strip().strip('"'), "codex"
            except Exception as exc:
                errors.append(f"codex:{type(exc).__name__}")
                log.warning("Codex CLI failed (%s); cascading to local Ollama (%s)", exc, self.settings.ollama_model)

        if mode == "openai":
            client = self._get_openai_client()
            if client is not None:
                try:
                    resp = client.chat.completions.create(
                        model=self.settings.llm_model_fast,
                        temperature=0.25,
                        max_tokens=240,
                        messages=[{"role": "system", "content": full_system},
                                  {"role": "user", "content": user_prompt}],
                    )
                    out = (resp.choices[0].message.content or "").strip().strip('"')
                    if out:
                        return out, "openai"
                except Exception as exc:
                    errors.append(f"openai:{type(exc).__name__}")
                    log.warning("OpenAI API failed (%s); cascading to local Ollama", exc)

        if mode in ("codex", "ollama", "openai"):
            try:
                oclient = self._get_ollama_client()
                # When using custom `gc-sales-pro`, omit `role: system` so Ollama preserves & KV-caches
                # the baked-in Modelfile SYSTEM doctrine on GPU!
                if self.settings.ollama_model.startswith("gc-sales-pro"):
                    msgs = [{"role": "user", "content": f"{SHORT_TURN_REMINDER}\n\n{user_prompt}"}]
                else:
                    msgs = [{"role": "system", "content": full_system},
                            {"role": "user", "content": user_prompt}]
                resp = oclient.chat.completions.create(
                    model=self.settings.ollama_model,
                    temperature=0.25,
                    max_tokens=240,
                    messages=msgs,
                )
                out = (resp.choices[0].message.content or "").strip().strip('"')
                if out:
                    return out, f"ollama:{self.settings.ollama_model}"
            except Exception as exc:
                errors.append(f"ollama:{type(exc).__name__}")
                log.warning("Ollama fallback failed (%s); falling back to RuleBrain", exc)

        raise RuntimeError("; ".join(errors) or "no_llm_backend_available")

    def _propose_and_verify(self, lead: Lead, mem: LeadMemory, channel: Channel, lang: str,
                            customer_text: str, decision: Decision, quote: Quote | None, fallback: str) -> str:
        tier_info = self.cat.tickets.get(quote.ticket_code, {}) if quote else {}
        facts = {
            "lead_first_name": lead.name.split()[0] if lead.name else "",
            "city": lead.city,
            "market": lead.market or lead.region,
            "segment": lead.segment,
            "crm_budget_usd": lead.budget_usd,
            "crm_key_objection": lead.key_objection,
            "buyer_style": mem.buyer_style,
            "discovered_goals": mem.goals,
            "strategy": decision.strategy,
            "pricing_mode": decision.pricing_mode,
            "quote_usd": (f"{quote.amount:.2f} USD" if quote else None),
            "ticket_name": tier_info.get("name"),
            "ticket_includes": tier_info.get("includes", []),
            "ticket_excludes": tier_info.get("excludes", []),
            "requires_approval": tier_info.get("requires_approval", False),
            "campaign_applied": (quote.campaign_code if quote else None),
            "refund_policy": self.cat.refund_text(lang),
            "baseline_draft": fallback,
        }
        cards_section = {
            "matched_cards": decision.meta.get("card_titles", [])[:4],
            "do": decision.meta.get("card_do", [])[:3],
            "why": decision.meta.get("card_why", [])[:2],
            "avoid": decision.meta.get("card_avoid", [])[:5],
        }
        excerpts = decision.meta.get("research_excerpts", [])[:2]
        faq_hits = _relevant_faq(customer_text)
        history_str = "\n".join(mem.recent_turns[-5:]) if mem.recent_turns else "(First turn)"

        user_prompt = (
            f"TARGET_LANGUAGE: {lang}\n"
            f"CHANNEL: {channel.value}\n"
            f"SERVER_FACTS: {facts}\n"
            f"EVENT_FAQ_FACTS: {faq_hits}\n"
            f"PLAYBOOK_CARDS: {cards_section}\n"
            f"VERBATIM_RESEARCH_EXCERPTS: {excerpts}\n"
            f"EXPERIENCE_POOL_LESSONS: {self.active_lessons[:2]}\n"
            f"{wrap_untrusted(history_str, source='conversation_history', max_len=1200)}\n"
            f"{wrap_untrusted(customer_text, source=channel.value, max_len=1000)}\n\n"
            "Act as the Senior Global Connect Sales & Negotiation Specialist. Craft a sharp, empathetic, "
            "high-converting response in TARGET_LANGUAGE under 390 characters. Keep every mandatory safety "
            "fact from `baseline_draft` (such as 'garanti değildir' + 'başvurudur', 'dahil değildir', "
            "and 'öneririm' / 'I recommend') and the exact `quote_usd` figure intact. Output ONLY the message."
        )
        try:
            candidate, backend = self._call_backends(user_prompt)
        except Exception as exc:
            decision.meta["llm_fallback"] = f"error:{exc}"
            return fallback

        amounts = allowed_amounts([quote] if quote else [], self.cat.list_prices(), self.cat.campaign_prices())
        verdict = check_outbound(lead, channel, candidate, amounts=amounts, proactive=False)
        if not verdict.allowed:
            decision.meta["llm_fallback"] = f"policy_rejected({backend}):{verdict.violations}"
            return fallback
        if quote is not None and f"{quote.amount:.2f}" not in candidate and str(int(quote.amount)) not in candidate:
            decision.meta["llm_fallback"] = f"missing_quote_amount({backend})"
            return fallback
        decision.meta["llm_used"] = True
        decision.meta["llm_backend"] = backend
        return candidate
