"""
Create the two local models the app uses, from base models Ollama already has, with a
context window big enough for the Auditor's prompts. Ollama's default (4096 tokens) is
smaller than one audit prompt, and Ollama silently cuts off whatever does not fit.

The new models share the base models' weights on disk, so this downloads nothing extra
unless a base model is missing (then `ollama pull` fetches it).

    python scripts/setup_local_models.py
"""

import subprocess
import sys
import tempfile
from pathlib import Path

CONTEXT_TOKENS = 12288

MODELS = {
    # name the app uses    base model     (see LLM_MODEL / LLM_VERIFIER_MODEL in app/llm.py)
    # Both fit a 6 GB laptop GPU entirely (about 3.6 GB and 2.6 GB with this context);
    # a larger model such as llama3.1:8b spills onto the CPU and runs ~3x slower
    "contract-auditor": "qwen3.5:4b",
    "contract-skeptic": "qwen2.5:3b",
}
EMBEDDING_MODEL = "nomic-embed-text"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ollama", *args], capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    if run("--version").returncode != 0:
        print("Ollama is not installed or not on PATH. Install it from https://ollama.com first.")
        return 1

    installed = run("list").stdout
    for base in [*MODELS.values(), EMBEDDING_MODEL]:
        if base.split(":")[0] not in installed:
            print(f"Pulling {base} ...")
            if subprocess.run(["ollama", "pull", base]).returncode != 0:
                return 1

    for name, base in MODELS.items():
        with tempfile.TemporaryDirectory() as tmp:
            modelfile = Path(tmp) / "Modelfile"
            modelfile.write_text(
                f"FROM {base}\nPARAMETER num_ctx {CONTEXT_TOKENS}\nPARAMETER temperature 0\n",
                encoding="utf-8",
            )
            result = run("create", name, "-f", str(modelfile))
        if result.returncode != 0:
            print(f"Could not create {name}: {result.stderr.strip()}")
            return 1
        print(f"Created {name} (from {base}, {CONTEXT_TOKENS}-token context)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
