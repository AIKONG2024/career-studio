"""공고를 읽어 비교하는 동안은 저장하지 않는다. 선택된 공고만 기존 조사 경로에 넣는다."""
import json
import re

import conflict
from db_common import _safe_json_loads, nfc
import posting_parser
import posting_roles


KEY = "posting_review:"
TEXT_MAX = 120_000
EXTRA_MAX = 40_000


def _field(obj, key, limit):
    from http_base import ApiError
    value = obj.get(key, "")
    if not isinstance(value, str) or re.search(r"[\x00\ud800-\udfff]", value):
        raise ApiError(400, "bad_posting_field", "공고에 읽을 수 없는 문자가 있어요. 내용을 확인해 주세요.")
    value = nfc(value).replace("\r\n", "\n").strip()
    if len(value) > limit:
        raise ApiError(400, "long_posting_field", "공고 입력 길이를 확인해 주세요. 한 칸에 최대 %s자예요." % format(limit, ","))
    return value


def checked_url(body):
    import exp_fetch
    import urllib.parse
    from http_base import ApiError
    url = _field(body, "url", 2000)
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.username is not None or parsed.password is not None or "\\" in url or parsed.port == 0:
            raise ValueError()
        return exp_fetch.check_url(url, resolve=None)
    except (ValueError, exp_fetch.exp.ExpError):
        raise ApiError(400, "bad_url", "공개된 채용 공고의 http 또는 https 주소를 확인해 주세요.") from None


def _source(body):
    # 원문과 직접 보완한 공개 공고는 분리한다. 같은 주소를 다시 읽어도 보완란은 그대로 남긴다.
    return {k: _field(body, k, limit) for k, limit in (
        ("text", TEXT_MAX), ("extra", EXTRA_MAX), ("title", 600),
        ("role_hint", 200), ("extra_for", 200), ("selected_id", 200))}


