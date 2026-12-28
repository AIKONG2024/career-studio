"""지원할 곳 · 공고 주소로 만들기 · 기업 자료 · 서류."""
import pathlib

import ai as v3_ai
import application_level as v3_application_level
import request_model
import research_notes
import intel as v3_intel
import intel_run as v3_intel_run
import log_util as v3_log
import outbound as v3_outbound
import posting_parser as v3_pp
import posting_review
from extract import _extract_source_attachments_text, _extract_uploaded_text
from http_base import MAX_BIN_BODY, ApiError

ROOT = pathlib.Path(__file__).resolve().parents[3]


def target_list(req, method, segs, query):
    db = req.server.db
    items = db.list_targets()
    if (query.get("brief") or [""])[0] == "1":
        items = [_brief_target(t) for t in items]
    return req.send_json(200, {"items": items})


def _brief_target(t: dict) -> dict:
    """목록 카드에 지원 결정, 기업 분석 요약 지표와 전략 한 줄을 보여 준다."""
    detail_fields = ("posting_text", "collected", "intel", research_notes.FIELD)
    brief = {k: v for k, v in t.items() if k not in detail_fields}
    intel = t.get("intel")
    strategy = intel.get("strategy") if isinstance(intel, dict) else None
    line = strategy.get("one_sentence") if isinstance(strategy, dict) else None
    brief["intel"] = {"strategy": {"one_sentence": line}} if line else None
    return brief


