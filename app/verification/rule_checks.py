"""
Checks on a finding that code can do more reliably than a small model, run after the Skeptic.

The fine-tuned Skeptics (Phi-3.5 v1-v3) fill in their checks and then follow them, but for
most flawed findings they mark every check as passed: they do not notice that a claim adds a
"sole remedy" the text never states, or describes an "either party" clause as one-sided (the
mistake both local models made on the sample contract's renewal clause). Both mistakes can be
seen in the words themselves, so they are checked here, the same way grounding.py checks quotes.

A check that fires turns ACCEPTED into CORRECTED (or AMBIGUOUS, for a figure or an action the
contract does not contain), with the reason, so the Auditor revises the finding in the rebuttal
round. On its own it never drops a finding; it does stop one the Skeptic called unsupported from
being kept (see audit_pipeline.keep_grounded_finding).
"""

import re

from app.verification.numbers import unknown_figures

# Words that set a limit. In the claim, each must also be in a quote: otherwise the claim adds it
# "only" is left out: claims use it to describe ("only INR 6 lakhs is fixed"), and it raised most
# of the false alarms on correct findings in the training data
LIMIT_WORDS = ["sole", "exclusive", "exclusively", "cannot", "no other", "under no circumstances"]
# A clause that gives the same right or duty to both sides
MUTUAL = re.compile(r"\b(either|each|both|neither) part(y|ies)\b|\bmutual(ly)?\b|\bboth sides\b|\breciprocal\b", re.I)

ONLY_ONE_SIDE = re.compile(
    r"\bonly (?:the )?(?:provider|customer|company|candidate|vendor|client|buyer|seller|licensor|licensee|supplier"
    r"|contractor|employer|employee|intern|trainee|dealer|purchaser)\b", re.I)


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "


def added_limits(finding: dict) -> list[str]:
    """Limiting words in the claim that none of the quotes contains."""
    quotes = _words(" ".join(str(e.get("quote", "")) for e in finding.get("evidence") or []))
    claim = _words(str(finding.get("claim", "")))
    return [w for w in LIMIT_WORDS if f" {w} " in claim and f" {w} " not in quotes]


# Each side's usual role words, used when the contract's own names are not known
DEFAULT_SIDES = [
    ["Provider", "Service Provider", "Vendor", "Supplier", "Licensor", "Contractor", "Seller", "Consultant",
     "Dealer", "Company", "Employer"],
    ["Customer", "Client", "Buyer", "Licensee", "Purchaser", "Subscriber", "Employee", "Intern", "Trainee",
     "Candidate"],
]


def one_sided_framing(finding: dict, sides: list[list[str]] | None = None) -> bool:
    """The quotes give a right or duty to both parties, but the claim names only one side
    and never says the term is mutual. sides: each party's names (company name, role word)."""
    quotes = " ".join(str(e.get("quote", "")) for e in finding.get("evidence") or [])
    claim = str(finding.get("claim", ""))
    if not MUTUAL.search(quotes) or MUTUAL.search(claim):
        return False
    # "Only the Provider may stop renewal; the Customer is locked in" names both and is still wrong
    if ONLY_ONE_SIDE.search(claim):
        return True
    named = [
        side for side in (sides or DEFAULT_SIDES)
        if any(name and re.search(rf"\b{re.escape(name)}\b", claim, re.I) for name in side)
    ]
    return len(named) == 1


def sides_from_parties(parties: dict | None) -> list[list[str]]:
    """The two sides' names from the planner's parties dict, plus the usual role words."""
    parties = parties or {}
    return [
        [parties.get("provider", ""), parties.get("provider_role", ""), *DEFAULT_SIDES[0]],
        [parties.get("customer", ""), parties.get("customer_role", ""), *DEFAULT_SIDES[1]],
    ]


# What a party does under the claim, and the words a contract uses for it. A claim that says the
# Provider may suspend, when nothing in the evidence does, has made that up.
ACTIONS = {
    "suspend": r"suspen|switch(?:es|ed)? off|paus|block|withhold|disabl|cut(?:s|ting)? off|stop",
    "sell": r"\bs(?:ell|old|ale)|commerciali|monetis|monetiz|licen[sc]",
    "forfeit": r"forfeit|non-?refundable|not (?:be )?refund|keep|retain|lose",
    "prepaid": r"prepa|advance|upfront|deposit",
    "indemnif": r"indemn|hold harmless|defend",
}


def invented_actions(claim: str, source: str) -> list[str]:
    return [
        word for word, wording in ACTIONS.items()
        if re.search(rf"\b{word}", claim, re.I) and not re.search(wording, source, re.I)
    ]


# Terms that hurt the Customer whatever the finding calls them
AGAINST_CUSTOMER = re.compile(
    r"\b(?:customer|client|buyer|candidate|employee)(?:['\u2019]s)?\s+(?:total\s+|aggregate\s+)?liability\b[^.]{0,40}"
    r"\b(?:not (?:be )?(?:limited|capped)|unlimited|uncapped|without limit)"
    r"|\b(?:customer|client|buyer|candidate|employee) (?:may not|has no right to|waives)\b", re.I)


