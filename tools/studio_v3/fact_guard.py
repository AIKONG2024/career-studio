"""앞뒤 글의 사실이 같은가(A-02). 프로그램이 스스로 고쳐 쓴 글을 받기 전에 본다. 순수 함수만 둔다.

보는 것: 숫자와 단위(쉼표 있는 수, '세 번'과 '3번', '열두 명'과 '12명'은 같다), 어림수(수십 건, 절반), 영문 도구 이름, 소스에 나오는 고유한 이름(소속 · 꼬리표 · 따옴표 안의 말).
보지 못하는 것: 두 숫자가 서로 자리를 바꾼 것, 회사 사전과 소스에 없는 한글 이름, 숫자 없이 뜻이 바뀐 것.
"""

import collections
import decimal
import pathlib
import re
import sys

_TOOLS = pathlib.Path(__file__).resolve().parents[1]
for _p in (_TOOLS, _TOOLS / "exp"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import exp_gauge  # noqa: E402
import lexicon  # noqa: E402

# 긴 것부터. '6개월간', '3회차'처럼 뒤에 말이 붙어도 앞의 단위로 본다
_UNITS = sorted(("%p", "%", "개월", "시간", "년", "월", "일", "주", "분", "초", "백만원", "천만원", "억원", "조원", "만원", "천원", "원",
                 "만", "억", "조", "천", "개", "명", "건", "곳", "회", "번", "차례", "차", "배", "장", "대", "점", "위", "종", "가지",
                 "단계", "달", "살", "GB", "MB", "TB", "ms"), key=len, reverse=True)
_SAME_UNIT = {"회": "번", "차례": "번", "달": "개월"}

_NATIVE = {"한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_ONES = "|".join(sorted((k for k in _NATIVE if k != "열"), key=len, reverse=True))
# 세는 말. '두 개선안', '세 해석' 처럼 다른 낱말의 첫 글자인 자리와, 붙여 쓴 '세대 · 열대 · 석권' 은 세지 않는다
_COUNTER = (r"(번|차례|개월|개|명|건|곳|달|해|가지|시간|주|배|(?<=\s)(?:살|대|장|편|권))"
            r"(?:(?![가-힣])|(?=[가이은는을를의와과도만씩째에로당쯤간여나](?![가-힣]{2})|으로|에서|이상|이하|정도|마다|밖에|까지|부터|이나|이었|였|입))")
_NATIVE_RE = re.compile(r"(?<![가-힣])(%s)?(%s)? ?%s" % ("|".join(_TENS), _ONES, _COUNTER))
# 한자어 수는 둘 넘는 글자(삼십 명)이거나 헷갈리지 않는 단위(삼 개월) 앞에서만 본다. '이 개', '일 주' 는 수가 아닐 때가 많다
_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_SINO_RE = re.compile(r"(?<![가-힣])(?:((?=[가-힣]*[십백])[일이삼사오육칠팔구십백]{2,}) ?%s|([일이삼사오육칠팔구십]) ?(개월|퍼센트))" % _COUNTER)
_ROUGH_RE = re.compile(r"(?<![가-힣])(수십|수백|수천|수만|절반)(?: ?%s)?" % _COUNTER)
_ENGLISH_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#]*(?:[.\-][A-Za-z0-9+#]+)*")
_QUOTED_RE = re.compile(r"['‘\"“「『]([^'’\"”」』\n]{2,30})['’\"”」』]")


def _unit(word: str) -> str:
    for u in _UNITS:
        if word.startswith(u):
            return _SAME_UNIT.get(u, u)
    return ""


def has_spelled_count(text: str) -> bool:
    """‘서른세 개’처럼 숫자를 한글로 쓴 문구도 확인 대상으로 찾는다."""
    return bool(_ROUGH_RE.search(text) or _SINO_RE.search(text)
                or any(m.group(1) or m.group(2) for m in _NATIVE_RE.finditer(text)))


def numbers(text: str):
    """(값, 단위) -> 보일 글자. 둘째 값은 '한 번'처럼 세는 말인지 말버릇인지 알 수 없는 1 들."""
    found, soft = collections.OrderedDict(), collections.OrderedDict()
    for n in exp_gauge.find_numbers(text or ""):
        found.setdefault((n.value, _unit(n.unit or n.spaced)), n.version or n.shown)
    for m in _NATIVE_RE.finditer(text or ""):
        value = _TENS.get(m.group(1), 0) + _NATIVE.get(m.group(2), 0)
        if value:
            (soft if value == 1 else found).setdefault((decimal.Decimal(value), _counter(m.group(3))), m.group(0))
    for m in _SINO_RE.finditer(text or ""):
        found.setdefault((decimal.Decimal(_sino(m.group(1) or m.group(3))), _counter(m.group(2) or m.group(4))), m.group(0))
    for m in _ROUGH_RE.finditer(text or ""):
        found.setdefault((m.group(1), _counter(m.group(2) or "")), m.group(0))
    return found, soft


def _counter(unit: str) -> str:
    return {"해": "년", "퍼센트": "%"}.get(unit) or _SAME_UNIT.get(unit, unit)


def _sino(word: str) -> int:
    """'이십오' → 25."""
    total = digit = 0
    for ch in word:
        if ch in _SINO:
            digit = _SINO[ch]
        else:
            total += (digit or 1) * (10 if ch == "십" else 100)
            digit = 0
    return total + digit


def _source_text(source: dict) -> str:
    parts = [source.get("title"), source.get("org"), source.get("period")]
    parts += list((source.get("blocks") or {}).values()) + list(source.get("tags") or [])
    return "\n".join(str(p) for p in parts if p)


def source_names(sources) -> list:
    names = []
    for s in sources or []:
        names.append(s.get("org"))
        names.extend(s.get("tags") or [])
        names.extend(_QUOTED_RE.findall(_source_text(s)))
    return list(dict.fromkeys(str(n).strip() for n in names if n and len(str(n).strip()) >= 2))


def _words(text: str, names: list) -> dict:
    """영문 낱말과 소스의 고유한 이름. 비교할 열쇠 -> 보일 글자."""
    out = collections.OrderedDict()
    for w in _ENGLISH_RE.findall(text or ""):
        if len(w) >= 2:
            out.setdefault(w.casefold(), w)
    for m in lexicon.company_mentions(text or "", names):  # 회사 사전에 있는 이름
        out.setdefault(re.sub(r"\s+", "", m["name"]).casefold(), m["text"])
    squeezed = re.sub(r"\s+", "", text or "").casefold()
    for name in names:
        key = re.sub(r"\s+", "", name).casefold()
        if key in squeezed:
            out.setdefault(key, name)
    return out


def _diff(before: str, after: str, names: list) -> dict:
    b_num, b_soft = numbers(before)
    a_num, a_soft = numbers(after)
    b_word, a_word = _words(before, names), _words(after, names)
    return {
        "added_numbers": {k: v for k, v in a_num.items() if k not in b_num and k not in b_soft},
        "removed_numbers": {k: v for k, v in b_num.items() if k not in a_num and k not in a_soft},
        "added_names": {k: v for k, v in a_word.items() if k not in b_word},
        "removed_names": {k: v for k, v in b_word.items() if k not in a_word},
    }


def compare_facts(before: str, after: str, sources=()) -> dict:
    """더해진 것과 빠진 것(보일 글자). numbers_changed 는 숫자만 따로 본 것."""
    d = _diff(before, after, source_names(sources))
    return {
        "added": list(d["added_numbers"].values()) + list(d["added_names"].values()),
        "removed": list(d["removed_numbers"].values()) + list(d["removed_names"].values()),
        "numbers_changed": bool(d["added_numbers"] or d["removed_numbers"]),
    }


def _strings(value) -> list:
    """재료(글 · 목록 · 사전) 안의 글만 꺼낸다. 열쇠 이름은 재료가 아니다."""
    if isinstance(value, dict):
        return [x for v in value.values() for x in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [x for v in value for x in _strings(v)]
    return [str(value)] if value not in (None, "") else []


def _allowed_numbers(sources, context_text: str) -> dict:
    """글에 써도 되는 숫자. 소스에서 '확인 필요'·'쓰지 않음'·'비율로만'인 값은 본문에 있어도 뺀다."""
    allowed, barred = dict(numbers(context_text)[0]), {}
    for s in sources or []:
        allowed.update(numbers(_source_text(s))[0])
        for row in s.get("numbers") or []:
            found = numbers(str(row.get("value") or ""))[0]
            usable = row.get("checked") == "확인됨" and row.get("public") in (None, "", "그대로 써도 됨")
            (allowed if usable else barred).update(found)
    return {k: v for k, v in allowed.items() if k not in barred}


def broken_facts(before: str, after: str, sources, context=(), strict: bool = False) -> list:
    """프로그램이 스스로 고쳐 쓴 글에서 버릴 까닭이 되는 숫자·이름('6% → 3%', '45% 더해짐', '7건 빠짐'). 비었으면 받아도 된다.

    견주는 것은 앞 글만이 아니라 그 요청에 실제로 쓴 재료(sources 와 context)다.
    - 재료에 없는 새 숫자·이름을 넣으면 버린다.
    - 재료의 숫자를 같은 단위의 다른 값으로 바꿔도 버린다.
    - 빠지기만 한 것은 받는다. 앞 글이 지어낸 것을 지우거나, 분량을 맞추며 덜어 낸 것이다.
    strict 는 말투 손질(번역체)이다. 더할 일이 없으므로 더하면 모두 버리고, 재료에 있는 사실이 빠져도 버린다.
    """
    context_text = "\n".join(_strings(list(context)))
    names = source_names(sources)
    d = _diff(before, after, names)
    allowed = _allowed_numbers(sources, context_text)
    given = _words("\n".join([_source_text(s) for s in sources or []] + [context_text]), names)
    added_n, removed_n = d["added_numbers"], d["removed_numbers"]
    units = {k[1] for k in added_n}
    lost = {k: v for k, v in removed_n.items() if k in allowed and (strict or k[1] in units)}
    out, left = [], dict(added_n)
    for k, v in lost.items():  # 같은 단위끼리 짝지어 '6% → 3%' 로 보인다
        pair = next((a for a in left if a[1] == k[1]), None)
        out.append("%s → %s" % (v, left.pop(pair)) if pair else "%s 빠짐" % v)
    out += ["%s 더해짐" % v for k, v in left.items() if strict or k not in allowed]
    out += ["%s 더해짐" % v for k, v in d["added_names"].items() if strict or k not in given]
    if strict:
        out += ["%s 빠짐" % v for k, v in d["removed_names"].items() if k in given]
    return list(dict.fromkeys(out))


def notice(facts: list) -> str:
    """버린 까닭 한 줄. 초안 카드에 붙인다."""
    shown = ", ".join(facts[:3]) + (" 등" if len(facts) > 3 else "")
    return "다듬다가 숫자나 이름이 달라진 문장(%s)은 처음 글 그대로 두었어요" % shown
