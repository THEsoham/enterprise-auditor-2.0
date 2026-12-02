"""
Regression tests for problems found by running a contract with known answers
(qa/GROUND_TRUTH.md) through the full app.
"""
import pymupdf

from app.ingestion.pdf_loader import load_pdf, normalize_ligatures
from app.ingestion.signature_analyzer import BLOCK_HEADING, SignatureAnalyzer
from app.auditing.audit_planner import AuditPlanner
from app.auditing.contract_profile import find_effective_date
from app.auditing.missing_clauses import MissingClauseDetector
from app.auditing.obligation_extractor import ObligationExtractor, find_durations
from app.pipeline.audit_pipeline import section_outline
from app.scoring.risk_scorer import RiskScorer


def test_ligatures_become_plain_letters(tmp_path):
    assert normalize_ligatures("Conﬁdential notiﬁcation eﬀect") == "Confidential notification effect"

    # A PDF whose text holds a typeset "fi" ligature reads as plain letters
    # PyMuPDF's Story layout (also used to convert DOCX/TXT uploads) typesets "fi" as a ligature
    path = tmp_path / "lig.pdf"
    writer = pymupdf.DocumentWriter(str(path))
    device = writer.begin_page(pymupdf.paper_rect("a4"))
    story = pymupdf.Story(html="<p>Customer shall keep all Confidential Information confidential.</p>")
    story.place(pymupdf.Rect(50, 50, 500, 300))
    story.draw(device)
    writer.end_page()
    writer.close()

    raw = pymupdf.open(path)[0].get_text()
    text = load_pdf(path)[0]["text"]
    assert "ﬁ" in raw  # the test PDF really contains the ligature
    assert "ﬁ" not in text
    assert "Confidential Information" in text


def test_confidentiality_clause_found_through_ligatures():
    text = "8.1 Customer shall hold Provider's Conﬁdential Information in strict conﬁdence."
    detected = {m["check_id"]: m["status"] for m in MissingClauseDetector().detect(normalize_ligatures(text))}
    assert detected["confidentiality-clause-present"] == "PRESENT"


def test_signature_heading_with_role_in_brackets():
    for line, name, role in [
        ("For Northwind Lattice Systems Pvt. Ltd. (Provider)", "Northwind Lattice Systems Pvt. Ltd.", "Provider"),
        ('For and on behalf of Harbor Quill Retail Inc. ("Customer")', "Harbor Quill Retail Inc.", "Customer"),
        ("For Acme Ltd:", "Acme Ltd", None),
    ]:
        match = BLOCK_HEADING.match(line)
        assert match, line
        assert match.group(1).strip(" ,") == name
        assert match.group(2) == role
    assert not BLOCK_HEADING.match("For the avoidance of doubt, the Provider shall")


def test_partially_signed_contract_with_role_headings(tmp_path):
    path = tmp_path / "sig.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((56, 90), "IN WITNESS WHEREOF, the Parties have executed this Agreement.", fontsize=10)
    y = 150
    for heading, name, signed in [
        ("For Zenith Cloud LLC (Provider)", "Jane Doe", True),
        ("For Acme Retail Inc. (Customer)", "", False),
    ]:
        page.insert_text((56, y), heading, fontsize=10)
        if signed:
            shape = page.new_shape()
            start = pymupdf.Point(70, y + 40)
            shape.draw_bezier(start, start + (10, -20), start + (20, 20), start + (40, 0))
            shape.finish(color=(0, 0, 0.5), width=1.2, closePath=False)
            shape.commit()
        page.draw_line(pymupdf.Point(56, y + 55), pymupdf.Point(300, y + 55))
        page.insert_text((56, y + 75), f"Name: {name}", fontsize=10)
        page.insert_text((56, y + 90), "Title:", fontsize=10)
        y += 170
    doc.save(path)
    doc.close()

    report = SignatureAnalyzer().analyze(path, parties={"customer": "Acme Retail Inc.", "provider": "Zenith Cloud LLC"})
    assert report.overall_status == "PARTIALLY_EXECUTED"
    assert {p.party_role: p.signature_detected for p in report.parties} == {"Provider": True, "Customer": False}


