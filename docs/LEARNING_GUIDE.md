# Learning guide: what was built, and how to do it yourself

This guide walks through the three pieces of work added to Enterprise Auditor 2.0, in the
order you would build them in a new project:

1. **Measure** the LLM pipeline (evaluation and tracing).
2. **Fine-tune** two small local models for the two jobs: writing findings, and checking them.
3. **Host** those models from a laptop, so a deployed app can use them.

Each part explains the idea first, then where it lives in this repo, then a small version you
can copy into a dummy project. The last section is a step-by-step exercise plan.

---

## Part 0: the app in one paragraph

You upload a contract PDF. The app splits it into chunks and indexes them two ways: keyword
search (BM25) and meaning search (embeddings in Chroma). For each of about 12 audit questions
("Is liability capped?"), it finds the relevant clauses and asks the **Auditor** model for a
finding. A deterministic grounding check confirms the quotes really appear in the contract.
Then the **Skeptic** model checks the finding against the evidence. If the Skeptic objects,
the Auditor gets a chance to revise (a "debate"). The surviving findings become the report.

```
PDF -> chunks -> index -> for each question: retrieve -> Auditor -> grounding check -> Skeptic -> (revise) -> report
```

The two models run in **Ollama** on the laptop's GPU. Ollama speaks the same HTTP API as
OpenAI, so the app uses the `openai` Python package as a client, pointed at
`http://localhost:11434/v1`.

---

## Part 1: measuring the pipeline

### Why

"The audit missed the indemnity risk" tells you nothing about the fix. It could be that:

- search never found the clause (a retrieval problem);
- the Auditor saw it and said nothing (a prompt or model problem);
- the Auditor found it and the Skeptic wrongly dropped it (a verifier problem).

Each has a different fix. So the rule was: **measure first, and change no behaviour while
measuring.**

### The core idea: a trace

While an audit runs, every interesting step appends a small event to a list:

```python
{"kind": "retrieval", "probe": "liability_cap", "fused": [...ids...], "reranked": [...], "seconds": 0.4}
{"kind": "llm_call", "purpose": "auditor", "model": "contract-auditor", "prompt_tokens": 3500, "completion_tokens": 210, "seconds": 9.1}
{"kind": "skeptic_verdict", "probe": "liability_cap", "verdict": "REJECTED"}
```

The list is saved in the report under `report["diagnostics"]`. Every question from the
evaluation brief is then answered by reading this list afterwards. No extra model calls and
no change to the pipeline are needed.

In this repo, [app/diagnostics.py](../app/diagnostics.py) holds the trace:

| Function | What it does |
|---|---|
| `start_trace()` / `stop_trace()` | Begin and end recording for one audit |
| `record(kind, **data)` | Append one event; does nothing when no trace is active, so normal use costs nothing |
| `timed("stage")` | A `with` block that records how long a pipeline stage took |
| `purpose("auditor")` | Labels every LLM call inside the block, so tokens can be split by caller |
| `set_probe(id)` | Tags events with the audit question they belong to (thread-local, because probes run in threads) |
| `run_info()` | Git commit, settings, model digests from Ollama, package versions: the "which version produced this" record |

The pipeline code got a few one-line `record(...)` calls and `with timed(...)` blocks.
Nothing it returns or decides was changed.

> **Security lesson:** the trace contains settings and timings. The API strips
> `diagnostics` before sending a report to the browser (`_public()` in
> [app/main.py](../app/main.py)), and the provenance record never includes the server URL or
> API key.

### Turning the trace into answers

[qa/eval/trace_metrics.py](../qa/eval/trace_metrics.py) reads the events and computes the
answers. [qa/eval/run_eval.py](../qa/eval/run_eval.py) prints them.

| Question | Metric | How it is computed |
|---|---|---|
| Did retrieval find the right clauses, and how far down? | **rank**, **recall@k**, **MRR** | For each question, find the position of the first chunk whose section matches the labelled ("gold") answer. recall@3 = share of questions whose gold chunk was in the top 3. MRR = average of 1/rank |
| Is the reranker helping? | rank before vs after reranking | Count questions where the gold chunk moved up (helped), down (hurt), or stayed |
| Missed risk: retrieval or model? | **miss reason** | For each labelled risk the report missed, walk the trace: never asked, gold clause not retrieved, Auditor said "no issue", Skeptic dropped it, or found but filed under the wrong area |
| Which stage eats the time? | seconds per stage, share of total | From the `timed` events |
| Tokens per audit and per model | token totals by model and caller | From the `llm_call` events (Ollama returns token usage) |
| Variance over 5 runs | mean, stdev, min-max per metric | Run the same contract N times, then compute the spread |
| Which settings produced this? | provenance | `run_info()` is saved with every result |
| Is a difference real or noise? | **permutation test** p-value, **bootstrap** 95 % CI | See below |
| How often does the Skeptic drop findings? | drop rate | Dropped findings divided by proposed findings |

#### recall@k and MRR, by hand

Three questions, with the gold chunk at ranks 1, 4 and "not found":

