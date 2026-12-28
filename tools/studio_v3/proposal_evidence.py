"""서버가 보관한 보류 초안에서 지금도 대조할 수 있는 경험만 읽는다."""

from contextlib import closing, contextmanager
from datetime import datetime
import re
import sqlite3
import unicodedata
from urllib.parse import unquote

import document_material
import private_material
import proposals
import record_flow
import records
import resume_layout
from db_common import SAFE_ID_RE, _safe_json_loads
from http_base import ApiError


_COVER = {"v3-cover-draft", "v3-cover-ab", "v3-cover-compare"}
_KINDS = {kind: {"cover"} for kind in _COVER}
_KINDS.update({"v3-resume-patch": {"resume"}, "v3-portfolio-patch": {"portfolio"},
               "v3-record-patch": set(record_flow.LABELS)})
_SCOPE = re.compile(r"target:([A-Za-z0-9_-]{4,40}):([A-Za-z0-9_-]{4,40})")
_MAX_CARDS = 30
_MAX_SOURCE_READS = 96
_MAX_FIELD_CHARS = 1800
_SENTENCES = re.compile(r"(?<=[.!?。！？])[^\S\r\n]+|[\r\n]+")
_SENSITIVE = re.compile(
    r"@|https?\s*:|www\.|\b(?:[\w-]+\.)+(?:com|org|net|kr|io|test)(?=\b|/)|"
    r"\b(?:\+?82[ .-]?)?(?:0\d{1,2})[ .-]?\d{3,4}[ .-]?\d{4}\b|"
    r"\b\d{6}\s*[-‐–]?\s*[1-8]\d{6}\b|"
    r"(?:주민\s*등록(?:\s*번호)?|생년\s*월일|연락처|휴대폰|휴대전화|이메일|계좌번호|주소|성명|실명|이름)\s*[:：=]|"
    r"[가-힣]+(?:시|구|군|동|읍|면)\s+[가-힣0-9]+(?:로|길|번지)\b|"
    r"[\w가-힣][\w가-힣.-]*\.(?:pdf|docx?|hwpx?|xlsx?|pptx?|csv|txt|zip|png|jpe?g)\b|"
    r"\b(?:v(?:er(?:sion)?)?|rev|build)[ ._#-]*\d|(?:내부|초안)\s*(?:버전|판본)\b|"
    r"(?:에이전트|모델|세션)(?:\s*(?:id|식별자|버전|이름))?\s*[:：=]|"
    r"\b(?:prop|out|src|tgt|undo)_[0-9a-f]{12}\b", re.I,
)


def _not_found():
    return ApiError(404, "proposal_not_found", "이 서류의 초안을 찾을 수 없어요.")


def _conflict(message):
    return ApiError(409, "proposal_conflict", message)


