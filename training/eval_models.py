"""
Score local models on the held-out test set (training/data/*_test.jsonl), through the same
Ollama API the app uses, so a fine-tuned model can be compared with the one it replaces.

    .venv/Scripts/python.exe training/eval_models.py --role generator --model contract-auditor
    .venv/Scripts/python.exe training/eval_models.py --role skeptic --model contract-skeptic-ft

Generator metrics: valid JSON, right status (supported / no_issue / not_found), right finding
type and severity, every quote copied verbatim from the evidence, right chunk IDs.
Skeptic metrics: valid JSON, right verdict, and the rate of flawed findings it let through
as ACCEPTED (the error that matters most).
Results go to training/results/<role>-<model>.json.
"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import llm  # noqa: E402
from app.verification.verifier import parse_json_object  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RESULTS = Path(__file__).resolve().parent / "results"
SEVERITY = ["low", "medium", "high", "critical"]


def score_generator(expected: dict, got: dict | None, prompt: str) -> dict:
    if got is None:
        return {"json_ok": 0, "status_ok": 0}
    status = str(got.get("status", "supported")).lower()
    result = {"json_ok": 1, "status_ok": int(status == expected["status"])}
    if expected["status"] == "supported" and status == "supported":
        evidence = [e for e in got.get("evidence") or [] if isinstance(e, dict)]
        quotes = [str(e.get("quote", "")) for e in evidence]
        want_ids = {e["chunk_id"] for e in expected["evidence"]}
        result.update(
            type_ok=int(got.get("finding_type") == expected["finding_type"]),
            severity_ok=int(got.get("severity") == expected["severity"]),
            severity_near=int(
                got.get("severity") in SEVERITY
                and abs(SEVERITY.index(got["severity"]) - SEVERITY.index(expected["severity"])) <= 1
            ),
            quotes_verbatim=int(bool(quotes) and all(q and q in prompt for q in quotes)),
            chunk_ok=int(bool(evidence) and all(e.get("chunk_id") in want_ids for e in evidence)),
        )
    return result


def score_skeptic(expected: dict, got: dict | None) -> dict:
    if got is None:
        return {"json_ok": 0, "verdict_ok": 0, "flaw_accepted": int(expected["verdict"] != "ACCEPTED")}
    verdict = str(got.get("verdict", "")).upper()
    return {
        "json_ok": 1,
        "verdict_ok": int(verdict == expected["verdict"]),
        # A flawed finding waved through is worse than a correct one questioned
        "flaw_accepted": int(expected["verdict"] != "ACCEPTED" and verdict == "ACCEPTED"),
        "correct_rejected": int(expected["verdict"] == "ACCEPTED" and verdict != "ACCEPTED"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=["generator", "skeptic"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    rows = [json.loads(line) for line in open(DATA / f"{args.role}_test.jsonl", encoding="utf-8")]
    if args.limit:
        rows = rows[: args.limit]
    per_example, start = [], time.time()
    for i, row in enumerate(rows, 1):
        messages = row["messages"][:-1]
        t0 = time.time()
        try:
            content = llm.chat_json(messages, model=args.model)
        except Exception as error:
            print(f"  [{i}] call failed: {error}")
            content = None
        got = parse_json_object(content)
        if args.role == "generator":
            scores = score_generator(row["expected"], got, messages[1]["content"])
        else:
            scores = score_skeptic(row["expected"], got)
        scores.update(kind=row["kind"], seconds=round(time.time() - t0, 1))
        per_example.append(scores)
        print(f"  [{i}/{len(rows)}] {row['kind']:<20} {json.dumps({k: v for k, v in scores.items() if k not in ('kind',)})}", flush=True)

    metrics = {}
    keys = sorted({k for s in per_example for k, v in s.items() if isinstance(v, int)})
    for key in keys:
        values = [s[key] for s in per_example if key in s]
        metrics[key] = round(sum(values) / len(values), 3)
    by_kind = {}
    status_key = "status_ok" if args.role == "generator" else "verdict_ok"
    for s in per_example:
        by_kind.setdefault(s["kind"], []).append(s.get(status_key, 0))
    metrics["by_kind"] = {k: round(sum(v) / len(v), 3) for k, v in sorted(by_kind.items())}
    metrics["avg_seconds"] = round(sum(s["seconds"] for s in per_example) / len(per_example), 1)
    metrics["examples"] = len(per_example)

    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{args.role}-{args.model.replace(':', '_')}.json"
    path.write_text(json.dumps({"model": args.model, "metrics": metrics, "examples": per_example}, indent=1), encoding="utf-8")
    print(json.dumps(metrics, indent=1))
    print(f"saved {path} ({(time.time() - start) / 60:.1f} min)")


if __name__ == "__main__":
    main()
