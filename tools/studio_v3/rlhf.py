#!/usr/bin/env python3
"""커리어 스튜디오 v3 2단계 RLHF (인간 피드백 기반 문체 학습) 엔진.

1단계 · 로컬 합격 자소서 문체 고르기 (corpus_rlhf):
- 이 컴퓨터 로컬의 모범/정리/LK.jsonl(전체 10개 직무군 · 전체 연도, 방법/사전/직무군.json 기준)을
  SQLite 디스크 색인 캐시로 빠르게 탐색하고, 글 전체 👍/👎/보류 평가와 문장 하이라이트를 기록한다.
- [절대 원칙] 남의 합격 자소서 원문 문장은 절대로 외부 AI 프롬프트에 넣거나 복사하지 않는다.
  오직 사용자가 고른 글들의 구조·호흡·도입·종결·하이라이트 태그 통계와 사용자 본인의 짧은 메모만
  집계해 문체 선호 규칙으로 변환한다.

2단계 · 내 자소서 초안 RLHF (draft_rlhf):
- 사용자가 본인 초안에서 문장별 👍/👎(이유 태그 포함)를 찍거나, A안 vs B안을 비교 선택한 이력을
  로컬 SQLite(career_db/career.db)에 저장하고, 다음 작성·윤문 프롬프트에 자동 주입한다.
"""
import contextlib
import json
import os
import pathlib
import re
import sqlite3
import statistics
import threading
from collections import Counter

import db as v3_db

ROOT = pathlib.Path(__file__).resolve().parents[2]
_DATA_HOME = pathlib.Path(os.environ.get("JASO_STUDIO_BASE") or ROOT)
_DEFAULT_LK_PATH = _DATA_HOME / "모범" / "정리" / "LK.jsonl"
_DEFAULT_QMETA_PATH = _DATA_HOME / "분석" / "문항.jsonl"
LK_PATH = _DEFAULT_LK_PATH
QMETA_PATH = _DEFAULT_QMETA_PATH

ROLE_GROUP_DICT_PATH = ROOT / "방법" / "사전" / "직무군.json"
QTYPE_DICT_PATH = ROOT / "방법" / "사전" / "문항유형.json"

MIN_LIKES_FOR_STAT_RULES = 3
_INDEX_SCHEMA_VER = "v3_all10_20261220"

HIGHLIGHT_TAGS = [
    {"id": "natural_open", "label": "자연스러운 도입", "polarity": "good"},
    {"id": "trial_scene", "label": "시행착오·현장감", "polarity": "good"},
    {"id": "calm_flow", "label": "차분한 호흡·전개", "polarity": "good"},
    {"id": "honest_learn", "label": "솔직한 배움·숨구멍", "polarity": "good"},
    {"id": "plain_close", "label": "담백한 마무리", "polarity": "good"},
    {"id": "awkward_ai", "label": "어색·과장·AI 느낌", "polarity": "bad"},
]

DRAFT_GOOD_TAGS = ("내 말투 맞음", "자연스러운 호흡", "현장감 살아남", "담백한 마무리")
DRAFT_BAD_TAGS = ("AI 카피 느낌", "과장·억지 연결", "너무 압축됨", "내 말투 아님", "공고 용어 억지")

# 분석/문항.jsonl 의 예전 표기만 방법/사전/문항유형.json 의 표준 이름으로 이어 준다
_QTYPE_ALIAS = {
    "입사 후 포부": "입사 후 계획",
    "협업·소통": "협업·갈등",
    "도전·성취": "도전·목표",
    "실패·극복": "실패·약점",
    "성장과정": "성장·가치관",
    "가치관·성격": "성장·가치관",
    "산업·이슈": "산업 이슈",
}

_DICT_LOCK = threading.Lock()
_ROLE_DICT_CACHE = {"mtime": None, "groups": [], "default": "기타"}
_QTYPE_DICT_CACHE = {"mtime": None, "names": [], "default": "기타", "compiled": []}

_CACHE_LOCK = threading.Lock()
_CORPUS_CACHE = None
_CORPUS_CACHE_KEY = None
_CORPUS_MAP_CACHE = None
_SQLITE_BUILD_LOCK = threading.Lock()

# 미리 컴파일한 정규식 (코퍼스 3만 건 색인 속도 최적화)
_RE_END_PUNCT = re.compile(r"(?:다|요|까)[.?!]?$")
_RE_TERM_PUNCT = re.compile(r"[.?!]$")
_RE_BLANK_SPLIT = re.compile(r"\n\s*\n")
_RE_WS_COLLAPSE = re.compile(r"\s+")
_RE_SENT_SPLIT = re.compile(r"(?<=[.?!])\s+")
_RE_OPEN_FIRST = re.compile(r"^(?:저는|제가|제\s)")
_RE_OPEN_EXP = re.compile(r"(?:에서|당시|때|프로젝트|인턴|활동|동아리|수업|연구|근무|대회|공모전|실습)")
_RE_OPEN_VIEW = re.compile(r"(?:생각합니다|중요하다고|가치|원칙|기준|신조|믿습니다)")
_RE_END_CONTRIB = re.compile(r"기여하(?:겠|고\s*싶)")
_RE_END_WISH = re.compile(r"고\s*싶습니다\.?$")
_RE_END_BECOME = re.compile(r"되겠습니다\.?$")
_RE_END_GROW = re.compile(r"성장하겠습니다\.?$")
_RE_END_THINK = re.compile(r"생각합니다\.?$")
_RE_END_REFLECT = re.compile(r"(?:배웠|느꼈|깨달았|체감했|되었습니다|있었습니다|얻었습니다)\.?$")
_RE_END_WILL = re.compile(r"겠습니다\.?$")
_RE_NUMS = re.compile(r"(?<!20)\b\d+(?:\.\d+)?\s*(?:%|배|건|명|시간|일|주|개월|년|원|억|만|초|분|위|등|개|회|점)")
_RE_TRIAL = re.compile(r"(?:처음에는|처음엔|고민|막막|어려움|시행착오|쉽지\s*않|한계|갈등|의견\s*차이|부족)")
_RE_REFLECT = re.compile(r"(?:배웠|느꼈|체감했|깨달았|알게\s*되었)")
_CLAUSAL_COMMA_RE = re.compile(r"[가-힣](?:고|며|면서|는데|인데|은데|ㄴ데|지만|서|보니|으니|므로|기에),")
_AMBIGUOUS_NOTE_RE = re.compile(r"^(?:애매|뭔가\s*애매|보통|그냥|무난|글쎄|잘\s*모르)[가-힣\s.!]*$")
_RE_HANGUL_SYLLABLE = re.compile(r"[가-힣]")
_RE_WORD_TOKEN = re.compile(r"[가-힣A-Za-z0-9]{2,}")


# ==================== 사전 단일 원천 읽기 (L-151, L-156) ====================

