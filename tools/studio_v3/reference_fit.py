"""참고 글의 역할을 문항과 경험 기록에 맞추고, 원문 없이 문단 계약을 만든다."""

import re
from collections import Counter

import ai_guides
import ai_points
import cover_prompt
import reference_catalog
import reference_choice
import reference_style
import reference_intent
import cover_revision
import reference_sequence
import research_notes

_SINGLE = re.compile(
    r"한\s*(?:가지|건|개(?:의)?\s*(?:사례|경험))|1\s*(?:가지|건|개)|하나만|하나를|하나의|"
    r"(?<![가-힣])(?:한|단일)\s+(?:사례|경험)|가장\s*(?:큰|기억에\s*남는)|대표적인"
)
_PLURAL = re.compile(
    r"(?:(?:두|세|[2-9])\s*(?:가지|건|개)\s*(?:의\s*)?|여러\s*|각각의\s*)(?:경험|사례)(?!(?:들)?\s*중)|"
    r"(?:경험|사례)(?:을|를)?\s*(?:두|세|[2-9])\s*(?:가지|건|개)(?!\s*중)"
)
_FUTURE = re.compile(r"입사\s*(?:후|하면|한다면)|포부|향후\s*(?:계획|목표)")
_RESULT_FIELDS = ("result", "result_qual", "result_metric")
_OPERATING = re.compile(
    r"유지|운영됐|운영되|정상 운영|지속|이어졌|정착|(?:이후|그 뒤|계속|매주|매일|정기적)[^.!?]*(?:사용|활용|운영|점검|적용)"
)
_HEADINGS = {
    "bracket": "대괄호 소제목 한 줄",
    "quote": "따옴표 소제목 한 줄",
    "numbered": "번호 소제목 한 줄",
    "plain": "짧은 소제목 한 줄",
}
_RESULT = "확인된 수치·전후 변화"
_OPERATION = "이후 운영·유지"
_LEARNED = "체득 기준(L)"
_ACTION_END = "확인된 행동 마무리"
_NEUTRAL_END = "문단의 역할에 맞게 담백하게 끝맺기"
_BRIDGE = "확인된 역량과 공고 과제의 접점"
_EXPERIENCE_END = "경험의 핵심 기준·변화 마무리"
_LABELS = dict(cover_prompt.SOURCE_LABELS, result="결과 메모", operations="이후 운영",
               operation="이후 운영", situation="상황")


def _empty_plan(single=False):
    plan = {
        "status": "none", "summary": "", "original_slot_count": 0, "adapted_slot_count": 0,
        "original_case_count": 0, "adapted_case_count": 0, "single_case_question": single,
        "suggest_swap": False, "swap_reason": "", "slots": [], "contract_text": "", "dna": {},
        "asks_company": False, "has_company": False, "asks_future": False, "has_future": False,
        "reference_question": "",
    }
    return plan


def _structure(db, choice, opening):
    # 저장한 선택은 키와 판으로 검증한다. 로컬에서 키만 지정한 경우도 같은 구조를 읽는다.
    if not isinstance(choice, str) or not choice:
        return {}, [], ""
    key, separator, _ = choice.partition("@")
    if not reference_choice._KEY.fullmatch(key):
        return {}, [], ""
    try:
        if separator:
            reference_choice.clean(choice)
        item = reference_catalog.get_item(db, key)
        if not item or (separator and choice != key + "@" + reference_choice.revision(item)):
            return {}, [], ""
        answer = item.get("answer")
        if not isinstance(answer, str):
            return {}, [], ""
        profile, rows = reference_style.read_structure(answer, opening=opening)
        question = reference_choice.question_of(item)
        reading = reference_sequence.read(rows, item.get("company"))
        if question:
            tasks = {row["index"]: row for row in reference_choice.argument(item, question, reading)}
            for index, seq in enumerate(reading, 1):
                # 참조할 문단의 번호는 병합·생략과 내 강조점을 처리하기 전에 붙인다.
                if index in tasks:
                    seq["answer_task"] = tasks[index]
        return profile, reading, question
    except (KeyError, OSError, ValueError):
        return {}, [], ""


def _has_note(value):
    return isinstance(value, str) and bool(value.strip())


