"""표준화된 공개 답변을 읽는 로컬 참고 글 카탈로그."""

import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import threading
import unicodedata
from array import array
from collections import Counter, OrderedDict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import charcount
import lexicon
import questions
import reference_choice
import reference_style
import style_corpus

_SOURCES = (("LK", "링커리어"), ("JK", "잡코리아"), ("IC", "인크루트"))
_CORPUS_DIR = Path("모범") / "정리"
_QMETA = Path("분석") / "문항.jsonl"
_PREVIEW_CHARS = 90
_TERM_CACHE_SIZE = 8
_ORDER_CACHE_SIZE = 4
_CATALOG_CACHE_SIZE = 2
_LOCK = threading.Lock()
_HELD = OrderedDict()

_EMPTY_QUESTION = re.compile(r"(?:q|문항|질문)?\s*[\d.():：\-\s]*", re.I)
_QUESTION_NUMBER = re.compile(
    r"^(?:[①-⑳]|\[\s*(?:(?:[Qq]|문항|질문)\s*)?[0-9]{1,2}\s*\]|\(\s*[0-9]{1,2}\s*\)"
    r"|[0-9]{1,2}\s*(?:\.(?![0-9])|\))"
    r"|(?:[Qq]|문항|질문)\s*[0-9]{1,2}(?:\s*(?:\.(?![0-9])|[:：)])|(?=[ \t]*\r?\n)))\s*"
)
_WRAPPED_LENGTH = re.compile(r"(?:\([^()]+\)|\[[^\[\]]+\]|（[^（）]+）|【[^【】]+】)$")
_LENGTH_SEPARATOR = re.compile(
    r"\n\s*|(?<=[.!?。！？])\s+|(?<=주세요)\s+|(?<=주십시오)\s+|(?<=하세요)\s+|(?<=하시오)\s+"
)
_EXPERT_HEADING = re.compile(
    r"(?m)^\s*(?:\[|【)?\s*(?:(?:합격\s*자소서\s*)?전문가\s*(?:총평|평가|리뷰|의견|첨삭)"
    r"|(?:좋은\s*점|아쉬운\s*점)\s*\d+)\s*(?:\]|】)?(?:[ \t]*[:：][^\n]*|[ \t]*$)"
)
_COMPANY_PREFIX = re.compile(r"^(?:\(주\)|㈜|주식회사)\s*")
_COMPANY_SUFFIX = re.compile(r"\s*(?:\(주\)|㈜|주식회사)$")


class _Entry(NamedTuple):
    item_key: str
    application: str
    company: str
    role: str
    role_group: str
    pass_year: int
    question: str
    qtypes: tuple
    chars: int
    source: int
    offset: int
    q_index: int
    company_key: str
    role_key: str
    question_key: str
    same_question_key: str
    revision: str
    layout: int = 0
    no_space: int = 0
    byte_count: int = 0

    def amount(self, rule):
        if rule == charcount.NO_SPACE:
            return self.no_space
        if rule == charcount.BYTES:
            return self.byte_count
        return self.chars


class _Catalog:
    def __init__(self, paths, stamps):
        self.paths = paths
        self.stamps = stamps
        self.entries = []
        self.by_key = {}
        self.terms = OrderedDict()
        self.orders = OrderedDict()
        self.term_lock = threading.Lock()
        self.lock = threading.Lock()


class _CorpusChanged(Exception):
    pass


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _fold(value):
    return " ".join(value.casefold().split())


def _length_guide(text):
    # 공고의 분량 표기와 같은 단위·범위를 쓰되, 글자 수가 있는 안내만 걷어 낸다.
    return bool(questions._AMOUNT.search(text) and questions._is_limit_only(text))


def _same_question_key(value):
    if not isinstance(value, str):
        return ""
    text = _QUESTION_NUMBER.sub("", unicodedata.normalize("NFC", value).strip(), count=1)
    if wrapped := _WRAPPED_LENGTH.search(text):
        if _length_guide(wrapped[0][1:-1]):
            return " ".join(text[:wrapped.start()].split())
    # 괄호 없는 안내는 별도 줄이나 질문이 끝난 뒤의 덧붙임만 읽는다.
    if re.search(r"[0-9]", text):
        for sep in reversed(list(_LENGTH_SEPARATOR.finditer(text))):
            if not _length_guide(text[sep.end():]):
                break
            text = text[:sep.start()]
    return " ".join(text.split())


def same_question(left, right):
    """문항 순번과 끝의 분량 안내를 걷어 낸 질문 본문을 비교한다."""
    key = _same_question_key(left)
    return bool(key and key == _same_question_key(right))


