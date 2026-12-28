#!/usr/bin/env python3
"""커리어 스튜디오 v3 AI 초안(제안) 관리와 받기 · 고쳐서 받기 · 버리기 저장 로직.

모든 AI 제안(v3-source-card, v3-target-intel, v3-resume-patch, v3-portfolio-patch,
v3-cover-draft, v3-cover-ab)은 대화 기록(chats.messages_json)의 patches 안에
proposal_id 와 proposal_status('pending' | 'accepted' | 'edited' | 'discarded') 로 남는다.
이 고침 이전에 저장된 예전 패치(proposal_status 없음)는 이미 끝난 것으로 보고 되살리지 않는다.
"""
import copy
import document_material
import hashlib
import json
import pathlib
import sys
import zlib
from collections import Counter

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai_reply_guard  # noqa: E402
import ai_cards  # noqa: E402
import card_split  # noqa: E402
import cover_revision
import conflict as v3_conflict  # noqa: E402
import db as v3_db  # noqa: E402
import decisions as v3_decisions  # noqa: E402
import focus_version  # noqa: E402
import intel_check as v3_intel_check  # noqa: E402
import research_brief
import research_sources
import posting_parser as v3_pp  # noqa: E402
import rlhf as v3_rlhf  # noqa: E402
import number_check as v3_numbers  # noqa: E402
import reference_choice
import resume_layout
import sentence_rewrite  # noqa: E402

PROPOSAL_KINDS = (
    "v3-source-card",
    "v3-new-source",
    "v3-target-intel",
    "v3-resume-patch",
    "v3-portfolio-patch",
    "v3-record-patch",
    "v3-cover-draft",
    "v3-cover-ab",
    "v3-cover-plan",
    "v3-cover-compare",
)
SOURCE_KINDS = ("v3-source-card", "v3-new-source")  # 경험 카드를 바꾸거나 만드는 제안
COVER_TEXT_KINDS = ("v3-cover-draft", "v3-cover-ab", "v3-cover-compare")
FOCUS_KINDS = COVER_TEXT_KINDS + ("v3-cover-plan", "v3-resume-patch")
VALID_ACTIONS = ("accept", "edit", "discard")


class ProposalConflictError(Exception):
    """이미 처리됐거나 결정할 수 없는 제안을 다시 처리하려 할 때."""


class ProposalAccessError(Exception):
    """다른 대화나 다른 대상의 제안을 처리하려 할 때."""


class ProposalUndoExpiredError(Exception):
    """이미 되돌렸거나 받은 뒤에 내용이 바뀌어 되돌릴 수 없을 때."""


UNDO_LABELS = {
    "v3-source-card": "소스 카드 정리",
    "v3-target-intel": "기업 분석",
    "v3-resume-patch": "맞춤 이력서 초안",
    "v3-portfolio-patch": "16:9 포트폴리오 초안",
    "v3-cover-draft": "자소서 초안",
    "v3-cover-ab": "A/B 자소서 초안",
    "v3-cover-compare": "견주기 자소서 초안",
    "v3-cover-plan": "쓰기 전 계획",
}


def _hash_obj(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _load_undo_map(db: v3_db.CareerDB) -> dict:
    with db._connect() as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key = 'proposal_undo'").fetchone()
    if not row:
        return {}
    try:
        parsed = json.loads(row["value_json"])
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _save_undo_map(db: v3_db.CareerDB, umap: dict) -> None:
    with db._connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value_json) VALUES('proposal_undo', ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            (json.dumps(umap, ensure_ascii=False),),
        )


def _record(db: v3_db.CareerDB, kind: str, sid: str, tid: str, oid: str):
    """제안이 바꾸는 것(소스 · 지원할 곳 · 서류)의 지금 기록. 나눈 카드는 받아서 만든 새 카드다."""
    if kind in SOURCE_KINDS:
        return db.get_source(sid)
    if kind == "v3-target-intel":
        return db.get_target_detail(tid)
    return db.get_output(oid)


def _record_fingerprint(db: v3_db.CareerDB, kind: str, sid: str, tid: str, oid: str):
    cur = _record(db, kind, sid, tid, oid)
    if not cur:
        return None
    if kind in SOURCE_KINDS:
        digest = _hash_obj({
            "title": cur.get("title"),
            "org": cur.get("org"),
            "period": cur.get("period"),
            "status": cur.get("status"),
            "blocks": cur.get("blocks"),
            "numbers": cur.get("numbers"),
            "tags": cur.get("tags"),
        })
        return str(cur.get("updated_at") or ""), digest

    if kind == "v3-target-intel":
        digest = _hash_obj({
            "company": cur.get("company"),
            "role": cur.get("role"),
            "deadline": cur.get("deadline"),
            "posting_text": cur.get("posting_text"),
            "stage": cur.get("stage"),
            "intel": cur.get("intel"),
            "linked_source_ids": cur.get("linked_source_ids"),
            "outputs": cur.get("outputs"),
        })
        return str(cur.get("updated_at") or ""), digest

    digest = _hash_obj({
        "title": cur.get("title"),
        "limit_chars": cur.get("limit_chars"),
        "count_rule": cur.get("count_rule"),
        "content": cur.get("content"),
    })
    return str(cur.get("updated_at") or ""), digest


def _cover_mark(db: v3_db.CareerDB, kind: str, oid: str) -> str:
    """자소서 문항의 글과 고른 것의 표. 소제목 켬 · 끔은 글이 아니라 다음 초안의 설정이라 뺀다. 화면이 저장하며 채우는 빈 칸과 처음 값도 뺀다."""
    out = db.get_output(oid) if kind.startswith("v3-cover-") else None
    if not out:
        return ""
    chosen = {k: v for k, v in (out.get("content") or {}).items() if v and k not in ("subtitle", "points_initialized") and (k, v) != ("appeal_level", 50)}
    return _hash_obj([out.get("title"), out.get("limit_chars"), out.get("count_rule"), chosen])


def _draft_in_chat(db: v3_db.CareerDB, entry: dict) -> bool:
    msgs = db.get_chat(str(entry.get("scope_key") or "")).get("messages") or []
    return any(p.get("proposal_id") == entry.get("proposal_id") for m in msgs for p in m.get("patches") or [] if isinstance(p, dict))


def _unchanged(db: v3_db.CareerDB, entry: dict) -> bool:
    """받은 뒤로 그대로인지. 자소서는 소제목만 켜고 껐으면 그대로인 것으로 본다."""
    kind, ref = str(entry.get("kind") or ""), entry.get("target_ref") or {}
    sid, tid, oid = (str(ref.get(k) or "") for k in ("source_id", "target_id", "output_id"))
    fp = _record_fingerprint(db, kind, sid, tid, oid)
    if not fp:
        return False
    # 기업 자료를 넣거나 모으면 지원할 곳의 판(updated_at)만 바뀐다. 되돌리기가 쓰는 칸은 표(digest)가 모두 본다
    if kind == "v3-new-source" and not _draft_in_chat(db, entry):
        return False  # 되돌리면 초안을 다시 정하게 한다는 약속을 지킬 수 없다
    same = fp[1] == entry.get("after_digest") and (kind == "v3-target-intel" or fp[0] == entry.get("after_updated_at"))
    return same or bool(entry.get("after_mark")) and entry["after_mark"] == _cover_mark(db, kind, oid)


