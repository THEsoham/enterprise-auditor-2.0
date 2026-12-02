import json
import os
import re
import threading
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.chunking.chunk_models import page_label
from app.verification.verification_models import VerificationResult


load_dotenv()

VALID_VERDICTS = {"ACCEPTED", "CORRECTED", "REJECTED", "UNSUPPORTED", "AMBIGUOUS"}

# The verifier that actually answered most recently ("gemini:..." or "openai:..."), so the
# health check can report a Gemini key that is configured but failing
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


# "Please retry in 20h27m59.9s" in the message, or RetryInfo "retryDelay": "73679s"
_RETRY_DELAY = re.compile(r"retryDelay'?\"?:\s*'?\"?(\d+(?:\.\d+)?)s")
_RETRY_IN = re.compile(r"retry in\s+(?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*(?:(\d+(?:\.\d+)?)s)?", re.I)


def gemini_error_kind(error: Exception) -> tuple[str, float | None]:
    """
    Sort a Gemini error into what to do next:
      ("per_minute", seconds) - rate limit; wait a moment and try the same model again
      ("daily", seconds)      - daily quota used up; skip the model until it resets
      ("other", None)         - outage, overload, bad response; skip it for a short while
    seconds is Gemini's own suggested wait, when it gives one.
    """
    text = str(error)
    if getattr(error, "code", None) != 429 and "RESOURCE_EXHAUSTED" not in text:
        return "other", None

    delay = None
    match = _RETRY_DELAY.search(text)
    if match:
        delay = float(match.group(1))
    else:
        match = _RETRY_IN.search(text)
        if match and any(match.groups()):
            h, m, sec = (float(g) if g else 0.0 for g in match.groups())
            delay = h * 3600 + m * 60 + sec

    if "PerDay" in text or "per day" in text.lower():
        return "daily", delay
    if "PerMinute" in text or "per minute" in text.lower() or (delay is not None and delay <= 120):
        return "per_minute", delay
    # A 429 that names no window: treat it as a short rate limit
    return "per_minute", delay


class GeminiVerifier:
    """
    Independent Skeptic. Tries the configured Gemini models in order, then
    falls back to OpenAI. If every model fails, the finding is reported as
    UNVERIFIED instead of being silently accepted.
    """

    # A model that fails is skipped for this long, so one outage does not
    # slow down every remaining probe, but Gemini is retried later.
    COOLDOWN_SECONDS = 120
    # On a per-minute rate limit, wait and try the same model again this many times
    RATE_LIMIT_RETRIES = 2
    # Longest single wait before a retry; a longer suggested wait skips to the next model
    MAX_RATE_LIMIT_WAIT = 20.0
    # A model whose daily quota is used up is skipped until it resets, at most this long
    MAX_DAILY_COOLDOWN = 6 * 3600
    _cooldown_until: dict[str, float] = {}
    _cooldown_lock = threading.Lock()

    def __init__(self, model: str | None = None):
        primary = model or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        fallbacks = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(",")
        self.models = list(dict.fromkeys(
            m.strip() for m in [primary, *fallbacks] if m.strip()
        ))
        # Deliberately not the Auditor's model, so a model never marks its own work
        self.openai_model = os.getenv("OPENAI_VERIFIER_MODEL", "gpt-4o")

        api_key = os.getenv("GEMINI_API_KEY")
        use_gemini = os.getenv("USE_GEMINI", "true").lower() == "true"
        self.client = None

        if api_key and use_gemini:
            try:
                self.client = genai.Client(
                    api_key=api_key,
                    # HttpOptions.timeout is in milliseconds
                    http_options=types.HttpOptions(
                        timeout=int(os.getenv("GEMINI_TIMEOUT_MS", "25000"))
                    ),
                )
            except Exception as e:
                print(f"[!] Gemini client could not be created ({e}). Using OpenAI Skeptic only.")

    def verify(
        self,
        finding: dict,
        evidence: list[dict]
    ) -> dict:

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

        prompt = f"""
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

Return exactly this structure:

{{
    "status": "verified",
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

        content, used_model = self._gemini_verify(prompt)
        if content is None:
            content, used_model = self._openai_verify(prompt)
        if content is not None:
            LAST_VERIFIER_USED.update(model=used_model, is_fallback=used_model.startswith("openai:"))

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
            verifier_is_fallback=used_model.startswith("openai:"),
        ).model_dump()

    def _gemini_verify(self, prompt: str) -> tuple[str | None, str]:
        if not self.client:
            return None, ""

        for model in self.models:
            with self._cooldown_lock:
                if self._cooldown_until.get(model, 0.0) > time.time():
                    continue

            text = self._call_with_retry(model, prompt)
            if text:
                return text, f"gemini:{model}"

        return None, ""

    def _call_with_retry(self, model: str, prompt: str) -> str | None:
        """One model: retry after a per-minute rate limit, then cool it down if it still fails."""
        for attempt in range(self.RATE_LIMIT_RETRIES + 1):
            try:
                resp = self.client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0,
                        response_mime_type="application/json",
                    ),
                )
                return resp.text or None
            except Exception as e:
                kind, delay = gemini_error_kind(e)
                wait = delay if delay is not None else 5.0 * (attempt + 1)
                if kind == "per_minute" and attempt < self.RATE_LIMIT_RETRIES and wait <= self.MAX_RATE_LIMIT_WAIT:
                    print(f"[!] Gemini model {model} rate-limited; retrying in {wait:.0f} s.")
                    time.sleep(wait + 0.5)
                    continue

                if kind == "daily":
                    cooldown = min(delay or self.MAX_DAILY_COOLDOWN, self.MAX_DAILY_COOLDOWN)
                elif kind == "per_minute":
                    cooldown = min(max(wait, 10.0), self.COOLDOWN_SECONDS)
                else:
                    cooldown = self.COOLDOWN_SECONDS
                with self._cooldown_lock:
                    self._cooldown_until[model] = time.time() + cooldown
                print(f"[!] Gemini model {model} unavailable ({kind}: {str(e)[:120]}). "
                      f"Skipping it for {cooldown:.0f} s; trying next verifier.")
                return None
        return None

    def _openai_verify(self, prompt: str) -> tuple[str | None, str]:
        try:
            from openai import OpenAI
            client = OpenAI()
            response = client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an adversarial legal contract verifier and skeptic. "
                            "Analyze the claim against the provided evidence and return raw JSON strictly matching the requested structure."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0,
                response_format={"type": "json_object"},
                timeout=20.0,
            )
            return response.choices[0].message.content, f"openai:{self.openai_model}"
        except Exception as e:
            print(f"[!] OpenAI Skeptic fallback failed ({e}).")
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
