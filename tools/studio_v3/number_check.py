#!/usr/bin/env python3
"""커리어 스튜디오 v3 숫자 확인(글 속 숫자를 기댄 소스의 글·숫자와 견주기).

숫자 찾기와 같은 숫자 판정은 tools/exp/exp_gauge.py 를 쓴다.
판정은 셋이다:
  1) 확인 필요: 표에서 확인 또는 공개 제한이 걸렸거나, 비율·금액·명시적인 전후 수치 등이 기록 글에만 있을 때
  2) 기록에 없는 숫자: 기댄 소스의 numbers 와 글(블록·제목·소속·기간·태그·첨부 텍스트) 어디에도 없을 때
  3) 그 밖: 표시하지 않는다

결과는 저장하지 않고 매번 다시 센다.
"""
from decimal import Decimal
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (ROOT / "tools", ROOT / "tools" / "exp"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import exp_gauge  # noqa: E402


AI_DRAFT_NUMBER_MEANING = "AI 초안에서 들어온 숫자예요. 맞는지 확인해 주세요"
TEXT_METRIC_MEANING = "기록 글에 있는 수치예요. 숫자 표에서 근거와 공개 범위를 확인해 주세요."

_PERCENT_POINT_RE = re.compile(r"(?<=\d)[ \t\u00a0]*[%％][ \t\u00a0]*(?:포인트|p(?![a-z]))", re.I)
_WON_UNIT = r"(?:[십백천]?[만억조]|[십백천])?원"
_SPACED_WON_RE = re.compile(
    r"(?<=\d)[ \t\u00a0]*([십백천]?[만억조]|[십백천])?[ \t\u00a0]*원"
    r"(?=$|[^가-힣]|이었|였|입|에서|으로|[이가은는을를에의와과도](?![가-힣]))"
)
_TEXT_METRIC_UNIT_RE = re.compile(r"%p?|‰|배|" + _WON_UNIT + r"|달러|유로")
_QUANTITY = r"\d+(?:,\d{3})*(?:\.\d+)?[ \t\u00a0]*(?:개월|시간|년|달|주|일|분|초|건|개|회|번|ms)"
_CHANGED_QUANTITY_RE = re.compile(
    rf"(?<![\dA-Za-z_.,]){_QUANTITY}(?:[ \t]*(?:에서|→|->)[ \t]*{_QUANTITY})?"
    r"(?:을|를|이|가|으?로)?[ \t]*(?:줄(?:었|였|이)|늘(?:었|렸|리)|낮(?:아|췄|추)|단축|절감|감소|증가)"
)

# 기간·달력 날짜 표현(2025.09 ~ 2025.12, 2024-08-31, 2025년 9월 15일, 9월, 2024~2026 등)과
# 목록 번호(1), 2., (1))는 성과 숫자로 잡지 않는다.
# '3개월', '2년', '8주', '3일'(단독 기간) 같은 정량 기간은 그대로 남긴다.
_DATE_PERIOD_RES = (
    re.compile(r"(?<!\d)(?:19|20)\d{2}[./-](?:0?[1-9]|1[0-2])[./-](?:0?[1-9]|[12]\d|3[01])(?!\d)"),
    re.compile(r"(?<!\d)(?:19|20)\d{2}[./-](?:0?[1-9]|1[0-2])(?!\d)"),
    re.compile(r"(?<!\d)(?:19|20)\d{2}\s*[~\-–—]\s*(?:19|20)\d{2}(?!\d)"),
    re.compile(r"(?<!\d)\d{2}[./-](?:0?[1-9]|1[0-2])\s*[~\-–—]\s*\d{2}[./-](?:0?[1-9]|1[0-2])(?!\d)"),
    re.compile(r"(?<!\d)(?:19|20)\d{2}\s*년(?:\s*(?:[1-4]\s*분기|(?:0?[1-9]|1[0-2])\s*월(?:\s*(?:0?[1-9]|[12]\d|3[01])\s*일)?))?"),
    re.compile(r"(?<!\d)(?:1[0-2]|0?[1-9])\s*월(?:\s*(?:0?[1-9]|[12]\d|3[01])\s*일)?(?![가-힣])"),
)

_LIST_NUMBER_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s\n;,·]))(?:\(\s*\d{1,2}\s*\)|\d{1,2}\s*[.)])(?=\s|$|[가-힣A-Za-z])"
)


