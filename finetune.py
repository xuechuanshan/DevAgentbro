# -*- coding: utf-8 -*-
"""在 data/dataset/*.jsonl 上做 LoRA 微调，产出能直接塞进仓库的小适配器。

为什么是 LoRA 适配器而不是整模型：
- 整模型 0.5B 的 fp32 权重约 2 GB，GitHub 单文件上限 100 MB，推不上去；
- LoRA 适配器只有十几 MB，进仓库没压力，用时和基座合并即可。

用法：
    python finetune.py --data data/dataset/devagent-teacher-demo.jsonl \
                       --out models/devagent-0.5b-lora --epochs 2

没有 GPU 也能跑（CPU 上 0.5B 模型几分钟一轮），只是慢。
"""
import argparse
import json
import os
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))


def read_rows(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("DEVAGENT_BASE_MODEL") or "Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--data", default=os.path.join(BASE, "data", "dataset", "devagent-teacher-demo.jsonl"))
    ap.add_argument("--out", default=os.path.join(BASE, "models", "devagent-0.5b-lora"))
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--max-len", type=int, default=1024)
    ap.add_argument("--rank", type=int, default=8)
    args = ap.parse_args(argv)

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model

    rows = read_rows(args.data)
    if not rows:
        print("数据集是空的：%s" % args.data)
        return 1
    print("样本 %d 条，基座 %s" % (len(rows), args.base))

    tok = AutoTokenizer.from_pretrained(args.base)
    model = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.float32)
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()

    lora = LoraConfig(
        r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    enc = []
    for r in rows:
        text = tok.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=False)
        ids = tok(text, truncation=True, max_length=args.max_len, return_tensors="pt")["input_ids"]
        enc.append(ids)
    total_tokens = sum(int(x.shape[1]) for x in enc)
    print("token 总数 %d，平均 %d" % (total_tokens, total_tokens // len(enc)))

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr)
    model.train()
    step, t0 = 0, time.time()
    for epoch in range(args.epochs):
        order = torch.randperm(len(enc)).tolist()
        for i in order:
            ids = enc[i]
            out = model(input_ids=ids, labels=ids)
            (out.loss / 2).backward()
            step += 1
            if step % 2 == 0:
                torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
                opt.step()
                opt.zero_grad()
            print("epoch %d step %d loss %.4f (%.1fs)" % (epoch + 1, step, float(out.loss), time.time() - t0), flush=True)
    if step % 2 != 0:
        opt.step()
        opt.zero_grad()

    os.makedirs(args.out, exist_ok=True)
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)
    with open(os.path.join(args.out, "TRAINED.json"), "w", encoding="utf-8") as f:
        json.dump({
            "base_model": args.base,
            "dataset": os.path.relpath(args.data, BASE),
            "samples": len(rows),
            "tokens": total_tokens,
            "epochs": args.epochs,
            "lr": args.lr,
            "rank": args.rank,
            "steps": step,
            "seconds": round(time.time() - t0, 1),
            "note": "LoRA 适配器，需要和基座模型一起加载，不是独立模型",
        }, f, ensure_ascii=False, indent=2)

    size = sum(os.path.getsize(os.path.join(args.out, n)) for n in os.listdir(args.out))
    print("已保存 %s（%.1f MB）" % (args.out, size / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
