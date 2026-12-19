# -*- coding: utf-8 -*-
"""工具执行层：文件读写限定在工作区，命令执行必须审批。"""
import json
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.join(BASE, "workspace")

SAFE_CMDS = ("python", "python3", "pip", "node", "npm", "npx", "git", "pytest")


class ToolError(RuntimeError):
    pass


def _resolve(path):
    """把用户给的路径钉死在工作区内，越界直接拒绝。"""
    p = os.path.abspath(os.path.join(WORKSPACE, path.lstrip("/\\")))
    root = os.path.abspath(WORKSPACE)
    if not (p == root or p.startswith(root + os.sep)):
        raise ToolError("路径越界，只允许写工作区内：" + path)
    return p


def list_dir(args):
    rel = args.get("path") or "."
    p = _resolve(rel)
    if not os.path.isdir(p):
        raise ToolError("不是目录：" + rel)
    rows = []
    for name in sorted(os.listdir(p)):
        full = os.path.join(p, name)
        rows.append({
            "name": name,
            "type": "dir" if os.path.isdir(full) else "file",
            "size": 0 if os.path.isdir(full) else os.path.getsize(full),
        })
    return rows


def read_file(args):
    p = _resolve(args["path"])
    limit = int(args.get("max_chars") or 20000)
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        return f.read(limit)


def write_file(args):
    path = args["path"]
    content = args.get("content", "")
    p = _resolve(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return {"path": path, "bytes": len(content.encode("utf-8"))}


def make_dir(args):
    p = _resolve(args["path"])
    os.makedirs(p, exist_ok=True)
    return {"path": args["path"]}


def run_cmd(args):
    cmd = (args.get("cmd") or "").strip()
    if not cmd:
        raise ToolError("空命令")
    head = cmd.split()[0].lower()
    if not any(head.startswith(x) for x in SAFE_CMDS):
        raise ToolError("只允许执行：" + "、".join(SAFE_CMDS))
    proc = subprocess.run(cmd, shell=True, cwd=WORKSPACE, capture_output=True,
                          timeout=int(args.get("timeout") or 180))
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    return {"exit": proc.returncode, "stdout": out[-4000:], "stderr": err[-2000:]}


def ask_teacher(args):
    """问外部导师模型要思路/示范。注意：会把问题发到导师 API（默认 DeepSeek）。"""
    import teacher
    q = (args.get("question") or "").strip()
    if not q:
        raise ToolError("空问题")
    answer = teacher.ask(q)
    return {"teacher_model": teacher.config()["model"], "answer": answer[:6000]}


def tiana(args):
    """Tiana 连接器：转发给本机 tiana CLI。没装就明确告诉模型，别瞎编。"""
    try:
        proc = subprocess.run("tiana " + (args.get("args") or "--help"), shell=True,
                              capture_output=True, timeout=120)
    except Exception as e:
        raise ToolError("tiana CLI 不可用：" + str(e))
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    if proc.returncode != 0 and not out:
        raise ToolError("tiana 执行失败：" + (err or "无输出"))
    return {"exit": proc.returncode, "output": (out or err)[-4000:]}


REGISTRY = {
    "list_dir": {"fn": list_dir, "need_approval": False,
                 "desc": "列出工作区目录，参数 {path}"},
    "read_file": {"fn": read_file, "need_approval": False,
                  "desc": "读工作区文件，参数 {path, max_chars?}"},
    "write_file": {"fn": write_file, "need_approval": True,
                   "desc": "写文件（会覆盖），参数 {path, content}"},
    "make_dir": {"fn": make_dir, "need_approval": True,
                 "desc": "建目录，参数 {path}"},
    "run_cmd": {"fn": run_cmd, "need_approval": True,
                "desc": "在工作区执行命令，参数 {cmd, timeout?}"},
    "tiana": {"fn": tiana, "need_approval": True,
              "desc": "调用 Tiana CLI（部署/托管），参数 {args}"},
    "ask_teacher": {"fn": ask_teacher, "need_approval": False,
                    "desc": "问外部导师模型（DeepSeek V4.1 Flash）要思路或示范，参数 {question}"},
}


def describe():
    return "\n".join("- {}：{}".format(k, v["desc"]) for k, v in REGISTRY.items())


def execute(name, args):
    if name not in REGISTRY:
        raise ToolError("没有这个工具：" + name)
    return REGISTRY[name]["fn"](args or {})


def needs_approval(name):
    return REGISTRY.get(name, {}).get("need_approval", True)
