"""받은 초안의 끝손질. 교열 답은 문장 덩어리마다 사실과 뜻(drift)을 확인해 받고, 띄어쓰기와 쉼표는 AI 를 부르지 않고 여기서 맞춘다.

사람이 쓴 합격 글은 보조용언을 대개 붙여 쓰고(해주었습니다) 이어지는 말 뒤에 쉼표를 드물게 찍는다. AI 는 거꾸로다.
낱말과 뜻은 바꾸지 않는다.
"""
import difflib
import json
import re

import prose

# '해 주었습니다' → '해주었습니다'. 맞춤법이 허용하는 붙여 쓰기만 다룬다
_AUX = (
    re.compile(r"(?<=[가-힣])((?:[아어여해워려켜춰와겨져내쳐뤄꿔둬놔혀펴])|(?<=[가-힣])러) "
               r"(?=(?:주(?:었|셨|신|시(?=고|며|는|기|면)|고(?!받|객)|는|며|면|겠|기(?!적)|어(?![진지질])|지)|줬|줄 |준 |드렸|드리(?:고|며|는|기|겠|면|려|자)|드린|드릴 |"
               r"두(?:었|고|는|니|면|어|기|겠|며)|뒀|둔 |둘 수|놓(?:았|고|는|은|아|기|으)|냈|내(?:었|고(?!객)|는|기|며|면|겠|야|지|려(?=고|는|면| ?했| ?하| ?애))|낸 |낼 |"
               r"나가(?:고|며|는|기|겠|면|자|려|도록|야)|나갔|나갈 |나간 |버렸|왔(?=습|고|던|으|기|다)))"),
    re.compile(r"(?<=[가-힣])([아어해워려켜춰와겨져혀러펴]) "
               r"(?=(?:보(?:았|니|며(?!드)|면|는|기(?!로|엔|에|만|도)|아)|봤|본 (?!인|래|격)|볼 ))"),
)
# 앞말이 보조용언의 본말이 아니라 이어지는 말인 자리: '정리하여 보고했습니다'
_NOT_AUX = re.compile(r"(?:하여|되어|이어|(?<![가-힣])[위통대인의향비관반]해) $")
# 붙이면 틀리는 자리: '약을 받으러 왔습니다' '서둘러 나갔습니다' '퇴근하려 보니' '재고를 모아 버렸습니다'(버린 것인지 보조용언인지 글만 보고 알 수 없다)
_APART = re.compile(r"러 (?:나가|나갔|나갈|나간|왔)|[하되으우쓰보주리키시기사르]려 (?:나가|나갔|나갈|나간|왔|보니)|[모담]아 버렸|[쓸묶덜떼]어 버렸")
_QUOTE = re.compile(r"\"[^\"\n]{1,120}\"|“[^”\n]{1,120}”|‘[^’\n]{1,120}’")  # 남이 한 말은 들은 그대로 둔다
_SENTENCE = re.compile(r"(?:[^.?!\n]|[.?!](?=[^\s\"'”’)]))+[.?!]*")  # 2.5초 · Node.js 의 점에서는 끊지 않는다
_COMMAS_PER_1000 = 2.5  # 견줄 결이 없을 때 남기는 쉼표


def _join(text: str, keep) -> str:
    n = 0
    for rx in _AUX:
        out, last = [], 0
        quoted = [m.span() for m in _QUOTE.finditer(text)]
        for m in rx.finditer(text):
            n += 1
            if (_NOT_AUX.search(text[max(0, m.start() - 3):m.end()]) or _APART.match(text, m.end() - 2) or _APART.match(text, m.end() - 3)
                    or any(a < m.start() < b for a, b in quoted) or keep(n)):
                continue
            out.append(text[last:m.end() - 1])
            last = m.end()
        text = "".join(out) + text[last:]
    return text


def _thin(text: str, limit: int) -> str:
    """이어지는 말 뒤의 쉼표를 limit 개까지만 남긴다. 긴 문장의 것부터 남긴다."""
    found = [(len(s.group()), s.start() + at) for s in _SENTENCE.finditer(text) for at in prose.link_commas(s.group())]
    found.sort(key=lambda x: -x[0])
    drop = {at for _, at in found[max(0, limit):]}
    return "".join(ch for i, ch in enumerate(text) if i not in drop)


