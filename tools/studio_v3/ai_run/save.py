"""제안을 보관 모양으로 바꿔 대화에 남기고 done 을 보낸다."""
import ai as v3_ai
import ai_reply_guard
import proposals as v3_proposals
import decisions
import record_flow
from ai_run import boundary


def run(job, reply, clean_text: str, patches: list) -> None:
    db = job.db
    mode = job.mode
    body = job.body
    agent_id = job.agent_id
    user_msg = job.user_msg
    scope_key = job.scope_key
    run_id = job.run_id
    emit = job.emit
    final_sid, used_model = reply.final_sid, reply.used_model
    if v3_ai.RUNS.is_cancelled(run_id):
        emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
        return
    boundary.ensure_active(job)
    request_output = getattr(getattr(job, "cover_ctx", None), "output", None)
    items = job.inputs[0].items if getattr(job, "inputs", None) else None
    patches = v3_proposals.prepare_patches_for_storage(
        patches, mode, body, db, cover_output=request_output, materials=items)
    if used_model:
        db.record_last_used_model(agent_id, used_model)
    context = getattr(job, "record_context", None) or getattr(job, "document_context", None)
    token = record_flow.context_token(*context) if context else (getattr(job, "consult_token", "") or getattr(job, "context_token", ""))
    extra = {"context_token": token, "citations": getattr(job, "citations", None)} if token else {}
    question = getattr(getattr(job, "cover_ctx", None), "question_mark", "")
    if question and not patches and ai_reply_guard.asks_for_clarification(clean_text):
        extra["reference_question"] = question
    saved_chat = boundary.append_chat(job, scope_key, agent_id, final_sid, user_msg, clean_text, patches,
                                     model=used_model or None, **extra)
    done_payload = {"run_id": run_id, "text": clean_text, "patches": patches, "chat": decisions.strip_pending_compare_from_chat(saved_chat)}
    if used_model:
        done_payload["model"] = used_model
    emit("done", done_payload)