def target_create(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    if "posting_review" in b:
        return req.send_json(200, posting_review.save(db, b))
    return req.send_json(200, db.create_target(
        company=b.get("company") or "",
        role=b.get("role") or "",
        deadline=b.get("deadline") or "",
        url=b.get("url") or "",
        posting_text=b.get("posting_text") or "",
        questions_raw=b.get("questions_raw") or "",
        application_level=b.get("application_level", ""),
        user_research_notes=b.get(research_notes.FIELD, ""),
    ))


def posting_preview(req, method, segs, query):
    return req.send_json(200, posting_review.preview(req, req._read_json()))


def posting_image(req, method, segs, query):
    import posting_ocr
    raw = req._read_raw(8 * 1024 * 1024)
    try:
        result = posting_ocr.read_image(raw)
    except ValueError as exc:
        raise ApiError(422, "unreadable_image", str(exc)) from None
    return req.send_json(200, result)


def posting_edit(req, method, segs, query):
    import conflict
    db, tid = req.server.db, segs[1]
    if method == "GET":
        return req.send_json(200, posting_review.reopen(db, tid))
    body = req._read_json()
    runs = getattr(req.server, "bg_runs", None)
    if runs and any(job.get("target_id") == tid for job in runs.list_runs()["active"]):
        raise ApiError(409, "in_progress", "이 지원서의 진행 중인 작업이 끝나면 공고를 반영해 주세요.")
    try:
        handle = posting_review.undo if body.get("undo") is True else None
        updated = handle(db, tid, body) if handle else posting_review.save(db, body, tid)
    except conflict.ConflictError as exc:
        return req.send_json(409, {"code": "conflict", "error": str(exc), "current": exc.current})
    return req.send_json(200, updated)


def from_url_status(req, method, segs, query):
    # 로컬 실행 파일 유무만 확인한다. 공고나 외부 사이트를 열지 않는다.
    return req.send_json(200, v3_intel.research_browser.status())


def from_url(req, method, segs, query):
    db = req.server.db
    b = req._read_json()
    level = v3_application_level.validate(b.get("application_level", ""))
    metadata = {"application_level": level} if level else {}
    notes = research_notes.validate(b.get(research_notes.FIELD, ""))
    if notes:
        metadata[research_notes.FIELD] = notes
    url = (b.get("url") or "").strip()
    company = (b.get("company") or "").strip()
    role = (b.get("role") or "").strip()
    deadline = (b.get("deadline") or "").strip()
    posting_text = (b.get("posting_text") or "").strip()
    questions_raw = (b.get("questions_raw") or "").strip()
    if url and not posting_text:
        try:
            # 승인 전에는 주소의 모양만 본다(이름을 인터넷에 물어보지 않는다). 사설망 검사는 승인 뒤 받을 때 다시 한다
            url = v3_intel.exp_fetch.check_url(url, resolve=None)
        except Exception:
            raise ApiError(
                400,
                "bad_url",
                "주소가 올바르지 않아요. http:// 또는 https://로 시작하는 공고 주소를 넣어 주세요.",
            )
    choice_kw = request_model.request_options(b)
    _needs_outbound = v3_outbound.from_url_needs_approval(b)
    if _needs_outbound:
        approval = req._require_outbound_approval(
            "new_target",
            url=url,
            company=company,
            role=role,
            posting_text=posting_text,
            user_research_notes=notes,
            collect_intel=bool(b.get("collect_intel", True)),
            **choice_kw,
        )
    steps = []

    def read_identity(title="", meta=None, *, plan=False):
        dest = approval["destination"]
        if not req.server.approvals.is_approved("new_target", "new", approval["digest"]):
            steps.append("AI 전송 승인이 취소되어 공고 원문에서 확인한 정보만 남겼어요.")
            return {}
        if not dest.get("installed"):
            steps.append("선택한 AI에 연결할 수 없어 공고 원문에서 확인한 정보만 남겼어요.")
            return {}
        try:
            result = v3_ai.extract_posting_identity_ai(
                url or "", title, posting_text, meta or {}, company, role, dest["agent_id"],
                db.session_workdir("posting_id"), include_research=plan, destination=dest, owner=req.server.bg_runs)
        except Exception:
            result = {}
        if not req.server.approvals.is_approved("new_target", "new", approval["digest"]):
            steps.append("공고를 읽는 동안 승인을 취소해 AI가 읽은 내용은 반영하지 않았어요.")
            return {}
        if not result or not any(result.values()):
            steps.append("AI 판독을 마치지 못했어요. 공고에서 읽은 회사명과 직무를 확인해 주세요.")
        elif any(given and result.get(k) and result[k].strip() != given.strip()
                 for k, given in (("company", company), ("role", role), ("deadline", deadline))):
            steps.append("AI가 다르게 읽은 부분이 있어요. 먼저 입력하거나 공고에서 읽은 값은 유지했어요.")
        return result

    fetched = None
    research_priorities = None
    if url and not posting_text:
        try:
            fetched = v3_intel.fetch_posting_from_url(url, browser=approval["browser"])
        except Exception as fe:
            v3_log.log_info(
                getattr(req.server, "logger", None),
                "[from-url] fetch failed: %s" % type(fe).__name__,
                extra_roots=(ROOT, db.root),
            )
            is_no_browser = not approval["browser"]
            hint_msg = (
                "Aside, Chrome, Edge를 찾지 못했어요. 설치 후 다시 시도하거나 아래에 회사 이름·공고 본문을 붙여 넣어 주소를 보존한 채 등록할 수 있어요. 주소를 빼려면 '주소 없이 만들기'를 눌러 주세요."
                if is_no_browser
                else "이 공고 주소에서 내용을 받아오지 못했어요(로그인이 필요하거나 막힌 페이지일 수 있어요). 아래에 회사 이름이나 공고 본문을 넣어 주소를 보존한 채 등록하거나, 원하면 '주소 없이 만들기'를 눌러 주세요."
            )
            if not is_no_browser and isinstance(fe, v3_intel.research_browser.BrowserError):
                hint_msg = str(fe) + " 주소는 남겨 두고 아래에 공고를 직접 입력할 수 있어요."
            return req.send_json(200, {
                "needs_confirm": True,
                "fetch_failed": True,
                **v3_intel.research_browser.status(),
                "extracted": {
                    **metadata,
                    "url": url,
                    "company": company,
                    "role": role,
                    "deadline": deadline,
                    "posting_text": "",
                    "questions_raw": questions_raw,
                    "hint": hint_msg,
                },
            })
        company = company or fetched.get("company") or ""
        role = role or fetched.get("posting") or ""
        deadline = deadline or fetched.get("deadline") or ""
        posting_text = fetched.get("text") or ""
        # 1차 규칙 추출 신뢰도가 낮거나 회사명·직무 중 하나가 비어 있으면 초경량 AI 보조 판독 1회 실행
        if (fetched.get("confidence") != "high" or not company or not role) and len(posting_text) >= 120:
            ai_id = read_identity(fetched.get("title_raw") or "", fetched.get("meta"),
                                  plan=bool(b.get("collect_intel", True)))
            research_priorities = ai_id.get("research_priorities")
            if ai_id.get("company") and (not company or v3_pp.is_invalid_company(company)):
                company = ai_id["company"]
            if ai_id.get("role") and (not role or v3_pp.is_invalid_role(role, company)):
                role = ai_id["role"]
            if ai_id.get("deadline") and not deadline:
                deadline = ai_id["deadline"]
        # 최종 뒤바뀜·노이즈 교정
        _, _, _ps, _ss = v3_pp._host_info(url)
        _hstem = _ss if _ps in ("greetinghr", "ninehire", "recruiter", "oopy", "notion") and _ss else _ps
        company, role = v3_pp.validate_and_fix_pair(
            company, role, host_stem=_hstem, og_site_name=(fetched.get("meta") or {}).get("og_site_name") or ""
        )
        if not questions_raw and fetched.get("questions_detected"):
            questions_raw = "\n".join(fetched["questions_detected"])
        steps.append("공고 링크에서 '%s · %s' (%s자) 추출 완료" % (company or "회사명 확인", role or "직무 확인", format(len(posting_text), ",")))
    elif posting_text and (not company or not role):
        # 사용자가 공고 본문을 직접 붙여 넣은 경우에도 회사명·직무·마감일을 자동 추출해 채운다
        parsed_p = v3_pp.extract_posting_metadata(url or "", {"title": "", "text": posting_text, "meta": {}, "pasted": True})
        company = company or parsed_p.get("company") or ""
        role = role or parsed_p.get("posting") or ""
        deadline = deadline or parsed_p.get("deadline") or ""
        if (not company or not role) and len(posting_text) >= 80:
            ai_id = read_identity()
            company = company or ai_id.get("company") or ""
            role = role or ai_id.get("role") or ""
            deadline = deadline or ai_id.get("deadline") or ""
        if not questions_raw and parsed_p.get("questions_detected"):
            questions_raw = "\n".join(parsed_p["questions_detected"])
    # 링크에서 회사명을 정확히 못 뽑았으면 '새 기업'으로 엉뚱한 기사를 수집하지 않고 1줄 확인을 요청한다
    _, _, _ps2, _ss2 = v3_pp._host_info(url) if url else ("", "", "", "")
    _hstem2 = _ss2 if _ps2 in ("greetinghr", "ninehire", "recruiter", "oopy", "notion") and _ss2 else _ps2
    if ((url or posting_text) and not (b.get("company") or "").strip()
            and (v3_pp.is_invalid_company(company, _hstem2) or v3_ai._identity_company_conflict(posting_text))):
        return req.send_json(200, {
            "needs_confirm": True,
            "extracted": {
                **metadata,
                "url": url,
                "company": "",
                "role": role,
                "deadline": deadline,
                "posting_text": posting_text,
                "questions_raw": questions_raw,
                "hint": "회사 이름을 확인해 주세요. 지원 직무와 마감일도 여기서 고칠 수 있어요.",
            },
        })
    det = db.create_target(company=company or "새 기업", role=role, deadline=deadline, url=url,
                           posting_text=posting_text, questions_raw=questions_raw, application_level=level,
                           user_research_notes=notes)
    if _needs_outbound:
        _tpv = v3_outbound.build_preview(
            db, req.server.approvals, "target", det["id"],
            att_extractor=_extract_source_attachments_text,
            **choice_kw,
        )
        _needs_outbound = req.server.approvals.is_approved("new_target", "new", approval["digest"])
        if _needs_outbound and v3_outbound.covers(approval, _tpv):
            req.server.approvals.transfer_new_target(det["id"], _tpv["digest"], _tpv["title"], _tpv["destination"]["agent_id"])
        else:
            req.server.approvals.revoke("new_target", "new")
            _needs_outbound = False
    dropped = det.get("questions_dropped", 0)
    if dropped:
        steps.append("문항이 많아 뒤의 %d개는 넣지 못했어요" % dropped)
    steps.append("공고를 저장했어요. 서류에 쓸 경험은 직접 고를 수 있어요.")
    collected = None
    # 기업 자료 모으기는 바깥 사이트를 부르는 일이라, 위에서 승인을 거친 요청일 때에만 한다(승인을 묻지 않은 길로는 모으지 않는다).
    # 회사 이름이 아직 없는 것으로 치는 이름은 outbound.py 한 곳(NO_COMPANY_NAMES)에 둔다
    if _needs_outbound and bool(b.get("collect_intel", True)) and det["company"] not in v3_outbound.NO_COMPANY_NAMES:
        try:
            _ai_researcher = req._ai_web_researcher(det["id"], _tpv) if hasattr(req, "_ai_web_researcher") else None
            _col_kw = {"ai_researcher": _ai_researcher} if _ai_researcher is not None else {}
            collected, _ = v3_intel_run.collect(req.server, db, det["id"], research_priorities=research_priorities,
                                                browser=approval["browser"], planner=req._research_planner(det["id"], _tpv),
                                                **_col_kw)
            c = collected["counts"]
            steps.append(collected.get("empty_reason") or
                         "회사 공식 페이지 %d건 · 외부 본문 %d건 · 검색 요약 %d건 · 이전 자료 %d건" %
                         (c.get("official_pages", 0), c.get("external_pages", c.get("fetched_pages", 0)),
                          c.get("summaries", 0), c.get("previous", 0)))
            if collected.get("unsafe_skipped"):
                steps.append("안전 검사에서 주소 %d개를 빼고 읽지 않았어요" % collected["unsafe_skipped"])
        except v3_intel_run.Cancelled as e:
            steps.append(str(e))
        except Exception:
            steps.append("기업 자료를 모두 읽지 못했어요. 기업 분석 화면에서 다시 모을 수 있어요.")
    target = db.get_target_detail(det["id"])
    if dropped:
        target["questions_dropped"] = dropped
    return req.send_json(200, {"target": target, "collected": collected, "steps": steps})


def target_get(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    det = db.get_target_detail(tid)
    if not det:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    return req.send_json(200, det)


def target_put(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    import conflict as v3_conflict
    try:
        return req.send_json(200, db.update_target(tid, req._read_json(), sync_docs=True))
    except v3_conflict.ConflictError as ce:
        return req.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})


def target_result_put(req, method, segs, query):
    db = req.server.db
    import conflict as v3_conflict
    b = req._read_json()
    try:
        return req.send_json(200, db.set_target_result(segs[1], b.get("result"), b.get("interview_date"), b.get("seen")))
    except v3_conflict.ConflictError as ce:
        return req.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})