def mask_dates_and_periods(text: str) -> str:
    """달력 날짜·기간(YYYY.MM, YYYY-MM-DD, YYYY년 M월 D일 등)과 목록 번호(1), 2.)를 가려 숫자 오탐을 막는다."""
    out = str(text or "")
    for rx in _DATE_PERIOD_RES:
        out = rx.sub(" ", out)
    out = _LIST_NUMBER_RE.sub(" ", out)
    return out


def _clean_str(val) -> str:
    return str(val or "").strip()


def _read_numbers(text):
    # 수치의 값은 그대로 두고, 공통 계측기가 단위를 읽을 수 있도록 표기만 맞춘다.
    text = _PERCENT_POINT_RE.sub("퍼센트포인트", text)
    text = _SPACED_WON_RE.sub(lambda m: (m.group(1) or "") + "원", text)
    return exp_gauge.find_numbers(text)


def _known_numbers(texts):
    return [n for text in texts if isinstance(text, str) for n in _read_numbers(text)]


def extract_source_texts(src: dict) -> list:
    """소스 카드 한 건에서 숫자가 들어 있을 수 있는 모든 글 칸을 뽑는다."""
    if not isinstance(src, dict):
        return []
    out = []
    for k in ("title", "org", "period"):
        v = _clean_str(src.get(k))
        if v:
            out.append(v)
    blocks = src.get("blocks")
    if isinstance(blocks, dict):
        for v in blocks.values():
            s = _clean_str(v)
            if s:
                out.append(s)
    # API에서 고른 경험에 한해 로컬 첨부 글을 읽어 온다.
    out.extend(src.get("_attachment_texts") or [])
    tags = src.get("tags")
    if isinstance(tags, list):
        for t in tags:
            s = _clean_str(t)
            if s:
                out.append(s)
    return out


def _collect_source_pools(sources: list, extra_texts: list = None) -> tuple:
    """기댄 소스의 확인된 숫자, 확인 필요 항목, 기록 글 숫자와 출처 이름을 모은다."""
    verified_nums = []
    unverified_entries = []
    text_entries = []

    for src in sources or []:
        if not isinstance(src, dict):
            continue
        src_title = _clean_str(src.get("title")) or "소스"
        text_entries.extend((num, src_title) for num in _known_numbers(extract_source_texts(src)))

        num_rows = src.get("numbers")
        if isinstance(num_rows, list):
            for row in num_rows:
                if not isinstance(row, dict):
                    continue
                val_str = _clean_str(row.get("value"))
                if not val_str:
                    continue
                parsed = _read_numbers(val_str)
                if not parsed:
                    continue
                checked = _clean_str(row.get("checked"))
                public = _clean_str(row.get("public"))
                restricted = public and public != "그대로 써도 됨"
                if checked == "확인 필요" or restricted:
                    meta = {
                        "source_title": src_title,
                        "meaning": ("공개 범위 · " + public) if restricted else _clean_str(row.get("meaning")),
                        "basis": _clean_str(row.get("basis")),
                    }
                    for num in parsed:
                        unverified_entries.append((num, meta))
                elif checked == "확인됨":
                    verified_nums.extend(parsed)
                else:
                    # checked 값이 비어 있거나 다른 값이면 글 숫자로만 취급
                    text_entries.extend((num, src_title) for num in parsed)

    text_entries.extend((num, "") for num in _known_numbers(map(_clean_str, extra_texts or [])))
    return verified_nums, unverified_entries, text_entries


