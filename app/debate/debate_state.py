from typing import TypedDict


class DebateState(TypedDict, total=False):
    query: str
    # Rephrasings searched with the question, and the sections to search first
    search_queries: list[str]
    sections: list[str]
    # The planner's parties (names and role words), for the rule checks after the Skeptic
    parties: dict
    # How the Auditor's first answer ended ("supported", "no_issue", "not_found", ...) and why
    audit_status: str
    audit_reasoning: str

    finding: dict | None
    evidence: list[dict]

    verification: dict | None

    history: list[dict]

    round_number: int
    max_rounds: int

    final_status: str
    finished: bool