def target_delete(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    return req.send_json(200, db.delete_target(tid))


def collect_intel(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    b = req._read_json()
    approval = req._require_outbound_approval("target", tid, **request_model.request_options(b))
    try:
        _ai_researcher = req._ai_web_researcher(tid, approval) if hasattr(req, "_ai_web_researcher") else None
        _col_kw = {"ai_researcher": _ai_researcher} if _ai_researcher is not None else {}
        col, run_id = v3_intel_run.collect(req.server, db, tid, browser=approval["browser"],
                                           planner=req._research_planner(tid, approval),
                                           **_col_kw)
    except v3_intel_run.Cancelled as e:
        raise ApiError(409, "cancelled", str(e))
    return req.send_json(200, {"collected": col, "target": db.get_target_detail(tid), "run_id": run_id})


def intel_source_add(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    full_ctype = req.headers.get("Content-Type") or ""
    if full_ctype.split(";")[0].strip().lower() == "multipart/form-data":
        import email.parser as _ep
        import email.policy as _epol

        raw_mp = req._read_raw(MAX_BIN_BODY)
        header_bytes = ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % full_ctype).encode("latin-1", "replace")
        msg = _ep.BytesParser(policy=_epol.default).parsebytes(header_bytes + raw_mp)
        mp_title = ""
        mp_url = ""
        mp_filename = ""
        mp_file_bytes = None
        for part in msg.iter_parts():
            field_name = part.get_param("name", header="content-disposition")
            if field_name == "file":
                mp_filename = part.get_filename() or "upload.txt"
                mp_file_bytes = part.get_payload(decode=True) or b""
            elif field_name == "title":
                mp_title = (part.get_payload(decode=True) or b"").decode("utf-8", "replace").strip()
            elif field_name == "url":
                mp_url = (part.get_payload(decode=True) or b"").decode("utf-8", "replace").strip()
        if mp_file_bytes is None or len(mp_file_bytes) == 0:
            raise ApiError(400, "missing_file", "올릴 파일을 골라 주세요.")
        ext_res = _extract_uploaded_text(mp_filename, mp_file_bytes)
        col = v3_intel.add_user_intel_source(
            db,
            tid,
            title=mp_title or ext_res["filename"],
            text=ext_res["text"],
            url=mp_url,
            orig_filename=ext_res["filename"],
        )
        return req.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})
    b = req._read_json()
    col = v3_intel.add_user_intel_source(
        db,
        tid,
        title=b.get("title") or "",
        text=b.get("text") or "",
        url=b.get("url") or "",
    )
    return req.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})


