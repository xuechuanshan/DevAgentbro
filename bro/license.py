"""DevAgentbro 许可证：付费才给用的那一道门。

- 许可证是 Ed25519 签名的字符串，`bro/ed25519.py` 只做验签；
- 仓库里只有公钥（`license.pub`），私钥（`license.sk`）留在卖家机器上，不进仓库；
- 买家拿到的 key 长这样：DBRO1.<base64url(payload)>.<base64url(sig)>，
  payload = {"email": "...", "plan": "pro", "exp": "2027-12-31", "issued": "2026-12-19"}
"""
from __future__ import annotations

import base64
import datetime as _dt
import json
import os

from . import ed25519

PREFIX = "DBRO1"
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB_PATH = os.path.join(BASE, "license.pub")
KEY_CANDIDATES = [
    os.environ.get("DEVAGENTBRO_LICENSE_FILE") or "",
    os.path.join(BASE, "license.key"),
    os.path.join(os.path.expanduser("~"), ".devagentbro", "license.key"),
]
BYPASS_ENV = "DEVAGENTBRO_LICENSE_BYPASS"
BUY_URL = "https://github.com/xuechuanshan/DevAgentbro/blob/main/PRICING.md"

PLANS = {
    "personal": {"name": "个人版", "cny": 99, "days": 365, "seats": 1},
    "team": {"name": "团队版", "cny": 399, "days": 365, "seats": 5},
}


class LicenseError(RuntimeError):
    pass


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def load_pub() -> bytes:
    if not os.path.exists(PUB_PATH):
        raise LicenseError("缺 license.pub（公钥文件），仓库应自带，重新拉一份")
    return bytes.fromhex(open(PUB_PATH, encoding="utf-8").read().strip())


def issue(sk: bytes, email: str, plan: str = "personal", days: int = 365) -> str:
    today = _dt.date.today()
    payload = {
        "email": email.strip().lower(),
        "plan": plan,
        "issued": today.isoformat(),
        "exp": (today + _dt.timedelta(days=int(days))).isoformat(),
    }
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    sig = ed25519.sign(sk, body)
    return "%s.%s.%s" % (PREFIX, _b64e(body), _b64e(sig))


def verify(token: str, pub: bytes | None = None) -> dict:
    token = (token or "").strip()
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenseError("许可证格式不对，应为 DBRO1.<payload>.<sig>")
    try:
        body = _b64d(parts[1])
        sig = _b64d(parts[2])
    except Exception:  # noqa: BLE001
        raise LicenseError("许可证内容不是合法 base64")
    if not ed25519.verify(pub or load_pub(), body, sig):
        raise LicenseError("签名验不过：这张许可证不是我们签的，或被改过")
    try:
        info = json.loads(body.decode())
    except Exception:  # noqa: BLE001
        raise LicenseError("许可证内容不是合法 JSON")
    exp = info.get("exp") or ""
    try:
        exp_date = _dt.date.fromisoformat(exp)
    except ValueError:
        raise LicenseError("许可证没有合法的到期日")
    if exp_date < _dt.date.today():
        raise LicenseError("许可证已于 %s 到期，续费后换新 key" % exp)
    info["days_left"] = (exp_date - _dt.date.today()).days
    return info


def find_token() -> str | None:
    for path in KEY_CANDIDATES:
        if path and os.path.exists(path):
            text = open(path, encoding="utf-8-sig").read().strip()
            if text:
                return text.splitlines()[0].strip()
    return None


def check() -> dict:
    """返回 {ok, info|reason}；不做 IO 输出，方便测试。"""
    if os.environ.get(BYPASS_ENV) == "1":
        return {"ok": True, "info": {"plan": "dev-bypass", "email": "dev", "days_left": 1}}
    token = find_token()
    if not token:
        return {"ok": False, "reason": "没有找到许可证（license.key 或 DEVAGENTBRO_LICENSE）"}
    try:
        return {"ok": True, "info": verify(token)}
    except LicenseError as e:
        return {"ok": False, "reason": str(e)}


PAYWALL = """\
┌─ DevAgentbro 需要许可证 ────────────────────────────────┐
  这个版本是付费软件：训练好的模型和智能体都要许可才能跑。
  个人版 ¥{personal} / 年 · 团队版 ¥{team} / 年（{seats} 个座位）

  怎么买：{buy}
  买完把 key 存到 license.key，或设环境变量 DEVAGENTBRO_LICENSE=<key>
  自检：python tools/issue_license.py --verify "<key>"
  开发者临时跳闸：DEVAGENTBRO_LICENSE_BYPASS=1
└─────────────────────────────────────────────────────────┘
"""


def paywall_text(reason: str = "") -> str:
    body = PAYWALL.format(
        personal=PLANS["personal"]["cny"],
        team=PLANS["team"]["cny"],
        seats=PLANS["team"]["seats"],
        buy=BUY_URL,
    )
    return (("许可证无效：%s\n" % reason) if reason else "") + body


def require(feature: str = "DevAgentbro") -> dict:
    res = check()
    if not res["ok"]:
        raise LicenseError(paywall_text(res.get("reason", "")))
    return res["info"]
