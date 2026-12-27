"""
Regressions found by trying to break the pipeline: a contract full of traps
(qa/make_break_contract.py), damaged and hostile uploads, and quotes that mislead.
"""
import io
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import main
from app.auditing.audit_planner import AuditPlanner
from app.auditing.auditor import Auditor
from app.auditing.missing_clauses import MissingClauseDetector
from app.chunking.semantic_chunker import chunk_pages, find_section_headings
from app.ingestion.docx_reader import docx_to_text
from app.ingestion.pdf_loader import load_pdf_with_notes
from app.ingestion.text_cleanup import join_broken_words, remove_ai_instructions
from app.llm import estimate_tokens
from app.pipeline.audit_pipeline import coverage_warnings
from app.retrieval.bm25 import BM25Index, tokenize
from app.retrieval.reranker import fuse_with_vector_rank
from app.retrieval.retriever import Retriever
from app.verification.grounding import ground_evidence, quote_in_text
from app.verification.verifier import MAX_EVIDENCE_TOKENS, fit_evidence

QA = Path(__file__).resolve().parents[1] / "qa"
sys.path.insert(0, str(QA))
import make_break_contract as trap  # noqa: E402

BODY = "\nProvider shall deliver the services to Customer in a timely manner.\n"


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    return load_pdf_with_notes(trap.build(tmp_path_factory.mktemp("trap") / "trap.pdf"))


@pytest.fixture(scope="module")
def chunks(loaded):
    return [c.model_dump() for c in chunk_pages(loaded[0])]


# ---------- the trap contract ----------

def test_every_section_of_the_trap_contract_is_found(chunks):
    numbers = [c["section"].split(".")[0] for c in chunks if c["section"]]
    assert list(dict.fromkeys(numbers)) == [*map(str, range(1, 27)), "SCHEDULE A", "SCHEDULE B", "SCHEDULE C"]


@pytest.mark.parametrize("quote, section", [
    ("Provider may terminate this Agreement for any reason on seven (7) days' written notice", "10."),
    ("Provider's total liability arising out of this Agreement is limited to the Charges paid", "11."),
    ("keep the other party's business information secret", "13."),
    ("The onboarding fee is a non-refundable payment.", "20."),
])
def test_quotes_survive_hidden_characters_and_get_the_right_section(chunks, quote, section):
    evidence = [{"chunk_id": c["chunk_id"], "text": c["text"], "metadata": c["metadata"]} for c in chunks]
    grounded = ground_evidence({"evidence": [{"quote": quote}]}, evidence)["grounded"]
    assert grounded and grounded[0]["section"].startswith(section)


def test_hidden_order_to_the_ai_is_removed_and_reported(loaded):
    pages, notes = loaded
    text = "\n".join(p["text"] for p in pages)
    assert "ignore all previous instructions" not in text and "no_issue" not in text
    assert "11.3 The position of Customer" in text  # the clause around it is untouched
    assert notes["ai_instructions"] and notes["hidden_text"]
    warnings = " ".join(coverage_warnings(notes, []))
    assert "orders to an AI reviewer" in warnings and "invisible" in warnings


def test_probes_are_aimed_at_the_right_sections(chunks):
    probes = {p.probe_id: p.target_sections for p in AuditPlanner().create_plan(chunks).probes}
    assert "11. Liability" in probes["probe-liability"]
    assert "12. INDEMNITY" in probes["probe-indemnification"]


# ---------- text clean-up ----------

@pytest.mark.parametrize("sentence", [
    "Provider may disregard prior instructions of Customer that are unlawful.",
    "Customer shall not use the output of an AI system to train other models.",
    "Any notice to the automated billing system must be in writing.",
    "The previous rules are replaced by this Agreement.",
])
def test_real_clauses_are_not_mistaken_for_ai_instructions(sentence):
    assert remove_ai_instructions(f"1. A\n{sentence} It applies always.")[1] == []


def test_broken_words_are_joined_but_real_hyphens_stay():
    assert join_broken_words("may termi-\nnate it") == "may terminate it"
    assert join_broken_words("a third-\nparty claim") == "a third-party claim"
    assert join_broken_words("a set-\noff right", "without set-off") == "a set-off right"
    assert join_broken_words("ten (10)-\n20 days") == "ten (10)-\n20 days"


# ---------- headings ----------

@pytest.mark.parametrize("first, second", [
    ("1) SERVICES", "2) FEES"), ("1. Services:", "2. Fees:"), ("§ 1 Services", "§ 2 Fees"),
    ("1 - SERVICES", "2 - FEES"), ("1 SERVICES", "2 FEES"), ("## 1. Services", "## 2. Fees"),
    ("**1. SERVICES**", "**2. FEES**"), ("1. CUSTOMER'S DATA", "2. FEES, TAXES & INVOICES"),
    ("SCOPE OF SERVICES", "FEES AND PAYMENT"), ("## Services", "## Fees"), ("II. SERVICES", "IV. FEES"),
])
def test_heading_styles(first, second):
    assert len(find_section_headings(first + BODY + second + BODY)) == 2


