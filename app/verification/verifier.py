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


# The Skeptic has an 8K-token context; its instructions, the finding and the answer need the rest
MAX_EVIDENCE_TOKENS = 5000


def fit_evidence(finding: dict, evidence: list[dict], limit: int = MAX_EVIDENCE_TOKENS) -> list[dict]:
    """
    The evidence, cut to what the Skeptic can read. The chunks the finding quotes always stay; the
    others are added in order while there is room. Without this the model server would drop the
    start of a long prompt, which is where the finding is, and say nothing.
    """
    cited = {item.get("chunk_id") for item in finding.get("evidence") or [] if isinstance(item, dict)}
    room = limit - sum(llm.estimate_tokens(c.get("text", "")) for c in evidence if c.get("chunk_id") in cited)
    kept = set(cited)
    for chunk in evidence:
        size = llm.estimate_tokens(chunk.get("text", ""))
        if chunk.get("chunk_id") not in cited and size <= room:
            kept.add(chunk.get("chunk_id"))
            room -= size
    return [c for c in evidence if c.get("chunk_id") in kept]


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
4. The quotes, chunk IDs and page numbers have already been checked by code:
   every quote is verbatim in the evidence and cited to the right place. Do
   not re-check locations; check what the quotes MEAN.
5. Check whether each quote is actually about what the claim says. A real
   quote from a clause on a different topic does not support the claim, so
   the verdict is UNSUPPORTED. Example: a clause about hiring employees
   does not support a claim about ending the contract.
6. Check whether the clause binds one party or both. If the text says
   "either party", "each party", "both parties" or "neither party" but the
   claim says only one party has the right, duty or cap (e.g. "the Customer
   must give notice" when either party may), the verdict is CORRECTED.
7. Check whether the severity is proportionate to the text.
8. Identify contradictions or unsupported claims.
9. Check that the claim, plain_english and why_flagged name the right party
    for each right, cap or duty. If they reverse who benefits (e.g. say the
    Provider's liability is unlimited when the text caps it), the verdict is
    CORRECTED.
10. Check every limit the claim says the contract sets ("sole remedy", "only",
    "exclusive", "no other", "cannot", "at any time"). The limiting word must be
    in the quoted text itself. A contract that gives service credits and says
    nothing more has NOT made them the sole remedy. If the claim adds a limit
    the text does not state, the verdict is CORRECTED: say which words are
    missing, and whether the clause is then a protection for the Customer.
11. Do not perform a new independent audit.
12. Do not provide legal advice.
13. Return ONLY valid JSON.

Possible verdicts:

ACCEPTED     - claim, quotes and severity are all supported
CORRECTED    - mostly right, but something must be fixed (explain what)
AMBIGUOUS    - the evidence could be read either way
REJECTED     - the evidence contradicts the claim
UNSUPPORTED  - the evidence does not address the claim

Fill in "checks" first, then decide the verdict from them: "clause_binds" is "both parties"
if the quoted clause gives the same right or duty to both parties ("either party", "each
party", "both parties", "neither party"), otherwise "one party"; "claim_binds" is the same
question asked of the claim. If they differ, mutual_ok is false.

Return exactly this structure:

{{
    "status": "verified",
    "checks": {{
        "clause_binds": "one party",
        "claim_binds": "one party",
        "on_topic": true,
        "parties_ok": true,
        "mutual_ok": true,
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

        prompt = build_prompt(finding, fit_evidence(finding, evidence))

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
            checks=result.get("checks") if isinstance(result.get("checks"), dict) else {},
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
