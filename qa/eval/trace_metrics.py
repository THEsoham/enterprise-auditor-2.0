"""
Metrics from an audit's diagnostics trace (report["diagnostics"], see app/diagnostics.py),
used by run_eval.py. Measurement only: nothing here changes how an audit runs.

Retrieval: for each probe whose risk area has a known clause in ground_truth.json, where did
that clause land?
  - fused rank     its position in the hybrid-search list (BM25 + embeddings, RRF), before reranking
  - reranked rank  its position after the reranker reordered the same candidates
  - in top-k       whether it was among the chunks selected for the Auditor (before context is added)
  - in evidence    whether it reached the Auditor at all (after neighbours/references are added)
A "gold" chunk is one whose section number is one of the area's clauses ("12. TERMINATION" for
clause 12). In whole-document mode the Auditor reads the whole contract, so retrieval and
reranking did not run and only "in evidence" is meaningful.
"""

import statistics

from app.retrieval.retriever import section_key

# Which ground-truth area each audit probe answers (qa/eval/ground_truth.json "areas")
PROBE_AREAS = {
    "probe-termination": "termination",
    "probe-liability": "liability",
    "probe-data-retention": "data_retention",
    "probe-subcontractor": "subcontracting",
    "probe-renewal": "renewal",
    "probe-audit-rights": "audit_rights",
    "probe-service-levels": "service_levels",
    "probe-publicity": "publicity",
    "probe-ip-ownership": "ip_ownership",
    "probe-confidentiality": "confidentiality",
    "probe-indemnification": "indemnification",
    "probe-payment": "fees_payment",
    "probe-non-solicitation": "non_solicitation",
}
TOP_K = (1, 3, 5)


def events(report: dict, kind: str) -> list[dict]:
    return [e for e in (report.get("diagnostics") or {}).get("events", []) if e.get("kind") == kind]


def _is_gold(ref: dict, clauses: list[int]) -> bool:
    key = section_key(ref.get("section") or "")
    return bool(key) and key[0] == "num" and int(key[1]) in clauses


def _first_rank(refs: list[dict], clauses: list[int]) -> int | None:
    """1-based position of the first gold chunk, or None if no gold chunk is in the list."""
    for position, ref in enumerate(refs, start=1):
        if _is_gold(ref, clauses):
            return position
    return None


def retrieval_rows(report: dict, areas: list[dict]) -> list[dict]:
    """One row per retrieval a probe made for an area with known clauses."""
    clauses_by_area = {a["id"]: a.get("clauses") or [] for a in areas}
    rows = []
    for event in events(report, "retrieval"):
        area = PROBE_AREAS.get(event.get("probe") or "")
        clauses = clauses_by_area.get(area or "")
        if not clauses:
            continue
        row = {
            "probe": event.get("probe"),
            "area": area,
            "mode": event.get("mode"),
            "in_evidence": _first_rank(event.get("evidence") or [], clauses) is not None,
            "evidence_chunks": len(event.get("evidence") or []),
        }
        if event.get("mode") == "search":
            row.update(
                corpus_chunks=event.get("corpus_chunks"),
                candidates=len(event.get("fused") or []),
                reranker=event.get("reranker"),
                reranker_failed=bool(event.get("reranker_failed")),
                fused_rank=_first_rank(event.get("fused") or [], clauses),
                reranked_rank=_first_rank(event.get("reranked") or [], clauses),
                in_top_k=_first_rank(event.get("selected") or [], clauses) is not None,
            )
        rows.append(row)
    return rows


def _recall_at(ranks: list[int | None], k: int) -> float:
    return sum(r is not None and r <= k for r in ranks) / len(ranks)


def _mrr(ranks: list[int | None]) -> float:
    return statistics.mean(1 / r if r else 0.0 for r in ranks)


def summarize_retrieval(rows: list[dict]) -> dict:
    """Totals over retrieval rows; search-mode figures are None when nothing was searched."""
    search = [r for r in rows if r["mode"] == "search"]
    summary = {
        "probes": len(rows),
        "whole_document": sum(r["mode"] == "whole_document" for r in rows),
        "searched": len(search),
        "gold_in_evidence": sum(r["in_evidence"] for r in rows) / len(rows) if rows else None,
    }
    if not search:
        return summary
    fused = [r["fused_rank"] for r in search]
    reranked = [r["reranked_rank"] for r in search]
    both = [(f, g) for f, g in zip(fused, reranked) if f and g]
    summary.update(
        gold_in_candidates=sum(f is not None for f in fused) / len(search),
        gold_in_top_k=sum(r["in_top_k"] for r in search) / len(search),
        **{f"fused_recall@{k}": _recall_at(fused, k) for k in TOP_K},
        **{f"reranked_recall@{k}": _recall_at(reranked, k) for k in TOP_K},
        fused_mrr=_mrr(fused),
        reranked_mrr=_mrr(reranked),
        # Positive: the reranker moved the right clause up the list
        rerank_mean_rank_gain=statistics.mean(f - g for f, g in both) if both else None,
        rerank_helped=sum(g < f for f, g in both),
        rerank_hurt=sum(g > f for f, g in both),
        rerank_same=sum(g == f for f, g in both),
        reranker_failed=sum(r.get("reranker_failed", False) for r in search),
        # When every chunk of the contract is a candidate, "found in candidates" proves nothing
        candidates_cover_whole_contract=sum(
            (r.get("candidates") or 0) >= (r.get("corpus_chunks") or 1) for r in search
        ),
    )
    return summary


