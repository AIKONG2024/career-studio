"""받은 답 다듬기: 깨진 답 판정 · 문장 다시 쓰기 · 초안의 문장 다듬기 · 제안에 견줄 값 채우기."""
import ai as v3_ai
import ai_cards
import ai_reply_guard as v3_reply_guard
import card_split
import cover_request
import company_chat
import dialogue
import document_material
import resume_request
import reply_shapes
from db_common import default_blocks
import decisions as v3_decisions
import outbound as v3_outbound
import private_material
import record_flow
import reference_plan
import sentence_rewrite as v3_sentence_rewrite
import style_types as v3_style_types
from ai_run import polish, reference_revision


SOURCE_SUGGESTIONS = "v3-source-suggestions"


def _requested_kind(job):
    if job.mode == "source_chat":
        return card_split.REPLY_KIND if job.body.get("split_mode") else "v3-source-card"
    if job.mode == "target_intel":
        return "v3-target-intel"
    if job.is_cover_write:
        for flag, kind in (("plan_mode", "v3-cover-plan"), ("ab_mode", "v3-cover-ab"),
                           ("rewrite_sentences", "v3-sentence-rewrite")):
            if job.body.get(flag):
                return kind
        return "v3-cover-draft"
    return ""  # 서류는 발송 시점의 서류와 근거를 아래에서 따로 대조한다.


def _requested_only(job, patches, raw):
    """이번에 부탁한 모양만 카드로 넘긴다. 답변만 온 경우에는 질문을 그대로 보여 준다."""
    kind = _requested_kind(job)
    if not kind or not patches:
        return patches
    allowed = {kind, "v3-broken-patch", "v3-incomplete-reply"}
    if kind == "v3-source-card":
        allowed.add(SOURCE_SUGGESTIONS)
    kept = [p for p in patches if p.get("kind") in allowed]
    if not kept:
        return [{"kind": "v3-broken-patch", "data": {
            "message": "부탁한 것과 다른 종류의 초안이 와서 반영하지 않았어요.",
            "retry_message": job.user_msg, "raw_text": raw}}]
    if kind == "v3-cover-plan":
        # 한 응답에서 구성과 확인 질문을 여러 카드로 쪼개 보내도 작성실에는 구성 하나만 남긴다.
        # 먼저 내용이 있는 마지막 구성을 고르고, 전부 물음뿐이면 첫 물음만 허용한다.
        plans = [p for p in kept if p["kind"] == kind]
        if len(plans) > 1:
            chosen = next((p for p in reversed(plans) if any(
                p["data"].get(k) for k in ("claim", "scene", "link", "leave_out"))), plans[0])
            kept = [p for p in kept if p["kind"] != kind or p is chosen]
    for p in kept:
        if p["kind"] == kind:
            # 확인 표시, 문장 교체 위치, 비교 방식과 같은 값은 사용자가 고르거나 서버가 정한다.
            p["data"] = {k: v for k, v in p["data"].items() if k in reply_shapes.SHAPES[kind]}
    return kept


def _checked_intel(data, titles):
    intel = ai_cards.sanitize_intel_obj(data, titles)
    strategy = intel.get("strategy") or {}
    if "recommended_source_ids" in strategy:
        strategy["recommended_source_ids"] = [sid for sid in strategy["recommended_source_ids"] or [] if sid in titles]
    posting = intel.get("posting_breakdown") or {}
    for key in ("must_haves", "nice_to_haves"):
        for req in posting.get(key) or []:
            if req.get("source_id") not in titles:
                req.pop("source_id", None)
                if req.get("match") == "충족":
                    req["match"] = "보강필요"
                for field in ("evidence", "evidence_quote"):
                    req.pop(field, None)
    return intel


def _has_analysis(data):
    company = data.get("company_summary") or {}
    posting = data.get("posting_breakdown") or {}
    strategy = data.get("strategy") or {}
    def filled(value):
        if isinstance(value, dict):
            return any(filled(v) for v in value.values())
        if isinstance(value, list):
            return any(filled(v) for v in value)
        return isinstance(value, str) and bool(value.strip())
    return (any(filled(company.get(k)) for k in ("name", "one_liner", "industry", "official_terms", "strategic_focus",
                                                 "financial_series", "recent_disclosures"))
            or any(filled(posting.get(k)) for k in ("mission", "deadline", "must_haves", "nice_to_haves"))
            or any(filled(strategy.get(k)) for k in ("one_sentence", "attack_points", "interview_questions", "watch_outs"))
            or filled(data.get("role_must_knows")))