def _capture_before_snapshot(db: v3_db.CareerDB, kind: str, sid: str, tid: str, oid: str) -> dict:
    if kind == "v3-source-card":
        cur = db.get_source(sid)
        if not cur:
            raise KeyError("소스를 찾을 수 없습니다.")
        return {
            "title": cur.get("title", ""),
            "org": cur.get("org", ""),
            "period": cur.get("period", ""),
            "status": cur.get("status", "draft"),
            "blocks": copy.deepcopy(cur.get("blocks") or {}),
            "numbers": copy.deepcopy(cur.get("numbers") or []),
            "tags": copy.deepcopy(cur.get("tags") or []),
        }

    if kind == "v3-target-intel":
        cur = db.get_target_detail(tid)
        if not cur:
            raise KeyError("지원 기업을 찾을 수 없습니다.")
        return {
            "company": cur.get("company", ""),
            "deadline": cur.get("deadline", ""),
            "stage": cur.get("stage", "준비중"),
            "intel": db.stored_intel(tid),
            "linked_source_ids": copy.deepcopy(cur.get("linked_source_ids") or []),
            "outputs": [
                {"id": o["id"], "content": db.stored_content(o["id"])}
                for o in (cur.get("outputs") or [])
            ],
        }

    cur = db.get_output(oid)
    if not cur:
        raise KeyError("서류 항목을 찾을 수 없습니다.")
    return {"content": db.stored_content(oid)}


def get_proposal_undo(db: v3_db.CareerDB, scope_key: str) -> dict:
    """해당 자리에서 방금 받은 AI 초안을 1회 되돌릴 수 있는지 확인한다.
    받은 뒤에 사용자가 직접 고쳤거나 대상이 사라졌으면 자동으로 되돌리기를 지운다."""
    skey = str(scope_key or "").strip()
    if not skey:
        return {"available": False, "undo": None}
    with db._write_transaction():
        umap = _load_undo_map(db)
        entry = umap.get(skey)
        if not isinstance(entry, dict):
            return {"available": False, "undo": None}
        if not _unchanged(db, entry):
            umap.pop(skey, None)
            _save_undo_map(db, umap)
            return {"available": False, "undo": None}
        return {
            "available": True,
            "undo": {
                "undo_id": entry.get("undo_id", ""),
                "scope_key": skey,
                "kind": entry.get("kind", ""),
                "label": entry.get("label", "AI 초안"),
                "created_at": entry.get("created_at", ""),
            },
        }


def undo_proposal(db: v3_db.CareerDB, scope_key: str, undo_id: str) -> dict:
    """방금 받은 AI 초안을 받기 직전 내용으로 한 번만 되돌린다."""
    skey = str(scope_key or "").strip()
    uid = str(undo_id or "").strip()
    if not skey or not uid:
        raise ValueError("되돌릴 자리와 번호가 필요해요.")
    with db._write_transaction():
        umap = _load_undo_map(db)
        entry = umap.get(skey)
        if not isinstance(entry, dict) or entry.get("undo_id") != uid:
            raise ProposalUndoExpiredError("이미 되돌렸거나 다른 내용을 받아 되돌릴 수 없어요.")

        kind = str(entry.get("kind") or "")
        ref = entry.get("target_ref") or {}
        sid = str(ref.get("source_id") or "")
        tid = str(ref.get("target_id") or "")
        oid = str(ref.get("output_id") or "")

        gone = kind == "v3-new-source" and not db.get_source(sid) and _draft_in_chat(db, entry)  # 다른 창에서 이미 지운 카드. 초안만 다시 정하게 한다
        if not gone and not _unchanged(db, entry):
            if kind == "v3-new-source" and not _draft_in_chat(db, entry):
                raise ProposalUndoExpiredError("초안이 있던 대화를 비워 되돌릴 수 없어요. 필요 없으면 새 카드를 지워 주세요.")
            raise ProposalUndoExpiredError("받은 뒤에 직접 고친 내용이 있어 되돌릴 수 없어요.")

        before = entry.get("before") or {}
        if kind == "v3-source-card":
            result = db.update_source(sid, {
                "title": before.get("title", ""),
                "org": before.get("org", ""),
                "period": before.get("period", ""),
                "status": before.get("status", "draft"),
                "blocks": copy.deepcopy(before.get("blocks") or {}),
                "numbers": copy.deepcopy(before.get("numbers") or []),
                "tags": copy.deepcopy(before.get("tags") or []),
            }, _replace_blocks=True)
        elif kind == "v3-new-source":
            if not gone:
                db.delete_source(sid)  # 휴지통에 사본이 남는다
            _reopen(db, skey, str(entry.get("proposal_id") or ""))
            result = None
        elif kind == "v3-target-intel":
            db.update_target(tid, {
                "company": before.get("company", ""),
                "deadline": before.get("deadline", ""),
                "stage": before.get("stage", "준비중"),
                "intel": copy.deepcopy(before.get("intel")),
                "linked_source_ids": copy.deepcopy(before.get("linked_source_ids") or []),
            })
            for saved_out in before.get("outputs") or []:
                soid = str((saved_out or {}).get("id") or "")
                if soid and db.get_output(soid):
                    db.update_output(soid, {"content": copy.deepcopy(saved_out.get("content") or {}), "snapshot": True})
            result = db.get_target_detail(tid)
        else:
            content = copy.deepcopy(before.get("content") or {})
            now = db.stored_content(oid) or {}
            if kind.startswith("v3-cover-") and "subtitle" in now:  # 받은 뒤에 켜고 끈 설정은 되돌리지 않는다(포트폴리오의 subtitle 은 부제 글이다)
                content["subtitle"] = now["subtitle"]
            patch = {"content": content, "snapshot": True}
            if kind in ("v3-cover-plan", "v3-cover-draft"):
                patch["reviewed_reference"] = reference_choice.RESTORE_PLAN_REVIEW
            result = db.update_output(oid, patch)

        umap.pop(skey, None)
        _save_undo_map(db, umap)
        return {
            "undone": True,
            "undo_id": uid,
            "scope_key": skey,
            "kind": kind,
            "label": entry.get("label", "AI 초안"),
            "result": result,
        }


def _reopen(db: v3_db.CareerDB, scope_key: str, proposal_id: str) -> None:
    """받은 것을 되돌린 나눈 카드는 다시 정할 초안으로 돌려놓는다. 다시 나누면 다른 카드가 와서 이것을 살릴 길이 없다."""
    msgs = db.get_chat(scope_key).get("messages") or []
    for patch in (p for m in msgs for p in m.get("patches") or [] if isinstance(p, dict) and p.get("proposal_id") == proposal_id):
        patch["proposal_status"] = "pending"
        patch.pop("decided_at", None)
    _save_messages(db, scope_key, msgs, v3_db.now_iso())


def _save_messages(db: v3_db.CareerDB, scope_key: str, msgs: list, at: str) -> None:
    with db._connect() as conn:
        conn.execute("UPDATE chats SET messages_json = ?, updated_at = ? WHERE scope_key = ?",
                     (json.dumps(msgs, ensure_ascii=False), at, scope_key))


def posting_mark(target: dict) -> str:
    """공고가 바뀌어도 같은 지원처의 예전 제안이 새 공고에 반영되지 않게 한다."""
    return _hash_obj([target.get(k) or "" for k in ("company", "role", "url", "posting_text")])


def text_mark(output: dict) -> str:
    """자소서 글의 표. 초안이 온 뒤에 저장된 글이 바뀌었는지 볼 때 쓴다."""
    return "%08x" % zlib.crc32(((output.get("content") or {}).get("text") or "").strip().encode("utf-8"))


def pending_cover_draft(chat: dict, output: dict):
    """같은 문항에서 원고가 바뀌기 전까지 화면에 남는 가장 최근 초안 한 장."""
    for message in reversed(chat.get("messages") or []):
        for patch in reversed(message.get("patches") or []):
            if (not isinstance(patch, dict) or patch.get("kind") != "v3-cover-draft"
                    or patch.get("proposal_status") == "discarded"):
                continue
            # 최신 카드가 지난 자료에 딸린 것이라도 그보다 오래된 제안으로 돌아가지 않는다.
            ref = patch.get("target_ref") or {}
            if (patch.get("proposal_status") != "pending"
                    or (ref.get("output_id") and ref["output_id"] != output.get("id"))
                    or (ref.get("question_mark") and ref["question_mark"] != _hash_obj(output.get("title") or ""))
                    or (ref.get("text_mark") or text_mark({})) != text_mark(output)):
                return None
            return message, patch
    return None


