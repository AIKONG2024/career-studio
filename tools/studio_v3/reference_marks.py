"""문장의 부호를 읽고 새 초안에서 확실한 표기 차이만 고친다. 낱말은 기기 안에서만 대조한다."""
import re
import unicodedata

import reference_expression
import reference_style


_DASHES = "-–—―"
_SYMBOLS = _DASHES + "•·▪■□●○◦◆◇▶▷※✓✔→★☆*"
_PREFIX = re.compile(r"(--|[" + re.escape(_SYMBOLS) + r"])([^\S\r\n]*)(?=\S)")
_PREFIXES = {symbol + gap for symbol in (*_SYMBOLS, "--") for gap in ("", " ")}
_PAIRS = {"'": "'…'", '"': '"…"', "‘": "‘…’", "“": "“…”", "「": "「…」", "『": "『…』"}
_ENDINGS = frozenset(("!", "！", "!!", "!!!", "?!", "!?", "…", "……", "...", "…!", "…?", "。"))
_TERM = re.compile(r"[가-힣A-Za-z]+(?:[ \t·/&+-][가-힣A-Za-z]+){0,4}")
_TITLE = r"(?:제목|소제목|책(?!임)|도서|소설|동화|시집|영화|작품|논문|기사|칼럼|보고서|드라마|노래)"
_BEFORE = re.compile(r"(?:\d|#|" + _TITLE + r")\s*$")
_AFTER = re.compile(
    r"(?:이?라는|이?란|하는|[은는이가을를])?\s*(?:" + _TITLE +
    r"|말|한마디|대사|대답|대화|답장|목소리|인사|구호|외치|외쳤|외침|물음|질문|답변|조언|읽[고었은]|불렀)"
)
# 짧은 명사구에 붙은 조사나 서술격만 단서로 쓴다. 발화 인용의 '라고', '고' 등은 제외한다.
_ROLES = (
    ("주어", re.compile(r"[은는이가]\b")),
    ("목적어", re.compile(r"[을를]\b")),
    ("연결", re.compile(r"(?:와|과|보다[는도]?|부터|뿐만|에 이어|에서)\b")),
    ("수식", re.compile(r"(?:의|이?라는|이?란|인)\b")),
    ("부사어", re.compile(r"(?:으?로[서써]?|에|까지|에게)[만도는]?\b")),
    ("서술어", re.compile(r"(?:이다|입니다|이었다|이었습니다|였다|였습니다|예요|이에요)\b")),
    ("강조", re.compile(r"(?:도|만|조차)\b")),
)
_ROLE_NAMES = tuple(name for name, _ in _ROLES)
_SEPARATOR = re.compile(r"\s*(?:[,·/]|와|과|및|그리고|보다[는도]?|대신)\s*")


def _prefix(raw, start):
    marker = _PREFIX.match(raw, start)
    if not marker:
        return "", start
    symbol, gap = marker.groups()
    following = raw[marker.end()]
    # 뺄셈·음수, 별표로 감싼 강조와 장식선을 글머리 기호로 읽지 않는다.
    if (not (following.isalpha() or following in _PAIRS or following in "(["
             or (following.isdigit() and symbol[0] not in _DASHES))
            or (symbol == "*" and not gap and "*" in raw[marker.end():])):
        return "", start
    return symbol + (" " if gap else ""), marker.end()


def _concepts(span):
    # 인용 안의 인용은 다시 찾지 않는다. 나열 부호만 붙은 개념은 바로 다음 개념과 함께 본다.
    raw = span.raw
    found = []
    next_start = span.stop
    for left, right in reversed(span.quotes):
        after = raw[right:min(next_start, right + 40)]
        follows = bool(found and found[-1][0] == next_start)
        next_start = left
        pair = _PAIRS.get(raw[left])
        if not pair or right - left > 32:
            continue
        term = unicodedata.normalize("NFC", raw[left + 1:right - 1].strip())
        if (not _TERM.fullmatch(term) or reference_style._ends_line(term)
                or _BEFORE.search(raw[max(0, left - 20):left]) or _AFTER.match(after)
                or reference_style._DIALOGUE_FOLLOWS.match(after.lstrip())):
            continue
        role = next((name for name, pattern in _ROLES if pattern.match(after)), "")
        if _SEPARATOR.fullmatch(after):
            role = "연결" if follows else ""
        if role:
            found.append((left, right, term, pair, role))
    return reversed(found)


