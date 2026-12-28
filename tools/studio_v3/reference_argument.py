"""참고 글이 물음에 답하는 방식을 읽고, 고정된 설명만 돌려준다."""

from dataclasses import dataclass
import re
import unicodedata

import ai_guides
import reference_expression
import reference_intent
import reference_sequence
import reference_style
import style_corpus


# 문항 유형과 별개로, 한 문항 안에서 요청한 상황·행동·결과 등을 가른다.
# 본문의 문장 역할과 맞을 때만 답을 읽는다.
_ASK_PARTS = {
    "background": re.compile(r"(?:당시\s*)?상황|배경|어떤\s*(?:일|사건)"),
    "problem": re.compile(r"(?:겪은|겪었던|부딪힌)\s*(?:문제|어려움|제약)|의견이\s*갈린|갈등(?:의|이 생긴)"),
    "task": re.compile(r"역할|기여도|담당한\s*일|(?:내|본인|자신)의?\s*몫"),
    "choice": re.compile(r"(?:선택|판단|결정)(?:의|한)?\s*(?:기준|이유)|(?:어떤|무슨)\s*기준|왜.*(?:선택|결정)"),
    "action": re.compile(r"(?:어떻게|무엇을)\s*(?:했|하였|바꿨|해결|극복|풀|준비|조율|설득)|(?:해결|대응|극복|조율)\s*(?:방식|과정|방법)|(?:한|취한)\s*행동"),
    "verify": re.compile(r"(?:검증|확인|측정)\s*(?:방법|과정|방식)|어떻게\s*(?:검증|확인|측정)"),
    "result": re.compile(r"결과|성과|(?:어떤|무엇이)\s*(?:변화|달라)|이후\s*어떻게\s*됐"),
    "lesson": re.compile(r"배운\s*(?:것|점)|깨달은\s*(?:것|점)|교훈|(?:얻은|느낀)\s*(?:것|점)"),
    "experience": re.compile(r"(?:관련|관련된|유사한|본인의|자신의)\s*(?:업무\s*)?경험"),
}
_PART_LABELS = {
    "background": "일이 벌어진 상황", "problem": "마주친 문제", "task": "본인이 맡은 몫",
    "choice": "그 방식을 고른 기준", "action": "직접 한 대응", "verify": "효과를 확인한 방법",
    "result": "행동 뒤 달라진 점", "lesson": "경험에서 배운 점",
}

# 문장 역할만 같아도 놓치는 관계다. 단서 하나로 입증 여부를 판단하지 않는다.
_CRITERION = re.compile(r"(?:기준|우선순위)(?:(?:으로|로)\s*(?:삼았|삼기로|정했|뒀|두었)|"
                        r"(?:을|를)\s*(?:세웠|정했|바꿨|마련했)|(?:은|는)\s*[^.?!]+(?:이었|였|입니|이다))|"
                        r"(?:부터|먼저)\s*(?:보기로|살피기로|확인하기로)")
_OLD_WAY = re.compile(r"(?:기존|종전|통상|보통|흔히|관행|늘 하던|그동안 쓰던|처음 떠올린|처음에 생각한)\s*")
_RULED_OUT = re.compile(r"한계|어렵|부족|번거|복잡|만으로는|그대로는|제외|포기|쓰지\s*않|택하지\s*않|대신|바꿔야|맞지\s*않|걸림돌")
_SIDE = re.compile(r"(?P<party>[가-힣]*(?:쪽|측|부서|팀|당사자|고객|이용자|사용자|담당자|동료|주민|직원|기관))"
                   r"(?:들)?(?:에서는|에선|은|는|이|가)\s*")
_PERSPECTIVE = re.compile(r"입장|관점|우려|걱정|부담|요구|원했|바랐|중요하게|중시|고집|선호|챙겨야|지켜야")
_OTHER_SIDE = re.compile(r"(?:^|[,，]\s*)(?:반면(?:에)?|한편)|(?:이었|였|았|었|됐|한)\s*(?:지만|는데)|"
                         r"(?<=[았었렸랐했])고[,，]\s*")
