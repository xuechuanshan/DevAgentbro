#!/usr/bin/env python3
"""DevAgentbro 本地执行器：把用户这台电脑接到云端网关。

链路：网站/任意 MCP 客户端 → Tiana 函数（/mcp、/api/agent/run）→ 本脚本 → 这台电脑执行 → 结果回传

用法（Windows PowerShell）：
    python bro_agent.py --fn https://ep-xxxx.ep.tianacloud.com --key <AGENT_KEY> --agent iron_x

安全：只有持有 AGENT_KEY 的调用方才能排队命令；脚本不监听任何端口，只主动外连。
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BANNER = "devagentbro-agent/1.0"


def http_json(url: str, payload: dict | None = None, key: str = "", timeout: int = 120, token: str = "") -> dict:
    data = None
    headers = {"X-Agent-Key": key, "User-Agent": BANNER}
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def run_cmd(cmd: str, timeout: int = 600) -> tuple[bool, str]:
    if platform.system() == "Windows":
        argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd]
    else:
        argv = ["/bin/sh", "-lc", cmd]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        out = (p.stdout or "") + (("\n[stderr]\n" + p.stderr) if p.stderr else "")
        return p.returncode == 0, out.strip()
    except subprocess.TimeoutExpired:
        return False, f"超时（>{timeout}s）"
    except Exception as e:  # noqa: BLE001
        return False, f"执行失败：{e}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fn", required=True, help="函数公网地址，如 https://ep-xxx.ep.tianacloud.com")
    ap.add_argument("--key", required=True, help="AGENT_KEY")
    ap.add_argument("--agent", default="default", help="这台电脑的标识")
    ap.add_argument("--token", default="", help="函数入口 Token（Authorization: Bearer ...）")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    base = args.fn.rstrip("/")
    print(f"[{BANNER}] 已连接 {base}，电脑标识 = {args.agent}，等待云端下命令…（Ctrl+C 退出）")
    idle = 0
    while True:
        try:
            qs = urllib.parse.urlencode({"agent": args.agent, "wait": 20})
            data = http_json(f"{base}/api/agent/next?{qs}", key=args.key, timeout=40, token=args.token)
            job = data.get("job")
            if not job:
                idle += 1
                if idle % 15 == 0:
                    print(f"[{BANNER}] 在线待命，已空转 {idle} 轮")
                continue
            idle = 0
            cmd = job.get("cmd", "")
            print(f"[{BANNER}] ← {job['id']}: {cmd[:120]}")
            ok, out = run_cmd(cmd, timeout=args.timeout)
            http_json(f"{base}/api/agent/result", {"id": job["id"], "ok": ok, "output": out}, key=args.key, token=args.token)
            print(f"[{BANNER}] → {job['id']}: {'成功' if ok else '失败'}，{len(out)} 字符")
        except KeyboardInterrupt:
            print("\n已退出")
            return 0
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code}: {e.read()[:200]!r}", file=sys.stderr)
            time.sleep(5)
        except Exception as e:  # noqa: BLE001
            print(f"网络异常：{e}；5 秒后重试", file=sys.stderr)
            time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
