"""보낼 재료 모으기 · 프롬프트 · 크기 재기 · 승인 확인.

`ai/preview` 와 `ai/stream` 은 같은 build_prompt 를 쓴다. 둘이 갈리면 승인 창의 범위와 실제로 보내는 것이 달라진다.
req 는 요청 처리기다(req.server 만 쓰고, 서로는 req 의 메서드로 부른다).
"""
from typing import NamedTuple

import ai as v3_ai
import ai_web_research as v3_web_research
import ai_preflight as v3_ai_preflight
import ai_prompts
import ai_text
import card_split
import company_chat
import research_sources
import cover_request
import db as v3_db
import dialogue
import document_material
import focus_version
import first_read
import writing_focus
import outbound as v3_outbound
import proposals
import private_material
import record_flow
import research_notes
import resume_layout
import resume_request
import sentence_rewrite as v3_sentence_rewrite
from ai_run import boundary
from extract import _extract_source_attachments_text
from http_base import ApiError


def research_planner(req, tid, preview):
    if not preview.get("research_note") or preview.get("browser") != "Aside":
        return None
    def choose(company, role, posting, hits):
        if not req.server.approvals.is_approved("target", tid, preview["digest"]):
            return []
        options = preview["destination"]
        topics = v3_ai.choose_public_followups(
            company, role, posting, hits, options, req.server.db.session_workdir("public_research"),
            owner=req.server.bg_runs)
        return topics if req.server.approvals.is_approved("target", tid, preview["digest"]) else []
    return choose


def ai_web_researcher(req, tid, preview):
    """Aside가 없는 환경에서 승인된 작업에 한해 AI CLI 웹검색 폴백 콜백을 반환한다."""
    if not preview.get("research_note") or preview.get("browser") == "Aside":
        return None
    def run_fallback(company, role, posting):
        if not req.server.approvals.is_approved("target", tid, preview["digest"]):
            return {"sources": []}
        options = preview["destination"]
        result = v3_web_research.search_public_company_ai(
            company,
            role,
            posting,
            options,
            req.server.db.session_workdir("public_web_research"),
            owner=req.server.bg_runs,
        )
        if not req.server.approvals.is_approved("target", tid, preview["digest"]):
            return {"sources": []}
        return result
    return run_fallback


def require_outbound_approval(
    req,
    scope: str,
    scope_id: str = "",
    agent: str = None,
    url: str = "",
    company: str = "",
    role: str = "",
    posting_text: str = "",
    collect_intel: bool = True,
    message: str = "",
    imported_text: str = "",
    request_body: dict = None,
    *, user_research_notes: str = "", ai_choice=None,
) -> dict:
    if request_body is not None:
        ai_choice = request_body.get("ai_choice", ai_choice)
    pv = v3_outbound.build_preview(
        req.server.db,
        req.server.approvals,
        scope=scope,
        scope_id=scope_id,
        agent=agent,
        url=url,
        company=company,
        role=role,
        posting_text=posting_text,
        collect_intel=collect_intel,
        att_extractor=_extract_source_attachments_text,
        message=message,
        imported_text=imported_text,
        user_research_notes=user_research_notes,
        **({"ai_choice": ai_choice} if ai_choice is not None else {}),
    )
    if request_body is not None and not pv["approved"]:
        attach_materials(req, pv, dict(request_body, agent=agent), sending=True)
    if not pv["approved"]:
        raise ApiError(
            428,
            "need_approval",
            "바깥으로 보내기 전에 승인이 필요해요.",
            extra={"preview": pv},
        )
    return pv


def attach_materials(req, pv, body, *, sending=False):
    """최초 승인 창과 모델을 바꿔 다시 본 창에서 같은 요청을 잰다."""
    detail = req._request_material_preview(body)
    if sending and detail.get("transport_notice"):
        raise ApiError(413, "materials_too_large", detail["transport_notice"],
                       extra={k: detail[k] for k in ("transport_notice", "request_bytes", "prompt_byte_limit")})
    pv.update(detail)
    difference = detail["request_total_chars"] - pv["total_chars"]
    if difference > 0:
        pv["sends"].append({"id": "request_extra", "label": "이번 요청에 함께 가는 재료와 안내",
                            "detail": "이번 요청을 조립해 확인한 추가 분량이에요", "count": 1, "unit": "건", "chars": difference})
        pv["total_chars"] += difference


