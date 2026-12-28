#!/usr/bin/env python3
"""합격 글 찾기 · 읽기 · 색인 · 묻기. 문항 유형과 직무군 사전도 여기서 읽는다(rlhf.py 에서 나눔)."""
import contextlib
import json
import os
import pathlib
import re
import sqlite3
import statistics
import tempfile
import threading
from collections import Counter

import charcount
import db as v3_db

ROOT = pathlib.Path(__file__).resolve().parents[2]
_DATA_HOME = pathlib.Path(os.environ.get("JASO_STUDIO_BASE") or ROOT)
_DEFAULT_LK_PATH = _DATA_HOME / "모범" / "정리" / "LK.jsonl"
_DEFAULT_QMETA_PATH = _DATA_HOME / "분석" / "문항.jsonl"
LK_PATH = _DEFAULT_LK_PATH
QMETA_PATH = _DEFAULT_QMETA_PATH

ROLE_GROUP_DICT_PATH = ROOT / "방법" / "사전" / "직무군.json"
QTYPE_DICT_PATH = ROOT / "방법" / "사전" / "문항유형.json"
_INDEX_SCHEMA_VER = "v3_all10_search_count"
_COUNT_COLUMNS = {
    "공백 포함": "count_with_space",
    charcount.NO_SPACE: "count_no_space",
    charcount.BYTES: "count_bytes",
}

HIGHLIGHT_TAGS = [
    {"id": "natural_open", "label": "자연스러운 도입", "polarity": "good"},
    {"id": "trial_scene", "label": "시행착오·현장감", "polarity": "good"},
    {"id": "calm_flow", "label": "차분한 호흡·전개", "polarity": "good"},
    {"id": "honest_learn", "label": "솔직한 배움·숨구멍", "polarity": "good"},
    {"id": "plain_close", "label": "담백한 마무리", "polarity": "good"},
    {"id": "awkward_ai", "label": "어색·과장·AI 느낌", "polarity": "bad"},
]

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


def borrowed_home(db: v3_db.CareerDB, lk_path: pathlib.Path):
    """연습 폴더나 시험이 이 프로젝트의 글 모음을 빌려 볼 때 그 프로젝트 폴더. 제 자리의 글이면 None."""
    if lk_path != _DEFAULT_LK_PATH or db.root.resolve() == _DATA_HOME.resolve():
        return None
    return _DATA_HOME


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
    if not getattr(db, "persist_borrowed_corpus_cache", True) and any(
        db.root.resolve() not in source.resolve().parents
        for source in (lk_path, qm_path) if source.is_file()
    ):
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
        tmp_fp = None
        try:
            db.cache_dir.mkdir(parents=True, exist_ok=True)
            items = _load_corpus_index(db)
            with tempfile.NamedTemporaryFile(
                dir=db.cache_dir, prefix="rlhf_corpus_index_v3.", suffix=".tmp", delete=False
            ) as scratch:
                tmp_fp = pathlib.Path(scratch.name)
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
                        count_with_space INTEGER NOT NULL,
                        count_no_space INTEGER NOT NULL,
                        count_bytes INTEGER NOT NULL,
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
                        charcount.count(it["answer"]),
                        charcount.count(it["answer"], charcount.NO_SPACE),
                        charcount.count(it["answer"], charcount.BYTES),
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
                    "INSERT INTO corpus_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
        finally:
            if tmp_fp is not None:
                with contextlib.suppress(OSError):
                    tmp_fp.unlink(missing_ok=True)


def warm_corpus_cache_async(db: v3_db.CareerDB, then=None) -> None:
    """서버 시작 뒤 백그라운드에서 코퍼스 색인 캐시를 미리 데워 첫 진입 지연을 없앤다(L-040).

    then(db) 은 색인을 만든 뒤 같은 자리에서 이어서 부른다(따라 쓸 글의 결도 이 글들에서 나온다).
    """
    lk_path, qm_path = _resolve_corpus_paths(db)
    if not lk_path.is_file():
        return
    sig = _corpus_signature(lk_path, qm_path)

    def _run():
        try:
            _ensure_sqlite_cache(db, lk_path, qm_path, sig)
            if then:
                then(db)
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
        rows = conn.execute(
            "SELECT * FROM corpus_rlhf WHERE item_key NOT LIKE 'DR_%' AND item_key NOT LIKE 'DP_%'"
        ).fetchall()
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