def _extract_nested_texts(obj, skip_keys=("url", "source_id", "recommended_source_ids", "user_checked")) -> list:
    out = []
    if isinstance(obj, str):
        s = obj.strip()
        if s:
            out.append(s)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        txt = ("%s" % obj).rstrip("0").rstrip(".") if isinstance(obj, float) else str(obj)
        out.append(txt)
    elif isinstance(obj, list):
        for x in obj:
            out.extend(_extract_nested_texts(x, skip_keys=skip_keys))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip_keys:
                continue
            if k.endswith("_pct") or k == "margin_pct":
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    txt = ("%s" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
                    out.append(txt + "%")
                    continue
            out.extend(_extract_nested_texts(v, skip_keys=skip_keys))
    return out


def extract_target_context_texts(target: dict) -> list:
    """지원할 곳의 공고 원문과 받은 기업 분석에서 숫자가 들어 있는 글들을 뽑는다."""
    if not isinstance(target, dict):
        return []
    out = []
    for k in ("company", "role", "deadline", "posting_text"):
        s = _clean_str(target.get(k))
        if s:
            out.append(s)
    intel = target.get("intel")
    if isinstance(intel, dict):
        out.extend(_extract_nested_texts(intel))
    return out


def cover_company_texts(brief, points):
    """계획 요청이 보낸 기업 브리프와 포인트의 본문."""
    return _extract_nested_texts(brief) + [
        text for point in points for text in (point.get("title"), point.get("detail")) if text
    ]


def capture_cover_basis(personal, company, confirmed, *, per_card=()):
    """문장이나 제목을 남기지 않고, 출처가 유일한 수치에만 카드로 돌아갈 길을 남긴다."""
    def readings(texts):
        return [list(row) for row in dict.fromkeys(
            (str(n.value), n.unit, n.spaced, n.version, n.is_version)
            for n in _known_numbers(texts))]

    basis = {"personal": readings(personal), "company": readings(company),
             "confirmed": list(dict.fromkeys(confirmed))}
    origins = {}
    for sid, texts in per_card:
        for row in readings(texts):
            origins.setdefault(tuple(row), set()).add(sid)
    # 같은 값이 다른 카드에도 있으면 엉뚱한 경험을 열지 않는다.
    refs = []
    for row in basis["personal"]:
        matches = origins.get(tuple(row))
        refs.append((next(iter(matches)) or "") if matches and len(matches) == 1 else "")
    if any(refs):
        basis["personal_refs"] = refs
    return basis


def common_cover_basis(a, b):
    """익명 비교의 공통 근거만 사용해 수치 검사가 방식이나 계획 포함 여부를 드러내지 않게 한다."""
    common = {}
    for key in ("personal", "company"):
        other = set(map(tuple, b[key]))
        common[key] = [row for row in a[key] if tuple(row) in other]
    if a.get("personal_refs") and b.get("personal_refs"):
        def by_number(basis):
            return dict(zip(map(tuple, basis["personal"]), basis["personal_refs"]))
        left, right = by_number(a), by_number(b)
        refs = [left.get(row, "") if left.get(row) == right.get(row) else ""
                for row in map(tuple, common["personal"])]
        if any(refs):
            common["personal_refs"] = refs
    confirmed = set(b["confirmed"])
    common["confirmed"] = [value for value in a["confirmed"] if value in confirmed]
    return common


def _spelled_counts(text, sources, strict=False):
    """글자 수와 한글로 표기한 성과는 다르다. ‘서른세 건’도 33건과 같은 공개 범위를 따른다."""
    import fact_guard
    words = re.sub(r"(?<![가-힣])한\s?번(?=\s*(?:더|다시|에\s))", " ", text or "")
    if not fact_guard.has_spelled_count(words):
        return
    hard, soft = fact_guard.numbers(words)
    blocked, allowed = {}, set()
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        for row in source.get("numbers") or []:
            if not isinstance(row, dict):
                continue
            value = _clean_str(row.get("value"))
            keys = {key for forms in fact_guard.numbers(value) for key in forms if key[1]}
            public = _clean_str(row.get("public"))
            if row.get("checked") == "확인됨" and (public == "그대로 써도 됨" or not public and not strict):
                allowed.update(keys)
                continue
            restricted = public and public != "그대로 써도 됨"
            for key in keys:
                blocked[key] = {"source_title": _clean_str(source.get("title")) or "소스",
                                "meaning": "공개 범위 · " + public if restricted else _clean_str(row.get("meaning")),
                                "basis": _clean_str(row.get("basis"))}
    for key, word in {**hard, **soft}.items():
        if any(c.isnumeric() for c in word) or key in allowed and key not in blocked:
            continue
        if key in blocked or (strict and key in hard):
            yield word, blocked.get(key)


def check_numbers(text: str, sources: list, extra_texts: list = None, company_texts: list = None, *,
                  strict_words=False, sent_basis=None) -> dict:
    """글 안의 숫자를 기댄 소스들의 글과 숫자와 견줘 판정한다.

    반환 모양:
      {
        "found": ["20초", "8초", "95%", "300건"],
        "needs_check": [{"shown": "20초", "source_title": "...", "meaning": "...", "basis": "..."}],
        "unrecorded": ["300건"],
        "from_company": ["1공장", "93.8조원"],
        "needs_check_count": 2,
        "unrecorded_count": 1,
        "from_company_count": 2,
        "total_flagged": 3,
      }
    """
    if sent_basis is None:
        verified_nums, unverified_entries, text_entries = _collect_source_pools(sources, extra_texts=extra_texts)
        company_nums = _known_numbers(map(_clean_str, company_texts or []))
    else:
        def readings(key):
            return [exp_gauge.Number(Decimal(value), unit, spaced, "", version, is_version)
                    for value, unit, spaced, version, is_version in sent_basis[key]]

        text_entries = [(n, "") for n in readings("personal")]
        company_nums = readings("company")
        verified_nums, unverified_entries = _known_numbers(sent_basis["confirmed"]), []
        sources = [{"numbers": [{"value": value, "checked": "확인됨", "public": "그대로 써도 됨"}
                                for value in sent_basis["confirmed"]]}]

    found = []
    needs_check = []
    needs_check_seen = set()
    unrecorded = []
    unrecorded_seen = set()
    from_company = []
    from_company_seen = set()

    masked = mask_dates_and_periods(text or "")
    # 기간·개수는 변화 표현에 바로 붙었을 때만 확인할 성과로 본다.
    changed_quantities = {
        (num.value, num.unit or num.spaced)
        for match in _CHANGED_QUANTITY_RE.finditer(masked)
        for num in _read_numbers(match.group())
    }
    for n in _read_numbers(masked):
        unit = n.unit or n.spaced
        is_text_metric = not n.is_version and (
            _TEXT_METRIC_UNIT_RE.fullmatch(unit) is not None or (n.value, unit) in changed_quantities
        )
        shown = n.shown.removesuffix("%") + unit if is_text_metric and not n.unit else n.shown
        if shown not in found:
            found.append(shown)

        def matches(known):
            # 단위 없는 기록으로 같은 값의 비율·금액을 확인할 수는 없다.
            return (not is_text_metric or unit == (known.unit or known.spaced)) and exp_gauge.same_number(n, known)

        if any(matches(v) for v in verified_nums):
            continue

        matched_unv = next((meta for u, meta in unverified_entries if exp_gauge.same_number(n, u)), None)
        recorded_title = next((title for known, title in text_entries if matches(known)), None)
        if matched_unv is None and recorded_title is not None and is_text_metric:
            matched_unv = {"source_title": recorded_title, "meaning": TEXT_METRIC_MEANING, "basis": ""}
            if sent_basis and sent_basis.get("personal_refs"):
                refs = sent_basis["personal_refs"]
                ids = {refs[i] if i < len(refs) else "" for i, (num, _) in enumerate(text_entries)
                       if matches(num)}
                if len(ids) == 1 and "" not in ids:
                    matched_unv["source_id"] = ids.pop()
        if matched_unv is not None:
            if shown not in needs_check_seen:
                needs_check_seen.add(shown)
                needs_check.append(dict(matched_unv, shown=shown))
            continue

        if recorded_title is not None:
            continue

        if any(matches(c) for c in company_nums):
            if shown not in from_company_seen:
                from_company_seen.add(shown)
                from_company.append(shown)
            continue

        if shown not in unrecorded_seen:
            unrecorded_seen.add(shown)
            unrecorded.append(shown)

    for word, meta in _spelled_counts(text, sources, strict_words):
        if word not in found:
            found.append(word)
        if meta and word not in needs_check_seen:
            needs_check.append(dict(meta, shown=word))
            needs_check_seen.add(word)
        elif not meta and word not in unrecorded_seen:
            unrecorded.append(word)
            unrecorded_seen.add(word)

    return {
        "found": found,
        "needs_check": needs_check,
        "unrecorded": unrecorded,
        "from_company": from_company,
        "needs_check_count": len(needs_check),
        "unrecorded_count": len(unrecorded),
        "from_company_count": len(from_company),
        "total_flagged": len(needs_check) + len(unrecorded),
    }


def text_from_source_card(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    parts = []
    for k in ("title", "org"):
        s = _clean_str(data.get(k))
        if s:
            parts.append(s)
    blocks = data.get("blocks")
    if isinstance(blocks, dict):
        for v in blocks.values():
            s = _clean_str(v)
            if s:
                parts.append(s)
    tags = data.get("tags")
    if isinstance(tags, list):
        for t in tags:
            s = _clean_str(t)
            if s:
                parts.append(s)
    return "\n".join(parts)


def append_unrecorded_card_numbers(cur_numbers: list, card_data: dict) -> tuple:
    """소스 카드 AI 초안(card_data)에 든 숫자 가운데 기존 숫자 표(cur_numbers)에 없는 것을 '확인 필요'로 덧붙인다.
    기간·달력 날짜는 넣지 않는다. 반환: (새 숫자 표, 덧붙인 항목 수).
    """
    base = [dict(row) for row in (cur_numbers or []) if isinstance(row, dict)]
    existing_nums = []
    for row in base:
        val_str = _clean_str(row.get("value"))
        if val_str:
            existing_nums.extend(exp_gauge.known_numbers([val_str]))

    added = []
    for n in exp_gauge.find_numbers(mask_dates_and_periods(text_from_source_card(card_data))):
        if any(exp_gauge.same_number(n, ex) for ex in existing_nums):
            continue
        existing_nums.append(n)
        added.append({
            "id": "",
            "value": n.shown,
            "meaning": AI_DRAFT_NUMBER_MEANING,
            "basis": "",
            "checked": "확인 필요",
            "public": "그대로 써도 됨",
        })
    return base + added, len(added)


def text_from_resume(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    parts = []
    for k in ("headline", "summary"):
        s = _clean_str(data.get(k))
        if s:
            parts.append(s)
    for sk in data.get("skills") or []:
        s = _clean_str(sk)
        if s:
            parts.append(s)
    bmap = data.get("bullets_by_source")
    if isinstance(bmap, dict):
        excluded = set(data.get("excluded_source_ids") or [])
        for sid, blts in bmap.items():
            if sid not in excluded and isinstance(blts, list):
                for line in blts:
                    s = _clean_str(line)
                    if s:
                        parts.append(s)
    return "\n".join(parts)


def text_from_portfolio(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    parts = []
    for k in ("title", "subtitle"):
        s = _clean_str(data.get(k))
        if s:
            parts.append(s)
    for sl in data.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        for k in ("title", "subtitle", "metric", "decision", "image_caption"):
            s = _clean_str(sl.get(k))
            if s:
                parts.append(s)
        for line in sl.get("bullets") or []:
            s = _clean_str(line)
            if s:
                parts.append(s)
        for tg in sl.get("tags") or []:
            s = _clean_str(tg)
            if s:
                parts.append(s)
    return "\n".join(parts)


def check_source_card_data(data: dict, source: dict, extra_texts: list = None) -> dict:
    """소스 카드 고침은 그 소스 자신과 붙인 파일에서 뽑은 글에 기댄다."""
    srcs = [source] if isinstance(source, dict) else []
    return check_numbers(text_from_source_card(data), srcs, extra_texts=extra_texts)


def merge_reports(reports):
    """한 항목의 확인된 값이 다른 항목의 경고를 지우지 않도록 각각 검사한 뒤 합친다."""
    result = {key: [] for key in ("found", "needs_check", "unrecorded", "from_company")}
    for report in reports:
        for key, values in result.items():
            for value in report[key]:
                if value not in values:
                    values.append(value)
    for key in ("needs_check", "unrecorded", "from_company"):
        result[key + "_count"] = len(result[key])
    result["total_flagged"] = result["needs_check_count"] + result["unrecorded_count"]
    return result


def check_resume_data(data: dict, sources: list, company_texts: list = None) -> dict:
    data = data if isinstance(data, dict) else {}
    by_id = {s["id"]: s for s in sources or [] if s.get("id")}
    intro = text_from_resume(dict(data, bullets_by_source={}))
    reports = [check_numbers(intro, sources, company_texts=company_texts)]
    rows = data.get("bullets_by_source")
    if isinstance(rows, dict):
        for sid, lines in rows.items():
            if sid in (data.get("excluded_source_ids") or []) or not isinstance(lines, list):
                continue
            text = "\n".join(_clean_str(line) for line in lines)
            reports.append(check_numbers(text, [by_id[sid]] if sid in by_id else [], company_texts=company_texts))
    return merge_reports(reports)


def check_portfolio_data(data: dict, sources: list, company_texts: list = None) -> dict:
    data = data if isinstance(data, dict) else {}
    by_id = {s["id"]: s for s in sources or [] if s.get("id")}
    intro = text_from_portfolio(dict(data, slides=[]))
    reports = [check_numbers(intro, sources, company_texts=company_texts)]
    for slide in data.get("slides") or []:
        if not isinstance(slide, dict):
            continue
        sid = _clean_str(slide.get("source_id"))
        cards = sources if not sid else ([by_id[sid]] if sid in by_id else [])
        reports.append(check_numbers(text_from_portfolio({"slides": [slide]}), cards, company_texts=company_texts))
    return merge_reports(reports)


def text_from_cover_plan(data: dict) -> str:
    """계획에서 숫자 검사 대상 글만 뽑는다. '뺄 것(leave_out)' 칸은 쓰지 말라는 내용이므로 제외한다."""
    if not isinstance(data, dict):
        return ""
    parts = []
    for k in ("claim", "scene", "link", "ask_me"):
        s = _clean_str(data.get(k))
        if s:
            parts.append(s)
    return "\n".join(parts)


def check_cover_compare_data(data: dict, sources: list, company_texts: list = None, *, sent_basis=None) -> dict:
    slots = (data or {}).get("slots") or {}
    sa = slots.get("a") or {}
    sb = slots.get("b") or {}
    return _check_cover_variants(sa, sb, sources, company_texts, sent_basis)


def check_cover_ab_data(data: dict, sources: list, company_texts: list = None, *, sent_basis=None) -> dict:
    va = (data or {}).get("variant_a") or {}
    vb = (data or {}).get("variant_b") or {}
    return _check_cover_variants(va, vb, sources, company_texts, sent_basis)


def _check_cover_variants(a, b, sources, company_texts, sent_basis):
    a, b = _clean_str(a.get("text")), _clean_str(b.get("text"))
    options = {"company_texts": company_texts, "sent_basis": sent_basis}
    combined = check_numbers("\n".join(filter(None, (a, b))), sources, **options)
    combined["variants"] = {"a": check_numbers(a, sources, **options), "b": check_numbers(b, sources, **options)}
    return combined


def _sources_by_ids(db, ids: list, attachment_extractor=None) -> list:
    out = []
    seen = set()
    for sid in ids or []:
        s = str(sid or "").strip()
        if not s or s in seen:
            continue
        seen.add(s)
        got = db.get_source(s)
        if got:
            if callable(attachment_extractor):
                try:
                    texts = [
                        item.get("text") or ""
                        for item in (attachment_extractor(db, got) or [])
                        if isinstance(item, dict)
                    ]
                    got = {**got, "_attachment_texts": texts}
                except Exception:
                    pass
            out.append(got)
    return out


def _resolve_target_for_request(db, body: dict, out: dict = None):
    tid = _clean_str(body.get("target_id")) or _clean_str((out or {}).get("target_id"))
    if not tid:
        return None
    try:
        return db.get_target_detail(tid)
    except Exception:
        return None


_COVER_PROPOSALS = {"v3-cover-draft", "v3-cover-plan", "v3-cover-ab", "v3-cover-compare"}


_DOC_PROPOSALS = {
    "resume": "v3-resume-patch", "portfolio": "v3-portfolio-patch",
    "career": "v3-record-patch", "project": "v3-record-patch",
}
_CHECK_KEYS = {
    "cover": _COVER_PROPOSALS, "cover_plan": {"v3-cover-plan"},
    "cover_ab": {"v3-cover-ab"}, "cover_compare": {"v3-cover-compare"},
    **{k: {v} for k, v in _DOC_PROPOSALS.items()},
    **{k: {k} for k in _COVER_PROPOSALS | set(_DOC_PROPOSALS.values())},
}


def _check_proposal(db, body, attachment_extractor):
    """편집 중에도 최초 제안의 문서 · 자료 범위를 따른다. 화면이 보낸 근거 목록은 쓰지 않는다."""
    oid = _clean_str(body.get("output_id"))
    out = db.get_output(oid) if oid else None
    if not out or body.get("target_id") not in (None, "", out["target_id"]):
        raise KeyError("이 지원서의 제안을 찾을 수 없어요.")
    tid = out["target_id"]
    requested = body["kind"]
    valid = _CHECK_KEYS[requested]
    if out["kind"] != "cover":
        valid = valid & {_DOC_PROPOSALS.get(out["kind"])}
        if requested in _DOC_PROPOSALS and requested != out["kind"]:
            valid = set()
    else:
        valid = valid & _COVER_PROPOSALS
    for message in db.get_chat(f"target:{tid}:{oid}").get("messages") or []:
        if message.get("role") != "assistant":
            continue
        for item in message.get("patches") or []:
            if not isinstance(item, dict) or item.get("proposal_id") != body["proposal_id"]:
                continue
            ref = item.get("target_ref") or {}
            kind = item.get("kind")
            if (item.get("proposal_status") != "pending" or kind not in valid
                    or ref.get("target_id") != tid or ref.get("output_id") != oid):
                break
            if out["kind"] == "cover" and isinstance(body.get("text"), str):
                # 견주기에서 사용자가 고쳐 쓰는 한 안은 같은 자료로 본문만 잰다.
                kind, data = "v3-cover-draft", {"text": body["text"]}
            else:
                data = body.get("data") if isinstance(body.get("data"), dict) else item["data"]
            report = check_patch(kind, data, db, target_ref=ref, attachment_extractor=None)
            if report is None:
                raise ValueError("제안의 수치 근거를 확인하지 못했어요. 자료를 다시 확인해 주세요.")
            return report
    raise KeyError("이 서류에서 아직 받을 수 있는 제안을 찾을 수 없어요.")


def check_for_request(db, body: dict, attachment_extractor=None) -> dict:
    """HTTP 요청(/api/v3/chat/numbers-check)에 맞춰 기댄 소스를 찾고 숫자를 잰다."""
    kind = _clean_str(body.get("kind"))
    if body.get("proposal_id") and kind in _CHECK_KEYS:
        return _check_proposal(db, dict(body, kind=kind), attachment_extractor)
    if kind in ("target_intel", "v3-target-intel"):
        import intel_check as v3_intel_check  # noqa: E402

        tid = _clean_str(body.get("target_id"))
        intel_data = body.get("data") if isinstance(body.get("data"), dict) else None
        if intel_data is None and tid:
            tgt = _resolve_target_for_request(db, body)
            intel_data = (tgt or {}).get("intel") if isinstance((tgt or {}).get("intel"), dict) else None
        if tid and isinstance(intel_data, dict) and intel_data:
            rep = v3_intel_check.check_for_target(db, tid, intel_data)
            if isinstance(rep, dict):
                return rep
        return {
            "basis": "intel",
            "found": [],
            "needs_check": [],
            "unrecorded": [],
            "unrecorded_details": [],
            "matched_count": 0,
            "needs_check_count": 0,
            "unrecorded_count": 0,
            "acknowledged_count": 0,
            "acknowledged_numbers": [],
            "acknowledged_disclosures": [],
            "disclosures_total": 0,
            "disclosures_unfound": [],
            "disclosures_mismatch": [],
            "pool_count": 0,
            "no_pool": False,
            "total_flagged": 0,
        }

    if kind in ("new_source", "v3-new-source"):
        # 나눈 카드는 제 근거 줄하고만 견준다. 원문 전체와 견주면 다른 일의 숫자가 섞인 것을 놓친다
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        return check_source_card_data(data, {"title": "가져온 원문", "blocks": {"raw_text": data.get("quote") or ""}})

    if kind in ("source_card", "v3-source-card"):
        sid = _clean_str(body.get("source_id"))
        src = db.get_source(sid) if sid else None
        extra_texts = []
        if src and callable(attachment_extractor):
            try:
                att_items = attachment_extractor(db, src) or []
                extra_texts = [a.get("text") or "" for a in att_items if isinstance(a, dict)]
            except Exception:
                extra_texts = []
        data = body.get("data") if isinstance(body.get("data"), dict) else (src or {})
        return check_source_card_data(data, src, extra_texts=extra_texts)

    if kind in ("cover", "v3-cover-draft"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        cited = body.get("cited_source_ids")
        if not isinstance(cited, list):
            cited = ((out or {}).get("content") or {}).get("cited_source_ids") or []
        srcs = _sources_by_ids(db, cited, attachment_extractor)
        tgt = _resolve_target_for_request(db, body, out)
        company_texts = extract_target_context_texts(tgt)
        text = body.get("text")
        if text is None and isinstance(body.get("data"), dict):
            text = body["data"].get("text")
        return check_numbers(_clean_str(text), srcs, company_texts=company_texts)

    if kind in ("cover_plan", "v3-cover-plan"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        cited = body.get("cited_source_ids")
        if not isinstance(cited, list):
            cited = ((out or {}).get("content") or {}).get("cited_source_ids") or []
        srcs = _sources_by_ids(db, cited, attachment_extractor)
        tgt = _resolve_target_for_request(db, body, out)
        company_texts = extract_target_context_texts(tgt)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        return check_numbers(text_from_cover_plan(data), srcs, company_texts=company_texts)

    if kind in ("cover_compare", "v3-cover-compare"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        cited = body.get("cited_source_ids")
        if not isinstance(cited, list):
            cited = ((out or {}).get("content") or {}).get("cited_source_ids") or []
        srcs = _sources_by_ids(db, cited, attachment_extractor)
        tgt = _resolve_target_for_request(db, body, out)
        company_texts = extract_target_context_texts(tgt)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        return check_cover_compare_data(data, srcs, company_texts=company_texts)

    if kind in ("cover_ab", "v3-cover-ab"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        cited = body.get("cited_source_ids")
        if not isinstance(cited, list):
            cited = ((out or {}).get("content") or {}).get("cited_source_ids") or []
        srcs = _sources_by_ids(db, cited, attachment_extractor)
        tgt = _resolve_target_for_request(db, body, out)
        company_texts = extract_target_context_texts(tgt)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        return check_cover_ab_data(data, srcs, company_texts=company_texts)

    if kind in ("career", "project", "v3-record-patch"):
        import record_flow
        out = db.get_output(body.get("output_id") or "")
        if not out or out["kind"] not in record_flow.LABELS or body.get("target_id") not in (None, "", out["target_id"]):
            raise ValueError("이 지원서의 서류를 골라 주세요.")
        target = db.get_target_detail(out["target_id"])
        data = body.get("data") if isinstance(body.get("data"), dict) else out["content"]
        return record_flow.check_numbers(db, target, record_flow.records.normalize_content(data),
                                         versions=body.get("_record_versions"))
    if kind in ("resume", "v3-resume-patch", "portfolio", "v3-portfolio-patch"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        tgt = _resolve_target_for_request(db, body, out)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        ids = (tgt or {}).get("linked_source_ids") or []
        if out and out["kind"] in ("resume", "portfolio"):
            import document_material
            current = out.get("content") or {}
            # 저장 직전 편집기 검사는 화면에서 숨기거나 되살린 항목을 따른다.
            # 승인 대기 제안의 근거는 현재 저장본과 그때 보낸 자료로만 제한한다.
            if out["kind"] == "resume" and kind == "resume" and "_approved_versions" not in body:
                shown = data.get("excluded_source_ids")
                if isinstance(shown, list) and all(isinstance(s, str) for s in shown):
                    current = dict(current, excluded_source_ids=shown)
                    out = dict(out, content=current)
            ids = document_material.visible_ids(db, out, tgt)
            if out["kind"] == "resume":
                data = dict(data, excluded_source_ids=current.get("excluded_source_ids") or [])
        versions = body.get("_approved_versions")
        if versions is not None:
            ids = [sid for sid in ids if sid in versions]
        srcs = _sources_by_ids(db, ids, attachment_extractor)
        if versions is not None:
            srcs = [s for s in srcs if versions.get(s["id"]) == s.get("updated_at", "")]
        company_texts = extract_target_context_texts(tgt)
        if kind in ("resume", "v3-resume-patch"):
            return check_resume_data(data, srcs, company_texts=company_texts)
        return check_portfolio_data(data, srcs, company_texts=company_texts)

    raise ValueError("지원하지 않는 숫자 검사 종류예요: %s" % kind)


def check_patch(kind: str, data: dict, db, target_ref: dict = None, attachment_extractor=None):
    """저장된 제안 패치 하나에 대해 실시간 숫자 검사 결과를 계산한다(저장하지 않음)."""
    if kind == "v3-target-intel" or not isinstance(data, dict):
        return None
    ref = target_ref or {}
    body = {
        "kind": kind,
        "source_id": ref.get("source_id") or "",
        "target_id": ref.get("target_id") or "",
        "output_id": ref.get("output_id") or "",
        "data": data,
    }
    if kind == "v3-record-patch":
        body["_record_versions"] = (ref.get("basis") or {}).get("sources") or {}
    if kind in ("v3-resume-patch", "v3-portfolio-patch"):
        body["_approved_versions"] = (ref.get("basis") or {}).get("sources") or {}
        attachment_extractor = None
    if kind in _COVER_PROPOSALS:
        # 숫자 근거를 별도로 저장하기 전 제안에도 실제 보낸 카드 목록이 있으면 그 범위를 쓴다.
        body["cited_source_ids"] = list(ref.get("cover_cards") or {})
        attachment_extractor = None
    try:
        sent_basis = ref.get("cover_number_basis")
        if sent_basis is not None:
            if "personal_refs" in sent_basis:
                cards = ref.get("cover_cards") or {}
                sent_basis = dict(sent_basis, personal_refs=[
                    sid if sid in cards else "" for sid in sent_basis["personal_refs"]
                ])
            if kind == "v3-cover-draft":
                return check_numbers(_clean_str(data.get("text")), [], sent_basis=sent_basis)
            if kind == "v3-cover-plan":
                return check_numbers(text_from_cover_plan(data), [], sent_basis=sent_basis)
            if kind == "v3-cover-compare":
                return check_cover_compare_data(data, [], sent_basis=sent_basis)
            if kind == "v3-cover-ab":
                return check_cover_ab_data(data, [], sent_basis=sent_basis)
        return check_for_request(db, body, attachment_extractor=attachment_extractor)
    except Exception:
        return None
