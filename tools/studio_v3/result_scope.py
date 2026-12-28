"""근거와 초안의 같은 결과에서 달라진 한정 표현·주체·인과를 확인한다."""

import re
import unicodedata
from typing import Iterator

import review_status


_SENTENCE_END = re.compile(r"[!?。！？;；]+|(?<![0-9])\.|\.(?![0-9])|\n[^\S\n]*\n")
_SOFT_BREAK = re.compile(r"[,，\r\n][,，\s]*")
_MAX_CLAUSE_LENGTH = 320

_OUTCOME = re.compile(
    r" (?:(?P<absent>(?:전혀 |하나도 |한 건도 )?없(?:음|다|었음|었다|습니다|었습니다|어요|었어요)"
    r"|제로(?:임|입니다|였음|였다)?|0 ?[건회개명])"
    r"|(?P<decrease>감소(?:함|했음|했다|했습니다)?)"
    r"|(?P<shrink>줄었(?:음|다|습니다))"
    r"|(?P<increase>증가(?:함|했음|했다|했습니다)?)"
    r"|(?P<grow>늘었(?:음|다|습니다))"
    r"|(?P<stable>유지(?:함|했음|했다|했습니다|됐음|됐다|됐습니다)?)"
    r"|(?P<no_event>발생하지 (?:않음|않았다|않았음|않았습니다)))$"
)
_ASK = {
    "cause": "원인을 다시 봐 주세요. 특정 원인으로 생긴 일만 셌다면 그 조건을 결과 곁에 남겨 주세요.",
    "time": "언제까지 확인한 결과인지 살펴보세요. 관찰한 기간이 빠지면 계속된 성과처럼 읽힐 수 있어요.",
    "location": "어디에서 확인한 결과인가요? 조사한 장소보다 넓게 읽히는지 살펴보세요.",
    "target": "어떤 사람이나 항목에 해당하는 결과인지 확인해 주세요. 대상이 생략되면 전체로 읽힐 수 있어요.",
    "condition": "특정 상황에서만 확인한 결과라면 그 조건이 문장에 남았는지 봐 주세요.",
    "part": "일부에서 확인한 결과가 전체의 성과처럼 읽히는지 봐 주세요.",
    "trial": "시험 운영 중 확인한 결과라면 그 단계가 드러나게 써 주세요.",
}

_SCOPE = re.compile(
    r"(?:"
    r"(?P<cause>(?<=[가-힣0-9])(?:으?로 인한|에 (?:따른|의한)|에서 비롯된)"
    r"| (?:때문에|탓에) (?:일어난|생긴|발생한))"
    r"|(?P<time>(?<!\S)(?:이후|이전|후|전|직후|직전|이래|동안)(?:에는|엔|에만|에|부터|까지)?"
    r"|(?<!\S)(?:기간|시간대)(?:에는|엔|에만|에))"
    r"|(?P<calendar>(?<!\S)(?:그 |이번 |지난 |다음 )(?:봄|여름|가을|겨울|주|달|해|주말|평일)"
    r"(?:에는|엔|에만|에|부터|까지)?"
    r"|(?<!\S)(?:(?:지난|최근|이번|다음) )?[0-9]{1,4}(?:년|개월|월|일|시간|주)"
    r"(?:에는|엔|에만|에|부터|까지)?"
    r"|(?<!\S)(?:당시|당일|주말|평일|새벽|오전|오후)(?:에는|엔|에만|에|부터|까지))"
    r"|(?P<target>(?<=[가-힣0-9])(?:에 한정(?:하여|해)|에 한(?:하여|해서|해)|"
    r"에 대해서만|[을를] 대상으로|에게(?:만|는)|에만)| 대상으로)"
    r"|(?P<location>(?<=[가-힣0-9])에서(?:만|는)?)"
    r"|(?P<condition> (?:경우|때|중|시)(?:에는|에만|에서만|는|만)?)"
    r")(?=$|[ ,，])"
)
_RESULT_NAME = re.compile(r"[가-힣A-Za-z0-9]+(?: [가-힣A-Za-z0-9]+){0,4}")
_NON_ASSERTIVE = re.compile(r"(?<!\S)(?:만약|거의|사실상|대체로|별로|딱히)(?!\S)")


def _without_subject_particle(name: str) -> str:
    if len(name.rsplit(" ", 1)[-1]) < 3 or not "가" <= name[-2] <= "힣":
        return name
    has_final_consonant = (ord(name[-2]) - ord("가")) % 28 != 0
    particles = "이은" if has_final_consonant else "가는"
    return name[:-1] if name[-1] in particles else name


def _ends_in_outcome(text: str, start: int, end: int) -> bool:
    tail = unicodedata.normalize("NFC", text[max(start, end - 64):end])
    return _OUTCOME.search(" " + " ".join(tail.split())) is not None


def _clauses(text: str) -> Iterator[str]:
    for sentence in _SENTENCE_END.split(text):
        start = 0
        tail_start = 0
        boundary = None
        for separator in _SOFT_BREAK.finditer(sentence):
            if _ends_in_outcome(sentence, tail_start, separator.start()):
                if boundary is not None:
                    yield sentence[start:boundary.start()]
                    start = boundary.end()
                boundary = separator
                tail_start = separator.end()
        # 뒤에 붙은 한정구를 별개 문장으로 떼어 내지 않는다.
        if boundary is not None and _ends_in_outcome(sentence, tail_start, len(sentence)):
            yield sentence[start:boundary.start()]
            start = boundary.end()
        yield sentence[start:]