def test_price_cap_checked_when_fees_are_in_a_table():
    detector = MissingClauseDetector()
    weak = (
        "Customer shall pay the fees set out in Schedule A. "
        "Provider may increase any fees at its sole discretion once in each contract year by up to "
        "twenty-five percent (25%) on thirty (30) days' notice.\nItem\nFee (USD)\nPlatform\n8,000\nMonthly"
    )
    assert {m["check_id"]: m["status"] for m in detector.detect(weak)}["price-increase-cap"] == "VAGUE"

    fair = "Customer shall pay the fees set out in Schedule A. Fees may increase by no more than 3% per year."
    assert {m["check_id"]: m["status"] for m in detector.detect(fair)}["price-increase-cap"] == "PRESENT"

    no_cap = "Customer shall pay the fees set out in Schedule A within thirty (30) days."
    assert {m["check_id"]: m["status"] for m in detector.detect(no_cap)}["price-increase-cap"] == "MISSING"


def test_duration_labels_are_clean():
    labels = [label for label, _ in find_durations("notify within forty-eight (48) hours and pay within thirty (30) days")]
    assert labels == ["48 hours", "30 days"]


def test_deadlines_name_the_right_party_and_kind():
    text = (
        "3.1 All invoices are payable within fifteen (15) days of the invoice date. "
        "11.1 Provider's total aggregate liability arising out of or relating to this Agreement shall not exceed "
        "the fees actually paid by Customer in the one (1) month immediately preceding the claim. "
        "12.1 Provider may terminate this Agreement for convenience at any time on seven (7) days' written notice to Customer."
    )
    timeline = {t.period_label: t for t in ObligationExtractor().extract(text).timeline}
    assert (timeline["15 days"].party, timeline["15 days"].kind) == ("Customer", "duty")
    assert timeline["1 month"].party == "Provider"
    assert (timeline["7 days"].party, timeline["7 days"].kind) == ("Provider", "right")


def test_one_sided_core_risks_are_deal_breakers():
    scorer = RiskScorer()
    one_sided = {"is_asymmetric": True}
    liability = {
        "finding_type": "risk", "category": "liability", "severity": "high",
        "title": "Provider's liability is capped at one month's fees; Customer's liability is unlimited",
        "claim": "Provider's liability is capped at one month of fees.",
        "clause_balance": one_sided,
    }
    assert scorer.classify_bucket(liability, "ACCEPTED", "high", 80) == "deal_breaker"

    indemnity = {
        "finding_type": "risk", "category": "indemnification", "severity": "high",
        "title": "Customer indemnifies Provider", "claim": "Customer must indemnify Provider for all claims.",
        "clause_balance": one_sided,
    }
    assert scorer.classify_bucket(indemnity, "ACCEPTED", "high", 80) == "deal_breaker"

    # A one-sided term outside the core areas stays a watch-out
    publicity = {
        "finding_type": "risk", "category": "publicity", "severity": "high",
        "title": "Provider may list Customer as a client", "claim": "Provider may name Customer in client lists.",
        "clause_balance": one_sided,
    }
    assert scorer.classify_bucket(publicity, "ACCEPTED", "high", 80) == "watch_out"


def test_topics_absent_from_the_contract_are_reported_not_found():
    chunks = [
        {"chunk_id": "chunk-0001", "text": "12. TERMINATION Provider may terminate for convenience on seven days' notice.",
         "section": "12. TERMINATION", "page_number": 1, "metadata": {}},
        {"chunk_id": "chunk-0002", "text": "4. SERVICE LEVELS Provider shall make the Services available 99.9% of the time.",
         "section": "4. SERVICE LEVELS", "page_number": 1, "metadata": {}},
    ]
    plan = AuditPlanner().create_plan(chunks, contract_type="services")
    absent = {t["target_area"] for t in plan.absent_topics}
    assert "Audit Rights & Verification" in absent
    assert all(t["outcome"] == "not_found" for t in plan.absent_topics)
    probe_ids = {p.probe_id for p in plan.probes}
    assert {"probe-termination", "probe-service-levels"} <= probe_ids


def test_effective_date_is_read_from_the_opening():
    assert find_effective_date('entered into as of 1 January 2027 (the "Effective Date")') == "1 January 2027"
    assert find_effective_date("This Agreement dated March 3, 2026") == "March 3, 2026"
    assert find_effective_date("as of the Effective Date, the parties agree") == ""