def _quotes(concepts, first, seen):
    result = []
    for left, _, term, pair, role in concepts:
        quote = {"pair": pair, "position": "시작" if left == first else "중간", "role": role}
        if term in seen:
            quote["repeat"] = True
        seen.add(term)
        result.append(quote)
    return result


def annotated(text: str):
    """기호와 함께 읽을 문장. 따옴표 안의 발화·개념은 문법을 볼 때 빈자리로만 둔다."""
    seen = set()
    for span in reference_style._sentence_spans(text):
        marks = {}
        prefix, first = _prefix(span.raw, len(span.raw) - len(span.raw.lstrip()))
        if prefix:
            marks["prefix"] = prefix
        if (end := span.raw[span.stop:]) in _ENDINGS and span.raw[:span.stop].strip(" \t\n"):
            marks["end"] = end
        pieces = []
        if span.quotes:
            concepts = list(_concepts(span))
            if concepts:
                marks["quotes"] = _quotes(concepts, first, seen)
            indices = {left for left, *_ in concepts}
            for left, right in span.quotes:
                pieces.extend((span.raw[first:left], "◊" if left in indices else "…"))
                first = right
        pieces.append(span.raw[first:span.stop])
        yield marks, "".join(pieces)


def read(text: str) -> list[dict]:
    """소제목을 뺀 본문 한 문단에서 _sentences와 같은 순서로 빈 자리까지 돌려준다."""
    return [marks for marks, _ in annotated(text)]


def _marks(step):
    """문장에 다른 자료가 섞여 있어도 안내와 대조에는 정해 둔 표지만 쓴다."""
    marks = step.get("marks") or {}
    prefix = marks.get("prefix", "")
    quotes = [q for q in marks.get("quotes") or [] if isinstance(q, dict) and q.get("pair") in _PAIRS.values()
              and q.get("position") in ("시작", "중간") and q.get("role") in _ROLE_NAMES]
    return prefix if isinstance(prefix, str) and prefix in _PREFIXES else "", quotes


def _prefix_cue(prefix):
    return "첫머리 " + prefix.rstrip() + (" 뒤 한 칸 띄우기" if prefix.endswith(" ") else " 뒤 붙여 쓰기")


def _quote_cue(quotes):
    return " → ".join(f"{q['position']} {q['role']} {q['pair']}" + ("(앞 개념 반복)" if q.get("repeat") else "")
                      for q in quotes)


def _grammar_part(part):
    """표현 틀의 고정 부분만 대조한다. 명사에 따라 달라지는 조사와 띄어쓰기는 허용한다."""
    particle = re.match(r"(?:이?라는|이?란|[은는이가을를와과])(?=\s|$)", part)
    text = part[particle.end():] if particle else part
    variant = ""
    if particle:
        variant = next((v for v in ("[은는]", "[이가]", "[을를]", "[와과]") if particle[0] in v),
                       "이?" + particle[0].lstrip("이"))
    return variant + re.escape(text).replace(r"\ ", r"[ \t]+")


def _unmarked_terms(step, desired, span):
    """앞뒤 어구가 그대로이고 빈칸이 각각 짧은 명사구 한 곳으로 정해질 때만 강조를 복원한다."""
    frame = (step.get("expression") or {}).get("frame") or ""
    if not frame or len(frame) > 125 or len(span.raw) > 640 or step.get("adapted_tone"):
        return []
    start = len(span.raw) - len(span.raw.lstrip())
    _, start = _prefix(span.raw, start)
    text = span.raw[start:span.stop]
    if any(symbol in text for pair in _PAIRS.values() for symbol in (pair[0], pair[-1])):
        return []
    frame = frame.removeprefix(_marks(step)[0])
    cursor = stop = 0
    edits = []
    for spec in desired:
        pair = spec["pair"]
        at = frame.find(pair, cursor)
        if at < 0:
            return []
        left = frame[:at].rsplit("…", 1)[-1]
        cursor = at + len(pair)
        right = frame[cursor:].partition("…")[0]
        # 바로 옆에 다른 빈칸이 있거나 양쪽이 조사만으로 경계 지어지면 추측하지 않는다.
        if (at and (len(left.strip()) < 3 or pair[-1] in left)) or len(right.strip()) < 3:
            return []
        before = _grammar_part(left) if at else "^"
        after = _grammar_part(right)
        anchors = list(re.finditer(before, text))
        ends = list(re.finditer(after, text))
        if len(anchors) != 1 or len(ends) != 1:
            return []
        begin, end = anchors[0].end(), ends[0].start()
        term = text[begin:end]
        if (begin < stop or len(term) > 30 or not _TERM.fullmatch(term) or reference_style._ends_line(term)
                or re.search(r"[가-힣](?:은|는|을|를|에서|에게|으로|처럼|마다|했던|하던|하고|하면)\s", term)):
            return []
        stop = end
        edits.extend(((start + begin, start + begin, pair[0]), (start + end, start + end, pair[-1])))
    # 대화나 제목을 새로 인용하지 않는다. 원문의 조사 역할과 위치도 다시 읽어 확인한다.
    trial = span.raw
    for a, b, value in reversed(edits):
        trial = trial[:a] + value + trial[b:]
    seen = read(trial)
    if len(seen) != 1 or seen[0].get("quotes") != desired:
        return []
    return edits


