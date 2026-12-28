"""사용자가 고른 글 한 편에서 서술 순서와 호흡만 읽는다."""

import re
from typing import Iterator, NamedTuple, Optional


def _final(offset: int) -> str:
    """같은 받침을 가진 완성형 글자만 담은 문자 집합."""
    return "[" + "".join(chr(code) for code in range(0xAC00 + offset, 0xD7A4, 28)) + "]"


_N, _L, _B, _SS = _final(4), _final(8), _final(17), _final(20)
_LINE_END = re.compile(
    r'(?:[.!?…。！？]|' + _B + r'(?:니다|니까)|(?:' + _SS + "|" + _N + r')다|[어아해예네세]요|죠|'
    r'는다|이다|있다|없다|같다)'
    r'$'
)
_SENTENCE_MARK = re.compile(
    r'(?P<quote>“[^“”]*”|‘[^‘’]*’|「[^「」]*」|『[^『』]*』|(?<![A-Za-z0-9])"[^"]*"'
    r"|(?<![A-Za-z0-9])'(?!\d)[^']{1,80}')"
    r'|(?P<end>[.!?…。！？]+)["\'”’」』)\]]*|(?P<wrap>\n)'
)
_EDGE_MARK = re.compile(r"^[\W_]+|[\W_]+$")
# 제목만 있는 줄과, 제목 뒤에 본문이 이어지는 줄을 함께 다룬다.
_HEADING = re.compile(
    r"(?P<bracket>\[[^\[\]]{1,80}\]|【[^【】]{1,80}】|<[^<>]{1,80}>|〈[^〈〉]{1,80}〉)(?:\s+|$)"
    r"|(?P<hash>#{1,6})\s+(?P<title>\S.*)$"
)
_HEADING_QUOTE = re.compile(
    r'''"[^"\n]+"|“[^“”\n]+”|'[^'\n]+'|‘[^‘’\n]+’|「[^「」\n]+」|『[^『』\n]+』'''
)
_NUMBERED_HEADING = re.compile(
    r"^(?P<marker>[0-9]{1,2}[.)]|\([0-9]{1,2}\)|(?:첫째|둘째|셋째|넷째)[,.:]?)\s+(?=\S)"
    r"|^(?P<symbol>[①-⑳■▪◆▶•])\s*(?=\S)"
)
_INDEX_LINE = re.compile(r"[0-9]{2}")
_TITLE_SENTENCE = re.compile(r"(?:[.!?…。！？]|" + _B + r"(?:니다|니까)|" + _SS + r"다|[어아해예네세]요|죠)$")
_DIALOGUE_FOLLOWS = re.compile(
    r"^(?:라고|하고|라며)\s|^[^.!?]{0,26}(?:물었|답했|되물었|말했|외쳤|불렀|속삭였)[가-힣]*[.!?]?(?:\s|$)"
)
_DANGLING_TAIL = re.compile(
    r"(?:,|에서|으로|로|을|를|이|가|은|는|의|와|과|고|며|면서|서|면|지만|는데|은데|ㄴ데|하는|한|된|있는|없는|위한|통해|따라|대해)$"
)
_HEADING_STYLE_LABEL = {
    "bracket": '대괄호·꺾쇠 형식([…])',
    "quote": '따옴표 형식("…" / “…”)',
    "numbered": '번호 형식(1. …)',
    "plain": '괄호 없는 짧은 한 줄 형식',
}
_HEADING_STYLE_INLINE = {
    "bracket": "대괄호 소제목 한 줄",
    "quote": "따옴표 소제목 한 줄",
    "numbered": "번호 소제목 한 줄",
    "plain": "짧은 소제목 한 줄",
}
_INITIALS = re.compile(r"[A-Za-z]\.[A-Za-z]$")


def _predicate(stems: str) -> re.Pattern:
    return re.compile(
        r"(?:" + stems + r")(?:습니다|었습니다|았습니다|었어요|았어요|었다|았다|"
        r"어요|아요|예요|네요|죠|다|요|어|아|네|음)?$"
    )


# 문장 머리의 전환과 문장 끝 서술어를 따로 본다. 글 소재나 문항 정보는 쓰지 않는다.
_LEADS = (
    ("reflection", re.compile(r"^(?:돌이켜\s?보면|되돌아\s?보니|돌아보니)(?:\b|,)")),
    ("future", re.compile(r"^(?:앞으로는|앞으로도|향후(?:에는)?|다음번에는|다음에는)(?:\b|,)")),
    ("result", re.compile(r"^(?:그 결과|그러고 나서 달라진 점은|결과적으로)(?:\b|,)")),
    ("observation", re.compile(r"^(?:지켜보니|살펴보니|나중에 보니|다시 보니|눈에 띈 것은)(?:\b|,)")),
    ("choice", re.compile(r"^(?:고민 끝에|여러 방법 중|두 가지 중|대신에?)(?:\b|,)")),
    ("motive", re.compile(r"^(?:계기는|이유는|관심을 갖게 된 건|제게 중요했던 건)(?:\b|,)")),
)
_PROCESS_LEAD = re.compile(r"^(?:그 과정에서|시행착오 끝에|몇 차례|처음에는)(?:\b|,)")
_FIRST_PERSON = re.compile(r"\b(?:저는|제가|나는|내가)\b")
_SELF = re.compile(r"\b(?:저|나)(?:는|도|를|의|에게|만|와|부터)\b|\b(?:제|내)(?:가|게)?\b")
# ‘제가 만든 것을 동료가 옮겼다’처럼 뒤에 다른 주어가 오면 본인 행동으로 보지 않는다.
_OTHER_SUBJECT = re.compile(
    r"\b(?:제가|내가)\s.*?(?<!같)(?<!많)(?<!깊)(?<!없)(?<!높)(?<!굳)(?<!일일)(?:이|가|께서)\s"
)
_UNKNOWN_REASON = re.compile(r"(?:모르겠|모릅|모른|몰랐|알 수 없)[가-힣]*$")
_SCENE = re.compile(
    r"(?:^|\s)(?:어느 날|그날|지난겨울|이른 아침|첫날|한밤중|"
    r"(?:처음|막)\s[^,.!?]{1,25}(?:했을|갔을|들어섰을) 때)(?:에는|에|은)?(?:\b|,)"
    r"|(?:에|에서)(?:는|도)?\s[^,.!?]{0,34}(?:들렸|(?<!선)보였|펼쳐져 있|놓여 있|서 있|막혀 있|열려 있)"
    r"|(?:문을 열자|들어가자|눈앞에)"
)
_ONGOING = re.compile(
    r"(?:^|\s)(?:창밖|문밖|밖|위|앞|옆|뒤|아래|곁|벽|길|책상|식탁|바닥|마당|골목|복도|창가)"
    r"에서?(?:는|도)?\s[^,.!?]{0,34}고 있었"
)
_PREDICATES = (
    ("future", _predicate(r"(?:(?<!못)(?<!못 )하|(?<!안 )(?<!안)되|보|가|살피|지키|이어가|남기|돕|삼|쓰|"
                          r"만들|배우|찾|읽|묻|듣|나누|줄이|높이|지 않)겠|"
                          r"고 싶(?!었)|고자 (?:합니|한)|려고? (?:합니|한)|"
                          r"계획(?:입니|이(?!었))|" + _L + r" (?:생각|예정)(?:입니|이(?!었))|"
                          r"(?:할|갈|볼|만들|남길|배울|지킬|살필|찾을) 것(?:입니|이(?!었))")),
    ("result", _predicate(r"(?:늘|줄)었|(?:늘어|줄어)들었|(?:높아|낮아|달라|짧아|가벼워)졌|"
                          r"사라졌|해소됐|늘렸|줄였|높였|낮췄|"
                          r"(?:개선|증가|감소|단축|완료|달성|통과|성공|실패)[했됐]|"
                          r"(?:채택|선정)됐|수 있게 됐|마칠 수 있")),
    ("motive", _predicate(r"관심이 생겼|관심을 (?:가졌|갖게 됐)|"
                          r"(?:직무|업무|분야|직군|회사|직종|직렬|부문|부서|팀)에 지원했|"
                          r"(?:고 싶은|고 싶다는|려는) 마음(?:이|은) [^.!?]{0,48}생겼|"
                          r"(?:매력|흥미|의미)를 느꼈|시작한 이유(?:입니|였)|"
                          r"려고 시작했|고 싶었|(?:중요|필요)하다고 (?:생각했|생각합니|느꼈)|"
                          r"다는 생각(?:입니|이)|이라 생각(?:했|합니)|고자 했|계기가 됐")),
    ("reflection", _predicate(r"배웠|깨달았|(?<!뒤를 )돌아봤|느꼈|실감했|"
                              r"(?:알|이해하|배우|깨닫)게 됐|(?:것을|점을|사실을|다는 걸) 알았|"
                              r"교훈(?:으로 남았|을 얻었)|생각이 들었")),
    ("choice", _predicate(r"결정했|선택했|결단했|채택했|선정했|(?<![가-힣])택했|판단했|골랐|(?<![가-힣])정했|"
                          r"기로 (?:했|합니)")),
    ("process", _predicate(r"해 ?봤|시도했|비교했|시험했|"
                           r"(?:반복|조정|수정|보완|검증)했|"
                           r"해 나갔|바꿔 봤")),
    ("observation", _predicate(r"(?<!선)보였|들렸|눈에 띄었|확인했|살펴봤|지켜봤|"
                               r"발견했|관찰했|포착했|드러났|알아차렸|알아챘|눈에 들어왔|두드러졌")),
    ("space", _predicate(r"(?:조용히|말없이)\s[^.!?]{0,24}(?:남았|남아 있|이어졌|놓여 있)")),
    ("scene", _predicate(r"놓여 있|서 있|막혀 있|열려 있|쌓여 있|붙어 있|적혀 있|잠겨 있|"
                         r"한창이었|들어섰|(?<!어)울렸")),
    # ‘수가 적었다’는 양이고, ‘순서를 적었다’는 행동이다.
    ("action", _predicate(r"맡았|열었|나눴|만들었|(?<![이가은는도장무우] )(?<![가-힣])적었|"
                          r"(?:써|읽어|물어|찾아) ?봤|그렸|옮겼|(?<![애힘])썼|"
                          r"바꿨|고쳤|붙였|찍었|(?<!저)(?<!머)물었|직접 찾아갔|방문했|나섰|모았|(?<!되)찾았|읽었|세웠|"
                          r"닦았|건넸|보냈|꺼냈|치웠|접었|[을를] 걸었|"
                          r"(?:작성|기록|정리|제안|공유|분류|발송|변경|측정|전달|배치|시연|우회|이관|"
                          r"설계|준비|점검|수집|제작|설치|적용|연습|진행|수선|수리|수정|구현|운영|수행|개발|분석|배포|교체|편집|재구성)했")),
)
_FULL_FORMS = (("하였", "했"), ("되었", "됐"), ("보았", "봤"))
_SPOKEN = re.compile(
    r'(?:“[^“”]*?|(?<![A-Za-z0-9])"[^"]*?|「[^「」]*?)(?:[.!?…][”"」]|[다요까죠자][”"」]\s?(?:라고|하고|고|라며|며)(?=\s))'
)
# 같은 단서라도 글 앞·가운데·끝에 나오면 독자가 읽는 역할이 달라진다.
_OPEN = {
    "question": ("질문", "질문으로 시작"),
    "separate": ("따로 둔 한 줄", "한 줄을 따로 떼어 시작"),
    "perspective": ("관점", "자신의 생각을 먼저 밝힘"),
    "summary": ("경험 요약", "어떤 경험인지 먼저 짚음"),
    "time": ("당시 상황", "언제 있었던 일인지 먼저 짚음"),
    "self": ("나의 이야기", "나에 관한 말로 시작"),
    "topic": ("주제", "주제를 먼저 밝힘"),
    "past": ("지난 일", "지난 일을 꺼내며 시작"),
    "scene": ("장면", "구체적인 장면으로 시작"),
    "motive": ("이유와 관점", "이해나 동기로 시작"),
    "action": ("행동", "행동으로 시작"),
    "own_action": ("행동", "본인 행동으로 시작"),
    "result": ("결과", "변화나 결과로 시작"),
    "observation": ("관찰", "관찰로 시작"),
    "reflection": ("돌아봄", "돌아본 생각으로 시작"),
    "choice": ("선택", "선택으로 시작"),
    "process": ("과정", "시도 과정으로 시작"),
    "future": ("앞으로의 방향", "앞으로의 방향으로 시작"),
}
_UNKNOWN_OPEN = "도입 방식이 뚜렷하지 않음"
_UNKNOWN_CLOSE = "끝맺음 방식이 뚜렷하지 않음"
_MIDDLE = {
    "scene": "상황을 보여 줌",
    "motive": "이유나 관점을 밝힘",
    "choice": "선택과 판단을 풀어냄",
    "process": "시도와 과정을 이어감",
    "action": "행동을 보여 줌",
    "own_action": "본인 행동을 짚음",
    "result": "변화나 결과를 짚음",
    "observation": "관찰을 덧붙임",
    "reflection": "경험을 돌아봄",
    "future": "앞으로의 방향을 덧붙임",
}
_CLOSE = {
    "reflection": ("돌아봄", "경험을 돌아보며 마무리"),
    "observation": ("관찰", "관찰을 남기며 마무리"),
    "future": ("앞으로의 방향", "앞으로의 방향을 내다보며 마무리"),
    "space": ("여운", "장면에 여운을 남기며 마무리"),
    "short_end": ("짧은 끝맺음", "짧은 문장으로 마무리"),
    "result": ("결과", "확인한 변화에서 마무리"),
    "scene": ("장면", "장면을 남기며 마무리"),
    "action": ("행동", "행동을 짚으며 마무리"),
    "own_action": ("행동", "본인 행동을 짚으며 마무리"),
    "choice": ("선택", "선택을 짚으며 마무리"),
    "process": ("과정", "시도 과정에서 마무리"),
    "motive": ("이유와 관점", "이유나 관점을 짚으며 마무리"),
}


