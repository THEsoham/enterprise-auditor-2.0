import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa" / "eval"))

import trace_metrics  # noqa: E402
from app import diagnostics  # noqa: E402

AREAS = [{"id": "termination", "clauses": [12]}, {"id": "liability", "clauses": [11]}]


def ref(section):
    return {"id": section, "section": section}


def report(*events):
    return {"diagnostics": {"events": list(events)}}


def search_event(probe, fused, reranked, selected, evidence, corpus=30):
    return {"kind": "retrieval", "probe": probe, "mode": "search", "corpus_chunks": corpus,
            "reranker": "llm", "reranker_failed": False,
            "fused": [ref(s) for s in fused], "reranked": [ref(s) for s in reranked],
            "selected": [ref(s) for s in selected], "evidence": [ref(s) for s in evidence]}


def test_ranks_count_from_one_and_follow_the_section_number():
    rows = trace_metrics.retrieval_rows(report(search_event(
        "probe-termination",
        fused=["3. FEES", "12. TERMINATION", "4. TERM"],
        reranked=["12. TERMINATION", "3. FEES", "4. TERM"],
        selected=["12. TERMINATION"], evidence=["12. TERMINATION", "1. DEFINITIONS"],
    )), AREAS)
    assert rows[0]["fused_rank"] == 2 and rows[0]["reranked_rank"] == 1
    summary = trace_metrics.summarize_retrieval(rows)
    assert summary["fused_recall@1"] == 0 and summary["reranked_recall@1"] == 1
    assert summary["rerank_helped"] == 1 and summary["rerank_mean_rank_gain"] == 1


def test_a_clause_never_retrieved_has_no_rank_and_scores_zero():
    rows = trace_metrics.retrieval_rows(report(search_event(
        "probe-liability", fused=["3. FEES"], reranked=["3. FEES"], selected=["3. FEES"], evidence=["3. FEES"],
    )), AREAS)
    assert rows[0]["fused_rank"] is None and not rows[0]["in_evidence"]
    assert trace_metrics.summarize_retrieval(rows)["fused_mrr"] == 0


def test_whole_document_mode_is_reported_as_not_searched():
    rows = trace_metrics.retrieval_rows(report({
        "kind": "retrieval", "probe": "probe-termination", "mode": "whole_document",
        "evidence": [ref("11. LIABILITY"), ref("12. TERMINATION")],
    }), AREAS)
    summary = trace_metrics.summarize_retrieval(rows)
    assert summary["searched"] == 0 and summary["whole_document"] == 1 and summary["gold_in_evidence"] == 1
    assert "fused_mrr" not in summary


def test_nothing_is_recorded_without_a_running_trace():
    diagnostics.record("retrieval", mode="search")
    assert diagnostics.events() == []
    diagnostics.start_trace()
    diagnostics.set_probe("probe-x")
    diagnostics.record("retrieval", mode="search")
    trace = diagnostics.stop_trace()
    assert trace.events[0]["probe"] == "probe-x"
    assert diagnostics.events() == []


def probe_events(probe, evidence_sections, outcome, detail=None, verdicts=(), first_has_finding=True):
    evts = [{"kind": "retrieval", "probe": probe, "mode": "whole_document", "evidence": [ref(s) for s in evidence_sections]},
            {"kind": "auditor_answer", "probe": probe, "round": 1, "has_finding": first_has_finding,
             "status": "supported" if first_has_finding else "no_issue"}]
    evts += [{"kind": "skeptic_verdict", "probe": probe, "round": i + 1, "verdict": v} for i, v in enumerate(verdicts)]
    evts.append({"kind": "probe_outcome", "probe": probe, "outcome": outcome, "detail": detail, "seconds": 10.0})
    return evts


def rows(*missed):
    return [{"area": a, "found": False, "optional": False} for a in missed]


