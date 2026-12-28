"""대표 경험과 이 서류에 노출할 경험을 한 번에 저장한다."""

import conflict
import resume_layout
import writing_focus


def _identifier(value):
    return isinstance(value, str) and bool(value) and not any(
        ch.isspace() or ch == "\x00" or 0xD800 <= ord(ch) <= 0xDFFF for ch in value
    )


def _arrange_resume(db, target, content, sources, lead, *, show_selected_rows=False):
    selected = list(sources)
    raw_linked = target.get("linked_source_ids")
    linked = resume_layout.source_ids(raw_linked)
    visible_links = resume_layout.linked_for_resume(db, target, content)
    old_order = resume_layout.source_ids(content.get("source_order"))
    old_excluded = resume_layout.source_ids(content.get("excluded_source_ids"))
    old_bullets = content.get("bullets_by_source")
    bullet_ids = list(old_bullets) if isinstance(old_bullets, dict) else []
    retained = resume_layout.unlinked_bullets(content)
    known_in_document = {*old_order, *old_excluded, *bullet_ids}
    previous = list(dict.fromkeys([*old_order, *visible_links, *bullet_ids]))
    # 다른 원고에서 이미 가져온 항목은 그대로 두고, 새로 드러낸 항목만 지원서에 연결한다.
    already_linked_or_visible = set(linked) | (set(previous) - set(old_excluded) - set(retained))
    new_links = [sid for sid in selected if sid not in already_linked_or_visible]
    if new_links and not isinstance(raw_linked, list):
        raise ValueError("지원서에 저장된 연결 자료를 확인해 주세요.")

    # 제외할 때에도 옛 자리와 불릿은 남겨 두면, 이력서에서 가림만 풀어 다시 넣을 수 있다.
    visible = iter([lead, *(sid for sid in selected if sid != lead)] if lead else selected)
    order = [next(visible) if sid in sources else sid for sid in previous]
    order.extend(visible)
    if order != previous or new_links:
        content["source_order"] = order

    excluded = dict.fromkeys(sid for sid in old_excluded if sid not in sources)
    for sid in previous:
        if sid in sources or sid in excluded:
            continue
        source = db.get_source(sid)
        # 휴지통에 있는 경험의 글도 원고에 남아 있다면 경험을 되살렸을 때 가림을 유지한다.
        if (source and source.get("kind") != "credential") or (not source and sid in known_in_document):
            excluded[sid] = None
    if excluded or "excluded_source_ids" in content:
        content["excluded_source_ids"] = list(excluded)

    own_new = set(new_links) | (set(linked) - set(visible_links))
    new_cards = [sid for sid in selected if sid in own_new and sid not in known_in_document]
    restored = {sid: retained.pop(sid) for sid in selected if sid in retained}
    # 신판은 연결돼 있어도 원고에 항목이 없으면 편집 화면에서 보이지 않는다.
    # 이력서에서 직접 고른 자료만 빈 항목으로 열고, 비웠던 문장은 다시 가져오지 않는다.
    empty = [sid for sid in selected if show_selected_rows and "source_link_snapshot" in content
             and sid not in bullet_ids and sid not in restored and sid not in new_cards]
    if new_cards or restored or empty:
        if old_bullets is not None and not isinstance(old_bullets, dict):
            raise ValueError("이력서에 저장된 경험 문장을 확인해 주세요.")
        seeded = dict(old_bullets or {})
        for sid in empty:
            seeded[sid] = []
        for sid, lines in restored.items():
            # 빈 자리도 직접 선택하기 전까지 카드 원문으로 채우지 않는다.
            seeded[sid] = lines if lines is not None else []
        for sid in new_cards:
            if sid not in restored:
                seeded[sid] = resume_layout.seed_bullets(sources[sid], target.get("application_level", ""))
        content["bullets_by_source"] = seeded
        resume_layout.save_unlinked_bullets(content, retained)
    if new_links or empty:
        content["source_link_snapshot"] = {"target_id": target["id"], "ids": linked + new_links}
    return linked + new_links if new_links else None


def save(db, oid: str, b: dict) -> dict:
    """두 저장 시각에 해당하는 선택만 적용하고 저장 뒤 서류를 반환한다."""
    if not isinstance(b, dict) or not _identifier(oid) or not _identifier(b.get("target_id")):
        raise ValueError("경험을 적용할 지원서와 서류를 확인해 주세요.")
    tid = b["target_id"]
    expected = b.get("expected_updated_at")
    target_expected = b.get("target_updated_at")
    if any(not isinstance(value, str) or not value.strip() for value in (expected, target_expected)):
        raise ValueError("지원서와 서류를 새로 열고 선택을 다시 저장해 주세요.")
    ids = b.get("source_ids")
    if (not isinstance(ids, list) or not all(_identifier(sid) for sid in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("서류에 넣을 자료를 한 번씩 골라 주세요.")
    lead = b.get("lead_source_id")
    if lead != "" and (not _identifier(lead) or lead not in ids):
        raise ValueError("서류에 넣을 경험 중에서 대표 경험을 골라 주세요.")
    focus = writing_focus.focus_line(b.get("focus_line"))

    with db._write_transaction():
        out = db.get_output(oid)
        if not out or out.get("target_id") != tid or out.get("kind") not in ("cover", "resume"):
            raise ValueError("이 지원서의 자소서 문항이나 이력서를 골라 주세요.")
        target = db.get_target_detail(tid)
        if not target:
            raise ValueError("지원서를 찾을 수 없어요.")
        conflict.check_document_version(out, expected)
        conflict.check_expected_updated_at(target, {"expected_updated_at": target_expected})

        sources = {}
        for sid in ids:
            source = db.get_source(sid)
            if not source or source.get("kind") == "credential":
                raise ValueError("현재 서류에 넣을 수 있는 자료를 골라 주세요.")
            sources[sid] = source
        if lead and sources[lead].get("kind") != "experience":
            raise ValueError("대표로 보여 줄 경험 카드를 골라 주세요.")

        stored = db.stored_content(oid)
        if not isinstance(stored, dict):
            raise ValueError("서류의 기존 내용을 먼저 확인해 주세요.")
        content = dict(stored)
        if out["kind"] == "resume":
            removed = resume_layout.disconnected_sources(content, tid, target.get("linked_source_ids") or [])
            resume_layout.retain_unlinked_rows(content, removed)
        for key, value in (("lead_source_id", lead), ("focus_line", focus)):
            if value:
                content[key] = value
            else:
                content.pop(key, None)

        linked = None
        if out["kind"] == "cover":
            if ids or "cited_source_ids" in content:
                content["cited_source_ids"] = list(ids)
        else:
            linked = _arrange_resume(db, target, content, sources, lead,
                                     show_selected_rows=b.get("show_selected_rows") is True)

        if linked is not None:
            db.update_target(tid, {"linked_source_ids": linked}, sync_docs=False)
            added = set(linked) - set(target["linked_source_ids"])
            _, scoped = db.read_resume_link_scope(tid)
            db.save_resume_focus_links(tid, scoped | added)
        if content != stored:
            db.update_output(oid, {"content": content})
        return db.get_output(oid)
