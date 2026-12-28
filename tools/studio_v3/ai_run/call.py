"""AI 를 부르고 흘려 보낸다. 연결이 끊긴 때에만 한 번 더 부르고, 끝나지 않은 답은 여기서 끝낸다."""
import types

import ai as v3_ai
import ai_reply_guard as v3_reply_guard
import decisions as v3_decisions
from ai_run import boundary, retry_guard


_COPIED = "참고 글과 겹치지 않는지 확인을 통과하지 못해 저장하지 않았어요. 다른 글을 고르거나 다시 요청해 주세요."


def repeated_reference(items, text):
    import reference_guard
    try:
        return any(reference_guard.copied(sample, text or "") for sample in (
            getattr(items, "reference_answer", ""), getattr(items, "reference_question", "")) if sample)
    except reference_guard.ReferenceGuardError:
        return True


def safe_error(items, event):
    if not (getattr(items, "reference_answer", "") or getattr(items, "reference_question", "")):
        return event
    cancelled = bool(event.get("cancelled"))
    return {"cancelled": cancelled, "message": "작성을 멈췄어요." if cancelled else "AI가 답을 마치지 못했어요. 다시 시도해 주세요."}


def report_error(job, event, partial=""):
    """실패해도 이번 부탁과 정정은 남긴다. 중단·승인 철회는 대화에 넣지 않는다."""
    boundary.ensure_active(job)
    payload = {"message": event["message"], "cancelled": bool(event.get("cancelled"))}
    if not payload["cancelled"]:
        patch = v3_reply_guard.remember_ask(v3_reply_guard.make_incomplete_patch(
            job.user_msg, partial_text=partial, reason="error", detail=str(payload["message"] or "")
        ), job.body)
        chat = boundary.append_chat(job, job.scope_key, job.agent_id, None, job.user_msg, "", [patch],
                                    context_token=job.inputs[0].items.context_token)
        payload.update(patches=[patch], chat=v3_decisions.strip_pending_compare_from_chat(chat))
    job.emit("error", payload)