def _question_match(entry, question, same_key):
    if same_key and entry.same_question_key == same_key:
        return 2 if entry.question == question else 1
    return 0


def _number_key(value):
    return str(value).strip() if type(value) in (str, int) else ""


def _files(root):
    root = Path(root).resolve()
    return tuple(root / _CORPUS_DIR / (code + ".jsonl") for code, _ in _SOURCES) + (root / _QMETA,)


def _stat_key(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


_WINDOWS = sys.platform == "win32"


def _windows_change_time(stream):
    # Windows의 st_ctime은 생성 시각이다. 같은 파일에 같은 길이로 다시 쓰고
    # 수정 시각도 복원했을 때를 구분하기 위해 열린 파일의 ChangeTime을 읽는다.
    import ctypes
    import msvcrt

    handle = msvcrt.get_osfhandle(stream.fileno())
    read_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
    read_info.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    read_info.restype = ctypes.c_int
    # FILE_BASIC_INFO = 4개의 LARGE_INTEGER + 속성 및 정렬용 여백
    basic = (ctypes.c_int64 * 5)()
    if read_info(handle, 0, basic, ctypes.sizeof(basic)) and basic[3]:
        return basic[3]
    return None


def _stream_stamp(stream):
    key = _stat_key(os.fstat(stream.fileno()))
    if not _WINDOWS:
        return key
    changed = _windows_change_time(stream)
    if changed is not None:
        return key + (changed,)
    # ChangeTime을 제공하지 않는 파일 시스템에서도 읽던 자리를 바꾸지 않는다.
    offset = stream.tell()
    digest = hashlib.sha256()
    try:
        stream.seek(0)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    finally:
        stream.seek(offset)
    return key + (digest.digest(),)


def _stamp(path):
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode) and path.parent.resolve() == path.parent:
            if not _WINDOWS:
                return _stat_key(info)
            # Windows에서는 경로와 열린 파일에서 얻은 장치·파일 번호가 다를 수 있다.
            # 목록, 색인과 본문 모두 열린 파일을 기준으로 비교한다.
            with path.open("rb") as stream:
                key = _stream_stamp(stream)
                after = path.lstat()
                if (stat.S_ISREG(after.st_mode) and _stat_key(info) == _stat_key(after)
                        and path.parent.resolve() == path.parent):
                    return key
    except (OSError, RuntimeError):
        pass
    return None


def _snapshot(db):
    # 수동 반입 → 기존 글 모음 빌림 → 설치본 순. LK가 없는 수동 반입도 한 벌로 취급한다.
    default = style_corpus._DEFAULT_LK_PATH
    if style_corpus.LK_PATH != default:
        paths = _files(Path(style_corpus.LK_PATH).parents[2])
        return paths, tuple(map(_stamp, paths))
    roots = [db.root, default.parents[2]] if db is not None else [default.parents[2]]
    for root in roots:
        paths = _files(root)
        stamps = tuple(map(_stamp, paths))
        if any(stamps[:3]):
            return paths, stamps
    if db is not None:
        import style_pack

        installed = style_pack.installed_root(db)
        if installed is not None:
            paths = _files(installed)
            stamps = tuple(map(_stamp, paths))
    return paths, stamps


def _decode(raw):
    try:
        row = json.loads(raw)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    return row if isinstance(row, dict) else None


def _rows(path, stamp):
    if stamp is None:
        return
    with path.open("rb") as stream:
        if _stream_stamp(stream) != stamp:
            raise _CorpusChanged
        offset = 0
        for raw in stream:
            row = _decode(raw)
            if row is not None:
                yield offset, row
            offset += len(raw)
        if _stream_stamp(stream) != stamp:
            raise _CorpusChanged


def _question_types(question, rules):
    matches = []
    for name, pattern in rules["compiled"]:
        if name not in matches and pattern.search(question):
            matches.append(name)
            if len(matches) == 2:
                break
    return tuple(matches) or (rules["default"],)


def _year(value):
    value = _number_key(value)
    return int(value) if re.fullmatch(r"[1-9][0-9]{3}", value) else 0


def _answer(row):
    answer = _text(row.get("answer"))
    if "전문가" in answer or "좋은" in answer or "아쉬운" in answer:
        heading = _EXPERT_HEADING.search(answer)
        if heading:
            return answer[:heading.start()].rstrip()
    return answer


