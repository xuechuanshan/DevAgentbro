# -*- coding: utf-8 -*-
"""把 teacher.py 抓下来的原始蒸馏样本整理成可直接训练的 SFT 数据集。

输入：data/distill/*.jsonl（原始，gitignore 掉）
输出：data/dataset/*.jsonl（干净版，跟着仓库走）

规则：
- 只保留 messages 长度为 3（system/user/assistant）的样本
- assistant 内容短于 200 字或没有代码块的丢掉（那种回答教不会任何东西）
- 同一 (task, assistant) 去重

用法：
    python make_dataset.py
    python make_dataset.py --name devagent-teacher-demo
"""
import argparse
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DISTILL_DIR = os.path.join(BASE, "data", "distill")
DATASET_DIR = os.path.join(BASE, "data", "dataset")


def load_raw(folder):
    rows = []
    if not os.path.isdir(folder):
        return rows
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".jsonl"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    return rows


def keep(row):
    msgs = row.get("messages") or []
    if len(msgs) != 3:
        return False
    answer = msgs[2].get("content") or ""
    if len(answer) < 200:
        return False
    if "```" not in answer:
        return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DISTILL_DIR)
    ap.add_argument("--name", default="devagent-teacher-demo")
    args = ap.parse_args(argv)

    raw = load_raw(args.src)
    rows, seen = [], set()
    for r in raw:
        if not keep(r):
            continue
        key = (r["messages"][1]["content"], r["messages"][2]["content"])
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            "task": r.get("task", ""),
            "model": r.get("model", ""),
            "created": r.get("created", ""),
            "messages": r["messages"],
        })

    os.makedirs(DATASET_DIR, exist_ok=True)
    path = os.path.join(DATASET_DIR, args.name + ".jsonl")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    chars = sum(len(r["messages"][2]["content"]) for r in rows)
    print("原始 %d 条 → 干净 %d 条，共 %d 字" % (len(raw), len(rows), chars))
    print("已写入 %s" % path)
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