_RESOLVE = re.compile(r"공통|양쪽|서로|합의|절충|중재|조율|양보|조정안")
_DISAGREEMENT = re.compile(r"(?:의견|입장|요구|판단)(?:이|가)\s*(?:갈렸|달랐|엇갈렸|맞서|부딪혔)")
_REFERS_BACK = re.compile(r"^(?:그래서|이에(?:\s|,)|그(?:런|러한)?\s*(?:결과|뒤|과정|경험|일|일을|상황|점|선택|이유|때|순간)|"
                        r"이(?:로써|로 인해|러한?\s|런\s|\s*(?:문제|일|일을|경험|기준|방식|결과|교훈))|"
                        r"(?:앞서|당시)\s|덕분에|때문에)")
_COMPANY_AIM = re.compile(r"(?:풀|해결하|줄이|없애|높이|개선하|되살리|살리|돕|보호하|넓히|낮추|지키|막)"
                          r"(?:는|려|기\s*위|고자|어|아)|(?:문제|과제|불편|어려움|목표)")
_CHOICE_REASON = re.compile(r"때문|계기|맞닿|부합|공감|끌려|매력|닮|같아서|해\s*보고\s*싶|"
                            r"하고\s*싶|마음이\s*생겼|눈에\s*들어왔|관심이\s*생겼|바라던|점에서|고자\s+.{0,40}지원")
_SELF_CLAIM = re.compile(r"(?:저는|나는)\b.*(?:사람|편|성격)(?:입니|이|이라)|"
                         r"(?:제|저의|나의)\s*(?:강점|성향|습관|기준|장점|원칙|가치관)")
_CLAIM_DECLARATION = re.compile(r"^(?:제|저의|나의|내)\s*(?:강점|장점|성향|기준|원칙|습관|가치관)(?:은|는)\s")
_VALIDATION = re.compile(r"(?:전후|바꾸기\s*전|도입\s*전|이전(?:보다|과)|예전(?:보다|과)|"
                         r"바꾼\s*(?:뒤|후)|똑같은\s*조건|같은\s*조건|반복해서|다시\s*(?:해|시험|검증))")
_RESULT_LINK = re.compile(r"(?:^|[,，]\s*)(?:그\s*결과(?:[,，\s]|$)|이로써|이로\s*인해|덕분에)|"
                          r"(?:한|바꾼|적용한)\s*(?:뒤|후|결과)")
_FAILURE = re.compile(r"실패|실수|놓쳤|잘못|기대와\s*달리|계획대로\s*(?:되지|못)|약점|단점")
_APPLY = re.compile(r"(?:배운|익힌)\s*(?:것|기술|방법|내용|지식|원리|방식|도구).*(?:활용|적용|써서|살려|만들)")
_USE_PAST = re.compile(r"(?:배운|익힌|해\s*본|쌓은)\s*(?:방법|방식|기준|과정|경험|역량|기술|지식)"
                       r"(?:을|를)\s*(?:바탕|토대|기반)으로")
_FEEDBACK = re.compile(r"(?:들었|평가받|답해\s*주|전해\s*주|알려\s*주|말해\s*주|말했|답했|평가했)")
_GOAL = re.compile(r"목표|도전|끝까지|중단.*다시")
_PROJECT = re.compile(r"프로젝트|연구|과제|업무를\s*맡")
_HANDS_ON = re.compile(r"맡았|맡으면서|맡아\s|다뤄\s*본|다루면서|해\s*본|겪으면서|담당하면서|직접\s*했")

_EXECUTION = frozenset({"choice", "action", "verify"})

