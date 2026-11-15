"""
Probe planning (whole-word keywords, every matching section, neutral questions) and
retrieval (whole-document mode, several queries, reranking, target sections first,
definitions, contextual chunks), plus the Auditor prompt's "nothing to report" answers.
"""

import json
from types import SimpleNamespace

import pytest

from app.auditing.audit_planner import AuditPlanner, keyword_pattern
from app.auditing import finding_generator
from app.chunking.semantic_chunker import chunk_pages, search_text
from app.retrieval.contextualizer import add_context, document_context
from app.retrieval.reranker import Reranker
from app.retrieval.retriever import Retriever


# --- Probe planning -----------------------------------------------------------------

def test_keywords_match_whole_words_only():
    pattern = keyword_pattern(["indemn*", "licen?e*", "cap", "hold harmless", "auto-renew*"])
    for text in ["INDEMNITY", "indemnification", "licence", "Licenses", "liability cap", "hold  harmless", "auto-renewal"]:
        assert pattern.search(text), text
    for text in ["capacity", "escape", "recapture"]:
        assert not pattern.search(text), text


def _plan(sections, body=""):
    chunks = [{"text": f"{s}\n{body}", "section": s} for s in sections]
    return {p.target_area: p for p in AuditPlanner().create_plan(chunks).probes}


def test_unrelated_words_no_longer_start_probes():
    probes = _plan(
        ["1. DEFINITIONS", "3. COMPLIANCE WITH LAWS", "4. TITLES AND HEADINGS", "6. GOVERNING LAW"],
        "The parties shall determine the capacity and cross-references within this document. "
        "Customer shall pay each invoice within 30 days.",
    )
    assert "Payment Terms & Penalties" in probes
    assert "Limitation of Liability" not in probes      # "capacity"
    assert "Publicity & Brand Rights" not in probes      # "references"
    assert "Audit Rights & Verification" not in probes   # "Compliance"
    assert "Term & Automatic Renewal" not in probes      # "determine"


def test_one_heading_feeds_every_probe_it_names():
    probes = _plan(["9. LIABILITY AND INDEMNITY", "10. TERM AND TERMINATION"])
    assert probes["Limitation of Liability"].target_sections == ["9. LIABILITY AND INDEMNITY"]
    assert probes["Indemnification & Defense"].target_sections == ["9. LIABILITY AND INDEMNITY"]
    assert probes["Termination & Asymmetry"].target_sections == ["10. TERM AND TERMINATION"]
    assert probes["Term & Automatic Renewal"].target_sections == ["10. TERM AND TERMINATION"]


def test_a_probe_uses_all_its_sections_in_document_order():
    probe = _plan(["2. EFFECT OF TERMINATION", "14. TERMINATION FOR CONVENIENCE"])["Termination & Asymmetry"]
    assert probe.target_sections == ["2. EFFECT OF TERMINATION", "14. TERMINATION FOR CONVENIENCE"]
    assert probe.query.startswith("Under '2. EFFECT OF TERMINATION' and '14. TERMINATION FOR CONVENIENCE':")
    assert len(probe.search_queries) == 2


def test_questions_are_neutral():
    for template in AuditPlanner.GENERIC_PROBE_TEMPLATES + AuditPlanner.SALE_OF_GOODS_PROBE_TEMPLATES:
        question = template["query_template"].lower()
        assert "under-protected" not in question and "asymmetric" not in question, template["probe_id"]
        assert template["search_queries"], template["probe_id"]


# --- Retrieval ----------------------------------------------------------------------