def _results(text: str, *, skip_redundant: bool = False) -> Iterator[tuple[tuple[str, str], set[str]]]:
    for clause in _clauses(text):
        clause = clause.strip()
        if not clause or len(clause) > _MAX_CLAUSE_LENGTH:
            continue
        clause = " ".join(unicodedata.normalize("NFC", clause).split())
        if clause.startswith(("- ", "* ", "• ")):
            clause = clause[2:]
        outcome = _OUTCOME.search(clause)
        if outcome is None or _NON_ASSERTIVE.search(clause):
            continue

        subject = clause[:outcome.start()]
        if _VALUE.search(subject):
            continue
        scopes = []
        end = 0
        for marker in _SCOPE.finditer(subject):
            prefix = subject[end:marker.start()].strip(" ,，")
            kind = marker.lastgroup
            if kind == "calendar":
                if prefix and not prefix.endswith(("및", "고", "뒤", "이며", "이후", "후", "결과")):
                    continue
                kind = "time"
            elif not prefix and (kind != "time" or not scopes or scopes[-1][0] != "time"):
                continue
            scopes.append((kind, prefix))
            end = marker.end()

        name = subject[end:].strip(" ,，")
        if not _RESULT_NAME.fullmatch(name):
            continue
        name = _without_subject_particle(name)
        # 한정구의 어구가 결과 이름 안에도 그대로 있으면 그 범위는 여전히 읽힌다.
        kinds = {
            kind for kind, prefix in scopes
            if not skip_redundant
            or kind not in {"cause", "target", "location"}
            or f" {prefix} " not in f" {name} "
        }
        yield (name, outcome.lastgroup), kinds



# 숫자를 옮기면서 분모, 대상, 관찰 기간을 빼면 같은 숫자가 다른 뜻이 된다.
# 단순히 수식어를 세지 않는다. 결과 이름과 값 또는 변화 방향이 겹치는 문장끼리만 견준다.
_VALUE = re.compile(r"(?<!\d)\d{1,9}(?:\.\d+)? ?(?:%p?|퍼센트|건|명|개|회|분|초|시간|일|배|점|통|곳|원|(?:킬로|센티|밀리)?미터|km|cm|mm|kg)|절반")
_CHANGE = re.compile(
    r"(?P<down>낮(?:췄|춘|춤|아졌)|줄(?:었|였|임|인|어들|고|이는)|적었|짧아졌|내려갔|떨어졌|감소|단축|절감|앞당|인하)"
    r"|(?P<up>올(?:렸|랐|린|림)|높(?:였|임|아졌)|늘(?:었|렸|린|림)|길어(?:졌|진)|증가|상승|향상|나아졌)"
    r"|(?P<zero>사라졌|없(?:었|음|다|습|앴|도록)|(?:나오|발생하|확인되|관찰되|발견되)지 않|해소|제로|(?<!\d)0 ?(?:건|회|명))"
    r"|(?P<easier>번거로움을 덜|쉬워(?:졌|진)|쉽게 (?:했|함|만듦|만들)|수월해(?:졌|진)|수월하게 (?:했|함))"
    r"|(?P<observed>유지|기록|달성|확인|관찰|꼽혔|였(?:다|음)|이었)"
)
_UNCERTAIN = re.compile(r"목표|예정(?!표)|계획|기대|가정|예상|추정|아직|(?<!되지 )않았|제안만|면 좋|싶었|될 경우|라면|었으면|\?")
# 원문에 분명한 제한이 있을 때만 확인을 권한다. 조사의 유무와 띄어쓰기는 비교에서 제외한다.
_BOUND = re.compile(
    r"(?P<cause>[가-힣A-Za-z0-9]{2,15}?(?:으?로 인한|에 의한|에 따른|에서 비롯된| (?:때문에 |탓에 )?(?:생긴|생기던|발생한)))"
    r"|(?P<given>(?:(?:그|이|해당) (?:[가-힣]{1,9} ?){0,1}(?:병동|집단|가구|과정|프로그램|버전|환자군|기기|장비|사업|조직|설계안|지점|지역|유형|구역|기간|시간대|조|팀))"
    r"|(?:담당한|맡은) [가-힣]{1,8} (?:가구|구역|조|지점|팀|권역|사업장|매장|부서)|(?:직원|참여자|회원|고객|수강생) ?\d{1,3} ?명에게)"
    r"|(?P<part>일부|일정 구역|특정|소수의|한정된|주력 (?:제품|품목|상품)|상위 ?\d+ ?(?:개|곳|명))"
    r"|(?P<trial>시범|실험군|파일럿|베타 ?(?:테스트|테스터)|모의(?: ?점검| ?훈련| ?시험)?|시험 (?:기간|운영|구간|단계)|테스트 (?:기간|환경|단계))"
    r"|(?P<time>(?<!\S)(?:(?:학기|연|분기|월) ?(?:초|말)|오전|오후|새벽|심야|야간|출근길|퇴근길)(?=에|만|의| |$)|(?:(?:19|20)?\d{2}년 )?(?:상반기|하반기|[1-4]분기|\d{1,2}월)(?![가-힣]*급)"
    r"|(?:지난 |최근 |첫 |그 |이번 )?(?:\d{1,3} ?(?:일|개월|주)|[한두세네] (?:달|주|해)|사흘|이틀|일주일) ?(?:간|동안)"
    r"|(?<!\S)(?:첫|첫째|둘째|시행 첫) ?(?:날|주|달|해|분기)(?=에|만|의|부터| |$)"
    r"|(?<!\S)(?:(?:[가-힣]{2,8} )?(?:주간|주말|평일|시즌|성수기|비수기|동절기|하절기|방학|연휴|휴가철|장마철|신학기)|[가-힣]{2,8} 기간)(?=에는|동안|의 |에 |에만| |$)"
    r"|(?:[가-힣]{1,8} [가-힣]{1,7} 날(?=에|의|만| |$)|(?:주말|평일|피크|심야|오전|오후) ?시간대|(?:야간|주간|주말|평일) ?(?:근무)?조)"
    r"|(?:그|해당|측정|관찰|시행|작업) 기간|(?:지난|이번|그) (?:겨울|여름|가을|봄|달|해))"
    r"|(?P<site>\w{1,8} (?:한|1) ?(?:곳|군데|개소)(?=에|만|의| |$)|(?<!\S)[A-Z0-9]{1,3} ?(?:라인|사업소|동|호점)(?=에|만|의| |$))"
    r"|(?P<place>(?<!\S)(?:[가-힣A-Z0-9]{1,8} )?(?:거점|창고|물류센터|연구소|분소|영업소|병동|본관|별관|대리점|작업장|생산동|물류창고|점포|검사실|전시장|영업점|사업소)(?=에|의|만| |$))"
    r"|(?P<occasion>그럴 때|(?:이|그)때(?= |만|에)|(?:이|그|이런|그런) (?:경우|상황|조건)(?=에|일|만| |$))"
    r"|(?P<channel>안드로이드|(?<![a-zA-Z])(?:iOS|Android)(?![a-zA-Z])|모바일 ?(?:웹|앱)|(?:온라인|오프라인|유선|모바일|웹|방문) ?(?:채널|전용|접수|주문))"
    r"|(?P<area>(?<!\S)(?:[가-힣A-Za-z0-9]{1,9} )?(?:\d{1,3}|[A-Z])?(?:공장|지점|지역|사업장|권역|구역|매장|지사|사업부|센터)(?:에서만|에서|의|내|만)?(?= |$))"
    r"|(?P<target>에 한(?:해|하여|정)|에게만|(?:을|를)? ?대상(?:으로)?(?= |$)|에서만|에만 | 가운데 |(?<=[가-힣]) 중 (?=일부|상당수|소수|다수)| \d{1,4} ?명의 )"
)
_CUE = {
    **_ASK, "given": _ASK["target"], "area": _ASK["location"], "site": _ASK["location"],
    "place": _ASK["location"], "occasion": _ASK["condition"],
    "channel": "어떤 경로에서 확인한 결과인가요? 다른 경로에도 해당하는 것처럼 읽히는지 봐 주세요.",
    "parallel": "같은 시기에 바뀐 다른 조건이 있어요. 내 행동만으로 생긴 변화라고 설명할 근거가 있는지 확인해 주세요.",
}
_ACTIONS = re.compile(r"(?:했(?:으며|고|지만)|했(?:다|음)|한 뒤|전달|됐고|반영 및|그 결과)[, ]+")
_NOISE = {"평균", "수준", "기록", "전체", "결과", "달성", "대상", "확인", "작기", "직전", "가운데", "기간", "시간", "건수", "합계",
          "걸리", "걸린", "소요", "필요한", "다시", "이번", "단축", "분기", "인한", "동안", "감소", "개선", "이후", "운영", "대상으로", "처리한", "꾸준히", "지속적", "우선", "사이", "한동안", "매번", "거의", "눈에", "띄게", "최근", "유지", "관련"}