_RESULT_FIRST = "결과를 먼저 밝히고 그에 앞선 행동을 되짚음"
_ACTION_FIRST = "직접 한 일 뒤에 달라진 점을 보여 줌"
_TESTED_EFFECT = "검증 과정과 확인한 변화를 이어 효과를 뒷받침함"
_ALTERNATIVE = "기존 방법의 한계를 짚고 다른 방식을 고를 기준을 세움"
_ALTERNATIVE_EFFECT = "기존 방법의 한계에서 새 기준을 세우고 그 기준으로 바꾼 결과를 보여 줌"
_COMPANY_PROBLEM = "회사가 푸는 문제에서 내가 그 일을 고른 이유로 옮김"
_COMPANY_REASON = "회사가 하는 일과 자신이 중요하게 보는 점을 연결함"
_COMPANY_CONTEXT = "회사가 풀려는 문제를 짚음"
_VALUES = reference_expression.VALUES
_NEED_VALUES = "필요성을 짚고 " + _VALUES
_COMPANY_WORK = "회사가 하는 일을 설명함"
_CRITERION_COMPANY = "내 기준을 먼저 밝히고 그에 맞는 회사의 선택을 들어 지원 이유를 설명함"
_ROLE_COMPANY = "회사 사업에서 직무가 맡은 일을 좁혀 보고 그 일을 하려는 이유를 밝힘"
_PAST_COMPANY = "앞선 경험과 회사가 하는 일의 접점을 찾아 지원 이유를 밝힘"
_NEXT_STEP = " → 입사 뒤 할 일로 이어 감"
_CHOICE_EFFECT = "방법을 고른 이유부터 실행 과정과 그 뒤 달라진 점까지 보여 줌"
_LEARN_FROM_EFFECT = "직접 한 일과 그 결과를 짚고 거기서 일하는 기준을 끌어냄"
_PERSONAL_EXPERIENCE = "직접 해 본 일이나 거기서 얻은 생각에서 지원 이유를 끌어냄"
_PERSONAL_CLAIM = "자신의 판단이나 강점을 밝힘"
_APPLIED_LEARNING = "배운 방법을 실제 일에 옮겨 쓴 사례를 보여 줌"
_CLAIM_MISMATCH = "내세운 강점과 사례가 보여 주는 역량의 초점이 다름"
_LINK_EFFECT = "앞의 대응에서 나온 변화로 이어감"
_LINK_LESSON = "앞서 겪은 일이나 결과에서 배운 점으로 옮김"


def motive_question(move):
    """지원 이유를 어디에서 찾았는지에 따라 물음도 달라진다. 포부는 별도 요구로 유지한다."""
    values = move.removesuffix(_NEXT_STEP)
    if values == reference_expression.ABILITY and move.endswith(_NEXT_STEP):
        return "어떤 일을 하며 무엇을 익혔고, 그 역량을 입사 뒤 어떻게 쓸 것인가?"
    if values in (_VALUES, _NEED_VALUES):
        lead = "왜 이 일이 필요하고, " if values == _NEED_VALUES else ""
        return lead + "회사의 방향과 내 기준은 어떻게 맞닿아 있는가?" + (
            " 그 안에서 무엇을 이루려 하는가?" if move.endswith(_NEXT_STEP) else "")
    return {
        _CRITERION_COMPANY: "일터를 고를 때 내가 세운 기준은 무엇이고, 이 회사의 어떤 선택이 그 기준에 맞는가?",
        _ROLE_COMPANY: "회사가 하는 일 중 이 직무의 어떤 업무에 끌려 지원했는가?",
        _PAST_COMPANY: "내가 해 본 일이 이 회사의 어떤 업무와 맞닿아 지원했는가?",
        _COMPANY_PROBLEM: "회사가 풀려는 어떤 문제에 관심을 갖고 지원했는가?",
        _PERSONAL_EXPERIENCE: "직접 해 본 일에서 무엇을 느껴 이 일을 택했는가?",
    }.get(move.removesuffix(_NEXT_STEP), "")


@dataclass
class _Paragraph:
    sentences: list
    roles: tuple
    strong: set
    intent: dict
    entry_link: str
    dialogue: bool
    scene: bool
    company_named: bool
    expressions: tuple

    @property
    def focus(self):
        key = self.intent.get("focus", "")
        not_done = reference_intent._matchers()[1]["not_done"]
        for i in self.intent.get("support", ()):
            text = self.sentences[i - 1]
            if self.roles[i - 1] in _EXECUTION:
                return key
            if key == "knowledge" and _HANDS_ON.search(text) and not (_SIDE.match(text) or not_done.search(text)):
                return key
        return ""

    @property
    def beginning(self):
        return self.sentences[0]

    def hits(self, pattern):
        return any(pattern.search(sentence) for sentence in self.sentences)


def _requests(question):
    # 작성 화면 쪽 단서를 우선 쓴다. 거기서 모르는 물음은 수집 사전에서 찾는다.
    clauses = [text for _, text, _ in reference_style._sentences(question)]
    types = set()
    for clause in clauses:
        types.update(ai_guides.detect_question_types(clause) or style_corpus.classify_qtypes(clause))
    return types, {role for role, cue in _ASK_PARTS.items() if any(cue.search(clause) for clause in clauses)}


