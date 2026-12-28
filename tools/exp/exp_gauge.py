#!/usr/bin/env python3
"""재기: 내 글을 합격 글과 같은 자로 잰다(경험 도구 tools/exp/exp.py 와 글 쓰는 프로그램의 서버가 함께 쓴다).

문장 나누기, 끝맺음, 문장 첫머리의 잇는 말, '저는'으로 시작, 숫자가 든 문장, 문체 패턴은 계측기(tools/analyze/measure.py)의
함수를 그대로 불러 쓴다. 합격 글을 잴 때와 같은 함수이고, 규칙은 방법/사전/ 에 있다. 계측기는 고치지 않는다.
여기서 더하는 것은 셋이다.
  글자 수      공백 포함, 공백 제외, 바이트. 줄바꿈은 한 글자로 센다
  숫자 견주기   글에 나온 숫자 가운데 기록(숫자와 근거)에 없는 것을 찾는다
  합격 글의 숫자  분석/통계.json 에서 문항 유형과 전체의 숫자를 계산 없이 옮긴다
쓸 때의 안내(조립 틀의 칸마다 보여 줄 패턴 카드)는 카드 도구(tools/analyze/cards.py)가 고른 것을 그대로 옮긴다. 고르는 규칙은
방법/양식/패턴카드.json 의 slot_guides 에 있다.

숫자를 견주는 법:
  - 글에서 숫자(1,200 · 3.5 · 20)를 찾고, 바로 붙은 말(명, 초, %)을 단위로 본다. 숫자와 한 칸 띈 말도 단위일 수 있다(20 %).
  - 쉼표와 소수점 뒤의 0 은 값에 넣지 않는다(1,200 = 1200, 20.0 = 20).
  - 퍼센트는 겉모습이 달라도 같은 단위다: %, ％, 퍼센트, 프로.
  - 단위 뒤에 붙은 조사와 서술어의 끝은 뗀다(3명이 → 3명, 8초로 → 8초, 11통이었습니다 → 11통).
  - 값이 같고, 기록의 숫자에 단위가 없거나 단위가 같으면(또는 글의 단위가 기록의 단위로 시작하면) 같은 숫자다.
  - 판 번호가 분명하면 도구 이름과 판의 표기가 같을 때만 기록과 견준다. 판 번호는 성과 숫자의 근거가 아니다.
    이름이나 버전 표시만으로 판 번호인지 가르기 어려운 경우에는 일반 소수의 비교 규칙을 따른다.
  - 줄 앞의 번호(1. 2. ①)와, 영어 글자에 붙은 숫자(v0.7, GPT-4, P01)는 숫자로 치지 않는다.
  - '세 명', '절반'처럼 한글로 쓴 수는 찾지 못한다. 낱말을 가르는 도구(형태소 분석기)를 쓰지 않아서, '킬로'처럼
    조사와 같은 글자로 끝나는 단위는 끝 글자가 떨어져 보일 수 있다(견주는 데는 지장이 없다).

파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import collections
import decimal
import pathlib
import re
import sys

TOOLS = pathlib.Path(__file__).resolve().parents[1]

# 계측기(tools/analyze/measure.py)가 통계에 쓰는 묶음 이름과 칸 이름. 달라지면 시험이 알린다
ALL = "전체"
SET_TYPES = "문항 유형"
END_SLOTS = ("first", "last")      # 합격 글의 끝맺는 말을 싣는 자리(첫 문장, 마지막 문장)
END_KIND = "end2"                  # 끝 두 어절

_MEASURE = None
_CARDS = None


def _tool_paths():
    for p in (str(TOOLS), str(TOOLS / "analyze")):
        if p not in sys.path:
            sys.path.insert(0, p)


def measure_module():
    """계측기를 처음 쓸 때 불러온다(사전을 읽느라 조금 걸린다)."""
    global _MEASURE
    if _MEASURE is None:
        _tool_paths()
        import measure
        _MEASURE = measure
    return _MEASURE


def cards_module():
    """카드 도구(tools/analyze/cards.py)를 처음 쓸 때 불러온다."""
    global _CARDS
    if _CARDS is None:
        _tool_paths()
        import cards
        _CARDS = cards
    return _CARDS


# ---------------------------------------------------------------- 글자 수

def clean(text) -> str:
    """세기 전에 줄바꿈을 한 가지로 맞춘다(윈도우와 옛 맥의 줄바꿈을 줄바꿈 글자 하나로)."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def without_space(text) -> str:
    return "".join(clean(text).split())