def _future_note(question, answer):
    """딱 한 가지로 고정된 질문 문구 대신 실제로 답한 계획을 찾는다."""
    if not _has_note(answer) or not isinstance(question, str):
        return False
    if re.fullmatch(r"\s*(?:(?:아직|(?:입사\s*(?:후|뒤)\s*)?계획[은이]?)\s*)*(?:잘\s*)?"
                    r"(?:몰라요?|모릅니다|모르[가-힣]*|미정[가-힣]*|없[가-힣]*|미확정[가-힣]*|"
                    r"정(?:해지|하)지\s*(?:않|못)[가-힣]*|건너뛰[가-힣]*)[.!。 \t]*", answer):
        return False
    return (bool(_FUTURE.search(answer)) or "입사 후 계획" in ai_guides.detect_question_types(question)
            or ("입사" in answer and "입사 후 계획" in ai_guides.detect_question_types(answer)))


def _evidence(source):
    blocks = source.get("blocks") or {}
    verified_numbers = any(isinstance(row, dict) and row.get("checked") == "확인됨"
                           and row.get("public") in ("", None, "그대로 써도 됨") and _has_note(row.get("value"))
                           for row in source.get("numbers") or [])
    results = [blocks[k] for k in _RESULT_FIELDS if _has_note(blocks.get(k))]
    operations = (any(_has_note(blocks.get(k)) for k in ("operations", "operation"))
                  or any(_OPERATING.search(result) for result in results))
    phases = {
        "context": any(_has_note(blocks.get(k)) for k in ("context", "situation", "task")),
        "decision": _has_note(blocks.get("decision")),
        "action": any(_has_note(blocks.get(k)) for k in ("action", "verification")),
        "result": bool(results or verified_numbers or operations),
        "insight": _has_note(blocks.get("insight")),
    }
    return dict(phases, operations=operations,
                substantive=any(phases.values()) or any(_has_note(blocks.get(k)) for k in ("raw_text", "summary")))


def _experience_cards(cards):
    return {s["id"]: s for s in cards or [] if isinstance(s, dict) and isinstance(s.get("id"), str)
            and s["id"] and s.get("kind", "experience") == "experience"}


def _saved_plan(content, choice, experiences, lead):
    plan = content.get("cover_plan")
    if not isinstance(plan, dict) or content.get("plan_needs_review"):
        return {}
    if content.get("reference_pick") and content.get("plan_reference") != choice:
        return {}
    scene = plan.get("scene_source_id")
    if scene and (not isinstance(scene, str) or scene not in experiences or (lead and lead != scene)):
        return {}
    return plan


def _approved_rows(saved_plan, cases, sequences, sources, first, single):
    raw = saved_plan.get("paragraph_evidence")
    if not isinstance(raw, list):
        return {}
    seen = {}
    for row in raw:
        if not isinstance(row, dict):
            continue
        index, sid = row.get("index"), row.get("source_id")
        if type(index) is not int or index not in cases or not isinstance(sid, str) or sid not in sources:
            continue
        if first and (single or cases[index] == 1) and sid != first:
            continue
        pair = reference_intent.approved_position(sources[sid], sequences[index], row.get("field"), row.get("sentence"))
        if pair and (sequences[index].get("intent") or {}).get("requested"):
            focus = reference_intent.paragraph_focus(sequences[index])
            if pair not in reference_intent.record_positions(sources[sid]).get(focus, []):
                continue
        if pair:
            seen.setdefault(index, set()).add((sid, pair))
    choices = {i: next(iter(rows)) for i, rows in seen.items() if len(rows) == 1}
    for group in {1} if single else set(cases.values()):
        group_rows = [i for i in choices if single or cases[i] == group]
        if len({choices[i][0] for i in group_rows}) > 1:
            for index in group_rows:
                del choices[index]
    locations = {}
    for index, selection in choices.items():
        locations.setdefault(selection, set()).add(cases[index])
    choices = {i: selection for i, selection in choices.items() if len(locations[selection]) == 1}
    return choices