_EVENTS = ("scene", "action", "own_action", "process", "observation")
_POLITE = re.compile(_B + r"(?:니다|니까)$")
_SPOKEN_CUE = "오간 말을 따옴표로 옮김"


def _ends_line(line: str) -> bool:
    # 끝에서만 맞는 정규식이다. 닫는 부호를 걷고 가장 긴 어미 세 글자만 본다.
    text = line.rstrip("\"'”’」』)]")
    return bool(_LINE_END.search(text, max(0, len(text) - 3)))


class _Heading(NamedTuple):
    style: str
    template: str
    chars: int


_NO_HEADING = _Heading("", "", 0)
_QUOTE_SEPARATOR = re.compile(r"\s*(?:(?:[,·/|:–-]|와|과|및)\s*)?")


def _quote_template(line: str) -> str:
    if len(line) > 58:
        return ""
    parts = []
    pos = 0
    while quote := _HEADING_QUOTE.match(line, pos):
        parts.append(quote[0][0] + "소제목" + quote[0][-1])
        pos = quote.end()
        if pos == len(line):
            return "".join(parts)
        separator = _QUOTE_SEPARATOR.match(line, pos)
        parts.append(separator[0])
        pos = separator.end()
    return ""


def _title_template(title: str) -> str:
    numbered = _NUMBERED_HEADING.match(title)
    return (numbered[0] if numbered else "") + "소제목"


def _marked_heading(line: str) -> tuple[_Heading, str]:
    match = _HEADING.match(line)
    if not match:
        return _NO_HEADING, line
    wrapped = match["bracket"]
    if wrapped:
        template = wrapped[0] + _title_template(wrapped[1:-1].strip()) + wrapped[-1]
    else:
        template = match["hash"] + " " + _title_template(match["title"])
    return _Heading("bracket", template, len(match[0].rstrip())), line[match.end():]


def _standalone_heading(line: str, *, next_line: str, prev_ended: bool) -> _Heading:
    """본문 문장과 줄바꿈을 제외하고, 제목의 표기만 남긴다."""
    if not prev_ended or not next_line or not 1 <= len(line) <= 58:
        return _NO_HEADING
    template = _quote_template(line)
    if template and not _DIALOGUE_FOLLOWS.match(next_line):
        return _Heading("quote", template, len(line))
    numbered = _NUMBERED_HEADING.match(line)
    if numbered and not _TITLE_SENTENCE.search(line):
        return _Heading("numbered", _title_template(line), len(line))
    if (3 <= len(line) <= 38 and any(c.isalpha() for c in line) and _ends_line(next_line)
            and not (_ends_line(line) or _DANGLING_TAIL.search(line) or _TIME.fullmatch(line))):
        if dash := re.match(r"(--|[-–—―])([ \t]*)(?=[가-힣a-zA-Z])", line):
            return _Heading("plain", dash[1] + (" " if dash[2] else "") + "소제목", len(line))
        return _Heading("plain", "짧은 한 줄 소제목", len(line))
    return _NO_HEADING