def harmful_protection(finding: dict) -> bool:
    """A finding filed as a protection whose own quote is a term against the Customer."""
    if str(finding.get("finding_type", "")).lower() != "protection":
        return False
    return any(AGAINST_CUSTOMER.search(str(e.get("quote", ""))) for e in finding.get("evidence") or [])


# What the reader is told about the contract. The suggested wording is left out: it proposes new terms
STATEMENTS = ("title", "claim", "plain_english", "why_flagged", "reasoning")


def remove_invented(finding: dict, evidence: list[dict]) -> dict:
    """
    The finding without the sentences that state a figure or an action the contract text does not
    have. Told about such a mistake, the Auditor often repeats it, and it must not reach the
    report. A claim with nothing left is replaced by the contract's own words.
    """
    source = " ".join(str(c.get("text", "")) for c in evidence or [])
    quotes = [str(e.get("quote", "")) for e in finding.get("evidence") or [] if e.get("quote")]
    if not source or not quotes:
        return finding
    verbatim = "The contract says: " + " ".join(f"\u201c{q}\u201d" for q in quotes[:2])
    result = dict(finding)
    removed = []
    for field in STATEMENTS:
        text = str(finding.get(field) or "")
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
            wrong = unknown_figures(sentence, source) or invented_actions(sentence, source)
            (removed if wrong else kept).append(sentence)
        if len(kept) == len(re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)):
            continue
        fallback = f"Check the {finding.get('category') or 'quoted'} terms".replace("_", " ") if field == "title" else verbatim
        result[field] = " ".join(kept) or (fallback if field in ("title", "claim", "plain_english") else "")
    if removed:
        result["removed_statements"] = list(dict.fromkeys(removed))
    return result


def mistaken_mutual_complaint(finding: dict, verification: dict, sides: list[list[str]] | None = None) -> bool:
    """
    The Skeptic often reads "Either party may ..." in a claim as naming one party and asks for the
    sentence that is already there. True only when that is its one complaint and the words show it
    is wrong: every quote and the claim are mutual, and nothing the reader is told singles out a side.
    """
    checks = verification.get("checks") or {}
    if str(verification.get("verdict", "")).upper() != "CORRECTED":
        return False
    if [name for name, passed in checks.items() if passed is False] != ["mutual_ok"]:
        return False
    quotes = [str(e.get("quote") or "") for e in finding.get("evidence") or [] if e.get("quote")]
    claim = str(finding.get("claim", ""))
    if not quotes or not all(MUTUAL.search(q) for q in quotes) or not MUTUAL.search(claim):
        return False
    told = " ".join(str(finding.get(f) or "") for f in ("title", "claim", "plain_english", "why_flagged"))
    names = [name for side in (sides or DEFAULT_SIDES) for name in side if name]
    return not any(re.search(rf"\b{re.escape(name)}\b", told, re.I) for name in names)


def check(
    finding: dict, verification: dict, sides: list[list[str]] | None = None, evidence: list[dict] | None = None
) -> dict:
    """
    The verification, turned from ACCEPTED into CORRECTED if a rule check fails, or into AMBIGUOUS
    if the claim states facts the evidence (the passages the Auditor read) does not contain.
    """
    problems = []
    invented = []
    source = " ".join(str(c.get("text", "")) for c in evidence or [])
    if source:
        figures = unknown_figures(f"{finding.get('claim', '')} {finding.get('title', '')}", source)
        if figures:
            invented.append(
                "These figures are not in the contract text: " + ", ".join(f"{n:g}" for n in figures)
                + ". Use only figures the text states."
            )
        actions = invented_actions(str(finding.get("claim", "")), source)
        if actions:
            invented.append(
                "Nothing in the contract text supports this part of the claim: " + ", ".join(actions) + ". Remove it."
            )
    if harmful_protection(finding):
        problems.append("The quoted term works against the Customer, so this is a risk, not a protection.")
    problems = invented + problems
    limits = added_limits(finding)
    if limits:
        problems.append(
            "The claim sets a limit the quoted text does not state: "
            + ", ".join(f'"{w}"' for w in limits) + " is not in any quote. Remove it or quote the words that set it."
        )
    if one_sided_framing(finding, sides):
        problems.append(
            "The quoted clause applies to both parties (\"either party\", \"each party\" or similar), "
            "but the claim names only one. Say that the term is mutual."
        )
    if not problems:
        if mistaken_mutual_complaint(finding, verification, sides):
            return {**verification, "verdict": "ACCEPTED", "reasoning": (
                "The claim and the quoted text both say the term binds both parties. (Rule check; the Skeptic had "
                "read the claim as one-sided: " + str(verification.get("reasoning", "")) + ")")}
        return verification
    result = dict(verification)
    result["rule_checks"] = problems
    if str(verification.get("verdict", "")).upper() == "ACCEPTED":
        result["verdict"] = "AMBIGUOUS" if invented else "CORRECTED"
        result["reasoning"] = " ".join(problems) + " (Rule check; the Skeptic had accepted: " + str(verification.get("reasoning", "")) + ")"
    return result