def test_section_outline_lists_each_heading_once_with_its_page():
    chunks = [
        {"section": "1. DEFINITIONS", "page_number": 1},
        {"section": "1. DEFINITIONS", "page_number": 1},
        {"section": "2. TERM", "page_number": 2},
        {"section": None, "page_number": 2},
    ]
    assert section_outline(chunks) == [
        {"title": "1. DEFINITIONS", "page": 1},
        {"title": "2. TERM", "page": 2},
    ]


def test_quote_across_sub_clauses_without_the_clause_number_is_grounded():
    from app.verification.grounding import quote_in_text

    text = (
        "2.1 This Agreement continues for an initial term of three (3) years.\n"
        "2.2 Upon expiry of the Initial Term, this Agreement shall automatically renew."
    )
    joined = "This Agreement continues for an initial term of three (3) years. Upon expiry of the Initial Term, this Agreement shall automatically renew."
    assert quote_in_text(joined, text)
    # Changed words are still rejected
    assert not quote_in_text("This Agreement continues for an initial term of five (5) years.", text)
    # Decimal figures inside a sentence are not clause numbers
    assert quote_in_text("available 99.9% of the time", "Provider shall make the Services available 99.9% of the time.")


def _cross_reference_contract():
    from app.chunking.semantic_chunker import chunk_pages

    filler = "The Provider shall perform the Services with reasonable skill and care. " * 30
    pages = [
        {"page_number": 1, "text": (
            "4. DATA\n4.1 Provider shall host Customer Data in India.\n"
            f"4.2 {filler}\n"
            "4.3 Provider may retain backups for ninety (90) days, save as provided in paragraph 9.1.\n"
            "9. RETENTION\n9.1 Backups of Customer Data are deleted after one (1) year.\n"
        )},
        {"page_number": 2, "text": (
            "12. TERMINATION\n12.4 On termination Customer Data is handled under Clause 4.3, and fees "
            "are refunded as set out in 16.2 below. Service credits are 1.5 times the shortfall at 99.9% uptime.\n"
            "16. REFUNDS\n16.1 Fees are non-refundable.\n16.2 Prepaid fees for unused months are refunded.\n"
        )},
    ]
    return [c.model_dump() for c in chunk_pages(pages, max_chars=600)]


def test_references_find_bare_numbers_and_skip_decimals():
    from app.retrieval.retriever import referenced_clauses

    known = {"4.3", "16.2", "9.1"}
    text = "handled under Clause 4.3, refunded as set out in 16.2 below, paragraph 9.1, at 1.5 times and 99.9% uptime"
    # "1.5" is not a clause in this contract, so it is ignored
    assert referenced_clauses(text, known) == ["4.3", "16.2", "9.1"]
    # A percentage is never a reference, even when a clause with that number exists
    assert "99.9" not in referenced_clauses(text, known | {"99.9"})
    # A clause's own label at the start of a line is not a reference to itself
    assert referenced_clauses("4.3 Provider may retain backups.", {"4.3"}) == []


def test_reference_reaches_the_exact_sub_clause_and_follows_the_chain(monkeypatch):
    from app.retrieval.retriever import Retriever

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    chunks = _cross_reference_contract()
    retriever = Retriever()
    retriever.index_chunks(chunks)

    section_4 = [c for c in chunks if c["section"] == "4. DATA"]
    assert len(section_4) >= 2, "section 4 must be split for this test"
    clause_43 = next(c for c in section_4 if "4.3 Provider may retain" in c["text"])
    assert clause_43["chunk_id"] != section_4[0]["chunk_id"]

    termination = next(c for c in chunks if "12.4 On termination" in c["text"])
    expanded = retriever.expand_context([{
        "chunk_id": termination["chunk_id"], "text": termination["text"], "metadata": termination["metadata"],
    }])
    added = {c["chunk_id"]: c.get("context", "") for c in expanded[1:]}

    # Clause 4.3 is reached in the piece of section 4 where it starts, not section 4's first piece
    assert clause_43["chunk_id"] in added and "Clause 4.3" in added[clause_43["chunk_id"]]
    # A bare "16.2 below" is linked
    refunds = next(c for c in chunks if "16.2 Prepaid" in c["text"])
    assert refunds["chunk_id"] in added or refunds["chunk_id"] == termination["chunk_id"]
    # Second hop: 4.3 says "paragraph 9.1"
    retention = next(c for c in chunks if "9.1 Backups" in c["text"])
    assert retention["chunk_id"] in added
    assert f"referred to by {clause_43['chunk_id']}" in added[retention["chunk_id"]]