def _tokens(s):
    tokens = []
    for word in re.findall(r"[a-zA-Z0-9가-힣]+", s):
        if len(word) >= 3:
            word = re.sub(r"(?:부터|까지|에서|[이가은는을를의에])$", "", word)
        if len(word) >= 2 and not word[0].isdigit() and word not in _NOISE:
            if not word.endswith(("보다", "보다도", "까지")):
                tokens.append(word)
    return tokens


# '새로 뽑힌 직원에게'가 '직원에게'로 줄어드는 경우처럼 대상이 좁혀진 표현을 찾는다.
_RECIPIENT = re.compile(r"(?<!\S)([가-힣]{2,10}) ([가-힣]{2,12}?)(?:들)?에게(?:만|는|도)?(?= |$)")
# 앞 문장의 조건을 가져올 때 칸과 경험의 경계(빈 줄)는 절대로 넘지 않는다.
_REFERENCE = re.compile(r"^(?:(?:이후|그 뒤|그 결과)[, ]+)?(?:이때|그때|그럴 때|이들|그들|(?:이|그|해당|이런|그런) )")


# 독립된 경력·항목의 배경까지 성과 조건으로 오인하지 않도록, 앞 문장은
# 가리키는 말이 있거나 명시적으로 한정한 대상이 다시 나온 경우에만 확인한다.
_LIMITED = re.compile(r"(?P<term>[가-힣A-Za-z]{2,14})(?:에만|에서만|에 한(?:해|하여|정)|만을 대상으로)")
_NARROWER = re.compile(r"^(?:이후 )?(?:그|이|해당|같은) ([가-힣A-Z0-9]{1,10}?)(?:에서|에는|에|은|는|의|만)?(?= |$)")
_SETTING = re.compile(r"[가-힣A-Z0-9]{2,12}에서\s+")


def _context(previous, line, *, draft):
    if not previous or len(previous) > _MAX_CLAUSE_LENGTH:
        return ""
    if draft:
        # 같은 문단 안에서 '학기 초에 열쇠를 묶었다. 열쇠를 찾기 쉬워졌다.'처럼
        # 조건과 관찰을 나누어 쓴 글에도 앞 문장의 조건이 살아 있다.
        linked = re.match(r"^(?:이곳|그곳|여기|이렇게|그렇게|이에 |이후 |그 뒤|그 결과)", line)
        if linked or (set(_tokens(previous)) & set(_tokens(line)) and not _CHANGE.search(previous)):
            return previous
    if _REFERENCE.match(line):
        # '가게에서 ... 그 코너'에서 코너가 특정됐다면 앞의 가게까지 다시 요구하지 않는다.
        name = _NARROWER.match(line)
        if name and name[1] in previous:
            prefix = previous.rsplit(name[1], 1)[0]
            places = list(_SETTING.finditer(prefix))
            if places and len(prefix[places[-1].end():].strip()) > 0:
                return previous[places[-1].end():]
        return previous
    qualifiers = [previous[max(0, m.start() - 18):m.end()] for m in _LIMITED.finditer(previous)
                  if m['term'] in line and not _CHANGE.search(previous)]
    return " ".join(qualifiers)[:_MAX_CLAUSE_LENGTH]


def _contexts(text, *, draft=False):
    for block in re.split(r"\n[^\S\n]*\n", text):
        previous = ""
        for raw in _SENTENCE_END.split(block):
            if len(raw) > _MAX_CLAUSE_LENGTH * 3:
                previous = ""
                continue
            line = " ".join(unicodedata.normalize("NFC", raw).split())
            if not line:
                continue
            refer = _context(previous, line, draft=draft)
            if 4 <= len(line) <= _MAX_CLAUSE_LENGTH:
                yield line, refer
            previous = line