def review_destination(req, params):
    """전송·승인 없이 원래 요청을 새 AI로 다시 잰다. 다른 자료의 옛 확인표를 갱신하지 않는다."""
    original = params.get("request_body")
    boundary.validate(original)
    mode = original.get("mode") or "source_chat"
    if mode == "source_chat":
        scope, sid = "source", original.get("source_id")
    elif mode == "write":
        output = req.server.db.get_output(original.get("output_id") or "")
        scope, sid = "target", (output or {}).get("target_id")
    elif mode == "target_intel":
        scope, sid = "target", original.get("target_id")
    else:
        raise ApiError(400, "bad_mode", "작업을 다시 확인해 주세요.")
    if not sid or (scope, sid) != (params.get("scope"), params.get("scope_id")):
        raise ApiError(400, "bad_request", "선택한 AI를 적용할 작업을 다시 확인해 주세요.")
    if original.get("request_key"):
        before = req._request_material_preview(original)
        if before["request_key"] != original["request_key"]:
            raise ApiError(409, "materials_changed", "자료가 바뀌었어요. 창을 닫고 보낼 자료를 다시 확인해 주세요.")
    body = {k: v for k, v in original.items() if k not in ("agent", "ai_choice", "request_key")}
    body.update({k: params[k] for k in ("agent", "ai_choice") if k in params})
    boundary.validate(body)
    pv = v3_outbound.build_preview(
        req.server.db, req.server.approvals, scope, sid, agent=body.get("agent"),
        message=(body.get("message") or "").strip(), att_extractor=_extract_source_attachments_text,
        ai_choice=body.get("ai_choice"),
    )
    attach_materials(req, pv, dict(body, agent=pv["destination"]["agent_id"]))
    return pv


def request_material_preview(req, body: dict) -> dict:
    boundary.validate(body)
    mode = body.get("mode") or "source_chat"
    db = req.server.db
    if "ai_choice" in body:
        v3_outbound._agent_destination(db, body["agent"], scope="source" if mode == "source_chat" else "target",
                                        ai_choice=body["ai_choice"])
    if mode == "write":
        out = db.get_output(body.get("output_id") or "")
        if not out:
            raise ApiError(404, "not_found", "서류를 찾을 수 없어요.")
        boundary.validate_kind(body, out.get("kind"))
        tid = out["target_id"]
        if body.get("target_id") and body["target_id"] != tid:
            raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
        body = dict(body, target_id=tid)
        key = "target:%s:%s" % (tid, out["id"])
    elif mode == "source_chat":
        key = "source:%s" % (body.get("source_id") or "")
        if body.get("split_mode"):
            card_split.check(db, body.get("source_id") or "")
    elif mode == "target_intel":
        key = company_chat.key(body.get("target_id") or "", body.get("consult"))
    else:
        raise ApiError(400, "bad_mode", "알 수 없는 AI 모드예요.")
    if body.get("scope_key") and body["scope_key"] != key:
        raise ApiError(400, "bad_request", "이 대화는 그 작업의 것이 아니에요.")
    chat = db.get_chat(key)
    tail = v3_outbound.request_history(chat)
    return measure_request_prompt(req, mode, body, tail)


class Prepared(NamedTuple):
    text: str
    items: v3_outbound.RequestMaterials


def prepare_inputs(req, mode, body, tail):
    """한 요청에 쓸 전송문을 한 번만 만든다. 재시도와 견주기도 같은 재료를 사용한다."""
    def one(b, history, *, comparison_baseline=False):
        items = v3_outbound.RequestMaterials(b.get("exclude_items"))
        items.cover_comparison_baseline = comparison_baseline
        text = req._build_prompt(mode, b, history, False, materials=items)
        if items.reference_answer or items.reference_question or getattr(items.cover_ctx, "reference_flow", ""):
            # 서류(자소서·이력서·포트폴리오)·선택 참고 문서·전송 대상이 같을 때만 미리 보기를 다시 쓸 수 있다.
            out = items.cover_ctx.output if items.cover_ctx else req.server.db.get_output(b.get("output_id") or "")
            content = (out or {}).get("content") or {}
            ref_pick = content.get("reference_pick") if (out or {}).get("kind") == "cover" else content.get("document_format")
            destination = v3_outbound._agent_destination(
                req.server.db, b.get("agent"), scope="target",
                **({"ai_choice": b["ai_choice"]} if "ai_choice" in b else {}))
            items.reference_binding = ((out or {}).get("id", ""), ref_pick, [
                destination.get(k) for k in ("agent_id", "command", "model", "effort", "installed")])
        return Prepared(text, items)

    if mode == "write" and body.get("compare_mode"):
        first, second = v3_outbound.compare_request_bodies(body)
        planned = one(first, tail)
        private_material.block(planned.items.cover_ctx.plan_blocked, "cover_plan", "받은 계획과 내 답")
        return (planned, one(second, dialogue.comparison_history(tail), comparison_baseline=True))
    return (one(body, tail),)


