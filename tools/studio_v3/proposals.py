#!/usr/bin/env python3
"""커리어 스튜디오 v3 AI 초안(제안) 관리와 받기 · 고쳐서 받기 · 버리기 저장 로직.

모든 AI 제안(v3-source-card, v3-target-intel, v3-resume-patch, v3-portfolio-patch,
v3-cover-draft, v3-cover-ab)은 대화 기록(chats.messages_json)의 patches 안에
proposal_id 와 proposal_status('pending' | 'accepted' | 'edited' | 'discarded') 로 남는다.
이 고침 이전에 저장된 예전 패치(proposal_status 없음)는 이미 끝난 것으로 보고 되살리지 않는다.
"""
import copy
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
import db as v3_db  # noqa: E402
import decisions as v3_decisions  # noqa: E402
import intel_check as v3_intel_check  # noqa: E402
import posting_parser as v3_pp  # noqa: E402
import rlhf as v3_rlhf  # noqa: E402
from studio_v3 import numbers as v3_numbers  # noqa: E402

PROPOSAL_KINDS = (
    "v3-source-card",
    "v3-target-intel",
    "v3-resume-patch",
    "v3-portfolio-patch",
    "v3-cover-draft",
    "v3-cover-ab",
    "v3-cover-plan",
    "v3-cover-compare",
)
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


def _record_fingerprint(db: v3_db.CareerDB, kind: str, sid: str, tid: str, oid: str):
    if kind == "v3-source-card":
        cur = db.get_source(sid)
        if not cur:
            return None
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
        cur = db.get_target_detail(tid)
        if not cur:
            return None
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

    cur = db.get_output(oid)
    if not cur:
        return None
    digest = _hash_obj({
        "title": cur.get("title"),
        "limit_chars": cur.get("limit_chars"),
        "count_rule": cur.get("count_rule"),
        "content": cur.get("content"),
    })
    return str(cur.get("updated_at") or ""), digest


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
            "intel": copy.deepcopy(cur.get("intel")),
            "linked_source_ids": copy.deepcopy(cur.get("linked_source_ids") or []),
            "outputs": [
                {"id": o["id"], "content": copy.deepcopy(o.get("content") or {})}
                for o in (cur.get("outputs") or [])
            ],
        }

    cur = db.get_output(oid)
    if not cur:
        raise KeyError("서류 항목을 찾을 수 없습니다.")
    return {"content": copy.deepcopy(cur.get("content") or {})}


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
        ref = entry.get("target_ref") or {}
        fp = _record_fingerprint(
            db,
            str(entry.get("kind") or ""),
            str(ref.get("source_id") or ""),
            str(ref.get("target_id") or ""),
            str(ref.get("output_id") or ""),
        )
        if not fp or fp[0] != entry.get("after_updated_at") or fp[1] != entry.get("after_digest"):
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

        fp = _record_fingerprint(db, kind, sid, tid, oid)
        if not fp or fp[0] != entry.get("after_updated_at") or fp[1] != entry.get("after_digest"):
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
                    db.update_output(soid, {"content": copy.deepcopy(saved_out.get("content") or {})})
            result = db.get_target_detail(tid)
        else:
            result = db.update_output(oid, {"content": copy.deepcopy(before.get("content") or {})})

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


def prepare_patches_for_storage(patches: list, mode: str, body: dict, db: v3_db.CareerDB) -> list:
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
    out = []
    for p in patches:
        if not isinstance(p, dict):
            continue
        item = copy.deepcopy(p)
        kind = item.get("kind")
        if kind in PROPOSAL_KINDS and isinstance(item.get("data"), dict):
            if kind == "v3-target-intel":
                item["data"] = v3_ai.sanitize_intel_obj(item["data"], id_to_title)
            item["proposal_id"] = v3_db.new_id("prop")
            item["proposal_status"] = "pending"
            item["target_ref"] = dict(ref)
        out.append(item)
    return out


def list_pending_proposals(db: v3_db.CareerDB, scope_key: str, attachment_extractor=None) -> list:
    """대화 기록에서 아직 정하지 않은('pending') 제안만 꺼내 실시간 숫자 검사와 함께 돌려준다.
    proposal_status 가 없는 예전 답의 제안은 이미 저장된 것으로 보고 되살리지 않는다.
    """
    chat = db.get_chat(scope_key)
    items = []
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
                "data": visible_data,
                "target_ref": ref,
                "number_check": nc,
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
            if v is None:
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


