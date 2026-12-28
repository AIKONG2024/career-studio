"""자소서 문항 하나를 부탁할 때 쓰는 재료를 한 번에 모은다.

부탁 글(ai_run/prompt), 받은 답 다듬기(ai_run/post), 견주기(ai_run/compare), 승인 창의 글자 수(outbound)가 모두 이 재료를 쓴다.
따로 모으면 승인 창에 보인 것과 실제로 나가는 것이 갈린다.
"""
import re
import types

from http_base import ApiError
import ai_guides
import ai_points
import ai_prompts
import ai_text
import charcount
import document_material
import cover_prompt
import cover_revision
import decisions
import dialogue
import number_check
import questions
import outbound
import private_material
import prose_bank
import proposals
import reference_choice
import reference_fit
import reference_plan
import reference_style
import reference_tone
import research_notes
import sentence_rewrite
import style_profile
import style_types
import writing_focus

TYPE_TAG = "고른 글의 유형 뼈대"


def _chosen(body: dict, content: dict, key: str):
    """이번 요청에 적힌 값이 먼저다. 없으면 서류에 저장된 값."""
    return body[key] if key in body else content.get(key)


def _ids(body: dict, content: dict, key: str) -> list:
    raw = body.get(key) if isinstance(body.get(key), list) else content.get(key) or []
    return list(dict.fromkeys(str(x) for x in raw if str(x).strip()))


_OLD_FORM = re.compile(r"참고\s*글|합격\s*글|레퍼런스|스타일|문단|소제목|도입|첫머리|끝맺음|문체|글의 유형|글\s*구성")
_CORRECTION = re.compile(
    r"정정|바로잡|잘못\s*(?:말|적|썼)|실제로는|아니(?:라|고|었)|말고|"
    r"(?:빼|지워|삭제해|제외해)\s*(?:줘|주세|달라)|(?:넣|쓰|언급하)지\s*말"
)
_OLD_FORM_LOCATION = re.compile(
    r"^(?:(?:첫째?|[두세네]\s*번\s*째|둘째|셋째|넷째|마지막|이전|제?\s*\d+(?:\s*번\s*째)?)\s*문단|"
    r"도입부?|소제목|첫머리|끝맺음)(?:에서(?:는|도)?|에(?:는|도)?|의|은|는|:)\s*(?:(?:적힌|적은|쓴|나오는|나온)\s+)?"
)


def _reference_history(history, matched, saved):
    """새 참고 글로 쓸 때는 사용자 사실과 정정만 이어서 읽는다."""
    same = {id(row) for row in matched}
    kept = []
    for row in history:
        if row.get("role") != "user":
            continue
        text = row["text"].replace(saved, "") if saved else row["text"]
        sentences = re.split(r"(?<=[.!?。])\s+|\n+", text)
        sentences = [_OLD_FORM_LOCATION.sub("", line.strip()) if _CORRECTION.search(line) else line for line in sentences]
        lines = [line for line in sentences if line.strip() and not _OLD_FORM.search(line)
                 and (id(row) in same or _CORRECTION.search(line))]
        if lines:
            kept.extend(dialogue.comparison_history([dict(row, text="\n".join(lines))]))
    return kept


