from app import diagnostics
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

        # "Not in the contract" cannot be right when a section heading is about the topic. Small
        # models say it when one part of a long question has no answer, so ask once more, plainly:
        # repeating the same question with less evidence gets the same reply.
        if not finding and sections and self.generator.last_status == "not_found":
            in_section = [c for c in evidence if (c.get("metadata") or {}).get("section") in sections]
            if in_section:
                names = "' and '".join(dict.fromkeys(c["metadata"]["section"] for c in in_section))
                diagnostics.record("second_look", sections=sections)
                finding = self.generator.generate(
                    query=(
                        f"The section '{names}' is in the evidence and is about this topic. "
                        "Is what it says a risk or a protection for the Customer?"
                    ),
                    evidence=in_section,
                )

        return {
            "status": "supported" if finding else self.generator.last_status or "unsupported",
            "reasoning": self.generator.last_reasoning,
            "finding": finding,
            "evidence": evidence,
        }