def _structured_paragraphs(answer: str) -> list[dict]:
    """각 본문 문단과 그 문단 바로 앞에 붙은 소제목 형식·길이를 함께 추출한다."""
    raw_lines = [ln.strip() for ln in answer.strip().replace("\u2029", "\n\n").splitlines()]
    blank_blocks = re.split(r"\n{2,}", "\n".join(raw_lines))
    # 빈 줄로 나뉜 본문에서는 문장마다 줄을 바꿔도 한 문단으로 읽는다.
    respect_blank_blocks = sum(
        any(not (_HEADING.fullmatch(ln) or _quote_template(ln) or _INDEX_LINE.fullmatch(ln))
            for ln in block.splitlines())
        for block in blank_blocks
    ) >= 2

    def _is_full_paragraph_line(text: str) -> bool:
        return len(text) >= 120 and sum(1 for _ in _sentences(text)) >= 2

    entries: list[dict] = []
    lines: list[str] = []
    end_line = 0
    pending = _NO_HEADING
    heading_text = pending_index = ""
    prev_ended = True
    next_lines = [""] * len(raw_lines)
    following = ""
    for idx in range(len(raw_lines) - 1, -1, -1):
        next_lines[idx] = following
        following = raw_lines[idx] or following

    def flush():
        nonlocal pending, pending_index, heading_text
        if lines:
            entries.append({
                "text": " ".join(lines),
                "lines": lines.copy(),
                "end_line": end_line,
                "heading_style": pending.style,
                "heading_chars": pending.chars,
                "heading_template": pending.template,
                "heading_text": heading_text,  # 기기 안에서 본문과 대조한 뒤 버린다.
            })
            lines.clear()
            pending = _NO_HEADING
            heading_text = pending_index = ""

    for idx, line in enumerate(raw_lines):
        if not line:
            flush()
            prev_ended = True
            continue
        adjacent = idx > 0 and bool(raw_lines[idx - 1])
        if _INDEX_LINE.fullmatch(line):
            flush()
            pending_index = line
            if pending.style and adjacent:
                plain = pending.style == "plain"
                template = "소제목" if plain else pending.template
                pending = _Heading("numbered" if plain else pending.style, f"{template} + {line}", pending.chars + len(line))
                pending_index = ""
            prev_ended = True
            continue
        heading, rest = _marked_heading(line)
        if not heading.style:
            next_line = next_lines[idx]
            if idx + 1 < len(raw_lines) and _INDEX_LINE.fullmatch(raw_lines[idx + 1]):
                next_line = next_lines[idx + 1]
            heading = _standalone_heading(
                line, next_line=next_line, prev_ended=prev_ended
            )
            if heading.style == "quote" and pending.style and not lines:
                heading = _NO_HEADING
            elif heading.style:
                rest = ""
        should_split_line = (
            _ends_line(lines[-1])
            and not (_quote_template(lines[-1]) and _DIALOGUE_FOLLOWS.match(line))
            and (not respect_blank_blocks or (_is_full_paragraph_line(" ".join(lines)) and _is_full_paragraph_line(line)))
        ) if lines else False
        if lines and (heading.style or should_split_line):
            flush()
        if heading.style:
            pending = heading
            heading_text = line[:len(line) - len(rest)].strip()
            if pending_index:
                template = "소제목" if heading.style == "plain" else heading.template
                style = "numbered" if heading.style == "plain" else heading.style
                pending = _Heading(style, f"{pending_index} + {template}", len(pending_index) + heading.chars)
                pending_index = ""
        elif pending_index:
            pending = _Heading("numbered", pending_index, len(pending_index))
            pending_index = ""
        if rest:
            lines.append(rest)
            end_line = idx + 1
        prev_ended = not rest or _ends_line(rest)
    flush()

    if (len(raw_lines) >= 2 and not raw_lines[1] and entries
            and (template := _quote_template(raw_lines[0]))
            and entries[0]["heading_template"] == template
            and not any(entry["heading_style"] for entry in entries[1:])):
        # 첫 줄만 인용부호로 따로 떼고 나머지는 본문이면 소제목 대신 한 줄 훅이다.
        entries[0].update(heading_style="", heading_chars=0, heading_template="", heading_text="")
        entries.insert(0, {"text": raw_lines[0], "lines": [raw_lines[0]], "end_line": 1,
                           "heading_style": "", "heading_chars": 0, "heading_template": "", "quote_hook": True})
    return entries


def _body_entries(answer: str) -> list[dict]:
    return [entry for entry in _structured_paragraphs(answer) if any(c.isalnum() for c in entry["text"])]


def reading_ends(answer: str) -> list[int]:
    """나란히 보기에는 원문을 더 싣지 않고 추출 때 쓴 문단별 마지막 줄 번호만 준다."""
    return [entry["end_line"] for entry in _body_entries(answer)]


def _paragraphs(answer: str) -> tuple[list[str], int]:
    """본문 문단과, 뒤에 본문이 딸린 소제목 수를 돌려준다."""
    entries = _structured_paragraphs(answer)
    return [e["text"] for e in entries], sum(1 for e in entries if e["heading_style"])


class _SentenceSpan(NamedTuple):
    raw: str
    stop: int  # 끝 부호 직전. 인용 구간과 함께 raw 안의 위치다.
    quotes: list[tuple[int, int]]
    question: bool


def _sentence_spans(paragraph: str) -> Iterator[_SentenceSpan]:
    """문장과 인용 경계를 한 번에 정한다. 원문과 위치는 기기 안에서만 읽는다."""
    start = 0
    quotes = []
    for mark in _SENTENCE_MARK.finditer(paragraph):
        index = mark.start()
        if mark.group("quote") is not None:
            quotes.append((index - start, mark.end() - start))
            continue
        end = mark.group("end") or ""
        if mark.group("wrap") and (
                not _ends_line(paragraph[start:index].rstrip())
                or (_quote_template(paragraph[start:index].strip())
                    and _DIALOGUE_FOLLOWS.match(paragraph[mark.end():]))):
            continue
        if end == ".":
            if 0 < index < len(paragraph) - 1:
                # 소수점과 영문 약어 안의 마침표를 문장 경계로 세지 않는다.
                left, right = paragraph[index - 1], paragraph[index + 1]
                if left.isascii() and right.isascii() and left.isalnum() and right.isalnum():
                    continue
                if index >= 3 and _INITIALS.fullmatch(paragraph, index - 3, index):
                    continue
            if paragraph[start:index].strip().isdecimal():
                continue
        sentence = paragraph[start:mark.end()]
        if any(char.isalnum() for char in sentence):
            yield _SentenceSpan(sentence, index - start, quotes, any(char in "?？" for char in end))
        start = mark.end()
        quotes = []
    sentence = paragraph[start:]
    if any(char.isalnum() for char in sentence):
        yield _SentenceSpan(sentence, len(sentence), quotes, False)


def _sentences(paragraph: str) -> Iterator[tuple[int, str, bool]]:
    """길이, 인용을 뺀 문장, 묻는 문장인지를 차례로 돌려준다."""
    for span in _sentence_spans(paragraph):
        start = 0
        unquoted = []
        for left, right in span.quotes:
            unquoted.append(span.raw[start:left])
            start = right
        unquoted.append(span.raw[start:span.stop])
        yield len("".join(span.raw.split())), " ".join(unquoted).strip(), span.question


# 한 문장 안에서 시제보다 구체적인 관계가 드러나는 경우만 쓴다.
# 첫머리와 마지막 서술어를 함께 본다. 단독 '보니', '시작', '지원'은 단서가 약하다.
_JOINED_VIEW = re.compile(
    r"(?:살피니|대조하니|비교하니|확인하니|들여다보니|살펴보니|분석해 보니|세어\s?보니|"
    r"(?:살펴|살펴서|다시|돌려|읽어|맞춰|훑어|들어|따져|모아|놓고|세워|열어|비교해|확인해|집계해)\s?보니)"
    r"(?:까)?(?:\s|,)"
)
_WHY = re.compile(
    r"(?:지원(?:하게 된|한|하는|하려는)|(?:선택|결심|희망|지망)한|고른|옮기려는|맡고 싶은)\s*(?:이유|계기)"
    r"|(?:지원|관심|직무|선택|희망|지원서)[^.!?]{0,28}(?:이유|계기)는[, ]"
)
_REASON_END = _predicate(r"(?:때문|계기)(?:입니|이었|였|이)|(?:지원|지망)했")
_PLAN_END = _predicate(r"[가-힣]겠|(?:계획|예정|목표)(?:입니|이)")
_FUTURE_AT = re.compile(r"(?:^|\s)(?:입사|합류|채용|배치)(?:하면|한다면|된다면|\s?후|\s?뒤)")
_INSIGHT = _predicate(
    r"(?:생각|판단|확신|예상|믿음)(?:이|은|도) (?:틀렸|잘못됐|달라졌|바뀌었)"
    r"|그제야 (?:알았|이해했)|(?:뒤늦게|나중에야|비로소) (?:알았|깨달았|이해했)"
)
_TIME_CHANGE = re.compile(
    r"(?:\d+\s*(?:분|시간|일|주|달|개월|년)|"
    r"(?:한|두|세|네|다섯|여섯|몇|이|삼|사|오)\s*(?:시간|일|주|달|개월|년)|하루|이틀|사흘|일주일|일년)"
    r"\s*만에(?:\s|,)"
)
_UNUSUAL = re.compile(r"(?:^|\s)(?:유독|유난히|이상하게도|공통적으로|특이하게도)(?:\s|,)")
_STATE = _predicate(r"남아 있|빠져 있|비어 있|몰려 있|달랐|많았|적었|같았|잦았|빨랐")
_NEW_OUTCOME = _predicate(r"(?:기 시작했|해 주셨|돌아왔|끝났|해냈|달라졌|이뤘|되찾았|회복됐|회복했|되살렸|되살아났)")
_SENSE = re.compile(r"(?:새벽|아침|저녁|오전|오후|마감|교대|정오|자정|퇴근|출근|문을 열|비가|눈이|그날)")
_AT_PLACE = re.compile(r"(?:에서|에는|앞에|뒤에|사이에|옆에|아래|바닥|위에|곁에|건너편|사방)")
_SIGHT = re.compile(r"(?:계셨|서 있었|모여 있었|가득했|늘어져 있었|고 있었|쥔 채|서성였|붐볐|깜빡였|가득 찼|들고 있었|서성이고 있|뒤엉켜 있|어긋나 있|매달려 있)")
_INDIRECT_CHOICE = _predicate(r"겠다고 (?:말씀드렸|말했|답했|밝혔)")


