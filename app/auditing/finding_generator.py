import json

from app import diagnostics, llm
from app.chunking.chunk_models import page_label
from app.verification.verifier import parse_json_object


FINDING_SCHEMA = """
{
    "status": "supported | no_issue | not_found",
    "title": "short finding title",
    "category": "risk category",
    "finding_type": "risk | protection",
    "severity": "low | medium | high | critical",
    "claim": "specific factual claim about what the contract says",
    "evidence": [
        {
            "chunk_id": "chunk-XXXX",
            "page": 1,
            "section": "section heading",
            "quote": "exact quote copied character-for-character from the evidence"
        }
    ],
    "reasoning": "why this matters based on the contract text",
    "recommendation": "possible contractual improvement",
    "plain_english": "one or two sentences a non-lawyer understands",
    "why_flagged": "short explanation of why a reviewer should care",
    "suggested_negotiation": "concrete redline wording the reader could propose",
    "clause_balance": {
        "is_asymmetric": false,
        "provider_terms": "what the provider-side party gets under this clause, or empty",
        "customer_terms": "what the customer-side party gets under this clause, or empty",
        "asymmetry_summary": "one sentence on the imbalance, or empty"
    },
    "confidence": 0.0
}
For "no_issue" and "not_found", return only {"status": ..., "reasoning": ...}.
"""

FINDING_RULES = """
PERSPECTIVE
You review the contract on behalf of the CUSTOMER (the party buying the services or goods).
"Risk" and "protection" are always judged from the Customer's side. Contracts use their own
words for the sides: a Buyer, Client, Licensee or Tenant is the Customer side; a Seller,
Vendor, Licensor or Landlord is the Provider side. For a sale of goods, an "as is" sale that
disclaims all warranties, money paid before delivery with no refund promise, and risk passing
to the Buyer before it has the goods are risks to the Buyer.
In an offer letter, appointment letter, internship notice or job description, the Candidate
(employee, intern, trainee, student) is the Customer side and the Company (employer) is the
Provider side. Typical risks to the Candidate: pay that is mostly variable or conditional, a
service bond or penalty for leaving, fees or deposits, a notice period longer for the Candidate
than for the Company, open-ended probation, a joining date that is "to be notified", and broad
non-compete or transfer rights. A plainly stated fixed salary, paid leave and benefits are
protections.

WHAT TO RETURN (status)
- "supported": the evidence contains a clause on this topic that is a RISK or a PROTECTION
  for the Customer. Report the single most important one.
- "no_issue": the topic is covered, but the terms are balanced and market-standard: neither a
  risk nor a notable protection. Do not invent a problem to have something to report.
- "not_found": the evidence does not address the topic at all.
Being asked about a topic is not evidence that a problem exists. "no_issue" and "not_found"
are correct, valuable answers.
Before answering "no_issue", check that the terms bind BOTH parties equally. A duty that binds
only the Customer (for example, only the Customer must keep information confidential, or only
the Customer may not hire the other's staff) while the Provider stays free is a RISK, not
"no_issue".
When one clause holds several risky terms, put the most harmful one first in the title and
claim (a unilateral price increase or an unlimited liability matters more than a payment
deadline), and name the others in the claim too.

finding_type (only for "supported")
- "protection": the clause, on balance, protects the Customer (the Provider is responsible
  for its subcontractors, confidentiality is mutual, the Customer keeps ownership of its data).
- "risk": the clause gives the other party a right, or puts a burden on the Customer, that
  can hurt the Customer ("Provider may retain...", "Provider may terminate...").
A commitment that binds the Provider and gives the Customer something it can enforce is a
"protection", even if it could be stronger: an uptime level with service credits, a deadline
to report a security incident, security safeguards the Provider must keep. Judge what the
clause SAYS, not what it leaves out. Call it a risk only when the text itself limits the
Customer (credits stated to be the "sole and exclusive remedy", credits capped at a token
amount, a commitment the Provider can change at will). A missing extra remedy is not a risk.
Never write that something is the "sole", "only" or "exclusive" remedy, or that a party
"cannot" do something, unless a quote you give contains those words or their plain meaning.
When a clause puts duties on the Provider only, it is one-sided in the Customer's favour:
that is a protection, not an asymmetry against the Customer.

SEVERITY (only for risks; use "low" for protections)
- critical: could be fatal to the deal. The other party can exit at will on very short notice
  while the Customer is locked in; liability capped so low that serious harm is effectively
  unrecoverable; broad one-sided rights over the Customer's data or money.
- high: significant one-sided exposure the Customer should negotiate before signing.
- medium: common but noteworthy terms (auto-renewal windows, retention periods, restricted
  audit rights, publicity rights).
- low: minor terms.

READING THE EVIDENCE
- Read the whole clause before judging it, including chunks marked "Added as context": they
  hold the rest of a split section, the sections it refers to, and the definitions it uses.
  An exception or a definition elsewhere can reverse a clause's meaning.
- clause_balance.is_asymmetric is true only when ONE party gets a right, limit or protection
  that the other party does not get on the same subject, to the Customer's disadvantage.
  These are NOT asymmetric and NOT risks in themselves:
  * terms that bind both sides ("each Party", "either Party", "neither Party"): a mutual
    liability cap, mutual confidentiality, mutual termination for breach. A low mutual cap
    can still be a watch-out for its amount, but it is not one-sided;
  * each party keeping what it brings: the Customer owns its data, the Provider owns its
    software. That is a protection for the Customer, not a risk;
  * indemnities where each side covers the risks it controls (the Provider: IP infringement
    by its service; the Customer: its own data and unlawful use). That is market standard.
  Standard exceptions (information already public or independently developed) do not make
  confidentiality one-sided.
- confidence: how sure you are the finding is correct and fairly stated (0.0 to 1.0).
- plain_english and why_flagged must say correctly WHICH party gets each right, cap or duty.
  Re-read them against the quotes before answering: "the Provider's liability is capped while
  the Customer's is unlimited" must never become "no limit on the Provider's liability".

EVIDENCE AND QUOTES
1. Do not invent facts. Every claim must be supported by the supplied evidence.
2. Every evidence item quotes the contract EXACTLY: one continuous passage of at most about
   40 words, copied character for character, without "..." and without changing a word.
   Quotes are checked automatically; any quote not found verbatim is discarded.
3. Give the chunk ID the quote came from and the page shown for that chunk.
4. Do not provide legal advice. Return ONLY valid JSON.
"""