def run(job, reply):
    """(보일 글, 제안 목록). 중단돼 이미 끝냈으면 None."""
    db, mode, body = job.db, job.mode, job.body
    clean_text, patches = ai_cards.parse_v3_patches(reply.done_text)
    if getattr(job, "answer_only", False):
        answer = v3_reply_guard.answer_text(clean_text)
        answer = ai_cards.sanitize_source_ids_in_text(answer, getattr(job, "source_titles", {}) or {})
        if not answer:
            return "AI가 초안 형식으로만 답했어요. 요청하신 대로 초안 카드는 남기지 않았어요.", []
        if patches:
            answer += "\n\n요청하신 대로 답변만 남기고 AI가 덧붙인 초안 카드는 뺐어요."
        return answer, []
    if mode == "target_intel" and body.get("consult") is True:
        clean_text, job.citations = company_chat.checked_answer(clean_text, job.consult_material or {})
        return clean_text, []
    clean_text, patches = v3_reply_guard.inspect_broken_patches(
        mode, reply.done_text, clean_text, patches, job.user_msg, plan_mode=bool(body.get("plan_mode"))
    )
    patches = _requested_only(job, patches, reply.done_text)
    titles = getattr(job, "source_titles", {})
    clean_text = ai_cards.sanitize_source_ids_in_text(clean_text, titles)
    if (mode == "write" and not patches and not body.get("plan_mode")
            and not body.get("rewrite_sentences") and dialogue.asking_for_draft(job.user_msg)
            and v3_reply_guard.looks_like_plain_draft(clean_text)):
        # 곁말과 초안을 안전하게 분리할 수 없으므로 사용자가 다시 요청할 수 있게 원문만 보관한다.
        return "", [{"kind": "v3-broken-patch", "data": {
            "message": "AI가 초안을 대화로만 보내서 바로 받을 수 없어요.",
            "reason": "plain_draft", "raw_text": clean_text, "retry_message": job.user_msg}}]
    if mode == "source_chat" and body.get("split_mode"):
        return card_split.to_drafts(job.split_source, clean_text, patches)
    if mode == "source_chat":
        guidance = [item for patch in patches if patch["kind"] == SOURCE_SUGGESTIONS
                    for item in patch["data"].get("items") or []]
        patches = [patch for patch in patches if patch["kind"] != SOURCE_SUGGESTIONS]
        suggestions = card_split.clean_suggestions(ai_cards.sanitize_intel_obj(guidance, titles))
        if suggestions:
            patches.append({"kind": SOURCE_SUGGESTIONS, "data": {"items": suggestions}})
        # 원문과 지어낸 답변 선택지는 제안에 담지 않는다. 미리 보인 것과 실제로 받는 내용을 일치시킨다.
        for patch in patches:
            data = patch.get("data")
            if patch.get("kind") == "v3-source-card" and isinstance(data, dict):
                data.pop("next_chips", None)
                src = db.get_source(body.get("source_id") or "") or {}
                if isinstance(data.get("blocks"), dict):
                    allowed = default_blocks(src.get("kind") or "experience")
                    data["blocks"] = {k: v for k, v in data["blocks"].items()
                                      if k in allowed and isinstance(v, str) and v.strip()}
                changed_fields = [src.get(key) for key in ("title", "org", "period", "tags") if data.get(key)]
                changed_fields.extend((src.get("blocks") or {}).get(key) for key in (data.get("blocks") or {}))
                if src and private_material.Scope(db, ids=[src["id"]], sources=[src]).find(changed_fields):
                    patch.update(kind="v3-broken-patch", data={
                        "message": "공개 범위나 수치 확인이 필요한 기존 카드 칸을 덮을 수 있어 제안을 받지 않았어요. "
                                   "그 칸의 내용을 직접 확인한 뒤 다시 요청해 주세요.",
                        "retry_message": job.user_msg})
                    continue
                if not data.get("blocks") and not data.get("tags") and not any(
                        str(data.get(k) or "").strip() for k in ("title", "org", "period")):
                    patch.update(kind="v3-broken-patch", data={
                        "message": "정리할 칸을 찾지 못했어요. 원문은 그대로 두었어요.", "retry_message": job.user_msg})
    if getattr(job, "record_context", None):
        original, selected, versions = job.record_context[:3]
        # 응답을 기다리는 동안 글이나 근거가 바뀌어도 받은 시점의 문서에 끼워 넣지 않는다.
        result = []
        for patch in patches:
            if patch.get("kind") in ("v3-broken-patch", "v3-incomplete-reply"):
                result.append(patch)
                continue
            try:
                if patch.get("kind") != record_flow.PATCH:
                    raise ValueError("지금 작성하는 서류와 다른 형식의 초안이 왔어요.")
                draft = record_flow.merged_draft(original, selected, patch.get("data"))
                result.append({"kind": record_flow.PATCH, "data": draft,
                               "basis": {"updated_at": original["updated_at"], "sources": versions},
                               **document_material.meaning_notes(original, draft, selected)})
            except ValueError as exc:
                result.append({"kind": "v3-broken-patch", "data": {
                    "message": str(exc), "raw_text": reply.done_text, "retry_message": job.user_msg}})
        return clean_text, result
    # 다른 서류의 초안이나 고르지 않은 카드를 가리키는 답은 저장 가능한 제안이 아니다.
    basis = getattr(job, "document_basis", None)
    if basis:
        expected = "v3-%s-patch" % basis["kind"]
        original, selected = job.document_context[:2]
        if basis["kind"] == "portfolio":
            basis = dict(basis, portfolio_mark=document_material.portfolio_mark(original))
        result = []
        for patch in patches:
            if patch.get("kind") in ("v3-broken-patch", "v3-incomplete-reply"):
                result.append(patch)
                continue
            try:
                if patch.get("kind") != expected:
                    raise ValueError("지금 작성하는 서류와 다른 형식의 초안이 왔어요.")
                patch_data = document_material.nonempty_patch(patch.get("data") or {})
                document_material.check_patch(basis["kind"], patch_data, basis)
                if basis["kind"] == "resume":
                    patch_data = resume_request.selected_patch(job.user_msg, patch_data,
                                                               guided=getattr(job, "resume_guided", False))
                    reviewed = patch_data
                else:
                    reviewed = document_material.keep_unselected(original["content"], patch_data, basis)
                notes = document_material.meaning_notes(original, reviewed, selected)
                if basis["kind"] == "resume":
                    brief = (getattr(job, "resume_guided", False)
                             and (original.get("content") or {}).get("document_format") == "brief")
                    size = resume_request.size_note(job.user_msg, patch_data, brief=brief)
                    if size:
                        notes.setdefault("meaning_notes", []).insert(0, size)
                result.append(dict(patch, data=patch_data, basis=basis, **notes))
            except ValueError as exc:
                result.append({"kind": "v3-broken-patch", "data": {
                    "message": str(exc), "raw_text": reply.done_text, "retry_message": job.user_msg}})
        return clean_text, result
    if mode == "target_intel":
        for p in patches:
            if p["kind"] == "v3-target-intel":
                p["data"] = _checked_intel(p["data"], titles)
                if not _has_analysis(p["data"]):
                    p.update(kind="v3-broken-patch", data={
                        "message": "분석할 내용이 비어 있어 기존 분석을 유지했어요.", "retry_message": job.user_msg})
    elif mode == "write" and job.is_cover_write:
        try:
            patches = _cover(job, reply, patches, titles)
            ctx = getattr(job, "cover_ctx", None)
            # 확인은 구성 안의 한 칸으로 모은다. 답한 뒤 질문만 돌아와도 새 대기를 만들지 않는다.
            if v3_reply_guard.asks_for_clarification(clean_text):
                if body.get("plan_mode") and any(p["kind"] == "v3-cover-plan" for p in patches):
                    clean_text = "제안한 구성을 확인해 주세요. 아래에서 바로 초안을 부탁할 수 있어요."
                elif getattr(ctx, "finished_questions", False) and (ctx.fresh or ctx.plan_mode):
                    clean_text = ("확인된 내용으로 제안했어요." if patches else
                                  "AI가 다시 질문만 보내 새 제안을 만들지 못했어요. 더 답하지 않아도 돼요. 적은 답과 원고는 그대로예요.")
        except polish.Cancelled:
            job.emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
            return None
    return clean_text, patches


