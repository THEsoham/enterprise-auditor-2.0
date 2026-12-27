from app.verification.rule_checks import added_limits, check, one_sided_framing, sides_from_parties

RENEWAL_QUOTE = (
    "Unless either Party gives written notice of non-renewal at least 90 days before expiration, "
    "the Agreement will automatically renew for successive 12-month periods."
)
ACCEPTED = {"verdict": "ACCEPTED", "reasoning": "Supported."}


def finding(claim: str, *quotes: str) -> dict:
    return {"claim": claim, "evidence": [{"quote": q} for q in quotes]}


def test_mutual_clause_described_as_one_sided_is_corrected():
    # The mistake both local models made on the sample contract's renewal clause
    f = finding("The Agreement renews for 12 months unless Customer gives 90 days' notice.", RENEWAL_QUOTE)
    assert one_sided_framing(f)
    result = check(f, ACCEPTED)
    assert result["verdict"] == "CORRECTED"
    assert "both parties" in result["reasoning"]


def test_mutual_claim_or_unnamed_party_passes():
    assert not one_sided_framing(finding("Either party may stop renewal with 90 days' notice.", RENEWAL_QUOTE))
    assert not one_sided_framing(finding("The contract renews unless notice is given 90 days before expiry.", RENEWAL_QUOTE))


def test_company_name_and_role_count_as_one_side():
    sides = sides_from_parties({"provider": "Meridian Cloud", "provider_role": "Provider",
                                "customer": "Northstar Analytics", "customer_role": "Customer"})
    f = finding("Meridian Cloud, the Provider, may stop the renewal with 90 days' notice.", RENEWAL_QUOTE)
    assert one_sided_framing(f, sides)


def test_limit_not_in_the_quotes_is_corrected():
    quote = "If availability falls below 99.5%, Provider shall credit Customer 5% of the monthly fees."
    f = finding("Service credits are Customer's sole and exclusive remedy for missed availability.", quote)
    assert added_limits(f) == ["sole", "exclusive"]
    assert check(f, ACCEPTED)["verdict"] == "CORRECTED"


def test_limit_in_the_quotes_and_descriptive_only_pass():
    quote = "Service credits are Customer's sole and exclusive remedy for any failure to meet the service levels."
    assert added_limits(finding("Service credits are the Customer's sole and exclusive remedy.", quote)) == []
    # "only" describes here; it is not checked
    assert added_limits(finding("Only INR 6 lakhs of the CTC is fixed.", "Fixed pay: INR 6,00,000.")) == []


def test_skeptic_objection_is_kept_and_nothing_is_dropped():
    f = finding("Customer cannot terminate.", "Either party may terminate on 30 days' notice.")
    rejected = {"verdict": "REJECTED", "reasoning": "Contradicted."}
    result = check(f, rejected)
    assert result["verdict"] == "REJECTED"
    assert result["rule_checks"]
