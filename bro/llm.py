"""本地模型调用：Ollama /api/chat（也支持任意 OpenAI 兼容 /chat/completions）。"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

OLLAMA = os.environ.get("MENTOR_OLLAMA", "http://127.0.0.1:11434")


def chat(model: str, messages: list[dict], *, json_mode: bool = False, temperature: float = 0.2,
         timeout: int = 180, base: str | None = None) -> str:
    base = (base or OLLAMA).rstrip("/")
    if base.endswith("/v1"):
        url = base + "/chat/completions"
        payload = {"model": model, "messages": messages, "temperature": temperature, "stream": False}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
    else:
        url = base + "/api/chat"
        payload = {"model": model, "messages": messages, "stream": False,
                   "options": {"temperature": temperature, "num_ctx": 8192}}
        if json_mode:
            payload["format"] = "json"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    if "choices" in data:
        return data["choices"][0]["message"]["content"]
    return data.get("message", {}).get("content", "")


def alive(model: str | None = None, base: str | None = None) -> tuple[bool, list[str]]:
    base = (base or OLLAMA).rstrip("/")
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=6) as r:
            tags = json.loads(r.read().decode("utf-8"))
        names = [m["name"] for m in tags.get("models", [])]
        return (True if not model else model in names), names
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, []