def prepare_patches_for_storage(patches: list, mode: str, body: dict, db: v3_db.CareerDB, *,
                                cover_output=None, materials=None, compared_with=None) -> list:
    """대화 기록에 저장하기 전, AI 제안 패치마다 proposal_id 와 'pending' 상태를 붙인다.
    기업 분석(v3-target-intel)은 내부 ID 만 정화하고 DB 에 자동 저장하지 않는다.
    """
    if not isinstance(patches, list):
        return []
    id_to_title = {s["id"]: s["title"] for s in db.list_sources()}
    ref = {
        "mode": str(mode or ""),
        "source_id": str(body.get("source_id") or ""),
        "target_id": str(body.get("target_id") or ""),
        "output_id": str(body.get("output_id") or ""),
    }
    context = getattr(materials, "cover_ctx", None)
    number_basis = None
    out = []
    for p in patches:
        if not isinstance(p, dict):
            continue
        item = copy.deepcopy(p)
        kind = item.get("kind")
        ai_reply_guard.remember_ask(item, body)
        if kind in PROPOSAL_KINDS and isinstance(item.get("data"), dict):
            if kind == "v3-target-intel":
                item["data"] = ai_cards.sanitize_intel_obj(item["data"], id_to_title)
                research_brief.bind(item["data"], getattr(materials, "research_context", None))
            item["proposal_id"] = v3_db.new_id("prop")
            item["proposal_status"] = "pending"
            item["target_ref"] = dict(ref)
            if mode == "write" and not body.get("rewrite_sentences"):
                notes = document_material.wording_notes(kind, item["data"], getattr(materials, "kept_words", None))
                notes += document_material.cover_result_notes(kind, item["data"], context, compared_with)
                if notes:
                    item["meaning_notes"] = notes + (item.get("meaning_notes") or [])
            if kind == "v3-record-patch" or kind in ("v3-resume-patch", "v3-portfolio-patch") and item.get("basis"):
                item["target_ref"]["basis"] = item.pop("basis", {})
            if getattr(materials, "posting_mark", None):
                item["target_ref"]["posting_mark"] = materials.posting_mark
            if kind == "v3-target-intel" and getattr(materials, "research_mark", None):
                item["target_ref"]["research_mark"] = materials.research_mark
            if kind in FOCUS_KINDS and getattr(materials, "focus_mark", None):
                item["target_ref"]["focus_mark"] = materials.focus_mark
            if kind == "v3-cover-plan":
                for key in ("ask_answers", "correction", "paragraph_notes"):
                    item["data"].pop(key, None)
                if context is not None and item["target_ref"].get("focus_mark"):
                    # 응답이나 수락 요청이 아니라 실제 전송한 요청에서 재료와 내 답을 가져온다.
                    item["target_ref"]["used_reference_flow"] = bool(context.reference_flow)
                    answers, _ = v3_decisions.partition_plan_questions(context.plan or {})
                    if answers:
                        item["data"]["ask_answers"] = answers
                    item["data"].update(cover_revision.extras(context.plan))
            if kind == "v3-source-card" and getattr(materials, "source_version", None):
                item["target_ref"]["source_version"] = materials.source_version
            if cover_output and kind.startswith("v3-cover-"):
                item["target_ref"]["question_mark"] = _hash_obj(cover_output.get("title") or "")
                # 보기·견주기 모두 요청을 만든 순간에 실제로 보낸 자료만 대조한다.
                # 답을 기다리는 사이 바뀐 카드를 새 근거로 삼지 않는다.
                if context:
                    if number_basis is None:
                        from cover_request import number_basis as cover_numbers
                        number_basis = cover_numbers(context)
                        if compared_with is not None:
                            number_basis = v3_numbers.common_cover_basis(number_basis, cover_numbers(compared_with))
                    item["target_ref"]["cover_number_basis"] = number_basis
                    marks = {s["id"]: _hash_obj(s) for s in context.linked + context.credentials}
                    if marks:
                        item["target_ref"]["cover_cards"] = marks
                        content = cover_output.get("content") or {}
                        choices = [s["id"] for s in context.linked]
                        item["target_ref"]["saved_choices"] = choices
                        versions = getattr(context, "source_versions", None)
                        if versions is not None:
                            item["target_ref"]["cover_source_versions"] = {sid: versions.get(sid) for sid in choices}
                        if kind == "v3-cover-compare" and compared_with is not None:
                            # 두 글을 따로 만들었다면 양쪽에 같은 판으로 보낸 경험만 보여 준다.
                            other = getattr(compared_with, "source_versions", None)
                            common = {}
                            for card in compared_with.linked:
                                sid = card["id"]
                                if sid not in choices or marks[sid] != _hash_obj(card):
                                    continue
                                if versions is not None or other is not None:
                                    if not versions or not other or not versions.get(sid) or versions[sid] != other.get(sid):
                                        continue
                                common[sid] = marks[sid]
                            item["target_ref"]["common_cover_cards"] = common
                        if context.credentials and content.get("include_credentials"):
                            item["target_ref"]["used_credentials"] = True
                if kind != "v3-cover-plan":
                    item["target_ref"]["text_mark"] = text_mark(cover_output)
            if kind == "v3-cover-draft":
                data = item["data"]
                hints = data.pop("plan_hints", None)
                data.pop("plan_changes", None)
                # 모양만 바꾸거나 특정 문장만 고르는 요청은 구성 변경을 제안하지 않는다.
                if (context and item["target_ref"].get("focus_mark") and getattr(context, "plan", None)
                        and not any(body.get(k) for k in ("write_new", "rewrite_sentences", "fast_track", "compare_mode"))
                        and not data.get("edits") and "cover_plan" not in (body.get("exclude_items") or ())):
                    prior = getattr(context, "waiting_changes", ())
                    if any(str(key).startswith("history:") for key in body.get("exclude_items") or ()):
                        prior = ()
                    for line in getattr(materials, "consultations", ()):
                        prior = cover_revision.suggest(line, plan=context.plan, prior=prior)
                    changes = cover_revision.suggest(body.get("message"), hints, plan=context.plan, prior=prior)
                    if changes:
                        item["target_ref"]["revision_schema"] = 1
                        data["plan_changes"] = changes
                # 초안을 쓰는 사이 바뀐 본문에 옛 초안이 딸려가지 않게 한다.
                original = cover_output if cover_output is not None and not item["data"].get("edits") else db.get_output(ref["output_id"])
                item["target_ref"]["text_mark"] = text_mark(original or {})
        out.append(item)
    return out


