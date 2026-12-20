"""
Scores audits of the QA contracts against qa/eval/ground_truth.json.

    # Score the audits already saved in data/reports (free, no API calls)
    .venv/Scripts/python.exe qa/eval/run_eval.py

    # Run fresh audits first (uses the local models set in .env), 3 times each
    .venv/Scripts/python.exe qa/eval/run_eval.py --run --repeat 3 --label baseline

    # Score one report file
    .venv/Scripts/python.exe qa/eval/run_eval.py --report path/to/X_audit.json

Each finding is matched to a risk area by the clause number of its evidence ("12. TERMINATION"
-> clause 12), or by keywords in its title and category when the evidence has no number.

Metrics:
  recall          expected areas that got a finding
  precision       findings that belong to an expected area or an acceptable extra
  bucket accuracy found areas whose bucket (deal-breaker / watch-out / protection) is allowed
  absent areas    areas with no clause, which must be reported "not found" and get no finding
  checklist       missing-protection checks with the expected status
  facts           parties, date, contract type, signatures, fee table rows
  grounded        evidence quotes that matched the contract text

Diagnostics (from the trace each audit saves in report["diagnostics"]; see trace_metrics.py):
  retrieval       where each probe's right clause landed: fused rank, reranked rank, top-k,
                  whether it reached the Auditor. Short contracts are read whole, so retrieval
                  does not run in a normal audit of the QA set; --retrieval measures it anyway.
  misses          for each missed area, the stage that lost it: never retrieved, Auditor silent,
                  Skeptic dropped, misfiled (trace_metrics.MISS_REASONS)
  skeptic         findings proposed, first verdicts, drop rate, verdicts softened, rescued by rebuttal
  cost            seconds per pipeline stage, model time, tokens per model and caller
  provenance      code version, settings and model digests that produced the audit
With --repeat N, each metric's spread over the N runs (mean, stdev, min-max) and the areas
found in some runs but not others. --compare runs a permutation test per metric to tell a
real difference from run-to-run noise (needs 2+ runs per document on both sides).

    # Retrieval benchmark: index each QA contract and run every probe's search with
    # whole-document mode off (no Auditor or Skeptic calls; the LLM reranker still runs)
    .venv/Scripts/python.exe qa/eval/run_eval.py --retrieval

Results are saved to qa/eval/results/<label>.json; --compare <label> prints the change.
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
RUNS = HERE / "runs"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import trace_metrics  # noqa: E402

SECTION_NUMBER = re.compile(r"^\s*(?:clause|section)?\s*(\d{1,3})\b", re.I)


def load_truth() -> dict:
    return json.loads((HERE / "ground_truth.json").read_text(encoding="utf-8"))


# ---------- matching ----------

def _clauses(finding: dict) -> list[int]:
    """Top-level clause numbers the finding's evidence comes from, in order."""
    numbers = []
    for item in finding.get("evidence") or []:
        match = SECTION_NUMBER.match(str(item.get("section") or ""))
        if match and int(match.group(1)) not in numbers:
            numbers.append(int(match.group(1)))
    return numbers


def _text(finding: dict) -> str:
    return f"{finding.get('title', '')} {finding.get('category', '')}".lower()


def _keyword_hit(group: dict, text: str) -> bool:
    # A keyword must start a word: "fee" matches "fees" but not "coffee"
    return any(re.search(rf"\b{re.escape(k)}", text) for k in group.get("keywords", []))


def match_area(finding: dict, groups: list[dict]) -> dict | None:
    """
    The area this finding is mainly about: the area of its first evidence clause (by keywords
    when several areas share that clause, e.g. 4.2 subcontracting and 4.4 backups), else keywords.
    """
    text = _text(finding)
    for number in _clauses(finding)[:1]:
        candidates = [g for g in groups if number in g.get("clauses", [])]
        if candidates:
            return next((g for g in candidates if _keyword_hit(g, text)), candidates[0])
    return next((g for g in groups if _keyword_hit(g, text)), None)


# ---------- scoring ----------

def unwrap(report: dict) -> dict:
    """AuditPipeline.audit() returns {"report": {...}, ...}; saved files hold the report itself."""
    inner = report.get("report")
    return inner if isinstance(inner, dict) and "summary" in inner else report


