"""DevAgentbro 网页版服务端（纯标准库）。

一条链路：用户 → 网站（本服务托管的单页）→ 服务器（本服务）→ MCP（本服务的 /mcp 端点）→ 用户
- 网站：`static/index.html`
- 服务器：`/api/*`，走本地 Ollama 的 devagentbro 模型 + BM25 检索
- MCP：`POST /mcp`，JSON-RPC 2.0（initialize / tools/list / tools/call），可被任何 MCP 客户端接
- 付费：没有有效许可证时 /api/chat 与 /mcp 的 tools/call 一律 402

启动：python webapp/server.py [--port 8790]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, ROOT)

from bro import ask as askmod, index as indexmod, license as lic, vault  # noqa: E402

STATIC = os.path.join(BASE, "static")
DATA = os.path.join(ROOT, "data")
VAULT = os.path.join(ROOT, "vault")
MODEL = os.environ.get("DEVAGENTBRO_MODEL") or "devagentbro"

_LOCK = threading.Lock()
_IDX = {"obj": None, "mtime": 0}


def get_index():
    """索引只建一次，文件变了再重建。"""
    path = os.path.join(DATA, "index.json")
    mtime = os.path.getmtime(path) if os.path.exists(path) else 0
    with _LOCK:
        if _IDX["obj"] is None or _IDX["mtime"] != mtime:
            if not os.path.exists(path):
                chunks = [c for n in vault.scan(VAULT) for c in vault.chunk_note(n)]
                indexmod.build(chunks, path)
                mtime = os.path.getmtime(path)
            _IDX["obj"] = indexmod.Index.load(path)
            _IDX["mtime"] = mtime
        return _IDX["obj"]


def corpus_stats():
    st = vault.stats(VAULT)
    return {"notes": st["notes"], "chunks": st["chunks"], "chars": st["chars"]}


TOOLS = [
    {
        "name": "ask_mentor",
        "description": "用本地 devagentbro 模型回答问题，带语料出处（编程命令 / 算数 / 二进制 / 地理 / 论文）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "中文提问"},
                "k": {"type": "integer", "description": "检索几段，默认 4", "minimum": 1, "maximum": 10},
            },
            "required": ["question"],
        },
    },
    {
        "name": "search_corpus",
        "description": "只做检索，不算答案：返回命中的笔记小节和原文片段",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_note",
        "description": "读一篇笔记的原文（路径形如 wiki/wiki-sed.md、papers/arxiv-1706.03762.md）",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "list_notes",
        "description": "列出库里的笔记（可按科目过滤：编程命令 / 算数 / 二进制 / 地理 / 论文）",
        "inputSchema": {"type": "object", "properties": {"topic": {"type": "string"}}},
    },
    {
        "name": "corpus_stats",
        "description": "库统计：篇数、段数、字数",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "license_status",
        "description": "当前许可证状态：套餐、邮箱、剩余天数",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _note_topic(path: str) -> str:
    full = os.path.join(VAULT, path)
    try:
        with open(full, encoding="utf-8") as f:
            head = f.read(600)
    except OSError:
        return ""
    m = __import__("re").search(r"^topic:\s*(.+)$", head, __import__("re").M)
    return m.group(1).strip().strip('"') if m else ""


def _safe_note(path: str) -> str:
    full = os.path.normpath(os.path.join(VAULT, path))
    if not full.startswith(os.path.normpath(VAULT) + os.sep):
        raise ValueError("越界路径")
    if not os.path.exists(full):
        raise ValueError("笔记不存在：%s" % path)
    return open(full, encoding="utf-8").read()


def call_tool(name: str, args: dict) -> dict:
    if name == "ask_mentor":
        q = (args.get("question") or "").strip()
        if not q:
            raise ValueError("question 不能为空")
        res = askmod.ask(get_index(), q, model=MODEL, k=int(args.get("k") or 4))
        return {"content": [{"type": "text", "text": res["answer"]}],
                "structuredContent": {"answer": res["answer"], "citations": res["citations"]}}
    if name == "search_corpus":
        q = (args.get("query") or "").strip()
        if not q:
            raise ValueError("query 不能为空")
        hits = get_index().search(q, int(args.get("k") or 4))
        rows = [{"path": h["path"], "heading": h.get("heading", ""), "score": round(h.get("score", 0), 2),
                 "text": (h.get("text") or "")[:600]} for h in hits]
        return {"content": [{"type": "text", "text": json.dumps(rows, ensure_ascii=False, indent=2)}],
                "structuredContent": {"hits": rows}}
    if name == "read_note":
        text = _safe_note(args.get("path") or "")
        return {"content": [{"type": "text", "text": text[:8000]}],
                "structuredContent": {"path": args.get("path"), "chars": len(text)}}
    if name == "list_notes":
        topic = (args.get("topic") or "").strip()
        rows = []
        for n in vault.scan(VAULT):
            tp = _note_topic(n.path)
            if topic and tp != topic:
                continue
            rows.append({"path": n.path, "title": n.title, "topic": tp})
        return {"content": [{"type": "text", "text": json.dumps(rows, ensure_ascii=False, indent=2)}],
                "structuredContent": {"notes": rows, "count": len(rows)}}
    if name == "corpus_stats":
        st = corpus_stats()
        return {"content": [{"type": "text", "text": json.dumps(st, ensure_ascii=False)}], "structuredContent": st}
    if name == "license_status":
        st = lic.check()
        if not st["ok"]:
            raise PermissionError(st.get("reason", "未授权"))
        info = st["info"]
        return {"content": [{"type": "text", "text": json.dumps(info, ensure_ascii=False)}], "structuredContent": info}
    raise ValueError("未知工具：%s" % name)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        pass

    # ---------- 基础 ----------
    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type, mcp-session-id")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---------- 路由 ----------
    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._file("index.html")
        if path == "/api/status":
            st = lic.check()
            return self._json({
                "ok": True,
                "license": ({"active": True, **{k: st["info"].get(k) for k in ("email", "plan", "days_left")}}
                            if st["ok"] else {"active": False, "reason": st.get("reason")}),
                "model": MODEL,
                "corpus": corpus_stats(),
                "mcp": {"endpoint": "/mcp", "tools": [t["name"] for t in TOOLS]},
            })
        if path.startswith("/static/"):
            return self._file(path[len("/static/"):])
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        body = self._body()
        if path == "/api/chat":
            st = lic.check()
            if not st["ok"]:
                return self._json({"error": "需要许可证", "detail": st.get("reason"), "buy": lic.BUY_URL}, 402)
            q = (body.get("question") or body.get("text") or "").strip()
            if not q:
                return self._json({"error": "question 不能为空"}, 400)
            t0 = time.time()
            try:
                res = askmod.ask(get_index(), q, model=MODEL, k=int(body.get("k") or 4))
            except Exception as e:  # noqa: BLE001
                return self._json({"error": str(e)[:300]}, 500)
            return self._json({"answer": res["answer"], "citations": res["citations"],
                               "hits": [{"path": h["path"], "heading": h.get("heading", "")} for h in res["hits"]],
                               "seconds": round(time.time() - t0, 2)})
        if path == "/mcp":
            return self._mcp(body)
        return self._json({"error": "not found"}, 404)

    def _file(self, rel: str):
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(os.path.normpath(STATIC)):
            return self._json({"error": "bad path"}, 400)
        if not os.path.exists(full):
            return self._json({"error": "not found"}, 404)
        ctype = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8",
                 "css": "text/css; charset=utf-8", "png": "image/png", "svg": "image/svg+xml"}.get(
            full.rsplit(".", 1)[-1], "application/octet-stream")
        self._send(200, open(full, "rb").read(), ctype)

    # ---------- MCP ----------
    def _mcp(self, body: dict):
        mid = body.get("id")
        method = body.get("method") or ""
        params = body.get("params") or {}

        def ok(result):
            return self._json({"jsonrpc": "2.0", "id": mid, "result": result})

        def err(code, msg):
            return self._json({"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": msg}})

        if method == "initialize":
            return ok({
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "devagentbro", "version": "1.0.0"},
                "instructions": "DevAgentbro 知识库：编程命令、算数、二进制、地理、论文。先用 tools/list 看工具。",
            })
        if method in ("notifications/initialized", "ping"):
            return ok({})
        if method == "tools/list":
            return ok({"tools": TOOLS})
        if method == "tools/call":
            name = params.get("name") or ""
            args = params.get("arguments") or {}
            if name != "license_status":
                st = lic.check()
                if not st["ok"]:
                    return err(-32003, "需要许可证：%s（%s）" % (st.get("reason"), lic.BUY_URL))
            try:
                return ok(call_tool(name, args))
            except PermissionError as e:
                return err(-32003, str(e))
            except Exception as e:  # noqa: BLE001
                return err(-32602, str(e)[:300])
        return err(-32601, "未知方法：%s" % method)


def main() -> int:
    p = argparse.ArgumentParser(description="DevAgentbro 网页版服务端")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8790))
    p.add_argument("--host", default=os.environ.get("HOST") or "127.0.0.1")
    a = p.parse_args()
    st = lic.check()
    print("许可证： %s" % ("已授权（%s · %s · 剩 %s 天）" % (st["info"].get("email"), st["info"].get("plan"),
                                                          st["info"].get("days_left")) if st["ok"] else "未授权（网页可看，问答与 MCP 会 402）"))
    print("网页：   http://%s:%d/" % (a.host, a.port))
    print("MCP：    http://%s:%d/mcp（JSON-RPC 2.0）" % (a.host, a.port))
    print("模型：   %s" % MODEL)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
