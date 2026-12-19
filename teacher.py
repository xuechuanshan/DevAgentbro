# -*- coding: utf-8 -*-
"""导师模式：用外部大模型（默认 DeepSeek V4.1 Flash，模型名 deepseek-flash）当老师，
把它的解题过程蒸馏成训练样本，再让本机的小模型把样本当"记忆"用。

说清楚边界：
- 这里做的是**蒸馏 + 检索式复用**，不是改权重。免费 API 只能当老师，不能替你训练。
- 产出的 data/distill/*.jsonl 是标准 messages 格式，将来有卡可以直接拿去微调
  （LLaMA-Factory / Unsloth 都吃这个格式）。

用法：
    python teacher.py --task "写一个 Flask 记账接口，带 SQLite" --n 5
    python teacher.py --list
"""
import json
import os
import re
import sys
import time

import llm_client

BASE = os.path.dirname(os.path.abspath(__file__))
DISTILL_DIR = os.path.join(BASE, "data", "distill")

TEACHER_SYSTEM = """你是资深工程师，负责给初级开发智能体做示范。
用户给你一个开发任务，你要直接给出可运行的完整方案，不要客套。

必须按下面的格式输出，不要加别的段落：

## 思路
（3 行以内，说清关键决策）

## 文件
文件路径
```语言
完整代码
```

## 验证
（跑什么命令、期望看到什么输出）"""


# 导师网关预设：选一个就能用，环境变量可以再覆盖单个字段
# 用 DEVAGENT_TEACHER_GATEWAY 选，默认 deepseek（官方 DeepSeek V4.1 Flash）
GATEWAYS = {
    "deepseek": {
        "base": "https://api.deepseek.com/v1",
        "model": "deepseek-flash",
        "key": "",
        "note": "DeepSeek 官方，模型 deepseek-flash 就是 V4.1 Flash，需要官方 key",
    },
    "chatanywhere": {
        "base": "https://api.chatanywhere.tech/v1",
        "model": "deepseek-chat",
        "key": "",
        "note": "GitHub 开源项目 chatanywhere/GPT_API_free 的免费中转，key 在其 README 里自助领取",
    },
    "openrouter": {
        "base": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat-v3.1:free",
        "key": "",
        "note": "OpenRouter，带 :free 后缀的 DeepSeek 型号走免费额度",
    },
    "ollama": {
        "base": "http://127.0.0.1:11434/v1",
        "model": "deepseek-r1:32b",
        "key": "ollama",
        "note": "本机 Ollama，不需要 key，白嫖自己的显卡/CPU",
    },
}


def config():
    gw_name = (os.environ.get("DEVAGENT_TEACHER_GATEWAY") or "deepseek").strip().lower()
    gw = GATEWAYS.get(gw_name) or GATEWAYS["deepseek"]
    env_keys = ("DEVAGENT_TEACHER_API_KEY", "DEEPSEEK_API_KEY",
                "OPENAI_API_KEY", "OPENROUTER_API_KEY")
    key = gw.get("key") or ""
    for name in env_keys:
        if os.environ.get(name):
            key = os.environ[name]
            break
    return {
        "gateway": gw_name if gw_name in GATEWAYS else "deepseek",
        "base": (os.environ.get("DEVAGENT_TEACHER_BASE_URL")
                 or gw["base"]).rstrip("/"),
        "model": os.environ.get("DEVAGENT_TEACHER_MODEL") or gw["model"],
        "key": key,
        "temperature": float(os.environ.get("DEVAGENT_TEACHER_TEMP") or 0.7),
    }


def probe():
    """列一下当前网关到底有哪些模型，免得模型名写错还以为是 key 的问题。"""
    cfg = config()
    try:
        req = llm_client.urllib.request.Request(
            cfg["base"] + "/models",
            headers={"Authorization": "Bearer " + cfg["key"]} if cfg["key"] else {})
        with llm_client.urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
        ids = [m.get("id") for m in data.get("data", [])]
    except Exception as e:
        raise llm_client.LLMError("探测失败：%s" % e)
    return cfg, ids


def status():
    cfg = config()
    return {"gateway": cfg["gateway"], "base": cfg["base"], "model": cfg["model"],
            "has_key": bool(cfg["key"]), "samples": len(all_samples()), "dir": DISTILL_DIR}


