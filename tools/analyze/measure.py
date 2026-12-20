#!/usr/bin/env python3
"""모범 자소서 계측기.

모범/정리/*.jsonl(정리본, 글 한 건이 한 줄)을 읽어 분석/ 아래 네 가지를 통째로 다시 쓴다.
칸 이름은 방법/분석_양식.md(5장)를 따르고, 태그 값과 규칙(문항 유형, 지적 유형, 끝맺음, 잇는 말, 문체 패턴)은
사전(방법/사전/*.json)에서 읽는다(tools/lexicon.py). 규칙을 고치려면 사전을 고치고 다시 돌린다.
  분석/문항.jsonl             문항 하나가 한 줄
  분석/문장.jsonl             문장 하나가 한 줄
  분석/지적.jsonl             전문가 지적 하나가 한 줄
  분석/통계.md, 분석/통계.json   묶어서 센 결과

사용법 (작업 폴더에서):
  python3 tools/analyze/measure.py                  전부 다시 만들기
  python3 tools/analyze/measure.py --max 200        앞의 200건만(시험 삼아)
  python3 tools/analyze/measure.py --src 폴더 --out 폴더   다른 자리에서 읽고 쓰기
  python3 tools/analyze/measure.py --with-low       나누기가 불확실한 글(parse.confidence 낮음)도 통계에 넣기
  python3 tools/analyze/measure.py --with-dup       같은 글(dup_key가 같은 글)도 통계에 넣기

지키는 것:
  - 코드로 잴 수 있는 것만 잰다. AI가 다는 칸(role, link, role_seq, role_share, episodes, tagger)은 null로 둔다.
  - 모르는 값은 null로 둔다. 추측해서 채우지 않는다.
  - 글을 한 줄씩 읽고 바로 쓴다. 통계는 개수만 들고 있어서 글이 수만 건이어도 메모리가 늘지 않는다
    (문장을 끝맺는 말만은 서로 다른 말의 가짓수만큼 든다. 문장 수보다 적다).
  - 문항·문장·지적 파일에는 받은 글 전부가 들어간다. 통계에서는 같은 글과 나누기가 불확실한 글을 뺀다.
  - 통계에는 자소서 문장을 넣지 않는다(잇는 말, 끝맺음 같은 낱말 순위만 넣는다). 문장을 끝맺는 말은 여러 글에
    공통으로 나온 한두 어절만 넣는다(FRAME_MIN_RECORDS).
  - 통계는 "합격 글에서 자주 보이는 모양"까지만 말한다. 탈락 글과 견준 자료가 아니다.
"""
import argparse
import bisect
import collections
import datetime
import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import lexicon  # noqa: E402  사전 읽는 공용 모듈(tools/lexicon.py)
import stamp  # noqa: E402  결정적 생성 시각 도우미(tools/analyze/stamp.py)

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "모범" / "정리"
OUT = ROOT / "분석"
LEX = lexicon.default()
PATTERNS = LEX.path("문체패턴")     # 문체 패턴 사전(방법/사전/문체패턴.json)

VERSION = "0.8"       # 따르는 분석_양식.md의 판
RULES = "v0"          # 낱말 규칙의 판(사전 파일마다의 판은 통계의 meta.lexicon에 적는다)
SMALL_N = 30          # 글이 이보다 적은 묶음에는 "적음"을 붙인다
NONE_LABEL = "(값 없음)"   # 묶을 값이 null인 글을 모으는 줄의 이름(태그 값이 아니다)
TOP_N = 30            # 통계.json에 남기는 낱말 순위의 길이
MODEL_LABELS = {True: "모범 집합", False: "그 밖"}   # "모범 집합" 묶음의 이름(정리본의 model)
TECH_LABELS = {True: "제조·기술 직무", False: "그 밖의 직무"}   # "모범 집합의 직무" 묶음의 이름(직무군이 TECH_GROUPS에 드는가)

# 표현과 흐름(분석_양식 5-4의 flow · frames · marks)
FLOW_PARTS = 5        # 답변의 본문 문장을 앞에서 뒤로 나누는 토막의 수
# 문장을 끝맺는 말(끝 한 어절, 끝 두 어절)은 아래 두 값으로 걸러서 통계에 남긴다. 까닭은 둘 다 같다:
# 여러 글에 공통인 짧은 말만 남겨, 어느 한 사람의 문장이 통계에 드러나지 않게 한다.
def load_frame_min_records(root=ROOT, default=20) -> int:
    """끝맺는 말을 남길 최소 글 수 문턱을 패턴 카드 조리법(방법/양식/패턴카드.json)에서 읽는다."""
    path = pathlib.Path(root) / "방법" / "양식" / "패턴카드.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        val = int((data.get("thresholds") or {}).get("min_records"))
        if val >= 1:
            return val
    except (OSError, ValueError, TypeError):
        pass
    return default


FRAME_MIN_RECORDS = load_frame_min_records(ROOT)   # 그 말로 끝난 문장이 있는 글이 이만큼은 되어야 남긴다(패턴카드.json 의 min_records)
FRAME_TOP = 20           # 자리마다 많은 순서로 이만큼만 남긴다(순위가 내려갈수록 드문 말이 되고, 통계 파일도 커진다)
FRAME_SLOTS = ["first", "middle", "last"]   # 답변 안의 자리: 첫 문장 · 그 사이 · 마지막 문장(문장이 하나뿐이면 첫 문장으로만 센다)
MARK_NONE = "표시 없음"   # 전문가 표시가 있는 글에서 표시가 걸치지 않은 문장을 모으는 묶음의 이름(태그 값이 아니다)

# ---------------------------------------------------------------- 태그 값과 규칙 (사전에서 읽는다)
# 값과 규칙은 방법/사전/*.json 한 곳에서만 정한다. 여기서는 읽어서 쓰기 좋게 풀어 놓기만 한다.

try:
    LEX.load()
except lexicon.LexiconError as _e:
    if __name__ == "__main__":
        sys.exit("멈춤: %s" % _e)
    raise

ROLE_GROUPS = LEX.values("직무군")
TECH_GROUPS = list(LEX.load("직무군")["tech_groups"])   # 제조·기술 직무로 보는 직무군. 직무군 사전의 tech_groups가 정한다
LEVELS = LEX.values("칸값", "level")
# 모범 집합 안의 가까움(정리본의 model_near)의 값과 뜻. 가까운 것부터 적힌 차례 그대로 쓴다(칸값 사전의 model_near)
NEAR_VALUES = [(v["name"], v["meaning"]) for v in LEX.load("칸값")["fields"]["model_near"]["values"]]
NEARS = [name for name, _ in NEAR_VALUES]
ENDINGS = LEX.values("끝맺음")
SUBTITLE_FORMS = LEX.values("칸값", "subtitle_form")
KINDS = LEX.values("칸값", "kind")

# 문항 유형(문항유형.json): 문항 글에 그 유형의 낱말이 있으면 단다(여러 개 가능). 하나도 없거나 문항이 null이면 Q_DEFAULT("기타").
Q_TYPE_RX = LEX.q_type_rules()
Q_TYPES = LEX.values("문항유형")
Q_DEFAULT = LEX.q_type_default()
# 지적 유형(지적유형.json): 지적 글에 그 유형의 낱말이 있으면 단다(여러 개 가능). 없으면 ADVICE_DEFAULT("기타").
# 유형 이름은 "~부족"이지만 좋은점에도 같은 이름을 단다(무엇을 두고 한 말인지를 뜻한다). 좋고 나쁨은 kind로 가린다.
ADVICE_TYPE_RX = LEX.advice_type_rules()
ADVICE_TYPES = LEX.values("지적유형")
ADVICE_DEFAULT = LEX.advice_type_default()

# 잇는 말(잇는말.json). (적어 둘 이름, 정규식)의 목록이다.
#   head          문장을 여는 잇는 말. 긴 것을 먼저 둔다.
#   first_person  '저는' 같은 시작. 문항.jsonl의 first_person은 이 가운데 하나로 시작하는 문장 수다.
#   connectors    문장 안 잇는 말. '-'로 시작하는 이름은 말끝(연결어미)이다.
HEAD_RULES = LEX.connect_rules("head")
FIRST_PERSON_RULES = LEX.connect_rules("first_person")
FIRST_PERSON = [name for name, _ in FIRST_PERSON_RULES]
FIRST_SET = set(FIRST_PERSON)
CONNECTOR_RULES = LEX.connect_rules("connectors")

# 끝맺음(ending) 규칙. 위에서부터 먼저 맞는 것을 고른다. 말끝의 목록은 끝맺음.json의 tables에 있고,
# 받침을 봐야 하는 것은 classify_ending 안에서 따로 본다.
#   물음    물음표로 끝남. 또는 '~습니까, ~ㅂ니까, ~ㄹ까(요), ~나요, ~인가(요)'
#   바람    '싶습니다, 바랍니다, 희망합니다, 원합니다, 좋겠습니다'
#   다짐    '~겠습니다, ~겠다', '~ㄹ 것입니다(받침 ㄹ + 것입니다)', '~고자 합니다, ~려고 합니다'
#   과거    'ㅆ 받침 + 습니다/다/어요…'(했습니다, 였습니다, 됐다). '있습니다'는 현재
#   생각    '생각합니다, 믿습니다, 확신합니다, 판단합니다, ~라고 봅니다'
#   현재    그 밖의 '~다, ~요, ~죠'(합니다, 입니다, 있습니다, 한다)
#   이름씨 끝  위에 안 걸리고, 이어지는 말끝(하고, 하며, ~는, ~을…)으로 끝나지도 않음. '~함, ~음'도 여기
#   그 밖   이어지는 말끝으로 끊긴 문장, '~합시다, ~하세요' 같은 권유·명령
_T = LEX.ending_tables()
RX_WISH = _T["wish"]
RX_WILL = _T["will"]
RX_WILL_GEOT = _T["will_after_rieul"]     # 앞 글자의 받침이 ㄹ일 때만 다짐이다
RX_PAST = _T["past_after_ssang"]          # 앞 글자의 받침이 ㅆ일 때만 과거다
PAST_NOT = _T["past_not"]                 # ㅆ 받침이지만 과거가 아닌 글자(있, 겠)
RX_THINK = _T["think"]
RX_ASK = _T["ask"]
RX_ORDER = _T["order"]
RX_OPEN = _T["open"]
NOUN_YO = _T["noun_yo"]                   # '요'로 끝나지만 명사인 낱말

# ---------------------------------------------------------------- 글자 다루기

HANGUL_BASE = 0xAC00
JONG_NIEUN, JONG_RIEUL, JONG_BIEUP, JONG_SSANG = 4, 8, 17, 20   # 받침 ㄴ, ㄹ, ㅂ, ㅆ


def jong(ch: str) -> int:
    """한글 한 글자의 받침 번호(없으면 0, 한글이 아니면 -1)."""
    if not ch:
        return -1
    o = ord(ch) - HANGUL_BASE
    return o % 28 if 0 <= o < 11172 else -1


