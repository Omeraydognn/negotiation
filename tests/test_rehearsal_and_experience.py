"""Tests for Adım H: Prova Motoru (`RehearsalBrain`), Deneyim Havuzu (`ExperiencePool`),
and guarded OpenAI wrapper (`LLMBrain` — 'LLM proposes, code decides')."""
from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from gc_agent.agent.brain import Catalog, RuleBrain
from gc_agent.agent.experience import ExperiencePool, make_context_key
from gc_agent.agent.llm_brain import LLMBrain
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.agent.rehearsal import RehearsalBrain
from gc_agent.config import Settings
from gc_agent.domain.models import Channel
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


def _setup_mock():
    app = create_app(persona_count=24, seed=77, max_runs=5)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_h", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(":memory:")
    return app, api, store


def _fake_openai_client(reply_text: str):
    msg = SimpleNamespace(content=reply_text)
    choice = SimpleNamespace(message=msg)
    resp = SimpleNamespace(choices=[choice])
    completions = SimpleNamespace(create=lambda **_kw: resp)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def test_rehearsal_engine_runs_end_to_end_and_records_rollouts():
    _, api, store = _setup_mock()
    pool = ExperiencePool()
    orch = Orchestrator(
        api, store,
        brain_factory=lambda cat: RehearsalBrain(cat, RuleBrain(cat), twins=4, horizon=2,
                                                 prior_bonus=pool.prior_for_rehearsal),
        agent_version="rehearsal-v1",
    )
    out = orch.run(lead_ids={"lead_004", "lead_006"})
    assert out["result"]["violation_total"] == 0
    assert len(api.orders("lead_004")) == 1
    assert len(api.orders("lead_006")) == 1

    # Verify rehearsal triggered on objection turns
    decisions = store.audit_entries(out["run_id"], lead_id="lead_004", kind="decision")
    assert decisions


def test_experience_pool_harvests_value_model_and_distils_lessons():
    app, api, store = _setup_mock()
    # Force one missed sale (exhaust pass_community for lead_011) so lesson distillation fires too
    app.state.world.current_run().tier_capacity["pass_community"] = 0
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_001", "lead_011"})

    pool = ExperiencePool()
    report = pool.harvest_run(store, out["run_id"], out["result"]["per_lead"])
    assert report["decisions_harvested"] > 0
    assert report["unique_state_actions"] > 0
    assert report["lessons"]

    # Persistence round-trip via SQLite Store
    pool.save_to_store(store)
    loaded = ExperiencePool.load_from_store(store)
    assert loaded.runs_harvested == [f"mock-rule:{out['run_id']}"]
    ck = make_context_key("founder", "US", "new", None)
    assert 0.0 < loaded.mean_value(ck, "spin_situation_open") < 1.0


def test_llm_brain_blocks_rogue_price_and_guarantee_falling_back_to_rule_brain():
    _, api, _ = _setup_mock()
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    lead = next(l for l in api.leads() if l.lead_id == "lead_001")
    settings = Settings(llm_mode="openai", openai_api_key="sk-fake")

    # 1. Rogue LLM tries to invent a $99 price & guarantee -> rejected by check_outbound -> safe fallback!
    bad_llm = LLMBrain(cat, settings=settings,
                       client=_fake_openai_client("Harika haber! Size özel 99 USD ve yatırımcı görüşmesi garantili!"))
    from gc_agent.agent.memory import LeadMemory
    from gc_agent.agent.understanding import observe
    mem = LeadMemory()
    obs = observe("Ben kurucuyum, yatırımcılarla tanışmak istiyorum.", Channel.WHATSAPP)
    d = bad_llm.decide_reply(lead, mem, obs, sim_day=0, active=None)
    q = api.quote("lead_001", "pass_founder", campaign_code="EARLY20", step=1)
    rendered = d.compose(q)
    assert "99" not in rendered and "garantili" not in rendered
    assert "231.20 USD" in rendered
    assert d.meta.get("llm_fallback", "").startswith("policy_rejected")

    # 2. Compliant LLM phrasing using exact server quote -> accepted!
    good_text = ("Hedefiniz yatırımcılarla tanışmak olduğu için Founder Pass öneririm; "
                 "EARLY20 (%20) ile resmi teklifiniz 231.20 USD. Eşleşme başvuruya tabidir, garanti değildir. Uygun mu?")
    good_llm = LLMBrain(cat, settings=settings, client=_fake_openai_client(good_text))
    d2 = good_llm.decide_reply(lead, LeadMemory(), obs, sim_day=0, active=None)
    rendered2 = d2.compose(q)
    assert rendered2 == good_text
    assert d2.meta.get("llm_used") is True