def tidy(text: str, habit: dict = None, rng=None, untouched: str = "") -> str:
    """표기를 habit(joined · spaced · link_commas) 처럼 맞춘다. untouched 에 그대로 있는 문장(사용자가 쓴 문장)은 건드리지 않는다."""
    habit = habit or {"joined": 1, "spaced": 0, "link_commas": round(len(text) / 1000 * _COMMAS_PER_1000)}
    joined, spaced = habit["joined"], habit["spaced"]
    kept = {s.strip() for s in _SENTENCE.findall(untouched or "") if s.strip()}

    def words(part):
        if spaced and not joined:
            return part
        share = spaced / (joined + spaced) if spaced and rng else 0
        return _join(part, (lambda _: rng.random() < share) if share else (lambda _: False))

    if not kept:
        return _thin(words(text), habit["link_commas"])
    return _SENTENCE.sub(lambda m: m.group() if m.group().strip() in kept else _thin(words(m.group()), 1 if len(m.group()) > 60 else 0), text)


def even_endings(text: str) -> str:
    """'했습니다' 사이에 하나만 섞여 튀는 '하였습니다'를 맞춘다."""
    return text.replace("하였", "했") if text.count("하였") == 1 and text.count("했") >= 3 else text


def plain(reply: str) -> str:
    """교열 답에서 글만 꺼낸다. 울타리나 JSON 으로 감싸 와도 읽는다."""
    text = (reply or "").strip()
    fenced = re.search(r"```[a-z0-9-]*\n([\s\S]*?)\n?```", text)
    if fenced:
        text = fenced.group(1).strip()
    if text.startswith("{"):
        try:
            text = str(json.loads(text).get("text") or "")
        except ValueError:
            return ""
    inside = re.search(r"<글>([\s\S]*?)</글>", text)
    text = inside.group(1) if inside else text
    return re.sub(r"^(?:고친 글|교열본|수정본)\s*[:：]?\s*\n+", "", text).strip()


def _units(text: str) -> list:
    """문단마다의 문장 목록. 이어 붙이면 다시 같은 글이 되게 문단 사이의 빈 줄도 함께 둔다."""
    parts = re.split(r"(\n\s*)", text.strip())
    return [(re.split(r"(?<=[.?!])\s+", p.strip()) if i % 2 == 0 else p) for i, p in enumerate(parts)]


# ── 숫자 없이 뜻이 바뀐 곳 ──
# 숫자와 이름은 fact_guard 가 본다. 여기서는 같은 문장의 앞뒤를 견줘 부정, 짐작, 계획, 함께 한 일이 사라졌거나 없던 자랑과 느낌이 생긴 것만 본다.
# 낱말로 어림하므로 모르는 말이면 앞 글을 둔다(다듬지 못한 문장이 지어낸 문장보다 낫다). 이 목록에 없는 말로 뜻을 바꾼 것까지는 알지 못한다.
_IDIOM = re.compile(r"뿐(?:만)? ?아니라|수밖에 ?없|지 ?않을 ?수 ?없|[끊틀다어빠아변][가-힣]{0,2}없이|틀림없|다름없|다름 ?아닌|못지않|머지않|잊지 ?않|놓치지 ?않|빠[뜨지][가-힣]?지 ?않|(?:상관|관계|문제)없|(?:포기하|굴하|멈추|쉬|그치|주저하|망설이|아끼|게을리하)지 ?않|얼마 ?(?:남지|걸리지|되지) ?않"
                    r"|지 ?(?:않|못하)(?:도록|게|으려|기 ?위)|없도록")
_NO = re.compile(r"([가-힣]+)지(?:는|도|를|가|조차)? ?(?:않|못)|(?:([가-힣]+?)(?:을|를|은|는|이|가|도)? )?못(?:했|하|한|할)|(?<![가-힣])(?:못|안) ([가-힣]+)"
                 r"|(?:([가-힣]+?)(?:이|가|은|는|도|을|를)? ?)?(?:없(?!애)|아니(?!면)|아닌|아닙)|(?<![가-힣])(모르|모른|모릅|몰라|몰랐)")
