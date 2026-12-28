"""지원 결정과 메모를 저장하고, 저장한 기업 자료에서 목록 지표를 뽑는다."""

import json
import math

from db_common import _safe_json_loads, nfc


KEY_PREFIX = "target_decision:"
ALLOWED_STATUSES = ("", "go", "focus", "hold")
MAX_MEMO_CHARS = 500


def validate_status(value):
    from http_base import ApiError

    if not isinstance(value, str) or value not in ALLOWED_STATUSES:
        raise ApiError(400, "bad_request", "지원 결정 상태가 올바르지 않아요.")
    return value


def validate_memo(value):
    from http_base import ApiError

    if not isinstance(value, str):
        raise ApiError(400, "bad_request", "지원 결정 메모는 글로 입력해 주세요.")
    value = nfc(value).strip()
    if len(value) > MAX_MEMO_CHARS:
        raise ApiError(400, "bad_request", f"지원 결정 메모는 {MAX_MEMO_CHARS}자까지 입력할 수 있어요.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "bad_request", "지원 결정 메모에 저장할 수 없는 글자가 있어요.") from None
    return value


def read(raw):
    from http_base import ApiError

    try:
        value = _object(_safe_json_loads(raw, {}))
    except RecursionError:
        value = {}
    status = value.get("decision_status")
    try:
        memo = validate_memo(value.get("decision_memo", ""))
    except ApiError:
        memo = ""
    return {"decision_status": status if status in ALLOWED_STATUSES else "", "decision_memo": memo}


def write(conn, tid, status, memo):
    key = KEY_PREFIX + tid
    if status or memo:
        value = {"decision_status": status, "decision_memo": memo}
        conn.execute("INSERT INTO settings(key, value_json) VALUES(?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                     (key, json.dumps(value, ensure_ascii=False)))
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def _object(value):
    return value if isinstance(value, dict) else {}


def _array(value):
    return value if isinstance(value, list) else []


def _text(value):
    if not isinstance(value, str):
        return ""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return ""
    return value


def _number(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    return None


def summarize_intel_metrics(intel, collected):
    """저장된 값에서 지원처 목록에 필요한 지표만 읽는다."""
    intel, collected = _object(intel), _object(collected)
    company = _object(intel.get("company_summary"))
    breakdown = _object(intel.get("posting_breakdown"))
    strategy = _object(intel.get("strategy"))
    series = _array(company.get("financial_series"))
    latest = _object(series[-1]) if series else {}
    margin = _number(latest.get("margin_pct"))
    try:
        margin = float(margin) if margin is not None else None
    except OverflowError:
        margin = None

    requirements = _array(breakdown.get("must_haves")) + _array(breakdown.get("nice_to_haves"))
    matches = [_object(req).get("match") for req in requirements]
    met = matches.count("충족")
    partial = sum(match in ("보강필요", "보강 필요", "부분충족") for match in matches)
    dart_table = _object(collected.get("dart_table"))
    return {
        "revenue_label": _text(latest.get("revenue_label")),
        "op_label": _text(latest.get("op_label")),
        "margin_pct": margin,
        "req_total": len(requirements),
        "req_met": met,
        "req_partial": partial,
        "req_gap": len(requirements) - met - partial,
        "official_terms_count": len(_array(company.get("official_terms"))),
        "watch_outs_count": len(_array(strategy.get("watch_outs"))),
        "has_financials": bool(_array(dart_table.get("years"))) or any(
            (_number(_object(row).get("revenue_num")) or 0) > 0 for row in series
        ),
        "research_engine": _text(collected.get("research_engine")) or ("aside" if collected.get("aside_available") else ""),
    }
