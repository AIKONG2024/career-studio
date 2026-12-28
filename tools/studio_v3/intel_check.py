#!/usr/bin/env python3
"""커리어 스튜디오 v3 기업 분석 맞춰 보기(결정 Q107 A, T83).

기업 분석이 'AI 초안'(v3-target-intel)으로 올 때마다, 그 초안의 회사 사실에 든 숫자와 공시 줄을
그 지원할 곳의 적격 자료 가운데 분석에 허용된 항목(제목 · 요약 · 본문 발췌와 개별 원문 파일)과
공고 원문에서 찾아본다. AI 를 더 부르지 않고 이 Mac 안에서만 하며, 결과는 저장하지 않고 매번 다시 센다.
막지 않고 알리기만 한다.

보는 칸: company_summary 전부(주소 칸은 빼고), role_must_knows 전부.
  posting_breakdown 과 strategy 는 공고와 내 소스에 기대는 칸이라 여기서 보지 않는다.
숫자: 숫자 글자가 둘 이상인 것만 본다(‘3곳’, ‘1줄’ 같은 것은 보지 않는다).
  같은 값이 모아 둔 글에 따로 선 숫자로 있으면 '있음'이다. 단위는 견주지 않는다.
  조원 · 억원 · 만원 · 천원 · 백만원처럼 돈의 단위가 붙은 숫자는, 모아 둔 글의 숫자를 같은 단위로 바꿔
  초안이 보인 자리까지 반올림해 같으면 '있음'이다(공시의 표는 단위가 머리에만 있다).
  연도가 명시된 수치는 해당 기간과 대조한다. 이전 자료는 연도까지 맞을 때만 쓰며, 같은 연도와 값이라도 같은 지표인지까지는 판정하지 않는다.
인용: 공고 요건은 해당 공고 안에서만 찾는다. 합본 검색 파일이나 다른 회사 자료로 빠진 근거를 채우지 않는다.
날짜: 2026-11-30, 2026.11.30, 2026년 11월 30일, 20261130 을 같은 날로 본다. 공시의 접수 번호(rcpNo, acptNo) 앞 8자리도 그날로 본다.
공시 줄: recent_disclosures 의 한 줄마다, 주소가 모은 자료의 주소와 같거나 제목이 모아 둔 글에 그대로 있으면 '있음'이다.
  적은 날짜와 주소에 든 접수 번호의 날이 다르면 따로 알린다(다른 공시의 주소를 붙였을 수 있다).
"""
import collections
import decimal
import json
import pathlib
import re
import sys
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (HERE, ROOT / "tools", ROOT / "tools" / "exp"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import company_chat  # noqa: E402
import research_sources  # noqa: E402
import exp_gauge  # noqa: E402

MIN_DIGITS = 2
SKIP_KEYS = ("url", "source_id", "recommended_source_ids", "user_checked")
CHECK_SECTIONS = ("company_summary", "role_must_knows")
RAW_FILE_MAX_CHARS = 400_000
_SUMMARY_LABELS = {
    "name": "회사 개요 · 회사 이름",
    "industry": "회사 개요 · 업종",
    "one_liner": "회사 개요 · 기업 한 줄 요약",
    "vs_competitors": "회사 개요 · 경쟁사 대비 강점",
    "headwinds": "회사 개요 · 업황과 과제",
}
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[^\d][.!?])\s+|\n+")
# 돈의 단위(원 기준 배수). 긴 것부터 견준다
MONEY_UNITS = (
    ("백만원", 10 ** 6), ("천만원", 10 ** 7), ("천억원", 10 ** 11),
    ("조원", 10 ** 12), ("억원", 10 ** 8), ("만원", 10 ** 4), ("천원", 10 ** 3),
    ("조", 10 ** 12), ("억", 10 ** 8),
)
COMPOUND_MONEY_RE = re.compile(r"(?<![\d,.])(\d[\d,]*)\s*(조|억)\s*(\d[\d,]*)\s*(억|만)")
# 모아 둔 글의 단위 없는 숫자가 표에서 쓰는 흔한 단위
TABLE_SCALES = (1, 10 ** 3, 10 ** 6, 10 ** 8)


def _digits(shown: str) -> int:
    return sum(ch.isdigit() for ch in shown or "")


def _norm_text(s: str) -> str:
    return re.sub(r"[\s\u00a0\[\]()<>「」『』“”\"'‘’·.,:;-]+", "", str(s or "")).lower()


def _norm_url(u: str) -> str:
    if not isinstance(u, str):
        return ""
    u = u.strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
    except (AttributeError, TypeError, ValueError):
        return u
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not k.startswith(("srsltid", "utm_"))]
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return "%s%s?%s" % (host, p.path.rstrip("/"), urllib.parse.urlencode(sorted(q)))


