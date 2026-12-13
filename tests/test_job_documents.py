"""Offer letters and job descriptions: detected, read from the candidate's side, and summarised as key facts."""

import json

from app.auditing.audit_planner import AuditPlanner
from app.auditing.contract_profile import profile_contract
from app.auditing.job_facts import NOT_STATED, JobFactsExtractor, company_name
from app.scoring.health_score import HealthScore

PLACEMENT_NOTICE = """
DEPARTMENT OF TRAINING & PLACEMENT
This is to inform all 2027 graduating students that Acme Labs will be conducting an Internship cum
PPO Recruitment Drive. Interested eligible students are directed to REGISTER on or before 11th Dec 2026.
Profile Offered : Applied Research Engineer
Eligibility Criteria : 60% throughout the Academic Career, No Backlogs
Process : L1 Technical Assessment, L2 HR Interview
Stipend : Rs. 40,000 Per Month
Joining Date : To be notified
Joining Location : Chennai
CTC : Rs. 15.00 - Rs. 25.00 LPA
"""

OFFER_LETTER = """
Dear Candidate,
We are pleased to offer you employment with Northwind Systems Pvt. Ltd. in the designation of
Associate Software Engineer. Your annual CTC will be Rs. 6,00,000, of which Rs. 1,00,000 is variable pay.
Your date of joining is 1 July 2027. You will be on probation for six months, during which either party
may end the employment with 15 days notice. After confirmation the notice period is 90 days.
You shall execute a service agreement to serve the Company for a minimum of 24 months, failing which
you shall pay Rs. 2,00,000 as liquidated damages. Please sign and return a copy of this offer letter.
"""

SERVICES_CONTRACT = """
MASTER SERVICES AGREEMENT. This Agreement is entered into by and between Alpha Corp ("Customer") and
Beta Cloud ("Provider"). WHEREAS the Provider shall provide the services. The Provider shall not solicit
any employee of the Customer. Each party shall bear the salary of its own employees. The Customer shall
pay the fees. This Agreement is governed by the laws of India. Either party may terminate on notice.
"""


def test_a_placement_notice_is_a_job_description():
    profile = profile_contract(PLACEMENT_NOTICE)
    assert profile.contract_type == "job_description"
    assert profile.is_contract is False


def test_an_offer_letter_is_a_binding_job_offer():
    profile = profile_contract(OFFER_LETTER)
    assert profile.contract_type == "job_offer"
    assert profile.is_contract is True


def test_a_services_contract_mentioning_employees_stays_a_contract():
    """Staffing and non-solicit clauses mention employees and salaries; that alone is not a job document."""
    assert profile_contract(SERVICES_CONTRACT).contract_type in {"services", "general"}


def test_job_documents_are_read_for_the_candidate():
    planner = AuditPlanner()
    chunks = [{"chunk_id": "chunk-0001", "text": OFFER_LETTER, "metadata": {"page_number": 1, "section": ""}}]
    plan = planner.create_plan(chunks, contract_type="job_offer")
    assert plan.parties["customer_role"] == "Candidate"
    assert plan.parties["provider_role"] == "Company"
    probe_ids = {p.probe_id for p in plan.probes}
    assert {"probe-job-pay", "probe-job-bond", "probe-job-notice"} <= probe_ids
    # The candidate side is named in every question
    assert all("Candidate" in p.query for p in plan.probes)


def test_a_job_description_is_not_scored_but_keeps_its_red_flags():
    result = HealthScore().calculate(
        findings=[], risk_scores=[], missing_clauses=[],
        profile={"contract_type": "job_description", "is_contract": False},
    )
    assert result["health_score"] is None
    assert result["rating"] == "Job Description"


class _WholeDocument:
    def __init__(self, text):
        self.chunks = [{"chunk_id": "chunk-0001", "text": text, "metadata": {"page_number": 2, "section": ""}}]

    def whole_document(self):
        return self.chunks


def test_key_facts_keep_only_values_quoted_from_the_document():
    extractor = JobFactsExtractor(_WholeDocument(PLACEMENT_NOTICE), model="test")
    replies = {
        "company": {"value": "Acme Labs", "quote": "Acme Labs will be conducting an Internship"},
        # A real quote: kept, with its page
        "stipend": {"value": "Rs. 40,000 per month", "quote": "Stipend : Rs. 40,000 Per Month"},
        # An invented quote: the value is not shown as a fact
        "pay": {"value": "Rs. 30 LPA guaranteed", "quote": "CTC of Rs. 30 LPA guaranteed"},
        # "To be notified" is the document's own answer
        "joining": {"value": "To be notified", "quote": ""},
        "bond": {"value": "Not stated", "quote": ""},
    }
    extractor.chat = lambda messages, model=None: json.dumps(replies)

    facts = {f["id"]: f for f in extractor.extract()}
    assert facts["stipend"]["grounded"] and facts["stipend"]["page"] == 2
    assert facts["pay"]["value"] == NOT_STATED and not facts["pay"]["grounded"]
    assert facts["joining"]["value"] == "To be notified"
    assert facts["bond"]["value"] == NOT_STATED
    assert company_name(list(facts.values())) == "Acme Labs"


def test_key_facts_survive_an_unreadable_reply():
    extractor = JobFactsExtractor(_WholeDocument(PLACEMENT_NOTICE), model="test")
    extractor.chat = lambda messages, model=None: "sorry, no JSON here"
    facts = extractor.extract()
    assert facts and all(f["value"] == NOT_STATED for f in facts)


def test_a_stitched_quote_keeps_its_exact_lines():
    """Small models join two lines of a notice into one quote; each real line still counts."""
    extractor = JobFactsExtractor(_WholeDocument(PLACEMENT_NOTICE), model="test")
    stitched = "Eligibility Criteria : 60% throughout the Academic Career\nNo Backlogs\nand a CGPA of 9"
    extractor.chat = lambda messages, model=None: json.dumps(
        {"eligibility": {"value": "60% throughout, no backlogs", "quote": stitched}}
    )
    facts = {f["id"]: f for f in extractor.extract()}
    assert facts["eligibility"]["grounded"]
    assert "60% throughout the Academic Career" in facts["eligibility"]["quote"]
    assert "CGPA" not in facts["eligibility"]["quote"]


def test_a_skeptic_cannot_drop_a_finding_whose_quotes_are_all_in_the_document():
    from app.pipeline.audit_pipeline import keep_grounded_finding

    grounded = {"evidence": [{"quote": "Stipend : Rs. 40,000 Per Month", "grounded": True}]}
    unsupported = {"verdict": "UNSUPPORTED", "verifier_model": "local:skeptic", "reasoning": "no"}
    assert keep_grounded_finding(grounded, unsupported)["verdict"] == "AMBIGUOUS"

    # A failed quote check, a rejection, or a quote that was not found still drop it
    assert keep_grounded_finding(grounded, {**unsupported, "verifier_model": "grounding-check"})["verdict"] == "UNSUPPORTED"
    assert keep_grounded_finding(grounded, {**unsupported, "verdict": "REJECTED"})["verdict"] == "REJECTED"
    ungrounded = {"evidence": [{"quote": "x", "grounded": False}]}
    assert keep_grounded_finding(ungrounded, unsupported)["verdict"] == "UNSUPPORTED"
