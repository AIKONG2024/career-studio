"""자소서 문항의 지난 글(DB 의 output_history 표). 문항당 20개까지 남기고 되살린다.

파일이 아니라 DB 에 두는 까닭: 백업에 이미 들어가고, 서류가 지워지면 함께 지워진다(외래 키).
user_version 은 올리지 않는다. 옛 판은 이 표를 모르는 채 그대로 읽고 쓴다.
저장할 때마다 남기면 타자 조각만 쌓이므로, 잃으면 아까운 순간의 '바꾸기 전 글'만 남긴다."""
import datetime
import difflib
import os
import secrets

KEEP = 20
_MIN_CHARS = 20
_REST_SECONDS = 600
_BIG_CUT = 100
_SAME_ENOUGH = 0.7

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS output_history (
    id TEXT PRIMARY KEY,
    output_id TEXT NOT NULL REFERENCES outputs(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    saved_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_output_history_output ON output_history(output_id, saved_at);
"""


def _age(stamp: str) -> float:
    try:
        then = datetime.datetime.fromisoformat(str(stamp))
        if then.tzinfo is None:
            then = then.astimezone()
        return (datetime.datetime.now().astimezone() - then).total_seconds()
    except (ValueError, OverflowError):
        return 0.0


def _rewritten(old: str, new: str) -> bool:
    """글의 3할 넘게 달라졌는지. 저장은 대개 한 곳만 고친 것이라 앞뒤의 같은 부분을 먼저 뗀다.

    difflib 은 글 길이의 제곱으로 느려진다(5,000자 글 전체를 견주면 저장마다 0.3초)."""
    head = len(os.path.commonprefix([old, new]))
    a, b = old[head:], new[head:]
    tail = len(os.path.commonprefix([a[::-1], b[::-1]]))
    a, b = a[:len(a) - tail], b[:len(b) - tail]
    same, total = head + tail, len(old) + len(new)
    if 2 * same >= _SAME_ENOUGH * total:
        return False
    if 2 * (same + min(len(a), len(b))) < _SAME_ENOUGH * total:
        return True
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return 2 * (same + sum(m.size for m in blocks)) < _SAME_ENOUGH * total


def _worth_keeping(old: str, new: str, old_saved_at: str, last, force: bool) -> bool:
    if not old.strip() or old == new or (last is not None and last["text"] == old):
        return False
    if force:
        return True
    if len(old.strip()) < _MIN_CHARS:
        return False
    if _age(old_saved_at) >= _REST_SECONDS or len(old) - len(new) >= _BIG_CUT:
        return True
    if (last is None and len(old) >= 200) or (last is not None and _age(last["saved_at"]) >= _REST_SECONDS):
        return True
    return _rewritten(old, new)


def remember(conn, output_id: str, old: str, new: str, old_saved_at: str, force: bool = False) -> None:
    """글을 바꾸는 쓰기와 같은 거래 안에서 부른다."""
    last = conn.execute(
        "SELECT text, saved_at FROM output_history WHERE output_id = ? ORDER BY rowid DESC LIMIT 1", (output_id,)
    ).fetchone()
    if not _worth_keeping(old, new, old_saved_at, last, force):
        return
    insert(conn, output_id, [{"text": old, "saved_at": old_saved_at}])


def insert(conn, output_id: str, items) -> None:
    """오래된 것부터 넣고 문항당 KEEP 개만 남긴다."""
    for it in items or []:
        if isinstance(it, dict) and str(it.get("text") or "").strip():
            conn.execute(
                "INSERT INTO output_history(id, output_id, text, saved_at) VALUES(?, ?, ?, ?)",
                ("hist_" + secrets.token_hex(8), output_id, str(it["text"]), str(it.get("saved_at") or "")),
            )
    conn.execute(
        "DELETE FROM output_history WHERE output_id = ? AND rowid NOT IN "
        "(SELECT rowid FROM output_history WHERE output_id = ? ORDER BY rowid DESC LIMIT ?)",
        (output_id, output_id, KEEP),
    )


def rows(conn, output_id: str) -> list:
    """새것부터."""
    return [
        {"id": r["id"], "text": r["text"], "saved_at": r["saved_at"]}
        for r in conn.execute(
            "SELECT id, text, saved_at FROM output_history WHERE output_id = ? ORDER BY rowid DESC", (output_id,)
        )
    ]