def score_report(report: dict, truth: dict, doc: dict) -> dict:
    report = unwrap(report)
    findings = report.get("findings") or []
    # A document may override the shared lists (a balanced contract expects different answers)
    areas = doc.get("areas", truth["areas"])
    extras = doc.get("acceptable_extras", truth["acceptable_extras"])
    absent = doc.get("absent_areas", truth["absent_areas"])
    expected_checklist = doc.get("missing_checklist", truth["missing_checklist"])

    by_area: dict[str, list[dict]] = {a["id"]: [] for a in areas}
    extra_hits, false_positives = [], []
    for f in findings:
        group = match_area(f, areas + extras + absent)
        if group and group["id"] in by_area:
            by_area[group["id"]].append(f)
        elif group and group in extras:
            extra_hits.append({"area": group["id"], "title": f.get("title")})
        else:
            false_positives.append({"title": f.get("title"), "bucket": f.get("bucket"),
                                    "matched": group["id"] if group else None})

    area_rows = []
    for a in areas:
        hits = by_area[a["id"]]
        buckets = [h.get("bucket") for h in hits]
        area_rows.append({
            "area": a["id"],
            "optional": bool(a.get("optional")),
            "found": bool(hits),
            "buckets": buckets,
            "expected": a["buckets"],
            "bucket_ok": bool(hits) and buckets[0] in a["buckets"],
            "duplicates": max(0, len(hits) - 1),
        })

    checked = {str(c.get("target_area", "")).lower(): c.get("outcome") for c in report.get("checked_areas") or []}
    absent_rows = []
    for a in absent:
        reported = any(any(k in area for k in a["keywords"]) and outcome == "not_found"
                       for area, outcome in checked.items())
        flagged = [fp["title"] for fp in false_positives if fp["matched"] == a["id"]]
        absent_rows.append({"area": a["id"], "reported_not_found": reported, "wrongly_flagged": flagged,
                            "ok": reported and not flagged})

    statuses = {m.get("title"): m.get("status") for m in report.get("missing_clauses") or []}
    checklist = [{"check": name, "expected": ok, "got": statuses.get(name), "ok": statuses.get(name) in ok}
                 for name, ok in expected_checklist.items()]

    profile, parties = report.get("contract_profile") or {}, report.get("parties") or {}
    expected_facts = doc["facts"]
    got_facts = {
        "contract_type": profile.get("contract_type"),
        "is_template": profile.get("is_template"),
        "effective_date": profile.get("effective_date"),
        "customer": parties.get("customer"),
        "provider": parties.get("provider"),
        "signature_status": (report.get("signature_status") or {}).get("overall_status"),
        # Rows of the table whose header mentions fees (not, say, the signature block)
        "fee_table_rows": max((len(t.get("rows") or []) for t in report.get("tables") or []
                               if re.search(r"fee|price|charge", " ".join(map(str, t.get("headers") or [])), re.I)),
                              default=0),
    }
    facts = [{"fact": k, "expected": v, "got": got_facts.get(k), "ok": got_facts.get(k) == v}
             for k, v in expected_facts.items()]

    quotes = [e for f in findings for e in f.get("evidence") or []]
    required = [r for r in area_rows if not r["optional"]]
    found_rows = [r for r in area_rows if r["found"]]
    relevant = len(findings) - len(false_positives)
    summary = report.get("summary") or {}
    health = summary.get("health_score")

    metrics = {
        # Optional areas (balanced clauses) do not count towards recall, but their labels do
        "recall": sum(r["found"] for r in required) / len(required) if required else 1.0,
        "precision": relevant / len(findings) if findings else 0.0,
        "bucket_accuracy": sum(r["bucket_ok"] for r in found_rows) / len(found_rows) if found_rows else 0.0,
        "absent_ok": sum(r["ok"] for r in absent_rows) / len(absent_rows) if absent_rows else 1.0,
        "checklist_accuracy": sum(c["ok"] for c in checklist) / len(checklist) if checklist else None,
        "facts_accuracy": sum(f["ok"] for f in facts) / len(facts),
        "grounded_rate": sum(bool(q.get("grounded")) for q in quotes) / len(quotes) if quotes else 0.0,
        "health_score": health,
        "health_ok": health is not None
        and doc.get("health_score_min", 0) <= health <= doc["health_score_max"],
        "protections": summary.get("protections_count", 0),
        "dropped_findings": len(report.get("dropped_findings") or []),
    }
    retrieval_rows = trace_metrics.retrieval_rows(report, areas + absent)
    skeptic = trace_metrics.skeptic_summary(report)
    cost = trace_metrics.cost_summary(report)
    # Diagnostics as metrics too, so repeats and comparisons cover them (None without a trace)
    metrics["skeptic_drop_rate"] = skeptic.get("drop_rate")
    metrics["seconds"] = cost.get("total_seconds")
    metrics["tokens"] = cost.get("total_tokens")
    return {
        "document": report.get("document_name"),
        "pipeline_version": report.get("pipeline_version"),
        "metrics": metrics,
        "retrieval": {"summary": trace_metrics.summarize_retrieval(retrieval_rows), "rows": retrieval_rows},
        "misses": trace_metrics.explain_misses(report, area_rows, areas),
        "skeptic": skeptic,
        "cost": cost,
        "run": trace_metrics.run_provenance(report),
        "areas": area_rows,
        "absent": absent_rows,
        "extras": extra_hits,
        "false_positives": false_positives,
        "checklist": checklist,
        "facts": facts,
    }


