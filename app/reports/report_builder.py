from typing import Optional


class ReportBuilder:
    """
    Compiles an enterprise audit package combining:
    - 100-point Contract Health Score
    - 3 Plain-English Buckets (🔴 Deal-Breakers, 🟡 Watch Out, 🟢 Protections)
    - What's Missing? Baseline Protections Check
    - Clause Balance & Asymmetry Analysis
    - Obligations & Deadlines Timeline Map
    - Extracted Tables & Pricing Risk Analysis
    - Signature & Visual Execution Analysis
    - Real Grounded Knowledge Graph
    - AI Courtroom Debate Histories
    """

    def build(
        self,
        document_name: str,
        findings: list[dict],
        risk_scores: list[dict],
        health_score: dict,
        debate_histories: Optional[list[list[dict]]] = None,
        missing_clauses: Optional[list[dict]] = None,
        obligations: Optional[dict] = None,
        tables: Optional[list[dict]] = None,
        signature_status: Optional[dict] = None,
        graph_data: Optional[dict] = None,
        parties: Optional[dict] = None,
        pages: Optional[list[dict]] = None,
        sections: Optional[list[str]] = None,
        section_outline: Optional[list[dict]] = None,
        display_name: Optional[str] = None,
        source_format: Optional[str] = None,
        contract_profile: Optional[dict] = None,
        key_facts: Optional[list[dict]] = None,
        extraction_notes: Optional[dict] = None,
        dropped_findings: Optional[list[dict]] = None,
        checked_areas: Optional[list[dict]] = None,
        pipeline_version: Optional[str] = None,
    ) -> dict:
        debate_histories = debate_histories or []
        missing_clauses = missing_clauses or []
        tables = tables or []
        parties = parties or {
            "customer": "Customer",
            "provider": "Provider",
        }

        # Extract asymmetric clause findings for Clause Balance view
        clause_balance_items = []
        for finding in findings:
            cb = finding.get("clause_balance")
            if cb and cb.get("is_asymmetric"):
                ev_items = finding.get("evidence") or []
                first_page = ev_items[0].get("page") if len(ev_items) > 0 else None
                clause_balance_items.append({
                    "title": finding.get("title", ""),
                    "provider_terms": cb.get("provider_terms", ""),
                    "customer_terms": cb.get("customer_terms", ""),
                    "asymmetry_summary": cb.get("asymmetry_summary", ""),
                    "page": first_page,
                })

        enriched_findings_list = []
        for index, finding in enumerate(findings):
            score_data = risk_scores[index] if index < len(risk_scores) else {}
            history = debate_histories[index] if index < len(debate_histories) else []

            enriched_findings_list.append({
                "finding_id": f"finding-{index+1:03d}",
                "title": finding.get("title", ""),
                "category": finding.get("category", ""),
                "severity": finding.get("severity", ""),
                "bucket": finding.get("bucket") or score_data.get("bucket", "watch_out"),
                "claim": finding.get("claim", ""),
                "plain_english": finding.get("plain_english", finding.get("claim", "")),
                "why_flagged": finding.get("why_flagged", finding.get("reasoning", "")),
                "suggested_negotiation": finding.get("suggested_negotiation", finding.get("recommendation", "")),
                "clause_balance": finding.get("clause_balance"),
                "confidence": finding.get("confidence", 0.0),
                "verdict": finding.get("verdict", ""),
                "verifier_model": finding.get("verifier_model", ""),
                "verifier_is_fallback": finding.get("verifier_is_fallback", False),
                "verification_reasoning": finding.get("verification_reasoning", ""),
                "verification_confidence": finding.get("verification_confidence", 0.0),
                "evidence": finding.get("evidence", []),
                "risk_score": score_data,
                "debate_history": history,
            })

        return {
            "document_name": document_name,
            # The name the user uploaded; document_name is the stored file
            "display_name": display_name or document_name,
            "parties": parties,
            "health": health_score,
            "summary": {
                "health_score": health_score.get("health_score", 100.0),
                "warnings": health_score.get("warnings", []),
                "rating": health_score.get("rating", "Strong"),
                "headline": health_score.get("headline", ""),
                "deal_breakers_count": health_score.get("deal_breakers_count", 0),
                "watch_out_count": health_score.get("watch_out_count", 0),
                "protections_count": health_score.get("protections_count", 0),
                "missing_protections_count": health_score.get("missing_protections_count", 0),
                "total_verified_findings": len(findings),
            },
            "findings": enriched_findings_list,
            "missing_clauses": missing_clauses,
            "clause_balance": clause_balance_items,
            "obligations": obligations or {},
            "tables": tables,
            "signature_status": signature_status or {},
            "graph": graph_data or {},
            "pages": pages or [],
            # Files converted from DOCX/TXT/MD have no real pages, so citations should name the section instead
            "source_format": source_format,
            "page_numbers_reliable": not source_format,
            # Contract type, unfilled-template and not-a-contract checks (contract_profile.py)
            "contract_profile": contract_profile or {},
            # Offer letters and job descriptions: pay, role, dates and eligibility, each with its quote
            "key_facts": key_facts or [],
            "num_pages": len(pages) if pages else 0,
            "num_sections": len(sections) if sections else 0,
            # Section headings with their start page, for the document reader's outline
            "sections": section_outline or [],
            # Scanned pages, struck-through text, form values and comments found while reading the PDF
            "extraction_notes": extraction_notes or {},
            # Checks whose finding was removed (rejected, unverifiable evidence, or an error)
            "dropped_findings": dropped_findings or [],
            # Areas checked with nothing to report: balanced terms ("no_issue") or no clause ("not_found")
            "checked_areas": checked_areas or [],
            # Saved audits from another version are re-run instead of reused
            "pipeline_version": pipeline_version,
        }