import sys
import time
from pathlib import Path
from typing import Optional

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

from app import diagnostics
from app.ingestion.pdf_loader import load_pdf_with_notes
from app.ingestion.table_extractor import TableExtractor
from app.ingestion.table_text import inject_tables
from app.ingestion.signature_analyzer import SignatureAnalyzer
from app.chunking.semantic_chunker import chunk_pages, search_text
from app.retrieval.contextualizer import add_context
from app.retrieval.retriever import Retriever
from app.retrieval.bm25 import BM25Index
from app.auditing.audit_planner import AuditPlanner, AuditProbe
from app.auditing.contract_profile import JOB_TYPES, profile_contract
from app.auditing.job_facts import JobFactsExtractor, company_name
from app.auditing.missing_clauses import MissingClauseDetector
from app.auditing.obligation_extractor import ObligationExtractor
from app.debate.debate_graph import DebateEngine
from app.verification.numbers import conflicting_figures
from app.scoring.risk_scorer import RiskScorer
from app.scoring.health_score import HealthScore
from app.graph.graph_builder import GraphBuilder
from app.reports.report_builder import ReportBuilder
from app.reports.json_exporter import JsonExporter
from app.reports.markdown_exporter import MarkdownExporter


# Bump when extraction, chunking or retrieval changes, so audits saved by an older
# version are run again instead of being served from the cache (see main._saved_report)
PIPELINE_VERSION = "2.12"


def _pages_label(pages: list[int]) -> str:
    return ("page " if len(pages) == 1 else "pages ") + ", ".join(str(p) for p in pages)


def coverage_warnings(notes: dict, dropped: list[dict]) -> list[str]:
    """
    Plain-English warnings about anything the audit could not read or check, so a
    clean-looking report never hides missing coverage.
    """
    warnings = []

    if notes.get("pages_without_text"):
        warnings.append(
            f"No text could be read from {_pages_label(notes['pages_without_text'])} (probably scanned images), "
            "so those pages were not audited and missing-clause results may be wrong. "
            "Upload a PDF with selectable text to audit them."
        )
    if notes.get("ocr_pages"):
        warnings.append(
            f"{_pages_label(notes['ocr_pages']).capitalize()} were scanned images and were read with OCR; "
            "quotes from them may contain recognition errors."
        )
    struck_pages = sorted({s["page"] for s in notes.get("struck_text", [])})
    if struck_pages:
        warnings.append(
            f"Struck-through text on {_pages_label(struck_pages)} was treated as deleted and left out of the audit."
        )
    comments = notes.get("comments", [])
    if comments:
        warnings.append(
            f"The PDF has {len(comments)} reviewer comment(s) on {_pages_label(sorted({c['page'] for c in comments}))}. "
            "Comments are not contract text and were not audited."
        )

    orders = notes.get("ai_instructions", [])
    if orders:
        warnings.append(
            f"Warning: this document contains text that tries to give orders to an AI reviewer, on "
            f"{_pages_label(sorted({o['page'] for o in orders}))}: \"{orders[0]['text'][:160]}\". It was left out of the "
            "audit. Ask the other party why it is there."
        )
    conflicts = notes.get("conflicting_figures", [])
    if conflicts:
        warnings.append(
            "The words and digits of a figure disagree: " + ", ".join(f'"{c}"' for c in conflicts[:5])
            + ". Have this corrected before signing; the audit cannot know which one is meant."
        )
    hidden = notes.get("hidden_text", [])
    if hidden:
        warnings.append(
            f"{_pages_label(sorted({h['page'] for h in hidden})).capitalize()}: some text is invisible or too small "
            f"to read: \"{hidden[0]['text'][:160]}\"."
        )

    unverified = [d for d in dropped if d["reason"] == "unverified"]
    if unverified:
        areas = ", ".join(d["target_area"] for d in unverified)
        warnings.append(
            f"{len(unverified)} possible issue(s) were found but removed because their quoted evidence could not "
            f"be matched to the contract text: {areas}. Review these areas manually."
        )
    failed = [d for d in dropped if d["reason"] == "error"]
    if failed:
        areas = ", ".join(d["target_area"] for d in failed)
        warnings.append(f"{len(failed)} check(s) could not run because of an error, so they were not audited: {areas}.")

    return warnings


