"""问答案：先检索笔记，再让本地模型照笔记回答，并给出处。"""
from __future__ import annotations

import json
import re

from . import llm

ASK_SYSTEM = (
    "你是 DevAgentbro：用笔记原文回答中文提问，专长是编程命令、算术、二进制。"
    "回答控制在 200 字内；先结论，再依据；原文没有的内容直接说“笔记里没有”。"
)

PROMPT = """根据下面的笔记片段回答问题。只使用片段里的事实。

【问题】{q}

【笔记片段】
{ctx}

要求：先给结论（一句），再给做法或依据（1–2 句）；要命令就写完整一行，要计算就写步骤。不要写“依据”两个字，不要复述片段。"""


def ask(index, question: str, model: str = "devagentbro", k: int = 4,
        cite_sample: bool = False) -> dict:
    hits = index.search(question, k=k)
    ctx_parts = []
    for h in hits:
        ctx_parts.append(f"- {h['path']} § {h.get('heading','')}\n{h['text'][:700]}")
    if not hits:
        return {"answer": "笔记里没有相关内容。", "citations": [], "hits": []}
    raw = llm.chat(model, [
        {"role": "system", "content": ASK_SYSTEM},
        {"role": "user", "content": PROMPT.format(q=question, ctx="\n".join(ctx_parts))},
    ], temperature=0.2, timeout=240)
    answer = raw.strip()
    cites = [h["path"] for h in hits]
    m = re.search(r"\n\s*依据[:：].*$", answer)
    if m:                                  # 模型自己写了“依据”行就去掉，改用检索到的出处
        answer = answer[:m.start()].strip()
    top = hits[0]
    answer = f"{answer}\n\n依据：{top['path']} § {top.get('heading','')}"
    return {"answer": answer, "citations": cites,
            "hits": [{"path": h["path"], "heading": h.get("heading", ""), "score": h["score"]} for h in hits]}


def evaluate(index, samples: list[dict], model: str, limit: int = 8) -> dict:
    """用训练样本里的问题考模型，看答案和参考答案的关键词重合度（粗评，不当结论）。"""
    def keys(text: str) -> set[str]:
        return set(re.findall(r"[\u4e00-\u9fff]{2,4}|[A-Za-z_]{3,}", text))

    rows, hit = [], 0
    for s in samples[:limit]:
        q = s["messages"][1]["content"]
        gold = keys(s["messages"][2]["content"])
        r = ask(index, q, model=model, k=3)
        got = keys(r["answer"])
        overlap = len(gold & got) / max(1, len(gold))
        hit += 1 if overlap >= 0.25 else 0
        rows.append({"q": q[:40], "overlap": round(overlap, 2), "cited": bool(r["citations"])})
    return {"cases": len(rows), "pass": hit, "rows": rows}

