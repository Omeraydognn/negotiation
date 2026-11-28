"""Knowledge corpus & card coverage tests (Adım G).

Verifies:
1. All 10 research sources have a validated `knowledge/cards/<slug>.json` file.
2. Every single one of the 376 corpus chunks is bound to at least one `Card.chunks` OR
   `CardFile.context_only` (with a non-empty justification), with zero unknown chunk ids.
3. Card IDs are globally unique; `REVIZE` and `YASAK` cards carry non-empty `revision` rationales.
4. Every `say` template passes `check_claims` (no forbidden guarantees/pressure/travel claims)
   and renders safely via `render_card_template` with server-verified values.
5. `CardIndex.retrieve` and `RuleBrain` attach `card_ids` to decisions and `Orchestrator`
   persists `card_ids` into the SQLite `decision` audit log.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from gc_agent.agent.orchestrator import Orchestrator
from gc_agent.domain.models import Channel, Lead, Quote
from gc_agent.guardrails.claims import check_claims
from gc_agent.knowledge.cards import load_card_files
from gc_agent.knowledge.corpus import SOURCES, load_corpus
from gc_agent.knowledge.retriever import CardIndex, render_card_template
from gc_agent.mock_sandbox.app import create_app
from gc_agent.sandbox_api import SandboxAPI
from gc_agent.store.db import Store


def test_all_ten_sources_present_and_every_chunk_covered():
    corpus = load_corpus()
    assert len(corpus) == 376
    chunks_by_source: dict[str, set[str]] = {}
    for ch in corpus:
        chunks_by_source.setdefault(ch.source, set()).add(ch.id)

    card_files = {cf.source: cf for cf in load_card_files()}
    assert set(card_files.keys()) == set(SOURCES.keys())

    seen_ids: set[str] = set()
    for slug, expected_chunks in chunks_by_source.items():
        cf = card_files[slug]
        covered: set[str] = set()
        for card in cf.cards:
            assert card.id not in seen_ids, f"Duplicate card id: {card.id}"
            seen_ids.add(card.id)
            assert card.chunks, f"{card.id} has empty chunks"
            covered.update(card.chunks)
            if card.rule_status in ("REVIZE", "YASAK"):
                assert card.revision.strip(), f"{card.id} ({card.rule_status}) missing revision rationale"
        for cid, reason in cf.context_only.items():
            assert reason.strip(), f"{cid} in context_only has empty reason"
            covered.add(cid)

        missing = expected_chunks - covered
        unknown = covered - expected_chunks
        assert not missing, f"{slug} missing chunks: {sorted(missing)}"
        assert not unknown, f"{slug} references non-existent chunks: {sorted(unknown)}"


def test_card_templates_pass_claim_guardrails_and_render_cleanly():
    sample_lead = Lead(lead_id="lead_001", name="Merve Kaya", region="US", segment="founder")
    sample_quote = Quote(quote_id="q1", lead_id="lead_001", ticket_code="pass_founder", amount=231.20, currency="USD")
    for cf in load_card_files():
        for card in cf.cards:
            for lang, lines in card.say.items():
                for line in lines:
                    rendered = render_card_template(
                        line,
                        lead=sample_lead,
                        quote=sample_quote,
                        ticket_name="Founder Pass",
                        ticket_desc="Main Stage, Founder Sessions, Startup Showcase erişimi",
                        goal_text="yatırımcılarla tanışmak" if lang == "tr" else "meeting investors",
                        refund_policy=("30+ gün kala %80 iade" if lang == "tr" else "80% refund 30+ days out"),
                    )
                    issues = check_claims(rendered)
                    assert issues == [], f"{card.id} ({lang}) failed claims filter: {issues} | {rendered}"


def test_retriever_and_orchestrator_audit_card_ids():
    CardIndex.default.cache_clear()
    idx = CardIndex.default()
    bundle = idx.retrieve(["budget_objection", "price_objection"], channel=Channel.WHATSAPP, limit=4)
    assert len(bundle.cards) == 4
    assert bundle.do_list()

    app = create_app(persona_count=24, seed=5, max_runs=5)
    http = TestClient(app, base_url="http://testserver/api/v1")
    api = SandboxAPI("http://testserver/api/v1", "sbx_team_cards", http=http, sleep=lambda _: None, is_mock=True)
    store = Store(":memory:")
    orch = Orchestrator(api, store)
    out = orch.run(lead_ids={"lead_001"})

    decisions = store.audit_entries(out["run_id"], lead_id="lead_001", kind="decision")
    assert decisions
    assert any(d["data"].get("card_ids") for d in decisions)


def test_bm25_corpus_excerpts_and_master_playbook_present():
    from gc_agent.agent.llm_brain import AGENTS_MD_PATH, PLAYBOOK_PATH, load_master_playbook
    from gc_agent.knowledge.retriever import CorpusBM25, sanitize_research_excerpt

    assert PLAYBOOK_PATH.exists() and len(load_master_playbook()) > 5000
    assert AGENTS_MD_PATH.exists() and len(AGENTS_MD_PATH.read_text(encoding="utf-8")) > 5000

    bm25 = CorpusBM25.default()
    hits = bm25.search("indirim istemeyen müşteride sessizlik ve fiyat çapası", limit=3)
    assert len(hits) == 3
    masked = sanitize_research_excerpt("Örnek 799.800 TL teklif ve %18 artış sağlandı.")
    assert "799.800" not in masked and "%18" not in masked and "[örnek-rakam]" in masked