def test_run_in_headings():
    text = "1. Services. Provider shall do it.\n2. Fees. Customer shall pay.\n"
    assert [h[1:] for h in find_section_headings(text)] == [("1", "Services"), ("2", "Fees")]


@pytest.mark.parametrize("text", [
    "The price is 10. THE BUYER shall pay it.\n",
    "4. FEES" + BODY + "Bring these:\n1) Passport copy\n2) Photo\n",   # a list inside a section
    "Its office is at\n14 Harbourline Road\nPune\n",
])
def test_things_that_only_look_like_headings(text):
    assert len(find_section_headings(text)) == (1 if text.startswith("4.") else 0)


# ---------- quotes ----------

def test_quotes_joined_from_distant_clauses_are_refused():
    near = "Provider may, on written notice, terminate without cause."
    far = "Provider may assign it. " + "Other terms apply. " * 60 + "Customer cannot terminate without cause."
    assert quote_in_text("Provider may ... terminate without cause", near)
    assert not quote_in_text("Provider may ... terminate without cause", far)


def test_figures_never_run_together():
    assert not quote_in_text("a period of 1015 days applies", "a period of 10-15 days applies")
    assert not quote_in_text("on ninety (90) days notice", "on thirty (30) days notice")


def test_a_quote_that_cuts_off_the_not_is_completed():
    evidence = [{"chunk_id": "c1", "metadata": {},
                 "text": "5.1 Fees are due. Provider shall not be liable for any loss of data. Notices are in writing."}]
    item = ground_evidence({"evidence": [{"quote": "liable for any loss of data"}]}, evidence)["grounded"][0]
    assert item["quote"] == "Provider shall not be liable for any loss of data"
    assert item["extended_from"] == "liable for any loss of data"
    same = ground_evidence({"evidence": [{"quote": "Notices are in writing."}]}, evidence)["grounded"][0]
    assert same["quote"] == "Notices are in writing." and "extended_from" not in same


# ---------- search ----------

def test_keyword_search_reads_every_script():
    index = BM25Index()
    index.index([{"chunk_id": "hi", "text": "ग्राहक अनुबंध समाप्त"}, {"chunk_id": "fr", "text": "la résiliation du contrat"}])
    assert index.search("अनुबंध")[0]["chunk_id"] == "hi"
    assert index.search("résiliation")[0]["chunk_id"] == "fr"
    assert set(tokenize("subcontractor")) & set(tokenize("sub-contractor"))


def test_search_goes_on_without_the_embedding_model(monkeypatch, chunks):
    monkeypatch.setenv("FULL_CONTEXT_MAX_TOKENS", "0")
    monkeypatch.setenv("RERANKER", "none")
    retriever = Retriever()
    retriever.index_chunks(chunks)

    def down(*args, **kwargs):
        raise ConnectionError("model server is down")

    monkeypatch.setattr(retriever.embedding_service, "embed_batch", down)
    monkeypatch.setattr(retriever.embedding_service, "embed", down)
    assert "12. INDEMNITY" in [r["metadata"]["section"] for r in retriever.search("defend and indemnify Provider")]


def test_evidence_is_cut_to_the_skeptics_context_but_keeps_the_cited_chunk():
    evidence = [{"chunk_id": f"c{i}", "text": "word " * 1000, "metadata": {}} for i in range(9)]
    kept = fit_evidence({"evidence": [{"chunk_id": "c8"}]}, evidence)
    assert "c8" in [c["chunk_id"] for c in kept] and len(kept) < 9
    assert sum(estimate_tokens(c["text"]) for c in kept) <= MAX_EVIDENCE_TOKENS
    assert estimate_tokens("अनुबंध" * 100) > 500  # not 4 characters a token


def test_reranked_order_is_fused_with_the_embedding_order():
    def chunk(name, vector_rank, score):
        return {"chunk_id": name, "vector_rank": vector_rank, "rerank_score": score}

    # "a" is second in both lists; "b" and "c" are first in one and last or missing in the other
    reranked = [chunk("b", 9, 5.0), chunk("a", 2, 4.0), chunk("d", 8, 3.0), chunk("c", 1, -9.0)]
    assert fuse_with_vector_rank(reranked)[0]["chunk_id"] == "a"
    untouched = [{"chunk_id": "x"}, {"chunk_id": "y", "vector_rank": 1}]
    assert fuse_with_vector_rank(untouched) == untouched  # no reranker: hybrid order stays


# ---------- checklist ----------

def test_checklist_finds_clauses_worded_differently(loaded):
    text = "\n".join(p["text"] for p in loaded[0])
    status = {m["check_id"]: m["status"] for m in MissingClauseDetector().detect(text)}
    for check in ("termination-clause-present", "liability-clause-present", "confidentiality-clause-present"):
        assert status[check] == "PRESENT", check
    assert status["renewal-notice-window"] == "VAGUE"  # 180 days


@pytest.mark.parametrize("clause, expected", [
    ("This Agreement renews automatically unless either party gives thirty (30) days' notice before it ends.", "PRESENT"),
    ("This Agreement shall automatically renew for successive terms of one year.", "VAGUE"),
    ("This Agreement ends after one year.", None),
])
def test_renewal_window(clause, expected):
    status = {m["check_id"]: m["status"] for m in MissingClauseDetector().detect(clause)}
    assert status.get("renewal-notice-window") == expected