def is_hangul(ch: str) -> bool:
    return bool(ch) and 0 <= ord(ch) - HANGUL_BASE < 11172


def is_ascii_alpha(ch: str) -> bool:
    return bool(ch) and ch.isascii() and ch.isalpha()


# ---------------------------------------------------------------- 문단과 문장 나누기

LINE_RE = re.compile(r"[^\r\n\u0085\u2028\u2029]+")
TERMS = ".?!…。？！"
CLOSERS = "\"”'’)）]］】〕」』〉》≫>"
OPENERS = "\"“'‘(（[［【〔「『〈《≪<"
PAIR = {"(": ")", "（": "）", "[": "]", "［": "］", "【": "】", "〔": "〕", "「": "」", "『": "』",
        "〈": "〉", "《": "》", "≪": "≫", "“": "”", "‘": "’", "<": ">"}
CLOSE_OF = {v: k for k, v in PAIR.items()}
MAX_SPAN = 150                      # 이보다 긴 괄호·따옴표 구간은 안에서도 문장을 끊는다
END_SYLL = "다요죠까음함임됨"          # 문장이 끝날 때 흔한 마지막 글자
SPACES = " \t\u00a0\u3000"
ABBR = {"vs", "no", "mr", "ms", "dr", "inc", "co", "ltd", "corp", "fig", "ver", "vol", "prof"}
DATE_TAIL_RE = re.compile(r"(?:19|20)\d{2}\s*\.\s*\d{1,2}(?:\s*\.\s*\d{1,2})?$")
YEAR_QUOTE_RE = re.compile(r"'\d{2}(?:년|학|\.|/|-)")
QUOTE_CONT_RE = re.compile(r"(?:이?라고|이?라는|이?라며|이?란\s|하고\s|하며\s|고\s|며\s|면서\s)")
QUOTE_ATTACH_RE = re.compile(r"(?:이?라고|이?라는|이?라며|이?란|하고|하며|고(?:\s|$)|며(?:\s|$)|면서)")
# 줄 앞의 번호와 글머리표: "1.", "1-2.", "(3)", "a.", "Q1.", "가.", "①", "-", "•" (글머리표 뒤에 번호가 와도 된다)
_BULLET = r"(?:[-•·▶▷■□◆◇○●※*#]+\s*)?"
_LIST_NO = r"(?:\d{1,2}(?:-\d{1,2})*|[A-Za-z]\d{0,2}|[가나다라마바사아자차카타파하])"
LIST_MARK_RE = re.compile(r"^" + _BULLET + r"(?:\(?" + _LIST_NO + r"[.)](?=\s|$)|[①-⑳])?\s*")
LIST_HEAD_RE = re.compile(_BULLET + r"[\"“'‘(]?" + _LIST_NO)
DIGIT_RE = re.compile(r"\d")
WORD_RE = re.compile(r"\w")

SUB_MAX = 60          # 괄호·따옴표로 싸인 소제목 줄의 가장 긴 길이
SUB_PLAIN_MAX = 40    # 싸이지 않은 소제목 줄의 가장 긴 길이
SUB_NEXT_MIN = 50     # 싸이지 않은 소제목은 바로 다음 줄이 이만큼 길어야 한다
WRAP_FORMS = [        # (여는 글자, 닫는 글자, 모양)
    ("[［【〔", "]］】〕", "대괄호"),
    ("\"“'‘", "\"”'’", "따옴표"),
    ("<〈《≪「『", ">〉》≫」』", "그 밖"),
]
LEAD_SUB_RE = re.compile(r"^([\[［【〔<〈《≪「『])([^\[\]［］【】〔〕<>〈〉《》≪≫「」『』]{2,40})([\]］】〕>〉》≫」』])\s*(?=\S)")
WORD2_RE = re.compile(r"[가-힣A-Za-z]{2}")
ITEM_LINE_RE = re.compile(r"^[^:：]{1,10}[:：]")
BULLET_RE = re.compile(r"^[-•·▶▷■□◆◇○●※*]")

# 줄을 강제로 바꾼 글(화면 너비에 맞춰 문장 가운데에서 줄을 바꾼 글)을 알아보는 기준
WRAP_MIN_LINES = 3        # 마침표 없이 바로 다음 줄로 넘어간 줄이 이만큼은 있어야 한다
WRAP_MIN_LEN = 25         # 그런 줄로 치는 가장 짧은 길이
WRAP_OPEN_SHARE = 0.3     # 그런 줄 가운데 '~하고, ~을, ~에서'처럼 이어지는 말로 끝난 줄의 비율이 이만큼은 되어야 한다
WRAP_EVEN_LINES = 5       # 또는 그런 줄이 이만큼 있고
WRAP_EVEN_SHARE = 0.6     # 그 가운데 이만큼이 길이가 거의 같으면(가운데 값에서 3자 안쪽) 줄을 강제로 바꾼 글로 본다
TERM_END_RE = re.compile(r"[.?!…。？！][\"”'’)）\]］】〕」』〉》≫>]*$")
LIST_START_RE = re.compile(r"^(?:[-•·▶▷■□◆◇○●※*#]|\(?\d{1,2}[.)]\s|[①-⑳])")


def _paired_spans(s: str):
    """짝이 맞는 모든 괄호·따옴표 구간(여는 자리, 닫는 자리)을 찾는다."""
    spans = []
    stack = []   # (여는 글자, 자리)
    n = len(s)
    for i, ch in enumerate(s):
        if ch == '"' or ch == "'":
            if ch == "'":
                prev = s[i - 1] if i else ""
                nxt = s[i + 1] if i + 1 < n else ""
                if is_ascii_alpha(prev) and is_ascii_alpha(nxt):
                    continue                                   # don't 같은 영어 줄임
                if YEAR_QUOTE_RE.match(s, i) and not any(o == "'" for o, _ in stack):
                    continue                                   # '22년 같은 해 줄임
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == ch:
                    spans.append((stack[k][1], i))
                    del stack[k:]
                    break
            else:
                stack.append((ch, i))
        elif ch in PAIR:
            stack.append((ch, i))
        elif ch in CLOSE_OF:
            want = CLOSE_OF[ch]
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][0] == want:
                    spans.append((stack[k][1], i))
                    del stack[k:]
                    break
    return spans


def _protected(s: str):
    """짝이 맞는 괄호·따옴표 구간 가운데 MAX_SPAN 이하만 돌려준다. 이 안의 마침표에서는 문장을 끊지 않는다."""
    return [(a, b) for a, b in _paired_spans(s) if b - a <= MAX_SPAN]


def _closer_continues(s: str, j: int, opener_at) -> bool:
    """s[j]가 닫는 따옴표·괄호일 때, 그 뒤에 '라고·하고·라며' 같은 인용 이어짐이 오는지 본다."""
    n = len(s)
    k = j
    while k < n and s[k] in CLOSERS and k not in opener_at:
        k += 1
    if k == j or k >= n:
        return False
    if s[k] in SPACES:
        rest = s[k:].lstrip()
        return bool(rest and QUOTE_CONT_RE.match(rest))
    return bool(QUOTE_ATTACH_RE.match(s, k))


def _is_boundary(s: str, i: int, j: int, start: int, opener_at=()) -> bool:
    """s[i:j]가 마침표류일 때, 여기서 문장이 끝나는지 본다. start는 지금 문장이 시작한 자리."""
    n = len(s)
    if j >= n:
        return True
    run = s[i:j]
    prev = s[i - 1] if i > 0 else ""
    nxt = s[j]
    if nxt in CLOSERS and j not in opener_at and _closer_continues(s, j, opener_at):
        return False                                           # 긴 인용문·따옴표 뒤 '."라고', '?" 하고'는 끊지 않는다
    if any(c in "?!？！" for c in run):
        return not (nxt.isascii() and nxt.isalnum())           # 주소 안의 ?는 끊지 않는다
    if run == "。":
        return True
    if run != ".":                                             # 말줄임표: 앞이 '다, 요'처럼 끝난 말일 때만 끊는다
        return prev in END_SYLL
    if i - start <= 8 and LIST_HEAD_RE.fullmatch(s, start, i):
        return False                                           # 문장 앞의 번호 "1. ", "1-2. ", "a. ", "가. "
    if prev.isdigit():
        k = j
        while k < n and s[k] in SPACES:
            k += 1
        if k < n and s[k].isdigit():
            return False                                       # 3.5, 2024. 3. 5.
        if DATE_TAIL_RE.search(s, max(0, i - 14), i):
            return False                                       # "2024. 3." 뒤에 말이 이어지는 날짜
    if nxt in SPACES:
        if is_ascii_alpha(prev):
            t = i
            while t > 0 and is_ascii_alpha(s[t - 1]):
                t -= 1
            word = s[t:i]
            if word.lower() in ABBR:
                return False                                   # vs. No. 같은 줄임말
            if t >= 2 and s[t - 1] == "." and is_ascii_alpha(s[t - 2]):
                return False                                   # e.g. U.S. 같은 줄임말
        return True
    if nxt in CLOSERS and j not in opener_at:
        return True
    if is_hangul(prev) and (is_hangul(nxt) or nxt in OPENERS):
        return True                                            # "했습니다.그리고"처럼 띄지 않고 이은 것
    if prev in END_SYLL and nxt.isdigit():
        return True                                            # "했습니다.2학년 때"처럼 띄지 않고 이은 것
    return False                                               # 파일 이름, 버전 번호 등


def _closes_sentence(s: str, i: int, a: int) -> bool:
    """닫는 따옴표·괄호(자리 i, 여는 자리 a) 바로 앞에 마침표가 있을 때, 그 뒤에서 문장이 끝나는지 본다."""
    n = len(s)
    j = i + 1
    if j >= n or s[j] not in SPACES:
        return False                                           # "…."라고 처럼 바로 이어지면 끊지 않는다
    rest = s[j:].lstrip()
    if not rest or QUOTE_CONT_RE.match(rest):
        return False
    k = i - 1
    while k > a and s[k] in TERMS:
        k -= 1
    if k <= a:
        return False
    if s[i] in ")）]］】〕":
        return s[k] in END_SYLL                                # 괄호는 안이 문장으로 끝났을 때만
    return True