def _read(row, reading, *, scene, company):
    steps = reading["steps"]
    sentences = [unicodedata.normalize("NFC", reference_sequence.without_prefix(text, step.get("marks")))
                 for text, step in zip(row[3], steps)]
    # 같은 문장이라도 실제로 한 행동과 단순 언급은 가른다.
    not_done = reference_intent._matchers()[1]["not_done"]
    personal = reference_sequence._rules()[2]["personal"]

    def asserted_role(text, step):
        if step["role"] in (_EXECUTION | {"result"}) and not_done.search(text):
            return ""
        if step["role"] in _EXECUTION and _SIDE.match(text) and not personal.search(text):
            return ""
        if step["role"] in {"future", "detail"} and _CLAIM_DECLARATION.match(text):
            return "claim"
        if step["strong"]:
            return step["role"]
        return "problem" if _DISAGREEMENT.search(text) else ""

    roles = tuple(asserted_role(text, step) for text, step in zip(sentences, steps))
    return _Paragraph(sentences, roles, set(roles) - {""}, reading.get("intent", {}),
                      steps[0]["link"], bool(reference_style._SPOKEN.search(row[0])), scene,
                      bool(company and any(company in reference_sequence._compact(text)
                                           for text, role in zip(sentences, roles) if role == "motive")),
                      tuple(reference_expression.move(s) for s in steps))


def _ordered(roles, *wanted):
    """원문의 앞뒤를 확인한다. 문장 개수나 같은 역할의 반복은 판단 근거로 쓰지 않는다."""
    steps = iter(roles)
    return all(role in steps for role in wanted)


def _company_reason(p, previous):
    if _VALUES in p.expressions:
        return True
    reasons = [text for text, role in zip(p.sentences, p.roles) if role == "motive"]
    if not reasons or p.intent.get("bare"):
        return False
    cues = reference_sequence._rules()[2]
    tied_to_company = any(_CHOICE_REASON.search(text) and (
        cues["company"].search(text) or cues["bridge"].search(text) or p.company_named) for text in reasons)
    if tied_to_company:
        return True
    return bool(previous and "company" in previous.strong and (
        _REFERS_BACK.match(p.beginning) and any(_CHOICE_REASON.search(t) for t in reasons)))


def _uses_past(p):
    return p.hits(reference_sequence._rules()[2]["past_link"]) or p.hits(_USE_PAST)


def _personal_reason(p):
    if p.intent.get("bare"):
        return False
    return any(role == "motive" and _CHOICE_REASON.search(text)
               for text, role in zip(p.sentences, p.roles))


def _party_accounts(text):
    accounts = set()
    for clause in _OTHER_SIDE.split(text):
        if _PERSPECTIVE.search(clause):
            accounts.update(match["party"] for match in _SIDE.finditer(clause))
    return accounts


def _two_sides(p, previous):
    # 대조로 이은 사람·집단의 입장이 양쪽에 있어야 한다.
    earlier = set()
    if previous and _OTHER_SIDE.search(p.beginning):
        earlier = set().union(*map(_party_accounts, previous.sentences))
    for sentence in p.sentences:
        accounts = _party_accounts(sentence)
        if _OTHER_SIDE.search(sentence) and accounts and len(earlier | accounts) > 1:
            return True
        earlier.update(accounts)
    return False


def _rejected_way(p, previous):
    if not p.hits(_CRITERION):
        return False
    source = p.sentences
    if previous and (_REFERS_BACK.match(p.beginning) or p.entry_link == reference_intent.dictionary()["links"]["contrast"]):
        source = [*previous.sentences, *source]
    old = ruled_out = False
    for text in source:
        old = old or bool(_OLD_WAY.search(text))
        if old and _RULED_OUT.search(text):
            ruled_out = True
        if ruled_out and _CRITERION.search(text):
            return True
    return False


def _parallel_evidence(p, cues):
    earlier = set()
    for text, role in zip(p.sentences, p.roles):
        if role not in _EXECUTION:
            continue
        names = reference_intent._signals(text)
        if earlier and names - earlier and cues["parallel"].search(text):
            return True
        earlier.update(names)
    return False


def _evidence_descriptions(name):
    return (f"‘{name}’의 사례로 내세운 강점을 뒷받침함",
            f"{name} 과정과 뒤따른 변화로 사례를 설명함",
            f"‘{name}’의 구체적인 사례를 제시함")


