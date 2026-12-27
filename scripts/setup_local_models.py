"""
Create the two local models the app uses in Ollama:

  contract-auditor   the Auditor (generator): Qwen3-4B-Instruct-2507, fine-tuned to write
                     grounded contract findings
  contract-skeptic   the Skeptic (verifier): Llama-3.2-3B-Instruct (Meta), fine-tuned to check
                     findings against the contract text (a different family from the Auditor)

The fine-tuned models are the GGUF files training/run_training.sh writes to training/models/
(4-bit, about 2.5 GB and 2.0 GB; too big for git, so each machine builds them or copies them).
Without those files, the models are created from the plain base models, which Ollama downloads.
Either way they get a context window big enough for their prompts: Ollama's default
(4096 tokens) is smaller than one audit prompt, and it silently cuts off what does not fit.

    python scripts/setup_local_models.py              # fine-tuned if built, else base models
    python scripts/setup_local_models.py --base-only  # the base models, even if fine-tuned ones exist
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Context window per model. The Auditor's prompts hold up to a whole short contract (about
# 6.3K tokens measured); the Skeptic's hold only the finding and its evidence (about 3.4K).
# Llama 3.2 has grouped-query attention, so 8K tokens of context take under 1 GB.
# (The earlier Phi-3.5 Skeptic has none: its context memory is about 5x Qwen's, so it got 6K.)
CONTEXT_TOKENS = {"contract-auditor": 12288, "contract-skeptic": 8192}

MODELS = {
    # name the app uses: (Ollama base model, fine-tuned GGUF, chat family)
    # (see LLM_MODEL / LLM_VERIFIER_MODEL in app/llm.py)
    # Both fit a 6 GB laptop GPU entirely; a larger model such as llama3.1:8b spills onto the CPU
    # and runs ~3x slower. They are different families, so a model never checks its own work.
    "contract-auditor": ("qwen3:4b-instruct-2507-q4_K_M", ROOT / "training" / "models" / "contract-auditor.gguf", "qwen"),
    # Llama 3.2 3B let through fewer flawed findings than the Phi-3.5 v3 Skeptic (28 vs 32 of 51)
    # and wrongly blocked fewer correct ones (9 vs 13 of 49), at about 4x the speed (training/README.md).
    # A retrained Phi-3.5 file (contract-skeptic.gguf) works with ("phi3.5:3.8b", ..., "phi") and 6144
    "contract-skeptic": ("llama3.2:3b", ROOT / "training" / "models" / "contract-skeptic-llama.gguf", "llama"),
}
# The tokens that end a model's turn: stop there, or a model keeps writing the next turn itself
STOP_TOKENS = {
    "qwen": ["<|im_start|>", "<|im_end|>"],
    "phi": ["<|end|>", "<|user|>", "<|assistant|>", "<|endoftext|>"],
    "llama": ["<|eot_id|>", "<|start_header_id|>", "<|end_header_id|>", "<|eom_id|>"],
}
# The chat format each family was trained on (the base models' Hugging Face chat templates,
# which train_lora.py applies). Ollama 0.40 reads the chat template stored in the GGUF and
# only shows {{ .Prompt }} as a placeholder; written out here so the format does not depend on
# that (held-out scores were identical with and without it). Library models bring their own.
TEMPLATES = {
    "qwen": (
        "{{- range .Messages }}<|im_start|>{{ .Role }}\n{{ .Content }}<|im_end|>\n"
        "{{ end }}<|im_start|>assistant\n"
    ),
    "phi": (
        "{{- range .Messages }}<|{{ .Role }}|>\n{{ .Content }}<|end|>\n"
        "{{ end }}<|assistant|>\n"
    ),
    # Without the "Cutting Knowledge Date / Today Date" lines the Hugging Face template adds:
    # train_lora.py removes them too. The <|begin_of_text|> token is added by the tokenizer.
    "llama": (
        "{{- range .Messages }}<|start_header_id|>{{ .Role }}<|end_header_id|>\n\n{{ .Content }}<|eot_id|>"
        "{{ end }}<|start_header_id|>assistant<|end_header_id|>\n\n"
    ),
}
EMBEDDING_MODEL = "nomic-embed-text"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ollama", *args], capture_output=True, text=True, encoding="utf-8")


def modelfile(source: str, family: str, context: int) -> str:
    lines = [f"FROM {source}", f"PARAMETER num_ctx {context}", "PARAMETER temperature 0"]
    lines += [f'PARAMETER stop "{token}"' for token in STOP_TOKENS[family]]
    if source.endswith(".gguf"):
        lines.append(f'TEMPLATE """{TEMPLATES[family]}"""')
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-only", action="store_true", help="use the base models even if fine-tuned ones are built")
    args = parser.parse_args()

    if run("--version").returncode != 0:
        print("Ollama is not installed or not on PATH. Install it from https://ollama.com first.")
        return 1

    plan = {}
    for name, (base, tuned, _family) in MODELS.items():
        plan[name] = str(tuned.resolve()) if tuned.exists() and not args.base_only else base
        if not tuned.exists() and not args.base_only:
            print(f"[!] {tuned.relative_to(ROOT)} not built (see training/README.md): using {base} for {name}")

    installed = run("list").stdout
    for needed in [*(s for s in plan.values() if not s.endswith(".gguf")), EMBEDDING_MODEL]:
        if needed not in installed and f"{needed}:latest" not in installed:
            print(f"Pulling {needed} ...")
            if subprocess.run(["ollama", "pull", needed]).returncode != 0:
                return 1

    for name, source in plan.items():
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Modelfile"
            path.write_text(modelfile(source, MODELS[name][2], CONTEXT_TOKENS[name]), encoding="utf-8")
            result = run("create", name, "-f", str(path))
        if result.returncode != 0:
            print(f"Could not create {name}: {result.stderr.strip()}")
            return 1
        kind = "fine-tuned" if source.endswith(".gguf") else "base"
        print(f"Created {name} ({kind}: {Path(source).name if kind == 'fine-tuned' else source}, {CONTEXT_TOKENS[name]}-token context)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