def _leaf_texts(obj, key: str = "") -> list:
    """초안에서 사람이 읽는 글 칸을 모두 뽑는다. 숫자 칸(revenue_num 등)은 글로 바꿔 넣는다."""
    if key in SKIP_KEYS:
        return []
    if isinstance(obj, str):
        return [obj] if obj.strip() else []
    if isinstance(obj, bool) or obj is None:
        return []
    if isinstance(obj, (int, float)):
        # 같은 값이 *_label 에 이미 있으면 중복은 아래에서 한 번만 센다
        txt = ("%s" % obj).rstrip("0").rstrip(".") if isinstance(obj, float) else str(obj)
        if key.endswith("_pct") or key == "margin_pct":
            txt += "%"
        return [txt]
    if isinstance(obj, list):
        out = []
        for x in obj:
            out.extend(_leaf_texts(x, ""))
        return out
    if isinstance(obj, dict):
        out = []
        for k, v in obj.items():
            # 차트용 숫자 칸(revenue_num, op_num)은 단위가 보이는 글(revenue_label, op_label)이 있으면 그 글로만 본다.
            # 글이 없으면 그 줄의 unit 을 붙여 본다(0.0961 같은 차트 값이 '못 찾음'으로 잘못 뜨지 않게)
            if k.endswith("_num") and isinstance(v, (int, float)) and not isinstance(v, bool):
                label = str(obj.get(k[:-4] + "_label") or "").strip()
                if label:
                    continue
                txt = ("%s" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
                out.append(txt + str(obj.get("unit") or ""))
                continue
            if k == "recent_disclosures" and isinstance(v, list):
                for row in v:
                    if isinstance(row, dict):
                        out.extend(_leaf_texts({kk: vv for kk, vv in row.items() if kk != "url"}, ""))
                continue
            out.extend(_leaf_texts(v, k))
        return out
    return []


_AGGREGATE_JSON_KEYS = ("sources", "other_company_sources", "dart", "kind", "items")
_FINANCIAL_METRIC_KEYS = ("revenue_label", "revenue_num", "op_label", "op_num", "net_label", "net_num", "margin_pct")
_REVENUE_MIX_METRIC_KEYS = ("share_pct", "scale_label", "amount_label")


def _is_aggregate_json_obj(obj) -> bool:
    if isinstance(obj, list):
        return True
    if isinstance(obj, dict):
        return any(isinstance(obj.get(k), list) for k in _AGGREGATE_JSON_KEYS)
    return False


def _is_opendart_obj(obj) -> bool:
    return (
        isinstance(obj, dict)
        and not _is_aggregate_json_obj(obj)
        and any(k in obj for k in ("financials", "table", "disclosures", "company_info"))
    )


def _format_opendart_lines(obj: dict) -> list:
    """단일 기업의 OpenDART 구조화 JSON을 연도별로 격리된 줄 목록으로 바꾼다."""
    lines = []
    info = obj.get("company_info")
    if isinstance(info, dict):
        parts = []
        for k in ("corp_name", "ceo_nm", "corp_cls", "adres"):
            v = str(info.get(k) or "").strip()
            if v:
                parts.append(v)
        est = str(info.get("est_dt") or "").strip()
        if len(est) == 8 and est.isdigit():
            parts.append("설립일 %s-%s-%s" % (est[:4], est[4:6], est[6:8]))
        elif est:
            parts.append(est)
        if parts:
            lines.append(" ".join(parts))

    for d in obj.get("disclosures") or []:
        if not isinstance(d, dict):
            continue
        parts = [str(d.get(k) or "").strip() for k in ("date", "title", "url") if str(d.get(k) or "").strip()]
        if parts:
            lines.append(" ".join(parts))

    table = obj.get("table")
    if isinstance(table, dict):
        basis = str(table.get("basis") or "").strip()
        rno = str(table.get("rcept_no") or "").strip()
        if rno:
            lines.append("rcpNo=%s" % rno)
        for row in table.get("years") or []:
            if not isinstance(row, dict):
                continue
            yr = str(row.get("year") or "").strip()
            if not yr:
                continue
            parts = ["%s년" % yr]
            if basis:
                parts.append(basis)
            for k, label in (("revenue", "매출액"), ("op", "영업이익"), ("net", "당기순이익")):
                v = str(row.get(k) or "").strip()
                if v:
                    parts.append("%s %s" % (label, v))
            if len(parts) > 1:
                lines.append(" ".join(parts))

    for fin in obj.get("financials") or []:
        if not isinstance(fin, dict):
            continue
        yr = str(fin.get("year") or "").strip()
        basis = str(fin.get("basis") or "").strip()
        if yr:
            cur_parts = ["%s년" % yr]
            if basis:
                cur_parts.append(basis)
            for k, label in (("revenue", "매출액"), ("op", "영업이익"), ("net", "당기순이익")):
                v = str(fin.get(k) or "").strip()
                if v:
                    cur_parts.append("%s %s" % (label, v))
            if len(cur_parts) > 1:
                lines.append(" ".join(cur_parts))
            if yr.isdigit():
                prev_parts = ["%d년" % (int(yr) - 1)]
                if basis:
                    prev_parts.append(basis)
                for k, label in (("prev_revenue", "매출액"), ("prev_op", "영업이익"), ("prev_net", "당기순이익")):
                    v = str(fin.get(k) or "").strip()
                    if v:
                        prev_parts.append("%s %s" % (label, v))
                if len(prev_parts) > 1:
                    lines.append(" ".join(prev_parts))
    return lines


def _expand_pool_item(text: str) -> list:
    s = str(text or "").strip()
    if not s:
        return []
    if s.startswith("{"):
        try:
            obj = json.loads(s)
        except ValueError:
            obj = None
        if _is_opendart_obj(obj):
            lines = _format_opendart_lines(obj)
            if lines:
                return lines
    return [s]


def _safe_raw_file(raw_dir, fname: str):
    if raw_dir is None or not isinstance(fname, str):
        return None
    fname = fname.strip()
    if not fname or "/" in fname or "\\" in fname or ".." in fname or fname.startswith("."):
        return None
    try:
        fp = (raw_dir / fname).resolve()
        fp.relative_to(raw_dir)
        if fp.is_file():
            return fp
    except (ValueError, OSError):
        return None
    return None


def _with_title_context(title: str, chunk: str) -> str:
    chunk = str(chunk or "").strip()
    if not chunk:
        return ""
    title = str(title or "").strip()
    if not title:
        return chunk
    head = chunk[: max(len(title) + 20, 120)]
    if title in head:
        return chunk
    return title + "\n" + chunk


def _resolve_raw_dir(db, target: dict):
    tid = str((target or {}).get("id") or "")
    if db is not None and tid:
        try:
            base = pathlib.Path(db.raw_intel_dir).resolve()
            cand = (base / tid).resolve()
            cand.relative_to(base)
            if cand != base and cand.is_dir():
                return cand
        except (ValueError, OSError, AttributeError):
            return None
    return None


def _opendart_disclosure_urls(db, target: dict, eligible: list) -> list:
    raw_dir = _resolve_raw_dir(db, target)
    urls = []
    for s in eligible:
        if s.get("kind") != "OpenDART":
            continue
        obj = None
        fname = str(s.get("file") or "").strip()
        if fname.lower().endswith(".json"):
            fp = _safe_raw_file(raw_dir, fname)
            if fp is not None:
                try:
                    cand = json.loads(fp.read_text(encoding="utf-8", errors="replace")[:RAW_FILE_MAX_CHARS])
                    if _is_opendart_obj(cand):
                        obj = cand
                except (OSError, ValueError):
                    obj = None
        if obj is None:
            excerpt = str(s.get("body_excerpt") or "").strip()
            if excerpt.startswith("{"):
                try:
                    cand = json.loads(excerpt)
                    if _is_opendart_obj(cand):
                        obj = cand
                except ValueError:
                    obj = None
        if isinstance(obj, dict):
            for d in obj.get("disclosures") or []:
                if isinstance(d, dict) and isinstance(d.get("url"), str) and d["url"].strip():
                    urls.append(d["url"].strip())
    return urls


def _source_pool_texts(raw_dir, s: dict) -> list:
    out = []
    title = str(s.get("title") or "").strip()
    snippet = str(s.get("snippet") or "").strip()
    excerpt = str(s.get("body_excerpt") or "").strip()
    fname = str(s.get("file") or "").strip()
    kind = str(s.get("kind") or "").strip()

    if kind == "OpenDART":
        if title:
            out.append(title)
        od_lines = []
        if fname.lower().endswith(".json"):
            fp = _safe_raw_file(raw_dir, fname)
            if fp is not None:
                try:
                    obj = json.loads(fp.read_text(encoding="utf-8", errors="replace")[:RAW_FILE_MAX_CHARS])
                    if _is_opendart_obj(obj):
                        od_lines = _format_opendart_lines(obj)
                except (OSError, ValueError):
                    od_lines = []
        if not od_lines and excerpt.startswith("{"):
            try:
                obj = json.loads(excerpt)
                if _is_opendart_obj(obj):
                    od_lines = _format_opendart_lines(obj)
            except ValueError:
                od_lines = []
        if od_lines:
            out.extend(od_lines)
        else:
            if snippet:
                out.append(_with_title_context(title, snippet))
            if excerpt:
                out.append(_with_title_context(title, excerpt))
        return out

    added_body = False
    for chunk in (snippet, excerpt):
        if chunk:
            out.append(_with_title_context(title, chunk))
            added_body = True
    if title and not added_body:
        out.append(title)

    # AI 웹검색·DART/KIND 통합 요약 JSON 등 집계 파일은 통째로 읽지 않는다(제외된 타사 수치 혼입 방지)
    if not fname or fname.lower().endswith(".json"):
        return out
    fp = _safe_raw_file(raw_dir, fname)
    if fp is None:
        return out
    try:
        raw_text = fp.read_text(encoding="utf-8", errors="replace")[:RAW_FILE_MAX_CHARS].strip()
    except OSError:
        return out
    if not raw_text:
        return out
    if raw_text[0] in "{[":
        try:
            parsed = json.loads(raw_text)
        except ValueError:
            parsed = None
        if _is_aggregate_json_obj(parsed):
            return out
        if _is_opendart_obj(parsed):
            out.extend(_format_opendart_lines(parsed))
            return out
    out.append(_with_title_context(title, raw_text))
    return out


def _previous_fallback_years(s: dict) -> frozenset:
    """previous 출처 본문에 명시적 연도가 없을 때 쓸 보조 연도(year 또는 published_at)."""
    yr_val = s.get("year")
    if isinstance(yr_val, int) and 1900 <= yr_val <= 2099:
        return frozenset((yr_val,))
    if isinstance(yr_val, str) and yr_val.strip().isdigit() and len(yr_val.strip()) == 4:
        iv = int(yr_val.strip())
        if 1900 <= iv <= 2099:
            return frozenset((iv,))
    pub = str(s.get("published_at") or "").strip()
    m = re.match(r"((?:19|20)\d{2})(?:[-./]|$)", pub)
    if m:
        return frozenset((int(m.group(1)),))
    return frozenset()


def pool_texts(db, target: dict, include_previous: bool = False) -> list:
    """그 지원할 곳의 적격 기업 자료와 공고 원문을 안전하게 격리해 모은다."""
    out = []
    posting = str((target or {}).get("posting_text") or "").strip()
    if posting:
        out.append(posting)
    raw_dir = _resolve_raw_dir(db, target)
    for _, s in company_chat.eligible_sources(target):
        if s.get("previous") and not include_previous:
            continue
        out.extend(_source_pool_texts(raw_dir, s))
    return out


DATE_RE = re.compile(r"(?<!\d)(?<!\d\.)((?:19|20)\d{2})(?:([-./])\s?(\d{1,2})\2\s?(\d{1,2})|년\s*(\d{1,2})월\s*(\d{1,2})일)(?!\d|\.\d)")
_YEAR_RANGE_RE = re.compile(
    r"(?<![\d,.])((?:19|20)\d{2})\s*[~∼～\-–—]\s*((?:19|20)\d{2})(?![\d,.]|원|조|억|만|천|%|％|명|개|건)"
)
_FY_YEAR_RE = re.compile(r"(?<![A-Za-z0-9])FY\.?\s*((?:19|20)\d{2}|\d{2})(?!\d)", re.I)
_FISCAL_YEAR_RE = re.compile(
    r"(?<![\d,.])((?:19|20)\d{2})(?:"
    r"\s*(?:년(?:도)?|회계연도|연간|상반기|하반기|반기|누적|결산|실적|전망|추정|예상|매출|영업이익|당기순이익|사업보고서|연결|별도|기준|[1-4]\s*분기|[1-4]Q|Q[1-4]|H[12]|1H|2H)(?!\d)"
    r"|[EFPA](?![A-Za-z0-9가-힣])"
    r"|[-./](?:0[1-9]|1[0-2])(?![-./\d]|\s*(?:조|억|만|천|원|%|％|명|개|건))"
    r")"
)
_BARE_YEAR_RE = re.compile(r"(?<![\d,.])((?:19|20)\d{2})(?![\d,.]|원|조|억|만|천|%|％|명|개|건|곳|배|회)")
_YEAR_JOIN_RE = re.compile(r"^[\s,~∼～\-–—·/및과와()]+$")


def _year_markers(text: str, allow_bare: bool = False) -> list:
    """문장/구절에서 연도 표지를 찾아 [(start, end, frozenset[int], is_paren)] 목록으로 돌려준다."""
    raw = str(text or "")
    if not raw:
        return []
    spans = []

    def _overlaps(a: int, b: int) -> bool:
        return any(not (b <= sa or a >= sb) for sa, sb, _, _ in spans)

    def _is_paren(a: int, b: int) -> bool:
        left = raw[:a].rstrip()
        right = raw[b:].lstrip()
        return bool(left.endswith("(") and right.startswith(")"))

    for m in _YEAR_RANGE_RE.finditer(raw):
        y1, y2 = int(m.group(1)), int(m.group(2))
        ys = frozenset(range(y1, y2 + 1)) if 0 <= y2 - y1 <= 5 else frozenset((y1, y2))
        spans.append((m.start(), m.end(), ys, _is_paren(m.start(), m.end())))

    for m in _FY_YEAR_RE.finditer(raw):
        if _overlaps(m.start(), m.end()):
            continue
        tok = m.group(1)
        yr = int(tok) if len(tok) == 4 else (2000 + int(tok))
        spans.append((m.start(), m.end(), frozenset((yr,)), _is_paren(m.start(), m.end())))

    for m in _FISCAL_YEAR_RE.finditer(raw):
        if _overlaps(m.start(), m.end()):
            continue
        spans.append((m.start(), m.end(), frozenset((int(m.group(1)),)), _is_paren(m.start(), m.end())))

    if allow_bare and not spans:
        for m in _BARE_YEAR_RE.finditer(raw):
            if _overlaps(m.start(), m.end()):
                continue
            spans.append((m.start(), m.end(), frozenset((int(m.group(1)),)), _is_paren(m.start(), m.end())))

    # 명시적 회계연도 표지가 없을 때만 전체 날짜(YYYY-MM-DD 등)를 연도 문맥으로 삼는다
    if not spans:
        for m in DATE_RE.finditer(raw):
            spans.append((m.start(), m.end(), frozenset((int(m.group(1)),)), _is_paren(m.start(), m.end())))

    if not spans:
        return []
    spans.sort(key=lambda x: x[0])
    merged = [spans[0]]
    for a, b, ys, paren in spans[1:]:
        pa, pb, pys, pparen = merged[-1]
        gap = raw[pb:a]
        if gap and _YEAR_JOIN_RE.match(gap) and not any(ch.isdigit() for ch in gap):
            merged[-1] = (pa, b, pys | ys, pparen and paren)
        else:
            merged.append((a, b, ys, paren))
    return merged


def _extract_period_years(period: str) -> frozenset:
    ys = set()
    for _, _, yset, _ in _year_markers(period, allow_bare=True):
        ys.update(yset)
    return frozenset(ys)


def _split_table_cells(line: str, delim: str) -> list:
    if delim == "|":
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|"):
            s = s[:-1]
        return [c.strip() for c in s.split("|")]
    return [c.strip() for c in line.split("\t")]


def _cell_single_year(cell: str):
    c = str(cell or "").strip()
    if not c:
        return None
    markers = _year_markers(c, allow_bare=True)
    if len(markers) != 1 or len(markers[0][2]) != 1:
        return None
    yr = next(iter(markers[0][2]))
    nums = exp_gauge.find_numbers(c)
    if any(n.value != yr and _digits(n.shown) >= MIN_DIGITS for n in nums):
        return None
    return yr


def _segment_text_by_years(text: str, default_years=None, allow_bare: bool = False) -> list:
    """문서나 칸의 글을 (조각 글, 연도 집합) 목록으로 나눈다."""
    raw = str(text or "")
    if not raw.strip():
        return []
    active = frozenset(default_years) if default_years else frozenset()
    out = []
    table_delim = None
    table_col_years = {}

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            table_delim = None
            table_col_years = {}
            continue

        # 마크다운·탭 표의 연도 머리줄과 데이터 줄
        delim = "|" if "|" in stripped else ("\t" if "\t" in stripped else None)
        if delim:
            cells = _split_table_cells(stripped, delim)
            if len(cells) >= 2:
                # 마크다운 구분선(|---|---|) 건너뛰기
                if delim == "|" and all(re.fullmatch(r"[:\-\s]*", c) for c in cells):
                    continue
                col_years = {}
                for ci, c in enumerate(cells):
                    cy = _cell_single_year(c)
                    if cy is not None:
                        col_years[ci] = cy
                if len(col_years) >= 2 and len(set(col_years.values())) >= 2:
                    table_delim = delim
                    table_col_years = col_years
                    active = frozenset(col_years.values())
                    out.append((stripped, active))
                    continue
                if table_delim == delim and table_col_years:
                    first_yr = _cell_single_year(cells[0]) if cells else None
                    if first_yr is not None:
                        row_ys = frozenset((first_yr,))
                        out.append((stripped, row_ys))
                        active = row_ys
                    else:
                        for ci, c in enumerate(cells):
                            if not c:
                                continue
                            c_ys = frozenset((table_col_years[ci],)) if ci in table_col_years else frozenset()
                            out.append((c, c_ys))
                    continue
        table_delim = None
        table_col_years = {}

        for sent in [c.strip() for c in _SENTENCE_SPLIT_RE.split(stripped) if c.strip()]:
            markers = _year_markers(sent, allow_bare=allow_bare)
            if not markers:
                out.append((sent, active))
                continue
            distinct = []
            for m in markers:
                if not distinct or distinct[-1][2] != m[2]:
                    distinct.append(m)
            if len(distinct) == 1:
                active = distinct[0][2]
                out.append((sent, active))
                continue
            # 문장 안에 서로 다른 연도가 둘 이상 있으면 연도 경계마다 구절을 나눈다
            prefix = sent[: markers[0][0]]
            all_paren = all(m[3] for m in markers)
            if all_paren and exp_gauge.find_numbers(prefix):
                prev_end = 0
                for _, end, ys, _ in markers:
                    seg = sent[prev_end:end].strip()
                    if seg:
                        out.append((seg, ys))
                    prev_end = end
                tail = sent[prev_end:].strip()
                if tail:
                    out.append((tail, markers[-1][2]))
            else:
                for idx_m, (start, _, ys, _) in enumerate(markers):
                    seg_start = 0 if idx_m == 0 else start
                    seg_end = markers[idx_m + 1][0] if idx_m + 1 < len(markers) else len(sent)
                    seg = sent[seg_start:seg_end].strip()
                    if seg:
                        out.append((seg, ys))
            active = markers[-1][2]
    return out


class _NumBucket:
    __slots__ = ("values", "money_compat", "money", "raw")

    def __init__(self):
        self.values = set()
        self.money_compat = set()
        self.money = []
        self.raw = []

    def add_text(self, text: str):
        for n in exp_gauge.find_numbers(text):
            self.values.add(n.value)
            sc = _money_scale(n.unit or n.spaced)
            if sc:
                self.money_compat.add(n.value)
                self.money.append(n.value * sc)
            elif not n.unit and not n.spaced:
                self.money_compat.add(n.value)
                if n.value >= 1000:
                    self.raw.append(n.value)
            elif not n.unit and n.value >= 1000:
                self.raw.append(n.value)
        for m in COMPOUND_MONEY_RE.finditer(text):
            big = decimal.Decimal(m.group(1).replace(",", ""))
            small = decimal.Decimal(m.group(3).replace(",", ""))
            hi = 10 ** 12 if m.group(2) == "조" else 10 ** 8
            lo = 10 ** 8 if m.group(4) == "억" else 10 ** 4
            if hi > lo:
                self.money.append(big * hi + small * lo)

    def matches(self, n, sc: int) -> bool:
        if sc:
            if n.value in self.money_compat:
                return True
            q = decimal.Decimal(1).scaleb(-_decimals(n.shown))
            for pv in self.money:
                if (pv / sc).quantize(q, rounding=decimal.ROUND_HALF_UP) == n.value:
                    return True
            for pv in self.raw:
                for ts in TABLE_SCALES:
                    if (pv * ts / sc).quantize(q, rounding=decimal.ROUND_HALF_UP) == n.value:
                        return True
            return False
        return n.value in self.values


def _build_pool_index(expanded_pool: list, expanded_previous: list = None) -> dict:
    any_bucket = _NumBucket()
    by_year = collections.defaultdict(_NumBucket)
    prev_by_year = collections.defaultdict(_NumBucket)
    for doc in expanded_pool:
        for seg_text, seg_years in _segment_text_by_years(doc):
            any_bucket.add_text(seg_text)
            if seg_years:
                for y in seg_years:
                    by_year[y].add_text(seg_text)
            else:
                by_year[None].add_text(seg_text)
    for item in expanded_previous or []:
        if isinstance(item, tuple):
            doc, fallback_years = item
        else:
            doc, fallback_years = item, frozenset()
        for seg_text, seg_years in _segment_text_by_years(doc, default_years=fallback_years):
            # previous 출처는 명시적/보조 연도가 있을 때만 해당 연도 검증에만 쓴다
            for y in seg_years:
                prev_by_year[y].add_text(seg_text)
    return {"any": any_bucket, "by_year": by_year, "prev_by_year": prev_by_year}


def _is_year_token(n, sc: int, claim_years: frozenset) -> bool:
    if sc or not claim_years:
        return False
    if n.value != int(n.value):
        return False
    iv = int(n.value)
    if iv not in claim_years:
        return False
    unit = n.unit or ""
    return unit in ("", "년", "년도", "연간")


def _match_number(n, claim_years: frozenset, pool_idx: dict, strict_year: bool = False) -> bool:
    sc = _money_scale(n.unit or n.spaced)
    any_b = pool_idx["any"]
    prev_by_year = pool_idx["prev_by_year"]
    if not claim_years:
        return any_b.matches(n, sc)
    if _is_year_token(n, sc, claim_years):
        return any_b.matches(n, sc) or int(n.value) in prev_by_year
    by_year = pool_idx["by_year"]
    for y in claim_years:
        if y in by_year and by_year[y].matches(n, sc):
            return True
        if y in prev_by_year and prev_by_year[y].matches(n, sc):
            return True
    if strict_year:
        return False
    undated = by_year.get(None)
    if undated is not None and undated.matches(n, sc):
        # 다른 연도에 명시적으로 묶인 숫자가 없을 때만 연도 미표기 출처를 보수적으로 허용한다
        for y, bucket in by_year.items():
            if y is not None and y not in claim_years and bucket.matches(n, sc):
                return False
        for y, bucket in prev_by_year.items():
            if y not in claim_years and bucket.matches(n, sc):
                return False
        return True
    return False


# 전자공시(rcpNo, rcept_no)와 거래소 공시(acptNo)의 접수 번호는 앞 8자리가 접수한 날이다
RCPT_RE = re.compile(r"(?:rcpNo|rcept_no|acptNo)\W{0,4}((?:19|20)\d{2})(\d{2})(\d{2})\d*", re.I)


def _receipt_dates(text: str) -> set:
    return set((int(a), int(b), int(c)) for a, b, c in RCPT_RE.findall(text or ""))


def _ymd(m) -> tuple:
    if m.group(3):
        return (int(m.group(1)), int(m.group(3)), int(m.group(4)))
    return (int(m.group(1)), int(m.group(5)), int(m.group(6)))


def _dates(text: str) -> set:
    """글에 나온 날짜를 (년, 월, 일)로 모은다. 2026-11-30, 2026.11.30, 2026년 11월 30일, 20261130 을 같은 날로 본다."""
    out = set()
    for m in DATE_RE.finditer(text or ""):
        out.add(_ymd(m))
    for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", text or ""):
        out.add((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out


def _money_scale(unit: str) -> int:
    u = str(unit or "")
    for name, mult in MONEY_UNITS:
        if u.startswith(name):
            return mult
    return 0


def _decimals(shown: str) -> int:
    m = re.search(r"\.(\d+)", shown or "")
    return len(m.group(1)) if m else 0


def _disc_ack_key(title: str, date: str) -> str:
    t = str(title or "").strip()
    d = str(date or "").strip()
    return "%s|%s" % (t, d) if d else t


def _extract_sentence(text: str, needle: str, max_len: int = 220) -> str:
    """긴 칸에서 해당 숫자가 들어 있는 한 문장만 추려 돌려준다."""
    raw = str(text or "").strip()
    if not raw:
        return str(needle or "")
    chunks = [c.strip() for c in _SENTENCE_SPLIT_RE.split(raw) if c.strip()]
    hit = ""
    for ch in chunks:
        if needle and needle in ch:
            hit = ch
            break
    if not hit:
        hit = chunks[0] if chunks else raw
    if len(hit) <= max_len:
        return hit
    idx = hit.find(needle) if needle else -1
    if idx < 0:
        return hit[: max_len - 1].rstrip() + "…"
    start = max(0, idx - 80)
    end = min(len(hit), idx + len(needle) + 100)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(hit) else ""
    return prefix + hit[start:end].strip() + suffix


def _row_summary(parts: list) -> str:
    return " · ".join(str(p).strip() for p in parts if str(p or "").strip())


def _leaf_entries(data: dict, ack_discs: set = None) -> list:
    """초안의 검사 대상 칸을 (칸 이름, 편집 구역, 줄 번호, 스캔 문자열, 표시 문장) 목록으로 뽑는다."""
    ack_discs = ack_discs or set()
    entries = []

    def add(
        where: str,
        edit_section: str,
        item_index,
        scan_text: str,
        sentence_text: str = "",
        row_years: frozenset = frozenset(),
        strict_year: bool = False,
    ):
        s = str(scan_text or "").strip()
        if not s:
            return
        entries.append({
            "where": where,
            "edit_section": edit_section,
            "item_index": item_index,
            "scan_text": s,
            "sentence_text": str(sentence_text or s).strip(),
            "row_years": row_years,
            "strict_year": strict_year,
        })

    cs = data.get("company_summary")
    if isinstance(cs, dict):
        for k, v in cs.items():
            if k in SKIP_KEYS or v is None or isinstance(v, bool):
                continue
            if k == "financial_series" and isinstance(v, list):
                for idx, row in enumerate(v):
                    if not isinstance(row, dict):
                        continue
                    period = str(row.get("period") or "").strip()
                    row_years = _extract_period_years(period)
                    where = "재무 실적 · %s" % (period or ("%d번째 줄" % (idx + 1)))
                    rev_l = str(row.get("revenue_label") or "").strip()
                    op_l = str(row.get("op_label") or "").strip()
                    unit = str(row.get("unit") or "").strip()
                    if not rev_l and isinstance(row.get("revenue_num"), (int, float)) and not isinstance(row.get("revenue_num"), bool):
                        rev_l = ("%s" % row["revenue_num"]).rstrip("0").rstrip(".") + unit
                    if not op_l and isinstance(row.get("op_num"), (int, float)) and not isinstance(row.get("op_num"), bool):
                        op_l = ("%s" % row["op_num"]).rstrip("0").rstrip(".") + unit
                    mp = row.get("margin_pct")
                    mp_str = ""
                    if isinstance(mp, (int, float)) and not isinstance(mp, bool):
                        mp_str = (("%s" % mp).rstrip("0").rstrip(".") if isinstance(mp, float) else str(mp)) + "%"
                    elif isinstance(mp, str) and mp.strip():
                        mp_str = mp.strip() if "%" in mp else mp.strip() + "%"
                    note_s = str(row.get("note") or "").strip()
                    sent = _row_summary([
                        period,
                        ("매출 %s" % rev_l) if rev_l else "",
                        ("영업이익 %s" % op_l) if op_l else "",
                        ("영업이익률 %s" % mp_str) if mp_str else "",
                        note_s,
                    ])
                    for fk, fv in row.items():
                        if fk in SKIP_KEYS or fv is None or isinstance(fv, bool):
                            continue
                        if fk.endswith("_num") and isinstance(fv, (int, float)):
                            if str(row.get(fk[:-4] + "_label") or "").strip():
                                continue
                            txt = (("%s" % fv).rstrip("0").rstrip(".") if isinstance(fv, float) else str(fv)) + unit
                            add(where, "financial", idx, txt, sent or txt, row_years=row_years, strict_year=bool(row_years))
                            continue
                        is_metric = fk in _FINANCIAL_METRIC_KEYS
                        for txt in _leaf_texts(fv, fk):
                            add(
                                where,
                                "financial",
                                idx,
                                txt,
                                sent or txt,
                                row_years=row_years,
                                strict_year=bool(row_years) and is_metric,
                            )
                continue
            if k == "revenue_mix" and isinstance(v, list):
                for idx, row in enumerate(v):
                    if not isinstance(row, dict):
                        continue
                    seg = str(row.get("segment") or "").strip()
                    row_years = _extract_period_years(str(row.get("period") or ""))
                    where = "사업부별 매출 비중 · %s" % (seg or ("%d번째 줄" % (idx + 1)))
                    sp = row.get("share_pct")
                    sp_str = ""
                    if isinstance(sp, (int, float)) and not isinstance(sp, bool):
                        sp_str = (("%s" % sp).rstrip("0").rstrip(".") if isinstance(sp, float) else str(sp)) + "%"
                    elif isinstance(sp, str) and sp.strip():
                        sp_str = sp.strip() if "%" in sp else sp.strip() + "%"
                    amt = str(row.get("scale_label") or row.get("amount_label") or "").strip()
                    trend = str(row.get("trend") or "").strip()
                    sent = _row_summary([
                        seg,
                        ("비중 %s" % sp_str) if sp_str else "",
                        ("규모 %s" % amt) if amt else "",
                        trend,
                    ])
                    for fk, fv in row.items():
                        if fk in SKIP_KEYS or fv is None or isinstance(fv, bool):
                            continue
                        if fk.endswith("_num") and isinstance(fv, (int, float)):
                            if str(row.get(fk[:-4] + "_label") or "").strip():
                                continue
                            txt = (("%s" % fv).rstrip("0").rstrip(".") if isinstance(fv, float) else str(fv)) + str(row.get("unit") or "")
                            add(where, "revenue_mix", idx, txt, sent or txt, row_years=row_years, strict_year=bool(row_years))
                            continue
                        is_metric = fk in _REVENUE_MIX_METRIC_KEYS
                        for txt in _leaf_texts(fv, fk):
                            add(
                                where,
                                "revenue_mix",
                                idx,
                                txt,
                                sent or txt,
                                row_years=row_years,
                                strict_year=bool(row_years) and is_metric,
                            )
                continue
            if k == "recent_disclosures" and isinstance(v, list):
                for idx, row in enumerate(v):
                    if not isinstance(row, dict):
                        continue
                    title = str(row.get("title") or "").strip()
                    date = str(row.get("date") or "").strip()
                    dkey = _disc_ack_key(title or str(row.get("url") or ""), date)
                    if dkey in ack_discs or (title and title in ack_discs):
                        continue
                    src = str(row.get("source") or "").strip()
                    imp = str(row.get("impact") or "").strip()
                    short_t = (title[:24] + "…") if len(title) > 25 else title
                    where = "최근 공시 · %s" % (short_t or ("%d번째 줄" % (idx + 1)))
                    sent = _row_summary([
                        ("[%s]" % src) if src else "",
                        title,
                        date,
                        imp,
                    ])
                    for txt in _leaf_texts({kk: vv for kk, vv in row.items() if kk != "url"}, ""):
                        add(where, "disclosures", idx, txt, sent or txt)
                continue
            if k == "cashflow_health" and isinstance(v, dict):
                where = "회사 개요 · 현금흐름 진단"
                for txt in _leaf_texts(v, ""):
                    add(where, "company_summary", None, txt, txt)
                continue
            if k == "competitor_and_market" and isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    sub_label = {
                        "edge": "회사 개요 · 경쟁사 대비 강점",
                        "risk": "회사 개요 · 업황과 과제",
                        "competitors": "회사 개요 · 주요 경쟁사",
                    }.get(sub_k, "회사 개요 · 경쟁 환경")
                    for txt in _leaf_texts(sub_v, sub_k):
                        add(sub_label, "company_summary", None, txt, txt)
                continue
            if k == "strategic_focus":
                for txt in _leaf_texts(v, k):
                    add("회사 개요 · 전략 집중 분야", "company_summary", None, txt, txt)
                continue
            where = _SUMMARY_LABELS.get(k, "회사 개요")
            for txt in _leaf_texts(v, k):
                add(where, "company_summary", None, txt, txt)
    elif cs is not None:
        for txt in _leaf_texts(cs, "company_summary"):
            add("회사 개요", "company_summary", None, txt, txt)

    rmk = data.get("role_must_knows")
    if isinstance(rmk, list):
        for idx, item in enumerate(rmk):
            if isinstance(item, dict):
                title = str(item.get("title") or "").strip()
                base_where = "직무 필수 핵심 · %s" % (title or ("%d번째" % (idx + 1)))
                for fk, f_label in (("title", ""), ("category", ""), ("fact", " (확인된 사실)"), ("how_to_use", " (활용)")):
                    val = item.get(fk)
                    if val is None or isinstance(val, bool):
                        continue
                    for txt in _leaf_texts(val, fk):
                        add(base_where + f_label, "role_must_knows", idx, txt, txt)
                for fk, val in item.items():
                    if fk in ("title", "category", "fact", "how_to_use") or fk in SKIP_KEYS:
                        continue
                    for txt in _leaf_texts(val, fk):
                        add(base_where, "role_must_knows", idx, txt, txt)
            else:
                for txt in _leaf_texts(item, ""):
                    add("직무 필수 핵심", "role_must_knows", idx, txt, txt)

    return entries


def check_intel(
    data: dict,
    pool: list,
    collected_urls: list = None,
    source_count: int = None,
    previous_pool: list = None,
    previous_urls: list = None,
) -> dict:
    """초안(data)의 숫자와 공시 줄을 모아 둔 글(pool)에서 찾는다.

    반환 모양(화면의 숫자 표시와 같은 칸에 기업 분석의 칸을 더한다):
      {
        "basis": "intel",
        "found": [...], "unrecorded": [...], "unrecorded_details": [...], "needs_check": [],
        "matched_count": 7, "needs_check_count": 0, "unrecorded_count": 2,
        "acknowledged_count": 0, "acknowledged_numbers": [], "acknowledged_disclosures": [],
        "disclosures_total": 3, "disclosures_unfound": [{"title": "...", "date": "...", "source": "...", "item_index": 0}],
        "disclosures_mismatch": [{"title": "...", "date": "2026-11-25", "url_date": "2021-11-12", "item_index": 0}],
        "pool_count": 12, "no_pool": False, "total_flagged": 3,
      }
    """
    data = data if isinstance(data, dict) else {}
    raw_pool = [str(p) for p in (pool or []) if str(p or "").strip()]
    expanded_pool = []
    for item in raw_pool:
        expanded_pool.extend(_expand_pool_item(item))

    expanded_previous = []
    prev_texts_flat = []
    prev_norm_by_year = collections.defaultdict(list)
    for item in previous_pool or []:
        if isinstance(item, tuple) and len(item) == 2:
            raw_text, fb_years = str(item[0] or "").strip(), frozenset(item[1] or ())
        else:
            raw_text, fb_years = str(item or "").strip(), frozenset()
        if not raw_text:
            continue
        for sub in _expand_pool_item(raw_text):
            expanded_previous.append((sub, fb_years))
            prev_texts_flat.append(sub)
            for seg_text, seg_years in _segment_text_by_years(sub, default_years=fb_years):
                for y in seg_years:
                    prev_norm_by_year[y].append(seg_text)

    clean_urls = [u.strip() for u in (collected_urls or []) if isinstance(u, str) and u.strip()]
    prev_url_by_year = collections.defaultdict(set)
    clean_prev_urls = []
    for item in previous_urls or []:
        if isinstance(item, tuple) and len(item) == 2:
            u, u_years = item[0], frozenset(item[1] or ())
        else:
            u, u_years = item, frozenset()
        if not isinstance(u, str) or not u.strip():
            continue
        u = u.strip()
        clean_prev_urls.append(u)
        rcpt_years = frozenset(y for y, _, _ in _receipt_dates(u))
        for y in (rcpt_years or u_years):
            prev_url_by_year[y].add(_norm_url(u))

    uc = data.get("user_checked") if isinstance(data.get("user_checked"), dict) else {}
    ack_nums = set(str(x).strip() for x in (uc.get("numbers") or []) if str(x or "").strip())
    ack_discs = set(str(x).strip() for x in (uc.get("disclosures") or []) if str(x or "").strip())

    pool_idx = _build_pool_index(expanded_pool, expanded_previous=expanded_previous)
    entries = _leaf_entries(data, ack_discs=ack_discs)

    found = []
    found_set = set()
    date_seen = set()
    unrecorded, unrecorded_details = [], []
    failed_shown = set()
    matched_shown = set()
    ack_nums_hit = []
    date_matched = 0
    # 날짜는 따로 본다(모아 둔 글의 2026.11.30 은 숫자 찾기에서 2026.11 하나로 읽힌다)
    all_date_texts = expanded_pool + prev_texts_flat
    pool_dates = _dates("\n".join(all_date_texts)) | _receipt_dates("\n".join(all_date_texts + clean_urls + clean_prev_urls))

    for ent in entries:
        scan = ent["scan_text"]
        for m in DATE_RE.finditer(scan):
            shown = m.group(0).strip()
            if shown in date_seen:
                continue
            date_seen.add(shown)
            if shown not in found_set:
                found.append(shown)
                found_set.add(shown)
            if _ymd(m) in pool_dates:
                date_matched += 1
            elif shown in ack_nums:
                if shown not in ack_nums_hit:
                    ack_nums_hit.append(shown)
            else:
                failed_shown.add(shown)
                unrecorded.append(shown)
                unrecorded_details.append({
                    "shown": shown,
                    "where": ent["where"],
                    "sentence": _extract_sentence(ent["sentence_text"], shown),
                    "edit_section": ent["edit_section"],
                    "item_index": ent["item_index"],
                })

        for clause_text, claim_years in _segment_text_by_years(scan, default_years=ent["row_years"]):
            no_dates = DATE_RE.sub(" ", clause_text)
            for n in exp_gauge.find_numbers(no_dates):
                if _digits(n.shown) < MIN_DIGITS:
                    continue
                if n.shown not in found_set:
                    found.append(n.shown)
                    found_set.add(n.shown)
                ok = _match_number(n, claim_years, pool_idx, strict_year=ent["strict_year"])
                if ok:
                    matched_shown.add(n.shown)
                elif n.shown in ack_nums:
                    if n.shown not in ack_nums_hit:
                        ack_nums_hit.append(n.shown)
                elif n.shown not in failed_shown:
                    failed_shown.add(n.shown)
                    unrecorded.append(n.shown)
                    unrecorded_details.append({
                        "shown": n.shown,
                        "where": ent["where"],
                        "sentence": _extract_sentence(ent["sentence_text"], n.shown),
                        "edit_section": ent["edit_section"],
                        "item_index": ent["item_index"],
                    })

    matched = date_matched + sum(
        1 for s in matched_shown if s not in failed_shown and s not in ack_nums_hit and s not in date_seen
    )

    norm_pool = _norm_text("\n".join(expanded_pool))
    prev_norm_map = {y: _norm_text("\n".join(texts)) for y, texts in prev_norm_by_year.items()}
    url_set = set(_norm_url(u) for u in clean_urls if u)
    disc = (data.get("company_summary") or {}).get("recent_disclosures") if isinstance(data.get("company_summary"), dict) else None
    disc_rows = [
        (idx, r) for idx, r in enumerate(disc or [])
        if isinstance(r, dict) and (r.get("title") or r.get("url"))
    ]
    disc_unfound = []
    disc_mismatch = []
    ack_discs_hit = []
    for idx, r in disc_rows:
        title = str(r.get("title") or "").strip()
        date_str = str(r.get("date") or "").strip()
        disp_title = title or str(r.get("url") or "")
        dkey = _disc_ack_key(disp_title, date_str)
        is_ack = (dkey in ack_discs) or (disp_title in ack_discs)
        nt = _norm_text(title)
        row_url = _norm_url(r.get("url")) if r.get("url") else ""
        by_url = bool(row_url) and row_url in url_set
        by_title = len(nt) >= 6 and nt in norm_pool
        if not (by_url or by_title) and (prev_norm_map or prev_url_by_year):
            row_days_y = {y for y, _, _ in _dates(date_str)}
            url_days_y = {y for y, _, _ in _receipt_dates(str(r.get("url") or ""))}
            disc_years = row_days_y or url_days_y or _extract_period_years(title)
            for y in disc_years:
                if row_url and row_url in prev_url_by_year.get(y, ()):
                    by_url = True
                    break
                if len(nt) >= 6 and nt in prev_norm_map.get(y, ""):
                    by_title = True
                    break
        if not (by_url or by_title):
            if is_ack:
                if dkey not in ack_discs_hit:
                    ack_discs_hit.append(dkey)
            else:
                disc_unfound.append({
                    "title": disp_title,
                    "date": date_str,
                    "source": str(r.get("source") or ""),
                })
        # 적은 날짜와 주소에 든 접수 번호의 날이 다르면 알린다(다른 공시의 주소를 붙였을 수 있다)
        url_days = _receipt_dates(str(r.get("url") or ""))
        row_days = _dates(date_str)
        if url_days and row_days and not (url_days & row_days):
            if is_ack:
                if dkey not in ack_discs_hit:
                    ack_discs_hit.append(dkey)
            else:
                y, mth, dd = sorted(url_days)[0]
                disc_mismatch.append({
                    "title": disp_title,
                    "date": date_str,
                    "url_date": "%04d-%02d-%02d" % (y, mth, dd),
                })

    return {
        "basis": "intel",
        "found": found,
        "needs_check": [],
        "unrecorded": unrecorded,
        "unrecorded_details": unrecorded_details,
        "matched_count": matched,
        "needs_check_count": 0,
        "unrecorded_count": len(unrecorded),
        "acknowledged_count": len(ack_nums_hit) + len(ack_discs_hit),
        "acknowledged_numbers": ack_nums_hit,
        "acknowledged_disclosures": ack_discs_hit,
        "disclosures_total": len(disc_rows),
        "disclosures_unfound": disc_unfound,
        "disclosures_mismatch": disc_mismatch,
        # 화면에 보이는 '모아 둔 기업 자료 N건'. 공고만 있고 모은 자료가 없으면 회사 사실은 맞춰 볼 데가 없다
        "pool_count": source_count if source_count is not None else len(raw_pool),
        "no_pool": (source_count == 0) if source_count is not None else not raw_pool,
        "total_flagged": len(unrecorded) + len(disc_unfound) + len(disc_mismatch),
    }


def _parts_in_order(parts: list, haystack: str) -> bool:
    pos = 0
    for p in parts:
        idx = haystack.find(p, pos)
        if idx < 0:
            return False
        pos = idx + len(p)
    return True


def check_quotes(data: dict, pool: list, source_texts, posting_text=None) -> tuple:
    """요건의 원문 대목(quote)과 내 근거의 대목(evidence_quote)이 실제 글에 있는지 본다. (본 개수, 못 찾은 것)

    띄어쓰기와 문장 부호는 견주지 않는다. 줄임표로 이은 대목은 조각마다 순서대로 있으면 된다.
    칸이 없는 예전 분석은 볼 것이 없다. posting_text 가 주어지면 요건 원문(quote)은 공고에서만 찾는다.
    source_texts(source_id) 는 그 소스(지정하지 않았을 때만 모든 소스)의 글을 준다.
    """
    breakdown = data.get("posting_breakdown") if isinstance(data, dict) else None
    if not isinstance(breakdown, dict):
        return 0, []
    total, unfound = 0, []
    if posting_text is not None:
        norm_posting = _norm_text(posting_text)
    else:
        norm_posting = _norm_text("\n".join(str(p) for p in (pool or []) if p))
    for key, kind in (("must_haves", "must"), ("nice_to_haves", "nice")):
        rows = breakdown.get(key)
        for idx, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict):
                continue
            for field in ("quote", "evidence_quote"):
                quote = row.get(field)
                if not isinstance(quote, str):
                    continue
                parts = [_norm_text(p) for p in re.split(r"…|\.{3}", quote)]
                parts = [p for p in parts if p]
                if not parts:
                    continue
                if field == "quote":
                    if not norm_posting:
                        continue  # 맞춰 볼 공고 원문이 없으면 못 찾았다고 하지 않는다
                    haystack = norm_posting
                else:
                    haystack = _norm_text(source_texts(str(row.get("source_id") or "")))
                total += 1
                if not _parts_in_order(parts, haystack):
                    unfound.append({"kind": kind, "item_index": idx, "field": field,
                                    "text": str(row.get("text") or ""), "quote": quote.strip()})
    return total, unfound


def _source_texts(db):
    def read(source_id: str) -> str:
        sid = str(source_id or "").strip()
        if sid:
            one = db.get_source(sid)
            if not one:
                return ""
            sources = [one]
        else:
            sources = db.list_sources()
        out = []
        for s in sources:
            out.append(str(s.get("title") or ""))
            out.extend(str(v) for v in (s.get("blocks") or {}).values() if v is not None)
            out.extend(str(t) for t in (s.get("tags") or []) if t is not None)
        return "\n".join(out)

    return read


def check_for_target(db, target_id: str, data: dict):
    """저장된 기업 분석 제안 하나를 그 지원할 곳의 적격 자료와 맞춰 본다. 지원할 곳이 없으면 None."""
    tid = str(target_id or "").strip()
    if not tid or not isinstance(data, dict):
        return None
    try:
        tgt = db.get_target_detail(tid)
    except Exception:
        return None
    if not tgt:
        return None
    # 승인에서 제외한 원문은 수치와 인용을 확인할 때도 쓰지 않는다.
    approved = data.get("research_sources")
    if isinstance(approved, list):
        kept = [s for _, s in company_chat.eligible_sources(tgt) if research_sources.source_id(s) in approved]
        tgt = dict(tgt, collected=dict(tgt.get("collected") or {}, sources=kept))
    eligible = [s for _, s in company_chat.eligible_sources(tgt)]
    current_sources = [s for s in eligible if not s.get("previous")]
    previous_sources = [s for s in eligible if s.get("previous")]

    urls = [u.strip() for u in (s.get("url") for s in current_sources) if isinstance(u, str) and u.strip()]
    urls.extend(_opendart_disclosure_urls(db, tgt, current_sources))
    if isinstance(tgt.get("url"), str) and tgt["url"].strip():
        urls.append(tgt["url"].strip())

    raw_dir = _resolve_raw_dir(db, tgt)
    previous_pool = []
    previous_urls = []
    for s in previous_sources:
        src_texts = _source_pool_texts(raw_dir, s)
        explicit_years = set()
        for txt in src_texts:
            for _, seg_years in _segment_text_by_years(txt):
                explicit_years.update(seg_years)
        fb_years = frozenset() if explicit_years else _previous_fallback_years(s)
        src_years = frozenset(explicit_years) if explicit_years else fb_years
        for txt in src_texts:
            previous_pool.append((txt, fb_years))
        u = s.get("url")
        if isinstance(u, str) and u.strip():
            previous_urls.append((u.strip(), src_years))
        for du in _opendart_disclosure_urls(db, tgt, [s]):
            previous_urls.append((du, src_years))

    n_src = len(eligible)
    pool = pool_texts(db, tgt, include_previous=False)
    report = check_intel(
        data,
        pool,
        collected_urls=urls,
        source_count=n_src,
        previous_pool=previous_pool,
        previous_urls=previous_urls,
    )
    posting = str(tgt.get("posting_text") or "")
    report["quotes_total"], report["quotes_unfound"] = check_quotes(
        data, pool, _source_texts(db), posting_text=posting,
    )
    return report


if __name__ == "__main__":  # 저장된 기업 분석을 다시 재어 보는 손 도구: python3 intel_check.py
    import db as v3_db  # noqa: E402

    _db = v3_db.CareerDB(auto_migrate=False)
    for t in _db.list_targets() if hasattr(_db, "list_targets") else []:
        det = _db.get_target_detail(t["id"])
        if not det or not det.get("intel"):
            continue
        rep = check_for_target(_db, t["id"], det["intel"])
        print(json.dumps({
            "company": det.get("company"), "numbers": len(rep["found"]), "matched": rep["matched_count"],
            "unfound": rep["unrecorded"], "disclosures": rep["disclosures_total"],
            "disclosures_unfound": len(rep["disclosures_unfound"]),
            "disclosures_mismatch": rep["disclosures_mismatch"], "pool": rep["pool_count"],
        }, ensure_ascii=False))