# 지원한 직무와, 다른 사람의 업무를 지원한 일을 가른다.
_APPLIED = _predicate(r"(?:지망|지원)(?:했|하게 됐)|꿈꾸게 됐|되고 싶어졌|기로 마음먹었")
_INTEREST = re.compile(r"(?:이끌려|끌려|(?:매력|관심|흥미|보람|재미|의미)[을를]\s*느껴|일하고 싶어|일을 하고 싶어)")
_APPLIED_TO = re.compile(r"(?:에|으로|로) (?:지원|지망)(?:했|하게 됐)")
_SUPPORTS = re.compile(r"[을를] 지원(?:했|하게 됐)")
_DIRECT_SPEECH = re.compile(r"^(?:라며|라고|하고|며|고)\s|(?:^|\s)(?:라며|라고)\s")


def _opening_signal(head: str, tail: str) -> Optional[str]:
    if _FUTURE_AT.search(head) and _PLAN_END.search(tail) and not _UNKNOWN_REASON.search(tail):
        return "future"
    if _UNKNOWN_REASON.search(tail):
        return None
    if _WHY.search(head) and (_REASON_END.search(tail) or re.search(r"(?:고 싶어서|기 위해서|있어서|없어서)(?:입니다|이다|예요)$", tail)):
        return "motive"
    if _APPLIED.search(tail) and not _SUPPORTS.search(tail) and (
            _APPLIED_TO.search(tail) or _INTEREST.search(head) or "지망" in tail):
        return "motive"
    if _INSIGHT.search(tail):
        return "reflection"
    if _INDIRECT_CHOICE.search(tail) and _FIRST_PERSON.search(head):
        return "choice"
    if _JOINED_VIEW.search(head) or (_UNUSUAL.search(head) and _STATE.search(tail)):
        return "observation"
    if _SENSE.search(head) and ((_AT_PLACE.search(head) and _SIGHT.search(tail)) or _DIRECT_SPEECH.search(head)):
        return "scene"
    if _TIME_CHANGE.search(head) and _NEW_OUTCOME.search(tail):
        return "result"
    return None


def _role(sentence: str, opening: bool) -> Optional[str]:
    head = _EDGE_MARK.sub("", sentence[:100])
    tail = _EDGE_MARK.sub("", sentence[-100:])
    for full, short in _FULL_FORMS:
        tail = tail.replace(full, short)
    lead = next((role for role, cue in _LEADS if cue.search(head)), None)
    if lead == "motive" and _UNKNOWN_REASON.search(tail):
        lead = None
    if opening and lead:
        return lead
    if opening:
        signal = _opening_signal(head, tail)
        if signal:
            return signal
    if opening and tail.endswith(("생각합니다", "생각했습니다", "생각한다", "생각해요")):
        return "perspective"
    for role, cue in _PREDICATES:
        if cue.search(tail):
            if lead and role not in ("reflection", "future", "space"):
                return lead
            if opening and role == "observation" and _SCENE.search(head):
                return "scene"
            if role == "action" and _FIRST_PERSON.search(head) and not _OTHER_SUBJECT.search(head):
                return "own_action"
            return role
    if lead:
        return lead
    if _SCENE.search(head) or (_ONGOING.search(head) and not _SELF.search(head)):
        return "scene"
    if _PROCESS_LEAD.search(head):
        return "process"
    return None


# 구체적인 동작이 잡히지 않을 때에도 분명한 문장 형식은 남긴다.
# 예시 속 직무나 사물은 쓰지 않는다. 추정한 주체나 배경을 지원자에게 옮기지 않는다.
_TIME = re.compile(
    r"(?:^|\s)(?:[가-힣]{1,9}\s?시절|[0-9가-힣]{1,5}\s?학년|[0-9가-힣]{1,5}\s?학기|"
    r"(?:지난|재작년|올해|작년|당시|어린 시절|어릴 때|입학 후|군 복무|학창 시절)|"
    r"(?:19|20)\d{2}년|\d{1,2}월|[가-힣]{1,15}(?:하던|했을|였을|맡던|다닐|다니던|이던|이었을) 때)"
    r"(?=\s|$|[.,에은는이였부중당과도])"
)
_TOPIC = re.compile(r"(?:^|\s)\S{1,25}[은는]\s")
_INTRO_SELF = re.compile(r"^(?:저는|제가|저의|나는|내가|나의|제게|저에게|제|내)\s")
_RECOUNT = re.compile(r"(?:경험|기회|\s일|\s적)(?:이|도|은|을)?\s*(?:있었|있|했|한 바 있)(?:습니다|어요|다)$")
_PAST = re.compile(_SS + r"(?<![있겠])(?:습니다|어요|다)$")


def _opening_form(sentence: str, paragraph: str, question: bool) -> Optional[str]:
    """어미만으로 결과나 주도 여부를 추정하지 않는다."""
    if question:
        return "question"
    if not sentence:
        if paragraph.startswith(('"', "'", "“", "‘", "「", "『")):
            return "separate"
        return None
    head = _EDGE_MARK.sub("", sentence[:72])
    tail = _EDGE_MARK.sub("", sentence[-80:])
    if _UNKNOWN_REASON.search(tail):
        return None
    if re.search(r"(?:지원한 이유입니다|때문입니다|때문이다|동기입니다)$", tail):
        return "motive"
    if re.search(r"(?:여깁니다|믿습니다|중요합니다|필요합니다)$", tail):
        return "perspective"
    if _RECOUNT.search(tail):
        return "summary"
    if _TIME.search(head):
        return "time"
    if tail.endswith(("입니다", "이다")) and _TOPIC.search(head):
        return "topic"
    if re.search(r"(?:경험|계기|시절|과정|상황|사례)(?:입니다|였어요|이었습니다|이 있다|을 했습니다)$", tail):
        return "summary"
    if _INTRO_SELF.match(head) and tail.endswith(("다", "요", "죠")):
        return "self"
    if _PAST.search(tail):
        return "past"
    return None


def _runs(values: Iterator[str]) -> list[str]:
    runs: list[str] = []
    for value in values:
        if not runs or value != runs[-1]:
            runs.append(value)
    return runs