# ---------------------------------------------------------------- why a risk was missed

AREA_PROBES = {}
for _probe, _area in PROBE_AREAS.items():
    AREA_PROBES.setdefault(_area, []).append(_probe)

MISS_REASONS = {
    "not_probed": "no probe asked about this area (the plan skipped it or max_probes cut it)",
    "retrieval_miss": "the right clause never reached the Auditor",
    "auditor_silent": "the Auditor read the clause and reported nothing (no_issue / not_found)",
    "auditor_unreadable": "the Auditor's reply could not be read, or had no usable evidence",
    "skeptic_dropped": "the Auditor flagged it but the Skeptic or the quote check removed the finding",
    "error": "the probe failed with an error",
    "misfiled": "a finding was kept, but the scorer matched it to a different area",
}


def explain_misses(report: dict, area_rows: list[dict], areas: list[dict]) -> list[dict]:
    """For each required area with no finding, the stage where it was lost."""
    by_probe: dict[str, list[dict]] = {}
    for event in (report.get("diagnostics") or {}).get("events", []):
        by_probe.setdefault(event.get("probe") or "", []).append(event)
    clauses = {a["id"]: a.get("clauses") or [] for a in areas}
    misses = []
    for row in area_rows:
        if row["found"] or row["optional"]:
            continue
        probe_events = [e for p in AREA_PROBES.get(row["area"], []) for e in by_probe.get(p, [])]
        retrieval = next((e for e in probe_events if e["kind"] == "retrieval"), None)
        outcome = next((e for e in probe_events if e["kind"] == "probe_outcome"), None)
        if not probe_events:
            reason, detail = "not_probed", None
        elif retrieval and clauses.get(row["area"]) and _first_rank(retrieval.get("evidence") or [], clauses[row["area"]]) is None:
            reason, detail = "retrieval_miss", f"mode={retrieval.get('mode')}"
        elif not outcome:
            reason, detail = "error", "no outcome recorded"
        elif outcome["outcome"] == "checked":
            reason, detail = "auditor_silent", outcome.get("detail")
        elif outcome["outcome"] == "dropped":
            reason = "error" if outcome.get("detail") == "ERROR" else "skeptic_dropped"
            detail = outcome.get("detail")
        elif outcome["outcome"] == "finding":
            reason, detail = "misfiled", outcome.get("detail")
        else:
            reason, detail = "auditor_unreadable", None
        misses.append({"area": row["area"], "reason": reason, "detail": detail, "meaning": MISS_REASONS[reason]})
    return misses


# ---------------------------------------------------------------- what the Skeptic did

def skeptic_summary(report: dict) -> dict:
    """How often the Skeptic let the Auditor's findings through, corrected them or removed them."""
    evts = (report.get("diagnostics") or {}).get("events", [])
    if not any(e["kind"] == "auditor_answer" for e in evts):
        return {}
    first_answers = [e for e in evts if e["kind"] == "auditor_answer" and e.get("round") == 1]
    proposed = {e["probe"] for e in first_answers if e.get("has_finding")}
    verdicts: dict[str, list[str]] = {}
    for e in evts:
        if e["kind"] == "skeptic_verdict":
            verdicts.setdefault(e["probe"], []).append(e.get("verdict", ""))
    outcomes = {e["probe"]: e for e in evts if e["kind"] == "probe_outcome"}
    dropped = {p for p in proposed if outcomes.get(p, {}).get("outcome") == "dropped"
               and outcomes[p].get("detail") != "ERROR"}
    first = [v[0] for p, v in verdicts.items() if p in proposed and v]
    counts: dict[str, int] = {}
    for verdict in first:
        counts[verdict] = counts.get(verdict, 0) + 1
    rescued = sum(1 for p, v in verdicts.items() if p in proposed and len(v) > 1
                  and v[0] not in ("ACCEPTED", "CORRECTED") and outcomes.get(p, {}).get("outcome") == "finding")
    return {
        "findings_proposed": len(proposed),
        "first_verdicts": dict(sorted(counts.items())),
        "dropped": len(dropped),
        "drop_rate": len(dropped) / len(proposed) if proposed else None,
        # The pipeline kept a finding the Skeptic called UNSUPPORTED because every quote was verified
        "softened": sum(e["kind"] == "verdict_softened" for e in evts),
        # Objected to in round 1, kept after the Auditor's rebuttal
        "rescued_by_rebuttal": rescued,
        "rounds": max((e.get("round", 1) for e in evts if e["kind"] == "skeptic_verdict"), default=0),
    }


