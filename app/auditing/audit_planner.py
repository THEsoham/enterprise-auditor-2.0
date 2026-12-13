import re
from pydantic import BaseModel, Field

from app.auditing.contract_profile import JOB_TYPES
from app.auditing.obligation_extractor import CUSTOMER_ROLES, PROVIDER_ROLES


# A defined role: ("Customer"), (the "Client"), (hereinafter known as "Seller"), (hereinafter referred to as the "Buyer")
DEFINED_ROLE = re.compile(
    r"\(\s*(?:hereinafter|herein|henceforth)?\s*(?:(?:referred to|known|called|defined)\s+)?(?:as\s+)?(?:the\s+)?"
    r"[\"\u201c\u201d']([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?)[\"\u201c\u201d']\s*\)"
)


def keyword_pattern(keywords: list[str]) -> re.Pattern | None:
    """
    One case-insensitive regex that matches any keyword as a whole word or phrase.
    "*" at the end of a word allows any ending ("indemn*"), "?" allows one character
    ("licen?e" matches licence and license), and spaces match any whitespace.
    """
    parts = []
    for keyword in keywords:
        words = []
        for word in keyword.strip().split():
            open_end = word.endswith("*")
            body = re.escape(word.rstrip("*")).replace(r"\?", r"\w")
            words.append(body + (r"\w*" if open_end else ""))
        parts.append(r"\b" + r"\s+".join(words) + r"\b")
    return re.compile("|".join(parts), re.IGNORECASE) if parts else None


class AuditProbe(BaseModel):
    probe_id: str
    category: str
    target_area: str
    query: str
    priority: str = "high"  # critical, high, medium
    expected_type: str = "risk_or_protection"
    target_sections: list[str] = Field(default_factory=list)
    # Rephrasings searched alongside the question, to find clauses worded differently
    search_queries: list[str] = Field(default_factory=list)


class AuditPlan(BaseModel):
    document_title: str = "Master Services Agreement"
    parties: dict[str, str] = Field(default_factory=dict)
    detected_sections: list[str] = Field(default_factory=list)
    probes: list[AuditProbe] = Field(default_factory=list)
    # Topics checked by keyword and not mentioned anywhere in the contract: no AI call is needed
    # to report them as absent ({"target_area": ..., "outcome": "not_found", "reasoning": ...})
    absent_topics: list[dict] = Field(default_factory=list)