def intel_source_from_url(req, method, segs, query):
    """사용자가 넣은 주소를 승인에 적힌 브라우저로 읽어 '내가 넣은 자료'로 넣는다."""
    db = req.server.db
    tid = segs[1]
    b = req._read_json()
    urls = v3_intel.typed_urls(b.get("urls"))
    approval = req._require_outbound_approval("target", tid, **request_model.request_options(b))
    try:
        opts = {"confirm_home": True} if b.get("confirm_home") is True else {}
        results, run_id = v3_intel_run.read_urls(req.server, db, tid, urls, approval["browser"], **opts)
    except v3_intel_run.Cancelled as e:
        raise ApiError(409, "cancelled", str(e))
    det = db.get_target_detail(tid) or {}
    return req.send_json(200, {"collected": det.get("collected"), "target": det, "results": results, "run_id": run_id})


def intel_source_delete(req, method, segs, query):
    db = req.server.db
    tid, src_id = segs[1], segs[3]
    col = v3_intel.delete_user_intel_source(db, tid, src_id)
    return req.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})


def output_create(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    if not db.get_target_detail(tid):
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    b = req._read_json()
    o_kind = b.get("kind") or "cover"
    import record_flow
    if o_kind in record_flow.LABELS:
        if "source_ids" in b:
            return req.send_json(200, record_flow.start_document(db, tid, o_kind, b["source_ids"]))
        return req.send_json(200, record_flow.open_document(db, tid, o_kind))
    if o_kind not in ("cover", "resume", "portfolio"):
        raise ValueError("지원하지 않는 서류 종류예요.")
    o_title = (b.get("title") or "").strip() if o_kind == "cover" else (b.get("title") or "새 서류")
    o_content = dict(b.get("content") or {"text": ""})
    raw_sort = b.get("sort_order")
    sort_order = int(raw_sort) if raw_sort is not None else None
    out = db.create_output(
        tid, o_kind, o_title,
        b.get("limit_chars"), b.get("count_rule") or "공백 포함",
        sort_order, o_content,
    )
    return req.send_json(200, out)


def record_entry(req, method, segs, query):
    import record_flow
    db = req.server.db
    target = db.get_target_detail(segs[1])
    if not target:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    b = req._read_json()
    sid = b.get("source_id")
    include_notice = b.get("include_notice") is True
    return req.send_json(200, record_flow.seed(db, target, sid, include_notice=include_notice))


def cover_order(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    body = req._read_json()
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise ValueError("바꿀 문항 차례를 목록으로 보내 주세요.")
    expected_ids = body.get("expected_ids")
    if "expected_ids" in body and (
        not isinstance(expected_ids, list) or not all(isinstance(i, str) for i in expected_ids)
    ):
        raise ValueError("옮기기 전 문항 차례를 목록으로 보내 주세요.")
    if not db.get_target_detail(tid):
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    changed, current = db.reorder_covers(tid, ids, expected_ids)
    if not changed:
        return req.send_json(409, {
            "code": "conflict",
            "error": "그사이 문항 목록이나 차례가 바뀌었어요. 최신 순서를 확인한 뒤 다시 옮겨 주세요.",
            "current": current,
        })
    return req.send_json(200, {"ids": current})


def app_sheet(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    import app_sheet as v3_app_sheet  # noqa: E402

    return req.send_json(200, v3_app_sheet.build_app_sheet(db, tid))


def save_reference_note(req, method, segs, query):
    import conflict
    import reference_notes

    try:
        return req.send_json(200, reference_notes.save(req.server.db, segs[1], segs[3], req._read_json()))
    except conflict.ConflictError as exc:
        return req.send_json(409, {"code": "conflict", "error": "경험이나 문항이 바뀌었어요. 최신 내용을 확인한 뒤 덧붙여 주세요.",
                                   "current": exc.current})


def target_output_reference_fit(req, method, segs, query):
    import document_material
    import reference_fit
    import reference_evidence
    import reference_plan

    db = req.server.db
    tid, oid = segs[1], segs[3]
    target = db.get_target_detail(tid)
    if not target:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    output = db.get_output(oid)
    if not output or output.get("target_id") != tid:
        raise KeyError("이 지원할 곳에서 해당 문항을 찾을 수 없어요.")
    if output.get("kind") != "cover":
        raise ApiError(400, "bad_request", "자소서 문항에서만 참고 글의 적합도를 확인할 수 있어요.")
    content = output.get("content") or {}
    ids = content.get("cited_source_ids")
    if not isinstance(ids, list):
        ids = []
    linked = []
    for sid in dict.fromkeys(sid for sid in ids if isinstance(sid, str) and sid):
        if (source := db.get_source(sid)) and source.get("kind") == "experience":
            linked.append(document_material.card(source))
    plan = reference_plan.for_fit(content, linked, content.get("cover_plan"))
    view = dict(output, content=dict(content, cover_plan=plan))
    fit = reference_fit.analyze_cover_fit(
        db, target, view, linked, content.get("reference_pick"), opening=content.get("reference_opening") or "",
    )
    if fit.get("slots"):
        # 추천 후보는 이 읽기 전용 경로에서만 살핀다. 문항 선택·AI 요청·초안에는 자동으로 보태지 않는다.
        chosen = {s["id"] for s in linked}
        candidates = [document_material.card(s) for s in db.list_sources("experience") if s["id"] not in chosen]
        fit["guidance"] = reference_evidence.recommend(
            fit, linked, candidates, question=fit.get("reference_question") or output.get("title") or "", lead_id=content.get("lead_source_id") or "",
            linked_ids=target.get("linked_source_ids") or [])
        primary = content.get("lead_source_id") or (plan or {}).get("scene_source_id")
        fit["paragraph_evidence"] = reference_plan.applicable(
            (plan or {}).get(reference_plan.KEY), fit["slots"], linked, primary=primary,
            single=fit.get("single_case_question", False))
    return req.send_json(200, fit)


def target_cross_check(req, method, segs, query):
    import cross_check

    return req.send_json(200, cross_check.check_target(req.server.db, segs[1]))


def target_strategy_get(req, method, segs, query):
    import target_strategy

    return req.send_json(200, target_strategy.get_strategy(req.server.db, segs[1]))


def target_strategy_put(req, method, segs, query):
    import target_strategy

    return req.send_json(200, target_strategy.save_strategy(req.server.db, segs[1], req._read_json()))


def rebuild_docs(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    # 연결한 소스가 바뀌었을 때 기존 편집을 유지하면서 이력서/포트폴리오 동기화(scope 로 개별 초기화 지원)
    b = req._read_json()
    scope = str(b.get("scope") or "all")
    backups = db.sync_linked_sources_into_docs(
        tid, force_reset=bool(b.get("reset")), scope=scope,
        expected_updated_at=b.get("expected_updated_at"),
    )
    det = db.get_target_detail(tid)
    if det and backups:
        det["reset_backups"] = backups
    return req.send_json(200, det)


def restore_reset_doc(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    import doc_reset as v3_doc_reset  # noqa: E402

    b = req._read_json()
    try:
        res = v3_doc_reset.restore_reset_backup(
            db,
            target_id=tid,
            backup_id=b.get("backup_id") or "",
            expected_updated_at=b.get("expected_updated_at"),
            scope=b.get("scope") or "",
        )
        return req.send_json(200, res)
    except v3_doc_reset.ResetAlreadyRestoredError as e:
        raise ApiError(409, "already_restored", str(e))
    except PermissionError as e:
        raise ApiError(403, "forbidden", str(e))


def import_doc_candidates(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    import doc_transfer as v3_doc_transfer  # noqa: E402

    scope = (query.get("scope") or [""])[0]
    return req.send_json(200, v3_doc_transfer.list_import_candidates(db, tid, scope))


def import_doc(req, method, segs, query):
    db = req.server.db
    tid = segs[1]
    import doc_transfer as v3_doc_transfer  # noqa: E402

    b = req._read_json()
    res = v3_doc_transfer.import_doc_from_target(
        db,
        target_id=tid,
        source_target_id=b.get("source_target_id") or "",
        expected_updated_at=b.get("expected_updated_at"),
        expected_source_updated_at=b.get("expected_source_updated_at"),
        scope=b.get("scope") or "",
    )
    return req.send_json(200, res)


def output_put(req, method, segs, query):
    db = req.server.db
    oid = segs[1]
    import conflict as v3_conflict
    try:
        return req.send_json(200, db.update_output(oid, req._read_json()))
    except v3_conflict.ConflictError as ce:
        return req.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})


def output_focus(req, method, segs, query):
    import conflict
    import experience_choice

    try:
        return req.send_json(200, experience_choice.save(req.server.db, segs[1], req._read_json()))
    except conflict.ConflictError as exc:
        return req.send_json(409, {"code": "conflict", "error": "다른 창에서 자료나 서류가 바뀌었어요. 최신 내용을 확인하고 다시 골라 주세요.",
                                   "current": exc.current})


def output_history(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, {"items": db.output_history(segs[1])})


def output_history_restore(req, method, segs, query):
    db = req.server.db
    import conflict as v3_conflict
    b = req._read_json()
    try:
        return req.send_json(200, db.restore_output_history(segs[1], segs[3], b.get("expected_updated_at")))
    except v3_conflict.ConflictError as ce:
        return req.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})


def output_delete(req, method, segs, query):
    db = req.server.db
    oid = segs[1]
    return req.send_json(200, db.delete_output(oid))


ROUTES = [
    ('POST', r"postings/preview", posting_preview),
    ('POST', r"postings/image", posting_image),
    ('GET', r"targets/[^/]+/posting", posting_edit),
    ('PUT', r"targets/[^/]+/posting", posting_edit),
    ('POST', r"targets/[^/]+/record-entry", record_entry),
    ('GET', r"targets", target_list),
    ('POST', r"targets", target_create),
    ('GET', r"targets/from-url", from_url_status),
    ('POST', r"targets/from-url", from_url),
    ('GET', r"targets/[^/]+", target_get),
    ('PUT', r"targets/[^/]+", target_put),
    ('PUT', r"targets/[^/]+/result", target_result_put),
    ('DELETE', r"targets/[^/]+", target_delete),
    ('POST', r"targets/[^/]+/collect-intel", collect_intel),
    ('POST', r"targets/[^/]+/intel-sources", intel_source_add),
    ('POST', r"targets/[^/]+/intel-sources/from-url", intel_source_from_url),
    ('DELETE', r"targets/[^/]+/intel-sources/[^/]+", intel_source_delete),
    ('POST', r"targets/[^/]+/outputs", output_create),
    ('PUT', r"targets/[^/]+/cover-order", cover_order),
    ('GET', r"targets/[^/]+/app-sheet", app_sheet),
    ('GET', r"targets/[^/]+/outputs/[^/]+/reference-fit", target_output_reference_fit),
    ('POST', r"targets/[^/]+/outputs/[^/]+/reference-note", save_reference_note),
    ('GET', r"targets/[^/]+/cross-check", target_cross_check),
    ('GET', r"targets/[^/]+/strategy", target_strategy_get),
    ('PUT', r"targets/[^/]+/strategy", target_strategy_put),
    ('POST', r"targets/[^/]+/rebuild-docs", rebuild_docs),
    ('POST', r"targets/[^/]+/restore-reset-doc", restore_reset_doc),
    ('GET', r"targets/[^/]+/import-doc-candidates", import_doc_candidates),
    ('POST', r"targets/[^/]+/import-doc", import_doc),
    ('PUT', r"outputs/[^/]+", output_put),
    ('POST', r"outputs/[^/]+/focus", output_focus),
    ('DELETE', r"outputs/[^/]+", output_delete),
    ('GET', r"outputs/[^/]+/history", output_history),
    ('POST', r"outputs/[^/]+/history/[^/]+/restore", output_history_restore),
]
