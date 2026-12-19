"""把笔记蒸馏成训练样本（导师模式：大模型出题、写解答，小模型学）。

输出 JSONL，一条一个对话样本，可直接用于 SFT（messages 格式）。
只从笔记原文出题，答案必须能在原文里找到依据。
"""
from __future__ import annotations

import json
import os
import random
import time

from . import llm

TUTOR_SYSTEM = (
    "你是一名中文编程与数学导师，专长是三块：编程与命令行（Linux / Bash 命令、编程概念）、"
    "算术（四则运算、数位、进位）、二进制（二进制表示、位运算、进制转换）。"
    "回答要短、要具体，先给结论，再给一到两句理由或一个例子；不编造原文没有的数字。"
)

PROMPT = """下面是一段笔记原文（可能来自电子书或百科）。请据此出一道中文题目并写出答案，供训练一个本地小模型。

要求：
1. 题目要具体、能用得上，优先考“怎么做”：写一条命令、算一个数、把一个数换成另一种进制；
2. 不要出“谁在哪一年提出”“某个人名是什么”这类纯记忆题，也不要出记账、货币换算这类与三块无关的题；
3. 答案 80–220 字，先结论后依据，需要时给一条命令或一个算式；
4. 只使用原文里的事实，不要补充原文没有的数据；
5. 输出严格 JSON：{{"q": "问题", "a": "答案", "topic": "编程命令|算数|二进制"}}

【标题】{title} § {heading}
【原文】
{text}
"""


def _sample_from_chunk(chunk: dict, model: str, temperature: float) -> dict | None:
    prompt = PROMPT.format(title=chunk["title"], heading=chunk.get("heading", ""), text=chunk["text"][:1400])
    raw = ""
    for attempt in range(3):          # 本地模型偶尔 500，重试两次
        try:
            raw = llm.chat(model, [
                {"role": "system", "content": TUTOR_SYSTEM},
                {"role": "user", "content": prompt},
            ], json_mode=True, temperature=temperature, timeout=240)
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1.5)
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            obj = json.loads(raw[start:end + 1])
        except json.JSONDecodeError:
            return None
    q, a = (obj.get("q") or "").strip(), (obj.get("a") or "").strip()
    if len(q) < 6 or len(a) < 40:
        return None
    return {
        "messages": [
            {"role": "system", "content": TUTOR_SYSTEM},
            {"role": "user", "content": q},
            {"role": "assistant", "content": a},
        ],
        "meta": {
            "topic": obj.get("topic", ""),
            "source": chunk.get("source", ""),
            "path": chunk.get("path", ""),
            "heading": chunk.get("heading", ""),
            "chunk": chunk["id"],
        },
    }


KEYWORDS = [
    # 二进制 / 数制
    "二进制", "位权", "位运算", "进制", "十进制", "十六进制", "补码", "移位", "字节", "bit", "binary",
    # 算数
    "算术", "四则", "加法", "减法", "乘法", "除法", "进位", "分数", "小数", "开方", "乘方", "余数",
    # 编程 / 命令
    "命令", "shell", "bash", "终端", "管道", "重定向", "参数", "脚本", "变量", "循环", "grep", "ls ",
    "cd ", "cat ", "chmod", "sudo", "环境变量", "退出码", "标准输入", "标准输出",
    # 英文电子书里的算数 / 数制用词（Gutenberg 语料是英文）
    "arithmetic", "number", "numbers", "digit", "digits", "cipher", "fraction", "fractions",
    "decimal", "multiply", "multiplication", "divide", "division", "subtract", "subtraction",
    "addition", "add ", "sum", "remainder", "quotient", "square root", "cube root", "power",
    "counting", "numeration", "zero", "unit", "tens", "hundreds",
]


def topic_score(chunk: dict) -> int:
    text = (chunk.get("title", "") + chunk.get("heading", "") + chunk["text"][:900]).lower()
    return sum(1 for k in KEYWORDS if k.lower() in text)


def _is_book(chunk: dict) -> bool:
    return "books" in chunk.get("path", "").replace("\\", "/")


def pick(chunks: list[dict], n: int, seed: int = 7) -> list[dict]:
    """电子书和百科各占一半，保证电子书真的被“喂”进去。"""
    scored = [c for c in chunks if topic_score(c) >= 2]
    books = sorted([c for c in scored if _is_book(c)], key=topic_score, reverse=True)
    wiki = sorted([c for c in scored if not _is_book(c)], key=topic_score, reverse=True)
    rng = random.Random(seed)

    def spread(items: list[dict]) -> list[dict]:
        by_note: dict[str, list[dict]] = {}
        for c in items:
            by_note.setdefault(c["path"], []).append(c)
        for v in by_note.values():
            rng.shuffle(v)
        out, keys, i = [], sorted(by_note), 0
        while any(by_note[k] for k in keys):
            k = keys[i % len(keys)]
            i += 1
            if by_note[k]:
                out.append(by_note[k].pop())
        return out

    book_q, wiki_q = spread(books), spread(wiki)
    out: list[dict] = []
    for i in range(n):
        want_book = i % 2 == 0
        if want_book and (book_q or not wiki_q):
            out.append(book_q.pop(0) if book_q else wiki_q.pop(0))
        elif wiki_q or book_q:
            out.append(wiki_q.pop(0) if wiki_q else book_q.pop(0))
    return out


def run(chunks: list[dict], out_path: str, model: str, limit: int = 30, temperature: float = 0.3,
        seed: int = 7, verbose: bool = True) -> dict:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    todo = pick(chunks, limit, seed)
    ok, fail = 0, 0
    t0 = time.time()
    with open(out_path, "w", encoding="utf-8") as f:
        for i, chunk in enumerate(todo, 1):
            try:
                sample = _sample_from_chunk(chunk, model, temperature)
            except Exception as e:                       # 超时、连接失败都不该炸整轮
                sample = None
                if verbose:
                    print(f"  [{i}/{len(todo)}] 失败：{str(e)[:80]}")
            if sample:
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")
                f.flush()
                ok += 1
                if verbose:
                    print(f"  [{i}/{len(todo)}] {sample['meta']['topic'] or '?'} · {sample['messages'][1]['content'][:34]}")
            else:
                fail += 1
    return {"samples": ok, "failed": fail, "seconds": round(time.time() - t0, 1), "out": out_path}