def _build(catalog):
    rules = style_corpus._get_qtype_dict()
    aliases = {name: name for name in rules["names"]}
    aliases.update({old: name for old, name in style_corpus._QTYPE_ALIAS.items() if name in aliases})
    qmeta = {}
    for _, row in _rows(catalog.paths[-1], catalog.stamps[-1]):
        doc_id = _number_key(row.get("id"))
        if not doc_id:
            continue
        key = (sys.intern(doc_id), sys.intern(_number_key(row.get("q_no"))))
        raw_types = row.get("q_types")
        types = ()
        if isinstance(raw_types, list):
            types = tuple(dict.fromkeys(aliases[t] for t in raw_types if isinstance(t, str) and t in aliases))
        if types:
            qmeta[key] = types
        else:
            qmeta.pop(key, None)
    seen_docs, seen_answers = set(), set()
    role_groups = {}

    @lru_cache(maxsize=4096)
    def question_types(question):
        return _question_types(question, rules)

    same_key = lru_cache(maxsize=4096)(_same_question_key)

    for source, (path, stamp) in enumerate(zip(catalog.paths[:3], catalog.stamps[:3])):
        for offset, row in _rows(path, stamp):
            confidence, questions = row.get("parse"), row.get("questions")
            if not isinstance(confidence, dict) or confidence.get("confidence") != "높음":
                continue
            if row.get("locked") or not isinstance(questions, list):
                continue
            doc_id = _number_key(row.get("id"))
            dup_key = _number_key(row.get("dup_key"))
            if not doc_id or (dup_key and dup_key in seen_docs):
                continue
            doc_id = sys.intern(doc_id)
            company, role = sys.intern(_text(row.get("company"))), sys.intern(_text(row.get("role")))
            group = _text(row.get("role_group"))
            if not group:
                if role not in role_groups:
                    role_groups[role] = style_corpus.v3_db.classify_job_group(role) or "기타"
                group = role_groups[role]
            group = sys.intern(group)
            company_key = sys.intern("".join(_COMPANY_SUFFIX.sub("", _COMPANY_PREFIX.sub("", company)).casefold().split()))
            role_key = sys.intern(_fold(role))
            year = _year(row.get("pass_year"))
            parent_has_entry = False

            for q_index, q in enumerate(questions):
                if not isinstance(q, dict) or q.get("locked"):
                    continue
                question = _text(q.get("question"))
                if not question or _EMPTY_QUESTION.fullmatch(question):
                    continue
                raw_question = sys.intern(q["question"])
                question_key = sys.intern(_fold(question))
                answer = _answer(q)
                compact = "".join(answer.casefold().split())
                if len(compact) < 12 or not any(char.isalpha() for char in compact):
                    continue
                if compact.rstrip(".?!") == question_key.replace(" ", "").rstrip(".?!"):
                    continue
                if answer.endswith(("?", "？")) and all(
                    line.rstrip().endswith(("?", "？")) and not re.search(r"[.!。]\s", line)
                    for line in answer.splitlines() if line.strip()
                ):
                    continue

                q_no = _number_key(q.get("no")) or str(q_index + 1)
                item_key = f"{doc_id}::{q_no}"
                fingerprint = hashlib.blake2b(compact.encode("utf-8", errors="surrogatepass"), digest_size=16).digest()
                if item_key in catalog.by_key or fingerprint in seen_answers:
                    continue
                qtypes = qmeta.get((doc_id, q_no)) or question_types(question)
                catalog.by_key[item_key] = len(catalog.entries)
                catalog.entries.append(_Entry(
                    item_key, doc_id, company, role, group, year, raw_question, qtypes, charcount.count(answer),
                    source, offset, q_index, company_key, role_key, question_key, sys.intern(same_key(raw_question)),
                    reference_choice.revision({"item_key": item_key, "company": company, "role": role, "pass_year": year,
                                               "question": question, "answer": answer}),
                    reference_style.layout_bits(answer),
                    charcount.count(answer, charcount.NO_SPACE), charcount.count(answer, charcount.BYTES),
                ))
                seen_answers.add(fingerprint)
                parent_has_entry = True

            if parent_has_entry and dup_key:
                seen_docs.add(dup_key)


def _catalog(db):
    with _LOCK:
        for _ in range(2):
            paths, stamps = _snapshot(db)
            current = _HELD.get(paths)
            if current is not None and current.stamps == stamps:
                _HELD.move_to_end(paths)
                return current
            _HELD.pop(paths, None)
            current = _Catalog(paths, stamps)
            try:
                if any(stamps[:3]):
                    _build(current)
            except (OSError, _CorpusChanged):
                continue
            if _snapshot(db) == (paths, stamps):
                return _remember(_HELD, paths, current, _CATALOG_CACHE_SIZE)
    raise _CorpusChanged


