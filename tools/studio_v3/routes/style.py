"""합격 글 문체 선별 · 초안 평가(rlhf)."""
import rlhf as v3_rlhf
import style_corpus
import style_profile
import style_types as v3_style_types
from http_base import ApiError


def _parse_int_param(raw: str, default: int, name: str) -> int:
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ApiError(400, "bad_request", "%s 값은 숫자로 넣어 주세요." % name)


def _search_count_args(values, *, query_string=False):
    fields = ("min_chars", "max_chars", "search_count_rule")
    args = {key: values[key] for key in fields if key in values}
    for field in fields[:2]:
        if field not in args:
            continue
        raw = args[field]
        if query_string and len(raw) == 1:
            digits = raw[0]
            significant = digits.lstrip("0") or "0"
            if digits.isascii() and digits.isdecimal() and len(significant) <= 7:
                raw = int(significant)
        if type(raw) is not int or not 0 <= raw <= 1000000:
            raise ApiError(400, "bad_request", "글자 수는 0부터 1,000,000까지의 정수로 입력해 주세요.")
        args[field] = raw
    if "min_chars" in args and "max_chars" in args and args["min_chars"] > args["max_chars"]:
        raise ApiError(400, "bad_request", "최소 글자 수는 최대 글자 수보다 클 수 없어요.")
    if "search_count_rule" in args:
        rule = args["search_count_rule"]
        if query_string and len(rule) == 1:
            rule = rule[0]
        if rule not in ("공백 포함", "공백 제외", "바이트"):
            raise ApiError(400, "bad_request", "글자 수를 세는 기준을 다시 선택해 주세요.")
        args["search_count_rule"] = rule
    return args


def style_pack_status(req, method, segs, query):
    db = req.server.db
    import doc_reference_catalog
    import style_pack
    status = style_pack.status(db)
    pack_installed = style_pack.installed_root(db) is not None
    counts = doc_reference_catalog.counts(db)
    if any(counts.values()):
        status.update(doc_resume_count=counts["resume"], doc_portfolio_count=counts["portfolio"])
    return req.send_json(200, dict(
        status, installed=pack_installed or style_corpus._resolve_corpus_paths(db)[0].is_file(),
        pack_installed=pack_installed,
    ))


def style_pack_start(req, method, segs, query):
    db = req.server.db
    import style_pack
    password = req._read_json().get("password")
    def prepare():
        style_corpus.query_corpus(db, page_size=1)
        import doc_reference_catalog
        import reference_catalog
        reference_catalog.warm(db)
        doc_reference_catalog.warm(db)
    return req.send_json(200, style_pack.start(
        db, password, prepare,
        corpus_available=style_corpus._resolve_corpus_paths(db)[0].is_file(),
    ))


def reference_warm(req, method, segs, query):
    """첫 화면이 준비된 뒤에만 실행한다. 실제 조회와 같은 색인을 한 번 만들며 DB에는 쓰지 않는다."""
    import doc_reference_catalog
    import reference_catalog

    req._read_json()
    doc_reference_catalog.warm(req.server.db)
    return req.send_json(200, {"ready": reference_catalog.warm(req.server.db)})


def reference_list(req, method, segs, query):
    """검색어와 사용자의 문항이 로컬 주소 기록에 남지 않도록 POST로 조회한다."""
    import reference_catalog
    import reference_style

    b = req._read_json()
    if (not isinstance(b, dict) or any(not isinstance(b.get(k, ""), str)
                                      for k in ("company", "question", "role", "term", "year", "layout"))
            or len(b.get("company", "")) > 120
            or (b.get("layout") and b["layout"] not in reference_style.LAYOUTS)
            or type(b.get("char_limit", 0)) is not int or not 0 <= b.get("char_limit", 0) <= 1000000
            or b.get("count_rule", "") not in ("", "공백 포함", "공백 제외", "바이트")
            or type(b.get("liked", False)) is not bool
            or any(type(b.get(k, 1)) is not int for k in ("page", "size"))):
        raise ApiError(400, "bad_request", "찾을 글의 조건을 확인해 주세요.")
    search_count = _search_count_args(b)
    year = b.get("year", "before_2024")
    if year not in ("before_2024", "before_ai", "all") and not (
            len(year) == 4 and year.isascii() and year.isdigit() and int(year) >= 1900):
        raise ApiError(400, "bad_request", "연도를 다시 선택해 주세요.")
    return req.send_json(200, reference_catalog.list_items(
        req.server.db, company=b.get("company", ""), question=b.get("question", "")[:2000], role=b.get("role", "")[:200],
        term=b.get("term", "").strip()[:160], year=year, liked=b.get("liked", False), layout=b.get("layout", ""),
        char_limit=b.get("char_limit", 0), count_rule=b.get("count_rule", ""),
        page=max(1, b.get("page", 1)), size=min(24, max(1, b.get("size", 6))), **search_count))