def _place_cases(cases, sequences, sources, positions, first, approved, single):
    """독립된 사례는 별도로 배정하고 같은 사례의 문단은 같은 카드를 쓴다."""
    if not sources or not cases:
        return {}
    groups = {}
    for index, group in cases.items():
        groups.setdefault(group, []).append(index)
    fixed = {cases[index]: sid for index, (sid, _) in approved.items()}
    if first:
        fixed[1] = first
    scores = {}
    for group, indices in groups.items():
        goals = {n: reference_intent.paragraph_focus(sequences[n]) for n in indices}
        roles = {n: reference_intent.evidence_roles(sequences[n]) for n in indices}
        scores[group] = {}
        for sid, source in sources.items():
            matches = [n for n in indices if goals[n] in positions[sid]]
            complete = sum(sum(bool(field) for field in _role_fields(source, roles[n]).values()) for n in matches)
            scores[group][sid] = len({goals[n] for n in matches}), complete
    if single:
        primary = next(iter(fixed.values()), None) or max(
            sources, key=lambda sid: (scores[1][sid][0], sum(s[sid][0] for s in scores.values()), scores[1][sid][1]))
        return {group: primary for group in groups}
    if len(sources) == 1:
        return dict.fromkeys(groups, next(iter(sources)))

    # 근거가 한 카드에만 있는 사례부터 배정한다. 한쪽만 근거가 또렷해도 자리를 바로잡는다.
    reserved = set(fixed.values())
    options = {group: [sid for sid, score in values.items() if score[0] and sid not in reserved]
               for group, values in scores.items() if group not in fixed}
    chosen = {}

    def place(group, tried):
        for sid in sorted(options[group], key=lambda sid: (scores[group][sid], sid not in chosen), reverse=True):
            if sid in tried:
                continue
            tried.add(sid)
            if sid not in chosen or place(chosen[sid], tried):
                chosen[sid] = group
                return True
        return False

    def scarcity(group):
        focus, fields = max(scores[group].values())
        return len(options[group]), -focus, -fields

    for group in sorted(options, key=scarcity):
        place(group, set())
    fixed.update({group: sid for sid, group in chosen.items()})
    rest = iter(sid for sid in sources if sid not in fixed.values())
    for group in groups:
        if group not in fixed and (sid := next(rest, None)):
            fixed[group] = sid
    return fixed


def _paragraph_positions(cases, sequences, assignment, positions, approved):
    picked = {}
    used = {}
    for index, (sid, pair) in approved.items():
        if sid == assignment.get(cases[index]):
            seen = used.setdefault(sid, {})
            if pair in seen and seen[pair][0] != cases[index]:
                continue
            picked[index] = pair
            seen[pair] = cases[index], reference_intent.paragraph_focus(sequences[index])
    for index, group in cases.items():
        if index in picked or not (sid := assignment.get(group)):
            continue
        focus = reference_intent.paragraph_focus(sequences[index])
        seen = used.setdefault(sid, {})
        for pair in positions[sid].get(focus, ()):
            if pair not in seen or seen[pair] == (group, focus):
                picked[index] = pair
                seen[pair] = group, focus
                break
    return picked


def _role_fields(source, roles):
    blocks = source.get("blocks") or {}
    fields = {role: next((field for field in keys if _has_note(blocks.get(field))), "")
              for role, keys in roles.items()}
    if "result" in fields and not fields["result"] and _evidence(source)["result"]:
        fields["result"] = next((field for field in (*_RESULT_FIELDS, "operations", "operation")
                                 if _has_note(blocks.get(field))), "checked_number")
    return fields


def _supported_close(cue, facts, *, learned, asks_company):
    if cue in ("수치·성과 확인으로 닫음", "전후 상태 변화로 닫음"):
        return _RESULT if facts.get("result") else "확인된 실행·검증 결과"
    if cue == "이후 운영·유지로 닫음":
        return _OPERATION if facts.get("operations") else _RESULT if facts.get("result") else _ACTION_END
    if cue == "체득한 기준(L)으로 닫음":
        return _LEARNED if facts.get("insight") and not learned else _RESULT if facts.get("result") else _NEUTRAL_END
    if cue == "회사·직무 연결로 닫음":
        return _BRIDGE if asks_company else _EXPERIENCE_END
    if cue == "작업·보고 종료(주의)":
        if facts.get("result"):
            return _RESULT
        if facts.get("insight") and not learned:
            return _LEARNED
        return _ACTION_END if facts.get("insight") else cue
    return _NEUTRAL_END


