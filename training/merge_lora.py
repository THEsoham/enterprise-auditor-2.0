"""
Merge a LoRA adapter into its base model's weights, one safetensors shard at a time, so a
4B model can be merged with well under 8 GB of RAM (W += scale * B @ A for each adapted layer).
Ollama no longer loads LoRA adapters, so the merged model is what gets converted to GGUF.

    python merge_lora.py --base Qwen/Qwen2.5-3B-Instruct --adapter out/skeptic/adapter --out merged/skeptic
"""

import argparse
import json
import shutil
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from safetensors import safe_open
from safetensors.torch import load_file, save_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    # A local folder (e.g. a model downloaded with curl) or a Hugging Face model id
    base_dir = Path(args.base) if Path(args.base).is_dir() else Path(snapshot_download(args.base))
    adapter_dir = Path(args.adapter)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    config = json.loads((adapter_dir / "adapter_config.json").read_text())
    scale = config["lora_alpha"] / config["r"]
    lora = load_file(str(adapter_dir / "adapter_model.safetensors"))
    # "base_model.model.model.layers.0.self_attn.q_proj.lora_A.weight" -> "model.layers.0.self_attn.q_proj.weight"
    pairs = {}
    for key, tensor in lora.items():
        name = key.removeprefix("base_model.model.")
        for part in ("lora_A", "lora_B"):
            if f".{part}." in name:
                target = name.replace(f".{part}.weight", ".weight").replace(f".{part}.default.weight", ".weight")
                pairs.setdefault(target, {})[part] = tensor
    print(f"{len(pairs)} adapted weight matrices, scale {scale}")

    merged = 0
    for shard in sorted(base_dir.glob("*.safetensors")):
        tensors = {}
        with safe_open(str(shard), framework="pt") as f:
            metadata = f.metadata()
            for key in f.keys():
                weight = f.get_tensor(key)
                if key in pairs:
                    a, b = pairs[key]["lora_A"].float(), pairs[key]["lora_B"].float()
                    weight = weight.float() + scale * (b @ a)
                    merged += 1
                # f16, not the base's bf16: the LoRA change is only 0.2-0.5 % of a weight's size,
                # and bf16 (8-bit mantissa) rounds away about half of it; f16 (10-bit) keeps ~93 %.
                # The GGUF is converted to f16 next anyway. Phi-3.5, Qwen and Llama weights fit f16's range.
                if weight.is_floating_point():
                    weight = weight.to(torch.float16)
                tensors[key] = weight
        save_file(tensors, str(out / shard.name), metadata=metadata or {"format": "pt"})
        print(f"  {shard.name}: {len(tensors)} tensors", flush=True)
        del tensors

    missing = len(pairs) - merged
    if missing:
        raise SystemExit(f"{missing} adapted matrices were not found in the base model")
    for item in base_dir.iterdir():
        if item.suffix != ".safetensors" and item.is_file():
            shutil.copy(item, out / item.name)
    print(f"merged {merged} matrices into {out}")


if __name__ == "__main__":
    main()
