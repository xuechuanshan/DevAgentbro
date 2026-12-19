# -*- coding: utf-8 -*-
"""智能体主循环：模型输出 ```tool 块 → 审批 → 执行 → 回喂 → 继续。"""
import json
import re
import threading
import time
import uuid

import llm_client
import skills as skillsmod
import teacher
import tools

MAX_STEPS = 8

SYSTEM = """你是一个能写前端和后端的开发智能体，在用户本机的工作区里干活。

工作规则：
1 动手前先看清现状：需要时用 list_dir / read_file，别凭空假设文件存在。
2 写代码要能跑：前端给完整可打开的 HTML/CSS/JS，后端给可启动的服务和依赖说明。
3 改完自己验证：能跑的命令就跑（run_cmd），把真实输出当作结论依据，不许声称"应该可以"。
4 涉及部署或托管时用 tiana 工具，CLI 不可用就直说，不要编造成功。
5 回复用中文，简洁，先说结论再列改了什么文件。
6 卡住或不确定做法时，用 ask_teacher 问外部导师模型要思路，再自己动手。

调用工具的唯一格式（一次一个，fence 内必须是合法 JSON）：
```tool
{"tool": "write_file", "args": {"path": "web/index.html", "content": "<html>..."}}
```

可用工具：
%s
"""

TOOL_RE = re.compile(r"```(?:tool|json)?\s*(\{.*?\})\s*```", re.S)
RAW_RE = re.compile(r"\{\s*\"tool\"\s*:\s*\".*?\}\s*$", re.S)

_pending = {}
_pending_lock = threading.Lock()


def _parse_tool(text):
    """模型不一定听话：```tool、```json、甚至裸 JSON 都要认。"""
    text = text or ""
    for m in TOOL_RE.finditer(text):
        try:
            data = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(data, dict) and "tool" in data:
            return data
    m = RAW_RE.search(text.strip())
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict) and "tool" in data:
                return data
        except Exception:
            pass
    return None


def _strip_tool(text):
    """把工具块从最终回复里抹掉，别让用户看到半截 JSON。"""
    cleaned = TOOL_RE.sub("", text or "").strip()
    return cleaned or (text or "").strip()


def _request_approval(tool_name, args, emit, timeout=180):
    """写操作和执行命令要人点一下；超时按拒绝处理。"""
    token = uuid.uuid4().hex[:8]
    ev = threading.Event()
    with _pending_lock:
        _pending[token] = {"event": ev, "ok": False, "tool": tool_name, "args": args}
    emit({"type": "approval", "token": token, "tool": tool_name, "args": _short(args)})
    ev.wait(timeout)
    with _pending_lock:
        rec = _pending.pop(token, None)
    return bool(rec and rec["ok"])


def approve(token, ok):
    with _pending_lock:
        rec = _pending.get(token)
        if not rec:
            return False
        rec["ok"] = bool(ok)
    rec["event"].set()
    return True


def run_turn(user_text, history=None, emit=None):
    """跑一轮对话。emit(event) 用于把过程推给前端；返回 (最终文本, 历史)。"""
    emit = emit or (lambda e: None)
    msgs = list(history or [])
    enabled = [r["id"] for r in skillsmod.catalog() if r["enabled"]]
    system = SYSTEM % tools.describe() + skillsmod.prompt_for(enabled)
    if not msgs:
        msgs.append({"role": "system", "content": system})
        # 导师蒸馏样本当少样本示范：只在新会话开头注入，避免上下文膨胀
        try:
            msgs.extend(teacher.few_shot(user_text, k=2))
        except Exception:
            pass
    msgs.append({"role": "user", "content": user_text})

    final_text = ""
    for step in range(MAX_STEPS):
        try:
            text = llm_client.chat(msgs)
        except llm_client.LLMError as e:
            emit({"type": "error", "message": "模型调用失败：" + str(e)})
            return "", msgs
        call = _parse_tool(text)
        if not call:
            final_text = _strip_tool(text)
            msgs.append({"role": "assistant", "content": final_text})
            emit({"type": "final", "text": final_text})
            break

        name, args = call.get("tool"), call.get("args") or {}
        emit({"type": "tool", "tool": name, "args": _short(args)})
        if tools.needs_approval(name):
            if not _request_approval(name, args, emit):
                msgs.append({"role": "assistant", "content": text})
                msgs.append({"role": "user",
                             "content": "工具 %s 被用户拒绝，换个做法或先说明原因。" % name})
                continue
        try:
            result = tools.execute(name, args)
            payload = json.dumps(result, ensure_ascii=False)[:6000]
        except Exception as e:
            payload = json.dumps({"error": str(e)}, ensure_ascii=False)
        emit({"type": "tool_result", "tool": name, "result": payload[:1200]})
        msgs.append({"role": "assistant", "content": text})
        msgs.append({"role": "user", "content": "工具 %s 返回：\n%s" % (name, payload)})
    else:
        emit({"type": "error", "message": "步数用完了，可能卡在工具循环里"})
    return final_text, msgs


def _short(args):
    out = {}
    for k, v in (args or {}).items():
        s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        out[k] = s[:200] + ("…" if len(s) > 200 else "")
    return out
