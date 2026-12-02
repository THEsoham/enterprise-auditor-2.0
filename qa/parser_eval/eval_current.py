"""
Scores the app's current extraction (pdf_loader + semantic_chunker + table_extractor).
Run with the project venv: .venv/Scripts/python.exe qa/parser_eval/eval_current.py <pdf>...
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.chunking.semantic_chunker import chunk_pages  # noqa: E402
from app.ingestion.pdf_loader import load_pdf  # noqa: E402
from app.ingestion.table_extractor import TableExtractor  # noqa: E402
from metrics import score  # noqa: E402

results = []
for pdf in sys.argv[1:]:
    start = time.perf_counter()
    pages = load_pdf(pdf)
    chunks = chunk_pages(pages)
    tables = TableExtractor().extract_tables(pdf)
    seconds = time.perf_counter() - start

    text = "\n".join(p["text"] for p in pages)
    headings = []
    for c in chunks:
        if c.section and c.section not in headings:
            headings.append(c.section)
    rows = [r for t in tables for r in t.rows]
    results.append({"pdf": Path(pdf).name, **score("current (PyMuPDF + regex)", text, headings, rows, seconds)})

print(json.dumps(results, indent=2))