def section_outline(chunks: list[dict]) -> list[dict]:
    """Each section heading once, in reading order, with the page it starts on."""
    outline, seen = [], set()
    for chunk in chunks:
        title = (chunk.get("section") or "").strip()
        if title and title not in seen:
            seen.add(title)
            outline.append({"title": title, "page": int(chunk.get("page_number") or 1)})
    return outline


def keep_grounded_finding(finding: dict, verification: dict) -> dict:
    """
    A small local Skeptic often calls a finding "unsupported" even when its own reasoning cites
    the text that supports it. When every quote in the finding was found word for word in the
    document by code (the grounding check), that verdict is softened to AMBIGUOUS: the finding is
    kept, marked as evidence unclear, and weighs half in the score. REJECTED (the Skeptic read the
    text as contradicting the claim) and a failed quote check still remove the finding.
    """
    verdict = str(verification.get("verdict", "")).upper()
    evidence = finding.get("evidence") or []
    all_quotes_grounded = bool(evidence) and all(item.get("grounded") for item in evidence)
    # The Skeptic and a code check agree that something is wrong: do not overrule them
    if verification.get("rule_checks"):
        return verification
    if verdict != "UNSUPPORTED" or verification.get("verifier_model") == "grounding-check" or not all_quotes_grounded:
        return verification
    return {
        **verification,
        "verdict": "AMBIGUOUS",
        "reasoning": (
            "The Skeptic called this unsupported, but every quote was found word for word in the "
            f"document, so it is kept as uncertain. Skeptic's note: {verification.get('reasoning', '')}"
        ),
    }