@pytest.fixture
def retriever(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    r = Retriever()
    r.reranker = Reranker("none")
    return r


def _chunks(pages):
    return [c.model_dump() for c in chunk_pages(pages)]


def _long_contract():
    filler = "The parties acknowledge the general commercial background of this arrangement. " * 25
    return _chunks([{"page_number": 1, "text": (
        "1. DEFINITIONS\n\"Fees\" means the charges listed in Schedule A. " + filler +
        "\n5. PAYMENT\nCustomer shall pay the Fees within 30 days of invoice. " + filler +
        "\n9. LIABILITY\nProvider's liability is capped at the Fees paid in 12 months. " + filler +
        "\n12. TERMINATION\nProvider may terminate for convenience on 15 days notice. " + filler +
        "\nSCHEDULE A\nStandard tier: 85,000 per month."
    )}])


def test_short_contract_is_given_whole_in_reading_order(retriever):
    chunks = _chunks([{"page_number": 1, "text": "1. FEES\nCustomer pays monthly.\n2. TERM\nOne year."}])
    retriever.index_chunks(chunks)
    result = retriever.search("termination rights")
    assert [c["chunk_id"] for c in result] == [c["chunk_id"] for c in chunks]


def test_whole_document_mode_has_a_size_limit(retriever, monkeypatch):
    retriever.index_chunks(_long_contract())
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "100")
    assert retriever.whole_document() is None
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "0")
    assert retriever.whole_document() is None
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "100000")
    assert retriever.whole_document() is not None


def _fake_vector(retriever, chunks, ranking_by_query):
    """Vector search that returns a fixed ranking per query, without OpenAI or Chroma."""
    by_id = {c["chunk_id"]: c for c in chunks}
    retriever.embedding_service = SimpleNamespace(embed_batch=lambda queries: [None] * len(queries))

    def vector_search(query, n_results=8, query_embedding=None):
        ids = ranking_by_query.get(query, [])
        return [{**by_id[i], "vector_rank": rank} for rank, i in enumerate(ids, start=1)][:n_results]

    retriever.vector_search = vector_search


def test_every_query_adds_its_own_ranked_lists(retriever, monkeypatch):
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "100")
    chunks = _long_contract()
    retriever.index_chunks(chunks)
    ids = [c["chunk_id"] for c in chunks]
    queries = []
    retriever.bm25_search = lambda query, n_results=8: queries.append(query) or []
    _fake_vector(retriever, chunks, {"main question": [ids[0]], "rephrasing": [ids[-1]]})

    fused = retriever._fused_search(["main question", "rephrasing"], n_candidates=20, rrf_k=60)
    assert {c["chunk_id"] for c in fused} == {ids[0], ids[-1]}
    assert len(queries) == 2


def test_target_sections_get_places_but_not_all(retriever):
    candidates = [{"chunk_id": f"c{i}", "metadata": {"section": "OTHER"}} for i in range(5)] + [
        {"chunk_id": f"s{i}", "metadata": {"section": "12. TERMINATION"}} for i in range(5)
    ]
    chosen = Retriever._select(candidates, n_results=5, sections=["12. TERMINATION"])
    assert [c["chunk_id"] for c in chosen] == ["c0", "c1", "s0", "s1", "s2"]
    assert Retriever._select(candidates, n_results=5, sections=[]) == candidates[:5]


def test_reranker_reorders_and_never_breaks_search():
    chunks = [{"chunk_id": "a", "text": "fees"}, {"chunk_id": "b", "text": "terminate for convenience"}]

    class KeywordReranker(Reranker):
        def _scores_test(self, query, texts):
            return [float("terminate" in t) for t in texts]

        def _scores_broken(self, query, texts):
            raise RuntimeError("API down")

    assert [c["chunk_id"] for c in KeywordReranker("test").rerank("termination", chunks)] == ["b", "a"]
    assert KeywordReranker("broken").rerank("termination", chunks) == chunks
    assert Reranker("none").rerank("termination", chunks, top_n=1) == chunks[:1]


def test_reranker_backend_choice(monkeypatch):
    from app.retrieval import reranker

    monkeypatch.setattr(reranker, "_fastembed_available", lambda: False)
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    monkeypatch.setenv("RERANKER", "auto")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert reranker.choose_backend() == "llm"
    monkeypatch.setenv("COHERE_API_KEY", "y")
    assert reranker.choose_backend() == "cohere"
    monkeypatch.setenv("RERANKER", "none")
    assert reranker.choose_backend() == "none"


