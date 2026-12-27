"""
QLoRA fine-tuning for one of the app's local models, sized for a 6 GB laptop GPU.

The base model is loaded in 4-bit and small LoRA adapters are trained on top. Two things keep
long audit prompts (3-6K tokens) inside 6 GB:
  - gradient checkpointing, so only one layer's activations are held at a time
  - the 150K-word output layer is applied only to the answer tokens, never to the prompt
    (a full set of logits for a 5K-token prompt alone would need about 3 GB)
The loss is computed on the answer only: the model learns to answer, not to repeat prompts.

Runs under Linux (WSL on Windows: Smart App Control blocks PyTorch's DLLs on the Windows side):

    python train_lora.py --base Qwen/Qwen3-4B-Instruct-2507 --data data/generator_train.jsonl \
        --out out/generator --max-len 6144

--compile runs each decoder layer through torch.compile (see README.md for when it pays off).
Then run_training.sh merges the adapter into the base model and converts it to GGUF for Ollama.
"""

import argparse
import json
import math
import os
import random
import re
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


def render_chat(tokenizer, messages: list[dict], **kwargs) -> str:
    """The chat template's text. Llama 3.x templates write "Cutting Knowledge Date ... Today
    Date: <today>" into the system turn; Ollama's template (scripts/setup_local_models.py) does
    not, so it is removed to train on exactly what the model sees at run time."""
    text = tokenizer.apply_chat_template(messages, tokenize=False, **kwargs)
    return re.sub(r"Cutting Knowledge Date: [^\n]*\nToday Date: [^\n]*\n\n", "", text)


# The decision in a Skeptic answer: the "checks" and the verdict, written before the reasoning
DECISION_END = re.compile(r'"verdict":\s*"[A-Z]+"')


def encode(tokenizer, messages: list[dict], max_len: int, decision_weight: float = 1.0):
    """Token ids of the whole chat, labels that are -100 everywhere but the answer, and a loss
    weight per token: decision_weight for the answer up to its verdict, 1 for the rest.
    In a Skeptic answer the checks and verdict are about a third of the tokens (95 of 245 in a
    typical one), so with equal weights the reasoning text dominates the loss: the Phi-3.5 v2
    Skeptic copied the reasoning style well and still waved through 42 % of flawed findings."""
    prompt = render_chat(tokenizer, messages[:-1], add_generation_prompt=True)
    full = render_chat(tokenizer, messages)
    if not full.startswith(prompt):
        # Templates that rewrite earlier turns: build the answer part by hand
        full = prompt + messages[-1]["content"] + tokenizer.eos_token
    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    full_ids = tokenizer(full, add_special_tokens=False)["input_ids"]
    # Drop the trailing newline after the end-of-turn token: it is not part of the answer
    while full_ids and tokenizer.decode(full_ids[-1:]).strip() == "":
        full_ids = full_ids[:-1]
    if len(full_ids) > max_len:
        return None
    labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]
    weights = [0.0] * len(prompt_ids) + [1.0] * (len(full_ids) - len(prompt_ids))
    match = DECISION_END.search(messages[-1]["content"]) if decision_weight != 1.0 else None
    if match:
        # Token count of the answer up to the verdict (re-tokenizing the prefix can differ by a
        # token at the cut, which does not matter for a loss weight)
        head = len(tokenizer(prompt + messages[-1]["content"][: match.end()], add_special_tokens=False)["input_ids"])
        for t in range(len(prompt_ids), min(head, len(full_ids))):
            weights[t] = decision_weight
    return torch.tensor(full_ids), torch.tensor(labels), torch.tensor(weights)


