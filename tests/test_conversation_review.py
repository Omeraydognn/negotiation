"""Conversation review: read every real conversation, one lesson each, distilled rulebook into the pool."""
from __future__ import annotations

import json

from gc_agent.agent.conversation_review import ConversationReviewer, collect, render_markdown
from gc_agent.agent.experience import ExperiencePool
from gc_agent.agent.llm_router import LLMRouter
from gc_agent.domain.models import Channel, Consent, Lead, Message
from gc_agent.store.db import Store


def _store(tmp_path):
    st = Store(tmp_path / "r.db")
    st.start_run("run_x~g1", is_real=True)
    lead = Lead(lead_id="lead_001", name="Test Kişi", region="US", market="US", segment="founder",
                consent=Consent(voice=True, whatsapp=True, email=True))
    lead.extra["mem"] = {"stage": "declined", "strategies": ["spin_situation_open", "respect_no"]}
    st.upsert_lead("run_x~g1", lead)
    st.add_message("run_x~g1", Message(lead_id="lead_001", channel=Channel.VOICE, direction="outbound",
                                       body="Merhaba, hedefiniz nedir?"))
    st.add_message("run_x~g1", Message(lead_id="lead_001", channel=Channel.VOICE, direction="inbound",
                                       body="Fiyatı net söyler misiniz? Cevap alamıyorum."))
    return st


def test_collect_review_cache_and_distil(tmp_path):
    st = _store(tmp_path)
    convs = collect(st)
    assert len(convs) == 1 and convs[0].outcome == "lost" and "CUSTOMER: Fiyatı" in convs[0].transcript
    calls = {"n": 0}

    def fake(system, user, max_tokens, temperature, *, purpose="", json_mode=False):
        calls["n"] += 1
        if "head of sales" in system:
            return json.dumps({"rules": [{"tag": "opening", "situation": "customer asks the price first",
                                          "do": "give the server price at once", "avoid": "another discovery question",
                                          "evidence": 1, "example": "Fiyatı net söyler misiniz?"}]})
        return json.dumps({"outcome": "lost", "customer_wanted": "a clear price",
                           "agent_mistakes": ["kept asking"], "what_worked": [],
                           "lesson": {"situation": "price asked first", "do": "answer with price", "avoid": "probing",
                                      "tag": "opening"}})

    rv = ConversationReviewer(LLMRouter(backends=[("codex", fake, 1)]), st)
    r1 = rv.review(convs[0])
    r2 = rv.review(convs[0])  # cached: no second LLM call
    assert r1 == r2 and calls["n"] == 1 and rv.cached == 1
    rules = rv.distil([r1])
    assert rules and rules[0]["do"] == "give the server price at once"
    md = render_markdown(convs, [r1], rules)
    assert "Damıtılmış kurallar" in md and "give the server price at once" in md
    pool = ExperiencePool()
    pool.conversation_lessons = rules
    pool.save_global(tmp_path / "pool.db")
    assert ExperiencePool.load_global(tmp_path / "pool.db").conversation_lessons == rules
