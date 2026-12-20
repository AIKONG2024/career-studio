#!/usr/bin/env python3
"""다른 지원할 곳에서 다듬은 이력서·포트폴리오를 현재 지원할 곳으로 독립 복사해 가져온다(L-150)."""
import copy
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import doc_reset as v3_doc_reset  # noqa: E402

IMPORTABLE_SCOPES = ("resume", "portfolio")


def _normalize_import_scope(raw) -> str:
    sc = str(raw or "").strip().lower()
    if sc not in IMPORTABLE_SCOPES:
        raise ValueError("가져올 서류 종류는 resume 또는 portfolio 여야 해요.")
    return sc


def _summarize_output(scope: str, det: dict, out: dict) -> str:
    content = out.get("content") or {}
    if scope == "resume":
        headline = str(content.get("headline") or "").strip()
        skills = [s for s in (content.get("skills") or []) if str(s or "").strip()]
        bullets_map = content.get("bullets_by_source") or {}
        exp_ids = set(det.get("linked_source_ids") or []) | set(bullets_map.keys())
        excl = set(content.get("excluded_source_ids") or [])
        active_exp = max(0, len(exp_ids - excl))
        parts = []
        if headline:
            parts.append(headline[:42] + ("…" if len(headline) > 42 else ""))
        parts.append(f"경험 {active_exp}개 · 역량 {len(skills)}개")
        return " · ".join(parts)
    slides = content.get("slides") or []
    titles = [str(s.get("title") or "").strip() for s in slides if isinstance(s, dict) and str(s.get("title") or "").strip()]
    head = ", ".join(titles[:3])
    if len(titles) > 3:
        head += f" 외 {len(titles) - 3}장"
    return f"슬라이드 {len(slides)}장" + (f" ({head})" if head else "")


def _prepare_resume_snapshot(det: dict, out: dict) -> dict:
    content = copy.deepcopy(out.get("content") or {})
    if not isinstance(content.get("source_order"), list) or len(content.get("source_order")) == 0:
        linked = [str(x) for x in (det.get("linked_source_ids") or []) if x]
        if linked:
            content["source_order"] = linked
    if not isinstance(content.get("excluded_source_ids"), list):
        content["excluded_source_ids"] = []
    return content


def list_import_candidates(db, target_id: str, scope: str) -> dict:
    sc = _normalize_import_scope(scope)
    cur_det = db.get_target_detail(target_id)
    if not cur_det:
        raise KeyError("지원 기업을 찾을 수 없어요.")

    items = []
    for t in db.list_targets():
        if t["id"] == target_id:
            continue
        det = db.get_target_detail(t["id"])
        if not det:
            continue
        out = next((o for o in (det.get("outputs") or []) if o.get("kind") == sc), None)
        if not out:
            continue
        snap = _prepare_resume_snapshot(det, out) if sc == "resume" else copy.deepcopy(out.get("content") or {})
        items.append(
            {
                "target_id": det["id"],
                "company": det.get("company") or "",
                "role": det.get("role") or "",
                "deadline": det.get("deadline") or "",
                "updated_at": out.get("updated_at") or det.get("updated_at") or "",
                "output_id": out["id"],
                "summary": _summarize_output(sc, det, out),
                "content": snap,
            }
        )
    return {"scope": sc, "items": items}


def import_doc_from_target(db, target_id: str, source_target_id: str, scope: str, *,
                           expected_updated_at=None, expected_source_updated_at=None) -> dict:
    import conflict
    sc = _normalize_import_scope(scope)
    src_tid = str(source_target_id or "").strip()
    if not src_tid:
        raise ValueError("가져올 지원할 곳을 선택해 주세요.")
    if src_tid == str(target_id):
        raise ValueError("같은 지원할 곳에서는 가져올 수 없어요.")

    with db._write_transaction():
        dst_det = db.get_target_detail(target_id)
        if not dst_det:
            raise KeyError("현재 지원 기업을 찾을 수 없어요.")
        src_det = db.get_target_detail(src_tid)
        if not src_det:
            raise KeyError("가져올 지원 기업을 찾을 수 없어요.")

        dst_out = next((o for o in (dst_det.get("outputs") or []) if o.get("kind") == sc), None)
        if not dst_out:
            raise KeyError("현재 지원 기업에 대상 서류가 없어요.")
        src_out = next((o for o in (src_det.get("outputs") or []) if o.get("kind") == sc), None)
        if not src_out:
            raise KeyError("선택한 지원 기업에 해당 서류가 없어요.")

        conflict.check_document_version(dst_out, expected_updated_at)
        conflict.check_document_version(src_out, expected_source_updated_at, source=True)
        # 덮어쓰기 전에 현재 서류를 career_db/휴지통/ 에 백업(1회 되돌리기 가능)
        backup_ref = v3_doc_reset.archive_before_reset(db, target_id, sc, dst_out)

        copied_content = (
            _prepare_resume_snapshot(src_det, src_out)
            if sc == "resume"
            else copy.deepcopy(src_out.get("content") or {})
        )
        db.update_output(dst_out["id"], {"content": copied_content})

        return {
            "imported": True,
            "scope": sc,
            "from_target_id": src_tid,
            "from_company": src_det.get("company") or "",
            "from_role": src_det.get("role") or "",
            "backup": backup_ref,
            "target": db.get_target_detail(target_id),
        }