def warm(db):
    """유휴 시간에 현재 원천의 메모리 색인을 준비한다. 교체가 계속되면 False를 반환한다."""
    try:
        _catalog(db)
    except (OSError, _CorpusChanged):
        return False
    return True


def _preview(answer):
    # 소제목만 있는 첫 줄에서도 실제 글의 첫 대목을 같이 비교할 수 있게 한다.
    return " ".join(answer[:_PREVIEW_CHARS * 3].split())[:_PREVIEW_CHARS]


def _answers(catalog, positions, *, previews=False, probes=None):
    """읽을 줄을 출처와 파일 위치 순으로 모아 같은 줄은 한 번만 파싱한다."""
    by_source = {}
    for pos in positions:
        entry = catalog.entries[pos]
        by_source.setdefault(entry.source, []).append((entry.offset, entry.q_index, pos))

    answers = {}
    for source, rows in by_source.items():
        with catalog.paths[source].open("rb") as stream:
            stamp = catalog.stamps[source]
            if _stream_stamp(stream) != stamp:
                raise _CorpusChanged
            last_offset = -1
            for offset, q_index, pos in sorted(rows):
                if offset != last_offset:
                    if stream.tell() != offset:
                        stream.seek(offset)
                    raw = stream.readline()
                    last_offset, questions, checked = offset, None, {}
                if probes is not None:
                    needles = probes[pos]
                    if needles not in checked:
                        # JSON 이스케이프 또는 UTF-16/32일 수 있는 줄도 실제 답변에서 확인한다.
                        checked[needles] = (all(needle in raw for needle in needles)
                                            or b"\\u" in raw or b"\0" in raw)
                    if not checked[needles]:
                        continue
                if questions is None:
                    row = _decode(raw)
                    questions = row.get("questions") if row is not None else None
                    if not isinstance(questions, list):
                        raise _CorpusChanged
                if q_index >= len(questions) or not isinstance(questions[q_index], dict):
                    raise _CorpusChanged
                answer = _answer(questions[q_index])
                answers[pos] = (_preview(answer), reference_style.glance(answer)) if previews else answer
            if _stream_stamp(stream) != stamp:
                raise _CorpusChanged
    return answers


def _ratings(db, catalog, item_key=None):
    # 기존 연결 헬퍼는 journal_mode를 설정하므로 읽기 전용 연결에서 필요한 칸만 읽는다.
    path = getattr(db, "db_path", None)
    if path is None:
        return {}
    sql = "SELECT item_key, rating FROM corpus_rlhf WHERE rating <> ''"
    args = ()
    if item_key is not None:
        sql += " AND item_key = ?"
        args = (item_key,)
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2)) as conn:
            # 판을 기록하기 전의 평가와 메모는 그대로 보존한다.
            if not any(col[1] == "meta_json" for col in conn.execute("PRAGMA table_info(corpus_rlhf)")):
                return dict(conn.execute(sql, args))
            sql = sql.replace("item_key, rating", "item_key, rating, meta_json")
            ratings = {}
            for key, rating, raw in conn.execute(sql, args):
                pos = catalog.by_key.get(key)
                if pos is None:
                    continue
                meta = _decode(raw) if raw else {}
                revision = (meta or {}).get("reference_revision")
                if not revision or catalog.entries[pos].revision == revision:
                    ratings[key] = rating
            return ratings
    except sqlite3.Error:
        return {}


def _remember(cache, key, value, limit):
    cache[key] = value
    if len(cache) > limit:
        cache.popitem(last=False)
    return value


_HANGUL_WORD = re.compile(r"[가-힣]+")
_HORIZONTAL_SPACE = r"[ \t\u00a0\u3000]"
_SHARED_PARTICLES = (
    "에서부터", "에게서", "에서는", "에서도", "에게는", "한테서", "까지는", "부터는",
    "에서", "에게", "한테", "까지", "부터", "에는", "에도", "에", "의",
)
_STEM_PARTICLES = tuple(sorted(set(_SHARED_PARTICLES) | {
    "은", "는", "이", "가", "을", "를", "으로",
}, key=lambda suffix: (-len(suffix), suffix)))
_WORD_MATCH, _BODY_RELAXED, _FIELD_RELAXED, _BODY_PHRASE, _FIELD_PHRASE = range(1, 6)


def _particles(word):
    final = (ord(word[-1]) - ord("가")) % 28
    case = ("은", "이", "을", "과") if final else ("는", "가", "를", "와")
    direction = "으로" if final and final != 8 else "로"
    return (*_SHARED_PARTICLES, *case, direction + "는", direction + "도", direction, "도", "만")