def _check_proposal_basis(db, target_patch, cur, *, act="accept", payload=None, current_target=None, card_marks=None,
                          pending_versions=None):
    """목록을 읽을 때와 실제로 받을 때 같은 기준을 쓴다. 받는 순간에는 트랜잭션 안에서 다시 확인한다."""
    ref = target_patch.get("target_ref") or {}
    kind = target_patch["kind"]
    if payload is None:
        payload = target_patch.get("data") or {}
    marks = card_marks if card_marks is not None else {}
    sentence_edits = kind == "v3-cover-draft" and bool(payload.get("edits"))
    saved_focus = ref.get("focus_mark") if kind in FOCUS_KINDS else None
    if current_target is None and (saved_focus or ref.get("posting_mark")):
        current_target = db.get_target_detail(ref.get("target_id") or "")
    if ref.get("posting_mark") and ref["posting_mark"] != posting_mark(current_target or {}):
        raise ProposalConflictError("초안을 부탁한 뒤 회사나 공고가 바뀌었어요. 새 공고로 다시 부탁해 주세요.")
    if ref.get("research_mark") and ref["research_mark"] != research_sources.evidence_mark(current_target or cur or {}):
        raise ProposalConflictError("기업 자료나 조사 조건이 바뀌었어요. 지금 자료로 다시 분석해 주세요.")
    if ref.get("question_mark") and cur:
        content = cur.get("content") or {}
        choices = set(content.get("cited_source_ids") or [])
        if (any(s not in choices for s in ref.get("saved_choices") or [])
                or ref.get("used_credentials") and not content.get("include_credentials")):
            raise ProposalConflictError("초안을 부탁한 뒤 문항에서 뺀 자료가 있어요. 남은 자료로 다시 부탁해 주세요.")
    resume_links = None
    if saved_focus and cur and cur["kind"] == "resume":
        resume_links = resume_layout.linked_for_resume(db, current_target or {}, cur["content"])
    if saved_focus and saved_focus != focus_version.mark(current_target, cur, resume_links=resume_links):
        if kind == "v3-resume-patch":
            raise ProposalConflictError("초안을 부탁한 뒤 이력서 본문이나 고른 경험, 강조할 내용 또는 지원 구분이 바뀌었어요. 지금 이력서로 다시 부탁해 주세요.")
        raise ProposalConflictError("부탁한 뒤 문항이나 분량 기준, 고른 근거, 계획 또는 지원 구분이 바뀌었어요. 지금 문항으로 다시 부탁해 주세요.")
    if ref.get("source_version") and ref["source_version"] != (cur or {}).get("updated_at"):
        raise ProposalConflictError("초안을 부탁한 뒤 경험을 수정했어요. 지금 글을 보존했어요. 다시 부탁해 주세요.")
    if ref.get("question_mark"):
        if not cur or (not saved_focus and ref["question_mark"] != _hash_obj(cur.get("title") or "")):
            raise ProposalConflictError("초안을 부탁한 뒤 문항이 바뀌었어요. 새 문항으로 다시 부탁해 주세요.")
        versions = ref.get("cover_source_versions") or {}
        for source_id, mark in (ref.get("cover_cards") or {}).items():
            if pending_versions is not None:
                # 조회는 전송 시점의 근거를 우선한다. 자료 판이 없는 옛 숫자 검사는
                # 원문을 다시 열지 않는다. 실제 수락은 아래 지문 검사를 항상 거친다.
                if not saved_focus and source_id not in versions:
                    continue
                if versions.get(source_id) and versions[source_id] == pending_versions.get(source_id):
                    continue
            if source_id not in marks:
                current = db.get_source(source_id)
                marks[source_id] = _hash_obj(document_material.card(current)) if current else None
            if not marks[source_id] or marks[source_id] != mark:
                raise ProposalConflictError("초안을 부탁한 뒤 근거로 쓴 경험이나 이력이 바뀌었어요. 지금 자료를 확인하고 다시 부탁해 주세요.")
    if kind in COVER_TEXT_KINDS:
        if not saved_focus and cur["content"].get("reference_pick"):
            raise ProposalConflictError("부탁할 때의 참고 글을 확인할 수 없어요. 지금 참고 글로 다시 부탁해 주세요.")
        if not sentence_edits:
            # 자료를 확인한 문장 제안은 사용자가 직접 고친 전체 글로 받을 수도 있다.
            proposed = target_patch.get("data") or {}
            rewritten = (saved_focus and act == "edit" and kind == "v3-cover-draft"
                         and proposed.get("edits") and isinstance(payload.get("text"), str)
                         and payload["text"].strip()
                         and payload["text"].strip() != str(proposed.get("text") or "").strip())
            original_text = ref.get("text_mark")
            if original_text and not rewritten and original_text != text_mark(cur):
                raise ProposalConflictError("초안을 부탁한 뒤 본문이 바뀌었어요. 지금 글을 유지했어요. 필요한 문장만 복사하거나 다시 부탁해 주세요.")
            if not original_text and (cur["content"].get("text") or "").strip():
                raise ProposalConflictError("부탁할 때의 본문을 확인할 수 없어요. 지금 글을 유지했어요. 필요한 문장만 복사하거나 다시 부탁해 주세요.")


def _pending_cover_reason(db, patch, scope_key, cache, marks):
    if patch.get("kind") not in COVER_TEXT_KINDS + ("v3-cover-plan",):
        return ""
    ref = patch.get("target_ref") or {}
    tid, oid = ref.get("target_id"), ref.get("output_id")
    if not tid or not oid or scope_key != f"target:{tid}:{oid}":
        return "지금 문항에서 만든 제안인지 확인할 수 없어요."
    if not cache:
        cache["target"] = db.get_target_detail(tid)
        cache["output"] = db.get_output(oid)
    current = cache["output"]
    if not current or current.get("target_id") != tid or current.get("kind") != "cover":
        return "지금 문항의 내용을 확인할 수 없어요."
    try:
        versions = cache.setdefault("versions", {})
        missing = (ref.get("cover_source_versions") or {}).keys() - versions.keys()
        if missing:
            versions.update(db.source_versions(missing))
        _check_proposal_basis(db, patch, current, current_target=cache["target"], card_marks=marks,
                              pending_versions=versions)
    except ProposalConflictError as e:
        return str(e)
    return ""


def list_pending_proposals(db: v3_db.CareerDB, scope_key: str, attachment_extractor=None) -> list:
    """대화 기록에서 아직 정하지 않은('pending') 제안만 꺼내 실시간 숫자 검사와 함께 돌려준다.
    proposal_status 가 없는 예전 답의 제안은 이미 저장된 것으로 보고 되살리지 않는다.
    """
    chat = db.get_chat(scope_key)
    items = []
    cover_cache, marks = {}, {}
    titles = {}  # 나눈 카드와 제목이 같은 카드가 이미 있는지
    if card_split.waiting(chat):
        titles = {card_split.title_key(s["title"]): s["title"] for s in db.list_sources() if "source:" + s["id"] != scope_key}
    for msg in chat.get("messages") or []:
        if msg.get("role") != "assistant":
            continue
        for p in msg.get("patches") or []:
            if not isinstance(p, dict):
                continue
            if p.get("proposal_status") != "pending" or not p.get("proposal_id"):
                continue
            if p.get("kind") not in PROPOSAL_KINDS or not isinstance(p.get("data"), dict):
                continue
            ref = p.get("target_ref") or {}
            if p["kind"] == "v3-target-intel":
                # 기업 분석은 내 소스가 아니라 모아 둔 기업 자료와 공고에 맞춰 본다(결정 Q107 A, T83)
                try:
                    _tid = ref.get("target_id") or ""
                    if not _tid and scope_key.startswith("target:") and scope_key.endswith(":intel"):
                        _tid = scope_key[len("target:"):-len(":intel")]
                    nc = v3_intel_check.check_for_target(db, _tid, p["data"])
                except Exception:
                    nc = None
            else:
                nc = v3_numbers.check_patch(
                    p["kind"],
                    p["data"],
                    db,
                    target_ref=ref,
                    attachment_extractor=attachment_extractor,
                )
            stale = _pending_cover_reason(db, p, scope_key, cover_cache, marks)
            if p["kind"] == "v3-target-intel" and ref.get("posting_mark"):
                if "target" not in cover_cache:
                    cover_cache["target"] = db.get_target_detail(_tid)
                if ref["posting_mark"] != posting_mark(cover_cache.get("target") or {}):
                    stale = "공고나 직무가 바뀌기 전의 분석이에요. 현재 공고로 다시 조사해 주세요."
                elif ref.get("research_mark") and ref["research_mark"] != research_sources.evidence_mark(cover_cache.get("target") or {}):
                    stale = "기업 자료나 조사 조건이 바뀌기 전의 분석이에요. 지금 자료로 다시 분석해 주세요."
            visible_data = (
                v3_decisions.strip_compare_secrets(p["data"])
                if p["kind"] == "v3-cover-compare"
                else p["data"]
            )
            items.append({
                "scope_key": scope_key,
                "message_id": msg.get("id") or "",
                "at": msg.get("at") or "",
                "proposal_id": p["proposal_id"],
                "kind": p["kind"],
                "status": "pending",
                **({"stale_reason": stale} if stale else {}),
                "data": visible_data,
                **({"research_brief": research_brief.build(cover_cache["target"], visible_data)}
                   if p["kind"] == "v3-target-intel" and not stale and cover_cache.get("target") else {}),
                "target_ref": ref,
                "number_check": nc,
                **({"meaning_notes": p["meaning_notes"]} if p.get("meaning_notes") else {}),
                **({"same_title": titles.get(card_split.title_key(p["data"].get("title")), "")} if p["kind"] == "v3-new-source" else {}),
            })
    return items


