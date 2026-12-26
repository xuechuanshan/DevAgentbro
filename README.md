# DevAgentbro

**DevAgent 的“读过书”版本，付费软件。** 同一套本地开发智能体外壳，外加一个用 43 篇公共领域电子书 / 百科 / 论文蒸馏出来的本地模型 `devagentbro`。纯 Python 标准库，零第三方依赖，模型跑在本机 Ollama，数据不出本机。

- 外壳来自 [DevAgent](https://github.com/xuechuanshan/DevAgent)：写前端、写后端、先看再改、要人点头、技能市场、连接器。
- 内脏是 `devagentbro`：底子 `qwen2.5:7b`，语料 43 篇 / 8208 段 / 705 万字（编程命令、算数、二进制、地理、论文五科），蒸馏样本 131 条。
- **要许可证才能跑**：价格与购买方式见 [PRICING.md](PRICING.md)（个人版 ¥99/年，团队版 ¥399/年）。

## 下载

```bash
# 方式一：git clone（推荐，能跟随更新）
git clone https://github.com/xuechuanshan/DevAgentbro.git
cd DevAgentbro

# 方式二：GitHub 仓库主页 → Code → Download ZIP，解压即可
```

两种方式任选：`git clone` 以后 `git pull` 一键更新；不想装 git 就直接下 ZIP 解压。仓库里已带一个成品知识库 `vault/`（技能 / 书 / 百科 / 论文）和摄取工具 `ingest.py`，下下来即可用。

## 付费闸门

| 命令 | 是否要许可证 |
|---|---|
| `bro_cli.py fetch / stats / index / doctor` | 不要（抓语料、看统计、自检随便跑） |
| `bro_cli.py teach / model / ask / eval` | **要**（蒸馏、建模型、提问、自测） |
| `python app.py`（起智能体服务） | **要**（没有有效 key 直接不启动，退出码 2） |

```bash
# 1 买 key（见 PRICING.md），存成 license.key 或设环境变量
$env:DEVAGENTBRO_LICENSE="DBRO1...."     # Windows PowerShell
export DEVAGENTBRO_LICENSE="DBRO1...."   # Linux / macOS

# 2 看状态
python tools/issue_license.py --show
# 状态：已授权
#   you@example.com · team · 剩 365 天
```

许可证是 Ed25519 签名的字符串，仓库里只有公钥 `license.pub`，私钥只在卖家机器上（`license.sk`，已 gitignore）。改一个字符就验不过，也没法自己造 key。校验只算本地时间和签名，不联网、不上报。

## 语料（43 篇，全部公共领域或自由许可）

| 科目 | 来源 | 许可 |
|---|---|---|
| 编程命令 | The Jargon File 2.9.10（Gutenberg #38）+ 维基 14 篇（命令行界面、Unix shell、Bash、ls、grep、管道、sed、AWK、chmod、tar、ssh、正则表达式、Make、环境变量） | Public domain / CC BY-SA 4.0 |
| 算数 | Elements of Arithmetic（#68662）、孫子算經（#24038）、The Puzzle King（#52052）+ 维基（算术、加法、进位） | Public domain / CC BY-SA 4.0 |
| 二进制 | The Number Concept（#16449）+ 维基（二进制、位运算、十六进制、二补数、IEEE 754） | Public domain / CC BY-SA 4.0 |
| 地理 | Strabo《地理学》第 1 卷（#44884）、Earth Features and Their Meaning（#50671）、Views of Nature（#67684）+ 维基（地理学、气候、季风、温带气旋、洋流、河流、沙漠、板块构造、降水） | Public domain / CC BY-SA 4.0 |
| 论文 | Attention Is All You Need（1706.03762）、BERT（1810.04805）、GPT-3（2005.14165）、ResNet（1512.03385），正文取自 ar5iv | arXiv 非独占许可 |

抓下来落在 `vault/books/`、`vault/wiki/`、`vault/papers/`，每篇笔记 frontmatter 里都写了 `source` 和 `license`。

## 训练链条

```
vault/（Obsidian 笔记）──index──► data/index.json（BM25：中文二元字组 + 英文词 + 中英同义扩写）
                              │
                    teach ────┴──► data/sft.jsonl（131 条 messages 格式样本，要许可证）
                              │
                    model ────┴──► ollama create devagentbro（同名覆盖，旧模型直接被顶掉）
```

```bash
python bro_cli.py fetch              # 43 个来源，抓成 Obsidian 笔记
python bro_cli.py stats              # 43 篇 / 8208 段 / 约 705 万字
python bro_cli.py index              # 建 BM25 索引
python bro_cli.py teach --limit 160  # 蒸馏训练样本（要许可证）
python bro_cli.py model              # ollama create devagentbro（要许可证，同名覆盖）
python bro_cli.py ask "为什么副热带高压带干燥"
```

自己的库也能喂：`python bro_cli.py --vault "D:\Notes" index`，再 `teach`、再 `model`。

## 怎么喂数据（ingest.py）

把书 / 文档 / 技能说明喂进 `vault/`，自动完成 解析 → 切段 → 去重 → 入库 → 更新来源，可选重建索引。

```bash
python ingest.py <文件或目录> [选项]
```

| 选项 | 说明 |
|---|---|
| `--category books\|wiki\|papers\|skills` | 入库分类，不填按路径猜 |
| `--topic 主题` | 主题，如「编程命令」 |
| `--source 来源` | 来源，如书名或 URL |
| `--license 许可` | 许可，如 Public domain / CC BY-SA 4.0 / MIT |
| `--tags "a b c"` | 标签，空格分隔 |
| `--index` | 入库后重建 BM25 索引 |
| `--dry-run` | 只统计不写盘 |
| `--skills-only` | 只收 SKILL.md，跳过 references/fonts 等辅助文件 |

### 示例

```bash
# 喂一本书
python ingest.py ~/Downloads/某本书.txt --category books --topic 编程 --source "书名" --license "CC0" --index

# 喂一个百科词条
python ingest.py ./某词条.md --category wiki --topic 地理 --license "CC BY-SA 4.0" --index

# 喂一篇论文
python ingest.py ./paper.txt --category papers --topic 注意力 --source "arXiv:1706.03762" --license "arXiv 非独占" --index

# 喂一个技能仓库（只收 SKILL.md）
python ingest.py ./某技能仓库 --skills-only --category skills --source "仓库 URL" --license "MIT" --index
```

### 去重规则（重复不加）

- 按段落规范化文本的 sha1 去重；
- `vault/` 里已存在的段落直接跳过，不重复写入；
- 跑完打印「总段数 · 新增 · 跳过重复」统计。

### 喂数据边界

只喂许可明确的内容：MIT / Apache-2.0 / CC / 公有领域 / arXiv 非独占；平台专有、无许可内容不要喂进开源仓库。

## 快速开始（跑智能体）

```bash
ollama list           # 确认有 devagentbro
python app.py         # http://127.0.0.1:7878，没证会直接打印付费提示并退出
```

配置：复制 `config.example.json` 成 `config.json`，`model.name` 默认 `devagentbro`；换回原版或云端网关改这一项，或用环境变量：

```bash
DEVAGENT_BASE_URL=http://127.0.0.1:11434/v1
DEVAGENT_MODEL=devagentbro
```

工作区在 `workspace/`，工具的所有读写都被钉死在这个目录里，越界直接报错。

## 实测（本机）

| 问题 | 回答（节选） | 出处 |
|---|---|---|
| 用 awk 统计访问日志里每个 IP 出现次数 | `awk '{print $1}' access.log \| awk '{ip[$0]++} END {for(i in ip) print i, ip[i]}'` | `vault/wiki/wiki-awk.md § 计算词频` |
| 十进制 0.1 存成 IEEE 754 单精度为什么有误差 | 0.1 是二进制循环小数，被截断到 24 位有效位 | `vault/wiki/wiki-ieee754.md` |
| 8 位补码里 -1 为什么是 1111 1111 | 取反加一 → `1111 1111` | `vault/wiki/wiki-twos.md` |
| Transformer 的注意力为什么能并行 | 一次矩阵乘法算出全部位置权重，不用按时间步递推 | `vault/papers/arxiv-1706.03762.md` |

12 个单测覆盖：语料许可字段、五科覆盖、Gutenberg 头尾剥离、按二级标题切段、库统计、Modelfile 人格、许可证签发 / 篡改 / 过期 / 他人私钥签发 / 格式错误。

## 目录

```
app.py / agent.py / llm_client.py / tools.py / skills.py   智能体外壳（与 DevAgent 一致，启动前查许可证）
web/                    前端页面
skills/                 内置技能（SKILL.md）
bro_cli.py              训练入口（付费命令自动过闸门）
bro/                    语料抓取、BM25 检索、蒸馏、Modelfile 生成
bro/license.py          许可证：Ed25519 验签、计划表、付费提示
bro/ed25519.py          纯标准库 Ed25519（RFC 8032 向量校验过）
tools/issue_license.py  卖家侧签发 / 校验工具（--init / --issue / --verify / --show）
PRICING.md              价格、购买流程、退款说明
vault/                  Obsidian 库（books/ 电子书，wiki/ 百科，papers/ 论文）
data/                   sources.json / sft.jsonl / index.json
models/Modelfile.bro    devagentbro 的 Modelfile
```

## 边界

- 不是从零预训练，也不改权重：知识靠检索、风格靠蒸馏样本与系统提示。要真微调，`data/sft.jsonl` 是现成的 messages 数据集，`finetune.py` 能接着跑。
- 只取授权范围内的数据：公共领域电子书、CC BY-SA 百科、arXiv 论文，不抓整本受版权保护的商业书。
- 模型仍会胡说：`ask` 强制带出处，读答案先看出处。
- 许可证是离线签名校验，不做硬件绑定；防的是随手复制 key，不是铁了心的破解。

## 许可

代码 MIT（沿用 DevAgent）。语料各自沿用原许可，见上表与每篇笔记 frontmatter。
