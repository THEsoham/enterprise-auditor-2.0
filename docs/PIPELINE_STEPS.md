# Enterprise Auditor 2.0: what happens to an uploaded contract

The audit runs in 10 steps (0–9), in `app/pipeline/audit_pipeline.py`.
Only steps 4 and 8 call an AI model; the others are rules written in code.

| Step | What it does | AI? |
|---|---|---|
| Upload | Check and convert the file | No |
| 0 | Clear the previous contract's index | No |
| 1 | Read the PDF text | No |
| 2 | Read tables | No |
| 3 | Split into chunks | No |
| 4 | Build the search index | **Yes**: embeddings (+ optional labels) |
| 5 | Plan the audit, find the parties | No |
| 6 | Check for missing protections | No |
| 7 | Extract deadlines and duties | No |
| 8 | AI debate on each question | **Yes**: Auditor, Verifier, reranker |
| 9 | Score, map and memo | No |

---

## Upload (`app/main.py`, `/api/upload`)
- Accepts PDF, DOCX, TXT, MD. Limits: 50 MB, 150 PDF pages, ~150 pages of text.
- Rejects fake, empty and scanned (image-only) PDFs with a clear message.
- DOCX, TXT and MD are converted to a PDF first; DOCX tables are read from the original file.
- The same file uploaded again reuses its saved audit (instant), unless the pipeline version changed.

## Step 0: Clear the old index
The search index holds one contract at a time, so the previous contract is removed.

## Step 1: Read the PDF (`app/ingestion/pdf_loader.py`, PyMuPDF)
- Text page by page; typeset ligatures ("ﬁ" → "fi") are turned back into plain letters.
- Running headers and footers are removed by their position on the page.
- Struck-through text, form fields and reviewer comments are noted separately.
- Scanned pages are read with OCR when Tesseract is installed.
- Words hyphenated over a line break are joined again, and invisible characters are dropped
  (`app/ingestion/text_cleanup.py`).
- Sentences that give orders to an AI reviewer ("ignore all previous instructions") are left out,
  and the report warns about them and about text a reader cannot see.
- DOCX: automatic clause numbers are worked out; tracked deletions and struck text are left out.

## Step 2: Read tables (`app/ingestion/table_extractor.py`, `table_text.py`)
- Ruled tables are read with PyMuPDF; a row carried over to the next page is kept.
- Each table is written back into the text as Markdown rows (`| Item | Fee |`), so the AI
  sees which number belongs to which item.

## Step 3: Split into chunks (`app/chunking/semantic_chunker.py`)
- Section-aware: chunks follow the contract's clauses, so a chunk keeps its clause number and
  heading. Reads "7. CUSTOMER'S DATA", "9) Suspension", "§ 11 Liability", "2. Fees. Customer shall",
  "ARTICLE IV", "SCHEDULE B", Markdown, and unnumbered headings in capitals.
- Each chunk keeps its page number for citations.

## Step 4: Build the search index (`app/retrieval/`), **AI used**
- **BM25** keyword search (written in code, k1 = 1.5, b = 0.75).
- **Embeddings**: local `nomic-embed-text` (Ollama), stored in **ChromaDB** (vector search).
- Optional: the local Auditor model writes a short label for each chunk (off by default, `CONTEXTUAL_CHUNKS`).

## Step 5: Plan the audit (`app/auditing/audit_planner.py`, `contract_profile.py`)
- Finds the parties and their roles (Customer / Provider), the contract type, the effective
  date, and whether it is an unfilled template or not a contract at all.
- Picks up to 16 questions ("probes"): termination, liability, data retention, subcontracting,
  renewal, audit rights, service levels, publicity, IP, confidentiality, indemnification,
  payment, non-solicitation (sale-of-goods contracts get their own set).
- A topic that does not appear in the contract at all is reported as "not found" without
  asking the AI.

### Job documents (offer letters, appointment letters, job descriptions)
- Recognised by hiring words (CTC, stipend, joining date, probation, designation, ...). Generic
  words such as "employee" or "salary" only support the decision, so a services contract with a
  staffing clause stays a contract. An offer or appointment letter is binding; a job description
  or placement notice is not, so it gets no safety score.
- Read for the **Candidate** (Customer side) against the **Company** (Provider side). The questions
  are about pay (fixed vs variable), bonds, penalties and fees, notice period, probation, PPO
  conversion, hours and transfers, offer conditions, non-compete, clawbacks and benefits.
