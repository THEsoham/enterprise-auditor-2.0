import asyncio
import contextlib
import contextvars
import hashlib
import html
import json
import os
import re
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Optional

# Ensure UTF-8 output on Windows consoles to prevent charmap UnicodeEncodeError
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import pymupdf
from dotenv import load_dotenv
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import llm
from app.ingestion.docx_reader import docx_to_text, extract_docx_tables
from app.ingestion.pdf_loader import ocr_available
from app.ingestion.text_cleanup import strip_control
from app.pipeline.audit_pipeline import AuditPipeline, PIPELINE_VERSION
from app.debate.debate_graph import DebateEngine
from app.scoring.risk_scorer import RiskScorer
from app.verification.verifier import LAST_VERIFIER_USED

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS_DIR = PROJECT_ROOT / "data" / "documents"
REPORTS_DIR = PROJECT_ROOT / "data" / "reports"

load_dotenv(PROJECT_ROOT / ".env")

# Every audit resets and refills the shared vector index, so audits must not overlap
AUDIT_LOCK = asyncio.Lock()

# The contract currently loaded in the retrieval index; debates search this document
indexed_document: Optional[Path] = None

app = FastAPI(
    title="Enterprise Auditor 2.0 API",
    description="Autonomous Contract Auditing, AI Courtroom, and Visual Scanner",
    version="2.0.0",
)

# Enable CORS
# CORS = Cross-Origin Resource Sharing.
app.add_middleware(
    CORSMiddleware,
    # The frontend is served from this same app, so no other site needs access by default
    allow_origins=[o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Long work (an audit takes minutes on a local model) runs as a background job: the request
# returns a job id at once and the page asks /api/jobs/<id> until it is done. No single request
# then outlives a proxy's timeout (a Cloudflare tunnel closes requests after 100 seconds).
JOBS: dict[str, dict] = {}
# Finished jobs are kept this long, so a page that reconnects can still collect its result
JOB_TTL_SECONDS = 6 * 3600
# Running asyncio tasks, kept referenced so they are not garbage-collected mid-run
_job_tasks: set = set()
# The job whose task is running this code, so the audit lock can mark it as started
_current_job: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("current_job", default=None)


@contextlib.asynccontextmanager
async def _audit_lock():
    """Hold AUDIT_LOCK, and mark the current job as working: from then on it cannot be cancelled,
    because its model calls run in a thread that would carry on without the lock."""
    async with AUDIT_LOCK:
        job = JOBS.get(_current_job.get() or "")
        if job:
            job["working"] = True
        yield


def _forget_old_jobs() -> None:
    cutoff = time.time() - JOB_TTL_SECONDS
    for job_id in [j for j, job in JOBS.items() if job["finished"] and job["finished"] < cutoff]:
        JOBS.pop(job_id, None)


def _start_job(kind: str, label: str, work) -> JSONResponse:
    """Run `work()` (a coroutine function) in the background and answer 202 with its job id."""
    _forget_old_jobs()
    job_id = uuid.uuid4().hex
    JOBS[job_id] = {
        "kind": kind, "label": label, "status": "running",
        "started": time.time(), "finished": None, "result": None, "error": None,
        "working": False, "task": None,
    }

    async def runner():
        job = JOBS[job_id]
        _current_job.set(job_id)
        try:
            job["result"] = await work()
            job["status"] = "done"
        except asyncio.CancelledError:
            job["status"], job["error"] = "cancelled", f"{label} was cancelled."
        except HTTPException as error:
            job["status"], job["error"] = "error", str(error.detail)
        except Exception as error:
            traceback.print_exc()
            job["status"], job["error"] = "error", f"{label} failed: {error}"
        finally:
            job["finished"] = time.time()

    task = asyncio.create_task(runner())
    JOBS[job_id]["task"] = task
    _job_tasks.add(task)
    task.add_done_callback(_job_tasks.discard)
    return JSONResponse(status_code=202, content={"status": "processing", "job_id": job_id})


@app.get("/api/jobs/{job_id}")
async def job_status(job_id: str):
    """A background job's state; its result once done. Audits run one at a time, so a job may wait."""
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="This job is unknown or expired. Please upload the document again.")
    response = {
        "job_id": job_id,
        "status": job["status"],
        "elapsed_seconds": round((job["finished"] or time.time()) - job["started"]),
    }
    if job["status"] == "running":
        # Jobs started earlier and still running are ahead of this one (AUDIT_LOCK runs one at a time)
        response["ahead"] = sum(
            1 for other in JOBS.values() if other["status"] == "running" and other["started"] < job["started"]
        )
    elif job["status"] == "done":
        response["result"] = job["result"]
    else:
        response["error"] = job["error"]
    return response


@app.delete("/api/jobs/{job_id}")
async def cancel_job(job_id: str):
    """Drop a job that is still waiting for the audit lock (a debate the reader moved away from),
    so it does not hold up the uploads queued behind it. A job already working is left to finish."""
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="This job is unknown or expired.")
    if job["status"] == "running" and not job["working"] and job["task"]:
        job["task"].cancel()
        return {"cancelled": True}
    return {"cancelled": False, "status": job["status"]}


