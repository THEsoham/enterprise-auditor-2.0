"""
Checks for what plain text extraction and page-by-page chunking used to miss:
running headers/footers, struck-through text, symbol-font ₹ signs, scanned pages,
comments, heading styles other than "10. TERMINATION", annexes, clauses split by a
page break, cross-references, and findings dropped without a warning.
"""

import pymupdf
import pytest

from app.chunking.chunk_models import page_of_quote
from app.chunking.semantic_chunker import chunk_pages, find_section_headings, search_text
from app.ingestion import pdf_loader
from app.ingestion.pdf_loader import load_pdf_with_notes
from app.pipeline.audit_pipeline import coverage_warnings
from app.retrieval.bm25 import BM25Index
from app.retrieval.retriever import Retriever, referenced_keys, section_key


@pytest.fixture
def redlined_pdf(tmp_path, monkeypatch):
    """Four pages with a running header and footer, struck text, a ₹ sign, a comment and a blank page."""
    monkeypatch.setattr(pdf_loader, "ocr_available", lambda: False)
    doc = pymupdf.open()
    for n in range(1, 5):
        page = doc.new_page()
        page.insert_text((72, 40), "ACME CONFIDENTIAL - Master Agreement", fontsize=9)
        page.insert_text((72, 140), f"{n}. SECTION {n}", fontsize=11)
        page.insert_text((72, 160), "Provider shall pay the fee within 30 days.", fontsize=11)
        page.insert_text((72, 800), f"Page {n} of 5", fontsize=9)

    first = doc[0]
    first.insert_text((72, 180), "Customer may terminate on 90 days notice.", fontsize=11)
    words = [w for w in first.get_text("words") if w[4] in ("90", "days") and 175 < w[3] < 190]
    top, bottom = words[0][1], words[0][3]
    middle = top + (bottom - top) * 0.55
    first.draw_line((min(w[0] for w in words), middle), (max(w[2] for w in words), middle))

    # An underline and a table border must not count as strike-through
    provider = next(w for w in first.get_text("words") if w[4] == "Provider")
    first.draw_line((provider[0], provider[3] - 0.5), (provider[2], provider[3] - 0.5))
    first.draw_line((60, 168), (500, 168))

    first.insert_text((72, 200), "Fee: ", fontname="helv", fontsize=11)
    first.insert_text((100, 200), "n", fontname="zadb", fontsize=11)
    first.insert_text((108, 200), "85,000", fontsize=11)

    doc[1].add_text_annot((300, 300), "Please confirm this fee with legal")
    blank = doc.new_page()
    blank.draw_rect(pymupdf.Rect(100, 100, 200, 200), fill=(0, 0, 0))

    path = tmp_path / "redlined.pdf"
    doc.save(path)
    return path


def test_running_headers_footers_and_page_numbers_are_removed(redlined_pdf):
    pages, notes = load_pdf_with_notes(redlined_pdf)
    text = "\n".join(p["text"] for p in pages)
    assert "ACME CONFIDENTIAL" not in text and "Page 1 of 5" not in text
    # Contract text that repeats on every page, but not in the margins, is kept
    assert all("Provider shall pay the fee within 30 days." in p["text"] for p in pages[1:4])
    assert notes["removed_header_footer_lines"] == 8


def test_struck_through_text_is_left_out_but_underlines_are_not(redlined_pdf):
    pages, notes = load_pdf_with_notes(redlined_pdf)
    assert "Customer may terminate on notice." in pages[0]["text"]
    assert "Provider shall pay the fee within 30 days." in pages[0]["text"]
    assert notes["struck_text"] == [{"page": 1, "text": "90 days"}]


def test_symbol_font_rupee_sign_is_restored_in_page_text(redlined_pdf):
    pages, _ = load_pdf_with_notes(redlined_pdf)
    assert "Fee: ₹85,000" in pages[0]["text"]


def test_comments_and_unreadable_pages_are_reported(redlined_pdf):
    _, notes = load_pdf_with_notes(redlined_pdf)
    assert notes["comments"] == [{"page": 2, "type": "Text", "text": "Please confirm this fee with legal"}]
    assert notes["pages_without_text"] == [5]

    warnings = coverage_warnings(notes, [])
    assert any("page 5" in w and "not audited" in w for w in warnings)
    assert any("Struck-through text on page 1" in w for w in warnings)
    assert any("1 reviewer comment" in w for w in warnings)


def test_sample_contract_text_is_unchanged_apart_from_rupee_signs():
    from pathlib import Path

    pdf = Path(__file__).resolve().parent.parent / "data" / "documents" / "sample_contract.pdf"
    pages, notes = load_pdf_with_notes(pdf)
    with pymupdf.open(pdf) as doc:
        plain = [page.get_text("text").strip() for page in doc]
    assert [p["text"] for p in pages[1:]] == plain[1:]
    assert pages[0]["text"].replace("₹", "I") == plain[0]
    assert notes["removed_header_footer_lines"] == 0 and not notes["struck_text"]


def _headings(text):
    return [(label, title) for _, label, title in find_section_headings(text)]


