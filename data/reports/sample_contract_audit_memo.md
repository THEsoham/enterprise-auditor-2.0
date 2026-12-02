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
│             │    50.0      │   Rating: High Risk             │
│             │   / 100      │                                 │
│             │   HEALTH     │                                 │
│             └──────────────┘                                 │
│                                                              │
│  🔴 1 Deal-Breakers    🟡 9 Watch Out    🟢 2 Protections   │
└──────────────────────────────────────────────────────────────┘
```
> **Summary:** Health Score: 50.0/100 (High Risk) — 1 Deal-Breakers, 9 Watch Out, 2 Protections

## 2. 🔴 Deal-Breakers (1)
### 1. Provider can terminate for convenience with short notice; Customer's termination rights are limited
📖 **In Plain English:**  
> The provider can end the contract with just two weeks' notice, while you have to wait a year and give two months' notice to leave.

⚠️ **Why It Matters:**  
- Imbalance in termination rights could leave the Customer vulnerable to sudden contract termination.

📄 **Contract Evidence (Page 3):**  
> "Provider may terminate this Agreement for convenience at any time upon 15 days’ written notice to Customer."

💡 **Suggested Negotiation Remedy:**  
```text
Either party may terminate this Agreement for convenience upon 60 days' written notice after the first 12 months of the Term.
```

## 3. 🟡 Watch Out (9)
#### 1. Provider's liability capped at fees paid in last three months; excludes indirect damages
- **Impact:** If something goes wrong, the most you can recover is what you paid in the last three months, and you can't claim for lost profits or other indirect damages.
- **Evidence (Page 3):** "EXCEPT FOR CUSTOMER’S PAYMENT OBLIGATIONS, EACH PARTY’S AGGREGATE LIABILITY ARISING OUT OF OR RELATING TO THIS AGREEMENT SHALL NOT EXCEED THE FEES PAID OR PAYABLE BY CUSTOMER TO PROVIDER DURING THE THREE MONTHS PRECEDING THE EVENT GIVING RISE TO THE CLAIM."
- **Recommended Fix:** Each party's aggregate liability shall not exceed the total fees paid by Customer during the twelve months preceding the event giving rise to the claim, and both parties shall be liable for indirect damages.

#### 2. Provider may retain backups for 180 days after deletion from production systems
- **Impact:** The provider can keep backups of your data for up to 180 days after you delete it, which could be a risk if that data is sensitive.
- **Evidence (Page 2):** "Provider may retain backup copies of Customer Data for up to 180 days after deletion from production systems, provided such copies remain protected and are not restored except for disaster recovery purposes."
- **Recommended Fix:** Provider may retain backup copies of Customer Data for no more than 30 days after deletion from production systems.

#### 3. Initial term of 24 months with automatic renewal unless notice is given
- **Impact:** The contract lasts for 24 months and will keep renewing every year unless you tell the provider 90 days in advance that you want to stop it.
- **Evidence (Page 5):** "The initial Term begins on the Agreement Date and continues for 24 months. Unless either Party gives written notice of non-renewal at least 90 days before expiration, the Agreement will automatically renew for successive 12-month periods."
- **Recommended Fix:** Either Party may terminate this Agreement by providing written notice of non-renewal at least 30 days before expiration.

#### 4. Confidentiality obligations are mutual but limited in scope
- **Impact:** Both sides must keep each other's confidential information safe, but there are loopholes that could let the Provider share your information without penalty.
- **Evidence (Page 2):** "Each Party shall protect the other Party’s Confidential Information using at least reasonable care and shall use such information only to perform or receive rights under this Agreement."
- **Recommended Fix:** The confidentiality obligations shall apply without exclusions for information that is publicly known or independently developed.

#### 5. Customer must defend Provider against claims from Customer Data
- **Impact:** You have to defend the provider if there are claims related to your data, but the provider only has to defend you if their service infringes someone else's rights.
- **Evidence (Page 3):** "Customer shall defend Provider against third-party claims arising from Customer Data or Customer’s unlawful use of the Services, and shall pay damages finally awarded or settlements approved by Customer."
- **Recommended Fix:** Both parties shall defend each other against third-party claims arising from their respective data and services.

#### 6. Customer can audit once a year with 20 days' notice; Provider can substitute with third-party reports
- **Impact:** You can only check on the Provider's security once a year with 20 days' notice, and they can use third-party reports instead of letting you audit directly.
- **Evidence (Page 5):** "Customer may, no more than once per calendar year and upon 20 business days’ prior written notice, audit Provider’s compliance with the security obligations in Section 4. Provider may satisfy the request by providing an independent third-party security report where reasonably sufficient to address the requested controls."
- **Recommended Fix:** Customer may audit Provider's compliance with security obligations no more than twice per calendar year with 10 business days' prior written notice.

#### 7. Provider may use Customer's name and logo without consent
- **Impact:** The provider can use your name and logo in their marketing without asking you first, which could be risky.
- **Evidence (Page 5):** "Provider may identify Customer by name and logo as a customer in Provider’s website, presentations, and marketing materials without obtaining additional approval from Customer."
- **Recommended Fix:** Both parties must obtain prior written consent before using the other party's name, logo, or trademarks in any marketing materials.

#### 8. Provider may suspend services for late payment; interest on overdue amounts
- **Impact:** If you don't pay your invoice within 30 days, the provider can charge interest and suspend your access if it's more than 15 days late.
- **Evidence (Page 1):** "Invoices are payable within 30 days of receipt. Undisputed late amounts may accrue interest at 1.5% per month or the maximum rate permitted by applicable law, whichever is lower."
- **Recommended Fix:** Provider may not suspend services for late payment unless invoices are more than 30 days overdue.

#### 9. Customer cannot solicit Provider's employees for 24 months after contract ends
- **Impact:** You can't hire any of the Provider's key employees for two years after the contract ends.
- **Evidence (Page 3):** "Customer shall not directly or indirectly solicit for employment any employee of Provider who materially participated in delivering the Services. This restriction shall not apply to general advertisements not specifically targeted at Provider employees."
- **Recommended Fix:** Customer shall not solicit Provider's employees for a period of 12 months after the contract ends.

## 4. 🟢 Active Protections (2)
- ✓ **Provider may use subcontractors but remains responsible for their acts and omissions**: The provider can hire subcontractors, but they are still responsible for their mistakes. *(Page 2: "Provider may use subcontractors to process Customer Data. Provider remains responsible for the acts and omissions of its subcontractors to the same extent as if those acts or omissions were performed by Provider.")*
- ✓ **Customer retains ownership of Customer Data; Provider retains ownership of Services and technology**: You own your data, while the provider owns the software and technology they use. *(Page 2: "Customer retains all right, title, and interest in Customer Data. Provider retains all right, title, and interest in the Services, software, models, templates, documentation, and Provider-developed technology.")*

**Also checked, nothing to report:**
- Service Levels & Credits: no clause found. None of the supplied evidence mentions specific service levels, response or resolution times, or remedies for missed service levels.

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
### Provider can terminate for convenience with short notice; Customer's termination rights are limited
> **Asymmetry:** Only the Provider can terminate at will with short notice.
- **Provider Terms:** Terminate for convenience with 15 days' notice
- **Customer Terms:** Terminate for convenience only after 12 months with 60 days' notice

### Provider's liability capped at fees paid in last three months; excludes indirect damages
> **Asymmetry:** Both parties have the same cap, but the exclusion of indirect damages disproportionately affects the Customer.
- **Provider Terms:** Liability capped at fees paid in last three months and excludes indirect damages
- **Customer Terms:** Liability capped at fees paid in last three months and excludes indirect damages

### Confidentiality obligations are mutual but limited in scope
> **Asymmetry:** The Provider has more leeway to disclose information than the Customer.
- **Provider Terms:** Ability to disclose information if it is already known or public
- **Customer Terms:** Must protect Provider's confidential information

### Customer must defend Provider against claims from Customer Data
> **Asymmetry:** Only the Customer has a duty to defend the Provider against claims.
- **Provider Terms:** Provider is defended against claims related to the Services' infringement
- **Customer Terms:** Customer must defend Provider against claims from Customer Data

### Customer can audit once a year with 20 days' notice; Provider can substitute with third-party reports
> **Asymmetry:** The Provider has the right to limit audits through third-party reports, reducing the Customer's direct oversight.
- **Provider Terms:** Can substitute audits with third-party reports
- **Customer Terms:** Can audit once a year with 20 days' notice

### Provider may use Customer's name and logo without consent
> **Asymmetry:** Only the Provider has the right to use the Customer's branding without needing approval.
- **Provider Terms:** Right to use Customer's name and logo without consent
- **Customer Terms:** 

### Provider may suspend services for late payment; interest on overdue amounts
> **Asymmetry:** Only the Provider has the right to suspend services for late payment.
- **Provider Terms:** Right to suspend services for late payment
- **Customer Terms:** Obligation to pay invoices within 30 days

### Customer cannot solicit Provider's employees for 24 months after contract ends
> **Asymmetry:** Only the Customer is restricted from soliciting employees, while the Provider has no similar obligation.
- **Provider Terms:** 
- **Customer Terms:** Cannot solicit Provider's employees for 24 months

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