def _move(p, previous, types):
    roles = p.strong
    executed = roles & _EXECUTION
    cues = reference_sequence._rules()[2]
    result_is_effect = "result" in roles and p.hits(_RESULT_LINK)
    if _VALUES in p.expressions:
        reason = _NEED_VALUES if _ordered(p.expressions, reference_expression.NEED, _VALUES) else _VALUES
        return reason + (_NEXT_STEP if "future" in p.roles[p.expressions.index(_VALUES) + 1:] else "")
    if (reference_expression.ABILITY in p.expressions and "motive" not in p.strong
            and "future" in p.roles[p.expressions.index(reference_expression.ABILITY) + 1:]):
        return reference_expression.ABILITY + _NEXT_STEP
    # 마지막에 포부가 붙어도 앞서 어떤 근거로 지원 이유를 설명했는지 남긴다.
    if _personal_reason(p) and _ordered(p.roles, "company", "motive"):
        tail = _NEXT_STEP if _ordered(p.roles, "company", "motive", "future") else ""
        if _ordered(p.roles, "claim", "company", "motive"):
            return _CRITERION_COMPANY + tail
        if _ordered(p.roles, "bridge", "company", "motive"):
            return _PAST_COMPANY + tail
        if _ordered(p.roles, "company", "job", "motive"):
            return _ROLE_COMPANY + tail
    if _company_reason(p, previous):
        company_aim = p.hits(_COMPANY_AIM) or (previous and "company" in previous.strong and previous.hits(_COMPANY_AIM))
        return (_COMPANY_PROBLEM if company_aim else _COMPANY_REASON) + (
            _NEXT_STEP if _ordered(p.roles, "motive", "future") else "")
    if _two_sides(p, previous):
        if executed and p.hits(_RESOLVE):
            return "같은 일을 보는 양쪽의 입장을 나란히 두고 조율에 나선 행동을 보여 줌"
        return "같은 일을 보는 양쪽의 입장을 대비함"
    if _rejected_way(p, previous):
        if result_is_effect and _ordered(p.roles, "choice", "action", "result"):
            return _ALTERNATIVE_EFFECT
        return _ALTERNATIVE
    claim = p.intent.get("claim")
    if claim and p.focus and claim != p.focus:
        return _CLAIM_MISMATCH
    if p.scene:
        if executed and p.dialogue:
            return "그때 오간 말과 이어진 행동을 장면으로 보여 줌"
        if executed and ("성장·가치관" in types or p.hits(_SELF_CLAIM)):
            return "장면 속에서 자신이 한 일을 보여 주며 성향을 드러냄"
        return "일이 벌어진 순간을 장면으로 보여 줌"
    if "quote" in roles and not executed:
        return "따로 놓인 인용 한 줄로 글을 엶"
    if _ordered(p.roles, "question", "action"):
        return "질문을 던지고 직접 한 일을 예로 답함"
    if "question" in roles and roles <= {"question", "detail"}:
        return "질문을 던져 읽을 초점을 열어 둠"
    if result_is_effect and _ordered(p.roles, "action", "result"):
        if _ordered(p.roles, "action", "result", "lesson"):
            return _LEARN_FROM_EFFECT
        if _ordered(p.roles, "action", "result", "future"):
            if _ordered(p.roles, "choice", "action", "result", "future"):
                return _CHOICE_EFFECT + _NEXT_STEP
            if not p.focus:
                return _ACTION_FIRST + _NEXT_STEP
    if "future" in roles and not (executed and p.focus and _ordered(p.roles, "action", "future")):
        if "bridge" in roles or p.hits(cues["bridge"]) or _uses_past(p):
            return "해 본 방법이나 배운 점을 앞으로 할 일에 연결함"
        return "앞으로 하고 싶은 일이나 실행 방향을 밝힘"
    if "motive" in roles:
        if _personal_reason(p) and (_ordered(p.roles, "action", "motive") or _ordered(p.roles, "lesson", "motive")):
            return _PERSONAL_EXPERIENCE
        if _personal_reason(p):
            return "일에 끌린 까닭을 자신의 관점에서 설명함"
        return "지원했다는 결론을 밝힘"
    if _parallel_evidence(p, cues):
        return "서로 다른 역량을 보여 주는 행동을 나란히 제시함"
    first_event = next((role for role in p.roles if role in _EXECUTION or role == "result"), "")
    if first_event == "result" and executed:
        return _RESULT_FIRST
    if "lesson" in roles and _ordered(p.roles, "action", "lesson"):
        return "직접 한 일에서 배운 점이나 일하는 기준을 끌어냄"
    if result_is_effect and (_ordered(p.roles, "verify", "result") or (executed and p.hits(_VALIDATION))):
        return _TESTED_EFFECT
    if executed and p.hits(cues["applied_learning"]) and p.hits(_APPLY):
        return _APPLIED_LEARNING
    if executed and p.dialogue and p.hits(_FEEDBACK) and p.hits(_SIDE):
        return "상대가 한 말을 덧붙여 자신의 행동에 대한 반응을 보여 줌"
    if p.focus == "knowledge" and "bridge" in roles:
        return "실제로 맡아 본 일에서 얻은 이해를 직무와 연결함"
    if p.focus and executed:
        name = reference_intent.describe(p.intent)["name"]
        backed, outcome, example = _evidence_descriptions(name)
        if claim == p.focus or (previous and p.focus == previous.intent.get("claim")):
            return backed
        if result_is_effect:
            return outcome
        return example
    if "bridge" in roles:
        return "경험과 하려는 일에서 맞닿는 점을 짚음"
    if _ordered(p.roles, "problem", "choice"):
        return "문제의 제약을 짚고 거기에 맞춰 고른 대응을 설명함"
    if _ordered(p.roles, "claim", "action") and p.hits(cues["example"]):
        return "먼저 밝힌 주장에 실제로 한 일을 예로 듦"
    if result_is_effect and executed:
        return _ACTION_FIRST
    if "company" in roles:
        return _COMPANY_CONTEXT if p.hits(_COMPANY_AIM) else _COMPANY_WORK
    if "claim" in roles:
        return _PERSONAL_CLAIM
    if "result" in roles:
        return "경험 뒤에 나타난 변화를 보여 줌"
    if "lesson" in roles:
        return "경험에서 얻은 배움이나 판단을 밝힘"
    if "task" in roles:
        return "여러 사람이 한 일에서 자신이 맡은 부분을 짚음"
    if "problem" in roles:
        return "직면한 문제나 당시의 제약을 보여 줌"
    if executed:
        return "실제로 한 일이나 선택을 구체화함"
    if "job" in roles:
        return "직무에서 맡을 일이나 업계가 풀어야 할 과제를 짚음"
    if "background" in roles:
        return "경험을 이해하는 데 필요한 당시 상황을 설명함"
    return ""