def test_other_heading_styles_become_sections():
    text = (
        "MASTER AGREEMENT\nThis Agreement is made between Acme Ltd and Beta Pvt. Ltd.\n"
        "ARTICLE 1 – DEFINITIONS\n1.1 \"Fees\" means the amounts in Schedule A.\n"
        "Article II: Payment\nCustomer shall pay within 30 days, subject to Section 9.2 and as set out in\n"
        "Schedule B. Late fees apply.\nSection 9.2 shall survive termination.\n"
        "3. Limitation of Liability\nLiability is capped, except as stated in Clause 4.\n"
        "Clause 4. Exceptions\nThe cap does not apply to fraud.\n"
        "Hyderabad, Telangana, India\nSCHEDULE A\nPricing\n"
        "Annexure 2 – Service Levels\nUptime 99.9%.\nExhibit B attached hereto lists contacts."
    )
    assert _headings(text) == [
        ("ARTICLE 1", "DEFINITIONS"),
        ("Article II", "Payment"),
        ("3", "Limitation of Liability"),
        ("Clause 4", "Exceptions"),
        ("SCHEDULE A", ""),
        ("Annexure 2", "Service Levels"),
    ]


def test_annex_pages_get_their_own_section_not_the_last_one():
    pages = [
        {"page_number": 1, "text": "20. MISCELLANEOUS\nThis Agreement is the entire agreement."},
        {"page_number": 2, "text": "SCHEDULE A\nStandard tier: ₹85,000 per month."},
    ]
    sections = [(c.section, c.page_number) for c in chunk_pages(pages)]
    assert sections == [("20. MISCELLANEOUS", 1), ("SCHEDULE A", 2)]


def test_clause_over_a_page_break_is_one_chunk_with_each_quote_on_its_page():
    pages = [
        {"page_number": 3, "text": "9. LIABILITY\nProvider's total liability is capped at the fees paid"},
        {"page_number": 4, "text": "in the twelve months before the claim. This cap does not apply to fraud."},
    ]
    chunks = [c.model_dump() for c in chunk_pages(pages)]
    assert len(chunks) == 1
    chunk = chunks[0]
    assert (chunk["page_number"], chunk["end_page"]) == (3, 4)
    assert page_of_quote(chunk, "capped at the fees paid in the twelve months") == 3
    assert page_of_quote(chunk, "This cap does not apply to fraud.") == 4


def test_later_pieces_of_a_long_section_are_searchable_by_its_heading():
    long_text = "9. LIMITATION OF LIABILITY\n" + "Damages are excluded for lost profits. " * 80
    chunks = [c.model_dump() for c in chunk_pages([{"page_number": 1, "text": long_text}])]
    assert len(chunks) >= 2
    assert search_text(chunks[1]).startswith("9. LIMITATION OF LIABILITY\n")
    assert search_text(chunks[0]) == chunks[0]["text"]

    bm25 = BM25Index()
    bm25.index(chunks)
    hits = {hit["chunk_id"] for hit in bm25.search("limitation liability", top_k=5)}
    assert chunks[1]["chunk_id"] in hits


def test_section_keys_and_references():
    assert section_key("12. TERMINATION") == ("num", "12")
    assert section_key("ARTICLE XII. Payment") == ("num", "12")
    assert section_key("SCHEDULE B") == ("annex", "B")
    assert section_key("A. Description of Vehicle") is None
    assert referenced_keys("subject to Section 9.2, Clause 4 and Schedule B; in Section in") == [
        ("num", "9"), ("num", "4"), ("annex", "B"),
    ]


def test_search_adds_the_rest_of_a_split_section_and_what_it_refers_to(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    liability = "Provider's liability is capped at the fees paid. " * 60
    pages = [
        {"page_number": 1, "text": f"1. FEES\nCustomer shall pay the fees in Schedule B.\n9. LIABILITY\n{liability}"
                                   "This cap does not apply to claims under Clause 4."},
        {"page_number": 2, "text": "4. INDEMNITY\nProvider shall indemnify Customer.\nSCHEDULE B\nFees: ₹85,000 per month."},
    ]
    chunks = [c.model_dump() for c in chunk_pages(pages)]
    retriever = Retriever()
    retriever.index_chunks(chunks)

    def as_result(chunk):
        return {"chunk_id": chunk["chunk_id"], "text": chunk["text"], "metadata": chunk["metadata"]}

    liability_start = next(c for c in chunks if c["section"] == "9. LIABILITY")
    expanded = retriever.expand_context([as_result(liability_start)])
    assert [(c["metadata"]["section"], bool(c.get("context"))) for c in expanded] == [
        ("9. LIABILITY", False), ("9. LIABILITY", True), ("4. INDEMNITY", True),
    ]

    fees = next(c for c in chunks if c["section"] == "1. FEES")
    expanded = retriever.expand_context([as_result(fees)])
    assert [c["metadata"]["section"] for c in expanded] == ["1. FEES", "SCHEDULE B"]


def test_dropped_findings_are_reported_not_silently_lost():
    dropped = [
        {"target_area": "Termination", "verdict": "UNSUPPORTED", "reason": "unverified"},
        {"target_area": "Publicity", "verdict": "REJECTED", "reason": "rejected"},
        {"target_area": "Liability", "verdict": "ERROR", "reason": "error"},
    ]
    warnings = coverage_warnings({}, dropped)
    assert len(warnings) == 2
    assert "Termination" in warnings[0] and "Review these areas manually" in warnings[0]
    assert "Liability" in warnings[1] and "could not run" in warnings[1]
