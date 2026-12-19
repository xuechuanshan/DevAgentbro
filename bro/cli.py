"""DevAgentbro：用 27 篇公共领域电子书 / 百科语料，给 DevAgent 训一个本地模型。

子命令：
  fetch        抓公开语料，写成 Obsidian 笔记（vault/）
  stats        看库里有多少篇、多少段
  index        建检索索引（data/index.json）
  teach        蒸馏训练样本（data/sft.jsonl）
  model        ollama create 生成 devagentbro（同名覆盖）
  ask          检索 + 回答，带出处
  eval         用蒸馏出来的题目考自己（粗评）
  doctor       环境自检
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import ask as ask_mod
from . import corpus, index as index_mod, llm, model as model_mod, teach as teach_mod, vault

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_VAULT = os.path.join(ROOT, "vault")
DEFAULT_DATA = os.path.join(ROOT, "data")


def _say(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2) if isinstance(obj, (dict, list)) else obj)


def cmd_fetch(a) -> int:
    report = corpus.build(a.vault, a.data, only=a.only or None)
    _say(report)
    return 0 if report["fetched"] else 1


def cmd_stats(a) -> int:
    _say(vault.stats(a.vault))
    return 0


def _chunks(a) -> list[dict]:
    notes = vault.scan(a.vault)
    return [c for n in notes for c in vault.chunk_note(n)]


def cmd_index(a) -> int:
    chunks = _chunks(a)
    idx = index_mod.build(chunks, os.path.join(a.data, "index.json"))
    _say({"chunks": len(chunks), "avg_len": round(idx.avg, 1), "index": os.path.join(a.data, "index.json")})
    return 0


def cmd_teach(a) -> int:
    chunks = _chunks(a)
    out = os.path.join(a.data, "sft.jsonl")
    res = teach_mod.run(chunks, out, a.model, limit=a.limit, temperature=a.temperature, seed=a.seed)
    _say(res)
    return 0 if res["samples"] else 1


def cmd_model(a) -> int:
    st = vault.stats(a.vault)
    mf = os.path.join(ROOT, "models", "Modelfile.bro")
    model_mod.write_modelfile(mf, a.base, st["notes"], st["chunks"])
    res = model_mod.create(a.name, mf)
    res["modelfile"] = mf
    _say(res)
    return 0 if res["ok"] else 1


def _load_index(a):
    path = os.path.join(a.data, "index.json")
    if not os.path.exists(path):
        chunks = _chunks(a)
        index_mod.build(chunks, path)
    return index_mod.Index.load(path)


def cmd_ask(a) -> int:
    idx = _load_index(a)
    _say(ask_mod.ask(idx, a.question, model=a.model, k=a.k))
    return 0


def cmd_eval(a) -> int:
    idx = _load_index(a)
    path = os.path.join(a.data, "sft.jsonl")
    if not os.path.exists(path):
        print("先跑 teach", file=sys.stderr)
        return 1
    samples = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    _say(ask_mod.evaluate(idx, samples, a.model, limit=a.limit))
    return 0


def cmd_doctor(a) -> int:
    ok, names = llm.alive(a.model)
    st = vault.stats(a.vault) if os.path.isdir(a.vault) else {"notes": 0, "chunks": 0}
    _say({
        "ollama": ok,
        "models": names,
        "vault": a.vault,
        **st,
        "sft": os.path.exists(os.path.join(a.data, "sft.jsonl")),
        "python": sys.version.split()[0],
    })
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bro_cli.py", description="用公共领域电子书 / 百科训练本地模型 devagentbro")
    p.add_argument("--vault", default=os.environ.get("MENTOR_VAULT", DEFAULT_VAULT))
    p.add_argument("--data", default=os.environ.get("MENTOR_DATA", DEFAULT_DATA))
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="抓公开电子书 / 百科，写成笔记")
    f.add_argument("--only", nargs="*", help="只抓这些 id")
    f.set_defaults(func=cmd_fetch)

    sub.add_parser("stats", help="库统计").set_defaults(func=cmd_stats)
    sub.add_parser("index", help="建索引").set_defaults(func=cmd_index)

    t = sub.add_parser("teach", help="蒸馏训练样本")
    t.add_argument("--limit", type=int, default=30)
    t.add_argument("--model", default=os.environ.get("MENTOR_TEACHER", "qwen2.5:7b"))
    t.add_argument("--temperature", type=float, default=0.3)
    t.add_argument("--seed", type=int, default=7)
    t.set_defaults(func=cmd_teach)

    m = sub.add_parser("model", help="生成 Ollama 模型（默认 devagentbro）")
    m.add_argument("--name", default="devagentbro")
    m.add_argument("--base", default="qwen2.5:7b")
    m.set_defaults(func=cmd_model)

    q = sub.add_parser("ask", help="提问")
    q.add_argument("question")
    q.add_argument("--model", default="devagentbro")
    q.add_argument("-k", type=int, default=4)
    q.set_defaults(func=cmd_ask)

    e = sub.add_parser("eval", help="自测")
    e.add_argument("--model", default="devagentbro")
    e.add_argument("--limit", type=int, default=8)
    e.set_defaults(func=cmd_eval)

    d = sub.add_parser("doctor", help="环境自检")
    d.add_argument("--model", default="devagentbro")
    d.set_defaults(func=cmd_doctor)

    a = p.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())