def collect(db, body: dict, items, target: dict, output: dict, history: list = (), message: str = "", taste: dict = None) -> types.SimpleNamespace:
    """재료 모음. items(outbound.RequestMaterials) 에 무엇을 몇 자 쓰는지 적고, 사용자가 뺀 것은 여기서 빠진다.

    taste 는 이미 만든 문체 취향이다.
    """
    content = output.get("content") or {}
    if "paragraph_notes_by_ref" in content:
        # 다른 글에만 해당하는 보관 요청은 재료 구성·분량 측정·교열에 쓰지 않는다.
        content = dict(content)
        del content["paragraph_notes_by_ref"]
        output = dict(output, content=content)
    plan_mode = bool(body.get("plan_mode"))
    fast_track = bool(body.get("fast_track"))
    note = None if plan_mode else cover_prompt.source_note  # 계획은 장면이 든 경험의 번호를 답해야 해서 JSON 으로 보낸다
    cited = _ids(body, content, "cited_source_ids")
    wants_credentials = bool(_chosen(body, content, "include_credentials"))
    raw_credentials = db.list_sources("credential")[:12] if wants_credentials else []
    raw_linked = [s for s in (db.get_source(sid) for sid in cited) if s]
    privacy = items.privacy = private_material.Scope(db, target, output, ids=cited + [s["id"] for s in raw_credentials],
                                                    sources=raw_linked + raw_credentials)
    linked = items.cards("source", [document_material.card(s) for s in raw_linked], note=note)
    credentials = items.cards("credential", [document_material.card(s) for s in raw_credentials], "이력 · 자격", note=note)
    title = output.get("title") or ""
    reference = "" if getattr(items, "cover_comparison_baseline", False) else content.get("reference_pick")
    ab_mode = bool(body.get("ab_mode"))
    saved = (content.get("text") or "").strip()
    write_new = bool(body.get("write_new")) or ab_mode
    picked = bool(sentence_rewrite.requested(body))
    answer_only = getattr(items, "answer_only", False)
    # 문항에 따른 재료 선별도 같은 편을 기준으로 한다. 문장 교정·상담·승인 범위 계산은 제외한다.
    selected_question = ""
    use_reference = reference and not items.scope_totals and not answer_only and not picked and "reference_flow" not in items.excluded
    # 본문이 비어 있어도 미수락 초안을 다듬는 대화에서는 참고 문서를 다시 읽지 않는다.
    editing_card = (use_reference and not (saved or plan_mode or write_new or cover_prompt.asks_new(message))
                    and _pending(db, target, output, getattr(items, "focus_mark", "")) is not None)
    saved_target = target
    reference_scope = ()
    if reference:
        # 같은 공고·선택·자료의 지문은 새 초안과 짧은 편집에서 같아야 한다.
        # 두 요청은 서로 다른 문항으로 회사 요약을 선별할 수 있으므로 요약 문자열은 비교하지 않는다.
        reference_scope = (proposals.posting_mark(target), target.get("intel") or {},
                           research_notes.excerpt(target, research_notes.COVER_CHARS),
                           sorted(key for key in items.excluded if key == "posting_text" or key.startswith("point:")))
    if (use_reference and (plan_mode or write_new or (not editing_card and cover_prompt.wants_new(saved, message))
            or (history and history[-1].get("reference_question") and cover_prompt.answers_reference_question(message)))):
        selected_question = reference_choice.writing_question(db, reference)
    topic = selected_question or title
    qtypes = ai_guides.detect_question_types(message if ai_guides.is_blank_cover_title(topic) else topic)
    company_facing = bool(topic.strip()) and cover_prompt.asks_company(topic, qtypes, target.get("company") or "")
    target = privacy.company_strategy(target, items)
    chosen = _ids(body, content, "selected_point_ids")
    show_notes = company_facing or ai_guides.point_relevance(qtypes) or (
        "user_notes" in chosen and "point:user_notes" not in items.excluded)
    if show_notes:
        target = research_notes.for_request(target, items, research_notes.COVER_CHARS, json_value=plan_mode)
    else:
        target = dict(target, **{research_notes.FIELD: ""})
    known = {p["id"]: p for p in ai_points.points_for_cover(target, linked + credentials)}
    points = []
    for pid in chosen:
        if pid in known:
            point = known[pid]
            if pid == "user_notes":
                # 메모를 빼고 넣는 칸은 회사 브리프 본문에 하나만 둔다.
                if "point:user_notes" not in items.excluded:
                    points.append(dict(point, detail=""))
                continue
            if items.take("point:" + pid, "기업 포인트 · " + point["title"], point,
                          chars=None if plan_mode else len(cover_prompt.point_note(point)),
                          withheld=privacy.find(point, related=True)):
                points.append(point)
    target = items.posting(target, 1800, as_text=not plan_mode)
    # 공고 요건은 기본 회사 소개에도 들어가므로 뺀 요건은 거기서도 뺀다
    target = outbound.filter_cover_intel(target, items.applied_exclusions())

    plan = _chosen(body, content, "cover_plan")
    plan = plan if decisions.has_saved_plan(plan) else None
    shown_ids = {s["id"] for s in linked}
    if plan and (content.get("plan_needs_review") or (not plan.get("scene_source_id")
                 and any(sid not in shown_ids for sid in _ids({}, content, "cited_source_ids")))):
        items.note("문항이나 경험이 바뀌어 이전 계획과 답은 보내지 않아요. 저장한 계획을 확인해 주세요.")
        plan = None
    if (plan and content.get("reference_pick") and "reference_flow" not in items.excluded
            and content.get("reference_pick") != content.get("plan_reference")
            and not getattr(items, "cover_comparison_baseline", False)):
        items.note("고른 글과 함께 확인하지 않은 계획과 답은 보내지 않아요. ‘구성 확인하기’에서 다시 확인해 주세요.")
        plan = None
    if plan and plan.get("scene_source_id") and plan["scene_source_id"] not in shown_ids:
        items.note("계획에 쓰인 경험이 이번 자료에 없어 계획도 보내지 않아요.")
        plan = None
    if (plan and plan.get("scene_source_id") and content.get("lead_source_id")
            and plan["scene_source_id"] != content["lead_source_id"]):
        items.note("대표 경험을 바꿔서 이전 경험으로 짠 계획은 이번에 보내지 않아요. 저장한 계획은 그대로예요.")
        plan = None
    if not plan and plan_mode and isinstance(body.get("cover_plan"), dict):
        # 아직 받지 않은 구성에 사용자가 새로 단 답은 살린다. 예전 주장이나 다른 글의 답은 보내지 않는다.
        prior = decisions.partition_plan_questions(content.get("cover_plan") or {})[0]
        entered = decisions.partition_plan_questions(body["cover_plan"])[0]
        new_answers = [row for row in entered if row not in prior]
        if new_answers:
            plan = {"ask_answers": new_answers}
    plan_block = decisions.format_plan_prompt(plan) if plan else ""
    plan_blocked = privacy.find(plan_block, related=True) if "cover_plan" not in items.excluded else set()
    plan = plan if plan_block and not plan_blocked and "cover_plan" not in items.excluded else None

    direction_output = privacy.writing_direction(output, items)
    if plan and plan.get("claim"):
        # 확인한 주장이 있으면 작성 초기에 고른 한 줄을 중복 지시로 쓰지 않는다.
        direction_output = dict(direction_output, content=dict(direction_output.get("content") or {}, focus_line=""))
    direction = writing_focus.guidance(target, direction_output, linked, items)
    company_brief, _ = ai_points._build_cover_company_brief(target, linked, points, qtypes, company_facing=company_facing)
    prompt_output = charcount.for_prompt(output)
    directional = direction or {"application_level", "writing_focus"} & items.excluded
    plan_withheld = "cover_plan" in items.excluded or (
        not plan and decisions.has_saved_plan(content.get("cover_plan"))
        and not getattr(items, "cover_comparison_baseline", False))
    # 같은 근거로 계획을 고칠 때 사용자가 바로잡은 말은 잇고, 예전 AI 답과 초안은 계획 범위까지 대조한다.
    career_pivot = None
    if not plan_mode:
        pivot = ai_guides.career_pivot_for(target, db.get_settings().get("career_pivot"))
        if pivot:
            career_pivot = items.take("career_pivot", "직무 전환 설정 · 현재 직무와 지원 직무", pivot,
                                      chars=len(ai_guides.career_pivot_block(pivot)), withheld=privacy.find(pivot, related=True))
    base_stamp = dialogue.token(output["id"], title, prompt_output.get("limit_chars"), prompt_output.get("count_rule"),
                                reference_scope or company_brief, linked, credentials, points, direction, career_pivot)
    # 한 편을 고른 문항에서는 이전 글로 만든 대화·초안을 지금 글의 초안으로 되살리지 않는다.
    if reference:
        base_stamp = dialogue.token(base_stamp, reference, "reference_flow" in items.excluded, content.get("reference_opening") or "")
    plan_stamp = dialogue.token(plan_block if plan else "", plan_withheld, plan_mode)
    stamp = "cover2:%s:%s" % (base_stamp, plan_stamp)
    prior_stamps = ()
    if not (reference or plan_withheld or career_pivot or items.applied_exclusions()):
        # 이전 판에는 어떤 계획을 읽었는지 표시가 없다. 사용자가 적은 말에만 호환 경로를 둔다.
        prior_stamp = dialogue.token("cover", output["id"], title, target.get("posting_text") or "",
                                     target.get("company"), target.get("role"), linked, credentials, points)
        prior_stamps = (dialogue.token(prior_stamp, direction),) if directional else ("", prior_stamp)
    matched = dialogue.cover_matching(history, stamp, carry_user=not plan_withheld, prior_stamps=prior_stamps)
    question_mark = ""
    answering_reference = False
    if (reference and plan and linked and not items.scope_totals and not answer_only and not picked
            and not (plan_mode or ab_mode or body.get("compare_mode")) and "reference_flow" not in items.excluded):
        # 자료·계획뿐 아니라 확인을 기다리는 동안 바뀔 수 있는 저장 본문과 첫머리 선택도 대조한다.
        question_mark = dialogue.token("reference-question", stamp, getattr(items, "focus_mark", ""), saved)
        if not write_new and len(history) >= 2 and cover_prompt.answers_reference_question(message):
            request, question = history[-2:]
            answering_reference = (
                request["role"] == "user" and question["role"] == "assistant"
                and question.get("reference_question") == question_mark
                and all(row.get("context_token") == stamp and "history:" + str(row.get("id")) not in items.excluded
                        for row in (request, question))
                and not privacy.find(question["text"], related=True)
            )
    waiting_changes = []
    waiting = "" if write_new or answering_reference or plan_mode or picked else waiting_draft(
        db, saved_target, output, message, stamp, getattr(items, "focus_mark", ""), changes=waiting_changes)
    if waiting and cover_prompt.wants_new(waiting, message):
        waiting = ""
    if editing_card and not waiting and not answering_reference:
        raise ApiError(409, "pending_draft_changed", "초안을 만든 뒤 재료나 문항이 바뀌었어요. 지금 쓸 내용을 확인해 주세요.")
    waiting_blocked = privacy.find(waiting, related=True) if waiting and "waiting_draft" not in items.excluded else set()
    waiting = waiting and items.take("waiting_draft", "아직 받지 않은 AI 초안", waiting,
                                     chars=len(ai_text._escape_prompt_text(waiting)), empty="", withheld=waiting_blocked)
    fresh = not waiting and not picked and (write_new or answering_reference or cover_prompt.wants_new(saved, message))
    shaping = fresh or plan_mode  # 글의 유형은 짜임을 정하는 안내라 고치는 부탁에는 붙이지 않는다
    following = bool(reference and shaping and "reference_flow" not in items.excluded and not answer_only
                     and not items.scope_totals)
    if following:
        matched = _reference_history(history, matched, saved)
        if answering_reference:
            matched.append(history[-1])
            items.note("직전 확인에 대한 답으로 고른 합격 글과 내 경험을 이어서 새 초안을 작성해요. 저장한 글과 이전 초안은 보내지 않아요.")
        if plan:
            plan_block = decisions.format_plan_prompt(plan, following_reference=bool(reference and shaping))
    history = items.history(history, stamp=stamp, matched=matched)
    prompt_plan = plan
    # 계획에 대한 답(모름 포함)이나 직전 확인에 대한 답은 한 번으로 끝낸다.
    # 물음이 남아 있는데도 초안 작성을 택한 경우에는 그 부분을 비워 두고 쓴다.
    finished_questions = bool(answering_reference or decisions.plan_question_done(plan)
                              or (not plan_mode and plan and plan.get("ask_me")))
    if following:
        # 지원서와 승인 지문에는 원래 문항을 보존한다. AI가 답해야 할 질문은 여기에 한 번만 결정한다.
        title = selected_question or reference_choice.writing_question(db, reference)
        items.reference_question = title
        units = prompt_output.get("count_rule") or "공백 포함"
        prompt_output = dict(prompt_output, title=title,
                             application_minimum=questions.read_minimum(output.get("title") or "", "바이트" if "바이트" in units else units))
        items.note("합격 글에 실린 문항으로 구성과 초안을 제안해요. 지원서의 문항과 원고는 바뀌지 않아요.")
    elif selected_question:
        qtypes = ai_guides.detect_question_types(message if ai_guides.is_blank_cover_title(title) else title)
        company_facing = bool(title.strip()) and cover_prompt.asks_company(title, qtypes, target.get("company") or "")
        company_brief, _ = ai_points._build_cover_company_brief(target, linked, points, qtypes, company_facing=company_facing)
    safe_title = privacy.without(title)
    if following and safe_title != title:
        raise ApiError(409, "reference_question_private", "고른 글의 문항에 공개를 제한한 내용이 있어요. 다른 글을 골라 주세요.")
    saved_blocked = set() if waiting or plan_mode or (fresh and following) else privacy.find(saved)
    if saved_blocked or safe_title != title:
        view = dict(prompt_output.get("content") or {})
        if saved_blocked:
            view["text"] = "" if fresh else privacy.without(saved)
            items.note("저장 자소서 본문의 공개 제한 또는 확인 전 수치는 이번 요청에 보내지 않아요.")
        prompt_output = dict(prompt_output, title=safe_title, content=view)
    # 한 편을 골랐을 때는 평균값이나 이전 유형이 두 번째 작법으로 끼어들지 않는다.
    # 대화창에서 새로 쓰기를 부탁하거나 질문에 답해 첫 초안을 받을 때도 선택한 참고 글의 원문·골격을 그대로 전달한다.
    flow = ""
    fit_contract = ""
    reference_dna = {}
    reference_slots = []
    reference_single = False
    # 짧은 후속 고침도 새 초안과 같은 문단 요청만 받는다. 합격 글 원문은 새 글에서만 보낸다.
    tone_edit = (reference and not (shaping or answer_only or picked or items.scope_totals)
                 and cover_prompt.asks_reference_tone(message))
    if reference and ((shaping and not answer_only) or tone_edit or cover_revision.notes(plan)):
        opening = content.get("reference_opening") or ""
        original = fresh and not plan_mode
        if not items.scope_totals and "reference_flow" not in items.excluded:
            # 제외한 자료가 문단 지시나 전개 검사로 우회해 되살아나지 않도록 실제 보낼 범위만 쓴다.
            fit_content = {"lead_source_id": content.get("lead_source_id"),
                           "skip_clarification": finished_questions or fast_track,
                           "selected_point_ids": [p["id"] for p in points],
                           "cover_plan": reference_plan.for_fit(content, linked, plan) if plan_block else None}
            fit = reference_fit.analyze_cover_fit(db, target, {"title": safe_title, "content": fit_content},
                                                  linked, reference, opening)
            reference_slots = fit.get("slots") or []
            reference_single = bool(fit.get("single_case_question"))
            fit_contract = (fit.get("contract_text") or "") if shaping and not answer_only else ""
            reference_dna = fit.get("dna") or {}
            if type(fit.get("adapted_case_count")) is int:
                reference_dna = dict(reference_dna, adapted_case_count=fit["adapted_case_count"])
            if notes := cover_revision.notes(plan):
                count = fit.get("adapted_slot_count")
                if type(count) is int and any(row["index"] > count for row in notes):
                    # 보류한 요청은 화면과 저장된 계획에만 남기고 이번 초안의 지시에서 뺀다.
                    prompt_plan = dict(plan, paragraph_notes=[row for row in notes if row["index"] <= count])
                    plan_block = decisions.format_plan_prompt(prompt_plan, following_reference=following)
                    items.note("현재 구성에 없는 문단의 요청은 이번에 보내지 않아요.")
    plan_block = items.take("cover_plan", "받은 계획과 내 답", plan_block, chars=len(plan_block), empty="",
                            withheld=plan_blocked)
    if tone_edit:
        label = "고른 합격 글의 문장별 말투(원문 제외)"
        if "reference_flow" in items.excluded:
            items.take("reference_flow", label, True, chars=0)
        elif guide := reference_tone.edit_guide(reference_slots):
            flow = items.take("reference_flow", label, guide, chars=len(guide), empty="")
        else:
            items.note("고른 글에서 문장 말투를 뚜렷하게 읽지 못했어요.")
    if reference and shaping and not answer_only:
        flow = reference_choice.block(db, reference, items, opening, original=original, fit_contract=fit_contract)
        if flow and original and not reference_dna:
            profile = getattr(reference_style, "structure_profile", None)
            if profile is not None:
                reference_dna = profile(items.reference_answer, opening=opening)
    decision_id = "" if reference else str(_chosen(body, content, "decision_type_id") or "").strip()
    decision_block = decisions.format_decision_type_prompt(
        decision_id, qtype_hint=(qtypes or [""])[0], include_avoid=plan_mode) if decision_id and shaping else ""
    items.take("decision_type", "고른 글의 유형과 까닭", decision_block, optional=False, chars=len(decision_block))
    subtitle = bool(_chosen(body, content, "subtitle")) and not picked  # 고른 문장만 고칠 때는 글의 머리를 건드리지 않는다
    taste_block = ""
    if not (plan_mode or reference):
        taste = taste or style_profile.build_personal_style_profile(db)
        taste_block = style_profile.taste_block(db, taste, output.get("id") or "", subtitle)
    taste_block = items.take("style_profile", "내 문체 취향 요약", taste_block, optional=False,
                            chars=len(taste_block), empty="", withheld=privacy.find(taste_block, related=True))
    style_id = "" if reference else str(_chosen(body, content, "style_type_id") or "").strip()
    style = style_types.get_style_type(db, style_id) if style_id and not plan_mode else None
    blueprint = style_types.build_blueprint(db, style_id) if style and shaping else None
    if blueprint and privacy.find(blueprint.get("instructions"), related=True):
        items.note("글 유형 안내는 공개 범위나 수치 확인이 필요해 이번에 보내지 않아요.")
        blueprint = None
    appeal = ai_guides.normalize_appeal_level(_chosen(body, content, "appeal_level"))
    seed = "%s|%s|%s" % (output.get("id"), message, (history[-1].get("text") if history else ""))
    # 대조 창에서 같은 판인지 확인할 때만 쓴다. 전송문에는 싣지 않는다.
    sent_ids = {s["id"] for s in linked}
    return types.SimpleNamespace(
        source_versions={s["id"]: s.get("updated_at") for s in raw_linked if s["id"] in sent_ids},
        direction=direction, target=target, output=output, prompt_output=prompt_output, linked=linked, credentials=credentials, points=points,
        qtypes=qtypes, appeal=appeal, taste_block=taste_block, decision_id=decision_id, decision_block=decision_block, plan=plan,
        plan_block=plan_block, prompt_plan=prompt_plan, style_id=style_id, blueprint=blueprint, ab_mode=ab_mode, fresh=fresh, picked=picked, subtitle=subtitle, seed=seed,
        reference_flow=flow, reference_dna=reference_dna, reference_slots=reference_slots if flow else [],
        reference_single=reference_single,
        answering_reference=answering_reference, finished_questions=finished_questions,
        question_mark=question_mark if flow and fresh and not (finished_questions or fast_track) and (
            write_new or answering_reference or cover_prompt.asks_new(message)) else "",
        fit_contract=fit_contract, scale=None if plan_mode or flow else prose_bank.load(db),
        message=message, history=list(history), career_pivot=career_pivot,
        base=waiting or saved, saved=saved, waiting=waiting, limit=int(output.get("limit_chars") or 0), count_rule=output.get("count_rule") or "",
        waiting_changes=waiting_changes if waiting else [],
        plan_mode=plan_mode, fast_track=fast_track, company_brief=company_brief, privacy=privacy, saved_blocked=saved_blocked,
        plan_blocked=plan_blocked, waiting_blocked=waiting_blocked,
    )