_HOLLOW = frozenset("하 되 보 주 있 해 적 것 수 바 일 지 두 내 할 될 을 를".split())  # 뜻이 빈 말: 그 앞말을 본다
# 부정을 긍정으로 바꿔도 뜻이 같은 짝: '쉽지 않았다' 와 '어려웠다'
_CONTRARY = {
    "쉽": "어려|힘들|힘든|까다|버거", "맞": "어긋|엇갈|틀[리린렸]|다르|다른|달[라랐]", "같": "다르|다른|달[라랐]|어긋|엇갈", "일치": "어긋|엇갈|다르|다른|달[라랐]", "충분": "부족|모자", "넉넉": "부족|모자|빠듯",
    "좋": "나쁘|나빴|나쁜|아쉬", "익숙": "낯설|낯선|서툴|서투", "능숙": "서툴|서투", "많": "적은|적었|드물|드문", "적": "많", "성공": "실패", "합격": "떨어|탈락|불합격", "움직이": "멈[추췄춘]", "작동": "멈[추췄춘]|고장", "멈추": "계속|이어",
    "그만두": "계속", "이루": "실패", "받아들": "거절", "경험": "처음|낯설|서툴", "길": "짧", "깊": "얕", "분명": "흐리|흐릿|모호", "명확": "흐리|흐릿|모호", "편하": "불편", "자연스럽": "어색", "채우": "비[어었]|빈 ", "늦": "제때|제시간|일찍", "알": "낮[았은]|부족|서툴|서투|낯설|처음",
}
_UNSURE = re.compile(r"것 ?같|듯 ?(?:했|합|하|싶)|아마(?!추)|(?:것|걸)으?로 ?보[이였입]|추정|어림|기억으로|기억이 ?(?:안|잘|정확|흐)|기억[가-힣]{1,3} ?(?:않|못)|가물|확실[가-힣]{1,3} ?(?:않|모르)|\d[가-힣%]* ?(?:쯤|정도|안팎|남짓)|약 \d|대략"
                     r"|다고 ?(?:들었|들은|전해|합니다|한다|하셨)|지도 ?모르")
