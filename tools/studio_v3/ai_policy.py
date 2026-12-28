"""공고 원문에서 '지원서를 AI 로 쓰는 것'을 제한하는 문장을 찾는다(AI 를 부르지 않는다).

알리기만 하고 막지 않는다. 문장은 고치지 않고 그대로 인용한다.
AI 직무 공고마다 뜨면 쓸모가 없으므로, 한 문장 안에 셋이 다 있어야 한다:
AI 를 '쓴다'는 말, 지원 서류를 가리키는 말(또는 불이익이 분명한 말), 제한 · 검증의 말."""
import re

_USE_AI = re.compile(
    r"(?:생성형\s*)?(?:AI|인공지능|챗\s*GPT|ChatGPT|GPT|LLM)(?![A-Za-z])"
    r"[^.!?]{0,20}?(?:사용|활용|이용|작성|대필|도움|표절|베껴)",
    re.I,
)
_APPLICATION = re.compile(
    r"자기\s*소개서|자소서|지원서|입사\s*지원|제출\s*(?:서류|물)|서류\s*(?:작성|제출|전형\s*시)|답안|답변|"
    r"과제물|코딩\s*테스트|(?:작성|제출)(?:한|된|하신|할\s*때|\s*시)"
)
_LIMIT = re.compile(
    r"금지|불가|제한|불이익|감점|탈락|불합격|취소|검증|검사|판독|판별|탐지|적발|삼가|자제|지양|"
    r"마십|마시|말아|않[아고]|안\s*됩|안\s*돼|허용(?:하지|되지)"
)
_STRONG = re.compile(r"불이익|감점|불합격|(?:합격|채용|입사)[이을은]?\s*취소")


def find_ai_restrictions(text: str) -> list:
    """제한하는 문장(원문 그대로) 최대 3개."""
    found = []
    for line in (text or "").splitlines():
        for sentence in re.split(r"(?<=[.!?。])\s+", line.strip()):
            if len(sentence) > 300 or not _USE_AI.search(sentence) or not _LIMIT.search(sentence):
                continue
            if (_APPLICATION.search(sentence) or _STRONG.search(sentence)) and sentence not in found:
                found.append(sentence)
    return found[:3]