def _pending(db, target, output, focus_mark):
    chat = db.get_chat("target:%s:%s" % (target.get("id"), output.get("id")))
    latest = proposals.pending_cover_draft(chat, output)
    if not latest:
        return None
    ref = latest[1].get("target_ref") or {}
    if focus_mark and focus_mark != ref.get("focus_mark"):
        return None
    if ref.get("posting_mark") and ref["posting_mark"] != proposals.posting_mark(target):
        return None
    return latest


def waiting_draft(db, target: dict, output: dict, message: str, stamp: str, focus_mark="", *, changes=None) -> str:
    """화면에 떠 있는, 아직 받지도 버리지도 않은 초안. '더 짧게' 같은 다음 부탁은 이 글을 두고 하는 말이다.

    그 뒤에 사용자가 자기 글을 고쳤거나 자기 글을 가리켜 말했으면 빈 글이다.
    """
    content = output.get("content") or {}
    if (content.get("text") or "").strip() and cover_prompt.about_my_text(message):
        return ""
    latest = _pending(db, target, output, focus_mark)
    if not latest:
        return ""
    message_row, patch = latest
    if stamp != message_row.get("context_token"):
        return ""
    data = patch.get("data") or {}
    if (changes is not None and (patch.get("target_ref") or {}).get("revision_schema") == 1
            and isinstance(data.get("plan_changes"), list)):
        changes.extend(data["plan_changes"])
    return str(data.get("text") or "").strip()