def _contract(plan, opening, experiences, *, ask=True):
    slots = plan["slots"]
    dna = plan["dna"]
    kept = [slot for slot in slots if slot["action"] in ("fill", "replace")]
    headings = [(n, slot["heading_template"]) for n, slot in enumerate(kept, 1) if slot["heading_template"]]
    heading_summary = (
        f"{len(headings)}개 (" + " · ".join(f"{n}문단 {template}" for n, template in headings) + ")"
        if headings else "없음(본문만)"
    )
    lead = dna["opening_label"]
    close = dna["closing_label"]
    if kept:
        start, finish = kept[0]["flow"], kept[-1]["flow"]
        specific = (start["steps"][0].get("expression") or {}).get("move")
        if not opening and specific:
            lead = specific
        elif not opening and (start["changes"] or kept[0]["index"] != 1) and start["steps"][0]["strong"]:
            lead = start["steps"][0]["label"]
        if finish["changes"] or kept[-1]["index"] != len(slots) or finish["steps"][-1]["strong"]:
            close = finish["steps"][-1]["label"]
    lines = [
        f"[사전 확정 문단 계약 — 최종 {plan['adapted_slot_count']}문단"
        f"(참고 글 {plan['original_slot_count']}문단 기준, 상태: {plan['status']})]",
        f"- 전체 판형: 총 {len(kept)}문단 · 소제목: {heading_summary} · 어미 체: {dna['speech_level']} · "
        f"도입: {lead} · 마무리: {close} · 문장 호흡: {dna['rhythm_summary']}",
        "- 서로 다른 경험에 각각 배운 점이 있어도 같은 결론이나 같은 사건을 되풀이하지 않는다.",
        "- 각 문단은 배정된 기록에서 확인한 사실만 쓴다. 수치는 확인된 값만 사용한다. "
        "변화나 유지 근거가 비어 있으면 해당 문단에서 확인된 행동까지만 쓴다.",
    ]
    if plan["single_case_question"]:
        lines[-1] += " 한 가지 경험을 묻는 문항이다. 사례와 그 결과는 동일한 경험 안에서만 쓴다."
    if opening:
        lines.append(reference_style.opening_instruction(opening).strip())
    if plan.get("reference_question"):
        tasks = ["[같은 문항에 답하는 법]",
                 "기준 질문은 참고 문단이 풀어낸 물음이다. 내 소재에 맞춰 질문을 바꾸지 않는다. "
                 "각 답의 주장과 근거가 어떻게 이어지는지 먼저 보라. 분량·호흡은 그 다음이다."]
        for n, slot in enumerate(kept, 1):
            part = (slot["sequence"].get("answer_task") or {}).get("part")
            focus = (f"기준 질문 {slot['shared_question']}" if slot["shared_question"] else
                     "기준은 맨 위의 문항 전체. 별도 질문이 확인되지 않은 대목이다. "
                     "원문이 있으면 앞뒤 문장과 함께 읽고 어떤 답을 보충하는지 찾아 그 자리에 내 근거를 놓는다. "
                     "별도 역량·성과·새 사건을 요구하는 문단으로 단정하지 않는다.")
            tasks.append(" · ".join(filter(None, (
                f"내 글 {n}문단 ← 원본 {slot['index']}문단", focus,
                part and f"문항에서 답한 부분 {part}", slot["move"] and f"답을 보이는 방법 {slot['move']}",
                slot["bridge"] and f"앞뒤 연결 {slot['bridge']}"))))
        for slot in slots:
            if slot["action"] in ("drop", "merge") and slot["shared_question"]:
                tasks.append(f"원본 {slot['index']}문단의 질문은 ‘{slot['shared_question']}’이다. "
                             "다른 사례를 만들지 않는다. 필수 답은 내 기록과 직접 적은 답에서만 찾는다.")
        if plan["asks_company"] and not plan["has_company"]:
            tasks.append("회사 자료에서 근거를 확인하지 못했다. 내가 직접 밝힌 이유를 먼저 찾아라. "
                         "다른 경험으로 답을 바꾸거나 참고 회사의 정보를 쓰지 않는다.")
        if plan["asks_future"] and not plan["has_future"]:
            tasks.append("입사 뒤 계획은 직접 밝힌 말만 쓴다. 경험에서 계획을 추측하지 않는다.")
        if (plan["asks_company"] and not plan["has_company"]) or (plan["asks_future"] and not plan["has_future"]):
            tasks.append("직접 쓴 답도 없고 확인이 허용될 때에만 가장 필요한 사실 하나를 먼저 묻는다."
                         if ask else "빈 곳은 그대로 제외한다. 이미 답했거나 넘긴 경우에는 다시 묻지 않는다.")
        lines[1:1] = tasks
    names = Counter(" ".join((source.get("title") or "").split()) for source in experiences.values())
    source_order = {sid: n for n, sid in enumerate(experiences, 1)}
    n = 0
    for slot in slots:
        if slot["action"] == "drop":
            lines.append(f"- 참고 글 {slot['index']}번째 문단 생략. {slot['reason']}")
        elif slot["action"] == "merge":
            lines.append(f"- 참고 글 {slot['index']}번째 문단은 첫 사례 문단에 합친다. {slot['reason']}")
        else:
            n += 1
            template = slot["heading_template"]
            heading = f"소제목 형식: ‘{template}’ ({slot['heading_len_band']})" if template else "소제목 없음"
            title, sid = slot["source_title"], slot["source_id"]
            source_note = f"배정 경험 ‘{title}’" if title else "배정 경험 없음"
            if sid and (not title or names[title] > 1):
                source_note = f"고른 자료 목록의 {source_order[sid]}번째 경험" + (f" ‘{title}’" if title else "")
            flow = slot["flow"]
            role, close, first = slot["target_role"], slot["closing_style"], slot["opening_cue"]
            if flow:
                steps = flow["steps"]
                if all(s["side"] == "company" for s in steps):
                    source_note = "회사 자료·공고에 있는 근거만"
                if any(step["strong"] for step in steps) and "한 줄" not in role:
                    role = flow["purpose"]
                if steps[0]["strong"] and not (n == 1 and opening) and "한 줄" not in role:
                    first = (steps[0].get("expression") or {}).get("move") or steps[0]["label"]
                if steps[-1]["strong"] and steps[-1]["role"] not in ("detail", "quote"):
                    close = (steps[-1].get("expression") or {}).get("move") or steps[-1]["label"]
            lines.append(
                f"{n}. (약 {slot['share_pct']}%, {slot['sentence_count']}문장, 호흡 {slot['beats']}) "
                f"{heading} · {source_note} · 역할: {role} · 도입: {first} · "
                f"끝맺음: {close}. {slot['reason']}".rstrip()
            )
            if slot.get("paragraph_note"):
                lines.append(f"  → 이 문단의 강조점은 받은 계획의 ‘내 글 {n}문단’ 요청을 우선한다. "
                             "같은 근거로 뒷받침할 수 없으면 실제로 확인된 범위까지만 쓴다.")
    lines.append("위 사전 확정 문단 계약은 참고 글의 원 문단 수보다 우선한다.")
    guide = reference_sequence.instruction(kept)
    if guide:
        lines.append(guide)
    return "\n".join(lines)


