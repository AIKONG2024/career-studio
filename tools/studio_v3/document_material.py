"""서류에 쓸 경험을 고른 뒤 같은 범위로 요청, 대화, 초안 받기를 처리한다."""
import copy
import re

import dialogue
import korean_desk
import records
import resume_layout
import private_material
import result_scope
from db_common import default_blocks


def card(source, *, pictures=False):
    """카드의 내용만. 파일·연락처 메타데이터·변경 이력·공개할 수 없는 수치는 옮기지 않는다."""
    rows = source.get("numbers") or []
    clean_record = records.safe_field([], recorded_only=True)
    privacy = private_material.Scope(sources=[source], ids=[source["id"]])

    def clean(value, *, calendar=False, sentences=False):
        if sentences:
            value = privacy.without(value, copied=False)
        elif privacy.find(value, copied=False):
            return ""
        return clean_record(value, calendar=calendar)
    fields = {"id": source["id"], "kind": source.get("kind") or "experience",
              "title": clean(source.get("title")), "org": clean(source.get("org")),
              "period": clean(source.get("period"), calendar=True),
              "tags": [text for t in source.get("tags") or [] if (text := clean(t))]}
    visible = set(default_blocks(fields["kind"])) - {"link_url", "raw_text"}
    if fields["kind"] == "experience":
        visible.update(("role", "tools"))  # 이전에 직접 적어 둔 담당 범위와 사용 도구
    fields["blocks"] = {
        k: text for k, value in (source.get("blocks") or {}).items()
        if k in visible and isinstance(value, str) and (text := clean(value, sentences=True)).strip()
    }
    fields["numbers"] = [
        dict(value=n["value"], meaning=clean(n.get("meaning")), checked="확인됨", public="그대로 써도 됨")
        for n in rows if isinstance(n, dict) and n.get("checked") == "확인됨"
        and n.get("public") == "그대로 써도 됨" and clean(n.get("value"))
    ]
    if pictures:
        # 이미지나 저장 경로는 보내지 않는다. 사용자가 선택한 카드의 내부 주소만 후보로 준다.
        fields["attachments"] = [{"url": a["url"]} for a in source.get("attachments") or []
                                 if a.get("is_image") and str(a.get("url") or "").startswith("/api/v3/")]
    return fields


def visible_ids(db, output, target):
    content = output.get("content") or {}
    linked = (target or {}).get("linked_source_ids") or []
    if output["kind"] == "resume":
        linked = resume_layout.linked_for_resume(db, target or {}, content)
        excluded = set(content.get("excluded_source_ids") or [])
        order = [content.get("lead_source_id"), *(content.get("source_order") or []), *linked]
        present = set(linked) - excluded
        return list(dict.fromkeys(sid for sid in order if isinstance(sid, str) and sid in present))
    # 포트폴리오에서 지운 경험은 같은 곳의 이력서에 남아 있어도 보내지 않는다.
    active = {s.get("source_id") for s in content.get("slides") or [] if isinstance(s, dict)}
    tid = (target or {}).get("id")
    read_scope = getattr(db, "read_resume_link_scope", None)
    if linked and tid and read_scope:
        # 가져온 포트폴리오에 같은 장이 있어도 이력서에서만 고른 원자료까지 연결하지 않는다.
        live, resume_only = read_scope(tid)
        active.intersection_update(live)
        active.difference_update(resume_only)
    return [sid for sid in linked if sid in active]


def written_caption(slide, attachments=()):
    """구판에서 설명 대신 자동으로 붙이던 파일명은 보내지 않는다."""
    caption = records._text(slide.get("image_caption")).strip()
    if not caption or any(caption == a.get("name") for a in attachments if isinstance(a, dict)):
        return ""
    if re.fullmatch(r"[^/\\\n]+\.(?:png|jpe?g|webp|bmp|gif|svg|heic|tiff?|avif|pdf)", caption, re.I):
        return ""
    return caption


