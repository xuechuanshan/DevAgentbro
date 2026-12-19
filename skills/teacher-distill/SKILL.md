---
name: teacher-distill
description: 让云端大模型当老师，为本地小模型生产训练样本：按 5 个视角写示范、存成三段式 messages、清洗成 SFT 数据集。用户说"蒸馏""让大模型教小模型""攒训练数据"时用。
---

# 导师蒸馏

## 什么时候用

需要给本地模型攒高质量样本，但自己没有显卡、也不想从零写训练数据的时候。

## 怎么做

1. 选老师：`DEVAGENT_TEACHER_GATEWAY` 四选一——`deepseek`（官方 `deepseek-flash`）、`chatanywhere`（免费中转）、`openrouter`（`:free` 型号）、`ollama`（本机跑，不需要 key）。
2. 先探一下网关：`python teacher.py --probe`，确认模型名在返回的列表里，别拿 401 当模型不存在。
3. 出样本：`python teacher.py --task "…" --n 3`。同一个任务会给最简版 / 生产版 / 教学版等不同视角，同一句话要 5 份一模一样的东西没用。
4. 清洗：`python make_dataset.py`，把 `data/distill/` 里的原始样本过滤成 `data/dataset/*.jsonl`（丢空回答、去重、只留带代码块的）。
5. 用起来两条路：固化成本机模型（`ollama create … -f models/Modelfile`），或真微调（`python finetune.py`，要 GPU 或至少能下到基座）。

## 边界

- 蒸馏出来的样本只能让模型"照着抄格式"，不会让它变聪明；改权重是另一件事，别说混了。
- 没有 key 时明确报错，不要伪造样本；生成失败就直说哪一步失败。
- 老师写的代码可能有错，样本进训练集之前抽两条人工看一眼。

## 产出

`data/distill/*.jsonl`（原始）、`data/dataset/*.jsonl`（干净训练集）、`models/`（适配器或 Modelfile）。
