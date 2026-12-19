# DevAgentbro

**DevAgent 的“读过书”版本**：同一套本地开发智能体外壳，外加一个用 27 篇公共领域电子书 / 百科蒸馏出来的本地模型 `devagentbro`。纯 Python 标准库，零第三方依赖，模型跑在本机 Ollama，数据不出本机。

- 外壳来自 [DevAgent](https://github.com/xuechuanshan/DevAgent)：写前端、写后端、先看再改、要人点头、技能市场、连接器。
- 内脏换成 `devagentbro`：底子 `qwen2.5:7b`，语料 27 篇 / 3123 段 / 264 万字，蒸馏样本 104 条。

## 语料（全是公共领域或自由许可）

| 来源 | 主题 | 许可 |
|---|---|---|
| Elements of Arithmetic（Gutenberg #68662） | 算数、四则、分数小数 | Public domain |
| 孫子算經（Gutenberg #24038） | 中国古代算题 | Public domain |
| The Number Concept（Gutenberg #16449） | 数制起源、二进制 | Public domain |
| The Puzzle King: Amusing Arithmetic（Gutenberg #52052） | 口算、趣味算术题 | Public domain |
| The Jargon File 2.9.10（Gutenberg #38） | 黑客术语、shell 与命令文化 | Public domain |
| 维基百科（命令）：命令行界面、Unix shell、Bash、ls、grep、管道、sed、AWK、chmod、tar、ssh、正则表达式、Make、环境变量 | 编程命令 | CC BY-SA 4.0 |
| 维基百科（数制）：二进制、位运算、十六进制、二补数、IEEE 754 | 二进制 | CC BY-SA 4.0 |
| 维基百科（算数）：算术、加法、进位 | 算数 | CC BY-SA 4.0 |

抓下来落在 `vault/books/` 与 `vault/wiki/`，每篇笔记 frontmatter 里都写了 `source` 和 `license`。

## 训练链条

```
vault/（Obsidian 笔记）──index──► data/index.json（BM25：中文二元字组 + 英文词 + 中英同义扩写）
                              │
                    teach ────┴──► data/sft.jsonl（104 条 messages 格式样本）
                              │
                    model ────┴──► ollama create devagentbro（同名覆盖，旧模型直接被顶掉）
```

```bash
python bro_cli.py fetch             # 抓语料，写成 Obsidian 笔记
python bro_cli.py stats             # 27 篇 / 3123 段 / 约 264 万字
python bro_cli.py index             # 建 BM25 索引
python bro_cli.py teach --limit 120 # 蒸馏训练样本（老师模型默认 qwen2.5:7b）
python bro_cli.py model             # ollama create devagentbro（同名覆盖）
python bro_cli.py ask "sed 怎么把文件里的 foo 全部换成 bar"
python bro_cli.py eval --limit 6    # 用蒸馏出的题粗评
```

自己的库也可以直接喂：`python bro_cli.py --vault "D:\Notes" index`、再 `teach`、再 `model`。

## 快速开始（跑智能体）

```bash
ollama list                 # 确认有 devagentbro
python app.py               # http://127.0.0.1:7878
```

配置：复制 `config.example.json` 成 `config.json`，`model.name` 已经默认写 `devagentbro`；想换回原版或云端网关，改这一项或用环境变量：

```bash
DEVAGENT_BASE_URL=http://127.0.0.1:11434/v1
DEVAGENT_MODEL=devagentbro
```

工作区在 `workspace/`，工具的所有读写都被钉死在这个目录里，越界直接报错。

## 实测（本机）

| 问题 | 回答（节选） | 出处 |
|---|---|---|
| 用 awk 统计访问日志里每个 IP 出现次数 | `awk '{print $1}' access.log \| awk '{ip[$0]++} END {for(i in ip) print i, ip[i]}'` | `vault/wiki/wiki-awk.md § 计算词频` |
| 十进制 0.1 存成 IEEE 754 单精度为什么有误差 | 0.1 无法用二进制小数精确表示，是循环小数，被截断到 24 位有效位 | `vault/wiki/wiki-ieee754.md` |
| 8 位补码里 -1 为什么是 1111 1111 | 取反加一 → `1111 1111` | `vault/wiki/wiki-twos.md` |
| sed 全文替换 | `sed -i 's/foo/bar/g' fileName` | `vault/wiki/wiki-sed.md` |

自测 6 题（蒸馏题自问自答）：4 题关键词重合度 ≥ 0.25，6 题全部带出处——关键词重合只是粗评，不代表质量。

## 目录

```
app.py / agent.py / llm_client.py / tools.py / skills.py   智能体外壳（与 DevAgent 一致）
web/                    前端页面
skills/                 内置技能（SKILL.md）
bro_cli.py              训练入口：fetch / stats / index / teach / model / ask / eval
bro/                    语料抓取、BM25 检索、蒸馏、Modelfile 生成
vault/                  Obsidian 库（books/ 电子书，wiki/ 百科）
data/                   sources.json / sft.jsonl / index.json
models/Modelfile.bro    devagentbro 的 Modelfile（由 bro_cli.py model 生成）
```

## 边界

- 不是从零预训练，也不改权重：知识靠检索、风格靠蒸馏样本与系统提示。要真微调，`data/sft.jsonl` 就是现成的 messages 数据集，`finetune.py` 能接着跑。
- 只取授权范围内的数据：公共领域电子书 + CC BY-SA 百科，不抓整本受版权保护的商业书。
- 模型仍会胡说：`ask` 强制带出处，读答案先看出处。

## 许可

代码 MIT（沿用 DevAgent）。语料各自沿用原许可，见上表与每篇笔记 frontmatter。