def _task(p, previous, types, parts):
    labels = {}
    roles = p.strong
    backed = roles & _EXECUTION or p.focus
    coordination = p.focus in {"coordinate", "handover", "team"} or _two_sides(p, previous)
    prior_problem = previous and "problem" in previous.strong and _REFERS_BACK.match(p.beginning)
    for role in p.roles:
        if role == "motive" and "지원동기" in types:
            if _company_reason(p, previous):
                labels[role] = "이 회사를 고른 이유"
            elif _personal_reason(p):
                labels[role] = "지원을 결심한 이유"
        elif role == "company" and "지원동기" in types and "motive" not in roles:
            labels[role] = "지원한 회사가 하는 일"
        elif role == "future" and "입사 후 계획" in types:
            labels[role] = "입사 뒤에 할 일"
        elif role == "job" and "직무이해" in types:
            labels[role] = "직무에서 맡을 일에 대한 이해"
        elif role == "job" and "산업 이슈" in types:
            labels[role] = "산업이나 시장에서 다룰 과제"
        elif role == "motive" and "직무전환" in types and _personal_reason(p):
            labels[role] = "다른 일을 택한 이유"
        elif role in _EXECUTION and "experience" in parts and role not in parts:
            labels["ability"] = "관련 경험에서 직접 한 일"
        elif role in parts and not (role == "result" and not p.hits(_RESULT_LINK) and
                                     p.hits(reference_sequence._rules()[2]["prior_period"])):
            labels[role] = _PART_LABELS[role]
        elif role in _EXECUTION and coordination and ("협업·갈등" in types or "problem" in parts):
            labels["cooperate"] = "다른 사람과 함께 일한 방식"
        elif role in _EXECUTION and backed and types & {"직무역량", "직무 강점·기여"}:
            labels["ability"] = "역량을 쌓거나 발휘한 경험"
        elif role == "bridge" and p.focus == "knowledge" and types & {"직무역량", "직무 강점·기여"}:
            labels["ability"] = "직접 맡아 본 일에서 얻은 지식"
        elif role in _EXECUTION and "문제해결" in types and ("problem" in roles or p.focus or prior_problem):
            labels["solve"] = "문제를 풀기 위해 한 일"
        elif role in {"claim", "lesson", "action"} and "성장·가치관" in types:
            if p.hits(_SELF_CLAIM) or p.scene and backed or role == "lesson":
                labels["values"] = "일하는 성향과 기준"
        elif role == "problem" and "실패·약점" in types and p.hits(_FAILURE):
            labels[role] = "실수하거나 부족했던 점"
        elif role in _EXECUTION and "실패·약점" in types and p.hits(_FAILURE):
            labels["recovery"] = "실수나 약점에 대응한 방식"
        elif role in _EXECUTION and "도전·목표" in types and p.hits(_GOAL):
            labels["challenge"] = "목표에 다가가기 위해 한 일"
        elif role in _EXECUTION | {"task"} and "주요 프로젝트" in types and p.hits(_PROJECT):
            labels["project"] = "대표 업무에서 맡거나 해낸 일"
    return " · ".join(labels.values())


