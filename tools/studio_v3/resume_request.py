"""이력서 대화에서 명시한 작성 범위만 예시와 제안에 남긴다.

범위는 문장마다 어절을 차례로 읽어 정한다. 칸 이름이 모인 묶음은 바로 뒤에 오는
부탁(고쳐 주세요)이나 유지(그대로 두세요)에 걸린다. 그 사이에 다른 서술어(되어 있고, 보면,
참고해서)가 끼면 그 칸은 언급일 뿐이다. 지난 일·제안·질문으로 끝나는 문장과 복사해 온
AI의 말은 부탁으로 보지 않고, 같은 칸을 다시 말하면 나중 말을 따른다.
"""
import json
import re
import unicodedata

import charcount
import questions

# 순서는 화면에서 읽는 순서와 같다. 표현이 모호한 요청은 일반 대화에 맡긴다.
FIELDS = {
    "headline": "실제로 맡은 일과 다룬 대상이 보이는 제목",
    "summary": "한눈에 읽히는 소개. 사용자가 정한 줄 수에 맞춰 줄바꿈",
    "skills": ["직무에 필요한 역량이나 도구"],
    "bullets_by_source": {"src_...": ["본인이 한 일이나 직접 확인한 결과 한 가지"]},
}
_NAMES = {
    "headline": r"제목|헤드\s*라인|표제",
    "summary": r"한\s*줄\s*(?:소개|요약)|(?:경력\s*)?요약(?:란|문)?|소개란|프로필\s*소개",
    "skills": r"기술\s*스택|스킬|보유\s*기술|역량\s*(?:목록|칸|태그|란)|핵심\s*역량(?!\s*요약)",
    "bullets_by_source": r"불릿|불렛|글머리\s*기호|개조식|항목별|경험별\s*(?:내용|문장)|각\s*경험"
                         r"|(?:경험|프로젝트)\s*(?:칸|항목|설명)|경력\s*기술|설명(?=\s*(?:한|두|세|네|다섯|\d+)\s*줄)",
}
_PARTICLES = r"(?:만|도|은|는|을|를|이|가|의|에서|에|과|와|이랑|하고|부터|으로|로|까지|처럼|요)*"
_FIELD = re.compile(
    r"(?<![가-힣])(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _NAMES.items()) + r")"
    rf"(?:\s*(?:칸|입력란))?(?={_PARTICLES}(?![가-힣]))"
)
# '이력서 전체', '나머지', '다른 칸'처럼 칸 전부나 남은 칸을 가리키는 말
_ALL_NAME = (r"(?<![가-힣])(?:(?:(?:이력서|서류|문서)(?:를|의)?\s*)?(?:전체|전반|전부|나머지)(?:적으로)?"
             r"|(?:모든|각|다른|나머지)\s*(?:칸|항목))")
_TOKEN = re.compile(
    rf"(?P<field>{_FIELD.pattern})(?P<particle>{_PARTICLES})(?![가-힣])"
    rf"|(?P<all>{_ALL_NAME})(?P<all_particle>{_PARTICLES})(?![가-힣])"
    r"|(?P<punct>[,，:：·/])|(?P<word>[^\s,，:：·/.!?…()\[\]~\-'\"“”‘’「」]+)"
)
_PARTICLE = re.compile(r"\s*(?:(은|는|을|를|만|도|부터)\s*)?")
_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"|‘[^’\n]*’|“[^”\n]*”|「[^」\n]*」")
_SENTENCE = re.compile(r"[^.!?。！？;\n]+[.!?。！？;]*")
_AI_LINE = re.compile(r"^\s*(?:AI|GPT|챗봇|어시스턴트|assistant|답변|Claude|Codex)\s*[:：]", re.I)
_USER_LINE = re.compile(r"^\s*[-*•]?\s*(?:나|저|사용자|질문|user|me)\s*[:：]\s*", re.I)

