# Fine-tuning the two local models

The app uses two local models through Ollama:

| Role | Ollama name | Base model | Why this one |
|---|---|---|---|
| Auditor (generator) | `contract-auditor` | Qwen3-4B-Instruct-2507 | The strongest instruction model that fits fully on a 6 GB GPU at 4-bit, with a long enough context (the Auditor's prompts are 3-6K tokens) and reliable JSON output |
| Skeptic (verifier) | `contract-skeptic` | Phi-3.5-mini-instruct (Microsoft) | A different family from the Auditor, trained on different data, so the two are less likely to share the same blind spots; small enough to sit next to the Auditor in memory |

The first Skeptic experiment used Qwen2.5-3B-Instruct. It is kept as `contract-skeptic-qwen`
so the two can be compared (see [Results](#results)).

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

TODO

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
