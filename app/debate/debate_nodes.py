import copy

from app import diagnostics

from app.auditing.auditor import Auditor
from app.verification.verifier import Verifier
from app.verification.grounding import ground_evidence
from app.verification.rule_checks import check as rule_check, remove_invented, sides_from_parties
from app.verification.severity import fair_severity
from app.verification.verification_models import VerificationResult


class DebateNodes:

    def __init__(self):
        self.auditor = Auditor()
        self.verifier = Verifier()

    def initial_audit(self, state: dict) -> dict:

        result = self.auditor.audit(
            query=state["query"],
            n_results=5,
            extra_queries=state.get("search_queries") or None,
            sections=state.get("sections") or None,
        )

        state["finding"] = result.get("finding")
        state["evidence"] = result.get("evidence", [])
        state["audit_status"] = result.get("status", "")
        state["audit_reasoning"] = result.get("reasoning", "")
        # Measurement only: what the Auditor answered on first reading the evidence
        diagnostics.record("auditor_answer", round=1, status=state["audit_status"],
                           has_finding=bool(state["finding"]))

        return state

    def verify(self, state: dict) -> dict:

        finding = state.get("finding")

        if not finding:
            state["verification"] = VerificationResult(
                status="verified",
                verdict="UNSUPPORTED",
                reasoning="The Auditor did not generate a supported finding.",
                verifier_model="none",
            ).model_dump()

            return state

        # Deterministic check first: every quote must exist in the retrieved text.
        evidence = state.get("evidence", [])
        grounding = ground_evidence(finding, evidence)
        finding["evidence"] = grounding["grounded"]

        grounding_report = {
            "grounded_quotes": len(grounding["grounded"]),
            "ungrounded_quotes": [
                item.get("quote", "") for item in grounding["ungrounded"]
            ],
        }

        if not grounding["grounded"]:
            # No quote survived. Ask for a rebuttal if rounds remain; otherwise reject.
            final_round = state.get("round_number", 1) >= state.get("max_rounds", 3)
            state["verification"] = VerificationResult(
                status="verified",
                verdict="UNSUPPORTED" if final_round else "AMBIGUOUS",
                reasoning=(
                    "None of the quoted evidence could be found verbatim in the "
                    "retrieved contract text. Quotes must be copied exactly."
                ),
                contradictions=grounding_report["ungrounded_quotes"],
                verifier_model="grounding-check",
                grounding=grounding_report,
            ).model_dump()
            self._record_verdict(state)

            return state

        severity, why_lowered = fair_severity(finding)
        if why_lowered:
            diagnostics.record("severity_lowered", round=state.get("round_number", 1), title=finding.get("title", ""),
                               was=finding.get("severity"), now=severity, reason=why_lowered)
            finding["severity"] = severity

        verification = self.verifier.verify(
            finding=finding,
            evidence=evidence,
        )
        verification["grounding"] = grounding_report
        # Code checks for what the Skeptic tends to miss: a limit the quotes do not state, and
        # a mutual clause described as one-sided. They reopen an accepted finding; the one complaint
        # they overrule is "the claim is one-sided" about a claim that says "either party"
        checked = rule_check(finding, verification, sides_from_parties(state.get("parties")), evidence)
        if checked.get("verdict") != verification.get("verdict"):
            diagnostics.record("rule_check", round=state.get("round_number", 1), problems=checked.get("rule_checks", []), verdict=checked["verdict"])
        verification = checked

        state["verification"] = verification
        self._record_verdict(state)

        return state

    @staticmethod
    def _record_verdict(state: dict) -> None:
        """Measurement only: the Skeptic's (or the quote check's) verdict this round."""
        verification = state.get("verification") or {}
        diagnostics.record("skeptic_verdict", round=state.get("round_number", 1),
                           verdict=str(verification.get("verdict", "")).upper(),
                           checked_by=verification.get("verifier_model", ""))

    def rebuttal(self, state: dict) -> dict:

        revised_finding = self.auditor.generator.revise(
            query=state["query"],
            finding=state.get("finding") or {},
            verification=state.get("verification") or {},
            evidence=state.get("evidence", []),
        )

        # None means the Auditor conceded the finding cannot be supported
        if revised_finding is None:
            # Kept so the report can say the topic was checked and why the finding went;
            # without it the probe ended with no finding and no status, and vanished
            state["audit_status"] = "withdrawn"
            state["audit_reasoning"] = (
                f"The Auditor withdrew its finding ({self.auditor.generator.last_status}) after the Skeptic's "
                f"review. Auditor: {self.auditor.generator.last_reasoning} "
                f"Skeptic: {(state.get('verification') or {}).get('reasoning', '')}"
            ).strip()
        state["finding"] = revised_finding
        diagnostics.record("auditor_answer", round=state.get("round_number", 1) + 1,
                           status="revised" if revised_finding else self.auditor.generator.last_status,
                           has_finding=bool(revised_finding))

        state["round_number"] = (
            state.get("round_number", 1) + 1
        )

        return state

    def record_round(self, state: dict) -> dict:

        history = state.get("history", [])

        # Snapshot, so later rounds and scoring don't rewrite earlier rounds
        history.append(
            copy.deepcopy({
                "round": state.get("round_number", 1),
                "finding": state.get("finding"),
                "verification": state.get("verification"),
            })
        )

        state["history"] = history

        return state

    def finish(self, state: dict) -> dict:

        verification = state.get("verification") or {}

        state["final_status"] = verification.get(
            "verdict",
            "UNKNOWN",
        )

        if state.get("finding"):
            state["finding"] = remove_invented(state["finding"], state.get("evidence", []))
            if state["finding"].get("removed_statements"):
                diagnostics.record("invented_removed", statements=state["finding"]["removed_statements"])

        state["finished"] = True

        return state
