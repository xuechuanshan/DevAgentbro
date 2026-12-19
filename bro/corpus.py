"""语料：从公开来源取电子书 / 百科原文，转成 Obsidian 笔记。

只取公共领域（Project Gutenberg）和自由许可（CC BY-SA，维基）的文本；
每个来源的许可写进笔记的 frontmatter 和 data/sources.json。
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

UA = "ObsidianMentor/1.0 (educational corpus builder)"

SOURCES = [
    {
        "id": "gutenberg-44884",
        "title": "The Geography of Strabo, Volume 1",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/44884/pg44884.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "地理",
        "tags": "地理 古典地理学 地形 电子书",
    },
    {
        "id": "gutenberg-50671",
        "title": "Earth Features and Their Meaning",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/50671/pg50671.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "地理",
        "tags": "地理 自然地理 地貌 地质 电子书",
    },
    {
        "id": "gutenberg-67684",
        "title": "Views of Nature",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/67684/pg67684.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "地理",
        "tags": "地理 自然观察 气候 植被 电子书",
    },
    {
        "id": "wiki-geography",
        "title": "地理学",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E5%9C%B0%E7%90%86%E5%AD%A6&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 学科 自然地理 人文地理",
    },
    {
        "id": "wiki-climate",
        "title": "气候",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%B0%94%E5%80%99&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 气候 气温 降水",
    },
    {
        "id": "wiki-monsoon",
        "title": "季风",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E5%AD%A3%E9%A3%8E&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 季风 环流 降水",
    },
    {
        "id": "wiki-extratropical",
        "title": "温带气旋",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%B8%A9%E5%B8%A6%E6%B0%94%E6%97%8B&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 气旋 锋面 天气",
    },
    {
        "id": "wiki-current",
        "title": "洋流",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%B4%8B%E6%B5%81&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 洋流 海洋 气候",
    },
    {
        "id": "wiki-river",
        "title": "河流",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%B2%B3%E6%B5%81&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 河流 地貌 水文",
    },
    {
        "id": "wiki-desert",
        "title": "沙漠",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%B2%99%E6%BC%A0&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 沙漠 干旱 风蚀",
    },
    {
        "id": "wiki-plate",
        "title": "板块构造",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%9D%BF%E5%9D%97%E6%9E%84%E9%80%A0&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 板块 地震 造山",
    },
    {
        "id": "wiki-precip",
        "title": "降水",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E9%99%8D%E6%B0%B4&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "地理",
        "tags": "地理 降水 雨 气候",
    },
    {
        "id": "arxiv-1706.03762",
        "arxiv_id": "1706.03762",
        "title": "Attention Is All You Need",
        "kind": "arxiv",
        "url": "https://ar5iv.labs.arxiv.org/html/1706.03762",
        "license": "arXiv 非独占许可（见论文页）",
        "topic": "论文",
        "tags": "论文 Transformer 注意力 深度学习",
    },
    {
        "id": "arxiv-1810.04805",
        "arxiv_id": "1810.04805",
        "title": "BERT: Pre-training of Deep Bidirectional Transformers",
        "kind": "arxiv",
        "url": "https://ar5iv.labs.arxiv.org/html/1810.04805",
        "license": "arXiv 非独占许可（见论文页）",
        "topic": "论文",
        "tags": "论文 预训练 语言模型 NLP",
    },
    {
        "id": "arxiv-2005.14165",
        "arxiv_id": "2005.14165",
        "title": "Language Models are Few-Shot Learners (GPT-3)",
        "kind": "arxiv",
        "url": "https://ar5iv.labs.arxiv.org/html/2005.14165",
        "license": "arXiv 非独占许可（见论文页）",
        "topic": "论文",
        "tags": "论文 大语言模型 少样本 缩放",
    },
    {
        "id": "arxiv-1512.03385",
        "arxiv_id": "1512.03385",
        "title": "Deep Residual Learning for Image Recognition (ResNet)",
        "kind": "arxiv",
        "url": "https://ar5iv.labs.arxiv.org/html/1512.03385",
        "license": "arXiv 非独占许可（见论文页）",
        "topic": "论文",
        "tags": "论文 残差网络 图像识别 深度学习",
    },
    {
        "id": "gutenberg-68662",
        "title": "Elements of Arithmetic",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/68662/pg68662.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "算数",
        "tags": "算数 四则运算 电子书",
    },
    {
        "id": "gutenberg-24038",
        "title": "孫子算經",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/24038/pg24038.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "算数",
        "tags": "算数 中国古代数学 电子书",
    },
    {
        "id": "gutenberg-16449",
        "title": "The Number Concept: Its Origin and Development",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/16449/pg16449.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "数制",
        "tags": "数制 二进制 计数 电子书",
    },
    {
        "id": "gutenberg-52052",
        "title": "The Puzzle King: Amusing Arithmetic and Curious Problems",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/52052/pg52052.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "算数",
        "tags": "算数 口算 趣味题 电子书",
    },
    {
        "id": "gutenberg-38",
        "title": "The Jargon File 2.9.10",
        "kind": "gutenberg",
        "url": "https://www.gutenberg.org/cache/epub/38/pg38.txt",
        "license": "Public domain (Project Gutenberg)",
        "topic": "编程命令",
        "tags": "编程 术语 shell 命令行 电子书",
    },
    {
        "id": "wiki-sed",
        "title": "sed",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Sed&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "sed 命令 文本替换 编程",
    },
    {
        "id": "wiki-awk",
        "title": "AWK",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=AWK&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "awk 命令 文本处理 编程",
    },
    {
        "id": "wiki-chmod",
        "title": "chmod",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Chmod&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "chmod 权限 命令 编程",
    },
    {
        "id": "wiki-tar",
        "title": "tar",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Tar&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "tar 打包 压缩 命令",
    },
    {
        "id": "wiki-ssh",
        "title": "Secure Shell",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Secure_Shell&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "ssh 远程登录 命令",
    },
    {
        "id": "wiki-regex",
        "title": "正则表达式",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E6%AD%A3%E5%88%99%E8%A1%A8%E8%BE%BE%E5%BC%8F&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "正则表达式 匹配 文本 编程",
    },
    {
        "id": "wiki-make",
        "title": "Make",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Make&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "make 构建 编译 命令",
    },
    {
        "id": "wiki-env",
        "title": "环境变量",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E7%8E%AF%E5%A2%83%E5%8F%98%E9%87%8F&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "环境变量 PATH shell 编程",
    },
    {
        "id": "wiki-hex",
        "title": "十六进制",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E5%8D%81%E5%85%AD%E8%BF%9B%E5%88%B6&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "二进制",
        "tags": "十六进制 数制 位 编程",
    },
    {
        "id": "wiki-twos",
        "title": "二补数",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E8%A1%A5%E7%A0%81&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "二进制",
        "tags": "补码 二进制 负数 编程",
    },
    {
        "id": "wiki-ieee754",
        "title": "IEEE 754",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=IEEE_754&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "二进制",
        "tags": "浮点数 二进制 精度",
    },
    {
        "id": "wiki-add",
        "title": "加法",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E5%8A%A0%E6%B3%95&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "算数",
        "tags": "加法 算数 运算",
    },
    {
        "id": "wiki-carry",
        "title": "进位",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E8%BF%9B%E4%BD%8D&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "算数",
        "tags": "进位 加法 算数",
    },
    {
        "id": "wiki-binary",
        "title": "二进制",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E4%BA%8C%E8%BF%9B%E5%88%B6&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "二进制",
        "tags": "二进制 数制 位",
    },
    {
        "id": "wiki-bitwise",
        "title": "位运算",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E4%BD%8D%E8%BF%90%E7%AE%97&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "二进制",
        "tags": "二进制 位运算 编程",
    },
    {
        "id": "wiki-arithmetic",
        "title": "算术",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E7%AE%97%E6%9C%AF&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "算数",
        "tags": "算数 运算 数学",
    },
    {
        "id": "wiki-cli",
        "title": "命令行界面",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E5%91%BD%E4%BB%A4%E8%A1%8C%E7%95%8C%E9%9D%A2&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "命令行 终端 编程",
    },
    {
        "id": "wiki-shell",
        "title": "Unix shell",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Unix_shell&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "shell 命令行 脚本 编程",
    },
    {
        "id": "wiki-bash",
        "title": "Bash",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Bash&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "bash shell 命令 编程",
    },
    {
        "id": "wiki-ls",
        "title": "ls",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Ls&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "ls 命令 目录 编程",
    },
    {
        "id": "wiki-grep",
        "title": "grep",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=Grep&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "grep 命令 文本 编程",
    },
    {
        "id": "wiki-pipe",
        "title": "管道 (Unix)",
        "kind": "wiki",
        "url": "https://zh.wikipedia.org/w/index.php?title=%E7%AE%A1%E9%81%93_(Unix)&action=raw",
        "license": "CC BY-SA 4.0 (Wikipedia)",
        "topic": "编程命令",
        "tags": "管道 重定向 shell 编程",
    },
]


def fetch(url: str, timeout: int = 40) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def strip_gutenberg(text: str) -> str:
    m = re.search(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", text, re.S | re.I)
    if m:
        text = text[m.end():]
    m = re.search(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK", text, re.S | re.I)
    if m:
        text = text[:m.start()]
    return text.strip()


def clean_wikitext(text: str) -> str:
    text = re.sub(r"<ref[^>]*?/>", "", text)
    text = re.sub(r"<ref.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    for _ in range(6):                      # 嵌套模板
        text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = re.sub(r"\{\|.*?\|\}", "", text, flags=re.S)      # 表格
    text = re.sub(r"\[\[(?:[^\|\]]*\|)?([^\]]+)\]\]", r"\1", text)  # [[a|b]] → b
    text = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", text)
    # 代码类标签留内容、去标签
    text = re.sub(r"</?(?:syntaxhighlight|source|code|pre|tt|kbd|math|nowiki|small|big|span|div|p|br)\b[^>]*>", "", text, flags=re.I)
    text = re.sub(r"'''?", "", text)
    text = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"## \1", text, flags=re.M)
    text = "\n".join(
        ln if ln.startswith("## ") else re.sub(r"^[*#;:]+\s*", "- ", ln)
        for ln in text.splitlines()
    )
    lines = [ln for ln in text.splitlines()
             if not re.match(r"^\s*(\[\[Category|Category:|分类:|\|)", ln)]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_to_text(html: str) -> str:
    """ar5iv 的 HTML → 可读正文：去脚本样式、标签换行、还原实体。"""
    html = re.sub(r"(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>", "", html)
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section|figcaption)>", "\n", html)
    html = re.sub(r"(?i)<h([1-3])[^>]*>", r"\n## ", html)
    html = re.sub(r"(?s)<[^>]+>", "", html)
    html = html.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    html = re.sub(r"&#(\d+);", lambda m: chr(int(m.group(1))), html)
    lines = [ln.rstrip() for ln in html.splitlines()]
    text = "\n".join(ln for ln in lines if ln.strip())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def fetch_arxiv(src: dict) -> str:
    """论文：摘要走 arXiv API，正文走 ar5iv 的 HTML。"""
    aid = src["arxiv_id"]
    meta = fetch("http://export.arxiv.org/api/query?id_list=%s" % aid)
    title = re.search(r"<entry>.*?<title>(.*?)</title>", meta, re.S)
    summary = re.search(r"<summary>(.*?)</summary>", meta, re.S)
    authors = re.findall(r"<name>([^<]+)</name>", meta)
    head = ["## 摘要"]
    if title:
        clean_title = re.sub(r"\s+", " ", title.group(1)).strip()
        head = ["## " + clean_title, "", "作者：" + "、".join(authors[:8]), "", "## 摘要"]
    if summary:
        head.append(re.sub(r"\s+", " ", summary.group(1)).strip())
    body = html_to_text(fetch(src["url"]))
    body = re.sub(r"^## References?.*", "", body, flags=re.S | re.M)   # 参考文献不要
    return "\n".join(head) + "\n\n" + body


def to_note(source: dict, body: str) -> str:
    fm = [
        "---",
        f'title: "{source["title"]}"',
        f'tags: {source["tags"]}',
        f'source: {source["url"]}',
        f'license: "{source["license"]}"',
        f'topic: {source["topic"]}',
        "---",
        "",
        f"# {source['title']}",
        "",
        f"> 主题：{source['topic']} · 来源：{source['url']} · 许可：{source['license']}",
        "",
        body.strip(),
        "",
    ]
    return "\n".join(fm)


def resolve_redirect(url: str, body: str, depth: int = 2) -> str:
    """维基的 action=raw 遇到重定向只返回一行 #REDIRECT，跟着跳过去。"""
    for _ in range(depth):
        m = re.match(r"\s*#\s*(?:REDIRECT|重定向)\s*\[\[([^\]\|#]+)", body, re.I)
        if not m:
            break
        title = m.group(1).strip().replace(" ", "_")
        base = "https://zh.wikipedia.org/w/index.php" if "zh.wikipedia" in url else "https://en.wikipedia.org/w/index.php"
        url = f"{base}?title={urllib.parse.quote(title)}&action=raw"
        body = fetch(url)
    return body


