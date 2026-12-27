"""
Checks on a finding that code can do more reliably than a small model, run after the Skeptic.

The fine-tuned Skeptics (Phi-3.5 v1-v3) fill in their checks and then follow them, but for
most flawed findings they mark every check as passed: they do not notice that a claim adds a
"sole remedy" the text never states, or describes an "either party" clause as one-sided (the
mistake both local models made on the sample contract's renewal clause). Both mistakes can be
seen in the words themselves, so they are checked here, the same way grounding.py checks quotes.

A check that fires only turns ACCEPTED into CORRECTED, with the reason, so the Auditor
revises the finding in the rebuttal round. It never drops a finding.
"""

import re

# Words that set a limit. In the claim, each must also be in a quote: otherwise the claim adds it
# "only" is left out: claims use it to describe ("only INR 6 lakhs is fixed"), and it raised most
# of the false alarms on correct findings in the training data
LIMIT_WORDS = ["sole", "exclusive", "exclusively", "cannot", "no other", "under no circumstances"]
# A clause that gives the same right or duty to both sides
MUTUAL = re.compile(r"\b(either|each|both|neither) part(y|ies)\b|\bmutual(ly)?\b|\bboth sides\b|\breciprocal\b", re.I)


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


def check(finding: dict, verification: dict, sides: list[list[str]] | None = None) -> dict:
    """The verification, turned from ACCEPTED into CORRECTED if a rule check fails."""
    problems = []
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
        return verification
    result = dict(verification)
    result["rule_checks"] = problems
    if str(verification.get("verdict", "")).upper() == "ACCEPTED":
        result["verdict"] = "CORRECTED"
        result["reasoning"] = " ".join(problems) + " (Rule check; the Skeptic had accepted: " + str(verification.get("reasoning", "")) + ")"
    return result
