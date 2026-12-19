# -*- coding: utf-8 -*-
"""OpenAI 兼容模型客户端：Ollama / 任意兼容网关都走这里。"""
import json
import os
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def config():
    return {
        "base": (os.environ.get("DEVAGENT_BASE_URL")
                 or os.environ.get("AITRAIN_BASE_URL")
                 or "http://127.0.0.1:11434/v1").rstrip("/"),
        "model": os.environ.get("DEVAGENT_MODEL") or "qwen2.5:7b",
        "key": os.environ.get("DEVAGENT_API_KEY")
               or os.environ.get("OPENAI_API_KEY") or "",
        "temperature": float(os.environ.get("DEVAGENT_TEMP") or 0.3),
    }


def chat(messages, cfg=None, temperature=None, timeout=600, retries=2):
    cfg = cfg or config()
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": cfg["temperature"] if temperature is None else temperature,
        "stream": False,
    }
    headers = {"Content-Type": "application/json"}
    if cfg["key"]:
        headers["Authorization"] = "Bearer " + cfg["key"]
    url = cfg["base"] + "/chat/completions"
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
            msg = data["choices"][0]["message"]
            return msg.get("content") or ""
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:300]
            last = "HTTP {} {}".format(e.code, detail)
            if e.code in (429, 500, 502, 503, 504):
                continue
            raise LLMError(last)
        except Exception as e:
            last = str(e)
    raise LLMError(last or "调用失败")


def health(cfg=None):
    cfg = cfg or config()
    try:
        with urllib.request.urlopen(cfg["base"] + "/models", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
        return [m.get("id") for m in data.get("data", [])]
    except Exception as e:
        raise LLMError(str(e))
