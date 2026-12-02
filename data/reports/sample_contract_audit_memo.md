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
│             │    50.5      │   Rating: High Risk             │
│             │   / 100      │                                 │
│             │   HEALTH     │                                 │
│             └──────────────┘                                 │
│                                                              │
│  🔴 2 Deal-Breakers    🟡 7 Watch Out    🟢 3 Protections   │
└──────────────────────────────────────────────────────────────┘
```
> **Summary:** Health Score: 50.5/100 (High Risk) — 2 Deal-Breakers, 7 Watch Out, 3 Protections

## 2. 🔴 Deal-Breakers (2)
### 1. Provider can terminate for convenience on 15 days' notice; Customer must wait 60 days after 12 months
📖 **In Plain English:**  
> The provider can leave with just two weeks' notice, but you have to wait a year and give two months' notice to exit.

⚠️ **Why It Matters:**  
- The imbalance in termination rights could leave the Customer vulnerable to sudden service loss.

📄 **Contract Evidence (Page 3):**  
> "Provider may terminate this Agreement for convenience at any time upon 15 days’ written notice to Customer."

💡 **Suggested Negotiation Remedy:**  
```text
Either party may terminate this Agreement for convenience upon 60 days’ written notice after the first 12 months.
```

### 2. Asymmetric indemnification obligations favoring the Provider
📖 **In Plain English:**  
> The provider must defend you against claims about their service, but you have to defend them against claims related to your data.

⚠️ **Why It Matters:**  
- Imbalanced indemnification could expose the Customer to significant liability without reciprocal protection.

📄 **Contract Evidence (Page 3):**  
> "Provider shall defend Customer against a third-party claim alleging that the Services, when used as permitted by this Agreement, infringe a third party’s registered intellectual property right, and shall pay damages finally awarded or settlements approved by Provider."

💡 **Suggested Negotiation Remedy:**  
```text
Both parties shall defend each other against third-party claims arising from their respective actions or data.
```

## 3. 🟡 Watch Out (7)
#### 1. Provider's liability capped at fees paid in last three months; excludes indirect damages
- **Impact:** If something goes wrong, the most you can recover is what you paid in the last three months, and you can't claim for lost profits or other indirect damages.
- **Evidence (Page 3):** "EXCEPT FOR CUSTOMER’S PAYMENT OBLIGATIONS, EACH PARTY’S AGGREGATE LIABILITY ARISING OUT OF OR RELATING TO THIS AGREEMENT SHALL NOT EXCEED THE FEES PAID OR PAYABLE BY CUSTOMER TO PROVIDER DURING THE THREE MONTHS PRECEDING THE EVENT GIVING RISE TO THE CLAIM."
- **Recommended Fix:** Each party's aggregate liability shall not exceed the total fees paid by Customer during the twelve months preceding the event giving rise to the claim, and shall include liability for indirect damages.

#### 2. Provider may retain backups for up to 180 days after deletion from production systems
- **Impact:** The provider can keep backups of your data for up to 180 days after you delete it, which could be a risk if not properly secured.
- **Evidence (Page 2):** "Provider may retain backup copies of Customer Data for up to 180 days after deletion from production systems, provided such copies remain protected and are not restored except for disaster recovery purposes."
- **Recommended Fix:** Provider may retain backup copies of Customer Data for no more than 30 days after deletion from production systems.

#### 3. Initial term of 24 months with automatic renewal unless notice is given
- **Impact:** The contract lasts for 24 months and will keep renewing every year unless you tell the provider 90 days in advance that you want to stop it.
- **Evidence (Page 5):** "The initial Term begins on the Agreement Date and continues for 24 months. Unless either Party gives written notice of non-renewal at least 90 days before expiration, the Agreement will automatically renew for successive 12-month periods."
- **Recommended Fix:** Either Party may terminate this Agreement by providing written notice of non-renewal at least 30 days before expiration.

#### 4. Customer can audit once a year with 20 days' notice; Provider can substitute with third-party reports
- **Impact:** You can only audit the provider once a year with 20 days' notice, and they can use third-party reports instead of letting you inspect directly.
- **Evidence (Page 5):** "Customer may, no more than once per calendar year and upon 20 business days’ prior written notice, audit Provider’s compliance with the security obligations in Section 4. Provider may satisfy the request by providing an independent third-party security report where reasonably sufficient to address the requested controls."
- **Recommended Fix:** Customer may audit Provider's compliance with security obligations no more than twice per calendar year with 10 business days' prior written notice, and Provider must allow direct audits.

#### 5. Provider may use Customer's name and logo without consent
- **Impact:** The provider can use your name and logo in their marketing without asking you first, which could be risky.
- **Evidence (Page 5):** "Provider may identify Customer by name and logo as a customer in Provider’s website, presentations, and marketing materials without obtaining additional approval from Customer."
- **Recommended Fix:** Both parties must obtain prior written consent before using each other's names, logos, or trademarks in any marketing materials.

#### 6. Provider may suspend services for late payment; interest on overdue amounts
- **Impact:** If you don't pay your invoice within 30 days, the provider can suspend your access after giving you a week's notice, and you'll also owe interest on late payments.
- **Evidence (Page 1):** "Invoices are payable within 30 days of receipt. Undisputed late amounts may accrue interest at 1.5% per month or the maximum rate permitted by applicable law, whichever is lower."
- **Recommended Fix:** Provider may suspend access for invoices more than 30 days overdue after providing Customer with at least 14 days’ written notice.

#### 7. Customer cannot solicit Provider's employees for 24 months after contract ends
- **Impact:** You can't hire any of the provider's key employees for two years after the contract ends.
- **Evidence (Page 3):** "During the Term and for 24 months thereafter, Customer shall not directly or indirectly solicit for employment any employee of Provider who materially participated in delivering the Services."
- **Recommended Fix:** The Customer shall not solicit Provider's employees for a period of 12 months after the contract ends.

## 4. 🟢 Active Protections (3)
- ✓ **Provider may use subcontractors but remains responsible for their acts and omissions**: The provider can hire subcontractors, but if they make mistakes, the provider is still responsible. *(Page 2: "Provider may use subcontractors to process Customer Data. Provider remains responsible for the acts and omissions of its subcontractors to the same extent as if those acts or omissions were performed by Provider.")*
- ✓ **Customer retains ownership of its data; Provider retains ownership of its services and technology**: You own your data, while the provider owns the software and technology they use. *(Page 2: "Customer retains all right, title, and interest in Customer Data. Provider retains all right, title, and interest in the Services, software, models, templates, documentation, and Provider-developed technology.")*
- ✓ **Confidentiality obligations bind both parties equally**: Both you and the provider must keep each other's confidential information safe. *(Page 2: "Each Party shall protect the other Party’s Confidential Information using at least reasonable care and shall use such information only to perform or receive rights under this Agreement.")*

**Also checked, nothing to report:**
- Service Levels & Credits: no clause found. None of the supplied evidence mentions specific service levels, response or resolution times, or remedies such as service credits or termination rights related to missed service levels.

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
### Provider can terminate for convenience on 15 days' notice; Customer must wait 60 days after 12 months
> **Asymmetry:** Only the Provider can terminate for convenience with a much shorter notice period.
- **Provider Terms:** Terminate for convenience with 15 days' notice
- **Customer Terms:** Terminate for convenience only after 12 months with 60 days' notice

### Asymmetric indemnification obligations favoring the Provider
> **Asymmetry:** Only the Customer must defend the Provider against claims related to its own data.
- **Provider Terms:** Defend Customer against IP claims
- **Customer Terms:** Defend Provider against claims from Customer Data

### Customer can audit once a year with 20 days' notice; Provider can substitute with third-party reports
> **Asymmetry:** The Provider has the right to limit audits through third-party reports, while the Customer's audit frequency is restricted.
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
> **Asymmetry:** Only the Customer is restricted from hiring, with no corresponding obligation on the Provider.
- **Provider Terms:** 
- **Customer Terms:** Cannot solicit Provider's employees for 24 months after contract ends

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