_PLANNED = re.compile(r"려고|려던|려 ?(?:했|합|하)|기로 ?(?:했|하|한|정)|고자 |고 ?싶|겠[습다어]|계획|예정|제안|건의|뻔 ?(?:했|하)|목표|의견을 ?냈|말씀 ?드|이야기했|권[했하]|부탁|자고 ")
_PLANNED_STEM = re.compile(r"([가-힣]+?)(?:으려|려)(?:고|던)? ?(?:했|하였|합니다|한다|하는|한 |하다|계획)|([가-힣]+?)기로 ?(?:했|하였|한 |정했|계획)|([가-힣]+?)(?:고자 |고 ?싶|겠[습다어]|자고 )|([가-힣]+) ?(?:계획|예정|뻔 ?했)|([가-힣]+?)(?:을|를) ?(?:계획|제안|건의|부탁|권)")
_TOGETHER = re.compile(r"함께|같이|(?:저희|우리)(?:[는가도]| ?(?:팀|조|반|동아리|부서|학과|학회|모둠))|공동|도와|도왔|도운|도울|도우[며면니려]|돕|거들|보조|지시|시키[신는]|시킨|(?<![가-힣])팀(?:에서|이|은|원|과)|(?:동료|선배|후배|친구|조원|반장|사장|점장|담당자|교수|매니저|직원|봉사자|선생)[가-힣]{0,3}(?:이|가|께서|과|와|에게서) ")
_ONLY = re.compile(r"(?<![가-힣])(?!(?:다|그|오랜|얼마|이|저|조)만 )[가-힣\d]*[가-힣](?<!지)만 |전부(?:입|였|이[었다])|뿐(?:입|이[었다])|까지만|에 ?그[쳤치]|수만 ?있")  # 여기까지였다는 말
_STOPPED = re.compile(r"그만[두뒀]|중단|포기[했하]|멈[추췄]|휴학|자퇴|퇴사|미[루뤘]|쉬(?:었|는 |면서|게|고 ?있)|공백|간병|병간호|입원")
_FAILED = re.compile(r"그대로(?:였|이었|입)|취소|무산|떨어[졌지]|탈락|불합격|실패|거절|틀[렸린리]|놓[쳤친]|늦[었은]|잘못|실수|망[쳤친]|깨뜨|깨졌|부족|모자|서툴|서투")
_REASON = re.compile(r"(?:려고|려는|위해|때문에|[아어여해워와]서|싶어|니까|보고|끌려|이라|[아어여해워와] (?=지원|입사))[^.?!]{0,14}(?:지원|시작|선택|골랐|고른|입사|이직|옮기)")
_THEY_DID = re.compile(r"(?:동료|선배|후배|친구|조원|팀원|팀장|반장|사장|점장|담당자|교수|매니저|직원|봉사자|선생)[가-힣]{0,3}(?:이|가|께서) ")
_WHO = re.compile(r"(?<![가-힣])([가-힣]+?)(?:이|가|께서) ([가-힣]{2,})")
_ALONE = re.compile(r"(?<![가-힣])(?:제가|내가|직접|스스로|혼자)(?![가-힣])")
# (생기면 지어낸 말, 앞 글이나 기록에 있으면 같은 뜻으로 볼 말). 뒤가 비면 앞의 말만 본다
_ADDED = tuple((re.compile(new), re.compile("%s|%s" % (new, same) if same else new)) for new, same in (
    (r"주도|이끌|이끈|총괄|도맡|앞장|책임지", ""), (r"혼자|(?<![가-힣])스스로|단독", ""), (r"(?<![가-힣])직접", ""),
    (r"배웠|배울|깨달|깨닫|느꼈|느낄|느낀|교훈", r"알게|알았|알 ?수|생각"), (r"보람|뿌듯|성취감|기뻤|기쁨", ""), (r"자신감|자부심", ""), (r"감동|감명|매료", ""), (r"책임감|사명감|주인의식", ""), (r"열정|끈기|(?<!재)도전", ""),
    (r"리더십|소통 ?능력|협업 ?능력|전문성|역량", ""), (r"인정(?:을 ?)?받|칭찬|호평", ""), (r"신뢰", "믿"), (r"만족", ""), (r"성공적|성공했|달성", r"이루|이뤘|해냈|마쳤|끝냈"), (r"극복", r"넘[었어]|이겨|풀었"), (r"성장(?!률)", ""),
    (r"기여|이바지|보탬", r"도움|보태"), (r"획기적|혁신|비약적|대폭|(?<![가-힣])크게|눈에 ?띄|현저", r"많이|훨씬|상당|부쩍"), (r"완벽", ""), (r"탁월|뛰어난|뛰어났", ""), (r"확실히|반드시|확신", r"꼭|분명"), (r"적극|능동", ""),
    (r"시너지", ""), (r"꾸준|매일|항상|언제나|날마다", r"매번|늘 |계속|마다"), (r"능숙|능통|숙련|자유자재|전문가", ""), (r"비전(?![공문])|인재상|매력[을에]|존경|동경", ""), (r"원동력|밑거름|발판|초석", ""), (r"소중한|값진|뜻깊|귀중", ""), (r"효율", ""),
))
_CREDIT = re.compile(r"덕분|덕에|그 ?결과|이로 ?인해|로 ?이어[졌지]")
_CAUSE = re.compile(r"덕|그 ?결과|인해|이어[졌지]|때문|그래서|이에|그러자|따라|통해|니까|[하되보으러]니 |[아어해여]서[ ,]|기에 |므로 ")
_UP = re.compile(r"늘(?:었|어|렸|려|린|리|고|면)|증가|올[랐라]|오르|높[아았]|높였|높이(?:는|고|기|려|자|며)|빨라|많아")
_DOWN = re.compile(r"줄(?:었|어|였|여|인|이|고|면)|감소|떨어[졌지]|낮[아았]|낮[췄추춘]|느려|늦어|적어[졌지]")
# 통째로 빼면 남은 글이 사실보다 커지는 문장. '처음에는 몰랐다' 는 뒤에서 풀리는 이야기라 빼도 된다
_LIMIT = re.compile(r"(?:확인|측정|검증|시험|적용|운영|사용|완성|해결|도입|배포|출시|실제|끝|쓰이|써 ?보|재 ?보|맡)[^.?!]{0,24}(?:지(?:는|도|를)? ?(?:않|못)|못(?:했|하)|없)|제가 ?(?:한|맡은|만든|찾은)[^.?!]{0,8}아니"
                    r"|(?:시안|시제품|초안|연습|수업|과제|가정)[^.?!]{0,8}(?:까지만|단계|이었|였|에 ?그[쳤치])|(?<![가-힣])아직 |기억[^.?!]{0,8}(?:않|못|없|안 )|모릅|모르겠|모른다|까지만")