def _lost_recipient(line, other):
    compact = re.sub(r"\s+", "", other)
    for match in _RECIPIENT.finditer(line):
        qualifier, recipient = match.groups()
        if recipient not in compact and recipient[-3:] not in compact and recipient not in {"직원", "고객", "대상자", "회원", "참여자"}:
            continue
        if qualifier.endswith(("위해", "함께", "에게", "통해", "뒤에", "바로", "먼저", "다시", "직접", "미리", "따로", "각각")):
            continue
        stem = re.sub(r"(?:했던|받은|하는|하던|한|된|힌|인)$", "", qualifier)
        if len(stem) < 2 or qualifier.endswith(("을", "를", "의", "는", "에서", "으로", "하고", "이나", "처럼")):
            continue
        if stem not in compact and not re.search(r"(?:최근|신규|신입|신임|새로)", other):
            return True
    return False


def _measurements(text, *, draft=False):
    # 아주 긴 단일 문장, 숫자만 나열된 표 등은 해석하지 않는다.
    for line, refer in _contexts(text, draft=draft):
        if not (re.search(r"\d", line) or "절반" in line):
            continue
        if _UNCERTAIN.search(line):
            continue
        values = list(_VALUE.finditer(line))
        if not values or len(values) > 8:
            continue
        change = _CHANGE.search(line)
        context = f"{refer} {line}" if refer else line
        # 4명의 직원이 처리한 것과 4명으로 줄인 것을 나눠 본다.
        first = next((m for m in values if not line[m.end():].startswith(("의 ", " 차 ", " 동안", " 가운데 ", " 중 ", "에게 "))), values[-1])
        head = line[:first.start()]
        head = re.sub(r"(?:감소|단축|상승|증가|개선|분기당|월평균|평균|분기|기준|거의|매월|(?<![가-힣])(?:총|월|약))[ (]*$", "", head)
        if len(values) > 1 and re.search(r"\d+ ?명 (?:중|가운데) ", line):
            # 분모와 값이 모두 같은 비율은 표현이 달라져도 같은 관찰 집단인지 살핀다.
            yield "집단", context, {m.group().replace(" ", "") for m in values}, "집단"
            continue
        labels = _tokens(head)
        if not labels:
            continue
        numbers = {m.group().replace(" ", "").replace("퍼센트", "%") for m in values}
        # '만족도 설문 점수'나 '대기 시간 측정치'의 끝말만으로 서로 다른 지표를 묶지 않는다.
        if len(labels) > 1 and labels[-1] in {"점수", "수치", "측정치", "지표"}:
            labels.pop()
            if len(labels) > 1 and labels[-1] in {"설문", "조사", "평가"}:
                labels.pop()
        yield labels[-1], context, numbers, change.lastgroup if change else ""
        # 수치의 순서가 달라져도 각 수치 바로 앞의 지표를 확인한다. '20건에서 5건'은 하나로 둔다.
        for left, right in zip(values, values[1:]):
            middle = line[left.end():right.start()]
            if not re.search(r"[가-힣]{2,}\s+$", middle):
                continue
            keys = _tokens(middle)
            if keys and keys[-1] != labels[-1] and keys[-1] not in {"에서", "조정", "추가", "진행"}:
                value = right.group().replace(" ", "").replace("퍼센트", "%")
                part = re.split(r"[,，] ?|(?:었|였|하|됐)고 |(?:했|됐|었)으며 ", middle)[-1]
                # 앞 지표에만 붙은 '일부 지점' 등을 다음 지표와 섞지 않는다.
                yield keys[-1], context if part == middle else part + line[right.start():], {value}, ""


# '조정한 후 감소'처럼 순서만 쓴 경우에는 원인을 단정했다고 보지 않는다.
_PARALLEL = re.compile(r"(?:효과|기여|영향).{0,15}(?:따로|가려|알기|분리|단정).{0,10}(?:어렵|불가|못|없)"
                       r"|(?:같은 시기|동시에|함께).{0,24}(?:교체|변경|진행|도입|적용|시작|바뀌|바뀐)"
                       r"|(?:시기|기간).{0,6}겹[쳤치쳐침]")
_CAUSAL = re.compile(r"덕분에|때문에|영향으로|그 결과|에 힘입어|(?:개선|수정|도입|정비|유치|확보|변경|조정|전환|설치)(?:으?로|해서|해 )")