def list_role_groups() -> list:
    """방법/사전/직무군.json 의 10개 직무군 이름을 사전 차례 그대로 돌려준다."""
    try:
        st = ROLE_GROUP_DICT_PATH.stat()
        mtime = st.st_mtime_ns
    except OSError:
        return ["기타"]
    with _DICT_LOCK:
        if _ROLE_DICT_CACHE["mtime"] == mtime and _ROLE_DICT_CACHE["groups"]:
            return list(_ROLE_DICT_CACHE["groups"])
        try:
            data = json.loads(ROLE_GROUP_DICT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ["기타"]
        groups = [str(g.get("name") or "").strip() for g in (data.get("groups") or []) if str(g.get("name") or "").strip()]
        default = str(data.get("default") or "기타").strip() or "기타"
        if default not in groups:
            groups.append(default)
        _ROLE_DICT_CACHE["mtime"] = mtime
        _ROLE_DICT_CACHE["groups"] = groups
        _ROLE_DICT_CACHE["default"] = default
        return list(groups)


def _get_qtype_dict() -> dict:
    """방법/사전/문항유형.json 의 유형 이름과 컴파일된 정규식을 캐싱해 돌려준다."""
    try:
        st = QTYPE_DICT_PATH.stat()
        mtime = st.st_mtime_ns
    except OSError:
        return {"names": ["기타"], "default": "기타", "compiled": []}
    with _DICT_LOCK:
        if _QTYPE_DICT_CACHE["mtime"] == mtime and _QTYPE_DICT_CACHE["names"]:
            return {
                "names": list(_QTYPE_DICT_CACHE["names"]),
                "default": _QTYPE_DICT_CACHE["default"],
                "compiled": list(_QTYPE_DICT_CACHE["compiled"]),
            }
        try:
            data = json.loads(QTYPE_DICT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"names": ["기타"], "default": "기타", "compiled": []}
        names = []
        compiled = []
        default = str(data.get("default") or "기타").strip() or "기타"
        for item in data.get("types") or []:
            nm = str(item.get("name") or "").strip()
            if not nm:
                continue
            names.append(nm)
            pats = [pat for pat in (item.get("patterns") or []) if isinstance(pat, str) and pat]
            if pats:
                try:
                    rx = re.compile("|".join("(?:%s)" % pat for pat in pats), re.I)
                    compiled.append((nm, rx))
                except re.error:
                    for pat in pats:
                        try:
                            compiled.append((nm, re.compile(pat, re.I)))
                        except re.error:
                            continue
        if default not in names:
            names.append(default)
        _QTYPE_DICT_CACHE["mtime"] = mtime
        _QTYPE_DICT_CACHE["names"] = names
        _QTYPE_DICT_CACHE["default"] = default
        _QTYPE_DICT_CACHE["compiled"] = compiled
        return {"names": list(names), "default": default, "compiled": list(compiled)}


def classify_qtypes(text: str, max_count: int = 2) -> list:
    """방법/사전/문항유형.json 규칙만으로 문항 글의 정규화된 문항 유형을 분류한다."""
    qd = _get_qtype_dict()
    q = (text or "").strip()
    if not q:
        return [qd["default"]]
    found = []
    for nm, rx in qd["compiled"]:
        if nm in found:
            continue
        if rx.search(q):
            found.append(nm)
            if len(found) >= max_count:
                break
    return found if found else [qd["default"]]


def normalize_qtype(raw_qtype: str, fallback_title: str = "") -> str:
    """문항 유형 문자열(또는 잘린 문항 제목)을 방법/사전/문항유형.json 의 표준 이름 1개로 정규화한다(L-111)."""
    qd = _get_qtype_dict()
    valid = set(qd["names"])
    raw = str(raw_qtype or "").strip()
    if raw in valid:
        return raw
    aliased = _QTYPE_ALIAS.get(raw)
    if aliased and aliased in valid:
        return aliased
    full_title = str(fallback_title or "").strip()
    if full_title:
        matched = classify_qtypes(full_title, max_count=1)
        if matched and matched[0] != qd["default"]:
            return matched[0]
    if raw:
        matched = classify_qtypes(raw, max_count=1)
        if matched:
            return matched[0]
    return qd["default"]


# ==================== 문단 · 문장 분해 & 구조 메타 ====================

def split_paragraphs_and_sentences(answer: str) -> dict:
    """답변 본문을 소제목(있을 경우) · 문단 · 인덱싱된 문장 리스트로 안정적으로 분해한다."""
    raw = (answer or "").replace("\r\n", "\n").strip()
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    has_sub = False
    subtitle = ""
    body_lines = lines
    if lines:
        l0 = lines[0]
        if len(l0) <= 55 and not _RE_END_PUNCT.search(l0):
            if (
                (l0.startswith("[") and l0.endswith("]"))
                or (l0.startswith("<") and l0.endswith(">"))
                or (l0[:1] in ('"', "'", "“", "‘") and l0[-1:] in ('"', "'", "”", "’"))
                or (len(lines) >= 2 and not _RE_TERM_PUNCT.search(l0) and len(l0) <= 45)
            ):
                has_sub = True
                subtitle = l0
                body_lines = lines[1:]

    body_raw = raw
    if has_sub:
        idx = raw.find(subtitle)
        if idx >= 0:
            body_raw = raw[idx + len(subtitle) :].lstrip("\n").strip()
    blank_paras = [p.strip() for p in _RE_BLANK_SPLIT.split(body_raw) if p.strip()]
    paras_raw = blank_paras if len(blank_paras) > 1 else [ln for ln in body_lines if ln]

    sentences = []
    paragraphs = []
    s_idx = 0
    for p_idx, p_txt in enumerate(paras_raw):
        flat_p = _RE_WS_COLLAPSE.sub(" ", p_txt).strip()
        p_sents = [s.strip() for s in _RE_SENT_SPLIT.split(flat_p) if s.strip()]
        p_entry = {"para_idx": p_idx, "sentences": []}
        for st in p_sents:
            item = {"idx": s_idx, "para_idx": p_idx, "text": st, "chars": len(st)}
            sentences.append(item)
            p_entry["sentences"].append(item)
            s_idx += 1
        if p_entry["sentences"]:
            paragraphs.append(p_entry)

    return {
        "has_subtitle": has_sub,
        "subtitle": subtitle,
        "paragraphs": paragraphs,
        "sentences": sentences,
        "para_count": len(paragraphs),
    }


def _extract_structural_meta(answer: str, company: str, qtypes: list, role_group: str, pass_year: int) -> dict:
    """개별 합격 자소서의 문체 DNA 메타(원문 문장 제외, 순수 구조·통계 특징만) 추출."""
    parsed = split_paragraphs_and_sentences(answer)
    sents = [s["text"] for s in parsed["sentences"] if len(s["text"]) >= 5]
    slens = [len(s) for s in sents]
    p_lens = [sum(len(s["text"]) for s in p["sentences"]) for p in parsed["paragraphs"]]
    has_one_sent_para = any(len(p["sentences"]) == 1 for p in parsed["paragraphs"])
    s0 = sents[0] if sents else ""
    sl = sents[-1] if sents else ""

    if _RE_OPEN_FIRST.match(s0):
        open_cat = "1인칭 직서"
    elif company and len(company) >= 2 and company[:2] in s0[:25]:
        open_cat = "회사·직무 직서"
    elif _RE_OPEN_EXP.search(s0):
        open_cat = "경험·상황 직서"
    elif _RE_OPEN_VIEW.search(s0):
        open_cat = "생각·기준 직서"
    else:
        open_cat = "담백한 평서 도입"

    if _RE_END_CONTRIB.search(sl):
        end_cat = "기여하겠습니다/싶습니다"
    elif _RE_END_WISH.search(sl):
        end_cat = "~고 싶습니다"
    elif _RE_END_BECOME.search(sl):
        end_cat = "~되겠습니다"
    elif _RE_END_GROW.search(sl):
        end_cat = "~성장하겠습니다"
    elif _RE_END_THINK.search(sl):
        end_cat = "~생각합니다"
    elif _RE_END_REFLECT.search(sl):
        end_cat = "회고·배움 종결"
    elif _RE_END_WILL.search(sl):
        end_cat = "기타 ~하겠습니다"
    else:
        end_cat = "평서 종결"

    nums = _RE_NUMS.findall(answer)
    return {
        "chars": len(answer),
        "has_subtitle": parsed["has_subtitle"],
        "para_count": parsed["para_count"],
        "para_len_med": int(round(statistics.median(p_lens))) if p_lens else 0,
        "has_one_sent_para": has_one_sent_para,
        "sent_count": len(sents),
        "sent_len_med": int(round(statistics.median(slens))) if slens else 0,
        "sent_len_avg": round(statistics.mean(slens), 1) if slens else 0.0,
        "num_count": len(nums),
        "open_cat": open_cat,
        "end_cat": end_cat,
        "has_trial": bool(_RE_TRIAL.search(answer)),
        "has_reflect": bool(_RE_REFLECT.search(answer)),
        "qtypes": list(qtypes or []),
        "role_group": role_group or "",
        "pass_year": int(pass_year or 0),
    }


# ==================== 코퍼스 경로 · 메모리/SQLite 색인 캐시 (L-040, L-151) ====================

def _resolve_corpus_paths(db: v3_db.CareerDB = None) -> tuple:
    """LK.jsonl 과 분석/문항.jsonl 경로를 결정한다(테스트 패치 및 --root 연습 폴더 모두 지원)."""
    if LK_PATH != _DEFAULT_LK_PATH:
        return pathlib.Path(LK_PATH), pathlib.Path(QMETA_PATH)
    if db is not None:
        local_lk = db.root / "모범" / "정리" / "LK.jsonl"
        if local_lk.is_file():
            local_qm = db.root / "분석" / "문항.jsonl"
            return local_lk, (local_qm if local_qm.is_file() else pathlib.Path(QMETA_PATH))
    if pathlib.Path(LK_PATH).is_file():
        return pathlib.Path(LK_PATH), pathlib.Path(QMETA_PATH)
    if db is not None:
        # 기존 수동 자료를 우선하고, 없으면 다운로드 전용 캐시를 사용한다.
        import style_pack
        installed = style_pack.installed_root(db)
        if installed is not None:
            return installed / style_pack.LK_MEMBER, installed / style_pack.QMETA_MEMBER
    return pathlib.Path(LK_PATH), pathlib.Path(QMETA_PATH)


def _corpus_signature(lk_path: pathlib.Path, qm_path: pathlib.Path) -> str:
    lk_pos = lk_path.resolve().as_posix() if lk_path.exists() else lk_path.as_posix()
    qm_pos = qm_path.resolve().as_posix() if qm_path.exists() else qm_path.as_posix()
    try:
        ls = lk_path.stat()
        lk_part = "%s:%d:%d" % (lk_pos, ls.st_mtime_ns, ls.st_size)
    except OSError:
        lk_part = "%s:0:0" % lk_pos
    try:
        qs = qm_path.stat()
        qm_part = "%s:%d:%d" % (qm_pos, qs.st_mtime_ns, qs.st_size)
    except OSError:
        qm_part = "%s:0:0" % qm_pos
    return "%s|%s|%s" % (_INDEX_SCHEMA_VER, lk_part, qm_part)


def _parse_corpus_from_files(lk_path: pathlib.Path, qm_path: pathlib.Path) -> list:
    """LK.jsonl 에서 신뢰도 높음 · 450~1,050자 전체 10개 직무군 · 전체 연도 글을 색인한다."""
    role_groups = list_role_groups()
    valid_rgs = set(role_groups)
    default_rg = role_groups[-1] if role_groups else "기타"
    qd = _get_qtype_dict()
    valid_qtypes = set(qd["names"])

    qmeta_lookup = {}
    if qm_path.is_file():
        try:
            with qm_path.open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    qmeta_lookup[(r.get("id"), r.get("q_no"))] = r.get("q_types") or []
        except (OSError, ValueError):
            pass

    items = []
    seen_dup = set()
    if lk_path.is_file():
        with lk_path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if (d.get("parse") or {}).get("confidence") != "높음":
                    continue
                dk = d.get("dup_key") or d.get("id")
                if dk in seen_dup:
                    continue
                seen_dup.add(dk)
                raw_yr = d.get("pass_year")
                try:
                    yr = int(raw_yr) if raw_yr is not None and str(raw_yr).strip() else 0
                except (TypeError, ValueError):
                    yr = 0
                comp = str(d.get("company") or "").strip()
                role = str(d.get("role") or "").strip()
                rg = str(d.get("role_group") or "").strip()
                if rg not in valid_rgs:
                    rg = v3_db.classify_job_group(role) or default_rg
                    if rg not in valid_rgs:
                        rg = default_rg
                season = str(d.get("season") or "").strip()
                raw_spec = d.get("spec")
                if isinstance(raw_spec, dict):
                    spec = " · ".join(str(v).strip() for v in raw_spec.values() if str(v or "").strip())
                else:
                    spec = str(raw_spec or "").strip()
                for q in d.get("questions") or []:
                    ans = (q.get("answer") or "").strip()
                    if not (450 <= len(ans) <= 1050):
                        continue
                    qno = q.get("no")
                    qtxt = (q.get("question") or "").strip()
                    raw_qts = qmeta_lookup.get((d["id"], qno)) or []
                    mapped = []
                    for t in raw_qts:
                        mt = t if t in valid_qtypes else _QTYPE_ALIAS.get(t)
                        if mt and mt in valid_qtypes and mt not in mapped:
                            mapped.append(mt)
                    if not mapped:
                        mapped = classify_qtypes(qtxt, max_count=2)
                    mapped = mapped[:2]
                    meta = _extract_structural_meta(ans, comp, mapped, rg, yr)
                    item_key = "%s::%s" % (d["id"], qno if qno is not None else len(items))
                    first_line = ans.splitlines()[0].strip()[:90]
                    items.append({
                        "item_key": item_key,
                        "doc_id": d["id"],
                        "q_no": qno,
                        "company": comp,
                        "role": role,
                        "role_group": rg,
                        "pass_year": yr,
                        "season": season,
                        "spec": spec,
                        "question": qtxt,
                        "qtypes": mapped,
                        "answer": ans,
                        "preview": first_line,
                        "meta": meta,
                        "search_blob": (" ".join([comp, role, rg, qtxt, ans])).lower(),
                    })

    # 중립 기본 정렬: 최신 연도 우선 + 글 번호(특정 직무군을 맨 위에 박지 않음)
    items.sort(key=lambda x: (-x["pass_year"], x["item_key"]))
    return items


def _sqlite_cache_path(db: v3_db.CareerDB) -> pathlib.Path:
    return db.cache_dir / "rlhf_corpus_index_v3.sqlite"


def _is_loader_mocked() -> bool:
    return hasattr(_load_corpus_index, "assert_called") or type(_load_corpus_index).__name__ != "function"


def _ensure_sqlite_cache(db: v3_db.CareerDB, lk_path: pathlib.Path, qm_path: pathlib.Path, sig: str):
    """db.cache_dir 아래에 SQLite 색인 캐시를 준비한다. 읽기 전용 등 쓰기 불가면 None 을 돌려준다."""
    if db is None or not lk_path.is_file():
        return None
    cache_fp = _sqlite_cache_path(db)
    if cache_fp.is_file():
        try:
            with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
                row = conn.execute("SELECT val FROM cache_meta WHERE key = 'sig'").fetchone()
                if row and row[0] == sig:
                    return cache_fp
        except sqlite3.Error:
            pass

    with _SQLITE_BUILD_LOCK:
        if cache_fp.is_file():
            try:
                with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
                    row = conn.execute("SELECT val FROM cache_meta WHERE key = 'sig'").fetchone()
                    if row and row[0] == sig:
                        return cache_fp
            except sqlite3.Error:
                pass
        try:
            db.cache_dir.mkdir(parents=True, exist_ok=True)
            items = _load_corpus_index(db)
            tmp_fp = db.cache_dir / ("rlhf_corpus_index_v3.%d.tmp" % threading.get_ident())
            if tmp_fp.exists():
                tmp_fp.unlink()
            with contextlib.closing(sqlite3.connect(str(tmp_fp))) as conn:
                conn.execute("PRAGMA journal_mode = OFF")
                conn.execute("PRAGMA synchronous = OFF")
                conn.execute("CREATE TABLE cache_meta (key TEXT PRIMARY KEY, val TEXT NOT NULL)")
                conn.execute(
                    """
                    CREATE TABLE corpus_items (
                        sort_idx INTEGER PRIMARY KEY,
                        item_key TEXT UNIQUE NOT NULL,
                        doc_id TEXT NOT NULL,
                        q_no TEXT NOT NULL,
                        company TEXT NOT NULL,
                        role TEXT NOT NULL,
                        role_group TEXT NOT NULL,
                        pass_year INTEGER NOT NULL,
                        season TEXT NOT NULL,
                        spec TEXT NOT NULL,
                        question TEXT NOT NULL,
                        qtypes_json TEXT NOT NULL,
                        preview TEXT NOT NULL,
                        chars INTEGER NOT NULL,
                        has_subtitle INTEGER NOT NULL,
                        sent_len_med INTEGER NOT NULL,
                        has_trial INTEGER NOT NULL,
                        has_reflect INTEGER NOT NULL,
                        meta_json TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        search_blob TEXT NOT NULL
                    )
                    """
                )
                rows = [
                    (
                        idx,
                        it["item_key"],
                        str(it["doc_id"]),
                        "" if it["q_no"] is None else str(it["q_no"]),
                        it["company"],
                        it["role"],
                        it["role_group"],
                        int(it["pass_year"] or 0),
                        it["season"],
                        it["spec"],
                        it["question"],
                        json.dumps(it["qtypes"], ensure_ascii=False),
                        it["preview"],
                        int(it["meta"]["chars"]),
                        1 if it["meta"]["has_subtitle"] else 0,
                        int(it["meta"]["sent_len_med"]),
                        1 if it["meta"]["has_trial"] else 0,
                        1 if it["meta"]["has_reflect"] else 0,
                        json.dumps(it["meta"], ensure_ascii=False),
                        it["answer"],
                        it["search_blob"],
                    )
                    for idx, it in enumerate(items)
                ]
                conn.executemany(
                    "INSERT INTO corpus_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
                conn.execute("CREATE INDEX idx_ci_rg ON corpus_items(role_group)")
                conn.execute("CREATE INDEX idx_ci_yr ON corpus_items(pass_year)")
                conn.execute("INSERT INTO cache_meta VALUES ('sig', ?)", (sig,))
                conn.commit()
            tmp_fp.replace(cache_fp)
            return cache_fp
        except (OSError, sqlite3.Error):
            return None


def warm_corpus_cache_async(db: v3_db.CareerDB) -> None:
    """서버 시작 뒤 백그라운드에서 코퍼스 색인 캐시를 미리 데워 첫 진입 지연을 없앤다(L-040)."""
    lk_path, qm_path = _resolve_corpus_paths(db)
    if not lk_path.is_file():
        return
    sig = _corpus_signature(lk_path, qm_path)

    def _run():
        try:
            _ensure_sqlite_cache(db, lk_path, qm_path, sig)
        except Exception:
            pass

    th = threading.Thread(target=_run, name="rlhf-corpus-warm", daemon=True)
    th.start()


def _load_corpus_index(db: v3_db.CareerDB = None) -> list:
    """로컬 합격 자소서 전체(10개 직무군 · 전체 연도, 450~1,050자) 인덱스 캐시."""
    global _CORPUS_CACHE, _CORPUS_CACHE_KEY, _CORPUS_MAP_CACHE
    lk_path, qm_path = _resolve_corpus_paths(db)
    sig = _corpus_signature(lk_path, qm_path)
    with _CACHE_LOCK:
        if _CORPUS_CACHE is not None and (_CORPUS_CACHE_KEY == sig or _CORPUS_CACHE_KEY is None):
            return _CORPUS_CACHE
        items = _parse_corpus_from_files(lk_path, qm_path)
        _CORPUS_CACHE = items
        _CORPUS_CACHE_KEY = sig
        _CORPUS_MAP_CACHE = {x["item_key"]: x for x in items}
        return _CORPUS_CACHE


def _get_corpus_item_fast(db: v3_db.CareerDB, item_key: str):
    """단일 item_key 를 SQLite 캐시 또는 메모리 맵에서 O(1)로 조회한다."""
    if not _is_loader_mocked():
        lk_path, qm_path = _resolve_corpus_paths(db)
        if not lk_path.is_file():
            return None
        sig = _corpus_signature(lk_path, qm_path)
        with _CACHE_LOCK:
            if _CORPUS_MAP_CACHE is not None and _CORPUS_CACHE_KEY == sig:
                return _CORPUS_MAP_CACHE.get(item_key)
        cache_fp = _ensure_sqlite_cache(db, lk_path, qm_path, sig)
        if cache_fp is not None:
            try:
                with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
                    conn.row_factory = sqlite3.Row
                    r = conn.execute("SELECT * FROM corpus_items WHERE item_key = ?", (item_key,)).fetchone()
                    if not r:
                        return None
                    return {
                        "item_key": r["item_key"],
                        "doc_id": r["doc_id"],
                        "q_no": r["q_no"],
                        "company": r["company"],
                        "role": r["role"],
                        "role_group": r["role_group"],
                        "pass_year": int(r["pass_year"]),
                        "season": r["season"],
                        "spec": r["spec"],
                        "question": r["question"],
                        "qtypes": json.loads(r["qtypes_json"]),
                        "answer": r["answer"],
                        "preview": r["preview"],
                        "meta": json.loads(r["meta_json"]),
                    }
            except sqlite3.Error:
                pass
    items = _load_corpus_index(db)
    return next((x for x in items if x["item_key"] == item_key), None)


def _get_corpus_items_map_fast(db: v3_db.CareerDB, item_keys: list) -> dict:
    """필요한 item_key 집합만 SQLite 캐시 또는 메모리 맵에서 빠르게 읽어 돌려준다(L-040)."""
    keys = list(dict.fromkeys(k for k in (item_keys or []) if k))
    if not keys:
        return {}
    if not _is_loader_mocked():
        lk_path, qm_path = _resolve_corpus_paths(db)
        if not lk_path.is_file():
            return {}
        sig = _corpus_signature(lk_path, qm_path)
        with _CACHE_LOCK:
            if _CORPUS_MAP_CACHE is not None and _CORPUS_CACHE_KEY == sig:
                return {k: _CORPUS_MAP_CACHE[k] for k in keys if k in _CORPUS_MAP_CACHE}
        cache_fp = _ensure_sqlite_cache(db, lk_path, qm_path, sig)
        if cache_fp is not None:
            out = {}
            try:
                with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
                    conn.row_factory = sqlite3.Row
                    for i in range(0, len(keys), 400):
                        chunk = keys[i : i + 400]
                        ph = ",".join("?" for _ in chunk)
                        for r in conn.execute(
                            "SELECT item_key, company, role_group, qtypes_json, meta_json, answer FROM corpus_items WHERE item_key IN (%s)" % ph,
                            chunk,
                        ).fetchall():
                            out[r["item_key"]] = {
                                "item_key": r["item_key"],
                                "company": r["company"],
                                "role_group": r["role_group"],
                                "qtypes": json.loads(r["qtypes_json"]),
                                "meta": json.loads(r["meta_json"]),
                                "answer": r["answer"],
                            }
                return out
            except sqlite3.Error:
                pass
    items = _load_corpus_index(db)
    key_set = set(keys)
    return {x["item_key"]: x for x in items if x["item_key"] in key_set}


# ==================== Stage 1: DB CRUD & 동적 필터 탐색 ====================

def get_all_corpus_reviews(db: v3_db.CareerDB) -> dict:
    with db._connect() as conn:
        rows = conn.execute("SELECT * FROM corpus_rlhf").fetchall()
    out = {}
    for r in rows:
        out[r["item_key"]] = {
            "item_key": r["item_key"],
            "rating": r["rating"] or "",
            "highlights": v3_db._safe_json_loads(r["highlights_json"], []),
            "note": r["note"] or "",
            "meta": v3_db._safe_json_loads(r["meta_json"], {}),
            "updated_at": r["updated_at"],
        }
    return out


def save_corpus_review(
    db: v3_db.CareerDB,
    item_key: str,
    rating: str = "",
    highlights: list = None,
    note: str = "",
) -> dict:
    found = _get_corpus_item_fast(db, item_key)
    if not found:
        raise KeyError("합격 자소서 항목을 찾을 수 없습니다.")
    clean_rating = rating if rating in ("like", "dislike", "skip", "") else ""
    valid_tag_ids = {t["id"]: t for t in HIGHLIGHT_TAGS}
    max_sent_idx = len(split_paragraphs_and_sentences(found["answer"])["sentences"])
    clean_hl = []
    seen_hl = set()
    for h in highlights or []:
        if not isinstance(h, dict):
            continue
        try:
            sidx = int(h.get("sent_idx"))
        except (TypeError, ValueError):
            continue
        if sidx < 0 or sidx >= max_sent_idx:
            continue
        tag = str(h.get("tag") or "").strip()
        if tag not in valid_tag_ids:
            continue
        k = (sidx, tag)
        if k in seen_hl:
            continue
        seen_hl.add(k)
        clean_hl.append({
            "sent_idx": sidx,
            "tag": tag,
            "label": valid_tag_ids[tag]["label"],
            "polarity": valid_tag_ids[tag]["polarity"],
            "note": str(h.get("note") or "").strip()[:160],
        })
    clean_note = str(note or "").strip()[:300]
    now = v3_db.now_iso()
    with db._lock:
        with db._connect() as conn:
            if not clean_rating and not clean_hl and not clean_note:
                conn.execute("DELETE FROM corpus_rlhf WHERE item_key = ?", (item_key,))
            else:
                conn.execute(
                    """
                    INSERT INTO corpus_rlhf (item_key, rating, highlights_json, note, meta_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(item_key) DO UPDATE SET
                        rating = excluded.rating,
                        highlights_json = excluded.highlights_json,
                        note = excluded.note,
                        meta_json = excluded.meta_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        item_key,
                        clean_rating,
                        json.dumps(clean_hl, ensure_ascii=False),
                        clean_note,
                        json.dumps(found["meta"], ensure_ascii=False),
                        now,
                    ),
                )
    return {
        "item_key": item_key,
        "rating": clean_rating,
        "highlights": clean_hl,
        "note": clean_note,
        "updated_at": now,
    }


def update_corpus_memo(db: v3_db.CareerDB, item_key: str, note: str) -> dict:
    """내 문체 프로필에서 기존 평가의 메모만 바로 고치거나 비운다(L-073)."""
    clean_note = str(note or "").strip()[:300]
    now = v3_db.now_iso()
    with db._lock:
        with db._connect() as conn:
            row = conn.execute("SELECT * FROM corpus_rlhf WHERE item_key = ?", (item_key,)).fetchone()
            if not row:
                raise KeyError("수정할 평가 기록을 찾을 수 없어요.")
            rating = row["rating"] or ""
            hl = v3_db._safe_json_loads(row["highlights_json"], [])
            if not rating and not hl and not clean_note:
                conn.execute("DELETE FROM corpus_rlhf WHERE item_key = ?", (item_key,))
            else:
                conn.execute(
                    "UPDATE corpus_rlhf SET note = ?, updated_at = ? WHERE item_key = ?",
                    (clean_note, now, item_key),
                )
    return {
        "item_key": item_key,
        "rating": rating,
        "highlights": hl,
        "note": clean_note,
        "updated_at": now,
    }


def _status_matches(status: str, r_state: str, has_hl: bool) -> bool:
    if not status:
        return True
    if status == "unreviewed":
        return not r_state and not has_hl
    if status == "like":
        return r_state == "like"
    if status == "dislike":
        return r_state == "dislike"
    if status == "skip":
        return r_state == "skip"
    if status == "highlighted":
        return has_hl
    return True


def _query_corpus_sqlite(
    cache_fp: pathlib.Path,
    reviews: dict,
    all_role_groups: list,
    role_group: str,
    qtype: str,
    year: str,
    subtitle: str,
    status: str,
    q_low: str,
    sort: str,
    pg: int,
    ps: int,
) -> dict:
    """SQLite 색인에서 메타 컬럼만 빠르게 스캔해 교차 필터 패싯과 현재 페이지 24건을 300ms 이내에 뽑는다(L-040, L-074)."""
    role_counts = Counter()
    qtype_counts = Counter()
    year_counts = Counter()
    matched_entries = []
    total_corpus = 0

    with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
        cols = "sort_idx, item_key, role_group, qtypes_json, pass_year, has_subtitle, chars, has_trial, has_reflect"
        if q_low:
            cols += ", search_blob"
        cur = conn.execute("SELECT %s FROM corpus_items ORDER BY sort_idx" % cols)
        year_int = None
        if year:
            try:
                year_int = int(year)
            except ValueError:
                year_int = -1

        for row in cur:
            total_corpus += 1
            if q_low:
                s_idx, ikey, rg, qjs, yr, hsub, chars, htr, href, sblob = row
                if q_low not in sblob:
                    continue
            else:
                s_idx, ikey, rg, qjs, yr, hsub, chars, htr, href = row

            if subtitle == "yes" and not hsub:
                continue
            if subtitle == "no" and hsub:
                continue

            rev = reviews.get(ikey)
            r_state = rev["rating"] if rev else ""
            has_hl = bool(rev["highlights"]) if rev else False
            if not _status_matches(status, r_state, has_hl):
                continue

            qts = json.loads(qjs)
            m_rg = (not role_group) or (rg == role_group)
            m_qt = (not qtype) or (qtype in qts)
            m_yr = (year_int is None) or (yr == year_int)

            if m_qt and m_yr:
                role_counts[rg] += 1
            if m_rg and m_yr:
                for t in qts:
                    qtype_counts[t] += 1
            if m_rg and m_qt and yr > 0:
                year_counts[str(yr)] += 1

            if m_rg and m_qt and m_yr:
                matched_entries.append((s_idx, ikey, yr, chars, htr, href))

        if sort == "latest":
            matched_entries.sort(key=lambda t: (-t[2], t[1]))
        elif sort == "short":
            matched_entries.sort(key=lambda t: (t[3], t[1]))
        elif sort == "long":
            matched_entries.sort(key=lambda t: (-t[3], t[1]))
        elif sort == "trial_first":
            matched_entries.sort(key=lambda t: (-(1 if (t[4] and t[5]) else 0), -t[2], t[1]))

        total = len(matched_entries)
        start = (pg - 1) * ps
        page_entries = matched_entries[start : start + ps]
        page_keys = [e[1] for e in page_entries]

        rows = []
        if page_keys:
            conn.row_factory = sqlite3.Row
            ph = ",".join("?" for _ in page_keys)
            by_key = {
                r["item_key"]: r
                for r in conn.execute(
                    "SELECT item_key, company, role, role_group, pass_year, season, question, qtypes_json, "
                    "preview, chars, has_subtitle, sent_len_med, has_trial, has_reflect "
                    "FROM corpus_items WHERE item_key IN (%s)" % ph,
                    page_keys,
                ).fetchall()
            }
            for ikey in page_keys:
                r = by_key.get(ikey)
                if not r:
                    continue
                rev = reviews.get(ikey)
                rows.append({
                    "item_key": r["item_key"],
                    "company": r["company"],
                    "role": r["role"],
                    "role_group": r["role_group"],
                    "pass_year": int(r["pass_year"]),
                    "season": r["season"],
                    "question": r["question"],
                    "qtypes": json.loads(r["qtypes_json"]),
                    "preview": r["preview"],
                    "chars": int(r["chars"]),
                    "has_subtitle": bool(r["has_subtitle"]),
                    "sent_len_med": int(r["sent_len_med"]),
                    "has_trial": bool(r["has_trial"]),
                    "has_reflect": bool(r["has_reflect"]),
                    "rating": rev["rating"] if rev else "",
                    "highlight_count": len(rev["highlights"]) if rev else 0,
                    "note": rev["note"] if rev else "",
                })

    return {
        "total_corpus": total_corpus,
        "filtered_total": total,
        "role_counts": role_counts,
        "qtype_counts": qtype_counts,
        "year_counts": year_counts,
        "rows": rows,
    }


def query_corpus(
    db: v3_db.CareerDB,
    role_group: str = "",
    qtype: str = "",
    year: str = "",
    subtitle: str = "",
    status: str = "",
    q: str = "",
    sort: str = "recommended",
    page: int = 1,
    page_size: int = 24,
) -> dict:
    all_role_groups = list_role_groups()
    reviews = get_all_corpus_reviews(db)

    liked_cnt = sum(1 for r in reviews.values() if r["rating"] == "like")
    disliked_cnt = sum(1 for r in reviews.values() if r["rating"] == "dislike")
    skip_cnt = sum(1 for r in reviews.values() if r["rating"] == "skip")
    hl_cnt = sum(len(r["highlights"]) for r in reviews.values())
    hl_docs = sum(1 for r in reviews.values() if r["highlights"])

    q_low = (q or "").strip().lower()
    ps = max(1, min(60, int(page_size or 24)))
    pg = max(1, int(page or 1))

    if not _is_loader_mocked():
        lk_path, qm_path = _resolve_corpus_paths(db)
        if lk_path.is_file():
            sig = _corpus_signature(lk_path, qm_path)
            cache_fp = _ensure_sqlite_cache(db, lk_path, qm_path, sig)
            if cache_fp is not None:
                try:
                    sq = _query_corpus_sqlite(
                        cache_fp, reviews, all_role_groups,
                        role_group, qtype, year, subtitle, status, q_low, sort, pg, ps,
                    )
                    total = sq["filtered_total"]
                    return {
                        "total_corpus": sq["total_corpus"],
                        "filtered_total": total,
                        "page": pg,
                        "page_size": ps,
                        "total_pages": max(1, (total + ps - 1) // ps),
                        "stats": {
                            "reviewed": liked_cnt + disliked_cnt + skip_cnt,
                            "liked": liked_cnt,
                            "disliked": disliked_cnt,
                            "skipped": skip_cnt,
                            "highlighted_docs": hl_docs,
                            "highlight_count": hl_cnt,
                        },
                        "facets": {
                            "role_groups": [{"name": rg, "count": sq["role_counts"].get(rg, 0)} for rg in all_role_groups],
                            "qtypes": [{"name": k, "count": v} for k, v in sq["qtype_counts"].most_common()],
                            "years": [{"name": k, "count": v} for k, v in sorted(sq["year_counts"].items(), reverse=True)],
                        },
                        "highlight_tags": HIGHLIGHT_TAGS,
                        "items": sq["rows"],
                    }
                except sqlite3.Error:
                    pass

    items = _load_corpus_index(db)
    role_counts = Counter()
    qtype_counts = Counter()
    year_counts = Counter()
    filtered = []
    for x in items:
        if subtitle == "yes" and not x["meta"]["has_subtitle"]:
            continue
        if subtitle == "no" and x["meta"]["has_subtitle"]:
            continue
        rev = reviews.get(x["item_key"])
        r_state = rev["rating"] if rev else ""
        r_hl = rev["highlights"] if rev else []
        if not _status_matches(status, r_state, bool(r_hl)):
            continue
        if q_low and q_low not in x["search_blob"]:
            continue

        m_rg = (not role_group) or (x["role_group"] == role_group)
        m_qt = (not qtype) or (qtype in x["qtypes"])
        m_yr = (not year) or (str(x["pass_year"]) == str(year))

        if m_qt and m_yr:
            role_counts[x["role_group"]] += 1
        if m_rg and m_yr:
            for t in x["qtypes"]:
                qtype_counts[t] += 1
        if m_rg and m_qt and x["pass_year"]:
            year_counts[str(x["pass_year"])] += 1

        if m_rg and m_qt and m_yr:
            filtered.append((x, rev))

    if sort == "latest":
        filtered.sort(key=lambda t: (-t[0]["pass_year"], t[0]["item_key"]))
    elif sort == "short":
        filtered.sort(key=lambda t: (t[0]["meta"]["chars"], t[0]["item_key"]))
    elif sort == "long":
        filtered.sort(key=lambda t: (-t[0]["meta"]["chars"], t[0]["item_key"]))
    elif sort == "trial_first":
        filtered.sort(key=lambda t: (-(1 if t[0]["meta"]["has_trial"] and t[0]["meta"]["has_reflect"] else 0), -t[0]["pass_year"], t[0]["item_key"]))

    total = len(filtered)
    start = (pg - 1) * ps
    page_slice = filtered[start : start + ps]

    rows = []
    for x, rev in page_slice:
        rows.append({
            "item_key": x["item_key"],
            "company": x["company"],
            "role": x["role"],
            "role_group": x["role_group"],
            "pass_year": x["pass_year"],
            "season": x["season"],
            "question": x["question"],
            "qtypes": x["qtypes"],
            "preview": x["preview"],
            "chars": x["meta"]["chars"],
            "has_subtitle": x["meta"]["has_subtitle"],
            "sent_len_med": x["meta"]["sent_len_med"],
            "has_trial": x["meta"]["has_trial"],
            "has_reflect": x["meta"]["has_reflect"],
            "rating": rev["rating"] if rev else "",
            "highlight_count": len(rev["highlights"]) if rev else 0,
            "note": rev["note"] if rev else "",
        })

    return {
        "total_corpus": len(items),
        "filtered_total": total,
        "page": pg,
        "page_size": ps,
        "total_pages": max(1, (total + ps - 1) // ps),
        "stats": {
            "reviewed": liked_cnt + disliked_cnt + skip_cnt,
            "liked": liked_cnt,
            "disliked": disliked_cnt,
            "skipped": skip_cnt,
            "highlighted_docs": hl_docs,
            "highlight_count": hl_cnt,
        },
        "facets": {
            "role_groups": [{"name": rg, "count": role_counts.get(rg, 0)} for rg in all_role_groups],
            "qtypes": [{"name": k, "count": v} for k, v in qtype_counts.most_common()],
            "years": [{"name": k, "count": v} for k, v in sorted(year_counts.items(), reverse=True)],
        },
        "highlight_tags": HIGHLIGHT_TAGS,
        "items": rows,
    }


def get_corpus_item_detail(db: v3_db.CareerDB, item_key: str) -> dict:
    found = _get_corpus_item_fast(db, item_key)
    if not found:
        raise KeyError("합격 자소서 항목을 찾을 수 없습니다.")
    parsed = split_paragraphs_and_sentences(found["answer"])
    reviews = get_all_corpus_reviews(db)
    rev = reviews.get(item_key) or {"rating": "", "highlights": [], "note": ""}
    return {
        "item_key": found["item_key"],
        "company": found["company"],
        "role": found["role"],
        "role_group": found["role_group"],
        "pass_year": found["pass_year"],
        "season": found["season"],
        "spec": found["spec"],
        "question": found["question"],
        "qtypes": found["qtypes"],
        "meta": found["meta"],
        "subtitle": parsed["subtitle"],
        "has_subtitle": parsed["has_subtitle"],
        "paragraphs": parsed["paragraphs"],
        "sentences": parsed["sentences"],
        "rating": rev["rating"],
        "highlights": rev["highlights"],
        "note": rev["note"],
        "highlight_tags": HIGHLIGHT_TAGS,
    }


# ==================== Stage 2: 내 초안 RLHF CRUD ====================

def list_draft_feedback(db: v3_db.CareerDB, output_id: str = "", limit: int = 100) -> list:
    with db._connect() as conn:
        if output_id:
            rows = conn.execute(
                "SELECT * FROM draft_rlhf WHERE output_id = ? ORDER BY created_at DESC LIMIT ?",
                (output_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM draft_rlhf ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
    return [dict(r) for r in rows]


def add_draft_feedback(db: v3_db.CareerDB, data: dict) -> dict:
    kind = str(data.get("kind") or "sentence").strip()
    if kind not in ("sentence", "ab_choice"):
        raise ValueError("kind는 sentence 또는 ab_choice여야 합니다.")
    fid = v3_db.new_id("rlhf")
    now = v3_db.now_iso()
    output_id = str(data.get("output_id") or "").strip()
    raw_qtype = str(data.get("qtype") or "").strip()
    fallback_title = ""
    if output_id:
        try:
            out_row = db.get_output(output_id)
            if out_row and out_row.get("title"):
                fallback_title = str(out_row["title"])
        except Exception:
            fallback_title = ""
    norm_qtype = normalize_qtype(raw_qtype, fallback_title=fallback_title)
    rec = {
        "id": fid,
        "kind": kind,
        "target_id": str(data.get("target_id") or "").strip(),
        "output_id": output_id,
        "qtype": norm_qtype,
        "polarity": str(data.get("polarity") or "").strip()[:16],
        "sentence_text": str(data.get("sentence_text") or "").strip()[:320],
        "reason_tag": str(data.get("reason_tag") or "").strip()[:60],
        "note": str(data.get("note") or "").strip()[:240],
        "chosen_style": str(data.get("chosen_style") or "").strip()[:80],
        "rejected_style": str(data.get("rejected_style") or "").strip()[:80],
        "chosen_excerpt": str(data.get("chosen_excerpt") or "").strip()[:220],
        "rejected_excerpt": str(data.get("rejected_excerpt") or "").strip()[:220],
        "created_at": now,
    }
    with db._lock:
        with db._connect() as conn:
            conn.execute(
                """
                INSERT INTO draft_rlhf (
                    id, kind, target_id, output_id, qtype, polarity, sentence_text,
                    reason_tag, note, chosen_style, rejected_style, chosen_excerpt, rejected_excerpt, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"], rec["kind"], rec["target_id"], rec["output_id"], rec["qtype"],
                    rec["polarity"], rec["sentence_text"], rec["reason_tag"], rec["note"],
                    rec["chosen_style"], rec["rejected_style"], rec["chosen_excerpt"],
                    rec["rejected_excerpt"], rec["created_at"],
                ),
            )
    return rec


def delete_draft_feedback(db: v3_db.CareerDB, fid: str) -> None:
    with db._lock:
        with db._connect() as conn:
            conn.execute("DELETE FROM draft_rlhf WHERE id = ?", (fid,))


# ==================== 사용자 문체 프로필 규칙 켜기·끄기·수정 (L-073) ====================

_PROFILE_PREFS_KEY = "rlhf_profile_prefs"


def get_profile_prefs(db: v3_db.CareerDB) -> dict:
    base = {"disabled_rules": [], "custom_rule_texts": {}, "disabled_memos": []}
    with db._connect() as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (_PROFILE_PREFS_KEY,)).fetchone()
    if not row:
        return base
    got = v3_db._safe_json_loads(row["value_json"], {})
    if isinstance(got.get("disabled_rules"), list):
        base["disabled_rules"] = [str(x).strip() for x in got["disabled_rules"] if str(x).strip()]
    if isinstance(got.get("custom_rule_texts"), dict):
        base["custom_rule_texts"] = {
            str(k).strip(): str(v).strip()[:200]
            for k, v in got["custom_rule_texts"].items()
            if str(k).strip() and str(v or "").strip()
        }
    if isinstance(got.get("disabled_memos"), list):
        base["disabled_memos"] = [str(x).strip() for x in got["disabled_memos"] if str(x).strip()]
    return base


def save_profile_prefs(db: v3_db.CareerDB, patch: dict) -> dict:
    """자동 생성 규칙 켜기/끄기·문구 수정, 메모 켜기/끄기를 저장하고 갱신된 프로필을 돌려준다(L-073)."""
    with db._lock:
        cur = get_profile_prefs(db)
        if isinstance(patch.get("disabled_rules"), list):
            cur["disabled_rules"] = list(dict.fromkeys(str(x).strip() for x in patch["disabled_rules"] if str(x).strip()))
        if isinstance(patch.get("custom_rule_texts"), dict):
            next_map = dict(cur["custom_rule_texts"])
            for k, v in patch["custom_rule_texts"].items():
                sk = str(k).strip()
                if not sk:
                    continue
                sv = str(v or "").strip()[:200]
                if sv:
                    next_map[sk] = sv
                else:
                    next_map.pop(sk, None)
            cur["custom_rule_texts"] = next_map
        if isinstance(patch.get("disabled_memos"), list):
            cur["disabled_memos"] = list(dict.fromkeys(str(x).strip() for x in patch["disabled_memos"] if str(x).strip()))
        with db._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value_json) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                (_PROFILE_PREFS_KEY, json.dumps(cur, ensure_ascii=False)),
            )
    return build_personal_style_profile(db)


