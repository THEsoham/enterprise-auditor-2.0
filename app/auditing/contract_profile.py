"""
Works out what kind of document was uploaded before it is audited:

- whether it is a contract at all (a report is not),
- whether it is a job document: an offer / appointment letter (binding on the candidate) or
  a job description / placement notice (not binding, but full of facts a student needs),
- which kind of contract it is, so it is checked against the right clause list
  (a vehicle sale needs warranties and title, not disaster-recovery SLAs),
- whether it is an unfilled template, with blanks where the parties, price and
  dates should be. A template cannot be judged "Strong": its key terms are missing.

All of this is rule-based, so it is fast, free and gives the same answer every time.
"""

import re

from pydantic import BaseModel, Field


class ContractProfile(BaseModel):
    is_contract: bool = True
    # services | sale_of_goods | general | job_offer | job_description | not_a_contract
    contract_type: str = "services"
    contract_type_label: str = "Services / SaaS Agreement"
    type_cues: list[str] = Field(default_factory=list)
    is_template: bool = False
    blank_fields: int = 0
    blank_examples: list[str] = Field(default_factory=list)
    # The date the contract says it takes effect, as written ("1 January 2027"); empty if none
    effective_date: str = ""


TYPE_LABELS = {
    "services": "Services / SaaS Agreement",
    "sale_of_goods": "Sale of Goods Agreement",
    "general": "General Agreement",
    "job_offer": "Offer / Appointment Letter",
    "job_description": "Job Description / Placement Notice",
    "not_a_contract": "Not a Contract",
}

# Document types about a job, read from the candidate's side
JOB_TYPES = {"job_offer", "job_description"}

# Words that only a job document uses: hiring, pay packages, joining. Commercial contracts can
# mention employees, salaries or notice periods (staffing and non-solicit clauses), so those
# generic words below only support a decision, never make it.
JOB_CUES_STRONG = [
    "ctc", "cost to company", "lpa", "stipend", "designation", "profile offered", "job description",
    "job title", "eligibility criteria", "joining date", "date of joining", "joining location",
    "probation", "probation period", "internship", "ppo", "pre-placement", "recruitment drive",
    "placement", "selection process", "variable pay", "candidate", "offer letter", "appointment letter",
]
JOB_CUES_WEAK = [
    "salary", "compensation", "remuneration", "per annum", "employee", "employment", "role",
    "responsibilities", "eligibility", "qualification", "interview", "notice period", "working hours",
    "working days", "shift", "incentive", "bond", "service agreement", "work location", "intern",
]
JOB_CUES = JOB_CUES_STRONG + JOB_CUES_WEAK


def is_job_document(strong: list[str], weak: list[str]) -> bool:
    """Three hiring-specific cues, or two with clear support from generic job words."""
    return len(strong) >= 3 or (len(strong) >= 2 and len(weak) >= 3)


# Phrases that make a job document an offer: it offers this person the job, on terms
OFFER_PHRASES = re.compile(
    r"offer letter|letter of offer|offer of employment|pleased to (?:offer|appoint)|appointment letter|"
    r"letter of appointment|you are hereby appointed|employment agreement|terms of (?:your )?employment|"
    r"internship (?:offer|agreement)|accept(?:ance of)? (?:this|the) offer|sign(?:ed)? and return",
    re.IGNORECASE,
)

# Words that show a document is a contract: legal formalities and binding language
CONTRACT_MARKERS = [
    r"\bthis agreement\b", r"\bthe parties\b", r"\bby and between\b", r"\bby and among\b",
    r"\bwhereas\b", r"\bin witness whereof\b", r"\bhereinafter\b", r"\bhereby agree",
    r"\bterms and conditions\b", r"\bgoverned by\b", r"\bin consideration of\b",
    r"\beffective date\b", r"\bentire agreement\b", r"\bseverab", r"\bshall\b",
]

# Cue words for each contract type; the type with the most distinct cues wins
TYPE_CUES = {
    "sale_of_goods": [
        "purchase price", "buyer", "seller", "goods", "vehicle", "conveyance of title", "title to",
        "bill of sale", "odometer", "as is", "merchantability", "down-payment", "down payment",
        "risk of loss", "delivery date", "vin",
    ],
    "services": [
        "services", "service level", "subscription", "customer data", "provider", "statement of work",
        "uptime", "subprocessor", "sub-processor", "license", "licence", "saas", "support",
        "security incident", "service credit", "renewal term",
    ],
}

# A run of underscores, or a bracketed placeholder such as [Insert Name]
PLACEHOLDER = re.compile(r"_{4,}|\[\s*(?:insert|enter|name|date|amount|address)[^\]]{0,40}\]", re.IGNORECASE)

# Blank fields needed before a document counts as an unfilled template
TEMPLATE_MIN_BLANKS = 6


def _distinct_cues(text: str, cues: list[str]) -> list[str]:
    return [cue for cue in cues if re.search(rf"\b{re.escape(cue)}\b", text)]


# Blank lines for signing (Name: ____, Date: ____) are normal in an unsigned contract
SIGNING_LABEL = re.compile(r"(?:name|title|date|dated|signature|signed|sign|by|witness|designation|place)\s*:?\s*$", re.IGNORECASE)
SIGNING_SECTION = re.compile(r"in witness whereof|signed (?:by|for and on behalf)|signatures?\s*(?:page|block)?\s*:?\s*\n", re.IGNORECASE)


