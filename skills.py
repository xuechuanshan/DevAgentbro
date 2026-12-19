# -*- coding: utf-8 -*-
"""技能市场：扫描本机已装的 SKILL.md，读 frontmatter，做启停开关。

不复制、不改动原技能文件，只记录「这次会话要不要把它的正文塞进提示词」。
"""
import json
import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "data", "state.json")

DEFAULT_ROOTS = [
    os.path.join(BASE, "skills"),  # 仓库自带的技能，最优先：自带的自定义技能
    os.path.expandvars(r"%LOCALAPPDATA%\Doubao\User Data\Profile 3\.doubao\agent_mode\workspace\.skills"),
    os.path.expandvars(r"%USERPROFILE%\Doubao\skills"),
    os.path.expandvars(r"%USERPROFILE%\.agents\skills"),
    os.path.expanduser(r"~/.doubao/skills"),
    "/usr/local/share/doubao/skills",
]

SKILL_TEMPLATE = """---
name: {name}
description: {desc}
---

# {title}

## 什么时候用

（写清触发条件：用户说了什么、要做什么事，才走这个技能。一句就够。）

## 怎么做

1. 第一步：跑什么命令、看什么结果
2. 第二步：…
3. 第三步：…

## 边界

- 做不到什么，要提前跟用户说清
- 哪些操作要人确认

## 产出

（交付什么：文件、链接、报告；放在哪个目录。）
"""


def _roots():
    cfg = os.path.join(BASE, "config.json")
    if os.path.exists(cfg):
        try:
            with open(cfg, encoding="utf-8") as f:
                custom = json.load(f).get("skill_roots") or []
            if custom:
                return custom
        except Exception:
            pass
    return [r for r in DEFAULT_ROOTS if r and os.path.isdir(r)]


def _frontmatter(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(4000)
    except Exception:
        return {}
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def _read_state():
    if not os.path.exists(STATE):
        return {"enabled": []}
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"enabled": []}


def _write_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def catalog():
    """返回技能清单：[{id, name, description, path, root, enabled}]"""
    state = _read_state()
    enabled = set(state.get("enabled") or [])
    rows = []
    seen = set()
    for root in _roots():
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            skill_md = os.path.join(root, name, "SKILL.md")
            if not os.path.isfile(skill_md) or skill_md in seen:
                continue
            seen.add(skill_md)
            meta = _frontmatter(skill_md)
            rows.append({
                "id": meta.get("name") or name,
                "name": meta.get("name") or name,
                "description": (meta.get("description") or "")[:300],
                "path": skill_md,
                "root": os.path.basename(root),
                "enabled": (meta.get("name") or name) in enabled,
            })
    rows.sort(key=lambda r: (not r["enabled"], r["name"]))
    return rows


def toggle(skill_id, on):
    state = _read_state()
    cur = set(state.get("enabled") or [])
    if on:
        cur.add(skill_id)
    else:
        cur.discard(skill_id)
    state["enabled"] = sorted(cur)
    _write_state(state)
    return state["enabled"]


def plugin_catalog():
    """插件/连接器清单：内置工具 + 外部 CLI 连接器。"""
    plugins = []
    for pid, label, probe in (
        ("tiana", "Tiana Cloud（部署/托管）", "tiana"),
        ("github", "GitHub（推送/仓库）", "git"),
        ("ollama", "Ollama（本地模型）", None),
    ):
        installed = True
        if probe:
            from shutil import which
            installed = which(probe) is not None
        plugins.append({"id": pid, "name": label, "installed": installed,
                        "note": "" if installed else "本机没找到 " + str(probe)})
    return plugins


def prompt_for(enabled_ids):
    """把启用技能的正文拼进系统提示词（每个技能截断，别撑爆上下文）。"""
    if not enabled_ids:
        return ""
    chunks = []
    for row in catalog():
        if not row["enabled"]:
            continue
        try:
            with open(row["path"], encoding="utf-8", errors="replace") as f:
                body = f.read(3000)
        except Exception:
            continue
        chunks.append("### 技能：{}\n{}".format(row["name"], body))
    if not chunks:
        return ""
    return "\n\n可用技能（按需遵守其中流程）：\n" + "\n\n".join(chunks)


def new_skill(name, desc="", root=None):
    """在当前仓库的 skills/ 下建一个新技能目录（不覆盖已有）。"""
    root = root or os.path.join(BASE, "skills")
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-").lower()
    if not safe:
        raise ValueError("技能名不能为空")
    folder = os.path.join(root, safe)
    path = os.path.join(folder, "SKILL.md")
    if os.path.exists(path):
        raise FileExistsError("技能已存在：%s" % path)
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(SKILL_TEMPLATE.format(name=safe, title=safe, desc=desc or "一句话说明这个技能干什么、什么时候用"))
    return path


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__ or "用法：python skills.py list|on <id>|off <id>|new <name> [描述]")
        print("  list        列出扫描到的技能（仓库自带 + 本机已装）")
        print("  on/off id   启停某个技能")
        print("  new name    在 skills/ 下新建一个自定义技能")
        return 0
    cmd = argv[0]
    if cmd == "list":
        rows = catalog()
        print("共 %d 个技能，" % len(rows))
        for r in rows:
            print(" %s %-28s [%s] %s" % ("●" if r["enabled"] else "○", r["id"], r["root"], r["description"][:60]))
        return 0
    if cmd in ("on", "off") and len(argv) > 1:
        state = toggle(argv[1], cmd == "on")
        print("已启用：%s" % ", ".join(state) if state else "已全部关闭")
        return 0
    if cmd == "new" and len(argv) > 1:
        desc = " ".join(argv[2:]) if len(argv) > 2 else ""
        path = new_skill(argv[1], desc)
        print("已创建 %s" % path)
        print("填好里面的「什么时候用 / 怎么做 / 边界」，再到界面里打开它即可。")
        return 0
    print("不认识的命令：%s" % cmd)
    return 1


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