def _length_flow(lengths: list[int], unit: str, minimum_gap: int) -> str:
    shortest, longest = min(lengths), max(lengths)
    spread = longest - shortest
    if spread < max(minimum_gap, shortest // 3):
        return f"{unit} 길이가 고름"
    lower, upper = shortest + spread // 3, longest - spread // 3
    positions = [
        "짧게" if length <= lower else "길게" if length >= upper else "중간 길이로"
        for length in lengths
    ]
    flow = positions if len(positions) <= 5 else _runs(iter(positions))
    if len(flow) > 5:
        flow = flow[:2] + ["…"] + flow[-2:]
    return f"{unit} " + " → ".join(flow)


def _rhythm(paragraphs: list[int], sentences: list[int]) -> str:
    if not paragraphs:
        return "호흡을 가늠하기 어려움"
    if len(paragraphs) == 1:
        paragraph_flow = "한 문단에 이어 씀"
    else:
        unit = "두 문단" if len(paragraphs) == 2 else "서너 문단" if len(paragraphs) <= 4 else "여러 문단"
        paragraph_flow = _length_flow(paragraphs, unit, 16)
    sentence_flow = _length_flow(sentences, "문장", 8) if len(sentences) > 1 else "한 문장"
    return f"{paragraph_flow} · {sentence_flow}"


def _sentence_beat(chars: int) -> str:
    if chars <= 18:
        return "짧게"
    if chars <= 34:
        return "보통"
    return "길게"


def _beats(lengths: list[int], counts: list[int]) -> str:
    """내용을 되살릴 수 없는 세 구간으로만 리듬을 전한다. 장문은 양 끝만 본다."""
    if len(lengths) < 2 or not counts:
        return ""

    if len(lengths) > 14 or len(counts) > 6:
        return f"첫 문장은 {_sentence_beat(lengths[0])}, 끝 문장은 {_sentence_beat(lengths[-1])}."
    lines = []
    index = 0
    for count in counts:
        lines.append("·".join(_sentence_beat(v) for v in lengths[index:index + count]))
        index += count
    return "문장 호흡은 " + " / ".join(lines) + "."


def _outline(roles: list[Optional[str]], sentences: list[int]) -> tuple[str, list[str]]:
    opening = roles[0] if roles else None
    closing = roles[-1] if len(roles) > 1 else None
    middle = _runs(role for role in roles[1:-1] if role is not None and role in _MIDDLE)
    if middle and middle[0] == opening:
        middle.pop(0)
    if middle and middle[-1] == closing:
        middle.pop()

    if (closing is None and len(sentences) >= 3 and (opening or middle)
            and sentences[-1] <= 16 and sentences[-1] * 2 <= sentences[-2]):
        closing = "short_end"
    start = _OPEN.get(opening) if opening else None
    end = _CLOSE.get(closing) if closing else None
    if start and end and start[0] != end[0]:
        title = f"{start[0]}에서 {end[0]}까지"
    elif start:
        title = f"{start[0]}에서 시작"
    elif end:
        title = end[1]
    else:
        title = "글의 흐름 참고"

    steps = [start[1] if start else _UNKNOWN_OPEN] if roles else []
    if len(middle) <= 5:
        steps.extend(_MIDDLE[role] for role in middle)
    else:
        steps.extend(_MIDDLE[role] for role in middle[:2])
        steps.append("전개가 더 이어짐")
        steps.extend(_MIDDLE[role] for role in middle[-2:])
    if end:
        steps.append(end[1])
    elif len(roles) > 1:
        steps.append(_UNKNOWN_CLOSE)
    return title, steps


def _ending(sentence: str) -> Optional[str]:
    tail = _EDGE_MARK.sub("", sentence[-20:])
    if _POLITE.search(tail):
        return "polite"
    if tail.endswith(("요", "죠")):
        return "spoken"
    return "plain" if tail.endswith("다") else None


def _voice(texts: list[str], roles: list[Optional[str]], lengths: list[int], questions: list[bool],
           counts: list[int], headings: int, spoken: bool) -> list[str]:
    """글에서 바로 확인되는 짜임과 말투만 고르고, 기준에 못 미치면 비워 둔다."""
    cues: list[str] = []
    total = len(texts)
    if questions and questions[0]:
        cues.append("묻는 문장으로 시작")
    elif total > 1 and lengths[0] <= 22 and lengths[1] >= lengths[0] * 2 and roles[1] in _EVENTS:
        cues.append("짧은 첫 문장 뒤에 사건을 풀어 씀")
    if any(questions[1:]):
        cues.append("묻는 문장으로 끝남" if questions[-1] else "사이에 묻는 문장을 둠")
    if spoken:
        cues.append(_SPOKEN_CUE)
    if total >= 3:
        selves = sum(bool(_SELF.search(text)) for text in texts)
        seen = sum(role in ("scene", "observation", "space") for role in roles)
        if selves >= 3 and selves * 3 >= total * 2:
            cues.append("나를 드러내어 말함")
        elif not selves and seen >= 2 and seen * 2 >= total:
            cues.append("나를 앞세우지 않고 본 것을 적음")
    if total >= 2:
        endings = [_ending(text) for text in texts]
        for ending, cue in (("spoken", "해요체로 말함"), ("plain", "한다체로 적음")):
            if endings.count(ending) >= 2 and endings.count(ending) * 5 >= total * 4:
                cues.append(cue)
    if headings >= 2:
        cues.append("소제목으로 나눔")
    elif len(counts) >= 3 and min(counts[1:-1]) >= 2:
        # 모든 줄이 한 문장인 글은 문단을 따로 떼어 둔 것이 아니다.
        if counts[0] == counts[-1] == 1:
            cues.append("첫 문장과 끝 문장을 따로 떼어 둠")
        elif counts[0] == 1:
            cues.append("첫 문장을 따로 떼어 둠")
        elif counts[-1] == 1:
            cues.append("끝 문장을 따로 떼어 둠")
    if total >= 3:
        typical = sorted(lengths)[total // 2]
        if typical <= 16:
            cues.append("대체로 짧은 문장")
        elif typical >= 60:
            cues.append("대체로 긴 문장")
    return cues[:3]


# 사람이 첫머리를 지정할 때도 글자나 명령을 가져오지 않고 아래 허용 목록만 고른다.
_STARTS = {
    "scene": "그때의 장면", "own_action": "내가 한 일", "observation": "관찰한 단서",
    "choice": "내가 선택한 이유", "result": "확인된 결과", "motive": "지원한 이유",
    "reflection": "돌아본 생각", "future": "앞으로의 계획",
}


def opening_options():
    return [{"value": k, "label": v, "step": _OPEN[k][1]} for k, v in _STARTS.items()]


def checked_opening(value):
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or value not in _STARTS:
        raise ValueError("첫머리를 목록에서 다시 골라 주세요.")
    return value


def _read(answer: str, opening: str = "") -> tuple[dict, list[int], list[int]]:
    roles: list[Optional[str]] = []
    sentences: list[int] = []
    paragraphs: list[int] = []
    texts: list[str] = []
    questions: list[bool] = []
    counts: list[int] = []
    spoken = False
    blocks, headings = _paragraphs(answer)
    for paragraph in blocks:
        paragraph_length = 0
        before = len(sentences)
        spoken = spoken or bool(_SPOKEN.search(paragraph))
        for length, sentence, question in _sentences(paragraph):
            texts.append(sentence)
            questions.append(question)
            role = _role(sentence, opening=not roles)
            if not roles and not role:
                role = _opening_form(sentence, paragraph, question)
            roles.append(role)
            sentences.append(length)
            paragraph_length += length
        if paragraph_length:
            paragraphs.append(paragraph_length)
            counts.append(len(sentences) - before)

    # 문장이 없는 참고 글에는 본문을 억지로 만들지 않는다. 말투는 실제 문장을 기준으로 본다.
    start = checked_opening(opening)
    title, steps = _outline([start] + roles[1:] if start and roles else roles, sentences)
    cues = _voice(texts, roles, sentences, questions, counts, headings, spoken)
    rhythm = " · ".join([_rhythm(paragraphs, sentences)] + cues)
    instructions = (
        "문항과 내 경험 기록을 우선한다. 배열과 호흡, 문장별 말투를 참고하고, "
        "기록에 맞는 단계만 고른다. 사실·인과·출처는 내 기록에 근거하고 문장은 새로 쓴다."
    )
    flow = " → ".join(step for step in steps if step not in (_UNKNOWN_OPEN, _UNKNOWN_CLOSE))
    if start:
        instructions += f" 사용자가 고른 첫머리는 ‘{_STARTS[start]}’다. 근거가 없으면 가장 가까운 내 행동이나 중단 지점에서 시작한다."
    if flow:
        instructions += f" 흐름 참고는 {flow}."
    # 서재의 제목이나 표현을 쓰지 않고, 첫 문장과 마지막 문장의 역할을 한 번씩 지정한다.
    first_role = start or (roles[0] if roles else None)
    if first_role in _OPEN:
        instructions += " 첫 문장에서 보여 줄 핵심은 ‘" + _OPEN[first_role][0] + "’."
        if first_role in {"past", "time", "scene", "summary", "self", "topic"}:
            instructions += " 평소의 직무 소개는 덜어 내고, 사건을 알아볼 구체적인 단서로 연다."
        elif first_role in {"perspective", "reflection", "choice", "motive"}:
            instructions += " 실제로 무엇을 중요하게 봤는지 내 판단부터 한 문장으로 말한다."
    if len(roles) > 1 and roles[-1] in _CLOSE:
        instructions += " 마지막 문장은 ‘" + _CLOSE[roles[-1]][1] + "’에 맞춘다."
        if roles[-1] == "reflection":
            instructions += " 구호를 붙이기보다 앞서 한 선택이 해당 상황에서 어떤 의미였는지 짚는다."
    # 서재 원문 속 숫자와 헷갈리지 않도록 작은 문단 수만 고정된 말로 안내한다.
    sizes = ("한", "두", "세", "네", "다섯", "여섯")
    if 1 <= len(counts) <= len(sizes):
        instructions += f" {sizes[len(counts)-1]} 문단을 기준으로 삼는다."
    beats = _beats(sentences, counts)
    # 화면의 길고 짧음은 한 편 안에서의 상대 비교다. 문장별 안내와 섞어 반대로 읽히지 않게 한다.
    if beats:
        instructions += " " + beats
        if cues:
            instructions += " " + " · ".join(cues) + "."
    elif paragraphs:
        instructions += f" 호흡 참고는 {rhythm}."
    if _SPOKEN_CUE in cues:
        instructions += " 옮길 말은 내 기록에 있는 것만 쓴다."
    return {"title": title, "steps": steps, "rhythm": rhythm, "instructions": instructions}, sentences, paragraphs


def opening_instruction(opening: str) -> str:
    """직접 선택한 첫머리만 강조한다. 원문을 읽을 때 추정한 분류로 첫 문장을 고정하지 않는다."""
    start = checked_opening(opening)
    if not start:
        return ""
    return f" 사용자가 고른 첫머리는 ‘{_STARTS[start]}’다. 흐름 참고는 {_OPEN[start][1]}."


def describe(answer: str, *, opening: str = "") -> dict:
    """선택한 글에서 확인되는 배열과 길이 대비를 고정된 한국어 표현으로 반환한다."""
    return _read(answer, opening)[0]


def _rows_for_entries(entries: list[dict]) -> list:
    rows = []
    for e in entries:
        # 마침표 없이 끝난 문장도 부호를 읽는 쪽과 같은 줄 경계를 쓰게 한다.
        p = "\n".join(e["lines"])
        sents = list(_sentences(p))
        lens = [s[0] for s in sents]
        total = sum(lens)
        if total > 0:
            rows.append((p, lens, total, [s[1] for s in sents], [s[2] for s in sents],
                         e["heading_style"], e["heading_chars"]))
    return rows


def _para_stats(answer: str):
    rows = _rows_for_entries(_structured_paragraphs(answer))
    return rows, sum(1 for row in rows if row[5])


def has_quote_hook(answer: str) -> bool:
    """첫 문단이 따옴표로 따로 떼어 둔 짧은 한 줄 핵심 훅인가."""
    entries = _structured_paragraphs(answer)
    return bool(entries and entries[0].get("quote_hook"))


def has_headings(answer: str) -> bool:
    """참고 글에 소제목이 1개 이상 있는가."""
    _, headings = _para_stats(answer)
    return headings >= 1


def has_quoted_headings(answer: str) -> bool:
    """참고 글에 따옴표 소제목이 1개 이상 있는가."""
    rows, _ = _para_stats(answer)
    return any(r[5] == "quote" for r in rows)


def _heading_len_band(chars: int) -> str:
    if chars <= 5:
        return f"약 {chars}자"
    if chars <= 12:
        return "약 6~15자"
    if chars <= 24:
        return "약 12~25자"
    if chars <= 35:
        return "약 20~35자"
    if chars <= 50:
        return "약 35~50자"
    return f"약 {round(chars / 5) * 5}자"


_SLOT_COMPANY = re.compile(
    r"(?:지원(?:하|한|했|동기|하게)|직무|업무|회사|기업|당사|귀사|입사|산업|시장|고객|현장|사업|비전|경쟁력|분야)"
)
_SLOT_CASE = re.compile(
    r"(?:프로젝트|경험|인턴|연구|개발|분석|설계|운영|구현|제작|진행|수행|담당|참여|동아리|과제|실습|공모전|대회|"
    r"팀원|동료|협업|개선|해결|도입|구축|실험|테스트|정리|점검)"
)
_SLOT_PROBLEM = re.compile(
    r"(?:문제|어려움|한계|부족|갈등|실패|오류|위기|병목|이견|시행착오|막혔|차이|원인|불편|누락|지연)"
)
_SLOT_RESULT = re.compile(
    r"(?:결과|개선|단축|향상|증가|감소|달성|성과|해결[했됐]|줄[였어]|높[였아]|성공|수상|선정|채택|완료)"
)
_SLOT_INSIGHT = re.compile(
    r"(?:배웠|깨달|실감|중요하|가치관|기준|원칙|신념|태도|관점|철학|교훈|돌아보|느꼈)"
)
_SLOT_MOTIVE = re.compile(
    r"(?:지원\s*(?:동기|이유|계기)|지원(?:했|하게|하려)|계기|관심(?:을|이)|매력|이유(?:입니|였|는)|꿈꾸|희망)"
)
_SLOT_FUTURE = re.compile(
    r"(?:입사\s*(?:후|하면|한다면)|기여|앞으로|향후|목표|포부|성장하|되고\s*싶|하겠|만들겠|이끌겠|나아가겠)"
)


_CASE_SWITCH = re.compile(
    r"^(?:(?:저는|제가|나는|내가)\s+)?(?:"
    r"(?:두\s*번째|세\s*번째|둘째|셋째)(?!\s*(?:시도|단계|검증|수정|실험|점검))(?:로|는|의)?\b"
    r"|(?:한편|이와\s*별개로|별도로|이듬해)\b"
    r"|(?:또\s*)?다른\s*(?:프로젝트|경험|과제|팀|현장|업무|행사|근무지|대회|연구|인턴|활동|아르바이트|실습|동아리|사례))"
)
_CASE_SETTING = re.compile(
    r"^(?:(?:저는|제가|나는|내가)\s+)?"
    r"(?:(?P<time>그해|다음\s*해|이듬해|졸업\s*후|입학\s*후|\d{4}년|지난\s*학기)\s+)?"
    r"(?:[^,.!?\s]{1,12}\s+){0,2}(?P<setting>인턴|대외활동|동아리|실습|공모전|캡스톤)"
    r"(?:\s*(?:기간|당시|시절|활동|프로젝트|과제|준비|근무)|에서|[을를]\s*(?:하|할|진행|수행|준비))"
)
_CASE_CONTINUATION = re.compile(
    r"^(?:(?:한편|또한|이후|그러고 나서)[, ]+)?(?:같은|해당|이|그)\s*"
    r"(?:경험|프로젝트|작업|과제|시도|방식|절차|팀|실습|동아리|공모전|인턴|활동|결과|행사|현장|사례|업무)"
)

_CLOSE_METRIC = re.compile(
    r"(?<![\w.])\d+(?:[.,]\d+)?\s*(?:%|퍼센트|점|건|명|회|배|초|분|시간|일|주|달|개월|원|ms|MB|GB)"
    r"|\d+(?:[.,]\d+)?\s*(?:에서|대로|이하|이상)|(?:절반|두 배|세 배)"
)
_CLOSE_OBSERVED = _predicate(r"확인했|관찰했|측정했|기록됐|집계됐|나타났|으로\s*나왔")
_CLOSE_STATE = _predicate(
    r"줄(?:었|였)|늘(?:었|렸)|줄어들었|늘어났|높아졌|낮아졌|짧아졌|빨라졌|좋아졌|나아졌|달라졌|바뀌었"
    r"|사라졌|멈췄|끊기지 않았|안정됐|회복(?:됐|했)|해소(?:됐|했)|줄어든 것을 확인했"
    r"|(?:개선|감소|증가|향상|단축|달성|통과|채택|선정|해결)(?:됐|했)"
    r"|수 (?:있게 됐|없게 됐|있었)|기 시작했|가능해졌|가능했"
)
_CLOSE_STATE_CLAUSE = re.compile(
    r"(?:줄(?:어|었|인)|늘(?:어|었|어난)|낮아|높아|단축|감소|증가|개선|향상|해소|끊기지|가능해|없어졌|"
    r"해결됐|달성했|통과했|이하로|이상으로|기준을 넘)"
)
_CLOSE_AFTER = re.compile(r"이후(?:에|에도)?|그 뒤|그 후|지금(?:까지|도)|현재(?:까지|도)|계속|꾸준히|매(?:일|주|월|번)|정기적|다음\s*(?:학기|분기|달)")
_CLOSE_MAINTAIN = _predicate(
    r"(?:운영|사용|활용|적용|유지|점검|정착|채택)(?:됐|했|합니|한| 중입니)|쓰이고 있"
    r"|이어(?:갔|졌|가고 있)|(?:운영|사용|활용|적용|유지|점검)하고 있|유지되고 있|쓰였|쓰고 있|남아 있"
)
_CLOSE_HANDOFF = _predicate(
    r"(?:보고|전달|공유|인계|이관|제출|정리|작성|적용|처리|완료|마무리)(?:했|됐)|"
    r"맡(?:았|으셨)|넘겼|건넸|보냈|마쳤|끝냈"
)
_CLOSE_CRITERION = _predicate(
    r"(?:배웠|깨달았|실감했|체득했|이해했|(?:것을|점을|다는 걸|다는 것을)\s*알았|"
    r"(?:기준|원칙|교훈)(?:이 됐|으로 (?:삼았|남았)|을 얻었)|중요하다고 느꼈)"
)
_CLOSE_JOB = re.compile(r"(?:회사|기업|직무|업무|현장|당사|귀사|입사|합류|공고|직군|일터)")
_CLOSE_CONNECTION = _predicate(
    r"(?:맞닿아|연결돼|이어져) 있|(?:기여|활용|적용|응용|살리|이어가|보태|쓰)[가-힣 ]{0,7}겠"
    r"|(?:기여|활용|적용|응용)할 수 있|도움이 (?:됩니|된|됐)"
)


def _case_closing_cue(sent_texts: list[str]) -> str:
    """마지막 문장의 서술어와 결과·운영·연결의 대상을 함께 판독한다."""
    if not sent_texts:
        return ""
    end = _EDGE_MARK.sub("", sent_texts[-1])
    for full, short in _FULL_FORMS:
        end = end.replace(full, short)
    state = bool(_CLOSE_STATE.search(end))
    observed_change = bool(_CLOSE_OBSERVED.search(end) and _CLOSE_STATE_CLAUSE.search(end))
    if _CLOSE_CRITERION.search(end) and not _OTHER_SUBJECT.search(end):
        return "체득한 기준(L)으로 닫음"
    if _CLOSE_JOB.search(end) and _CLOSE_CONNECTION.search(end):
        return "회사·직무 연결로 닫음"
    if _CLOSE_METRIC.search(end) and (state or observed_change or (
            _CLOSE_OBSERVED.search(end) and _SLOT_RESULT.search(end))):
        return "수치·성과 확인으로 닫음"
    if _CLOSE_AFTER.search(end) and _CLOSE_MAINTAIN.search(end):
        return "이후 운영·유지로 닫음"
    if state or observed_change:
        return "전후 상태 변화로 닫음"
    if _CLOSE_HANDOFF.search(end):
        return "작업·보고 종료(주의)"
    return ""


def _classify_paragraph_slots(rows: list, *, quote_hook: bool, question_hook: bool, first_standalone: bool) -> tuple[list[dict], int]:
    """각 문단의 내용 역할(슬롯)과 독립 경험·역량 사례 블록 수를 원문 낱말 없이 추정한다."""
    total = len(rows)
    slots: list[dict] = []
    for idx, row in enumerate(rows):
        text, lens, p_len, sent_texts, _, hstyle, _ = row
        sent_roles = [_role(st, opening=(idx == 0 and j == 0)) for j, st in enumerate(sent_texts)]
        has_action = any(r in ("action", "own_action", "process", "choice", "scene") for r in sent_roles) or bool(_SLOT_CASE.search(text))
        has_problem = bool(_SLOT_PROBLEM.search(text))
        has_result = ("result" in sent_roles) or bool(_SLOT_RESULT.search(text))
        has_company = bool(_SLOT_COMPANY.search(text))
        has_motive = ("motive" in sent_roles) or bool(_SLOT_MOTIVE.search(text))
        has_insight = ("reflection" in sent_roles) or bool(_SLOT_INSIGHT.search(text))
        has_future = ("future" in sent_roles) or bool(_SLOT_FUTURE.search(text))

        kind = "body"
        label = "앞선 내용의 구체 전개"
        short = "전개"
        closing_cue = _case_closing_cue(sent_texts)
        continued_result = (bool(slots and slots[-1]["kind"] == "case")
                            and closing_cue in {"수치·성과 확인으로 닫음", "전후 상태 변화로 닫음", "이후 운영·유지로 닫음"})

        head = (sent_texts[0] if sent_texts else text)[:65].lstrip()
        # 마지막 문장이 배움·포부여도 문단 앞에서 새 사례를 열고 실제로 한 일이 이어질 수 있다.
        starts_story = (idx and len(lens) >= 2 and has_action and not _CASE_CONTINUATION.search(head)
                        and (_CASE_SWITCH.match(head) or _CASE_SETTING.match(head)))
        if idx == 0 and first_standalone:
            kind = "hook"
            if quote_hook:
                label, short = "핵심 메시지 압축 한 줄 훅", "한 줄 훅"
            elif question_hook:
                label, short = "화두를 던지는 질문 한 줄", "질문 도입"
            else:
                label, short = "핵심 주장·관점 한 줄 도입", "한 줄 도입"
        elif starts_story:
            kind = "case"
            label, short = "경험의 배경과 구체적인 행동 전개", "사례(경험·행동)"
        elif idx == total - 1 and total >= 2 and (
                sent_roles[-1] == "future" or (has_future and closing_cue == "회사·직무 연결로 닫음")):
            kind = "future_close"
            if has_company:
                label, short = "회사·직무 연결 및 앞으로의 방향 마무리", "회사 연결·방향 마무리"
            else:
                label, short = "앞으로의 방향·다짐 마무리", "방향 마무리"
        elif idx == total - 1 and closing_cue == "회사·직무 연결로 닫음" and (len(lens) == 1 or not has_action):
            kind = "company_bridge"
            label, short = "회사·직무 과제와 경험 연결 마무리", "회사·직무 연결 마무리"
        elif idx == 0 and (("motive" in sent_roles or (has_motive and not (hstyle and (has_problem or has_action))))
                           or (has_company and not has_action)):
            if has_motive:
                kind = "motive"
                label = "지원 동기·회사/직무 관심 계기 제시" if has_company else "관심 계기·이유 제시"
                short = "지원 동기·계기" if has_company else "관심 계기"
            else:
                kind = "company_bridge"
                label, short = "회사·직무 이해 및 나의 관점 제시", "회사·직무 관점"
        elif idx == total - 1 and total >= 2 and has_insight and not (hstyle and (has_action or has_problem or has_result)) and (
                closing_cue == "체득한 기준(L)으로 닫음" or not has_action):
            kind = "reflection"
            if has_company:
                label, short = "경험의 배움과 회사·직무 연결 마무리", "배움·직무 연결 마무리"
            else:
                label, short = "경험을 돌아본 배움·기준 마무리", "배움·기준 마무리"
        elif hstyle and (has_action or has_problem or has_result):
            kind = "case"
            if has_problem and has_result:
                label, short = "문제 파악·해결 행동·결과", "사례(문제·행동·결과)"
            elif has_problem:
                label, short = "문제 상황·대응 과정", "사례(문제·과정)"
            elif has_result:
                label, short = "구체 행동·과정·결과", "사례(행동·결과)"
            else:
                label, short = "구체 경험·행동 전개", "사례(행동)"
        elif has_company and not has_action and (has_motive or idx <= 1):
            kind = "company_bridge"
            label, short = "회사·산업 맥락과 내 경험 접점 연결", "회사·경험 접점"
        elif has_company and idx == 1 and p_len <= 160 and closing_cue == "회사·직무 연결로 닫음":
            kind = "company_bridge"
            label, short = "회사·직무 과제와 내 경험 접점 연결", "회사·경험 접점"
        elif has_action or continued_result:
            kind = "case"
            if has_problem and has_result:
                label, short = "문제 파악·해결 행동·확인된 결과", "경험(문제·행동·결과)"
            elif has_problem:
                label, short = "문제·어려움과 대응 과정", "경험(문제·과정)"
            elif has_result:
                label, short = "구체 행동·시도 과정·결과", "경험(행동·결과)"
            else:
                label, short = "구체 경험·행동 전개", "경험 전개"
        elif has_insight:
            kind = "reflection"
            if has_company:
                label, short = "깨달음과 회사·직무 연결", "배움·직무 연결"
            else:
                label, short = "경험을 통해 얻은 배움·판단 기준", "배움·판단 기준"
        elif has_future:
            kind = "future_close"
            label = "회사 연결·앞으로의 방향" if has_company else "앞으로의 방향"
            short = "방향 제시"
        elif has_company:
            kind = "company_bridge"
            label, short = "회사·직무 맥락 연결", "회사·직무 연결"

        slots.append({
            "kind": kind,
            "label": label,
            "short": short,
            "closing": closing_cue,
        })

    # 새 사례의 경계가 보이지 않으면 문단마다 결과가 있어도 이전 사례를 잇는다.
    case_slots = 0
    setting = None
    case_indices = [i for i, slot in enumerate(slots) if slot["kind"] == "case"]
    for idx in case_indices:
        text, _, _, sentences, _, heading, _ = rows[idx]
        head = (sentences[0] if sentences else text)[:65].lstrip()
        context = _CASE_SETTING.match(head)
        next_setting = context["setting"] if context else None
        has_switch = _CASE_SWITCH.search(head) or (
            context and (setting != next_setting or context["time"]))
        new_case = not case_slots or bool(heading or (has_switch and not _CASE_CONTINUATION.search(head)))
        if new_case:
            case_slots += 1
            setting = next_setting
        elif setting is None:
            setting = next_setting
        if len(case_indices) > 1:
            name = f"핵심 사례 {case_slots}" + ("" if new_case else " (이어짐)")
            slots[idx]["short"] = name
            label = name.replace("핵심 사례", "핵심 경험·역량 사례", 1)
            slots[idx]["label"] = f"{label} ({slots[idx]['label']})"
    return slots, case_slots


def _standalone_opening(rows: list) -> bool:
    first, lens, total, sentences, questions, heading, _ = rows[0]
    if heading or len(rows) < 2 or len(lens) != 1 or total > 60:
        return False
    if any(questions):
        return True
    role = _role(sentences[0], opening=True) or _opening_form(sentences[0], first, False)
    return not (_SLOT_CASE.search(first) or _SLOT_PROBLEM.search(first)
                or role in (*_EVENTS, "choice", "result", "motive", "future", "time", "past")
                or _HEADING_QUOTE.match(first))


def _slot_layout(rows: list, quote_hook: bool) -> tuple[list[dict], int]:
    standalone = quote_hook or _standalone_opening(rows)
    return _classify_paragraph_slots(
        rows, quote_hook=quote_hook, question_hook=standalone and any(rows[0][4]), first_standalone=standalone
    )


def case_slot_count(answer: str) -> int:
    """참고 글에 독립된 경험·역량 사례 블록이 몇 개인지 돌려준다."""
    entries = _structured_paragraphs(answer)
    rows = _rows_for_entries(entries)
    return _slot_layout(rows, bool(entries[0].get("quote_hook")))[1] if rows else 0


_OPENING_KINDS = {
    "scene": "scene", "result": "conclusion", "perspective": "conclusion", "summary": "conclusion",
    "topic": "conclusion", "motive": "motive",
}
_CLOSING_KINDS = {
    "수치·성과 확인으로 닫음": "metric",
    "전후 상태 변화로 닫음": "state_change",
    "이후 운영·유지로 닫음": "operation",
    "체득한 기준(L)으로 닫음": "criterion",
    "회사·직무 연결로 닫음": "company_bridge",
}
_SPEECH_LEVELS = {"polite": "합쇼체(~습니다)", "plain": "해라체(~다)", "spoken": "해요체(~해요)"}


def _opening_signature(row, *, first: bool, hook: bool, quote_hook: bool, start: str) -> tuple[str, str]:
    text, _, _, sentences, questions, _, _ = row
    if first and start:
        return _OPENING_KINDS.get(start, "narrative"), f"사용자가 고른 첫머리 ‘{_STARTS[start]}’ · {_OPEN[start][1]}"
    if quote_hook:
        return "quote_hook", "따옴표로 따로 떼어 둔 짧은 한 줄 핵심 훅"
    if questions[0]:
        return "question_hook", "따로 떼어 둔 짧은 질문 한 줄" if hook else "질문으로 시작"
    quote = _HEADING_QUOTE.match(text)
    if quote and (_SPOKEN.match(text) or _DIALOGUE_FOLLOWS.match(text[quote.end():].lstrip())):
        return "dialogue", "오간 말을 먼저 인용하고 장면을 이어감"
    if hook:
        return "standalone_hook", "따로 떼어 둔 짧은 핵심 주장·관점 한 줄"
    role = _role(sentences[0], opening=True) or _opening_form(sentences[0], text, False)
    label = _OPEN[role][1] if role in _OPEN else "상황과 흐름을 서술하며 시작"
    return _OPENING_KINDS.get(role, "narrative"), label


def _closing_signature(sentences: list[str], cue: str) -> tuple[str, str]:
    if cue:
        return _CLOSING_KINDS.get(cue, "narrative"), cue
    role = _role(sentences[-1], opening=False)
    kind = role if role in ("future", "reflection") else "narrative"
    return kind, _CLOSE[role][1] if role in _CLOSE else "서술을 이어가며 마무리"


def _paragraph_shares(sizes: list[int]) -> list[int]:
    total = sum(sizes)
    shares, remainders = zip(*(divmod(size * 100, total) for size in sizes))
    ranked = sorted(range(len(sizes)), key=remainders.__getitem__, reverse=True)
    rounded_up = set(ranked[:100 - sum(shares)])
    return [share + (i in rounded_up) for i, share in enumerate(shares)]


def structure_profile(answer: str, *, opening: str = "") -> dict:
    """문단의 형식·호흡·기법을 고정 표현과 구조 수치로 반환한다."""
    return read_structure(answer, opening=opening)[0]


def read_structure(answer: str, *, opening: str = "") -> tuple[dict, list]:
    """문장 역할 분석에도 같은 경계를 쓰도록 한다. rows에는 원문이 있어 로컬 판독에만 쓴다."""
    start = checked_opening(opening)
    entries = _body_entries(answer)
    rows = _rows_for_entries(entries)
    quote_hook = bool(entries and entries[0].get("quote_hook"))
    slots, _ = _slot_layout(rows, quote_hook) if rows else ([], 0)
    paragraphs = []
    opening_kind, opening_label = "narrative", "도입 방식이 뚜렷하지 않음"
    closing_kind, closing_label = "narrative", "끝맺음 방식이 뚜렷하지 않음"
    shares = _paragraph_shares([row[2] for row in rows]) if rows else []
    for index, (row, entry, slot, share) in enumerate(zip(rows, entries, slots, shares), 1):
        _, lengths, size, sentences, _, heading, heading_chars = row
        kind, opening_cue = _opening_signature(
            row, first=index == 1, hook=slot["kind"] == "hook", quote_hook=index == 1 and quote_hook, start=start
        )
        closing_kind, closing_label = _closing_signature(sentences, slot["closing"])
        if index == 1:
            opening_kind, opening_label = kind, opening_cue
        paragraphs.append({
            "index": index, "share_pct": share, "sentence_count": len(lengths), "avg_chars": round(size / len(lengths)),
            "beats": "·".join(map(_sentence_beat, lengths)), "heading_style": heading,
            "heading_template": entry["heading_template"], "heading_len_band": _heading_len_band(heading_chars) if heading else "",
            "slot_kind": slot["kind"], "slot_label": slot["label"], "slot_short": slot["short"],
            "opening_cue": opening_cue, "closing_cue": closing_label,
        })

    lengths = [length for row in rows for length in row[1]]
    average = round(sum(lengths) / len(lengths)) if lengths else 0
    shortest, longest = min(lengths, default=0), max(lengths, default=0)
    if longest - shortest >= max(12, shortest // 3):
        rhythm = f"평균 {average}자 · 단문({shortest}자)과 장문({longest}자) 대비 뚜렷"
    elif lengths:
        rhythm = f"평균 {average}자 · 고른 호흡" if len(lengths) > 1 else f"{average}자 · 한 문장"
    else:
        rhythm = "호흡을 가늠하기 어려움"

    endings = {_ending(sentence) for row in rows for sentence in row[3]} - {None}
    headings = [p for p in paragraphs if p["heading_style"]]
    return {
        "paragraph_count": len(paragraphs), "heading_count": len(headings),
        "heading_styles": list(dict.fromkeys(p["heading_style"] for p in headings)),
        "heading_template": headings[0]["heading_template"] if headings else "",
        "heading_positions": [p["index"] for p in headings], "has_quote_hook": quote_hook,
        "opening_kind": opening_kind, "opening_label": opening_label,
        "closing_kind": closing_kind, "closing_label": closing_label,
        "speech_level": _SPEECH_LEVELS[next(iter(endings))] if len(endings) == 1 else "혼용",
        "avg_sentence_chars": average, "min_sentence_chars": shortest, "max_sentence_chars": longest,
        "rhythm_summary": rhythm, "paragraphs": paragraphs,
    }, [(*row, entry.get("heading_text", "")) for row, entry in zip(rows, entries)]


def blueprint(answer: str, *, opening: str = "") -> str:
    """선택한 참고 글의 구조를 문단별로 풀어 쓴다."""
    dna = structure_profile(answer, opening=opening)
    paragraphs = dna["paragraphs"]
    if not paragraphs:
        return ""
    if dna["heading_count"]:
        styles = " · ".join(_HEADING_STYLE_LABEL[style] for style in dna["heading_styles"])
        positions = "·".join(f"{i}문단" for i in dna["heading_positions"])
        heading_note = f"소제목 있음({dna['heading_count']}개 · {styles}, {positions} 앞 배치)"
    else:
        heading_note = "소제목 없음(본문만)"
    head_parts = [f"총 {dna['paragraph_count']}문단", heading_note]
    if dna["has_quote_hook"]:
        head_parts.append("첫 문단은 따옴표로 따로 떼어 둔 짧은 한 줄 핵심 훅")
    elif paragraphs[0]["slot_kind"] == "hook":
        head_parts.append(f"첫 문단은 {dna['opening_label']}")

    flow_chain = " → ".join(p["slot_short"] for p in paragraphs)
    cases = sum(p["slot_kind"] == "case" and not p["slot_short"].endswith("(이어짐)") for p in paragraphs)
    case_note = f" (경험·역량 사례 블록 {cases}개)" if cases else ""
    lines = [
        "[선택한 참고 글의 문단 골격 설계도]",
        "- 전체 틀: " + " · ".join(head_parts),
        f"- 전체 판형: 어미 체: {dna['speech_level']} · 문장 호흡: {dna['rhythm_summary']} · "
        f"도입 기법: {dna['opening_label']} · 마무리 기법: {dna['closing_label']} · "
        f"소제목 표기 형식: {dna['heading_template'] or '없음'}",
        f"- 내용 전개 축: {flow_chain}{case_note}",
    ]
    for p in paragraphs:
        if p["heading_style"]:
            label = _HEADING_STYLE_INLINE[p["heading_style"]]
            heading = f"[위에 {label}({p['heading_len_band']}) · 형식: {p['heading_template']}]"
        else:
            heading = "소제목 없이 이어짐" if dna["heading_count"] else "소제목 없음"
        lines.append(
            f"- {p['index']}문단 (전체의 약 {p['share_pct']}%, {p['sentence_count']}문장, 호흡 {p['beats']}): "
            f"{heading} · 도입: {p['opening_cue']} · 내용 역할: {p['slot_label']} · 끝맺음: {p['closing_cue']}"
        )
    return "\n".join(lines)


# 목록에 쓰는 값은 글 자체에서 바로 확인할 수 있는 모양뿐이다.
# 첫 문장 길이는 목록에서 문장 막대를 그릴 때와 똑같이 공백을 뺀다.
LAYOUTS = {"short": 1, "quote": 2, "title": 4, "sections": 8}


def layout_bits(answer: str) -> int:
    blocks, _ = _paragraphs(answer)
    if not blocks:
        return 0
    flags = LAYOUTS["sections"] if len(blocks) >= 3 else 0
    if _HEADING.match(answer.lstrip().split("\n", 1)[0].strip()):
        flags |= LAYOUTS["title"]
    first = blocks[0]
    opening = _SENTENCE_MARK.match(first)
    if opening and opening.group("quote"):
        flags |= LAYOUTS["quote"]
    length = next(_sentences(first), (0,))[0]
    if 0 < length <= 25:
        flags |= LAYOUTS["short"]
    return flags


def structure_clues(answer: str) -> tuple[str, int]:
    """도입을 분류하지 못했을 때는 문단 수만 비교한다."""
    shape, _, blocks = _read(answer)
    steps = shape["steps"]
    return (steps[0] if steps and steps[0] != _UNKNOWN_OPEN else "", len(blocks))


def glance(answer: str) -> dict:
    """현재 페이지에서만 계산한다. 길이 비교와 시작 단서는 목록에서만 쓴다."""
    shape, lengths, blocks = _read(answer)
    steps = shape["steps"]
    lead = steps[0] if steps and steps[0] != _UNKNOWN_OPEN else ""
    if not lead and lengths:
        cues = shape["rhythm"].split(" · ")[2:]
        lead = cues[0] if cues else ("한 문단으로 이어 씀" if len(blocks) == 1 else "문단을 나누어 씀")
    return {"lead": lead, "lengths": lengths[:8], "paragraphs": len(blocks)}