def test_header_stamped_after_the_body_is_still_removed(tmp_path):
    """A header drawn last comes out at the end of the page text, but it sits at the top of the page."""
    path = tmp_path / "stamped.pdf"
    doc = pymupdf.open()
    for number in range(1, 5):
        page = doc.new_page()
        page.insert_text((56, 150), f"{number}.1 Body clause number {number} of the agreement.", fontsize=10)
        page.insert_text((56, 40), "CONFIDENTIAL - Acme / Zenith MSA", fontsize=8)   # stamped after the body
        page.insert_text((450, 812), f"Page {number} of 4", fontsize=8)
    doc.save(path)
    doc.close()

    pages = load_pdf(path)
    text = "\n".join(p["text"] for p in pages)
    assert "CONFIDENTIAL" not in text
    assert "Page 1 of 4" not in text
    assert all(f"{n}.1 Body clause" in text for n in range(1, 5))


def _table_with_row_on_next_page(path):
    """A ruled fee table whose last row lands alone at the top of the next page, without ruling."""
    from tests.test_table_extractor import _ruled_table

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 80), "SCHEDULE A - FEES", fontsize=11)
    _ruled_table(page, 50, 600, [["Item", "Fee", "Billing"], ["Platform", "8,000", "Monthly"], ["Support", "1,500", "Monthly"]])
    page.insert_text((450, 812), "Page 1 of 2", fontsize=8)
    page = doc.new_page()
    # The carried-over row: same columns, no lines drawn around it
    for column, value in enumerate(["API overage", "0.40", "Monthly in arrears"]):
        page.insert_text((54 + column * 150, 74), value, fontsize=9)
    page.insert_text((50, 200), "IN WITNESS WHEREOF the parties have signed.", fontsize=10)
    doc.save(path)
    doc.close()
    return path


def test_table_row_carried_to_the_next_page_is_kept(tmp_path):
    from app.ingestion.table_extractor import TableExtractor

    tables = TableExtractor().extract_tables(_table_with_row_on_next_page(tmp_path / "carried.pdf"))
    assert len(tables) == 1
    assert tables[0].rows == [["Platform", "8,000", "Monthly"], ["Support", "1,500", "Monthly"],
                              ["API overage", "0.40", "Monthly in arrears"]]


def test_tables_reach_the_text_as_markdown_rows(tmp_path):
    from app.ingestion.table_extractor import TableExtractor
    from app.ingestion.table_text import inject_tables

    path = _table_with_row_on_next_page(tmp_path / "carried.pdf")
    pages = load_pdf(path)
    tables = [t.model_dump() for t in TableExtractor().extract_tables(path)]
    assert inject_tables(pages, tables) == 4

    page_1 = pages[0]["text"].split("\n")
    assert "| Item | Fee | Billing |" in page_1
    assert "| Platform | 8,000 | Monthly |" in page_1
    assert "| API overage | 0.40 | Monthly in arrears |" in pages[1]["text"].split("\n")
    # Text around the table is untouched
    assert "SCHEDULE A - FEES" in pages[0]["text"]
    assert "IN WITNESS WHEREOF the parties have signed." in pages[1]["text"]


def test_rows_that_do_not_line_up_are_left_alone():
    from app.ingestion.table_text import inject_tables

    pages = [{"page_number": 1, "text": "Fees\nPlatform\n8,000\nMonthly"}]
    tables = [{"page_number": 1, "headers": [], "rows": [["Platform", "9,999", "Monthly"]]}]
    assert inject_tables(pages, tables) == 0
    assert pages[0]["text"] == "Fees\nPlatform\n8,000\nMonthly"