class DebateRequest(BaseModel):
    query: str
    max_rounds: Optional[int] = None
    # The stored file name of the contract being viewed (report "document_name"). Debates
    # search the retrieval index, which holds one contract at a time, so this says which.
    document: Optional[str] = None


@app.get("/api/health")
async def health_check():
    # The model server is a separate program (Ollama); say whether it answers and has the models
    model_server = await asyncio.to_thread(llm.server_status)
    return {
        "status": "online",
        "system": "Enterprise Auditor 2.0",
        "models": {
            "auditor": f"local {llm.auditor_model()}",
            "verifier": f"local {llm.verifier_model()}",
            "embeddings": f"local {llm.embedding_model()}",
        },
        "model_server": {"url": llm.base_url(), **model_server},
        "last_verifier_used": LAST_VERIFIER_USED.get("model") or None,
    }


def _safe_document_path(filename: str) -> Path:
    """Resolve a filename inside data/documents, rejecting path traversal."""
    path = (DOCUMENTS_DIR / Path(filename).name).resolve()
    if path.parent != DOCUMENTS_DIR.resolve():
        raise HTTPException(status_code=400, detail="Invalid filename.")
    return path


# Windows allows 260 characters for a whole path; a report adds "_audit_memo.md" to the name
MAX_STEM_CHARS = 100
WINDOWS_DEVICES = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)


def _safe_stem(filename: str) -> str:
    """
    The file name without its extension, as it can be stored on any system: characters Windows
    forbids become "_", and a long name is cut and marked, so two long names stay different.
    """
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(filename).stem).strip(" .")
    if len(stem) > MAX_STEM_CHARS:
        mark = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:8]
        stem = f"{stem[:MAX_STEM_CHARS].rstrip(' .')}_{mark}"
    return f"{stem}_file" if not stem or WINDOWS_DEVICES.match(stem) else stem


def _decode_text(content: bytes) -> str:
    """
    Decode an uploaded text file without silently dropping characters.
    Tries a byte-order mark, then UTF-8, then Windows-1252 (what Notepad and Word
    save as when a file is not UTF-8). Bytes that fit none of these become U+FFFD.
    """
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16")
    # UTF-16 without a mark: in Latin text every second byte is zero
    sample = content[:2000]
    if len(sample) >= 4 and sample.count(0) > len(sample) * 0.3:
        encoding = "utf-16-le" if sample[1::2].count(0) >= sample[::2].count(0) else "utf-16-be"
        return content.decode(encoding, errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _text_to_pdf(text: str, pdf_path: Path) -> None:
    """
    Render plain text into a paginated PDF. Long lines wrap and pages break on their own.
    PyMuPDF's Story layout switches to a built-in fallback font for any character the
    main font lacks, so symbols (₹, curly quotes) and other scripts (Hindi, Chinese,
    Arabic) are drawn instead of being replaced by dots.
    """
    body = html.escape(text or " ")
    story = pymupdf.Story(
        html=f"<p style='font-family: sans-serif; font-size: 10pt; white-space: pre-wrap;'>{body}</p>"
    )
    page_rect = pymupdf.paper_rect("a4")
    text_area = page_rect + (50, 50, -50, -50)

    writer = pymupdf.DocumentWriter(str(pdf_path))
    more = True
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(text_area)
        story.draw(device)
        writer.end_page()
    writer.close()


# Upload limits, enforced by the server (the page's own 50 MB check can be bypassed).
# A large contract takes minutes and most of a small server's memory to audit.
MAX_UPLOAD_MB = float(os.getenv("MAX_UPLOAD_MB", "50"))
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "150"))
# About 150 pages of contract text, for TXT, MD and DOCX uploads
MAX_TEXT_CHARS = int(os.getenv("MAX_TEXT_CHARS", "500000"))


