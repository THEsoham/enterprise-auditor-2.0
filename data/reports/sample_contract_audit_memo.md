# 🛡️ Enterprise Contract Audit Memo
**Document:** `sample_contract.pdf`  
**Customer:** Northstar Analytics Pvt. Ltd. | **Provider:** Meridian Cloud Systems Pvt. Ltd.  
**Contract type:** Services / SaaS Agreement  

---

## 1. 🛡️ Contract Health Dashboard

```text
┌──────────────────────────────────────────────────────────────┐
│  CONTRACT HEALTH SCORE                                       │
│                                                              │
│             ┌──────────────┐                                 │
│             │    65.5      │   Rating: Moderate              │
│             │   / 100      │                                 │
│             │   HEALTH     │                                 │
│             └──────────────┘                                 │
│                                                              │
│  🔴 1 Deal-Breakers    🟡 3 Watch Out    🟢 1 Protections   │
└──────────────────────────────────────────────────────────────┘
```
> **Summary:** Health Score: 65.5/100 (Moderate) — 1 Deal-Breakers, 3 Watch Out, 1 Protections

## 2. 🔴 Deal-Breakers (1)
### 1. Provider may terminate for convenience on 15 days' notice; Customer may do so only after 12 months and on 60 days' notice
📖 **In Plain English:**  
> The provider can walk away with two weeks' notice; you are locked in unless they seriously break the contract.

⚠️ **Why It Matters:**  
- Sudden loss of a critical service with no matching exit right.

📄 **Contract Evidence (Page 3):**  
> "Provider may terminate this Agreement for convenience at any time upon 15 days' written notice to Customer."

💡 **Suggested Negotiation Remedy:**  
```text
Either party may terminate this Agreement for convenience upon ninety (90) days' written notice.
```

## 3. 🟡 Watch Out (3)
#### 1. Each party's liability capped at 3 months' fees; no lost-profits cover
- **Impact:** If the service fails, you may lose money but cannot claim it back.
- **Evidence (Page 3):** "NEITHER PARTY SHALL BE LIABLE FOR INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, EXEMPLARY, OR PUNITIVE DAMAGES, OR FOR LOST PROFITS, REVENUE, OR DATA."
- **Recommended Fix:** The aggregate liability of each Party shall not exceed twelve (12) months' fees paid by Customer in the twelve (12) months preceding the claim, and the limitations in this clause shall not apply to lost profits, revenue, or data.

#### 2. Backups of Customer Data may be kept for 180 days
- **Impact:** Even after you delete your data, the provider may keep a backup for up to 6 months.
- **Evidence (Page 2):** "Provider may retain backup copies of Customer Data for up to 180 days after deletion from production systems, provided such copies remain protected and are not restored except for disaster recovery purposes."
- **Recommended Fix:** Provider shall delete Customer Data from all systems within 30 days of Customer's written request and shall certify its deletion.

#### 3. 24-month initial term with automatic 12-month renewals
- **Impact:** The contract runs for 24 months and renews every 12 months unless either side tells the other not to.
- **Evidence (Page 5):** "The initial Term begins on the Agreement Date and continues for 24 months."
- **Recommended Fix:** The initial Term shall be 24 months and shall not renew automatically unless both Parties give written notice at least 90 days before the end of the Term.

## 4. 🟢 Active Protections (1)
- ✓ **Provider may use subcontractors and stays responsible for their acts**: If a subcontractor makes a mistake, the provider is still on the hook. *(Page 2: "Provider may use subcontractors to process Customer Data. Provider remains responsible for the acts and omissions of its subcontractors to the same extent as if those acts or omissions were performed by Provider.")*

**Also checked, nothing to report:**
- Service Levels & Credits: no clause found. No clause in the supplied evidence deals with service levels or service credits.

## 5. ⚠️ What's Missing? (Protective Baseline Gap Analysis)
| Status | Protection Requirement | Risk Impact | Recommended Action |
| :--- | :--- | :--- | :--- |
| ⚠️ MISSING | **Disaster Recovery SLA & RTO/RPO** | HIGH | Without explicit Recovery Time / Recovery Point Objectives there is no contractual commitment for wh... |
| ⚠️ VAGUE | **Maximum Security Incident Notification Window** | CRITICAL | Breach notification should have an hour-based maximum (e.g. 24-72 hours). Wording such as 'without u... |
| ⚠️ MISSING | **Affirmative Data Deletion & Certification** | HIGH | The provider should be obliged to return or destroy all customer data at the end of the contract and... |
| ⚠️ MISSING | **Advance Notice of New Subprocessors** | MEDIUM | Subcontractors processing customer data should require advance notice and a right to object, otherwi... |
| ⚠️ MISSING | **Termination Right for Extended Force Majeure** | MEDIUM | If a force majeure event lasts a long time, the customer should be able to exit the contract instead... |
| ⚠️ MISSING | **Customer Convenience Termination Parity** | HIGH | When only one side can walk away for convenience, or on much shorter notice, the other side carries ... |
| ⚠️ MISSING | **Cyber Liability & E&O Insurance Commitments** | MEDIUM | Technology Errors & Omissions and Cyber Liability insurance backstop the provider's indemnification ... |
| ✓ PRESENT | **Confidentiality Clause** | NONE | A confidentiality clause is a standard core protection for both parties.... |
| ✓ PRESENT | **Limitation of Liability Clause** | NONE | A limitation of liability clause defines the maximum financial exposure of each party.... |
| ✓ PRESENT | **Termination Clause** | NONE | A termination clause defines how and when either party can end the agreement.... |
| ⚠️ MISSING | **Cap on Price Increases** | MEDIUM | Without a limit on fee increases (a maximum percentage or a CPI link), the provider can raise prices... |