def _stem(word):
    for suffix in _STEM_PARTICLES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 2:
            base = word[:-len(suffix)]
            if suffix in _particles(base):
                return base
    return word


def _spellings(word):
    forms = [word]
    if 4 <= len(word) <= 12:
        gap = _HORIZONTAL_SPACE + "+"
        for first in range(2, len(word) - 1):
            forms.append(word[:first] + gap + word[first:])
            for second in range(first + 2, len(word) - 1):
                forms.append(word[:first] + gap + word[first:second] + gap + word[second:])
    if len(forms) == 1:
        return word
    return word[0] + "(?:" + "|".join(form[1:] for form in forms) + ")"


def _particle_pattern(word):
    return "(?:" + "|".join(_particles(word)) + ")"


def _bounded(pattern):
    # 첫 한글 음절을 먼저 찾고, 그 음절 바로 앞이 낱말 안인지 검사한다.
    return re.compile(pattern[0] + r"(?<!\w\w)" + pattern[1:] + r"(?!\w)")


def _search_terms(terms):
    words = tuple(dict.fromkeys(terms))
    korean = {word: _stem(word) for word in words if _HANGUL_WORD.fullmatch(word)}
    stems = {word: korean.get(word, word) for word in words}
    spellings = {word: _spellings(stem) for word, stem in korean.items() if len(stem) >= 2}
    word_patterns = {
        word: _bounded(spellings[word] + _particle_pattern(stem) + "?")
        for word, stem in korean.items() if stem != word or 4 <= len(stem) <= 12
    }
    relaxed_phrase = None
    # 한 글자짜리 조각이나 서로 다른 줄은 이어 붙이지 않는다.
    if 2 <= len(terms) <= 6 and all(word in spellings and len(stems[word]) <= 12 for word in terms):
        parts = [
            spellings[word] + "(?:" + _particle_pattern(stems[word]) + "(?=" + _HORIZONTAL_SPACE + "))?"
            for word in terms[:-1]
        ]
        last = terms[-1]
        parts.append(spellings[last] + _particle_pattern(stems[last]) + "?")
        relaxed_phrase = _bounded((_HORIZONTAL_SPACE + "*").join(parts))
    return stems, word_patterns, relaxed_phrase


def _term_positions(catalog, terms):
    if not terms:
        return None
    if terms in catalog.terms:
        catalog.terms.move_to_end(terms)
        return catalog.terms[terms]

    matched = bytearray(len(catalog.entries))
    stems, word_patterns, relaxed_phrase = _search_terms(terms)
    phrase = " ".join(terms)
    spaced_phrase = re.compile((_HORIZONTAL_SPACE + "+").join(map(re.escape, terms))) if len(terms) > 1 else None
    if len(terms) == 1:
        relaxed_phrase = word_patterns.get(terms[0])

    def has_phrase(text):
        return phrase in text or (spaced_phrase is not None and spaced_phrase.search(text) is not None)

    def has_word(text, word):
        pattern = word_patterns.get(word)
        return word in text or (pattern is not None and pattern.search(text) is not None)

    @lru_cache(maxsize=64)
    def probes_for(words):
        # 조사가 빠져도 실제 일치에 필요한 한글 음절만 원본 줄에서 미리 거른다.
        return tuple(dict.fromkeys(char.encode("utf-8") for word in words for char in stems[word]
                                   if "가" <= char <= "힣"))

    search_words = tuple(stems)

    def match_batch():
        probes = {pos: probes_for(missing or search_words) for pos, missing in pending.items()}
        for pos, answer in _answers(catalog, pending, probes=probes).items():
            text = answer.casefold()
            if has_phrase(text):
                matched[pos] = _BODY_PHRASE
            elif matched[pos] < _FIELD_RELAXED and relaxed_phrase is not None and relaxed_phrase.search(text):
                matched[pos] = _BODY_RELAXED
            elif not matched[pos] and all(has_word(text, word) for word in pending[pos]):
                matched[pos] = _WORD_MATCH
        pending.clear()

    # 전체 구절은 같은 칸에서만, 낱말은 예전처럼 여러 칸과 본문에 걸쳐 찾는다.
    pending = {}
    for pos, item in enumerate(catalog.entries):
        fields = (item.company.casefold(), item.role.casefold(), item.question.casefold())
        if any(has_phrase(field) for field in fields):
            matched[pos] = _FIELD_PHRASE
            continue
        if relaxed_phrase is not None and any(relaxed_phrase.search(field) for field in fields):
            matched[pos] = _FIELD_RELAXED
            missing = ()
        else:
            label = "\n".join((*fields, item.role_group.casefold(), " ".join(item.qtypes).casefold()))
            missing = tuple(word for word in stems if not has_word(label, word))
            if not missing:
                matched[pos] = _WORD_MATCH
        pending[pos] = missing
        if len(pending) == 256:
            match_batch()
    if pending:
        match_batch()

    return _remember(catalog.terms, terms, matched, _TERM_CACHE_SIZE)