def _join(*parts):
    return "\n\n".join(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


def _group(name, text):
    from db import classify_job_group
    group = classify_job_group(name)
    if not group or group == "기타":
        group = classify_job_group(text[:1000]) or group
    return group


def _split(source):
    text, extra_text, scope = source["text"], source["extra"], source["extra_for"]
    result = posting_roles.split_posting(text, role_hint=source["role_hint"])
    addition = posting_roles.split_posting(extra_text) if extra_text else {}
    if extra_text and not scope:
        if not result["roles"] or addition["roles"]:
            # 이미지로 처음 등록하거나, 원문에 빠진 모집 직무 전체를 보완한 경우.
            result = posting_roles.split_posting(_join(text, extra_text), role_hint=source["role_hint"])
        elif addition["common"].strip() == extra_text.strip():
            result["common"] = _join(result["common"], extra_text)
        else:
            # 업무 한 줄만 덧붙이면 마지막 직무에 조용히 이어지므로 먼저 대상을 정한다.
            result["needs_scope"] = True
            result["warnings"].append("추가한 글이 해당하는 직무를 고르거나 공통 사항으로 지정해 주세요.")
    if scope == "common" and extra_text:
        if addition["roles"]:
            result["extra_conflict"] = True
            result["warnings"].append("직무별 내용이 있어요. 전체 공고에서 직무를 찾거나 공통 사항만 남겨 주세요.")
        else:
            result["common"] = _join(result["common"], extra_text)
    roles = result["roles"]
    shared = posting_roles.labelled_fields(result["common"])
    for role in roles:
        role["job_group"] = _group(role["name"], role["text"])
        extra = source["extra"] if source["extra_for"] == role["id"] else ""
        if extra:
            others = addition["roles"]
            if any(item["name"] != role["name"] for item in others):
                result["extra_conflict"] = True
                result["warnings"].append("추가 내용에 다른 직무가 있어요. 전체 공고에서 직무를 찾거나 필요한 부분만 남겨 주세요.")
            for key, values in posting_roles.labelled_fields(extra).items():
                role[key] = list(dict.fromkeys([*role[key], *values]))
        for key, values in shared.items():
            role[key] = list(dict.fromkeys([*role[key], *values]))
        scoped = _join(role["text"], extra)
        role["deadline"] = posting_parser.find_posting_deadline(scoped)
        role["questions_raw"] = "\n".join(posting_parser.posting_questions(scoped))
    return result


def preview(req, body):
    """fetch_url 한 번만 브라우저를 연다. 직접 입력·수정·이미지 추가는 로컬에서만 다시 분리한다."""
    from http_base import ApiError
    import research_browser
    source = _source(body)
    url = checked_url(body) if body.get("fetch_url") is True else ""
    got, warnings = {}, []
    ocr_chars = 0
    if body.get("fetch_url") is True:
        if not url:
            raise ApiError(400, "missing_url", "공고 주소를 입력해 주세요.")
        if not research_browser.status().get("browser"):
            raise ApiError(422, "read_failed", "공고를 읽을 브라우저가 없어요. 공고 글이나 이미지를 직접 추가해 주세요.")
        approval = req._require_outbound_approval("posting_read", url=url, collect_intel=False)
        if not approval.get("browser"):
            raise ApiError(422, "read_failed", "공고를 읽을 브라우저가 없어요. 공고 글이나 이미지를 직접 추가해 주세요.")
        try:
            with research_browser.ResearchBrowser(approval["browser"]) as reader:
                got = reader.posting(url, deep=True)
        except Exception:
            raise ApiError(422, "read_failed", "공개된 공고를 읽지 못했어요. 주소를 확인하거나 글 또는 이미지를 추가해 주세요.") from None
        if not req.server.approvals.is_approved("posting_read", approval["scope_id"], approval["digest"]):
            raise ApiError(409, "revoked", "공고를 읽는 동안 승인이 취소됐어요. 기존 내용은 그대로예요.")
        raw = got.get("text") or ""
        image_text = (got.get("ocr_text") or "").strip()
        ocr_chars = len(image_text)
        if image_text and re.sub(r"\s", "", image_text) in re.sub(r"\s", "", raw):
            image_text = ""
        raw = _join(raw, image_text)
        if not raw:
            raise ApiError(422, "read_failed", "원문을 찾지 못했어요. 공고 글이나 이미지를 추가해 주세요.")
        if len(raw) > TEXT_MAX:
            warnings.append("공고가 길어 앞 120,000자까지 읽었어요. 빠진 내용은 아래에서 보완해 주세요.")
        source["text"] = nfc(raw[:TEXT_MAX]).strip()
        source["title"] = (got.get("title") or "")[:600].strip()
        source["role_hint"] = ""
        for key in ("warn", "warnings"):
            if isinstance(got.get(key), list):
                warnings.extend(w for w in got[key] if isinstance(w, str) and w)
        if ocr_chars:
            warnings.append("공고 이미지에서 글자를 읽었어요. 직무명과 날짜를 원본과 대조해 주세요.")
    full = _join(source["text"], "" if source["extra_for"] else source["extra"])
    meta = posting_parser.extract_posting_metadata(url, {
        **got, "title": source["title"], "text": full, "pasted": not (got or source["title"])})
    parts = _split(source)
    candidates = parts["roles"]
    warnings.extend(parts.get("warnings") or [])
    role = candidates[0]["name"] if len(candidates) == 1 else "" if candidates else meta.get("posting") or ""
    # 직무마다 다른 날짜나 문항이 다른 직무에 들어가지 않게 공통 사항은 따로 읽는다.
    shared = parts["common"] if candidates else full
    return {
        **source, "url": url, "company": meta.get("company") or "", "role": role,
        "deadline": (posting_parser.find_posting_deadline(shared) or
                     (meta.get("deadline") if len(candidates) <= 1 else "")) or "",
        "questions_raw": "\n".join(posting_parser.posting_questions(shared)),
        "extra_conflict": bool(parts.get("extra_conflict")),
        **({"needs_scope": True} if parts.get("needs_scope") else {}),
        "ocr_chars": ocr_chars, "roles": candidates, "common": parts["common"],
        "warnings": list(dict.fromkeys(warnings)),
    }


def selected_fields(body):
    """화면에서 보낸 후보 본문·직무군을 신뢰하지 않고 같은 원문으로 다시 계산한다."""
    from http_base import ApiError
    raw = body.get("posting_review")
    if not isinstance(raw, dict):
        raise ApiError(400, "bad_posting", "공고를 다시 확인해 주세요.")
    source = _source(raw)
    company, role = _field(body, "company", 200), _field(body, "role", 200)
    if not company:
        raise ApiError(400, "no_company", "지원할 회사 이름을 적어 주세요.")
    parts = _split(source)
    roles = parts["roles"]
    selected = next((item for item in roles if item["id"] == source["selected_id"]), None)
    if not selected and (len(roles) > 1 or source["selected_id"]):
        raise ApiError(409, "choose_role", "공고에 있는 지원 직무를 다시 골라 주세요.")
    if not selected and len(roles) == 1:
        selected = roles[0]
        source["selected_id"] = selected["id"]
    if selected:
        if len(roles) > 1 and role and role != selected["name"]:
            raise ApiError(409, "choose_role", "지원 직무와 선택한 공고가 달라요. 직무를 다시 골라 주세요.")
        role = role or selected["name"]
    if not role:
        raise ApiError(400, "no_role", "지원할 직무를 적어 주세요.")
    # 직무별로 보완한 자료가 다른 직무의 조사에 섞이지 않게 한다.
    extra_for = source["extra_for"]
    if parts.get("extra_conflict") or parts.get("needs_scope") or (
            extra_for and extra_for != "common" and source["extra"] and (not selected or extra_for != selected["id"])):
        raise ApiError(409, "supplement_role", "추가한 내용이 어느 직무에 해당하는지 확인해 주세요.")
    if not source["extra"]:
        source["extra_for"] = ""
    text = (_join(selected["text"], source["extra"] if extra_for == selected["id"] else "", parts["common"])
            if selected else _join(source["text"], source["extra"]))
    if not text:
        raise ApiError(400, "empty_posting", "공고 글을 붙여 넣거나 이미지를 추가해 주세요.")
    if not selected and raw.get("manual_checked") is not True:
        raise ApiError(400, "review_posting", "직무 구분이 어려워요. 지원할 직무와 공통 내용만 남았는지 확인해 주세요.")
    # 고른 직무를 먼저 둬 공고 앞부분만 보는 조사·분석에서도 담당 업무를 읽을 수 있다.
    group = _group(role, selected["text"] if selected else text)
    fields = {"company": company, "role": role, "job_group": group, "deadline": _field(body, "deadline", 120),
              "url": checked_url(body), "posting_text": text}
    rows = selected or posting_roles.labelled_fields(text)
    focus = {k: rows[k] for k in ("duties", "required", "preferred")}
    return fields, source, {**focus, "role_count": len(roles)}


def read(conn, tid):
    row = conn.execute("SELECT value_json FROM settings WHERE key=?", (KEY + tid,)).fetchone()
    value = _safe_json_loads(row[0], {}) if row else {}
    return value if isinstance(value, dict) else {}


def write(conn, tid, data):
    if data:
        conn.execute("INSERT INTO settings(key, value_json) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                     (KEY + tid, json.dumps(data, ensure_ascii=False)))
    else:
        conn.execute("DELETE FROM settings WHERE key=?", (KEY + tid,))


def _mark(target):
    import proposals
    return proposals.posting_mark(target)


def _content_mark(target):
    # 회사 이름 오탈자를 고쳐도 직무 선택창에 나머지 원문과 보완 글을 돌려준다.
    # 이 표는 예전 회사명으로 된 분석을 되살릴 때에는 쓰지 않는다.
    return _mark({key: target.get(key) for key in ("role", "url", "posting_text")})


def _matches_source(target, record):
    return (record.get("mark") == _mark(target) or
            record.get("content_mark") == _content_mark(target))


def attach_focus(target, record):
    """선택한 직무의 항목만 매칭에 쓰고 원문을 다른 곳에서 고쳤으면 이전 판독은 숨긴다."""
    if isinstance(record.get("focus"), dict) and _matches_source(target, record):
        target["posting_focus"] = record["focus"]


def reopen(db, tid):
    """전체 원문은 고르기 창에만 돌려준다. 회사 목록과 AI에 보내지 않는다."""
    with db._connect() as conn:
        record = read(conn, tid)
    current = db.get_target_detail(tid)
    if not current:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    unchanged = record.get("mark") == _mark(current)
    source = record["source"] if _matches_source(current, record) else {"text": current["posting_text"]}
    return {**_source(source), "updated_at": current["updated_at"], "has_previous": bool(unchanged and record.get("previous"))}


def save(db, body, tid=""):
    """새 지원서와 공고 교체가 같은 선택 검증을 거친다. 기존 문항·원고·연결은 건드리지 않는다."""
    from http_base import ApiError
    fields, source, focus = selected_fields(body)
    with db._write_transaction(), db._connect() as conn:
        if tid:
            current = db.get_target_detail(tid)
            if not current:
                raise KeyError("지원할 곳을 찾을 수 없어요.")
            if not body.get("expected_updated_at"):
                raise conflict.ConflictError(current)
            conflict.check_expected_updated_at(current, body)
            record = read(conn, tid)
            # 다른 회사 자료가 섞이지 않도록 받는 회사는 기존 지원서에서 정한다.
            if current["company"] not in ("", "새 기업", "회사 미정", "회사미정") and fields["company"] != current["company"]:
                raise ApiError(409, "different_company", "다른 회사 공고는 새 지원서에 등록해 주세요.")
            if _mark(current) != _mark(fields):
                previous = {k: current[k] for k in fields}
                previous["intel"] = db.stored_intel(tid)
                if _matches_source(current, record):
                    previous["source"] = record["source"]
                    previous["focus"] = record.get("focus")
                record["previous"] = previous
                fields["intel"] = None
            if fields["role"] == current["role"] and current["job_group"] not in ("", "기타"):
                fields["job_group"] = current["job_group"]
            updated = db.update_target(tid, {**fields, "expected_updated_at": current["updated_at"]})
        else:
            record = {}
            group = fields.pop("job_group")
            updated = db.create_target(**fields, application_level=body.get("application_level", ""),
                                       user_research_notes=body.get("user_research_notes", ""),
                                       questions_raw=_field(body, "questions_raw", TEXT_MAX))
            tid = updated["id"]
            if group != updated["job_group"]:
                dropped = updated.get("questions_dropped")
                updated = db.update_target(tid, {"job_group": group})
                if dropped:
                    updated["questions_dropped"] = dropped
        record.update(source=source, mark=_mark(updated), content_mark=_content_mark(updated), focus=focus)
        write(conn, tid, record)
        attach_focus(updated, record)
    return updated


def undo(db, tid, body):
    """직전 공고와 그때 받은 분석만 되돌린다. 작성했던 서류와 현재 진행 단계는 유지한다."""
    from http_base import ApiError
    with db._write_transaction(), db._connect() as conn:
        current = db.get_target_detail(tid)
        if not current:
            raise KeyError("지원할 곳을 찾을 수 없어요.")
        record = read(conn, tid)
        if record.get("mark") != _mark(current) or not body.get("expected_updated_at"):
            raise conflict.ConflictError(current)
        conflict.check_expected_updated_at(current, body)
        previous = record.get("previous")
        if not previous:
            raise ApiError(409, "no_previous", "돌아갈 이전 공고가 없어요.")
        patch = {k: previous[k] for k in ("company", "role", "deadline", "url", "posting_text", "job_group", "intel")}
        back = {k: current[k] for k in patch}
        back.update(source=record["source"], intel=db.stored_intel(tid), focus=record.get("focus"))
        updated = db.update_target(tid, {**patch, "expected_updated_at": current["updated_at"]})
        restored = {"source": previous.get("source", {"text": updated["posting_text"]}),
                    "mark": _mark(updated), "content_mark": _content_mark(updated),
                    "previous": back, "focus": previous.get("focus")}
        write(conn, tid, restored)
        attach_focus(updated, restored)
        return updated