def ask(prompt, system=TEACHER_SYSTEM, timeout=300):
    """问老师要一份示范。没配 key 时明确报错，不要假装有结果。"""
    cfg = config()
    if not cfg["key"]:
        raise llm_client.LLMError(
            "没有配置导师 API key：设置 DEVAGENT_TEACHER_API_KEY"
            "（或 DEEPSEEK_API_KEY）后再试；想完全免费可以用 "
            "DEVAGENT_TEACHER_GATEWAY=ollama 走本机模型")
    msgs = [{"role": "system", "content": system},
            {"role": "user", "content": prompt}]
    return llm_client.chat(msgs, cfg=cfg, temperature=cfg["temperature"], timeout=timeout)


def _slug(text, n=24):
    s = re.sub(r"[^\w\u4e00-\u9fa5]+", "-", text or "").strip("-")
    return (s[:n] or "task")


def _sample(task, answer, model):
    return {
        "task": task,
        "model": model,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "messages": [
            {"role": "system", "content": "你是能写前端和后端的开发智能体，先给结论再给文件。"},
            {"role": "user", "content": task},
            {"role": "assistant", "content": answer},
        ],
    }


def _save(rows, tag):
    os.makedirs(DISTILL_DIR, exist_ok=True)
    path = os.path.join(DISTILL_DIR, "%s-%s.jsonl" % (time.strftime("%Y%m%d-%H%M%S"), tag))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def distill(task, n=3, variants=None):
    """让老师就同一个任务给 n 份不同角度的示范（默认换难度视角）。"""
    cfg = config()
    variants = variants or [
        "按最简可运行版本做",
        "按生产可用版本做（含错误处理与配置）",
        "按教学版本做（关键处加注释解释为什么）",
        "按面试示范版本做（结构清晰、命名规范）",
        "按最小依赖版本做（只用标准库）",
    ]
    rows = []
    for i in range(max(1, int(n))):
        angle = variants[i % len(variants)]
        answer = ask("任务：%s\n\n这次请%s。" % (task, angle))
        rows.append(_sample(task, answer, cfg["model"]))
    path = _save(rows, _slug(task))
    return path, len(rows)


def all_samples():
    if not os.path.isdir(DISTILL_DIR):
        return []
    out = []
    for name in sorted(os.listdir(DISTILL_DIR)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(DISTILL_DIR, name)
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        out.append(json.loads(line))
        except Exception:
            continue
    return out


def _score(query, task):
    q = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fa5]{2}", (query or "").lower()))
    t = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fa5]{2}", (task or "").lower()))
    if not q or not t:
        return 0
    return len(q & t) / float(len(q))


def few_shot(query, k=2, max_chars=1500):
    """按关键词重合度挑几条蒸馏样本，塞进上下文当少样本示范。"""
    rows = all_samples()
    if not rows:
        return []
    ranked = sorted(rows, key=lambda r: _score(query, r.get("task", "")), reverse=True)
    picked = []
    for r in ranked[:max(0, int(k))]:
        msgs = r.get("messages") or []
        if len(msgs) < 3:
            continue
        picked.append({"role": "user", "content": msgs[1]["content"][:max_chars]})
        picked.append({"role": "assistant", "content": msgs[2]["content"][:max_chars]})
    return picked


def main(argv):
    if "--gateways" in argv:
        for name, gw in GATEWAYS.items():
            print("%-12s %-32s %-34s %s" % (name, gw["base"], gw["model"], gw["note"]))
        return 0
    if "--probe" in argv:
        cfg, ids = probe()
        print("网关 %s：%s" % (cfg["gateway"], cfg["base"]))
        print("当前模型：%s（%s）" % (cfg["model"], "模型在列表里" if cfg["model"] in ids else "不在列表里，可能名字写错"))
        print("可用模型 %d 个：" % len(ids))
        for i in ids[:60]:
            print(" - %s" % i)
        return 0
    if "--list" in argv:
        rows = all_samples()
        print("蒸馏样本：%d 条，目录 %s" % (len(rows), DISTILL_DIR))
        for r in rows[-10:]:
            print(" - [%s] %s" % (r.get("created"), r.get("task", "")[:60]))
        return 0
    task = ""
    if "--task" in argv:
        i = argv.index("--task")
        if i + 1 < len(argv):
            task = argv[i + 1]
    n = 3
    if "--n" in argv:
        i = argv.index("--n")
        if i + 1 < len(argv):
            n = int(argv[i + 1])
    if not task:
        print(__doc__)
        return 1
    cfg = config()
    print("导师：%s / %s" % (cfg["base"], cfg["model"]))
    path, count = distill(task, n)
    print("已生成 %d 条样本：%s" % (count, path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
