"""AI 이전 합격 글의 눈금 모음. 글 모음이 있는 컴퓨터에서 한 번 세어 그 컴퓨터의 캐시에만 둔다.

글 쓰는 AI 가 퍼지기 전(합격 연도 2015~2022)의 모범 글에서 말투의 수가 어떻게 퍼져 있는지만 남긴다(prose_gauge). 문장도, 글마다의 모양도 남기지 않는다.
"""
import gzip
import json
import re
import threading
import zlib

import prose_gauge
import style_corpus

BANK_VERSION = "prose_bank_5"  # ‘함께’, ‘직접’을 반복 표현에서 제외한 기준으로 다시 집계한다.
CACHE_FILENAME = "prose_bank.json.gz"
FIRST_YEAR = 2015  # 끝나는 해는 style_corpus.LAST_YEAR_BEFORE_AI

_MIN_CHARS, _MAX_CHARS = 250, 2100
_LOCK = threading.Lock()
_HELD = {}  # 캐시 파일 자리 -> (서명, 눈금)


def _wanted(year) -> bool:
    return style_corpus.before_ai(year) and int(year) >= FIRST_YEAR


def _rows(path):
    """한 줄에 하나인 자료. 깨진 줄(쓰다 만 줄)은 건너뛴다."""
    if not path.is_file():
        return
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            try:
                row = json.loads(line) if line.strip() else None
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def _essays(lk_path, qmeta_path):
    qtypes = {(row.get("id"), row.get("q_no")): row.get("q_types") or [] for row in _rows(qmeta_path)}
    seen = set()
    for essay in _rows(lk_path):
        if (essay.get("parse") or {}).get("confidence") != "높음":  # 물음과 답이 잘못 나뉜 글이 섞여 있다
            continue
        key = essay.get("dup_key") or essay.get("id")
        if key in seen or not essay.get("model") or not _wanted(essay.get("pass_year")):
            continue
        seen.add(key)
        for q in essay.get("questions") or []:
            answer = (q.get("answer") or "").strip()
            if q.get("locked") or not _MIN_CHARS <= len(answer) <= _MAX_CHARS:
                continue
            names = qtypes.get((essay.get("id"), q.get("no"))) or style_corpus.classify_qtypes(q.get("question") or "", 2)
            yield [style_corpus.normalize_qtype(n) for n in names][:2], answer


def build(lk_path, qmeta_path) -> dict:
    return prose_gauge.scale_from([(qtypes, prose_gauge.measure(answer)) for qtypes, answer in _essays(lk_path, qmeta_path)])


def _read(path, sig):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            data = json.load(f)
        return data["scale"] if data.get("sig") == sig else None
    except (OSError, ValueError, KeyError, EOFError, TypeError, zlib.error):
        return None


def load(db):
    """이 컴퓨터의 눈금(처음 한 번은 만드느라 몇 초에서 십여 초 걸린다). 글 모음이 없으면 None."""
    lk_path, qmeta_path = style_corpus._resolve_corpus_paths(db)
    if db is None or not lk_path.is_file():
        return None
    sig = "%s|%s" % (BANK_VERSION, style_corpus._corpus_signature(lk_path, qmeta_path))
    home = style_corpus.borrowed_home(db, lk_path)
    path = (home / "career_db" / "cache" if home else db.cache_dir) / CACHE_FILENAME
    held = _HELD.get(str(path))
    if held and held[0] == sig:
        return held[1]
    with _LOCK:
        held = _HELD.get(str(path))
        if held and held[0] == sig:
            return held[1]
        scale = _read(path, sig)
        if scale is None and home:  # 연습 폴더가 실제 글 모음을 빌려 볼 때는 만들지 않는다
            return None
        if scale is None:
            scale = build(lk_path, qmeta_path)
            _write(path, {"sig": sig, "scale": scale})
        _HELD[str(path)] = (sig, scale)
        return scale


def _write(path, data) -> None:
    tmp = path.with_name(path.name + ".%d.tmp" % threading.get_ident())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=5) as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        tmp.replace(path)
    except OSError:  # 캐시를 못 남겨도 쓰는 일은 된다. 다음에 다시 만든다
        tmp.unlink(missing_ok=True)


def warm(db) -> None:
    """서버를 켠 뒤 미리 만들어 첫 견주기가 기다리지 않게 한다."""
    try:
        load(db)
    except (OSError, ValueError, KeyError, re.error):
        pass
