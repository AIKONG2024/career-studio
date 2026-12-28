"""대화 · AI 초안 받기 · 숫자 확인 · 내보내기 · 겹침 검사 · 글의 결정."""
import json
import urllib.parse

import bg_runs
import conflict as v3_conflict
import decisions as v3_decisions
import overlap as v3_overlap
import pdf_gen as v3_pdf
import routes
from extract import _extract_source_attachments_text
from http_base import HEADER_NAME, HEADER_VALUE, ApiError
import number_check as v3_numbers
import proposals as v3_proposals
import proposal_evidence


def chat_get(req, method, segs, query):
    db = req.server.db
    skey = (query.get("key") or [""])[0]
    return req.send_json(200, v3_decisions.strip_pending_compare_from_chat(db.get_chat(skey)))


def chat_pin(req, method, segs, query):
    body = req._read_json()
    key, mid = body.get("scope_key"), body.get("message_id")
    if not all(isinstance(s, str) and s.strip() for s in (key, mid)) or type(body.get("pinned")) is not bool:
        raise ApiError(400, "bad_request", "고정할 대화와 내 말을 확인해 주세요.")
    try:
        result = req.server.db.pin_chat(key, mid, body["pinned"])
    except KeyError:
        raise ApiError(404, "not_found", "이 대화에서 직접 쓴 말만 고정할 수 있어요.")
    except ValueError as exc:
        raise ApiError(400, "pin_limit", str(exc))
    return req.send_json(200, result)


def chat_reset(req, method, segs, query):
    db = req.server.db
    skey = (query.get("key") or [""])[0]
    if not skey:
        raise ApiError(400, "bad_request", "비울 대화를 골라 주세요.")
    try:
        cleared = req.server.bg_runs.reset_idle(skey, db.reset_chat)
    except bg_runs.RunConflictError as exc:
        raise ApiError(409, "run_in_progress", "답을 기다리거나 먼저 중단한 뒤 대화를 비워 주세요.",
                       extra={"run": exc.existing})
    return req.send_json(200, cleared)


def proposals_pending(req, method, segs, query):
    db = req.server.db
    skey = (query.get("key") or [""])[0]
    items = v3_proposals.list_pending_proposals(
        db, skey, attachment_extractor=_extract_source_attachments_text
    )
    if items:
        chat_rec = db.get_chat(skey)
        msg_meta = {
            str(m.get("id") or ""): (str(m.get("agent") or ""), str(m.get("model") or ""))
            for m in (chat_rec.get("messages") or [])
            if isinstance(m, dict) and m.get("role") == "assistant"
        }
        chat_agent = str(chat_rec.get("agent") or "")
        for it in items:
            m_agent, m_model = msg_meta.get(str(it.get("message_id") or ""), ("", ""))
            if m_model:
                it["model"] = m_model
                it["agent"] = m_agent or chat_agent
    return req.send_json(200, {"items": items})


def proposals_evidence(req, method, segs, query):
    if query:
        raise ApiError(400, "bad_request", "대화 키와 제안 번호는 요청 본문으로만 보내 주세요.")
    return req.send_json(200, proposal_evidence.read(req.server.db, req._read_json()))