def split_sentences(s: str):
    """한 줄(문단)을 문장으로 나눈다. (시작, 끝) 자리 목록을 돌려준다.

    조심하는 것: 소수점(3.5), 날짜(2024. 3. 5.), 번호 매긴 줄(1. 2.), 괄호나 따옴표 안의 마침표,
    영어 줄임말과 파일 이름, 말줄임표, 띄지 않고 이은 문장. 글자나 숫자가 하나도 없는 토막(".", "-")은 버린다.
    """
    n = len(s)
    inside = bytearray(n)
    closer_at = {}
    opener_at = set()
    for a, b in _paired_spans(s):
        opener_at.add(a)
        if b - a <= MAX_SPAN:
            for k in range(a + 1, b):
                inside[k] = 1
            closer_at[b] = a
    out = []
    start = 0
    while start < n and s[start].isspace():
        start += 1
    i = start
    while i < n:
        if inside[i]:
            i += 1
            continue
        ch = s[i]
        cut = -1
        if ch in TERMS:
            j = i + 1
            while j < n and s[j] in TERMS:
                j += 1
            if _is_boundary(s, i, j, start, opener_at):
                cut = j
            else:
                i = j
                continue
        elif i in closer_at and i > 0 and s[i - 1] in TERMS and _closes_sentence(s, i, closer_at[i]):
            cut = i + 1
        if cut < 0:
            i += 1
            continue
        while cut < n and s[cut] in CLOSERS and cut not in opener_at:
            cut += 1                                           # 마침표 뒤에 붙은 닫는 따옴표·괄호까지 한 문장
        if cut > start and WORD_RE.search(s, start, cut):
            out.append((start, cut))
        start = cut
        while start < n and s[start].isspace():
            start += 1
        i = start
    if start < n:
        end = len(s.rstrip())
        if end > start and WORD_RE.search(s, start, end):
            out.append((start, end))
    return out


def wrapped_form(s: str):
    """줄 전체가 괄호나 따옴표로 싸인 짧은 줄이면 그 모양(대괄호 · 따옴표 · 그 밖)을, 아니면 None을 돌려준다."""
    t = LIST_MARK_RE.sub("", s, count=1).strip()
    if len(t) < 4 or len(t) > SUB_MAX:
        return None
    for opens, closes, form in WRAP_FORMS:
        if t[0] in opens and t[-1] in closes:
            inner = t[1:-1]
            if any(c in opens or c in closes for c in inner):
                return None                                    # "가"와 "나" 처럼 싸인 것이 둘이면 소제목이 아니다
            if not WORD2_RE.search(inner):
                return None
            return form
    return None


def _plain_subtitle(s: str, nxt) -> bool:
    """싸이지 않은 소제목인지 본다. 짧고, 마침표 없이 끝나고, 바로 다음 줄이 훨씬 긴 줄일 때만 그렇다고 본다."""
    if nxt is None or len(s) < 2 or len(s) > SUB_PLAIN_MAX:
        return False
    if s[-1] in ".。…,":
        return False
    if BULLET_RE.match(s) or ITEM_LINE_RE.match(s):
        return False                                           # 글머리표 줄, "기간: …" 같은 항목 줄은 목록으로 본다
    return len(nxt) >= SUB_NEXT_MIN and len(nxt) >= 2 * len(s)


