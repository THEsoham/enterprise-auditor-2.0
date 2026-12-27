"""Figures in contract text: read as digits or words, compared across units, checked for conflicts."""
import re

UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_ONE = "(?:" + "|".join([*TENS, *sorted(UNITS, key=len, reverse=True), "hundred"]) + ")"
_NUMBER = rf"\b{_ONE}(?:[\s-]+(?:and\s+)?{_ONE})*\b"
WORDS = re.compile(_NUMBER, re.IGNORECASE)
DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
# "10.1 Provider ...", "Section 9", "Clause 4.3", "Schedule 2": labels, not terms
LABELS = re.compile(
    r"(?:(?:^|\n|(?<=[.;:]\s))\s*\d{1,2}(?:\.\d{1,2})*\.?\s+(?=[A-Z\"\u201c]))"
    r"|\b(?i:sections?|clauses?|articles?|schedules?|annexures?|chunk)[\s-]*\d+(?:\.\d+)*")
CONFLICT = re.compile(rf"({_NUMBER})\s*\(\s*(\d{{1,3}})\s*%?\s*\)", re.IGNORECASE)


def words_to_number(words: str) -> int:
    total = 0
    for word in re.findall(r"[a-z]+", words.lower()):
        if word == "hundred":
            total = max(total, 1) * 100
        else:
            total += UNITS.get(word, TENS.get(word, 0))
    return total


def figures(text: str) -> set[float]:
    """Every figure in the text, without clause numbers."""
    text = LABELS.sub(" ", text or "")
    found = {float(m.group(0).replace(",", "")) for m in DIGITS.finditer(text)}
    return found | {float(words_to_number(m.group(0))) for m in WORDS.finditer(text)}


def unknown_figures(claim: str, source: str) -> list[float]:
    """
    Figures in the claim that the source does not have in any usual form: 1 year is 12 months,
    2 weeks are 14 days, 48 hours are 2 days, and INR 4,20,000 is 4.2 lakh.
    """
    known = figures(source) | {0.0, 1.0}
    scales = (12, 7, 24, 1e3, 1e5, 1e6, 1e7)
    # 0 and 1 are always allowed but not converted: a "12" needs a real year or twelve in the source
    real = figures(source)
    allowed = known | {round(n * s, 4) for n in real for s in scales} | {round(n / s, 4) for n in real for s in scales}
    # 180 days are 6 months, but only a figure that really counts days or months converts by 30
    for number, unit in re.findall(r"(\d+)\)?\s*(?:calendar\s+)?(day|month)s?\b", source, re.IGNORECASE):
        allowed.add(round(int(number) * 30 if unit.lower() == "month" else int(number) / 30, 4))
    claimed = figures(claim)
    # Sums the reader can follow: "CTC is 10 lakhs, only 6 is fixed; the remaining 4 (40%) ...".
    # Both numbers must be in the claim and the contract, so a bare wrong figure still counts.
    shown = [n for n in claimed if round(n, 4) in allowed]
    derived = {round(abs(a - b), 4) for a in shown for b in shown}
    parts = {*shown, *derived}
    percents = {float(round(100 * a / b)) for a in parts for b in shown if b and a < b}
    return sorted(n for n in claimed if round(n, 4) not in allowed | derived | percents)


def conflicting_figures(text: str) -> list[str]:
    """"thirty (90)": a term whose words and digits disagree."""
    return [" ".join(m.group(0).split()) for m in CONFLICT.finditer(text or "")
            if words_to_number(m.group(1)) != int(m.group(2))]