# ---------- running audits ----------

def run_audit(pdf: Path) -> dict:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    import os
    from app.pipeline.audit_pipeline import AuditPipeline

    pipeline = AuditPipeline(max_debate_rounds=int(os.getenv("MAX_DEBATE_ROUNDS", "2")))
    return pipeline.audit(pdf_path=pdf, max_probes=int(os.getenv("UPLOAD_MAX_PROBES", "16")))


def retrieval_benchmark(pdf: Path) -> dict:
    """
    Index the contract and run each probe's search exactly as the Auditor would, but with
    whole-document mode off, so retrieval and reranking are measured even on a short contract.
    Only the FULL_CONTEXT_MAX_TOKENS setting is changed, and only inside this function.
    """
    import os
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from app import diagnostics
    from app.pipeline.audit_pipeline import AuditPipeline

    pipeline = AuditPipeline(max_debate_rounds=1)
    _, chunks = pipeline.index_document(pdf)
    plan = pipeline.audit_planner.create_plan(chunks, document_title=pdf.name)
    saved = os.environ.get("FULL_CONTEXT_MAX_TOKENS")
    os.environ["FULL_CONTEXT_MAX_TOKENS"] = "0"
    diagnostics.start_trace()
    try:
        for probe in plan.probes:
            diagnostics.set_probe(probe.probe_id)
            # The same call DebateNodes.initial_audit makes through Auditor.audit
            pipeline.retriever.search(query=probe.query, n_results=5, extra_queries=probe.search_queries or None,
                                      sections=probe.target_sections or None)
    finally:
        trace = diagnostics.stop_trace()
        if saved is None:
            os.environ.pop("FULL_CONTEXT_MAX_TOKENS", None)
        else:
            os.environ["FULL_CONTEXT_MAX_TOKENS"] = saved
    return {"document_name": pdf.name, "diagnostics": {"events": trace.events}}


# ---------- output ----------

METRIC_ORDER = ["recall", "precision", "bucket_accuracy", "absent_ok", "checklist_accuracy",
                "facts_accuracy", "grounded_rate", "health_score", "protections", "dropped_findings"]
# From the diagnostics trace; None for reports saved before it existed
DIAG_METRICS = ["skeptic_drop_rate", "seconds", "tokens"]
COUNT_METRICS = ("health_score", "protections", "dropped_findings", "seconds", "tokens")


def _fmt(name: str, value) -> str:
    if value is None:
        return "-"
    if name in COUNT_METRICS:
        return f"{value:.1f}" if isinstance(value, float) else str(value)
    return f"{value * 100:.0f}%"


def print_result(result: dict) -> None:
    m = result["metrics"]
    print(f"\n=== {result['document']}  (pipeline {result['pipeline_version']}) ===")
    print("  " + "  ".join(f"{k}={_fmt(k, m[k])}" for k in METRIC_ORDER))
    for r in result["areas"]:
        if not r["found"] and not r["optional"]:
            print(f"  MISSED     {r['area']}")
        elif r["found"] and not r["bucket_ok"]:
            print(f"  BUCKET     {r['area']}: got {r['buckets'][0]}, expected {' / '.join(r['expected'])}")
        if r["duplicates"]:
            print(f"  DUPLICATE  {r['area']}: {r['duplicates'] + 1} findings")
    for a in result["absent"]:
        if not a["ok"]:
            print(f"  ABSENT     {a['area']}: reported not found={a['reported_not_found']}, flagged={a['wrongly_flagged']}")
    for fp in result["false_positives"]:
        print(f"  EXTRA      {fp['title']} ({fp['bucket']})")
    for c in result["checklist"]:
        if not c["ok"]:
            print(f"  CHECKLIST  {c['check']}: got {c['got']}, expected {' / '.join(c['expected'])}")
    for f in result["facts"]:
        if not f["ok"]:
            print(f"  FACT       {f['fact']}: got {f['got']!r}, expected {f['expected']!r}")
    for miss in result.get("misses", []):
        print(f"  WHY MISSED {miss['area']}: {miss['reason']}" + (f" ({miss['detail']})" if miss["detail"] else "")
              + f" - {miss['meaning']}")
    print_diagnostics(result)