def apply_source_card(db: v3_db.CareerDB, source_id: str, data: dict, is_edit: bool = False) -> dict:
    """v3-source-card 제안을 소스 카드에 저장한다."""
    cur = db.get_source(source_id)
    if not cur:
        raise KeyError("소스를 찾을 수 없습니다.")
    new_blocks = dict(cur["blocks"])
    raw_blocks = data.get("blocks")
    if isinstance(raw_blocks, dict):
        for k, v in raw_blocks.items():
            # 원문은 사용자가 직접 바꿀 때만 바뀐다. 초안을 고쳐 받을 때에도 보존한다.
            if k == "raw_text" or v is None:
                continue
            s = str(v).strip()
            if is_edit or s:
                new_blocks[k] = s
    upd = {"blocks": new_blocks}
    if isinstance(data.get("title"), str) and data["title"].strip():
        upd["title"] = data["title"].strip()
    if isinstance(data.get("org"), str) and (is_edit or data["org"].strip()):
        upd["org"] = data["org"].strip()
    if isinstance(data.get("period"), str) and (is_edit or data["period"].strip()):
        upd["period"] = data["period"].strip()
    if isinstance(data.get("tags"), list):
        clean_tags = [str(x).strip() for x in data["tags"] if str(x).strip()]
        if is_edit:
            upd["tags"] = list(dict.fromkeys(clean_tags))
        elif clean_tags:
            upd["tags"] = list(dict.fromkeys(list(cur["tags"] or []) + clean_tags))
    merged_numbers, added_cnt = v3_numbers.append_unrecorded_card_numbers(cur.get("numbers") or [], data)
    if added_cnt > 0:
        upd["numbers"] = merged_numbers
    return db.update_source(source_id, upd)


def apply_new_source(db: v3_db.CareerDB, data: dict, stored: dict) -> dict:
    """나눈 카드의 초안을 새 경험 카드로 만든다. 근거로 보인 원문은 AI 가 준 것도 화면이 준 것도 아닌, 저장해 둔 줄 그대로 넣는다."""
    kind = data.get("kind") if data.get("kind") in card_split.KINDS else "experience"
    given = data.get("blocks") if isinstance(data.get("blocks"), dict) else {}
    blocks = {k: str(given[k]).strip() for k in v3_db.default_blocks(kind) if str(given.get(k) or "").strip()}
    title = str(data.get("title") or "").strip()
    if not title and not blocks:
        raise ValueError("제목이나 내용을 한 칸은 적어 주세요.")
    if stored.get("quote"):
        blocks["raw_text"] = stored["quote"]
    if kind == "credential":
        blocks.setdefault("category", "")  # 비워 두면 '경력'이 채워진다. 초안에 없던 분류를 넣지 않는다
    return db.create_source(
        kind=kind, title=title, org=str(data.get("org") or ""), period=str(data.get("period") or ""), status="draft", blocks=blocks,
        tags=data.get("tags") if isinstance(data.get("tags"), list) else [],
        numbers=v3_numbers.append_unrecorded_card_numbers([], dict(data, blocks=given))[0],
    )


def apply_target_intel(db: v3_db.CareerDB, target_id: str, data: dict) -> dict:
    """기업 분석과 마감일·회사명을 저장하고, 같은 내용인 문항 포인트의 새 번호를 찾아 준다."""
    with db._write_transaction():
        cur_t = db.get_target_detail(target_id)
        if not cur_t:
            raise KeyError("지원 기업을 찾을 수 없습니다.")
        id_to_title = {s["id"]: s["title"] for s in db.list_sources()}
        clean_data = ai_cards.sanitize_intel_obj(data, id_to_title)
        raw_uc = clean_data.get("user_checked")
        if isinstance(raw_uc, dict):
            nums = list(dict.fromkeys(str(x).strip() for x in (raw_uc.get("numbers") or []) if str(x or "").strip()))
            discs = list(dict.fromkeys(str(x).strip() for x in (raw_uc.get("disclosures") or []) if str(x or "").strip()))
            if nums or discs:
                clean_data["user_checked"] = {"numbers": nums, "disclosures": discs}
            else:
                clean_data.pop("user_checked", None)

        patch_upd = {"intel": clean_data}
        # 분석을 받은 뒤의 작성·제출 상태는 지원서에서 이미 정한 값이다.
        if cur_t.get("stage") in (None, "", "준비중", "분석중"):
            patch_upd["stage"] = "전략완료"
        dl = (clean_data.get("posting_breakdown") or {}).get("deadline")
        if dl and not cur_t.get("deadline"):
            patch_upd["deadline"] = dl
        ai_co_name = v3_pp.clean_company_name((clean_data.get("company_summary") or {}).get("name") or "")
        if cur_t.get("company") in ("", "새 기업", "회사 미정") and ai_co_name and not v3_pp.is_invalid_company(ai_co_name):
            patch_upd["company"] = ai_co_name
        after_t = db.update_target(target_id, patch_upd)

        notes = cur_t.get("user_research_notes") or ""
        before_keys = focus_version.company_point_keys(cur_t.get("intel"), notes)
        after_keys = focus_version.company_point_keys(after_t.get("intel"), notes)
        before_count = Counter(before_keys.values())
        after_count = Counter(after_keys.values())
        new_ids = {key: point_id for point_id, key in after_keys.items()
                   if before_count[key] == after_count[key] == 1}
        remapped = {point_id: new_ids[key] for point_id, key in before_keys.items() if key in new_ids}
        for co in after_t["outputs"]:
            if co.get("kind") != "cover":
                continue
            cc = db.stored_content(co["id"])
            old_ids = cc.get("selected_point_ids") if isinstance(cc, dict) else None
            if not isinstance(old_ids, list) or not old_ids:
                continue
            new_selection = list(dict.fromkeys(remapped[point_id] for point_id in old_ids
                                               if isinstance(point_id, str) and point_id in remapped))
            if new_selection != old_ids:
                db.update_output(co["id"], {"content": dict(cc, selected_point_ids=new_selection)})
        return db.get_target_detail(target_id)


def apply_resume_patch(db: v3_db.CareerDB, output_id: str, data: dict) -> dict:
    """v3-resume-patch 제안을 맞춤 이력서 서류에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "resume":
        raise KeyError("맞춤 이력서를 찾을 수 없습니다.")
    next_content = dict(cur.get("content") or {})
    for k in ("headline", "summary"):
        if k in data and data[k] is not None:
            next_content[k] = str(data[k])
    if isinstance(data.get("skills"), list):
        next_content["skills"] = [str(x).strip() for x in data["skills"] if str(x).strip()]
    if isinstance(data.get("bullets_by_source"), dict):
        merged_b = dict(next_content.get("bullets_by_source") or {})
        for sid, lines in data["bullets_by_source"].items():
            if isinstance(lines, list):
                merged_b[str(sid)] = [str(x).strip() for x in lines if str(x).strip()]
        next_content["bullets_by_source"] = merged_b
    return db.update_output(output_id, {"content": next_content, "snapshot": True})


def apply_portfolio_patch(db: v3_db.CareerDB, output_id: str, data: dict) -> dict:
    """v3-portfolio-patch 제안을 16:9 포트폴리오 서류에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "portfolio":
        raise KeyError("포트폴리오를 찾을 수 없습니다.")
    stored = db.stored_content(output_id)
    next_content = dict(stored if isinstance(stored, dict) else cur["content"])
    for k in ("title", "subtitle", "theme"):
        if k in data and data[k] is not None:
            next_content[k] = str(data[k])
    if isinstance(data.get("slides"), list):
        next_content["slides"] = copy.deepcopy(data["slides"])
    return db.update_output(output_id, {"content": next_content, "snapshot": True})


