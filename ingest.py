# -*- coding: utf-8 -*-
"""DevAgentbro 知识库自动摄取器（ingest）。

把「书 / 文档 / 技能说明」喂进来，自动完成：
  解析 → 去 Markdown 语法 → 切段 → 去重 → 入库 vault → 更新数据 →（可选）重建索引。

去重规则（对应"重复不加"）：
  - 按段落规范化文本的 sha1 去重；
  - vault 里已经存在的段落直接跳过，不重复写入。

用法：
  python ingest.py <文件或目录>
      [--category books|wiki|papers|skills]   # 默认按路径猜，猜不到进 books
      [--topic 主题] [--source 来源] [--license 许可] [--tags "a b c"]
      [--index]     # 入库后重建 BM25 索引
      [--dry-run]   # 只统计，不写盘

示例：
  python ingest.py ~/Downloads/某本书.txt --category books --topic 编程 --index
  python ingest.py skills/teacher-distill/SKILL.md --category skills
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bro import vault

ROOT = os.path.dirname(os.path.abspath(__file__))
VAULT = os.path.join(ROOT, "vault")
SOURCES = os.path.join(ROOT, "data", "sources.json")

FM_TEMPLATE = """---
title: {title}
source: {source}
license: {license}
topic: {topic}
tags: {tags}
---

"""


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _norm(text: str) -> str:
    return " ".join(text.split())


def _existing_hashes() -> set[str]:
    """vault 里所有已入库段落的 sha1。"""
    hashes: set[str] = set()
    for note in vault.scan(VAULT):
        for c in vault.chunk_note(note):
            hashes.add(_sha(_norm(c["text"])))
    return hashes


def _collect(path: str) -> list[str]:
    if os.path.isfile(path):
        return [path] if path.lower().endswith((".md", ".txt")) else []
    out: list[str] = []
    for dp, _, names in os.walk(path):
        for n in sorted(names):
            if n.lower().endswith((".md", ".txt")):
                out.append(os.path.join(dp, n))
    return out


def _guess_category(path: str) -> str:
    p = path.lower()
    if "skill" in p:
        return "skills"
    if "wiki" in p or "百科" in p:
        return "wiki"
    if "paper" in p or "arxiv" in p or "论文" in p:
        return "papers"
    return "books"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-").lower()
    return s or "doc"


def _read(path: str) -> tuple[dict, str]:
    with open(path, encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    if path.lower().endswith(".md"):
        return vault.parse_frontmatter(raw)
    return {}, raw


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="DevAgentbro 知识库自动摄取")
    ap.add_argument("input", help="文件或目录（.md / .txt）")
    ap.add_argument("--category", help="books|wiki|papers|skills（默认按路径猜）")
    ap.add_argument("--topic", default="", help="主题，如：编程命令")
    ap.add_argument("--source", default="", help="来源，如书名或 URL")
    ap.add_argument("--license", default="", help="许可，如 Public domain / CC BY-SA 4.0")
    ap.add_argument("--tags", default="", help="标签，空格分隔")
    ap.add_argument("--index", action="store_true", help="入库后重建 BM25 索引")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写盘")
    ap.add_argument("--skills-only", action="store_true", help="只收 SKILL.md（技能），跳过 references/fonts 等辅助 md")
    args = ap.parse_args(argv)

    inputs = _collect(args.input)
    if args.skills_only:
        inputs = [p for p in inputs if os.path.basename(p) == "SKILL.md"]
    if not inputs:
        print("没有找到可读的 .md/.txt：%s" % args.input)
        return 1

    existing = _existing_hashes()
    total = kept = skipped = 0
    # 每个文件只记一次（要写笔记 / 更新来源用）
    new_docs: list[dict] = []
    seen_docs: set[tuple[str, str]] = set()

    for path in inputs:
        meta, body = _read(path)
        title = meta.get("title") or meta.get("name") or os.path.splitext(os.path.basename(path))[0]
        category = args.category or _guess_category(path)
        topic = args.topic or meta.get("topic", "")
        source = args.source or meta.get("source", "") or title
        license_ = args.license or meta.get("license", "")
        tags = args.tags or meta.get("tags", "")

        note = vault.Note(
            path=os.path.join(category, os.path.basename(path)),
            title=title, body=body, tags=[],
            source=source, license=license_,
        )
        doc_has_new = False
        for c in vault.chunk_note(note):
            total += 1
            h = _sha(_norm(c["text"]))
            if h in existing:
                skipped += 1
                continue
            kept += 1
            existing.add(h)
            doc_has_new = True
        if doc_has_new and (category, title) not in seen_docs:
            seen_docs.add((category, title))
            new_docs.append({"category": category, "title": title, "body": body,
                             "topic": topic, "source": source, "license": license_, "tags": tags})

    # 写盘
    if not args.dry_run:
        for d in new_docs:
            folder = os.path.join(VAULT, d["category"])
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, _slug(d["title"]) + ".md")
            if os.path.exists(dest):
                continue
            fm = FM_TEMPLATE.format(title=d["title"], source=d["source"],
                                    license=d["license"], topic=d["topic"], tags=d["tags"])
            with open(dest, "w", encoding="utf-8", newline="\n") as f:
                f.write(fm + d["body"])
            print("  已入库: %s" % os.path.relpath(dest, ROOT))

        if new_docs:
            srcs = json.load(open(SOURCES, encoding="utf-8")) if os.path.exists(SOURCES) else []
            known_ids = {s.get("id") for s in srcs}
            for d in new_docs:
                sid = _slug(d["title"])
                if sid in known_ids:
                    continue
                known_ids.add(sid)
                srcs.append({"id": sid, "title": d["title"], "kind": d["category"],
                             "url": "", "license": d["license"], "topic": d["topic"], "tags": d["tags"]})
            with open(SOURCES, "w", encoding="utf-8") as f:
                json.dump(srcs, f, ensure_ascii=False, indent=2)

    print("=" * 44)
    print("输入 %d 个文件" % len(inputs))
    print("总段数 %d · 新增 %d · 跳过重复 %d" % (total, kept, skipped))
    if args.dry_run:
        print("（--dry-run，未写盘）")

    if args.index and not args.dry_run:
        from bro import index as broindex
        chunks = [c for n in vault.scan(VAULT) for c in vault.chunk_note(n)]
        broindex.build(chunks, os.path.join(ROOT, "data", "index.json"))
        print("已重建索引 data/index.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