class AuditPipeline:
    """
    Enterprise Auditor 2.0 Unified End-to-End Engine.
    Executes autonomous contract ingestion, table extraction, visual signature analysis,
    hybrid retrieval indexing, audit planning, multi-agent courtroom debate,
    risk scoring across 3 plain-English buckets, 100-point health scoring,
    grounded knowledge graph synthesis, and executive report generation.
    """

    def __init__(self, max_debate_rounds: int = 7):
        self.table_extractor = TableExtractor()
        self.signature_analyzer = SignatureAnalyzer()
        self.retriever = Retriever()
        self.audit_planner = AuditPlanner()
        self.missing_clause_detector = MissingClauseDetector()
        self.obligation_extractor = ObligationExtractor()
        self.debate = DebateEngine(max_rounds=max_debate_rounds)
        self.risk_scorer = RiskScorer()
        self.health = HealthScore()
        self.graph_builder = GraphBuilder()
        self.report_builder = ReportBuilder()
        self.json_exporter = JsonExporter()
        self.markdown_exporter = MarkdownExporter()
        # What extraction had to handle specially (scans, struck text, comments); set by index_document
        self.extraction_notes: dict = {}
        # Tables found in the PDF by index_document, reused by audit()
        self.indexed_tables: list[dict] = []

    def index_document(self, pdf_path: str | Path, scan_tables: bool = True) -> tuple[list[dict], list[dict]]:
        """
        Replace the retrieval indexes with this document's chunks, so audits and
        debates search only this contract. Returns (pages, chunks).
        With scan_tables, ruled tables are read first and written into the page text as
        Markdown rows, so the AI sees "| Item | Fee |" instead of one cell per line.
        """
        # 0. Reset indexes to prevent cross-document contamination
        print("[0/9] Clearing previous document indexes...")
        try:
            self.retriever.vector_store.reset()
        except Exception:
            pass
        self.retriever.bm25 = BM25Index()

        # 1. Ingestion
        print("[1/9] Ingesting PDF and mapping pages...")
        with diagnostics.timed("ingest"):
            pages, self.extraction_notes = load_pdf_with_notes(pdf_path)
            self.extraction_notes["conflicting_figures"] = conflicting_figures("\n".join(p["text"] for p in pages))

        # 2. Tables, read before chunking so their rows reach the chunks intact
        self.indexed_tables = []
        if scan_tables:
            print("[2/9] Running Visual Scanner (tables)...")
            with diagnostics.timed("tables"):
                self.indexed_tables = [t.model_dump() for t in self.table_extractor.extract_tables(pdf_path)]
                rows = inject_tables(pages, self.indexed_tables)
            if rows:
                print(f"  -> {rows} table row(s) written into the text as Markdown rows")

        # 3. Chunking & Indexing
        print("[3/9] Creating section-aware semantic chunks...")
        with diagnostics.timed("chunking"):
            raw_chunks = [c.model_dump() for c in chunk_pages(pages)]
            # Give each chunk a context line (document and parties) to be searched with it
            with diagnostics.purpose("contextualize"):
                add_context(raw_chunks, parties=self.audit_planner.extract_parties(raw_chunks))

        print("[4/9] Populating Hybrid Retrieval (BM25 + Vector embeddings)...")
        # Upsert chunks into Chroma using fast batched embeddings
        # Embed each chunk with its section heading, which later pieces of a long section don't repeat
        chunk_texts = [search_text(c) for c in raw_chunks]
        with diagnostics.timed("embed_and_index", chunks=len(raw_chunks)):
            embeddings = self.retriever.embedding_service.embed_batch(chunk_texts)
            self.retriever.vector_store.add_chunks(chunks=raw_chunks, embeddings=embeddings)
            self.retriever.index_chunks(raw_chunks)

        return pages, raw_chunks

    def audit(self, pdf_path: str | Path, **kwargs) -> dict:
        """Run the audit with a diagnostics trace (measurement only), saved in the report."""
        diagnostics.start_trace()
        diagnostics.record("run", **diagnostics.run_info(PIPELINE_VERSION))
        try:
            with diagnostics.timed("audit_total"):
                return self._audit(pdf_path, **kwargs)
        finally:
            diagnostics.stop_trace()

    def _audit(
        self,
        pdf_path: str | Path,
        custom_queries: Optional[list[str]] = None,
        max_probes: Optional[int] = None,
        display_name: Optional[str] = None,
        source_format: Optional[str] = None,
        tables: Optional[list] = None,
    ) -> dict:
        # source_format is the original extension (".docx", ".txt", ".md") when the PDF was converted
        # from another file type, and None for a real PDF. tables, when given, were read from the
        # original file (DOCX) and are used instead of scanning the converted PDF.
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")

        document_name = pdf_path.name
        print("\n" + "=" * 55)
        print(f"[AUDIT] ENTERPRISE AUDITOR 2.0: AUDITING {document_name}")
        print("=" * 55 + "\n")

        # A converted DOCX/TXT has no ruled tables to scan (DOCX tables come in via `tables`)
        pages, raw_chunks = self.index_document(pdf_path, scan_tables=source_format is None and tables is None)
        full_text = "\n".join(p["text"] for p in pages)

        # 2. Visual Scanner: Tables & Signatures
        # A converted file has lost its tables and signature images, so reporting "none found" would mislead
        if tables is not None:
            print(f"[2/9] Using {len(tables)} table(s) read from the original {source_format or ''} file...")
            tables_data = tables
        elif source_format:
            print(f"[2/9] Skipping tables & signatures: {source_format} file was converted to text...")
            tables_data = []
        else:
            # Already read by index_document
            tables_data = self.indexed_tables

        # 4. Document Planning & Baseline Checks
        print("[5/9] Formulating Audit Plan & Party Extraction...")
        # What kind of document this is decides which checks and probes apply
        with diagnostics.timed("planning"):
            profile = profile_contract(full_text)
            plan = self.audit_planner.create_plan(
                raw_chunks, document_title=document_name, contract_type=profile.contract_type
            )
        print(f"  -> Detected: {profile.contract_type_label}" + (" (unfilled template)" if profile.is_template else ""))
        parties = plan.parties

        # A job document gets its key facts (pay, role, dates, eligibility) for the student
        key_facts: list[dict] = []
        if profile.contract_type in JOB_TYPES:
            print("  -> Extracting key facts for the candidate...")
            with diagnostics.timed("job_facts"), diagnostics.purpose("job_facts"):
                key_facts = JobFactsExtractor(self.retriever).extract()
            company = company_name(key_facts)
            if company:
                parties = {**parties, "provider": company}

        # Needs the parties, to tell whose signature block is whose
        with diagnostics.timed("signatures"):
            if source_format:
                signature_status = self.signature_analyzer.not_assessed(source_format)
            else:
                signature_status = self.signature_analyzer.analyze(pdf_path, parties=parties)
        signature_data = signature_status.model_dump()

        print("[6/9] Running Missing-Protection Baseline Scanner...")
        with diagnostics.timed("missing_clauses"):
            missing_clauses = self.missing_clause_detector.detect(full_text, contract_type=profile.contract_type)

        print("[7/9] Extracting Obligations & Constructing Timeline Map...")
        with diagnostics.timed("obligations"):
            obligations_summary = self.obligation_extractor.extract(raw_chunks, parties=parties)
        obligations_data = obligations_summary.model_dump()

        # 5. Multi-Agent Courtroom Debate
        print("[8/9] Running AI Courtroom Multi-Agent Debate...")
        probes_to_run = plan.probes
        if custom_queries:
            probes_to_run = [
                AuditProbe(
                    probe_id=f"custom-{i+1}",
                    category="custom",
                    target_area="User Query",
                    query=q,
                    priority="high"
                )
                for i, q in enumerate(custom_queries)
            ]
        elif max_probes:
            probes_to_run = probes_to_run[:max_probes]

        findings = []
        risk_scores = []
        debate_histories = []
        # Checks that ended without a finding for a reason other than "nothing found"
        dropped: list[dict] = []
        # Areas the Auditor checked and found balanced ("no_issue") or absent ("not_found")
        # Topics the contract never mentions are reported as checked and absent
        checked_areas: list[dict] = [] if custom_queries else list(plan.absent_topics)

        from concurrent.futures import ThreadPoolExecutor

        def _execute_single_probe(probe):
            query_text = probe.query if isinstance(probe, AuditProbe) else probe.get("query", "")
            target_area = probe.target_area if isinstance(probe, AuditProbe) else probe.get("target_area", "")
            print(f"  -> Debating probe: {target_area or query_text[:50]}...")
            probe_id = probe.probe_id if isinstance(probe, AuditProbe) else probe.get("probe_id", target_area)
            diagnostics.set_probe(probe_id)
            diagnostics.record("probe", target_area=target_area, query=query_text)
            started = time.perf_counter()
            outcome = _run_probe(probe, query_text, target_area)
            # Measurement only: how the probe ended, and how long its whole debate took
            kind = next((k for k in ("finding", "checked", "dropped") if outcome and k in outcome), "none")
            diagnostics.record(
                "probe_outcome",
                outcome=kind,
                detail=(outcome["checked"]["outcome"] if kind == "checked"
                        else outcome["dropped"]["verdict"] if kind == "dropped"
                        else (outcome["finding"].get("verdict") if kind == "finding" else None)),
                seconds=round(time.perf_counter() - started, 3),
            )
            return outcome

        def _run_probe(probe, query_text, target_area):

            try:
                engine = DebateEngine(max_rounds=self.debate.max_rounds)
                result = engine.run(
                    query=query_text,
                    sections=getattr(probe, "target_sections", None),
                    parties=parties,
                    search_queries=getattr(probe, "search_queries", None),
                )
                finding = result.get("finding")
                verification = result.get("verification")

                if not finding and result.get("audit_status") in {"no_issue", "not_found", "withdrawn"}:
                    # The Auditor looked and found nothing to report, or withdrew its finding
                    # after the Skeptic's review: a result, not a loss
                    return {
                        "checked": {
                            "target_area": target_area or query_text[:50],
                            "outcome": result["audit_status"],
                            "reasoning": result.get("audit_reasoning", ""),
                        }
                    }

                if not finding or not verification:
                    return None

                skeptic_verdict = str(verification.get("verdict", "")).upper()
                verification = keep_grounded_finding(finding, verification)
                verdict = str(verification.get("verdict", "")).upper()
                if verdict != skeptic_verdict:
                    # Measurement only: the pipeline overrode the Skeptic (UNSUPPORTED -> AMBIGUOUS)
                    diagnostics.record("verdict_softened", skeptic=skeptic_verdict, kept_as=verdict)
                if verdict in {"REJECTED", "UNSUPPORTED", "UNVERIFIED"}:
                    print(f"  [DROPPED] '{target_area}': {verdict} ({verification.get('verifier_model', '')})")
                    return {
                        "dropped": {
                            "target_area": target_area or query_text[:50],
                            "verdict": verdict,
                            # REJECTED: the verifier disagreed on the merits. UNSUPPORTED/UNVERIFIED:
                            # the evidence could not be checked, so a real issue may have been lost.
                            "reason": "rejected" if verdict == "REJECTED" else "unverified",
                            "verification_reasoning": verification.get("reasoning", ""),
                        }
                    }

                # Keep the Skeptic's verdict on the finding so reports can show it
                finding["verdict"] = verdict
                finding["verifier_model"] = verification.get("verifier_model", "")
                finding["verifier_is_fallback"] = verification.get("verifier_is_fallback", False)
                finding["verification_reasoning"] = verification.get("reasoning", "")
                finding["verification_confidence"] = verification.get("confidence", 0.0)

                risk_score = self.risk_scorer.score(
                    finding=finding,
                    verification=verification,
                )

                return {
                    "finding": finding,
                    "risk_score": risk_score,
                    "history": result.get("history", []),
                }
            except Exception as probe_err:
                print(f"  [WARN] Probe '{target_area}' skipped: {probe_err}")
                return {
                    "dropped": {
                        "target_area": target_area or query_text[:50],
                        "verdict": "ERROR",
                        "reason": "error",
                        "verification_reasoning": str(probe_err),
                    }
                }

        # A local model server answers one request at a time well; more only queue up
        from app import llm
        max_workers = min(len(probes_to_run), llm.parallel_requests()) if probes_to_run else 1
        with diagnostics.timed("debate", probes=len(probes_to_run)):
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                probe_results = list(pool.map(_execute_single_probe, probes_to_run))

        for pr in probe_results:
            if pr and "dropped" in pr:
                dropped.append(pr["dropped"])
            elif pr and "checked" in pr:
                checked_areas.append(pr["checked"])
            elif pr:
                findings.append(pr["finding"])
                risk_scores.append(pr["risk_score"])
                debate_histories.append(pr["history"])

        # 6. Scoring, Graph & Reports
        print("[9/9] Synthesizing Health Score, Knowledge Graph, and Audit Memo...")
        health_score = self.health.calculate(
            findings=findings,
            risk_scores=risk_scores,
            missing_clauses=missing_clauses,
            profile=profile.model_dump(),
        )
        # Template and not-a-contract warnings stay first; they decide how the score is shown
        health_score["warnings"] = health_score.get("warnings", []) + coverage_warnings(
            self.extraction_notes, dropped
        )

        nx_graph = self.graph_builder.build(
            findings=findings,
            parties=parties,
            obligations=obligations_data,
            missing_clauses=missing_clauses,
            document_name=document_name,
        )
        serialized_graph = self.graph_builder.serialize(nx_graph)

        report = self.report_builder.build(
            document_name=document_name,
            display_name=display_name,
            findings=findings,
            risk_scores=risk_scores,
            health_score=health_score,
            debate_histories=debate_histories,
            missing_clauses=missing_clauses,
            obligations=obligations_data,
            tables=tables_data,
            signature_status=signature_data,
            graph_data=serialized_graph,
            parties=parties,
            pages=pages,
            sections=plan.detected_sections,
            section_outline=section_outline(raw_chunks),
            source_format=source_format,
            contract_profile=profile.model_dump(),
            key_facts=key_facts,
            extraction_notes=self.extraction_notes,
            dropped_findings=dropped,
            checked_areas=checked_areas,
            pipeline_version=PIPELINE_VERSION,
        )

        # Measurement only: what happened inside the audit, for qa/eval/run_eval.py
        # The list is the live trace, so events recorded after this point (the total time) are
        # included in the returned report; the JSON file written below has all but that one
        report["diagnostics"] = {"events": diagnostics.live_events()}

        # Export report artifacts
        json_path = self.json_exporter.export(report)
        md_path = self.markdown_exporter.export(report)

        print("\n" + "=" * 55)
        print(f"[COMPLETE] AUDIT COMPLETE: {health_score.get('headline')}")
        print(f"[REPORT] JSON Report: {json_path}")
        print(f"[REPORT] Audit Memo:  {md_path}")
        print("=" * 55 + "\n")


        return {
            "report": report,
            "health": health_score,
            "findings": findings,
            "risk_scores": risk_scores,
            "missing_clauses": missing_clauses,
            "obligations": obligations_data,
            "tables": tables_data,
            "signature_status": signature_data,
            "graph": serialized_graph,
            "json_path": str(json_path),
            "markdown_path": str(md_path),
        }