def _year_matches(pass_year, year):
    if year == "all":
        return True
    if year == "before_2024":
        return 0 < pass_year <= 2023
    if year == "before_ai":
        return style_corpus.before_ai(pass_year)
    return year != 0 and pass_year == year


def _relevance(item, question, role, qtypes, groups):
    question_score = 5 * len(qtypes.intersection(item.qtypes)) if qtypes else 0
    # 사용자가 짧게 입력한 문항은 그대로 찾되, 긴 문항 속의 짧은 제목만으로
    # 서로 같은 질문이라고 보지 않는다. 이때는 공통 문항 유형 점수만 남긴다.
    if question and (question in item.question_key or (
            len(item.question_key) * 2 >= len(question) and item.question_key in question)):
        question_score += 8
    role_score = 0
    if role:
        if item.role_key and (role in item.role_key or item.role_key in role):
            role_score = 7
        elif item.role_group.casefold() in groups:
            role_score = 4
    return question_score, role_score


def company_identity(name: str) -> tuple:
    """사전의 회사명·기업집단·업종·규모. 사전에 없는 이름은 이름만 비교한다."""
    try:
        company = lexicon.company(name) or {}
    except (lexicon.LexiconError, OSError):
        company = {}
    return (company.get("name") or name, company.get("group"), company.get("industry"), company.get("size"))


def _company_relevance(item, company_key, identity):
    if not company_key:
        return 0, []
    name, group, industry, _ = identity
    other, other_group, other_industry, _ = company_identity(item.company)
    exact = company_key == lexicon.company_key(item.company) or lexicon.company_key(name) == lexicon.company_key(other)
    same_group = bool(group and group == other_group)
    same_industry = bool(industry and industry == other_industry)
    reasons = [label for matched, label in ((exact, "같은 회사"), (same_group, "같은 그룹 계열"),
                                            (same_industry, "동일 업종")) if matched]
    return (14 if exact else 8 * same_group + 4 * same_industry), reasons


def _question_role_context(question, role):
    qtypes = set(style_corpus.classify_qtypes(question)) - {"기타"} if question else set()
    groups = {role, _fold(style_corpus.v3_db.classify_job_group(role))} - {"", "기타"}
    return qtypes, groups


def _recommended(ranked, entries, ratings, question, role, qtypes, groups):
    """검색 일치, 문항·직무 점수, 연도, 평이 같을 때 첫 세 자리를 분산한다."""
    selected, applications, companies = [], set(), set()
    index = 0
    for _ in range(min(3, len(ranked))):
        while ranked[index][-1] in selected:
            index += 1
        tier, match, priority, year, pos = ranked[index]
        item = entries[pos]
        if item.application in applications or item.company_key in companies:
            relevance = _relevance(item, question, role, qtypes, groups)
            rating = ratings.get(item.item_key)
            for alternative in range(index + 1, len(ranked)):
                other_tier, other_match, other_priority, other_year, other_pos = ranked[alternative]
                if (other_tier, other_match, other_priority, other_year) != (tier, match, priority, year):
                    break
                other = entries[other_pos]
                if (other.application in applications or ratings.get(other.item_key) != rating
                        or _relevance(other, question, role, qtypes, groups) != relevance):
                    continue
                if item.application in applications or other.company_key not in companies:
                    pos, item = other_pos, other
                if item.company_key not in companies:
                    break
        selected.append(pos)
        applications.add(item.application)
        if item.company_key:
            companies.add(item.company_key)
    return selected