def test_each_miss_is_blamed_on_the_stage_that_lost_it():
    rep = report(
        *probe_events("probe-termination", ["3. FEES"], "checked", "no_issue", first_has_finding=False),
        *probe_events("probe-liability", ["11. LIABILITY"], "dropped", "REJECTED", verdicts=["REJECTED", "REJECTED"]),
    )
    misses = {m["area"]: m["reason"] for m in trace_metrics.explain_misses(rep, rows("termination", "liability"), AREAS)}
    # Termination's clause 12 never reached the Auditor; liability's did, and the Skeptic removed it
    assert misses == {"termination": "retrieval_miss", "liability": "skeptic_dropped"}


def test_a_clause_the_auditor_saw_but_passed_over_is_auditor_silent():
    rep = report(*probe_events("probe-termination", ["12. TERMINATION"], "checked", "no_issue", first_has_finding=False))
    assert trace_metrics.explain_misses(rep, rows("termination"), AREAS)[0]["reason"] == "auditor_silent"
    assert trace_metrics.explain_misses(report(), rows("termination"), AREAS)[0]["reason"] == "not_probed"


def test_skeptic_drop_rate_counts_only_findings_the_auditor_proposed():
    rep = report(
        *probe_events("probe-termination", ["12. TERMINATION"], "finding", "ACCEPTED", verdicts=["ACCEPTED"]),
        *probe_events("probe-liability", ["11. LIABILITY"], "dropped", "REJECTED", verdicts=["REJECTED", "REJECTED"]),
        *probe_events("probe-payment", ["5. FEES"], "finding", "CORRECTED", verdicts=["AMBIGUOUS", "CORRECTED"]),
        *probe_events("probe-publicity", ["9. PUBLICITY"], "checked", "no_issue", first_has_finding=False),
    )
    summary = trace_metrics.skeptic_summary(rep)
    assert summary["findings_proposed"] == 3 and summary["dropped"] == 1
    assert abs(summary["drop_rate"] - 1 / 3) < 1e-9
    assert summary["rescued_by_rebuttal"] == 1
    assert summary["first_verdicts"] == {"ACCEPTED": 1, "AMBIGUOUS": 1, "REJECTED": 1}


def test_cost_adds_up_stage_time_and_tokens_per_caller():
    rep = report(
        {"kind": "stage", "stage": "debate", "seconds": 90.0, "t": 95},
        {"kind": "stage", "stage": "audit_total", "seconds": 100.0, "t": 100},
        {"kind": "llm_call", "model": "a", "purpose": "auditor", "seconds": 50.0, "prompt_tokens": 4000, "completion_tokens": 300, "t": 1},
        {"kind": "llm_call", "model": "a", "purpose": "auditor", "seconds": 20.0, "prompt_tokens": 1000, "completion_tokens": 100, "t": 2},
        {"kind": "llm_call", "model": "s", "purpose": "skeptic", "seconds": 10.0, "prompt_tokens": None, "completion_tokens": None, "t": 3},
    )
    cost = trace_metrics.cost_summary(rep)
    assert cost["total_seconds"] == 100.0 and cost["model_seconds"] == 80.0
    assert cost["by_caller"]["auditor (a)"]["prompt_tokens"] == 5000
    assert cost["by_caller"]["skeptic (s)"]["missing_usage"] == 1
    assert cost["total_tokens"] == 5400


def test_permutation_test_separates_a_real_shift_from_noise():
    noisy_a = {"doc": [0.80, 0.90, 0.85, 0.80, 0.90]}
    noisy_b = {"doc": [0.85, 0.80, 0.90, 0.85, 0.80]}
    assert trace_metrics.permutation_test(noisy_a, noisy_b, rounds=2000)["p_value"] > 0.3
    shifted = {"doc": [0.30, 0.35, 0.30, 0.25, 0.30]}
    real = trace_metrics.permutation_test(noisy_a, shifted, rounds=2000)
    assert real["p_value"] < 0.05 and real["difference"] < 0
    assert trace_metrics.permutation_test({"doc": [1.0]}, {"doc": [0.5]}) is None
