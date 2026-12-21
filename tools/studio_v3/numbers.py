#!/usr/bin/env python3
"""커리어 스튜디오 v3 숫자 확인(글 속 숫자를 기댄 소스의 글·숫자와 견주기).

숫자 찾기와 같은 숫자 판정은 tools/exp/exp_gauge.py 의 find_numbers · same_number · known_numbers 를 그대로 쓴다.
판정은 셋이다:
  1) 확인 필요: 기댄 소스의 numbers 에서 checked == '확인 필요' 인 숫자와 같을 때(다른 소스에 '확인됨'이 없을 때)
  2) 기록에 없는 숫자: 기댄 소스의 numbers 와 글(블록·제목·소속·기간·태그·첨부 텍스트) 어디에도 없을 때
  3) 그 밖: 표시하지 않는다

결과는 저장하지 않고 매번 다시 센다.
"""
import importlib.machinery
import importlib.util
import pathlib
import re
import sys
import sysconfig

# tools/studio_v3 가 sys.path[0] 일 때 파이썬 표준 라이브러리 numbers(decimal 등이 씀)가 가려지지 않게 보강한다.
def _export_stdlib_numbers():
    # Windows 내장 Python은 Lib/numbers.py 대신 python312.zip 안에
    # numbers.pyc를 둔다. 앱 폴더를 다시 찾지 않도록 표준 경로만 검색한다.
    archive = pathlib.Path(sys.base_prefix) / ("python%d%d.zip" % sys.version_info[:2])
    spec = importlib.machinery.PathFinder.find_spec("numbers", [sysconfig.get_path("stdlib"), str(archive)])
    if spec is None or spec.loader is None:
        raise ImportError("Python 표준 라이브러리 numbers를 찾지 못했어요.")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in mod.__all__:
        globals()[name] = getattr(mod, name)


