"""
Shared scoring for the PDF parser comparison. Every parser is judged on the same things,
against the known contents of the QA contract (qa/make_test_contract.py BODY).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from make_test_contract import BODY  # noqa: E402

# Ground truth from the contract source
EXPECTED_HEADINGS = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h2>(.*?)</h2>", BODY)]
EXPECTED_CLAUSES = re.findall(r"<p>(\d+\.\d+) ", BODY)
EXPECTED_ROWS = [
    ["Platform subscription", "8,000", "Monthly"],
    ["Implementation services", "25,000", "One-time"],
    ["Premium support", "1,500", "Monthly"],
    ["API overage (per call above 1,000,000)", "0.40", "Monthly in arrears"],
]
HEADER_TEXT = "CONFIDENTIAL - Northwind"
LIGATURES = "ﬀﬁﬂﬃﬄ"
# Words that only read correctly when ligatures are handled
LIGATURE_WORDS = ["Confidential", "Definitions", "notify", "fifteen", "Effective", "profit"]


def _key(text: str) -> str:
    """Compare headings without case, punctuation or numbering style ("SCHEDULE A - FEES" ~ "SCHEDULE A. FEES")."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def score(name: str, text: str, headings: list[str], table_rows: list[list[str]], seconds: float) -> dict:
    found_keys = {_key(h) for h in headings}
    headings_found = [h for h in EXPECTED_HEADINGS if _key(h) in found_keys]
    # A heading is extra when it is not one of the contract's real headings
    extra = [h for h in headings if _key(h) not in {_key(e) for e in EXPECTED_HEADINGS}]

    clause_starts = set(re.findall(r"(?m)^\W{0,4}(\d{1,2}\.\d{1,2})\b", text))
    clauses_found = [c for c in EXPECTED_CLAUSES if c in clause_starts]

    def row_key(row):
        return [_key(c) for c in row]

    got_rows = [row_key(r) for r in table_rows]
    rows_found = [r for r in EXPECTED_ROWS if row_key(r) in got_rows]

    lowered = text.lower()
    return {
        "parser": name,
        "seconds": round(seconds, 2),
        "headings_found": f"{len(headings_found)}/{len(EXPECTED_HEADINGS)}",
        "headings_missing": [h for h in EXPECTED_HEADINGS if h not in headings_found],
        "extra_headings": extra[:8],
        "clause_numbers_at_line_start": f"{len(clauses_found)}/{len(EXPECTED_CLAUSES)}",
        "table_rows_intact": f"{len(rows_found)}/{len(EXPECTED_ROWS)}",
        "header_footer_leaks": text.count(HEADER_TEXT) + len(re.findall(r"Page \d+ of \d+", text)),
        "ligature_chars_left": sum(text.count(c) for c in LIGATURES),
        "ligature_words_readable": f"{sum(1 for w in LIGATURE_WORDS if w.lower() in lowered)}/{len(LIGATURE_WORDS)}",
    }