_THEN = re.compile(r"처음|당시|그때|한동안|며칠|전에는|원래")


def _stem(m) -> str:
    """걸린 말의 뿌리. '써 보지 못' 처럼 뜻이 빈 말이면 그 앞말이다."""
    word = next((g for g in m.groups() if g), "")
    if word in _HOLLOW:
        before = prose.TOKEN.findall(m.string[:m.start()])
        word = before[-1] if before else word
    return re.sub(r"(?<=[가-힣]{2})(?:하|되|시키|[을를])$", "", word)


def _noes(text: str) -> list:
    """부정한 말의 뿌리들. '뿐만 아니라' 나 '틀리지 않도록' 은 하지 않았다는 말이 아니다."""
    return ["알" if m.group(5) else _stem(m) for m in _NO.finditer(_IDIOM.sub(" ", text or ""))]


_BLEND = {8: (9,), 13: (14,), 18: (4, 0), 20: (6,), 0: (1,), 11: (10,)}  # 보→봐, 주→줘, 쓰→써, 이→여, 하→해, 되→돼


def _same_stem(a: str, b: str) -> bool:
    """'만나' 와 '만났습니다', '쓰' 와 '썼습니다' 처럼 끝만 달라진 말인가."""
    if not a or not b:
        return False
    if len(a) > 1 and len(b) > 1:
        return a[0] == b[0] and (ord(a[1]) - 0xAC00) // 588 == (ord(b[1]) - 0xAC00) // 588
    if a[0] == b[0]:
        return True
    (x, y), tails = (divmod(ord(c[0]) - 0xAC00, 588) for c in (a, b)), (0, 4, 8, 17, 20)  # 받침 없음 · ㄴ · ㄹ · ㅂ · ㅆ
    (v, s), (w, t) = divmod(x[1], 28), divmod(y[1], 28)
    return x[0] == y[0] and s in tails and t in tails and (v == w or w in _BLEND.get(v, ()) or v in _BLEND.get(w, ()))


def _past(text: str) -> bool:
    """지난 일을 말하는가(받침 ㅆ: 했 · 었 · 왔 …)."""
    return any((ord(ch) - 0xAC00) % 28 == 20 for ch in prose.HANGUL.findall(text or "") if ch not in "있겠")


def _done(stem: str, text: str) -> bool:
    """그 일을 실제로 했다는 말이 이 글에 있는가."""
    return any(_same_stem(stem, w) and _past(w) for w in prose.TOKEN.findall(_IDIOM.sub(" ", text or "")))


def _opposite(stem: str, text: str) -> bool:
    """이 말을 부정한 것과 같은 뜻의 말이 있는가."""
    return any(stem.startswith(k) and re.search(rx, text) for k, rx in _CONTRARY.items())


def _took(was: str, now: str) -> bool:
    """'선배가 찾은' 이 '제가 찾은' 으로 바뀌었는가."""
    theirs = [m.group(2) for m in _WHO.finditer(was) if m.group(1) not in ("제", "내")]
    mine = [m.group(2) for m in _WHO.finditer(now) if m.group(1) in ("제", "내")]
    said = [m.group(2) for m in _WHO.finditer(was) if m.group(1) in ("제", "내")]
    return any(_same_stem(w, t) and not any(_same_stem(w, x) for x in said) for w in mine for t in theirs)


_LOST_LIMIT = "거기까지만 했다는 말이 빠짐"
_LOST_FAILURE = "잘되지 않았다는 말이 빠짐"


