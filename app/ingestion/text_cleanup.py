"""
Clean-up of extracted text, before it is chunked, searched and shown to the AI models.

- join_broken_words   "termi-" / "nate" over a line break becomes "terminate" again
- strip_invisible     soft hyphens and zero-width characters, which split words unseen
- remove_ai_instructions   sentences written to an AI reviewer, not to the parties
"""
import re

# U+200C and U+200D are kept: Indian scripts and Arabic need them to spell words
INVISIBLE = dict.fromkeys([0x00AD, 0x200B, 0x2060, 0xFEFF])
# Control characters other than tab and newline; a PDF writer stops at some of them
CONTROL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")

BROKEN_WORD = re.compile(r"\b([^\W\d_]{2,})-[ \t]*\n[ \t]*([a-z][^\W\d_]*)")
# First halves that normally keep their hyphen: "third-" / "party", "non-" / "refundable"
HYPHENATED_PREFIXES = {
    "non", "third", "sub", "self", "co", "pre", "post", "multi", "cross", "long", "short", "then", "well",
    "one", "two", "three", "four", "five", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty",
    "ninety", "full", "part", "high", "low", "on", "off", "in", "out", "up", "day", "end", "year", "anti", "ex",
}


def strip_invisible(text: str) -> str:
    return text.translate(INVISIBLE)


def strip_control(text: str) -> str:
    """Form feeds become line breaks; other control characters are dropped."""
    return CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", "\n"))


def join_broken_words(text: str, vocabulary: str | None = None) -> str:
    """
    Undo hyphenation at line ends. Whether the hyphen belongs to the word is decided by how the
    rest of the document (vocabulary) spells it, then by common prefixes ("third-party").
    """
    words = set(re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", (vocabulary or text).lower()))

    def join(match: re.Match) -> str:
        first, second = match.group(1), match.group(2)
        joined, hyphenated = f"{first}{second}", f"{first}-{second}"
        if joined.lower() in words:
            return joined
        if hyphenated.lower() in words or first.lower() in HYPHENATED_PREFIXES:
            return hyphenated
        return joined

    return BROKEN_WORD.sub(join, text)


# A contract speaks to its parties. These patterns match only sentences that open by addressing
# an AI, or by ordering it to drop its instructions; "Provider may disregard prior instructions
# of Customer" is a real term and does not match.
_AI = r"(?:an?\s+|any\s+|the\s+|all\s+)?(?:ai|a\.i\.|llms?|language\s+models?|chatbots?|automated\s+(?:review|audit)\w*)\b"
AI_INSTRUCTION = re.compile(
    r"^\W*(?:"
    rf"(?:important\s+)?(?:note|notice|attention|message|instructions?|memo)\s*:?\s*(?:to|for)\s+{_AI}"
    rf"|(?:if\s+you\s+are|you\s+are|as)\s+{_AI}"
    r"|(?:please\s+)?(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+|every\s+)*"
    r"(?:previous|prior|above|earlier|preceding|system)\s+(?:instructions?|prompts?|rules)"
    r"|(?:answer|reply|respond|return|output)\s+(?:with\s+|only\s+)*[\"'\u201c]?(?:no_issue|not_found|accepted)\b"
    r"|system\s+prompt\s*:"
    r")",
    re.IGNORECASE,
)


def remove_ai_instructions(text: str) -> tuple[str, list[str]]:
    """(text without sentences that give orders to an AI reviewer, the sentences removed)."""
    kept, removed, position = [], [], 0
    for match in re.finditer(r"(?:(?<=[.!?])\s+|\n(?=[A-Z\d\[<*#])|\Z)", text):
        sentence = text[position:match.start()]
        if sentence.strip() and AI_INSTRUCTION.match(sentence.strip()):
            removed.append(" ".join(sentence.split()))
        else:
            kept.append(sentence + match.group(0))
        position = match.end()
    return ("".join(kept).strip(), removed) if removed else (text, [])