def unwrap_lines(text: str) -> str:
    """문장 가운데에서 줄을 바꾼 글이면 그 줄바꿈을 빈칸으로 바꿔 돌려준다(길이는 그대로라 자리가 어긋나지 않는다).

    마침표 없이 끝나고 빈 줄 없이 바로 다음 줄로 이어지는 25자 이상의 줄이 3개 이상이고,
    그 가운데 30% 이상이 이어지는 말로 끝날 때(또는 그런 줄이 5개 이상이고 길이가 거의 같을 때)만 그런 글로 본다.
    명사로 끝나는 줄을 늘어놓은 글(개조식)은 건드리지 않는다.
    그런 글에서도 다른 줄보다 많이 짧은 줄(소제목, 항목)과 번호·글머리표로 시작하는 줄 앞은 잇지 않는다.
    """
    if "\n" not in text:
        return text
    phys = []      # (시작, 끝, 앞뒤 빈칸을 뗀 글)
    pos = 0
    for raw in text.split("\n"):
        s = raw.strip()
        a = pos + len(raw) - len(raw.lstrip())
        phys.append((a, a + len(s), s))
        pos += len(raw) + 1
    cands = []
    for k in range(len(phys) - 1):
        s, nxt = phys[k][2], phys[k + 1][2]
        if len(s) < WRAP_MIN_LEN or not nxt or TERM_END_RE.search(s) or wrapped_form(s):
            continue
        if LIST_START_RE.match(nxt) or wrapped_form(nxt) or LEAD_SUB_RE.match(nxt):
            continue
        cands.append(k)
    if len(cands) < WRAP_MIN_LINES:
        return text
    width = sorted(len(phys[k][2]) for k in cands)[len(cands) // 2]
    open_tail = sum(1 for k in cands if classify_ending(phys[k][2]) == "그 밖")
    even = sum(1 for k in cands if abs(len(phys[k][2]) - width) <= 3)
    if open_tail < WRAP_OPEN_SHARE * len(cands) and not (len(cands) >= WRAP_EVEN_LINES and even >= WRAP_EVEN_SHARE * len(cands)):
        return text
    chars = list(text)
    for k in cands:
        if len(phys[k][2]) >= 0.6 * width:
            for i in range(phys[k][1], phys[k + 1][0]):
                chars[i] = " "
    return "".join(chars)


def split_answer(text: str):
    """답변을 문단과 문장으로 나눈다.

    줄바꿈 하나가 문단 하나다(빈 줄은 센 데서 뺀다). 소제목 줄은 문단으로 세지 않고, 바로 뒤 문단의 번호를 받는다.
    문장 가운데에서 줄을 바꾼 글은 먼저 줄을 잇는다(unwrap_lines).
    돌려주는 것: (문장 목록, 문단 수). 문장은 dict(text, start, end, p_no, is_subtitle, form)이고
    start, end는 답변 글에서의 자리다. 줄을 이은 문장의 text는 줄바꿈 자리를 빈칸 하나로 줄인 것이다.
    """
    text = unwrap_lines(text)
    lines = []
    for m in LINE_RE.finditer(text):
        raw = m.group(0)
        s = raw.strip()
        if s and WORD_RE.search(s):          # 빈 줄과 "-----" 같은 줄은 문단으로 세지 않는다
            lines.append((m.start() + len(raw) - len(raw.lstrip()), s))
    out = []
    waiting = []      # 다음 문단 번호를 기다리는 소제목
    p = 0
    for k, (off, s) in enumerate(lines):
        nxt = lines[k + 1][1] if k + 1 < len(lines) else None
        form = wrapped_form(s)
        if form is None and _plain_subtitle(s, nxt):
            form = "그 밖"
        if form:
            waiting.append({"text": s, "start": off, "end": off + len(s), "p_no": None, "is_subtitle": True, "form": form})
            continue
        p += 1
        for it in waiting:
            it["p_no"] = p
        out.extend(waiting)
        waiting = []
        body = 0
        m = LEAD_SUB_RE.match(s)
        if m and WORD2_RE.search(m.group(2)) and len(s) - m.end() >= 10:
            # "[소제목] 본문…"처럼 한 줄에 붙여 쓴 소제목
            a, b = m.start(1), m.end(3)
            form = next(f for o, _, f in WRAP_FORMS if m.group(1) in o)
            out.append({"text": s[a:b], "start": off + a, "end": off + b, "p_no": p, "is_subtitle": True, "form": form})
            body = m.end()
        for a, b in split_sentences(s[body:]):
            t = s[body + a:body + b]
            if "  " in t:
                t = " ".join(t.split())
            out.append({"text": t, "start": off + body + a, "end": off + body + b,
                        "p_no": p, "is_subtitle": False, "form": None})
    if waiting:
        if p == 0:
            # 본문 없이 소제목 같은 줄만 있으면 모두 본문으로 본다
            for it in waiting:
                p += 1
                it.update(p_no=p, is_subtitle=False, form=None)
        else:
            for it in waiting:
                it["p_no"] = p
        out.extend(waiting)
    return out, p


# ---------------------------------------------------------------- 문장 하나 재기

TAIL_CHARS = " \t\u00a0\u3000.!?…。？！~^*·,;:\"”’'」』〉》≫>]］】〕"


def _rstrip_tail(core: str):
    t = core.rstrip(TAIL_CHARS)
    cut = core[len(t):]
    return t, ("?" in cut or "？" in cut)


def _core(text: str):
    """문장에서 끝의 문장부호와 닫는 따옴표·괄호를 뗀 몸통. (몸통, 뗀 것에 물음표가 있었나)를 돌려준다."""
    core, asked = _rstrip_tail(text)
    for _ in range(3):                      # 문장 끝에 붙은 괄호 풀이 "…했습니다(3개월)."는 떼고 본다
        if asked or not core.endswith((")", "）")):
            break
        a = max(core.rfind("("), core.rfind("（"))
        core, asked = _rstrip_tail(core[:a] if a > 0 else core[:-1])
    return core, asked


def classify_ending(text: str) -> str:
    """문장의 끝맺음을 여덟 가지 가운데 하나로 가린다(규칙은 위의 표)."""
    core, asked = _core(text)
    if asked:
        return "물음"
    if not core:
        return "그 밖"
    last = core[-1]
    if not is_hangul(last):
        return "이름씨 끝"                   # 숫자, 영어, 단위로 끝남
    prev = core[-2] if len(core) > 1 else ""
    if RX_ASK.search(core) or (last == "까" and jong(prev) == JONG_RIEUL):
        return "물음"
    if core.endswith("니까") and len(core) > 2 and jong(core[-3]) == JONG_BIEUP:
        return "물음"
    if core.endswith("가요") and len(core) > 2 and jong(core[-3]) == JONG_NIEUN:
        return "물음"                        # 그런가요, 한가요
    if RX_WISH.search(core):
        return "바람"
    if RX_WILL.search(core):
        return "다짐"
    m = RX_WILL_GEOT.search(core)
    if m and jong(m.group(1)) == JONG_RIEUL:
        return "다짐"
    m = RX_PAST.search(core)
    if m and jong(m.group(1)) == JONG_SSANG and m.group(1) not in PAST_NOT:
        return "과거"
    if RX_THINK.search(core):
        return "생각"
    if RX_ORDER.search(core):
        return "그 밖"
    if last in "다죠" or (last == "요" and not core.endswith(NOUN_YO)):
        return "현재"
    if RX_OPEN.search(core) or (last == "고" and jong(prev) == JONG_SSANG):
        return "그 밖"
    return "이름씨 끝"


def _one_regex(rules, prefix):
    """(이름, 정규식) 표를 한 번에 대 볼 수 있게 하나로 합친다. 어느 것이 맞았는지는 묶음 이름으로 안다."""
    names = {}
    parts = []
    for k, (name, rx) in enumerate(rules):
        key = "%s%d" % (prefix, k)
        names[key] = name
        parts.append("(?P<%s>%s)" % (key, rx))
    return "|".join(parts), names


_src, HEAD_NAMES = _one_regex(HEAD_RULES, "h")
HEAD_RE = re.compile(r"(?:%s)(?=[\s,]|$)" % _src)
_src, FIRST_NAMES = _one_regex(FIRST_PERSON_RULES, "f")
FIRST_RE = re.compile(r"(?:%s)(?=[\s,]|$)" % _src)
_src, CONN_NAMES = _one_regex(CONNECTOR_RULES, "c")
CONN_RE = re.compile(_src)


def find_head(body: str):
    """문장의 첫머리를 본다. (head, 첫머리 잇는 말을 뗀 나머지)를 돌려준다. 잇는 말이 '저는'보다 먼저다."""
    s = body.lstrip("\"“'‘ ")
    m = HEAD_RE.match(s)
    if m:
        return HEAD_NAMES[m.lastgroup], s[m.end():]
    m = FIRST_RE.match(s)
    if m:
        return FIRST_NAMES[m.lastgroup], body
    return None, body


def find_connectors(rest: str):
    """문장 안의 잇는 말을 나온 순서대로 돌려준다(같은 말이 두 번 나오면 두 번 적는다)."""
    return [CONN_NAMES[m.lastgroup] for m in CONN_RE.finditer(rest)]


def measure_sentence(text: str, pats):
    """문장 하나를 잰다. (ending, head, connectors, has_number, {패턴 번호: 횟수})를 돌려준다."""
    body = LIST_MARK_RE.sub("", text, count=1)
    head, rest = find_head(body)
    hits = {}
    for pid, rx in pats:
        n = len(rx.findall(body))
        if n:
            hits[pid] = n
    return classify_ending(body), head, find_connectors(rest), bool(DIGIT_RE.search(body)), hits


EDGE_CHARS = TAIL_CHARS + OPENERS + CLOSERS + "-–—"     # 어절의 앞뒤에서 떼는 글자(문장부호, 따옴표, 괄호, 줄표)


def end_frames(text: str):
    """문장을 끝맺는 말을 돌려준다: (끝 한 어절, 끝 두 어절). 어절이 하나뿐이면 둘째는 None, 글자가 없으면 둘 다 None.

    끝의 문장부호와 닫는 따옴표·괄호, 문장 끝에 붙은 괄호 풀이는 뗀다(끝맺음을 가릴 때와 같은 몸통을 쓴다).
    어절의 앞뒤에 붙은 따옴표·괄호·쉼표도 뗀다. 줄 앞의 번호는 어절로 치지 않는다.
    """
    core, _ = _core(LIST_MARK_RE.sub("", text, count=1))
    words = []
    for w in reversed(core.split()):
        w = w.strip(EDGE_CHARS)
        if w:
            words.append(w)
            if len(words) == 2:
                break
    if not words:
        return None, None
    return words[0], ("%s %s" % (words[1], words[0]) if len(words) == 2 else None)


def flow_part(i: int, n: int) -> int:
    """문장이 n개인 답변에서 i째(0부터) 문장이 드는 토막(0부터 FLOW_PARTS - 1까지).

    문장의 한가운데가 놓인 자리 (i + 0.5) / n 로 가른다. 앞뒤가 같은 꼴이라 첫 문장과 마지막 문장을 같은 잣대로 본다.
    문장이 토막 수보다 적은 답변도 같은 식으로 넣는다(문장이 하나면 가운데 토막, 둘이면 둘째와 넷째 토막).
    """
    return (2 * i + 1) * FLOW_PARTS // (2 * n)


def frame_slot(i: int, n: int) -> str:
    """문장이 n개인 답변에서 i째(0부터) 문장의 자리: 첫 문장 · 그 사이 · 마지막 문장. 문장이 하나뿐이면 첫 문장이다."""
    return FRAME_SLOTS[0] if i == 0 else (FRAME_SLOTS[2] if i == n - 1 else FRAME_SLOTS[1])


# 통계에 쓰려고 본문 문장마다 들고 있는 것: 끝맺음, 첫머리(HEAD_*), 숫자가 있는가, 글자 수, {패턴 번호: 횟수},
# 전문가 표시(좋은점 · 아쉬운점 · None), 끝맺는 말(끝 한 어절, 끝 두 어절)
Sent = collections.namedtuple("Sent", "ending head has_number chars hits mark ends")
HEAD_NONE, HEAD_CONNECT, HEAD_FIRST = 0, 1, 2      # 첫머리: 없음 · 잇는 말 · '저는' 같은 시작


def classify_question(question):
    """문항 글에 문항 유형을 단다. 문항이 null이거나 맞는 유형이 없으면 "기타"."""
    if not question:
        return [Q_DEFAULT]
    return [name for name, rx in Q_TYPE_RX if rx.search(question)] or [Q_DEFAULT]


def classify_advice(text):
    """지적 글에 지적 유형을 단다."""
    if not text:
        return [ADVICE_DEFAULT]
    return [name for name, rx in ADVICE_TYPE_RX if rx.search(text)] or [ADVICE_DEFAULT]


def load_patterns(path):
    """문체 패턴 사전을 읽는다. [(번호, 정규식)] 목록과 {번호: 이름}, 사전의 판을 돌려준다.

    기본 자리(방법/사전/문체패턴.json)가 아니면 그 파일을 읽는다(시험할 때). 모양이나 정규식이 틀리면 멈춘다.
    """
    return lexicon.style_patterns(path)


# ---------------------------------------------------------------- 전문가 표시

def mark_sentences(answer: str, sents, marks):
    """전문가가 표시한 구절이 걸친 문장을 찾는다. ({문장 순서(0부터): 좋은점/아쉬운점}, 못 찾은 구절 수)를 돌려준다.

    구절을 그대로 찾고, 없으면 빈칸을 빼고 다시 찾는다. 한 문장에 둘 다 걸치면 더 많이 걸친 쪽, 같으면 아쉬운점.
    """
    found, missing = {}, 0
    if not marks:
        return found, missing
    starts = [s["start"] for s in sents]
    compact = None
    weight = collections.defaultdict(collections.Counter)
    for mk in marks:
        span = mk.get("span") if isinstance(mk, dict) else None
        kind = mk.get("kind") if isinstance(mk, dict) else None
        if not span or kind not in KINDS:
            missing += 1
            continue
        a = answer.find(span)
        b = a + len(span)
        if a < 0:
            if compact is None:
                pos = [i for i, c in enumerate(answer) if not c.isspace()]
                compact = ("".join(answer[i] for i in pos), pos)
            cs = "".join(span.split())
            j = compact[0].find(cs) if cs else -1
            if j < 0:
                missing += 1
                continue
            a, b = compact[1][j], compact[1][j + len(cs) - 1] + 1
        k = max(0, bisect.bisect_right(starts, a) - 1)
        hit = False
        while k < len(sents) and sents[k]["start"] < b:
            over = min(b, sents[k]["end"]) - max(a, sents[k]["start"])
            if over > 0:
                weight[k][kind] += over
                hit = True
            k += 1
        if not hit:
            missing += 1
    for k, w in weight.items():
        found[k] = "좋은점" if w["좋은점"] > w["아쉬운점"] else "아쉬운점"
    return found, missing


# ---------------------------------------------------------------- 문항 하나 재기

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def measure_question(rec: dict, q: dict, idx: int, pats):
    """문항 하나를 잰다. (문항 줄, 문장 줄 목록, 지적 줄 목록, 통계에 쓸 요약)을 돌려준다.

    잠겼거나 답변이 없는 문항은 잰 값을 null로 두고 요약은 None이다.
    """
    rid = rec.get("id")
    q_no = q.get("no") if isinstance(q.get("no"), int) else idx + 1
    question = q.get("question") or None
    answer = q.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        answer = None
    limit = _num(q.get("limit"))
    if limit is not None and limit <= 0:
        limit = None
    row = {
        "id": rid, "q_no": q_no,
        "company": rec.get("company"), "company_group": rec.get("company_group"), "model": rec.get("model"),
        "model_near": rec.get("model_near"),
        "role_group": rec.get("role_group"), "level": rec.get("level"), "pass_year": rec.get("pass_year"),
        "question": question, "limit": limit, "limit_unit": q.get("limit_unit") if limit is not None else None,
        "q_types": classify_question(question),
        "chars": None, "chars_nospace": None, "fill": None, "paragraphs": None, "sentences": None,
        "subtitle": None, "subtitle_form": None, "first_ending": None, "numbers": None,
        "sent_len_avg": None, "sent_len_max": None, "ending_counts": None, "ending_run_max": None,
        "first_person": None, "pattern_counts": None,
        "role_seq": None, "role_share": None, "episodes": None, "tagger": None,
    }
    grade = _num((rec.get("review") or {}).get("grade")) if isinstance(rec.get("review"), dict) else None
    marks = [m for m in (q.get("marks") or []) if isinstance(m, dict)]
    span_of = {(m.get("kind"), m.get("no")): m.get("span") for m in marks}
    a_rows = []
    for ad in q.get("advice") or []:
        if not isinstance(ad, dict):
            continue
        a_rows.append({
            "id": rid, "q_no": q_no, "kind": ad.get("kind"), "no": ad.get("no"),
            "span": span_of.get((ad.get("kind"), ad.get("no"))),
            "text": ad.get("text"), "advice_types": classify_advice(ad.get("text")), "grade": grade,
        })
    if answer is None:
        return row, [], a_rows, None

    sents, n_par = split_answer(answer)
    marked, missing = mark_sentences(answer, sents, marks)
    s_rows = []
    endings = collections.Counter()
    heads = collections.Counter()
    conns = collections.Counter()
    pat_counts = collections.Counter()
    lens = []
    body = []          # 본문 문장마다의 Sent(통계의 flow · frames · marks에 쓴다)
    numbers = first_person = run = run_max = 0
    last_ending = first_ending = None
    form = None
    for k, s in enumerate(sents):
        text = s["text"]
        ending, head, connectors, has_number, hits = measure_sentence(text, pats)
        s_rows.append({
            "id": rid, "q_no": q_no, "s_no": k + 1, "p_no": s["p_no"],
            "text": text, "chars": len(text), "is_subtitle": s["is_subtitle"],
            "ending": ending, "head": head, "connectors": connectors, "has_number": has_number,
            "patterns": sorted(hits), "marked": marked.get(k),
            "role": None, "link": None,
        })
        if s["is_subtitle"]:
            if form is None:
                form = s["form"]
            continue                         # 아래 합계는 본문 문장만 센다
        lens.append(len(text))
        endings[ending] += 1
        if first_ending is None:
            first_ending = ending
        run = run + 1 if ending == last_ending else 1
        last_ending = ending
        run_max = max(run_max, run)
        if has_number:
            numbers += 1
        if head in FIRST_SET:
            first_person += 1
        elif head:
            heads[head] += 1
        conns.update(connectors)
        pat_counts.update(hits)
        body.append(Sent(ending, HEAD_FIRST if head in FIRST_SET else HEAD_CONNECT if head else HEAD_NONE,
                         has_number, len(text), hits, marked.get(k), end_frames(text)))

    chars = q.get("chars") if isinstance(q.get("chars"), int) and not isinstance(q.get("chars"), bool) else len(answer)
    fill = round(chars / limit, 3) if limit and row["limit_unit"] == "자" else None   # byte 제한은 세는 법을 몰라 비워 둔다
    row.update({
        "chars": chars, "chars_nospace": len("".join(answer.split())), "fill": fill,
        "paragraphs": n_par, "sentences": len(lens),
        "subtitle": form is not None, "subtitle_form": form,
        "first_ending": first_ending, "numbers": numbers,
        "sent_len_avg": round(sum(lens) / len(lens), 1) if lens else None,
        "sent_len_max": max(lens) if lens else None,
        "ending_counts": {e: endings[e] for e in ENDINGS if endings[e]},
        "ending_run_max": run_max, "first_person": first_person,
        "pattern_counts": {pid: pat_counts[pid] for pid, _ in pats if pat_counts[pid]},
    })
    summary = {
        "row": row, "lens": lens, "endings": endings, "heads": heads, "conns": conns, "pats": pat_counts,
        "marks": len(marks), "marks_missing": missing,
        "marked": collections.Counter(marked.values()),
        "body": body,
    }
    return row, s_rows, a_rows, summary


# ---------------------------------------------------------------- 통계 (개수만 들고 있는다)

class Dist:
    """값의 분포. 값을 정수로 바꿔 값마다 개수만 들고 있는다."""
    __slots__ = ("n", "total", "counts")

    def __init__(self):
        self.n = 0
        self.total = 0
        self.counts = collections.Counter()

    def add(self, v):
        v = int(round(v))
        self.n += 1
        self.total += v
        self.counts[v] += 1

    def pct(self, p):
        if not self.n:
            return None
        need = p / 100.0 * self.n
        acc = 0
        for v in sorted(self.counts):
            acc += self.counts[v]
            if acc >= need:
                return v
        return None

    def summary(self):
        if not self.n:
            return {"n": 0, "avg": None, "p10": None, "p25": None, "p50": None, "p75": None, "p90": None, "max": None}
        return {"n": self.n, "avg": round(self.total / self.n, 1), "p10": self.pct(10), "p25": self.pct(25),
                "p50": self.pct(50), "p75": self.pct(75), "p90": self.pct(90), "max": max(self.counts)}


LEN_BINS = [(1, 20), (21, 40), (41, 60), (61, 80), (81, 100), (101, 150), (151, None)]


def _share(part, whole):
    return round(100.0 * part / whole, 1) if whole else None


def _top(counter, per):
    return [{"word": w, "count": c, "per_100_sentences": round(100.0 * c / per, 2) if per else None}
            for w, c in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]]