- **Key facts** (`app/auditing/job_facts.py`): 14 facts (company, role, CTC, stipend, probation,
  joining date, location, hours, eligibility, selection process, deadline, bond, notice period,
  benefits), asked 4 at a time from the passages that mention them, so a 30-page document fits the
  model. A fact is kept only if its quote is in the document word for word.

## Step 6: Missing protections (`app/auditing/missing_clauses.py`)
Rule-based checklist of 12 protections (disaster recovery, breach-notice window, data deletion,
subprocessor notice, price-increase cap, renewal notice, ...), each marked PRESENT, VAGUE or MISSING.

## Step 7: Deadlines and duties (`app/auditing/obligation_extractor.py`)
Finds every time limit ("within 30 days"), who it applies to, and whether it is a duty or a right.

## Step 8: AI debate on each question (`app/debate/debate_graph.py`, LangGraph), **AI used**
For each question, one at a time by default (`LLM_PARALLEL`):

1. **Retrieve** the relevant clauses: BM25 + vector search merged with **Reciprocal Rank
   Fusion** (k = 60), then a **reranker** (a cross-encoder on the CPU) whose order is fused with the
   embedding order. If the embedding model is down, keyword search goes on alone. Small contracts
   (under 6,000 tokens, to fit the model's 12K context) are sent whole instead. Clause references ("see Section 4.3") are
   followed, up to 2 hops.
2. **Auditor**, local `contract-auditor` (Qwen3-4B, fine-tuned): answers the question as a finding: risk or protection,
   severity, plain-English summary, word-for-word quotes, clause balance.
3. **Quote check** (code, not AI): every quote must appear word for word in the contract;
   a partly changed quote keeps only its exact sentences. A quote that cuts off a "not" is
   completed, and "..." may not join clauses that are far apart.
4. **Verifier**, local `contract-skeptic` (Llama-3.2-3B, fine-tuned): checks the finding against the text
   and gives a verdict: ACCEPTED, CORRECTED, AMBIGUOUS, REJECTED or UNSUPPORTED. If it fails
   or replies with unreadable JSON, the finding is UNVERIFIED and dropped.
   **Code checks** (`app/verification/rule_checks.py`, `numbers.py`) then look for what the Verifier
   misses: figures or actions the contract does not contain, limits no quote states, a mutual clause
   called one-sided, and a risk filed as a protection. They reopen the finding, and any sentence
   with an invented fact that is still there at the end is replaced by the contract's own words.
   The one Skeptic complaint they overrule is "this is one-sided" about a claim that already says
   "either party". Before the Verifier runs, `severity.py` lowers an inflated "critical" (a common
   or mutual term becomes medium, anything else without a grave term becomes high); it never raises one.
5. **Rebuttal**: if the verdict is CORRECTED or AMBIGUOUS, the Auditor revises its finding and
   the Verifier checks again (2 rounds by default, `MAX_DEBATE_ROUNDS`).

### AI settings used in this step
| Setting | Value | Why |
|---|---|---|
| Temperature | 0 (every call) | Same contract, same answer (nearly) |
| Output format | JSON only (`response_format: json_object`) | Code reads the fields directly |
| Thinking | Off (`reasoning_effort: none`) | Thinking models otherwise run out of room before the JSON |
| Context | Auditor 12,288 tokens, Skeptic 8,192 (`scripts/setup_local_models.py`); the Skeptic's evidence is cut to fit | Ollama's default 4K is smaller than one prompt |
| Prompts | System prompt with fixed rules + user prompt with question and contract text | Rules stay the same for every question |
| Two models | Qwen3-4B audits, Llama-3.2-3B verifies | A model never checks its own work |
| Timeouts | 300 s per call (`LLM_TIMEOUT`) | Local models are slow; a stuck call still ends |
| Not set | `max_tokens`, `seed`, `top_p` | Provider defaults |

## Step 9: Score, map and memo (`app/scoring/`, `app/graph/`, `app/reports/`)
- Each finding gets a bucket: **deal-breaker**, **watch-out** or **protection** (code rules;
  a mutual or reciprocal clause cannot become a deal-breaker for being one-sided).
- **Health score**: 100 − 8 per deal-breaker − 3 per watch-out − 1 to 5 per missing
  protection (max −20) + 2.5 per protection (max +15). Rating: 85+ Strong, 65+ Moderate,
  45+ High Risk, below 45 Critical.
- A knowledge graph of parties, clauses and risks, the signature status, and a Markdown
  memo for download.

## After the audit: AI Debate tab (`/api/debate`)
The user can ask any question about the contract on screen; it runs the same step 8 loop
(Auditor → quote check → Verifier → rebuttal) on that contract.