def reference_recommend_ai(req, method, segs, query):
    import reference_recommend

    return req.send_json(200, reference_recommend.recommend(req, req._read_json()))


def reference_detail(req, method, segs, query):
    import reference_choice

    b = req._read_json()
    if not isinstance(b, dict):
        raise ApiError(400, "bad_request", "읽을 글을 선택해 주세요.")
    choice = reference_choice.clean(b.get("choice"))
    key = choice.split("@")[0] if choice else b.get("item_key")
    return req.send_json(200, reference_choice.detail(req.server.db, key, choice))


def rate_reference(req, method, segs, query):
    import reference_choice
    return req.send_json(200, reference_choice.rate(req.server.db, req._read_json()))


def doc_reference_list(req, method, segs, query):
    import doc_reference_catalog

    body = req._read_json()
    if not isinstance(body, dict):
        raise ApiError(400, "bad_request", "찾을 참고 문서의 조건을 확인해 주세요.")
    fields = ("career_level", "role_group", "role", "company", "layout", "year", "term", "liked", "page", "size")
    result = doc_reference_catalog.list_items(req.server.db, kind=body.get("kind"),
                                              **{key: body[key] for key in fields if key in body})
    return req.send_json(200, result)


def doc_reference_detail(req, method, segs, query):
    import doc_reference_catalog

    body = req._read_json()
    if not isinstance(body, dict):
        raise ApiError(400, "bad_request", "읽을 참고 문서를 선택해 주세요.")
    choice = body.get("choice", "")
    key = body.get("item_key") if choice == "" else doc_reference_catalog.choice_key(choice)
    return req.send_json(200, doc_reference_catalog.detail(req.server.db, key, choice))


def doc_reference_rate(req, method, segs, query):
    import doc_reference_catalog
    return req.send_json(200, doc_reference_catalog.rate(req.server.db, req._read_json()))


def doc_reference_recommend_ai(req, method, segs, query):
    import doc_reference_recommend
    return req.send_json(200, doc_reference_recommend.recommend(req, req._read_json()))


def document_examples_list(req, method, segs, query):
    import document_examples
    return req.send_json(200, document_examples.options(segs[-1]))


def compose(req, method, segs, query):
    import start_writing
    return req.send_json(200, start_writing.start(req.server.db, req._read_json()))


def start_with_example(req, method, segs, query):
    import reference_choice
    return req.send_json(200, reference_choice.start(req.server.db, req._read_json()))


def save_example(req, method, segs, query):
    import conflict
    import reference_choice

    try:
        return req.send_json(200, reference_choice.save(req.server.db, segs[1], req._read_json()))
    except conflict.ConflictError as exc:
        return req.send_json(409, {"code": "conflict", "error": str(exc), "current": exc.current})


def corpus_list(req, method, segs, query):
    db = req.server.db
    return req.send_json(
        200,
        style_corpus.query_corpus(
            db,
            role_group=(query.get("role_group") or [""])[0],
            qtype=(query.get("qtype") or [""])[0],
            year=(query.get("year") or [""])[0],
            subtitle=(query.get("subtitle") or [""])[0],
            status=(query.get("status") or [""])[0],
            q=(query.get("q") or [""])[0],
            sort=(query.get("sort") or ["recommended"])[0],
            page=_parse_int_param((query.get("page") or ["1"])[0], 1, "페이지"),
            page_size=_parse_int_param((query.get("page_size") or ["24"])[0], 24, "페이지 크기"),
            **_search_count_args(query, query_string=True),
        ),
    )


