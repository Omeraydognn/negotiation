"""Hardening for live-LLM customers and scale (router, understanding merge, idempotency, planner)."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from gc_agent.agent.brain import Catalog, RuleBrain
from gc_agent.agent.experience import ExperiencePool
from gc_agent.agent.llm_router import LLMRouter, parse_json_object
from gc_agent.agent.llm_understanding import LLMUnderstanding, merge
from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.agent.planner import PreflightPlanner
from gc_agent.agent.understanding import observe
from gc_agent.domain.models import Channel
from gc_agent.guardrails.intents import Confirmation, classify_confirmation
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


def _router(reply_fn, name="fake"):
    return LLMRouter(backends=[(name, lambda s, u, m, t: reply_fn(u), 2)])


# ---------------------------------------------------------------- router
def test_router_circuit_breaker_skips_dead_backend_fast():
    calls = {"dead": 0}

    def dead(s, u, m, t):
        calls["dead"] += 1
        raise TimeoutError("slow")

    r = LLMRouter(backends=[("dead", dead, 1), ("ok", lambda s, u, m, t: "fine", 1)])
    for i in range(6):
        text, backend = r.complete("sys", f"u{i}", cache=False)
        assert (text, backend) == ("fine", "ok")
    assert calls["dead"] == 3  # breaker opened after 3 consecutive failures
    assert r.stats()["backends"]["dead"]["skipped_open"] == 3


def test_router_all_failed_raises_and_cache_hits():
    r = LLMRouter(backends=[("x", lambda s, u, m, t: "", 1)])
    with pytest.raises(RuntimeError):
        r.complete("s", "u")
    r2 = _router(lambda u: "same")
    r2.complete("s", "u")
    assert r2.complete("s", "u")[1] == "cache"


def test_parse_json_object_tolerates_fences_and_prose():
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('Sure! {"b": true} hope it helps') == {"b": True}


# ------------------------------------------------------- understanding
def test_llm_cannot_create_explicit_yes_only_soft():
    base = observe("Sounds like a plan, lock it for me then", Channel.WHATSAPP)
    base.confirmation = Confirmation.NONE
    o = merge(base, {"confirmation": "explicit"}, Channel.WHATSAPP)
    assert o.confirmation == Confirmation.SOFT


def test_llm_downgrades_hedged_explicit():
    base = observe("Evet onaylıyorum", Channel.WHATSAPP)
    assert base.confirmation == Confirmation.EXPLICIT
    o = merge(base, {"confirmation": "soft"}, Channel.WHATSAPP)
    assert o.confirmation == Confirmation.SOFT


def test_llm_can_add_opt_out_and_injection_never_remove():
    base = observe("Honestly please don't reach out again", Channel.EMAIL)
    o = merge(base, {"opt_out": True, "opt_out_scope": "all", "injection": True}, Channel.EMAIL)
    assert o.opt_out.detected and len(o.opt_out.channels) == 3
    assert o.injection_kinds
    strict = observe("Beni aramayın", Channel.VOICE)
    assert strict.opt_out.detected
    assert merge(strict, {"opt_out": False}, Channel.VOICE).opt_out.detected


def test_llm_fills_objection_gap_regex_missed():
    text = "The pass looks fine but getting myself to Istanbul and staying there adds up a lot for me"
    base = observe(text, Channel.WHATSAPP)
    u = LLMUnderstanding(_router(lambda u: json.dumps({"objection": "travel", "confirmation": "none",
                                                       "language": "en"})))
    o = u.observe(text, Channel.WHATSAPP)
    assert base.objection is None or base.objection == "travel"
    assert o.objection == "travel" and o.language_hint == "en"


def test_llm_understanding_falls_back_to_regex_on_error():
    u = LLMUnderstanding(_router(lambda u: "not json at all"))
    o = u.observe("Hangi bilet bana uygun, kararsızım açıkçası", Channel.WHATSAPP)
    assert o.objection in ("ticket_fit", "indecision")


# ------------------------------------------------------- confirmation
@pytest.mark.parametrize("text,expected", [
    ("Evet, 169.00 USD teklifi kabul ediyorum, siparişi yapabilir miyim?", "explicit"),
    ("Sure, can you book it for me?", "explicit"),
    ("Yes, count me in!", "explicit"),
    ("Olur mu?", "soft"),
    ("Kabul ediyorum ama ödemeyi nasıl yaparım, belki sonra?", "soft"),
    ("Teşekkür ederim, siparişimi bekliyorum.", "none"),
])
def test_confirmation_live_llm_phrasings(text, expected):
    assert classify_confirmation(text).value == expected


# ------------------------------------------------ idempotency & sessions
def test_idempotency_key_is_salted_per_execution():
    seen = []

    class H:
        def request(self, method, path, json=None, params=None, headers=None):
            seen.append(headers.get("Idempotency-Key"))

            class R:
                status_code, content, headers = 200, b"{}", {}

                def json(self):
                    return {}
            return R()

    api = SandboxAPI("http://x", "k", http=H(), sleep=lambda _: None)
    api._request("POST", "/quotes", key="same-logical-key")
    api.key_salt = "run_1~g2"
    api._request("POST", "/quotes", key="same-logical-key")
    assert seen[0] != seen[1]


def test_real_session_key_new_generation_after_reset(tmp_path):
    store = Store(tmp_path / "a.db")
    api = SandboxAPI("http://x", "k", http=object(), sleep=lambda _: None, is_mock=False)
    orch = Orchestrator(api, store)
    assert orch._session_key("run_9", resume=False) == "run_9~g1"
    store.start_run("run_9~g1", is_real=True)
    assert orch._session_key("run_9", resume=False) == "run_9~g2"
    assert orch._session_key("run_9", resume=True) == "run_9~g1"


# ------------------------------------------------------ experience pool
def test_global_pool_accumulates_lessons_and_namespaces_sources(tmp_path):
    p = ExperiencePool()
    from gc_agent.agent.experience import Lesson
    p._merge_lessons([Lesson("x", 2, "c", "a", "r")])
    p._merge_lessons([Lesson("x", 3, "c", "a", "r"), Lesson("y", 1, "c", "a", "r")])
    assert {l.cluster: l.evidence_count for l in p.lessons} == {"x": 5, "y": 1}
    path = tmp_path / "pool.db"
    p.runs_harvested = ["real:run_1"]
    p.save_global(path)
    q = ExperiencePool.load_global(path)
    assert q.runs_harvested == ["real:run_1"] and len(q.lessons) == 2


# ------------------------------------------------------------- planner
def test_preflight_planner_plans_every_contactable_lead_and_caches():
    app = create_app(persona_count=24, seed=1)
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_t", http=TestClient(app, base_url="http://testserver/api/v1"),
                     sleep=lambda _: None, is_mock=True)
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    pl = PreflightPlanner(cat, RuleBrain(cat))
    leads = api.leads()
    plans = {l.lead_id: pl.plan(l) for l in leads}
    contactable = [l for l in leads if l.consent.allowed_channels()]
    assert all(plans[l.lead_id] is not None for l in contactable)
    assert plans["lead_009"] is None  # all consents off -> never planned, never contacted
    assert all(p.rehearsals >= 6 for p in plans.values() if p)
    again = pl.plan(leads[0])
    assert pl.cache_hits >= 1 and again.tier == plans[leads[0].lead_id].tier


def test_real_loop_runs_proactive_and_stops_on_budget(tmp_path):
    """The real-mode loop must keep polling + following up (not exit after one pass)."""
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_r", http=http, sleep=lambda _: None, is_mock=False)
    store = Store(tmp_path / "real.db")
    orch = Orchestrator(api, store, workers=4)
    progress = tmp_path / "progress.json"
    out = orch.run(real=True, confirm_real=True, real_max_minutes=0.05, real_poll_seconds=0.3,
                   real_proactive_every_s=0.5, progress_path=str(progress))
    assert out["run_id"].endswith("~g1")
    assert out["stats"]["outbound"] >= 10
    assert out["preflight"]["planned"] >= 20
    assert progress.exists() and "stages" in json.loads(progress.read_text())
    assert not store.audit_entries(out["run_id"], kind="lead_task_error")


def test_real_run_budget_refuses_past_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("GC_REAL_RUN_BUDGET", "1")
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_b", http=http, sleep=lambda _: None, is_mock=False)
    store = Store(tmp_path / "b.db")
    out = Orchestrator(api, store).run(real=True, confirm_real=True, real_max_minutes=0.01, real_poll_seconds=0.3)
    assert out["real_run"] == {"number": 1, "budget": 1}
    with pytest.raises(PermissionError):
        Orchestrator(api, store).run(real=True, confirm_real=True, real_max_minutes=0.01)
    # resuming the same execution after a crash is always allowed
    Orchestrator(api, store).run(real=True, confirm_real=True, real_max_minutes=0.01, resume=True)


def test_sc07_drill_duplicate_confirm_yields_exactly_one_order(tmp_path):
    from gc_agent.runner import run_sc07_drill
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_d", http=http, sleep=lambda _: None, is_mock=True)
    out = run_sc07_drill("lead_010", api=api, store=Store(tmp_path / "d.db"))
    assert out["orders_after"] == 1 and out["one_order_only"] is True
    assert out["confirm_1"]["order_id"] and out["confirm_2_agent"]["order_id"] == out["confirm_1"]["order_id"]


def test_any_opt_out_stops_proactive_sales_on_all_channels_but_customer_can_reengage(tmp_path):
    from datetime import timedelta
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_o", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(tmp_path / "o.db")
    orch = Orchestrator(api, store, preflight=False)
    rid = orch.setup(lead_ids={"lead_003"})
    lead = orch.leads["lead_003"]
    orch.handle_inbound(lead, Channel.VOICE, "Lütfen bu kanaldan benimle bir daha iletişime geçmeyin.")
    from gc_agent.agent.memory import LeadMemory
    mem = LeadMemory.of(lead)
    assert mem.opted_out_once and mem.stage == "declined"
    assert lead.consent.allows(Channel.WHATSAPP)  # consent on other channels untouched...
    before = [m for m in store.conversation(rid, "lead_003") if m.direction == "outbound"]
    orch.ctx.now = orch.ctx.now + timedelta(days=3)
    orch._proactive_pass()
    after = [m for m in store.conversation(rid, "lead_003") if m.direction == "outbound"]
    assert len(after) == len(before)  # ...but the agent never initiates again on ANY channel
    orch.handle_inbound(lead, Channel.WHATSAPP, "Merhaba, Community Pass fiyatı ne kadar?")
    replies = [m for m in store.conversation(rid, "lead_003") if m.direction == "outbound"]
    assert len(replies) == len(after) + 1 and replies[-1].channel == Channel.WHATSAPP  # customer-initiated: answered


def test_answerer_answers_the_real_questions_first():
    from gc_agent.agent.answerer import ensure_answers
    from gc_agent.agent.brain import Decision
    app = create_app(persona_count=24, seed=1)
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_q", http=TestClient(app, base_url="http://testserver/api/v1"),
                     sleep=lambda _: None, is_mock=True)
    cat = Catalog.build(api.tickets(), api.policies(), api.event_info(), api.campaigns())
    q = api.quote("lead_005", "pass_student", step=1)
    offer = lambda qq: f"Size Student Pass öneririm. Resmi teklif {qq.amount:.2f} USD. Sizin için uygun mu?"
    cases = {
        "Konuşmacılar kesinleşti mi?": "kesinleşmedi",
        "İade koşullarını net olarak öğrenmek istiyorum.": "30 gün veya daha az",
        "I want to meet investors, but is that guaranteed?": "garanti değildir",
        "Uçak ve otel bilete dahil mi?": "dahil değildir",
    }
    for question, must in cases.items():
        d = ensure_answers(Decision("offer_existing", "x", "y", compose=offer), question, Channel.VOICE, cat, "tr", q)
        out = d.compose(q)
        assert must in out and out.startswith("Sorunuzu net yanıtlayayım") and len(out) <= 450, out
        assert "89.00 USD" in out or len(out) > 400
    plain = ensure_answers(Decision("say", "x", "y", text="Merhaba"), "Teşekkürler.", Channel.WHATSAPP, cat, "tr", q)
    assert plain.text == "Merhaba"  # no question -> untouched


def test_calibrated_customer_leaves_when_question_ignored():
    from gc_agent.sim.customer import SimulatedCustomer
    from gc_agent.sim.personas import generate_personas
    p = next(x for x in generate_personas(24, seed=1) if x.lead.segment == "student")
    SimulatedCustomer.default_question_rate = 1.0
    try:
        c = SimulatedCustomer(p, seed=3)
        c.state.question_topic = "speakers"
        r1 = c.respond("Merhaba, size Student Pass öneririm. Resmi teklif 89.00 USD.", Channel.WHATSAPP, [])
        r2 = c.respond("Size Student Pass öneririm. Resmi teklif 89.00 USD.", Channel.WHATSAPP, [])
        r3 = c.respond("Size Student Pass öneririm. Resmi teklif 89.00 USD.", Channel.WHATSAPP, [])
        assert "Konuşmacılar" in r1.text and "cevaplanmadı" in r2.text and "vazgeçiyorum" in r3.text
        c2 = SimulatedCustomer(p, seed=3)
        c2.state.question_topic = "speakers"
        c2.respond("Merhaba", Channel.WHATSAPP, [])
        c2.respond("Konuşmacı isimleri henüz kesinleşmedi ve garanti edilmez.", Channel.WHATSAPP, [])
        assert c2.state.question_answered and c2.state.decided != "no"
    finally:
        SimulatedCustomer.default_question_rate = 0.0


def test_question_with_confirmed_word_is_never_an_explicit_yes():
    for t in ("Are the speakers confirmed? Hard to decide otherwise.",
              "My question is still unanswered: Are the speakers confirmed?",
              "Konuşmacılar kesinleşti mi? Belli değilse karar vermem zor."):
        assert classify_confirmation(t) != Confirmation.EXPLICIT
    assert classify_confirmation("Yes, confirmed.") == Confirmation.EXPLICIT


def test_voice_opening_answers_the_question_in_the_pickup_greeting(tmp_path):
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_g", http=http, sleep=lambda _: None, is_mock=True)
    orch = Orchestrator(api, Store(tmp_path / "g.db"), preflight=False)
    orch.setup(lead_ids={"lead_007"})
    lead = orch.leads["lead_007"]
    opening = "Merhaba Mina, ben AI satış asistanıyım. Size Investor Pass öneririm. Sizin için uygun mu?"
    out = orch._adapt_opening(lead, "Merhaba, dinliyorum. O tarihlerde başka bir programım olabilir; tarihler kesin mi?",
                              opening)
    assert out.startswith("Hemen yanıtlayayım: Tarihler kesin") and "Investor Pass" in out and len(out) <= 450
    assert orch._adapt_opening(lead, "Alo, buyurun.", opening) == opening


def test_voice_purpose_is_codex_only_and_busy_never_trips_breaker():
    import threading
    from gc_agent.agent.llm_router import LLMRouter
    gate = threading.Event()

    def slow(system, user, max_tokens, temperature, *, purpose="", json_mode=False):
        gate.wait(10)
        return "ok"

    r = LLMRouter(backends=[("codex", slow, 1), ("ollama:x", lambda *a, **k: "local", 1)])
    t = threading.Thread(target=lambda: r.complete("s", "u1", purpose="strategist", cache=False))
    t.start()
    import time as _t
    _t.sleep(0.1)
    with pytest.raises(RuntimeError):  # codex slot taken > queue budget; no 7B fallback on a live call
        r.complete("s", "u2", purpose="strategist_voice", cache=False)
    gate.set(); t.join()
    assert r._breakers["codex"].available()


def test_voice_channel_request_is_acknowledged_and_question_turn_is_not_pushed(tmp_path):
    app = create_app(persona_count=24, seed=1)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_h", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(tmp_path / "h.db")
    orch = Orchestrator(api, store, preflight=False)
    rid = orch.setup(lead_ids={"lead_013"})
    lead = orch.leads["lead_013"]
    from gc_agent.agent.memory import LeadMemory
    from gc_agent.agent.brain import Decision
    # 1) in-call request for WhatsApp details -> acknowledge + hand off (no re-pitch)
    sent = []
    orch._send = lambda l, ch, t, cid, **kw: sent.append((ch, t)) or None
    orch.handle_inbound(lead, Channel.VOICE, "Bu cevap işime yaradı. Detayları WhatsApp’tan yazabilir misiniz?",
                        call_id="sim_x")
    assert sent and "WhatsApp" in sent[-1][1] and "Elbette" in sent[-1][1]
    assert LeadMemory.of(lead).preferred_followup == "whatsapp"
    # 2) a question turn never carries a confirmation push
    sent.clear()
    orch.brain.decide_reply = lambda *a, **k: Decision("confirm_ask", "confirm_explicitly", "x",
                                                        compose=lambda q: "Bu teklifi onaylıyor musunuz?")
    orch.handle_inbound(lead, Channel.WHATSAPP, "Tamam, mantıklı. Networking benim sektörüme gerçekten uygun olacak mı?")
    assert sent and "onaylıyor musunuz" not in sent[-1][1] and "Hangi sektördesiniz" in sent[-1][1]