def draft_prompt(ctx, *, answer_only=False) -> str:
    """초안이나 고침을 부탁하는 글."""
    checks = ""
    if (ctx.decision_block or ctx.plan_block) and not ctx.ab_mode and not answer_only and not getattr(ctx, "reference_flow", ""):
        checks = decisions.format_checks_instruction(company=cover_prompt.asks_company(
            ctx.output.get("title") or "", ctx.qtypes, ctx.target.get("company") or ""))
    type_block = ""
    if ctx.blueprint and ctx.blueprint.get("instructions"):
        type_block = "<%s>\n%s\n</%s>" % (TYPE_TAG, ai_text._escape_prompt_text(ctx.blueprint["instructions"].strip()), TYPE_TAG)
    return cover_prompt.build(
        ctx.target, ctx.prompt_output, ctx.linked, ctx.credentials, ctx.history, ctx.message, points=ctx.points, appeal=ctx.appeal,
        fresh=ctx.fresh, taste_block=ctx.taste_block, type_block=type_block, reference_flow=getattr(ctx, "reference_flow", ""),
        reference_dna=getattr(ctx, "reference_dna", None), decision_block=ctx.decision_block, plan_block=ctx.plan_block, direction=getattr(ctx, "direction", ""),
        checks_block=checks, numbers_block=ai_prompts.format_source_numbers_section(ctx.linked), ab_mode=ctx.ab_mode, career_pivot=ctx.career_pivot,
        waiting=ctx.waiting, picked=ctx.picked, subtitle=ctx.subtitle, answer_only=answer_only,
        fast_track=getattr(ctx, "fast_track", False), answering_reference=getattr(ctx, "answering_reference", False),
        finished_questions=getattr(ctx, "finished_questions", False))