def test_exact_sentences_are_kept_from_a_partly_altered_quote():
    from app.verification.grounding import ground_evidence

    chunk = {
        "chunk_id": "chunk-0003", "metadata": {"section": "2. TERM AND RENEWAL", "page_number": 1},
        "text": (
            "2.1 This Agreement continues for an initial term of three (3) years\n(the \"Initial Term\").\n"
            "2.2 Upon expiry of the Initial Term, this Agreement shall automatically renew for successive "
            "renewal terms of three (3) years each."
        ),
    }
    # The AI changed a word in the first sentence ("an" -> "a fixed"), so only the second is exact
    altered = (
        "This Agreement continues for a fixed initial term of three (3) years. Upon expiry of the Initial Term, "
        "this Agreement shall automatically renew for successive renewal terms of three (3) years each."
    )
    result = ground_evidence({"evidence": [{"quote": altered, "chunk_id": "chunk-0003", "page": 1}]}, [chunk])
    assert [e["quote"] for e in result["grounded"]] == [
        "Upon expiry of the Initial Term, this Agreement shall automatically renew for successive "
        "renewal terms of three (3) years each."
    ]
    assert result["grounded"][0]["trimmed_from"] == altered
    assert result["ungrounded"] == []

    # A quote with no exact sentence at all is still rejected
    invented = "Either party may terminate on thirty days' notice. Fees are refundable on demand at any time."
    result = ground_evidence({"evidence": [{"quote": invented}]}, [chunk])
    assert result["grounded"] == [] and len(result["ungrounded"]) == 1


def test_service_level_probe_does_not_lead_the_ai_to_call_credits_a_risk():
    # "Are credits the Customer's only remedy?" made every audit file a plain SLA as a risk
    from app.auditing.audit_planner import AuditPlanner
    from app.auditing.finding_generator import FINDING_RULES

    probe = next(t for t in AuditPlanner.GENERIC_PROBE_TEMPLATES if t["probe_id"] == "probe-service-levels")
    assert "only remedy" not in probe["query_template"]
    assert "sole or exclusive remedy" in probe["query_template"]
    assert "not what it leaves out" in FINDING_RULES


def test_a_mutual_clause_is_never_a_deal_breaker_for_being_one_sided():
    # The sample contract's cap reads "EACH PARTY'S AGGREGATE LIABILITY ...": a low cap is a
    # watch-out, but the AI called it asymmetric and the core-area rule made it a deal-breaker
    from app.scoring.risk_scorer import RiskScorer

    mutual = {
        "category": "limitation of liability", "finding_type": "risk",
        "title": "Liability capped at three months of fees",
        "clause_balance": {"is_asymmetric": True},
        "evidence": [
            {"quote": "EACH PARTY’S AGGREGATE LIABILITY ... SHALL NOT EXCEED THE FEES PAID"},
            {"quote": "NEITHER PARTY SHALL BE LIABLE FOR INDIRECT DAMAGES"},
        ],
    }
    one_sided = {**mutual, "evidence": [
        {"quote": "Provider may terminate this Agreement for convenience at any time"},
        {"quote": "Either Party may terminate for material breach"},
    ]}
    scorer = RiskScorer()
    assert scorer.classify_bucket(mutual, "ACCEPTED", "high", 80) == "watch_out"
    # One quote binding only one side is enough to keep the escalation
    assert scorer.classify_bucket(one_sided, "ACCEPTED", "high", 80) == "deal_breaker"


def test_indemnities_given_by_both_sides_are_not_a_deal_breaker():
    # Sample contract 8.1/8.2: each side covers the claims it controls. The AI called it
    # "asymmetric" every run; Northwind 10.1, where only the Customer indemnifies, stays one.
    from app.scoring.risk_scorer import RiskScorer

    base = {"category": "indemnification", "finding_type": "risk",
            "title": "Asymmetric indemnification obligations favoring the Provider",
            "clause_balance": {"is_asymmetric": True}}
    reciprocal = {**base, "evidence": [
        {"quote": "Provider shall defend Customer against a third-party claim alleging that the Services infringe"},
        {"quote": "Customer shall defend Provider against third-party claims arising from Customer Data"},
    ]}
    one_way = {**base, "evidence": [
        {"quote": "Customer shall indemnify, defend and hold harmless Provider from any and all claims"},
    ]}
    scorer = RiskScorer()
    assert scorer.classify_bucket(reciprocal, "ACCEPTED", "high", 80) == "watch_out"
    assert scorer.classify_bucket(one_way, "ACCEPTED", "high", 80) == "deal_breaker"