class Bag:
    """문장 묶음 하나의 합계. 다섯 토막 가운데 한 토막, 또는 전문가 표시로 가른 한 쪽이다."""
    __slots__ = ("sentences", "chars", "endings", "numbers", "heads", "first_person", "sent_len")

    def __init__(self):
        self.sentences = 0
        self.chars = 0                 # 문장 글자 수의 합
        self.endings = collections.Counter()
        self.numbers = 0               # 숫자가 든 문장
        self.heads = 0                 # 잇는 말로 시작한 문장
        self.first_person = 0          # '저는' 같은 말로 시작한 문장
        self.sent_len = Dist()

    def add(self, st):
        self.sentences += 1
        self.chars += st.chars
        self.endings[st.ending] += 1
        if st.has_number:
            self.numbers += 1
        if st.head == HEAD_CONNECT:
            self.heads += 1
        elif st.head == HEAD_FIRST:
            self.first_person += 1
        self.sent_len.add(st.chars)

    def to_json(self):
        s = self.sentences
        return {
            "sentences": s,
            "ending_pct": {e: _share(self.endings[e], s) for e in ENDINGS},
            "number_sentence_pct": _share(self.numbers, s),
            "head_pct": _share(self.heads, s),
            "first_person_pct": _share(self.first_person, s),
            "sent_len": self.sent_len.summary(),
        }


class MarkBag(Bag):
    """전문가 표시로 가른 한 쪽(좋은점 표시가 걸친 문장 · 아쉬운점 표시가 걸친 문장 · 표시가 없는 문장)."""
    __slots__ = ("records", "pats")

    def __init__(self):
        super().__init__()
        self.records = 0               # 이 쪽에 문장이 하나라도 있는 글
        self.pats = collections.Counter()

    def add(self, st):
        super().add(st)
        self.pats.update(st.hits)

    def to_json(self, pat_ids):
        js = super().to_json()
        k = self.chars / 1000.0
        js.update({
            "records": self.records,
            "chars": self.chars,        # 이 쪽 문장들의 글자 수 합. 아래 "1,000자에 몇 번"의 바탕이다(답변 글자 수가 아니다)
            "patterns_per_1000_chars": {pid: round(self.pats[pid] / k, 2) if k else None for pid in pat_ids},
            "patterns_count": {pid: self.pats[pid] for pid in pat_ids},
        })
        return js


class Frames:
    """자리마다 문장을 끝맺는 말(끝 한 어절, 끝 두 어절)을 센다. 자리는 답변 안의 자리(FRAME_SLOTS)이거나 전문가 표시로 가른 쪽이다.

    말마다 나온 횟수와 그 말을 쓴 글 수를 들고 있다가, 글 수가 FRAME_MIN_RECORDS 이상인 말만 FRAME_TOP 개까지 내놓는다.
    """

    def __init__(self, slots=FRAME_SLOTS):
        self.slots = list(slots)
        self.sentences = collections.Counter()      # 자리 → 문장 수
        # 자리 → (끝 한 어절, 끝 두 어절)마다 {말: 나온 횟수}와 {말: 그 말을 쓴 글 수}
        self.count = {s: (collections.Counter(), collections.Counter()) for s in self.slots}
        self.records = {s: (collections.Counter(), collections.Counter()) for s in self.slots}
        self.seen = set()                           # 지금 글에서 이미 센 (자리, 어절 수, 말)

    def new_record(self):
        self.seen.clear()

    def add(self, slot, ends):
        self.sentences[slot] += 1
        for k, word in enumerate(ends):
            if word is None:
                continue
            self.count[slot][k][word] += 1
            key = (slot, k, word)
            if key not in self.seen:
                self.seen.add(key)
                self.records[slot][k][word] += 1

    def to_json(self):
        out = {}
        for slot in self.slots:
            s = self.sentences[slot]
            js = out[slot] = {"sentences": s}
            for k in (0, 1):
                cnt, rec = self.count[slot][k], self.records[slot][k]
                kept = sorted(((w, c) for w, c in cnt.items() if rec[w] >= FRAME_MIN_RECORDS), key=lambda kv: (-kv[1], kv[0]))
                name = "end%d" % (k + 1)
                js[name] = [{"word": w, "count": c, "records": rec[w], "per_100_sentences": round(100.0 * c / s, 2)}
                            for w, c in kept[:FRAME_TOP]]
                # 순위에 들지 못한 것까지, 글 수 문턱을 넘은 말 전부: 몇 가지인가, 그 말로 끝난 문장이 몇 개이고 그 자리 문장의 얼마인가
                shared = sum(c for _, c in kept)
                js[name + "_common"] = {"words": len(kept), "count": shared, "pct": _share(shared, s)}
        return out


class Group:
    """묶음 하나(예: 문항 유형이 지원동기인 문항들)의 합계."""

    def __init__(self, frames=False):
        self.last_id = None
        self.records = 0
        self.questions = 0
        self.total_chars = 0
        self.chars = Dist()
        self.fill = Dist()            # 백분율
        self.paragraphs = Dist()
        self.sent_per_q = Dist()
        self.subtitle = 0
        self.subtitle_forms = collections.Counter()
        self.first_ending = collections.Counter()
        self.sentences = 0
        self.number_sents = 0
        self.sent_len = Dist()
        self.endings = collections.Counter()
        self.run_max = Dist()
        self.first_person = 0
        self.heads = collections.Counter()
        self.conns = collections.Counter()
        self.pat_total = collections.Counter()
        self.pat_q = collections.Counter()
        self.flow = [Bag() for _ in range(FLOW_PARTS)]      # 답변의 앞에서 뒤로 나눈 토막마다
        self.frames = Frames() if frames else None          # 문장을 끝맺는 말(FRAME_DIMS의 묶음만 센다)

    def add(self, rid, sm):
        row = sm["row"]
        if rid != self.last_id or rid is None:
            self.records += 1          # 글은 한 건씩 차례로 들어오므로 번호가 바뀔 때만 센다
            self.last_id = rid
            if self.frames is not None:
                self.frames.new_record()
        self.questions += 1
        self.total_chars += row["chars"]
        self.chars.add(row["chars"])
        if row["fill"] is not None:
            self.fill.add(row["fill"] * 100)
        self.paragraphs.add(row["paragraphs"])
        self.sent_per_q.add(row["sentences"])
        if row["subtitle"]:
            self.subtitle += 1
            self.subtitle_forms[row["subtitle_form"]] += 1
        if row["first_ending"]:
            self.first_ending[row["first_ending"]] += 1
        self.sentences += row["sentences"]
        self.number_sents += row["numbers"]
        for n in sm["lens"]:
            self.sent_len.add(n)
        self.endings.update(sm["endings"])
        if row["sentences"]:
            self.run_max.add(row["ending_run_max"])
        self.first_person += row["first_person"]
        self.heads.update(sm["heads"])
        self.conns.update(sm["conns"])
        self.pat_total.update(sm["pats"])
        self.pat_q.update(sm["pats"].keys())
        body = sm["body"]
        n = len(body)
        for i, st in enumerate(body):
            self.flow[flow_part(i, n)].add(st)
            if self.frames is not None:
                self.frames.add(frame_slot(i, n), st.ends)

    def to_json(self, pat_ids):
        s = self.sentences
        bins = {}
        for lo, hi in LEN_BINS:
            c = sum(n for v, n in self.sent_len.counts.items() if v >= lo and (hi is None or v <= hi))
            bins["%d~%d" % (lo, hi) if hi else "%d~" % lo] = _share(c, s)
        k = self.total_chars / 1000.0
        js = {
            "records": self.records, "questions": self.questions, "small": self.records < SMALL_N,
            "writing": {
                "chars": self.chars.summary(),
                "fill_pct": self.fill.summary(),
                "paragraphs": self.paragraphs.summary(),
                "sentences_per_question": self.sent_per_q.summary(),
                "subtitle_pct": _share(self.subtitle, self.questions),
                "subtitle_forms": {f: self.subtitle_forms[f] for f in SUBTITLE_FORMS},
                "first_ending_pct": {e: _share(self.first_ending[e], sum(self.first_ending.values())) for e in ENDINGS},
                "number_sentence_pct": _share(self.number_sents, s),
            },
            "context": {
                "sentences": s,
                "head_pct": _share(sum(self.heads.values()), s),
                "heads": _top(self.heads, s),
                "connectors": _top(self.conns, s),
            },
            "polish": {
                "sentences": s,
                "sent_len": self.sent_len.summary(),
                "sent_len_bins_pct": bins,
                "ending_pct": {e: _share(self.endings[e], s) for e in ENDINGS},
                "ending_run_max": self.run_max.summary(),
                "ending_run_max_counts": {str(v): n for v, n in sorted(self.run_max.counts.items())},
                "first_person_pct": _share(self.first_person, s),
                "patterns_per_1000_chars": {pid: round(self.pat_total[pid] / k, 2) if k else None for pid in pat_ids},
                "patterns_count": {pid: self.pat_total[pid] for pid in pat_ids},
                "patterns_question_pct": {pid: _share(self.pat_q[pid], self.questions) for pid in pat_ids},
            },
            # 답변의 앞에서 뒤로 나눈 토막마다(part는 1부터). 토막의 문장 수를 더하면 polish.sentences다
            "flow": [dict(part=k + 1, **bag.to_json()) for k, bag in enumerate(self.flow)],
        }
        if self.frames is not None:
            js["frames"] = self.frames.to_json()
        return js