def _absent_bounds(line, other):
    compact = re.sub(r"\s+", "", other).lower()
    if _lost_recipient(line, other):
        yield "target"
    if _PARALLEL.search(line) and _CAUSAL.search(other) and not _PARALLEL.search(other):
        yield "parallel"
    for match in _BOUND.finditer(line):
        kind = match.lastgroup
        key = match.group().replace(" ", "").lower()
        if key in compact:
            continue
        if kind == "given":
            specific = re.sub(r"^(?:해당|그|이|담당한|맡은)|에게$", "", key)
            if specific in compact or specific.removesuffix("군") in compact:
                continue
            # 지시어만으로 장소나 기간의 누락을 단정하지 않는다.
            if specific in {"기간", "시간대", "유형", "장비", "팀", "조", "구역", "지점", "지역"}:
                head = line[:match.start()]
                terms = re.findall(r"[가-힣]{2,10}(?= (?:기간|근무|버전|시기|주문|유형|중|메뉴))", head)
                if not terms or any(t in compact for t in terms):
                    continue
        elif kind == "cause":
            term = re.split(r"으?로인한|에의한|에따른|에서비롯된|때문|탓에|생기던|생긴|발생한", key)[0]
            term = re.sub(r"(?:에서|되어|해|서|로)$", "", term)
            # 예전 문장 속 행동의 대상과 이번 결과의 원인을 구분한다.
            if term in re.sub(r"\s+", "", _ACTIONS.split(other)[-1]).lower():
                continue
        elif kind == "target":
            if key == "가운데":
                # '지원자 가운데 일부'의 모집단과 '여러 부문 가운데 결제 단계에서'의 실제 적용처를 구분한다.
                tail = line[match.end():]
                subset = re.match(r"(.{2,24}?)(?:단계|구간|항목|영역|부문|교육|유형)(?:에서|에만|의|만|에)", tail)
                if subset:
                    if not any(w.lower() in compact for w in _tokens(subset[1])):
                        yield kind
                    continue
            words = _tokens(re.sub(r"[을를]$", "", line[:match.start()]))[-3:]
            if not words:
                continue
            if len(words) >= 2 and words[-1] in {"유형", "대상", "집단", "지역"}:
                words.pop()
            if len(words) > 1:
                # '신규 가입 고객'을 '고객'만으로 줄였다면 누가 대상인지 알 수 없다.
                modifiers = [w for w in words[:-1] if not w.endswith(("했고", "하고", "하는", "되어", "에서", "대해"))]
                if modifiers:
                    words = modifiers
            if any(w.lower() in compact for w in words):
                continue
        elif kind == "site":
            name = re.sub(r"(?:한|1)(?:곳|군데|개소)$", "", key)
            if name in compact or re.search(r"(?:한|1)(?:곳|군데|개소)", compact):
                continue
        elif kind == "place":
            # '서울 물류센터'의 지명이 남았다면 약칭도 인정한다. 일반 동사 뒤의 장소는 그 이름만 비교한다.
            place = match.group().split()[-1]
            if place in {"본관", "별관"} and place not in compact:
                yield kind
                continue
            marker = re.match(r"\s*([A-Z0-9]{1,3} ?(?:동|호|층|구역|라인))", line[match.end():])
            if marker and marker[1].replace(" ", "").lower() in compact:
                continue
            if " " in match.group():
                name = match.group().split()[0].lower()
                if name in compact:
                    continue
                if name.endswith(("된", "는", "한", "후", "에서", "뒤", "전", "때", "받은", "고", "써서", "도록", "의", "로", "에")) or name in {"해당", "다른", "그", "이", "각", "당시", "같은"}:
                    if place in compact:
                        continue
            elif place in compact:
                continue
        elif kind == "occasion":
            if re.search(r"(?:[가-힣]면 | 때| 경우| 시(?:에| |$)| 동안| 상황|(?:이|그)때)", other):
                continue
        elif kind == "channel":
            if re.sub(r"(?:채널|전용|접수|주문)$", "", key) in compact:
                continue
        elif kind == "area":
            if line[match.end():].startswith(" 중 "):
                continue
            term = re.sub(r"(?:에서만|에서|의|내|만)$", "", key)
            if term in compact:
                continue
            name = re.sub(r"(?:공장|지점|지역|사업장|권역|구역|매장|지사|사업부|센터)$", "", term)
            if name and (name in compact or name in {"그", "이", "해당", "다른", "각", "전체", "현장", "본사"}):
                continue
        elif kind == "time":
            if key in {"운영기간", "시험기간", "테스트기간", "적용기간"} and any(
                    m.lastgroup == "trial" for m in _BOUND.finditer(line, 0, match.start())):
                continue
            term = re.sub(r"^(?:지난|최근|이번|그|(?=(?:19|20)\d\d년)(?:19|20))|(?:동안|간)$", "", key)
            stem = re.sub(r"(?:시간대|주간|기간|시즌|근무조)$", "", term)
            if term in {"하절기", "동절기", "성수기", "비수기"}:
                if term in compact or {"동절기": "겨울", "하절기": "여름"}.get(term, term) in compact:
                    continue
            elif (term in compact or (stem and stem in compact)
                    or any(m.lastgroup == kind for m in _BOUND.finditer(other))):
                continue
        elif any(m.lastgroup == kind for m in _BOUND.finditer(other)):
            continue
        yield kind


def _metric_notice(evidence, candidate):
    relevant = {}
    for label, line, values, direction in _measurements(evidence):
        group = relevant.setdefault(label, [])
        if len(group) < 12:
            group.append((line, values, direction))
    for label, line, values, direction in _measurements(candidate, draft=True):
        group = relevant.get(label)
        if not group or len(group) == 12:
            continue
        missing = None
        for old, prior, trend in group:
            if trend == "집단" and len(values & prior) < 2:
                continue
            if not (values & prior or (trend == direction and trend in {"down", "up"})):
                continue
            absent = set(_absent_bounds(old, line))
            missing = absent if missing is None else missing & absent
            if not missing:
                break
        if missing:
            return next(_CUE[kind] for kind in _CUE if kind in missing)
    return ""


def _event_notice(evidence, candidate):
    """'줄었다'와 '감소'처럼 동사가 달라진 긴 문장은 결과 주변에 같은 명사가 있을 때만 본다."""
    def events(s, *, draft=False):
        for line, refer in _contexts(s, draft=draft):
            if len(line) < 8 or _VALUE.search(line):
                continue
            if _UNCERTAIN.search(line) or _NON_ASSERTIVE.search(line):
                continue
            start = 0
            for action in _CHANGE.finditer(line):
                if action.lastgroup not in {"down", "up", "zero", "easier"}:
                    continue
                head = line[start:action.start()]
                words = _tokens(head)
                if not words:
                    continue
                # '문의가 줄었고, 폐기량도 줄었다'에서 앞 결과의 장소를 뒷 결과의 조건으로 쓰지 않는다.
                comma = line.find(",", action.end())
                end = len(line) if comma < 0 else comma
                clause = line[start:end]
                if refer and not start:
                    clause = refer + " " + clause
                yield clause, action.lastgroup, set(words[-4:])
                if comma >= 0:
                    start = comma + 1

    rows = []
    for line, trend, words in events(evidence):
        rows.append((line, trend, words))
        if len(rows) > 32:
            return ""
    if not rows:
        return ""
    for i, (line, trend, words) in enumerate(events(candidate, draft=True)):
        if i >= 64:
            break
        matches = []
        for old, way, terms in rows:
            shared = terms & words
            if way != trend:
                continue
            if not shared and (trend == "zero" or len(set(_tokens(line)) & set(_tokens(old))) < 4):
                continue
            # 짧은 부재 표현은 위의 결과 이름 전체 비교에서만 처리한다.
            if trend == "zero" and len(old) < 30 and len(line) < 30:
                continue
            # 짧은 글의 '문의', '오류' 같은 단어 하나만으로는 같은 결과인지 알 수 없다.
            if len(shared) == 1:
                if len(set(_tokens(line)) & set(_tokens(old))) < 2:
                    continue
                if len(old) < 30 and len(line) < 30:
                    continue
            # 의미를 바꿀 수 있는 명시적 한정만. 한정어와 같은 단어가 남은 경우는 보수적으로 건너뛴다.
            missing = set(_absent_bounds(old, line))
            if not missing:
                break
            matches.append(missing)
        else:
            if matches:
                kinds = set.intersection(*matches)
                if kinds:
                    return next(_CUE[k] for k in _CUE if k in kinds)
    return ""


