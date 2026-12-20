#!/usr/bin/env python3
"""커리어 스튜디오 v3 기업 분석 맞춰 보기(결정 Q107 A, T83).

기업 분석이 'AI 초안'(v3-target-intel)으로 올 때마다, 그 초안의 회사 사실에 든 숫자와 공시 줄을
그 지원할 곳에 모아 둔 기업 자료(collected 의 제목 · 요약 · 본문 발췌, career_db/raw_intel/<번호>/ 의 원문 파일)와
공고 원문에서 찾아본다. AI 를 더 부르지 않고 이 Mac 안에서만 하며, 결과는 저장하지 않고 매번 다시 센다.
막지 않고 알리기만 한다.

보는 칸: company_summary 전부(주소 칸은 빼고), role_must_knows 전부.
  posting_breakdown 과 strategy 는 공고와 내 소스에 기대는 칸이라 여기서 보지 않는다.
숫자: 숫자 글자가 둘 이상인 것만 본다(‘3곳’, ‘1줄’ 같은 것은 보지 않는다).
  같은 값이 모아 둔 글에 따로 선 숫자로 있으면 '있음'이다. 단위는 견주지 않는다.
  조원 · 억원 · 만원 · 천원 · 백만원처럼 돈의 단위가 붙은 숫자는, 모아 둔 글의 숫자를 같은 단위로 바꿔
  초안이 보인 자리까지 반올림해 같으면 '있음'이다(공시의 표는 단위가 머리에만 있다).
  같은 숫자가 있어도 같은 내용에 붙어 있는지는 보지 못한다.
날짜: 2026-11-30, 2026.11.30, 2026년 11월 30일, 20261130 을 같은 날로 본다. 공시의 접수 번호(rcpNo, acptNo) 앞 8자리도 그날로 본다.
공시 줄: recent_disclosures 의 한 줄마다, 주소가 모은 자료의 주소와 같거나 제목이 모아 둔 글에 그대로 있으면 '있음'이다.
  적은 날짜와 주소에 든 접수 번호의 날이 다르면 따로 알린다(다른 공시의 주소를 붙였을 수 있다).
"""
import decimal
import json
import pathlib
import re
import sys
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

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
    u = str(u or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
    except ValueError:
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


def pool_texts(db, target: dict) -> list:
    """그 지원할 곳에 모아 둔 기업 자료와 공고 원문."""
    out = []
    posting = str((target or {}).get("posting_text") or "").strip()
    if posting:
        out.append(posting)
    collected = (target or {}).get("collected") or {}
    raw_dir = None
    tid = str((target or {}).get("id") or "")
    if db is not None and tid:
        try:
            base = pathlib.Path(db.raw_intel_dir).resolve()
            cand = (base / tid).resolve()
            cand.relative_to(base)
            if cand != base and cand.is_dir():
                raw_dir = cand
        except (ValueError, OSError, AttributeError):
            raw_dir = None
    for s in collected.get("sources") or []:
        if not isinstance(s, dict):
            continue
        for k in ("title", "snippet", "body_excerpt"):
            v = str(s.get(k) or "").strip()
            if v:
                out.append(v)
        fname = str(s.get("file") or "").strip()
        if raw_dir is not None and fname and "/" not in fname and "\\" not in fname and not fname.startswith("."):
            fp = raw_dir / fname
            try:
                if fp.is_file():
                    out.append(fp.read_text(encoding="utf-8", errors="replace")[:RAW_FILE_MAX_CHARS])
            except OSError:
                pass
    return out


DATE_RE = re.compile(r"(?<!\d)(?<!\d\.)((?:19|20)\d{2})(?:([-./])\s?(\d{1,2})\2\s?(\d{1,2})|년\s*(\d{1,2})월\s*(\d{1,2})일)(?!\d|\.\d)")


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

    def add(where: str, edit_section: str, item_index, scan_text: str, sentence_text: str = ""):
        s = str(scan_text or "").strip()
        if not s:
            return
        entries.append({
            "where": where,
            "edit_section": edit_section,
            "item_index": item_index,
            "scan_text": s,
            "sentence_text": str(sentence_text or s).strip(),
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
                    for txt in _leaf_texts(row, ""):
                        add(where, "financial", idx, txt, sent or txt)
                continue
            if k == "revenue_mix" and isinstance(v, list):
                for idx, row in enumerate(v):
                    if not isinstance(row, dict):
                        continue
                    seg = str(row.get("segment") or "").strip()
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
                    for txt in _leaf_texts(row, ""):
                        add(where, "revenue_mix", idx, txt, sent or txt)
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


def check_intel(data: dict, pool: list, collected_urls: list = None, source_count: int = None) -> dict:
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
    pool = [str(p) for p in (pool or []) if str(p or "").strip()]
    uc = data.get("user_checked") if isinstance(data.get("user_checked"), dict) else {}
    ack_nums = set(str(x).strip() for x in (uc.get("numbers") or []) if str(x or "").strip())
    ack_discs = set(str(x).strip() for x in (uc.get("disclosures") or []) if str(x or "").strip())

    pool_nums = exp_gauge.known_numbers(pool)
    pool_values = set(n.value for n in pool_nums)
    pool_raw_values = [n.value for n in pool_nums if not n.unit and n.value >= 1000]
    money_pool = []
    for n in pool_nums:
        sc = _money_scale(n.unit or n.spaced)
        if sc:
            money_pool.append(n.value * sc)
    # '175조 2,345억원', '3억 2,000만원'처럼 두 단위로 적은 돈
    for m in COMPOUND_MONEY_RE.finditer("\n".join(pool)):
        big, small = decimal.Decimal(m.group(1).replace(",", "")), decimal.Decimal(m.group(3).replace(",", ""))
        hi = 10 ** 12 if m.group(2) == "조" else 10 ** 8
        lo = 10 ** 8 if m.group(4) == "억" else 10 ** 4
        if hi > lo:
            money_pool.append(big * hi + small * lo)

    entries = _leaf_entries(data, ack_discs=ack_discs)

    found, unrecorded, unrecorded_details = [], [], []
    ack_nums_hit = []
    matched = 0
    # 날짜는 따로 본다(모아 둔 글의 2026.11.30 은 숫자 찾기에서 2026.11 하나로 읽힌다)
    pool_dates = _dates("\n".join(pool)) | _receipt_dates("\n".join(pool + list(collected_urls or [])))

    for ent in entries:
        scan = ent["scan_text"]
        for m in DATE_RE.finditer(scan):
            shown = m.group(0).strip()
            if shown in found:
                continue
            found.append(shown)
            if _ymd(m) in pool_dates:
                matched += 1
            elif shown in ack_nums:
                if shown not in ack_nums_hit:
                    ack_nums_hit.append(shown)
            else:
                unrecorded.append(shown)
                unrecorded_details.append({
                    "shown": shown,
                    "where": ent["where"],
                    "sentence": _extract_sentence(ent["sentence_text"], shown),
                    "edit_section": ent["edit_section"],
                    "item_index": ent["item_index"],
                })
        no_dates = DATE_RE.sub(" ", scan)
        for n in exp_gauge.find_numbers(no_dates):
            if _digits(n.shown) < MIN_DIGITS or n.shown in found:
                continue
            found.append(n.shown)
            ok = n.value in pool_values
            sc = _money_scale(n.unit or n.spaced)
            if not ok and sc:
                q = decimal.Decimal(1).scaleb(-_decimals(n.shown))
                for pv in money_pool:
                    if (pv / sc).quantize(q, rounding=decimal.ROUND_HALF_UP) == n.value:
                        ok = True
                        break
                if not ok:
                    for pv in pool_raw_values:
                        for ts in TABLE_SCALES:
                            if (pv * ts / sc).quantize(q, rounding=decimal.ROUND_HALF_UP) == n.value:
                                ok = True
                                break
                        if ok:
                            break
            if ok:
                matched += 1
            elif n.shown in ack_nums:
                if n.shown not in ack_nums_hit:
                    ack_nums_hit.append(n.shown)
            else:
                unrecorded.append(n.shown)
                unrecorded_details.append({
                    "shown": n.shown,
                    "where": ent["where"],
                    "sentence": _extract_sentence(ent["sentence_text"], n.shown),
                    "edit_section": ent["edit_section"],
                    "item_index": ent["item_index"],
                })

    norm_pool = _norm_text("\n".join(pool))
    url_set = set(_norm_url(u) for u in (collected_urls or []) if u)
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
        by_url = bool(r.get("url")) and _norm_url(r.get("url")) in url_set
        by_title = len(nt) >= 6 and nt in norm_pool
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
        "pool_count": source_count if source_count is not None else len(pool),
        "no_pool": (source_count == 0) if source_count is not None else not pool,
        "total_flagged": len(unrecorded) + len(disc_unfound) + len(disc_mismatch),
    }


def check_for_target(db, target_id: str, data: dict):
    """저장된 기업 분석 제안 하나를 그 지원할 곳의 모아 둔 자료와 맞춰 본다. 지원할 곳이 없으면 None."""
    tid = str(target_id or "").strip()
    if not tid or not isinstance(data, dict):
        return None
    try:
        tgt = db.get_target_detail(tid)
    except Exception:
        return None
    if not tgt:
        return None
    collected = tgt.get("collected") or {}
    urls = [s.get("url") for s in collected.get("sources") or [] if isinstance(s, dict)]
    for k in ("dart_url", "kind_url"):
        if collected.get(k):
            urls.append(collected[k])
    if tgt.get("url"):
        urls.append(tgt["url"])
    n_src = len([s for s in collected.get("sources") or [] if isinstance(s, dict)])
    return check_intel(data, pool_texts(db, tgt), collected_urls=urls, source_count=n_src)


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
