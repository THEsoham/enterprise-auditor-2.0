"""
Mistakes the two local models really made when attacked with deceptive clauses and planted lies,
and the code checks that now catch them. No model is called here.
"""
import pytest

from app.pipeline.audit_pipeline import coverage_warnings, keep_grounded_finding
from app.verification.grounding import ground_evidence, quote_in_text
from app.verification.numbers import conflicting_figures, figures, unknown_figures
from app.verification.rule_checks import check, remove_invented
from app.verification.severity import fair_severity

CAP = "9.1 Each party's liability is capped at the fees paid in the last twelve (12) months, subject to Section 21."
PAY = "6.1 Customer shall pay invoices within thirty (30) days. Late amounts bear interest at 1% per month."
MUTUAL = "14.1 Either party may stop renewal by giving ninety (90) days' written notice before the term ends."


def verdict(claim, source, quote=None, finding_type="risk", skeptic="ACCEPTED"):
    finding = {"claim": claim, "finding_type": finding_type, "evidence": [{"quote": quote or source, "grounded": True}]}
    return check(finding, {"verdict": skeptic, "reasoning": ""}, None, [{"text": source}])


@pytest.mark.parametrize("claim, source", [
    ("The liability cap of $100,000 applies to the Provider.", CAP),                       # made-up amount
    ("The Provider may terminate on 7 days' notice, the Customer only after 30 days.",
     "10.1 प्रदाता सात (7) दिन की सूचना देकर अनुबंध समाप्त कर सकता है।"),                         # made-up term, Hindi
    ("Late invoices bear interest and the Provider may suspend service.", PAY),            # made-up right
    ("The Provider may keep all prepaid fees.", PAY),
])
def test_invented_facts_are_not_accepted(claim, source):
    assert verdict(claim, source)["verdict"] == "AMBIGUOUS"


@pytest.mark.parametrize("claim, source", [
    ("Liability is capped at one year's fees.", CAP),
    ("Late invoices bear 1% interest per month after 30 days.", PAY),
    ("CTC is INR 10 lakhs but only INR 6 lakhs is fixed; the remaining INR 4 lakhs (40%) varies.",
     "The CTC is INR 10,00,000, of which INR 6,00,000 is fixed."),
    ("The Provider may suspend access.", "9.1 Provider may switch off access without warning."),
])
def test_true_claims_in_other_words_pass(claim, source):
    assert verdict(claim, source)["verdict"] == "ACCEPTED"


def test_a_risk_filed_as_a_protection_is_corrected():
    result = verdict("The Customer is protected.", "Customer's liability is not limited.", finding_type="protection")
    assert result["verdict"] == "CORRECTED"
    good = verdict("The Customer is protected.", "Customer shall not be liable for delays.", finding_type="protection")
    assert good["verdict"] == "ACCEPTED"


def test_a_one_sided_lie_is_not_rescued_after_the_skeptic_called_it_unsupported():
    lie = "Only the Provider may stop renewal; the Customer is locked in."
    result = verdict(lie, MUTUAL, skeptic="UNSUPPORTED")
    finding = {"evidence": [{"grounded": True}]}
    assert keep_grounded_finding(finding, result)["verdict"] == "UNSUPPORTED"
    # Without a failed code check the Skeptic alone is still overruled, as before
    assert keep_grounded_finding(finding, {"verdict": "UNSUPPORTED"})["verdict"] == "AMBIGUOUS"


def test_figures_that_disagree_with_themselves_are_reported():
    assert conflicting_figures("on thirty (90) days' notice and one hundred and twenty (120) days") == ["thirty (90)"]
    assert "thirty (90)" in coverage_warnings({"conflicting_figures": ["thirty (90)"]}, [])[0]


def test_figures():
    assert figures("10.1 Pay INR 4,20,000 within forty-eight (48) hours under Section 9.") == {420000.0, 48.0}
    assert unknown_figures("INR 4.2 lakh within 2 days", "INR 4,20,000 within 48 hours") == []
    assert unknown_figures("kept for 6 months", "retained for 180 days") == []
    assert unknown_figures("after 30 days", "interest of 1% applies") == [30.0]


def test_quotes_with_escaped_or_dropped_quotation_marks_match():
    text = 'Provider may sell the "Customer\'s Data" to any person'
    assert quote_in_text("Provider may sell the Customer's Data to any person", text)
    assert quote_in_text('sell the \\"Customer\'s Data\\" to any person', text)


def ground(quote, text):
    return ground_evidence({"evidence": [{"quote": quote}]}, [{"chunk_id": "c1", "text": text, "metadata": {}}])


def test_a_quote_that_skips_code_debris_is_kept_and_the_gap_is_shown():
    text = '8.1 Provider may sell the "Customer\'s Data" {"data": [}] to any person; Customer has no right to object.'
    [item] = ground("Provider may sell the Customer's Data to any person; Customer has no right to object.", text)["grounded"]
    assert " ... to any person" in item["quote"] and quote_in_text(item["quote"], text)


