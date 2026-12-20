#!/usr/bin/env python3
"""재는 자: 내 글(AI가 쓴 글 포함)을 같은 문항 유형의 합격 글과 같은 잣대로 견준다.

계측기(tools/analyze/measure.py)의 함수로 글의 문장 수, 평균 문장 길이, 문단 수, 글자 수,
숫자가 든 문장 비율, 첫머리 잇는 말 비율, 문장 안 잇는 말, 같은 끝맺음 최대 연속, 과거형 비율,
다섯 토막 시제 흐름을 재고, 합격 글 무리의 가운데 값(중앙값)과 가운데 절반(사분위 25~75%)에 견준다.

사용법 (작업 폴더에서):
  python3 tools/analyze/compare.py --type 지원동기 글.txt
  python3 tools/analyze/compare.py --type 지원동기 --years 4 --chars 550-850 --job 데이터·AI 글.txt
  python3 tools/analyze/compare.py --type 지원동기 --root /tmp/연습 글.txt
  python3 tools/analyze/compare.py --type 지원동기 폴더/ --json
  cat 글.txt | python3 tools/analyze/compare.py --type 지원동기
  python3 tools/analyze/compare.py --build-cache [--cache 경로]

지키는 것:
  - 합격 글의 문장과 내 글의 문장을 어디에도 싣지 않는다(값과 개수, 사실 점검의 숫자 토큰만).
  - 붙는다 · 떨어진다는 점수를 만들지 않는다. 범위 밖이라고 '틀렸다'고 쓰지 않고 다른 곳만 알린다(약속 17번).
  - 문항 유형과 직무군 값의 기준은 사전(방법/사전/) 한 곳이다(tools/lexicon.py).
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent
ROOT = TOOLS.parent
for _p in (str(TOOLS), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lexicon  # noqa: E402
import measure  # noqa: E402
import stamp  # noqa: E402
import words  # noqa: E402

CACHE_VERSION = "0.1"
CACHE_NAME = "견줌바탕.json"
MIN_COHORT = measure.SMALL_N          # 견줄 무리의 최소 크기(30편 미만이면 조건을 넓힌다)
ALL_TYPE = "전체"
CHARS_BAND_RATIO = 0.2                # --chars 에 숫자 하나만 줄 때의 폭(±20%)
TEXT_EXTS = (".txt", ".md")

# 견줄 열 가지 지표: (키, 이름, 단위, 소수점 자릿수, 아래쪽 말, 위쪽 말)
METRICS = (
    ("chars", "글자 수", "자", 0, "흔한 범위보다 짧아요", "흔한 범위보다 길어요"),
    ("sentences", "문장 수", "문장", 0, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("sent_len_avg", "평균 문장 길이", "자", 1, "흔한 범위보다 짧아요", "흔한 범위보다 길어요"),
    ("paragraphs", "문단 수", "문단", 0, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("num_sent_pct", "숫자가 든 문장 비율", "%", 1, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("head_pct", "첫머리 잇는 말 비율", "%", 1, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("conn_per_sent", "문장 안 잇는 말", "회/문장", 2, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("ending_run_max", "같은 끝맺음 최대 연속", "회", 0, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("past_pct", "과거형 문장 비율", "%", 1, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
    ("mid_past_pct", "가운데(2~4토막) 과거형 비율", "%", 1, "흔한 범위보다 적어요", "흔한 범위보다 많아요"),
)
METRIC_KEYS = tuple(m[0] for m in METRICS)
IN_RANGE_TEXT = "흔한 범위 안"
FLOW_LABELS = ("1토막(처음)", "2토막", "3토막(가운데)", "4토막", "5토막(끝)")
FOOTNOTE = "합격 글의 가운데 절반(25~75%)과 견준 결과예요. 범위 밖이라고 틀린 글이 아니라, 흔한 모양과 다른 곳을 보여 줄 뿐이에요."

_PATS = None


def _patterns():
    global _PATS
    if _PATS is None:
        _PATS = measure.load_patterns(measure.PATTERNS)[0]
    return _PATS


def valid_types() -> list:
    return [ALL_TYPE] + list(measure.Q_TYPES)


def valid_jobs() -> list:
    return list(measure.ROLE_GROUPS)


def pct(vals, q: float):
    """선형 보간 백분위(q는 0~100). 비어 있으면 None."""
    clean = sorted(v for v in vals if v is not None)
    if not clean:
        return None
    k = (len(clean) - 1) * q / 100.0
    lo = int(k)
    hi = min(lo + 1, len(clean) - 1)
    if lo == hi:
        return float(clean[lo])
    return float(clean[lo] + (clean[hi] - clean[lo]) * (k - lo))


def _round(v, digits: int):
    if v is None:
        return None
    if digits <= 0:
        return round(v, 1) if abs(v - round(v)) > 1e-6 else int(round(v))
    return round(float(v), digits)


def _fmt(v, digits: int, unit: str = "") -> str:
    if v is None:
        return "-"
    if digits == 0 and isinstance(v, (int, float)) and abs(v - round(v)) < 1e-6:
        s = "%d" % int(round(v))
    elif digits == 0:
        s = "%.1f" % float(v)
    else:
        s = ("%." + str(digits) + "f") % float(v)
    return s + unit if unit else s


# ---------------------------------------------------------------- 글 한 편 재기

def measure_essay(text: str) -> dict:
    """글 한 편을 계측기(measure.py)와 같은 함수로 잰다. 문장은 돌려주지 않는다."""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    pats = _patterns()
    sents, n_par = measure.split_answer(t)
    body = [s for s in sents if not s["is_subtitle"]]
    n = len(body)
    endings = collections.Counter()
    lens = []
    num_sents = head_conns = inner_conns = 0
    run = run_max = 0
    last_e = None
    fp_tot = [0] * measure.FLOW_PARTS
    fp_past = [0] * measure.FLOW_PARTS
    fp_pres = [0] * measure.FLOW_PARTS
    fp_will = [0] * measure.FLOW_PARTS
    mid_tot = mid_past = 0

    for i, s in enumerate(body):
        ending, head, conns, has_num, _ = measure.measure_sentence(s["text"], pats)
        lens.append(len(s["text"]))
        endings[ending] += 1
        run = run + 1 if ending == last_e else 1
        last_e = ending
        if run > run_max:
            run_max = run
        if has_num:
            num_sents += 1
        if head and head not in measure.FIRST_SET:
            head_conns += 1
        inner_conns += len(conns)
        p = measure.flow_part(i, n)
        fp_tot[p] += 1
        if ending == "과거":
            fp_past[p] += 1
        elif ending == "현재":
            fp_pres[p] += 1
        elif ending == "다짐":
            fp_will[p] += 1
        if 1 <= p <= 3:
            mid_tot += 1
            if ending == "과거":
                mid_past += 1

    flow_past = [round(fp_past[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]
    flow_pres = [round(fp_pres[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]
    flow_will = [round(fp_will[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]

    return {
        "chars": len(t),
        "sentences": n,
        "sent_len_avg": round(sum(lens) / n, 1) if n else None,
        "paragraphs": n_par if t else 0,
        "num_sent_pct": round(num_sents / n * 100.0, 1) if n else None,
        "head_pct": round(head_conns / n * 100.0, 1) if n else None,
        "conn_per_sent": round(inner_conns / n, 2) if n else None,
        "ending_run_max": run_max,
        "past_pct": round(endings.get("과거", 0) / n * 100.0, 1) if n else None,
        "mid_past_pct": round(mid_past / mid_tot * 100.0, 1) if mid_tot else None,
        "flow_past": flow_past,
        "flow_pres": flow_pres,
        "flow_will": flow_will,
        "flow_counts": list(fp_tot),
    }


# ---------------------------------------------------------------- 합격 글 바탕 읽기 · 캐시

def _read_stats_meta(analysis_dir: pathlib.Path) -> dict:
    p = pathlib.Path(analysis_dir) / "통계.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("meta") if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def build_base(analysis_dir: pathlib.Path, norm_dir: pathlib.Path = None) -> dict:
    """분석/문항.jsonl · 문장.jsonl 에서 문장 없는 숫자 특징 바탕을 만든다.

    정리본(norm_dir)이 있으면 계측기(measure.run)와 같은 기준으로 같은 글(dup)과 나누기 불확실(low)을 뺀다.
    """
    adir = pathlib.Path(analysis_dir)
    q_path = adir / "문항.jsonl"
    s_path = adir / "문장.jsonl"
    if not q_path.is_file() or not s_path.is_file():
        raise FileNotFoundError("분석 파일이 없습니다: %s, %s" % (q_path, s_path))

    skip = {}
    if norm_dir is not None and pathlib.Path(norm_dir).is_dir():
        if any(pathlib.Path(norm_dir).glob("*.jsonl")):
            skip = words.stat_scope(norm_dir)

    q_meta = {}
    q_order = []
    with q_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            rid = r.get("id")
            if rid in skip:
                continue
            if r.get("chars") is None or not r.get("sentences"):
                continue
            key = (rid, r.get("q_no"))
            if key in q_meta:
                continue
            q_meta[key] = r
            q_order.append(key)

    # 문장.jsonl 한 번 훑으며 문항마다 첫머리 잇는 말, 문장 안 잇는 말, 토막별 시제 집계
    s_endings = collections.defaultdict(list)
    s_head = collections.Counter()
    s_conn = collections.Counter()
    with s_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("is_subtitle"):
                continue
            key = (r.get("id"), r.get("q_no"))
            if key not in q_meta:
                continue
            s_endings[key].append(r.get("ending"))
            h = r.get("head")
            if h and h not in measure.FIRST_SET:
                s_head[key] += 1
            s_conn[key] += len(r.get("connectors") or [])

    type_to_idx = {}
    types_list = []
    job_to_idx = {}
    jobs_list = []

    def _t_idx(name):
        if name not in type_to_idx:
            type_to_idx[name] = len(types_list)
            types_list.append(name)
        return type_to_idx[name]

    def _j_idx(name):
        if not name:
            return -1
        if name not in job_to_idx:
            job_to_idx[name] = len(jobs_list)
            jobs_list.append(name)
        return job_to_idx[name]

    rows = []
    for key in q_order:
        r = q_meta[key]
        ends = s_endings.get(key) or []
        n = len(ends) or int(r["sentences"])
        if n <= 0:
            continue
        t_idxs = [_t_idx(t) for t in (r.get("q_types") or [measure.Q_DEFAULT])]
        yr = r.get("pass_year")
        yr = int(yr) if isinstance(yr, int) and not isinstance(yr, bool) else None
        j_idx = _j_idx(r.get("role_group"))
        chars = int(r["chars"])
        savg = r.get("sent_len_avg")
        savg = round(float(savg), 1) if savg is not None else None
        paras = int(r["paragraphs"]) if r.get("paragraphs") is not None else 0
        nums = int(r.get("numbers") or 0)
        num_pct = round(nums / n * 100.0, 1)
        head_pct = round(s_head[key] / n * 100.0, 1)
        conn_ps = round(s_conn[key] / n, 2)
        run_max = int(r.get("ending_run_max") or 0)
        ec = r.get("ending_counts") or {}
        past_pct = round(ec.get("과거", 0) / n * 100.0, 1)

        fp_tot = [0] * measure.FLOW_PARTS
        fp_past = [0] * measure.FLOW_PARTS
        fp_pres = [0] * measure.FLOW_PARTS
        fp_will = [0] * measure.FLOW_PARTS
        mid_tot = mid_past = 0
        for i, e in enumerate(ends):
            p = measure.flow_part(i, len(ends))
            fp_tot[p] += 1
            if e == "과거":
                fp_past[p] += 1
            elif e == "현재":
                fp_pres[p] += 1
            elif e == "다짐":
                fp_will[p] += 1
            if 1 <= p <= 3:
                mid_tot += 1
                if e == "과거":
                    mid_past += 1
        mid_past_pct = round(mid_past / mid_tot * 100.0, 1) if mid_tot else None
        f_past = [round(fp_past[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]
        f_pres = [round(fp_pres[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]
        f_will = [round(fp_will[p] / fp_tot[p] * 100.0, 1) if fp_tot[p] else None for p in range(measure.FLOW_PARTS)]

        rows.append([
            t_idxs, yr, j_idx, chars, n, savg, paras,
            num_pct, head_pct, conn_ps, run_max, past_pct, mid_past_pct,
            f_past, f_pres, f_will, fp_tot, fp_past, fp_pres, fp_will,
        ])

    smeta = _read_stats_meta(adir)
    cmp_made_at = smeta.get("made_at") or stamp.deterministic_made_at([adir / "문항.jsonl", adir / "문장.jsonl"])
    meta = collections.OrderedDict(
        version=CACHE_VERSION,
        made_at=cmp_made_at,
        stats_made_at=smeta.get("made_at"),
        stats_version=smeta.get("version"),
        lexicon=smeta.get("lexicon") or measure.LEX.versions(),
        flow_parts=measure.FLOW_PARTS,
        min_cohort=MIN_COHORT,
        questions=len(rows),
    )
    return {"meta": meta, "types": types_list, "jobs": jobs_list, "rows": rows}


def write_cache(base: dict, cache_path: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(cache_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(base, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)
    return p


def load_base(analysis_dir: pathlib.Path, norm_dir: pathlib.Path = None, cache_path: pathlib.Path = None) -> tuple:
    """바탕 데이터를 읽는다. 캐시가 있고 지금 통계 판과 맞으면 캐시에서, 아니면 분석/ 파일에서 만든다.

    돌려주는 것: (base, source_kind) — source_kind 는 "cache" 또는 "raw".
    """
    adir = pathlib.Path(analysis_dir)
    cpath = pathlib.Path(cache_path) if cache_path else (adir / CACHE_NAME)
    smeta = _read_stats_meta(adir)
    want_made_at = smeta.get("made_at")
    if cpath.is_file():
        try:
            cached = json.loads(cpath.read_text(encoding="utf-8"))
            cmeta = cached.get("meta") if isinstance(cached, dict) else None
            if (
                isinstance(cmeta, dict)
                and cmeta.get("version") == CACHE_VERSION
                and isinstance(cached.get("rows"), list)
                and (want_made_at is None or cmeta.get("stats_made_at") == want_made_at)
            ):
                return cached, "cache"
        except (OSError, ValueError):
            pass
    return build_base(adir, norm_dir), "raw"


# ---------------------------------------------------------------- 견줄 무리 고르기 · 요약

def parse_years(spec, max_year: int):
    """--years 해석: '4'(최근 4해), '2023-2026', '2024' → (start_year, end_year)."""
    if spec is None or str(spec).strip() == "":
        return None
    s = str(spec).strip()
    m = re.fullmatch(r"(\d{4})\s*[-~]\s*(\d{4})", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            a, b = b, a
        return (a, b)
    if re.fullmatch(r"\d{4}", s):
        y = int(s)
        return (y, y)
    if re.fullmatch(r"\d{1,2}", s):
        n = int(s)
        if n <= 0:
            raise ValueError("--years 는 1 이상이어야 합니다: %s" % s)
        end = max_year or datetime.date.today().year
        return (end - n + 1, end)
    raise ValueError("--years 모양이 맞지 않습니다(예: 4, 2023-2026, 2024): %s" % s)


def parse_chars(spec):
    """--chars 해석: '550-850' 또는 '700'(±20%) → (min_chars, max_chars)."""
    if spec is None or str(spec).strip() == "":
        return None
    s = str(spec).strip()
    m = re.fullmatch(r"(\d+)\s*[-~]\s*(\d+)", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            a, b = b, a
        return (a, b)
    if re.fullmatch(r"\d+", s):
        v = int(s)
        if v <= 0:
            raise ValueError("--chars 는 1 이상이어야 합니다: %s" % s)
        band = max(50, int(round(v * CHARS_BAND_RATIO)))
        return (max(1, v - band), v + band)
    raise ValueError("--chars 모양이 맞지 않습니다(예: 550-850, 700): %s" % s)


def parse_jobs(spec):
    """--job 해석: '데이터·AI' 또는 '데이터·AI,IT·SW' → [직무군, ...]."""
    if spec is None or str(spec).strip() == "":
        return None
    parts = [x.strip() for x in str(spec).split(",") if x.strip()]
    return parts or None


def _filter_rows(base: dict, q_type: str, years_range, chars_range, jobs_list) -> list:
    types_list = base["types"]
    jobs_names = base["jobs"]
    t_idx = None
    if q_type and q_type != ALL_TYPE:
        if q_type not in types_list:
            return []
        t_idx = types_list.index(q_type)
    j_idxs = None
    if jobs_list:
        j_idxs = {jobs_names.index(j) for j in jobs_list if j in jobs_names}
        if not j_idxs:
            return []
    out = []
    for row in base["rows"]:
        if t_idx is not None and t_idx not in row[0]:
            continue
        if years_range is not None:
            yr = row[1]
            if yr is None or not (years_range[0] <= yr <= years_range[1]):
                continue
        if j_idxs is not None:
            if row[2] not in j_idxs:
                continue
        if chars_range is not None:
            ch = row[3]
            if not (chars_range[0] <= ch <= chars_range[1]):
                continue
        out.append(row)
    return out


def describe_filters(q_type: str, years_range, chars_range, jobs_list) -> str:
    bits = [q_type or ALL_TYPE]
    if years_range:
        bits.append("%d년" % years_range[0] if years_range[0] == years_range[1] else "%d~%d년" % years_range)
    if chars_range:
        bits.append("%d~%d자" % chars_range)
    if jobs_list:
        bits.append("·".join(jobs_list) if len(jobs_list) == 1 else ", ".join(jobs_list))
    return " / ".join(bits)


def select_cohort(base: dict, q_type: str = ALL_TYPE, years=None, chars=None, jobs=None, min_cohort: int = MIN_COHORT) -> dict:
    """조건에 맞는 합격 글 무리를 고른다. min_cohort 보다 적으면 job → chars → years → type 차례로 넓힌다."""
    yrs_present = [r[1] for r in base["rows"] if r[1] is not None]
    max_yr = max(yrs_present) if yrs_present else None
    years_range = parse_years(years, max_yr)
    chars_range = parse_chars(chars)
    jobs_list = parse_jobs(jobs)
    q_type = q_type or ALL_TYPE

    requested = {
        "type": q_type,
        "years": list(years_range) if years_range else None,
        "chars": list(chars_range) if chars_range else None,
        "jobs": jobs_list,
        "label": describe_filters(q_type, years_range, chars_range, jobs_list),
    }

    rows = _filter_rows(base, q_type, years_range, chars_range, jobs_list)
    requested_n = len(rows)
    widened = False
    relaxed = []
    cur_t, cur_y, cur_c, cur_j = q_type, years_range, chars_range, jobs_list

    if len(rows) < min_cohort:
        steps = [
            ("job", lambda: (cur_t, cur_y, cur_c, None)),
            ("chars", lambda: (cur_t, cur_y, None, cur_j)),
            ("years", lambda: (cur_t, None, cur_c, cur_j)),
            ("type", lambda: (ALL_TYPE, cur_y, cur_c, cur_j)),
        ]
        for step_name, fn in steps:
            nt, ny, nc, nj = fn()
            if (nt, ny, nc, nj) == (cur_t, cur_y, cur_c, cur_j):
                continue
            cur_t, cur_y, cur_c, cur_j = nt, ny, nc, nj
            relaxed.append(step_name)
            cand = _filter_rows(base, cur_t, cur_y, cur_c, cur_j)
            if len(cand) > len(rows):
                rows = cand
                widened = True
            if len(rows) >= min_cohort:
                break

    used = {
        "type": cur_t,
        "years": list(cur_y) if cur_y else None,
        "chars": list(cur_c) if cur_c else None,
        "jobs": cur_j,
        "label": describe_filters(cur_t, cur_y, cur_c, cur_j),
    }
    notice = ""
    if widened:
        notice = "고른 조건(%s)의 합격 글이 %d편이라(기준 %d편 미만), %s(%d편)로 넓혀 견줬어요." % (
            requested["label"], requested_n, min_cohort, used["label"], len(rows)
        )
        if len(rows) < min_cohort:
            notice += " 넓혀도 기준보다 적어 숫자는 참고로만 봐 주세요."
    elif len(rows) < min_cohort:
        notice = "견줄 합격 글이 %d편뿐이에요(기준 %d편 미만). 숫자는 참고로만 봐 주세요." % (len(rows), min_cohort)

    return {
        "requested": requested,
        "requested_n": requested_n,
        "used": used,
        "n": len(rows),
        "min_cohort": min_cohort,
        "widened": widened,
        "relaxed": relaxed,
        "small": len(rows) < min_cohort,
        "notice": notice,
        "rows": rows,
    }


def summarize_cohort(cohort: dict) -> dict:
    """고른 합격 글 무리의 지표별 p25 · p50 · p75 와 다섯 토막 시제 흐름을 계산한다."""
    rows = cohort["rows"]
    # row index mapping in build_base:
    # 3:chars, 4:sentences, 5:sent_len_avg, 6:paragraphs, 7:num_sent_pct,
    # 8:head_pct, 9:conn_per_sent, 10:ending_run_max, 11:past_pct, 12:mid_past_pct,
    # 13:f_past, 14:f_pres, 15:f_will, 16:fp_tot, 17:fp_past, 18:fp_pres, 19:fp_will
    idx_map = {
        "chars": 3, "sentences": 4, "sent_len_avg": 5, "paragraphs": 6,
        "num_sent_pct": 7, "head_pct": 8, "conn_per_sent": 9,
        "ending_run_max": 10, "past_pct": 11, "mid_past_pct": 12,
    }
    metrics = {}
    for key, _, _, digits, _, _ in METRICS:
        col = idx_map[key]
        vals = [r[col] for r in rows if r[col] is not None]
        metrics[key] = {
            "n": len(vals),
            "p25": _round(pct(vals, 25), digits),
            "p50": _round(pct(vals, 50), digits),
            "p75": _round(pct(vals, 75), digits),
        }

    flow = []
    for p in range(measure.FLOW_PARTS):
        p_vals = [r[13][p] for r in rows if r[13][p] is not None]
        tot_s = sum(r[16][p] for r in rows)
        past_s = sum(r[17][p] for r in rows)
        pres_s = sum(r[18][p] for r in rows)
        will_s = sum(r[19][p] for r in rows)
        flow.append({
            "part": p + 1,
            "label": FLOW_LABELS[p],
            "past_p25": _round(pct(p_vals, 25), 1),
            "past_p50": _round(pct(p_vals, 50), 1),
            "past_p75": _round(pct(p_vals, 75), 1),
            "past_pooled": round(past_s / tot_s * 100.0, 1) if tot_s else None,
            "pres_pooled": round(pres_s / tot_s * 100.0, 1) if tot_s else None,
            "will_pooled": round(will_s / tot_s * 100.0, 1) if tot_s else None,
        })

    return {
        "requested": cohort["requested"],
        "requested_n": cohort["requested_n"],
        "used": cohort["used"],
        "n": cohort["n"],
        "min_cohort": cohort["min_cohort"],
        "widened": cohort["widened"],
        "relaxed": cohort["relaxed"],
        "small": cohort["small"],
        "notice": cohort["notice"],
        "metrics": metrics,
        "flow": flow,
    }


# ---------------------------------------------------------------- 사실 지키기 (경험 기록 숫자 대조)

def _extract_experience_numbers(root_dir: pathlib.Path) -> tuple:
    """경험/ 폴더에서 (전체 경험 기록의 숫자, 확인된 숫자, 확인이 안 된 숫자)를 모은다.

    tools/exp/exp.py 와 tools/exp/exp_gauge.py 를 그대로 쓰고, JSON의 판·날짜 같은 관리 칸은 뺀다.
    """
    exp_dir = TOOLS / "exp"
    if str(exp_dir) not in sys.path:
        sys.path.insert(0, str(exp_dir))
    import exp  # noqa: E402
    import exp_gauge  # noqa: E402

    ws = exp.Workspace(pathlib.Path(root_dir))
    snap = ws.snapshot()
    confirmed_label = ws.forms.checks[0]
    prose = []
    confirmed_vals = []
    unconfirmed_vals = []

    for pdoc in snap.projects.values():
        for k in ("title", "org", "period", "summary", "one_line"):
            if isinstance(pdoc.get(k), str) and pdoc[k].strip():
                prose.append(pdoc[k])
        for ep in pdoc.get("episodes") or []:
            for k in ("title", "one_line", "when", "my_part"):
                if isinstance(ep.get(k), str) and ep[k].strip():
                    prose.append(ep[k])
            for v in (ep.get("answers") or {}).values():
                if isinstance(v, str) and v.strip():
                    prose.append(v)
            for v in (ep.get("record") or {}).values():
                if isinstance(v, str) and v.strip():
                    prose.append(v)
            for m in ep.get("memos") or []:
                if isinstance(m, dict) and isinstance(m.get("text"), str) and m["text"].strip():
                    prose.append(m["text"])
            for a in ep.get("asks") or []:
                if isinstance(a, dict) and isinstance(a.get("a"), str) and a["a"].strip():
                    prose.append(a["a"])
            for pc in ep.get("pieces") or []:
                if isinstance(pc, dict) and isinstance(pc.get("text"), str) and pc["text"].strip():
                    prose.append(pc["text"])
            for n in ep.get("numbers") or []:
                if not isinstance(n, dict):
                    continue
                val = (n.get("value") or "").strip()
                if not val:
                    continue
                blob = " ".join(x for x in (val, (n.get("meaning") or "").strip(), (n.get("basis") or "").strip()) if x)
                if n.get("checked") == confirmed_label:
                    confirmed_vals.append(blob)
                else:
                    unconfirmed_vals.append(blob)

    if getattr(snap, "me", None) and isinstance(snap.me, dict):
        for k, v in snap.me.items():
            if k in ("version", "updated", "schema", "changes"):
                continue
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        for fk, fv in item.items():
                            if fk not in ("id", "checked", "from") and isinstance(fv, str) and fv.strip():
                                prose.append(fv)
                    elif isinstance(item, str) and item.strip():
                        prose.append(item)
            elif isinstance(v, str) and v.strip():
                prose.append(v)

    known_all = exp_gauge.known_numbers(prose + confirmed_vals + unconfirmed_vals)
    known_confirmed = exp_gauge.known_numbers(confirmed_vals)
    known_unconfirmed = exp_gauge.known_numbers(unconfirmed_vals)
    return known_all, known_confirmed, known_unconfirmed


def check_numbers(text: str, exp_numbers: tuple) -> dict:
    """글 속 숫자 가운데 경험 기록에 없거나 확인이 안 된 것을 찾는다(문장은 싣지 않는다)."""
    exp_dir = TOOLS / "exp"
    if str(exp_dir) not in sys.path:
        sys.path.insert(0, str(exp_dir))
    import exp_gauge  # noqa: E402

    known_all, known_confirmed, known_unconfirmed = exp_numbers
    found = []
    unknown = []
    unchecked = []
    seen = set()
    for n in exp_gauge.find_numbers(text):
        if n.shown in seen:
            continue
        seen.add(n.shown)
        found.append(n.shown)
        if not any(exp_gauge.same_number(n, k) for k in known_all):
            unknown.append(n.shown)
        elif any(exp_gauge.same_number(n, k) for k in known_unconfirmed) and not any(
            exp_gauge.same_number(n, k) for k in known_confirmed
        ):
            unchecked.append(n.shown)
    return {
        "found_count": len(found),
        "found_numbers": found,
        "unknown_count": len(unknown),
        "unknown_numbers": unknown,
        "unchecked_count": len(unchecked),
        "unchecked_numbers": unchecked,
    }


# ---------------------------------------------------------------- 견주기

def _position(val, p25, p75, low_text: str, high_text: str) -> tuple:
    if val is None or p25 is None or p75 is None:
        return "none", "견줄 값이 없어요"
    if val < p25:
        return "below", low_text
    if val > p75:
        return "above", high_text
    return "in", IN_RANGE_TEXT


def compare_one(text: str, cohort_summary: dict, label: str = "(입력)", exp_numbers=None) -> dict:
    """글 한 편을 합격 글 무리 요약에 견준다. 글의 문장은 결과에 넣지 않는다."""
    m = measure_essay(text)
    rows = []
    in_cnt = below_cnt = above_cnt = compared_cnt = 0
    for key, name, unit, digits, low_t, high_t in METRICS:
        ref = cohort_summary["metrics"][key]
        val = m[key]
        status, note = _position(val, ref["p25"], ref["p75"], low_t, high_t)
        if status != "none":
            compared_cnt += 1
            if status == "in":
                in_cnt += 1
            elif status == "below":
                below_cnt += 1
            elif status == "above":
                above_cnt += 1
        rows.append({
            "key": key,
            "name": name,
            "unit": unit,
            "digits": digits,
            "value": _round(val, digits),
            "p25": ref["p25"],
            "p50": ref["p50"],
            "p75": ref["p75"],
            "status": status,
            "note": note,
        })

    flow_rows = []
    for p in range(measure.FLOW_PARTS):
        fref = cohort_summary["flow"][p]
        val = m["flow_past"][p]
        status, note = _position(val, fref["past_p25"], fref["past_p75"], "흔한 범위보다 적어요", "흔한 범위보다 많아요")
        flow_rows.append({
            "part": p + 1,
            "label": FLOW_LABELS[p],
            "sentences": m["flow_counts"][p],
            "past_pct": val,
            "pres_pct": m["flow_pres"][p],
            "will_pct": m["flow_will"][p],
            "cohort_past_p25": fref["past_p25"],
            "cohort_past_p50": fref["past_p50"],
            "cohort_past_p75": fref["past_p75"],
            "cohort_past_pooled": fref["past_pooled"],
            "cohort_pres_pooled": fref["pres_pooled"],
            "cohort_will_pooled": fref["will_pooled"],
            "status": status,
            "note": note,
        })

    out = {
        "label": label,
        "in_range": in_cnt,
        "below_range": below_cnt,
        "above_range": above_cnt,
        "compared": compared_cnt,
        "metrics": rows,
        "flow": flow_rows,
    }
    if exp_numbers is not None:
        out["numbers"] = check_numbers(text, exp_numbers)
    return out


def compare_batch(items: list, cohort_summary: dict, exp_numbers=None) -> dict:
    """여러 편[(label, text), ...]을 한꺼번에 견주고 묶음 요약을 만든다."""
    results = [compare_one(text, cohort_summary, label=label, exp_numbers=exp_numbers) for label, text in items]
    in_counts = [r["in_range"] for r in results]
    per_metric = []
    for idx, (key, name, unit, digits, low_t, high_t) in enumerate(METRICS):
        vals = [r["metrics"][idx]["value"] for r in results if r["metrics"][idx]["value"] is not None]
        ref = cohort_summary["metrics"][key]
        med = _round(pct(vals, 50), digits)
        status, note = _position(med, ref["p25"], ref["p75"], low_t, high_t)
        per_metric.append({
            "key": key,
            "name": name,
            "unit": unit,
            "digits": digits,
            "median": med,
            "p25": ref["p25"],
            "p50": ref["p50"],
            "p75": ref["p75"],
            "in_count": sum(1 for r in results if r["metrics"][idx]["status"] == "in"),
            "below_count": sum(1 for r in results if r["metrics"][idx]["status"] == "below"),
            "above_count": sum(1 for r in results if r["metrics"][idx]["status"] == "above"),
            "status": status,
            "note": note,
        })

    batch_summary = {
        "count": len(results),
        "metrics_total": len(METRICS),
        "in_range_p25": _round(pct(in_counts, 25), 1),
        "in_range_p50": _round(pct(in_counts, 50), 1),
        "in_range_p75": _round(pct(in_counts, 75), 1),
        "metrics": per_metric,
    }
    if exp_numbers is not None:
        batch_summary["numbers"] = {
            "essays_with_unknown": sum(1 for r in results if r["numbers"]["unknown_count"] > 0),
            "unknown_total": sum(r["numbers"]["unknown_count"] for r in results),
            "essays_with_unchecked": sum(1 for r in results if r["numbers"]["unchecked_count"] > 0),
            "unchecked_total": sum(r["numbers"]["unchecked_count"] for r in results),
        }

    return {
        "cohort": cohort_summary,
        "footnote": FOOTNOTE,
        "results": results,
        "summary": batch_summary if len(results) > 1 else None,
    }


# ---------------------------------------------------------------- 사람이 읽는 표

def format_one_text(res: dict) -> list:
    lines = ["[%s] 흔한 범위 안: %d / %d개 지표 (아래 %d · 위 %d)" % (
        res["label"], res["in_range"], res["compared"], res["below_range"], res["above_range"]
    )]
    lines.append("| 지표 | 내 글 | 합격 글 가운데 값 | 가운데 절반(25~75%) | 위치 |")
    lines.append("|---|---:|---:|---:|---|")
    for m in res["metrics"]:
        u = m["unit"]
        d = m["digits"]
        iqr = "%s ~ %s" % (_fmt(m["p25"], d, u), _fmt(m["p75"], d, u)) if m["p25"] is not None else "-"
        lines.append("| %s | %s | %s | %s | %s |" % (
            m["name"], _fmt(m["value"], d, u), _fmt(m["p50"], d, u), iqr, m["note"]
        ))
    lines.append("")
    lines.append("다섯 토막 시제 흐름 (과거형 비율 · 괄호는 합격 글 전체 토막 비율)")
    lines.append("| 자리 | 내 글 과거형 | 합격 글 가운데(25~75%) | 합격 글 전체(과거/현재/다짐) | 위치 |")
    lines.append("|---|---:|---:|---:|---|")
    for f in res["flow"]:
        iqr = "%s (%s~%s)" % (
            _fmt(f["cohort_past_p50"], 1, "%"),
            _fmt(f["cohort_past_p25"], 1, "%"),
            _fmt(f["cohort_past_p75"], 1, "%"),
        ) if f["cohort_past_p50"] is not None else "-"
        pooled = "%s / %s / %s" % (
            _fmt(f["cohort_past_pooled"], 1, "%"),
            _fmt(f["cohort_pres_pooled"], 1, "%"),
            _fmt(f["cohort_will_pooled"], 1, "%"),
        )
        lines.append("| %s | %s | %s | %s | %s |" % (
            f["label"], _fmt(f["past_pct"], 1, "%"), iqr, pooled, f["note"]
        ))
    if "numbers" in res:
        nb = res["numbers"]
        lines.append("")
        lines.append("사실 지키기(경험 기록 숫자 대조): 글 속 숫자 %d개 · 기록에 없음 %d개%s · 확인 필요 %d개%s" % (
            nb["found_count"],
            nb["unknown_count"],
            (" (" + ", ".join(nb["unknown_numbers"]) + ")") if nb["unknown_numbers"] else "",
            nb["unchecked_count"],
            (" (" + ", ".join(nb["unchecked_numbers"]) + ")") if nb["unchecked_numbers"] else "",
        ))
    return lines


def format_report(report: dict, summary_only: bool = False) -> str:
    c = report["cohort"]
    lines = [
        "견줄 합격 글 무리: %s (%d편)" % (c["used"]["label"], c["n"]),
    ]
    if c["notice"]:
        lines.append("안내: %s" % c["notice"])
    lines.append("")

    if not summary_only:
        for res in report["results"]:
            lines.extend(format_one_text(res))
            lines.append("")

    s = report.get("summary")
    if s:
        lines.append("=== 묶음 요약 (%d편) ===" % s["count"])
        lines.append("편마다 흔한 범위 안 지표 수: 가운데 값 %s개 / %d개 (사분위 %s ~ %s개)" % (
            _fmt(s["in_range_p50"], 1), s["metrics_total"], _fmt(s["in_range_p25"], 1), _fmt(s["in_range_p75"], 1)
        ))
        lines.append("| 지표 | 묶음 가운데 값 | 합격 글 가운데(25~75%) | 안 / 아래 / 위 | 묶음 위치 |")
        lines.append("|---|---:|---:|---:|---|")
        for m in s["metrics"]:
            u = m["unit"]
            d = m["digits"]
            ref_s = "%s (%s~%s)" % (_fmt(m["p50"], d, u), _fmt(m["p25"], d, u), _fmt(m["p75"], d, u))
            lines.append("| %s | %s | %s | %d / %d / %d | %s |" % (
                m["name"], _fmt(m["median"], d, u), ref_s, m["in_count"], m["below_count"], m["above_count"], m["note"]
            ))
        if "numbers" in s:
            sn = s["numbers"]
            lines.append("사실 지키기 묶음 요약: 기록에 없는 숫자 %d건(%d편) · 확인 필요 숫자 %d건(%d편)" % (
                sn["unknown_total"], sn["essays_with_unknown"], sn["unchecked_total"], sn["essays_with_unchecked"]
            ))
        lines.append("")

    lines.append(report["footnote"])
    return "\n".join(lines)


# ---------------------------------------------------------------- 입력 파일 모으기 · CLI

def collect_inputs(paths: list) -> list:
    """파일과 폴더(안의 .txt/.md)를 이름 차례로 읽어 [(표시 이름, 본문)] 을 돌려준다."""
    if not paths or paths == ["-"]:
        return [("(표준 입력)", sys.stdin.read())]
    files = []
    for raw in paths:
        if raw == "-":
            files.append(("(표준 입력)", sys.stdin.read()))
            continue
        p = pathlib.Path(raw)
        if p.is_dir():
            found = sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() in TEXT_EXTS)
            if not found:
                raise FileNotFoundError("폴더에 읽을 글(.txt, .md)이 없습니다: %s" % p)
            for fp in found:
                files.append((fp.name, fp.read_text(encoding="utf-8")))
        elif p.is_file():
            files.append((p.name, p.read_text(encoding="utf-8")))
        else:
            raise FileNotFoundError("파일이나 폴더를 찾을 수 없습니다: %s" % p)
    return files


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="내 글(AI 글 포함)이 같은 문항 유형의 합격 글 흔한 범위에서 어디가 다른지 잰다.")
    ap.add_argument("paths", nargs="*", help="글 파일이나 폴더(생략하거나 '-'면 표준 입력)")
    ap.add_argument("--type", dest="q_type", default=ALL_TYPE, help="문항 유형(기본: 전체. 사전의 값: %s)" % ", ".join(measure.Q_TYPES))
    ap.add_argument("--years", default=None, help="최근 해 수(예: 4) 또는 연도 범위(예: 2023-2026)")
    ap.add_argument("--chars", default=None, help="글자 수 범위(예: 550-850) 또는 목표 글자 수(예: 700, ±20%%)")
    ap.add_argument("--job", default=None, help="직무군(쉼표로 여럿 가능. 사전의 값: %s)" % ", ".join(measure.ROLE_GROUPS))
    ap.add_argument("--root", default=None, help="내 경험 폴더(경험/)가 있는 자리. 주면 경험 기록에 없거나 확인 안 된 숫자를 함께 본다")
    ap.add_argument("--analysis", default=str(ROOT / "분석"), help="분석 폴더 자리(기본: 분석/)")
    ap.add_argument("--norm", default=str(ROOT / "모범" / "정리"), help="정리본 폴더 자리(같은 글 · 낮은 신뢰도를 뺄 때 쓴다)")
    ap.add_argument("--cache", default=None, help="미리 만든 바탕 파일 자리(기본: 분석/%s)" % CACHE_NAME)
    ap.add_argument("--build-cache", action="store_true", help="바탕 파일(문장 없는 숫자 특징 캐시)만 새로 만들고 끝낸다")
    ap.add_argument("--min-cohort", type=int, default=MIN_COHORT, help="견줄 무리 최소 편수(기본: %d)" % MIN_COHORT)
    ap.add_argument("--summary-only", action="store_true", help="여러 편일 때 편별 표를 빼고 묶음 요약만 보인다")
    ap.add_argument("--json", action="store_true", help="JSON으로 낸다")
    args = ap.parse_args(argv)

    adir = pathlib.Path(args.analysis)
    ndir = pathlib.Path(args.norm) if args.norm else None
    cpath = pathlib.Path(args.cache) if args.cache else (adir / CACHE_NAME)

    if args.build_cache:
        t0 = time.perf_counter()
        base = build_base(adir, ndir)
        out_p = write_cache(base, cpath)
        elapsed = time.perf_counter() - t0
        if args.json:
            print(json.dumps({"cache": str(out_p), "meta": base["meta"], "seconds": round(elapsed, 2)}, ensure_ascii=False, indent=2))
        else:
            print("바탕 파일 만듦: %s (문항 %d개, 통계 판 %s, %.2f초)" % (
                out_p, base["meta"]["questions"], base["meta"].get("stats_made_at") or "없음", elapsed
            ))
        return 0

    if args.q_type not in valid_types():
        print("알 수 없는 문항 유형입니다: %s (쓸 수 있는 값: %s)" % (args.q_type, ", ".join(valid_types())), file=sys.stderr)
        return 2
    jobs_parsed = parse_jobs(args.job)
    if jobs_parsed:
        bad_jobs = [j for j in jobs_parsed if j not in valid_jobs()]
        if bad_jobs:
            print("알 수 없는 직무군입니다: %s (쓸 수 있는 값: %s)" % (", ".join(bad_jobs), ", ".join(valid_jobs())), file=sys.stderr)
            return 2

    try:
        items = collect_inputs(args.paths)
        base, base_src = load_base(adir, ndir, cpath)
        cohort = select_cohort(base, q_type=args.q_type, years=args.years, chars=args.chars, jobs=args.job, min_cohort=args.min_cohort)
    except (FileNotFoundError, ValueError) as e:
        print("멈춤: %s" % e, file=sys.stderr)
        return 1

    exp_numbers = _extract_experience_numbers(pathlib.Path(args.root)) if args.root else None
    csum = summarize_cohort(cohort)
    csum["base_source"] = base_src
    csum["base_stats_made_at"] = (base.get("meta") or {}).get("stats_made_at")
    report = compare_batch(items, csum, exp_numbers=exp_numbers)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report, summary_only=args.summary_only))
    return 0


if __name__ == "__main__":
    sys.exit(main())