async def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload in pieces and stop as soon as it is over the limit."""
    chunks, total = [], 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{Path(file.filename or 'This file').name} is larger than {MAX_UPLOAD_MB:g} MB.",
            )
        chunks.append(chunk)


def _inspect_pdf(content: bytes) -> dict:
    """{"pages": 0 for a file that is not a readable PDF, "locked": needs a password, "has_text": not only scans}"""
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            locked = bool(doc.needs_pass)
            has_text = not locked and any(page.get_text("text").strip() for page in doc)
            return {"pages": doc.page_count, "locked": locked, "has_text": has_text}
    except Exception:
        return {"pages": 0, "locked": False, "has_text": False}


def _public(report: dict) -> dict:
    """The report as the page gets it: without the measurement trace (qa/eval reads that from disk)."""
    return {k: v for k, v in report.items() if k != "diagnostics"}


def _saved_report(pdf_path: Path) -> Optional[dict]:
    """
    A previous audit of this exact file, unless it found nothing (e.g. an API outage)
    or was made by an older version of the pipeline, whose results may since have improved.
    """
    report_path = REPORTS_DIR / f"{pdf_path.stem}_audit.json"
    if not report_path.exists():
        return None
    with open(report_path, "r", encoding="utf-8") as f:
        report = json.load(f)
    if report.get("pipeline_version") != PIPELINE_VERSION:
        return None
    return report if report.get("findings") else None


async def _run_pipeline(
    pdf_path: Path,
    max_probes: int,
    display_name: Optional[str] = None,
    source_format: Optional[str] = None,
    tables: Optional[list] = None,
) -> dict:
    global indexed_document
    async with _audit_lock():
        pipeline = AuditPipeline(max_debate_rounds=int(os.getenv("MAX_DEBATE_ROUNDS", "2")))
        result = await asyncio.to_thread(
            pipeline.audit,
            pdf_path=pdf_path,
            max_probes=max_probes,
            display_name=display_name,
            source_format=source_format,
            tables=tables,
        )
        indexed_document = Path(pdf_path).resolve()
        return result


async def _index_while_locked(pdf_path: Path) -> None:
    """Load a contract into the retrieval index; the caller must hold AUDIT_LOCK."""
    global indexed_document
    pdf_path = Path(pdf_path).resolve()
    if indexed_document != pdf_path:
        await asyncio.to_thread(AuditPipeline(max_debate_rounds=1).index_document, pdf_path)
        indexed_document = pdf_path


@app.get("/api/sample/demo")
async def get_sample_demo_report():
    """Load the pre-computed sample contract audit on demand for demonstration."""
    pdf_path = DOCUMENTS_DIR / "sample_contract.pdf"
    sample_files = list(REPORTS_DIR.glob("sample_contract*_audit.json"))
    if sample_files:
        sample_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        with open(sample_files[0], "r", encoding="utf-8") as f:
            data = json.load(f)

        # No re-indexing here: a debate loads the contract it names itself, and waiting for
        # the index would stall this reply behind any audit that is running
        return {"report": _public(data)}

    if pdf_path.exists():
        res = await _run_pipeline(pdf_path, max_probes=5)
        return {"report": _public(res["report"])}

    raise HTTPException(status_code=404, detail="Sample contract not found.")


@app.post("/api/upload")
async def upload_document(file: UploadFile = File(...)):
    """Upload a new contract PDF/text document and run the autonomous audit pipeline."""
    allowed_exts = {".pdf", ".txt", ".docx", ".md"}
    original_name = Path(file.filename or "").name
    ext = Path(original_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Supported formats: PDF, TXT, DOCX, MD."
        )

    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)

    stem = _safe_stem(original_name)
    content = await _read_upload(file, int(MAX_UPLOAD_MB * 1024 * 1024))

    # Identical uploads share one stored file, so their audit can be reused
    content_id = hashlib.sha256(content).hexdigest()[:12]

    if ext == ".pdf":
        pdf = _inspect_pdf(content)
        if pdf["locked"]:
            raise HTTPException(
                status_code=400,
                detail=f"{original_name} is password-protected. Save a copy without the password and upload that.",
            )
        if not pdf["pages"]:
            raise HTTPException(status_code=400, detail=f"{original_name} could not be opened as a PDF.")
        pages = pdf["pages"]
        if pages > MAX_PDF_PAGES:
            raise HTTPException(
                status_code=413,
                detail=f"{original_name} has {pages} pages; this demo audits contracts of up to {MAX_PDF_PAGES} pages.",
            )
        # With Tesseract installed, scanned PDFs are read with OCR
        if not pdf["has_text"] and not ocr_available():
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{original_name} contains no readable text. Scanned PDFs are not supported yet; "
                    "please upload a PDF with selectable text."
                ),
            )

        dest_path = _safe_document_path(f"{stem}{ext}")
        if dest_path.exists() and dest_path.read_bytes() != content:
            dest_path = _safe_document_path(f"{stem}_{content_id}{ext}")
        if not dest_path.exists():
            dest_path.write_bytes(content)
    else:
        # The pipeline reads PDFs, so convert text/markdown/docx first
        try:
            text_str = strip_control(docx_to_text(content) if ext == ".docx" else _decode_text(content))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Could not read {original_name}: {e}")

        if not text_str.strip():
            raise HTTPException(status_code=400, detail=f"{original_name} contains no readable text.")
        if len(text_str) > MAX_TEXT_CHARS:
            raise HTTPException(
                status_code=413,
                detail=f"{original_name} is too long to audit here (over about {MAX_PDF_PAGES} pages of text).",
            )

        dest_path = _safe_document_path(f"{stem}_{content_id}_converted.pdf")
        if not dest_path.exists():
            _text_to_pdf(text_str, dest_path)

    saved_report = _saved_report(dest_path)
    if saved_report:
        # Answer at once, even while another audit holds the index: a debate on this
        # document loads it into the index itself
        return {
            "status": "success",
            "filename": original_name,
            "report": _public(saved_report),
            "message": f"Loaded the saved audit of {original_name}",
        }

    # DOCX tables are read straight from the file, since conversion flattens them
    docx_tables = None
    if ext == ".docx":
        try:
            docx_tables = [t.model_dump() for t in extract_docx_tables(content)]
        except Exception:
            docx_tables = None

    async def audit():
        result = await _run_pipeline(
            dest_path,
            max_probes=int(os.getenv("UPLOAD_MAX_PROBES", "16")),
            display_name=original_name,
            # Converted files have no real pages or signature images to analyse
            source_format=None if ext == ".pdf" else ext,
            tables=docx_tables,
        )
        return {
            "status": "success",
            "filename": original_name,
            "report": _public(result["report"]),
            "message": f"Successfully audited {original_name}",
        }

    # Minutes of work: answer now with a job id, and let the page poll /api/jobs/<id>
    return _start_job("audit", f"Audit of {original_name}", audit)


@app.post("/api/debate")
async def run_courtroom_debate(req: DebateRequest):
    """
    Run an interactive multi-turn AI Courtroom debate for a custom query.
    Local Auditor model ↔ local Skeptic model ↔ Auditor Rebuttal.
    """
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    document_path = None
    if req.document:
        document_path = _safe_document_path(req.document)
        if not document_path.exists():
            raise HTTPException(
                status_code=404,
                detail="This contract is no longer stored on the server. Upload it again to debate it.",
            )

    async def debate():
        return await _debate(query, document_path, req.max_rounds)

    # Each round is a model call or two; on a local model that can pass a proxy's timeout
    return _start_job("debate", "Debate", debate)


async def _debate(query: str, document_path: Optional[Path], max_rounds: Optional[int]) -> dict:
    # The index holds one contract at a time, and other visitors may have audited another since
    # this one, so load the contract being viewed first. Holding the lock keeps it in place.
    async with _audit_lock():
        if document_path:
            await _index_while_locked(document_path)
        max_rounds = max_rounds or int(os.getenv("MAX_DEBATE_ROUNDS", "2"))
        engine = DebateEngine(max_rounds=max(1, min(max_rounds, 4)))
        result = await asyncio.to_thread(engine.run, query=query)

    finding = result.get("finding") or {}
    verification = result.get("verification") or {}
    history = result.get("history") or []
    verdict = str(verification.get("verdict", "UNSUPPORTED")).upper()

    risk_score = RiskScorer().score(finding=finding, verification=verification) if finding else {}

    return {
        "query": query,
        "verdict": verdict,
        "status": result.get("final_status", verdict),
        "verifier_model": verification.get("verifier_model", ""),
        "finding": finding,
        "verification": verification,
        "history": history,
        "risk_score": risk_score,
        "plain_english": finding.get("plain_english", ""),
        "why_flagged": finding.get("why_flagged", verification.get("reasoning", "")),
        "suggested_negotiation": finding.get("suggested_negotiation", ""),
        "clause_balance": finding.get("clause_balance", {"is_asymmetric": False}),
        "evidence": finding.get("evidence", []),
    }


@app.get("/api/download/memo")
async def download_audit_memo(document: str):
    """Download the executive Markdown audit memo for the named contract."""
    memo_path = REPORTS_DIR / f"{Path(Path(document).name).stem}_audit_memo.md"
    if not memo_path.exists():
        raise HTTPException(status_code=404, detail="No audit memo found for this contract.")

    return FileResponse(
        path=memo_path,
        filename=memo_path.name,
        media_type="text/markdown",
    )


# Mount frontend static files
frontend_dir = PROJECT_ROOT / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
