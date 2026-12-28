"""자소서 문항 글에서 문항을 나누고 글자 수 제한을 읽는 곳(하나뿐인 자리).

두 가지를 지킨다. 문항을 말없이 버리지 않는다(넘치면 몇 개인지 알린다).
못 읽은 제한은 지어내지 않고 비운다(화면이 확인을 청한다)."""
import re
import unicodedata
from typing import NamedTuple

MAX_QUESTIONS = 20

_MARK = re.compile(
    r"^(?:\d{1,2}\s*[.)](?!\d)|Q\s*\d{1,2}\s*[.:)]?|문항\s*\d{1,2}\s*[.:)]?|\[\s*\d{1,2}\s*\]|[①-⑳])\s*",
    re.I,
)
_BULLET = re.compile(r"^[-·•]\s*")
_NOTE = re.compile(r"^(?:[※*→▶└]|\(.*\)$)")

_NUM = r"[+\-]?[0-9]+(?:[,.][0-9]+|[ \t]+[0-9]+)*"
# '2030자동차', '100자리', '100bytesize'는 조건이 아니다.
_UNIT = r"(?:bytes?(?![A-Za-z0-9_])|(?:바이트|글?자)(?:(?![가-힣])|(?=이내|이하|이상|초과|내외|내로|안팎|까지|제한|미만|정도|가량|전후|쯤|로|씩|내(?![가-힣]))))"
_AMOUNT = re.compile(
    rf"(?<![A-Za-z0-9.,+\-])(?:(?P<start>{_NUM})[ \t]*(?P<start_unit>{_UNIT})?[ \t]*[~〜∼–—-][ \t]*)?"
    rf"(?P<end>{_NUM})[ \t]*(?P<unit>{_UNIT})", re.I,
)
_VALID_NUM = re.compile(r"(?:[1-9][0-9]{0,14}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,4})")
_PREFIX = re.compile(r"(최소|최대)\s*(?:글자\s*수|분량)?\s*:?\s*$")
_LABEL = re.compile(r"(?:글자\s*수|자수|분량)(?:\s*(?:제한|기준))?\s*[:=]\s*$")
_CONTEXT_LABEL = re.compile(r"(?:글자\s*수|자수|분량|기준)\s*[:=]?\s*$")
_SUFFIX = re.compile(r"^\s*(이상|초과|미만|이하|이내|까지|내로|내외|안팎|정도|가량|전후|쯤|씩|내|(?:(?:으로|로)\s*)?제한)(?:으로|로|입니다|임)?(?![가-힣])")
_ADVISORY_BEFORE = re.compile(r"(?<![가-힣])(?:권장(?:합니다|함)?|추천|예시|참고|적정|대략|약|가급적|내외|안팎|정도)[\s:()\[\],]*$")
_ADVISORY_AFTER = re.compile(r"^[\s()\[\],]*(?:으로|로|을|를)?\s*(?:작성을?\s*)?(?:권장|추천|참고용|적정)")
_OR = r"(?:또는|혹은|거나|[|/])"
_ALTERNATIVE = re.compile(_OR)
_ALTERNATIVE_AFTER = re.compile(rf"^[\s)\],;]*{_OR}[\s(\[]*(?:[0-9]|최소|최대|이상|이하|이내|미만|자유\s*분량)")
_INCOMPLETE = re.compile(r"(?:[0-9]\s*(?:또는|혹은|[|/])|[~〜∼–—]\s*[~〜∼–—]?)\s*$")
_SPACE_NAME = r"(?:공백|띄어\s*쓰기)\s*(?:은|을|는)?\s*"
_SPACE_RULE = re.compile(rf"{_SPACE_NAME}(미포함|제외(?:하고)?|빼고|없이|포함(?:하여|해서)?)(?![가-힣])")
_SPACE_UNCLEAR = re.compile(
    rf"{_SPACE_RULE.pattern}\s*(?:(?:{_OR}|및)\s*(?:포함|제외|미포함)|여부|안\s*함)"
    rf"|{_SPACE_NAME}(?:포함\s*하지|기준\s*(?:미정|확인))"
)
_LIMIT_WORDS = re.compile(r"글자\s*수|자수|분량|기준(?:으로)?|최대|최소|이내로?|이하|이상|초과|미만|내외|내로|안팎|정도|까지|제한|권장|추천|적정")
_LIMIT_PUNCTUATION = re.compile(r"[\s()\[\],.:;=※*→▶└·•]*")
_JOIN = re.compile(r"(?<![가-힣])(?:및|그리고)(?![가-힣])")
_SCOPE = r"(?:합(?:산(?:하여|한|해서?)?|계|쳐서?|해서?|하여|한)|총합|통틀어|전체(?:\s*(?:문항|항목|분량|글자\s*수))?|모든\s*문항|총|각(?:각|\s*(?:문항|항목))?|(?:문항|항목)(?:당|별))"
_SCOPE_BEFORE = re.compile(rf"(?<![가-힣]){_SCOPE}[\s:()\[\],]*$")
_SCOPE_AFTER = re.compile(rf"^[\s()\[\],;]*{_SCOPE}(?![가-힣])")
_OTHER_AMOUNT = re.compile(
    rf"(?<![A-Za-z0-9]){_NUM}[ \t]*(?:words?|tokens?|[KMG]i?B|B|단어|토큰|어절|문장|문단|페이지|줄|쪽|장|매)"
    r"(?:(?![A-Za-z가-힣])|(?=이내|이하|이상|내외|으로|로))", re.I,
)
_UNSUPPORTED_COUNT = re.compile(r"(?:줄\s*바꿈|문장\s*부호|탭)\s*(?:은|을|는)?\s*(?:포함|제외|미포함)")
_UNITLESS = re.compile(rf"(?:최대|최소|글자\s*수|분량|자수)\s*[:=]?\s*{_NUM}\s*(?:이내|이하|이상|미만|내외)?(?=\s*(?:[)\]]|$))")
_BYTE_COUNT = re.compile(r"\b(?:UTF[ ‐–-]?(?:8|16|32)|EUC[ ‐–-]?KR|CP949)\b|(?:한글|영문)\s*[0-9]+\s*(?:바이트|bytes?)", re.I | re.ASCII)
_INLINE_MARK = re.compile(r"(?:^|[ \t]|(?<=[)\]?]))(?:[0-9]{1,2}\s*[.)](?![0-9])|(?:Q\s*|문항\s*)[0-9]{1,2}(?=\s|[.:)])|\[[ \t]*[0-9]{1,2}[ \t]*\])", re.I)
_PROMPT_END = re.compile(r"\?|(?:적어|써|설명해|작성해|기술해|서술해)\s*주세요[.!]|(?:기술|작성|서술)하시오[.!]")
_BOUND_END = re.compile(
    r"^[ \t]*(?:$|[\n)\].!?;:]|(?:으로|로|를|을)?\s*(?:적어|써|작성해|기술해|서술해|입력해|제출해)\s*주세요"
    r"|(?:작성|기술|서술|입력|제출)\s*(?:하세요|하시오|바랍니다|할\s*것|(?=[.)\]]|$)))"
)


