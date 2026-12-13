"""
Key facts of a job document (offer letter, appointment letter, job description or placement
notice): what a student needs at a glance, such as pay, role, location, dates and eligibility.

Each fact is answered by the local Auditor model from the passages that mention it, with a
word-for-word quote. A fact is kept only if its quote is really in the document (the same check
the findings use), so a value the model invented is shown as "Not stated", never as a fact.
Long documents (30+ pages) are searched per fact, so each call stays inside the model's context.
"""

import re

from pydantic import BaseModel

from app import llm
from app.auditing.finding_generator import format_evidence
from app.chunking.chunk_models import page_of_quote
from app.verification.grounding import quote_in_text
from app.verification.verifier import parse_json_object

NOT_STATED = "Not stated"

# id, label, what to extract, search phrasing
FACT_FIELDS = [
    ("company", "Company", "the hiring company's name", "company organisation employer name"),
    ("role", "Role", "the job title, designation or profile offered", "designation role profile offered position"),
    ("pay", "CTC / Salary", "the annual CTC or salary, with the fixed and variable split if stated",
     "CTC per annum fixed variable salary package LPA"),
    ("stipend", "Stipend", "the internship or training stipend and how often it is paid", "stipend per month internship"),
    ("probation", "Probation / Training", "the probation or training period and the pay during it",
     "probation period training period pay during probation"),
    ("joining", "Joining Date & Duration", "the joining date and, for an internship, its duration",
     "joining date date of joining internship duration"),
    ("location", "Location & Work Mode", "the work location and whether it is on-site, hybrid or remote",
     "job location joining location work from office hybrid remote"),
    ("hours", "Working Days & Hours", "the working days, hours and shifts", "working days working hours shift timings"),
    ("eligibility", "Eligibility", "who may apply: degree, branch, batch, minimum marks, backlogs",
     "eligibility criteria percentage CGPA backlogs batch branch"),
    ("process", "Selection Process", "the selection rounds or interview process", "selection process rounds assessment interview"),
    ("deadline", "Apply / Accept By", "the last date and time to apply, register or accept the offer",
     "apply register on or before last date accept the offer by"),
    ("bond", "Bond / Fees / Penalties", "any service bond, minimum service period, penalty, deposit or fee",
     "service bond agreement penalty deposit fee original certificates"),
    ("notice", "Notice Period", "the notice period to resign and for the company to terminate",
     "notice period resignation termination"),
    ("benefits", "Benefits & Leave", "leave, insurance, PF, gratuity, allowances and other benefits",
     "leave insurance provident fund benefits allowances"),
]

# A fragment of a stitched-together quote must be this long to count as evidence on its own
MIN_FRAGMENT_CHARS = 10

# Facts asked in one model call; small enough for a 4B model to answer each one carefully
BATCH_SIZE = 4
# Passages searched per fact when the document is too long to give whole
PASSAGES_PER_FACT = 3
MAX_PASSAGES_PER_BATCH = 8

SYSTEM_PROMPT = """You extract facts from a job document (offer letter, appointment letter, job
description or placement notice) for a student. Return only JSON.

For each requested fact:
- "value": the fact in a few plain words, with every number, amount, date and condition exactly as
  written (e.g. "Rs. 8 LPA: Rs. 4 L fixed + Rs. 4 L variable"). If the document does not state it,
  or says it will be told later, say so: "Not stated" or "To be notified".
- "quote": the exact words from the passages that state it, copied character for character
  (one sentence or line). Empty if the value is "Not stated".
Never guess or use outside knowledge. A fact that is not in the passages is "Not stated"."""


class KeyFact(BaseModel):
    id: str
    label: str
    value: str = NOT_STATED
    quote: str = ""
    page: int | None = None
    # True when the quote was found word for word in the document
    grounded: bool = False