# 요청이나 신고가 줄어도 실제 발생 횟수가 줄었다고 볼 수는 없다.
# 동사 바로 앞의 주어만 본다. 다른 문장에서 같은 사건의 변화를 직접 확인했다면 알리지 않는다.
_INDIRECT = r"요청|신고|제보|문의|신청|의뢰"
_COUNTED = re.compile(
    r"(?<!\w)(?P<event>[가-힣]{2,16}?)(?: ?(?:관련 )?(?P<via>" + _INDIRECT + r"))?"
    r"(?: ?(?:자체|건수|횟수|발생 건수|사례|건|수))?[이가은는을를도만]? ?"
    r"(?:\d+(?:\.\d+)? ?(?:건|회|%)(?:에서|으로|로)? ?){0,2}$"
)


def _reported_event_notice(evidence, candidate):
    if not re.search(_INDIRECT, unicodedata.normalize("NFC", evidence)):
        return ""

    def changes(text):
        for raw in _SENTENCE_END.split(text):
            if len(raw) > _MAX_CLAUSE_LENGTH * 3:
                continue
            line = " ".join(unicodedata.normalize("NFC", raw).split())
            for change in _CHANGE.finditer(line):
                if change.lastgroup not in ("down", "up", "zero"):
                    continue
                head = line[max(0, change.start() - 60):change.start()]
                tail = line[change.end():change.end() + 14]
                if (_UNCERTAIN.search(head) or _NON_ASSERTIVE.search(head) or _UNCERTAIN.search(tail) or
                        re.match(r"(?:는지|을지| 여부|지 않|하지 않|한 건 아니|다고 할 수|다는 근거|기를|려고|기 위해)", tail)):
                    continue
                counted = _COUNTED.search(head)
                if counted:
                    yield (counted["event"], change.lastgroup), counted["via"]

    indirect, direct = {}, set()
    for key, via in changes(evidence):
        if via:
            indirect[key] = via
        else:
            direct.add(key)
    if indirect:
        for key, via in changes(candidate):
            if not via and key in indirect and key not in direct:
                return f"기록은 {indirect[key]} 건수의 변화예요. 실제 발생 건수도 달라졌는지 확인해 주세요."
    return ""


def notice(evidence: str, candidate: str) -> str:
    """같은 결과를 뒷받침하는 근거마다 있던 한정이 빠졌으면 확인 문구를 반환한다."""
    if not evidence or not candidate or not evidence.strip() or not candidate.strip():
        return ""
    bounds = {}
    for key, kinds in _results(evidence, skip_redundant=True):
        bounds.setdefault(key, kinds).intersection_update(kinds)

    for key, kinds in _results(candidate):
        missing = bounds.get(key, set()) - kinds
        if missing:
            return next(_ASK[kind] for kind in _ASK if kind in missing)
    return (review_status.notice(evidence, candidate) or _reported_event_notice(evidence, candidate)
            or _metric_notice(evidence, candidate)
            or _event_notice(evidence, candidate))


# 주체·인과는 보낸 카드 한 건 안에서만 비교한다. 같은 일이라고 볼 만한
# 공통 표현이 있을 때만 확인을 권한다. 기록의 문장이나 수치는 알림에 넣지 않는다.
_OWNER = re.compile(r"(?<!\S)(?:제가|저는|내가|직접|본인이|본인 몫)(?: |$)")
_OTHER = re.compile(
    r"(?P<who>담당자|개발자|직원|선배|동료|선임|상사|관리자|책임자|교수|조교|지도교사|팀장|점장|실장|"
    r"과장|대리|부서장|센터장|업체|고객사|협력사|거래처|임원|팀|부서)(?:님)?(?:이|가|은|는|에서)(?= |$)"
)
_ACT = re.compile(
    r"(?P<verb>제안|확정|협상|합의|조정|승인|설계|기획|적용|도입|제작|시행|교체|점검|설치|추가|마감|결정|"
    r"관리|요청|개선|수정|진행|실행|배치|배포|운영|담당|주도|실시|해결|발견|구축|개발|체결|성사|검증)"
    r"(?:했(?:습니다|다|음|고|으며|어요)|함|하(?:고|여)|해(?= )|(?=[,. ]*$))"
)
_ACTIVE = re.compile(r"바꿨|바꾸었|(?<![가-힣])정했|맡았|직접 |제가 |저는 |내가 ")
_INTENT = re.compile(r"제안|건의|요청|논의|제시|보류|의견")
_CREDIT = re.compile(r"도왔|도움|보조|지원했|기여|기록했|참여했|함께|공동으로|협업")
_ATTRIBUTION = "결과만 보고 누가 한 일인지 알기 어려워요. 초안에서 내 일로 쓴 부분을 직접 맡았나요?"
_HANDOFF = "제안한 사람과 실제로 결정하거나 실행한 사람이 같나요? 내가 맡은 부분과 다른 사람이 한 일을 구분해 주세요."
_CAUSALITY = "기록에는 행동과 변화가 따로 적혀 있어요. 내 행동 때문에 달라진 건지 확실하지 않다면 두 사실을 나눠 적어 보세요."