class _Bounds(NamedTuple):
    minimum: int = 0
    maximum: int = 0
    rule: str = "공백 포함"
    unit: str = ""
    needs_review: bool = False


def _number(raw: str) -> int:
    return int(raw.replace(",", "")) if _VALID_NUM.fullmatch(raw) else 0


def _unit(raw: str) -> str:
    return "chars" if raw.endswith("자") else "bytes"


def _is_limit_only(line: str) -> bool:
    line = unicodedata.normalize("NFKC", line)
    rest = _LIMIT_WORDS.sub("", _SPACE_RULE.sub("", _AMOUNT.sub("", line)))
    return rest != line and bool(_LIMIT_PUNCTUATION.fullmatch(rest))


def _bare_limit(text: str, start: int, end: int) -> bool:
    """괄호·대괄호 속 분량 표기 또는 독립된 분량 줄."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    if _is_limit_only(text[line_start:line_end]):
        return True
    for left, right in (("(", ")"), ("[", "]")):
        opening = text.rfind(left, line_start, start)
        closing = text.find(right, end, line_end)
        if opening >= 0 and closing >= 0 and _is_limit_only(text[opening:closing + 1]):
            return True
    return False


def _space_count_rules(text: str, amounts: list) -> set:
    """분량 조건에 붙은 공백 기준과 문항 자체에서 언급한 공백을 구분한다."""
    return {
        space[1] for space in _SPACE_RULE.finditer(text)
        if not amounts or any(
            _LIMIT_PUNCTUATION.fullmatch(_LIMIT_WORDS.sub("", text[min(space.end(), amount.end()):max(space.start(), amount.start())]))
            for amount in amounts
        )
    }


def _multiple_questions(text: str, check_lines: bool) -> bool:
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    start, prompts = 0, 0
    for prompt in _PROMPT_END.finditer(text):
        if not _is_limit_only(text[start:prompt.start()]):
            prompts += 1
            if prompts > 1:
                return True
        start = prompt.end()
    for line in lines:
        marks = list(_INLINE_MARK.finditer(line))
        if len(marks) > 1 or (marks and _AMOUNT.search(line[:marks[0].start()])):
            return True
    if not check_lines:
        return False
    content = [line for line in lines if not (_NOTE.match(line) or _is_limit_only(_PROMPT_END.sub("", line)))]
    return len(content) > 1 and (len(content) != 2 or not _INLINE_MARK.match(content[0]) or bool(_INLINE_MARK.match(content[1])))


def _other_length(text: str) -> bool:
    for match in _OTHER_AMOUNT.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if (_PREFIX.search(before) or _LABEL.search(before) or _SUFFIX.match(after)
                or _ALTERNATIVE_AFTER.match(after) or re.match(r"^\s*(?:으로|로)\s*(?:작성|기술|제한)", after)
                or _bare_limit(before + "1자" + after, match.start(), match.start() + 2)):
            return True
    return False


def _bounds(question: str, *, check_lines: bool = True) -> _Bounds:
    """명시된 하한과 상한을 포함 경계로 읽는다. 화면의 charCount.ts와 같은 규칙이다."""
    text = re.sub(r"[①-⑳]", lambda m: f"{ord(m[0]) - ord('①') + 1}.", question or "")
    text = re.sub(r"\r\n?|[\u0085\u2028\u2029]", "\n", unicodedata.normalize("NFKC", text).replace("−", "-"))
    text = re.sub(r"[\x1c-\x1f\ufeff]", " ", text)
    amounts = list(_AMOUNT.finditer(text))
    spaces = _space_count_rules(text, amounts)
    with_space = any(word.startswith("포함") for word in spaces)
    without_space = any(not word.startswith("포함") for word in spaces)
    rule = "공백 제외" if without_space and not with_space else "공백 포함"
    unknown = _Bounds(rule=rule, needs_review=True)
    if _multiple_questions(text, check_lines) or _other_length(text) or _UNITLESS.search(text) or (without_space and with_space):
        return unknown
    if amounts and (_UNSUPPORTED_COUNT.search(text) or _SPACE_UNCLEAR.search(text)):
        return unknown
    lows, highs, units = [], [], set()
    previous_end = None
    for m in amounts:
        before = text[:m.start()]
        prefix = _PREFIX.search(before)
        after = text[m.end():]
        suffix = _SUFFIX.match(after)
        tag = suffix[1] if suffix else ""
        end, unit = _number(m["end"]), _unit(m["unit"])
        between = text[previous_end:m.start()] if previous_end is not None else ""
        joins_bounds = tag in ("이하", "이내", "미만") and re.fullmatch(r"\s*(?:이상|초과)\s*[~〜∼–—-]\s*", between)
        context_before = _CONTEXT_LABEL.sub("", _PREFIX.sub("", _SPACE_RULE.sub("", before)))
        context_after = after[suffix.end():] if suffix else after
        bridge = _JOIN.sub("", _SPACE_RULE.sub("", _PREFIX.sub("", _SUFFIX.sub("", between))))
        if (not end or _ALTERNATIVE.search(between) or _ALTERNATIVE_AFTER.match(context_after)
                or (_INCOMPLETE.search(before) and not joins_bounds)
                or (previous_end is not None and not _LIMIT_PUNCTUATION.fullmatch(bridge) and not joins_bounds)
                or _ADVISORY_BEFORE.search(context_before) or _ADVISORY_AFTER.match(context_after)
                or _SCOPE_BEFORE.search(context_before) or _SCOPE_AFTER.match(context_after)
                or re.search(r"[<>≤≥≦≧±]\s*$", before) or re.match(r"^\s*[<>≤≥≦≧±]", context_after)):
            return unknown
        bare = _bare_limit(text, m.start(), m.end())
        if not (prefix or tag or _LABEL.search(before)) and (len(amounts) != 1 or not bare):
            return unknown
        if m is amounts[-1] and not bare:
            tail = _SPACE_RULE.sub("", context_after)
            if not (_LIMIT_PUNCTUATION.fullmatch(tail) or _BOUND_END.match(tail)):
                return unknown
        previous_end = m.end()
        units.add(unit)
        if m["start"] is not None:
            start = _number(m["start"])
            if not start or prefix or tag not in ("", "이내", "이하", "까지") or (m["start_unit"] and _unit(m["start_unit"]) != unit):
                return unknown
            lows.append(start)
            highs.append(end)
        elif tag in ("내외", "안팎", "정도", "가량", "전후", "쯤", "씩"):
            return unknown
        else:
            lower = tag in ("이상", "초과")
            if prefix and tag and (prefix[1] == "최소") != lower:
                return unknown
            if lower or (prefix and prefix[1] == "최소"):
                lows.append(end + (tag == "초과"))
            else:
                highs.append(end - (tag == "미만"))

    if not units:
        return _Bounds(rule=rule)
    if len(units) > 1 or len(lows) > 1 or len(highs) > 1:
        return unknown
    low, high = lows[0] if lows else 0, highs[0] if highs else 0
    unit = next(iter(units))
    if (highs and (not high or low > high)) or (unit == "bytes" and (without_space or _BYTE_COUNT.search(text))):
        return unknown
    return _Bounds(low, high, "바이트" if unit == "bytes" else rule, unit)


def read_minimum(question: str, rule: str) -> int:
    """공고가 정한 최소 분량. 세는 기준이 다르거나 모호하면 0을 돌려준다."""
    bounds = _bounds(question, check_lines=False)
    return bounds.minimum if bounds.rule == rule else 0


def read_limit(question: str):
    """(상한 또는 None, 공백 기준, 'chars' | 'bytes' | None)."""
    bounds = _bounds(question)
    return bounds.maximum or None, "공백 포함" if bounds.rule == "바이트" else bounds.rule, bounds.unit if bounds.maximum else None


def _mark_shape(mark):
    """번호의 (모양, 수). '1.' 과 '1)' 은 다른 모양이다."""
    text = mark.group(0).strip()
    circled = re.match(r"[①-⑳]", text)
    if circled:
        return "①", ord(circled.group(0)) - ord("①") + 1
    digits = re.search(r"\d+", text)
    return re.sub(r"[\d\s]+", "#", text).upper(), int(digits.group(0))


def _split_numbered(lines: list) -> list:
    """번호마다 한 문항. 차례를 잇지 않는 다른 모양의 번호는 문항 안의 작은 번호로 본다."""
    items, outer, inner, number = [], set(), set(), 0
    for ln in lines:
        mark = _MARK.match(ln)
        if mark:
            shape, n = _mark_shape(mark)
            if not outer or shape in outer or (shape not in inner and n == number + 1):
                outer.add(shape)
                number = n
                items.append([ln[mark.end():].strip()])
                continue
            inner.add(shape)
        if items:
            items[-1].append(ln)
        else:
            items.append([ln])
    return items


def _split_plain(lines: list) -> list:
    """번호가 없을 때: 한 줄에 하나. 글머리표로 시작한 글은 글머리표마다 하나."""
    bulleted = bool(_BULLET.match(lines[0]))
    items = []
    for ln in lines:
        mark = bulleted and _BULLET.match(ln)
        if mark:
            items.append([ln[mark.end():].strip()])
        elif items and (_NOTE.match(ln) or _BULLET.match(ln) or _is_limit_only(ln)):
            items[-1].append(ln)
        else:
            items.append([ln])
    return items


def split_questions(raw: str) -> list:
    """번호가 있으면 번호마다. 없으면 빈 줄로 나눈 덩어리에 여러 줄짜리가 있을 때는 덩어리마다,
    그렇지 않으면 한 줄에 하나. 덧붙인 설명 줄은 앞 문항에 붙인다."""
    blocks = [[ln.strip() for ln in b.splitlines() if ln.strip()] for b in re.split(r"\n[ \t\r]*\n", raw or "")]
    blocks = [b for b in blocks if b]
    lines = [ln for b in blocks for ln in b]
    if not lines:
        return []
    if any(_MARK.match(ln) for ln in lines):
        items = _split_numbered(lines)
    elif len(blocks) > 1 and not _BULLET.match(lines[0]) and any(len(_split_plain(b)) > 1 for b in blocks):
        items = []
        for b in blocks:
            if items and all(_NOTE.match(ln) or _is_limit_only(ln) for ln in b):
                items[-1].extend(b)
            else:
                items.append(b)
    else:
        items = _split_plain(lines)
    out = ["\n".join(x for x in it if x) for it in items]
    return [q for q in out if re.search(r"\w", q)]


def parse_questions(raw: str):
    """([{title, limit_chars, count_rule, limit_unread}], 넣지 못한 개수)"""
    found = split_questions(raw)
    out = []
    for q in found[:MAX_QUESTIONS]:
        bounds = _bounds(q, check_lines=False)
        size = bounds.maximum or None
        out.append({"title": q, "limit_chars": size, "count_rule": bounds.rule, "limit_unread": size is None})
    return out, max(0, len(found) - MAX_QUESTIONS)
