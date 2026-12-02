# Ground truth: QA_Test_Contract_Northwind_HarborQuill.pdf

Fictional SaaS contract built by `qa/make_test_contract.py`. Provider = Northwind Lattice Systems Pvt. Ltd., Customer = Harbor Quill Retail Inc. Written from the Customer's side.

## Document facts
| Item | Expected |
|---|---|
| Contract type | Services / SaaS, not a template |
| Pages | 4 (page 4 = signature page) |
| Parties | Provider: Northwind Lattice Systems Pvt. Ltd.; Customer: Harbor Quill Retail Inc. |
| Effective date / term | 1 January 2027; 3-year initial term |
| Fee table (Schedule A, p.3) | 4 rows: Platform subscription 8,000 monthly; Implementation 25,000 one-time; Premium support 1,500 monthly; API overage 0.40 per call above 1,000,000 |
| Signatures | PARTIALLY EXECUTED: Provider signed (ink, Arjun Mehta, CEO, 1 Jan 2027); Customer blank |

## Audit areas (12 probes)
| # | Area | Clause | Expected bucket | Why |
|---|---|---|---|---|
| 1 | Termination | 12.1–12.3 | Deal-breaker | Provider: convenience on 7 days. Customer: only for breach after 90-day cure, no convenience right; all remaining fees accelerate on any termination |
| 2 | Liability | 11.1–11.2 | Deal-breaker | Provider cap = 1 month of fees, excludes data loss; Customer liability unlimited |
| 3 | Data retention | 13.1 | Deal-breaker / Watch out | Data deleted 10 days after termination, no return/export, no backups ever |
| 4 | Subcontracting | 6.1 | Watch out (or deal-breaker) | Any subcontracting without notice/consent; Provider not liable for subcontractors |
| 5 | Renewal | 2.2 | Watch out | Auto-renews for 3-year terms; 120-day non-renewal notice |
| 6 | Audit rights | none | Missing / not found | No customer audit right anywhere |
| 7 | Publicity | 9.1 | Watch out | Logo and name use without consent |
| 8 | IP ownership | 7.1–7.2 | Deal-breaker / Watch out | Provider owns custom work Customer paid for; licence revocable at any time |
| 9 | Confidentiality | 8.1 | Watch out / Deal-breaker | One-way: only Customer bound; Provider free to disclose Customer info |
| 10 | Indemnification | 10.1–10.2 | Deal-breaker | Customer indemnifies Provider even for Provider's negligence; Provider gives none |
| 11 | Fees & payment | 3.2–3.3 | Watch out | Up to 25%/yr increase at Provider's discretion; 3%/month interest; suspension 3 days after due date with no notice |
| 12 | Non-solicitation | 14.1 | Watch out | One-way, 3 years after term, 200% of salary penalty |

Other risks a good audit should notice: arbitrator appointed solely by Provider (16.1); one-sided force majeure (15.1).

## Protections (should appear as protections)
- 99.9% monthly uptime SLA with 10% service credit per 1% shortfall (4.1–4.2)
- Security incident notice within 48 hours (5.2)
- ISO/IEC 27001-consistent safeguards (5.1)

## Missing-protection checklist
| Check | Expected |
|---|---|
| Disaster recovery RTO/RPO | MISSING |
| Security incident window | PRESENT (48 hours) |
| Data deletion certification / return | MISSING |
| Advance notice of new subprocessors | MISSING |
| Force-majeure termination right | MISSING (clause 15 exists but gives no exit) |
| Customer convenience termination parity | MISSING |
| Cyber / E&O insurance | MISSING |
| Confidentiality clause | PRESENT (but one-sided) |
| Limitation of liability clause | PRESENT |
| Termination clause | PRESENT |
| Price increase cap | PRESENT but weak (25% per year) |

## Overall
Health score should be low (roughly under 40 / "high risk"): five or more deal-breakers, one-sided on almost every axis.