class JobFactsExtractor:
    def __init__(self, retriever, model: str | None = None):
        self.retriever = retriever
        self.model = model or llm.auditor_model()
        # The model call, replaceable in tests
        self.chat = llm.chat_json

    def extract(self) -> list[dict]:
        facts: list[KeyFact] = []
        for start in range(0, len(FACT_FIELDS), BATCH_SIZE):
            batch = FACT_FIELDS[start:start + BATCH_SIZE]
            evidence = self._evidence(batch)
            try:
                answers = self._ask(batch, evidence)
            except Exception as error:
                print(f"  [WARN] Key facts skipped for {', '.join(f[1] for f in batch)}: {error}")
                answers = {}
            for fact_id, label, _, _ in batch:
                facts.append(self._checked(fact_id, label, answers.get(fact_id) or {}, evidence))
        return [f.model_dump() for f in facts]

    def _evidence(self, batch: list[tuple]) -> list[dict]:
        whole = self.retriever.whole_document()
        if whole is not None:
            return whole
        passages: dict[str, dict] = {}
        for _, _, what, search in batch:
            for chunk in self.retriever.search(what, n_results=PASSAGES_PER_FACT, extra_queries=[search], expand=False):
                passages.setdefault(chunk["chunk_id"], chunk)
        # Reading order (chunk IDs are numbered in order), so a table row stays next to its heading
        ordered = sorted(passages.values(), key=lambda c: c.get("chunk_id", ""))
        return ordered[:MAX_PASSAGES_PER_BATCH]

    def _ask(self, batch: list[tuple], evidence: list[dict]) -> dict:
        wanted = "\n".join(f'- "{fact_id}": {what}' for fact_id, _, what, _ in batch)
        example = ", ".join(f'"{fact_id}": {{"value": "...", "quote": "..."}}' for fact_id, _, _, _ in batch)
        prompt = (
            f"FACTS TO EXTRACT:\n{wanted}\n\nPASSAGES:\n{format_evidence(evidence)}\n\n"
            f"Return {{{example}}}"
        )
        content = self.chat(
            [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            model=self.model,
        )
        data = parse_json_object(content) or {}
        # Some models wrap the answers in {"facts": {...}}
        if isinstance(data.get("facts"), dict):
            data = data["facts"]
        return {k: v for k, v in data.items() if isinstance(v, dict)}

    @staticmethod
    def _checked(fact_id: str, label: str, answer: dict, evidence: list[dict]) -> KeyFact:
        value = " ".join(str(answer.get("value") or "").split())
        raw_quote = str(answer.get("quote") or "")
        if not value or value.lower().startswith("not stated") or value.lower() in {"n/a", "none", "unknown"}:
            return KeyFact(id=fact_id, label=label)

        quote, chunk = _grounded_quote(raw_quote, evidence)
        if chunk is None:
            # "To be notified" is a real answer the document gives, even without a clean quote
            if "notif" in value.lower() or "informed" in value.lower():
                return KeyFact(id=fact_id, label=label, value=value)
            # A value the document does not back up is not shown as a fact
            return KeyFact(id=fact_id, label=label)

        page = page_of_quote(chunk, quote.split(" … ")[0]) or (chunk.get("metadata") or {}).get("page_number")
        return KeyFact(id=fact_id, label=label, value=value, quote=quote, page=page, grounded=True)


def _locate(quote: str, evidence: list[dict]) -> dict | None:
    return next((c for c in evidence if quote and quote_in_text(quote, c.get("text", ""))), None)


def _grounded_quote(raw_quote: str, evidence: list[dict]) -> tuple[str, dict | None]:
    """
    The quote and the passage it is in. Small models often stitch two lines of a notice into one
    quote ("2027 B.Tech students with 60% and no backlogs"), which is not in the text as a whole.
    Then each line or sentence that is in the text on its own is kept, joined with " … ";
    nothing is rewritten.
    """
    quote = " ".join(raw_quote.split())
    chunk = _locate(quote, evidence)
    if chunk is not None:
        return quote, chunk

    fragments = [
        " ".join(part.split()).strip(" :;,-")
        for part in re.split(r"\n|(?<=[.;])\s+|\s:\s", raw_quote)
    ]
    found = [(f, _locate(f, evidence)) for f in fragments if len(f) >= MIN_FRAGMENT_CHARS]
    found = [(f, c) for f, c in found if c is not None]
    if not found:
        return quote, None
    return " … ".join(f for f, _ in found[:3]), found[0][1]


def company_name(facts: list[dict]) -> str | None:
    """The company named in the key facts, if one was found in the document."""
    for fact in facts:
        if fact.get("id") == "company" and fact.get("grounded"):
            name = fact.get("value", "").strip()
            return name[:80] if name else None
    return None


def facts_summary(facts: list[dict]) -> str:
    """One line per stated fact, for the audit memo."""
    return "\n".join(f"{f['label']}: {f['value']}" for f in facts if f.get("value") != NOT_STATED)

