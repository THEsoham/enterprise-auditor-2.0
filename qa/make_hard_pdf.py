"""
A harder version of the QA contract for comparing PDF parsers: typeset with PyMuPDF Story
(so it contains "fi"/"fl" ligatures), a running header and footer on every page, and the
fee table placed so it splits across a page break.
Run with the project venv: .venv/Scripts/python.exe qa/parser_eval/make_hard_pdf.py
"""
import sys
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "qa"))
from make_test_contract import BODY  # noqa: E402

OUT = Path(__file__).resolve().parent / "QA_Hard_Contract.pdf"

CSS = """
* { font-family: sans-serif; font-size: 10pt; }
h1 { font-size: 14pt; text-align: center; }
h2 { font-size: 11pt; margin-top: 9pt; margin-bottom: 3pt; }
p { margin-top: 2pt; margin-bottom: 4pt; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid black; padding: 4pt; }
"""


def build() -> None:
    page_rect = fitz.paper_rect("a4")
    # Shorter text area so the Schedule A table lands across a page break
    area = page_rect + (56, 70, -56, -270)
    story = fitz.Story(html=BODY, user_css=CSS)
    writer = fitz.DocumentWriter(str(OUT))
    more = True
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
    writer.close()

    doc = fitz.open(OUT)
    total = len(doc)
    for number, page in enumerate(doc, start=1):
        page.insert_text((56, 40), "CONFIDENTIAL - Northwind / Harbor Quill MSA", fontsize=8)
        page.insert_text((page_rect.width - 110, page_rect.height - 30), f"Page {number} of {total}", fontsize=8)
    doc.saveIncr()
    doc.close()
    print(OUT, total, "pages")


if __name__ == "__main__":
    build()