def print_diagnostics(result: dict) -> None:
    skeptic, cost, run = result.get("skeptic") or {}, result.get("cost") or {}, result.get("run") or {}
    if run:
        versions = ", ".join(f"{role}={name}@{(run.get('model_versions') or {}).get(name, {}).get('digest', '?')}"
                             for role, name in (run.get("models") or {}).items())
        print(f"  run: commit {run.get('git_commit')}{' (uncommitted changes)' if run.get('git_dirty') else ''}, "
              f"reranker {run.get('reranker_backend')}, {versions}")
    if skeptic:
        rate = skeptic["drop_rate"]
        print(f"  skeptic: {skeptic['findings_proposed']} findings proposed, first verdicts {skeptic['first_verdicts']}, "
              f"dropped {skeptic['dropped']} ({'-' if rate is None else f'{rate:.0%}'}), softened {skeptic['softened']}, "
              f"rescued by rebuttal {skeptic['rescued_by_rebuttal']}")
    if cost:
        top = sorted(((k, v) for k, v in cost["stages"].items() if k != "audit_total"), key=lambda kv: -kv[1])[:4]
        print(f"  time: {cost['total_seconds']:.0f} s total, model calls {cost['model_seconds']:.0f} s "
              f"({(cost['model_share_of_time'] or 0):.0%}); stages " + ", ".join(f"{k} {v:.0f}s" for k, v in top)
              + (f"; slowest probe {cost['slowest_probe']['probe']} {cost['slowest_probe']['seconds']:.0f}s" if cost["slowest_probe"] else ""))
        print(f"  tokens: {cost['total_tokens']:,} total; " + "; ".join(
            f"{caller}: {row['calls']} calls, {row['prompt_tokens']:,} in / {row['completion_tokens']:,} out"
            + (f" ({row['missing_usage']} calls without usage)" if row["missing_usage"] else "")
            for caller, row in sorted(cost["by_caller"].items(), key=lambda kv: -(kv[1]["prompt_tokens"] + kv[1]["completion_tokens"]))))


def print_retrieval(result: dict) -> None:
    summary, rows = result["retrieval"]["summary"], result["retrieval"]["rows"]
    if not rows:
        print("  retrieval: no trace in this report (audited before diagnostics were added)")
        return
    if not summary["searched"]:
        print(f"  retrieval: not exercised: all {summary['probes']} probes read the whole contract "
              f"(right clause reached the Auditor in {summary['gold_in_evidence'] * 100:.0f}%)")
        return
    print(f"  retrieval ({summary['searched']} searched probes):  "
          f"fused R@1/3/5 = {summary['fused_recall@1']:.0%}/{summary['fused_recall@3']:.0%}/{summary['fused_recall@5']:.0%}  "
          f"reranked R@1/3/5 = {summary['reranked_recall@1']:.0%}/{summary['reranked_recall@3']:.0%}/{summary['reranked_recall@5']:.0%}  "
          f"MRR {summary['fused_mrr']:.2f} -> {summary['reranked_mrr']:.2f}")
    print(f"    reranker: helped {summary['rerank_helped']}, hurt {summary['rerank_hurt']}, same {summary['rerank_same']}"
          f", failed {summary['reranker_failed']}; right clause reached the Auditor in {summary['gold_in_evidence']:.0%}"
          + (f"; candidates covered the whole contract in {summary['candidates_cover_whole_contract']}/{summary['searched']}"
             if summary["candidates_cover_whole_contract"] else ""))
    for r in rows:
        if r["mode"] != "search":
            continue
        flag = "" if r["in_top_k"] else "   <- not in top 5"
        print(f"    {r['area']:<18} rank {r['fused_rank'] or '-':>2} -> {r['reranked_rank'] or '-':>2}"
              f"  (of {r['candidates']} candidates, {r['corpus_chunks']} chunks){flag}")