# 어절 하나의 뜻. 고치라는 말, 남기라는 말(hold), 빼라는 말(drop), 뒤에 붙는 말(aux)
_EDIT = re.compile(
    r"(?:다시|새로)?(?:"
    r"(?:작성|수정|정리|요약|보완|편집|추가|반영|손질)(?:해|하|해요|하세요|하시오|하기|하되|하고|하며|하면서|해줘|해서)?"
    r"|(?:고쳐|써|바꿔|다듬어|적어|줄여|만들어|손봐|뽑아|채워|넣어|늘려|옮겨|해)(?:줘요?|주세요|요)?"
    r"|(?:고치|쓰|바꾸|다듬|적|줄이|만들|손보|채우|넣)(?:고|되|며|면서|기)"
    r"|부탁(?:해요?|드려요|드립니다|합니다)?)"
)
_HOLD = re.compile(
    r"그대로|(?:유지|보존)(?:해|하|해요|하세요|하시오|하고|하되|하며|하면서|해줘)?"
    r"|(?:놔)?(?:두고|두되|두며|두면서|두세요|두십시오|둬|둬요|둘게요)|놔두|내버려"
    r"|말고|말아|말아요|말되|말며|마|마요|마시고|마세요|마십시오"
)
_DROP = re.compile(r"(?:빼|삭제|제외|생략|지워|없애)(?:고|되|며|해|하고|하되|해요|하세요|줘요?|주세요|세요|요)?")
_AUX = re.compile(
    r"주세요|줘|줘요|주시고|주시면|주십시오|주실|주실래요|줄래요?|주시겠어요|주셔요|수|있나요|있을까요"
    r"|줬으면|주었으면|주셨으면|했으면|좋겠어요|좋겠습니다|바랍니다|부탁(?:해요?|드려요|드립니다|합니다)|드려요|돼요|됩니다|돼"
    r"|해요|해|하세요|없어요|없습니다|없고|없어|않아도|않으셔도|않게"
)
_SELF_END = re.compile(r"(?:고|되|며|면서|지만)$")          # '두고', '고치되'처럼 스스로 끝나는 서술어
_BREAK = re.compile(r"(?:고|서|며|면|는데|은데|니까|지만|더니|다가|도록|거나)$")  # 다른 서술어로 끝나는 어절
_NEXT_OK = re.compile(r"그리고|그다음|다음에는|다음엔|대신")
_NARRATIVE = re.compile(r"(?:었|았|였|했|셨|됐|웠|줬)(?!으면)|까요?$")   # 지난 일, 제안·질문
_RESET = re.compile(r"^(?:이번에는|이번엔|이번에|이제는)$")
_ADD = re.compile(r"같이|함께|추가로|까지")
_LOOSE_END = re.compile(r"(?:은|는|을|를|이|가|의|에|로|도|만|서|고|게)$")  # 칸 이름을 잇는 말이 끊긴 어절

_UPPER = r"(?:이내|미만|이하|까지|내로|내(?![가-힣])|제한)"
_CHARS = r"(?:글?자|바이트|bytes?)"
_LIMIT_AMOUNT = rf"\d[\d,]*\s*{_CHARS}"
_LIMIT_PREFIX = re.compile(rf"(?:최대|상한)\s*:?\s*(?={_LIMIT_AMOUNT})", re.I)
_LIMIT_SUFFIX = re.compile(rf"{_LIMIT_AMOUNT}\s*{_UPPER}", re.I)
_LIMIT_EDIT = re.compile(
    rf"({_LIMIT_AMOUNT}(?:\s*{_UPPER})?)(?:\s*(?:으로|로))?\s+(?=(?:{_EDIT.pattern})(?:\s|$|[.,!?]))", re.I
)
_TOTAL = re.compile(
    rf"(?<![가-힣])(?:전체(?:\s*분량)?|모두\s*합쳐|합쳐서?|통틀어|총합|총)\s*"
    rf"(?=(?:공백\s*(?:포함|제외)\s*)?(?:최대\s*)?{_LIMIT_AMOUNT})", re.I
)
_LOCAL_LIMIT = re.compile(rf"\s*(?:공백\s*(?:포함|제외)\s*)?(?:최대\s*)?{_LIMIT_AMOUNT}", re.I)
_CLAUSE = re.compile(r"[.!?。！？;\n]+")

_ITEM_HEADER = r"(?:항목|불릿|불렛|글머리\s*기호|줄)"
# '항목당', '각 항목은', '불릿 하나당', '한 항목에'는 모두 항목 하나의 상한이다.
_PER_ITEM = re.compile(
    rf"(?:{_ITEM_HEADER}\s*(?:당|마다|별로?|각각|하나\s*(?:당|에|마다|는))"
    rf"|(?:각|매|한)\s*{_ITEM_HEADER}(?:은|는|을|를|에|당|마다)?)\s*[:：]?\s*"
    rf"((?:공백\s*(?:포함|제외|빼고|없이)\s*)?(?:최대\s*)?{_LIMIT_AMOUNT}(?:\s*{_UPPER})?)", re.I)