def _cover(job, reply, patches: list, titles: dict) -> list:
    """자소서 제안: 고른 문장만 바꾸기 · 문장 다듬기 · 견줄 값."""
    db, body = job.db, job.body
    # 문장 번호는 보낸 때의 차례로 읽는다. 사용자가 받는 시점에는 원문을 기준으로 위치를 다시 찾는다.
    ctx = getattr(job, "cover_ctx", None)
    output = ctx.output if ctx else db.get_output(body.get("output_id") or "") or {}
    target = ctx.target if ctx else db.get_target_detail(body.get("target_id") or "")
    wanted = v3_sentence_rewrite.requested(body)
    if wanted:
        text = (output.get("content") or {}).get("text") or ""
        patches = v3_sentence_rewrite.to_draft(
            text, v3_sentence_rewrite.chosen_in_order(text, wanted) or [], patches,
            int(output.get("limit_chars") or 0), output.get("count_rule") or "", reply.done_text, job.user_msg)
    if not output or not target:
        return patches
    if v3_ai.RUNS.is_cancelled(job.run_id):
        raise polish.Cancelled()
    ctx = ctx or context(job, body, target, output, job.history_tail)  # 부탁할 때 정한 방식 그대로 다듬는다(그사이 사용자가 글을 적었어도)
    shown = next((p for p in reversed(patches) if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict) and p["data"].get("text")), None)  # 화면에 뜨는 것은 마지막 초안이다
    for p in patches:
        kind, data = p.get("kind"), p.get("data")
        if not isinstance(data, dict):
            continue
        if kind == "v3-cover-plan":
            plan = v3_decisions.validate_plan_scene(data, ctx.linked, all_sources=db.list_sources())
            # 모델이 여러 개를 보내거나 이미 답했는데 다시 물어도, 저장 전에 전송 당시의 계획으로 제한한다.
            plan["ask_me"] = v3_decisions.plan_question(plan.get("ask_me"), getattr(ctx, "plan", None))
            if not v3_decisions.has_saved_plan(plan):
                p.update(kind="v3-broken-patch", data={
                    "message": "AI가 새 구성 없이 질문만 보냈어요. 지금 구성과 적은 답은 그대로예요.",
                    "retry_message": job.user_msg})
                continue
            if getattr(ctx, "plan_mode", False) and getattr(ctx, "reference_flow", ""):
                slots = getattr(ctx, "reference_slots", [])
                rows = reference_plan.locate(data.get(reference_plan.KEY), slots, ctx.linked)
                primary = (output.get("content") or {}).get("lead_source_id") or plan.get("scene_source_id")
                rows = reference_plan.applicable(rows, slots, ctx.linked, primary=primary,
                                                 single=getattr(ctx, "reference_single", False))
                if rows:
                    plan[reference_plan.KEY] = rows
            p["data"] = plan
            continue
        if kind not in ("v3-cover-draft", "v3-cover-ab"):
            continue
        if data.get("note"):
            data["note"] = ai_cards.sanitize_source_ids_in_text(data["note"], titles)
        for draft in [data] if kind == "v3-cover-draft" else [data.get("variant_a"), data.get("variant_b")]:
            if not isinstance(draft, dict) or not draft.get("text"):
                continue
            draft.pop("reference_check", None)  # 모델이 보낸 자체 판정은 화면에 남기지 않는다.
            if "interview_watchouts" in draft:
                draft["interview_watchouts"] = [ai_cards.sanitize_source_ids_in_text(note, titles)
                                                 for note in draft["interview_watchouts"] or []]
            if not wanted:
                draft["text"] = ai_cards.sanitize_source_ids_in_text(draft["text"], titles)
                draft["text"] = reference_revision.restore_marks(job, ctx, draft["text"])
                if p is shown:
                    polish.polish(job, reply, ctx, draft)
                else:
                    draft["text"] = polish.tidy(ctx, draft["text"])
            if (p is shown or kind == "v3-cover-ab") and not wanted and (check := reference_revision.mark(ctx, draft["text"])):
                draft["reference_check"] = check
            draft.update(marks(db, ctx, draft["text"], draft.get("self_checks")))
    return patches


def context(job, body: dict, target: dict, output: dict, history: list):
    """부탁할 때와 같은 재료. 사용자가 뺀 것은 여기서도 빠진다."""
    items = v3_outbound.RequestMaterials(body.get("exclude_items"))
    return cover_request.collect(job.db, body, items, target, output, history, job.user_msg)


def marks(db, ctx, text: str, self_checks=None) -> dict:
    """초안에 붙이는 견줄 값: 말투 눈금 · 고른 유형과의 차이 · 쓴 뒤의 물음."""
    found = {
        "similarity": polish.gauge(ctx, text),
        "style_check": v3_style_types.compare_draft_to_type(db, text, ctx.style_id) if ctx.style_id else None,
        "decision_checks": v3_decisions.evaluate_draft_checks(
            text, ai_self_checks=self_checks, target=ctx.target, selected_points=ctx.points,
            question_title=getattr(ctx, "prompt_output", ctx.output).get("title") or "", qtypes=ctx.qtypes),
    }
    return {k: v for k, v in found.items() if v}