# 결과 칸의 "표가 게시됨"과 서술어 "표를 게시했다"처럼 한글 조사와
# 피동·능동 어미만 달라도 주체가 바뀐다. 새 동사를 직종별로 열거하지 않는다.
_PASSIVE = re.compile(r"(?<![가-힣])([가-힣]{2,10})(?:이 |가 | )?(?:됨|됐|되어|돼|되었|된 |되다|완료)")
_DID = re.compile(r"(?<![가-힣])([가-힣]{2,10})(?:을 |를 | )?(?:했(?:습니다|다|음|고|으며|어요)|함)(?=$|[\s,])")
_COMMITTED = re.compile(r"(?<![가-힣])(?:정하|정해|정했|정함|정한|바꿨|바꿈)|기로 (?:했|함)|결정|승인|확정|채택|집행|구현|도입")
_DECIDER = re.compile(r"([가-힣A-Za-z]{1,9}(?:팀장|담당자|책임자|위원회|부장|과장|반장|실장|센터장|이사|대표|위원|팀|부서|본부|파트|업체)|"
                      r"담당자|책임자|위원회|반장|팀장|동료|상사|대표|교수|상급자|담당 [가-힣]{2,6})(?:님)?"
                      r"(?:이|가|은|는|께서|에서|의)?(?= |$)")
_DECISION = re.compile(r"승인|확정|결정|채택|정했|기로 (?:함|했)|최종 선정")
_REPORTED = re.compile(r"(?:았|었|했|였|췄|됐|겠)(?:는지|다고|다며|냐고)|(?:에 대한|여부를?|다는) (?:질문|보고|의견|평가|연락|확인)")
_EXPLICIT_LINK = re.compile(r"(?:그 결과|이로 인해|이에 힘입어|이 덕분에|그 덕분에|이를 통해|이 때문에|이 조치로)[, ]+")
_MEASURED = re.compile(r"\d[^.。\n]{0,24}(?:→|->|에서 ).{0,16}\d")


_TRANSITIVE = re.compile(r"(?:[가-힣\d]+[을를])\s+[^,.!?\n]{0,46}?(?<![가-힣])"
                         r"([가-힣]{1,8}(?:겼|렸|었|였|았|췄|쳤|봤|했|냈|썼|줬|뒀))"
                         r"(?:습니다|다|음|고|으며)?(?=[,.!?\s]|$)")
_ACTOR = re.compile(r"(?<![가-힣])([가-힣]{2,9})(?:가|께서|에서|이) ")
_CHECKED_CAUSE = re.compile(
    r"(?:직접|도움이?|효과가?)\s*(?:됐|되었|있었|있다|됐다|있음).{0,22}(?:응답|의견|확인|설문|진술)"
    r"|(?:전후|이전과 이후).{0,40}(?:비교|대조).{0,12}(?:결과|확인)"
    r"|(?:비교|대조).{0,18}(?:직접|주요|핵심) (?:원인|요인)"
)


def _carried_out_by_other(result, line):
    """결과에 명시된 사람이 목적어와 실행 동사만 남긴 문장에서는 사라졌는가."""
    if _CREDIT.search(line) or _INTENT.search(line) or _OTHER.search(line):
        return False
    verbs = {m[1] for m in _TRANSITIVE.finditer(line)}
    if not verbs:
        return False
    for clause in _SENTENCE_END.split(result):
        actor = _ACTOR.search(clause)
        if not actor or actor[1] in line or _OWNER.search(clause) or _REPORTED.search(clause):
            continue
        if not re.search(r"(?:담당|[가-힣](?:팀|장|사|자|관|원|님|교수|동료|부서|위원회|조교|직원|업체)$|^동료$)", actor[1]):
            continue
        if any(m[1] in verbs for m in _TRANSITIVE.finditer(clause, actor.end())):
            return True
    return False


def _authority_changed(action, result, line):
    """내가 초안을 작성하고 다른 사람이 확정한 경우를 보조 표현과 구별한다."""
    if not _COMMITTED.search(line) or _CREDIT.search(line) or _INTENT.search(line):
        return False
    if re.search(r"(?:승인|확정|결정|채택)(?:을|를|에|이|된|되어|돼|됐|받|된 뒤| 전| 후| 대기| 요청| 받아| 받| 이후| 여부)", line):
        return False
    # '위원회가 확정', '팀장 결정', '담당자가 열기로 함' 같이 사람과 결정이 한 절에 있어야 한다.
    for text in (action, result):
        for clause in re.split(r"[,，。\n]|(?<!\d)\.|\.(?!\d)|(?:했고|했으며|한 뒤) ", text):
            who = _DECIDER.search(clause)
            if not who or who[1] in line or not _DECISION.search(clause[who.end():]):
                continue
            if _OWNER.search(clause) or _CREDIT.search(clause):
                continue
            shared = set(_tokens(text)) & set(_tokens(line))
            if len(shared) >= 2 and (_DECISION.search(line) or _ACTIVE.search(line) or "정하" in line):
                return True
    return False


def _voice_changed(result, line):
    if _OWNER.search(result) or _OTHER.search(line) or _CREDIT.search(line) or _INTENT.search(line):
        return False
    if {m[1] for m in _PASSIVE.finditer(result)} & {m[1] for m in _DID.finditer(line)}:
        return True
    if not _DID.search(result):
        if re.search(r"(?:을|를) 맡아|(?:을|를) 맡았", line) and "맡" not in result:
            return True
        if "남아" in result and "남겼" in line:
            return True
    if _CAUSED.search(line) and not _CAUSED.search(result) and not _DID.search(result):
        return bool(_EFFECT.search(result) or _MEASURED.search(result))
    return False