def _bridge(p, previous):
    if not previous:
        return ""
    forward = p.strong
    before = previous.strong
    links = reference_intent.dictionary()["links"]
    explicitly_tied = bool(_REFERS_BACK.match(p.beginning))
    if _company_reason(p, previous) and "company" in before:
        return "앞서 짚은 회사의 일에서 지원 이유로 옮김"
    if _two_sides(p, previous) and _OTHER_SIDE.search(p.beginning):
        return "같은 상황을 다른 쪽의 입장에서 봄"
    if p.focus and p.focus == previous.intent.get("claim"):
        return "앞에서 내세운 강점을 행동으로 뒷받침함"
    if p.focus and previous.focus and p.focus != previous.focus and not explicitly_tied and (
            p.entry_link in (links["parallel"], links["list_last"]) or
            ("result" in forward and "result" in before and p.hits(_RESULT_LINK) and previous.hits(_RESULT_LINK))):
        return "앞과 다른 역량을 보여 주는 근거를 나란히 둠"
    if "result" in forward and before & _EXECUTION and _RESULT_LINK.match(p.beginning):
        return _LINK_EFFECT
    if "lesson" in forward and before & (_EXECUTION | {"result"}) and explicitly_tied:
        return _LINK_LESSON
    if forward & {"bridge", "future"} and before & (_EXECUTION | {"result", "lesson"}) and (
            explicitly_tied or _uses_past(p)):
        return "앞의 경험에서 앞으로 맡을 일로 이어감"
    if forward & _EXECUTION and before & {"claim", "problem", "task"} and explicitly_tied:
        return "앞에서 제시한 문제나 주장을 행동의 근거와 이음"
    if forward & _EXECUTION and previous.scene and explicitly_tied:
        return "앞에서 보여 준 장면에서 자신의 행동으로 이어감"
    if p.entry_link == links["example"] and before & {"claim", "motive", "lesson"} and forward & _EXECUTION:
        return "앞에서 한 말을 실제 사례로 구체화함"
    if p.entry_link == links["list_first"] and "claim" in before and p.focus:
        return "앞에서 밝힌 판단을 뒷받침할 첫 근거를 듦"
    if p.entry_link == links["answer"] and forward - {"detail", "question"}:
        return "앞의 질문에서 그에 대한 답으로 옮김"
    if p.entry_link == links["company_to_experience"] and "company" in before and forward & _EXECUTION:
        return "회사의 일에서 자신이 해 본 일로 화제를 옮김"
    if p.entry_link in (links["parallel"], links["list_last"]) and forward & _EXECUTION and before & _EXECUTION:
        return "앞 사례에 다른 근거를 더함"
    if "quote" in before and (p.scene or forward & _EXECUTION):
        return "따로 둔 첫 문장에서 경험 이야기로 들어감"
    # 접속어가 실제로 있을 때만 전환 관계를 붙인다. 앞에 주장이 있었다는
    # 사실만으로 뒤의 행동을 그 주장의 근거라고 단정하지 않는다.
    if p.entry_link in (links["contrast"], links["because"], links["example"], links["list_first"],
                        links["list_last"], links["parallel"], links["later"]):
        return p.entry_link
    return ""