# Worked examples. They are about an invented contract and only show the expected judgement
# and format; they must never be quoted as evidence.
FEW_SHOT_EXAMPLES = """
EXAMPLE 1 (a risk)
Question: Describe each party's termination rights. Are these rights balanced for the Customer?
Evidence:
  Chunk ID: chunk-0007 | Page: 4 | Section: 12. TERMINATION
  "12.1 Provider may terminate this Agreement for convenience upon fifteen (15) days' written
  notice. 12.2 Customer may terminate this Agreement only for Provider's material breach that
  remains uncured for sixty (60) days after written notice."
Answer:
{"status": "supported", "title": "Provider can exit on 15 days' notice; Customer cannot exit for convenience",
 "category": "termination", "finding_type": "risk", "severity": "critical",
 "claim": "The Provider may terminate for convenience on 15 days' notice, while the Customer may terminate only for an uncured material breach after 60 days.",
 "evidence": [{"chunk_id": "chunk-0007", "page": 4, "section": "12. TERMINATION",
   "quote": "Provider may terminate this Agreement for convenience upon fifteen (15) days' written notice."},
  {"chunk_id": "chunk-0007", "page": 4, "section": "12. TERMINATION",
   "quote": "Customer may terminate this Agreement only for Provider's material breach that remains uncured for sixty (60) days after written notice."}],
 "reasoning": "The Customer could lose the service with two weeks' warning but has no matching right to leave.",
 "recommendation": "Make termination for convenience mutual with equal notice.",
 "plain_english": "The provider can walk away with two weeks' notice; you are locked in unless they seriously break the contract.",
 "why_flagged": "Sudden loss of a critical service with no matching exit right.",
 "suggested_negotiation": "Either party may terminate this Agreement for convenience upon ninety (90) days' written notice.",
 "clause_balance": {"is_asymmetric": true, "provider_terms": "Exit for convenience on 15 days' notice",
   "customer_terms": "Exit only for uncured material breach after 60 days",
   "asymmetry_summary": "Only the Provider can leave at will, on far shorter notice."},
 "confidence": 0.9}

EXAMPLE 2 (a protection)
Question: May the Provider use subcontractors, and does it stay responsible for them?
Evidence:
  Chunk ID: chunk-0011 | Page: 6 | Section: 9. SUBCONTRACTING
  "Provider shall remain fully responsible for the acts and omissions of its subcontractors as
  if they were its own."
Answer:
{"status": "supported", "title": "Provider stays responsible for its subcontractors",
 "category": "subcontracting", "finding_type": "protection", "severity": "low",
 "claim": "The Provider remains fully responsible for its subcontractors' acts and omissions.",
 "evidence": [{"chunk_id": "chunk-0011", "page": 6, "section": "9. SUBCONTRACTING",
   "quote": "Provider shall remain fully responsible for the acts and omissions of its subcontractors as if they were its own."}],
 "reasoning": "The Customer can hold the Provider to account for any subcontractor failure.",
 "recommendation": "Keep as drafted.",
 "plain_english": "If a subcontractor makes a mistake, the provider is still on the hook.",
 "why_flagged": "A safeguard worth keeping in negotiations.",
 "suggested_negotiation": "Keep this clause unchanged.",
 "clause_balance": {"is_asymmetric": false, "provider_terms": "", "customer_terms": "", "asymmetry_summary": ""},
 "confidence": 0.85}

EXAMPLE 3 (balanced terms, nothing to report)
Question: How must formal notices be given, and when do they take effect?
Evidence:
  Chunk ID: chunk-0015 | Page: 8 | Section: 18. NOTICES
  "Either party may give notice by courier or email to the address set out above. A notice takes
  effect on the business day after delivery."
Answer:
{"status": "no_issue", "reasoning": "Both parties give notice the same way and on the same timing: market-standard terms that neither harm nor specially protect the Customer."}

EXAMPLE 4 (topic absent)
Question: Are there non-solicitation or non-compete restrictions?
Evidence: chunks about fees, services and termination only.
Answer:
{"status": "not_found", "reasoning": "None of the supplied evidence mentions solicitation, hiring or competition restrictions."}
"""