def _varied_openings(catalog, ranked, selected, ratings, question, role, qtypes, groups):
    """같은 조건의 글끼리 도입과 문단이 다른 예를 먼저 보여 준다. 원문은 보관하지 않는다."""
    if len(selected) < 2:
        return selected
    entries = catalog.entries
    # 가장 가까운 후보만 대조한다. 본문 전체 검색이나 다음 쪽을 열 때의 순서 변경을 피한다.
    first = list(ranked[:18])
    positions = {row[-1] for row in first}
    if not positions.issuperset(selected):
        return selected

    def group(row):
        tier, match, priority, year, pos = row
        item = entries[pos]
        return (tier, match, priority, year, ratings.get(item.item_key),
                _relevance(item, question, role, qtypes, groups))

    buckets = {row[-1]: group(row) for row in first}
    if len(set(buckets.values())) == len(first):
        return selected
    compare = [pos for pos in buckets if entries[pos].chars <= 6000]
    cues = {pos: reference_style.structure_clues(answer)
            for pos, answer in _answers(catalog, compare).items()}
    chosen, companies, applications, leads, blocks = [], set(), set(), set(), set()

    def score(pos):
        item = entries[pos]
        lead, paragraphs = cues.get(pos, ("", 0))
        return (item.application not in applications,
                not item.company_key or item.company_key not in companies,
                bool(lead and lead not in leads), bool(lead),
                bool(paragraphs and paragraphs not in blocks))

    for seed in selected:
        pool = [pos for pos in buckets if pos not in chosen and buckets[pos] == buckets[seed]]
        best = max(pool, key=score)
        item = entries[best]
        chosen.append(best)
        companies.add(item.company_key)
        applications.add(item.application)
        lead, count = cues.get(best, ("", 0))
        leads.add(lead)
        blocks.add(count)
    return chosen


