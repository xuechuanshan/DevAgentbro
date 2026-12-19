"""DevAgentbro 入口。

免费命令：fetch / stats / index / doctor
付费命令：teach / model / ask / eval（需要 license.key 或环境变量 DEVAGENTBRO_LICENSE）

用法：python bro_cli.py [--vault ...] [--data ...] <命令> [...]
"""
import sys

from bro import license as brolic
from bro.cli import main

PAID = {"teach", "model", "ask", "eval"}
FREE = {"fetch", "stats", "index", "doctor"}


def _cmd(argv):
    for a in argv:
        if a in PAID or a in FREE:
            return a
    return None


def run(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if _cmd(argv) in PAID:
        try:
            info = brolic.require()
        except brolic.LicenseError as e:
            print(str(e))
            return 3
        print("许可证： %s / %s / 剩 %s 天" % (info.get("email"), info.get("plan"), info.get("days_left")))
    return main(argv)


if __name__ == "__main__":
    raise SystemExit(run())