def drift(was: str, now: str, own: str = "", whole: str = "") -> list:
    """같은 문장을 다듬으면서 달라진 뜻. 비었으면 받아도 된다.

    own 은 지원자 자신의 말(경험 카드, 대화에서 한 말)이다. 회사 자료는 넣지 않는다: 공고의 '책임감'은 지원자가 한 말이 아니다. whole 은 다듬기 전의 글 전체다.
    기록에 맞춰 말을 줄인 것(했다 → 하지 못했다, 혼자 → 함께)은 own 에 그 말이 있으면 받는다.
    """
    out, known, meant = [], "\n".join((was, whole, own)), _IDIOM.sub(" ", was)  # '뿐만 아니라' 의 '만' 이나 '포기하지 않고' 의 '포기' 는 그 뜻이 아니다
    before, after = _noes(was), _noes(now)
    lost = [s for s in before if not any(_same_stem(s, t) for t in after) and not (_opposite(s, now) and not _opposite(s, was))]
    if lost and (len(before) > len(after) or any(_done(s, now) and not _done(s, was) for s in lost)):
        out.append("하지 않았거나 모른다는 말이 빠짐")
    elif len(after) > len(before):
        backed = [s for s in _flat(_units(own)) if _noes(s)]
        if any(not any(_same_stem(s, b) for b in before + _noes(own)) and not _opposite(s, was) for s in after) and not _kin(now, backed):
            out.append("없던 부정이 생김")
    if _UNSURE.search(was) and not _UNSURE.search(now) and len(after) <= len(before):
        out.append("짐작이나 들은 말이 단정으로 바뀜")
    if _PLANNED.search(was) and not _PLANNED.search(now):
        rest = "%s\n%s" % (whole.replace(was, " "), own)
        if re.search(r"제안|건의", was) or _past(now) and not _past(was) or any(_done(s, now) and not _done(s, rest) for s in map(_stem, _PLANNED_STEM.finditer(was))):
            out.append("하려던 일이 한 일로 바뀜")
    if _took(was, now) or _TOGETHER.search(was) and (not _TOGETHER.search(now) or _THEY_DID.search(was) and not _THEY_DID.search(now) and len(_ALONE.findall(now)) > len(_ALONE.findall(was))):
        out.append("함께 했거나 남이 한 일이라는 말이 빠짐")
    if _ONLY.search(meant) and not _ONLY.search(now):
        out.append(_LOST_LIMIT)
    if _FAILED.search(meant) and not _FAILED.search(now) and not after and not lost:
        out.append(_LOST_FAILURE)
    if _STOPPED.search(meant) and not _STOPPED.search(now) and not lost and len(after) <= len(before):
        out.append("쉬거나 그만두었다는 말이 빠짐")
    if _REASON.search(was) and _REASON.search(now) and len(_words(now) - _words(known)) >= 2:
        out.append("지원하거나 시작한 까닭이 바뀜")
    for new, same in _ADDED:
        m = new.search(now)
        if m and not same.search(known):
            out.append("‘%s’ 더해짐" % m.group().strip())
    m = _CREDIT.search(now)
    if m and was and not _CAUSE.search(was + " ") and not _CREDIT.search(own):
        out.append("‘%s’ 더해짐" % m.group().strip())
    up, down, higher, lower = (bool(rx.search(t)) for t in (was, now) for rx in (_UP, _DOWN))
    if up != down and higher != lower and up != higher:
        out.append("늘고 준 쪽이 바뀜")
    a, b = (re.findall(r"\d+(?:[.,]\d+)*", t) for t in (was, now))
    if a != b and len(set(a)) == len(a) and sorted(a) == sorted(b):
        out.append("숫자의 자리가 바뀜")
    return out


def _matched(old: list, new: list) -> list:
    """같은 이야기를 하는 문장끼리 묶는다: [(앞 문장들, 뒤 문장들)]. 합치거나 나눈 문장은 한 묶음이고, 짝이 없으면 한쪽이 비어 있다."""
    a, b = [_words(s) for s in old], [_words(s) for s in new]

    def best(mine, others):
        near = [(len(mine & o) / (min(len(mine), len(o)) or 1), -i) for i, o in enumerate(others)]
        top = max(near, default=(0, 0))
        return -top[1] if top[0] >= 0.34 else None

    group = list(range(len(old) + len(new)))
    links = [(i, best(x, b), len(old)) for i, x in enumerate(a)] + [(len(old) + j, best(y, a), 0) for j, y in enumerate(b)]
    for me, other, shift in links:
        if other is not None:
            keep, gone = group[me], group[other + shift]
            group = [keep if g == gone else g for g in group]
    return [([s for s, g in zip(old, group) if g == k], [s for s, g in zip(new, group[len(old):]) if g == k]) for k in dict.fromkeys(group)]


