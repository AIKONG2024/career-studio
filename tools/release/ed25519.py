"""Ed25519 서명 확인(RFC 8032 5.1절). 파이썬 표준 라이브러리만.

앱이 쓰는 것은 verify 하나다. 공개키와 서명만 다루므로 실행 시간이 새어 나가도 잃을 비밀이 없다.
public_key · sign 은 주인의 컴퓨터에서 서명 도구(sign.py)만 쓴다. 이 둘은 시간이 일정하지 않으므로
남이 시간을 잴 수 있는 곳(서버, 공유 CI)에서 돌리지 않는다.
"""
import hashlib

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493        # 기본점의 차수
D = -121665 * pow(121666, P - 2, P) % P
_SQRT_M1 = pow(2, (P - 1) // 4, P)


def _recover_x(y, sign):
    """y 와 부호 비트로 x 를 찾는다. 곡선 위의 점이 아니면 None."""
    if y >= P:
        return None
    xx = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P:
        x = x * _SQRT_M1 % P
    if (x * x - xx) % P or (x == 0 and sign):
        return None
    return P - x if x & 1 != sign else x


def _decode(data):
    """32바이트를 확장 좌표(X, Y, Z, T)의 점으로. 정해진 꼴이 아니면 None."""
    n = int.from_bytes(data, "little")
    y, sign = n & ((1 << 255) - 1), n >> 255
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % P)


def _encode(point):
    x, y, z, _ = point
    zi = pow(z, P - 2, P)
    x, y = x * zi % P, y * zi % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _add(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    e_ = (y1 - x1) * (y2 - x2) % P
    f_ = (y1 + x1) * (y2 + x2) % P
    g_ = 2 * t1 * t2 * D % P
    h_ = 2 * z1 * z2 % P
    e, f, g, h = f_ - e_, h_ - g_, h_ + g_, f_ + e_
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _mul(k, point):
    out = (0, 1, 1, 0)
    while k:
        if k & 1:
            out = _add(out, point)
        point = _add(point, point)
        k >>= 1
    return out


_BASE_Y = 4 * pow(5, P - 2, P) % P
_BASE = (_recover_x(_BASE_Y, 0), _BASE_Y, 1, _recover_x(_BASE_Y, 0) * _BASE_Y % P)


def _hash_int(*parts):
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")


def verify(public_key, message, signature):
    """서명이 맞으면 True. 길이 · 점의 꼴 · S 값이 하나라도 어긋나면 False(예외를 내지 않는다)."""
    if not all(isinstance(v, bytes) for v in (public_key, message, signature)):
        return False
    if len(public_key) != 32 or len(signature) != 64:
        return False
    a, r = _decode(public_key), _decode(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    # S 가 L 이상이면 같은 글에 다른 서명을 만들 수 있다(RFC 8032 8.4)
    if a is None or r is None or s >= L:
        return False
    k = _hash_int(signature[:32], public_key, message) % L
    return _encode(_mul(s, _BASE)) == _encode(_add(r, _mul(k, a)))


def _expand(secret):
    if not isinstance(secret, bytes) or len(secret) != 32:
        raise ValueError("비밀키는 32바이트예요.")
    h = hashlib.sha512(secret).digest()
    a = int.from_bytes(h[:32], "little")
    return (a & ((1 << 254) - 8)) | (1 << 254), h[32:]


def public_key(secret):
    a, _ = _expand(secret)
    return _encode(_mul(a, _BASE))


def sign(secret, message):
    a, prefix = _expand(secret)
    pub = _encode(_mul(a, _BASE))
    r = _hash_int(prefix, message) % L
    rs = _encode(_mul(r, _BASE))
    k = _hash_int(rs, pub, message) % L
    return rs + ((r + k * a) % L).to_bytes(32, "little")
