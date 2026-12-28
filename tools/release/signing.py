"""업데이트 정보(studio.json)의 게시자 서명. 아직 켜지 않았다.

PUBLIC_KEYS 가 비어 있으면 아무것도 막지 않는다(지금과 같다). 열쇠를 넣는 것은 사용자가 정한 뒤다.
켜는 법과 열쇠 보관은 tools/release/README.md.
"""
import base64
import binascii
import json

from . import ed25519

# 32바이트 공개키의 base64. 둘을 넣는다: 평소 쓰는 것과, 그것을 잃었을 때 쓸 예비
PUBLIC_KEYS = ()


def message(meta):
    """서명하는 글. signature 를 뺀 모든 칸을 정해진 꼴로 적는다(나중에 칸을 더해도 함께 지켜진다)."""
    body = {k: v for k, v in meta.items() if k != "signature"}
    return b"career-studio-update\n" + json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def trusted(meta, keys=None):
    """받아들여도 되면 True. 열쇠 목록이 비어 있으면 늘 True."""
    keys = PUBLIC_KEYS if keys is None else keys
    if not keys:
        return True
    try:
        signature = base64.b64decode(str(meta.get("signature", "")), validate=True)
        text = message(meta)
        return any(ed25519.verify(base64.b64decode(k, validate=True), text, signature) for k in keys)
    except (binascii.Error, ValueError, UnicodeError):
        return False
