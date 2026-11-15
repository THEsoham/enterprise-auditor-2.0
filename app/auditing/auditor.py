from app.auditing.finding_generator import FindingGenerator
from app.retrieval.retriever import Retriever


class Auditor:

    def __init__(self):
        self.retriever = Retriever()
        self.generator = FindingGenerator()

    def audit(
        self,
        query: str,
        n_results: int = 5,
        extra_queries: list[str] | None = None,
        sections: list[str] | None = None,
    ) -> dict:
        """
        Find the evidence for the question, then ask the Auditor model to answer from it.
        status is "supported" with a finding, or "no_issue" / "not_found" / "unsupported" /
        "unreadable" without one.
        """
        evidence = self.retriever.search(
            query=query,
            n_results=n_results,
            extra_queries=extra_queries,
            sections=sections,
        )

        if not evidence:
            return {
                "status": "not_found",
                "reasoning": "No contract text matched the question.",
                "finding": None,
                "evidence": [],
            }

        finding = self.generator.generate(
            query=query,
            evidence=evidence,
        )

        return {
            "status": "supported" if finding else self.generator.last_status or "unsupported",
            "reasoning": self.generator.last_reasoning,
            "finding": finding,
            "evidence": evidence,
        }
