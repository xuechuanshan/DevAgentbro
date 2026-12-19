"""检索：中文按二元字组切、英文按词切，BM25 排序。纯标准库。"""
from __future__ import annotations

import json
import math
import re
from collections import Counter

WORD_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_\-\.]*")
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    text = text.lower()
    tokens = [w for w in WORD_RE.findall(text) if len(w) > 1]
    tokens += NUM_RE.findall(text)
    cjk = "".join(CJK_RE.findall(text))
    tokens += [cjk[i:i + 2] for i in range(len(cjk) - 1)]
    if len(cjk) == 1:
        tokens.append(cjk)
    return tokens


# 中文提问 → 英文笔记里的同义词。电子书（Gutenberg）原文是英文，
# 不扩一下，中文问题永远检索不到书里的段落。
CN_EN = {
    "乘": ["multiply", "multiplication", "product"],
    "除": ["divide", "division", "quotient"],
    "加": ["addition", "plus", "sum"],
    "减": ["subtract", "subtraction", "minus"],
    "分数": ["fraction", "fractions"],
    "比较": ["compare", "comparison", "greater", "less"],
    "大小": ["greater", "less", "compare"],
    "小数": ["decimal", "decimals"],
    "平方": ["square", "squared"],
    "立方": ["cube", "cubed"],
    "开方": ["root"],
    "根号": ["root"],
    "二进制": ["binary"],
    "注意力": ["attention", "self-attention", "multi-head"],
    "自注意力": ["self-attention", "attention"],
    "并行": ["parallel", "parallelize", "parallelism"],
    "串行": ["sequential", "recurrence"],
    "残差": ["residual", "skip connection"],
    "预训练": ["pre-training", "pretrain", "pretrained"],
    "微调": ["fine-tuning", "finetune"],
    "缩放": ["scaling", "scale", "laws"],
    "少样本": ["few-shot", "in-context"],
    "双向": ["bidirectional"],
    "编码器": ["encoder"],
    "解码器": ["decoder"],
    "位置编码": ["positional encoding"],
    "副热带高压": ["subtropical high", "anticyclone"],
    "季风": ["monsoon"],
    "洋流": ["current", "ocean current"],
    "气旋": ["cyclone", "depression"],
    "板块": ["plate", "tectonic"],
    "沙漠": ["desert", "arid"],
    "降水": ["precipitation", "rainfall"],
    "气候": ["climate"],
    "十进制": ["decimal"],
    "十六进制": ["hexadecimal"],
    "位运算": ["bitwise", "shift"],
    "移位": ["shift"],
    "数位": ["digit", "digits"],
    "进位": ["carry"],
    "余数": ["remainder"],
    "质数": ["prime"],
    "数列": ["series", "progression"],
    "面积": ["area", "square"],
    "英尺": ["foot", "feet", "inch"],
    "命令": ["command"],
    "管道": ["pipe"],
    "重定向": ["redirect"],
    "变量": ["variable"],
    "循环": ["loop"],
    "参数": ["argument", "option"],
    "脚本": ["script"],
    "终端": ["terminal"],
    "目录": ["directory"],
    "文件": ["file"],
    "进程": ["process"],
}


def expand(query: str) -> list[str]:
    """在中文查询后补上英文同义词，让英文电子书也能被检索到。"""
    extra: list[str] = []
    for cn, ens in CN_EN.items():
        if cn in query:
            extra.extend(ens)
    if re.search(r"\d+\s*/\s*\d+", query):      # 形如 1/30 的分数
        extra += ["fraction", "fractions", "compare", "greater", "less"]
    return extra



class Index:
    def __init__(self, chunks: list[dict], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize(c["text"] + " " + c.get("heading", "") + " " + c.get("title", "")) for c in chunks]
        self.lens = [len(d) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        self.tf = [Counter(d) for d in self.docs]
        df: Counter = Counter()
        for tf in self.tf:
            df.update(tf.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - v + 0.5) / (v + 0.5)) for t, v in df.items()}

    def search(self, query: str, k: int = 5) -> list[dict]:
        q = tokenize(query) + expand(query)
        scores = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for t in q:
                if t not in tf:
                    continue
                f = tf[t]
                denom = f + self.k1 * (1 - self.b + self.b * self.lens[i] / (self.avg or 1))
                s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / denom
            if s > 0:
                scores.append((s, i))
        scores.sort(reverse=True)
        out = []
        for s, i in scores[:k]:
            item = dict(self.chunks[i])
            item["score"] = round(s, 3)
            out.append(item)
        return out

    def save(self, path: str) -> None:
        json.dump({"chunks": self.chunks}, open(path, "w", encoding="utf-8"), ensure_ascii=False)

    @classmethod
    def load(cls, path: str) -> "Index":
        return cls(json.load(open(path, encoding="utf-8"))["chunks"])


def build(chunks: list[dict], path: str) -> Index:
    idx = Index(chunks)
    idx.save(path)
    return idx