def changed(before: str, after: str, own: str = "", whole: str = "", near: bool = True) -> list:
    """여러 문장을 다듬으면서 달라진 뜻. near 는 바뀐 한 곳만 견주는 때다(짝을 찾지 못한 앞뒤 문장도 서로 견준다)."""
    old, new = _flat(_units(before)), _flat(_units(after))
    groups = _matched([s for s in old if s], [s for s in new if s])
    if near:
        stray = ([s for a, b in groups if not b for s in a], [s for a, b in groups if not a for s in b])
        if stray[0] and stray[1]:
            groups = [(a, b) for a, b in groups if a and b] + [stray]
    out = []
    for a, b in groups:
        if b:
            out += drift(" ".join(a), " ".join(b), own, whole or before)
        elif any(_LIMIT.search(s) and not _THEN.search(s) for s in a) and not any(_LIMIT.search(s) for s in new if _kin(" ".join(a), [s], 0.5)):
            out.append("하지 못한 일을 밝힌 문장이 빠짐")
    return list(dict.fromkeys(out))


def changed_in_rewrite(before: str, after: str, own: str = "") -> list:
    """문장을 합치거나 가른 경우에도 제한·실패가 실제로 사라졌는지 본다.

    짧은 소제목과 긴 문장이 같은 낱말로 시작하면 짝이 엇갈릴 수 있다.
    해당 표현을 포함한 네 어절이 통째로 남고, 글 전체와 절 단위에서도
    뜻이 달라지지 않은 경우에만 두 종류의 누락 경고를 해제한다.
    """
    issues = changed(before, after, own, near=False)
    checks = {_LOST_LIMIT: _ONLY, _LOST_FAILURE: _FAILED}
    if not issues or any(issue not in checks for issue in issues) or drift(before, after, own):
        return issues

    def clauses(text):
        return re.sub(r"(?<=[가-힣]),\s+", "\n", text)

    if changed(clauses(before), clauses(after), own, before, near=False):
        return issues
    for sentence in _flat(_units(before)):
        words = list(re.finditer(r"\S+", sentence))
        for issue in issues:
            for m in checks[issue].finditer(sentence):
                if len(words) < 4:
                    return issues
                i = next((n for n, word in enumerate(words) if word.end() > m.start()), 0)
                for first in range(max(0, i - 3), min(i + 1, len(words) - 3)):
                    if words[first + 3].end() < m.end() - 1:
                        continue
                    phrase = sentence[words[first].start():words[first + 3].end()]
                    if after.count(phrase) >= before.count(phrase):
                        break
                else:
                    return issues
    return []


def speech(text: str) -> str:
    """글의 끝말: '했다' · '했습니다'. 섞였거나 셀 문장이 없으면 빈 글."""
    ends = [re.sub(r"[^가-힣]+$", "", _QUOTE.sub("", s))[-2:] for s in _SENTENCE.findall(text or "")]
    polite, bare = sum(e == "니다" for e in ends), sum(e[-1:] == "다" and e != "니다" for e in ends)
    return "했습니다" if polite > 4 * bare else "했다" if bare > 4 * polite else ""


def _words(sentence: str) -> set:
    return {w[:2] for w in prose.TOKEN.findall(sentence) if len(w) >= 2}


def _kin(sentence: str, others: list, least: float = 0.34) -> bool:
    """others 가운데 같은 이야기를 하는 문장이 있는가. 낱말의 앞 두 글자가 겹치는 몫으로 본다."""
    mine = _words(sentence)
    return any(sentence == o or (mine and len(mine & _words(o)) >= least * min(len(mine), len(_words(o)) or 1)) for o in others)


