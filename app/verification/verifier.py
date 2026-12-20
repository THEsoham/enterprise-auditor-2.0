import json
import re

from dotenv import load_dotenv

from app import diagnostics, llm
from app.chunking.chunk_models import page_label
from app.verification.verification_models import VerificationResult


load_dotenv()

VALID_VERDICTS = {"ACCEPTED", "CORRECTED", "REJECTED", "UNSUPPORTED", "AMBIGUOUS"}

# The verifier model that answered most recently ("local:<model>"), for the health check
LAST_VERIFIER_USED: dict = {"model": "", "is_fallback": False}


def parse_json_object(content: str | None) -> dict | None:
    """Parse a JSON object from an LLM reply, tolerating markdown fences and preamble."""
    if not content:
        return None

    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content).strip()

    try:
        parsed = json.loads(content)
    except Exception:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
        except Exception:
            return None

    return parsed if isinstance(parsed, dict) else None


SYSTEM_PROMPT = (
    "You are an adversarial legal contract verifier and skeptic. "
    "Analyze the claim against the provided evidence and return raw JSON strictly matching the requested structure."
)


def build_prompt(finding: dict, evidence: list[dict]) -> str:
    """The Skeptic's user message (also used to build fine-tuning data)."""
    evidence_text = "\n\n".join(
        [
            (
                f"CHUNK ID: {item['chunk_id']}\n"
                f"PAGE: {page_label(item['metadata'])}\n"
                f"SECTION: {item['metadata'].get('section')}\n"
                f"TEXT:\n{item['text']}"
            )
            for item in evidence
        ]
    )

    return f"""
You are the Skeptic in an enterprise contract auditing system.

An Auditor has produced the following finding:

AUDITOR FINDING:
{json.dumps(finding, indent=2)}

ORIGINAL CONTRACT EVIDENCE:
{evidence_text}

Your job is to verify whether the Auditor's finding is
actually supported by the supplied contract evidence.

RULES:

1. Use ONLY the supplied evidence.
2. Do not invent contractual language.
3. Check the Auditor's claim against the actual text.
4. Check whether the quoted evidence actually exists.
5. Check whether each quote is actually about what the claim says. A real
   quote from a clause on a different topic does not support the claim, so
   the verdict is UNSUPPORTED. Example: a clause about hiring employees
   does not support a claim about ending the contract.
6. Check whether the page number is correct.
7. Check whether the chunk ID is correct.
8. Check whether the severity is proportionate to the text.
9. Identify contradictions or unsupported claims.
10. Check that plain_english and why_flagged name the right party for each
    right, cap or duty. If they reverse who benefits (e.g. say the Provider's
    liability is unlimited when the text caps it), the verdict is CORRECTED.
11. Check every limit the claim says the contract sets ("sole remedy", "only",
    "exclusive", "no other", "cannot", "at any time"). The limiting word must be
    in the quoted text itself. A contract that gives service credits and says
    nothing more has NOT made them the sole remedy. If the claim adds a limit
    the text does not state, the verdict is CORRECTED: say which words are
    missing, and whether the clause is then a protection for the Customer.
12. Do not perform a new independent audit.
13. Do not provide legal advice.
14. Return ONLY valid JSON.

Possible verdicts:

ACCEPTED     - claim, quotes and severity are all supported
CORRECTED    - mostly right, but something must be fixed (explain what)
AMBIGUOUS    - the evidence could be read either way
REJECTED     - the evidence contradicts the claim
UNSUPPORTED  - the evidence does not address the claim

Fill in "checks" first, then decide the verdict from them: "cited" is where the finding
says each quote is, "found" is where it really is in the evidence above.

Return exactly this structure:

{{
    "status": "verified",
    "checks": {{
        "cited": "chunk-XXXX page 1",
        "found": "chunk-XXXX page 1",
        "location_ok": true,
        "on_topic": true,
        "parties_ok": true,
        "no_added_limit": true,
        "severity_ok": true,
        "claim_matches_text": true
    }},
    "verdict": "ACCEPTED",
    "reasoning": "explanation",
    "supporting_evidence": [
        {{
            "chunk_id": "chunk-XXXX",
            "page": 1,
            "quote": "exact supporting quote"
        }}
    ],
    "contradictions": [],
    "confidence": 0.0
}}
"""


class Verifier:
    """
    Independent Skeptic: a local model (LLM_VERIFIER_MODEL) that is deliberately not the
    Auditor's model. If it fails or replies with unreadable JSON, the finding is reported as
    UNVERIFIED instead of being silently accepted.
    """

    def __init__(self, model: str | None = None):
        self.model = model or llm.verifier_model()

    def verify(
        self,
        finding: dict,
        evidence: list[dict]
    ) -> dict:

        prompt = build_prompt(finding, evidence)

        with diagnostics.purpose("skeptic"):
            content, used_model = self._local_verify(prompt)
        if content is not None:
            LAST_VERIFIER_USED.update(model=used_model, is_fallback=False)

        result = parse_json_object(content)
        if result is None:
            return self._unverified(
                "The Skeptic verifier was unavailable or returned an unreadable "
                "response, so this finding could not be independently verified.",
                used_model,
            )

        verdict = str(result.get("verdict", "AMBIGUOUS")).upper()
        if verdict not in VALID_VERDICTS:
            verdict = "AMBIGUOUS"

        try:
            confidence = float(result.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0

        return VerificationResult(
            status=str(result.get("status", "verified")),
            verdict=verdict,
            reasoning=str(result.get("reasoning", "")),
            supporting_evidence=[
                e for e in result.get("supporting_evidence") or [] if isinstance(e, dict)
            ],
            contradictions=[str(c) for c in result.get("contradictions") or []],
            confidence=max(0.0, min(confidence, 1.0)),
            verifier_model=used_model,
        ).model_dump()

    def _local_verify(self, prompt: str) -> tuple[str | None, str]:
        try:
            content = llm.chat_json(
                [
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT,
                    },
                    {"role": "user", "content": prompt},
                ],
                model=self.model,
            )
            return content or None, f"local:{self.model}"
        except Exception as e:
            print(f"[!] Skeptic verifier ({self.model}) failed ({e}).")
            return None, ""

    @staticmethod
    def _unverified(reasoning: str, used_model: str = "") -> dict:
        return VerificationResult(
            status="unverified",
            verdict="UNVERIFIED",
            reasoning=reasoning,
            confidence=0.0,
            verifier_model=used_model or "none",
        ).model_dump()
