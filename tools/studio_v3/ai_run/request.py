"""요청 검사 · 보내기 승인 · 실행 잡기. 승인이 없으면 여기서 428 로 끝난다."""
import secrets
import types

import ai as v3_ai
import ai_preflight as v3_ai_preflight
import ai_runs as v3_ai_runs
import bg_runs as v3_bg_runs
import card_split
import company_chat
import db as v3_db
import outbound as v3_outbound
from ai_run import boundary, prompt
from http_base import ApiError


def prepare(req, body: dict) -> types.SimpleNamespace:
    """이 흐름이 끝까지 들고 갈 값(job)을 만든다. body["target_id"] 는 서류의 제 지원할 곳으로 채워 둔다."""
    boundary.validate(body, sending=True)
    db: v3_db.CareerDB = req.server.db
    mode = body.get("mode") or "source_chat"
    user_msg = (body.get("message") or "").strip()

    settings = db.get_settings()
    _preflight_err = v3_ai_preflight.check_agent_installed(settings, body.get("agent"))
    if _preflight_err:
        raise ApiError(400, _preflight_err["code"], _preflight_err["error"], extra=_preflight_err)
    agent_id, _ = v3_ai_preflight.resolve_selected_agent(settings, body.get("agent"))
    # 승인은 '그 작업'의 것이어야 한다: 서류는 제 지원할 곳의 승인으로만 나가고, 대화 기록도 그 작업의 것만 쓴다.
    # (승인한 지원할 곳의 번호에 다른 지원할 곳의 서류나 대화를 끼워 보내는 길을 막는다. 2026-12-19 다시 검증)
    if mode == "source_chat":
        _own_key = "source:%s" % (body.get("source_id") or "")
        if body.get("split_mode"):
            card_split.check(db, body.get("source_id") or "")
        approval_scope = ("source", body.get("source_id") or "")
    elif mode == "target_intel":
        _appr_tid = body.get("target_id") or ""
        _own_key = company_chat.key(_appr_tid, body.get("consult"))
        approval_scope = ("target", _appr_tid)
    elif mode == "write":
        _appr_out = db.get_output(body.get("output_id") or "")
        if not _appr_out:
            raise ApiError(404, "not_found", "서류를 찾을 수 없어요.")
        boundary.validate_kind(body, _appr_out["kind"])
        _appr_tid = _appr_out.get("target_id") or ""
        if body.get("target_id") and body.get("target_id") != _appr_tid:
            raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
        _own_key = "target:%s:%s" % (_appr_tid, _appr_out["id"])
        body["target_id"] = _appr_tid      # 지원할 곳 번호를 빼고 보낸 요청도 서류의 제 지원할 곳으로 돈다(흐름을 연 뒤에 실패하지 않게)
        approval_scope = ("target", _appr_tid)
    else:
        raise ApiError(400, "bad_mode", "알 수 없는 AI 모드: %s" % mode)
    if body.get("scope_key") and body.get("scope_key") != _own_key:
        raise ApiError(400, "bad_request", "이 대화는 그 작업의 것이 아니에요.")
    scope_key = _own_key                   # 열쇠를 빼고 보낸 요청도 그 작업의 대화에 남긴다(제안을 받고 버리는 주소가 이 열쇠로 찾는다)
    bg_runs = req.server.bg_runs
    revision = bg_runs.revision(scope_key)
    receipt = req._require_outbound_approval(*approval_scope, agent=agent_id, message=user_msg, request_body=body)
    approval = None
    destination = None
    if getattr(req.server, "approvals", None) is not None:
        approval = (*approval_scope, receipt["digest"])
        destination = receipt["destination"]
    is_cover_write = mode == "write" and _appr_out["kind"] == "cover"
    # 매번 독립된 CLI 세션에서 미리 본 글만 읽도록 전송 직전의 내용을 고정한다.
    cli_sid = None
    history_tail = v3_outbound.request_history(db.get_chat(scope_key))
    inputs = prompt.prepare_inputs(req, mode, body, history_tail)
    boundary.validate_size(inputs, agent_id)
    if getattr(inputs[0].items, "reference_binding", None) and not body.get("request_key"):
        raise ApiError(409, "reference_review_required", "이 서류에 보낼 비식별 참고 원문을 확인한 뒤 다시 보내 주세요.")
    if body.get("request_key") and body["request_key"] != prompt.request_key(inputs):
        raise ApiError(409, "materials_changed", "미리 본 뒤 글이나 보낼 자료가 바뀌었어요. 목록을 다시 확인해 주세요.")

    run_id = secrets.token_hex(8)
    run_company = ""
    run_doc_kind = "source"
    run_label = ""
    if mode == "source_chat":
        _s_meta = db.get_source(body.get("source_id") or "") or {}
        run_doc_kind = "source"
        run_label = (_s_meta.get("title") or "").strip() or "경험 카드"
    elif mode == "target_intel":
        _t_meta = db.get_target_detail(body.get("target_id") or "") or {}
        run_company = (_t_meta.get("company") or "").strip()
        run_doc_kind = "intel"
        run_label = "공고와 기업 자료 대화" if body.get("consult") is True else "기업 분석"
    else:
        _t_meta = db.get_target_detail(body.get("target_id") or "") or {}
        _o_meta = db.get_output(body.get("output_id") or "") or {}
        run_company = (_t_meta.get("company") or "").strip()
        run_doc_kind = (_o_meta.get("kind") or "cover").strip()
        _raw_title = (_o_meta.get("title") or "").strip()
        if run_doc_kind == "resume":
            run_label = "맞춤 이력서"
        elif run_doc_kind == "portfolio":
            run_label = "포트폴리오"
        else:
            run_label = (_raw_title[:36] + ("…" if len(_raw_title) > 36 else "")) if _raw_title else "자소서 문항"

    try:
        handle, sub_q = bg_runs.reserve(
            run_id,
            scope_key,
            mode=mode,
            agent_id=agent_id,
            target_id=str(body.get("target_id") or ""),
            source_id=str(body.get("source_id") or ""),
            output_id=str(body.get("output_id") or ""),
            doc_kind=run_doc_kind,
            company=run_company,
            label=run_label, revision=revision,
        )
    except v3_bg_runs.ChatChangedError:
        raise ApiError(409, "materials_changed", "대화가 달라졌어요. 새 대화를 확인하고 다시 보내 주세요.")
    except v3_bg_runs.RunConflictError as ce:
        raise ApiError(409, "run_in_progress", str(ce), extra={"run": ce.existing})

    v3_ai.RUNS.register(run_id, scope_key, owner=bg_runs)
    task = "source_chat:split" if mode == "source_chat" and body.get("split_mode") else mode
    if mode == "write":
        variant = next((name for key, name in (("reader_review", "reading"), ("plan_mode", "plan"), ("compare_mode", "compare"), ("ab_mode", "ab"),
                                               ("rewrite_sentences", "rewrite")) if body.get(key)), "draft")
        task = "%s:%s" % (run_doc_kind, variant)
    run_log = v3_ai_runs.Run(v3_ai_runs.path_for(db), agent_id, task)
    before = run_log.last_seconds()  # 이번 일이 끝나 적히기 전에 읽는다
    return types.SimpleNamespace(
        db=db, mode=mode, body=body, settings=settings, agent_id=agent_id, user_msg=user_msg, scope_key=scope_key,
        is_cover_write=is_cover_write, cli_sid=cli_sid, history_tail=history_tail, run_id=run_id,
        approval=approval, destination=destination, inputs=inputs,
        bg_runs=bg_runs, handle=handle, sub_q=sub_q, run_log=run_log, before=before,
    )
