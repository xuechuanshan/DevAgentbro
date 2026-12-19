"""许可证签发工具（卖家自己跑，私钥别提交）。

  python tools/issue_license.py --init                                  # 生成密钥对，写 license.pub 与 license.sk
  python tools/issue_license.py --issue me@x.com --plan personal --days 365
  python tools/issue_license.py --verify "DBRO1.xxx.yyy"
  python tools/issue_license.py --show                                  # 看当前机器上的 license.key 状态
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bro import ed25519, license as lic  # noqa: E402

SK_PATH = os.path.join(lic.BASE, "license.sk")


def cmd_init(_a) -> int:
    if os.path.exists(SK_PATH) and not _a.force:
        print("license.sk 已存在，想重签就加 --force（旧 key 会全部失效）")
        return 1
    sk, pk = ed25519.generate()
    open(SK_PATH, "w", encoding="utf-8").write(sk.hex() + "\n")
    open(lic.PUB_PATH, "w", encoding="utf-8").write(pk.hex() + "\n")
    print("私钥已写 %s（gitignore，别外传）" % SK_PATH)
    print("公钥已写 %s" % lic.PUB_PATH)
    print("公钥 hex：", pk.hex())
    return 0


def _load_sk() -> bytes:
    if not os.path.exists(SK_PATH):
        raise SystemExit("没有 license.sk，先跑 --init")
    return bytes.fromhex(open(SK_PATH, encoding="utf-8").read().strip())


def cmd_issue(a) -> int:
    token = lic.issue(_load_sk(), a.issue, a.plan, a.days)
    print(token)
    info = lic.verify(token)
    print("\n客户：%s · 套餐：%s · 到期：%s（剩 %d 天）" % (
        info["email"], info["plan"], info["exp"], info["days_left"]), file=sys.stderr)
    return 0


def cmd_verify(a) -> int:
    try:
        info = lic.verify(a.verify)
    except lic.LicenseError as e:
        print("无效：%s" % e)
        return 1
    print("有效：%s · %s · 到期 %s（剩 %d 天）" % (
        info["email"], info["plan"], info["exp"], info["days_left"]))
    return 0


def cmd_show(_a) -> int:
    res = lic.check()
    print("状态：%s" % ("已授权" if res["ok"] else "未授权"))
    if res["ok"]:
        info = res["info"]
        print("  %s · %s · 剩 %s 天" % (info.get("email"), info.get("plan"), info.get("days_left")))
    else:
        print("  " + res.get("reason", ""))
        print("  买：%s" % lic.BUY_URL)
    return 0 if res["ok"] else 1


def main() -> int:
    p = argparse.ArgumentParser(description="DevAgentbro 许可证签发 / 校验")
    p.add_argument("--init", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--issue", metavar="EMAIL")
    p.add_argument("--plan", default="personal", choices=sorted(lic.PLANS))
    p.add_argument("--days", type=int, default=365)
    p.add_argument("--verify", metavar="KEY")
    p.add_argument("--show", action="store_true")
    a = p.parse_args()
    if a.init:
        return cmd_init(a)
    if a.issue:
        return cmd_issue(a)
    if a.verify:
        return cmd_verify(a)
    return cmd_show(a)


if __name__ == "__main__":
    raise SystemExit(main())
