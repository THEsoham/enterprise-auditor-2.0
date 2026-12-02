"""
Scores pymupdf4llm and Docling on the same PDFs.
Run with a separate venv that has both installed (they are not app dependencies):
  <venv>/Scripts/python.exe qa/parser_eval/eval_parsers.py <pdf>...
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from metrics import score  # noqa: E402


def markdown_headings(md: str) -> list[str]:
    """'## 12. TERMINATION' and '**12. TERMINATION**' style headings, de-duplicated."""
    found = []
    for line in md.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line.strip())
        if m:
            heading = re.sub(r"[*_`]", "", m.group(1)).strip()
            if heading and heading not in found:
                found.append(heading)
    return found


def markdown_table_rows(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("|") and not re.match(r"^\|[\s:|-]+\|$", line):
            cells = [re.sub(r"<br>|[*_]", " ", c).strip() for c in line.strip("|").split("|")]
            rows.append([" ".join(c.split()) for c in cells])
    return rows


def run_pymupdf4llm(pdf: str) -> dict:
    import pymupdf4llm

    start = time.perf_counter()
    md = pymupdf4llm.to_markdown(pdf)
    seconds = time.perf_counter() - start
    return score("pymupdf4llm", md, markdown_headings(md), markdown_table_rows(md), seconds)


_converter = None


def run_docling(pdf: str) -> dict:
    global _converter
    from docling.document_converter import DocumentConverter

    if _converter is None:
        _converter = DocumentConverter()
    start = time.perf_counter()
    doc = _converter.convert(pdf).document
    seconds = time.perf_counter() - start

    md = doc.export_to_markdown()
    headings = []
    for item, _level in doc.iterate_items():
        label = str(getattr(item, "label", ""))
        if label.endswith("section_header") or label.endswith("title"):
            text = getattr(item, "text", "").strip()
            if text and text not in headings:
                headings.append(text)
    rows = []
    for table in doc.tables:
        frame = table.export_to_dataframe()
        rows.append([str(c) for c in frame.columns])
        rows += [[str(v) for v in r] for r in frame.values.tolist()]
    return score("docling", md, headings, rows, seconds)


results = []
for pdf in sys.argv[1:]:
    for runner in (run_pymupdf4llm, run_docling):
        try:
            results.append({"pdf": Path(pdf).name, **runner(pdf)})
        except Exception as exc:  # report a parser failure as a result, not a crash
            results.append({"pdf": Path(pdf).name, "parser": runner.__name__, "error": repr(exc)[:300]})

print(json.dumps(results, indent=2))
