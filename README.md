# 🛡️ Enterprise Auditor 2.0

> **Contract, offer letter and job description auditing** powered by Multi-Agent Courtroom Debate, Hybrid Retrieval (BM25 + Vector), Visual Layout Scanning, 100-Point Safety Scoring, and Executive Memo Generation.

[![Render Deploy](https://render.com/images/deploy-to-render-button.svg)](https://render.com)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688.svg)](https://fastapi.tiangolo.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

## 🌟 Key Capabilities

0. **🎓 Offer Letters & Job Descriptions (for students)**
   - Recognises offer / appointment letters and job descriptions / placement notices, and reads them for the candidate.
   - **Key Facts** panel: company, role, CTC (fixed vs variable), stipend, probation, joining date, location, hours, eligibility, selection process, deadline, bond, notice period and benefits, each with its exact quote.
   - Flags bonds and penalties, mostly-variable pay, one-sided notice periods, open-ended joining dates and other red flags. Job descriptions are not given a safety score, since they bind no one.

1. **📄 Visual Page & Layout Scanner**
   - Extracts structured pricing/SLA tables using `pdfplumber`.
   - Analyzes execution signature blocks for missing or unilateral signatures using `PyMuPDF`.

2. **🔍 Hybrid Retrieval Engine**
   - Combines BM25 lexical keyword search with vector embeddings from a local model (`nomic-embed-text`) in ChromaDB.
   - Reciprocal Rank Fusion (RRF), then a cross-encoder reranker that runs on the CPU, fused with the embedding order.
   - Section-aware chunks that keep their heading and page, whatever way the headings are written.
   - Cross-references ("subject to Clause 4.3"), split sections and defined terms are followed and added.
   - Measured, not assumed: `qa/eval/hard_search.py` scores each stage on questions that avoid the contract's words.

3. **⚖️ AI Courtroom Multi-Agent Debate**
   - **Auditor Agent (local Qwen3-4B, fine-tuned)**: Probes the contract for hidden risks, asymmetries, and non-standard terms.
   - **Quote Grounding Check (code, not an LLM)**: Every quoted piece of evidence must appear verbatim in the retrieved contract text; paraphrased or invented quotes are discarded and the chunk ID / page are corrected to where the text really is.
   - **Skeptic Verifier (local Llama-3.2-3B, fine-tuned; a different family from the Auditor)**: Adversarially challenges findings against the cited text.
   - **Rule Checks (code, not an LLM)**: After the Skeptic, code checks for a limit word ("sole", "exclusive", "cannot") the quotes do not contain, and for an "either party" clause described as one-sided, for a risk filed as a protection, and for figures or actions the contract does not contain. Any of these sends the finding back to the Auditor, and an invented figure is removed before the report is written. An inflated "critical" on an ordinary term, such as 1% late interest, is lowered. Each verdict records which model produced it (`verifier_model`). If the verifier fails, the finding is marked `UNVERIFIED` and dropped — never silently accepted.
   - **Stopping Rules**: Automatic convergence or structured rebuttal when claims are ambiguous.

4. **🎯 3 Plain-English Risk Categories**
   - 🚨 **Deal-Breakers**: Fatal liabilities, extreme unilateral termination, unreasonable indemnities.
   - ⚠️ **Watch Out**: Auto-renewal traps, hidden data retention, vague SLA penalties.
   - 🛡️ **Protections**: Vendor warranties, subcontractor accountability, clear audit rights.

5. **📊 100-Point Mathematical Health Score**
   - Weighted safety rating dynamically computed from verified risks and missing protections.

6. **🗺️ Interactive Grounded Knowledge Graph**
   - Visual entity mapping connecting parties, key obligations, liability caps, and risk nodes.

7. **📝 Executive Audit Memo**
   - Generates downloadable board-ready Markdown memos with redline negotiation suggestions.

---

## 🧠 Local AI (no OpenAI or Gemini)

Every AI step runs on a local model server, [Ollama](https://ollama.com), so no contract text
is sent to an outside AI service and there is no per-audit API bill.

| Role | Default model | Setting |
|---|---|---|
| Auditor (writes findings) | `contract-auditor` = Qwen3-4B-Instruct-2507, fine-tuned, 12K context | `LLM_MODEL` |
| Skeptic (checks findings) | `contract-skeptic` = Llama-3.2-3B-Instruct (Meta), fine-tuned, 8K context | `LLM_VERIFIER_MODEL` |
| Embeddings | `nomic-embed-text` | `LLM_EMBED_MODEL` |

1. Install Ollama and start it.
2. Create the models (pulls any missing base model, then sets a 12K-token context, since
   Ollama's default 4K is smaller than one audit prompt and is cut off silently):
   ```bash
   python scripts/setup_local_models.py
   ```
3. `GET /api/health` reports whether the model server answers and which models are missing.

The first audit of a long contract also downloads the reranker (80 MB, from Hugging Face) into
`data/indexes/reranker`; after that nothing is fetched.

Both models fit a 6 GB laptop GPU. Small local models are slower and less accurate than
hosted ones: expect an audit to take several minutes, and check results with the QA set in `qa/`.

## 🚀 Deploying

Render's free plan has no GPU and 512 MB of memory, so it cannot run the models.

* **Simplest:** run the whole app on the machine that runs Ollama and share it through a
  Cloudflare tunnel with `scripts/start_public.ps1`. No Render needed.
* **Render + your laptop as the model server:** on the laptop, with Ollama running and
  [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) installed:
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts/serve_models.ps1
  ```
  It starts `scripts/model_gateway.py` in front of Ollama and a Cloudflare tunnel, and
  prints `LLM_BASE_URL` and `LLM_API_KEY` to set on Render. Ollama has no login of its own;
  the gateway checks the key and only passes the app's models and the chat and embedding
  endpoints. The quick tunnel's address changes each time it starts, and audits fail
  whenever the laptop is off or asleep.

---

## 💻 Local Development Setup

### 1. Clone the Repository
```bash
git clone https://github.com/THEsoham/enterprise-auditor-2.0.git
cd enterprise-auditor-2.0
```

### 2. Set Up Virtual Environment
The virtual environment is platform-specific: a `.venv` created on Windows will not run on Linux/macOS (and vice versa). Create a fresh one on each machine.

```bash
# Windows
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure Environment Variables and Local Models
Copy `.env.example` to `.env` (the defaults work with Ollama on the same machine), then
create the local models:
```bash
cp .env.example .env
python scripts/setup_local_models.py
```

### 5. Run the Application
```bash
python run.py
```
Open your browser at:
* **Web Application:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
* **Interactive API Documentation (Swagger):** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

---

## 🧪 Running Tests & CLI Scripts

* **Run Test Suite:**
  ```bash
  pytest
  ```

* **Evaluate audit quality** on the labelled QA contracts (needs the models running):
  ```bash
  python qa/eval/run_eval.py --run --repeat 5 --label my-change   # 5 runs of each contract
  python qa/eval/run_eval.py --retrieval                          # search ranks only, no LLM answers
  python qa/eval/hard_search.py                                   # which search stages earn their place
  python qa/eval/run_eval.py --run --repeat 5 --label after --compare my-change   # is the change real?
  ```
  Besides recall and precision it reports where the right clauses ranked in search and whether
  the reranker moved them, why each missed risk was missed (never searched for, search missed it,
  the Auditor said nothing, the Skeptic dropped it), time and tokens by stage and by model, the
  spread over repeats, a permutation test for "is this difference real", and the git commit,
  settings and model digests behind every result. See the docstring of `qa/eval/run_eval.py`.

* **Fine-tune the local models:** see [training/README.md](training/README.md).

* **Run Audit Pipeline via CLI:**
  ```bash
  python scripts/run_audit.py
  ```

---

## 📁 Repository Structure

```
enterprise-auditor/
├── app/
│   ├── auditing/           # Audit planner, finding generator, missing clauses
│   ├── chunking/           # Section-aware semantic chunking
│   ├── debate/             # LangGraph multi-agent courtroom debate engine
│   ├── graph/              # NetworkX knowledge graph synthesis
│   ├── ingestion/          # PDF loaders, table extractor, signature analyzer
│   ├── pipeline/           # Unified AuditPipeline execution engine
│   ├── reports/            # JSON and Markdown memo report builders
│   ├── retrieval/          # BM25, Chroma vector store, batched embeddings
│   ├── scoring/            # 3-bucket risk scorer & 100-pt health score
│   ├── verification/       # Adversarial Skeptic Verifier
│   └── main.py             # FastAPI REST endpoints and static file mounts
├── data/
│   ├── documents/          # Uploaded contract PDFs
│   ├── indexes/            # Local Chroma vector databases
│   └── reports/            # Generated audit JSON reports & memos
├── demo/                   # Demo contract for live presentations
├── docs/                   # How the pipeline works, step by step; learning guide
├── frontend/               # Single-page web dashboard (HTML, CSS, JS)
├── models/                 # LoRA adapters of the fine-tuned Auditor and Skeptic
├── qa/                     # Contracts with known answers (one built to break the pipeline) and scoring
├── scripts/                # CLI audit, local model setup, model gateway, public tunnel
├── tests/                  # Pytest automated test suite
├── training/               # Fine-tuning data, scripts and results
├── .env.example            # Sanitized environment template
├── .gitignore              # Production gitignore rules
├── render.yaml             # Render cloud deployment blueprint
├── requirements.txt        # Production dependencies
└── run.py                  # Server entrypoint with dynamic port binding
```

---

## 🔒 Security & Privacy

* Contract text is processed only by the local model server set in `LLM_BASE_URL`. If that server is reached through a tunnel, protect the tunnel with an access check: Ollama has no login of its own.
* On hosts without a persistent disk, such as Render's free plan, uploads and reports are lost on restart or redeploy.
* API keys and secrets are never committed to version control (`.env` is excluded in `.gitignore`).
* Embeddings and index files are stored in local storage and excluded from public git history.

---

## 📄 License

Distributed under the MIT License. See `LICENSE` for details.