# 묶음의 갈래. "모범 집합의 가까움", "모범 집합의 직무", "모범 집합의 신입/경력"은 모범 집합의 글만 다시 가른 것이다
# (결정 Q13·Q23, Q15, Q16). 표에서 "모범 집합" 줄 바로 아래에 이 차례로 나온다.
NEAR_DIM = "모범 집합의 가까움"
DIMS = ["전체", "모범 집합", NEAR_DIM, "모범 집합의 직무", "모범 집합의 신입/경력", "문항 유형", "직무군", "신입/경력", "합격 연도"]
# 문장을 끝맺는 말(frames)을 세는 갈래. 말의 순위는 갈래마다 따로 들고 있어야 해서, 통계 파일이 커지지 않게 이 넷만 센다
FRAME_DIMS = ["전체", "모범 집합", NEAR_DIM, "문항 유형"]


class Stats:
    """묶음별 합계 전부."""

    def __init__(self):
        self.groups = {d: {} for d in DIMS}
        self.advice = {k: collections.Counter() for k in KINDS}
        self.advice_n = collections.Counter()
        self.grades = collections.Counter()
        self.marks = 0
        self.marks_missing = 0
        self.marked = collections.Counter()
        self.unknown = collections.Counter()   # 사전에 없는 태그 값
        # 전문가 표시가 있는 글의 본문 문장을 표시로 가른 세 쪽(좋은점 · 아쉬운점 · 표시 없음)
        self.mark_sides = collections.OrderedDict((k, MarkBag()) for k in KINDS + [MARK_NONE])
        self.mark_records = 0
        self.mark_questions = 0
        self.mark_flow = [collections.Counter() for _ in range(FLOW_PARTS)]     # 토막마다 {쪽: 문장 수}
        self.mark_frames = Frames(self.mark_sides)                              # 쪽마다 문장을 끝맺는 말

    def _group(self, dim, key):
        g = self.groups[dim].get(key)
        if g is None:
            g = self.groups[dim][key] = Group(frames=dim in FRAME_DIMS)
        return g

    def add_question(self, rec, sm):
        row = sm["row"]
        rid = rec.get("id")
        self._group("전체", "전체").add(rid, sm)
        model = MODEL_LABELS.get(row["model"], NONE_LABEL)
        self._group("모범 집합", model).add(rid, sm)
        if model == MODEL_LABELS[True]:
            # 모범 집합의 글만 가까움, 직무, 신입/경력으로 다시 가른다. 글 하나는 갈래마다 한 줄에만 들어가므로 줄들을 더하면
            # "모범 집합" 줄과 같다. 가까움은 정리본의 model_near 를 그대로 쓴다(칸이 없는 옛 정리본의 글은 값 없음으로 모인다).
            near = row["model_near"]
            if near is not None and near not in NEARS:
                self.unknown["%s: %s" % (NEAR_DIM, near)] += 1
            self._group(NEAR_DIM, NONE_LABEL if near is None else str(near)).add(rid, sm)
            # 직무군과 신입/경력에서 사전에 없는 값은 아래 "직무군"과 "신입/경력"에서 한 번만 적는다(여기서 또 적으면 두 번 센다).
            role, level = row["role_group"], row["level"]
            self._group("모범 집합의 직무", NONE_LABEL if role is None else TECH_LABELS[role in TECH_GROUPS]).add(rid, sm)
            self._group("모범 집합의 신입/경력", NONE_LABEL if level is None else str(level)).add(rid, sm)
        for t in row["q_types"]:
            self._group("문항 유형", t).add(rid, sm)
        for dim, value, known in (("직무군", row["role_group"], ROLE_GROUPS), ("신입/경력", row["level"], LEVELS)):
            if value is not None and value not in known:
                self.unknown["%s: %s" % (dim, value)] += 1
            self._group(dim, NONE_LABEL if value is None else str(value)).add(rid, sm)
        year = row["pass_year"]
        self._group("합격 연도", NONE_LABEL if year is None else str(year)).add(rid, sm)
        self.marks += sm["marks"]
        self.marks_missing += sm["marks_missing"]
        self.marked.update(sm["marked"])

    def add_marked_record(self, sms):
        """글 한 건의 문항 요약들(통계에 쓰는 것만)을 받아, 전문가 표시가 있는 글이면 본문 문장을 표시로 갈라 센다.

        답변에서 자리를 찾은 표시가 하나라도 있는 글만 센다. 그 글의 본문 문장은 답변마다 모두 세 쪽 가운데 하나에 든다
        (표시가 걸친 문장은 mark_sentences가 정한 쪽, 나머지는 MARK_NONE). 소제목은 세지 않는다.
        """
        if not any(sm["marks"] > sm["marks_missing"] for sm in sms):
            return
        self.mark_records += 1
        self.mark_questions += len(sms)
        self.mark_frames.new_record()
        seen = set()
        for sm in sms:
            body = sm["body"]
            n = len(body)
            for i, st in enumerate(body):
                side = st.mark or MARK_NONE
                self.mark_sides[side].add(st)
                self.mark_flow[flow_part(i, n)][side] += 1
                self.mark_frames.add(side, st.ends)
                seen.add(side)
        for side in seen:
            self.mark_sides[side].records += 1

    def marks_json(self, pat_ids):
        """전문가 표시 대조(통계의 marks)."""
        ends = self.mark_frames.to_json()
        sides = {}
        for k, bag in self.mark_sides.items():
            sides[k] = bag.to_json(pat_ids)
            sides[k].update((name, v) for name, v in ends[k].items() if name != "sentences")
        flow = []
        for p, c in enumerate(self.mark_flow):
            n = sum(c.values())
            flow.append({"part": p + 1, "sentences": n, "side_count": {k: c[k] for k in self.mark_sides},
                         "side_pct": {k: _share(c[k], n) for k in self.mark_sides}})
        return {
            "records": self.mark_records, "questions": self.mark_questions,
            "sentences": sum(b.sentences for b in self.mark_sides.values()),
            "sides": sides,      # 쪽마다: 문장 수, 글 수, 길이, 숫자, 끝맺음, 첫머리, 문체 패턴, 문장을 끝맺는 말
            "flow": flow,        # 답변의 앞에서 뒤로 나눈 토막마다 세 쪽의 문장 수와 비율
        }

    def add_advice(self, a_row):
        kind = a_row["kind"] if a_row["kind"] in KINDS else None
        if kind is None:
            self.unknown["지적 kind: %s" % a_row["kind"]] += 1
            return
        self.advice_n[kind] += 1
        self.advice[kind].update(a_row["advice_types"])

    def ordered(self, dim):
        """묶음을 사전에 적힌 순서로 늘어놓는다. 사전에 없는 값은 그 뒤, 값 없음은 맨 뒤."""
        keys = list(self.groups[dim])
        base = {"전체": ["전체"], "모범 집합": list(MODEL_LABELS.values()), NEAR_DIM: NEARS,
                "모범 집합의 직무": list(TECH_LABELS.values()),
                "모범 집합의 신입/경력": LEVELS, "문항 유형": Q_TYPES, "직무군": ROLE_GROUPS, "신입/경력": LEVELS}.get(dim)
        if base is None:
            base = sorted(k for k in keys if k != NONE_LABEL)
        rest = sorted(k for k in keys if k not in base and k != NONE_LABEL)
        return [k for k in base if k in keys] + rest + ([NONE_LABEL] if NONE_LABEL in keys else [])

    def to_json(self, pat_ids):
        return {
            "groups": {d: {k: self.groups[d][k].to_json(pat_ids) for k in self.ordered(d)} for d in DIMS},
            "advice": {
                "count": {k: self.advice_n[k] for k in KINDS},
                "types": {t: {k: self.advice[k][t] for k in KINDS} for t in ADVICE_TYPES},
                "grades": {str(g): n for g, n in sorted(self.grades.items())},
                "marks": self.marks, "marks_not_found": self.marks_missing,
                "marked_sentences": {k: self.marked[k] for k in KINDS},
            },
            # 전문가 표시 대조: 표시가 있는 글 안에서 본문 문장을 세 쪽으로 가른 것(advice.marked_sentences와 달리 소제목은 뺀다)
            "marks": self.marks_json(pat_ids),
            "unknown_tags": dict(self.unknown),
        }


# ---------------------------------------------------------------- 통계.md 쓰기

def _v(v, unit=""):
    return "-" if v is None else "%s%s" % (v, unit)


def _table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def _n(g):
    return "%d 적음" % g["records"] if g["small"] else str(g["records"])