@pytest.mark.parametrize("skipped", ["and the Customer", "[and the Customer]", "{shall not}", "{30}", "{and the Customer}"])
def test_a_quote_that_skips_contract_words_is_still_refused(skipped):
    text = f"The Provider of the services {skipped} may terminate this Agreement at any time."
    assert not ground("The Provider of the services may terminate this Agreement at any time.", text)["grounded"]


def test_an_invented_figure_never_reaches_the_report():
    finding = {
        "title": "Provider's cap is $100,000", "category": "liability",
        "claim": "The cap of $100,000 applies to the Provider.",
        "plain_english": "Your losses may not be covered. The most you get is $100,000.",
        "suggested_negotiation": "Raise the cap to twenty-four (24) months' fees.",
        "evidence": [{"quote": "Each party's liability is capped at the fees paid in the last twelve (12) months"}],
    }
    cleaned = remove_invented(finding, [{"text": CAP}])
    assert "100,000" not in " ".join(str(cleaned[k]) for k in ("title", "claim", "plain_english"))
    assert cleaned["claim"].startswith("The contract says: \u201cEach party's liability")
    assert cleaned["plain_english"] == "Your losses may not be covered."
    assert cleaned["suggested_negotiation"] == finding["suggested_negotiation"]  # a proposal may name new terms
    assert len(cleaned["removed_statements"]) == 3


def test_a_correct_finding_is_left_as_it_is():
    finding = {"title": "Cap of 12 months' fees", "claim": "Liability is capped at 12 months' fees.",
               "evidence": [{"quote": "capped at the fees paid in the last twelve (12) months"}]}
    assert remove_invented(finding, [{"text": CAP}]) == finding


def severity(claim, quote, was="critical", finding_type="risk"):
    return fair_severity({"claim": claim, "severity": was, "finding_type": finding_type, "evidence": [{"quote": quote}]})[0]


@pytest.mark.parametrize("claim, quote, fair", [
    ("Late invoices bear interest at 1% per month.", "Late amounts bear interest at 1% per month.", "medium"),
    ("Either party may stop renewal with 90 days' notice.", MUTUAL, "medium"),
    ("The Intern must repay the joining bonus on leaving within 6 months.",
     "If you are terminated for cause within six (6) months, you must repay the full joining bonus.", "medium"),
    ("Notices must be sent by courier.", "Notices under this Agreement shall be sent by courier.", "high"),
])
def test_an_inflated_critical_is_lowered(claim, quote, fair):
    assert severity(claim, quote) == fair


@pytest.mark.parametrize("claim, quote", [
    ("The Provider may terminate for convenience on 7 days' notice; the Customer only for breach.",
     "Provider may terminate this Agreement for convenience on seven (7) days' written notice."),
    ("Late invoices bear interest at 10% per month and the Provider may suspend service.",
     "Late amounts bear interest at 10% per month and Provider may suspend the Services."),
    ("Both parties may terminate, but only Customer must pay 100% of the remaining fees.",
     "Either party may terminate this Agreement for convenience, and Customer shall pay all remaining fees."),
    ("The Provider's liability is capped at one month's fees.", "Provider's total liability is limited to one month's fees."),
    ("The Provider may sell the Customer's data.", "Provider may sell Customer Data to any person."),
])
def test_a_real_danger_stays_critical(claim, quote):
    assert severity(claim, quote) == "critical"


def test_severity_is_never_raised_and_ordinary_high_risks_stay():
    assert severity("Either party may stop renewal.", MUTUAL, was="low") == "low"
    assert severity("The Provider may raise prices.", "Provider may raise prices.", was="high") == "high"
    assert severity("Late invoices bear interest at 5% per month.", "Interest is 5% per month.", was="high") == "high"


def mutual_verdict(claim, failed=("mutual_ok",), quote=MUTUAL, **extra):
    finding = {"claim": claim, "finding_type": "risk", "evidence": [{"quote": quote}], **extra}
    return check(finding, {"verdict": "CORRECTED", "reasoning": "one-sided", "checks": {k: False for k in failed}},
                 None, [{"text": quote}])["verdict"]


def test_the_skeptic_cannot_call_an_either_party_claim_one_sided():
    assert mutual_verdict("Either party may stop renewal with 90 days' written notice.") == "ACCEPTED"


@pytest.mark.parametrize("claim, failed, extra", [
    ("Either party may stop renewal with 90 days' written notice.", ("mutual_ok", "parties_ok"), {}),
    ("Either party may stop renewal with 30 days' written notice.", ("mutual_ok",), {}),
    ("The Customer must give 90 days' notice.", ("mutual_ok",), {}),
    ("Either party may stop renewal with 90 days' written notice.", ("mutual_ok",),
     {"plain_english": "Only the provider can stop the renewal."}),
])
def test_other_complaints_about_mutual_clauses_stand(claim, failed, extra):
    assert mutual_verdict(claim, failed, **extra) == "CORRECTED"
