"""글의 '결'을 센다: 문단과 문장 길이 · 여는 말 · 잇는 말 · 끝맺음 · 흔한 말 · 띄어쓰기와 쉼표 버릇.

내용은 보지 않는다. 어느 글에나 나오는 짧은 말의 수만 다루므로 여기서 나온 값에는 문장도 내용 낱말도 없다.
합격 글의 결을 모으는 일(prose_bank), 초안을 견주는 일(prose_gauge), 표기를 맞추는 일(prose_polish)이 모두 이 규칙으로 센다.
"""
import collections
import re

HANGUL = re.compile(r"[가-힣]")
TOKEN = re.compile(r"[가-힣]+")
_SPLIT = re.compile(r"(?<=[.?!])['\"”’)]*\s+")
_OPEN_MARKS = "[<「『【(“\"‘'"

# 이어지는 말(~하고, ~했지만 …) 뒤의 쉼표. 이름씨도 같은 소리로 끝나므로(냉장고, 스페인어, 지면) 움직씨에 붙는 끝소리만 적는다
_BEFORE_COMMA = re.compile(r"([가-힣]+),")
_LINKING = re.compile(
    r"(?:[하되있없이지르키리기우오가주받찾알맡나쓰놓두내넣듣묻읽적같좋많크세았었였겠했됐갔왔봤줬렸졌꼈섰냈켰쳤혔웠먹잡막맞닫열풀들만살붙잇넘남높낮깊넓좁짧길않싶"
    r"갖얻니끼치펴꾸누으돕걷걸울디피겪씻잃잊믿히빼뽑접쌓섞닿시]고|[아어여해러려]보고|며|면서|[는인은한던]데|지만|[아어여해와워려켜춰]서|하여|[하되보으이러]니|므로|기에|으나"
    r"|[다으하되보나들르기지가오때]면|도록|듯|(?:되|않|고|그러)자|[있없었겠되얻겪적읽묻넣들열풀늘줄싶깊넓길틀]어|[받찾맡알살남높낮많좋같않막잡쌓았담닦]아)$")
_NOUN = re.compile(r"(?:^피고|^남아|^지면|^가면|^[가-힣]?기고|이어|언니|머니|드니|즈니|소니|가니|구니|끼니|[시초분경위계학동후전]기에)$")

# 보조용언('해 주다' '찾아보다')을 붙여 쓴 곳과 띄어 쓴 곳
_AUX_STEM = "[아어여해워려켜춰와겨]"
_AUX_VERB = r"(?:주(?=[었는고며셨신겠])|줬|드렸|드리|보았|봤|보니|두었|나갔|나가)"
AUX_JOINED = re.compile(_AUX_STEM + _AUX_VERB)
AUX_SPACED = re.compile(_AUX_STEM + r"\s" + _AUX_VERB)