def char_counts(text) -> dict:
    """글자 수 세 가지와 덧붙임. 줄바꿈은 한 글자다.

    bytes 는 UTF-8 로 센 것(한글 3바이트), bytes2 는 한글을 2바이트로 센 것(영어·숫자·빈칸·줄바꿈은 1바이트)이다.
    지원서 화면마다 세는 법이 달라서 둘 다 준다. newlines 는 줄바꿈의 수다(줄바꿈을 2자로 세는 화면에서는 이만큼 더한다).
    """
    t = clean(text)
    return {"with_space": len(t), "no_space": len("".join(t.split())),
            "bytes": len(t.encode("utf-8", "replace")), "bytes2": sum(1 if ord(c) < 128 else 2 for c in t),
            "newlines": t.count("\n")}


def used_count(text, by_bytes=False, no_space=False) -> int:
    """제한과 견줄 글자 수. by_bytes 면 바이트(UTF-8), no_space 면 빈칸과 줄바꿈을 빼고 센다."""
    t = without_space(text) if no_space else clean(text)
    return len(t.encode("utf-8", "replace")) if by_bytes else len(t)


# ---------------------------------------------------------------- 숫자 견주기

NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
UNIT_RE = re.compile(r"[%％‰℃°]|[A-Za-z가-힣]+")
LINE_NO_RE = re.compile(r"^\s*(?:[-•·*▶■□◆○●※]\s*)?(?:\(?\d{1,2}[.)](?=\s|$)|[①-⑳])")     # 줄 앞의 번호
PERCENT = "%"
PERCENT_WORDS = ("퍼센트", "percent", "프로", "％", "%")
POINT_WORDS = ("p", "포인트")
LOOSE_PERCENT = "프로"              # '프로젝트', '프로그램'의 앞머리이기도 하다. 뒤에 조사만 올 때만 퍼센트로 본다
# 단위 뒤에 붙는 조사. 긴 것부터 견준다. 낱말을 가르는 도구가 없어서 흔한 것만 둔다
JOSA = ("에서는", "으로는", "이라는", "에서만", "에서도", "까지만", "까지는", "부터는", "마다만", "마다", "밖에", "이서", "짜리", "에서", "으로", "이나", "까지", "부터", "보다", "이며", "이고", "이라", "에는", "에도",
        "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "나", "씩", "뿐")
# 단위 뒤에 붙은 서술어의 끝(11통이었습니다 → 11통). 떼지 않으면 기록의 '11통이었습니다'와 글의 '11통'이 다른 숫자로 보인다
_PREDICATE_RE = re.compile(r"(?:(?:이었|였)(?:습니다|다|어요|던|는데|고|으며|지만)|입니다|이다|이에요|예요|이던|인데|이지만|이라고|이라서)$")

# 영어 이름 뒤의 소수는 판 번호일 수 있다. 명확한 이름 또는 판을 나타내는
# 말이 있는 경우에만 일반 수치와 구분하며, Accuracy 같은 기록은 소수로 견준다.
_VERSION_NAME_RE = re.compile(r"([A-Za-z][A-Za-z0-9_.+-]*)[ \t]+$")
_VERSION_WORD = r"(?:version|ver\.?|버전)"
_KNOWN_VERSION_NAME_RE = re.compile(
    r"(?<![A-Za-z0-9_.+-])(Stable[ \t]+Diffusion|Python)(?:[ \t]+" + _VERSION_WORD + r")?[ \t]+$", re.I
)
_MARKED_VERSION_NAME_RE = re.compile(
    r"(?<![\w.+-])(?:([A-Za-z][A-Za-z0-9_.+-]*)[ \t]+)?" + _VERSION_WORD + r"[ \t]+$", re.I
)
_VERSION_MARKERS = {"모델", "버전", "판", "model", "version"}
_VERSION_FOLLOWING_WORDS = _VERSION_MARKERS | {
    "환경", "도구", "라이브러리", "프레임워크", "사용", "활용", "적용", "기반", "실행", "설치", "지원",
}

Number = collections.namedtuple("Number", "value unit spaced shown version is_version", defaults=("", False))
# value 는 값(Decimal), unit 은 바로 붙은 단위, spaced 는 한 칸 띄고 온 말(단위일 수도 있다), shown 은 화면에 보일 글자
# version 은 판 번호 후보의 이름과 표기, is_version 은 그 문맥에서 실제 판 번호로 볼 근거가 있는지 여부다.


def strip_josa(word: str) -> str:
    for j in JOSA:
        if len(word) > len(j) and word.endswith(j):
            return word[:-len(j)]
    return word


def unit_of(word: str) -> str:
    """숫자 뒤의 말에서 단위를 뽑는다. 퍼센트의 여러 꼴은 %로 모으고, 그 밖에는 조사와 서술어의 끝만 뗀다."""
    if not word or (word in JOSA and word != "도"):  # '0을'에는 단위가 없다. '20도'의 도는 단위다
        return ""
    low = word.lower()
    for w in PERCENT_WORDS:
        if low.startswith(w):
            rest = low[len(w):]
            if w == LOOSE_PERCENT and rest and strip_josa("x" + rest) != "x":
                continue
            return PERCENT + ("p" if rest.startswith(POINT_WORDS) else "")
    bare = _PREDICATE_RE.sub("", word)
    return bare if bare != word else strip_josa(word)


def find_numbers(text) -> list:
    """글에 나온 숫자를 차례대로 찾는다. [Number]"""
    out = []
    for line in clean(text).split("\n"):
        skip = LINE_NO_RE.match(line)
        start = skip.end() if skip else 0
        for m in NUMBER_RE.finditer(line, start):
            a, b = m.start(), m.end()
            before = line[a - 1] if a else ""
            if before.isascii() and (before.isalpha() or before == "_"):
                continue                       # v0, P01, E1 같은 이름의 한 부분
            if before in "-." and a >= 2 and line[a - 2].isascii() and line[a - 2].isalpha():
                continue                       # GPT-4, H.264
            if before.isdigit() or (before in ".," and a >= 2 and line[a - 2].isdigit()):
                continue                       # 긴 숫자의 뒷부분
            try:
                value = decimal.Decimal(m.group(0).replace(",", ""))
            except decimal.InvalidOperation:
                continue
            um = UNIT_RE.match(line, b)
            unit = unit_of(um.group(0)) if um else ""
            spaced = ""
            if not um and line[b:b + 1] in (" ", "\u00a0"):
                sm = UNIT_RE.match(line, b + 1)
                spaced = unit_of(sm.group(0)) if sm else ""
            version = ""
            is_version = False
            spelling = m.group(0)
            if "." in spelling:
                prefix = line[:a]
                named_tool = _KNOWN_VERSION_NAME_RE.search(prefix)
                marked_name = _MARKED_VERSION_NAME_RE.search(prefix)
                name = named_tool or marked_name or _VERSION_NAME_RE.search(prefix)
                following = (unit or spaced).lower()
                if (name or following in {"버전", "version"}) and (
                    not um or um.group(0) in JOSA or unit.lower() in _VERSION_MARKERS
                ) and (not spaced or spaced.lower() in _VERSION_FOLLOWING_WORDS):
                    # 이름을 적지 않은 '버전 3.10'도, 이름을 적은 판 번호와는 구분한다.
                    # 판 번호는 소수점 뒤의 0도 이름의 일부다(3.10과 3.1은 서로 다른 판).
                    version_name = (name.group(1) or "") if name else ""
                    version = " ".join(version_name.lower().split()) + " " + spelling
                    is_version = bool(named_tool or marked_name or following in _VERSION_MARKERS)
            shown = m.group(0) if version else m.group(0) + (unit or (PERCENT if spaced.startswith(PERCENT) else ""))
            out.append(Number(value, unit, spaced, shown, version, is_version))
    return out


def same_number(found: Number, known: Number) -> bool:
    """글의 숫자(found)가 기록의 숫자(known)와 같은가."""
    if found.value != known.value:
        return False
    if known.is_version or found.is_version:
        # 한쪽이 명확한 판 번호라면 같은 이름과 표기의 판 번호 후보만 근거가 된다.
        # 단위 없는 판 번호가 같은 값의 성과 수치를 뒷받침하거나 그 반대가 되지 않게 한다.
        return bool(known.version and known.version == found.version)
    if known.version and known.version == found.version:
        return True
    want = known.unit or known.spaced
    if not want:
        return True
    have = found.unit or found.spaced
    return bool(have) and (have == want or have.startswith(want))


def known_numbers(values) -> list:
    """기록의 숫자 글(예: "20%", "20초 → 8초")들에서 견줄 숫자를 뽑는다."""
    out = []
    for v in values or []:
        if isinstance(v, str):
            out += find_numbers(v)
    return out


def number_report(text, values):
    """(글에 나온 숫자, 그 가운데 기록에 없는 숫자). 보일 글자의 목록이고, 같은 것은 한 번만 적는다."""
    known = known_numbers(values)
    found, unknown = [], []
    for n in find_numbers(text):
        if n.shown not in found:
            found.append(n.shown)
        if not any(same_number(n, k) for k in known) and n.shown not in unknown:
            unknown.append(n.shown)
    return found, unknown


def rows_in_text(text, rows) -> list:
    """글에 든 숫자가 숫자와 근거의 어느 줄인가. 줄의 번호(id) 목록을 줄의 차례로 돌려준다."""
    found = find_numbers(text)
    out = []
    for row in rows or []:
        if not row.get("id"):
            continue
        known = known_numbers([row.get("value")])
        if known and any(same_number(n, k) for n in found for k in known):
            out.append(row["id"])
    return out


# ---------------------------------------------------------------- 글 재기

def company_report(text, company=None, extra=None) -> dict:
    """글 속의 회사 이름을 이 문항의 회사와 견준다(점검의 '다른 회사 이름'. 사용자 발언 T53).

    돌려주는 것: {"company": 이 문항의 회사 또는 None, "same": 같은 회사의 이름, "kin": 같은 기업집단의 다른 회사, "other": 그 밖의 회사}.
    이름은 글에 나온 그대로다. 회사 이름은 회사 사전(방법/사전/회사.json)과 extra(사전 밖의 이름. 내 다른 지원서의 회사)로 찾는다.
    company 가 None 이면(회사 미정) 찾은 이름은 모두 other 에 든다(화면이 '회사를 적으면 봐 드려요'로 보인다).
    """
    _tool_paths()
    import lexicon
    co = company.strip() if isinstance(company, str) and company.strip() else None
    me = lexicon.company(co) if co else None
    same, kin, other = [], [], []
    for m in lexicon.company_mentions(text, list(extra or []) + ([co] if co else [])):
        e = lexicon.company(m["name"])
        if co and (lexicon.company_key(m["name"]) == lexicon.company_key(co) or (me is not None and e is not None and e["name"] == me["name"])):
            same.append(m["text"])
        elif me is not None and e is not None and me.get("group") and e.get("group") == me["group"]:
            kin.append(m["text"])
        else:
            other.append(m["text"])
    return {"company": co, "same": same, "kin": kin, "other": other}


def measure_text(text, known=None, limit=None, by_bytes=False, no_space=False, company=None, extra=None) -> dict:
    """글 하나를 잰다. 합격 글을 잴 때와 같은 함수(계측기)를 쓴다.

    돌려주는 것: chars(글자 수 세 가지와 제한에서 남은 양), sentences(본문 문장 수. 소제목은 뺀다), sent_len(문장마다의 글자 수),
    sent_len_p50, endings(끝맺음마다 문장 수), ending_run(같은 끝맺음이 가장 길게 이어진 것), first_person('저는'으로 시작한 문장),
    head(잇는 말로 시작한 문장), number_sentences(숫자가 든 문장), patterns(문체 패턴), numbers_found, numbers_unknown,
    paragraphs(문단 수), subtitle(소제목이 있는가), companies(글 속의 회사 이름을 이 문항의 회사와 견준 것. company_report).
    """
    m = measure_module()
    t = clean(text)
    pats, names, _ = m.load_patterns(m.PATTERNS)
    sents, paragraphs = m.split_answer(t)
    lens = []
    endings = collections.Counter()
    hits_all = collections.Counter()
    first_person = head_count = number_sentences = 0
    run = best = 0
    last = best_name = None
    subtitle = False
    for s in sents:
        if s["is_subtitle"]:
            subtitle = True
            continue
        ending, head, _, has_number, hits = m.measure_sentence(s["text"], pats)
        lens.append(len(s["text"]))
        endings[ending] += 1
        run = run + 1 if ending == last else 1
        last = ending
        if run > best:
            best, best_name = run, ending
        if head in m.FIRST_SET:
            first_person += 1
        elif head:
            head_count += 1
        if has_number:
            number_sentences += 1
        hits_all.update(hits)
    dist = m.Dist()
    for n in lens:
        dist.add(n)
    chars = char_counts(t)
    used = used_count(t, by_bytes=by_bytes, no_space=no_space)
    has_limit = isinstance(limit, int) and not isinstance(limit, bool) and limit > 0
    chars.update(used=used, limit=limit if has_limit else None, left=limit - used if has_limit else None)
    found, unknown = number_report(t, known)
    return {"chars": chars, "sentences": len(lens), "sent_len": lens, "sent_len_p50": dist.pct(50),
            "endings": {e: endings[e] for e in m.ENDINGS if endings[e]}, "ending_run": {"n": best, "name": best_name},
            "first_person": first_person, "head": head_count, "number_sentences": number_sentences,
            "patterns": [{"code": pid, "name": names.get(pid, pid), "count": hits_all[pid]} for pid, _ in pats if hits_all[pid]],
            "numbers_found": found, "numbers_unknown": unknown, "paragraphs": paragraphs, "subtitle": subtitle,
            "companies": company_report(t, company, extra)}


# ---------------------------------------------------------------- 합격 글의 숫자

def _pick(d, *keys):
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def ref_group(name, g) -> dict:
    """통계의 묶음 하나에서 쓸 숫자를 옮긴다(계산하지 않는다)."""
    chars = _pick(g, "writing", "chars") or {}
    sent = _pick(g, "polish", "sent_len") or {}
    frames = g.get("frames") or {}
    return {
        "name": name, "records": g.get("records"), "answers": g.get("questions"), "small": bool(g.get("small")),
        "chars": {k: chars.get(k) for k in ("p25", "p50", "p75")},
        "sentences_p50": _pick(g, "writing", "sentences_per_question", "p50"),
        "paragraphs_p50": _pick(g, "writing", "paragraphs", "p50"),
        "subtitle_pct": _pick(g, "writing", "subtitle_pct"),
        "number_sentence_pct": _pick(g, "writing", "number_sentence_pct"),
        "first_person_pct": _pick(g, "polish", "first_person_pct"),
        "head_pct": _pick(g, "context", "head_pct"),
        "ending_run_p50": _pick(g, "polish", "ending_run_max", "p50"),
        "sent_len": {k: sent.get(k) for k in ("p25", "p50", "p75")},
        "ending_pct": _pick(g, "polish", "ending_pct") or {},
        "flow": [{"part": p.get("part"), "ending_pct": p.get("ending_pct") or {}, "number_sentence_pct": p.get("number_sentence_pct")}
                 for p in g.get("flow") or []],
        "ends": {slot: [{"word": it.get("word"), "per_100": it.get("per_100_sentences"), "records": it.get("records")}
                        for it in (frames.get(slot) or {}).get(END_KIND) or []] for slot in END_SLOTS},
    }


def stats_meta(stats):
    """통계가 언제 만들어졌고 글 몇 건으로 센 것인가. 통계가 없으면 None."""
    if not isinstance(stats, dict):
        return None
    meta = stats.get("meta") or {}
    return {"made_at": meta.get("made_at"), "records": meta.get("stat_records", meta.get("records"))}


def ref(stats, type_name=None) -> dict:
    """합격 글의 숫자: 그 문항 유형과 전체. 통계가 없으면 {"missing": True}."""
    if not isinstance(stats, dict) or not isinstance(stats.get("groups"), dict):
        return {"missing": True}
    groups = stats["groups"]
    one = (groups.get(SET_TYPES) or {}).get(type_name) if type_name else None
    whole = (groups.get(ALL) or {}).get(ALL)
    return {"made_at": (stats.get("meta") or {}).get("made_at"),
            "type": ref_group(type_name, one) if isinstance(one, dict) else None,
            "all": ref_group(ALL, whole) if isinstance(whole, dict) else None}


# ---------------------------------------------------------------- 쓸 때의 안내

def guide(found, type_name, frame) -> dict:
    """쓸 때의 안내: 조립 틀의 칸마다 보여 줄 패턴 카드. 카드나 조리법이 없으면 {"missing": True}.

    found 는 (카드 목록, 조리법)이고(exp.Workspace.cards), frame 은 조립 틀 하나다. 어느 칸에 어느 카드를 보일지는 카드 도구가
    조리법 파일의 slot_guides 규칙대로 고른다. 카드의 문장은 통계의 숫자와 여러 글에 공통인 짧은 말로 만든 것이고 합격 글의 문장은 없다.
    """
    if not found or not isinstance(frame, dict):
        return {"missing": True}
    cards, form = found
    slots = [(s["key"], s.get("role")) for s in frame.get("slots") or [] if isinstance(s, dict) and s.get("key")]
    got = cards_module().guide_for(cards, form, type_name, slots)
    if got is None:
        return {"missing": True}
    out = collections.OrderedDict(frame=frame.get("name"))
    out.update(got)
    return out