def average_retrieval(results: list[dict]) -> dict:
    """Retrieval totals pooled over every probe of every audit."""
    rows = [row for r in results for row in r.get("retrieval", {}).get("rows", [])]
    return trace_metrics.summarize_retrieval(rows)


def by_document(results: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in results:
        groups.setdefault(r["document"], []).append(r)
    return groups


def repeat_spread(results: list[dict]) -> dict:
    """For each document audited more than once: each metric's spread, and areas found only sometimes."""
    out = {}
    for doc, runs in by_document(results).items():
        if len(runs) < 2:
            continue
        metrics = {k: trace_metrics.spread([None if r["metrics"].get(k) is None else float(r["metrics"][k]) for r in runs])
                   for k in METRIC_ORDER + DIAG_METRICS}
        found = {}
        for r in runs:
            for row in r["areas"]:
                found.setdefault(row["area"], []).append(row["found"])
        flaky = {area: f"{sum(v)}/{len(v)}" for area, v in found.items() if 0 < sum(v) < len(v)}
        reasons = {}
        for r in runs:
            for miss in r.get("misses", []):
                reasons[f"{miss['area']}: {miss['reason']}"] = reasons.get(f"{miss['area']}: {miss['reason']}", 0) + 1
        configs = {json.dumps({k: (r.get("run") or {}).get(k) for k in ("git_commit", "settings", "model_versions")},
                              sort_keys=True) for r in runs}
        out[doc] = {"runs": len(runs), "metrics": {k: v for k, v in metrics.items() if v},
                    "flaky_areas": flaky, "miss_reasons": reasons, "same_config": len(configs) == 1}
    return out


def print_spread(spread: dict) -> None:
    for doc, info in spread.items():
        print(f"\n=== Spread over {info['runs']} runs: {doc} ===" + ("" if info["same_config"] else "  (WARNING: runs used different settings or models)"))
        for k, v in info["metrics"].items():
            unstable = "   <- varies" if v["max"] != v["min"] else ""
            print(f"  {k:<20} mean {_fmt(k, v['mean']):>8}  sd {_fmt(k, v['stdev']):>7}  range {_fmt(k, v['min'])} - {_fmt(k, v['max'])}{unstable}")
        if info["flaky_areas"]:
            print("  areas found only in some runs: " + ", ".join(f"{a} ({n})" for a, n in info["flaky_areas"].items()))
        if info["miss_reasons"]:
            print("  misses: " + ", ".join(f"{k} x{n}" for k, n in sorted(info["miss_reasons"].items())))


def significance(current: list[dict], previous: list[dict]) -> dict:
    """Per metric: is the change from the previous label bigger than run-to-run noise?"""
    out = {}
    for k in METRIC_ORDER + DIAG_METRICS:
        def values(results):
            groups = {}
            for r in results:
                v = r["metrics"].get(k)
                if v is not None:
                    groups.setdefault(r["document"], []).append(float(v))
            return groups
        test = trace_metrics.permutation_test(values(previous), values(current))
        if test:
            out[k] = test
    return out


def print_significance(tests: dict, n_prev: int, n_cur: int) -> None:
    print("\n=== Is the change real? (permutation test, within each document) ===")
    if not tests:
        print(f"  Not enough runs to tell: need 2+ runs per document on both sides (have {n_prev} vs {n_cur} audits).")
        return
    for k, t in tests.items():
        lo, hi = t["ci95"]
        scale = 1 if k in COUNT_METRICS else 100
        unit = "" if k in COUNT_METRICS else " pts"
        verdict = "likely real" if t["p_value"] < 0.05 else "could be noise"
        print(f"  {k:<20} change {t['difference'] * scale:+.1f}{unit}  95% CI [{lo * scale:+.1f}, {hi * scale:+.1f}]  "
              f"p={t['p_value']:.3f}  -> {verdict}")


def average(results: list[dict]) -> dict:
    """Mean of each metric over all scored audits (booleans count as 0/1)."""
    out = {}
    for k in METRIC_ORDER + ["health_ok"] + DIAG_METRICS:
        values = [float(r["metrics"][k]) for r in results if r["metrics"].get(k) is not None]
        out[k] = statistics.mean(values) if values else None
    return out


def print_average(avg: dict, compare: dict | None = None) -> None:
    print("\n=== Average over all audits ===")
    for k in METRIC_ORDER + [m for m in DIAG_METRICS if avg.get(m) is not None]:
        line = f"  {k:<20}{_fmt(k, avg[k]):>8}"
        if compare and compare.get(k) is not None and avg[k] is not None:
            delta = avg[k] - compare[k]
            if k in COUNT_METRICS:
                line += f"   ({delta:+.1f})"
            else:
                line += f"   ({delta * 100:+.0f} pts)"
        print(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", action="store_true", help="run fresh audits instead of reading data/reports")
    parser.add_argument("--repeat", type=int, default=1, help="audits per PDF with --run (LLM answers vary)")
    parser.add_argument("--report", action="append", help="score this saved report JSON (repeatable)")
    parser.add_argument("--only", help="only documents whose name contains this text")
    parser.add_argument("--label", help="save results as qa/eval/results/<label>.json")
    parser.add_argument("--compare", help="compare with a saved label")
    parser.add_argument("--retrieval", action="store_true",
                        help="benchmark retrieval only: run each probe's search with whole-document mode off")
    args = parser.parse_args()

    truth = load_truth()
    docs = {name: d for name, d in truth["documents"].items() if not args.only or args.only.lower() in name.lower()}
    reports: list[tuple[str, dict]] = []

    if args.retrieval:
        bench = []
        for name, doc in docs.items():
            result = {"document": name, "retrieval": {"rows": trace_metrics.retrieval_rows(
                retrieval_benchmark(ROOT / doc["pdf"]), doc.get("areas", truth["areas"]) + doc.get("absent_areas", truth["absent_areas"]))}}
            result["retrieval"]["summary"] = trace_metrics.summarize_retrieval(result["retrieval"]["rows"])
            print(f"\n=== {name} (retrieval benchmark) ===")
            print_retrieval(result)
            bench.append(result)
        overall = average_retrieval(bench)
        print("\n=== Retrieval over all documents ===")
        print("  " + json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in overall.items()}))
        if args.label:
            RESULTS.mkdir(exist_ok=True)
            out = RESULTS / f"{args.label}.json"
            out.write_text(json.dumps({"retrieval": overall, "results": bench}, indent=2), encoding="utf-8")
            print(f"\nSaved {out.relative_to(ROOT)}")
        return 0

    if args.report:
        for path in args.report:
            report = unwrap(json.loads(Path(path).read_text(encoding="utf-8")))
            reports.append((report.get("document_name") or Path(path).name, report))
    elif args.run:
        RUNS.mkdir(exist_ok=True)
        for name, doc in docs.items():
            for i in range(args.repeat):
                start = time.perf_counter()
                report = run_audit(ROOT / doc["pdf"])
                print(f"[eval] {name} run {i + 1}/{args.repeat}: {time.perf_counter() - start:.0f} s")
                stamp = time.strftime("%Y%m%d-%H%M%S")
                (RUNS / f"{Path(name).stem}_{stamp}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                reports.append((name, report))
    else:
        for name in docs:
            path = ROOT / "data" / "reports" / f"{Path(name).stem}_audit.json"
            if path.exists():
                reports.append((name, json.loads(path.read_text(encoding="utf-8"))))
            else:
                print(f"[eval] no saved report for {name}; use --run")

    results = []
    for name, report in reports:
        doc = truth["documents"].get(name)
        if not doc:
            print(f"[eval] {name} is not in ground_truth.json; skipped")
            continue
        result = score_report(report, truth, doc)
        print_result(result)
        print_retrieval(result)
        results.append(result)
    if not results:
        return 1

    avg = average(results)
    avg["retrieval"] = average_retrieval(results)
    spread = repeat_spread(results)
    print_spread(spread)
    previous = previous_results = None
    if args.compare:
        saved = json.loads((RESULTS / f"{args.compare}.json").read_text(encoding="utf-8"))
        previous, previous_results = saved["average"], saved.get("results", [])
    print_average(avg, previous)
    tests = {}
    if previous_results is not None:
        tests = significance(results, previous_results)
        print_significance(tests, len(previous_results), len(results))

    if args.label:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"{args.label}.json"
        out.write_text(json.dumps({"average": avg, "spread": spread, "significance": tests, "results": results},
                                  indent=2, default=list), encoding="utf-8")
        print(f"\nSaved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