_ENDINGS = [(re.compile(rx), name) for rx, name in (
    (r"수\s?있었습니다$", "~할 수 있었습니다"),
    (r"수\s?있습니다$", "~할 수 있습니다"),
    (r"수\s?있을\s?것입니다$", "~할 수 있을 것입니다"),
    (r"알게\s?되었습니다$|알게\s?됐습니다$", "~을 알게 되었습니다"),
    (r"게\s?되었습니다$|게\s?됐습니다$", "~하게 되었습니다"),
    (r"경험이\s?있습니다$", "~한 경험이 있습니다"),
    (r"적이\s?있습니다$", "~한 적이 있습니다"),
    (r"기\s?때문입니다$|때문이었습니다$", "~기 때문입니다"),
    (r"고\s?생각했습니다$|생각하였습니다$", "~라고 생각했습니다"),
    (r"생각합니다$", "~라고 생각합니다"),
    (r"고\s?있습니다$", "~하고 있습니다"),
    (r"고\s?싶었습니다$", "~고 싶었습니다"),
    (r"고\s?싶습니다$", "~고 싶습니다"),
    (r"고자\s?합니다$", "~하고자 합니다"),
    (r"되겠습니다$", "~이 되겠습니다"),
    (r"도록\s?하겠습니다$", "~하도록 하겠습니다"),
    (r"겠습니다$", "~하겠습니다"),
    (r"배웠습니다$", "~을 배웠습니다"),
    (r"느꼈습니다$", "~을 느꼈습니다"),
    (r"깨달았습니다$|깨닫게\s?되었습니다$", "~을 깨달았습니다"),
    (r"노력했습니다$|노력하였습니다$", "~하기 위해 노력했습니다"),
    (r"것이었습니다$", "~하는 것이었습니다"),
    (r"것입니다$", "~할 것입니다"),
    (r"확신합니다$|자신합니다$", "~라고 확신합니다"),
    (r"합니다$", "~합니다"),
    (r"하였습니다$", "~하였습니다"),
    (r"했습니다$", "~했습니다"),
    (r"이었습니다$|였습니다$", "~이었습니다"),
    (r"었습니다$|았습니다$|[렸졌겼냈섰갔왔봤꼈혔켰쳤]습니다$", "~았/었습니다"),
    (r"있습니다$", "~이 있습니다"),
    (r"없습니다$", "~이 없습니다"),
    (r"입니다$", "~입니다"),
    (r"니다$", "~ㅂ니다"),
)]

LESSON, PLEDGE = "배움", "다짐"
_LESSON = re.compile(r"(?:배웠|배울 수 있|깨달|깨닫|느꼈|느낄 수 있|알게 되|알 수 있었|교훈|얻을 수 있었|키울 수 있었|기를 수 있었|갖게 되었|중요성을)")
_PLEDGE = re.compile(r"(?:겠습니다|고 싶습니다|고자 합니다|나갈 것입니다|될 것입니다|할 것입니다)[^가-힣]*$")

# 그때 글의 글말: '한자어+하다(되다)' 와 '~적'. AI 는 자료의 입말 동사(찾다 · 맞추다 · 적다)를 그대로 옮겨 이런 말이 드물다
_FORMAL = frozenset(
    "노력 진행 수행 해결 파악 활용 성장 분석 이용 제공 사용 발생 부족 이해 준비 참여 기여 가능 도전 경험 달성 소통 확인 발휘 관리 담당 "
    "고민 제시 작성 개선 정확 원활 적용 제작 제안 극복 발전 선택 기획 이바지 판단 고려 포기 전달 처리 정리 유지 선정 운영 활동 공유 "
    "설계 적응 적합 집중 습득 확보 추구 구축 창출 설득 완성 실현 설명 학습 구성 실천 보완 발견 조사 설정 도출 선도 반영 구현 결정 "
    "형성 마무리 계획 수립 협력 부합 마련 익숙 향상 철저 발표 요구 연결 기록 성실 꾸준 협업 대응 지속 수정 비교 시도 대처 반복 적절 "
    "강조 조율 신속 실행 강화 추진 주도 수집 공감 요청 표현 대비 보유 행동 확대 검토 병행 시행 예측 명확 도입 경청 유연 접근 추가 "
    "실시 방지 유도 연습 평가 측정 체험 모색 점검 일조 결심 수월 인정 배치 인식 변경 부여 함양 완료 인지 참고 지향 작용 도모 수용 "
    "숙지 성취 관찰 분담 접목 활발 해소 확장".split())
_NATURE = frozenset(
    "적극적 효율적 성공적 지속적 긍정적 효과적 구체적 기본적 결과적 전반적 필수적 창의적 안정적 체계적 장기적 전문적 능동적 혁신적 "
    "자발적 주도적 실질적 합리적 객관적".split())
_AFTER_FORMAL = "하한할함해했되된될됨됐"

