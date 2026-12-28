"""보내기 승인 · AI 재료 미리보기 · 흐르는 답 · 실행 목록."""
import ai as v3_ai
import outbound as v3_outbound
from ai_run import prompt
from extract import _extract_source_attachments_text
from http_base import ApiError


def outbound_preview(req, method, segs, query):
    db = req.server.db
    if method == "POST":
        b = req._read_json()
        if not isinstance(b, dict):
            raise ApiError(400, "bad_request", "미리 볼 작업을 다시 확인해 주세요.")
        if "request_body" in b:
            return req.send_json(200, prompt.review_destination(req, b))
        if "recommendation" in b:
            import reference_recommend
            import doc_reference_recommend
            kind = b.get("recommendation")
            readers = {"cover": reference_recommend, "document": doc_reference_recommend}
            reader = readers.get(kind) if isinstance(kind, str) else None
            if not reader or not isinstance(b.get("materials"), dict):
                raise ApiError(400, "bad_request", "추천받을 서류를 다시 확인해 주세요.")
            pv = reader.recommend(req, b["materials"], preview_only=True)
            if (pv["scope"], pv["scope_id"]) != (b.get("scope"), b.get("scope_id")):
                raise ApiError(400, "bad_request", "처음 요청한 추천을 다시 확인해 주세요.")
            return req.send_json(200, pv)
        scope = (b.get("scope") or "").strip()
        sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
        pv = v3_outbound.build_preview(
            db,
            req.server.approvals,
            scope=scope,
            scope_id=sid,
            agent=b.get("agent"),
            ai_choice=b.get("ai_choice"),
            url=b.get("url") or "",
            company=b.get("company") or "",
            role=b.get("role") or "",
            posting_text=b.get("posting_text") or "",
            user_research_notes=b.get("user_research_notes", ""),
            collect_intel=bool(b.get("collect_intel", True)),
            att_extractor=_extract_source_attachments_text,
        )
    else:
        scope = (query.get("scope") or [""])[0].strip()
        sid = ((query.get("scope_id") or query.get("target_id") or query.get("source_id") or [""])[0]).strip()
        ci_raw = (query.get("collect_intel") or ["1"])[0].strip().lower()
        pv = v3_outbound.build_preview(
            db,
            req.server.approvals,
            scope=scope,
            scope_id=sid,
            agent=(query.get("agent") or [None])[0],
            url=(query.get("url") or [""])[0],
            company=(query.get("company") or [""])[0],
            role=(query.get("role") or [""])[0],
            collect_intel=ci_raw not in ("0", "false", "no"),
            att_extractor=_extract_source_attachments_text,
        )
    return req.send_json(200, pv)


def outbound_approve(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    scope = (b.get("scope") or "").strip()
    sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
    given_digest = str(b.get("digest") or "").strip()
    pv = v3_outbound.build_preview(
        db,
        req.server.approvals,
        scope=scope,
        scope_id=sid,
        agent=b.get("agent"),
        ai_choice=b.get("ai_choice"),
        url=b.get("url") or "",
        company=b.get("company") or "",
        role=b.get("role") or "",
        posting_text=b.get("posting_text") or "",
        user_research_notes=b.get("user_research_notes", ""),
        collect_intel=bool(b.get("collect_intel", True)),
        att_extractor=_extract_source_attachments_text,
    )
    if not given_digest or given_digest != pv["digest"]:
        raise ApiError(
            409,
            "changed",
            "보낼 곳이나 보내는 범위가 바뀌었어요. 내용을 다시 확인해 주세요.",
            extra={"preview": pv},
        )
    # 같은 지원서의 다른 문항을 쓰는 중에 승인을 교체하면 그 문항의 교열이 중단된다.
    # 기존 승인으로 하는 병렬 요청과 다른 지원서·경험의 선택은 계속 허용한다.
    if not pv["approved"] and pv["scope"] in ("target", "source"):
        owner = pv["scope"] + "_id"
        runs = getattr(req.server, "bg_runs", None)
        if runs and any(item.get(owner) == pv["scope_id"] for item in runs.list_runs()["active"]):
            raise ApiError(409, "active_destination",
                           "먼저 시작한 작업이 끝나면 이 창에서 다시 승인해 주세요. 진행 중인 작업은 그대로 이어집니다.")
    rec = req.server.approvals.approve(
        scope=pv["scope"],
        scope_id=pv["scope_id"],
        digest=pv["digest"],
        title=pv["title"],
        agent_id=pv["destination"]["agent_id"], destination=pv["destination"],
    )
    return req.send_json(200, {"approved": True, **rec})


def outbound_status(req, method, segs, query):
    return req.send_json(200, {
        "approved": req.server.approvals.list_approved(),
        "paths": v3_outbound.OUTBOUND_PATHS,
    })


def outbound_revoke(req, method, segs, query):
    b = req._read_json()
    if b.get("all"):
        req.server.approvals.clear()
        return req.send_json(200, {"revoked": True, "all": True, "remaining": 0})
    scope = (b.get("scope") or "").strip()
    sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
    if scope not in v3_outbound.SCOPES:
        raise ApiError(400, "bad_request", "취소할 작업 종류가 올바르지 않아요.")
    ok = req.server.approvals.revoke(scope, sid)
    return req.send_json(200, {
        "revoked": bool(ok),
        "remaining": len(req.server.approvals.list_approved()),
    })


def ai_preview(req, method, segs, query):
    body = req._read_json()
    return req.send_json(200, req._request_material_preview(body))


def ai_stream(req, method, segs, query):
    return req._handle_ai_stream(req._read_json())


def ai_runs(req, method, segs, query):
    return req.send_json(200, req.server.bg_runs.list_runs())


def ai_run_ack(req, method, segs, query):
    return req.send_json(200, {"ok": req.server.bg_runs.ack(segs[2])})


def ai_cancel(req, method, segs, query):
    rid = segs[2]
    c_run = v3_ai.RUNS.cancel(rid, owner=req.server.bg_runs)
    c_bg = req.server.bg_runs.mark_cancelled(rid)
    return req.send_json(200, {"cancelled": bool(c_run or c_bg)})


ROUTES = [
    ('GET', r"outbound/preview", outbound_preview),
    ('POST', r"outbound/preview", outbound_preview),
    ('POST', r"outbound/approve", outbound_approve),
    ('GET', r"outbound/status", outbound_status),
    ('POST', r"outbound/revoke", outbound_revoke),
    ('POST', r"ai/preview", ai_preview),
    ('POST', r"ai/stream", ai_stream),
    ('GET', r"ai/runs", ai_runs),
    ('POST', r"ai/runs/[^/]+/ack", ai_run_ack),
    ('POST', r"ai/cancel/[^/]+", ai_cancel),
]