def _keep_interview_notes(content: dict, data) -> None:
    """받은 초안의 면접 방어 메모를 서류에 남긴다. 새 글에 메모가 없으면 옛 메모는 낡았으므로 지운다."""
    notes = [str(x).strip() for x in (data or {}).get("interview_watchouts") or [] if str(x).strip()][:6]
    if notes:
        content["interview_watchouts"] = notes
    else:
        content.pop("interview_watchouts", None)


def _edited_sentences(stored: dict, sentences) -> dict:
    """고른 문장만 바꾼 초안의 '고쳐서 받기': 바꿀 자리는 카드의 것이고 새 문장만 사용자가 고친 것이다."""
    edits = (stored or {}).get("edits") or []
    # 미리보기에서 본 띄어쓰기, 들여쓰기와 줄바꿈까지 그대로 끼운다.
    new = sentences if isinstance(sentences, list) else []
    if not edits or len(new) != len(edits):
        raise ValueError("고친 문장이 이 초안의 것과 맞지 않아요. 카드를 다시 열어 주세요.")
    if not all(isinstance(s, str) and s.strip() for s in new):
        raise ValueError("비어 있는 문장이 있어요. 문장을 지우고 싶으면 받은 뒤 본문에서 지워 주세요.")
    return dict(stored, edits=[dict(e, new=n) for e, n in zip(edits, new)])


def apply_cover_draft(db: v3_db.CareerDB, output_id: str, data: dict, stored: dict = None, *, plan_changes=None) -> dict:
    """v3-cover-draft 제안을 자소서 문항 본문에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("저장할 자소서 본문이 비어 있어요.")
    next_content = dict(cur.get("content") or {})
    if data.get("edits"):  # 고른 문장만 바꾼 초안은 카드가 온 때의 글이 아니라 지금 글에 끼운다
        text = sentence_rewrite.apply_edits(str(next_content.get("text") or ""), data["edits"])
        if text is None:
            raise ProposalConflictError("고른 문장이 그사이 바뀌어서 새 문장을 넣을 자리를 찾지 못했어요. 지금 글은 그대로예요. 문장을 다시 골라 주세요.")
    next_content["text"] = text
    # 고른 문장만 바꾼 글은 앞 메모가 그대로 맞다. '고쳐서 받기'는 받은 글에 메모가 없으므로 원래 초안의 것을 쓴다
    if not (data.get("rewrite") or (stored or {}).get("rewrite")):
        _keep_interview_notes(next_content, data if data.get("interview_watchouts") else stored)
    patch = {"content": next_content, "snapshot": True}
    if plan_changes is not None:
        choice = next_content.get("reference_pick") or ""
        if (data.get("edits") or (stored or {}).get("edits") or next_content.get("plan_needs_review")
                or not v3_decisions.has_saved_plan(next_content.get("cover_plan"))
                or (choice and next_content.get("plan_reference") != choice)):
            raise ProposalConflictError("구성이나 참고 글이 달라졌어요. 지금 문항의 구성을 먼저 확인해 주세요.")
        plan = cover_revision.apply(next_content["cover_plan"], (stored or {}).get("plan_changes"), plan_changes)
        plan["updated_at"] = v3_db.now_iso()
        next_content["cover_plan"] = plan
        patch["reviewed_reference"] = choice
    return db.update_output(output_id, patch)


def apply_cover_plan(db: v3_db.CareerDB, cur: dict, proposal: dict, data: dict, *, edited: bool) -> dict:
    """참고 여부와 답은 저장된 제안에서 읽고, 고쳐 받은 답은 사용자가 정한 값으로 바꾼다."""
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    current = cur["content"]
    ref = proposal["target_ref"]
    captured = bool(ref.get("focus_mark")) and type(ref.get("used_reference_flow")) is bool
    stored_plan = current.get("cover_plan")
    if not ref.get("focus_mark") and v3_decisions.has_saved_plan(stored_plan):
        raise ProposalConflictError("지금 저장한 계획과 예전 제안의 판을 비교할 수 없어요. 지금 계획으로 다시 부탁해 주세요.")

    if edited and "ask_answers" in data:
        answers = data["ask_answers"]
        if not isinstance(answers, list) or any(not isinstance(row, dict) or
                any(not isinstance(row.get(key, ""), str) for key in ("question", "answer")) for row in answers):
            raise ValueError("직접 고친 답을 확인한 뒤 다시 받아 주세요.")
    elif captured:
        answers = proposal["data"].get("ask_answers", [])
    else:
        if v3_decisions.partition_plan_questions(stored_plan or {})[0]:
            raise ProposalConflictError("예전 제안에 어떤 답을 보냈는지 확인할 수 없어요. 지금 답을 넣어 다시 부탁해 주세요.")
        answers = []

    plan = v3_decisions.normalize_plan_data(dict(data, ask_answers=answers))
    # 새 구성에 사용자의 정정과 문단 지시를 이어 붙일 때는 실제 승인한 자료에서만 가져온다.
    for key in ("correction", "paragraph_notes"):
        plan.pop(key, None)
    if captured:
        plan.update(cover_revision.extras(proposal.get("data")))
    scene_id = plan["scene_source_id"]
    if scene_id:
        source_ids = current.get("cited_source_ids") if edited else ref.get("saved_choices")
        if (edited or captured) and (not isinstance(source_ids, list) or scene_id not in source_ids):
            raise ProposalConflictError("계획의 장면이 사용한 경험에 없어요. 문항에서 고른 경험으로 고쳐서 받아 주세요.")
        if current.get("lead_source_id") and scene_id != current.get("lead_source_id"):
            raise ProposalConflictError("구성의 장면과 중심 경험이 달라요. 고쳐서 받기에서 중심 경험의 장면을 골라 주세요.")
    # 근거 위치는 서버가 찾아 둔 것만 받는다. 편집한 요청에서 임의의 카드나 문장을 보태지 않는다.
    if captured and ref["used_reference_flow"]:
        import document_material
        import reference_plan

        original = proposal.get("data") or {}
        if original.get(reference_plan.KEY) and (not edited or all(
                plan.get(k, "") == original.get(k, "") for k in ("scene_source_id", "scene", "claim"))):
            ids = set(current.get("cited_source_ids") or []) & set(ref.get("saved_choices") or [])
            selected = [document_material.card(src) for sid in ids if (src := db.get_source(sid))]
            rows = reference_plan.checked(original[reference_plan.KEY], selected)
            if rows:
                plan[reference_plan.KEY] = rows
    plan["updated_at"] = v3_db.now_iso()
    saved = db.stored_content(cur["id"])
    next_content = dict(saved if isinstance(saved, dict) else current, cover_plan=plan)
    review = reference_choice.REVIEW_WITHOUT_REFERENCE if ref.get("focus_mark") else None
    if captured and ref["used_reference_flow"]:
        review = current.get("reference_pick") or ""
    return db.update_output(cur["id"], {"content": next_content, "snapshot": True, "reviewed_reference": review},
                            accepted_evidence=bool(plan.get("paragraph_evidence")))


def apply_cover_compare(
    db: v3_db.CareerDB,
    output_id: str,
    stored_data: dict,
    edited_data=None,
    choice: str = "",
) -> dict:
    """v3-cover-compare 제안에서 고른 쪽을 저장하고, 가려 두었던 방식을 공개하며 draft_rlhf 에 기록한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    ch = str(choice or "").strip().lower()
    if ch not in ("a", "b"):
        raise ValueError("첫 번째 글과 두 번째 글 가운데 하나를 골라 주세요.")
    other = "b" if ch == "a" else "a"
    slots = (stored_data or {}).get("slots") or {}
    chosen_slot = slots.get(ch) or {}
    other_slot = slots.get(other) or {}

    if isinstance(edited_data, dict) and isinstance(edited_data.get("text"), str) and edited_data["text"].strip():
        chosen_text = edited_data["text"]
    else:
        chosen_text = str(chosen_slot.get("text") or "")
    if not chosen_text.strip():
        raise ValueError("고른 안의 본문을 찾지 못했어요.")

    next_content = dict(cur.get("content") or {})
    next_content["text"] = chosen_text
    _keep_interview_notes(next_content, chosen_slot)
    updated_out = db.update_output(output_id, {"content": next_content, "snapshot": True})

    mmap = (stored_data or {}).get("_method_map") or {"a": "decision_plan", "b": "baseline"}
    chosen_method = mmap.get(ch) or "decision_plan"
    other_method = mmap.get(other) or "baseline"
    chosen_label = v3_decisions.COMPARE_METHOD_LABELS.get(chosen_method, chosen_method)
    other_label = v3_decisions.COMPARE_METHOD_LABELS.get(other_method, other_method)

    v3_rlhf.add_draft_feedback(
        db,
        {
            "kind": "ab_choice",
            "target_id": cur.get("target_id") or "",
            "output_id": output_id,
            "qtype": str(cur.get("title") or "")[:35],
            "polarity": ch,
            "reason_tag": "두 방식 견주기",
            "chosen_style": chosen_label,
            "rejected_style": other_label,
            "chosen_excerpt": chosen_text[:140],
            "rejected_excerpt": str(other_slot.get("text") or "")[:140],
        },
    )
    stats = v3_decisions.get_compare_stats(db)
    return {
        "output": updated_out,
        "revealed": {
            "chosen_slot": ch,
            "chosen_method": chosen_method,
            "chosen_label": chosen_label,
            "other_label": other_label,
            "slot_labels": {
                "a": v3_decisions.COMPARE_METHOD_LABELS.get(mmap.get("a") or "", ""),
                "b": v3_decisions.COMPARE_METHOD_LABELS.get(mmap.get("b") or "", ""),
            },
            "stats": stats,
        },
    }