def proposals_decide(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    try:
        res = v3_proposals.decide_proposal(
            db,
            scope_key=b.get("scope_key") or "",
            message_id=b.get("message_id") or "",
            proposal_id=b.get("proposal_id") or "",
            action=b.get("action") or "",
            edited_data=b.get("edited_data"),
            choice=b.get("choice") or "",
            expected_updated_at=b.get("expected_updated_at") or "",
            plan_changes=b.get("plan_changes"),
        )
        # 받거나 버린 초안을 두고 '초안이 왔어요'가 다른 화면에 계속 떠 있지 않게 한다
        req.server.bg_runs.ack_scope(b.get("scope_key") or "")
        return req.send_json(200, res)
    except v3_conflict.ConflictError as e:
        return req.send_json(409, {"code": "conflict", "error": str(e), "current": e.current})
    except v3_proposals.ProposalConflictError as e:
        raise ApiError(409, "proposal_conflict", str(e))
    except v3_proposals.ProposalAccessError as e:
        raise ApiError(403, "proposal_forbidden", str(e))


def proposals_undo_state(req, method, segs, query):
    db = req.server.db
    skey = (query.get("scope_key") or [""])[0]
    return req.send_json(200, v3_proposals.get_proposal_undo(db, skey))


def proposals_undo(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    try:
        return req.send_json(
            200,
            v3_proposals.undo_proposal(
                db,
                scope_key=b.get("scope_key") or "",
                undo_id=b.get("undo_id") or "",
            ),
        )
    except v3_proposals.ProposalUndoExpiredError as e:
        raise ApiError(409, "undo_expired", str(e))


def numbers_check(req, method, segs, query):
    db = req.server.db
    return req.send_json(
        200,
        v3_numbers.check_for_request(
            db, req._read_json(), attachment_extractor=_extract_source_attachments_text
        ),
    )


def _preview(html_doc):
    """PDF용 파일 경로는 로컬 미리보기 주소로 바꾼다. 서류 본문은 건드리지 않는다."""
    head, separator, body = html_doc.partition("</head>")
    if separator:
        font = v3_pdf.base_pdf.FONT_PATH.resolve().as_uri()
        head = head.replace(font, "/fonts/PretendardVariable.woff2")
        head = head.replace("font-src file: data:", "font-src 'self' data:")
    return (head + separator + body).encode("utf-8")


def export(req, method, segs, query):
    db = req.server.db
    kind, oid = segs[1], segs[2]
    omit_profile = (query.get("omit_profile") or [""])[0] == "1"
    omit_credentials = (query.get("omit_credentials") or [""])[0] == "1"
    if omit_profile or omit_credentials:
        from bundle_export import ExportView
        db = ExportView(db, omit_profile=omit_profile, omit_credentials=omit_credentials)
    # 무거운 PDF · 묶음 만들기는 POST 로만. 다만 이미 만들어 둔 Mac 앱은 내려받기를 GET 에 스튜디오 머리말을 붙여 부르므로
    # (tools/studio/macos/CareerStudioApp.swift 의 promptAndDownload), 그 머리말이 있는 GET 은 받는다(다른 화면은 이 머리말을 붙일 수 없다)
    downloads = ("resume-pdf", "portfolio-pdf", "record-pdf", "record-docx", "record-txt", "resume-docx",
                 "cover-docx", "cover-pdf", "cover-txt", "portfolio-pptx", "bundle")
    if kind in downloads and method != "POST" and req.headers.get(HEADER_NAME) != HEADER_VALUE:
        return req.send_bytes(
            405,
            json.dumps(
                {
                    "error": "PDF와 지원서 한 벌 내보내기는 POST 요청으로만 할 수 있어요.",
                    "code": "method_not_allowed",
                },
                ensure_ascii=False,
            ).encode("utf-8"),
            "application/json; charset=utf-8",
            [("Allow", "POST")],
        )
    if kind == "bundle":
        import bundle_export as v3_bundle  # noqa: E402

        try:
            include = (query.get("include") or [""])[0]
            if include:
                zip_bytes, zip_name, names = v3_bundle.build_application_bundle_zip(
                    db, oid, v3_pdf, include=include.split(","), editable=(query.get("editable") or [""])[0] == "1",
                    cover_pdf=(query.get("cover_pdf") or [""])[0] == "1")
            else:
                zip_bytes, zip_name, names = v3_bundle.build_application_bundle_zip(db, oid, v3_pdf)
        except RuntimeError as e:
            raw_msg = str(e)
            err_msg = (
                raw_msg
                if ("인쇄(" in raw_msg or "Ctrl+P" in raw_msg)
                else (
                    "%s 대신 개별 서류의 '미리보기'에서 브라우저의 인쇄(Mac은 ⌘P, 윈도우는 Ctrl+P)로 PDF로 저장할 수 있어요."
                    % raw_msg
                )
            )
            raise ApiError(503, "pdf_render_failed", err_msg)
        fn = urllib.parse.quote(zip_name, safe="")
        return req.send_bytes(
            200,
            zip_bytes,
            "application/zip",
            [
                ("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn),
                ("X-Bundle-File-Count", str(len(names))),
            ],
        )
    out = db.get_output(oid)
    if not out:
        raise KeyError("서류를 찾을 수 없어요.")
    tgt = db.get_target_detail(out["target_id"])
    if kind in ("cover-docx", "cover-txt", "cover-html", "cover-pdf", "resume-docx", "portfolio-pptx"):
        import bundle_export
        import editable
        doc_type, ext = kind.split("-")
        if out["kind"] != doc_type:
            raise ValueError("고른 서류와 파일 형식이 맞지 않아요.")
        if doc_type == "cover":
            covers = tgt["outputs"]
            label = "자소서"
            if ext == "html":
                return req.send_bytes(200, _preview(editable.render_cover_html(db, tgt, covers)), "text/html; charset=utf-8")
            if ext == "pdf":
                try:
                    data = v3_pdf.html_to_pdf_bytes(editable.render_cover_html(db, tgt, covers))
                except RuntimeError as exc:
                    raise ApiError(503, "pdf_unavailable", str(exc))
            elif ext == "txt":
                data = editable.render_cover_text(covers).encode("utf-8-sig")
            else:
                data = editable.render_cover_docx(db, tgt, covers)
        elif doc_type == "resume":
            data = editable.render_resume_docx(db, tgt, out)
            label = "이력서"
        else:
            data = editable.render_portfolio_pptx(db, tgt, out)
            label = "포트폴리오"
        mime = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                "pdf": "application/pdf", "txt": "text/plain; charset=utf-8"}[ext]
        name = bundle_export.make_doc_filename(tgt["company"], label, ext)
        return req.send_bytes(200, data, mime, [("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name, safe=""))])
    if kind in ("record-html", "record-pdf", "record-docx", "record-txt"):
        import osutil
        import records
        import record_flow
        if out["kind"] not in record_flow.LABELS:
            raise ValueError("경력기술서나 프로젝트 정리를 선택해 주세요.")
        ext = kind.split("-")[1]
        if ext == "html":
            return req.send_bytes(200, _preview(records.render_record_html(db, tgt, out)), "text/html; charset=utf-8")
        if ext == "pdf":
            try:
                data = v3_pdf.html_to_pdf_bytes(records.render_record_html(db, tgt, out))
            except RuntimeError as exc:
                raise ApiError(503, "pdf_unavailable", str(exc))
            mime = "application/pdf"
        elif ext == "docx":
            data = records.render_record_docx(db, tgt, out)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            data = records.render_record_text(tgt, out).encode("utf-8-sig")
            mime = "text/plain; charset=utf-8"
        name = "%s_%s.%s" % (osutil.safe_filename(tgt["company"], "서류"), record_flow.LABELS[out["kind"]], ext)
        return req.send_bytes(200, data, mime, [("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name, safe=""))])
    if kind in ("resume-html", "resume-pdf"):
        html_doc = v3_pdf.render_resume_html(db, tgt, out)
        if kind == "resume-html":
            return req.send_bytes(200, _preview(html_doc), "text/html; charset=utf-8")
        import osutil
        try:
            pdf_bytes = v3_pdf.html_to_pdf_bytes(html_doc)
        except RuntimeError as e:
            raise ApiError(503, "pdf_unavailable", str(e))
        safe_co = osutil.safe_filename(tgt["company"], "서류")
        fn = urllib.parse.quote("%s_이력서.pdf" % safe_co, safe="")
        return req.send_bytes(200, pdf_bytes, "application/pdf", [("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)])
    if kind in ("portfolio-html", "portfolio-pdf"):
        html_doc = v3_pdf.render_portfolio_html(db, tgt, out)
        if kind == "portfolio-html":
            return req.send_bytes(200, _preview(html_doc), "text/html; charset=utf-8")
        import osutil
        try:
            pdf_bytes = v3_pdf.html_to_pdf_bytes(html_doc)
        except RuntimeError as e:
            raise ApiError(503, "pdf_unavailable", str(e))
        safe_co = osutil.safe_filename(tgt["company"], "서류")
        fn = urllib.parse.quote("%s_포트폴리오.pdf" % safe_co, safe="")
        return req.send_bytes(200, pdf_bytes, "application/pdf", [("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)])
    raise routes.not_found()


def portfolio_themes(req, method, segs, query):
    """미리보기와 PDF가 색을 한 곳에서 읽는다."""
    names = ("accent-navy", "clean-light", "editorial-paper", "slate-dark", "tomoshibi")
    return req.send_json(200, dict(v3_pdf._resolve_portfolio_theme(k) for k in names))


def korean_review(req, method, segs, query):
    import korean_desk
    b = req._read_json()
    text = b.get("text")
    kind = b.get("kind", "cover")
    if not isinstance(text, str) or len(text) > 80000 or kind not in ("career", "project", "cover", "portfolio", "resume"):
        raise ValueError("점검할 글과 서류 종류를 확인해 주세요. 한 번에 8만 자까지 살펴볼 수 있어요.")
    return req.send_json(200, {"items": korean_desk.review(text, kind)})


def overlap_check(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    oid = str(b.get("output_id") or "").strip()
    has_text = "text" in b and b.get("text") is not None
    text_val = str(b.get("text") or "") if has_text else ""
    ctx_texts = []
    if oid:
        out = db.get_output(oid)
        if not out:
            raise KeyError("서류를 찾을 수 없어요.")
        if not has_text:
            text_val = v3_overlap.extract_output_text(out)
        if out.get("title"):
            ctx_texts.append(str(out["title"]))
        tgt = db.get_target_detail(out["target_id"])
        if tgt and tgt.get("posting_text"):
            ctx_texts.append(str(tgt["posting_text"]))
    res = v3_overlap.check_text(req.server.overlap_root(db), text_val, context_texts=ctx_texts)
    if oid:
        res["output_id"] = oid
    return req.send_json(200, res)


def decision_types(req, method, segs, query):
    db = req.server.db
    oid = (query.get("output_id") or [""])[0]
    title = (query.get("title") or [""])[0]
    selected_dec_id = ""
    saved_plan = None
    if oid:
        _out = db.get_output(oid)
        if _out:
            if not title:
                title = _out.get("title") or ""
            _oc = _out.get("content") or {}
            selected_dec_id = str(_oc.get("decision_type_id") or "").strip()
            if isinstance(_oc.get("cover_plan"), dict):
                saved_plan = _oc.get("cover_plan")
    res = v3_decisions.list_types_for_question(title)
    res["selected_decision_type_id"] = selected_dec_id
    res["saved_plan"] = saved_plan
    res["compare_stats"] = v3_decisions.get_compare_stats(db)
    return req.send_json(200, res)


ROUTES = [
    ('GET', r"chat", chat_get),
    ('DELETE', r"chat", chat_reset),
    ('POST', r"chat/pin", chat_pin),
    ('GET', r"chat/proposals/pending", proposals_pending),
    ('POST', r"chat/proposals/evidence", proposals_evidence),
    ('POST', r"chat/proposals/decide", proposals_decide),
    ('GET', r"chat/proposals/undo", proposals_undo_state),
    ('POST', r"chat/proposals/undo", proposals_undo),
    ('POST', r"chat/numbers-check", numbers_check),
    ('GET', r"export/[^/]+/[^/]+", export),
    ('POST', r"export/[^/]+/[^/]+", export),
    ('GET', r"portfolio/themes", portfolio_themes),
    ('POST', r"korean/review", korean_review),
    ('POST', r"overlap/check", overlap_check),
    ('GET', r"decisions/types", decision_types),
]