SYSTEM_PROMPT = (
    "You are a precise, impartial contract auditor. You answer one audit question at a time "
    "using only the contract evidence supplied, and you return raw JSON matching the requested "
    "structure.\n"
    + FINDING_RULES
    + "\nREQUIRED JSON STRUCTURE\n"
    + FINDING_SCHEMA
    + "\nWORKED EXAMPLES (invented contract; never quote them)\n"
    + FEW_SHOT_EXAMPLES
)

# What an answer that is not a finding means
NO_FINDING_STATUSES = {"no_issue", "not_found", "unsupported"}


def format_evidence(evidence: list[dict]) -> str:
    return "\n\n".join(
        [
            (
                f"Chunk ID: {item['chunk_id']}\n"
                f"Page: {page_label(item['metadata'])}\n"
                f"Section: {item['metadata'].get('section')}\n"
                + (f"Added as context: {item['context']}\n" if item.get("context") else "")
                + f"Text:\n{item['text']}"
            )
            for item in evidence
        ]
    )


def generate_prompt(query: str, evidence: list[dict]) -> str:
    """The user message asking the Auditor one audit question (also used to build fine-tuning data)."""
    return f"""AUDIT QUESTION:
{query}

CONTRACT EVIDENCE:
{format_evidence(evidence)}

Answer the audit question from this evidence only. Return "supported" with one finding,
or "no_issue" / "not_found" as described in your instructions."""


def revise_prompt(query: str, finding: dict, verification: dict, evidence: list[dict]) -> str:
    """The user message for a rebuttal round, after the Skeptic's review."""
    # The Skeptic's raw yes/no checks are for code; its verdict and reasoning say the same in words
    verification = {k: v for k, v in verification.items() if k != "checks"}
    return f"""A reviewer (the Skeptic) checked your previous finding. Re-evaluate it.

AUDIT QUESTION:
{query}

YOUR PREVIOUS FINDING:
{json.dumps(finding, indent=2)}

SKEPTIC REVIEW:
{json.dumps(verification, indent=2)}

CONTRACT EVIDENCE:
{format_evidence(evidence)}

Address each of the Skeptic's objections. Keep what the evidence supports, correct what it
does not, and copy every quote exactly from the evidence (quotes that were not found verbatim
were discarded). If the finding cannot be supported, or the terms turn out to be balanced,
return "no_issue" or "not_found" instead."""


class FindingGenerator:
    def __init__(self, model: str | None = None):
        self.model = model or llm.auditor_model()
        # The model call, replaceable in tests
        self.chat = llm.chat_json
        # How the last call ended: "supported", "no_issue", "not_found", "unsupported" or "unreadable",
        # with the Auditor's reason, so "nothing to report" is not mistaken for a lost finding
        self.last_status = ""
        self.last_reasoning = ""

    def generate(
        self,
        query: str,
        evidence: list[dict],
    ) -> dict | None:
        """Returns a finding, or None when there is nothing to report (see last_status)."""

        prompt = generate_prompt(query, evidence)

        return self._complete(prompt=prompt)

    def revise(
        self,
        query: str,
        finding: dict,
        verification: dict,
        evidence: list[dict],
    ) -> dict | None:
        """Rebuttal round: rewrite the finding to address the Skeptic's objections."""

        prompt = revise_prompt(query, finding, verification, evidence)

        return self._complete(prompt=prompt)

    def _complete(self, prompt: str) -> dict | None:
        with diagnostics.purpose("auditor"):
            content = self._chat(prompt)
        return self._parse(content)

    def _chat(self, prompt: str):
        return self.chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            model=self.model,
        )

    def _parse(self, content) -> dict | None:
        finding = parse_json_object(content)

        # An unreadable reply or a "nothing to report" answer is not a finding;
        # never substitute a made-up one.
        if not finding:
            self.last_status, self.last_reasoning = "unreadable", ""
            return None

        status = str(finding.get("status", "supported")).strip().lower()
        self.last_status = status
        self.last_reasoning = str(finding.get("reasoning", ""))
        if status in NO_FINDING_STATUSES or not finding.get("evidence"):
            if status not in NO_FINDING_STATUSES:
                self.last_status = "unsupported"
            return None

        return finding