def apply_target_intel(db: v3_db.CareerDB, target_id: str, data: dict) -> dict:
    """v3-target-intel 제안을 저장하고 추천 소스 연결 · 마감일/회사명 채우기 · 문항 포인트 미리 고르기 · 서류 동기화를 실행한다."""
    cur_t = db.get_target_detail(target_id)
    if not cur_t:
        raise KeyError("지원 기업을 찾을 수 없습니다.")
    id_to_title = {s["id"]: s["title"] for s in db.list_sources()}
    clean_data = v3_ai.sanitize_intel_obj(data, id_to_title)
    raw_uc = clean_data.get("user_checked")
    if isinstance(raw_uc, dict):
        nums = list(dict.fromkeys(str(x).strip() for x in (raw_uc.get("numbers") or []) if str(x or "").strip()))
        discs = list(dict.fromkeys(str(x).strip() for x in (raw_uc.get("disclosures") or []) if str(x or "").strip()))
        if nums or discs:
            clean_data["user_checked"] = {"numbers": nums, "disclosures": discs}
        else:
            clean_data.pop("user_checked", None)

    patch_upd = {"intel": clean_data, "stage": "전략완료"}
    rec_ids = (clean_data.get("strategy") or {}).get("recommended_source_ids") or []
    valid_ids = [sid for sid in rec_ids if db.get_source(sid)]
    if valid_ids:
        patch_upd["linked_source_ids"] = valid_ids[:4]
    dl = (clean_data.get("posting_breakdown") or {}).get("deadline")
    if dl and not cur_t.get("deadline"):
        patch_upd["deadline"] = dl
    ai_co_name = v3_pp.clean_company_name((clean_data.get("company_summary") or {}).get("name") or "")
    if cur_t.get("company") in ("", "새 기업", "회사 미정") and ai_co_name and not v3_pp.is_invalid_company(ai_co_name):
        patch_upd["company"] = ai_co_name
    db.update_target(target_id, patch_upd)

    after_t = db.get_target_detail(target_id)
    if after_t:
        for co in (after_t.get("outputs") or []):
            if co.get("kind") != "cover":
                continue
            cc = dict(co.get("content") or {})
            if v3_ai.is_blank_cover_title(co.get("title") or ""):
                continue
            if (not cc.get("points_initialized")) and (not cc.get("selected_point_ids")):
                cc["selected_point_ids"] = v3_ai.recommend_default_point_ids(clean_data, co.get("title") or "")
                cc["points_initialized"] = True
                db.update_output(co["id"], {"content": cc})
    if valid_ids:
        db.sync_linked_sources_into_docs(target_id, force_reset=False)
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
    return db.update_output(output_id, {"content": next_content})


def apply_portfolio_patch(db: v3_db.CareerDB, output_id: str, data: dict) -> dict:
    """v3-portfolio-patch 제안을 16:9 포트폴리오 서류에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "portfolio":
        raise KeyError("포트폴리오를 찾을 수 없습니다.")
    next_content = dict(cur.get("content") or {})
    for k in ("title", "subtitle", "theme"):
        if k in data and data[k] is not None:
            next_content[k] = str(data[k])
    if isinstance(data.get("slides"), list):
        next_content["slides"] = copy.deepcopy(data["slides"])
    return db.update_output(output_id, {"content": next_content})


def apply_cover_draft(db: v3_db.CareerDB, output_id: str, data: dict) -> dict:
    """v3-cover-draft 제안을 자소서 문항 본문에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    text = data.get("text")
    if not isinstance(text, str):
        raise ValueError("저장할 자소서 본문이 비어 있어요.")
    next_content = dict(cur.get("content") or {})
    next_content["text"] = text
    return db.update_output(output_id, {"content": next_content})


