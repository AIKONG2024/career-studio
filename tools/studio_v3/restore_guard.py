#!/usr/bin/env python3
"""백업에서 되돌리는 동안과 그 뒤에 요청을 가려 받는다.

- 되돌리는 동안에는 다른 /api 요청을 받지 않는다(503 restoring).
- 되돌린 뒤에는 그 전에 열어 둔 화면의 저장을 받지 않는다(409 data_restored). 화면은 X-Jaso-Data 값을 보고 스스로 새로 읽는다.
"""
import pathlib
import sys

_TOOLS = pathlib.Path(__file__).resolve().parents[1]
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import backup  # noqa: E402

HEADER = "X-Jaso-Data"


def epoch(server) -> str:
    db = getattr(server, "db", None)
    return backup.read_epoch(db.root) if db is not None else "0"


def check(handler, method: str, segs: list):
    """받지 않을 요청이면 (상태, code, 안내)를, 받으면 None 을 돌려준다."""
    if segs[:1] != ["api"] or segs[:2] == ["api", "studio"] or method == "OPTIONS":   # 살아 있는지 묻는 것은 언제나 받는다
        return None
    if getattr(handler.server, "restoring", False):
        return 503, "restoring", "백업에서 되돌리는 중이에요. 잠시만 기다려 주세요."
    if method in ("POST", "PUT", "DELETE"):
        now = epoch(handler.server)
        if now != "0" and handler.headers.get(HEADER) != now:
            return 409, "data_restored", "백업에서 자료를 되돌렸어요. 화면을 새로 고친 뒤에 다시 해 주세요."
    return None
