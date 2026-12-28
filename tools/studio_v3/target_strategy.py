"""지원처별 지원 전략 한 장을 settings 테이블에 저장한다."""

import json

from db_common import _safe_json_loads, nfc, now_iso

KEY_PREFIX = "target_strategy:"
_LENGTHS = {"persona_line": 120, "swot_doubt": 200, "swot_silence": 200}
_LABELS = {"persona_line": "한 줄 페르소나", "swot_doubt": "의심받을 점", "swot_silence": "굳이 말하지 않을 점"}


def empty_strategy() -> dict:
    return {
        "persona_line": "",
        "swot_strengths": [],
        "swot_doubt": "",
        "swot_silence": "",
        "updated_at": "",
    }


def _text(value, label, limit):
    from http_base import ApiError

    if not isinstance(value, str):
        raise ApiError(400, "bad_request", f"{label}은 글로 입력해 주세요.")
    value = nfc(value)
    if len(value) > limit:
        raise ApiError(400, "bad_request", f"{label}은 {limit}자까지 입력할 수 있어요.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "bad_request", f"{label}에 저장할 수 없는 글자가 있어요.") from None
    return value.strip()


def _strengths(value):
    from http_base import ApiError

    if not isinstance(value, list) or len(value) > 2:
        raise ApiError(400, "bad_request", "강점은 두 가지까지 입력할 수 있어요.")
    return [_text(strength, "강점", 120) for strength in value]


def _validated(patch):
    from http_base import ApiError

    if not isinstance(patch, dict):
        raise ApiError(400, "bad_request", "지원 전략의 입력 형식을 확인해 주세요.")
    fields = {field: _text(patch[field], _LABELS[field], length)
              for field, length in _LENGTHS.items() if field in patch}
    if "swot_strengths" in patch:
        fields["swot_strengths"] = _strengths(patch["swot_strengths"])
    return fields


def read(raw) -> dict:
    from http_base import ApiError

    result = empty_strategy()
    try:
        value = _safe_json_loads(raw, {})
    except RecursionError:
        return result
    if not isinstance(value, dict):
        return result
    for field in result.keys() - {"updated_at"}:
        if field in value:
            try:
                result.update(_validated({field: value[field]}))
            except ApiError:
                pass
    if isinstance(value.get("updated_at"), str):
        result["updated_at"] = value["updated_at"]
    return result


def _stored(conn, tid):
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (KEY_PREFIX + tid,)).fetchone()
    return read(row[0]) if row else empty_strategy()


def write(conn, tid: str, data: dict) -> dict:
    patch = _validated(data)
    result = _stored(conn, tid)
    result.update(patch, updated_at=now_iso())
    conn.execute("INSERT INTO settings(key, value_json) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                 (KEY_PREFIX + tid, json.dumps(result, ensure_ascii=False)))
    return result


def _require_target(conn, tid):
    if not conn.execute("SELECT 1 FROM targets WHERE id = ?", (tid,)).fetchone():
        raise KeyError("지원할 곳을 찾을 수 없어요.")


def get_strategy(db, tid: str) -> dict:
    with db._connect() as conn:
        _require_target(conn, tid)
        return _stored(conn, tid)


def save_strategy(db, tid: str, data: dict) -> dict:
    with db._write_transaction(), db._connect() as conn:
        _require_target(conn, tid)
        return write(conn, tid, data)