def current(output, selected, all_sources, *, partial, privacy=None, editable=False, resume_fields=(), note=None):
    """선택 해제한 카드의 문장이 현재 서류의 사본으로 되돌아가는 일도 막는다."""
    kind = output["kind"]
    src = output.get("content") or {}
    allowed = {s["id"] for s in selected}
    all_sources = list(all_sources)
    attachments = [a for s in all_sources for a in s.get("attachments") or []]
    privacy = privacy or private_material.Scope(output=output, ids=allowed, sources=all_sources)
    clean = records.safe_field([], recorded_only=True)
    kind_label = "이력서" if kind == "resume" else "포트폴리오"
    labels = {"headline": "제목", "summary": "요약", "skills": "기술", "bullets_by_source": "경험 설명",
              "title": "제목", "subtitle": "부제", "metric": "수치", "decision": "판단",
              "image_caption": "그림 설명", "tags": "태그", "bullets": "장 본문"}

    def text(s, key, sid=None):
        where = dict(source_id=sid or None)
        kinds = privacy.find(s, **where)
        if editable and (kind != "resume" or not resume_fields or key in resume_fields):
            private_material.block(kinds, key, f"{kind_label} {labels[key]}")
        if kinds and note:
            note(f"‘{kind_label} {labels[key]}’에서 공개 제한 또는 확인 전 수치가 담긴 부분을 빼고 읽어요.")
        return clean(privacy.without(s, **where) if kinds else s)

    content = {}
    if kind == "resume":
        content["bullets_by_source"] = {
            sid: [line for b in bullets if (line := text(b, "bullets_by_source", sid))]
            for sid, bullets in (src.get("bullets_by_source") or {}).items()
            if sid in allowed and isinstance(bullets, list)}
        if not partial:
            content.update(headline=text(src.get("headline"), "headline"), summary=text(src.get("summary"), "summary"),
                           skills=[v for x in src.get("skills") or [] if (v := text(x, "skills"))])
    else:
        content["slides"] = []
        for slide in src.get("slides") or []:
            if not isinstance(slide, dict):
                continue
            sid = slide.get("source_id") or ""
            if sid not in allowed and (sid or partial):
                continue
            item = {k: slide[k] for k in ("id", "kind", "source_id") if k in slide}
            for key in ("title", "subtitle", "metric", "decision", "image_caption"):
                if key in slide:
                    item[key] = text(written_caption(slide, attachments) if key == "image_caption" else slide[key], key, sid)
            for key in ("tags", "bullets"):
                if isinstance(slide.get(key), list):
                    item[key] = [v for x in slide[key] if (v := text(x, key, sid))]
            content["slides"].append(item)
        if not partial:
            content.update(title=text(src.get("title"), "title"), subtitle=text(src.get("subtitle"), "subtitle"))
    return {"kind": kind, "content": content}


def check_patch(kind, data, basis):
    """경험 연결을 바꾸거나 외부 이미지를 끼워 넣은 제안은 받을 수 없다."""
    if not isinstance(data, dict) or not data:
        raise ValueError("초안에서 변경할 내용을 찾지 못했어요.")
    allowed = set(basis["sources"])
    if kind == "resume":
        if not set(data).issubset({"headline", "summary", "skills", "bullets_by_source"}):
            raise ValueError("이력서에서 고칠 수 없는 항목이 들어 있어요.")
        entries = data.get("bullets_by_source", {})
        if not isinstance(entries, dict) or not set(entries).issubset(allowed):
            raise ValueError("고르지 않은 경험이 들어 있는 이력서예요.")
        if any(not isinstance(lines, list) or any(not isinstance(v, str) for v in lines)
               for lines in [data.get("skills", [])] + list(entries.values())):
            raise ValueError("이력서의 역량이나 경험이 문장 목록이 아니에요.")
    else:
        if not set(data).issubset({"title", "subtitle", "slides"}):
            raise ValueError("포트폴리오에서 고칠 수 없는 항목이 들어 있어요.")
        slides = data.get("slides")
        if "slides" in data and (not isinstance(slides, list) or not slides):
            raise ValueError("내용이 없는 제안으로 기존 슬라이드를 지울 수 없어요.")
        ids = set()
        for slide in slides or []:
            if not isinstance(slide, dict) or slide.get("kind") not in {"cover", "project", "closing"}:
                raise ValueError("슬라이드 형식이 올바르지 않아요.")
            if set(slide) - {"id", "kind", "source_id", "title", "subtitle", "tags", "bullets", "metric",
                             "decision", "image_url", "image_caption"}:
                raise ValueError("슬라이드에 알 수 없는 항목이 들어 있어요.")
            for key, val in slide.items():
                if key in ("bullets", "tags"):
                    if isinstance(val, list) and all(isinstance(v, str) for v in val):
                        continue
                elif isinstance(val, str):
                    continue
                raise ValueError("슬라이드에 글로 읽을 수 없는 항목이 있어요.")
            key = (slide.get("id") or "").strip()
            if not key or key in ids:
                raise ValueError("슬라이드 이름표가 비었거나 겹쳐요.")
            ids.add(key)
            sid = slide.get("source_id") or ""
            if sid and slide["kind"] != "project":
                raise ValueError("표지와 마무리에는 프로젝트를 연결할 수 없어요.")
            if sid not in allowed and (sid or slide["kind"] == "project"):
                raise ValueError("고르지 않은 경험이 들어 있는 포트폴리오예요.")
            if slide.get("image_url") and slide["image_url"] not in basis.get("images", {}).get(sid, []):
                raise ValueError("고른 경험에 없는 그림이 들어 있어요.")
    if any(not isinstance(data[k], str) for k in ("headline", "summary", "title", "subtitle") if k in data):
        raise ValueError("제목이나 소개를 글로 읽을 수 없어요.")