def _rank(catalog, raw_question, role, terms, year, liked, ratings, layout="", char_limit=0, count_rule="", company: str = "",
          *, min_chars=None, max_chars=None, search_count_rule="공백 포함"):
    mask = reference_style.LAYOUTS[layout] if layout else 0
    company_key = lexicon.company_key(company)
    identity = company_identity(company) if company_key else ()
    filter_length = min_chars is not None or max_chars is not None
    bounds = (min_chars, max_chars, search_count_rule) if filter_length else ()
    order_key = (raw_question, role, terms, year, liked, layout, char_limit, count_rule, company_key, identity,
                 bounds, tuple(sorted(ratings.items())))
    with catalog.lock:
        if order_key in catalog.orders:
            catalog.orders.move_to_end(order_key)
            return catalog.orders[order_key]

    found = None
    if terms:
        with catalog.term_lock:
            found = _term_positions(catalog, terms)
    with catalog.lock:
        if order_key in catalog.orders:
            catalog.orders.move_to_end(order_key)
            return catalog.orders[order_key]
        question = _fold(raw_question)
        same_key = _same_question_key(raw_question)
        qtypes, groups = _question_role_context(question, role)
        company_scores = {}
        rating_scores = {"like": 5, "dislike": -5, "skip": -3}
        ranked = []
        for pos, item in enumerate(catalog.entries):
            if mask and not item.layout & mask:
                continue
            if (found is not None and not found[pos]) or not _year_matches(item.pass_year, year):
                continue
            rating = ratings.get(item.item_key)
            if liked and rating != "like":
                continue
            if filter_length:
                amount = item.amount(search_count_rule)
                if (min_chars is not None and amount < min_chars) or (max_chars is not None and amount > max_chars):
                    continue
            qscore, rscore = _relevance(item, question, role, qtypes, groups)
            if item.company not in company_scores:
                company_scores[item.company] = _company_relevance(item, company_key, identity)[0]
            score = rating_scores.get(rating, 0) + qscore + rscore + company_scores[item.company]
            # 직무·문항·선호를 합한 점수가 같을 때만 분량을 비교한다. 비슷한 길이끼리는
            # 한 묶음으로 두어 여러 기업의 글이 섞인다. 긴 글도 검색·선택 가능하다.
            band = 0
            if char_limit:
                delta = abs(item.amount(count_rule) - char_limit)
                band = min(9, delta * 10 // char_limit)
            # 명시 조건을 통과한 원문 일치와 질문 본문 일치를 각각 앞세운다.
            tier = -_question_match(item, raw_question, same_key)
            ranked.append((tier, -found[pos] if found is not None else 0, -score * 10 + band, -item.pass_year, pos))
        ranked.sort()

        selected = _recommended(ranked, catalog.entries, ratings, question, role, qtypes, groups)
        if char_limit and (question or role):
            selected = _varied_openings(catalog, ranked, selected, ratings, question, role, qtypes, groups)
        selected_set = set(selected)
        company_counts = Counter()
        for index, (tier, match, priority, _, pos) in enumerate(ranked):
            company = (tier, match, catalog.entries[pos].company_key)
            ranked[index] = (tier, match, priority + 40 * company_counts[company], index, pos)
            company_counts[company] += 1
        ranked.sort()
        order = array("I", selected)
        order.extend(row[-1] for row in ranked if row[-1] not in selected_set)
        return _remember(catalog.orders, order_key, order, _ORDER_CACHE_SIZE)


def _item(entry, preview, rating):
    return {
        "item_key": entry.item_key, "company": entry.company, "role": entry.role, "role_group": entry.role_group,
        "pass_year": entry.pass_year, "question": entry.question.strip(), "qtypes": list(entry.qtypes),
        "preview": preview, "chars": entry.chars,
        "source": _SOURCES[entry.source][1], "rating": rating,
    }


def list_items(db, *, question="", role="", term="", year="before_2024", liked=False, page=1, size=6, layout="",
               char_limit=0, count_rule="", company: str = "",
               min_chars=None, max_chars=None, search_count_rule="공백 포함"):
    """문항의 분량은 정렬에, 사용자가 입력한 글자 수 범위는 결과에 반영한다."""
    page, size = max(1, int(page)), max(1, int(size))
    raw_question = question if isinstance(question, str) and question.strip() else ""
    question, role = _fold(raw_question), _fold(_text(role))
    same_key = _same_question_key(raw_question)
    terms = tuple(_fold(_text(term)).split())
    year = str(year).strip()
    if year not in ("all", "before_2024", "before_ai"):
        year = _year(year)
    start, end = (page - 1) * size, page * size
    for _ in range(2):
        try:
            catalog = _catalog(db)
            ratings = _ratings(db, catalog)
            order = _rank(catalog, raw_question, role, terms, year, liked, ratings, layout, char_limit, count_rule,
                          company=company, min_chars=min_chars, max_chars=max_chars, search_count_rule=search_count_rule)
            positions = order[start:end]
            previews = _answers(catalog, positions, previews=True)
            if _snapshot(db) != (catalog.paths, catalog.stamps):
                continue
        except (OSError, _CorpusChanged):
            continue
        items = [
            dict(_item(catalog.entries[pos], previews[pos][0], ratings.get(catalog.entries[pos].item_key, "")),
                 glance=previews[pos][1], choice=catalog.entries[pos].item_key + "@" + catalog.entries[pos].revision)
            for pos in positions
        ]
        qtypes, groups = _question_role_context(question, role)
        company_key = lexicon.company_key(company)
        identity = company_identity(company) if company_key else ()
        for item, pos in zip(items, positions):
            entry = catalog.entries[pos]
            _, reasons = _company_relevance(entry, company_key, identity)
            qscore, rscore = _relevance(entry, question, role, qtypes, groups)
            if rscore:
                reasons.append("직무 일치")
            if _question_match(entry, raw_question, same_key):
                reasons.append("같은 질문")
            elif qscore:
                reasons.append("문항 일치")
            item["match_reasons"] = reasons
            if char_limit:
                item["counted"] = entry.amount(count_rule)
            if min_chars is not None or max_chars is not None:
                item["search_count"] = entry.amount(search_count_rule)
        return {"items": items, "total": len(order), "page": page, "size": size, "has_more": end < len(order)}
    return {"items": [], "total": 0, "page": page, "size": size, "has_more": False}


def describe_choices(db, items, *, question=""):
    """현재 목록과 같은 판의 구조를 읽고, 추천 순서에 쓸 문항 일치 정도를 계산한다."""
    try:
        catalog = _catalog(db)
        positions = []
        for item in items:
            pos = catalog.by_key.get(item["item_key"])
            if pos is not None and item["choice"] == item["item_key"] + "@" + catalog.entries[pos].revision:
                positions.append(pos)
        answers = _answers(catalog, positions)
        if _snapshot(db) == (catalog.paths, catalog.stamps):
            same_key = _same_question_key(question)
            return {catalog.entries[pos].item_key: dict(
                reference_style.describe(answer), question_match=_question_match(catalog.entries[pos], question, same_key)
            ) for pos, answer in answers.items()}
    except (OSError, _CorpusChanged):
        pass
    return {}


def get_item(db, item_key):
    """색인에 있는 공개 답변만 원본의 줄 위치에서 읽는다."""
    for _ in range(2):
        try:
            catalog = _catalog(db)
            pos = catalog.by_key.get(item_key)
            if pos is None:
                if _snapshot(db) != (catalog.paths, catalog.stamps):
                    continue
                break
            entry = catalog.entries[pos]
            answer = _answers(catalog, (pos,))[pos]
            rating = _ratings(db, catalog, item_key).get(item_key, "")
            if _snapshot(db) != (catalog.paths, catalog.stamps):
                continue
        except (OSError, _CorpusChanged):
            continue
        item = _item(entry, _preview(answer), rating)
        item["answer"] = answer
        return item
    raise KeyError("합격 자소서 항목을 찾을 수 없습니다.")
