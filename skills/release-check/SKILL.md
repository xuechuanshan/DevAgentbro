---
name: release-check
description: 推送前的自检清单：语法、导入、服务健康、接口冒烟、密钥泄露、大文件与 .gitignore、提交信息。用户说"更新仓库""推送""发版前检查一下"时用。
---

# 推送前自检

## 什么时候用

准备 `git commit` / `git push` 之前，尤其是改了多个文件、动了接口或配置的时候。

## 怎么做

1. 语法与导入：`python -m py_compile *.py`，再 `python -c "import app, agent, tools, skills"`。
2. 服务冒烟：起服务后打 `/api/health`，返回的模型列表数量对不对；动了接口的，新接口逐个请求一次，看 status 和关键字段。
3. 失败路径也要试：缺 key、缺文件、参数越界时是不是给出明确错误，而不是假装成功。
4. 密钥泄露：`git diff --cached | findstr /i "sk- token api_key password"`，只看命中行，不打印整段。
5. 大文件：`git ls-files -s | …` 里超过 5 MB 的确认该不该进仓库；模型权重、数据集缓存、`.shots/`、`out/` 应该在 `.gitignore` 里。
6. 提交信息写清"改了什么 + 为什么"，一个提交一件事。

## 边界

- 不替用户改他的本机配置（`config.json`、`.git-credentials`）。
- 推送需要凭据时只从环境变量或 `.git-credentials` 读，绝不把 token 打进日志。

## 产出

一段自检结论：每项 ✓ / ✗，✗ 的写清原因和是否需要先修再推。
