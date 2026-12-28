"""내 경험(소스) · 첨부 파일 · 글 뽑기 · 휴지통."""
import pathlib
import urllib.parse

import db as v3_db
import upload_guard as v3_upload
from extract import _extract_uploaded_text
from http_base import MAX_BIN_BODY, ApiError


SAFE_INLINE_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

def source_list(req, method, segs, query):
    db = req.server.db
    kind = (query.get("kind") or [""])[0]
    return req.send_json(200, {"items": db.list_sources(kind)})


def source_create(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    return req.send_json(200, db.create_source(
        kind=b.get("kind") or "experience",
        title=b.get("title") or "",
        org=b.get("org") or "",
        period=b.get("period") or "",
        status=b.get("status") or "draft",
        blocks=b.get("blocks"),
        tags=b.get("tags"),
        # 새로 더하는 숫자는 언제나 '확인 필요'로 넣는다
        numbers=v3_db.numbers_from_screen(b.get("numbers")) if isinstance(b.get("numbers"), list) else None,
    ))


def number_schema(req, method, segs, query):
    return req.send_json(200, v3_db.get_number_schema())


def source_get(req, method, segs, query):
    db = req.server.db
    sid = segs[1]
    s = db.get_source(sid)
    if not s:
        raise KeyError("경험을 찾을 수 없어요.")
    return req.send_json(200, {"source": s, "chat": db.get_chat("source:" + sid)})


def source_put(req, method, segs, query):
    db = req.server.db
    sid = segs[1]
    import conflict as v3_conflict
    _src_patch = req._read_json()
    if isinstance(_src_patch.get("numbers"), list):
        # 새로 더하는 숫자는 언제나 '확인 필요'로 넣는다(있던 숫자만 확인 상태를 바꿀 수 있다)
        _src_cur = db.get_source(sid) or {}
        _src_patch["numbers"] = v3_db.numbers_from_screen(_src_patch["numbers"], _src_cur.get("numbers"))
    try:
        return req.send_json(200, db.update_source(sid, _src_patch))
    except v3_conflict.ConflictError as ce:
        return req.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})


def source_delete(req, method, segs, query):
    db = req.server.db
    sid = segs[1]
    return req.send_json(200, db.delete_source(sid))


def source_upload(req, method, segs, query):
    db = req.server.db
    sid = segs[1]
    fname = (query.get("name") or ["file.bin"])[0]
    raw = req._read_raw(MAX_BIN_BODY)
    saved = db.attach_file_to_source(sid, fname, raw)
    ext = pathlib.Path(fname or "").suffix.lower()
    claimed_img = ext in v3_upload.SAFE_IMAGE_EXTS
    is_img = bool((saved.get("attachments") or [{}])[-1].get("is_image"))
    doc_exts = {".pdf", ".pptx", ".docx", ".txt", ".md", ".markdown", ".csv", ".json"}
    extract_info = {
        "chars": 0,
        "attempted": False,
        "is_image": is_img,
        "warning": "",
        "max_upload_mb": MAX_BIN_BODY // (1024 * 1024),
    }
    if claimed_img and not is_img:
        extract_info["warning"] = "파일 이름 끝은 이미지지만 실제 이미지가 아니에요. 깨진 미리보기를 막기 위해 일반 첨부 파일로 저장했어요."
    elif is_img:
        extract_info["warning"] = "이미지를 첨부했어요. 그림 속 글자는 AI가 직접 읽지 못해요."
    elif ext in doc_exts:
        extract_info["attempted"] = True
        try:
            got = _extract_uploaded_text(fname, raw)
            extract_info["chars"] = int(got.get("chars") or len(got.get("text") or ""))
        except ApiError as ae:
            extract_info["chars"] = 0
            extract_info["warning"] = ae.message
        except Exception:
            extract_info["chars"] = 0
            extract_info["warning"] = "파일을 첨부했어요. 다만 글자를 뽑지 못해 AI가 내용을 직접 읽지 못해요. 필요한 내용은 카드에 직접 적어 주세요."
    else:
        extract_info["warning"] = "파일을 첨부했어요. 이 형식에서는 글자를 뽑지 못해 AI가 내용을 직접 읽지 못해요."
    out = dict(saved)
    out["upload_extract"] = extract_info
    return req.send_json(200, out)


def source_cleanup(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, db.cleanup_empty_source(segs[1]))


def attachment_delete(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, db.delete_source_attachment(segs[1], segs[3]))


def source_file(req, method, segs, query):
    db = req.server.db
    fp = db.resolve_source_file(segs[1], segs[2])
    ext = fp.suffix.lower()
    raw_bytes = fp.read_bytes()
    file_csp = ("Content-Security-Policy", "default-src 'none'; sandbox")
    actual_mime = v3_upload.detect_image_mime(raw_bytes) if ext in SAFE_INLINE_IMAGE_TYPES else ""
    if actual_mime:
        return req.send_bytes(200, raw_bytes, actual_mime, [file_csp])
    fn = urllib.parse.quote(fp.name, safe="")
    return req.send_bytes(
        200,
        raw_bytes,
        "application/octet-stream",
        [file_csp, ("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)],
    )


def extract_file(req, method, segs, query):
    fname = (query.get("name") or ["doc.txt"])[0]
    raw = req._read_raw(MAX_BIN_BODY)
    return req.send_json(200, _extract_uploaded_text(fname, raw))


def trash_list(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, {"items": db.list_trash()})


def trash_restore(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    try:
        return req.send_json(200, db.restore_trash(b.get("bundle_id") or ""))
    except v3_db.TrashAlreadyRestoredError as e:
        raise ApiError(409, "already_restored", str(e))
    except v3_db.TrashParentMissingError as e:
        raise ApiError(409, "parent_missing", str(e))


ROUTES = [
    ('GET', r"sources", source_list),
    ('POST', r"sources", source_create),
    ('GET', r"sources/number-schema", number_schema),
    ('GET', r"sources/[^/]+", source_get),
    ('PUT', r"sources/[^/]+", source_put),
    ('DELETE', r"sources/[^/]+", source_delete),
    ('POST', r"sources/[^/]+/upload", source_upload),
    ('POST', r"sources/[^/]+/cleanup-if-empty", source_cleanup),
    ('DELETE', r"sources/[^/]+/attachments/[^/]+", attachment_delete),
    ('GET', r"files/[^/]+/[^/]+", source_file),
    ('POST', r"extract-file", extract_file),
    ('GET', r"trash", trash_list),
    ('POST', r"trash/restore", trash_restore),
]