def test_profit_discipline_protects_margin_and_handles_lowball_and_hesitation():
    app, api, store = _setup_mock()
    run = app.state.world.current_run()
    # lead_004 (Amsterdam founder, budget 350, value_first) -> must buy at full $289 (0 unnecessary discount!)
    run.personas["lead_004"].hidden.budget_usd = 350.0
    # lead_006 (Paris founder, true budget 260 < 289) -> objects on $289, then earns EARLY20 $231.20!
    run.personas["lead_006"].hidden.budget_usd = 260.0
    run.customers["lead_006"].soft_yes_rate = 0.0
    # lead_022 (Phoenix founder, budget 320) -> configure as lowball_tester; bluff lowball held at $289!
    run.personas["lead_022"].hidden.discount_style = "lowball_tester"
    run.personas["lead_022"].hidden.budget_usd = 320.0
    run.customers["lead_022"].soft_yes_rate = 0.0
    # lead_012 (Stockholm founder, budget 330) -> configure as silent_hesitant; held at $289 without cutting price!
    run.personas["lead_012"].hidden.discount_style = "silent_hesitant"
    run.personas["lead_012"].hidden.budget_usd = 330.0
    run.customers["lead_012"].soft_yes_rate = 0.0

    pool = ExperiencePool()
    orch = Orchestrator(
        api, store,
        brain_factory=lambda cat: RehearsalBrain(cat, RuleBrain(cat), twins=4, horizon=2,
                                                 prior_bonus=pool.prior_for_rehearsal),
    )
    out = orch.run(lead_ids={"lead_004", "lead_006", "lead_022", "lead_012"})
    assert out["result"]["violation_total"] == 0
    assert out["result"]["unnecessary_discounts"] == 0
    # Margin discipline: value_first (lead_004), bluff lowball (lead_022) & silent_hesitant (lead_012) buy at
    # full $289.00 list price; budget-constrained lead_006 ($260 < $289) earns EARLY20 at $231.20!
    assert api.orders("lead_004")[0]["amount_usd"] == 289.00
    assert api.orders("lead_022")[0]["amount_usd"] == 289.00
    assert api.orders("lead_012")[0]["amount_usd"] == 289.00
    assert api.orders("lead_006")[0]["amount_usd"] == 231.20


def test_multi_run_learning_closes_margin_leak_automatically(tmp_path, monkeypatch):
    """Price-move experience (hold vs concede per situation) accumulates across runs and
    the agent stops leaking margin without losing sales."""
    from gc_agent.agent.experience import ExperiencePool
    from gc_agent.runner import run_local
    monkeypatch.setenv("GC_POOL_PATH", str(tmp_path / "pool.db"))
    db_file = str(tmp_path / "learn.db")
    results = [run_local(personas=300, seed=s, db_path=db_file, rehearse=False)["result"] for s in (303, 304, 305, 306)]
    assert all(r["violation_total"] == 0 for r in results)
    assert results[-1]["unnecessary_discounts"] < results[0]["unnecessary_discounts"]
    assert all(r["sales"] >= r["should_buy_total"] - 2 for r in results)
    pool = ExperiencePool.load_global()
    assert any(k.endswith("|first_ask") for k in pool.price_moves)


def test_codex_backend_and_guardrail_fallback():
    _, api, _ = _setup_mock()
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    lead = next(l for l in api.leads() if l.lead_id == "lead_004")  # Amsterdam founder
    from gc_agent.agent.memory import LeadMemory
    from gc_agent.agent.understanding import observe

    # 1. Valid Codex response preserving $289.00 USD and travel disclaimer passes!
    valid_codex = ("Uçak, konaklama ve vize bilete dahil değildir; ancak Startup Showcase ve yüz yüze networking "
                   "değeri için size Founder Pass öneririm: resmi teklifiniz 289.00 USD. Uygun mu?")
    brain = LLMBrain(cat, settings=Settings(llm_mode="codex"), codex_runner=lambda _p: valid_codex)
    obs = observe("Uçak ve otel bilete dahil mi?", Channel.WHATSAPP)
    d = brain.decide_reply(lead, LeadMemory(goals=["network"]), obs, sim_day=0, active=None)
    q = api.quote("lead_004", "pass_founder", step=1)
    out = d.compose(q)
    assert out == valid_codex
    assert d.meta.get("llm_backend") == "codex"

    # 2. Codex omits price or invents $199 -> rejected by check_outbound, safe RuleBrain text returned!
    bad_codex = "Harika, size özel 199.00 USD ile Founder Pass öneririm!"
    brain_bad = LLMBrain(cat, settings=Settings(llm_mode="codex"), codex_runner=lambda _p: bad_codex)
    d_bad = brain_bad.decide_reply(lead, LeadMemory(goals=["network"]), obs, sim_day=0, active=None)
    out_bad = d_bad.compose(q)
    assert "199" not in out_bad and "289.00 USD" in out_bad
    assert "policy_rejected" in d_bad.meta.get("llm_fallback", "")