class AuditPlanner:
    """
    Autonomous Document Analyzer and Audit Planner.
    Inspects document structure, extracts parties, identifies sections,
    and dynamically compiles targeted audit probes across all core commercial domains:
    - Termination & Parity
    - Liability Caps & Exceptions
    - Data Security & Retention
    - Subcontractor Accountability
    - Term & Auto-Renewal
    - Audit Rights & Oversight
    - Publicity & Logo Use
    - IP Ownership & Data Rights
    - Confidentiality
    - Indemnification & Defense
    - Payment Terms & Late Penalties
    - Non-Solicitation
    - Cross-Clause Asymmetry
    """

    def extract_parties(self, text_or_chunks: str | list[dict]) -> dict[str, str]:
        """Extract customer and provider party names from preamble text."""
        combined_text = ""
        if isinstance(text_or_chunks, list):
            for c in text_or_chunks[:4]:
                if isinstance(c, dict):
                    combined_text += " " + c.get("text", "")
                elif hasattr(c, "text"):
                    combined_text += " " + getattr(c, "text", "")
        else:
            combined_text = str(text_or_chunks)

        parties = {
            "customer": "Customer",
            "provider": "Provider",
            # The words the contract itself uses for each side, e.g. "Buyer" / "Seller"
            "customer_role": "Customer",
            "provider_role": "Provider",
        }

        # Each party is introduced as: <Name>, a <description> ... ("<Role>")
        # e.g. 'Northstar Analytics Pvt. Ltd., a company ... ("Customer")'
        #      'Acme Retail Inc., a Delaware corporation ("Client")'
        role_words = {
            "customer": CUSTOMER_ROLES,
            "provider": PROVIDER_ROLES,
        }
        for key, roles in role_words.items():
            role_pattern = "|".join(roles)
            match = re.search(
                # (?-i:[A-Z]): the name must start with a real capital, so "by and between X" yields X
                r"(?:between|and)\s+((?-i:[A-Z])[A-Za-z0-9&\s\.\-]{2,60}?)"
                r"(?:,\s*an?\s+[^()]*?)?\s*\(\s*[\"“”']?\s*(?:the\s+)?(?:" + role_pattern + r")\s*[\"“”']?\s*\)",
                re.sub(r"\s+", " ", combined_text),
                re.IGNORECASE,
            )
            if match:
                parties[key] = match.group(1).strip(" ,")

        # Role names the contract defines, e.g. (hereinafter known as "Seller") or ("Client")
        flat = re.sub(r"\s+", " ", combined_text)
        for role_match in DEFINED_ROLE.finditer(flat):
            role = role_match.group(1).strip()
            word = role.lower().split()[-1]
            key = "provider" if word in PROVIDER_ROLES else "customer" if word in CUSTOMER_ROLES else None
            if not key or parties[f"{key}_role"] != key.capitalize():
                continue
            parties[f"{key}_role"] = role
            # No real name (a blank template) -> call the side by its role, not "Customer"
            if parties[key] == key.capitalize():
                name = self._name_before(flat[: role_match.start()])
                parties[key] = name or role

        return parties

    @staticmethod
    def job_parties(chunks: list[dict]) -> dict[str, str]:
        """
        A job document is read for the candidate (the Customer side) against the company (the
        Provider side). The company's name is found later, with the key facts.
        """
        return {
            "customer": "Candidate",
            "provider": "Company",
            "customer_role": "Candidate",
            "provider_role": "Company",
        }

    @staticmethod
    def _name_before(text: str) -> str | None:
        """The party name just before its role definition, if one is filled in."""
        after = re.split(r"\b(?:between|among|and)\b", text[-160:])[-1]
        name = re.split(r",|\bof\b|\(", after)[0].strip(" ,")
        if not name or "_" in name or not re.match(r"[A-Z]", name) or len(name) > 60:
            return None
        return name

    def detect_sections(self, chunks: list[dict]) -> list[str]:
        """Extract detected section titles from chunk metadata or text."""
        sections: list[str] = []
        for c in chunks:
            if isinstance(c, dict):
                sec = c.get("section") or c.get("metadata", {}).get("section")
            else:
                sec = getattr(c, "section", None)

            # Keep the order the sections appear in the contract
            if sec and sec.strip() not in sections:
                sections.append(sec.strip())

        return sections

    # Probe templates. Keywords are matched as whole words, case-insensitively:
    # "indemn*" matches indemnity / indemnify / indemnification, "cap" never matches "capacity".
    # - keywords: decide whether a section heading or the contract text covers the topic
    # - heading_keywords: extra words that only count in a section heading ("TERM", "DATA ...")
    # - query_template: the neutral question the Auditor answers
    # - search_queries: rephrasings searched alongside the question, to catch other wording
    GENERIC_PROBE_TEMPLATES = [
        {
            "probe_id": "probe-termination",
            "category": "termination",
            "target_area": "Termination & Asymmetry",
            "keywords": ["terminat*", "cancel*", "for convenience", "early exit"],
            "query_template": (
                "Describe each party's termination rights: on what grounds each side may end the contract, "
                "the notice periods, and what happens on termination. Are these rights balanced for the Customer?"
            ),
            "search_queries": [
                "right to terminate for convenience notice period",
                "termination for breach cure period effect of termination",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-liability",
            "category": "liability",
            "target_area": "Limitation of Liability",
            "keywords": ["liabilit*", "damages", "consequential", "capped"],
            "query_template": (
                "How is each party's liability limited? State any cap and how it is calculated, the excluded "
                "types of damages, and any exceptions to the cap, and assess what this means for the Customer."
            ),
            "search_queries": [
                "aggregate liability shall not exceed fees paid",
                "exclusion of indirect consequential damages exceptions to the cap",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-data-retention",
            "category": "data_security",
            "target_area": "Data Retention & Backup",
            "keywords": [
                "customer data", "personal data", "data retention", "retain*", "retention",
                "backup*", "delet*", "destr*", "return of data",
            ],
            "heading_keywords": ["data"],
            "query_template": (
                "What happens to the Customer's data during the contract and after it ends: how long may it be "
                "retained (including backups), and must it be returned, deleted or certified as destroyed?"
            ),
            "search_queries": [
                "retain customer data in backups after termination",
                "return or delete customer data certification of destruction",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-subcontractor",
            "category": "data_security",
            "target_area": "Subcontractor Accountability",
            "keywords": ["subcontract*", "sub-contract*", "sub-processor*", "subprocessor*", "third party", "third-party"],
            "query_template": (
                "May the Provider use subcontractors or sub-processors, with what notice or approval, and does "
                "the Provider stay responsible for their acts and omissions?"
            ),
            "search_queries": [
                "provider remains responsible for acts and omissions of subcontractors",
                "notice or consent before engaging new sub-processors",
            ],
            "priority": "high",
            "expected_type": "protection",
        },
        {
            "probe_id": "probe-renewal",
            "category": "term_renewal",
            "target_area": "Term & Automatic Renewal",
            "keywords": ["renew*", "auto-renew*", "automatic renewal", "initial term", "renewal term", "expir*"],
            "heading_keywords": ["term"],
            "query_template": (
                "What is the contract term? Does it renew automatically, and how much notice must the Customer "
                "give to stop a renewal?"
            ),
            "search_queries": [
                "automatically renew for successive periods unless notice of non-renewal",
                "initial term commencing on the effective date",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-audit-rights",
            "category": "audit_compliance",
            "target_area": "Audit Rights & Verification",
            "keywords": ["audit*", "inspect*", "books and records", "soc 2", "soc2"],
            "query_template": (
                "What rights does the Customer have to audit or inspect the Provider: how often, with how much "
                "notice, and can the Provider replace an audit with third-party reports?"
            ),
            "search_queries": [
                "customer may audit provider upon prior written notice",
                "third-party audit report SOC 2 in lieu of audit",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-service-levels",
            "category": "service_levels",
            "target_area": "Service Levels & Credits",
            "keywords": ["service level*", "uptime", "availability", "service credit*", "sla", "response time*"],
            "query_template": (
                "What service levels does the Provider commit to (availability, response or resolution times), "
                "and what does the Customer get if they are missed: service credits, other remedies, or a right "
                "to terminate? Does the contract itself say that credits are the Customer's sole or "
                "exclusive remedy, or cap them?"
            ),
            "search_queries": [
                "services available percent of the time each month",
                "service credit if availability falls below",
            ],
            "priority": "high",
            "expected_type": "protection",
        },
        {
            "probe_id": "probe-publicity",
            "category": "publicity",
            "target_area": "Publicity & Brand Rights",
            "keywords": ["publicit*", "logo*", "marketing", "press release*", "trademark*", "trade mark*", "brand"],
            "query_template": (
                "May either party use the other's name, logo or trademarks in marketing or announcements, and "
                "is prior consent required?"
            ),
            "search_queries": [
                "use customer name and logo in marketing materials",
                "press release requires prior written consent",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-ip-ownership",
            "category": "intellectual_property",
            "target_area": "IP & Data Ownership",
            "keywords": ["intellectual property", "ownership", "licen?e*", "ip rights", "work product"],
            "query_template": (
                "Who owns the Customer's data, the deliverables and any intellectual property created under the "
                "contract, and what licences does each party grant the other?"
            ),
            "search_queries": [
                "customer retains all right title and interest in customer data",
                "ownership of deliverables and work product license granted",
            ],
            "priority": "high",
            "expected_type": "protection",
        },
        {
            "probe_id": "probe-confidentiality",
            "category": "confidentiality",
            "target_area": "Confidentiality Obligations",
            "keywords": ["confidential*", "non-disclosure", "trade secret*", "proprietary"],
            "query_template": (
                "Who must keep information confidential: does the duty bind both parties equally, or only the "
                "Customer while the Provider may use or disclose the Customer's information? What standard of care "
                "applies, what is excluded, and how long do the obligations last?"
            ),
            "search_queries": [
                "each party shall protect the other party's confidential information",
                "confidentiality obligations survive termination for years",
            ],
            "priority": "high",
            "expected_type": "protection",
        },
        {
            "probe_id": "probe-indemnification",
            "category": "indemnification",
            "target_area": "Indemnification & Defense",
            "keywords": ["indemn*", "hold harmless", "defend*"],
            "query_template": (
                "What indemnities does each party give: for which third-party claims, is there a duty to defend, "
                "and are the indemnities balanced for the Customer?"
            ),
            "search_queries": [
                "indemnify defend and hold harmless against third-party claims",
                "intellectual property infringement indemnity",
            ],
            "priority": "high",
            "expected_type": "protection",
        },
        {
            "probe_id": "probe-payment",
            "category": "payment",
            "target_area": "Payment Terms & Penalties",
            "keywords": ["payment*", "invoic*", "fees", "late fee*", "late payment*", "interest at", "suspend*"],
            "heading_keywords": ["fee", "price*", "pricing", "charges"],
            "query_template": (
                "What are the payment terms: when invoices are due, what interest or fees apply to late payment, "
                "and may the Provider suspend services or raise prices?"
            ),
            "search_queries": [
                "invoices payable within days interest on late payments",
                "suspend services for non-payment price increase",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-non-solicitation",
            "category": "restrictive_covenants",
            "target_area": "Non-Solicitation / Restrictive Covenants",
            "keywords": ["non-solicit*", "solicit*", "non-compet*", "no-hire", "restrictive covenant*"],
            "query_template": (
                "Are there non-solicitation, no-hire or non-compete restrictions? Who do they bind, how long do "
                "they last after the contract ends, and are they balanced?"
            ),
            "search_queries": [
                "shall not solicit or hire employees during the term and for months thereafter",
                "non-compete restrictive covenant",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
    ]

    # Probes for a sale of goods (a vehicle, equipment, stock), judged from the Buyer's side
    SALE_OF_GOODS_PROBE_TEMPLATES = [
        {
            "probe_id": "probe-goods-warranty",
            "category": "warranties",
            "target_area": "Warranties & 'As Is' Sale",
            "keywords": ["warrant*", "as is", "as-is", "merchantab*", "fitness for a particular purpose"],
            "query_template": (
                "Does the Seller give any warranty about the condition of the goods, or are they sold 'as is' "
                "with warranties disclaimed? What can the Buyer do if hidden defects appear after delivery?"
            ),
            "search_queries": [
                "sold as is without any warranty express or implied",
                "seller warrants the goods are free from defects",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-goods-risk-of-loss",
            "category": "delivery",
            "target_area": "Delivery & Risk of Loss",
            "keywords": ["deliver*", "risk of loss", "possession"],
            "query_template": (
                "When does risk of loss pass to the Buyer, and what happens if the goods are damaged, or the "
                "Buyer or Seller misses the delivery date?"
            ),
            "search_queries": [
                "risk of loss passes to buyer upon delivery",
                "delivery date failure to deliver",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-goods-payment",
            "category": "payment",
            "target_area": "Payment, Deposit & Refunds",
            "keywords": ["purchase price", "payment*", "down-payment", "down payment", "deposit*", "refund*"],
            "query_template": (
                "How and when must the Buyer pay, is any money due before delivery, and is it refundable if the "
                "Seller does not deliver?"
            ),
            "search_queries": [
                "purchase price payable deposit on signing",
                "deposit refundable if seller fails to deliver",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-goods-title",
            "category": "title",
            "target_area": "Title & Liens",
            "keywords": ["clear title", "title to", "title passes", "lien*", "encumbr*"],
            "heading_keywords": ["title"],
            "query_template": (
                "When does title pass to the Buyer, and does the Seller promise the goods are free of liens, "
                "loans or other claims?"
            ),
            "search_queries": [
                "title passes to buyer free and clear of all liens",
                "seller warrants good and marketable title",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-goods-insurance",
            "category": "insurance",
            "target_area": "Insurance, Registration & Handover",
            "keywords": ["insur*", "registration", "plates", "tags"],
            "query_template": (
                "What happens to insurance, registration, plates or tags at handover, and is the Buyer left "
                "uninsured at any point?"
            ),
            "search_queries": [
                "buyer responsible for insurance from delivery",
                "transfer of registration and license plates",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
    ]

    # Offer letters, appointment letters and job descriptions, read for the candidate
    # (the Customer side; the company is the Provider side). Students meet these first.
    JOB_PROBE_TEMPLATES = [
        {
            "probe_id": "probe-job-pay",
            "category": "compensation",
            "target_area": "Pay: Fixed vs Variable",
            "keywords": [
                "ctc", "cost to company", "lpa", "salary", "stipend", "compensation", "remuneration",
                "variable", "incentive*", "fixed", "per annum", "per month", "gross", "in-hand", "take home",
            ],
            "query_template": (
                "Break down the candidate's pay: the headline CTC or stipend, how much is fixed and guaranteed, "
                "how much is variable, incentive- or performance-linked, and any lower pay during probation or "
                "training. Does the headline figure overstate what the candidate is sure to receive?"
            ),
            "search_queries": [
                "CTC fixed component variable pay incentives per annum",
                "stipend per month during internship probation gross monthly pay",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-job-bond",
            "category": "bond",
            "target_area": "Bond, Penalties & Fees",
            "keywords": [
                "bond", "service agreement", "training cost*", "liquidated damages", "penalt*", "recover*",
                "original certificate*", "original document*", "security deposit", "deposit", "surety",
                "fee*", "pay the company", "minimum service",
            ],
            "query_template": (
                "Must the candidate sign a service bond, stay a minimum period, pay a penalty or training cost "
                "for leaving early, deposit money or original certificates, or pay any fee to apply or join? "
                "State the amount and period."
            ),
            "search_queries": [
                "service bond minimum period liquidated damages for leaving early",
                "submit original certificates security deposit registration fee",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-job-notice",
            "category": "termination",
            "target_area": "Notice Period & Termination",
            "keywords": ["notice period", "notice", "terminat*", "resign*", "relieving", "separation", "pay in lieu"],
            "query_template": (
                "What notice must the candidate give to resign, and what notice must the company give to end "
                "the employment or internship? Can the company end it without notice or cause, including during "
                "probation? Are both sides treated equally?"
            ),
            "search_queries": [
                "notice period for resignation by the employee",
                "company may terminate employment without notice during probation",
            ],
            "priority": "critical",
            "expected_type": "deal_breaker",
        },
        {
            "probe_id": "probe-job-probation",
            "category": "probation",
            "target_area": "Probation & Confirmation",
            "keywords": ["probation*", "confirmation", "confirmed", "training period", "evaluation"],
            "query_template": (
                "How long is probation or training, can it be extended, what decides confirmation, and how do "
                "pay and notice differ during it?"
            ),
            "search_queries": [
                "probation period may be extended at the discretion of the company",
                "confirmation subject to satisfactory performance",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-conversion",
            "category": "conversion",
            "target_area": "Internship to Full-Time (PPO)",
            "keywords": ["ppo", "pre-placement", "conversion", "convert*", "full-time", "full time", "based on performance", "evaluation"],
            "query_template": (
                "Is a full-time offer or PPO guaranteed after the internship, or only possible? On what conditions "
                "and evaluations does conversion depend, and which pay band follows each outcome?"
            ),
            "search_queries": [
                "pre-placement offer subject to performance during internship",
                "full-time offer at compensation band based on evaluation outcome",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-hours",
            "category": "working_conditions",
            "target_area": "Hours, Location & Transfers",
            "keywords": [
                "working hours", "working days", "shift*", "monday", "saturday", "location", "relocat*",
                "transfer*", "posting", "work from home", "hybrid", "on-site", "onsite", "travel",
            ],
            "query_template": (
                "What working days and hours, shifts and location does the role require, and can the company "
                "transfer or relocate the candidate anywhere, or change shifts, at its discretion?"
            ),
            "search_queries": [
                "working days Monday to Saturday working hours shifts",
                "liable to be transferred to any location at the discretion of the company",
            ],
            "priority": "medium",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-conditions",
            "category": "offer_conditions",
            "target_area": "Offer Conditions & Revocation",
            "keywords": [
                "background verification", "background check", "revoke*", "withdraw*", "rescind*", "conditional",
                "subject to", "medical", "documents", "joining date", "postpone*", "defer*",
            ],
            "query_template": (
                "On what conditions can the company withdraw or change the offer or joining date (background "
                "check, documents, marks, medical, business needs)? Is the joining date fixed or open-ended?"
            ),
            "search_queries": [
                "offer may be withdrawn if background verification is unsatisfactory",
                "joining date to be notified subject to business requirements",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-restrictions",
            "category": "restrictions",
            "target_area": "Non-Compete, Moonlighting & IP",
            "keywords": [
                "non-compet*", "non compet*", "non-solicit*", "moonlight*", "exclusive*", "other employment",
                "intellectual property", "invention*", "confidential*",
            ],
            "query_template": (
                "After leaving, is the candidate barred from joining competitors or clients, and for how long? "
                "Is outside work or study restricted, and does the company claim work the candidate does on "
                "their own time?"
            ),
            "search_queries": [
                "shall not join any competitor for a period after leaving",
                "all inventions and intellectual property belong to the company",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-clawback",
            "category": "clawback",
            "target_area": "Bonus Clawbacks & Repayments",
            "keywords": [
                "joining bonus", "sign-on", "signing bonus", "relocation", "retention bonus", "repay*",
                "refund*", "clawback", "claw back", "recover*",
            ],
            "query_template": (
                "Does the candidate have to repay a joining, relocation or retention bonus, or training costs, "
                "if they leave before a set date? How much and within what period?"
            ),
            "search_queries": [
                "joining bonus repayable if the employee leaves within twelve months",
                "relocation allowance to be refunded on resignation",
            ],
            "priority": "high",
            "expected_type": "watch_out",
        },
        {
            "probe_id": "probe-job-benefits",
            "category": "benefits",
            "target_area": "Leave & Benefits",
            "keywords": [
                "leave", "holiday*", "insurance", "medical", "provident fund", "pf", "gratuity", "benefit*",
                "allowance*", "reimburse*",
            ],
            "query_template": (
                "What leave, insurance, provident fund, gratuity and other benefits does the candidate get, "
                "and are any of them missing or unusually limited?"
            ),
            "search_queries": [
                "paid leave entitlement per year and holidays",
                "health insurance provident fund gratuity benefits",
            ],
            "priority": "medium",
            "expected_type": "protection",
        },
    ]

    PROBES_BY_TYPE = {
        "services": ["GENERIC_PROBE_TEMPLATES"],
        "sale_of_goods": ["SALE_OF_GOODS_PROBE_TEMPLATES", "probe-indemnification", "probe-confidentiality"],
        "general": ["GENERIC_PROBE_TEMPLATES"],
        "job_offer": ["JOB_PROBE_TEMPLATES"],
        # A notice or job description rarely has restrictive clauses; ask what it does say
        "job_description": [
            "probe-job-pay", "probe-job-bond", "probe-job-conversion", "probe-job-probation",
            "probe-job-hours", "probe-job-conditions",
        ],
        "not_a_contract": [],
    }

    def templates_for(self, contract_type: str = "services") -> list[dict]:
        templates: list[dict] = []
        generic = {t["probe_id"]: t for t in self.GENERIC_PROBE_TEMPLATES + self.JOB_PROBE_TEMPLATES}
        for entry in self.PROBES_BY_TYPE.get(contract_type, ["GENERIC_PROBE_TEMPLATES"]):
            templates.extend(getattr(self, entry) if entry.isupper() else [generic[entry]])
        return templates

    @staticmethod
    def _heading_pattern(template: dict) -> re.Pattern | None:
        return keyword_pattern(template["keywords"] + template.get("heading_keywords", []))

    def _match_section_to_probe(self, section_name: str, templates: list[dict] | None = None) -> str | None:
        """The first probe whose keywords appear in this section heading, as whole words."""
        matches = self._match_section_to_probes(section_name, templates)
        return matches[0] if matches else None

    def _match_section_to_probes(self, section_name: str, templates: list[dict] | None = None) -> list[str]:
        """
        Every probe whose keywords appear in this section heading, as whole words.
        "LIABILITY AND INDEMNITY" feeds both the liability and the indemnity probe.
        """
        matched = []
        for template in templates if templates is not None else self.GENERIC_PROBE_TEMPLATES:
            pattern = self._heading_pattern(template)
            if pattern and pattern.search(section_name):
                matched.append(template["probe_id"])
        return matched

    def _build_probe_query(
        self, template: dict, section_name: str | None = None, parties: dict | None = None
    ) -> str:
        """Build a probe query, optionally grounded to a specific section and named for the contract's roles."""
        base_query = template["query_template"]
        parties = parties or {}
        customer_role = parties.get("customer_role", "Customer")
        provider_role = parties.get("provider_role", "Provider")
        if (customer_role, provider_role) != ("Customer", "Provider"):
            # Tell the auditor which side is which when the contract uses other words
            base_query = (
                f"Reviewing for the {customer_role} (the Customer side; the {provider_role} is the Provider side). "
                f"{base_query}"
            )
        if section_name:
            return f"Under '{section_name}': {base_query}"
        return base_query

    @staticmethod
    def _sections_label(sections: list[str]) -> str | None:
        """'A' or 'A' and 'B', for the question's section prefix."""
        if not sections:
            return None
        return "' and '".join(sections[:3])

    def create_plan(
        self,
        chunks: list[dict],
        document_title: str = "Master Services Agreement",
        contract_type: str = "services",
    ) -> AuditPlan:
        """
        Creates an end-to-end audit plan for the provided document.
        Dynamically generates probes based on the actual document sections found,
        falling back to generic probes for standard commercial areas.
        """
        parties = self.extract_parties(chunks)
        if contract_type in JOB_TYPES:
            parties = self.job_parties(chunks)
        detected_sections = self.detect_sections(chunks)
        templates = self.templates_for(contract_type)

        # Map detected sections to probe templates: a probe can use several sections,
        # and one section can feed several probes. Sections stay in document order.
        sections_for: dict[str, list[str]] = {}
        for sec in detected_sections:
            for probe_id in self._match_section_to_probes(sec, templates):
                sections_for.setdefault(probe_id, []).append(sec)

        combined_text = " ".join(c.get("text", "") for c in chunks)
        probes = []
        absent_topics: list[dict] = []

        for template in templates:
            sections = sections_for.get(template["probe_id"], [])
            # Without a matching heading, the topic must still be in the text, as whole words
            if not sections:
                pattern = keyword_pattern(template["keywords"])
                if not pattern or not pattern.search(combined_text):
                    # Absence is itself a result: an audit right that is not there is a gap
                    absent_topics.append({
                        "target_area": template["target_area"],
                        "outcome": "not_found",
                        "reasoning": "Nothing on this topic was found anywhere in the document.",
                    })
                    continue
            probes.append(AuditProbe(
                probe_id=template["probe_id"],
                category=template["category"],
                target_area=template["target_area"],
                query=self._build_probe_query(template, section_name=self._sections_label(sections), parties=parties),
                priority=template["priority"],
                expected_type=template["expected_type"],
                target_sections=sections,
                search_queries=template.get("search_queries", []),
            ))

        # Fallback safeguard: if no probes matched, include core generic probes so any document is audited
        fallback_used = not probes and contract_type not in {"not_a_contract", *JOB_TYPES}
        if fallback_used:
            for template in templates[:5]:
                probes.append(AuditProbe(
                    probe_id=template["probe_id"],
                    category=template["category"],
                    target_area=template["target_area"],
                    query=self._build_probe_query(template, parties=parties),
                    priority=template["priority"],
                    expected_type=template["expected_type"],
                    target_sections=[],
                    search_queries=template.get("search_queries", []),
                ))

        # Sort by priority: critical > high > medium
        priority_order = {"critical": 0, "high": 1, "medium": 2}
        probes.sort(key=lambda p: priority_order.get(p.priority, 99))

        return AuditPlan(
            document_title=document_title,
            parties=parties,
            detected_sections=detected_sections,
            probes=probes,
            # The fallback above audits some topics anyway, so they are not absent
            absent_topics=[] if fallback_used else absent_topics,
        )