# ==================== 통합 개인 문체 선호 DNA 집계 & 실시간 대조 학습 (L-042, L-044, L-073) ====================

_CONTRAST_FEATURES = [
    (
        "clausal_comma",
        "연결어미+쉼표 번역체(~고, / ~며, / ~는데, / ~보니,)",
        lambda t: bool(_CLAUSAL_COMMA_RE.search(t)),
        None,
        "'~하고, ~했다 / ~인데, ~였다 / ~보니, ~했다' 식 연결어미 뒤 쉼표 금지 — 두 문장으로 끊거나 쉼표를 빼서 깔끔한 한국어 통문장으로 쓰기",
    ),
    (
        "comma_free",
        "쉼표 없는 직결 통문장",
        lambda t: "," not in t,
        "쉼표 없이 한 호흡에 끝나는 간결한 한국어 통문장 위주로 서술",
        None,
    ),
    (
        "go_comma",
        "'~고,' 나열·연결 쉼표",
        lambda t: bool(re.search(r"[가-힣]고,", t)),
        None,
        "'~맞추고, ~한다 / ~고치고, ~했다' 식 '~고,' 쉼표 연결 줄이기",
    ),
    (
        "long_sent",
        "85자 초과 긴 문장",
        lambda t: len(t) > 85,
        "긴 호흡의 복문(85자+)을 자연스럽게 활용",
        "85자를 넘는 긴 만연체 지양 (45~78자 중심으로 간결하게 끊기)",
    ),
    (
        "short_punch",
        "45자 미만 짧은 포인트 문장",
        lambda t: len(t) < 45,
        "핵심 강조·전환 지점에 45자 미만의 간결한 포인트 문장 활용",
        "45자 미만의 짧은 단문 남발 지양",
    ),
    (
        "comma_list",
        "쉼표·나열형 문장",
        lambda t: t.count(",") >= 2 or bool(re.search(r"[·/]|\s및\s", t)),
        None,
        "한 문장에 쉼표나 '및'으로 여러 내용을 나열하지 말고 한 문장 한 메시지로 끊기",
    ),
    (
        "wish_end",
        "'~고 싶습니다' 희망형 종결",
        lambda t: bool(re.search(r"고\s*싶습니다\.?$", t)),
        "'~고 싶습니다' 같은 솔직한 희망 종결 자연 활용",
        "'~고 싶습니다' 종결 반복을 줄이고 담백한 평서형·실행형 종결 위주로 마무리",
    ),
    (
        "tonghae_batang",
        "'~를 통해 / ~을 바탕으로' 연결",
        lambda t: bool(re.search(r"(?:을|를)\s*(?:통해|바탕으로)", t)),
        None,
        "'~를 통해 / ~을 바탕으로' 같은 틀에 박힌 연결어 반복 최소화",
    ),
    (
        "trial_pivot",
        "장황한 어려움·고민 서술",
        lambda t: bool(re.search(r"하지만|그러나|어려|한계|실패|고민|문제|막막|오류|부족|쉽지", t)),
        "어려움·시행착오 전환 호흡 적극 살리기",
        "어려움·문제 설명을 길고 무겁게 늘어놓지 말고 핵심 쟁점만 간결히 짚고 해결로 넘어가기",
    ),
    (
        "cliche_praise",
        "추상 덕목·미사여구",
        lambda t: bool(re.search(r"최선|열정|성실|선도|글로벌|혁신|시너지|극대화|도약|비전|패러다임|밑거름|초석", t)),
        None,
        "추상적 포부·미사여구(최선·열정·선도·혁신·극대화 등) 배제",
    ),
    (
        "ai_jargon",
        "보고서·AI 관념어",
        lambda t: bool(re.search(r"구조적|선제적|체화|마찰|유기적|본질적|온전히|지점|극대화|효율화|고도화|최적화|내재화", t)),
        None,
        "보고서·AI 관념어(구조적·선제적·고도화·최적화·온전히 등) 배제",
    ),
]