def nonempty_patch(data):
    """모델이 형식에 맞추려고 채운 빈 항목은 사용자의 삭제 요청이 아니다."""
    def usable(value):
        if isinstance(value, str):
            return value.strip() != ""
        return bool(value)

    out = {k: v for k, v in data.items() if usable(v)}
    rows = out.get("bullets_by_source")
    if isinstance(rows, dict):
        rows = {k: [line for line in values if usable(line)] for k, values in rows.items() if isinstance(values, list)}
        out["bullets_by_source"] = {k: v for k, v in rows.items() if v}
    if isinstance(out.get("skills"), list):
        out["skills"] = [v for v in out["skills"] if usable(v)]
    if isinstance(out.get("slides"), list):
        changed = []
        for slide in out["slides"]:
            if not isinstance(slide, dict):
                raise ValueError("슬라이드 형식이 올바르지 않아요.")
            cleaned = {k: v for k, v in slide.items() if usable(v)}
            for field in ("tags", "bullets"):
                if isinstance(cleaned.get(field), list):
                    cleaned[field] = [v for v in cleaned[field] if usable(v)]
            if any(usable(val) for key, val in cleaned.items() if key not in ("id", "kind", "source_id")):
                changed.append({k: v for k, v in cleaned.items() if usable(v)})
        out["slides"] = changed
    return {k: v for k, v in out.items() if usable(v)}


def portfolio_mark(output):
    """쓰기 요청과 받기에서 같은 포트폴리오 본문·구성인지 확인한다."""
    content = output["content"]
    slides = [{k: v for k, v in slide.items() if v not in (None, "", [], {})}
              for slide in (content.get("slides") or [])]
    return dialogue.token("portfolio-v1", content.get("document_format") or "",
                          content.get("title") or "", content.get("subtitle") or "", slides)


def portfolio_overwrites(content, patch):
    """요청 당시 자료가 없는 옛 제안이 이미 채운 칸을 덮는지 본다."""
    cover = next((s for s in content.get("slides") or [] if isinstance(s, dict) and s.get("kind") == "cover"), {})
    if any(cover.get(k) and k in patch and cover[k] != patch[k] for k in ("title", "subtitle")):
        return True
    return any(content.get(k) and patch.get(k) is not None and content[k] != patch[k]
               for k in ("title", "subtitle", "theme", "slides"))


def _cover_changes(slides, data):
    """표지에 쓰는 제목은 한 벌이다. 구판에서 따로 받은 서류 제목은 첫 표지에 반영한다."""
    changes = copy.deepcopy(data.get("slides") or [])
    fields = {k: data[k] for k in ("title", "subtitle") if k in data}
    if not fields:
        return changes
    cover = next((row for row in slides if isinstance(row, dict) and row.get("kind") == "cover"), None)
    named = [s for s in changes if s.get("kind") == "cover"]
    match = next((s for s in named if cover and s.get("id") == cover.get("id")), None)
    if match is None and len(named) == 1 and sum(isinstance(s, dict) and s.get("kind") == "cover" for s in slides) <= 1:
        match = named[0]
    if match is None:
        # 빈 표지나 부제만 있는 장은 추가하지 않는다. 제목을 제안하면 추가될 장도 비교에 보인다.
        if not cover and str(fields.get("title") or "").strip():
            keys = {s.get("id") for s in slides + changes if isinstance(s, dict)}
            key = "s-cover"
            while key in keys:
                key += "-new"
        elif cover and cover.get("id"):
            key = cover["id"]
        else:
            return changes
        match = {"id": key, "kind": "cover"}
        changes.insert(0, match)
    match.update(fields)
    return changes


