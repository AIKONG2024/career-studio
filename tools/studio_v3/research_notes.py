"""직접 적은 기업 조사 메모의 저장, 작성 단계, AI 용도별 발췌를 관리한다."""

import json

from db_common import _safe_json_loads, nfc


KEY_PREFIX = "target_research_notes:"
FIELD = "user_research_notes"
LABEL = "내 기업조사 메모"
MAX_CHARS = 20_000
INTEL_CHARS = 6_000
DOCUMENT_CHARS = 2_400
COVER_CHARS = 1_500
STYLE_CHARS = 400


def validate(value):
    # HTTP 계층과 DB가 같은 오류를 쓰되 초기 import 순환을 피한다.
    from http_base import ApiError

    if not isinstance(value, str):
        raise ApiError(400, "bad_request", "기업조사 메모는 글로 입력해 주세요.")
    value = nfc(value).rstrip()
    if len(value) > MAX_CHARS:
        raise ApiError(400, "bad_request", "기업조사 메모는 20,000자까지 입력할 수 있어요.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "bad_request", "기업조사 메모에 저장할 수 없는 글자가 있어요.") from None
    return value


def read(raw):
    value = _safe_json_loads(raw, "")
    return value if isinstance(value, str) else ""


def write(conn, tid, notes):
    key = KEY_PREFIX + tid
    if notes:
        conn.execute("INSERT INTO settings(key, value_json) VALUES(?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                     (key, json.dumps(notes, ensure_ascii=False)))
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def excerpt(target, limit):
    import dialogue

    return dialogue.prefix((target.get(FIELD) or "").strip(), limit).rstrip()


def for_request(target, items, limit, *, json_value=False):
    """미리보기와 실제 전송에 같은 발췌와 공개 범위 검사를 적용한다."""
    from ai_text import _escape_prompt_json, _escape_prompt_text

    original = (target.get(FIELD) or "").strip()
    portion = excerpt(target, limit)
    escape = _escape_prompt_json if json_value else _escape_prompt_text
    notes = items.take(FIELD, LABEL, portion, chars=len(escape(portion)), empty="",
                       withheld=items.privacy.find(original, related=True))
    if notes:
        items.shortened(len(original), len(notes), LABEL)
    return dict(target, **{FIELD: notes})


def guided_progress(target, notes, cover_summary):
    from ai_prompts import _has_saved_intel

    has_notes = bool(notes.strip())
    ready = has_notes or _has_saved_intel(target.get("intel"))
    if not ready:
        step = "research"
    elif not target.get("linked_source_ids"):
        step = "match"
    elif target.get("stage") == "지원완료" or 0 < cover_summary["total"] == cover_summary["done"]:
        step = "submit"
    else:
        step = "write"
    return {"has_user_notes": has_notes, "research_ready": ready, "guided_step": step}