def _partial_terms(step, desired, span, concepts):
    """이미 있는 따옴표가 모두 같은 자리에 놓일 때만 나머지를 채운다."""
    if len(concepts) != len(span.quotes) or len(concepts) >= len(desired) or len(span.raw) > 640:
        return []
    # 기존 강조 구간을 평문 좌표로 옮겨, 원래의 두 경계가 한 쌍으로 확인되는지 본다.
    pairs = {(left - 2*i, right - 2*i - 2) for i, (left, right) in enumerate(span.quotes)}
    removed = {pos for left, right in span.quotes for pos in (left, right - 1)}
    plain = "".join(c for i, c in enumerate(span.raw) if i not in removed)
    edits = _unmarked_terms(step, desired, span._replace(raw=plain, quotes=[], stop=span.stop - len(removed)))
    if not pairs.issubset({(a[0], b[0]) for a, b in zip(edits[::2], edits[1::2])}):
        return []
    indices = {pos - i: pos for i, pos in enumerate(sorted(removed))}
    result = []
    for a, _, token in edits:
        if a in indices:
            result.append((indices[a], indices[a] + 1, token))
        else:
            pos = a + sum(p < a for p in indices)
            result.append((pos, pos, token))
    return result


def _repair_block(block, steps, spelling):
    """짝을 확인한 기호와 같은 서술어의 본말·준말만 보완한다."""
    spans = list(reference_style._sentence_spans(block))
    aligned = len(steps) == len(spans)
    edits = []
    offset = 0
    for j, (step, span) in enumerate(zip(steps, spans)):
        idx = block.index(span.raw, offset)
        offset = idx + len(span.raw)
        wanted, desired = _marks(step)
        if wanted and (not j or aligned):
            start = len(span.raw) - len(span.raw.lstrip())
            prefix, first = _prefix(span.raw, start)
            # 숫자·음수·번호와 다른 목록 기호를 건드리지 않는다. 문장 수가 다르면 첫 줄만 본다.
            if (prefix != wanted and first < len(span.raw)
                    and not block[block.rfind("\n", 0, idx + start) + 1:idx + start].strip()
                    and (span.raw[first].isalpha() or (span.raw[first] in _PAIRS and desired
                         and desired[0]["position"] == "시작" and any(_concepts(span))))
                    and (not prefix or prefix.rstrip() == wanted.rstrip()
                         or prefix[0] in _DASHES and wanted[0] in _DASHES)):
                edits.append((idx + start, idx + first, wanted))
        if aligned and spelling and not span.question:
            tail = span.raw[:span.stop].rstrip()
            change = reference_expression.spelling_edit(step, tail)
            if change and (not span.quotes or span.quotes[-1][1] <= len(tail) - len(change[0])):
                old, new = change
                edits.append((idx + len(tail) - len(old), idx + len(tail), new))
        if not aligned or not desired or step.get("adapted_tone"):
            continue
        if not span.quotes:
            edits.extend((idx + a, idx + b, token) for a, b, token in _unmarked_terms(step, desired, span))
            continue
        concepts = list(_concepts(span))
        if len(desired) != len(concepts):
            repairs = _partial_terms(step, desired, span, concepts)
            edits.extend((idx + a, idx + b, token) for a, b, token in repairs)
            continue
        for spec, (left, right, _, pair, role) in zip(desired, concepts):
            if pair != spec["pair"] and role == spec["role"]:
                edits.append((idx + left, idx + left + 1, spec["pair"][0]))
                edits.append((idx + right - 1, idx + right, spec["pair"][-1]))
    # 같은 위치에 따옴표와 글머리가 함께 들어가면 글머리가 항상 바깥이다.
    for a, b, token in reversed(sorted(edits, key=lambda entry: entry[0])):
        block = block[:a] + token + block[b:]
    return block