_ITEM_COUNT = re.compile(
    rf"(?<![가-힣])(?:항목|불릿|불렛|글머리\s*기호)(?:은|는|을|를|으로)?\s*[:：]?\s*"
    r"(최대\s*)?([1-9]\d?|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*개(?!월)\s*(이내|이하|까지|미만|이상|초과|정도|내외|중|에서|가\s*있)?")
_COUNT_WORDS = "한 두 세 네 다섯 여섯 일곱 여덟 아홉 열".split()


def _row_limits(text):
    """분명한 항목 수와 항목 하나의 길이만 구분한다. 추천·과거 설명은 조건으로 삼지 않는다."""
    counts, sizes = set(), set()
    for clause in _CLAUSE.split(text):
        if re.search(r"예시|기존|현재|권장|추천|했|였|이었다", clause):
            continue
        for m in _ITEM_COUNT.finditer(clause):
            if m[3] not in (None, "이내", "이하", "까지", "미만"):
                continue
            n = int(m[2]) if m[2].isdigit() else _COUNT_WORDS.index(m[2]) + 1
            counts.add((n - (m[3] == "미만"), bool(m[1] or m[3])))
        for m in _PER_ITEM.finditer(clause):
            if _LIMIT_PREFIX.search(m[1]) or _LIMIT_SUFFIX.search(m[1]):
                maximum, rule, kind = questions.read_limit(m[1])
                if maximum:
                    sizes.add((maximum, charcount.BYTES if kind == "bytes" else rule))
    return (next(iter(counts)) if len(counts) == 1 else (0, False),
            next(iter(sizes)) if len(sizes) == 1 else (0, ""))


def _request_text(message):
    if not isinstance(message, str) or len(message) > 12_000:
        return ""
    text = unicodedata.normalize("NFC", message).strip()
    return _QUOTED.sub(lambda m: " " + m[0][1:-1] if _FIELD.fullmatch(m[0][1:-1]) else " ", text)


# ---- 어절 읽기 -------------------------------------------------------------

def _tokens(sentence):
    """(종류, 값, 조사). 종류는 field·all·punct·edit·hold·drop·aux·break·word."""
    raw = []
    for m in _TOKEN.finditer(sentence):
        if m["field"]:
            key = next(k for k in _NAMES if m[k])
            raw.append(("field", key, m["particle"]))
        elif m["all"]:
            raw.append(("all", "all", m["all_particle"]))
        elif m["punct"]:
            raw.append(("punct", m["punct"], ""))
        else:
            raw.append(("word", m["word"], ""))
    out = []
    for i, (kind, value, particle) in enumerate(raw):
        nxt = raw[i + 1][1] if i + 1 < len(raw) and raw[i + 1][0] == "word" else ""
        prev = raw[i - 1][1] if i else ""
        if kind == "word" and prev != "공백":             # '공백 제외'는 글자 수 기준이다
            if len(value) > 1 and value.endswith("지") and re.match(r"말|마|않", nxt):
                kind = "hold"                              # 바꾸지 말고, 손대지 마시고
            elif value == "안" and _EDIT.fullmatch(nxt):
                kind = "hold"                              # 안 바꿔
            elif value == "필요" and nxt.startswith("없"):
                kind = "hold"
            elif _HOLD.fullmatch(value):
                kind = "hold"
            elif _DROP.fullmatch(value):
                kind = "drop"
            elif _EDIT.fullmatch(value):
                kind = "edit"
            elif _AUX.fullmatch(value):
                kind = "aux"
            elif _BREAK.search(value):
                kind = "break"
        out.append((kind, value, particle))
    return out


def _role(particle):
    """칸 이름 뒤 조사로 그 칸이 하는 일을 정한다."""
    if particle.startswith(("의", "에")):
        return "inside"        # 요약의 마지막 문장, 경력 기술에서 숫자
    if particle.endswith(("으로", "로", "처럼")):
        return "manner"        # 개조식으로, 불릿으로
    if particle.endswith(("과", "와", "이랑", "하고")) or not particle:
        return "open"          # 뒤에 다른 칸이 이어질 수 있다
    return "target"