def apply_cover_ab(
    db: v3_db.CareerDB, output_id: str, stored_data: dict, choice: str = "", *, edited_data=None,
) -> dict:
    """v3-cover-ab 제안에서 고른 A/B안(또는 고친 글)을 자소서 문항 본문에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    ch = str(choice or "").strip().lower()
    if ch not in ("a", "b"):
        raise ValueError("A안과 B안 가운데 하나를 골라 주세요.")
    variant = stored_data.get(f"variant_{ch}")
    if not isinstance(variant, dict) or not isinstance(variant.get("text"), str):
        raise ValueError("고른 안의 본문을 찾지 못했어요.")
    chosen_text = variant["text"] if edited_data is None else edited_data.get("text")
    if not isinstance(chosen_text, str) or not chosen_text.strip():
        raise ValueError("저장할 자소서 본문이 비어 있어요.")
    next_content = dict(cur.get("content") or {})
    next_content["text"] = chosen_text
    _keep_interview_notes(next_content, variant)
    return db.update_output(output_id, {"content": next_content, "snapshot": True})


def _verify_scope_matches_ref(scope_key: str, kind: str, ref: dict) -> tuple:
    """요청한 scope_key 가 제안의 target_ref 와 정확히 일치하는지 확인하고 (source_id, target_id, output_id) 를 돌려준다."""
    sid = str((ref or {}).get("source_id") or "")
    tid = str((ref or {}).get("target_id") or "")
    oid = str((ref or {}).get("output_id") or "")

    if kind in SOURCE_KINDS:
        if not sid or scope_key != "source:%s" % sid:
            raise ProposalAccessError("다른 대화의 제안은 처리할 수 없어요.")
        return sid, tid, oid

    if kind == "v3-target-intel":
        if not tid or scope_key != "target:%s:intel" % tid:
            raise ProposalAccessError("다른 대화의 제안은 처리할 수 없어요.")
        return sid, tid, oid

    if kind in ("v3-resume-patch", "v3-portfolio-patch", "v3-record-patch", "v3-cover-draft", "v3-cover-ab", "v3-cover-plan", "v3-cover-compare"):
        if not tid or not oid or scope_key != "target:%s:%s" % (tid, oid):
            raise ProposalAccessError("다른 대화의 제안은 처리할 수 없어요.")
        return sid, tid, oid

    raise ProposalAccessError("지원하지 않는 제안 종류예요.")


def decide_proposal(
    db: v3_db.CareerDB,
    scope_key: str,
    message_id: str,
    proposal_id: str,
    action: str,
    edited_data=None,
    choice: str = "",
    expected_updated_at: str = "",
    plan_changes=None,
) -> dict:
    """제안에 대해 accept / edit / discard 를 실행하고 대화 기록의 그 제안에 결과를 남긴다.

    expected_updated_at 은 화면이 보고 있던 글의 판이다. 그사이 다른 창이 그 글을 바꿨으면 받지 않고 ConflictError 를 낸다."""
    act = str(action or "").strip().lower()
    if act not in VALID_ACTIONS:
        raise ValueError("올바른 결정(accept, edit, discard)을 보내 주세요.")
    skey = str(scope_key or "").strip()
    mid = str(message_id or "").strip()
    pid = str(proposal_id or "").strip()
    if not skey or not mid or not pid:
        raise ValueError("대화 키, 답변 번호, 제안 번호가 모두 필요해요.")
    if act == "edit" and not isinstance(edited_data, dict):
        raise ValueError("고쳐서 받기에는 수정된 내용이 필요해요.")

    with db._write_transaction():
        chat = db.get_chat(skey)
        msgs = copy.deepcopy(chat.get("messages") or [])
        if not msgs:
            raise KeyError("대화를 찾을 수 없어요.")

        target_msg = next((m for m in msgs if m.get("id") == mid and m.get("role") == "assistant"), None)
        if not target_msg:
            raise KeyError("해당 답변을 찾을 수 없어요.")

        target_patch = next(
            (p for p in (target_msg.get("patches") or []) if isinstance(p, dict) and p.get("proposal_id") == pid),
            None,
        )
        if not target_patch:
            raise KeyError("해당 제안을 찾을 수 없어요.")

        if target_patch.get("proposal_status") != "pending":
            raise ProposalConflictError("이미 처리된 제안이에요.")

        kind = target_patch.get("kind") or ""
        ref = target_patch.get("target_ref") or {}
        sid, tid, oid = _verify_scope_matches_ref(skey, kind, ref)
        if plan_changes is not None and (act == "discard" or kind != "v3-cover-draft"
                                         or not ref.get("focus_mark") or ref.get("revision_schema") != 1):
            raise ValueError("지금 초안과 함께 받을 수 있는 구성만 골라 주세요.")

        if oid and kind not in SOURCE_KINDS + ("v3-target-intel",) and act != "discard":
            out = db.get_output(oid)
            if not out:
                raise KeyError("서류 항목을 찾을 수 없어요.")
            if out.get("target_id") != tid:
                raise ProposalAccessError("다른 지원할 곳의 서류에 초안을 받을 수 없어요.")

        result = None
        undo_meta = None
        if act == "discard":
            new_status = "discarded"
        else:
            payload = edited_data if act == "edit" else (target_patch.get("data") or {})
            if act == "edit" and kind == "v3-cover-draft" and "sentences" in payload:
                payload = _edited_sentences(target_patch.get("data"), payload["sentences"])
            elif act == "edit" and payload.get("edits"):
                raise ValueError("고칠 위치는 초안에 표시한 문장에서만 정할 수 있어요.")
            # 계획과 고른 문장은 지금 글에 끼우지만, 나머지는 글을 바꿔 넣으므로 다른 창이 나중에 저장한 글을 모르고 지우게 된다
            cur = None if kind == "v3-new-source" else _record(db, kind, sid, tid, oid)  # 새 카드는 덮을 글이 없다
            sentence_edits = kind == "v3-cover-draft" and bool(payload.get("edits"))
            if cur and kind != "v3-cover-plan" and not sentence_edits:
                db.check_version(str(cur.get("id") or ""), cur, {"expected_updated_at": expected_updated_at})
            _check_proposal_basis(db, target_patch, cur, act=act, payload=payload)
            before_snap = {} if kind == "v3-new-source" else _capture_before_snapshot(db, kind, sid, tid, oid)
            if kind == "v3-new-source":
                result = apply_new_source(db, payload, target_patch.get("data") or {})
                sid = result["id"]  # 되돌리기는 만든 카드를 본다
            elif kind == "v3-source-card":
                result = apply_source_card(db, sid, payload, is_edit=(act == "edit"))
            elif kind == "v3-target-intel":
                if act == "edit":
                    # 사용자가 설명을 고쳐도 근거를 임의의 주소나 제외한 자료로 교체하지 않는다.
                    payload = dict(payload)
                    for field in ("research_items", "research_sources"):
                        payload.pop(field, None)
                        if field in (target_patch.get("data") or {}):
                            payload[field] = target_patch["data"][field]
                result = apply_target_intel(db, tid, payload)
            elif kind == "v3-record-patch":
                import record_flow
                if cur["kind"] not in record_flow.LABELS:
                    raise ProposalAccessError("이 서류에서 받은 초안이 아니에요.")
                basis = (target_patch.get("target_ref") or {}).get("basis") or {}
                if cur["updated_at"] != basis.get("updated_at"):
                    raise ProposalConflictError("초안을 부탁한 뒤 서류가 바뀌었어요. 지금 글을 보존했어요. 다시 부탁해 주세요.")
                linked = record_flow.available(db, db.get_target_detail(tid))
                versions = basis.get("sources") or {}
                if not versions or any((linked.get(sid_) or {}).get("updated_at") != stamp for sid_, stamp in versions.items()):
                    raise ProposalConflictError("초안을 부탁한 뒤 근거가 바뀌었어요. 경험을 확인하고 다시 부탁해 주세요.")
                if not isinstance(payload, dict) or record_flow.source_ids(payload) != record_flow.source_ids(cur["content"]):
                    raise ProposalAccessError("초안에서 경험을 바꿀 수 없어요. 본문에서 먼저 추가하거나 순서를 옮겨 주세요.")
                result = db.update_output(oid, {"content": payload, "expected_updated_at": cur["updated_at"]})
            elif kind in ("v3-resume-patch", "v3-portfolio-patch"):
                basis = ref.get("basis")
                if kind == "v3-portfolio-patch":
                    if basis:
                        mark = basis.get("portfolio_mark")
                        same_document = (mark == document_material.portfolio_mark(cur) if mark
                                         else basis.get("updated_at") == cur["updated_at"])
                        if not same_document:
                            raise ProposalConflictError("초안을 부탁한 뒤 포트폴리오 본문이나 구성이 바뀌었어요. 지금 포트폴리오로 다시 부탁해 주세요.")
                    elif (cur["content"].get("document_format")
                          or document_material.portfolio_overwrites(cur["content"], payload)):
                        raise ProposalConflictError("부탁할 때의 포트폴리오 본문과 구성을 확인할 수 없어요. 지금 포트폴리오로 다시 부탁해 주세요.")
                if basis:
                    if cur["kind"] != basis["kind"] or (kind == "v3-resume-patch"
                            and cur["updated_at"] != basis["updated_at"] and expected_updated_at != cur["updated_at"]):
                        raise ProposalConflictError("초안을 부탁한 뒤 글이 바뀌었어요. 최신 글을 읽고 다시 확인해 주세요.")
                    linked = set(document_material.visible_ids(db, cur, db.get_target_detail(tid)))
                    versions = dict(basis["sources"], **basis.get("credentials", {}))
                    if (not set(basis["sources"]).issubset(linked)
                            or any((db.get_source(key) or {}).get("updated_at") != stamp
                                   for key, stamp in versions.items())):
                        raise ProposalConflictError("초안을 부탁한 뒤 경험이 바뀌었어요. 지금 경험으로 다시 부탁해 주세요.")
                    document_material.check_patch(cur["kind"], payload, basis)
                    if cur["kind"] == "portfolio":
                        payload = document_material.keep_unselected(cur["content"], payload, basis)
                elif kind == "v3-portfolio-patch" and "slides" not in payload:
                    # 제목만 있는 구판도 화면에서 보여 준 표지에 같은 값을 반영한다.
                    payload = document_material.keep_unselected(cur["content"], payload, {"sources": {}})
                apply = apply_resume_patch if kind == "v3-resume-patch" else apply_portfolio_patch
                result = apply(db, oid, payload)
            elif kind == "v3-cover-draft":
                result = apply_cover_draft(db, oid, payload, stored=target_patch.get("data"), plan_changes=plan_changes)
                if plan_changes is not None:
                    target_patch["accepted_plan_changes"] = plan_changes
            elif kind == "v3-cover-plan":
                result = apply_cover_plan(db, cur, target_patch, payload, edited=(act == "edit"))
            elif kind == "v3-cover-compare":
                result = apply_cover_compare(
                    db,
                    oid,
                    target_patch.get("data") or {},
                    edited_data=edited_data if act == "edit" else None,
                    choice=choice,
                )
            elif kind == "v3-cover-ab":
                result = apply_cover_ab(
                    db, oid, target_patch.get("data") or {}, choice=choice,
                    edited_data=edited_data if act == "edit" else None,
                )
            else:
                raise ValueError("지원하지 않는 제안 종류예요: %s" % kind)
            new_status = "edited" if act == "edit" else "accepted"

            after_fp = _record_fingerprint(db, kind, sid, tid, oid)
            if after_fp:
                uid = v3_db.new_id("undo")
                ulabel = UNDO_LABELS.get(kind, "AI 초안") if kind != "v3-new-source" else result["title"]  # 여러 장을 잇달아 정하므로 어느 카드인지 보인다
                umap = _load_undo_map(db)
                umap[skey] = {
                    "undo_id": uid,
                    "scope_key": skey,
                    "proposal_id": pid,
                    "kind": kind,
                    "label": ulabel,
                    "action": act,
                    "created_at": v3_db.now_iso(),
                    "target_ref": {"source_id": sid, "target_id": tid, "output_id": oid},
                    "after_updated_at": after_fp[0],
                    "after_digest": after_fp[1],
                    "after_mark": _cover_mark(db, kind, oid),
                    "before": before_snap,
                }
                _save_undo_map(db, umap)
                undo_meta = {
                    "undo_id": uid,
                    "scope_key": skey,
                    "kind": kind,
                    "label": ulabel,
                }

        decided_at = v3_db.now_iso()
        target_patch["proposal_status"] = new_status
        target_patch["decided_at"] = decided_at
        if kind in ("v3-cover-ab", "v3-cover-compare") and choice:
            target_patch["chosen_variant"] = str(choice).strip().lower()

        _save_messages(db, skey, msgs, decided_at)

        return {
            "ok": True,
            "proposal_id": pid,
            "kind": kind,
            "action": act,
            "status": new_status,
            "decided_at": decided_at,
            "result": result,
            "undo": undo_meta,
            "chat": v3_decisions.strip_pending_compare_from_chat(db.get_chat(skey)),
        }
