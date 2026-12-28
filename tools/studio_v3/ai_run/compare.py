"""두 방식으로 써서 견주기: (가) 결정·계획 방식과 (나) 지금 방식을 한 번씩 부르고 자리를 섞어 제안한다."""
import ai as v3_ai
import ai_cards
import decisions as v3_decisions
import proposals as v3_proposals
from ai_run import boundary, call, polish, post, retry_guard


def run(job) -> None:
    db = job.db
    mode = job.mode
    body = job.body
    agent_id = job.agent_id
    user_msg = job.user_msg
    scope_key = job.scope_key
    run_id = job.run_id
    emit = job.emit
    workdir = job.workdir
    stream_timeout = job.stream_timeout
    stream_effort = job.stream_effort
    cli_kwargs = job.cli_kwargs
    _out_c = job.inputs[0].items.cover_ctx.output
    if not v3_decisions.has_saved_plan((_out_c.get("content") or {}).get("cover_plan")):
        emit("error", {"message": "먼저 쓰기 전 계획을 받아 둔 문항에서 견주기를 쓸 수 있어요.", "cancelled": False})
        return
    if not job.inputs[0].items.cover_ctx.plan:
        emit("error", {"message": "이번 요청에 계획이 빠져서 비교하지 않았어요. 선택한 경험과 계획을 확인해 주세요.", "cancelled": False})
        return
    def _call_one_draft(prepared):
        p_txt, items = prepared
        out_txt = None
        got_model = ""
        for ev in v3_ai.stream_cli(agent_id, p_txt, workdir, run_id, None, **cli_kwargs(stream_timeout, stream_effort)):
            et = ev["type"]
            if et == "model" and ev.get("model"):
                got_model = str(ev["model"])
            elif et == "done":
                if ev.get("model"):
                    got_model = str(ev["model"])
                if ev.get("incomplete") or ev.get("returncode") or not (ev.get("text") or "").strip():
                    return None, {"message": "AI가 답을 끝내지 못했어요.", "cancelled": False}, got_model
                out_txt = ev["text"]
            elif et == "error":
                return None, call.safe_error(items, ev), got_model
        if not out_txt:
            return None, {"message": "응답을 받지 못했어요.", "cancelled": False}, got_model
        if call.repeated_reference(items, out_txt):
            return None, {"message": call._COPIED, "cancelled": False}, got_model
        _, c_patches = ai_cards.parse_v3_patches(out_txt)
        dp = next((p for p in c_patches if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict) and p["data"].get("text")), None)
        draft_text = dp["data"]["text"] if dp else ""
        draft_text = ai_cards.sanitize_source_ids_in_text(draft_text, items.source_titles).strip()
        if not draft_text:
            return None, {"message": "초안 본문을 꺼내지 못했어요.", "cancelled": False}, got_model
        # 견주기에서는 AI가 스스로 답한 것을 싣지 않는다: '쓴 뒤의 물음'은 계획 방식에만 주므로,
        # 그 답이 한쪽에만 보이면 고르기 전에 어느 쪽이 어느 방식인지 드러난다. 두 글 모두 서버가 글에서 센 값만 보인다
        ctx = items.cover_ctx
        draft_text = polish.tidy(ctx, draft_text)
        slot_obj = dict(post.marks(db, ctx, draft_text), text=draft_text)
        return slot_obj, None, got_model

    drafts = []
    for index, label in enumerate(("첫 번째", "두 번째")):
        boundary.ensure_active(job)
        emit("status", {"message": f"{label} 초안을 쓰는 중이에요 ({index + 1}/2)…"})
        blocked = retry_guard.block_message(job, input_index=index)
        boundary.ensure_active(job)
        if blocked:
            emit("error", {"message": "견주기를 멈췄어요. " + blocked, "cancelled": False})
            return
        slot, error, model = _call_one_draft(job.inputs[index])
        if error or not slot:
            error = error or {}
            call.report_error(job, {"message": error.get("message") or f"{label} 초안 생성 실패",
                                    "cancelled": bool(error.get("cancelled"))})
            return
        drafts.append((slot, model))
    (dp_slot, m1), (base_slot, m2) = drafts
    boundary.ensure_active(job)
    cmp_model = m1 or m2
    if cmp_model:
        db.record_last_used_model(agent_id, cmp_model)

    swap = v3_decisions._should_swap_compare_slots()
    if swap:
        slot_a = dict(base_slot, slot="a", label="첫 번째 글")
        slot_b = dict(dp_slot, slot="b", label="두 번째 글")
        method_map = {"a": "baseline", "b": "decision_plan"}
    else:
        slot_a = dict(dp_slot, slot="a", label="첫 번째 글")
        slot_b = dict(base_slot, slot="b", label="두 번째 글")
        method_map = {"a": "decision_plan", "b": "baseline"}

    cmp_patch = {
        "kind": "v3-cover-compare",
        "data": {
            "note": "같은 문항을 두 가지 방식으로 써서 자리를 섞었어요. 어느 쪽이 나은지 먼저 골라 주세요.",
            "slots": {"a": slot_a, "b": slot_b},
            "_method_map": method_map,
        },
    }
    if v3_ai.RUNS.is_cancelled(run_id):
        emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
        return
    stored_patches = v3_proposals.prepare_patches_for_storage(
        [cmp_patch], mode, body, db, cover_output=_out_c, materials=job.inputs[0].items,
        compared_with=job.inputs[1].items.cover_ctx)
    summary_txt = "같은 문항을 두 가지 방식으로 써서 나란히 준비했어요. 어느 방식인지는 가려 두었으니 읽고 더 나은 쪽을 골라 주세요."
    saved_chat = boundary.append_chat(job, scope_key, agent_id, None, user_msg, summary_txt, stored_patches, model=cmp_model or None,
                                context_token=job.inputs[0].items.context_token)
    visible_patches = [
        dict(p, data=v3_decisions.strip_compare_secrets(p["data"]))
        if p.get("kind") == "v3-cover-compare"
        else p
        for p in stored_patches
    ]
    done_cmp_payload = {
        "run_id": run_id,
        "text": summary_txt,
        "patches": visible_patches,
        "chat": v3_decisions.strip_pending_compare_from_chat(saved_chat),
    }
    if cmp_model:
        done_cmp_payload["model"] = cmp_model
    emit("done", done_cmp_payload)
    return