LAST_YEAR_BEFORE_AI = 2022      # 글 쓰는 AI(ChatGPT)는 2022-11-30 에 나왔다
BEFORE_AI = "before_ai"         # 연도 자리에 넣으면 그해까지의 글만


def before_ai(year) -> bool:
    """글 쓰는 AI 가 나오기 전에 합격한 글인가. 연도를 모르면 아니라고 본다."""
    try:
        return 0 < int(year or 0) <= LAST_YEAR_BEFORE_AI
    except (TypeError, ValueError):
        return False


def _year_matcher(year: str):
    if not year:
        return lambda y: True
    if year == BEFORE_AI:
        return before_ai
    try:
        want = int(year)
    except ValueError:
        return lambda y: False
    return lambda y: y == want


def _length_matches(amount, lower, upper):
    return (lower is None or amount >= lower) and (upper is None or amount <= upper)


def _query_corpus_sqlite(
    cache_fp: pathlib.Path,
    reviews: dict,
    role_group: str,
    qtype: str,
    year: str,
    subtitle: str,
    status: str,
    q_low: str,
    sort: str,
    pg: int,
    ps: int,
    search_column: str,
    min_chars,
    max_chars,
) -> dict:
    """SQLite 색인에서 메타 컬럼만 빠르게 스캔해 교차 필터 패싯과 현재 페이지 24건을 300ms 이내에 뽑는다(L-040, L-074)."""
    role_counts = Counter()
    qtype_counts = Counter()
    year_counts = Counter()
    matched_entries = []
    total_corpus = 0

    with contextlib.closing(sqlite3.connect(str(cache_fp), timeout=3.0)) as conn:
        cols = "sort_idx, item_key, role_group, qtypes_json, pass_year, has_subtitle, chars, has_trial, has_reflect"
        cols += ", " + search_column + (", search_blob" if q_low else ", NULL")
        cur = conn.execute("SELECT %s FROM corpus_items ORDER BY sort_idx" % cols)
        in_year = _year_matcher(year)

        for s_idx, ikey, rg, qjs, yr, hsub, chars, htr, href, length, sblob in cur:
            total_corpus += 1
            if q_low and q_low not in sblob:
                continue
            if length is not None and not _length_matches(length, min_chars, max_chars):
                continue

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
            m_yr = in_year(yr)

            if m_qt and m_yr:
                role_counts[rg] += 1
            if m_rg and m_yr:
                for t in qts:
                    qtype_counts[t] += 1
            if m_rg and m_qt and yr > 0:
                year_counts[str(yr)] += 1

            if m_rg and m_qt and m_yr:
                matched_entries.append((s_idx, ikey, yr, chars, htr, href, length))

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
            for _, ikey, _, _, _, _, length in page_entries:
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
                    **({"search_count": length} if length is not None else {}),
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
    *,
    min_chars=None,
    max_chars=None,
    search_count_rule="공백 포함",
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
    filter_length = min_chars is not None or max_chars is not None
    search_column = _COUNT_COLUMNS.get(search_count_rule, "count_with_space") if filter_length else "NULL"

    if not _is_loader_mocked():
        lk_path, qm_path = _resolve_corpus_paths(db)
        if lk_path.is_file():
            sig = _corpus_signature(lk_path, qm_path)
            cache_fp = _ensure_sqlite_cache(db, lk_path, qm_path, sig)
            if cache_fp is not None:
                try:
                    sq = _query_corpus_sqlite(
                        cache_fp, reviews, role_group, qtype, year, subtitle, status, q_low, sort, pg, ps,
                        search_column, min_chars, max_chars,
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
    in_year = _year_matcher(year)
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
        length = charcount.count(x["answer"], search_count_rule) if filter_length else None
        if length is not None and not _length_matches(length, min_chars, max_chars):
            continue

        m_rg = (not role_group) or (x["role_group"] == role_group)
        m_qt = (not qtype) or (qtype in x["qtypes"])
        m_yr = in_year(x["pass_year"])

        if m_qt and m_yr:
            role_counts[x["role_group"]] += 1
        if m_rg and m_yr:
            for t in x["qtypes"]:
                qtype_counts[t] += 1
        if m_rg and m_qt and x["pass_year"]:
            year_counts[str(x["pass_year"])] += 1

        if m_rg and m_qt and m_yr:
            filtered.append((x, rev, length))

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
    for x, rev, length in page_slice:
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
            **({"search_count": length} if length is not None else {}),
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
