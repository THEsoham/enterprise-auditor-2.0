#!/usr/bin/env bash
# Fine-tune both models and turn them into Ollama-ready GGUF files. Run inside WSL (Ubuntu) or
# Linux with an NVIDIA GPU; on a 6 GB RTX 4050 the two runs take about 2-3 hours together.
#
#   bash training/run_training.sh            # both models
#   bash training/run_training.sh skeptic    # one of: generator, skeptic, skeptic-qwen
#   COMPILE=1 bash training/run_training.sh skeptic   # with torch.compile (see README.md)
#   SKIP_TRAIN=1 bash training/run_training.sh generator  # redo steps 2-3 with the adapter
#                                                          # already trained (e.g. after a full disk)
#
# Needs the environment from training/README.md (~/ea-train: .venv, llama.cpp with
# llama-quantize built). For each model it:
#   1. trains a LoRA adapter (train_lora.py)            -> models/<name>-lora/ (kept in git)
#   2. merges it into the base weights (merge_lora.py)  (Ollama no longer loads LoRA adapters)
#   3. converts to GGUF and quantizes (QUANT, default Q4_K_M) -> training/models/<name>.gguf
# Then, on Windows, `python scripts/setup_local_models.py` loads the GGUF files into Ollama.
# Disk: about 16 GB free is needed while a model is merged and converted. In WSL the virtual
# disk grows but never shrinks on its own, so delete what you no longer need inside it.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${EA_TRAIN_DIR:-$HOME/ea-train}"
source "$WORK/.venv/bin/activate"
# Triton (used by the GPU kernels) compiles a small helper and needs a C compiler; without
# gcc and sudo, the zig compiler from pip works (see training/README.md)
if [ -z "${CC:-}" ] && ! command -v gcc >/dev/null && [ -x "$WORK/bin/cc" ]; then export CC="$WORK/bin/cc"; fi
export HF_HUB_DISABLE_PROGRESS_BARS=1
mkdir -p "$WORK/out" "$REPO/models" "$REPO/training/models" "$REPO/training/results"

build() {  # role hf-base ollama-name
    local role="$1" base="$2" name="$3"
    # Folders are per model name, so the two Skeptic experiments do not overwrite each other
    local out="$WORK/out/$name"
    echo "=== $role: $base -> $name ==="
    if [ -z "${SKIP_TRAIN:-}" ]; then
        python "$REPO/training/train_lora.py" --base "$base" --data "$REPO/training/data/${role}_train.jsonl" \
            --out "$out" --max-len "${MAX_LEN:-6144}" --epochs "${EPOCHS:-1}" ${COMPILE:+--compile} \
            --decision-weight "${DECISION_WEIGHT:-1}"
    fi
    cp "$out/train_log.jsonl" "$REPO/training/results/$name-train-log.jsonl"
    rm -rf "$REPO/models/$name-lora" && mkdir -p "$REPO/models/$name-lora"
    cp "$out/adapter/adapter_config.json" "$REPO/models/$name-lora/"
    # bf16 halves the file (GitHub refuses files over 100 MB) with no effect on the merged model
    python -c "import sys, torch; from safetensors.torch import load_file, save_file; \
save_file({k: v.to(torch.bfloat16) for k, v in load_file(sys.argv[1]).items()}, sys.argv[2])" \
        "$out/adapter/adapter_model.safetensors" "$REPO/models/$name-lora/adapter_model.safetensors"

    rm -rf "$WORK/merged/$name"
    python "$REPO/training/merge_lora.py" --base "$base" --adapter "$out/adapter" --out "$WORK/merged/$name"
    python "$WORK/llama.cpp/convert_hf_to_gguf.py" "$WORK/merged/$name" --outtype f16 --outfile "$WORK/$name-f16.gguf"
    # The merged weights and the f16 file are about 8 GB each: free the first before going on
    rm -rf "$WORK/merged/$name"
    # A llama-quantize built with zig can crash while freeing memory after it has finished
    # writing; accept the file only if the log shows the quantization completed
    "$WORK/llama.cpp/build/bin/llama-quantize" "$WORK/$name-f16.gguf" "$REPO/training/models/$name.gguf" "${QUANT:-Q4_K_M}" \
        > "$WORK/quantize-$name.log" 2>&1 || grep -q "quant size" "$WORK/quantize-$name.log"
    rm -f "$WORK/$name-f16.gguf"
    ls -la "$REPO/training/models/$name.gguf"
}

case "${1:-all}" in
    generator) build generator Qwen/Qwen3-4B-Instruct-2507 contract-auditor ;;
    # The Skeptic is a different family from the Auditor (Microsoft vs Alibaba), so the two
    # are unlikely to share the same blind spots. The checks and verdict get 4x the loss weight
    skeptic)   DECISION_WEIGHT="${DECISION_WEIGHT:-4}" build skeptic microsoft/Phi-3.5-mini-instruct contract-skeptic ;;
    # Llama 3.2 3B (Meta). unsloth/ is an ungated, unchanged copy of meta-llama/Llama-3.2-3B-Instruct
    # (Llama 3.2 Community License), so no Hugging Face login is needed. Hugging Face's own
    # downloader stalled on this connection, so a copy fetched with curl into $WORK/hf/ is used
    # when present (see training/README.md)
    skeptic-llama)
        llama="$WORK/hf/Llama-3.2-3B-Instruct"; [ -f "$llama/model-00001-of-00002.safetensors" ] || llama=unsloth/Llama-3.2-3B-Instruct
        DECISION_WEIGHT="${DECISION_WEIGHT:-4}" build skeptic "$llama" contract-skeptic-llama ;;
    # The first experiment: a Qwen Skeptic, kept for comparison (see training/README.md)
    skeptic-qwen) build skeptic Qwen/Qwen2.5-3B-Instruct contract-skeptic-qwen ;;
    all)
        DECISION_WEIGHT="${DECISION_WEIGHT:-4}" build skeptic microsoft/Phi-3.5-mini-instruct contract-skeptic
        build generator Qwen/Qwen3-4B-Instruct-2507 contract-auditor
        ;;
    *) echo "usage: $0 [generator|skeptic|skeptic-llama|skeptic-qwen|all]"; exit 1 ;;
esac
echo "done"
