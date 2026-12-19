"""把蒸馏好的知识装成一个 Ollama 模型（ollama create），DevAgentbro 默认就用它。"""
from __future__ import annotations

import json
import os
import subprocess

SYSTEM_TEMPLATE = """你是 DevAgentbro，DevAgent 的“读过书”版本：一个跑在本机的开发智能体，底子来自 {notes} 篇笔记 / {chunks} 段语料：
- 编程与命令行：Linux / Bash 常用命令（ls、grep、sed、awk、chmod、tar、ssh、make）、管道与重定向、正则表达式
- 算术：四则运算、分数、数位与进位、古代算经里的例题
- 二进制：二进制表示、补码、十六进制、IEEE 754 浮点、位运算与进制转换

回答规则：
1. 中文回答，200 字内，先结论后依据；
2. 要命令就给完整、可直接复制运行的一行，别给占位符；
3. 讲二进制换算要点明位权（2 的幂），讲补码要说清“取反加一”；
4. 拿不准或笔记里没有，就说“笔记里没有这条”，不要编。"""


def write_modelfile(path: str, base: str, notes: int, chunks: int) -> str:
    content = (
        f"FROM {base}\n\n"
        'SYSTEM """' + SYSTEM_TEMPLATE.format(notes=notes, chunks=chunks) + '"""\n\n'
        "PARAMETER temperature 0.2\n"
        "PARAMETER num_ctx 8192\n"
        "PARAMETER stop \"</s>\"\n"
    )
    open(path, "w", encoding="utf-8").write(content)
    return path


def create(name: str, modelfile: str, timeout: int = 600) -> dict:
    r = subprocess.run(["ollama", "create", name, "-f", modelfile],
                       capture_output=True, text=True, timeout=timeout)
    return {"ok": r.returncode == 0, "stdout": r.stdout.strip()[-400:], "stderr": r.stderr.strip()[-400:]}


def show(name: str) -> dict:
    r = subprocess.run(["ollama", "show", name, "--modelfile"], capture_output=True, text=True, timeout=60)
    return {"ok": r.returncode == 0, "modelfile": r.stdout[:600], "stderr": r.stderr[:200]}
