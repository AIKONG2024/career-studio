"""지원서에서 절차를 거친 일과 그 결과를 구분한다. 본문이나 증빙은 반환하지 않는다."""
import re
import unicodedata
from collections import defaultdict


_ASK = "어떤 절차를 마쳤고, 그중 실제로 통과하거나 이상이 없다고 확인된 건 무엇인가요?"
_STEP = re.compile(
    r"(?:검증(?!받)|점검|검사|검수|심사|검토|평가|시험|테스트|심의|진단|검정|리뷰|감수|훈련|실사|"
    r"감사(?!합니다|드립니다)|확인(?=을|은|이|과|에서|도|\s|$)|교정|조사(?!업)|대조(?!\s*작업)|검열|인증(?!\s*심사|(?:을|까지)?\s*(?:획득|취득|땄)))"
    r"(?!표|서|실|원|단|용|관|위원(?!회)|장비|기간)"
)
# 접수·의뢰·진행 중인 절차도 판정으로 단정할 수 없다.
_RECORDED = re.compile(
    r"마쳤|마친|마치|마쳐|마침|완료|마무리|마감|종료|끝냈|끝냄|끝내|끝낸|끝난|끝나|끝났|끝을 냈|끝(?=\W|$)|까지 했|까지 함|"
    r"종결|진행|실시|시행|거쳤|수행|치렀|치른|돌림|돌렸|수검|완수|취합|상정|제출|접수|의뢰|"
    r"예정|신청|대기|받았|받은|회신 전|미정|보류|요청|별도|반려|탈락|불합격|부적합|미통과|미승인|여부를 표시|미분류|못 들었|못 받았|아직 모름"
)
_PASS = re.compile(
    r"검증받(?:아|았|은|음)|(?<![불부미])(?:통과|합격|승인|적합(?!성|한지)|충족|인정받|인정됐)|"
    r"(?:문제|이상|결함|하자|불일치|지적 사항)\s{0,3}[이가은는]?\s{0,3}없|양호|적격(?!성|한지)|인증(?:을|까지)?\s*(?:획득|취득|땄)"
)
_HOLD = re.compile(
    r"예정|목표|기대|계획|보류|대기|여부|미정|미확정|미발표|검토 중|진행 중|불합격|부적합|"
    r"미통과|미충족|미승인|불승인|하지 못|못했|못함|하지 않|하지는 않|여야|되지 못|되지 않|"
    r"목적으로|전까지|통과 전|미달|판단 유보|승인 전|지 못했|지 않았|아니|아닌|아님|아직|적(?:이|은)? 없|받지 못|받지 않|하려|위해|위한|"
    r"하도록|필요|요청|신청|가능성|가능 여부|하면|한다면|받으면|이라면|라고 할 수 없|알 수 없|확정 전|사실이 없|라고 보기 어렵|하지는 못|미확인|[?？]"
)
_BREAK = re.compile(r"[.!。！\n;；]+")
_JOIN = re.compile(r"^\s*(?:과|와|및|하고|랑|이랑|에 이어|도|[·,/&])(?:\s|$|[가-힣A-Za-z])")
_STOP = re.compile(r"[,，]|(?:했고|했으며|쳤고|치고|는데|으며|(?<!까)지만|었고|였고|이고|됐고|한 뒤|한 후)\s")
_MORE = re.compile(r"^\s*(?:(?:최종|결과|모두|전부|둘 다|전 항목)\s*)*(?:합격|적합|통과|승인|이상|문제|양호|결함|불일치|\S{1,10}을\s+검증받)")
_OTHER = re.compile(r"(?:예정|목표|기대|계획|보류|미확정)\s*(?:인|했던|중인)?\s*$")


def _subjects(text):
    # 같은 종류의 시험이라도 대상이 다르면 구별한다.
    chunks = [re.sub(r"(?<=[가-힣][가-힣])(?:으로|로|에서|마다|에|은|는|이|가|를|을|도|의|과|와|만)$", "", word)
              for word in re.findall(r"[가-힣a-zA-Z0-9]+", text[-48:])]
    return {s for s in chunks[-6:] if len(s) > 1 and s not in {
        "모두", "전부", "각각", "대해", "대한", "관련", "결과", "같은", "별도", "완료", "통과", "이후", "실시", "진행"
    }}


def _states(text):
    for line in _BREAK.split(text):
        if not line or len(line) > 800:
            continue
        steps = list(_STEP.finditer(line))
        state = None
        for i in range(len(steps) - 1, -1, -1):
            item = steps[i]
            left = steps[i - 1].end() if i else 0
            end = steps[i + 1].start() if i + 1 < len(steps) else len(line)
            prefix = line[left:item.start()]
            pre = _STOP.split(prefix)[-1]
            if (not i and pre.strip() in ("사전", "자체", "추가", "최종", "예비", "중간", "정기", "초기")
                    and not _PASS.search(prefix)):
                pre = prefix
            tail = line[item.end():end]
            part = tail[:60]
            stop = _STOP.search(part)
            first = part[:stop.end()] if stop else part
            # ‘점검을 완료하고, 이상 없음’처럼 바로 이어진 판정만 묶는다.
            if stop and _MORE.match(part[stop.end():]) and _RECORDED.search(first):
                first = part
            if _PASS.search(first) and not _HOLD.search(first) and not _OTHER.search(pre[-12:]):
                state = "pass"
            elif (_RECORDED.search(first)
                  or (state == "record" and i + 1 < len(steps)
                      and steps[i + 1].group() in ("확인", "점검") and not stop)):
                state = "record"
            elif state and (not tail.strip() or (len(tail) <= 38 and _JOIN.match(tail) and not _STOP.search(tail))):
                pass  # 두 절차가 한 서술어를 공유함
            else:
                state = None
            if state:
                joint = any(word in first or word in pre for word in ("모두", "전부", "둘 다"))
                yield item.group(), _subjects(pre), state, joint


def notice(evidence: str, candidate: str) -> str:
    if not evidence or not candidate or len(evidence) > 30000 or len(candidate) > 10000:
        return ""
    evidence = unicodedata.normalize("NFC", evidence)
    candidate = unicodedata.normalize("NFC", candidate)
    if not _PASS.search(candidate) or not _RECORDED.search(evidence):
        return ""
    records = defaultdict(set)
    for step, subject, state, _ in _states(evidence):
        records[step].add((frozenset(subject), state))
        if len(records[step]) > 128:
            return ""  # 지나치게 많은 동명 절차가 섞인 경우에는 비교를 단정하지 않는다.
    for step, subject, state, joint in _states(candidate):
        if state != "pass" or step not in records:
            continue
        # 같은 이름의 검사가 여럿이면 대상이 분명히 일치할 때만 묻는다.
        same = records[step]
        overlap = [(len(s & subject), value) for s, value in same]
        best = max(n for n, _ in overlap)
        if not best and subject and all(s for s, _ in same):
            continue
        if (joint and any(n and v == "record" for n, v in overlap)
                or {v for n, v in overlap if n == best} == {"record"}):
            return _ASK
    return ""