def analyze_cover_fit(db, target, output, linked, choice, opening="") -> dict:
    """확인된 사실, 문항, 참고 역할, 겉모양 순으로 문단별 작성 계약을 만든다."""
    dna, reading, question = _structure(db, choice, opening)
    title = question or output.get("title") or ""
    single = bool(_SINGLE.search(title) and not _PLURAL.search(title))
    plan = _empty_plan(single)
    qtypes = ai_guides.detect_question_types(title)
    asks_company = cover_prompt.asks_company(title, qtypes, target.get("company") or "")
    asks_future = "입사 후 계획" in qtypes or bool(_FUTURE.search(title))
    plan.update(asks_company=asks_company, asks_future=asks_future)
    plan["reference_question"] = question
    plan["dna"] = dna
    return _fit(target, output, linked, choice, opening, plan, reading, qtypes, {})


def _fit(target, output, linked, choice, opening, plan, reading, qtypes, emphasis):
    dna = plan["dna"]
    single, asks_company, asks_future = plan["single_case_question"], plan["asks_company"], plan["asks_future"]
    original = dna.get("paragraphs", [])
    if not original:
        return plan
    if emphasis:
        reading = [reference_intent.with_emphasis(seq, emphasis.get(shape["index"]))
                   for shape, seq in zip(original, reading)]
    # 본문 전체에서 '해결' 같은 낱말이 보이더라도 회사의 일만 설명한 문단은 사례로 세지 않는다.
    layout = []
    cases = 0
    case_slots = {}
    for shape, seq in zip(original, reading):
        steps = seq["steps"]
        if (shape["slot_kind"] == "case" and all(step["strong"] for step in steps)
                and not any(step["side"] == "experience" for step in steps)
                and any(step["side"] in ("company", "link") for step in steps)):
            shape = dict(shape, slot_kind="motive" if any(s["role"] == "motive" for s in steps)
                         else "company_bridge", slot_label=seq["purpose"])
        if shape["slot_kind"] == "case" and (not cases or not shape["slot_short"].endswith("(이어짐)")):
            cases += 1
        if shape["slot_kind"] == "case":
            case_slots[shape["index"]] = cases
        layout.append(shape)

    content = output.get("content") or {}
    experiences = _experience_cards(linked)
    lead = content.get("lead_source_id")
    lead = lead if isinstance(lead, str) and lead in experiences else ""
    saved_plan = _saved_plan(content, choice, experiences, lead)
    scene = saved_plan.get("scene_source_id") or ""
    records = {sid: _evidence(card) for sid, card in experiences.items()}
    usable = {sid: card for sid, card in experiences.items() if records[sid]["substantive"] or sid == lead}
    first = lead or (scene if scene in usable else "")
    positions = {sid: reference_intent.record_positions(card) for sid, card in usable.items()}
    sequences = {shape["index"]: seq for shape, seq in zip(layout, reading)}
    approved = _approved_rows(saved_plan, case_slots, sequences, usable, first, single)
    assignment = _place_cases(case_slots, sequences, usable, positions, first, approved, single)
    picked = _paragraph_positions(case_slots, sequences, assignment, positions, approved)
    representative_id = assignment.get(1) or first or next(iter(usable), "")
    representative = usable.get(representative_id, {})
    primary = records.get(representative_id, {})
    phases = sum(bool(primary.get(axis)) for axis in ("context", "decision", "action", "result", "insight"))
    independent = {case_slots[index] for index in picked if assignment[case_slots[index]] == representative_id}

    selected = content.get("selected_point_ids") or []
    points = [p for p in ai_points.points_for_cover(target, list(experiences.values())) if p["id"] in selected]
    brief, _ = ai_points._build_cover_company_brief(target, list(experiences.values()), points, qtypes,
                                                     company_facing=asks_company)
    has_points = bool(points or any(brief.get(k) for k in (
        "one_liner", "posting_mission", "must_haves", "nice_to_haves", "posting_excerpt", research_notes.FIELD)))
    answers = [(a["question"], a["answer"]) for a in (saved_plan.get("ask_answers") or []) if isinstance(a, dict)
               and _has_note(a.get("answer")) and isinstance(a.get("question"), str)]
    has_points = has_points or any(q.startswith("회사를 고른 근거 · ") for q, _ in answers)
    user_future = any(_future_note(q, answer) for q, answer in answers) or _future_note("", saved_plan.get("link"))
    # 회사 선택 이유만 묻는 문항도 실제 답변에서 계획을 근거로 썼다면 그 자리를 살린다.
    # 경험을 계획으로 추측하거나 이 이유만으로 확인 질문을 늘리지는 않는다.
    keep_future = asks_future or ("지원동기" in qtypes and user_future and any(
        step["role"] == "future" and step["strong"] for seq in reading for step in seq["steps"]))
    plan.update(has_company=has_points, has_future=user_future)
    # 원래 물음에 필요한 자리와 지금 쓸 수 있는 근거는 구별한다. 근거가 비면 같은 물음을 남긴다.
    need_company = bool(plan.get("reference_question") and asks_company and not has_points)
    need_future = bool(plan.get("reference_question") and asks_future and not user_future)

    kept_cases = set()
    learned_from = set()
    assigned = []
    current_story = (representative, primary)
    for original_slot, seq in zip(layout, reading):
        index, kind, role = (original_slot[key] for key in ("index", "slot_kind", "slot_label"))
        cue = original_slot["closing_cue"]
        action, target_role, reason = "fill", role, ""
        # 두 번째 경험 뒤의 회고나 결과도 그 경험에 붙인다. 첫 경험의 교훈을 다시 가져오지 않는다.
        source, facts = current_story
        close = _NEUTRAL_END
        learned = source.get("id") in learned_from

        case_index = case_slots.get(index, 0)
        if kind == "case":
            sid = assignment.get(case_index)
            same_card = sid == representative_id and (single or len(usable) == 1)
            split = same_card and (case_index in independent or (cases >= 2 and phases >= 2 and case_index <= phases))
            if not sid or not records[sid]["substantive"]:
                action, reason = "drop", "이 문단에 배정할 구체적인 경험 기록이 아직 없어요."
            elif same_card and case_index > 1 and not split:
                action = "drop" if single else "merge"
                reason = ("문항이 한 가지 경험을 물어 대표 경험에서 채울 수 있는 문단까지만 써요." if single
                          else "따로 펼칠 근거가 부족해 첫 사례 문단에 필요한 내용만 담아요.")

            if action == "fill":
                source, facts = usable[sid], records[sid]
                if case_index in kept_cases:
                    reason = "이 사례의 앞 문단에 배정된 같은 경험에서 이어 써요."
                elif same_card and cases > 1 and split:
                    target_role = seq["purpose"]
                    reason = "한 경험의 서로 다른 부분을 써요. 확인된 행동이나 변화만 담아요."
                current_story = source, facts
                kept_cases.add(case_index)
                learned = source.get("id") in learned_from
                close = _supported_close(cue, facts, learned=learned, asks_company=asks_company)
        elif kind == "future_close" and need_future:
            target_role, close = seq["purpose"], "직접 밝힌 입사 후 계획"
            reason = "입사 후 어떤 일을 하고 싶은지 직접 알려 주세요."
        elif kind in ("motive", "company_bridge") and need_company:
            target_role, close = seq["purpose"], "지원할 회사와 내 경험의 연결"
            reason = "공고나 회사 자료에서 관심을 둔 대목을 알려 주세요."
        elif kind == "future_close" or (kind == "company_bridge" and index == len(original)):
            target_role = close = _BRIDGE if asks_company else _EXPERIENCE_END
            if kind == "future_close" and user_future and keep_future:
                target_role, close = seq["purpose"], "사용자가 밝힌 앞으로의 방향"
                reason = "내가 밝힌 계획만 이 자리에 담아요."
            elif not asks_company or not has_points:
                action, reason = "replace", "경험에서 확인된 기준이나 변화로 마지막 문단을 닫아요."
            elif kind == "future_close":
                action = "replace"
                reason = "기록에서 확인한 역량을 공고 과제에 이어요."
                if asks_future:
                    reason += (" 사용자가 알려 준 계획만 덧붙여요." if user_future
                               else " 입사 후 계획은 사용자가 알려 준 내용으로 채워요.")
        elif kind in ("company_bridge", "motive") and (not asks_company or not has_points):
            action = "replace" if usable else "drop"
            target_role = "경험으로 확인된 직무 역량"
            reason = ("문항이 회사를 묻지 않아 경험의 역량 근거를 써요." if not asks_company
                      else "고른 기업 포인트가 없어 경험의 역량 근거를 써요.")
        elif kind == "reflection":
            if facts.get("insight") and (cue != "체득한 기준(L)으로 닫음" or not learned):
                close = _LEARNED if cue == "체득한 기준(L)으로 닫음" else cue
            elif facts.get("result"):
                action, target_role, close = "replace", "경험에서 확인한 결과 마무리", _RESULT
                reason = "이미 쓴 배움의 기준을 되풀이하지 않도록 확인한 결과로 닫아요." if learned else "경험 기록에서 확인한 결과로 닫아요."
            else:
                action = "replace" if usable else "drop"
                target_role, reason = "확인된 경험의 흐름 정리", "기록에 있는 경험을 짧게 정리해요."
        elif kind in ("hook", "body") and not usable and cases:
            action, reason = "drop", "이 문단에서 풀어낼 경험 기록이 아직 없어요."
        elif kind == "hook" and role == "핵심 메시지 압축 한 줄 훅":
            reason = "내 경험의 핵심을 담은 짧은 한 줄을 따옴표로 묶어 따로 둬요."
        elif kind == "body":
            close = _supported_close(cue, facts, learned=learned, asks_company=asks_company)

        has_paragraph = action in ("fill", "replace")
        if not has_paragraph or (action == "fill" and kind in ("motive", "company_bridge", "future_close")
                                 and not any(s["side"] == "experience" for s in seq["steps"])):
            source = {}
        if has_paragraph and close == _LEARNED:
            learned_from.add(source.get("id"))
        heading = _HEADINGS.get(original_slot["heading_style"], "소제목 없이 작성") if has_paragraph else ""
        source_title = " ".join((source.get("title") or "").split())
        assigned.append(source)
        plan["slots"].append({
            "sequence": seq, "flow": None,
            "shared_question": (seq.get("answer_task") or {}).get("task", ""),
            "move": (seq.get("answer_task") or {}).get("move", ""),
            "bridge": (seq.get("answer_task") or {}).get("bridge", ""),
            "index": index, "original_role": role, "action": action, "target_role": target_role if has_paragraph else "",
            "source_id": source.get("id", ""), "slot_kind": kind, "case_no": case_index,
            "source_title": source_title, "reason": reason, "closing_style": close if has_paragraph else "",
            "heading_hint": heading,
            **{key: original_slot[key] for key in (
                "share_pct", "sentence_count", "beats", "heading_template", "heading_len_band", "opening_cue"
            )},
        })
        if case_index:
            plan["slots"][-1]["_evidence_position"] = picked.get(index)
    slots = plan["slots"]
    kept = reference_sequence.adapt(
        slots, sources=assigned, company_ok=(asks_company and has_points) or need_company,
        job_ok=asks_company, future_ok=(keep_future and user_future) or need_future, opening=opening,
        field_labels=_LABELS,
    )
    # 사용자 요청의 번호를 실제 남은 문단에 대응시킨 뒤, 강조점이 달라진 경우만 한 번 다시 배정한다.
    if not emphasis and cover_revision.notes(saved_plan):
        revised = {kept[row["index"] - 1]["index"]: row["text"] for row in cover_revision.notes(saved_plan)
                   if row["index"] <= len(kept) and kept[row["index"] - 1]["slot_kind"] == "case"}
        revised = {n: note for n, note in revised.items()
                   if reference_intent.with_emphasis(sequences[n], note) is not sequences[n]}
        if revised:
            result = _fit(target, output, linked, choice, opening, dict(plan, slots=[]), reading, qtypes, revised)
            if ([s["index"] for s in result["slots"] if s.get("flow")] == [s["index"] for s in kept]):
                return result
    # 원본의 i번째 문단이 생략·병합되었더라도 사용자가 짚은 것은 본인 글의 n번째 문단이다.
    for row in cover_revision.notes(saved_plan):
        if row["index"] <= len(kept):
            kept[row["index"] - 1]["paragraph_note"] = row["text"]
    if saved_plan.get("correction"):
        plan["correction"] = saved_plan["correction"]
    for slot in slots:
        slot.pop("_evidence_position", None)
    reference_sequence.include_answers(kept, motive="지원동기" in qtypes, future=asks_future and user_future,
                                       same_question=bool(plan.get("reference_question")))
    for slot in kept:
        if slot["shared_question"]:
            slot["flow"]["purpose"] = slot["shared_question"]
    for slot in kept[:-1]:
        if slot["closing_style"] == _NEUTRAL_END:
            slot["closing_style"] = "다음 문단으로 자연스럽게 이어가기"
    omitted_or_replaced = sum(s["action"] in ("drop", "replace") for s in slots)
    lost_cases = cases - len(kept_cases)
    single_mismatch = single and cases >= 2 and lost_cases * 2 >= cases
    mismatch = omitted_or_replaced * 2 > len(slots) or single_mismatch
    if mismatch:
        status, summary = "mismatch", "문항과 경험에 맞추려면 참고 글의 짜임을 크게 바꿔야 해요."
    elif any(s["action"] != "fill" for s in slots):
        status, summary = "adapt", "문항과 경험에 맞춰 참고 글의 문단을 조정했어요."
    else:
        status, summary = "good", "참고 글의 문단 역할을 현재 문항과 경험에 적용할 수 있어요."
        if any((s["flow"].get("intent") or {}).get("transfer") for s in kept):
            summary = "문단의 질문은 그대로예요. 같은 질문에 답할 수 있는 경험을 확인해 주세요."
    if (need_company or need_future) and not mismatch:
        missing = " · ".join(name for name, needed in (("회사를 고른 근거", need_company),
                                                       ("입사 후 계획", need_future)) if needed)
        summary = f"합격 글의 질문을 유지했어요. {missing}에 쓸 내용을 확인해 주세요."
    swap_reason = ""
    if single_mismatch:
        swap_reason = "한 가지 경험을 묻고 있어 사례가 한 개인 참고 글이 더 잘 맞아요."
    elif mismatch:
        swap_reason = "현재 문항과 경험으로 채울 수 있는 문단이 더 많은 글을 골라 보세요."
    plan.update(status=status, summary=summary, original_slot_count=len(slots), adapted_slot_count=len(kept),
                original_case_count=cases, adapted_case_count=len(kept_cases),
                suggest_swap=mismatch, swap_reason=swap_reason)
    plan["contract_text"] = _contract(plan, opening, experiences, ask=not content.get("skip_clarification"))
    return plan