def request_key(inputs):
    bindings = [i.items.reference_binding for i in inputs if getattr(i.items, "reference_binding", None)]
    return dialogue.token(*(i.text for i in inputs), *bindings)


def preview(inputs, agent_id=None):
    details = [_measure(i.text, i.items) for i in inputs]
    by_id = {}
    for part in details:
        for item in part["request_items"]:
            key = item["id"]
            if key in by_id:
                by_id[key]["chars"] += item["chars"]
            else:
                by_id[key] = dict(item)
    result = {"request_items": list(by_id.values()),
              "request_total_chars": sum(len(i.text) for i in inputs),
              "request_key": request_key(inputs)}
    notes = list(dict.fromkeys(n for p in details for n in p.get("request_notes", [])))
    if notes:
        result["request_notes"] = notes
    if getattr(inputs[0].items, "reference_answer", ""):
        result["reference_chars"] = len(inputs[0].items.reference_answer)
    if question := getattr(inputs[0].items, "reference_question", ""):
        result["reference_question_chars"] = len(question)
    if getattr(inputs[0].items, "answer_only", False):
        result["answer_only"] = True
    if details[0].get("inactive_pins"):
        result["inactive_pins"] = details[0]["inactive_pins"]
    if len(inputs) > 1:
        result["request_parts"] = [len(i.text) for i in inputs]
    result.update(v3_ai.input_budget(agent_id, *(i.text for i in inputs)))
    if result.get("transport_notice"):
        result["too_long"] = True
    if any(part.get("too_long") for part in details):
        result.update(too_long=True, prompt_limit=dialogue.PROMPT_CHARS)
    return result


def measure_request_prompt(req, mode, body, tail):
    agent, _ = v3_ai_preflight.resolve_selected_agent(req.server.db.get_settings(), body.get("agent"))
    return preview(prepare_inputs(req, mode, body, tail), agent)


def _measure(prompt, items):
    for field, label, tag in (
        ("document", "현재 작성 중인 서류", "현재 작성 중인 서류"),
        ("company_brief", "회사와 직무의 기본 정보", "지원 기업 정보 브리프"),
        ("posting_info", "회사와 직무의 기본 정보", "채용 공고"),
        ("style_type", "고른 글의 유형", cover_request.TYPE_TAG),
        ("source_numbers", "고른 경험의 숫자와 확인 상태", "소스의 숫자와 확인 상태"),
    ):
        items.fixed_section(prompt, field, label, tag)
    # 공고 원문과 조사 메모는 회사 정보 구획의, 받지 않은 초안은 서류 구획의 일부다. 중복 계산하지 않는다.
    for part, holders in (("posting_text", ("company_brief", "posting_info")),
                         (research_notes.FIELD, ("company_brief",)), ("waiting_draft", ("document",))):
        inner = next((i for i in items.items if i["id"] == part and not i["excluded"]), None)
        for item in items.items if inner else ():
            if item["id"] in holders:
                item["chars"] = max(0, item["chars"] - inner["chars"])
    return items.finish(prompt)


def build_prompt(req, mode: str, body: dict, history_tail: list, is_resume: bool, materials=None) -> str:
    items = materials if materials is not None else v3_outbound.RequestMaterials(body.get("exclude_items"))
    items.answer_only = dialogue.answer_only(dict(body, mode=mode))
    text = _prompt_body(req, mode, body, history_tail, is_resume, items)
    if items.privacy and (note := items.privacy.current_note(items.current_message)):
        text += "\n\n" + note
    if items.answer_only:
        return text + dialogue.REPLY_INSTRUCTION
    if mode == "write" and not body.get("plan_mode") and not body.get("rewrite_sentences"):
        text += dialogue.kept_words_brief(getattr(items, "kept_words", {}))
    return text