def keep_unselected(old, data, basis):
    """비교 화면과 같은 규칙으로 바뀐 칸만 덮는다. 생략한 장·필드·증빙은 지킨다."""
    slides = copy.deepcopy(old.get("slides") or [])
    by_id = {s["id"]: i for i, s in enumerate(slides) if isinstance(s, dict) and s.get("id")}
    by_source = {}
    for i, old_slide in enumerate(slides):
        if isinstance(old_slide, dict):
            pair = (old_slide.get("kind"), old_slide.get("source_id") or "")
            by_source.setdefault(pair, []).append(i)
    updated = set()
    order = []
    additions = []
    changes = _cover_changes(slides, data)
    for change in changes:
        pair = change["kind"], change.get("source_id") or ""
        index = by_id.get(change["id"])
        matches = by_source.get(pair, [])
        if index is not None and index not in matches:
            raise ValueError("다른 장에 연결된 경험을 바꿀 수 없어요. 원래 장을 확인해 주세요.")
        if index is None and len(matches) == 1:
            index = matches[0]  # 이름표만 다르고 장을 하나로 특정할 수 있는 경우
        if index is None:
            if matches:
                raise ValueError("같은 경험을 쓴 장이 여러 개라 어느 장인지 알 수 없어요. 장을 지정해 주세요.")
            additions.append(copy.deepcopy(change))
            continue
        if index in updated or (pair[1] and pair[1] not in basis["sources"]):
            raise ValueError("한 장이 겹쳤거나 이번에 고르지 않은 경험에 대한 제안이에요.")
        updated.add(index)
        order.append(index)
        # 이름표와 근거는 기존 값을 고정한다. 누락된 본문, 그림, 증빙 PDF도 그대로 남긴다.
        slides[index].update(copy.deepcopy({k: v for k, v in change.items() if k not in ("id", "kind", "source_id")}))
    # 전체를 한 번씩 지정한 제안만 순서를 바꾼다. 일부 장의 나열은 순서 변경으로 보지 않는다.
    if len(order) == len(slides) == len(data.get("slides") or []) and not additions:
        # 표지와 마무리, 사람이 따로 만든 장은 제자리에 두고 프로젝트만 옮긴다.
        projects = [slides[i] for i in order if slides[i].get("kind") == "project" and slides[i].get("source_id")]
        positions = sorted(i for i in order if slides[i].get("kind") == "project" and slides[i].get("source_id"))
        for index, slide in zip(positions, projects):
            slides[index] = slide
    for slide in additions:
        if slide["kind"] == "cover":
            slides.insert(0, slide)
        elif slide["kind"] == "project" and slides and slides[-1].get("kind") == "closing":
            slides.insert(len(slides) - 1, slide)
        else:
            slides.append(slide)
    result = dict(data, slides=slides)
    # 중복 저장하던 옛 문서의 표지와 제목을 수락한 칸에 한해 맞춘다.
    cover = next((s for s in slides if isinstance(s, dict) and s.get("kind") == "cover"), None)
    if cover:
        for field in ("title", "subtitle"):
            if any(s.get("kind") == "cover" and field in s for s in changes) and field in cover:
                result[field] = cover[field]
    return result


def _bodies(kind, data):
    """받을 수 있는 본문만 구분한다. 안내문·메모·근거 목록은 본문에 포함하지 않는다."""
    variants = {}
    if kind == "v3-cover-draft":
        variants[""] = [data.get("text")]
    elif kind == "v3-cover-ab":
        for key, name in (("variant_a", "A안"), ("variant_b", "B안")):
            variants[name] = [(data.get(key) or {}).get("text")]
    elif kind == "v3-cover-compare":
        for key, name in (("a", "첫 번째 글"), ("b", "두 번째 글")):
            variants[name] = [((data.get("slots") or {}).get(key) or {}).get("text")]
    elif kind in ("v3-record-patch", "v3-portfolio-patch", "v3-resume-patch"):
        fields = ["headline", "summary", "title", "subtitle", "skills"]
        body = [data.get(k) for k in fields]
        for values in (data.get("bullets_by_source") or {}).values():
            body.append(values)
        for row in (data.get("entries") or []) + (data.get("slides") or []):
            if isinstance(row, dict):
                body += [value for k, value in row.items() if k in (
                    "title", "subtitle", "org", "period", "role", "context", "decision", "action",
                    "result", "tools", "bullets", "image_caption", "metric", "tags")]
        variants[""] = [s for value in body for s in (value if isinstance(value, list) else [value])]
    return variants


def _recorded_result(card):
    blocks = card.get("blocks") or {}
    return "\n\n".join(v for key in ("result_qual", "result_metric", "result")
                        if isinstance((v := blocks.get(key)), str) and v.strip())