def _role_note(result, line, described):
    verbs = {m["verb"] for m in _ACT.finditer(line)}
    if _carried_out_by_other(result, line):
        return _HANDOFF
    if not described and _voice_changed(result, line):
        return _ATTRIBUTION
    if not verbs and not _ACTIVE.search(line):
        return ""
    # '조사는 내가, 확정은 담당자가'에서 확정까지 내 몫으로 바뀌었는지 본다.
    for clause in re.split(r"[,，.\n]|(?:했고|했으며|한 뒤) ", result):
        who = _OTHER.search(clause)
        if not who or who["who"] in line or _CREDIT.search(line):
            continue
        if any(v in clause or (v == "수정" and "고쳐" in clause) for v in verbs):
            return _HANDOFF
        if len(set(_tokens(clause)).intersection(_tokens(line))) >= 3 and verbs.intersection(
                {"성사", "체결", "결정", "승인", "구축", "확정", "협상", "주도"}):
            return _HANDOFF
    if described:
        return ""
    if _INTENT.search(result) and not _INTENT.search(line) and verbs:
        return _HANDOFF
    if _OTHER.search(line) and not _ACTIVE.search(line) and not verbs.intersection({"개선", "발견", "해결"}):
        return ""
    if _OWNER.search(result) or _ACTIVE.search(result):
        return ""
    if any(m[0] != m["verb"] for m in _ACT.finditer(result)) and not _OTHER.search(result):
        return ""
    # 누가 한 일인지 적지 않은 메모가 본인의 제안이나 실행으로 바뀐 경우.
    new = _ACTIVE.search(line) or any(m[0] != m["verb"] or m["verb"] not in result for m in _ACT.finditer(line))
    if new and not _CREDIT.search(line):
        return _ATTRIBUTION
    return ""


# '변화가 관찰됐다'를 '내가 변화시켰다'로 쓰거나, 두 사실 사이에 인과를 더한 경우.
_CAUSED = re.compile(r"앞당겼|앞당김|(?:%[pP]?|건|점|명|배|원)(?:으?로) 올렸|끌어올림|줄였|줄임|줄인|늘렸|늘림|늘린|막았|막음|이?끌어(?:냈|냄)|높였|높임|낮췄|낮춤|만듦|없앴|감소시|향상시|방지했|절감했|단축했")
_LINK = re.compile(r"(?:덕분에|[가-힣]으로써|[가-힣]{2,9}(?:해|하여)|해 두어|바꿔서)[, ]+")
_SEQUENCE = re.compile(r"^(?:두(?:고|었)|둔|놓은|왔|본|보았|나서|보고|봤)")
_EFFECT = re.compile(
    r"줄어듦|줄어든|없었|빨라짐|낮아짐|줄었|감소|단축|사라졌|사라짐|늘었|증가|향상|상승|하락|개선됐|수월해졌|해소|드물|빨라졌|많아졌|적었|"
    r"자주|거의 없|내려(?:감|갔)|올라(?:감|갔)|낮아졌|높아졌|당겨졌|적어졌|많아짐"
)
_EXPLAINED = re.compile(r"결과로|때문에|원인이|덕분|이유|기여|그 결과|효과|해결했|에 따라|면서 생긴|검증했|영향으로")


def _cause_note(action, result, line, overlap):
    if not action or not (_EFFECT.search(result) or _MEASURED.search(result)) or _EFFECT.search(action):
        return ""
    if _EXPLAINED.search(result) or _CHECKED_CAUSE.search(result) or _CAUSED.search(result) or _LINK.search(result):
        return ""
    subjects = set(_tokens(action))
    shared = subjects.intersection(_tokens(line))
    if len(shared) < 2 or not (overlap - subjects) or len(shared | overlap) < 3:
        return ""
    if (_CAUSED.search(line) and not _CAUSED.search(action) and not _CREDIT.search(line)
            and not re.search(r"(?:요청|제안|건의|논의|보류)(?:했|함|$)", line)):
        return _CAUSALITY
    for link in (*_EXPLICIT_LINK.finditer(line), *_LINK.finditer(line)):
        after = line[link.end():]
        if _SEQUENCE.match(after) or link.group().rstrip(", ").endswith(("비해", "비교해", "관련해", "관해", "지난해", "제외해")):
            continue
        if (_EFFECT.search(after) and len(shared.intersection(_tokens(line[:link.end()]))) >= 2
                and len(overlap.intersection(_tokens(after))) >= (1 if "덕분" in link[0] else 2)):
            return _CAUSALITY
    return ""


def attribution_notice(blocks, candidate):
    """개별 경험의 기록과 견준다. 자료가 너무 길면 추측하지 않는다."""
    if not isinstance(blocks, dict) or not isinstance(candidate, str) or len(candidate) > 10000:
        return ""
    description = ("action", "role", "context", "decision", "story", "detail", "summary")
    keys = description + ("insight", "result_qual", "result")
    fields = {}
    for key in keys:
        raw = blocks.get(key)
        if not isinstance(raw, str):
            continue
        if len(raw) > 1500:
            return ""
        fields[key] = unicodedata.normalize("NFC", raw).strip()
    result = fields.get("result_qual") or fields.get("result") or ""
    action = fields.get("action", "")
    if not result:
        return ""
    outcome = set(_tokens(result))
    if len(outcome) < 2:
        return ""
    described = any(fields.get(k) for k in description)
    explained = any(_EXPLAINED.search(fields.get(k, "")) and outcome.intersection(_tokens(fields[k]))
                    for k in ("context", "decision", "summary", "insight"))
    for line, previous in _contexts(candidate, draft=True):
        if _UNCERTAIN.search(line) or _REPORTED.search(line):
            continue
        overlap = outcome.intersection(_tokens(line))
        if _authority_changed(action, result, line):
            return _HANDOFF
        if len(overlap) >= 2:
            role = _role_note(result, line, described)
            if role:
                return role
        if not explained and overlap:
            if previous and _EXPLICIT_LINK.match(line) and not _UNCERTAIN.search(previous):
                line = previous + " " + line
            cause = _cause_note(action, result, line, overlap)
            if cause:
                return cause
    return ""