def _prompt_body(req, mode, body, history_tail, is_resume, items):
    db: v3_db.CareerDB = req.server.db
    msg = (body.get("message") or "").strip()
    answer_only = items.answer_only
    items.current_message = msg
    items.take("current_message", "이번에 보내는 내 말", msg, optional=False, chars=len(ai_text._escape_prompt_text(msg)))
    writing = db.get_output(body.get("output_id") or "") if mode == "write" else None
    record = writing and writing.get("kind") in record_flow.LABELS
    document = writing and writing.get("kind") in ("resume", "portfolio")
    if mode == "source_chat":
        src = db.get_source(body.get("source_id") or "")
        if not src:
            raise ApiError(404, "not_found", "경험을 찾을 수 없어요.")
        items.privacy = private_material.Scope(db, ids=[src["id"]], sources=[src])
        if body.get("split_mode"):
            text = card_split.basis(src)[:card_split.TEXT_MAX]
            private_material.block(items.privacy.find(text), "source_card", "가져온 원문")
            items.take("source_card", "나눌 글 · " + (src.get("title") or "이름 없는 경험"), text, optional=False, chars=len(text))
            items.shortened(len(card_split.basis(src)), len(text), "가져온 원문")
            items.context_token = "split"
            items.split_source = src
            return card_split.build_prompt(src, msg)
        items.source_version = src.get("updated_at")
        items.source_titles[src["id"]] = src.get("title") or "이름 없는 경험"
        att_texts = _extract_source_attachments_text(db, src)
        card = v3_outbound.source_chat_card(src, privacy=items.privacy)
        if card != v3_outbound.source_chat_card(src):
            items.note("경험 카드에서 공개 제한 또는 확인 전 수치가 있는 부분을 빼고 보냈어요.")
        items.take("source_card", "경험 카드 · " + (src.get("title") or "이름 없는 경험"), card, optional=False)
        attachments = []
        for a in att_texts:
            name = a.get("name") or "문서"
            text = a.get("text") or ""
            if items.take(items.stable_key("attachment", a.get("id") or a),
                          "첨부 문서 · " + (name if not items.privacy.find(name) else "이름 확인 필요"),
                          text, chars=len(ai_text._escape_prompt_text(text)), withheld=items.privacy.find([name, text])):
                items.shortened(a.get("chars") or len(text), len(text), "첨부 문서")
                attachments.append(a)
        stamp = v3_outbound.source_context(src, attachments)
        history = items.history(history_tail, stamp=stamp, legacy=True, interview=True)
        return ai_prompts.build_source_chat_prompt(card, history, msg, is_resume, attachments_text=attachments, answer_only=answer_only)
    if mode == "target_intel":
        tgt = db.get_target_detail(body.get("target_id") or "")
        if not tgt:
            raise ApiError(404, "not_found", "지원할 곳을 찾을 수 없어요.")
        items.privacy = private_material.Scope(db, tgt)
        items.posting_mark = proposals.posting_mark(tgt)
        if body.get("consult") is True:
            return company_chat.build(db, tgt, msg, items)
        items.research_mark = research_sources.evidence_mark(tgt)
        tgt = items.posting(tgt, ai_prompts.INTEL_POSTING_CHARS)
        if not is_resume:
            tgt = research_notes.for_request(tgt, items, research_notes.INTEL_CHARS)
        collected = tgt.get("collected") or {}
        sources = []
        for _, source in company_chat.eligible_sources(tgt):
            compact = ai_prompts.intel_collected_briefs([source])[0]
            key = items.stable_key("collected", {"id": source.get("id"), "material": compact})
            if items.take(key, "기업 자료 · " + (source.get("title") or "자료"), compact):
                items.shortened(len(source.get("body_excerpt") or source.get("snippet") or ""), len(compact["excerpt"]), "기업 자료")
                sources.append(source)
        # 승인에서 뺀 자료와 발췌 바깥의 글은 AI가 번호를 짐작해도 인용할 수 없다.
        items.research_context = ({
            "company": tgt["company"], "url": tgt.get("url") or "",
            "posting_text": dialogue.prefix(tgt.get("posting_text") or "", ai_prompts.INTEL_POSTING_CHARS),
        }, sources)
        brief_sources = items.cards("source", [document_material.card(s) for s in db.list_sources()[:ai_prompts.INTEL_SOURCE_LIMIT]], "내 경험 요약", compact=True)
        return ai_prompts.build_target_intel_prompt(tgt, dict(collected, sources=sources), brief_sources, msg, is_resume)
    if mode == "write":
        tgt = db.get_target_detail(body.get("target_id") or "")
        out = writing
        if not tgt or not out:
            raise ApiError(404, "not_found", "서류나 지원할 곳 정보를 찾을 수 없어요.")
        if out.get("target_id") != tgt["id"]:
            raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
        boundary.document_snapshot(body, tgt, out)
        items.privacy = private_material.Scope(db, tgt, out)
        if body.get("reader_review") is True:
            return first_read.prompt(db, tgt, out, msg, items)
        items.posting_mark = proposals.posting_mark(tgt)
        if out["kind"] == "cover":
            items.focus_mark = focus_version.mark(tgt, out)
        if record:
            by_id = record_flow.available(db, tgt)
            items.privacy = private_material.Scope(db, tgt, out, sources=by_id.values())
            offered = record_flow.selection(out, by_id.values())
            selected = items.cards("source", offered)
            items.record_context = (out, selected, {s["id"]: by_id[s["id"]]["updated_at"] for s in selected},
                                    record_flow.target_context(tgt, out["kind"]))
            chat = db.get_chat("target:%s:%s" % (tgt["id"], out["id"]))
            history = items.history(dialogue.recent(chat), stamp=record_flow.context_token(*items.record_context))
            return record_flow.build_prompt(tgt, out, selected, msg, history, sources=by_id, answer_only=answer_only,
                                            privacy=items.privacy, editable=not answer_only, note=items.note)
        if out["kind"] == "cover":
            # 자소서는 사용자가 이 문항에 고른 경험과 기업 포인트만 보낸다(고르지 않은 것은 보내지 않는다)
            chosen, base_text = [], ""
            wanted = v3_sentence_rewrite.requested(body)
            if wanted and not body.get("plan_mode"):
                base_text = (out.get("content") or {}).get("text") or ""
                chosen = v3_sentence_rewrite.chosen_in_order(base_text, wanted)
                if chosen is None:
                    raise ApiError(409, "stale_sentences", "표시한 문장이 지금 글과 달라요. 글을 저장한 뒤 다시 표시해 주세요.")
            ctx = items.cover_ctx = cover_request.collect(db, body, items, tgt, out, history_tail, msg)
            if body.get("plan_mode"):
                return cover_request.plan_prompt(ctx)
            if not answer_only:
                if ctx.reference_flow and ctx.fresh and (not ctx.plan or not ctx.linked):
                    private_material.block(ctx.plan_blocked, "cover_plan", "받은 계획과 내 답")
                    raise ApiError(409, "plan_unavailable",
                                   "이 흐름으로 새 글을 쓰려면 내 경험을 고르고 구성을 확인해 주세요. 보낼 자료에 경험과 계획이 모두 있어야 해요.")
                if (not ctx.plan and not getattr(items, "cover_comparison_baseline", False)
                        and dialogue.wants_saved_plan(msg)):
                    private_material.block(ctx.plan_blocked, "cover_plan", "받은 계획과 내 답")
                    raise ApiError(409, "plan_unavailable",
                                   "이번에 보낼 자료에 맞는 계획이 없어요. ‘쓰기 전 계획’에서 대표 경험과 계획을 맞추거나, 계획 없이 새로 써 달라고 해 주세요.")
                if chosen:
                    private_material.block(ctx.privacy.find([sentence for sentence, _ in chosen]),
                                           "rewrite_sentences", "고른 문장")
                private_material.block(ctx.waiting_blocked, "waiting_draft", "아직 받지 않은 AI 초안")
                if not ctx.fresh:
                    private_material.block(ctx.saved_blocked, "document", "현재 자소서 본문")
            prompt = cover_request.draft_prompt(ctx, answer_only=answer_only)
            if chosen:
                prompt += "\n\n" + v3_sentence_rewrite.instruction(
                    base_text, chosen, int(out.get("limit_chars") or 0), out.get("count_rule") or "")
            return prompt
        else:
            if not document:
                raise ApiError(400, "bad_kind", "작성할 서류의 종류를 확인해 주세요.")
            ids = tgt["linked_source_ids"]
            permitted = document_material.visible_ids(db, out, tgt)
            if out["kind"] == "resume":
                ids = resume_layout.linked_for_resume(db, tgt, out["content"])
                items.focus_mark = focus_version.mark(tgt, out, resume_links=ids)
            pictures = out["kind"] == "portfolio"
            originals = {s["id"]: s for sid in ids if (s := db.get_source(sid)) and s.get("kind") != "credential"}
            raw_creds = db.list_sources("credential")[:12]
            items.privacy = private_material.Scope(db, tgt, out, ids=[*permitted, *(s["id"] for s in raw_creds)],
                                                   sources=[*originals.values(), *raw_creds])
            linked = items.cards("source", [document_material.card(originals[sid], pictures=pictures)
                                            for sid in permitted if sid in originals])
            creds = items.cards("credential", [document_material.card(s) for s in raw_creds], "이력 · 자격")
            all_sources = dict(originals, **{s["id"]: s for s in raw_creds})
            selected = linked + creds
            versions = {s["id"]: all_sources[s["id"]].get("updated_at", "") for s in selected}
            partial = set(versions) != set(all_sources)
            form = ""
            choice = (out.get("content") or {}).get("document_format")
            if not answer_only and choice:
                import document_examples
                form = document_examples.block(out, items, db=db)
            items.resume_guided = out["kind"] == "resume" and bool(form)
            resume_choice = choice if items.resume_guided else ""
            view = document_material.current(out, linked, all_sources.values(), partial=partial,
                                             privacy=items.privacy, editable=not answer_only,
                                             resume_fields=resume_request.fields(msg, guided=items.resume_guided) if out["kind"] == "resume" else (),
                                             note=items.note)
            target_stamp = record_flow.target_context(tgt, out["kind"])
            direction = (writing_focus.guidance(tgt, items.privacy.writing_direction(out, items), linked, items)
                         if out["kind"] == "resume" else "")
            if form:
                direction = "\n\n".join(filter(None, [direction, form]))
            if direction or {"application_level", "writing_focus", "example_form"} & items.excluded:
                target_stamp = dialogue.token(target_stamp, direction)
            if partial and tgt.get("intel"):
                # 분석의 전략에는 뺀 경험을 요약한 문장이 들어 있을 수 있다.
                tgt = dict(tgt, intel=dict(tgt["intel"], strategy={}))
            tgt = items.privacy.company_strategy(tgt, items)
            tgt = research_notes.for_request(tgt, items, research_notes.DOCUMENT_CHARS, json_value=True)
            if tgt.get(research_notes.FIELD) or research_notes.FIELD in items.excluded:
                target_stamp = dialogue.token(target_stamp, tgt.get(research_notes.FIELD))
            if not ai_prompts._has_saved_intel(tgt.get("intel") or {}):
                tgt = items.posting(tgt, ai_prompts.DOCUMENT_POSTING_CHARS)
            items.document_context = (out, selected, versions, target_stamp)
            items.document_basis = {
                "kind": out["kind"], "updated_at": out["updated_at"],
                "sources": {s["id"]: versions[s["id"]] for s in linked},
                "credentials": {s["id"]: versions[s["id"]] for s in creds},
                "images": {s["id"]: [a["url"] for a in s["attachments"]] for s in linked if s.get("attachments")},
            }
            chat = db.get_chat("target:%s:%s" % (tgt["id"], out["id"]))
            history = items.history(dialogue.recent(chat), stamp=record_flow.context_token(*items.document_context))
            return ai_prompts.build_document_prompt(tgt, view, linked, creds, history, msg,
                                                    answer_only=answer_only, direction=direction, form=bool(form),
                                                    resume_choice=resume_choice, document_choice=choice if form else "", db=db)
    raise ApiError(400, "bad_mode", "알 수 없는 AI 모드: %s" % mode)