def apply_cover_plan(db: v3_db.CareerDB, output_id: str, data: dict) -> dict:
    """v3-cover-plan 제안을 자소서 문항의 content.cover_plan 에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    plan = v3_decisions.normalize_plan_data(data)
    plan["updated_at"] = v3_db.now_iso()
    next_content = dict(cur.get("content") or {})
    next_content["cover_plan"] = plan
    return db.update_output(output_id, {"content": next_content})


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
    updated_out = db.update_output(output_id, {"content": next_content})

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


def apply_cover_ab(db: v3_db.CareerDB, output_id: str, data: dict, choice: str = "") -> dict:
    """v3-cover-ab 제안에서 고른 A/B안(또는 고친 글)을 자소서 문항 본문에 저장한다."""
    cur = db.get_output(output_id)
    if not cur or cur.get("kind") != "cover":
        raise KeyError("자소서 문항을 찾을 수 없습니다.")
    ch = str(choice or "").strip().lower()
    if ch not in ("a", "b"):
        raise ValueError("A안과 B안 가운데 하나를 골라 주세요.")
    if isinstance(data.get("text"), str) and data["text"].strip():
        chosen_text = data["text"]
    else:
        vobj = data.get("variant_a" if ch == "a" else "variant_b")
        if not isinstance(vobj, dict) or not isinstance(vobj.get("text"), str):
            raise ValueError("고른 안의 본문을 찾지 못했어요.")
        chosen_text = vobj["text"]
    next_content = dict(cur.get("content") or {})
    next_content["text"] = chosen_text
    return db.update_output(output_id, {"content": next_content})


def _verify_scope_matches_ref(scope_key: str, kind: str, ref: dict) -> tuple:
    """요청한 scope_key 가 제안의 target_ref 와 정확히 일치하는지 확인하고 (source_id, target_id, output_id) 를 돌려준다."""
    sid = str((ref or {}).get("source_id") or "")
    tid = str((ref or {}).get("target_id") or "")
    oid = str((ref or {}).get("output_id") or "")

    if kind == "v3-source-card":
        if not sid or scope_key != "source:%s" % sid:
            raise ProposalAccessError("다른 대화의 제안은 처리할 수 없어요.")
        return sid, tid, oid

    if kind == "v3-target-intel":
        if not tid or scope_key != "target:%s:intel" % tid:
            raise ProposalAccessError("다른 대화의 제안은 처리할 수 없어요.")
        return sid, tid, oid

    if kind in ("v3-resume-patch", "v3-portfolio-patch", "v3-cover-draft", "v3-cover-ab", "v3-cover-plan", "v3-cover-compare"):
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
) -> dict:
    """제안에 대해 accept / edit / discard 를 실행하고 대화 기록의 그 제안에 결과를 남긴다."""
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

        if oid and kind not in ("v3-source-card", "v3-target-intel") and act != "discard":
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
            before_snap = _capture_before_snapshot(db, kind, sid, tid, oid)
            payload = edited_data if act == "edit" else (target_patch.get("data") or {})
            if kind == "v3-source-card":
                result = apply_source_card(db, sid, payload, is_edit=(act == "edit"))
            elif kind == "v3-target-intel":
                result = apply_target_intel(db, tid, payload)
            elif kind == "v3-resume-patch":
                result = apply_resume_patch(db, oid, payload)
            elif kind == "v3-portfolio-patch":
                result = apply_portfolio_patch(db, oid, payload)
            elif kind == "v3-cover-draft":
                result = apply_cover_draft(db, oid, payload)
            elif kind == "v3-cover-plan":
                result = apply_cover_plan(db, oid, payload)
            elif kind == "v3-cover-compare":
                result = apply_cover_compare(
                    db,
                    oid,
                    target_patch.get("data") or {},
                    edited_data=edited_data if act == "edit" else None,
                    choice=choice,
                )
            elif kind == "v3-cover-ab":
                result = apply_cover_ab(db, oid, payload, choice=choice)
            else:
                raise ValueError("지원하지 않는 제안 종류예요: %s" % kind)
            new_status = "edited" if act == "edit" else "accepted"

            after_fp = _record_fingerprint(db, kind, sid, tid, oid)
            if after_fp:
                uid = v3_db.new_id("undo")
                ulabel = UNDO_LABELS.get(kind, "AI 초안")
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

        with db._connect() as conn:
            conn.execute(
                "UPDATE chats SET messages_json = ?, updated_at = ? WHERE scope_key = ?",
                (json.dumps(msgs, ensure_ascii=False), decided_at, skey),
            )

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
