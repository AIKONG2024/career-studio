"""초안을 부탁할 때의 문항과 근거를 저장 판과 대조한다."""

import hashlib
import json
import unicodedata

import ai_guides
import ai_points
import charcount
import decisions
import cover_prompt
import cover_revision
import research_notes


def _object(value):
    return value if isinstance(value, dict) else {}


def _items(value):
    return value if isinstance(value, list) else []


def _text(value):
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _texts(value):
    return [text for item in _items(value) if (text := _text(item))]


def _ids(value):
    return list(dict.fromkeys(_texts(value)))


def _without_empty(value):
    """저장 화면이 채운 빈 칸은 같은 내용으로 본다. 수치 0과 순서는 유지한다."""
    if isinstance(value, dict):
        return {k: cleaned for k, v in value.items()
                if (cleaned := _without_empty(v)) not in (None, "", [], {})}
    if isinstance(value, list):
        return [cleaned for v in value if (cleaned := _without_empty(v)) not in (None, "", [], {})]
    return _text(value) if isinstance(value, str) else value


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def company_point_keys(intel, user_research_notes=""):
    """현재 포인트 ID를 생략하기 전의 내용에 대응시킨다. 화면용 발췌가 같아도 원문이 다를 수 있다."""
    intel = _object(intel)
    company = _object(intel.get("company_summary"))
    market = _object(company.get("competitor_and_market"))
    requirements = _items(_object(intel.get("posting_breakdown")).get("must_haves"))
    indexed = {
        "fact": [
            {"text": _object(row).get("text"), "kind": _object(row).get("kind"), "basis": _object(row).get("basis"),
             "citations": [{k: _object(c).get(k) for k in ("key", "quote", "title", "publisher", "published", "url")}
                           for c in _items(_object(row).get("citations"))]}
            for row in _items(intel.get("research_items"))
        ],
        "atk": _items(_object(intel.get("strategy")).get("attack_points")),
        "req": [row.get("text") if isinstance(row, dict) else row for row in requirements],
        "role": [
            {key: row.get(key) for key in ("title", "fact", "how_to_use")} if isinstance(row, dict) else {"title": row}
            for row in _items(intel.get("role_must_knows"))
        ],
        "disc": [
            {**{key: _object(row).get(key) for key in ("title", "impact", "date", "url")},
             "source": _object(row).get("source") or "공시"}
            for row in _items(company.get("recent_disclosures"))
        ],
    }
    fixed = {
        "strat_focus": _texts(company.get("strategic_focus"))[:5],
        "rev_mix": [
            {key: row.get(key) for key in ("segment", "share_pct", "trend")}
            for row in _items(company.get("revenue_mix")) if isinstance(row, dict) and row.get("segment")
        ][:3],
        "mkt_edge": market.get("edge"),
        "mkt_risk": market.get("risk"),
    }
    keys = {}
    for point in ai_points.extract_company_points(intel, user_research_notes):
        point_id = point["id"]
        group, _, index = point_id.partition("_")
        if group in indexed:
            raw = indexed[group][int(index)]
        else:
            # 실적 포인트의 표시에는 앞뒤 실적값이 생략되지 않는다.
            group = point_id
            raw = fixed.get(point_id, [point["title"], point["detail"]])
        keys[point_id] = _encoded([group, _without_empty(raw)])
    return keys


def _plan_mark(value):
    if not decisions.has_saved_plan(value):
        return {}
    plan = decisions.normalize_plan_data(value)
    content = {key: _text(plan[key]) for key in
               (*decisions.PLAN_FIELD_KEYS, "scene_source_id", "scene_source_title")}
    content.update(cover_revision.extras(plan))
    if isinstance(value.get("paragraph_evidence"), list) and value["paragraph_evidence"]:
        content["paragraph_evidence"] = value["paragraph_evidence"]
    content["ask_me"] = [_text(q) for q in decisions.split_ask_me_questions(plan["ask_me"])]
    content["ask_answers"] = [
        [_text(row["question"]), _text(row["answer"])] for row in plan.get("ask_answers", []) if row["answer"]
    ]
    return content


def _limit(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def mark(target, output, *, resume_links=None) -> str:
    """같은 내용의 빈 기본값·저장 시각·다음 초안 전용 설정을 제외하고 표를 만든다."""
    target, output = _object(target), _object(output)
    kind = output.get("kind")
    content = _object(output.get("content"))
    level = _text(target.get("application_level"))
    common = [
        "focus-v1", kind, level if level in ("entry", "experienced") else "",
        _text(content.get("lead_source_id")), _text(content.get("focus_line")),
    ]
    if kind == "cover":
        # 예전 문항의 표를 바꾸지 않으면서, 다른 참고 글로 만든 대기 초안은 구별한다.
        if content.get("plan_needs_review"):
            common.append(["review_sources", True])
        if content.get("reference_pick"):
            common.append(["reference", _text(content.get("reference_pick"))])
            if content.get("reference_opening"):
                common.append(["opening", _text(content.get("reference_opening"))])
            if content.get("plan_reference") == content["reference_pick"]:
                common.append(["confirmed_plan", True])
        question = _text(output.get("title"))
        rule = _text(output.get("count_rule"))
        intel = _object(target.get("intel"))
        selected_points = _ids(content.get("selected_point_ids"))
        qtypes = ai_guides.detect_question_types(question)
        notes = research_notes.excerpt(target, research_notes.COVER_CHARS)
        if notes and ("user_notes" in selected_points or ai_guides.point_relevance(qtypes)
                      or (question and cover_prompt.asks_company(question, qtypes, _text(target.get("company"))))):
            common.append([research_notes.FIELD, notes])
        points = company_point_keys(intel, notes)
        fields = [
            "" if ai_guides.is_blank_cover_title(question) else question,
            _limit(output.get("limit_chars")), rule if rule in (charcount.NO_SPACE, charcount.BYTES) else "",
            _ids(content.get("cited_source_ids")), bool(content.get("include_credentials")),
            [(key, points.get(key)) for key in selected_points],
            _plan_mark(content.get("cover_plan")), _without_empty(intel),
        ]
    elif kind == "resume":
        if notes := research_notes.excerpt(target, research_notes.DOCUMENT_CHARS):
            common.append([research_notes.FIELD, notes])
        if content.get("document_format"):
            common.append(["form", _text(content.get("document_format"))])
        linked = _ids(target.get("linked_source_ids") if resume_links is None else resume_links)
        bullets = {sid: _texts(lines) for sid, lines in _object(content.get("bullets_by_source")).items()
                   if isinstance(lines, list)}
        order = list(dict.fromkeys([*_ids(content.get("source_order")), *linked, *sorted(bullets)]))
        fields = [
            linked, order, sorted(_ids(content.get("excluded_source_ids"))),
            _text(content.get("headline")), _text(content.get("summary")), _texts(content.get("skills")), bullets,
        ]
    else:
        return ""
    return hashlib.sha256(_encoded([*common, *fields]).encode("utf-8")).hexdigest()


def matches_plan(content, request):
    """새로 답한 물음을 보낼 때에도 물음의 출처가 된 계획은 일치해야 한다."""
    given = _plan_mark(request.get("cover_plan"))
    saved = _plan_mark(content.get("cover_plan"))
    if request.get("plan_mode"):
        # 미리보기와 실행에서 현재 판을 대조한 경우에 한해 직접 고친 계획을 다시 짤 수 있다.
        if request.get("output_version"):
            return True
        given.pop("ask_answers", None)
        saved.pop("ask_answers", None)
    return not given or given == saved