- recall@1 = 1/3, recall@3 = 1/3, recall@5 = 2/3
- MRR = (1/1 + 1/4 + 0) / 3 = 0.42

#### The permutation test, in plain words

Run A (old setup) and run B (new setup) were each repeated 5 times. B's average recall is 3
points higher. Is that the change, or just luck?

1. Pool all 10 scores.
2. Shuffle them at random into two groups of 5. If the change did nothing, the labels "A" and
   "B" are meaningless, so any split is as likely as the real one.
3. Record the difference between the two groups' means. Repeat 10,000 times.
4. The p-value is the share of shuffles whose difference is at least as large as the real
   one. If p is about 0.4, a 3-point gap is common by chance: it is noise. If p is below
   0.05, chance rarely produces it.

Shuffling happens **within each document** (a "stratified" test), because some contracts are
simply harder than others. This takes about 20 lines of standard-library Python; see
`permutation_test` in `trace_metrics.py`. The bootstrap CI works the same way: resample the
runs with replacement many times and take the 2.5th and 97.5th percentiles of the difference.

### Do it in a dummy project

Build a tiny RAG app: 10 text files, a keyword search, one LLM call. Then add:

```python
# trace.py: a minimal version of app/diagnostics.py
import contextlib, time
EVENTS = None
def start(): global EVENTS; EVENTS = []
def record(kind, **data):
    if EVENTS is not None: EVENTS.append({"kind": kind, **data})
@contextlib.contextmanager
def timed(stage):
    t = time.perf_counter()
    try: yield
    finally: record("stage", stage=stage, seconds=time.perf_counter() - t)
```

1. Label 20 questions with the file that holds the answer (your "ground truth").
2. In search, `record("retrieval", question=q, ranked=[ids])`. In the LLM call,
   `record("llm_call", tokens=usage.total_tokens)`.
3. Write `recall_at_k(events, gold, k)` and `mrr(events, gold)`.
4. Run everything 5 times, and print the mean and stdev of each metric.
5. Make one change (say, a better chunk size), run 5 more times, and write the permutation
   test to see whether the change is real.

---

## Part 2: fine-tuning two local models

### Why fine-tune

The original OpenAI key expired, so all AI had to run locally. Small local models (3-4 B
parameters) follow long, strict instructions badly out of the box. The baseline measurements
showed it:

- The original Skeptic picked the right verdict only 38 % of the time on the held-out test.
- The original Auditor never answered "no issue" correctly (0 of its no-issue cases).

Fine-tuning teaches a small model one narrow job: this output format, these judgement calls.

### Why these two models (and not two Qwens)

- **Auditor: Qwen3-4B-Instruct-2507.** The strongest 4 B instruction model at the time. It
  fits a 6 GB GPU at 4-bit, handles the 3-6K-token prompts, and is good at JSON.
- **Skeptic: Phi-3.5-mini-instruct (Microsoft).** The first experiment used Qwen2.5-3B, but
  a checker from the same family as the writer may share its blind spots: same training data,
  same habits. A different family makes the second opinion more independent. Phi-3.5-mini
  (3.8 B) still fits.

### Step 1: training data from scenarios

There was no labelled dataset, so one was generated. [training/scenarios.py](../training/scenarios.py)
holds about 75 hand-written clause scenarios (a liability cap, an auto-renewal, a non-compete,
and so on), each with blanks ("slots") for party names, numbers and days, plus the correct
answer. [training/build_dataset.py](../training/build_dataset.py) fills the blanks many ways,
adds filler clauses, and renders each example **through the app's real prompt functions**.
The model therefore trains on exactly the prompts it will see in the app.

For the Skeptic, each correct finding is also copied with **one planted flaw**: parties
swapped, an invented limit, wrong severity, wrong page, an off-topic quote, or a claim the
contract contradicts. The label says which verdict the flaw deserves. This teaches the
Skeptic to catch specific mistakes instead of rejecting everything.

> **The most important rule:** 16 scenarios are marked `holdout`. Their examples appear only
> in the test set, never in training. Without this, the test only measures memorisation.

A second check: every quote in every target answer was confirmed to appear verbatim in its
prompt. Training on invented quotes would teach the model to invent quotes.

### Step 2: QLoRA training

A 4 B model in 16-bit takes 8 GB just to hold, and a laptop GPU has 6 GB. **QLoRA** solves this:

- **Q (quantized):** load the frozen base model in 4-bit (about 2.5 GB).
- **LoRA:** do not change the base weights. Next to each big weight matrix W, add two small
  matrices B (d×16) and A (16×d), and train only those. The layer computes
  `W·x + (alpha/r)·B·A·x`. That is about 30 M trainable numbers instead of 4 billion.

[training/train_lora.py](../training/train_lora.py) is a plain PyTorch loop, kept short so it
can be read. Three memory tricks:

1. **Gradient checkpointing:** do not keep every layer's activations for the backward pass;
   recompute them. This trades about 30 % speed for a lot of memory.
2. **Loss on the answer only:** the prompt tokens get label -100 (ignored), so the model
   learns to answer, not to repeat contracts.