def corpus_item(req, method, segs, query):
    db = req.server.db
    item_key = segs[2]
    return req.send_json(200, style_corpus.get_corpus_item_detail(db, item_key))


def corpus_review(req, method, segs, query):
    db = req.server.db
    item_key = segs[2]
    b = req._read_json()
    saved = v3_rlhf.save_corpus_review(
        db,
        item_key,
        rating=b.get("rating") or "",
        highlights=b.get("highlights") or [],
        note=b.get("note") or "",
    )
    return req.send_json(200, saved)


def corpus_part(req, method, segs, query):
    # 위의 주소와 나눠 둔다. 이것을 모르는 예전 서버는 404 로 거절한다: 같은 주소로 보내면 빠진 칸을 빈칸으로 덮어쓴다
    return req.send_json(200, v3_rlhf.patch_corpus_review(req.server.db, segs[2], req._read_json()))


def corpus_memo(req, method, segs, query):
    db = req.server.db
    item_key = segs[2]
    b = req._read_json()
    return req.send_json(200, v3_rlhf.update_corpus_memo(db, item_key, b.get("note") or ""))


def profile(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, style_profile.build_personal_style_profile(db))


def profile_prefs(req, method, segs, query):
    db = req.server.db
    return req.send_json(200, style_profile.save_profile_prefs(db, req._read_json()))


def style_types(req, method, segs, query):
    db = req.server.db
    oid = (query.get("output_id") or [""])[0]
    title = (query.get("title") or [""])[0]
    selected_id = ""
    if oid:
        _out = db.get_output(oid)
        if _out:
            if not title:
                title = _out.get("title") or ""
            selected_id = str((_out.get("content") or {}).get("style_type_id") or "").strip()
    res = v3_style_types.recommend_for_question(db, title)
    res["selected_style_type_id"] = selected_id
    return req.send_json(200, res)


def draft_feedback_list(req, method, segs, query):
    db = req.server.db
    oid = (query.get("output_id") or [""])[0]
    return req.send_json(200, {"items": style_profile.list_draft_feedback(db, output_id=oid)})


def draft_feedback_add(req, method, segs, query):
    db = req.server.db
    return req.send_json(201, v3_rlhf.add_draft_feedback(db, req._read_json()))


def draft_feedback_delete(req, method, segs, query):
    db = req.server.db
    v3_rlhf.delete_draft_feedback(db, segs[2])
    return req.send_json(200, {"deleted": segs[2]})


ROUTES = [
    ('GET', r"rlhf/examples/(?:resume|portfolio)", document_examples_list),
    ('POST', r"outputs/[^/]+/example", save_example),
    ('POST', r"rlhf/references/warm", reference_warm),
    ('POST', r"rlhf/references", reference_list),
    ('POST', r"rlhf/references/recommend-ai", reference_recommend_ai),
    ('POST', r"rlhf/references/read", reference_detail),
    ('POST', r"rlhf/references/like", rate_reference),
    ('POST', r"rlhf/references/start", start_with_example),
    ('POST', r"rlhf/references/compose", compose),
    ('POST', r"rlhf/doc-references", doc_reference_list),
    ('POST', r"rlhf/doc-references/read", doc_reference_detail),
    ('POST', r"rlhf/doc-references/like", doc_reference_rate),
    ('POST', r"rlhf/doc-references/recommend-ai", doc_reference_recommend_ai),
    ('GET', r"rlhf/style-pack", style_pack_status),
    ('POST', r"rlhf/style-pack", style_pack_start),
    ('GET', r"rlhf/corpus", corpus_list),
    ('GET', r"rlhf/corpus/[^/]+", corpus_item),
    ('PUT', r"rlhf/corpus/[^/]+", corpus_review),
    ('PUT', r"rlhf/corpus/[^/]+/part", corpus_part),
    ('PUT', r"rlhf/corpus/[^/]+/memo", corpus_memo),
    ('GET', r"rlhf/profile", profile),
    ('PUT', r"rlhf/profile-prefs", profile_prefs),
    ('GET', r"rlhf/style-types", style_types),
    ('GET', r"rlhf/draft-feedback", draft_feedback_list),
    ('POST', r"rlhf/draft-feedback", draft_feedback_add),
    ('DELETE', r"rlhf/draft-feedback/[^/]+", draft_feedback_delete),
]
