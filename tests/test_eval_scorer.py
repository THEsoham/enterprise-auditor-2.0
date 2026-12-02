"""The QA scoring script (qa/eval/run_eval.py) must count hits, misses and extras correctly."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_eval", ROOT / "qa" / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)


def _finding(title, section, bucket="deal_breaker", category=""):
    return {"title": title, "category": category, "bucket": bucket,
            "evidence": [{"section": section, "quote": "x", "grounded": True}]}


def test_findings_are_matched_by_clause_number_then_keywords():
    truth = run_eval.load_truth()
    doc = truth["documents"]["QA_Test_Contract_Northwind_HarborQuill.pdf"]
    report = {
        "document_name": "QA_Test_Contract_Northwind_HarborQuill.pdf",
        "findings": [
            _finding("Provider can end the deal on 7 days", "12. TERMINATION"),
            _finding("Uptime credits", "4. SERVICE LEVELS", bucket="watch_out"),
            _finding("Customer pays for all claims", None, category="indemnification"),
            _finding("Arbitrator chosen by Provider", "16. DISPUTE RESOLUTION", bucket="watch_out"),
            _finding("Customer must buy coffee", "99. OTHER", bucket="watch_out"),
        ],
        "checked_areas": [{"target_area": "Audit Rights & Verification", "outcome": "not_found"}],
    }
    result = run_eval.score_report(report, truth, doc)
    areas = {r["area"]: r for r in result["areas"]}

    assert areas["termination"]["found"] and areas["termination"]["bucket_ok"]
    assert areas["indemnification"]["found"]
    assert areas["service_levels"]["found"] and not areas["service_levels"]["bucket_ok"]
    assert not areas["liability"]["found"]
    assert [e["area"] for e in result["extras"]] == ["dispute_resolution"]
    assert [fp["title"] for fp in result["false_positives"]] == ["Customer must buy coffee"]
    assert result["metrics"]["recall"] == 3 / 12
    assert result["metrics"]["precision"] == 4 / 5
    assert result["absent"][0]["ok"]