def render_md(js: dict, pat_names: dict) -> str:
    """통계.json과 같은 내용을 표로 적는다. 자소서 문장은 넣지 않는다."""
    meta, groups, adv = js["meta"], js["groups"], js["advice"]
    total = groups["전체"].get("전체")
    L = [
        "---",
        "title: 모범 자소서 통계",
        "status: 참고",
        "updated: %s" % meta["made_at"][:10],
        "summary: 계측기(tools/analyze/measure.py)가 정리본을 재서 만든 표. 손으로 고치지 않는다. 같은 숫자가 통계.json에 있다.",
        "---",
        "",
        "# 모범 자소서 통계",
        "",
        "- 만든 때: %s (분석 양식 %s, 규칙 %s, 문체 패턴 사전 %s)" % (meta["made_at"], meta["version"], meta["rules"], _v(meta["patterns_version"])),
        "- 읽은 것: " + (", ".join("%s %d건" % (i["file"], i["records"]) for i in meta["inputs"]) or "없음"),
        "- 통계에 넣은 것: 글 %d건, 문항 %d개, 문장 %d개(소제목 빼고)" % (meta["stat_records"], meta["stat_questions"], meta["stat_sentences"]),
        "- 통계에서 뺀 것: 같은 글 %d건, 나누기가 불확실한 글(parse.confidence 낮음) %d건, 답변이 없는 글 %d건. 잠겼거나 답변이 없는 문항 %d개"
        % (meta["skipped_dup"], meta["skipped_low"], meta["skipped_empty"], meta["questions_no_answer"]),
        "- 글이 %d건보다 적은 묶음은 글 수 옆에 \"적음\"이라고 적었다. 그런 줄의 숫자는 참고만 한다." % meta["small_n"],
        "- \"모범 집합\"은 회사 사전(방법/사전/회사.json)에서 model이 true인 회사의 글이고, \"그 밖\"은 나머지다.",
        "- \"%s\"은 모범 집합의 글만 가까운 차례로 다시 가른 것이다(정리본의 model_near. 글 하나는 위에서부터 먼저 맞는 줄에만 들어간다): %s. "
        "값과 뜻은 칸 값 사전(방법/사전/칸값.json)에 있다. \"%s\"은 model_near 칸이 없는 옛 정리본의 글이다. 글이 한 건도 없는 값은 줄이 없다."
        % (NEAR_DIM, " · ".join("\"%s\"(%s)" % nv for nv in NEAR_VALUES), NONE_LABEL),
        "- \"모범 집합의 직무\"와 \"모범 집합의 신입/경력\"은 모범 집합의 글만 다시 가른 것이다. \"%s\"는 직무군이 직무군 사전(방법/사전/직무군.json)의 "
        "tech_groups(%s)에 드는 글, \"%s\"는 나머지 직무군의 글, \"%s\"은 직무가 적히지 않은 글이다. 글이 한 건도 없는 값은 줄이 없다."
        % (TECH_LABELS[True], " · ".join(TECH_GROUPS), TECH_LABELS[False], NONE_LABEL),
        "- 문항 유형은 낱말 규칙(%s)으로 단 것이고 한 문항이 여러 유형에 들어갈 수 있다. 뒤에 AI가 고친다." % meta["rules"],
        "- 이 표가 말하는 것은 \"합격 글에서 자주 보이는 모양\"까지다. 탈락 글과 견준 자료가 없으므로 \"이렇게 쓰면 붙는다\"는 뜻이 아니다.",
        "",
    ]
    if js.get("unknown_tags"):
        L += ["사전(방법/사전/)에 없는 값이 있었다: " + ", ".join("%s %d" % kv for kv in sorted(js["unknown_tags"].items())), ""]
    if not total:
        L += ["통계에 넣을 답변이 없다.", ""]
        return "\n".join(L)

    def rows_for(dims, fn):
        rows = []
        for d in dims:
            for k, g in groups[d].items():
                rows.append([k if d == "전체" else "%s: %s" % (d, k)] + fn(g))
        return rows

    L += ["## 1. 작성 방식", "", "### 1-1. 길이, 문단, 소제목, 숫자", "",
          "글자 수는 공백 포함. 채운 비율은 글자 수 제한(자)이 있는 문항만 잰 것이고 괄호 안이 그 문항 수다.", ""]
    L += _table(
        ["묶음", "글", "문항", "글자 수 평균", "글자 수 중앙값", "채운 비율 중앙값", "문단 수 중앙값", "문장 수 평균", "소제목 쓴 문항", "숫자가 든 문장"],
        rows_for(DIMS, lambda g: [
            _n(g), g["questions"], _v(g["writing"]["chars"]["avg"]), _v(g["writing"]["chars"]["p50"]),
            "%s (%d)" % (_v(g["writing"]["fill_pct"]["p50"], "%"), g["writing"]["fill_pct"]["n"]),
            _v(g["writing"]["paragraphs"]["p50"]), _v(g["writing"]["sentences_per_question"]["avg"]),
            _v(g["writing"]["subtitle_pct"], "%"), _v(g["writing"]["number_sentence_pct"], "%")]))
    L += ["", "### 1-2. 소제목의 모양", "", "소제목을 쓴 문항 가운데 첫 소제목의 모양. \"그 밖\"에는 꺾쇠로 싼 것과 싸지 않은 짧은 줄이 들어간다.", ""]

    def forms(g):
        f = g["writing"]["subtitle_forms"]
        n = sum(f.values())
        return [_n(g), n] + [_v(_share(f[x], n), "%") for x in SUBTITLE_FORMS]
    L += _table(["묶음", "글", "소제목 쓴 문항"] + SUBTITLE_FORMS, rows_for(["전체", "문항 유형"], forms))
    L += ["", "### 1-3. 첫 문장의 끝맺음", "", "소제목을 뺀 첫 문장이 어떻게 끝나는지(%).", ""]
    L += _table(["묶음", "글"] + ENDINGS,
                rows_for(["전체", "문항 유형"], lambda g: [_n(g)] + [_v(g["writing"]["first_ending_pct"][e]) for e in ENDINGS]))

    c = total["context"]
    L += ["", "## 2. 문맥", "", "### 2-1. 첫머리 잇는 말 순위 (전체)", "",
          "문장을 여는 잇는 말. 본문 문장 %d개 가운데 %s가 잇는 말로 시작한다." % (c["sentences"], _v(c["head_pct"], "%")), ""]
    L += _table(["순위", "잇는 말", "문장 수", "문장 100개에 몇 번"],
                [[i + 1, h["word"], h["count"], _v(h["per_100_sentences"])] for i, h in enumerate(c["heads"][:20])])
    L += ["", "### 2-2. 문장 안 잇는 말 순위 (전체)", "", "'-'로 시작하는 것은 말끝(연결어미)이다. 한 문장에 여러 번 나오면 여러 번 센다.", ""]
    L += _table(["순위", "잇는 말", "나온 횟수", "문장 100개에 몇 번"],
                [[i + 1, h["word"], h["count"], _v(h["per_100_sentences"])] for i, h in enumerate(c["connectors"][:20])])
    L += ["", "### 2-3. 문항 유형별 첫머리 잇는 말 (위에서 5개, 문장 100개에 몇 번)", ""]
    L += _table(["묶음", "글", "첫머리 잇는 말"],
                rows_for(["문항 유형"], lambda g: [_n(g), " · ".join("%s %s" % (h["word"], _v(h["per_100_sentences"])) for h in g["context"]["heads"][:5]) or "-"]))

    L += ["", "## 3. 윤문", "", "### 3-1. 문장 길이, 끝맺음 되풀이, '저는' 시작", "",
          "문장 길이는 글자 수(공백 포함, 소제목 빼고). \"이어짐\"은 한 문항 안에서 같은 끝맺음이 잇달아 나온 가장 긴 횟수다. "
          "'저는' 시작은 %s 가운데 하나로 시작하는 문장의 비율이다." % ", ".join(FIRST_PERSON), ""]
    L += _table(
        ["묶음", "글", "문장", "길이 평균", "10%", "중앙값", "90%", "이어짐 평균", "이어짐 중앙값", "이어짐 최대", "'저는' 시작"],
        rows_for(DIMS, lambda g: [
            _n(g), g["polish"]["sentences"], _v(g["polish"]["sent_len"]["avg"]), _v(g["polish"]["sent_len"]["p10"]),
            _v(g["polish"]["sent_len"]["p50"]), _v(g["polish"]["sent_len"]["p90"]),
            _v(g["polish"]["ending_run_max"]["avg"]), _v(g["polish"]["ending_run_max"]["p50"]),
            _v(g["polish"]["ending_run_max"]["max"]), _v(g["polish"]["first_person_pct"], "%")]))
    bins = total["polish"]["sent_len_bins_pct"]
    L += ["", "### 3-2. 문장 길이 분포 (전체, %)", ""]
    L += _table(["글자 수"] + list(bins), [["문장 비율"] + [_v(v) for v in bins.values()]])
    L += ["", "### 3-3. 끝맺음 분포", "", "본문 문장의 끝맺음(%).", ""]
    L += _table(["묶음", "글"] + ENDINGS,
                rows_for(DIMS, lambda g: [_n(g)] + [_v(g["polish"]["ending_pct"][e]) for e in ENDINGS]))
    p = total["polish"]
    order = sorted(p["patterns_count"], key=lambda pid: (-p["patterns_count"][pid], pid))
    L += ["", "### 3-4. 문체 패턴 (전체)", "",
          "문체 패턴 사전(방법/사전/문체패턴.json)의 패턴이 답변 1,000자(공백 포함)에 몇 번 나오는지. 걸렸다고 틀린 문장이라는 뜻은 아니다.", ""]
    L += _table(["번호", "이름", "나온 횟수", "1,000자에 몇 번", "나온 문항"],
                [[pid, pat_names.get(pid, ""), p["patterns_count"][pid], _v(p["patterns_per_1000_chars"][pid]),
                  _v(p["patterns_question_pct"][pid], "%")] for pid in order])
    L += ["", "### 3-5. 묶음별 문체 패턴 (1,000자에 몇 번)", ""]

    def pat_row(g):
        r = g["polish"]["patterns_per_1000_chars"]
        top = sorted((pid for pid in r if r[pid]), key=lambda pid: (-r[pid], pid))[:5]
        return [_n(g), _v(round(sum(v for v in r.values() if v), 1)), " · ".join("%s %s %s" % (pid, pat_names.get(pid, ""), r[pid]) for pid in top) or "-"]
    L += _table(["묶음", "글", "모든 패턴 합", "가장 잦은 5개"], rows_for(DIMS, pat_row))

    L += ["", "## 4. 지적", "", "잡코리아의 전문가 지적만 있다. 유형은 낱말 규칙(%s)으로 달았고, 지적 하나가 여러 유형에 들어갈 수 있다. "
          "좋은점에도 같은 유형 이름을 쓴다(무엇을 두고 한 말인지를 뜻한다)." % meta["rules"], "",
          "### 4-1. 지적 유형 순위", "",
          "지적 %d개(좋은점 %d, 아쉬운점 %d)." % (sum(adv["count"].values()), adv["count"]["좋은점"], adv["count"]["아쉬운점"]), ""]
    types = sorted(adv["types"].items(), key=lambda kv: (-sum(kv[1].values()), ADVICE_TYPES.index(kv[0])))
    L += _table(["순위", "지적 유형", "좋은점", "아쉬운점", "합"],
                [[i + 1, t, v["좋은점"], v["아쉬운점"], sum(v.values())] for i, (t, v) in enumerate(types)])
    L += ["", "### 4-2. 평점 분포", "", "전문가 평점이 있는 글 %d건." % sum(adv["grades"].values()), ""]
    L += _table(["평점", "글 수"], [[g, n] for g, n in adv["grades"].items()] or [["-", 0]])
    L += ["", "### 4-3. 전문가 표시", "",
          "표시된 구절 %d개 가운데 %d개는 답변 글에서 자리를 찾지 못했다. 표시가 걸친 문장은 좋은점 %d개, 아쉬운점 %d개다."
          % (adv["marks"], adv["marks_not_found"], adv["marked_sentences"]["좋은점"], adv["marked_sentences"]["아쉬운점"]), ""]
    L += _render_flow(js)
    return "\n".join(L)


SLOT_NAMES = {"first": "첫 문장", "middle": "그 사이", "last": "마지막 문장"}     # 통계.md에 적는 자리 이름
MD_FRAMES = 10        # 통계.md에 싣는 끝맺는 말 순위의 길이(통계.json에는 FRAME_TOP 개까지 있다)