def _extract_doc_paragraph_stats(answer: str) -> dict:
    parsed = split_paragraphs_and_sentences(answer)
    p_lens = [sum(len(s["text"]) for s in p["sentences"]) for p in parsed["paragraphs"]]
    has_one_sent_para = any(len(p["sentences"]) == 1 for p in parsed["paragraphs"])
    return {
        "para_count": parsed["para_count"],
        "para_len_med": int(round(statistics.median(p_lens))) if p_lens else 0,
        "has_one_sent_para": has_one_sent_para,
        "parsed": parsed,
    }


def build_personal_style_profile(db: v3_db.CareerDB) -> dict:
    """1단계(합격 글 👍 vs 👎 · 좋은 구간 vs 어색한 구간 실시간 대조 학습 — 원문 문장 0% 포함)
    + 2단계(내 초안 👍/👎·A/B 선택)를 집계해
    편집·끄기 가능한 규칙(rules), 메모(memos), 동적 오버라이드(overrides), AI 프롬프트 블록을 생성한다.
    """
    reviews = get_all_corpus_reviews(db)
    draft_fbs = list_draft_feedback(db, limit=120)
    prefs = get_profile_prefs(db)
    disabled_rules = set(prefs["disabled_rules"])
    custom_texts = dict(prefs["custom_rule_texts"])
    disabled_memos = set(prefs["disabled_memos"])

    needed_keys = [
        k for k, r in reviews.items()
        if r.get("highlights") or r.get("note") or r.get("rating") in ("like", "dislike")
    ]
    items_map = _get_corpus_items_map_fast(db, needed_keys) if needed_keys else {}

    liked_revs = [r for r in reviews.values() if r["rating"] == "like"]
    disliked_revs = [r for r in reviews.values() if r["rating"] == "dislike"]

    sub_yes = sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_subtitle"))
    sub_pct = round(sub_yes / len(liked_revs) * 100, 1) if liked_revs else None
    dis_sub_yes = sum(1 for r in disliked_revs if (r.get("meta") or {}).get("has_subtitle"))
    dis_sub_pct = round(dis_sub_yes / len(disliked_revs) * 100, 1) if disliked_revs else None

    slens = [int((r.get("meta") or {}).get("sent_len_med") or 0) for r in liked_revs if (r.get("meta") or {}).get("sent_len_med")]
    sent_med = int(round(statistics.median(slens))) if slens else None
    paras = [int((r.get("meta") or {}).get("para_count") or 0) for r in liked_revs if (r.get("meta") or {}).get("para_count")]
    para_med = int(round(statistics.median(paras))) if paras else None
    trial_pct = round(sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_trial")) / len(liked_revs) * 100, 1) if liked_revs else None
    reflect_pct = round(sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_reflect")) / len(liked_revs) * 100, 1) if liked_revs else None

    liked_para_lens = []
    liked_one_sent_docs = 0
    for r in liked_revs:
        m = r.get("meta") or {}
        if m.get("para_len_med"):
            liked_para_lens.append(int(m["para_len_med"]))
            if m.get("has_one_sent_para"):
                liked_one_sent_docs += 1
        else:
            it = items_map.get(r["item_key"])
            if not it:
                continue
            ps = _extract_doc_paragraph_stats(it["answer"])
            if ps["para_len_med"]:
                liked_para_lens.append(ps["para_len_med"])
            if ps["has_one_sent_para"]:
                liked_one_sent_docs += 1
    para_len_med = int(round(statistics.median(liked_para_lens))) if liked_para_lens else None
    one_sent_para_pct = round(liked_one_sent_docs / len(liked_revs) * 100, 1) if liked_revs else None

    open_cnt = Counter((r.get("meta") or {}).get("open_cat") for r in liked_revs if (r.get("meta") or {}).get("open_cat"))
    end_cnt = Counter((r.get("meta") or {}).get("end_cat") for r in liked_revs if (r.get("meta") or {}).get("end_cat"))
    dis_open_cnt = Counter((r.get("meta") or {}).get("open_cat") for r in disliked_revs if (r.get("meta") or {}).get("open_cat"))
    dis_end_cnt = Counter((r.get("meta") or {}).get("end_cat") for r in disliked_revs if (r.get("meta") or {}).get("end_cat"))

    hl_good_tags = Counter()
    hl_bad_tags = Counter()
    good_sent_texts = []
    bad_sent_texts = []
    memo_entries = []

    for r in sorted(reviews.values(), key=lambda x: str(x.get("updated_at") or ""), reverse=True):
        it = items_map.get(r["item_key"])
        smap = {}
        if it and (r.get("highlights") or []):
            parsed = split_paragraphs_and_sentences(it["answer"])
            smap = {s["idx"]: s["text"] for s in parsed["sentences"]}
        for h in r.get("highlights") or []:
            lbl = h.get("label") or h.get("tag")
            stxt = smap.get(h.get("sent_idx"), "")
            if h.get("polarity") == "bad":
                hl_bad_tags[lbl] += 1
                if stxt:
                    bad_sent_texts.append(stxt)
            else:
                hl_good_tags[lbl] += 1
                if stxt:
                    good_sent_texts.append(stxt)
        note_txt = (r.get("note") or "").strip()
        if note_txt and not _AMBIGUOUS_NOTE_RE.match(note_txt):
            pol = "bad" if r["rating"] == "dislike" else "good"
            memo_entries.append({
                "item_key": r["item_key"],
                "polarity": pol,
                "text": note_txt,
                "enabled": r["item_key"] not in disabled_memos,
                "company": (it or {}).get("company") or "",
                "role_group": (it or {}).get("role_group") or (r.get("meta") or {}).get("role_group") or "",
            })

    user_good_notes = list(dict.fromkeys(m["text"] for m in memo_entries if m["polarity"] == "good" and m["enabled"]))
    user_bad_notes = list(dict.fromkeys(m["text"] for m in memo_entries if m["polarity"] == "bad" and m["enabled"]))

    good_len_med = int(round(statistics.median(len(s) for s in good_sent_texts))) if good_sent_texts else None
    bad_len_med = int(round(statistics.median(len(s) for s in bad_sent_texts))) if bad_sent_texts else None
    contrast_rules_prefer = []
    contrast_rules_avoid = []
    contrast_metrics = []
    contrast_rule_defs = []
    bad_long_delta = 0.0
    bad_clausal_comma_delta = 0.0

    if len(good_sent_texts) >= 3 and len(bad_sent_texts) >= 3:
        ng, nb = len(good_sent_texts), len(bad_sent_texts)
        for fid, label, fn, prefer_msg, avoid_msg in _CONTRAST_FEATURES:
            gr = round(sum(1 for t in good_sent_texts if fn(t)) / ng * 100, 1)
            br = round(sum(1 for t in bad_sent_texts if fn(t)) / nb * 100, 1)
            diff = round(gr - br, 1)
            if fid == "long_sent":
                bad_long_delta = br - gr
            if fid == "clausal_comma":
                bad_clausal_comma_delta = br - gr
            if abs(diff) >= 10.0:
                contrast_metrics.append({
                    "id": fid,
                    "label": label,
                    "good_pct": gr,
                    "bad_pct": br,
                    "diff": diff,
                })
                if diff >= 10.0 and prefer_msg:
                    contrast_rules_prefer.append("%s (좋음 %.0f%% vs 어색 %.0f%%)" % (prefer_msg, gr, br))
                    contrast_rule_defs.append(("contrast:" + fid, "대조 강화 · " + label, prefer_msg, "좋음 %.0f%% vs 어색 %.0f%%" % (gr, br)))
                elif diff <= -10.0 and avoid_msg:
                    contrast_rules_avoid.append("%s (어색 %.0f%% vs 좋음 %.0f%%)" % (avoid_msg, br, gr))
                    contrast_rule_defs.append(("contrast:" + fid, "대조 회피 · " + label, avoid_msg, "어색 %.0f%% vs 좋음 %.0f%%" % (br, gr)))
        contrast_metrics.sort(key=lambda x: -abs(x["diff"]))

    seen_cids = {d[0] for d in contrast_rule_defs}
    if "contrast:clausal_comma" in seen_cids and "contrast:go_comma" in seen_cids:
        contrast_rule_defs = [d for d in contrast_rule_defs if d[0] != "contrast:go_comma"]

    rules = []

    def _add_rule(rid: str, category: str, label: str, default_text: str, basis: str):
        custom = custom_texts.get(rid, "")
        rules.append({
            "id": rid,
            "category": category,
            "label": label,
            "default_text": default_text,
            "text": custom or default_text,
            "enabled": rid not in disabled_rules,
            "customized": bool(custom),
            "basis": basis,
        })

    stat_ready = len(liked_revs) >= MIN_LIKES_FOR_STAT_RULES
    if stat_ready:
        if sub_pct is not None and sub_pct < 35:
            if not (len(disliked_revs) >= 3 and dis_sub_pct is not None and dis_sub_pct < 15 and sub_pct >= dis_sub_pct):
                _add_rule("stat:subtitle", "stat", "소제목 쓰기", "소제목 생략 선호", "좋아요 %d편 중 %.0f%% 소제목 없음" % (len(liked_revs), 100 - sub_pct))
        elif sub_pct is not None and sub_pct > 65:
            if not (len(disliked_revs) >= 3 and dis_sub_pct is not None and dis_sub_pct > 85 and sub_pct <= dis_sub_pct):
                _add_rule("stat:subtitle", "stat", "소제목 쓰기", "담백한 소제목 선호", "좋아요 %d편 중 %.0f%% 소제목 있음" % (len(liked_revs), sub_pct))

        if para_med is not None and para_med >= 5:
            if one_sent_para_pct is not None and one_sent_para_pct >= 55:
                p_txt = "문단을 답답하지 않게 자유롭게 나누며, 강조·전환이 필요한 곳에서 1문장 문단 활용(억지 분할 금지)"
            else:
                p_txt = "내용 흐름에 맞춰 자연스럽게 4~6문단으로 나누기"
            _add_rule("stat:para", "stat", "문단 호흡", p_txt, "좋아요 %d편 중앙 %d문단" % (len(liked_revs), para_med))

        if open_cnt:
            top_open, top_open_n = open_cnt.most_common(1)[0]
            if top_open_n >= 2 and (top_open_n / len(liked_revs)) >= 0.5:
                dis_open_ratio = (dis_open_cnt.get(top_open, 0) / len(disliked_revs)) if len(disliked_revs) >= 3 else 0.0
                if dis_open_ratio < 0.75:
                    _add_rule("stat:opening", "stat", "도입 방식", "도입은 %s" % top_open, "좋아요 %d편 중 %d편" % (len(liked_revs), top_open_n))

        if end_cnt:
            top_end, top_end_n = end_cnt.most_common(1)[0]
            if top_end_n >= 2 and (top_end_n / len(liked_revs)) >= 0.5:
                dis_end_ratio = (dis_end_cnt.get(top_end, 0) / len(disliked_revs)) if len(disliked_revs) >= 3 else 0.0
                if dis_end_ratio < 0.75:
                    _add_rule("stat:ending", "stat", "마무리 방식", "마무리는 %s" % top_end, "좋아요 %d편 중 %d편" % (len(liked_revs), top_end_n))

    if hl_good_tags:
        top_hl_good = ", ".join("%s(%d회)" % (k, v) for k, v in hl_good_tags.most_common(3))
        _add_rule("hl:good", "highlight", "닮고 싶은 문장 요소", "강조할 문체 요소: %s" % top_hl_good, "좋은 구간 표시 %d개" % sum(hl_good_tags.values()))
    if hl_bad_tags:
        top_hl_bad = ", ".join("%s(%d회)" % (k, v) for k, v in hl_bad_tags.most_common(2))
        _add_rule("hl:bad", "highlight", "피할 문장 요소", "피할 문체 요소: %s" % top_hl_bad, "어색 구간 표시 %d개" % sum(hl_bad_tags.values()))

    for cid, clabel, ctext, cbasis in contrast_rule_defs[:4]:
        _add_rule(cid, "contrast", clabel, ctext, cbasis)

    sent_goods = [f for f in draft_fbs if f["kind"] == "sentence" and f["polarity"] == "good"]
    sent_bads = [f for f in draft_fbs if f["kind"] == "sentence" and f["polarity"] == "bad"]
    ab_choices = [f for f in draft_fbs if f["kind"] == "ab_choice"]

    bad_reason_cnt = Counter(f["reason_tag"] for f in sent_bads if f["reason_tag"])
    good_reason_cnt = Counter(f["reason_tag"] for f in sent_goods if f["reason_tag"])
    ab_style_cnt = Counter(f["chosen_style"] for f in ab_choices if f["chosen_style"])

    if ab_choices:
        top_ab = ", ".join("%s(%d회)" % (k, v) for k, v in ab_style_cnt.most_common(2))
        if top_ab:
            _add_rule("draft:ab", "draft", "A/B 비교 선호", "A/B 선택 경향: %s 선호" % top_ab, "A/B 비교 %d회" % len(ab_choices))
    if bad_reason_cnt:
        top_bad_r = ", ".join("%s(%d회)" % (k, v) for k, v in bad_reason_cnt.most_common(3))
        _add_rule("draft:bad_tags", "draft", "초안에서 자주 피한 표현", "초안에서 피할 패턴: %s" % top_bad_r, "내 초안 👎 %d건" % len(sent_bads))
    if good_reason_cnt:
        top_good_r = ", ".join("%s(%d회)" % (k, v) for k, v in good_reason_cnt.most_common(3))
        _add_rule("draft:good_tags", "draft", "초안에서 잘 맞았던 표현", "초안에서 살릴 패턴: %s" % top_good_r, "내 초안 👍 %d건" % len(sent_goods))

    enabled_rule_ids = {r["id"] for r in rules if r["enabled"]}

    overrides = {
        "subtitle_pref": "optional",
        "para_hint": "",
        "sent_len_hint": "",
        "max_sent_len": 95,
        "max_para_len": 310,
        "max_clausal_commas": 2,
        "min_paras": 0,
        "active_rules": [],
    }
    if bad_clausal_comma_delta >= 15.0 and len(bad_sent_texts) >= 4 and "contrast:clausal_comma" in enabled_rule_ids:
        overrides["max_clausal_commas"] = 1
        overrides["active_rules"].append(
            "번역체 쉼표 습관 지양 ('~하고, ~한다 / ~인데, ~였다' 반복 회피 · 억지 단문 쪼개기는 금지)"
        )
    if stat_ready:
        if "stat:subtitle" in enabled_rule_ids:
            if sub_pct is not None and sub_pct < 35:
                overrides["subtitle_pref"] = "none"
                overrides["active_rules"].append("소제목 생략 선호 (선호 글 %.0f%% 소제목 없음)" % (100 - sub_pct))
            elif sub_pct is not None and sub_pct > 65:
                overrides["subtitle_pref"] = "yes"
                overrides["active_rules"].append("담백한 소제목 선호 (선호 글 %.0f%% 소제목 있음)" % sub_pct)
        if "stat:para" in enabled_rule_ids and para_med is not None and para_med >= 5:
            if one_sent_para_pct is not None and one_sent_para_pct >= 55:
                overrides["para_hint"] = "내용 흐름에 맞춰 자연스럽게 4~6문단 안팎으로 나누고, 강조가 정말 필요한 곳에서만 1문장 문단 활용"
            else:
                overrides["para_hint"] = "내용 흐름에 맞춰 자연스럽게 4~6문단으로 나누기"
            overrides["active_rules"].append("자유로운 문단 호흡 선호 (선호 글 중앙 %d문단)" % para_med)
            if para_len_med and para_len_med <= 125:
                overrides["max_para_len"] = 270

    if bad_long_delta >= 15.0 and len(bad_sent_texts) >= 5 and ("contrast:long_sent" in enabled_rule_ids or "contrast:long_sent" not in disabled_rules):
        overrides["max_sent_len"] = 90
        overrides["sent_len_hint"] = "50~78자 자연스러운 호흡 (90자 넘는 긴 만연체 지양)"
        overrides["active_rules"].append("긴 만연체 지양 (좋음 중앙 %d자 vs 어색 중앙 %d자)" % (good_len_med or 65, bad_len_med or 88))
    elif good_len_med and bad_len_med and (bad_len_med - good_len_med) >= 12 and "contrast:long_sent" not in disabled_rules:
        overrides["max_sent_len"] = 92
        overrides["sent_len_hint"] = "50~80자 자연스러운 호흡"
        overrides["active_rules"].append("간결한 문장 호흡 선호 (좋음 중앙 %d자 vs 어색 중앙 %d자)" % (good_len_med, bad_len_med))

    lines = []
    dir_bits = [r["text"] for r in rules if r["enabled"] and r["category"] in ("stat", "highlight", "contrast")]
    if dir_bits:
        lines.append("- 선호 문체 방향: " + " / ".join(dir_bits))

    if user_good_notes:
        lines.append("- 사용자가 직접 적은 선호 메모:")
        for nt in user_good_notes[:3]:
            lines.append("  · %s" % nt[:130])
    if user_bad_notes:
        lines.append("- 사용자가 피하고 싶다고 적은 메모:")
        for nt in user_bad_notes[:2]:
            lines.append("  · %s" % nt[:130])

    for r in rules:
        if r["enabled"] and r["category"] == "draft":
            lines.append("- %s" % r["text"])

    if sent_bads:
        for fb in sent_bads[:2]:
            if fb["sentence_text"]:
                why = " — 이유: %s" % (fb["note"] or fb["reason_tag"]) if (fb["note"] or fb["reason_tag"]) else ""
                lines.append('  · 피할 말투(내 초안 👎): "%s"%s' % (fb["sentence_text"][:75], why[:40]))

    if sent_goods:
        for fb in sent_goods[:2]:
            if fb["sentence_text"]:
                why = " (%s)" % (fb["reason_tag"] or fb["note"]) if (fb["reason_tag"] or fb["note"]) else ""
                lines.append('  · 유지할 말투(내 초안 👍): "%s"%s' % (fb["sentence_text"][:75], why[:35]))

    prompt_block = ""
    if lines:
        kept_lines = []
        used = 0
        for ln in lines:
            add_len = len(ln) + (1 if kept_lines else 0)
            if used + add_len > 1100 and kept_lines:
                break
            kept_lines.append(ln)
            used += add_len
        body = "\n".join(kept_lines)
        prompt_block = (
            "<내가 직접 고른 RLHF 문체 취향 (내용·논리의 자연스러움을 해치지 않는 선에서 반영)>\n"
            + body
            + "\n</내가 직접 고른 RLHF 문체 취향>"
        )

    return {
        "active": bool(prompt_block),
        "blueprints": [],
        "rules": rules,
        "memos": memo_entries,
        "prefs": prefs,
        "corpus": {
            "liked_count": len(liked_revs),
            "disliked_count": len(disliked_revs),
            "min_likes_needed": MIN_LIKES_FOR_STAT_RULES,
            "highlight_good_count": sum(hl_good_tags.values()),
            "highlight_bad_count": sum(hl_bad_tags.values()),
            "subtitle_pct": sub_pct,
            "sent_len_med": sent_med,
            "para_med": para_med,
            "para_len_med": para_len_med,
            "one_sent_para_pct": one_sent_para_pct,
            "good_sent_len_med": good_len_med,
            "bad_sent_len_med": bad_len_med,
            "trial_pct": trial_pct,
            "reflect_pct": reflect_pct,
            "top_openings": [{"name": k, "count": v} for k, v in open_cnt.most_common(3)],
            "top_endings": [{"name": k, "count": v} for k, v in end_cnt.most_common(3)],
            "top_highlight_tags": [{"name": k, "count": v} for k, v in hl_good_tags.most_common(5)],
            "top_bad_highlight_tags": [{"name": k, "count": v} for k, v in hl_bad_tags.most_common(5)],
            "contrast_metrics": contrast_metrics[:6],
            "contrast_prefer": contrast_rules_prefer,
            "contrast_avoid": contrast_rules_avoid,
            "user_good_notes": user_good_notes[:5],
            "user_bad_notes": user_bad_notes[:5],
        },
        "overrides": overrides,
        "draft": {
            "total_count": len(draft_fbs),
            "good_sentence_count": len(sent_goods),
            "bad_sentence_count": len(sent_bads),
            "ab_choice_count": len(ab_choices),
            "top_good_tags": [{"name": k, "count": v} for k, v in good_reason_cnt.most_common(4)],
            "top_bad_tags": [{"name": k, "count": v} for k, v in bad_reason_cnt.most_common(4)],
            "ab_styles": [{"name": k, "count": v} for k, v in ab_style_cnt.most_common(3)],
            "recent_items": draft_fbs[:20],
        },
        "prompt_block": prompt_block,
    }


# ==================== 6축 합격작 유사도 계측기 (목표 >= 80점 / 100점) ====================

_SIM_PERSPECTIVE_RE = re.compile(
    r"생각합니다|생각하게|생각했|중요하다|중요성|중요한|기준이|기준을|기준으로|배웠|배운|"
    r"느꼈|느낀|느낍니다|체감|깨달|관심|흥미|매력|가치|원칙|보람|이유입니다|때문입니다|"
    r"계기가\s*되|고민해\s*온|고민했|믿습니다|중요하다고|관점|판단했|인상\s*깊|끌렸|끌려|확신"
)
_SIM_COMPANY_RE = re.compile(
    r"지원했|지원하게|지원한|기업|회사|사업|시장|산업|고객사|경쟁력|업황|공시|실적|전략|"
    r"상용화|거점|수주|매출|투자|사업부|글로벌|생태계|포트폴리오|신사업|경쟁사|원가|수익성|공급망"
)
_SIM_ASPIRATION_RE = re.compile(
    r"입사\s*후|입사하여|입사해|합류|기여하|기여하고|보태|보탬|맡고\s*싶|맡아|"
    r"이어가|넓혀\s*가|성장하|되겠습니다|하겠습니다|고\s*싶습니다|앞으로|첫해|단기|중장기"
)
_SIM_EXPERIENCE_RE = re.compile(
    r"프로젝트|인턴|실습|연구|팀원|개발했|구현했|설계했|분석했|적용했|구축했|작성했|"
    r"만들었|고쳤|수정했|개선했|해결했|수집했|학습|모델|정확도|오차|성능|진행했|맡았|"
    r"운영했|발생했|확인했|분류|예측|시계열|배치|자동화|스크립트|오분류|파이프라인|데이터를|실험|보간|전처리|코드|서버"
)
_SIM_PAST_TAIL_RE = re.compile(r"([가-힣])(?:습니다|다)[.?!]?$")


# 받침이 ㅆ 이어도 과거가 아닌 끝: '~있습니다'(지금)와 '~겠습니다'(다짐). '있었습니다'는 끝 글자가 '었'이라 과거로 남는다
_SIM_NOT_PAST_TAILS = ("있", "겠")


def _is_korean_past_sentence(sent: str) -> bool:
    """한국어 문장이 과거 시제('~았습니다/~었습니다/~했습니다/~다'의 ㅆ 받침)로 끝나는지 유니코드 종성(ㅆ=20)으로 판별한다.

    '있'과 '겠'도 받침이 ㅆ 이지만 지금 · 다짐의 말이라 과거로 세지 않는다(2026-12-20 고침. 그 전에는 '할 수 있습니다',
    '하겠습니다'가 과거로 세어져 '과거형이 이어진다'는 지적이 섞으라고 한 바로 그 문장 때문에 나왔다).
    """
    m = _SIM_PAST_TAIL_RE.search((sent or "").strip())
    if not m:
        return False
    ch = m.group(1)
    if ch in _SIM_NOT_PAST_TAILS:
        return False
    code = ord(ch)
    return 0xAC00 <= code <= 0xD7A3 and ((code - 0xAC00) % 28 == 20)
_SIM_POSTING_AD_RE = re.compile(
    r"(?:채용\s*)?공고를\s*(?:보았|보고|접하|읽고|확인)|공고에서\s*(?:확인|보았|접하)"
)
_SIM_AI_PUNCT_RE = re.compile(r"[·→|]|\*\*")
_SIM_AI_MAXIM_OPEN_RE = re.compile(
    r"^[^.?!]{4,60}(?:[가-힣]는\s*순간|끊기면|무너지면|놓치면|흔들리면|되지\s*않으면)[^.?!]{2,45}(?:됩니다|어렵습니다|늦어집니다|불가능합니다|없습니다)\."
)
_SIM_AI_COPY_WORD_RE = re.compile(
    r"앞당기겠|정착시키겠|안착시키겠|책임지겠|지키겠|선도하겠|온전히|"
    r"(?:이)?라고\s*보았|(?:이|두|핵심|바로\s*이)\s*지점|먼저\s*막는|의\s*무게|의\s*간극|(?:이|가)\s*답이(?:었)?습니다"
)
_SIM_AI_FRAME_RE = re.compile(
    r"(?:문제|핵심|중요한\s*것)는\s*[^.]{2,25}(?:이|가)\s*아니라|"
    r"단순히\s+[^.]{2,25}(?:이|가)\s*아니라|에\s*머무르지\s*않고|핵심은\s+[^.]{3,30}입니다"
)
_SIM_AI_ABSTRACT_RE = re.compile(r"구조적|선제적|체화|마찰|패러다임|내재화|유기적|본질적")
_SIM_NDE_COMMA_RE = re.compile(r"[가-힣]{1,7}(?:는데|인데|은데|ㄴ데),")
_SIM_GO_COMMA_RE = re.compile(r"[가-힣]{1,7}고,")
_SIM_OTHER_CC_RE = re.compile(r"[가-힣]{1,7}(?:며|면서|지만|해서|어서|아서|여서|보니|으니|므로|기에|으나),")

# 어느 회사/IT·제조 자소서에도 공통으로 나오는 범용 단어는 '기업 고유 분석 키워드'에서 제외한다
_INTEL_STOPWORDS = frozenset({
    "회사", "기업", "직무", "업무", "기반", "관련", "활용", "통해", "구축", "운영",
    "개발", "시스템", "경험", "역량", "가능", "필요", "중심", "확대", "강화", "기술",
    "분야", "지원", "채용", "공고", "해결", "문제", "개선", "진행", "수행", "관리",
    "제공", "적용", "분석", "설계", "구현", "최적화", "고도화", "현재", "최근", "핵심",
    "전략", "방향", "과제", "성장", "사업", "시장", "고객", "서비스", "솔루션", "플랫폼",
    "프로젝트", "국내", "해외", "글로벌", "지속", "위한", "대한", "있는", "하는", "되는",
    "있습니다", "합니다", "입니다", "그리고", "또한", "통한", "바탕으로", "수준", "정도",
    "포함", "이상", "이하", "기준", "방식", "환경", "과정", "결과", "목표", "계획",
    # 범용 기술·현장어 (기업 고유 전략·사업·이슈와 구분)
    "데이터", "모델", "학습", "인공지능", "ai", "ml", "sw", "it", "센서", "현장",
    "품질", "성능", "자동화", "예측", "분류", "탐지", "수집", "처리", "파이프라인",
    "알고리즘", "코드", "서버", "클라우드", "소프트웨어", "엔지니어", "엔지니어링",
    "실무", "협업", "소통", "표준", "표준화", "검증", "테스트", "배포", "모니터링",
    "효율", "효율화", "안정", "안정화", "정확도", "오차", "결측", "시계열", "로그",
    "대시보드", "리포트", "api", "python", "sql", "llm", "rag", "gpu", "실시간",
    "전반", "구간", "수치", "지표", "성과", "역할", "조직", "고객사", "매출", "영업이익",
    "비중", "규모", "확보", "도입", "전환", "확장", "진출", "경쟁", "경쟁사", "리스크",
    "이슈", "트렌드", "변화", "유지", "감소", "증가", "향상", "절감", "단축", "실제",
    "다양", "다양한", "높은", "주요", "신규", "기존", "자체", "전체", "부분", "경우",
    "통합", "연계", "연동", "대응", "적극", "집중", "추진", "달성", "기여", "강점",
    "약점", "한계", "요구", "요건", "우대", "필수", "이해", "능력", "보유", "기회",
    "초기", "속도", "조건", "차이", "다수", "여러", "직접", "먼저", "이후", "반복",
    "작업", "작업자", "오류", "장애", "불편", "기록", "정리", "확인", "유형", "단위",
    "단계", "항목", "방안", "체계", "구조", "특성", "요소", "영역", "측면", "관점",
    "이유", "계기", "경향", "흐름", "상태", "상황", "시간", "기간", "비용", "인력",
})
_KO_SUFFIX_RE = re.compile(
    r"(?:에서|으로|에게|까지|부터|보다|처럼|만큼|이나|라도|은|는|이|가|을|를|의|에|로|과|와|도|만|며|고)$"
)


def _extract_intel_keywords(target: dict = None, selected_points: list = None) -> list:
    """체크된 기업분석 포인트(또는 오프라인 평가 시 target.intel 전체)에서 범용 직무어를 제외한 고유 사업·제품·과제 키워드를 추출한다.
    - selected_points 가 비어 있지 않은 리스트이면: 체크한 포인트(+ 회사 한 줄 소개)만 기준으로 추출 (단일 진실 원칙).
    - selected_points 가 빈 리스트([])이면: 사용자가 기업 포인트를 해제한 상태이므로 체크 안 한 DART/공시 키워드를 추출하지 않음.
    - selected_points 가 None 이면: 오프라인/과거 분석 호환 모드로 target.intel 전체에서 추출.
    """
    blobs = []
    intel = (target or {}).get("intel") or {}
    cs = intel.get("company_summary") or {}
    if selected_points is not None:
        if len(selected_points) == 0:
            return []
        if cs.get("one_liner"):
            blobs.append(str(cs["one_liner"]))
        for pt in selected_points:
            if isinstance(pt, dict):
                blobs.append(str(pt.get("title") or ""))
                blobs.append(str(pt.get("detail") or ""))
    else:
        if cs.get("one_liner"):
            blobs.append(str(cs["one_liner"]))
        for kw in cs.get("strategic_focus") or []:
            blobs.append(str(kw))
        for ot in cs.get("official_terms") or []:
            blobs.append(str(ot))
        cm = cs.get("competitor_and_market") or {}
        if cm.get("edge"):
            blobs.append(str(cm["edge"]))
        if cm.get("risk"):
            blobs.append(str(cm["risk"]))
        for m in (cs.get("revenue_mix") or [])[:4]:
            if isinstance(m, dict):
                blobs.append(str(m.get("segment") or ""))
                blobs.append(str(m.get("trend") or ""))
        for d in (cs.get("recent_disclosures") or [])[:3]:
            if isinstance(d, dict):
                blobs.append(str(d.get("title") or ""))
                blobs.append(str(d.get("impact") or ""))
        for rm in (intel.get("role_must_knows") or [])[:4]:
            if isinstance(rm, dict):
                blobs.append(str(rm.get("title") or ""))
                blobs.append(str(rm.get("fact") or ""))

    comp_low = ((target or {}).get("company") or "").strip().lower()
    raw = " ".join(blobs)
    if not raw.strip():
        return []
    tokens = []
    seen = set()
    for m in re.findall(r"[가-힣]{2,10}|[A-Za-z][A-Za-z0-9+_-]{2,14}", raw):
        t = m
        if re.match(r"^[가-힣]+$", t):
            stem = _KO_SUFFIX_RE.sub("", t)
            if len(stem) >= 2:
                t = stem
        low = t.lower()
        if len(t) < 2 or low in _INTEL_STOPWORDS or t in _INTEL_STOPWORDS:
            continue
        if comp_low and (low == comp_low or low in comp_low):
            continue
        if low in ("the", "and", "for", "with", "from", "that", "this", "using", "based", "dart", "kind"):
            continue
        if low not in seen:
            seen.add(low)
            tokens.append(t)
    return tokens


def score_passing_similarity(
    text: str,
    qtypes: list = None,
    limit_chars: int = 0,
    target: dict = None,
    selected_points: list = None,
    rlhf_overrides: dict = None,
) -> dict:
    """실제 2023~2026 한국인 합격 자소서(n=9,074 + 동일 주제 정밀 실측) 기준 6축 유사도(0~100점, 합격선 >= 80점)를 산출한다.
    6축 배점:
      1) content_balance   (25점): 문항 유형별 내용 배분 (경력기술서 편중 방지)
      2) company_intel     (20점): 1단계 기업분석(사업·과제·직무 핵심) 반영 & '공고를 보았습니다' 0%
      3) perspective_tense (15점): 생각·관점 온도 & 시제 균형(과거형 연속 제어)
      4) rhythm_flow       (15점): 55~78자 설명 호흡과 짧은 포인트 문장의 리듬 대비 (토막 단문 방지)
      5) clean_voice       (15점): AI 카피 지문 0개 & 연결어미+쉼표 번역체 제어
      6) readability       (10점): 목표 글자 수·문단·문장 가독성
    """
    raw = (text or "").strip()
    if not raw:
        return {
            "score": 0,
            "passed": False,
            "display_label": "합격 글과 문장 호흡 견주기",
            "status_label": "글이 비어 있어요",
            "disclaimer": "합격 글의 문단·문장 호흡과 견준 참고 수치예요. 표절이나 합불 판정이 아니에요.",
            "axes": [],
            "gaps": ["본문이 비어 있어요."],
            "metrics": {},
        }

    # L-042: 비정상 입력(너무 짧음 · 비한국어 · 무의미 반복) 과대평가 방지
    non_space = _RE_WS_COLLAPSE.sub("", raw)
    hangul_cnt = len(_RE_HANGUL_SYLLABLE.findall(non_space))
    hangul_ratio = hangul_cnt / max(1, len(non_space))
    word_tokens = _RE_WORD_TOKEN.findall(raw)
    uniq_token_ratio = len({t.lower() for t in word_tokens}) / max(1, len(word_tokens))
    abnormal_reason = ""
    if len(raw) < 60 or hangul_cnt < 25:
        abnormal_reason = "글이 너무 짧아 문장 호흡을 제대로 견주기 어려워요(최소 60자 이상 한국어 문장으로 써 보세요)."
    elif hangul_ratio < 0.30:
        abnormal_reason = "자연스러운 한국어 문장이 부족해 문장 호흡을 견주기 어려워요."
    elif len(word_tokens) >= 6 and uniq_token_ratio < 0.25:
        abnormal_reason = "같은 단어나 문구가 지나치게 반복되어 정상적인 문장 호흡으로 보기 어려워요."
    if abnormal_reason:
        small_score = min(15, int(round(hangul_cnt / 4.0))) if hangul_ratio >= 0.30 and uniq_token_ratio >= 0.25 else 0
        return {
            "score": int(small_score),
            "passed": False,
            "display_label": "합격 글과 문장 호흡 견주기",
            "status_label": "다듬어 볼 점 있음",
            "disclaimer": "합격 글의 문단·문장 호흡과 견준 참고 수치예요. 표절이나 합불 판정이 아니에요.",
            "axes": [
                {"id": "content_balance", "label": "내용 배분", "score": 0, "max": 25, "note": "판별 불가"},
                {"id": "company_intel", "label": "기업분석 반영", "score": 0, "max": 20, "note": "판별 불가"},
                {"id": "perspective_tense", "label": "시제·관점", "score": 0, "max": 15, "note": "판별 불가"},
                {"id": "rhythm_flow", "label": "문장 리듬", "score": 0, "max": 15, "note": "판별 불가"},
                {"id": "clean_voice", "label": "사람 문체", "score": 0, "max": 15, "note": "판별 불가"},
                {"id": "readability", "label": "분량·가독성", "score": int(small_score), "max": 10, "note": "%d자 · 분량 부족" % len(raw)},
            ],
            "gaps": [abnormal_reason],
            "metrics": {
                "chars": len(raw),
                "hangul_ratio": round(hangul_ratio, 2),
                "unique_token_ratio": round(uniq_token_ratio, 2),
                "abnormal": True,
            },
        }

    qlist = list(qtypes or [])
    lim = int(limit_chars or 0)
    ov = rlhf_overrides or {}
    max_para_len = int(ov.get("max_para_len") or 310)
    max_sent_len = int(ov.get("max_sent_len") or 95)
    max_cc = int(ov["max_clausal_commas"]) if "max_clausal_commas" in ov else 2

    parsed = split_paragraphs_and_sentences(raw)
    sents = [s["text"] for s in parsed["sentences"] if s["text"].strip()]
    para_lens = [sum(len(s["text"]) for s in p["sentences"]) for p in parsed["paragraphs"]]
    if not sents:
        sents = [raw]

    comp_name = ((target or {}).get("company") or "").strip()
    comp_re = re.compile(re.escape(comp_name)) if len(comp_name) >= 2 else None
    intel_kws = _extract_intel_keywords(target, selected_points)
    text_low = raw.lower()
    matched_intel = [kw for kw in intel_kws if kw.lower() in text_low]
    matched_intel_set = {kw.lower() for kw in matched_intel}

    # 문장별 내용 비중(글자 수 가중) 및 시제·생각·실질 기업분석 문장 계측
    w_persp = 0.0
    w_comp = 0.0
    w_exp = 0.0
    w_asp = 0.0
    thought_cnt = 0
    substantive_comp_sents = 0
    past_flags = []

    for s in sents:
        slen = float(len(s))
        s_low = s.lower()
        is_p = bool(_SIM_PERSPECTIVE_RE.search(s))
        has_comp_name = bool(comp_re and comp_re.search(s))
        has_biz_word = bool(_SIM_COMPANY_RE.search(s))
        intel_hits_in_s = sum(1 for kw in matched_intel_set if kw in s_low) if matched_intel_set else 0
        is_a = bool(_SIM_ASPIRATION_RE.search(s))
        is_e = bool(_SIM_EXPERIENCE_RE.search(s))
        is_past = _is_korean_past_sentence(s)
        is_posting_ad_s = bool(_SIM_POSTING_AD_RE.search(s))
        past_flags.append(is_past)

        # 과거 프로젝트 실행 문장은 회사명·사업 맥락이 직접 들어있지 않으면 '경험'으로 분류
        is_c = bool(has_comp_name or has_biz_word or (intel_hits_in_s >= 2 and not (is_e and is_past)))

        # 실질적 기업분석·회사 선택 이유 문장 (단순 '공고를 보았습니다'나 마지막 1줄 일반 포부 제외)
        is_generic_close = is_a and not has_biz_word and intel_hits_in_s == 0
        if (has_comp_name or has_biz_word) and (not is_posting_ad_s) and (not is_generic_close):
            if not (is_e and is_past and not has_comp_name and not has_biz_word):
                substantive_comp_sents += 1

        if is_p:
            thought_cnt += 1

        hits = []
        if is_p:
            hits.append("p")
        if is_c:
            hits.append("c")
        if is_a:
            hits.append("a")
        if is_e:
            hits.append("e")
        if not hits:
            hits = ["e"] if is_past else ["p"]

        share = slen / len(hits)
        for h in hits:
            if h == "p":
                w_persp += share
            elif h == "c":
                w_comp += share
            elif h == "a":
                w_asp += share
            else:
                w_exp += share

    total_w = max(1.0, w_persp + w_comp + w_exp + w_asp)
    persp_pct = round(w_persp / total_w * 100.0, 1)
    comp_pct = round(w_comp / total_w * 100.0, 1)
    exp_pct = round(w_exp / total_w * 100.0, 1)
    asp_pct = round(w_asp / total_w * 100.0, 1)

    max_past_run = 0
    cur_run = 0
    for pf in past_flags:
        if pf:
            cur_run += 1
            if cur_run > max_past_run:
                max_past_run = cur_run
        else:
            cur_run = 0
    thought_pct = round(thought_cnt / max(1, len(sents)) * 100.0, 1)

    gaps = []

    # ---- 1) 내용 배분 (25점) ----
    s_bal = 25
    is_motiv = "지원동기" in qlist
    is_asp_q = "입사 후 계획" in qlist
    is_issue_q = "산업 이슈" in qlist
    is_comp_q = bool(selected_points) or any(qt in ("지원동기", "입사 후 계획", "산업 이슈", "직무역량") for qt in qlist)

    if is_motiv:
        exp_cap = 50.0 if ("직무역량" in qlist) else 46.0
        exp_warn = 56.0 if ("직무역량" in qlist) else 52.0
        explicitly_no_pts = (selected_points is not None and len(selected_points) == 0)
        if exp_pct > exp_warn:
            s_bal -= min(13, int((exp_pct - exp_warn) * 0.7) + 4)
            gaps.append(
                "내용 배분 편중: 지원동기인데 과거 경험 실행 비중이 %.0f%%로 높아요(참고 범위 35~45%%). "
                "경험 실행은 핵심 1개로 압축하고 내 관점·회사 선택 이유·입사 후 역할을 늘려 보세요." % exp_pct
            )
        elif exp_pct > exp_cap:
            s_bal -= min(4, int((exp_pct - exp_cap) * 0.6) + 1)
        if comp_pct < 8.0:
            s_bal -= 4 if explicitly_no_pts else 8
            gaps.append("회사·사업 맥락 비중이 %.0f%%로 낮아요. 왜 이 회사여야 하는지 기업분석 내용을 바탕으로 2~3문장 보강해 보세요." % comp_pct)
        elif comp_pct < 14.0 and not explicitly_no_pts:
            s_bal -= 4
            gaps.append("회사·사업 연결 비중(%.0f%%)을 조금 더 키워 이 회사의 사업 방향·과제와 내 경험의 접점을 분명히 해 보세요." % comp_pct)
        if persp_pct < 10.0:
            s_bal -= 5
            gaps.append("내 생각·관점 비중이 %.0f%%로 낮아요. 경험 사실 사이에 내가 중요하게 보는 기준과 이유를 보태 보세요." % persp_pct)
        if asp_pct < 7.0:
            s_bal -= 4
            gaps.append("입사 후 역할·기여 연결이 %.0f%%로 약해요. 내 경험이 이 회사 현장에서 어떻게 쓰일지 1~2문장 보강해 보세요." % asp_pct)
        if exp_pct < 12.0:
            s_bal -= 5
            gaps.append("경험 근거 비중이 %.0f%%로 너무 적어요. 내 실제 경험 1개를 구체 행동과 결과로 압축해 증명해 보세요." % exp_pct)
    elif is_asp_q:
        if exp_pct > 54.0:
            s_bal -= min(10, int((exp_pct - 54.0) * 0.6) + 3)
            gaps.append("입사 후 계획 문항인데 과거 경험 비중이 %.0f%%로 과다합니다. 단기·중장기 기여 계획을 늘려 주세요." % exp_pct)
        if asp_pct < 18.0:
            s_bal -= 8
            gaps.append("입사 후 구체 역할·계획 비중이 %.0f%%로 부족합니다. 입사 초기 기여와 중장기 확장 방향을 구체화해 주세요." % asp_pct)
        if comp_pct < 10.0:
            s_bal -= 6
            gaps.append("회사의 현재 과제·사업 방향 연결이 %.0f%%로 약합니다. 기업분석 내용을 계획의 바탕에 녹여 주세요." % comp_pct)
    elif is_issue_q:
        if (comp_pct + persp_pct) < 48.0:
            s_bal -= 9
            gaps.append("산업 이슈 문항인데 관점·산업 분석 비중이 %.0f%%로 부족합니다." % (comp_pct + persp_pct))
    else:
        if persp_pct < 10.0:
            s_bal -= 6
            gaps.append("경험 나열에 비해 내 생각·판단 이유·배움 비중이 %.0f%%로 낮습니다." % persp_pct)
        if exp_pct < 22.0 and ("성장·가치관" not in qlist):
            s_bal -= 7
            gaps.append("구체적인 실제 경험 근거 비중이 %.0f%%로 부족합니다." % exp_pct)
    s_bal = max(0, min(25, s_bal))
    bal_note = "관점 %.0f%% · 회사 %.0f%% · 경험 %.0f%% · 입사후 %.0f%%" % (persp_pct, comp_pct, exp_pct, asp_pct)

    # ---- 2) 기업분석 반영도 (20점) ----
    s_intel = 20
    has_posting_ad = bool(_SIM_POSTING_AD_RE.search(raw))
    explicitly_unchecked = (selected_points is not None and len(selected_points) == 0)
    if (not is_comp_q) or (explicitly_unchecked and not any(qt in ("지원동기", "입사 후 계획", "산업 이슈") for qt in qlist)):
        intel_note = "경험 중심 · 포인트 미선택"
    elif explicitly_unchecked:
        # 지원동기·포부인데 사용자가 기업 포인트를 직접 해제한 경우: 체크 안 한 DART 키워드는 강제하지 않고 기본 회사 맥락만 점검
        if has_posting_ad:
            s_intel -= 6
            gaps.append("'~공고를 보았습니다' 대신 회사의 기본 사업·직무 방향과 내 경험이 맞닿는 이유를 직접 적어 주세요.")
        if comp_re and not comp_re.search(raw):
            s_intel -= 4
            gaps.append("지원 회사명('%s')과 기본 직무 연결 맥락이 빠져 있습니다." % comp_name)
        intel_note = "포인트 미선택 · 기본 회사 맥락 점검"
    else:
        if has_posting_ad:
            s_intel -= 8
            gaps.append(
                "'~공고를 보았습니다' 식 피상적 연결 감지: 실제 동일 주제 합격작에서 공고를 보았다고 쓰는 비율은 0%%입니다. "
                "체크한 기업분석 포인트의 사업 방향·현재 과제·직무 핵심과 내 경험이 맞닿는 이유를 직접 서술해 주세요."
            )
        needs_name = bool(selected_points) or any(qt in ("지원동기", "입사 후 계획", "산업 이슈") for qt in qlist)
        if needs_name and comp_re and not comp_re.search(raw):
            s_intel -= 5
            gaps.append("지원 회사명('%s')과 구체 사업 맥락이 본문에 빠져 있습니다." % comp_name)
        if needs_name and substantive_comp_sents == 0:
            s_intel -= 6
            gaps.append(
                "실질적 기업·사업 연결 문장 부족: 단순 회사명 호칭이나 마무리 포부 외에, 체크한 기업 포인트와 내 경험이 맞닿는 이유를 2~3문장 서술해 주세요."
            )
        if len(intel_kws) >= 3:
            hit_cnt = len(matched_intel)
            if hit_cnt == 0:
                s_intel -= 10
                gaps.append(
                    "체크한 기업 포인트 미반영: 선택한 기업분석 포인트의 구체 내용이 글에 녹아 있지 않습니다. "
                    "체크한 사업 방향·과제 중 내 경험과 맞닿는 내용을 본문 중심 논리로 연결해 주세요."
                )
            elif hit_cnt == 1:
                s_intel -= 4
                gaps.append(
                    "체크한 기업 포인트 반영 약함(접점 1개): 선택한 기업 포인트의 구체 맥락을 1~2가지 더 자연스럽게 녹여 주세요."
                )
            intel_note = "선택 포인트 접점 %d개 · 사업연결 %d문장%s" % (
                hit_cnt, substantive_comp_sents, " · 공고문구 감점" if has_posting_ad else ""
            )
        else:
            intel_note = "사업연결 %d문장%s" % (substantive_comp_sents, " · 공고문구 감점" if has_posting_ad else "")
    s_intel = max(0, min(20, s_intel))

    # ---- 3) 생각·관점 온도 & 시제 균형 (15점) ----
    s_tense = 15
    if is_motiv or is_asp_q or is_issue_q or ("성장·가치관" in qlist):
        if max_past_run >= 7:
            s_tense -= 7
            gaps.append(
                "과거형 연속(%d문장): '~했습니다'가 %d문장 연속 이어져 경력기술서처럼 읽힙니다. "
                "중간에 내 생각·기준이나 회사 과제와 잇는 현재·의지형 문장을 섞어 주세요." % (max_past_run, max_past_run)
            )
        elif max_past_run >= 5:
            s_tense -= 3
        if thought_pct < 15.0:
            s_tense -= 6
            gaps.append(
                "생각·관점 온도 부족(%.0f%%): 실제 합격작은 생각·기준·관점 문장이 30~39%%를 차지합니다. "
                "단순 실행 나열 사이에 내가 중요하게 보는 기준과 이유를 보태 주세요." % thought_pct
            )
        elif thought_pct < 24.0:
            s_tense -= 2
    else:
        if max_past_run >= 9:
            s_tense -= 4
            gaps.append("과거형만 %d문장 연속 이어집니다. 중간에 판단 이유나 배움을 섞어 호흡을 환기해 주세요." % max_past_run)
        if thought_pct < 12.0:
            s_tense -= 5
            gaps.append("판단 이유·배움 문장(%.0f%%)이 부족합니다." % thought_pct)
    s_tense = max(0, min(15, s_tense))
    tense_note = "생각·관점 %.0f%% · 과거형 최대연속 %d문장" % (thought_pct, max_past_run)

    # ---- 4) 문장 리듬 · 호흡 대비 (15점) ----
    s_rhythm = 15
    slens = [len(s) for s in sents]
    med_len = int(round(statistics.median(slens))) if slens else 0
    short_pct = round(sum(1 for x in slens if x < 45) / max(1, len(slens)) * 100.0, 1)
    stub_cnt = sum(1 for x in slens if x < 26)
    std_len = round(statistics.pstdev(slens), 1) if len(slens) >= 2 else 0.0

    staccato_pen = 0
    if len(slens) >= 4:
        if med_len < 38:
            staccato_pen += 7
            gaps.append(
                "토막 단문 리듬(중앙 %d자): 문장이 너무 짧게 끊겨 전보처럼 읽혀요(참고 문장 호흡 중앙 50~68자). "
                "55~78자 설명 문장을 기본 호흡으로 삼고 핵심 1~2문장만 짧게 대비시켜 보세요." % med_len
            )
        elif med_len < 44:
            staccato_pen += 5 if stub_cnt >= 2 else 2
            if stub_cnt >= 2:
                gaps.append(
                    "토막 단문 리듬(중앙 %d자): 문장이 짧게 끊겨 전보처럼 읽혀요(참고 문장 호흡 중앙 50~68자). "
                    "이어지는 생각은 55~78자 설명 문장으로 자연스럽게 이어 보세요." % med_len
                )
        elif med_len < 48 and stub_cnt >= 1:
            staccato_pen += 2
        elif med_len > 86:
            staccato_pen += 5
            gaps.append("문장 호흡 과다(중앙 %d자): 문장이 전반적으로 길어 숨이 막혀요. 55~75자 중심으로 끊어 보세요." % med_len)
        if short_pct > 58.0 and len(slens) >= 6:
            staccato_pen += 4 if stub_cnt >= 1 else 2
            if med_len >= 44:
                gaps.append("45자 미만 짧은 문장이 %.0f%%로 많아요. 이어지는 생각은 자연스러운 55~75자 설명 문장으로 합쳐 보세요." % short_pct)
        if stub_cnt >= 2:
            staccato_pen += min(5, stub_cnt * 2)
            gaps.append("25자 미만 전보형 토막 문장이 %d개 섞여 있어요. 앞뒤 문장과 자연스럽게 이어 50~75자 호흡으로 다듬어 보세요." % stub_cnt)
        s_rhythm -= min(11, staccato_pen)
        if len(slens) >= 6 and std_len < 8.5:
            s_rhythm -= 2
    s_rhythm = max(0, min(15, s_rhythm))
    rhythm_note = "중앙 %d자 · 45자미만 %.0f%%%s" % (
        med_len, short_pct, (" · 토막%d" % stub_cnt) if stub_cnt >= 2 else (" · 편차 %.0f자" % std_len)
    )

    # ---- 5) 문체 청정도 · AI 지문 · 영어 번역체 쉼표 (15점) ----
    s_voice = 15
    ai_issues = 0
    if sents and _SIM_AI_MAXIM_OPEN_RE.search(sents[0]):
        s_voice -= 5
        ai_issues += 1
    ai_w = set(_SIM_AI_COPY_WORD_RE.findall(raw))
    if ai_w:
        s_voice -= min(8, len(ai_w) * 4)
        ai_issues += len(ai_w)
    if _SIM_AI_FRAME_RE.search(raw):
        s_voice -= 4
        ai_issues += 1
    if len(_SIM_AI_ABSTRACT_RE.findall(raw)) >= 2:
        s_voice -= 3
        ai_issues += 1
    if _SIM_AI_PUNCT_RE.search(raw) or ("귀사" in raw):
        s_voice -= 4
        ai_issues += 1
    nde_hits = _SIM_NDE_COMMA_RE.findall(raw)
    go_hits = _SIM_GO_COMMA_RE.findall(raw)
    other_cc_hits = _SIM_OTHER_CC_RE.findall(raw)
    cc_cnt = len(nde_hits) + len(go_hits) + len(other_cc_hits)
    trans_pen = 0
    if nde_hits:
        trans_pen += len(nde_hits) * 4
    if go_hits:
        trans_pen += 2 + max(0, len(go_hits) - 1) * 3
    if len(other_cc_hits) >= 2:
        trans_pen += (len(other_cc_hits) - 1) * 2
    s_voice -= min(9, trans_pen)
    if nde_hits or len(go_hits) >= 2:
        sample_cc = list(dict.fromkeys(nde_hits + go_hits))[:4]
        gaps.append(
            "영어 번역체 연결 쉼표(%s): '~했는데, ~했습니다 / ~하고, ~했습니다' 식 구문을 관형절 흡수·'~한 결과/~해' 종속·무쉼표 직결로 바꿔 주세요."
            % ", ".join(sample_cc)
        )
    s_voice = max(0, min(15, s_voice))
    voice_note = "AI 지문 %d건 · 번역체쉼표 %d회" % (ai_issues, cc_cnt)

    # ---- 6) 분량 · 가독성 (10점) ----
    s_read = 10
    chars = len(raw)
    if lim > 0:
        if chars > lim:
            s_read -= 6
        elif chars < int(lim * 0.75):
            s_read -= 4
        elif chars < int(lim * 0.82):
            s_read -= 2
    if lim >= 500 and any(pl > max_para_len for pl in para_lens):
        s_read -= 3
    long_sent_cnt = sum(1 for sl in slens if sl > max_sent_len)
    if long_sent_cnt >= 2 or any(sl > max(112, max_sent_len + 15) for sl in slens):
        s_read -= 3
    s_read = max(0, min(10, s_read))
    read_note = "%d자%s · %d문단" % (chars, ("/%d자" % lim) if lim > 0 else "", parsed["para_count"])

    total = s_bal + s_intel + s_tense + s_rhythm + s_voice + s_read
    axes = [
        {"id": "content_balance", "label": "내용 배분", "score": s_bal, "max": 25, "note": bal_note},
        {"id": "company_intel", "label": "기업분석 반영", "score": s_intel, "max": 20, "note": intel_note},
        {"id": "perspective_tense", "label": "시제·관점", "score": s_tense, "max": 15, "note": tense_note},
        {"id": "rhythm_flow", "label": "문장 리듬", "score": s_rhythm, "max": 15, "note": rhythm_note},
        {"id": "clean_voice", "label": "사람 문체", "score": s_voice, "max": 15, "note": voice_note},
        {"id": "readability", "label": "분량·가독성", "score": s_read, "max": 10, "note": read_note},
    ]
    return {
        "score": int(total),
        "passed": total >= 80,
        "display_label": "합격 글과 문장 호흡 견주기",
        "status_label": "참고 범위 안" if total >= 75 else "다듬어 볼 점 있음",
        "disclaimer": "합격 글의 문단·문장 호흡과 견준 참고 수치예요. 표절이나 합불 판정이 아니에요.",
        "axes": axes,
        "gaps": gaps,
        "metrics": {
            "chars": chars,
            "para_count": parsed["para_count"],
            "sent_count": len(sents),
            "sent_len_med": med_len,
            "sent_len_std": std_len,
            "short_sent_pct": short_pct,
            "stub_count": stub_cnt,
            "clausal_commas": cc_cnt,
            "nde_commas": len(nde_hits),
            "go_commas": len(go_hits),
            "other_clausal_commas": len(other_cc_hits),
            "max_past_run": max_past_run,
            "thought_pct": thought_pct,
            "has_posting_ad": has_posting_ad,
            "matched_intel_count": len(matched_intel),
            "matched_intel_sample": matched_intel[:6],
            "shares": {
                "perspective": persp_pct,
                "company": comp_pct,
                "experience": exp_pct,
                "aspiration": asp_pct,
            },
        },
    }