## 6. ⚖️ Clause Balance & Asymmetry Analysis
### Provider may terminate for convenience on 15 days' notice; Customer may do so only after 12 months and on 60 days' notice
> **Asymmetry:** Only the Provider can leave at will, on far shorter notice.
- **Provider Terms:** Exit for convenience on 15 days' notice
- **Customer Terms:** Exit for convenience only after 12 months on 60 days' notice

## 7. 📅 Obligations & Deadlines Timeline
```text
TIMELINE
  ├── 24 hours               [General] Scheduled maintenance will normally be communicated at least 24 hours in advance.
  ├── 7 days                 [Provider] Provider may suspend access for invoices more than 15 days overdue after providing Customer with at least 7 days’ written notice and an opportunity to cure.
  ├── 15 days                [Provider] Provider may suspend access for invoices more than 15 days overdue after providing Customer with at least 7 days’ written notice and an opportunity to cure.
  ├── 15 days                [Provider] Provider may terminate this Agreement for convenience at any time upon 15 days’ written notice to Customer.
  ├── 20 business days       [Customer] Customer may, no more than once per calendar year and upon 20 business days’ prior written notice, audit Provider’s compliance with the security obligations in Section 4. Provider may satisfy the request by providing an…
  ├── 30 days                [Customer] Invoices are payable within 30 days of receipt.
  ├── 30 days                [Mutual] Either Party may terminate this Agreement for material breach if the breach remains uncured for 30 days after written notice describing the breach.
  ├── 30 days                [General] If a dispute is not resolved within 30 days, it shall be finally resolved by arbitration in Bengaluru, India, by a sole arbitrator appointed in accordance with applicable arbitration law.
  ├── 60 days                [Customer] Customer may terminate for convenience only after the first 12 months of the Term and upon 60 days’ written notice.
  ├── 90 days                [General] Unless either Party gives written notice of non-renewal at least 90 days before expiration, the Agreement will automatically renew for successive 12-month periods.
  ├── THREE MONTHS           [Mutual] EXCEPT FOR CUSTOMER’S PAYMENT OBLIGATIONS, EACH PARTY’S AGGREGATE LIABILITY ARISING OUT OF OR RELATING TO THIS AGREEMENT SHALL NOT EXCEED THE FEES PAID OR PAYABLE BY CUSTOMER TO PROVIDER DURING THE THREE MONTHS…
  ├── 180 days               [Provider] Provider may retain backup copies of Customer Data for up to 180 days after deletion from production systems, provided such copies remain protected and are not restored except for disaster recovery purposes.
  ├── 12 months              [Customer] Customer may terminate for convenience only after the first 12 months of the Term and upon 60 days’ written notice.
  ├── 12 month               [General] Unless either Party gives written notice of non-renewal at least 90 days before expiration, the Agreement will automatically renew for successive 12-month periods.
  ├── 24 months              [Customer] During the Term and for 24 months thereafter, Customer shall not directly or indirectly solicit for employment any employee of Provider who materially participated in delivering the Services.
```

## 8. 📊 Structured Tables & Pricing Analysis
### Table table-p1-1 (Page 1, Type: `pricing_tiers`)
| Service Tier | Included Usage | Monthly Fee | Overage |
| --- | --- | --- | --- |
| Standard | Up to 10,000 documents | ₹85,000 | ₹12 / document |
| Professional | Up to 50,000 documents | ₹2,40,000 | ₹8 / document |
| Enterprise | Up to 150,000 documents | ₹5,50,000 | ₹5 / document |

**Identified Table Risks:**
- ⚠️ **Overage Fee Exposure**: The Standard tier overage rate (₹12 / document) is 140% higher than the Enterprise tier rate (₹5 / document). Usage spikes on a lower tier could cause unpredictable invoice increases.
  - *Remedy:* Negotiate a monthly overage cap or an automatic tier upgrade when usage consistently exceeds the included quota.

### Table table-p4-1 (Page 4, Type: `notices_contacts`)
| Party | Email | Address |
| --- | --- | --- |
| Customer | legal@northstaranalytics.example | Bengaluru, Karnataka, India |
| Provider | contracts@meridiancloud.example | Hyderabad, Telangana, India |

### Table table-p5-1 (Page 5, Type: `signature_block`)
| For Northstar Analytics Pvt. Ltd. | For Meridian Cloud Systems Pvt. Ltd. |
| --- | --- |
| Name: __________________________ | Name: __________________________ |
| Title: ___________________________ | Title: ___________________________ |
| Date: ___________________________ | Date: ___________________________ |
| Signature: ______________________ | Signature: ______________________ |
| clause structures, tables, cross-references, asymmetric termination | rights, broad publicity language, data-retention provisions, and other |

## 9. ✍️ Visual Scanner: Signature & Execution Status
> **⚠️ SIGNATURE STATUS: NOT DETECTED (DRAFT) — Blank signature lines on Page 5**
*Page 5 contains a signature section for Customer (Northstar Analytics Pvt. Ltd.) and Provider (Meridian Cloud Systems Pvt. Ltd.). No signature images, hand-drawn marks, or typed signatures were detected.*

- **Customer (Northstar Analytics Pvt. Ltd.):** `NOT DETECTED`
- **Provider (Meridian Cloud Systems Pvt. Ltd.):** `NOT DETECTED`

> *Note: Visual status detection only; does not constitute legal verification of signature validity.*

---
*Report generated by Enterprise Auditor 2.0*