# ---------------------------------------------------------------- time and tokens

def cost_summary(report: dict) -> dict:
    """Where the time went, and how many tokens each model and caller used."""
    evts = (report.get("diagnostics") or {}).get("events", [])
    if not evts:
        return {}
    stages = {}
    for e in evts:
        if e["kind"] == "stage":
            stages[e["stage"]] = round(stages.get(e["stage"], 0.0) + e["seconds"], 1)
    by_caller: dict[str, dict] = {}
    for e in evts:
        if e["kind"] not in ("llm_call", "embed_call"):
            continue
        key = f"{e.get('purpose', 'embeddings') if e['kind'] == 'llm_call' else 'embeddings'} ({e['model']})"
        row = by_caller.setdefault(key, {"calls": 0, "seconds": 0.0, "prompt_tokens": 0, "completion_tokens": 0,
                                         "missing_usage": 0})
        row["calls"] += 1
        row["seconds"] = round(row["seconds"] + e["seconds"], 1)
        if e.get("prompt_tokens") is None:
            row["missing_usage"] += 1
        row["prompt_tokens"] += e.get("prompt_tokens") or 0
        row["completion_tokens"] += e.get("completion_tokens") or 0
    probes = [e for e in evts if e["kind"] == "probe_outcome"]
    slowest = max(probes, key=lambda e: e["seconds"], default=None)
    model_seconds = sum(r["seconds"] for r in by_caller.values())
    total = stages.get("audit_total") or round(max((e["t"] for e in evts), default=0.0), 1)
    return {
        "total_seconds": total,
        "stages": stages,
        "retrieval_seconds": round(sum(e.get("seconds") or 0 for e in evts if e["kind"] == "retrieval"), 1),
        "model_seconds": round(model_seconds, 1),
        "model_share_of_time": round(model_seconds / total, 3) if total else None,
        "by_caller": by_caller,
        "total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in by_caller.values()),
        "probe_seconds_mean": round(statistics.mean(e["seconds"] for e in probes), 1) if probes else None,
        "slowest_probe": {"probe": slowest["probe"], "seconds": slowest["seconds"]} if slowest else None,
    }


def run_provenance(report: dict) -> dict:
    """The settings, code and model versions recorded when the audit started."""
    run = next((e for e in (report.get("diagnostics") or {}).get("events", []) if e["kind"] == "run"), None)
    return {k: v for k, v in (run or {}).items() if k not in ("kind", "probe", "t")}


# ---------------------------------------------------------------- repeats and noise

def spread(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {}
    return {"n": len(values), "mean": statistics.mean(values),
            "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
            "min": min(values), "max": max(values)}


def permutation_test(a: dict[str, list[float]], b: dict[str, list[float]], rounds: int = 10000, seed: int = 0) -> dict | None:
    """
    Is the difference in a metric between two sets of runs larger than chance? Runs are
    shuffled between the two sets within each document (a document's runs are only compared
    with runs of the same document), and the p-value is how often a shuffle gives a
    difference at least as large as the real one. Also a 95% bootstrap interval for the
    difference. Needs at least 2 runs per document on each side.
    """
    import random
    docs = [d for d in a if d in b and len(a[d]) >= 2 and len(b[d]) >= 2]
    if not docs:
        return None
    rng = random.Random(seed)

    def diff(xa, xb):
        return statistics.mean(v for d in docs for v in xb[d]) - statistics.mean(v for d in docs for v in xa[d])

    observed = diff(a, b)
    extreme = 0
    for _ in range(rounds):
        sa, sb = {}, {}
        for d in docs:
            pool = a[d] + b[d]
            rng.shuffle(pool)
            sa[d], sb[d] = pool[: len(a[d])], pool[len(a[d]):]
        if abs(diff(sa, sb)) >= abs(observed) - 1e-12:
            extreme += 1
    boots = []
    for _ in range(2000):
        ra = {d: [rng.choice(a[d]) for _ in a[d]] for d in docs}
        rb = {d: [rng.choice(b[d]) for _ in b[d]] for d in docs}
        boots.append(diff(ra, rb))
    boots.sort()
    return {"difference": observed, "p_value": (extreme + 1) / (rounds + 1),
            "ci95": (boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]),
            "documents": len(docs), "runs": (sum(len(a[d]) for d in docs), sum(len(b[d]) for d in docs))}