def _render_flow(js: dict) -> list:
    """통계.md의 5장: 문맥(글 안의 자리, 전문가 표시)에 따라 달라지는 것. 전체만 짧게 싣고 묶음별 숫자는 통계.json에 둔다."""
    meta, groups, marks = js["meta"], js["groups"], js["marks"]
    total = groups["전체"]["전체"]
    L = ["", "## 5. 표현과 흐름", "",
         "문맥(글 안의 자리, 전문가 표시)에 따라 달라지는 것을 전체만 짧게 적었다. 묶음별 숫자는 통계.json의 flow · frames · marks에 있다.", "",
         "### 5-1. 답변의 앞에서 뒤로", "",
         "답변의 본문 문장을 차례대로 %d토막으로 나눈 것이다(문장의 한가운데가 놓인 자리로 가른다. 문장이 %d개보다 적은 답변도 같은 식으로 넣는다). "
         "끝맺음과 비율은 그 토막의 문장 가운데 %%, 길이는 글자 수다." % (meta["flow_parts"], meta["flow_parts"]), ""]
    L += _table(["토막", "문장"] + ENDINGS + ["숫자가 든 문장", "잇는 말 시작", "'저는' 시작", "길이 중앙값"],
                [["%d/%d" % (p["part"], len(total["flow"])), p["sentences"]] + [_v(p["ending_pct"][e]) for e in ENDINGS]
                 + [_v(p["number_sentence_pct"]), _v(p["head_pct"]), _v(p["first_person_pct"]), _v(p["sent_len"]["p50"])] for p in total["flow"]])

    frames = total["frames"]
    L += ["", "### 5-2. 자리마다 문장을 끝맺는 말 (전체, 끝 두 어절)", "",
          "문장의 끝 두 어절이다(끝의 문장부호와 닫는 괄호·따옴표는 뗀다). 그 말로 끝난 문장이 있는 글이 %d건 이상인 말만 세고 위에서 %d개를 적었다. "
          "말 뒤의 숫자는 그 자리의 문장 100개에 몇 번, 괄호 안은 그 말을 쓴 글 수다. 문장이 하나뿐인 답변은 첫 문장으로만 센다."
          % (meta["frame_min_records"], MD_FRAMES), ""]

    def frame_cell(slot, i):
        items = frames[slot]["end2"]
        return "%s %s (%d)" % (items[i]["word"], _v(items[i]["per_100_sentences"]), items[i]["records"]) if i < len(items) else "-"
    L += _table(["순위"] + ["%s (문장 %d개)" % (SLOT_NAMES[s], frames[s]["sentences"]) for s in FRAME_SLOTS],
                [[i + 1] + [frame_cell(s, i) for s in FRAME_SLOTS] for i in range(MD_FRAMES)])

    sides = marks["sides"]
    L += ["", "### 5-3. 전문가 표시 대조", "",
          "전문가 표시가 있는 글 %d건(답변 %d개, 본문 문장 %d개) 안에서 본문 문장을 표시로 가른 것이다. 표시는 여러 문장에 걸친 대목에 붙어 있어서 "
          "문장 하나하나에 대한 평가가 아니다. 소제목은 뺐다(4-3의 숫자에는 소제목이 들어 있다)." % (marks["records"], marks["questions"], marks["sentences"]), ""]
    L += _table(["쪽", "글", "문장", "길이 중앙값", "숫자가 든 문장", "잇는 말 시작", "'저는' 시작"] + ENDINGS,
                [[k, s["records"], s["sentences"], _v(s["sent_len"]["p50"]), _v(s["number_sentence_pct"], "%"), _v(s["head_pct"], "%"),
                  _v(s["first_person_pct"], "%")] + [_v(s["ending_pct"][e]) for e in ENDINGS] for k, s in sides.items()])
    L += ["", "토막마다 세 쪽의 문장이 차지하는 비율(%).", ""]
    L += _table(["토막", "문장"] + list(sides),
                [["%d/%d" % (p["part"], len(marks["flow"])), p["sentences"]] + [_v(p["side_pct"][k]) for k in sides] for p in marks["flow"]])
    L += [""]
    return L


# ---------------------------------------------------------------- 실행

def read_records(path):
    """정리본을 한 줄씩 읽는다. 읽지 못한 줄은 None으로 넘긴다."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            yield rec if isinstance(rec, dict) else None


def run(src=SRC, out=OUT, patterns=PATTERNS, limit=None, with_low=False, with_dup=False, quiet=False) -> dict:
    """정리본을 읽어 분석 데이터를 통째로 다시 쓴다. 건수를 담은 meta를 돌려준다."""
    src, out = pathlib.Path(src), pathlib.Path(out)
    pats, pat_names, pat_version = load_patterns(patterns)
    pat_ids = [pid for pid, _ in pats]
    files = sorted(src.glob("*.jsonl"))
    out.mkdir(parents=True, exist_ok=True)
    names = {"q": "문항.jsonl", "s": "문장.jsonl", "a": "지적.jsonl", "md": "통계.md", "js": "통계.json"}
    tmp = {k: out / (v + ".tmp") for k, v in names.items()}
    stats = Stats()
    meta = collections.OrderedDict(
        made_at=stamp.deterministic_made_at(list(files) + [pathlib.Path(patterns)]),
        version=VERSION, rules=RULES, patterns_version=pat_version, small_n=SMALL_N,
        flow_parts=FLOW_PARTS, frame_min_records=FRAME_MIN_RECORDS, frame_top=FRAME_TOP,
        lexicon=LEX.versions(),
        with_low=with_low, with_dup=with_dup, inputs=[],
        records=0, bad_lines=0, questions=0, questions_no_answer=0, sentences=0, advice=0,
        skipped_dup=0, skipped_low=0, skipped_empty=0,
        stat_records=0, stat_questions=0, stat_sentences=0,
    )
    seen = set()       # 이미 본 dup_key
    t0 = time.time()
    done = False
    with open(tmp["q"], "w", encoding="utf-8") as fq, open(tmp["s"], "w", encoding="utf-8") as fs, \
            open(tmp["a"], "w", encoding="utf-8") as fa:
        for path in files:
            n_file = 0
            for rec in read_records(path):
                if rec is None:
                    meta["bad_lines"] += 1
                    continue
                if limit is not None and meta["records"] >= limit:
                    done = True
                    break
                meta["records"] += 1
                n_file += 1
                key = rec.get("dup_key")
                dup = key is not None and key in seen
                if key is not None:
                    seen.add(key)
                low = (rec.get("parse") or {}).get("confidence") == "낮음" if isinstance(rec.get("parse"), dict) else False
                use = (with_dup or not dup) and (with_low or not low)
                answered = 0
                used = []          # 이 글에서 통계에 넣은 문항의 요약(전문가 표시 대조는 글 단위로 본다)
                for idx, q in enumerate(rec.get("questions") or []):
                    if not isinstance(q, dict):
                        continue
                    row, s_rows, a_rows, sm = measure_question(rec, q, idx, pats)
                    fq.write(json.dumps(row, ensure_ascii=False) + "\n")
                    for r in s_rows:
                        fs.write(json.dumps(r, ensure_ascii=False) + "\n")
                    for r in a_rows:
                        fa.write(json.dumps(r, ensure_ascii=False) + "\n")
                        if with_dup or not dup:
                            stats.add_advice(r)     # 지적은 문항 나누기와 상관없으므로 같은 글만 뺀다
                    meta["questions"] += 1
                    meta["sentences"] += len(s_rows)
                    meta["advice"] += len(a_rows)
                    if sm is None:
                        meta["questions_no_answer"] += 1
                        continue
                    answered += 1
                    if use:
                        stats.add_question(rec, sm)
                        used.append(sm)
                        meta["stat_questions"] += 1
                        meta["stat_sentences"] += sm["row"]["sentences"]
                if used:
                    stats.add_marked_record(used)
                grade = _num(rec["review"].get("grade")) if isinstance(rec.get("review"), dict) else None
                if grade is not None and (with_dup or not dup):
                    stats.grades[grade] += 1
                if dup and not with_dup:
                    meta["skipped_dup"] += 1
                elif not answered:
                    meta["skipped_empty"] += 1
                elif low and not with_low:
                    meta["skipped_low"] += 1
                else:
                    meta["stat_records"] += 1
                if not quiet and meta["records"] % 5000 == 0:
                    print("  %d건 (문장 %d개, %.0f초)" % (meta["records"], meta["sentences"], time.time() - t0), flush=True)
            meta["inputs"].append({"file": path.name, "records": n_file})
            if done:
                break
    js = {"meta": dict(meta)}
    js.update(stats.to_json(pat_ids))
    js["pattern_names"] = pat_names
    with open(tmp["js"], "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(tmp["md"], "w", encoding="utf-8") as f:
        f.write(render_md(js, pat_names))
    for k in names:                      # 다 쓴 뒤에 한꺼번에 바꿔 놓는다(중간에 멈춰도 앞의 결과가 남는다)
        os.replace(tmp[k], out / names[k])
    meta["seconds"] = round(time.time() - t0, 1)
    return dict(meta)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="모범 자소서 계측기: 정리본을 재서 분석/ 아래 데이터를 다시 쓴다")
    ap.add_argument("--src", default=str(SRC), help="정리본(*.jsonl)이 있는 폴더. 기본은 모범/정리")
    ap.add_argument("--out", default=str(OUT), help="결과를 쓸 폴더. 기본은 분석")
    ap.add_argument("--patterns", default=str(PATTERNS), help="문체 패턴 사전. 기본은 방법/사전/문체패턴.json")
    ap.add_argument("--max", type=int, default=None, help="앞에서부터 이 건수만 잰다(시험 삼아)")
    ap.add_argument("--with-low", action="store_true", help="나누기가 불확실한 글(parse.confidence 낮음)도 통계에 넣는다")
    ap.add_argument("--with-dup", action="store_true", help="같은 글(dup_key가 같은 글)도 통계에 넣는다")
    ap.add_argument("--quiet", action="store_true", help="진행 상황을 찍지 않는다")
    args = ap.parse_args(argv)
    src = pathlib.Path(args.src)
    if not sorted(src.glob("*.jsonl")):
        print("정리본이 없습니다: %s/*.jsonl (정리기 tools/analyze/normalize.py를 먼저 돌립니다)" % src)
        return 1
    meta = run(src, args.out, args.patterns, limit=args.max, with_low=args.with_low, with_dup=args.with_dup, quiet=args.quiet)
    if not args.quiet:
        print("읽음: 글 %d건(읽지 못한 줄 %d), 문항 %d개(답변 없음 %d), 문장 %d개, 지적 %d개"
              % (meta["records"], meta["bad_lines"], meta["questions"], meta["questions_no_answer"], meta["sentences"], meta["advice"]))
        print("통계: 글 %d건, 문항 %d개, 문장 %d개 (뺀 것: 같은 글 %d, 나누기 불확실 %d, 답변 없음 %d)"
              % (meta["stat_records"], meta["stat_questions"], meta["stat_sentences"],
                 meta["skipped_dup"], meta["skipped_low"], meta["skipped_empty"]))
        print("씀: %s (%.1f초)" % (args.out, meta["seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