if __name__ == "numbers":
    _export_stdlib_numbers()

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (ROOT / "tools", ROOT / "tools" / "exp"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import exp_gauge  # noqa: E402


AI_DRAFT_NUMBER_MEANING = "AI 초안에서 들어온 숫자예요. 맞는지 확인해 주세요"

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
    """기댄 소스들에서 (확인된 숫자 목록, 확인 필요 항목 목록, 기록 글 숫자 목록)을 모은다."""
    verified_nums = []
    unverified_entries = []
    raw_texts = []

    for src in sources or []:
        if not isinstance(src, dict):
            continue
        src_title = _clean_str(src.get("title")) or "소스"
        raw_texts.extend(extract_source_texts(src))

        num_rows = src.get("numbers")
        if isinstance(num_rows, list):
            for row in num_rows:
                if not isinstance(row, dict):
                    continue
                val_str = _clean_str(row.get("value"))
                if not val_str:
                    continue
                parsed = exp_gauge.known_numbers([val_str])
                if not parsed:
                    continue
                checked = _clean_str(row.get("checked"))
                if checked == "확인 필요":
                    meta = {
                        "source_title": src_title,
                        "meaning": _clean_str(row.get("meaning")),
                        "basis": _clean_str(row.get("basis")),
                    }
                    for num in parsed:
                        unverified_entries.append((num, meta))
                elif checked == "확인됨":
                    verified_nums.extend(parsed)
                else:
                    # checked 값이 비어 있거나 다른 값이면 글 숫자로만 취급
                    raw_texts.append(val_str)

    for et in extra_texts or []:
        s = _clean_str(et)
        if s:
            raw_texts.append(s)

    text_known_nums = exp_gauge.known_numbers(raw_texts)
    return verified_nums, unverified_entries, text_known_nums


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


def check_numbers(text: str, sources: list, extra_texts: list = None, company_texts: list = None) -> dict:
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
    verified_nums, unverified_entries, text_known_nums = _collect_source_pools(sources, extra_texts=extra_texts)
    company_nums = exp_gauge.known_numbers([_clean_str(t) for t in (company_texts or []) if _clean_str(t)])

    found = []
    needs_check = []
    needs_check_seen = set()
    unrecorded = []
    unrecorded_seen = set()
    from_company = []
    from_company_seen = set()

    for n in exp_gauge.find_numbers(mask_dates_and_periods(text or "")):
        if n.shown not in found:
            found.append(n.shown)

        if any(exp_gauge.same_number(n, v) for v in verified_nums):
            continue

        matched_unv = next((meta for u, meta in unverified_entries if exp_gauge.same_number(n, u)), None)
        if matched_unv is not None:
            if n.shown not in needs_check_seen:
                needs_check_seen.add(n.shown)
                needs_check.append({
                    "shown": n.shown,
                    "source_title": matched_unv["source_title"],
                    "meaning": matched_unv["meaning"],
                    "basis": matched_unv["basis"],
                })
            continue

        if any(exp_gauge.same_number(n, k) for k in text_known_nums):
            continue

        if any(exp_gauge.same_number(n, c) for c in company_nums):
            if n.shown not in from_company_seen:
                from_company_seen.add(n.shown)
                from_company.append(n.shown)
            continue

        if n.shown not in unrecorded_seen:
            unrecorded_seen.add(n.shown)
            unrecorded.append(n.shown)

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
        for blts in bmap.values():
            if isinstance(blts, list):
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
        for k in ("title", "subtitle", "metric", "decision"):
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


def check_resume_data(data: dict, sources: list, company_texts: list = None) -> dict:
    return check_numbers(text_from_resume(data), sources, company_texts=company_texts)


def check_portfolio_data(data: dict, sources: list, company_texts: list = None) -> dict:
    return check_numbers(text_from_portfolio(data), sources, company_texts=company_texts)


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


def check_cover_compare_data(data: dict, sources: list, company_texts: list = None) -> dict:
    slots = (data or {}).get("slots") or {}
    sa = slots.get("a") or {}
    sb = slots.get("b") or {}
    rep_a = check_numbers(_clean_str(sa.get("text")), sources, company_texts=company_texts)
    rep_b = check_numbers(_clean_str(sb.get("text")), sources, company_texts=company_texts)
    combined = check_numbers(
        "\n".join(x for x in (_clean_str(sa.get("text")), _clean_str(sb.get("text"))) if x),
        sources,
        company_texts=company_texts,
    )
    combined["variants"] = {"a": rep_a, "b": rep_b}
    return combined


def check_cover_ab_data(data: dict, sources: list, company_texts: list = None) -> dict:
    va = (data or {}).get("variant_a") or {}
    vb = (data or {}).get("variant_b") or {}
    rep_a = check_numbers(_clean_str(va.get("text")), sources, company_texts=company_texts)
    rep_b = check_numbers(_clean_str(vb.get("text")), sources, company_texts=company_texts)
    combined = check_numbers(
        "\n".join(x for x in (_clean_str(va.get("text")), _clean_str(vb.get("text"))) if x),
        sources,
        company_texts=company_texts,
    )
    combined["variants"] = {"a": rep_a, "b": rep_b}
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


def check_for_request(db, body: dict, attachment_extractor=None) -> dict:
    """HTTP 요청(/api/v3/chat/numbers-check)에 맞춰 기댄 소스를 찾고 숫자를 잰다."""
    kind = _clean_str(body.get("kind"))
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

    if kind in ("resume", "v3-resume-patch", "portfolio", "v3-portfolio-patch"):
        oid = _clean_str(body.get("output_id"))
        out = db.get_output(oid) if oid else None
        tgt = _resolve_target_for_request(db, body, out)
        srcs = _sources_by_ids(db, (tgt or {}).get("linked_source_ids") or [], attachment_extractor)
        company_texts = extract_target_context_texts(tgt)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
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
    try:
        return check_for_request(db, body, attachment_extractor=attachment_extractor)
    except Exception:
        return None
