"""Ed25519（纯标准库，无第三方依赖）：只做签名与验签，供许可证使用。

实现依据 RFC 8032 附录里的公开算法（扩展坐标 + 双标量乘法）。
用法：
  sk, pk = generate()           # sk 32 字节种子，pk 32 字节公钥
  sig = sign(sk, msg)           # 64 字节
  ok = verify(pk, msg, sig)
"""
from __future__ import annotations

import hashlib
import os

q = 2 ** 255 - 19
l = 2 ** 252 + 27742317777372353535851937790883648493


def _inv(x: int) -> int:
    return pow(x, q - 2, q)


_d = -121665 * _inv(121666) % q
_I = pow(2, (q - 1) // 4, q)


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _recover_x(y: int, sign: int) -> int:
    if y >= q:
        raise ValueError("y out of range")
    x2 = (y * y - 1) * _inv(_d * y * y + 1)
    x = pow(x2, (q + 3) // 8, q)
    if (x * x - x2) % q != 0:
        x = x * _I % q
    if (x * x - x2) % q != 0:
        raise ValueError("not a point")
    if (x & 1) != sign:
        x = q - x
    return x


_BY = 4 * _inv(5) % q
_BX = _recover_x(_BY, 0)
_B = (_BX % q, _BY % q, 1, _BX * _BY % q)


def _add(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    a = (y1 - x1) * (y2 - x2) % q
    b = (y1 + x1) * (y2 + x2) % q
    c = t1 * 2 * _d * t2 % q
    dd = z1 * 2 * z2 % q
    e = b - a
    f = dd - c
    g = dd + c
    h = b + a
    return (e * f % q, g * h % q, f * g % q, e * h % q)


def _mul(P, e: int):
    if e == 0:
        return (0, 1, 1, 0)
    Q = _mul(P, e // 2)
    Q = _add(Q, Q)
    if e & 1:
        Q = _add(Q, P)
    return Q


def _mul2(P, e, Q, f):
    return _add(_mul(P, e), _mul(Q, f))


def _encode_point(P) -> bytes:
    x, y, z, _ = P
    zi = _inv(z)
    x, y = x * zi % q, y * zi % q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(32))


def _decode_point(s: bytes):
    if len(s) != 32:
        raise ValueError("bad point length")
    y = int.from_bytes(s, "little") & ((1 << 255) - 1)
    sign = s[31] >> 7
    x = _recover_x(y, sign)
    return (x, y, 1, x * y % q)


def _clamp(h: bytes) -> int:
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a


def generate() -> tuple[bytes, bytes]:
    sk = os.urandom(32)
    return sk, public_key(sk)


def public_key(sk: bytes) -> bytes:
    h = _sha512(sk)
    return _encode_point(_mul(_B, _clamp(h)))


def sign(sk: bytes, msg: bytes) -> bytes:
    h = _sha512(sk)
    a = _clamp(h)
    pk = _encode_point(_mul(_B, a))
    r = int.from_bytes(_sha512(h[32:] + msg), "little") % l
    R = _encode_point(_mul(_B, r))
    s = (r + int.from_bytes(_sha512(R + pk + msg), "little") * a) % l
    return R + s.to_bytes(32, "little")


def verify(pk: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pk) != 32 or len(sig) != 64:
        return False
    try:
        A = _decode_point(pk)
        R = _decode_point(sig[:32])
    except Exception:  # noqa: BLE001
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= l:
        return False
    h = int.from_bytes(_sha512(sig[:32] + pk + msg), "little") % l
    left = _mul(_B, s)
    right = _mul2(R, 1, A, h)
    return _encode_point(left) == _encode_point(right)