def build(vault: str, data_dir: str, only: list[str] | None = None) -> dict:
    os.makedirs(os.path.join(vault, ".obsidian"), exist_ok=True)
    app_cfg = os.path.join(vault, ".obsidian", "app.json")
    if not os.path.exists(app_cfg):
        open(app_cfg, "w", encoding="utf-8").write('{"attachmentFolderPath":"assets","newLinkFormat":"shortest"}\n')

    report = {"fetched": [], "failed": []}
    for src in SOURCES:
        if only and src["id"] not in only:
            continue
        try:
            raw = fetch(src["url"])
            if src["kind"] == "gutenberg":
                body = strip_gutenberg(raw)
            elif src["kind"] == "arxiv":
                body = fetch_arxiv(src)
            else:
                body = clean_wikitext(resolve_redirect(src["url"], raw))
            if len(body) < 800:
                raise ValueError(f"正文太短（{len(body)} 字符）")
            folder = {"gutenberg": "books", "arxiv": "papers"}.get(src["kind"], "wiki")
            path = os.path.join(vault, folder, src["id"] + ".md")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w", encoding="utf-8").write(to_note(src, body))
            report["fetched"].append({"id": src["id"], "chars": len(body), "path": os.path.relpath(path, vault)})
        except Exception as e:                     # 单个来源失败不影响其他
            report["failed"].append({"id": src["id"], "error": str(e)[:160]})

    os.makedirs(data_dir, exist_ok=True)
    open(os.path.join(data_dir, "sources.json"), "w", encoding="utf-8").write(
        json.dumps(SOURCES, ensure_ascii=False, indent=2))
    return report