# 거꾸로 AI 가 유난히 자주 쓰는 말. 사람도 쓰므로 있다고 틀린 것이 아니고 몰리면 티가 난다
# ‘함께’와 ‘직접’은 누가 무엇을 했는지 구별한다. 문체 교정 대상으로 세지 않는다.
_AI_WORDS = "다음 먼저 다시 뒤 번 바로 모두 처음 그래서".split()
_AI_PHRASES = {
    "이 경험을 통해": re.compile(r"이 경험을 통해"),
    "배웠습니다": re.compile(r"배웠습니다"),
    "~기로 했습니다": re.compile(r"기로 (?:했|하였)습니다"),
    "~라는 것을": re.compile(r"[다라]는 (?:것을|점을)"),
}


def is_title(line: str) -> bool:
    line = line.strip()
    if not line:
        return False
    if line[0] in _OPEN_MARKS and len(line) <= 60 and not re.search(r"(?:다|요)\.$", line):
        return True
    return len(line) <= 45 and not re.search(r"[.?!][\"”’')]*$", line)


def paragraphs(text: str) -> tuple:
    """(소제목 줄들, 문단마다의 문장 목록)."""
    lines = [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]
    titles = [ln for ln in lines if is_title(ln)]
    body = [ln for ln in lines if not is_title(ln)]
    if not body:
        titles, body = [], lines
    paras = [[s.strip() for s in _SPLIT.split(ln) if len(HANGUL.findall(s)) >= 4] for ln in body]
    return titles, [p for p in paras if p]


def ending(sentence: str) -> str:
    tail = re.sub(r"[^가-힣 ]", "", sentence).strip()
    return next((name for rx, name in _ENDINGS if rx.search(tail)), "")


def role(sentence: str) -> str:
    """문장이 하는 일(낱말로 어림): 다짐 · 배운 점 · 그 밖은 빈 글."""
    return PLEDGE if _PLEDGE.search(sentence) else LESSON if _LESSON.search(sentence) else ""


def _count(text: str, words, phrases) -> dict:
    seen = collections.Counter(TOKEN.findall(text or ""))
    found = {w: seen[w] for w in words if seen[w]}
    for name, rx in phrases.items():
        n = len(rx.findall(text or ""))
        if n:
            found[name] = n
    return found


def formal_words(text: str) -> dict:
    """글말(파악하다 · 진행하다 · 적극적 …)과 쓴 횟수."""
    found = collections.Counter()
    for token in TOKEN.findall(text or ""):
        if token[:3] in _NATURE:
            found[token[:3]] += 1
            continue
        for k in (2, 3):
            if token[:k] in _FORMAL and token[k:k + 1] and token[k] in _AFTER_FORMAL:
                found[token[:k] + "하다"] += 1
                break
    return dict(found)


def ai_words(text: str) -> dict:
    return _count(text, _AI_WORDS, _AI_PHRASES)


def link_commas(text: str) -> list:
    """이어지는 말 뒤에 찍은 쉼표의 자리들."""
    return [m.end() - 1 for m in _BEFORE_COMMA.finditer(text or "") if _LINKING.search(m.group(1)) and not _NOUN.search(m.group(1))]


def habits(text: str) -> dict:
    """띄어쓰기와 쉼표 버릇: 보조용언을 붙인 곳 · 띄운 곳 · 이어지는 말 뒤 쉼표."""
    return {"joined": len(AUX_JOINED.findall(text or "")), "spaced": len(AUX_SPACED.findall(text or "")),
            "link_commas": len(link_commas(text)), "commas": (text or "").count(",")}


def shape(text: str) -> dict:
    """글 하나의 결. 문장은 남기지 않는다."""
    titles, paras = paragraphs(text)
    title = None
    if titles:
        t = titles[0]
        mark = t[0] if t[0] in _OPEN_MARKS else ""
        title = {"n": len(re.sub(r"^[\[<「『【(“\"‘']|[\]>」』】)”\"’']$", "", t)), "mark": mark}
    return {
        "chars": len((text or "").strip()),
        "title": title,
        "paras": [[{"n": len(s), "end": ending(s), "role": role(s)} for s in p] for p in paras],
        "formal": formal_words(text),
        **habits(text),
    }