def _term_blanks(text: str) -> list[re.Match]:
    """Blanks in the contract's terms: ignores the signature area and signing lines."""
    signing = SIGNING_SECTION.search(text)
    terms = text[: signing.start()] if signing else text
    blanks = []
    for match in PLACEHOLDER.finditer(terms):
        line_before = terms[: match.start()].rsplit("\n", 1)[-1]
        if SIGNING_LABEL.search(line_before):
            continue
        blanks.append(match)
    return blanks


# What a blank is for, judged from the words around it; the most specific hint is tried first
FIELD_HINTS = [
    ("delivery date", r"deliver"),
    ("jurisdiction / court", r"jurisdiction|courts? of"),
    ("governing law", r"laws? of the (?:state|country)|governed by"),
    ("price / payment amount", r"\$|dollars|rupees|\bprice\b|payment|amount|\bfee"),
    ("item details", r"\b(?:make|model|year|colou?r|body|miles|mileage|vin|odometer|serial|quantity|description)\b"),
    ("party names / addresses", r"between|among|\bseller\b|\bbuyer\b|\bparty\b|address|\bof\s*$"),
    ("dates", r"day of|\b20\s*$|\bdate"),
    ("term / duration", r"\b(?:term|days|months|years|period)\b"),
]


def _blank_examples(text: str, blanks: list[re.Match], limit: int = 6) -> list[str]:
    """Which kinds of terms are left blank, e.g. 'price / payment amount', 'delivery date'."""
    found: list[str] = []
    for match in blanks:
        line_start = text.rfind("\n", 0, match.start()) + 1
        context = PLACEHOLDER.sub(" ", text[max(line_start - 80, 0): match.start()]).lower()
        context = re.sub(r"\s+", " ", context).strip()
        for label, pattern in FIELD_HINTS:
            if re.search(pattern, context[-70:]):
                if label not in found:
                    found.append(label)
                break
    return found[:limit]


_MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DATE = (
    r"(\d{1,2}(?:st|nd|rd|th)?(?:\s+day\s+of)?\s+" + _MONTHS + r",?\s+\d{4}"
    r"|" + _MONTHS + r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
    r"|\d{1,2}[/.-]\d{1,2}[/.-]\d{4})"
)
# "entered into as of 1 January 2027", "dated March 3, 2026", "Effective Date: 01/02/2026"
EFFECTIVE_DATE = re.compile(
    r"(?:\bas\s+of|\bdated|\beffective\s+(?:date\s*[:\-]?|as\s+of|on|from)|\bmade\s+(?:on|this))\s*(?:the\s+)?" + _DATE,
    re.IGNORECASE,
)


def find_effective_date(full_text: str) -> str:
    """The first effective / signing date stated in the opening of the contract, as written."""
    match = EFFECTIVE_DATE.search(re.sub(r"\s+", " ", full_text or "")[:4000])
    return match.group(1).strip() if match else ""


def profile_contract(full_text: str) -> ContractProfile:
    text = re.sub(r"\s+", " ", full_text or "").lower()

    markers = sum(1 for m in CONTRACT_MARKERS if re.search(m, text))
    shall_count = len(re.findall(r"\bshall\b", text))
    # A contract binds parties: it has formalities AND repeated binding language.
    # Kept loose on purpose, so a real contract is never skipped by mistake.
    is_contract = markers >= 3 and shall_count >= 3

    term_blanks = _term_blanks(full_text or "")
    blanks = len(term_blanks)

    # A job document is read for the candidate, whatever its legal wording
    strong, weak = _distinct_cues(text, JOB_CUES_STRONG), _distinct_cues(text, JOB_CUES_WEAK)
    if is_job_document(strong, weak):
        job_cues = strong + weak
        kind = "job_offer" if OFFER_PHRASES.search(text) else "job_description"
        return ContractProfile(
            # An offer letter binds the candidate once signed; a job description does not
            is_contract=kind == "job_offer",
            contract_type=kind,
            contract_type_label=TYPE_LABELS[kind],
            type_cues=job_cues,
            blank_fields=blanks,
            effective_date=find_effective_date(full_text),
        )

    if not is_contract:
        return ContractProfile(
            is_contract=False,
            contract_type="not_a_contract",
            contract_type_label=TYPE_LABELS["not_a_contract"],
            blank_fields=blanks,
        )

    scores = {kind: _distinct_cues(text, cues) for kind, cues in TYPE_CUES.items()}
    best = max(scores, key=lambda kind: len(scores[kind]))
    contract_type = best if len(scores[best]) >= 3 else "general"
    # A sale contract can mention "services" in passing; it needs clearly more sale cues
    if best == "sale_of_goods" and len(scores["sale_of_goods"]) <= len(scores["services"]):
        contract_type = "services" if len(scores["services"]) >= 3 else "general"

    return ContractProfile(
        is_contract=True,
        contract_type=contract_type,
        contract_type_label=TYPE_LABELS[contract_type],
        type_cues=scores.get(contract_type, []),
        is_template=blanks >= TEMPLATE_MIN_BLANKS,
        blank_fields=blanks,
        blank_examples=_blank_examples(full_text or "", term_blanks) if blanks >= TEMPLATE_MIN_BLANKS else [],
        effective_date=find_effective_date(full_text),
    )