def restore(text: str, slots: list[dict], *, spelling=True) -> str:
    """짝이 분명한 새 제안에서만 글머리, 개념 강조와 끝말의 표기를 복원한다."""
    flows = [s["flow"]["steps"] for s in slots if s.get("flow") and s.get("action") in ("fill", "replace")]
    if "\u2029" in text or not any(step.get("marks") or (spelling and reference_expression.spelling(step))
                                   for steps in flows for step in steps):
        return text
    rows = reference_style._body_entries(text)
    if len(rows) != len(flows):
        return text
    lines = text.strip().splitlines(keepends=True)
    for row, steps in zip(rows, flows):
        start = row["end_line"] - len(row["lines"])
        # 소제목과 본문이 같은 줄에 있으면 해당 문단은 손대지 않는다.
        if start < 0 or start >= len(lines) or lines[start].strip() != row["lines"][0] or row.get("quote_hook"):
            continue
        stop = row["end_line"]
        block = "".join(lines[start:stop])
        changed = _repair_block(block, steps, spelling)
        lines[start:stop] = changed.splitlines(keepends=True)
    body = "".join(lines)
    if body == text.strip():
        return text
    # 기호를 붙이며 본문 경계나 제목 판독이 바뀌는 경우에도 원래 초안을 유지한다.
    def layout(items):
        return [(r["end_line"], r["heading_template"], r.get("quote_hook")) for r in items]
    if layout(rows) != layout(reference_style._body_entries(body)):
        return text
    return text[:len(text) - len(text.lstrip())] + body + text[len(text.rstrip()):]


def _end(step):
    marker = (step.get("marks") or {}).get("end")
    return marker if isinstance(marker, str) and marker in _ENDINGS else ""


def summary(steps: list[dict]) -> str:
    """문단 안의 문장 순번과 부호를 쓰는 순서를 보여 준다."""
    parts = []
    quoted = False
    for number, step in enumerate(steps, 1):
        prefix, quotes = _marks(step)
        cues = []
        if prefix:
            cues.append(_prefix_cue(prefix))
        if quotes:
            cues.append(_quote_cue(quotes))
            quoted = True
        if end := _end(step):
            cues.append(f"끝 부호 {end}")
        if cues:
            parts.append(f"{number}번째 문장 " + " → ".join(cues))
    if quoted:
        parts.append("내 기록에 맞는 개념만 해당 따옴표로 묶고 없는 개념이나 대화는 만들지 않는다.")
    return " / ".join(parts)


def differences(expected: list[dict], actual: list[dict]) -> list[tuple[str, int]]:
    """같은 자리에 있던 기호의 소실과 모양 변화만 강하게 본다. 문법·반복은 약한 단서다."""
    if not expected or not actual:
        return []
    if len(expected) != len(actual):
        # 문장이 합쳐져도 문단 첫 기호와 개념 강조가 통째로 빠졌는지는 알 수 있다.
        first = _marks(expected[0])[0]
        issues = [("1번째 문장 " + _prefix_cue(first), 2)] if first and first != _marks(actual[0])[0] else []
        left = [q for step in expected if not step.get("adapted_tone") for q in _marks(step)[1]]
        if len(left) >= 2 and not any(_marks(step)[1] for step in actual):
            issues.append(("문단의 개념 따옴표 " + _quote_cue(left), 2))
        return issues
    found = []
    for n, (want, got) in enumerate(zip(expected, actual), 1):
        prefix, left = _marks(want)
        actual_prefix, right = _marks(got)
        label = f"{n}번째 문장 "
        if prefix and prefix != actual_prefix:
            found.append((label + _prefix_cue(prefix), 2))
        if (end := _end(want)) and end != _end(got) and not want.get("adapted_tone"):
            found.append((label + "끝 부호 " + end, 2))
        if not left or left == right or len(right) > len(left) or want.get("adapted_tone"):
            continue
        lost = len(left) > len(right) or any(
            x["pair"] != y["pair"] or x["position"] != y["position"] for x, y in zip(left, right))
        found.append((label + "개념 따옴표 " + _quote_cue(left), 2 if lost else 1))
    return found