def analyze(question: str, answer: str, company: str = "") -> list[dict]:
    """원래 본문 문단의 순번과 그 문단에서 확인되는 답·근거·이음을 반환한다."""
    profile, rows = reference_style.read_structure(answer)
    types, parts = _requests(question)
    name = reference_sequence._compact(re.sub(r"주식회사|\(주\)", "", company))
    name = name if len(name) >= 2 else ""
    result = []
    previous = None
    for meta, row, reading in zip(profile["paragraphs"], rows, reference_sequence.read(rows, company)):
        scene = any(reference_style._SCENE.search(text) or reference_style._role(text, opening=True) == "scene"
                    for text in row[3])
        paragraph = _read(row, reading, scene=scene, company=name)
        result.append({"index": meta["index"], "task": _task(paragraph, previous, types, parts),
                       "move": _move(paragraph, previous, types), "bridge": _bridge(paragraph, previous)})
        previous = paragraph
    return result


def differences(expected, observed) -> dict[int, str]:
    """나란히 놓인 분석 중 양쪽의 단서로 확인할 수 있는 차이만 남긴다."""
    evidence, claims = {}, set()
    action_first = {_ACTION_FIRST, _TESTED_EFFECT, _ALTERNATIVE_EFFECT, _CHOICE_EFFECT, _LEARN_FROM_EFFECT}
    for key, intent in reference_intent.dictionary()["intents"].items():
        backed, outcome, example = _evidence_descriptions(intent["name"])
        evidence.update({backed: key, outcome: key, example: key})
        claims.add(backed)
        action_first.add(outcome)
    company = {_COMPANY_PROBLEM, _COMPANY_REASON, _COMPANY_CONTEXT, _COMPANY_WORK, _ROLE_COMPANY, _PAST_COMPANY}
    personal = {_PERSONAL_EXPERIENCE, _PERSONAL_CLAIM}
    alternative = {_ALTERNATIVE, _ALTERNATIVE_EFFECT}
    result = {}
    for position, (want, got) in enumerate(zip(expected, observed)):
        left, right = (row["move"].removesuffix(_NEXT_STEP) for row in (want, got))
        left_focus, right_focus = evidence.get(left), evidence.get(right)
        pair = {left, right}
        if left in (_NEED_VALUES, _VALUES) and right and right not in (_NEED_VALUES, _VALUES):
            result[position] = "회사의 방향과 내 기준이 어떻게 통하는지 밝히는 대목이 빠짐"
        elif _RESULT_FIRST in pair and pair & action_first:
            result[position] = "행동과 결과를 밝히는 순서가 뒤바뀜"
        elif _CRITERION_COMPANY in pair and _ROLE_COMPANY in pair:
            result[position] = "내 기준부터 밝히는 전개와 회사의 업무에서 출발하는 전개가 바뀜"
        elif _PAST_COMPANY in pair and pair & {_ROLE_COMPANY, _CRITERION_COMPANY}:
            result[position] = "내 경험과 회사 업무의 접점에서 지원 이유를 끌어내는 방식이 바뀜"
        elif pair & company and pair & personal:
            result[position] = "회사에서 찾은 근거와 개인의 판단 중 앞세운 쪽이 바뀜"
        elif (left in alternative and _PART_LABELS["choice"] not in got["task"].split(" · ")
              and (right_focus in {"coordinate", "team", "learn", "practice"} or right == _APPLIED_LEARNING)):
            result[position] = "대안을 고른 기준 자리에 다른 일을 설명하는 근거가 들어감"
        elif {left_focus, right_focus} == {"diagnose", "coordinate"}:
            result[position] = "원인 분석과 의견 조율 중 문단이 입증하는 내용이 달라짐"
        elif right == _CLAIM_MISMATCH and left in claims:
            result[position] = "내세운 강점과 사례가 보여 주는 역량이 어긋남"
        elif {want["bridge"], got["bridge"]} == {_LINK_EFFECT, _LINK_LESSON}:
            result[position] = "앞 행동의 결과와 그 경험에서 배운 점이 바뀜"
    return result
