"""
Keeps "critical" for terms that could be fatal to the deal, as the Auditor's prompt defines it.

A critical risk becomes a deal-breaker in the report, and the Skeptic accepts that label even on 1%
late interest. This only ever lowers a severity: to medium for a term known to be common or binding
on both sides, and by one step, to high, when nothing in the finding shows a grave term.
"""

import re

from app.verification.rule_checks import DEFAULT_SIDES, MUTUAL

# Terms that can be fatal: exit, liability, ownership, data, indemnity, no warranty, money or
# documents held back, and rights one side can use as it likes
GRAVE = re.compile(
    r"\bterminat(?:e|es|ed) (?:this|the|for|at|on|only|immediately)\b(?! cause)|\bend (?:this|the) (?:agreement|contract|employment)"
    r"|\bliability\b|\bliable (?:for|to (?:pay|the))\b|\bunlimited\b|\bindemn|\bhold harmless|\bown(?:s|ed|ership)\b|\bbelongs? to\b|\bintellectual property"
    r"|\b(?:customer|client|company|licensee|personal)(?:['\u2019]s)? data\b|\bdata\b[^.]{0,40}\b(?:sell|share|disclos)"
    r"|\b(?:sell|share|disclos)\w*[^.]{0,40}\bdata\b|\bas[ -]is\b|\bdisclaim|\bwarrant"
    r"|\bliquidated damages\b|\bpenalt|\bcertificates?\b|\bnon-?refundable\b|\bforfeit|\bwaive|\bsuspend"
    r"|\bat any time\b|\bsole discretion\b|\bby any amount\b|\bperformance-linked\b|\bnegligen|\blien", re.I)

# Common, negotiable terms: medium in the Auditor's own scale
COMMON = re.compile(
    r"\bautomatic(?:ally)? (?:renew|extend)|\brenews? automatically|\bnon-?renewal\b|\bstop renewal\b"
    r"|\b(?:joining|signing|retention) bonus\b|\bpre-?placement offer\b|\baudit (?:once|twice|rights?)\b"
    r"|\b(?:logo|trade ?marks?|publicity)\b|\bservice credits?\b|\bnot eligible for paid leave\b"
    r"|\b(?:rotational|night) shifts?\b|\bbackups?\b", re.I)

INTEREST = re.compile(r"\binterest\b", re.I)
RATE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent)[^.%]{0,30}?\b(month|annum|year|annual)", re.I)
MAX_MONTHLY_INTEREST = 2.0


def _ordinary_interest(text: str) -> bool:
    """Late interest at a stated, usual rate: at most 2% a month or 24% a year."""
    rates = [float(n) * (1 if unit.lower() == "month" else 1 / 12) for n, unit in RATE.findall(text)]
    return bool(INTEREST.search(text) and rates) and max(rates) <= MAX_MONTHLY_INTEREST


def _names_a_side(text: str) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text, re.I) for side in DEFAULT_SIDES for name in side)


def _binds_both_sides(quotes: list[str], claim: str) -> bool:
    """The claim and a quote say so, and nothing else singles out one side ("but only Customer pays")."""
    return bool(
        MUTUAL.search(claim) and not _names_a_side(claim)
        and any(MUTUAL.search(q) for q in quotes)
        and all(MUTUAL.search(q) or not _names_a_side(q) for q in quotes)
    )


def fair_severity(finding: dict) -> tuple[str, str]:
    """(severity, why it was lowered). The reason is empty when the severity stays as it is."""
    severity = str(finding.get("severity") or "").lower()
    if severity not in ("high", "critical") or str(finding.get("finding_type") or "").lower() == "protection":
        return severity, ""
    quotes = [str(e.get("quote") or "") for e in finding.get("evidence") or [] if isinstance(e, dict)]
    quotes = [q for q in quotes if q.strip()]
    claim = str(finding.get("claim") or "")
    if not quotes:
        return severity, ""
    text = " ".join([*quotes, claim])
    grave = GRAVE.search(text)

    if _ordinary_interest(text) and not grave:
        return "medium", "late interest at a usual rate"
    if severity == "high":
        return severity, ""
    if _binds_both_sides(quotes, claim):
        return "medium", "the term binds both sides"
    if grave:
        return severity, ""
    if COMMON.search(text):
        return "medium", "a common, negotiable term"
    return "high", "nothing in the quoted text could be fatal to the deal"