def _object(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _ids(value):
    return list(dict.fromkeys(sid for sid in value if isinstance(sid, str) and SAFE_ID_RE.fullmatch(sid)))


@contextmanager
def _read_snapshot(db):
    """기존 읽기 도우미도 같은 읽기 전용 SQLite 스냅샷을 사용한다."""
    local = db._transaction_local
    previous = getattr(local, "connection", None)
    with closing(sqlite3.connect(db.db_path.as_uri() + "?mode=ro", uri=True, timeout=db._lock_timeout)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        local.connection = conn
        try:
            yield conn
        finally:
            if previous is None:
                del local.connection
            else:
                local.connection = previous


def _pending(db, scope_key, proposal_id):
    chat = db.get_chat(scope_key)
    if chat.get("scope_key") != scope_key:
        raise _not_found()
    matches = [(patch, message.get("at")) for message in _list(chat.get("messages"))
               if isinstance(message, dict) and message.get("role") == "assistant"
               for patch in _list(message.get("patches"))
               if isinstance(patch, dict) and patch.get("proposal_id") == proposal_id]
    if len(matches) != 1:
        raise _not_found()
    patch, at = matches[0]
    if not isinstance(patch.get("kind"), str) or patch["kind"] not in _KINDS or not isinstance(patch.get("data"), dict):
        raise _not_found()
    status = patch.get("proposal_status")
    if status in ("accepted", "edited", "discarded") or patch.get("decided_at"):
        raise _conflict("이미 처리된 제안이에요.")
    if status != "pending":
        raise _not_found()
    return patch, at


def _timestamp(value):
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            return None
        if stamp.tzinfo is not None:
            return stamp
    return None


def _visibility(db, output, target):
    content = output["content"]
    kind = output["kind"]
    if kind == "cover":
        return set(_ids(_list(content.get("cited_source_ids"))))
    if kind in record_flow.LABELS:
        return set(record_flow.source_ids(content)) & set(target["linked_source_ids"])
    visible = set(document_material.visible_ids(db, output, target))
    if kind == "portfolio":
        visible.intersection_update(row.get("source_id") for row in _list(content.get("slides"))
                                    if isinstance(row, dict) and row.get("kind") == "project"
                                    and not row.get("unavailable_link") and not row.get("unavailable_slide"))
        visible.difference_update(resume_layout.disconnected_sources(content, target["id"], target["linked_source_ids"]))
    return visible


def _basis(kind, ref, output, *, legacy):
    """후보와 그중 확인할 증거를 분리한다. 옛 제안에 없는 증거는 비워 둔다."""
    basis = _object(ref.get("basis"))
    if kind in _COVER:
        marks = _object(ref.get("cover_cards"))
        choices = ref.get("saved_choices")
        saved = _ids(_list(choices))
        # cover_cards에는 이력·자격도 들어갈 수 있으므로 saved_choices로 범위를 좁힌다.
        candidates = saved if isinstance(choices, list) else _ids(marks)
        if legacy:
            return candidates, {}
        question = ref.get("question_mark")
        if question and question != proposals._hash_obj(output["title"]):
            raise _conflict("제안을 만든 뒤 자소서 문항이 바뀌었어요.")
        if not question:
            return candidates, {}
        common = _object(ref.get("common_cover_cards")) if kind == "v3-cover-compare" else marks
        return candidates, {sid: marks[sid] for sid in saved if isinstance(marks.get(sid), str)
                            and marks[sid] and marks[sid] == common.get(sid)}
    stamps = _object(basis.get("sources"))
    candidates = _ids(stamps)
    if legacy:
        return candidates, {}
    saved_kind = basis.get("kind")
    if saved_kind is not None and saved_kind != output["kind"]:
        raise _not_found()
    if kind != record_flow.PATCH and saved_kind is None:
        return candidates, {}
    if not isinstance(basis.get("updated_at"), str) or not basis["updated_at"]:
        return candidates, {}
    return candidates, {sid: stamps[sid] for sid in candidates if isinstance(stamps[sid], str) and stamps[sid]}


def _private_words(conn):
    row = conn.execute("SELECT value_json FROM settings WHERE key = 'app'").fetchone()
    profile = _object(_object(_safe_json_loads(row[0], {}) if row else {}).get("profile"))
    return ["".join(unicodedata.normalize("NFKC", value).casefold().split())
            for key in ("name", "contact", "link")
            if isinstance((value := profile.get(key)), str) and value.strip()]


def _evidence_item(card, source, words):
    # 수치는 같은 카드에서 지금 확인되고 공개된 값만 허용한다. 다른 경험의 원자료를 훑지 않는다.
    clean = records.safe_field(source["numbers"])
    privacy = private_material.Scope(sources=[source], ids=[source["id"]])
    names = [unicodedata.normalize("NFKC", name).strip().casefold()
             for attachment in _list(source.get("attachments")) if isinstance(attachment, dict)
             for key in ("name", "stored", "stored_name")
             if isinstance((name := attachment.get(key)), str) and name.strip()]

    def text(value, *, multiline=False):
        if not isinstance(value, str) or len(value) > _MAX_FIELD_CHARS:
            return ""
        parts = _SENTENCES.split(value) if multiline else [value]
        kept = []
        for sentence in parts:
            probe = unicodedata.normalize("NFKC", unquote(sentence)).casefold()
            compact = "".join(probe.split())
            if (_SENSITIVE.search(probe) or any(term in compact for term in words)
                    or any(term in probe for term in names)
                    or privacy.find(sentence, copied=False)):
                continue
            if safe := clean(sentence):
                kept.append(safe.strip())
        return " ".join(kept).strip()

    blocks = card["blocks"]
    item = {key: text(blocks.get(key), multiline=True) for key in ("role", "decision", "action")}
    result = "\n\n".join(filter(None, (text(blocks.get(key), multiline=True) for key in ("result_qual", "result_metric"))))
    return {"id": card["id"], "title": text(card.get("title")), **item, "result": result}


def read(db, body):
    if (not isinstance(body, dict) or set(body) != {"scope_key", "proposal_id"}
            or any(not isinstance(value, str) or not value for value in body.values())):
        raise ApiError(400, "bad_request", "대화 키와 제안 번호만 보내 주세요.")
    scope_key, proposal_id = body["scope_key"], body["proposal_id"]
    scope = _SCOPE.fullmatch(scope_key)
    if not scope or not SAFE_ID_RE.fullmatch(proposal_id):
        raise _not_found()
    tid, oid = scope.groups()

    with _read_snapshot(db) as conn:
        patch, at = _pending(db, scope_key, proposal_id)
        kind = patch["kind"]
        saved_ref = patch.get("target_ref")
        if saved_ref is not None and not isinstance(saved_ref, dict):
            raise _not_found()
        ref = saved_ref or {}
        ids = ref.get("target_id"), ref.get("output_id")
        legacy = all(field in (None, "") for field in ids)
        if (ref.get("source_id") or ref.get("scope_key", scope_key) != scope_key
                or (not legacy and ids != (tid, oid))):
            raise _not_found()
        row = conn.execute("SELECT kind, title, content_json FROM outputs WHERE id = ? AND target_id = ?",
                           (oid, tid)).fetchone()
        if not row or row["kind"] not in _KINDS[kind]:
            raise _not_found()
        target = conn.execute("SELECT id, company, role, url, posting_text, linked_source_ids_json "
                              "FROM targets WHERE id = ?", (tid,)).fetchone()
        if not target:
            raise _not_found()
        target = dict(target)
        target["linked_source_ids"] = _ids(_list(_safe_json_loads(target.pop("linked_source_ids_json"), [])))
        output = {"id": oid, "target_id": tid, "kind": row["kind"], "title": row["title"],
                  "content": _object(_safe_json_loads(row["content_json"], {}))}
        posting = ref.get("posting_mark")
        if not legacy and posting and posting != proposals.posting_mark(target):
            raise _conflict("제안을 만든 뒤 지원할 곳이나 공고가 바뀌었어요.")
        candidates, proof = _basis(kind, ref, output, legacy=legacy)
        if not proof:
            return {"items": [], "omitted": len(candidates)}

        content = output["content"]
        if output["kind"] in record_flow.LABELS:
            output["content"] = records.normalize_content(content)
        elif output["kind"] == "resume":
            output["content"] = dict(content, source_order=_ids(_list(content.get("source_order"))),
                                     excluded_source_ids=_ids(_list(content.get("excluded_source_ids"))))
        elif output["kind"] == "portfolio":
            # 숨겨진 장과 제외한 경험은 저장 원문에 남아 있어도 읽기 범위에 넣지 않는다.
            output["content"] = dict(content, slides=[s for s in _list(content.get("slides"))
                                                      if isinstance(s, dict) and isinstance(s.get("source_id"), str)])
        visible = _visibility(db, output, target)
        visible.difference_update(_ids(_list(content.get("excluded_source_ids"))))
        explicit = [*_list(ref.get("omitted")), *_list(_object(ref.get("basis")).get("omitted"))]
        visible.difference_update(_ids(sid.removeprefix("source:") for sid in explicit if isinstance(sid, str)))
        check = [sid for sid in candidates if sid in visible and sid in proof][:_MAX_SOURCE_READS]
        words = _private_words(conn) if check else []
        versions = _object(ref["cover_source_versions"]) if "cover_source_versions" in ref else None
        saved_at = _timestamp(at) if kind in _COVER else None
        items = []
        for sid in check:
            source = db.get_source(sid)
            if (not source or source.get("id") != sid or source.get("kind") != "experience"
                    or not isinstance(source.get("tags"), list)):
                continue
            if kind in _COVER:
                if versions is not None and (not versions.get(sid) or source["updated_at"] != versions[sid]):
                    continue
                # 지문만 남긴 구판도 답변이 저장된 뒤 바뀐 카드는 같은 문장으로 돌아왔더라도 숨긴다.
                if versions is None and saved_at:
                    updated = _timestamp(source["updated_at"])
                    if updated and updated > saved_at:
                        continue
                card = document_material.card(source)
                if proposals._hash_obj(card) != proof[sid]:
                    continue
            else:
                if source["updated_at"] != proof[sid]:
                    continue
                card = record_flow.material(source) if kind == record_flow.PATCH else document_material.card(source)
            items.append(_evidence_item(card, source, words))
            if len(items) == _MAX_CARDS:
                break
    return {"items": items, "omitted": len(candidates) - len(items)}