class _Sentence:
    """한 문장에서 칸 묶음과 서술어를 짝짓는다. actions는 (칸, 'want'|'keep', 만) 목록이다."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.actions, self.whole_keep, self.broad, self.edit, self.other_edit = [], False, False, False, False
        self.group, self.joinable, self.clean_tail, self.contrast = [], False, True, ()

    def run(self):
        i = 0
        while i < len(self.tokens):
            kind, value, particle = self.tokens[i]
            if kind in ("field", "all"):
                self._member(i, kind, value, particle)
            elif kind == "punct":
                if value == ":" or value == "：":
                    if self.group:
                        self.group[-1] = (*self.group[-1][:2], "target")   # '요약:' 머리말
                self.joinable = bool(self.group) and value not in (":", "：")
            elif kind in ("edit", "hold", "drop"):
                i = self._predicate(i)
                continue
            elif kind == "break":
                self._close()
            else:
                self.clean_tail = kind == "aux" and self.clean_tail
                if value.endswith(("과", "와", "이랑", "및")):
                    self.joinable = True
                elif _LOOSE_END.search(value):
                    self.joinable = False
            i += 1
        # '요약만.' '아니요, 요약만요.'처럼 서술어 없이 끝난 '만'
        if self.group and self.clean_tail:
            only = [k for k, p, _ in self.group if k != "all" and "만" in p]
            self.actions += [(k, "want", True) for k in only]
            self.edit |= bool(only)
        return self

    def _member(self, i, kind, value, particle):
        role = _role(particle)
        if kind == "all":
            if role == "inside":
                return                             # '전체의 톤에 맞게'는 범위가 아니다
            role = "target"
        has_target = any(r == "target" for _, _, r in self.group)
        if kind == "field" and has_target and (role == "manner" or (not particle and self._ends_in_manner(i))):
            return                                 # '요약을 개조식으로', '요약을 불릿 세 개로' 의 형식
        if self.group and not self.joinable:
            self._close()                          # 앞 묶음은 서술어 없이 끝난 언급
        self.group.append((value, particle, role))
        self.joinable = role == "open"
        self.clean_tail = True

    def _ends_in_manner(self, i):
        for kind, value, _ in self.tokens[i + 1:]:
            if kind != "word":
                return False
            if value.endswith(("으로", "로")):
                return True
        return False

    def _predicate(self, start):
        end = start
        while (end + 1 < len(self.tokens) and self.tokens[end + 1][0] in ("edit", "hold", "drop", "aux")
               and not _SELF_END.search(self.tokens[end][1])):
            end += 1
        words = self.tokens[start:end + 1]
        last = words[-1][1]
        after = self.tokens[end + 1] if end + 1 < len(self.tokens) else None
        finished = (_SELF_END.search(last) or after is None or after[0] in ("punct", "field", "all")
                    or (after[0] == "word" and _NEXT_OK.fullmatch(after[1])))
        if finished:
            kinds = {k for k, _, _ in words}
            self._apply("hold" if "hold" in kinds else "drop" if "drop" in kinds else "edit", last)
        else:
            self._close()                          # '써 주셨어요', '유지 여부를'은 부탁이 아니다
        return end + 1

    def _apply(self, verb, last):
        fields = [(k, p, r) for k, p, r in self.group if k != "all"]
        whole = any(k == "all" for k, _, _ in self.group)
        if verb == "edit":
            self.edit = True
            self.broad |= whole
            if fields:
                only = any("만" in p for _, p, _ in fields)                      # '제목과 요약만'
                self.actions += [(k, "want", only) for k, _, _ in fields]
            elif self.contrast and not whole:
                self.actions += [(k, "want", False) for k in self.contrast]   # 유지하되 일부만 고침
            elif not whole:
                self.other_edit = True
            self.contrast = ()
        else:
            inside = [k for k, _, r in fields if r == "inside"]
            direct = [k for k, _, r in fields if r != "inside"]
            if verb == "drop":
                self.actions += [(k, "want", False) for k in inside]           # 요약에서 숫자는 빼 주세요
            self.actions += [(k, "keep", False) for k in direct]
            self.whole_keep |= whole
            self.contrast = tuple(direct) if re.search(r"(?:되|지만)$", last) else ()
        self.group, self.joinable, self.clean_tail = [], False, False

    def _close(self):
        self.group, self.joinable, self.clean_tail = [], False, False


def _sentences(text):
    text = "\n".join(_USER_LINE.sub("", line) for line in text.split("\n") if not _AI_LINE.match(line))
    for piece in _SENTENCE.findall(text):
        tokens = _tokens(piece)
        words = [v for k, v, _ in tokens if k not in ("punct",)]
        if not words:
            continue
        last_kind, last = next((k, v) for k, v, _ in reversed(tokens) if k != "punct")
        if last_kind not in ("aux",) and _NARRATIVE.search(last):
            continue                               # 지난 일을 말하거나 묻는 문장
        yield tokens


def _scope(text, *, guided=False):
    """None은 범위를 특정하지 못한 경우, 빈 튜플은 바꿀 칸이 없는 경우다."""
    state = {}
    broad = keep_whole = other_edit = edit = narrowed = False
    for tokens in _sentences(text):
        s = _Sentence(tokens).run()
        first = tokens[0][1] if tokens[0][0] == "word" else ""
        adds = any("도" in p for k, _, p in tokens if k == "field") or any(
            k == "word" and _ADD.search(v) for k, v, _ in tokens)
        only = any(action == "want" and is_only for _, action, is_only in s.actions)
        if only or (_RESET.match(first) and not adds and any(a == "want" for _, a, _ in s.actions)):
            state = {k: v for k, v in state.items() if v == "keep"}      # '요약만', '이번에는 요약을'
        narrowed |= only
        for key, action, is_only in s.actions:
            if not (only and action == "want" and not is_only):
                state[key] = action                                      # 같은 칸은 나중 말을 따른다
        broad |= s.broad
        keep_whole |= s.whole_keep
        other_edit |= s.other_edit
        edit |= s.edit
    wanted = {k for k, v in state.items() if v == "want"}
    kept = {k for k, v in state.items() if v == "keep"}

    if wanted and (narrowed or keep_whole or not broad):
        return tuple(k for k in FIELDS if k in wanted)
    if not broad and "bullets_by_source" not in kept and edit:
        # 채용 사이트마다 이름이 다른 '○○ 활동' 칸도 명시된 항목 단위로만 옮긴다.
        (count, _), (maximum, _) = _row_limits(text)
        if count and maximum:
            return ("bullets_by_source",)
    if keep_whole:
        return ()
    if kept:
        return tuple(k for k in FIELDS if k not in kept) if broad or other_edit else ()
    if guided and not broad:
        # 구성을 골라 시작할 때만 적용한다. 전체·특정 칸·유지 요청이 언제나 우선이다.
        return ("headline", "bullets_by_source")
    return None


def fields(message, *, guided=False):
    """요청한 칸이나 선택한 구성의 기본 칸을 화면 순서로 돌려준다."""
    keys = _scope(_request_text(message), guided=guided)
    return keys if keys and keys != tuple(FIELDS) else ()


def _default_rows(text):
    """구성만 골랐을 때의 기본 요청인지 구분한다. 전체·특정 칸·유지 요청을 포함하지 않는다."""
    return _scope(text, guided=True) == ("headline", "bullets_by_source") and _scope(text) is None


def schema(message, *, guided=False, choice="", db=None):
    text = _request_text(message)
    allowed = _scope(text, guided=guided)
    if allowed == ():
        return "\n사용자가 유지를 요청했다. 이력서 변경 제안이나 JSON 블록은 만들지 않는다.\n"
    data = {k: FIELDS[k] for k in (FIELDS if allowed is None else allowed)}
    how = ("요청한 칸의 본문은 아래 키의 값에만 담는다. 다른 칸의 초안은 생략한다." if allowed else
           "아래는 사용 가능한 칸의 예다. 요청한 칸만 골라 쓰고, 다른 키와 값은 생략한다.")
    if "bullets_by_source" in data:
        (count, at_most), (maximum, rule) = _row_limits(text)
        import doc_reference_schema
        is_reference = guided and doc_reference_schema.choice_kind(choice) == "resume"
        blueprint = {}
        if is_reference:
            import document_examples
            blueprint = document_examples.resume_blueprint(choice, db)
            if label := blueprint.get("impact_style_label"):
                how += f" 성과 배치는 ‘{label}’ 흐름에 맞춘다."
            if not count and (lines := blueprint.get("avg_bullets_per_item")):
                how += f" 경험당 불릿은 약 {lines:.1f}줄을 기준으로 삼는다."
            if not maximum and (width := blueprint.get("avg_bullet_chars")):
                how += f" 줄당 길이는 평균 {round(width)}자 안팎에 맞춘다."
        if guided and choice and not count and not maximum and _default_rows(text):
            import document_examples
            data["bullets_by_source"] = {"src_...": list(document_examples.resume_rows(choice, blueprint=blueprint))}
            how += (" 아래 배열의 각 자리에 그 역할을 하는 제출용 한 줄을 쓴다. "
                    "근거가 없는 줄은 뺀다. 예시의 설명이나 항목 이름은 출력하지 않는다.")
            if choice == "brief":
                width, _ = document_examples.brief_limits()
                how += (f" 고른 예시에서 가장 긴 줄은 공백 포함 {width}자다. 이 길이에 가깝게 경험 하나를 한 줄에 담는다. "
                        "관찰 결과와 조건이 함께 안 들어갈 때에만 둘째 줄로 분리한다. "
                        "배경이나 준비 과정은 덜어도 결정한 사람과 실제로 확인한 결과의 범위는 지킨다.")
            elif not is_reference:
                how += " 제시한 순서를 지킨다. 조건이나 결정한 사람이 달라질 때만 한 줄을 더 쓸 수 있다."
        if allowed and (count or maximum):
            how += " 항목 하나는 해당 경험의 배열에 문자열 한 개로 넣고, 여러 항목을 한 줄로 합치지 않는다."
        if allowed and count:
            how += " 항목은 모든 경험을 합쳐 %d개%s. 근거가 모자라면 나누어 늘리지 말고 필요한 근거를 묻는다." % (count, " 이내다" if at_most else "다")
        if allowed and maximum:
            how += (" 각 항목은 %s%d%s 이내다. 상한은 넘지 않을 한도이며 채울 목표가 아니다."
                    % ("공백 제외 " if rule == charcount.NO_SPACE else "", maximum, charcount.unit(rule)))
    return ("\n맞춤 이력서를 제안할 때는 답변 맨 끝에 JSON 블록 하나를 붙인다. " + how +
            "\n" + "```" + "v3-resume-patch\n" + json.dumps(data, ensure_ascii=False, indent=2) +
            "\n" + "```" + "\n")


def selected_patch(message, data, *, guided=False):
    if not isinstance(data, dict) or set(data) - FIELDS.keys():
        raise ValueError("이력서에서 고칠 수 없는 항목이 들어 있어요.")
    keys = _scope(_request_text(message), guided=guided)
    chosen = {k: v for k, v in data.items() if (keys is None or k in keys)
              and v and (not isinstance(v, str) or v.strip())}
    if any(k in chosen and not isinstance(chosen[k], str) for k in ("headline", "summary")):
        raise ValueError("제목이나 소개를 글로 읽을 수 없어요.")
    if not chosen:
        raise ValueError("부탁한 이력서 칸에 맞는 제안이 없어요.")
    return chosen


def _brief_note(rows):
    """짧은 요약 예시와 길이 차가 뚜렷한 때만 알린다. 줄을 자르거나 받기를 막지 않는다."""
    import document_examples

    longest, most = document_examples.brief_limits()
    lines = [[part.strip() for line in row if isinstance(line, str)
              for part in line.splitlines() if part.strip()]
             for row in rows.values() if isinstance(row, list)]
    width = max((charcount.count(part) for group in lines for part in group), default=0)
    length = max(map(len, lines), default=0)
    if width > 2 * longest:
        return (f"‘핵심만 짧게’에서 가장 긴 항목은 {width}자예요. "
                "직접 한 일을 먼저 남기고, 결과의 조건은 다음 줄에 나눠 보세요.")
    if length > most:
        return (f"‘핵심만 짧게’에서 한 경험이 {length}줄로 나뉘었어요. "
                "핵심 행동과 결과를 이해하는 데 꼭 필요한 조건만 남겨 보세요.")
    return ""


def size_note(message, data, *, brief=False, choice="", db=None):
    """줄 구분까지 포함해 제안 본문만 센다. 문장을 자르거나 내용을 덧붙이지 않는다.

    상한은 넘었을 때만 알린다. 개수는 '최대 3개'면 넘을 때만, '3개로'처럼 정한 수면
    모자랄 때도 알리되 근거 없이 나누어 채우라고 권하지 않는다."""
    text = _request_text(message)
    (count, at_most), (maximum, rule) = _row_limits(text)
    rows = data.get("bullets_by_source")
    warnings = []
    if isinstance(rows, dict) and not count and not maximum and _default_rows(text):
        if brief:
            note = _brief_note(rows)
            if note:
                warnings.append(note)
        elif choice and db is not None:
            import document_examples
            blueprint = document_examples.resume_blueprint(choice, db)
            lines = [[part.strip() for item in row if isinstance(item, str)
                      for part in item.splitlines() if part.strip()]
                     for row in rows.values() if isinstance(row, list)]
            if (expected := blueprint.get("avg_bullets_per_item")) and max(map(len, lines), default=0) > expected + 1:
                warnings.append(f"한 경험의 불릿 수가 선택한 구성의 평균인 약 {expected:.1f}줄보다 많아요.")
            if (width := blueprint.get("avg_bullet_chars")) and any(
                    charcount.count(part) > 2 * width for row in lines for part in row):
                warnings.append(f"선택한 구성의 평균 길이인 {round(width)}자보다 두 배 넘게 긴 불릿이 있어요.")
    if isinstance(rows, dict) and (count or maximum):
        items = [s.strip() for row in rows.values() if isinstance(row, list) for s in row
                 if isinstance(s, str) and s.strip()]
        if count and len(items) > count:
            warnings.append(f"요청한 항목은 {count}개{' 이내' if at_most else ''}이고 제안은 {len(items)}개예요.")
        elif count and not at_most and len(items) < count:
            warnings.append(f"요청한 항목은 {count}개인데 제안은 {len(items)}개예요. "
                            "근거가 더 있으면 알려 주세요. 한 경험을 나누어 수를 채우지는 않아요.")
        if maximum:
            over = [charcount.count(s, rule) for s in items if charcount.count(s, rule) > maximum]
            if over:
                unit = charcount.unit(rule)
                space = "공백 제외 " if rule == charcount.NO_SPACE else ""
                warnings.append(f"항목 {len(over)}개가 각 {space}{maximum}{unit}를 넘었어요. 가장 긴 항목은 {max(over)}{unit}예요.")
    if _PER_ITEM.search(text):
        # 헷갈리는 조건은 합계로 바꾸지 않는다. 명시한 합계가 함께 있을 때만 두 조건을 따로 본다.
        text = _PER_ITEM.sub("", text)
        if not _TOTAL.search(text):
            return " ".join(warnings)
    note = _total_size(text, data)
    return " ".join(warnings + ([note] if note else []))


def _total_size(text, data):
    if not (_LIMIT_PREFIX.search(text) or _LIMIT_SUFFIX.search(text)):
        return ""
    total = bool(_TOTAL.search(text))
    if not total and len(data) > 1:
        if re.search(r"각각|항목별|칸마다", text) or any(
                _LOCAL_LIMIT.match(text, _PARTICLE.match(text, match.end()).end())
                for match in _FIELD.finditer(text)):
            return ""
    total_text = _LIMIT_PREFIX.sub("최대 ", _TOTAL.sub("", text))
    maximum, rule, kind = questions.read_limit(total_text)
    if not maximum:
        maximum, rule, kind = questions.read_limit(_LIMIT_EDIT.sub(r"\1. ", total_text))
        if not maximum:
            return ""
    if kind == "bytes":
        rule = charcount.BYTES
    lines = [s for s in (data.get("headline"), data.get("summary")) if isinstance(s, str) and s.strip()]
    rows = data.get("bullets_by_source")
    lists = [data.get("skills"), *(rows.values() if isinstance(rows, dict) else ())]
    lines.extend(s.strip() for row in lists if isinstance(row, list) for s in row if isinstance(s, str) and s.strip())
    size = charcount.count("\n".join(lines), rule)
    if size <= maximum:
        return ""
    unit = charcount.unit(rule)
    space = "공백 제외 " if rule == charcount.NO_SPACE else ""
    return f"제안 본문은 {space}{size}{unit}예요. 분량 상한 {maximum}{unit}를 넘었어요."