def run(job):
    """답을 받으면 (done_text, final_sid, used_model), 이미 끝냈으면(오류·끝나지 않은 답) None."""
    db = job.db
    agent_id = job.agent_id
    user_msg = job.user_msg
    scope_key = job.scope_key
    run_id = job.run_id
    emit = job.emit
    workdir = job.workdir
    stream_timeout = job.stream_timeout
    stream_effort = job.stream_effort
    cli_kwargs = job.cli_kwargs
    attempt_sid = job.cli_sid
    prompt_text, materials = job.inputs[0]
    checking_reference = bool(getattr(materials, "reference_answer", "") or getattr(materials, "reference_question", ""))
    job.source_titles = materials.source_titles
    job.context_token = materials.context_token
    job.consult_token = getattr(materials, "consult_token", "")
    job.consult_material = getattr(materials, "consult_material", None)
    if job.consult_token and not job.consult_material:
        emit("error", {"message": "함께 읽을 공고나 기업 자료를 하나 이상 포함해 주세요.", "cancelled": False})
        return None
    job.document_context = getattr(materials, "document_context", None)
    job.document_basis = getattr(materials, "document_basis", None)
    job.resume_guided = getattr(materials, "resume_guided", False)
    job.answer_only = getattr(materials, "answer_only", False)
    job.cover_ctx = materials.cover_ctx
    job.split_source = materials.split_source
    job.record_context = getattr(materials, "record_context", None)
    if job.record_context and not job.record_context[1]:
        emit("error", {"message": "이 서류에서 AI와 함께 볼 경험을 하나 이상 골라 주세요.", "cancelled": False})
        return None
    for attempt in range(2):
        boundary.ensure_active(job)
        blocked = retry_guard.block_message(job) if attempt else retry_guard.first_block_message(job)
        boundary.ensure_active(job)
        if blocked:
            message = ("자동 재시도를 멈췄어요. " if attempt else "") + blocked
            emit("error", {"message": message, "cancelled": False})
            return None
        retry_fresh = False
        done_text = None
        final_sid = attempt_sid
        used_model = ""
        chunks = []
        done_incomplete = False
        done_rc = None
        for ev in v3_ai.stream_cli(agent_id, prompt_text, workdir, run_id, attempt_sid, **cli_kwargs(stream_timeout, stream_effort)):
            et = ev["type"]
            if et == "delta":
                if ev.get("text"):
                    chunks.append(ev["text"])
                    # 거절한 초안이 먼저 보이지 않게 마지막에 카드 형식을 거른 뒤 답을 보낸다.
                    if not job.answer_only and not checking_reference:
                        emit("delta", {"text": ev["text"]})
                    elif checking_reference and len(chunks) == 1:
                        emit("status", {"stage": "composing", "message": "문장을 쓰고 있어요."})
            elif et == "status":
                if not checking_reference:
                    emit("status", {"message": ev.get("message") or ""})
            elif et == "session":
                final_sid = ev["cli_session_id"]
            elif et == "model" and ev.get("model"):
                used_model = str(ev["model"])
            elif et == "done":
                done_text = ev["text"]
                done_incomplete = bool(ev.get("incomplete"))
                done_rc = ev.get("returncode")
                final_sid = ev.get("cli_session_id") or final_sid
                if ev.get("model"):
                    used_model = str(ev["model"])
            elif et == "error":
                can_retry_once = (
                    attempt == 0
                    and not chunks and done_text is None
                    and not ev.get("cancelled")
                    # 연결이 끊겼거나 이어가던 대화가 사라진 때만. 그 밖은 다시 불러도 같고 시간만 두 배로 든다
                    and ev.get("retry")
                )
                if can_retry_once:
                    attempt_sid = None
                    retry_fresh = True
                    emit("reset", {})
                    emit("status", {"message": "이어가던 대화를 찾지 못해 다시 보낼 수 있는지 확인하는 중이에요…" if ev["retry"] == "session_lost"
                                    else "연결이 잠시 끊겨 다시 보낼 수 있는지 확인하는 중이에요…"})
                    break
                report_error(job, safe_error(materials, ev), "" if job.answer_only or checking_reference else "".join(chunks))
                return None
        if not retry_fresh:
            break

    boundary.ensure_active(job)
    if done_text is None or done_incomplete or done_rc or not (done_text or "").strip():
        partial = done_text or "".join(chunks)
        inc_reason = "exit_nonzero" if done_rc else ("incomplete" if partial.strip() else "empty")
        inc_patch = v3_reply_guard.remember_ask(v3_reply_guard.make_incomplete_patch(
            user_msg,
            partial_text="" if job.answer_only or checking_reference else partial,
            returncode=done_rc,
            reason=inc_reason,
        ), job.body)
        saved_inc_chat = boundary.append_chat(job, scope_key, agent_id, None, user_msg, "", [inc_patch], context_token=job.context_token)
        emit(
            "done",
            {
                "run_id": run_id,
                "text": "",
                "patches": [inc_patch],
                "chat": v3_decisions.strip_pending_compare_from_chat(saved_inc_chat),
                "incomplete": True,
            },
        )
        return None
    if checking_reference:
        emit("status", {"stage": "checking", "message": "참고 글과 겹치는 표현을 확인하고 있어요."})
        if repeated_reference(materials, done_text):
            # 첫 응답은 노출·저장하지 않는다. 한 편의 새 초안만 기존 한 차례 재작성 안에서 복구한다.
            from ai_run import reference_revision
            if replacement := reference_revision.replace_copy(job, done_text, used_model):
                return replacement
            report_error(job, {"message": _COPIED})
            return None
    return types.SimpleNamespace(done_text=done_text, final_sid=final_sid, used_model=used_model)
