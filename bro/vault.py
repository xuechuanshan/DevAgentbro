"""Obsidian 库读取：把 .md 笔记拆成可检索的段落。

只读笔记文件；写入只发生在 vault/ 目录里由 fetch 生成的笔记。
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field

TAG_RE = re.compile(r"(?:^|\s)#([\w\u4e00-\u9fff/\-]+)")
LINK_RE = re.compile(r"\[\[([^\]\|]+)(?:\|([^\]]+))?\]\]")
CODE_RE = re.compile(r"```.*?```", re.S)
FM_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)


@dataclass
class Note:
    path: str                      # 相对库根的路径
    title: str
    body: str
    tags: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    source: str = ""
    license: str = ""


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = FM_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, text[m.end():]


def strip_markdown(text: str) -> str:
    """去掉语法噪音，保留可训练的正文。代码块原样保留（编程命令要靠它）。"""
    text = LINK_RE.sub(lambda m: m.group(2) or m.group(1), text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)      # 图片
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)  # 链接
    text = re.sub(r"^\s*>\s?", "", text, flags=re.M)       # 引用
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_note(note: Note, size: int = 900, overlap: int = 120) -> list[dict]:
    """按二级标题切，再按长度兜底切；每段带来源信息。"""
    text = strip_markdown(note.body)
    parts: list[tuple[str, str]] = []
    head = note.title
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if buf:
                parts.append((head, "\n".join(buf).strip()))
                buf = []
            head = line[3:].strip() or note.title
        else:
            buf.append(line)
    if buf:
        parts.append((head, "\n".join(buf).strip()))

    out: list[dict] = []
    for head, body in parts:
        body = body.strip()
        if len(body) < 40:
            continue
        start = 0
        while start < len(body):
            piece = body[start:start + size]
            if len(piece.strip()) >= 40:
                out.append({
                    "id": _sha(note.path + "|" + head + "|" + piece[:60]),
                    "path": note.path,
                    "title": note.title,
                    "heading": head,
                    "text": piece.strip(),
                    "tags": note.tags,
                    "source": note.source,
                    "license": note.license,
                })
            if start + size >= len(body):
                break
            start += size - overlap
    return out


def read_note(root: str, path: str) -> Note | None:
    full = os.path.join(root, path)
    try:
        raw = open(full, encoding="utf-8", errors="ignore").read()
    except OSError:
        return None
    meta, body = parse_frontmatter(raw)
    tags = list(dict.fromkeys(meta.get("tags", "").replace(",", " ").split())) if meta.get("tags") else []
    tags += [t for t in TAG_RE.findall(body) if t not in tags]
    return Note(
        path=path,
        title=meta.get("title") or os.path.splitext(os.path.basename(path))[0],
        body=body,
        tags=tags,
        links=list(dict.fromkeys(LINK_RE.findall(body))),
        source=meta.get("source", ""),
        license=meta.get("license", ""),
    )


def scan(root: str) -> list[Note]:
    notes: list[Note] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if not name.lower().endswith(".md"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace("\\", "/")
            note = read_note(root, rel)
            if note:
                notes.append(note)
    return sorted(notes, key=lambda n: n.path)


def stats(root: str) -> dict:
    notes = scan(root)
    chunks = [c for n in notes for c in chunk_note(n)]
    return {
        "notes": len(notes),
        "chunks": len(chunks),
        "chars": sum(len(c["text"]) for c in chunks),
        "with_links": sum(1 for n in notes if n.links),
        "tags": sorted({t for n in notes for t in n.tags})[:20],
    }
