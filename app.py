# -*- coding: utf-8 -*-
"""DevAgent 本地服务：一个标准库 HTTP 服务，前端是单页应用。

启动：python app.py  然后打开 http://127.0.0.1:7878
"""
import json
import os
import queue
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import agent
import llm_client
import skills as skillsmod
import teacher
import tools
from bro import license as brolic

JOBS = {}
JOBS_LOCK = threading.Lock()

BASE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(BASE, "web")
PORT = int(os.environ.get("DEVAGENT_PORT") or 7878)

SESSIONS = {}
SESS_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ---------- 基础响应 ----------
    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _text(self, text, ctype="text/html; charset=utf-8", code=200):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # ---------- 路由 ----------
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._text(open(os.path.join(WEB, "index.html"), encoding="utf-8").read())
        if path == "/api/health":
            cfg = llm_client.config()
            try:
                models = llm_client.health(cfg)
                return self._json({"ok": True, "base": cfg["base"],
                                   "model": cfg["model"], "models": models})
            except llm_client.LLMError as e:
                return self._json({"ok": False, "base": cfg["base"],
                                   "model": cfg["model"], "error": str(e)})
        if path == "/api/skills":
            return self._json({"skills": skillsmod.catalog(),
                               "plugins": skillsmod.plugin_catalog()})
        if path == "/api/config":
            cfg = llm_client.config()
            return self._json({"base": cfg["base"], "model": cfg["model"],
                               "workspace": tools.WORKSPACE,
                               "has_key": bool(cfg["key"])})
        if path == "/api/teacher":
            return self._json(teacher.status())
        if path == "/api/teacher/jobs":
            with JOBS_LOCK:
                return self._json({"jobs": list(JOBS.values())[-20:]})
        if path == "/api/teacher/samples":
            rows = teacher.all_samples()
            return self._json({"count": len(rows),
                               "items": [{"task": r.get("task"), "created": r.get("created"),
                                          "model": r.get("model")} for r in rows[-30:]]})
        return self._text("not found", "text/plain", 404)

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._body()
        if path == "/api/skills/toggle":
            sid = body.get("id")
            if not sid:
                return self._json({"error": "缺 id"}, 400)
            enabled = skillsmod.toggle(sid, bool(body.get("on")))
            return self._json({"enabled": enabled})
        if path == "/api/approve":
            ok = agent.approve(body.get("token"), body.get("ok"))
            return self._json({"ok": ok})
        if path == "/api/chat":
            return self._chat(body)
        if path == "/api/teacher/distill":
            return self._distill(body)
        return self._json({"error": "not found"}, 404)

    # ---------- 导师蒸馏 ----------
    def _distill(self, body):
        task = (body.get("task") or "").strip()
        if not task:
            return self._json({"error": "缺 task"}, 400)
        n = max(1, min(5, int(body.get("n") or 3)))
        job_id = uuid.uuid4().hex[:8]
        rec = {"id": job_id, "task": task, "n": n, "state": "running",
               "created": time.strftime("%H:%M:%S")}
        with JOBS_LOCK:
            JOBS[job_id] = rec

        def worker():
            try:
                path, count = teacher.distill(task, n)
                rec.update({"state": "done", "path": path, "count": count})
            except Exception as e:  # noqa: BLE001
                rec.update({"state": "error", "error": str(e)})

        threading.Thread(target=worker, daemon=True).start()
        return self._json({"job": rec})

    # ---------- 流式对话 ----------
    def _chat(self, body):
        text = (body.get("text") or "").strip()
        sid = body.get("session") or "default"
        if not text:
            return self._json({"error": "空消息"}, 400)
        with SESS_LOCK:
            history = SESSIONS.get(sid) or []

        q = queue.Queue()

        def worker():
            try:
                final, hist = agent.run_turn(text, history, emit=q.put)
                with SESS_LOCK:
                    SESSIONS[sid] = hist[-40:]
                q.put({"type": "done", "text": final})
            except Exception as e:  # noqa: BLE001
                q.put({"type": "error", "message": str(e)})
            finally:
                q.put(None)

        threading.Thread(target=worker, daemon=True).start()

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        while True:
            item = q.get()
            if item is None:
                break
            try:
                chunk = "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()
            except Exception:
                break
        try:
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except Exception:
            pass


def main():
    gate = brolic.check()
    if not gate["ok"]:
        print(brolic.paywall_text(gate.get("reason", "")))
        print("\nDevAgentbro 已锁定：没有有效许可证，服务不启动。")
        return 2
    info = gate["info"]
    print("许可证： %s / %s / 剩 %s 天" % (info.get("email"), info.get("plan"), info.get("days_left")))
    os.makedirs(tools.WORKSPACE, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    cfg = llm_client.config()
    print("DevAgent 启动： http://127.0.0.1:%d" % PORT)
    print("模型通道： %s / %s" % (cfg["base"], cfg["model"]))
    print("工作区：   %s" % tools.WORKSPACE)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    raise SystemExit(main())