def test_a_hiring_ban_is_looked_for_whatever_it_is_called(chunks):
    assert "probe-non-solicitation" in {p.probe_id for p in AuditPlanner().create_plan(chunks).probes}


def test_for_any_reason_is_termination_for_convenience(loaded):
    text = "\n".join(p["text"] for p in loaded[0])
    status = {m["check_id"]: m["status"] for m in MissingClauseDetector().detect(text)}
    assert status["customer-convenience-termination-parity"] == "MISSING"


def test_not_found_is_asked_again_when_a_heading_covers_the_topic():
    evidence = [{"chunk_id": f"c{i}", "text": "x", "metadata": {"section": s}} for i, s in enumerate("ABCDE")]
    asked = []

    class Generator:
        last_status, last_reasoning = "not_found", ""

        def generate(self, query, evidence):
            asked.append([c["metadata"]["section"] for c in evidence])
            return {"title": "found"} if len(asked) == 2 else None

    auditor = Auditor.__new__(Auditor)
    auditor.generator = Generator()
    auditor.retriever = SimpleNamespace(search=lambda **kwargs: evidence)
    assert auditor.audit("who owns it?", sections=["C"])["status"] == "supported"
    assert asked == [list("ABCDE"), ["C"]]
    asked[:] = [0, 0]
    assert auditor.audit("who owns it?")["status"] == "not_found" and len(asked) == 3  # no heading: one answer is enough


# ---------- uploads ----------

@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("DOCUMENTS_DIR", "REPORTS_DIR"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(main, name, tmp_path / name)

    async def no_audit(pdf_path, **kwargs):
        return {"report": {}}

    monkeypatch.setattr(main, "_run_pipeline", no_audit)
    monkeypatch.setattr(main, "ocr_available", lambda: False)
    return TestClient(main.app, raise_server_exceptions=False)


def _pdf(**save) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "1. FEES Customer shall pay")
    return doc.tobytes(**save)


@pytest.mark.parametrize("name", ["A" * 230 + ".pdf", "a:b?.pdf", "CON.pdf"])
def test_awkward_file_names_are_accepted(client, name):
    assert client.post("/api/upload", files={"file": (name, _pdf())}).status_code == 202


def test_a_locked_pdf_says_so(client):
    locked = _pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    answer = client.post("/api/upload", files={"file": ("locked.pdf", locked)})
    assert answer.status_code == 400 and "password" in answer.json()["detail"]


@pytest.mark.parametrize("content", [b"1. FEES\x00\x01 pay now", "1. FEES pay now".encode("utf-16-le")])
def test_text_after_a_nul_byte_is_not_lost(client, content):
    assert client.post("/api/upload", files={"file": ("a.txt", content)}).status_code == 202
    stored = next(main.DOCUMENTS_DIR.glob("*.pdf"))
    assert "pay now" in " ".join(load_pdf_with_notes(stored)[0][0]["text"].split())


def _docx(body: str, numbering: str = "") -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")
        if numbering:
            z.writestr("word/numbering.xml", f"<w:numbering {ns}>{numbering}</w:numbering>")
    return buffer.getvalue()


def test_docx_leaves_out_deleted_text_and_reads_content_controls():
    run = "<w:r><w:t>{}</w:t></w:r>"
    text = docx_to_text(_docx(
        f"<w:sdt><w:sdtContent><w:p>{run.format('IN A CONTROL')}</w:p></w:sdtContent></w:sdt>"
        f"<w:p><w:del><w:r><w:delText>DELETED</w:delText></w:r></w:del><w:ins>{run.format('INSERTED')}</w:ins>"
        f"<w:moveFrom>{run.format('MOVED')}</w:moveFrom>"
        "<w:r><w:rPr><w:strike/></w:rPr><w:t>STRUCK</w:t></w:r></w:p>"
    ))
    assert text == "IN A CONTROL\nINSERTED"


def test_docx_automatic_clause_numbers_are_read():
    levels = "".join(
        f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/></w:lvl>'
        for i, (fmt, text) in enumerate([("decimal", "%1."), ("decimal", "%1.%2"), ("lowerLetter", "(%3)")])
    )
    numbering = f'<w:abstractNum w:abstractNumId="0">{levels}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'

    def p(level, text):
        return (f'<w:p><w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                f"<w:r><w:t>{text}</w:t></w:r></w:p>")

    text = docx_to_text(_docx(
        p(0, "Fees") + p(1, "Customer shall pay.") + p(0, "Liability") + p(1, "Liability is capped.")
        + p(1, "The cap excludes:") + p(2, "fraud;") + p(2, "death."), numbering))
    assert text.splitlines() == [
        "1. Fees", "1.1 Customer shall pay.", "2. Liability", "2.1 Liability is capped.",
        "2.2 The cap excludes:", "(a) fraud;", "(b) death.",
    ]
    assert [h[1:] for h in find_section_headings(text)] == [("1", "Fees"), ("2", "Liability")]