def test_search_brings_in_the_definitions_a_match_uses(retriever, monkeypatch):
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "100")
    chunks = _long_contract()
    retriever.index_chunks(chunks)
    assert retriever.definitions["Fees"] == chunks[0]["chunk_id"]

    liability = next(c for c in chunks if c["section"] == "9. LIABILITY")
    expanded = retriever.expand_context([{**liability}])
    added = {c["chunk_id"]: c.get("context") for c in expanded[1:]}
    assert added.get(chunks[0]["chunk_id"]) == 'defines "Fees"'


def test_full_search_on_a_long_contract(retriever, monkeypatch):
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "100")
    chunks = _long_contract()
    retriever.index_chunks(chunks)
    termination = [c["chunk_id"] for c in chunks if c["section"] == "12. TERMINATION"]
    _fake_vector(retriever, chunks, {})

    result = retriever.search("termination rights", n_results=3, sections=["12. TERMINATION"])
    assert termination[0] in [c["chunk_id"] for c in result[:3]]


def test_chunks_are_searched_with_their_context():
    chunks = _chunks([{"page_number": 1, "text": (
        'MASTER SERVICES AGREEMENT\nThis Agreement is made between Northstar Analytics Pvt. Ltd. ("Customer") '
        'and Meridian Cloud Inc. ("Provider").\n9. LIABILITY\nThe cap does not apply to fraud.'
    )}])
    add_context(chunks, parties={"customer": "Northstar Analytics Pvt. Ltd.", "provider": "Meridian Cloud Inc."})
    expected = "From: MASTER SERVICES AGREEMENT between Northstar Analytics Pvt. Ltd. and Meridian Cloud Inc."
    assert document_context(chunks, {"customer": "Customer", "provider": "Provider"}) == \
        "From: MASTER SERVICES AGREEMENT."
    liability = chunks[-1]
    assert search_text(liability).startswith(expected + "\n9. LIABILITY")
    assert liability["text"].endswith("The cap does not apply to fraud.")


# --- The Auditor prompt -------------------------------------------------------------

def _generator_replying(reply: dict):
    generator = finding_generator.FindingGenerator.__new__(finding_generator.FindingGenerator)
    generator.model = "test"
    generator.last_status = generator.last_reasoning = ""
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        message = SimpleNamespace(content=json.dumps(reply))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    generator.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return generator, sent


EVIDENCE = [{"chunk_id": "chunk-0001", "text": "Each party shall keep the other's information confidential.",
             "metadata": {"page_number": 1, "section": "8. CONFIDENTIALITY"}}]


@pytest.mark.parametrize("status", ["no_issue", "not_found"])
def test_nothing_to_report_is_an_answer_not_a_finding(status):
    generator, _ = _generator_replying({"status": status, "reasoning": "Mutual, standard terms."})
    assert generator.generate("Is confidentiality mutual?", EVIDENCE) is None
    assert (generator.last_status, generator.last_reasoning) == (status, "Mutual, standard terms.")


def test_a_finding_without_evidence_is_not_accepted():
    generator, _ = _generator_replying({"status": "supported", "title": "x", "evidence": []})
    assert generator.generate("q", EVIDENCE) is None
    assert generator.last_status == "unsupported"


def test_prompt_has_rules_and_examples_and_the_question_with_evidence():
    finding = {"status": "supported", "title": "Mutual confidentiality", "evidence": [{"quote": "x"}]}
    generator, sent = _generator_replying(finding)
    assert generator.generate("Is confidentiality mutual?", EVIDENCE) == finding
    system, user = sent["messages"][0]["content"], sent["messages"][1]["content"]
    assert "WORKED EXAMPLES" in system and '"status": "no_issue"' in system
    assert "Is confidentiality mutual?" in user and "chunk-0001" in user
    # The examples stay in the system prompt, so they are never mistaken for contract evidence
    assert "EXAMPLE 1" not in user