def plan_prompt(ctx) -> str:
    """쓰기 전의 계획을 부탁하는 글."""
    output = dict(ctx.output, title=ctx.prompt_output.get("title") or "")
    return decisions.build_plan_prompt(
        ctx.target, output, ctx.linked, ctx.credentials, ctx.points, ctx.history, ctx.message,
        decision_type_id=ctx.decision_id, current_plan=getattr(ctx, "prompt_plan", ctx.plan),
        direction="\n".join(filter(None, [getattr(ctx, "direction", ""), getattr(ctx, "reference_flow", "")])),
        fit_contract=getattr(ctx, "fit_contract", ""),
        evidence_slots=getattr(ctx, "reference_slots", None))


def materials(ctx) -> str:
    """교열할 때 견줄 확인 자료와 대화. 기업조사 메모는 글의 방향을 잡을 때 읽는다."""
    said = [m["text"] for m in ctx.history if m.get("role") == "user"] + [ctx.message]
    following = bool(getattr(ctx, "reference_flow", ""))
    parts = [
        ("문단별 기준 질문: " + " / ".join(s["shared_question"] for s in getattr(ctx, "reference_slots", ())
                                       if s.get("shared_question") and s.get("flow"))
         if following else "문항: " + ai_text._escape_prompt_text(ctx.output.get("title") or "")),
        "\n\n".join(cover_prompt.source_note(s) for s in ctx.linked + ctx.credentials),
        ai_prompts.format_source_numbers_section(ctx.linked),
        cover_prompt.brief_note(dict(ctx.target, **{research_notes.FIELD: ""}), ctx.linked, ctx.points, ctx.qtypes),
        "\n".join(cover_prompt.point_note(p) for p in ctx.points if p.get("id") != "user_notes"),
        decisions.format_plan_prompt(getattr(ctx, "prompt_plan", ctx.plan)) if following else ctx.plan_block,
        getattr(ctx, "direction", ""),
        ai_guides.career_pivot_block(ctx.career_pivot),
        "예전 글: " + ai_text._escape_prompt_text(ctx.base) if ctx.base and not following else "",
        "사용자가 한 말: " + ai_text._escape_prompt_text(" / ".join(said)),
    ]
    return "\n".join(p for p in parts if p.strip())


def number_basis(ctx):
    """검사 기준은 실제로 보낸 카드와 기업 정보다. 대화 속 질문이나 AI 초안을 증빙으로 삼지 않는다."""
    per_card = [(card.get("id"), number_check.extract_source_texts(card) if ctx.plan_mode
                 else [cover_prompt.source_note(card)]) for card in ctx.linked + ctx.credentials]
    cards = [text for _, texts in per_card for text in texts]
    points = [p for p in ctx.points if p.get("id") != "user_notes"]
    if ctx.plan_mode:
        company = number_check.cover_company_texts(
            {k: v for k, v in ctx.company_brief.items() if k != research_notes.FIELD}, points)
    else:
        company = [cover_prompt.brief_note(dict(ctx.target, **{research_notes.FIELD: ""}),
                                           ctx.linked, ctx.points, ctx.qtypes),
                   *(cover_prompt.point_note(point) for point in points)]
    recorded_cards = ctx.linked + ctx.credentials if ctx.plan_mode else ctx.linked
    confirmed = [row["value"] for card in recorded_cards for row in card.get("numbers") or []]
    return number_check.capture_cover_basis(cards + confirmed, company, confirmed, per_card=per_card)
