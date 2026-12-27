# Fine-tuning the two local models

The app uses two local models through Ollama:

| Role | Ollama name | Base model | Why this one |
|---|---|---|---|
| Auditor (generator) | `contract-auditor` | Qwen3-4B-Instruct-2507 | The strongest instruction model that fits fully on a 6 GB GPU at 4-bit, with a long enough context (the Auditor's prompts are 3-6K tokens) and reliable JSON output |
| Skeptic (verifier) | `contract-skeptic` | Llama-3.2-3B-Instruct (Meta) | A different family from the Auditor, trained on different data, so the two are less likely to share the same blind spots; small enough to sit next to the Auditor in memory. Of the fine-tuned Skeptics on the v3 test set it lets the fewest flaws through and is the fastest (see [v3](#v3-data-and-loss-changes-and-rule-checks-in-code)) |

Earlier Skeptics were compared and dropped (see [Results](#results)): Qwen2.5-3B-Instruct
(`contract-skeptic-qwen`) and Phi-3.5-mini-instruct v1-v3 (`contract-skeptic`). Their scores stay in
`training/results/`; `run_training.sh skeptic-qwen` or `skeptic` trains them again.

Both are trained with **QLoRA**: the base model is loaded in 4-bit, and small LoRA adapters
(about 30 M trainable parameters, about 1 % of the model) are trained on top. The adapters are in
git under `models/<name>-lora/`. The 4-bit GGUF files Ollama runs (2-2.5 GB each) are not:
each machine builds them, or copies them from one that has.

## What you need

- An NVIDIA GPU with 6 GB or more (tested on an RTX 4050 laptop, 6 GB) and a recent driver.
- Linux, or WSL 2 on Windows. On Windows itself, Smart App Control blocks PyTorch's DLLs
  (`shm.dll`, error 4551), and turning Smart App Control off cannot be undone without a reinstall.
- About 40 GB of free disk space (base models, merged weights while converting, GGUF files).

## One-time setup (WSL Ubuntu)

```bash
# Python environment with CUDA PyTorch, in ~/ea-train
curl -LsSf https://astral.sh/uv/install.sh | sh
mkdir -p ~/ea-train && cd ~/ea-train
uv venv --python 3.12 .venv && source .venv/bin/activate
UV_HTTP_TIMEOUT=900 uv pip install torch --index-url https://download.pytorch.org/whl/cu128
uv pip install transformers peft bitsandbytes accelerate safetensors sentencepiece gguf ziglang cmake ninja

# Triton (the GPU kernel compiler PyTorch uses) needs a C compiler. With no gcc and no sudo,
# the zig compiler from pip works:
mkdir -p bin
printf '#!/bin/sh\nexec %s -m ziglang cc "$@"\n'  "$PWD/.venv/bin/python" > bin/cc
printf '#!/bin/sh\nexec %s -m ziglang c++ "$@"\n' "$PWD/.venv/bin/python" > bin/c++
chmod +x bin/cc bin/c++

# llama.cpp: the converter to GGUF, and llama-quantize to shrink it to 4-bit
git clone --depth 1 https://github.com/ggml-org/llama.cpp
cd llama.cpp
CC=~/ea-train/bin/cc CXX=~/ea-train/bin/c++ cmake -B build -G Ninja -DGGML_CUDA=OFF -DLLAMA_CURL=OFF
cmake --build build --target llama-quantize
```

If you have `sudo apt install build-essential cmake`, skip the zig wrappers and use gcc.

Check the GPU is visible: `python -c "import torch; print(torch.cuda.is_available())"`.

## The pipeline

```
scenarios.py ──build_dataset.py──> data/*.jsonl ──train_lora.py──> LoRA adapter
     ──merge_lora.py──> merged weights ──convert_hf_to_gguf.py──> f16 GGUF
     ──llama-quantize──> Q4_K_M GGUF ──setup_local_models.py──> Ollama model
```

1. **Data** (`build_dataset.py`, Windows or WSL). It renders the clause scenarios in
   `scenarios.py` through the app's real prompt builders (`generate_prompt`, `revise_prompt`,
   `build_prompt`), so the training prompts are exactly what the models see in the app.
   - Generator: 640 train / 80 test. Each answer is a finding, `no_issue`, `not_found`, or a
     revision after the Skeptic's review.
   - Skeptic: 720 train / 100 test. Each is a correct finding, or a finding with one planted
     flaw: parties swapped, an invented limit, wrong severity, wrong page, an off-topic quote,
     or a claim the contract contradicts.
   - Test examples come only from the 16 scenarios marked `holdout`, which never appear in
     training.
2. **Train** (`train_lora.py`). 4-bit NF4 base, LoRA r=16 on every attention and MLP
   projection, one epoch, learning rate 2e-4 with warm-up and cosine decay, 8 examples per
   optimizer step. Two tricks keep 5K-token prompts inside 6 GB:
   - gradient checkpointing (keep one layer's activations at a time);
   - the output layer (150K-word vocabulary for Qwen) is applied only to the answer tokens.
     The loss is on the answer only, so the full prompt's logits are never needed.
3. **Merge** (`merge_lora.py`). Ollama no longer loads LoRA adapters, so the adapter is added
   into the base weights (`W += alpha/r · B·A`), one shard at a time, to stay inside WSL's RAM.
4. **Convert and quantize** with llama.cpp: f16 GGUF, then Q4_K_M (about 4.8 bits per weight).
5. **Load into Ollama** on Windows: `python scripts/setup_local_models.py`. It picks up
   `training/models/*.gguf`, and sets the 12K context, temperature 0 and the stop tokens.

Steps 2-4 for one model are a single command, run from the repo inside WSL:

```bash
bash training/run_training.sh generator      # Qwen3-4B Auditor   -> training/models/contract-auditor.gguf
bash training/run_training.sh skeptic        # Phi-3.5 Skeptic    -> training/models/contract-skeptic.gguf
bash training/run_training.sh skeptic-qwen   # Qwen2.5-3B Skeptic -> training/models/contract-skeptic-qwen.gguf
COMPILE=1 bash training/run_training.sh skeptic   # same, with torch.compile
SKIP_TRAIN=1 bash training/run_training.sh generator   # reuse a trained adapter: only merge, convert, quantize
```

Then score a model on the held-out test set (Windows, with the model in Ollama):

```bash
.venv/Scripts/python.exe training/eval_models.py --role generator --model contract-auditor
.venv/Scripts/python.exe training/eval_models.py --role skeptic --model contract-skeptic
```

Results go to `training/results/<role>-<model>.json`. The loss curve of each run is in
`training/results/<name>-train-log.jsonl`.

## Results

All scores are on held-out examples from the 16 `holdout` scenarios (never trained on), at
temperature 0, through Ollama. Result files are in `training/results/`.

### Auditor (80 examples)

| Model | Right status | Severity exact | Quotes verbatim | "No issue" cases right |
|---|---|---|---|---|
| Qwen3-4B-Instruct-2507, base | 51 % | 43 % | 89 % | 9 % |
| qwen3.5:4b, base (the app's model before fine-tuning) | 75 % | 64 % | 98 % | 0 % |
| **Qwen3-4B, fine-tuned (`contract-auditor-ft`)** | **85 %** | 67 % | 98 % | 64 % |

The fine-tune is a clear gain, mostly from learning when *not* to raise a finding.

### Skeptic

"Flaws waved through" is the failure that matters most: a wrong finding marked ACCEPTED reaches
the report unchallenged. A correct finding questioned only costs a revision round.

First test set (100 examples, verdict-first answers):

| Model | Right verdict | Flaws waved through | Correct findings rejected |
|---|---|---|---|
| qwen2.5:3b, base (the app's current Skeptic) | 38 % | 9 % | 19 % |
| Qwen2.5-3B, fine-tuned | 64 % | 17 % | 13 % |
| Phi-3.5-mini, fine-tuned v1 | 46 % | 0 % | 37 % (every correct finding) |

Phi v1 learned to object to everything: for a correct finding it invented a wrong page, chunk or
heading. The unmerged adapter in PyTorch did the same, so this was training, not conversion.

v2 changed the data (`build_dataset.py`): 45 % correct findings instead of 35 %, and a `checks`
object written *before* the verdict (cited vs. found location, then on-topic, parties, added
limit, severity, contradiction). Second test set (100 examples, with checks):

| Model | Right verdict | Flaws waved through | Correct findings rejected |
|---|---|---|---|
| Phi-3.5 v2, bf16 merge, Q4_K_M | 37 % | 33 % | 14 % |
| Phi-3.5 v2, f16 merge, Q4_K_M (first 50) | 54 % | 42 % | 0 % |
| Phi-3.5 v2, f16 merge, Q6_K (first 50) | 52 % | 44 % | 2 % |

v2 fixed the over-rejection but swung too far the other way: it catches wrong pages about half the
time, and rarely catches swapped parties, added limits, wrong severity or off-topic quotes. **It is
not used**: the app keeps its base Skeptic until a fine-tune beats 9 % flaws waved through.

What the v2 runs showed about the conversion:
- The LoRA change is only 0.2-0.5 % of a weight's size. Merging into bf16 (the base's own type)
  rounded away about half of it; `merge_lora.py` now writes f16, which keeps about 93 %. That
  raised correct findings accepted on the first 50 from 18/21 to 21/21.
- Q6_K scored the same as Q4_K_M and is 60 % slower, so quantization is not the bottleneck.
  `QUANT=Q6_K bash training/run_training.sh ...` selects another type.
- `ollama show` displays `TEMPLATE {{ .Prompt }}` for an imported GGUF, but Ollama 0.40 uses the
  chat template stored in the file: adding explicit templates changed no score.

#### v3: data and loss changes, and rule checks in code

On the sample contract, both base models (qwen3.5 Auditor, qwen2.5 Skeptic) described the
"either Party" renewal clause as binding only the Customer, and the Skeptic accepted all six
findings, three of them flawed. v3 changed:

- **No wrong-page flaws.** The app's grounding check (`app/verification/grounding.py`) fixes chunk
  and page before the Skeptic sees a finding, so the Skeptic never meets one. The Skeptic prompt
  now says so, and the `cited` / `found` / `location_ok` checks are gone.
- **A new flaw, `one_sided`:** a mutual clause ("either party", "each party") described as binding
  one party. Five mutual scenarios carry a hand-written `one_sided` claim (3 train, 2 holdout);
  they are drawn 3x as often. New checks `clause_binds`, `claim_binds`, `mutual_ok`.
- **Decision tokens weighted 4x** (`--decision-weight`, `DECISION_WEIGHT`): the checks and verdict
  are about a third of a Skeptic answer, and with equal weights the reasoning text dominated.
- The generator data is unchanged byte for byte, so the Auditor scores above stay comparable.

Third test set (100 examples, 51 flawed; the count of flaws waved through is what matters):

| Model | Right verdict | Flaws waved through | Correct findings rejected |
|---|---|---|---|
| qwen2.5:3b, base, v3 prompt | 25 % | 1 / 51 | 47 / 49 |
| llama3.1:8b, base, v3 prompt | 26 % | 0 / 51 | 49 / 49 |
| Phi-3.5 v3, fine-tuned | 48 % | 32 / 51 | 13 / 49 |
| Phi-3.5 v3 + rule checks | | 26 / 51 | 13 / 49 |
| Llama-3.2-3B, fine-tuned | 56 % | 28 / 51 | 9 / 49 |
| **Llama-3.2-3B + rule checks (the app's Skeptic)** | | **21 / 51** | **9 / 49** |

- The base models object to everything with the v3 prompt (with the old prompt, qwen2.5 accepted
  everything on the sample contract), so neither is usable as is.
- Phi-3.5 v3's verdict always follows its checks. The failure is earlier: for most flaws it marks
  every check as passed. It misses 7 of 10 off-topic quotes, which the fine-tuned Qwen2.5-3B
  Skeptic caught every time: Phi seems to learn this task less well than Qwen at this size.
- `app/verification/rule_checks.py` catches two flaws in code, after the Skeptic: a limit word in
  the claim ("sole", "exclusive", "cannot", ...) that no quote contains, and a mutual clause whose
  claim names one side only. It fires on 0 of the 354 correct findings in the train and test data,
  catches all 10 added limits, and turns ACCEPTED into CORRECTED (so the Auditor revises); it
  never drops a finding. ("only" is not checked: claims use it to describe, and it caused most
  false alarms.)

**Llama-3.2-3B** (`bash training/run_training.sh skeptic-llama`, same v3 data and 4x decision
weight) replaced Phi-3.5 as the app's Skeptic: fewer flaws through and fewer correct findings
blocked, and 3.9 s per check against Phi's 14.8 s. Training took 28 min (loss 0.41 to 0.016,
3.4 GB peak); the longest example is 2.4K Llama tokens, and Ollama gives it an 8K context
(grouped-query attention keeps that under 1 GB).

- What still gets through (28 flaws before the rule checks): 11 of 15 wrong severities, 7 of 10
  added limits (all caught by the rule checks), 5 of 7 swapped parties, all 4 one-sided claims,
  1 of 5 contradictions. It catches 9 of 10 off-topic quotes, which Phi mostly missed.
- The rule-check figure is worked out from the per-flaw counts: the added-limit rule reads only
  the finding and its quotes, and it caught all 10 test cases; the one-sided rule caught none of
  the 4 holdout ones.
- Hugging Face's downloader (Xet backend) stalled at 0 bytes on this connection, while plain
  `curl` ran at 1.5-2.7 MB/s. The files were fetched with `curl -C -` into
  `~/ea-train/hf/Llama-3.2-3B-Instruct/`; `run_training.sh skeptic-llama` uses that folder when
  it exists, and `merge_lora.py` accepts a local folder.

## torch.compile

`train_lora.py --compile` (or `COMPILE=1 bash training/run_training.sh ...`) compiles each
decoder layer with `torch.compile(dynamic=True)`. This is "regional compilation": the layer's
code is the same in every layer, so it compiles once, and `dynamic=True` avoids a recompile
for every new prompt length.

**Result on this setup (torch 2.11, transformers 5.27, bitsandbytes 0.51, RTX 4050): it does
not work, so the models were trained without it.** Measured on 32 Phi-3.5 examples:

| Mode | Result |
|---|---|
| Eager (default) | 584 tokens/s, 3.3 GB peak, 126 s for 4 steps |
| `--compile` | Fails at the first step: Dynamo cannot trace the Liger RMSNorm kernel that transformers loads from the Hugging Face hub (an `autograd.Function` inside gradient checkpointing) |
| `--compile` with hub kernels off (`USE_HUB_KERNELS=NO`, now automatic with `--compile`) | Fails in Inductor: `AssertionError: Node add_369 was invalid, but is output`, with dynamic shapes on or off |

The second failure comes from combining three things that each work alone: 4-bit
bitsandbytes layers, LoRA, and non-reentrant gradient checkpointing. Even if it compiled, the
expected gain is small here:
- most of the time goes into the 4-bit matrix multiplies, which are already custom CUDA
  kernels that the compiler leaves alone;
- the hub kernels already fuse RMSNorm;
- attention already uses PyTorch's fused SDPA.

The flag stays, so it can be retried on newer versions: check the first steps'
`tokens_per_s` against eager.

## Problems met on the way, and the fixes

| Problem | Fix |
|---|---|
| `WinError 4551` loading PyTorch on Windows | Smart App Control blocks it. Train in WSL instead |
| Triton: "Failed to find C compiler" | No gcc and no sudo: a zig compiler from pip (`bin/cc`), picked up through `CC` |
| Ollama: "LoRA adapters are no longer supported" | Merge the adapter into the base model, then import a GGUF |
| Ollama refuses to quantize a GGUF on `create` | Build `llama-quantize` from llama.cpp and quantize before importing |
| `llama-quantize` crashes with "double free" after writing its file | The zig build crashes on exit. The file is complete, so `run_training.sh` accepts it when the log says `quant size` |
| A 120 MB adapter file, over GitHub's 100 MB limit | Saved in bf16 (60 MB). Merging is unaffected |
| Out of GPU memory at the first step | Ollama still had a model loaded. `ollama stop <model>` before training |
| `prepare_model_for_kbit_training` uses 1.5 GB more | Not used: it casts the embeddings to fp32. Gradient checkpointing and input gradients are enabled by hand |
| C: filled up during the merge, and WSL crashed | WSL's virtual disk (`ext4.vhdx`) grows and never shrinks on its own; deleting files inside only frees room for new files inside. Keep about 16 GB free; `run_training.sh` deletes the merged weights as soon as they are converted. The adapter was already saved, so `SKIP_TRAIN=1` redid only the merge and conversion. Clear old base models from `~/.cache/huggingface/hub` (folders and their blobs) |
| `set: pipefail: invalid option name` from `run_training.sh` | The script had Windows (CRLF) line endings, which bash rejects. It is stored with LF now, and `.gitattributes` keeps `*.sh` files LF on Windows checkouts |
| Hugging Face downloads stuck at 0 bytes in WSL, or at ~100 KB/s | Two causes. A slow connection (every site measured 15-200 KB/s one day): train a base model already in `~/.cache/huggingface/hub`, with `HF_HUB_OFFLINE=1`. And `snapshot_download` stalling at 0 bytes even when the connection is fast: download the files with `curl -sSL -C - -o <file> https://huggingface.co/<repo>/resolve/main/<file>` into a folder and pass that folder as `--base` |
