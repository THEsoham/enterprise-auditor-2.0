from pydantic import BaseModel, Field


class VerificationResult(BaseModel):
    status: str
    verdict: str
    reasoning: str
    supporting_evidence: list[dict] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    # Which model actually produced the verdict, e.g. "local:qwen3.5:4b"
    verifier_model: str = ""
    # Kept for older saved reports; there is no fallback verifier, so always False now
    verifier_is_fallback: bool = False
    # The Skeptic's own yes/no checks, filled in before its verdict
    checks: dict = Field(default_factory=dict)
    # Result of the deterministic quote check run before the LLM verifier
    grounding: dict = Field(default_factory=dict)