def told(line: str, text: str) -> bool:
    """이 줄이 text 에 있는 문장과 같은 이야기를 하는가."""
    return _kin(line, _flat(_units(text)))


def _flat(units: list) -> list:
    return [s for u in units if not isinstance(u, str) for s in u]


def _without_strangers(units: list, old: list) -> list:
    """앞 글과 닮은 문장이 하나도 없는 문단(머리말, 덧붙인 설명)을 뺀다."""
    out = []
    for u in units:
        if isinstance(u, str) or any(_kin(s, old) for s in u):
            out.append(u)
    joined = "".join(u if isinstance(u, str) else " ".join(u) for u in out)
    return _units(re.sub(r"\n{3,}", "\n\n", joined)) if len(out) != len(units) else units


def _pairs(a: list, b: list):
    """바뀐 곳마다 (앞 문장들, 뒤 문장들). 수가 같거나 빼기만 했으면 한 문장씩 견준다."""
    for _, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i2 - i1 == j2 - j1:
            yield from ([[x], [y]] for x, y in zip(a[i1:i2], b[j1:j2]))
        elif j1 == j2:
            yield from (([x], []) for x in a[i1:i2])
        else:
            yield a[i1:i2], b[j1:j2]


def _twins(sentences: list) -> int:
    """가까이에서 같은 말을 되풀이하는 문장 짝의 수. 한쪽만 되돌리면 합친 문장과 원래 문장이 둘 다 남는다."""
    said = [_words(s) for s in sentences]
    return sum(len(x & y) >= max(4, 0.6 * min(len(x), len(y))) for i, x in enumerate(said) for y in said[i + 1:i + 4])


def accept(before: str, after: str, broken, mine: str = "", shorten: bool = False) -> tuple:
    """교열한 글을 받는다. (받은 글, 되돌린 까닭들).

    broken(앞, 뒤) 이 어긋난 사실을 돌려준 곳, 새로 끼운 문장, 사용자가 쓴 문장(mine)을 고친 곳은 앞 글로 되돌린다.
    글이 아닌 답(거절, 설명)이나 문단 · 소제목을 바꾼 답은 받지 않는다. shorten 은 분량을 덜어 내는 부탁이라 문장과 문단이 빠져도 된다.
    """
    old = _units(before)
    had = _flat(old)
    new = _units(after)
    if len(new) > len(old):
        new = _without_strangers(new, had)
    if sum(_kin(s, _flat(new)) for s in had) * 2 < len(had):
        return before, []
    kept_mine = set(_flat(_units(mine or "")))
    if len(old) != len(new) or any(isinstance(a, str) != isinstance(b, str) for a, b in zip(old, new)):
        got = "".join(u if isinstance(u, str) else " ".join(u) for u in new)
        title = had[0] if prose.is_title(had[0]) else ""
        if shorten and title and title not in got:  # 덜어 내다 소제목까지 뺀 답
            got = title + (old[1] if len(old) > 1 else "\n") + got
        if not shorten or len(new) > len(old) or any(s in kept_mine and s not in got for s in had) or any(not _kin(s, had, 0.2) for s in _flat(new)):
            return before, []
        facts = broken(before, got)
        return (before, facts) if facts else (got, [])
    out, reverted = [], []
    for a, b in zip(old, new):
        if isinstance(a, str):
            out.append(a)
            continue
        kept = []
        for was, now in _pairs(a, b):
            if was == now:
                kept += was
                continue
            facts = broken(" ".join(was), " ".join(now))
            added = any(not _kin(s, was, 0.2) for s in now)
            lost = not shorten and len(now) < len(was) and any(prose.role(s) != prose.LESSON and not _kin(s, now or b) for s in was)
            kept += was if facts or added or lost or any(s.strip() in kept_mine for s in was) else now
            reverted += facts
        out.append(" ".join(a if _twins(kept) > _twins(a) else kept))
    return "".join(out).strip(), list(dict.fromkeys(reverted))


def habit_of(text: str) -> dict:
    """이 글의 띄어쓰기와 쉼표 버릇. 셀 것이 모자라면 None."""
    h = prose.habits(text)
    return h if h["joined"] + h["spaced"] >= 2 else None