def answer_loss(model, input_ids, labels, weights):
    """Weighted cross-entropy on the answer tokens, applying the output layer to those positions only."""
    causal_lm = model.get_base_model()
    hidden = causal_lm.model(input_ids=input_ids).last_hidden_state  # [1, T, H]
    # Position t predicts token t+1
    targets = labels[:, 1:]
    positions = (targets[0] != -100).nonzero(as_tuple=True)[0]
    logits = causal_lm.lm_head(hidden[0, positions]).float()
    losses = F.cross_entropy(logits, targets[0, positions], reduction="none")
    w = weights[0, 1:][positions]
    return (losses * w).sum() / w.sum()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--max-len", type=int, default=6144)
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--accum", type=int, default=8)
    parser.add_argument("--limit", type=int, default=0, help="use only this many examples (smoke test)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--decision-weight", type=float, default=1.0,
                        help="loss weight on the answer up to its verdict (Skeptic checks + verdict)")
    parser.add_argument("--compile", action="store_true",
                        help="torch.compile each decoder layer (experimental: fails on torch 2.11, see README.md)")
    args = parser.parse_args()

    if args.compile:
        # transformers swaps in ready-made Triton kernels from the Hugging Face hub (e.g. Liger's
        # RMSNorm); torch.compile cannot trace those inside gradient checkpointing, and it
        # generates its own fused kernels anyway
        os.environ["USE_HUB_KERNELS"] = "NO"
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    rows = [json.loads(line) for line in open(args.data, encoding="utf-8")]
    if args.limit:
        rows = rows[: args.limit]
    examples, skipped = [], 0
    for row in rows:
        encoded = encode(tokenizer, row["messages"], args.max_len, args.decision_weight)
        if encoded is None:
            skipped += 1
        else:
            examples.append(encoded)
    lengths = sorted(len(ids) for ids, _, _ in examples)
    print(f"{len(examples)} examples (skipped {skipped} longer than {args.max_len} tokens); "
          f"tokens median {lengths[len(lengths) // 2]}, max {lengths[-1]}", flush=True)

    model = AutoModelForCausalLM.from_pretrained(
        args.base,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        ),
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
        device_map={"": 0},
    )
    model.config.use_cache = False
    # No prepare_model_for_kbit_training: it casts the embeddings to fp32 (+1.5 GB)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    # Every attention and MLP projection the model has: Qwen and Llama name them q/k/v/o and
    # gate/up/down; Phi-3 fuses them into qkv_proj and gate_up_proj
    candidates = {"q_proj", "k_proj", "v_proj", "o_proj", "qkv_proj", "gate_proj", "up_proj", "gate_up_proj", "down_proj"}
    targets = sorted({name.rsplit(".", 1)[-1] for name, _ in model.named_modules()} & candidates)
    print(f"LoRA on: {', '.join(targets)}", flush=True)
    model = get_peft_model(model, LoraConfig(
        r=args.rank,
        lora_alpha=2 * args.rank,
        lora_dropout=0.05,
        target_modules=targets,
        task_type="CAUSAL_LM",
    ))
    model.print_trainable_parameters()
    if args.compile:
        # Regional compilation: compile the decoder layer, not the whole model. Every layer has
        # the same code, so it compiles once and is reused; dynamic=True stops a recompile for
        # every new prompt length
        for layer in model.get_base_model().model.layers:
            layer.compile(dynamic=True)
        print("torch.compile: on (the first steps are slow while it compiles)", flush=True)

    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.0)
    total_steps = math.ceil(len(examples) * args.epochs / args.accum)
    warmup = max(1, total_steps // 10)

    def lr_at(step):
        if step < warmup:
            return args.lr * (step + 1) / warmup
        progress = (step - warmup) / max(1, total_steps - warmup)
        return args.lr * 0.5 * (1 + math.cos(math.pi * progress))

    model.train()
    order = []
    while len(order) < len(examples) * args.epochs:
        epoch = list(range(len(examples)))
        random.shuffle(epoch)
        order += epoch
    order = order[: int(len(examples) * args.epochs)]

    step, running, seen_tokens, start = 0, [], 0, time.time()
    log = open(out / "train_log.jsonl", "w", encoding="utf-8")
    optimizer.zero_grad(set_to_none=True)
    for i, index in enumerate(order):
        ids, labels, weights = examples[index]
        ids, labels, weights = ids[None].cuda(), labels[None].cuda(), weights[None].cuda()
        with torch.autocast("cuda", dtype=torch.bfloat16):
            loss = answer_loss(model, ids, labels, weights)
        (loss / args.accum).backward()
        running.append(loss.item())
        seen_tokens += ids.shape[1]
        if (i + 1) % args.accum == 0 or i + 1 == len(order):
            for group in optimizer.param_groups:
                group["lr"] = lr_at(step)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            step += 1
            elapsed = time.time() - start
            eta = elapsed / (i + 1) * (len(order) - i - 1)
            record = {
                "step": step, "of": total_steps, "loss": round(sum(running) / len(running), 4),
                "lr": round(lr_at(step - 1), 7), "tokens_per_s": round(seen_tokens / elapsed),
                "max_mem_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                "eta_min": round(eta / 60, 1),
            }
            print(json.dumps(record), flush=True)
            log.write(json.dumps(record) + "\n")
            log.flush()
            running = []
    model.save_pretrained(out / "adapter")
    tokenizer.save_pretrained(out / "adapter")
    print(f"saved adapter to {out / 'adapter'} in {(time.time() - start) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
