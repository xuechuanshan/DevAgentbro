# DevAgentbro 价格

这个版本是付费软件：训练好的本地模型 `devagentbro`、智能体服务（`app.py`）和付费命令（`teach` / `model` / `ask` / `eval`）都要有效许可证才能跑。免费命令只有 `fetch` / `stats` / `index` / `doctor`。

## 套餐

| 套餐 | 价格 | 有效期 | 座位 | 适合 |
|---|---|---|---|---|
| 个人版 personal | ¥99 / 年 | 365 天 | 1 台机器 | 自己用，本机跑模型 |
| 团队版 team | ¥399 / 年 | 365 天 | 5 台机器 | 小组共用一套语料和模型 |

- 一次买断一年，不自动续费；到期后 `ask` / `model` 会停下来提示续费。
- 语音、画面、模型全部跑在本机，许可证只校验签名，不联网、不上报、不收集使用数据。
- 语料是公共领域电子书 + CC BY-SA 百科 + arXiv 论文，许可证不改变这些内容的原许可。

## 怎么买

1. 付款：私信 GitHub 账号 [@xuechuanshan](https://github.com/xuechuanshan) 或在仓库开一个 `购买` 为标题的 Issue，说明套餐和邮箱（支付方式在回复里给）。
2. 收款后 24 小时内，卖家会用 `tools/issue_license.py` 给你签一张 key，形如：

```
DBRO1.eyJlbWFpbCI6ImJ1eWVyQGV4YW1wbGUuY29tIiwiZXhwIjoiMjAyNy0xMi0xOSIsImlzc3VlZCI6IjIwMjYtMTItMTkiLCJwbGFuIjoidGVhbSJ9.xxxx
```

3. 把 key 存到仓库根目录的 `license.key`（只有一行），或者设环境变量：

```bash
# Linux / macOS
export DEVAGENTBRO_LICENSE="DBRO1...."
# Windows PowerShell
$env:DEVAGENTBRO_LICENSE="DBRO1...."
```

4. 自检：

```bash
python tools/issue_license.py --show
# 状态：已授权
#   you@example.com · team · 剩 365 天
```

## 许可证是怎么验的

- key = `DBRO1.<base64url(payload)>.<base64url(sig)>`，payload 里写着邮箱、套餐、签发日、到期日。
- 签名是 Ed25519（`bro/ed25519.py`，纯标准库实现，用 RFC 8032 官方向量校验过）。
- 仓库里只有公钥 `license.pub`，私钥 `license.sk` 只在卖家机器上，不进仓库；所以 key 改一个字符就验不过，也没法自己造。
- 校验只看本地时间和签名，不连服务器，断网也能用。

## 退款与说明

- 7 天内没跑通过（模型起不来、语料抓不到）可以退，把 key 作废即可。
- 许可证按机器数算「座位」，不做硬件指纹绑定；靠诚信，发现拼车到超过座位数会停发。
- 仓库代码仍然公开（MIT），你完全可以自己抓语料、自己训模型——付费买的是**已经训好的模型、持续更新的语料清单和发行版**，不是源码。
