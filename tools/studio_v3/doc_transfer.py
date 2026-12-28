#!/usr/bin/env python3
"""다른 지원할 곳에서 다듬은 이력서·포트폴리오를 현재 지원할 곳으로 독립 복사해 가져온다(L-150)."""
import copy
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import doc_reset as v3_doc_reset  # noqa: E402
import resume_layout  # noqa: E402
import writing_focus  # noqa: E402

IMPORTABLE_SCOPES = ("resume", "portfolio")


def _normalize_import_scope(raw) -> str:
    sc = str(raw or "").strip().lower()
    if sc not in IMPORTABLE_SCOPES:
        raise ValueError("가져올 서류 종류는 resume 또는 portfolio 여야 해요.")
    return sc


def _summarize_output(scope: str, content: dict, preview_source_ids: list) -> str:
    if scope == "resume":
        headline = str(content.get("headline") or "").strip()
        skills = [s for s in resume_layout.source_ids(content.get("skills")) if s.strip()]
        parts = []
        if headline:
            parts.append(headline[:42] + ("…" if len(headline) > 42 else ""))
        parts.append(f"경험 {len(preview_source_ids)}개 · 역량 {len(skills)}개")
        return " · ".join(parts)
    slides = content.get("slides") or []
    titles = [str(s.get("title") or "").strip() for s in slides if isinstance(s, dict) and str(s.get("title") or "").strip()]
    head = ", ".join(titles[:3])
    if len(titles) > 3:
        head += f" 외 {len(titles) - 3}장"
    return f"슬라이드 {len(slides)}장" + (f" ({head})" if head else "")


def _prepare_resume_snapshot(db, out: dict, destination: dict) -> tuple:
    content = copy.deepcopy(out.get("content") or {})
    linked = resume_layout.source_ids(out.get("resume_linked_source_ids"))
    excluded = dict.fromkeys(resume_layout.source_ids(content.get("excluded_source_ids")))
    # 보관 중인 편집 문장은 원래 서류에만 남긴다. 대상에 이미 연결된 카드도 복사한 원고에서 자동으로 드러내지 않는다.
    unlinked = resume_layout.unlinked_bullets(content)
    excluded.update(dict.fromkeys(unlinked))
    resume_layout.save_unlinked_bullets(content, {})
    bullets = content.get("bullets_by_source") or {}
    if unlinked:
        bullets = {sid: lines for sid, lines in bullets.items() if sid not in unlinked}
    content.pop("legacy_bullets_by_source", None)
    if "source_link_snapshot" not in content and (legacy := out.get("legacy_bullets_by_source")):
        stored = db.stored_content(out["id"])
        saved_bullets = stored.get("bullets_by_source", {}) if isinstance(stored, dict) else None
        if isinstance(saved_bullets, dict):
            for sid in linked:
                # 읽는 과정에서 손상된 칸이 빠졌어도 이미 저장한 자리는 원문으로 채우지 않는다.
                if sid in legacy and sid not in excluded and sid not in saved_bullets and sid not in bullets:
                    bullets[sid] = copy.deepcopy(legacy[sid])

    order = list(dict.fromkeys([
        *resume_layout.source_ids(content.get("source_order")),
        *(sid for sid in linked if sid in bullets or sid in excluded),
        *bullets,
    ]))
    visible = []
    for sid in order:
        if sid in excluded or sid not in bullets:
            continue
        source = db.get_source(sid)
        if source and source.get("kind") != "credential":
            visible.append(sid)

    content.update(
        source_order=order,
        excluded_source_ids=list(excluded),
        bullets_by_source=bullets,
        # 새 원고의 연결 기준을 남긴다. 구판 기본 문구는 이제 위에서 복사한 것만 쓴다.
        source_link_snapshot={
            "target_id": destination["id"],
            "ids": resume_layout.source_ids(destination.get("linked_source_ids")),
        },
    )
    content = writing_focus.check_content("resume", content)
    lead = content.get("lead_source_id")
    if lead in visible:
        # 대상에 자동 연결하지 않아도 이력서와 인쇄의 첫 경험이 유지되게 한다.
        order.remove(lead)
        order.insert(0, lead)
        visible.remove(lead)
        visible.insert(0, lead)
    return content, visible


def _prepare_portfolio_snapshot(out):
    content = copy.deepcopy(out.get("content") or {})
    content.pop("unlinked_slides_by_source", None)
    if isinstance(content.get("slides"), list):
        content["slides"] = [slide for slide in content["slides"]
                             if not isinstance(slide, dict) or "unavailable_slide" not in slide]
    return content


def _document_candidate(db, scope: str, source: dict, out: dict, destination: dict) -> dict:
    item = {
        "target_id": source["id"],
        "company": source.get("company") or "",
        "role": source.get("role") or "",
        "deadline": source.get("deadline") or "",
        "updated_at": out.get("updated_at") or source.get("updated_at") or "",
        "output_id": out["id"],
    }
    if scope == "resume":
        content, visible = _prepare_resume_snapshot(db, out, destination)
        item.update(application_level=source.get("application_level") or "", preview_source_ids=visible)
    else:
        content, visible = _prepare_portfolio_snapshot(out), []
    return dict(item, content=content, summary=_summarize_output(scope, content, visible))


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
        items.append(_document_candidate(db, sc, det, out, cur_det))

    result = {"scope": sc, "items": items}
    if sc == "resume":
        current = next((o for o in (cur_det.get("outputs") or []) if o.get("kind") == sc), None)
        if current:
            result["current"] = _document_candidate(db, sc, cur_det, current, cur_det)
    return result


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
        if sc == "resume":
            copied_content, _ = _prepare_resume_snapshot(db, src_out, dst_det)
        else:
            copied_content = _prepare_portfolio_snapshot(src_out)
        # 덮어쓰기 전에 현재 서류를 career_db/휴지통/ 에 백업(1회 되돌리기 가능)
        backup_ref = v3_doc_reset.archive_before_reset(db, target_id, sc, dst_out)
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