3. **Output layer on the answer tokens only:** Qwen's vocabulary is 151K words. Logits for
   a 5K-token prompt would be 5000 × 151000 numbers (about 3 GB). Only the 200 or so answer
   positions need them.

Settings: r=16, alpha=32, learning rate 2e-4 with 10 % warm-up then cosine decay, 8 examples
per optimizer step, 1 epoch.

**torch.compile** was tried as well; the measured effect is in
[training/README.md](../training/README.md#torchcompile).

### Step 3: from adapter to something Ollama can run

- **Merge** ([merge_lora.py](../training/merge_lora.py)): compute `W + (alpha/r)·B·A` once and
  save full weights. This step is needed because Ollama no longer loads LoRA adapters.
- **Convert to GGUF** (llama.cpp's `convert_hf_to_gguf.py`). GGUF is the single-file format
  llama.cpp and Ollama run.
- **Quantize to Q4_K_M** (`llama-quantize`): about 4.8 bits per weight. The 8 GB f16 file
  becomes 2.5 GB with little quality loss.
- **Import:** a `Modelfile` with `FROM ./model.gguf`, the context size, temperature 0 and the
  stop tokens. Stop tokens differ per family: Qwen ends a turn with `<|im_end|>`, Phi with
  `<|end|>`.

### Step 4: evaluate the models, not just the loss

A low training loss only shows the model learned the training set. The real test is
[training/eval_models.py](../training/eval_models.py) on the held-out examples, through
Ollama, exactly as the app calls the model, comparing old and new:

- **Generator:** valid JSON, right status, right type and severity, quotes verbatim, right
  chunk IDs.
- **Skeptic:** right verdict, and **flaw accepted**: how often a flawed finding is waved
  through. That error matters most, because it puts a wrong finding in front of a lawyer.

A model replaces the old one only if it scores better. The results are in
[training/README.md](../training/README.md#results).

### Do it in a dummy project

Pick a narrow JSON task. For example: "read a short product review, output
`{"sentiment": ..., "complaint": ..., "quote": "<verbatim sentence>"}`".

1. Write 30 templates with slots, and generate 500 examples. Hold out 5 templates for testing.
2. Measure a base model (e.g. `qwen2.5:1.5b` in Ollama) on the test set first: that is your baseline.
3. Train with `train_lora.py` (it works unchanged on any chat model), with `--limit 50` first
   as a smoke test.
4. Merge, convert, quantize, import; then score again. Did JSON validity and accuracy go up?
   Did the model start inventing quotes?

---

## Part 3: hosting the models from the laptop

The deployed app (Render, free tier) has no GPU. The models stay on the laptop and are reached
over the internet:

```
Render app --HTTPS + key--> Cloudflare tunnel --> model_gateway.py (port 11500) --> Ollama (11434)
```

- **Cloudflare quick tunnel** (`cloudflared tunnel --url ...`) gives the laptop a public HTTPS
  address without opening router ports.
- **Ollama has no login.** Exposing it directly would let anyone use (or delete) your models.
  [scripts/model_gateway.py](../scripts/model_gateway.py) is a small FastAPI proxy that:
  - requires `Authorization: Bearer <key>`, compared in constant time (`hmac.compare_digest`);
  - allows only the chat, embeddings and model-list endpoints (no pull, delete or create);
  - allows only the app's three models;
  - streams replies through.
- [scripts/serve_models.ps1](../scripts/serve_models.ps1) starts both, creates the key once,
  and prints the two values to paste into Render.

---

## Exercise plan for a dummy project

| Day | Do | You learn |
|---|---|---|
| 1 | Tiny RAG app: 10 docs, BM25, one Ollama call that returns JSON | The pipeline shape |
| 2 | Add the trace; label 20 questions; compute recall@k, MRR, tokens, stage times | Measuring without changing behaviour |
| 3 | Repeat runs 5 times; spread; permutation test between two chunk sizes | Noise versus a real difference |
| 4 | Generate a template dataset with a holdout split; baseline a small model | Honest evaluation data |
| 5 | WSL setup; QLoRA smoke run (`--limit 20`); full run | Training on a small GPU |
| 6 | Merge, GGUF, quantize, Ollama import; score against the baseline | Shipping a fine-tune |
| 7 | Gateway + tunnel; call it from another machine with the key | Hosting safely |

## Glossary

- **Chunk:** a piece of the document (a clause or a few paragraphs) that search returns.
- **BM25:** classic keyword search ranking.
- **Embedding:** a list of numbers that represents a text's meaning; similar texts get nearby vectors.
- **RRF (reciprocal rank fusion):** merges two ranked lists by summing 1/(60 + rank) for each item.
- **Reranker:** a second, slower model that reorders the top search results.
- **Gold:** the labelled correct answer used for scoring.
- **Probe:** one audit question in this app (e.g. "liability cap").
- **LoRA / QLoRA:** training small add-on matrices instead of the whole model / doing that on a 4-bit base.
- **GGUF / Q4_K_M:** llama.cpp's model file format / a 4-bit quantization type in it.
- **p-value:** how often chance alone gives a difference at least this big.