def cover_result_notes(kind, data, context, compared_with=None):
    """보낸 카드의 결과 범위와 초안에서 모호한 공동 작업 표현을 살핀다. 비교에서 한쪽에만 보낸 근거는 꺼내지 않는다."""
    if context is None or kind not in {"v3-cover-draft", "v3-cover-ab", "v3-cover-compare"}:
        return []
    selected = context.linked
    if compared_with is not None:
        both = {s.get("id"): s for s in compared_with.linked}
        selected = [s for s in selected if both.get(s.get("id")) == s]
    evidence = "\n\n".join(_recorded_result(s) for s in selected)
    notes = []
    for label, parts in _bodies(kind, data).items():
        candidate = "\n".join(s for s in parts if isinstance(s, str))
        message = result_scope.notice(evidence, candidate)
        if not message and len(selected) == 1:
            message = result_scope.attribution_notice(selected[0].get("blocks"), candidate)
        for note in (message, korean_desk.companion_notice(candidate)):
            if note:
                notes.append(" · ".join(filter(None, (label, note))))
    return notes


def wording_notes(kind, data, keep):
    """그대로 남기길 요청한 표현은 각 안의 실제 본문에서 확인한다."""
    if not keep:
        return []
    notes = []
    for label, parts in _bodies(kind, data).items():
        missing = sum(not any(isinstance(s, str) and phrase in s for s in parts) for phrase in keep)
        if missing:
            prefix = label + " · " if label else ""
            notes.append(f"{prefix}그대로 남겨 달라고 한 표현 {missing}개가 이번 제안에 없거나 달라졌어요. "
                         "앞서 쓴 말과 대조해 주세요.")
    return notes


def meaning_notes(original, draft, selected):
    """같은 경험에서 대응하는 칸만 견준다. 사용자에게 보일 확인점은 문서 내용 밖에 둔다."""
    import prose_polish

    before, kind = original.get("content") or {}, original.get("kind")
    notes, cards = [], {s["id"]: s for s in selected}

    def text(value):
        if isinstance(value, list):
            return " ".join(v for v in value if isinstance(v, str))
        return value if isinstance(value, str) else ""

    def check(label, old, new, sid=""):
        old, new = text(old).strip(), text(new).strip()
        if not new or new == old or len(notes) >= 5:
            return
        record = cards.get(sid) or {}
        name = (record.get("title") or "")[:36]
        if record and label in ("담당 업무", "결과", "한 일", "사진 설명"):
            message = result_scope.notice(_recorded_result(record), new)
            if not message:
                message = result_scope.attribution_notice(record.get("blocks"), new)
            if message:
                note = " · ".join(filter(None, (name, label, message)))
                if note not in notes:
                    notes.append(note)
        if not old or len(notes) >= 5:
            return
        # 구조 자체가 바뀐 긴 글을 한 문장처럼 견주지 않는다.
        if len(old) + len(new) > 6000 or max(old.count("\n"), new.count("\n")) > 40:
            return
        own = " ".join(text(x) for x in (record.get("blocks") or {}).values())
        changed = prose_polish.changed(old, new, own[:3000], near=False)
        if changed:
            note = " · ".join(filter(None, (name, label, ", ".join(changed[:2]))))
            if note not in notes:
                notes.append(note)

    for field, label in (("headline", "제목"), ("summary", "소개"), ("subtitle", "부제")):
        if field in draft:
            check(label, before.get(field), draft[field])
    if kind == "resume":
        for sid, lines in (draft.get("bullets_by_source") or {}).items():
            if sid in cards:
                old = (before.get("bullets_by_source") or {}).get(sid)
                check("담당 업무", old or cards[sid]["blocks"].get("action"), lines, sid)
    elif kind == "portfolio":
        existing = {s.get("id"): s for s in before.get("slides") or [] if isinstance(s, dict)}
        for slide in draft.get("slides") or []:
            sid = slide.get("source_id") or ""
            if sid and sid not in cards:
                continue
            old = existing.get(slide.get("id")) or {}
            for field, label in (("title", "장 제목"), ("subtitle", "장 부제"), ("decision", "선택"),
                                 ("bullets", "한 일"), ("metric", "결과"), ("image_caption", "사진 설명")):
                if field in slide:
                    check(label, old.get(field), slide[field], sid)
    else:
        existing = {s.get("source_id"): s for s in before.get("entries") or []}
        for entry in draft.get("entries") or []:
            sid = entry.get("source_id")
            if sid in cards:
                old = existing.get(sid) or {}
                for field, label in (("role", "역할"), ("context", "상황"), ("decision", "판단"),
                                     ("action", "한 일"), ("result", "결과")):
                    if field in entry:
                        check(label, old.get(field), entry[field], sid)
    return {"meaning_notes": notes} if notes else {}
