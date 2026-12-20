#!/usr/bin/env python3
"""카드 도구: 합격 글 분석의 발견을 패턴 카드로 옮기고, 문맥으로 꺼낸다.

패턴 카드는 발견 하나를 정해진 칸(번호와 판, 말의 단위, 문맥, 발견, 근거 숫자, 전문가 신호, 쓸 때의 안내,
근거의 세기, 한계)에 담은 것이다(자소서_약속.md 8-0). 카드의 칸은 방법/분석_양식.md 5-6에 있고,
무엇을 어떤 문장의 카드로 만드는가(조리법), 문턱, 한계의 문장은 방법/양식/패턴카드.json 한 곳에 있다.
이 도구는 조리법대로 분석/통계.json 과 분석/낱말.json 의 숫자를 읽어 카드로 옮길 뿐이고, 글을 읽지 않는다.

  build    분석/패턴카드.jsonl 을 다시 만든다(한 줄에 카드 한 장). python3 tools/jaso.py build 가 낱말 다음에 부른다
  find     문맥으로 카드를 꺼낸다. 예: 문제해결 문항의 첫 문장에 대한 카드
  slots    조립 틀의 칸마다 글 쓰는 프로그램이 보여 줄 카드를 본다(조리법 파일의 slot_guides 규칙대로)
  count    카드가 말의 단위, 자리, 근거의 세기마다 몇 장인지 본다

사용법 (작업 폴더에서):
  python3 tools/analyze/cards.py build
  python3 tools/analyze/cards.py find --type 문제해결 --place "첫 문장"
  python3 tools/analyze/cards.py find --scope "제조 AI 직무" --apart
  python3 tools/analyze/cards.py find --unit "표현 틀" --json
  python3 tools/analyze/cards.py slots --type 문제해결 --roles H,K1,S,A,R,L,K2
  python3 tools/analyze/cards.py count

지키는 것:
  - 숫자는 통계에 있는 값을 옮기거나 그 값끼리 견줄 뿐이다. 글을 다시 세지 않는다.
  - 카드에 싣는 낱말, 어구, 끝맺는 말은 여러 글에 공통인 것뿐이다(조리법의 min_records 건 이상의 글에 나온 것).
    합격 글의 문장은 싣지 않는다.
  - 문장과 문턱을 코드에 적지 않는다. 조리법 파일을 고치고 판을 올린다.
  - 카드의 문장은 문서 말투(~다)로 만들고 참고서에 그대로 쓴다. 글 쓰는 프로그램에 보일 때만(guide_for) 끝맺음을
    화면의 말투(해요체)로 바꾼다. 바꾸는 표도 조리법 파일(screen_tone)에 있다.
  - 같은 통계와 같은 조리법이면 늘 같은 카드가 나온다(카드에 만든 시각을 적지 않고, 재료를 만든 때와 조리법의 판을 적는다).
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import collections
import json
import pathlib
import re
import string
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FORM = "방법/양식/패턴카드.json"
STATS = "분석/통계.json"
WORDS = "분석/낱말.json"
OUT = "분석/패턴카드.jsonl"
KEYS = ["id", "recipe", "name", "unit", "type", "scope", "place", "slot", "finding", "numbers", "expert", "guide", "strength", "limits", "apart", "made"]

# 계측기(tools/analyze/measure.py)와 낱말 계측기(words.py)가 통계에 쓰는 묶음 이름. 달라지면 시험이 알린다
ALL = "전체"
SET_MODEL, SET_NEAR, SET_TYPES = "모범 집합", "모범 집합의 가까움", "문항 유형"
NONE_LABEL = "(값 없음)"
GOOD, BAD = "좋은점", "아쉬운점"
SET_MARKS = "전문가 표시"            # 낱말 통계의 sizes 에서 전문가 표시 쪽의 크기를 적은 갈래
KINDS = ("all", "model", "near", "types")     # 묶음의 갈래(조리법의 scopes, only_for, not_for 가 쓰는 이름)
LABELS = {"all": "%s", "model": "%s", "near": "가까움:%s", "types": "유형:%s"}      # 카드 번호에 넣는 묶음의 이름
DIGIT_FINAL = {"0": 21, "1": 8, "3": 16, "6": 1, "7": 8, "8": 8}      # 숫자를 읽었을 때의 받침(영, 일, 삼, 육, 칠, 팔). 8 은 ㄹ
WHERES = ("title", "first", "last", "middle")      # 조립 틀에서 칸이 놓인 자리(조리법 파일의 slot_guides.wheres 가 쓰는 이름)


class CardError(Exception):
    """쓰는 쪽이 고칠 수 있는 잘못(조리법의 모양, 없는 통계). 까닭을 알리고 종료 코드 1로 끝난다."""


# ---------------------------------------------------------------- 작은 도구

def josa(word, pair) -> str:
    """낱말 끝 글자의 받침에 맞는 조사만 돌려준다. pair 는 "이/가", "으로/로", "이다/다" 같은 짝이다.

    끝에 붙은 따옴표, 괄호, 표시는 건너뛰고 본다. 숫자로 끝나면 읽었을 때의 받침을 따른다. 그 밖(영어, %)은 받침이 없는 쪽이다.
    """
    with_final, without = pair.split("/")
    final = 0
    for ch in reversed(str(word)):
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            final = code % 28
            break
        if ch.isdigit():
            final = DIGIT_FINAL.get(ch, 0)
            break
        if ch.isalnum() or ch == "%":
            break
    if with_final == "으로" and final == 8:       # ㄹ 받침 뒤에는 '로'
        final = 0
    return with_final if final else without


# 문장의 끝에 놓인 '~다': 뒤에 (괄호)가 붙을 수 있고, 그 뒤가 마침표나 글의 끝이다. 문장 가운데의 '~다고', 괄호 안의 말은 잡지 않는다.
TAIL_RE = re.compile(r"[^\s()]*다(?=(?:\([^()]*\))?(?:[.!?](?:\s|$)|$))")
UNIT_TAIL_RE = re.compile(r"[0-9][가-힣]다$")       # 77자다, 4개다, 0.6배다
OPEN_BEFORE = "0123456789%)'’”\"~＊*"                # 이 글자 바로 뒤의 '다'는 받침 없는 말 뒤의 '다'다('함께'다, 0.6배)다, 8.9%다)
SSANG_FINAL = 20                                   # 한글 글자의 받침 차례에서 ㅆ


def say(text, tone, unknown=None) -> str:
    """문장의 끝맺음(~다)만 화면의 말투(해요체)로 바꾼다. tone 은 조리법 파일의 screen_tone 이고, 없으면 그대로 돌려준다.

    바꾸는 차례: 표(endings, 긴 것부터) → ㅆ 받침 뒤의 '다'는 '어요' → '이다'는 '이에요' → 숫자와 한 글자 단위 뒤나
    따옴표 · 괄호 · % 바로 뒤의 '다'는 '예요'. 어디에도 들지 않는 끝맺음은 바꾸지 않고 unknown 목록에 담는다(검사가 알린다).
    """
    if not isinstance(text, str) or not isinstance(tone, dict):
        return text
    endings = sorted((e for e in tone.get("endings") or [] if isinstance(e, list) and len(e) == 2), key=lambda e: -len(e[0]))

    def swap(m):
        w = m.group(0)
        for old, new in endings:
            if w.endswith(old):
                return w[:-len(old)] + new
        stem = w[:-1]
        code = ord(stem[-1]) - 0xAC00 if stem else -1
        if 0 <= code < 11172 and code % 28 == SSANG_FINAL:
            return stem + "어요"
        if w.endswith("이다"):
            return w[:-2] + "이에요"
        before = stem[-1] if stem else (text[m.start() - 1] if m.start() else "")
        if UNIT_TAIL_RE.search(w) or (before and before in OPEN_BEFORE):
            return stem + "예요"
        if unknown is not None:
            unknown.append(w)
        return w
    return TAIL_RE.sub(swap, text)


def tone_problems(form, cards) -> list:
    """화면의 말투 표(screen_tone)로 바꾸지 못하는 끝맺음을 찾는다. 카드와 조리법의 글 가운데 화면에 나올 수 있는 것을 모두 대 본다."""
    tone = form.get("screen_tone")
    if not isinstance(tone, dict):
        return []
    texts = [s.get("meaning") for s in form.get("strengths") or [] if isinstance(s, dict)]
    texts += list((form.get("limits") or {}).values()) + [r.get("why") for r in form.get("recipes") or [] if isinstance(r, dict)]
    for c in cards or []:
        if isinstance(c, dict):
            texts += [c.get("finding"), c.get("guide")] + list(c.get("limits") or [])
            if isinstance(c.get("expert"), dict):
                texts.append(c["expert"].get("text"))
    unknown = []
    for t in texts:
        say(t, tone, unknown)
    return sorted(set(unknown))


class Filler(string.Formatter):
    """문장 틀을 채운다. {이름} 은 값, {이름:으로/로} 는 값과 받침에 맞는 조사, {이름:으로/로|} 는 조사만."""

    def format_field(self, value, spec):
        if "/" in spec:
            only = spec.endswith("|")
            j = josa(value, spec.rstrip("|"))
            return j if only else str(value) + j
        return super().format_field(value, spec)


FILL = Filler()


def fill(template, values, where="") -> str:
    try:
        return FILL.vformat(template, (), values)
    except (KeyError, IndexError, ValueError) as e:
        raise CardError("조리법 %s 의 문장을 채우지 못했다(%s): %s" % (where, e, template))


def show(v) -> str:
    """숫자를 문장에 넣는 모양으로. 정수는 천 단위 쉼표, 소수는 늘 첫째 자리까지(8.0)."""
    if v is None:
        return "-"
    if isinstance(v, bool) or isinstance(v, str):
        return str(v)
    if isinstance(v, int):
        return "{:,}".format(v)
    return "%.1f" % v


def quoted(text) -> str:
    """말을 작은따옴표로 싼다. 말 안에 이미 따옴표가 있으면 그대로 둔다."""
    return str(text) if "'" in str(text) else "'%s'" % text


def dig(node, path):
    """a.b.c 처럼 적은 자리의 값. 없으면 None."""
    for k in (path or "").split("."):
        node = node.get(k) if isinstance(node, dict) else None
    return node


def read_json(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except OSError:
        return None
    except ValueError:
        raise CardError("JSON 이 아니다: %s" % path)


# ---------------------------------------------------------------- 조리법

def form_problems(form, units=None) -> list:
    """조리법 파일의 모양을 본다. [(어디, 무엇)]"""
    bad = []
    if not isinstance(form, dict):
        return [("", "{…} 모양이 아니다")]
    for k in ("version", "units", "strengths", "places", "scopes", "thresholds", "limits", "texts", "limits_shared", "slot_guides", "recipes"):
        if not form.get(k):
            bad.append((k, "칸이 없거나 비어 있다"))
    if bad:
        return bad
    strengths = [s.get("name") for s in form["strengths"] if isinstance(s, dict)]
    places = [p.get("key") for p in form["places"] if isinstance(p, dict)]
    seen = set()
    for n, r in enumerate(form["recipes"], 1):
        where = "recipes[%d] %s" % (n, r.get("id") if isinstance(r, dict) else "")
        if not isinstance(r, dict):
            bad.append((where, "{…} 모양이 아니다"))
            continue
        for k in ("id", "name", "unit", "place", "kind", "finding", "guide", "strength", "limits"):
            if not r.get(k):
                bad.append((where, "%s 칸이 없다" % k))
        if r.get("id") in seen:
            bad.append((where, "번호가 겹친다"))
        seen.add(r.get("id"))
        if r.get("unit") not in form["units"]:
            bad.append((where, "말의 단위가 units 에 없다: %s" % r.get("unit")))
        if r.get("strength") not in strengths:
            bad.append((where, "근거의 세기가 strengths 에 없다: %s" % r.get("strength")))
        if r.get("strength") == "권장" and not str(r.get("why") or "").strip():
            bad.append((where, "'권장' 세기에는 까닭(why)을 적어야 한다"))
        if r.get("place") not in places:
            bad.append((where, "자리가 places 에 없다: %s" % r.get("place")))
        if r.get("kind") not in READERS:
            bad.append((where, "모르는 갈래(kind): %s" % r.get("kind")))
        for k in r.get("limits") or []:
            if k not in form["limits"]:
                bad.append((where, "limits 에 없는 한계: %s" % k))
        for k in (r.get("only_for") or []) + (r.get("not_for") or []):
            if k not in KINDS:
                bad.append((where, "모르는 묶음 갈래: %s" % k))
    shared = form["limits_shared"].get("keys") if isinstance(form["limits_shared"], dict) else None
    if not isinstance(shared, list) or not shared:
        bad.append(("limits_shared", "keys 목록이 없다"))
    else:
        bad += [("limits_shared", "limits 에 없는 한계: %s" % k) for k in shared if k not in form["limits"]]
    tone = form.get("screen_tone")
    if tone is not None:
        rows = tone.get("endings") if isinstance(tone, dict) else None
        if not isinstance(rows, list) or any(not (isinstance(e, list) and len(e) == 2 and all(isinstance(v, str) and v for v in e)) for e in rows):
            bad.append(("screen_tone", "endings 는 [옛 끝맺음, 새 끝맺음] 의 목록이어야 한다"))
        elif any(not e[0].endswith("다") for e in rows):
            bad.append(("screen_tone", "옛 끝맺음은 '다'로 끝나야 한다"))
        elif len(set(e[0] for e in rows)) != len(rows):
            bad.append(("screen_tone", "같은 끝맺음이 두 번 있다"))
    return bad + guide_problems(form["slot_guides"], seen)


def guide_problems(G, recipes) -> list:
    """조리법 파일의 slot_guides(글 쓰는 프로그램에서 칸마다 보여 줄 카드를 고르는 규칙)의 모양을 본다. recipes 는 있는 조리법 번호다."""
    bad = []
    if not isinstance(G, dict):
        return [("slot_guides", "{…} 모양이 아니다")]
    if isinstance(G.get("shown"), bool) or not isinstance(G.get("shown"), int) or G["shown"] < 1:
        bad.append(("slot_guides", "shown 은 1 이상의 정수여야 한다"))
    if not isinstance(G.get("title_role"), str) or not G["title_role"]:
        bad.append(("slot_guides", "title_role(소제목 칸의 role)이 없다"))
    rules = [w for w in G.get("wheres") or [] if isinstance(w, dict)] if isinstance(G.get("wheres"), list) else []
    keys = [w.get("key") for w in rules]
    if sorted(str(k) for k in keys) != sorted(WHERES):
        bad.append(("slot_guides", "wheres 에는 %s 가 하나씩 있어야 한다" % " · ".join(WHERES)))
    for w in rules:
        where = "slot_guides.wheres %s" % w.get("key")
        if not isinstance(w.get("basis"), str) or not w["basis"].strip():
            bad.append((where, "basis(무엇으로 센 값인지 적는 말)가 없다"))
        by_role = w.get("by_role") or {}
        if not isinstance(by_role, dict):
            bad.append((where, "by_role 은 {role: [조리법 번호]} 모양이어야 한다"))
            by_role = {}
        for name, ids in [("recipes", w.get("recipes"))] + [("by_role %s" % k, v) for k, v in by_role.items()]:
            if not isinstance(ids, list) or not ids:
                bad.append((where, "%s 가 비어 있다" % name))
                continue
            bad += [(where, "%s 에 없는 조리법 번호: %s" % (name, i)) for i in ids if i not in recipes]
            if len(set(map(str, ids))) != len(ids):
                bad.append((where, "%s 에 같은 조리법이 두 번 있다" % name))
    return bad


def load_form(root=ROOT) -> dict:
    form = read_json(pathlib.Path(root) / FORM)
    if form is None:
        raise CardError("조리법 파일이 없다: %s" % FORM)
    bad = form_problems(form)
    if bad:
        raise CardError("조리법 파일(%s)에 틀린 곳이 있다: %s" % (FORM, "; ".join("%s %s" % b for b in bad[:5])))
    return form


# ---------------------------------------------------------------- 묶음

Context = collections.namedtuple("Context", "kind label type scope g base is_base words_set")


def contexts(stats, form) -> list:
    """카드를 만드는 묶음을 차례대로: 전체 → 모범 집합 → 가까운 순서 → 문항 유형."""
    groups = stats.get("groups") or {}
    base = (groups.get(ALL) or {}).get(ALL)
    if not isinstance(base, dict):
        raise CardError("분석 통계에 전체 묶음이 없다. python3 tools/jaso.py build 를 먼저 돌린다")
    on = form["scopes"]
    out = []
    if on.get("all"):
        out.append(Context("all", ALL, None, ALL, base, base, True, None))
    model = (groups.get(SET_MODEL) or {}).get(SET_MODEL)
    if on.get("model") and isinstance(model, dict):
        out.append(Context("model", SET_MODEL, None, SET_MODEL, model, base, False, SET_MODEL))
    if on.get("near"):
        for name, g in (groups.get(SET_NEAR) or {}).items():
            if name != NONE_LABEL and isinstance(g, dict):
                out.append(Context("near", name, None, name, g, base, False, SET_NEAR))
    if on.get("types"):
        skip = set(on.get("skip_types") or []) | {NONE_LABEL}
        for name, g in (groups.get(SET_TYPES) or {}).items():
            if name not in skip and isinstance(g, dict):
                out.append(Context("types", name, name, ALL, g, base, False, SET_TYPES))
    return out


# ---------------------------------------------------------------- 견주기

def compare(spec, a, b, name=None):
    """묶음의 값 a 를 전체의 값 b 와 견준다. 문턱을 넘으면 (문턱의 몇 배인가, 문장에 넣을 값들), 아니면 (None, None)."""
    if not spec or a is None or b is None:
        return None, None
    by, limit = spec["by"], float(spec["limit"])
    if by == "pct":
        if not b:
            return None, None
        size = round(100.0 * (a - b) / b, 1)
        shown = {"rel": show(int(round(abs(size))))}
    else:
        size = round(a - b, 1)
        shown = {"diff": show(int(abs(size))) if abs(size) == int(abs(size)) else show(abs(size)), "gap": "%.1f" % abs(size)}
    if abs(size) < limit:
        return None, None
    shown.update(dir=spec["more"] if size > 0 else spec["less"], base=show(b), base_p50=show(b), base_pct=show(b), name=name or "")
    return round(abs(size) / limit, 2), shown


# ---------------------------------------------------------------- 전문가 신호

def expert_measure(stats, spec, form):
    """재는 값 하나를 전문가가 좋다고 한 대목과 아쉽다고 한 대목에서 견준다. 통계에 없으면 None."""
    sides = dig(stats, "marks.sides") or {}
    good, bad = dig(sides.get(GOOD), spec["path"]), dig(sides.get(BAD), spec["path"])
    if good is None or bad is None:
        return None
    T, X = form["thresholds"], form["texts"]
    limit = T["expert_gap_len"] if spec["by"] == "len" else T["expert_gap_pp"]
    gap = round(good - bad, 1)
    lean = GOOD if gap >= limit else BAD if gap <= -limit else None
    values = {"what": spec["what"], "good": show(good), "bad": show(bad), "measure": spec["measure"], "gap": show(abs(gap)),
              "gap_measure": "%p" if spec["by"] == "pp" else spec["measure"], "dir": spec["more"],
              "side": X["good"] if lean == GOOD else X["bad"]}
    return collections.OrderedDict(good=good, bad=bad, lean=lean, text=fill(X["expert_lean"] if lean else X["expert_even"], values, "texts"))


def lean_of(good_rate, bad_rate, form, count=None):
    """낱말이나 어구가 어느 대목에 더 잦은가: 좋은점, 아쉬운점, 비슷하면 "", 따질 수 없으면 None."""
    T = form["thresholds"]
    if good_rate is None or bad_rate is None or (count is not None and count < T["lean_min_count"]):
        return None
    if not good_rate and not bad_rate:
        return None
    if bad_rate == 0 or (good_rate / bad_rate if bad_rate else 0) >= T["lean_ratio"]:
        return GOOD
    if good_rate == 0 or bad_rate / good_rate >= T["lean_ratio"]:
        return BAD
    return ""


def expert_words(items, form):
    """낱말·어구 목록의 전문가 신호. items 는 [(보이는 말, 어느 대목에 잦은가)]. 따질 수 있는 말이 하나도 없으면 None."""
    known = [(w, lean) for w, lean in items if lean is not None]
    if not known:
        return None
    X = form["texts"]
    good = ["'%s'" % w for w, lean in known if lean == GOOD]
    bad = ["'%s'" % w for w, lean in known if lean == BAD]
    even = [w for w, lean in known if lean == ""]
    parts = []
    if good:
        parts.append(fill(X["lean_good"], {"words": ", ".join(good)}, "texts"))
    if bad:
        parts.append(fill(X["lean_bad"], {"words": ", ".join(bad)}, "texts"))
    if not parts:
        parts.append(X["lean_all_even"])
    elif even:
        parts.append(X["lean_even"])
    return collections.OrderedDict(good=[w for w, lean in known if lean == GOOD], bad=[w for w, lean in known if lean == BAD],
                                   even=even, text=" ".join(parts))


# ---------------------------------------------------------------- 통계를 읽는 법(조리법의 kind 마다)

Env = collections.namedtuple("Env", "stats words form T")


def top_items(items, n, min_records) -> list:
    """목록에서 앞의 n 개. 글 수(records)가 적힌 항목은 min_records 건 이상의 글에 나온 것만 받는다."""
    kept = [it for it in items or [] if isinstance(it, dict) and (it.get("records") is None or it["records"] >= min_records)]
    return kept[:n]


def chars_k(g) -> float:
    """묶음의 답변 글자 수를 모두 더한 것(천 자). 통계의 평균 글자 수와 답변 수에서 되짚는다."""
    avg = dig(g, "writing.chars.avg")
    return (avg or 0) * ((g or {}).get("questions") or 0) / 1000.0


def pattern_gaps(g, base, T, shown=None) -> tuple:
    """되풀이 표현 가운데 이 묶음이 견주는 묶음보다 눈에 띄게 많이 쓴 것과 적게 쓴 것.

    ([많이 쓴 것], [적게 쓴 것])이고 줄마다 (패턴 번호, 견주는 묶음의 몇 배인가)다. 몇 배인가는 나온 횟수와 글자 수로 따진다
    (통계의 '1,000자에 몇 번'은 소수 둘째 자리까지라 드문 표현에서는 어긋난다). 참고서 도구도 이 함수를 쓴다.
    """
    k, bk = chars_k(g), chars_k(base)
    cnt, bcnt = dig(g, "polish.patterns_count") or {}, dig(base, "polish.patterns_count") or {}
    more, less = [], []
    if not k or not bk:
        return more, less
    for pid, bc in bcnt.items():
        c = cnt.get(pid) or 0
        if not bc:
            continue
        ratio = round((c / k) / (bc / bk), 4)       # 문턱에 꼭 맞는 값이 소수 계산 때문에 어긋나지 않게
        if ratio >= T["pattern_more"] and c > T["pattern_min_count"]:
            more.append((pid, ratio))
        elif ratio <= T["pattern_less"] and bc / bk * k > T["pattern_min_count"]:
            less.append((pid, ratio))
    more.sort(key=lambda r: (-r[1], r[0]))
    less.sort(key=lambda r: (r[1], r[0]))
    shown = shown or T["pattern_shown"]
    return more[:shown], less[:shown]


def extra_top_of(cx, x, env, values, numbers, pct):
    counts = dig(cx.g, x["path"])
    total = sum(v for v in counts.values() if v) if isinstance(counts, dict) else 0
    if not total:
        return False
    name, n = max(counts.items(), key=lambda kv: kv[1] or 0)
    values[x["as"]], values[x["as"] + "_pct"] = name, show(round(100.0 * n / total, 1))
    numbers[x["as"]] = collections.OrderedDict((k, v) for k, v in counts.items())
    return True


def extra_per_answer(cx, x, env, values, numbers, pct):
    sentences = dig(cx.g, "writing.sentences_per_question.p50")
    if not sentences:
        return False
    per = pct / 100.0 * sentences
    values["sentences"], values["about"] = show(sentences), "0~1" if per < 0.5 else show(int(round(per)))
    numbers["sentences_p50"], numbers["per_answer"] = sentences, round(per, 1)
    return True


def extra_rank(cx, x, env, values, numbers, pct):
    items = top_items(dig(cx.g, x["path"]), x["n"], env.T["min_records"])
    if not items:
        return False
    values[x["as"] + "_list"] = ", ".join("'%s'(%s)" % (it["word"], show(it.get(x["rate"]))) for it in items)
    numbers["top"] = [collections.OrderedDict(word=it["word"], rate=it.get(x["rate"])) for it in items]
    return True


def extra_one_in(cx, x, env, values, numbers, pct):
    if not pct or pct <= 0:
        return False
    values["one_in"] = show(int(round(100.0 / pct)))
    return True


EXTRAS = {"top_of": extra_top_of, "per_answer": extra_per_answer, "rank": extra_rank, "one_in": extra_one_in}


def read_dist(cx, r, env):
    d = dig(cx.g, r["path"])
    if not isinstance(d, dict) or d.get("p50") is None or not d.get("n"):
        return None
    numbers = collections.OrderedDict((k, d.get(k)) for k in ("n", "p25", "p50", "p75", "p90"))
    values = {k: show(v) for k, v in numbers.items()}
    apart, shown = None, None
    if not cx.is_base:
        b = (dig(cx.base, r["path"]) or {}).get("p50")
        if b is not None:
            numbers["base_p50"] = b
        apart, shown = compare(r.get("compare"), d.get("p50"), b)
    return dict(values=values, numbers=numbers, apart=apart, shown=shown)


def read_share(cx, r, env):
    pct = dig(cx.g, r["path"])
    if not isinstance(pct, (int, float)) or isinstance(pct, bool):
        return None
    numbers = collections.OrderedDict(pct=pct)
    values = {"pct": show(pct)}
    apart, shown = None, None
    if not cx.is_base:
        b = dig(cx.base, r["path"])
        if isinstance(b, (int, float)):
            numbers["base_pct"] = b
            apart, shown = compare(r.get("compare"), pct, b)
    for x in r.get("extras") or []:
        if EXTRAS[x["kind"]](cx, x, env, values, numbers, pct) is False:
            return None
    return dict(values=values, numbers=numbers, apart=apart, shown=shown)


def read_shares(cx, r, env):
    d = dig(cx.g, r["path"])
    if not isinstance(d, dict):
        return None
    ranked = sorted(((v, -i, k) for i, (k, v) in enumerate(d.items()) if v is not None), reverse=True)
    if len(ranked) < 2:
        return None
    values = {"top1": ranked[0][2], "pct1": show(ranked[0][0]), "top2": ranked[1][2], "pct2": show(ranked[1][0])}
    numbers = collections.OrderedDict(shares=collections.OrderedDict((k, v) for k, v in d.items()))
    found = []
    if not cx.is_base:
        b = dig(cx.base, r["path"])
        if isinstance(b, dict):
            numbers["base_shares"] = collections.OrderedDict((k, b.get(k)) for k in d)
            for k, v in d.items():
                apart, shown = compare(r.get("compare"), v, b.get(k), name=k)
                if apart is not None:      # 문장에 이미 나온 값(첫째, 둘째)이 아니면 이 묶음의 값을 덧붙인다
                    told = k in (values["top1"], values["top2"])
                    shown["mine_note"] = "" if told else fill(env.form["texts"]["mine_note"], {"mine": show(v)}, "texts")
                    found.append((apart, shown))
    found.sort(key=lambda t: -t[0])
    found = found[:env.T["shares_shown"]]
    return dict(values=values, numbers=numbers, apart=found[0][0] if found else None, shown=[s for _, s in found] or None)


def read_rank(cx, r, env):
    rate = r.get("rate", "per_100_sentences")
    items = top_items(dig(cx.g, r["path"]), r["n"], env.T["min_records"])
    if len(items) < 2:                  # 하나뿐이면 차례를 말할 수 없다
        return None
    values = {"w_list": ", ".join("'%s'(%s)" % (it["word"], show(it.get(rate))) for it in items)}
    numbers = collections.OrderedDict(top=[collections.OrderedDict(word=it["word"], rate=it.get(rate), records=it.get("records")) for it in items])
    expert = None
    if r.get("side"):                   # 전문가 표시가 걸친 문장의 끝맺는 말(자리를 가르지 않은 값)과 견준다
        sides = dig(env.stats, "marks.sides") or {}
        rates = [{x.get("word"): x.get(rate) for x in (sides.get(k) or {}).get(r["side"]) or [] if isinstance(x, dict)} for k in (GOOD, BAD)]
        expert = expert_words([(it["word"], lean_of(rates[0].get(it["word"]), rates[1].get(it["word"]), env.form)) for it in items], env.form)
    return dict(values=values, numbers=numbers, expert=expert)


def read_flow(cx, r, env):
    parts = [p for p in cx.g.get("flow") or [] if isinstance(p, dict)]
    vals = [dig(p, r["path"]) for p in parts]
    if len(vals) < 2 or any(not isinstance(v, (int, float)) for v in vals):
        return None
    hi, lo = max(vals), min(vals)
    if hi - lo < env.T["flow_swing_pp"]:
        return None
    X = env.form["texts"]

    def name(i):
        return X["parts"][i] if len(vals) == len(X["parts"]) else fill(X["part_n"], {"n": i + 1}, "texts")
    values = {"max_part": name(vals.index(hi)), "max": show(hi), "min_part": name(vals.index(lo)), "min": show(lo)}
    return dict(values=values, numbers=collections.OrderedDict(parts=vals))


def read_patterns(cx, r, env):
    rates = dig(cx.g, r["path"])
    if not isinstance(rates, dict):
        return None
    names = env.stats.get("pattern_names") or {}
    top = sorted(((v, k) for k, v in rates.items() if v), key=lambda t: (-t[0], t[1]))[:r["n"]]
    if not top:
        return None
    seen = dig(cx.g, "polish.patterns_question_pct") or {}
    values = {"p_list": ", ".join("%s(%s)" % (quoted(names.get(k, k)), show(v)) for v, k in top)}
    numbers = collections.OrderedDict(top=[collections.OrderedDict(name=names.get(k, k), per_1000_chars=v, answers_pct=seen.get(k)) for v, k in top])
    return dict(values=values, numbers=numbers)


def read_pattern_gaps(cx, r, env):
    if cx.is_base:
        return None
    more, less = pattern_gaps(cx.g, cx.base, env.T)
    if not more and not less:
        return None
    names = env.stats.get("pattern_names") or {}

    def listed(rows):
        return ", ".join("%s(%s배)" % (quoted(names.get(pid, pid)), show(round(ratio, 1))) for pid, ratio in rows)
    values = {"more": listed(more), "less": listed(less)}
    numbers = collections.OrderedDict(more=[collections.OrderedDict(name=names.get(p, p), times=round(x, 2)) for p, x in more],
                                      less=[collections.OrderedDict(name=names.get(p, p), times=round(x, 2)) for p, x in less])
    return dict(values=values, numbers=numbers, case="both" if more and less else "more" if more else "less")


def words_node(cx, r, env):
    """낱말 통계에서 이 묶음, 이 조리법이 읽을 자리. 없으면 None."""
    W = env.words
    if not isinstance(W, dict):
        return None
    source = r["source"]
    if source == "keywords":
        node = dig(W, "keywords") or {}
        return (node.get(cx.words_set) or {}).get(cx.label) if cx.words_set else None
    if source == "positions":
        node = dig(W, "positions") or {}
        got = node.get(ALL) if cx.kind == "all" else (node.get(SET_TYPES) or {}).get(cx.label) if cx.kind == "types" else None
        return (got or {}).get(r["slot"])
    if source == "phrases":
        node = dig(W, "phrases") or {}
        return node.get(ALL) if cx.kind == "all" else (node.get(SET_TYPES) or {}).get(cx.label) if cx.kind == "types" else None
    return None


def read_words(cx, r, env):
    node = words_node(cx, r, env)
    if not isinstance(node, dict):
        return None
    key = r.get("text_key", "word")
    items = [it for it in top_items(node.get(r["part"]), r["n"], env.T["min_records"]) if it.get(key)]
    if not items:
        return None
    by_records = r.get("shown") != "times"
    if by_records:                      # 글의 수를 보여 주는 카드는 글의 수가 많은 차례로 적는다
        items.sort(key=lambda it: -(it.get("records") or 0))
    X = env.form["texts"]
    sizes = dig(env.words, "sizes." + SET_MARKS) or {}
    totals = [(sizes.get(k) or {}).get("sentences") for k in (GOOD, BAD)]

    def text(it):
        return "%s%s" % (quoted(it[key]) if key != "word" else it[key], X["echo"] if it.get("in_question") else "")

    def tail(it):
        return "%s건" % show(it.get("records")) if by_records else "%s배" % show(it.get("times"))

    def lean(it):
        g, b = it.get("good_count"), it.get("bad_count")
        if g is None or b is None or not totals[0] or not totals[1]:
            return None
        return lean_of(g / float(totals[0]), b / float(totals[1]), env.form, count=g + b)
    values = {"w_list": ", ".join("%s(%s)" % (text(it), tail(it)) for it in items)}
    numbers = collections.OrderedDict(top=[collections.OrderedDict(
        word=it[key], echo=bool(it.get("in_question")), count=it.get("count"), records=it.get("records"), times=it.get("times"),
        good=it.get("good_count"), bad=it.get("bad_count")) for it in items])
    return dict(values=values, numbers=numbers, expert=expert_words([(it[key], lean(it)) for it in items], env.form),
                small=bool(node.get("small")), echo=any(it.get("in_question") for it in items))


def read_pairs(cx, r, env):
    rows = top_items(dig(env.words, "pairs.top." + r["relation"]) if isinstance(env.words, dict) else None, r["n"], env.T["min_records"])
    rows = [it for it in rows if it.get("noun") and it.get("word")]
    if not rows:
        return None
    rows.sort(key=lambda it: -(it.get("records") or 0))
    values = {"w_list": ", ".join("'%s%s %s'(%s건)" % (it["noun"], josa(it["noun"], "을/를"), it["word"], show(it.get("records"))) for it in rows)}
    numbers = collections.OrderedDict(top=[collections.OrderedDict(noun=it["noun"], word=it["word"], count=it.get("count"), records=it.get("records"),
                                                                 log_dice=it.get("log_dice")) for it in rows])
    return dict(values=values, numbers=numbers)


def read_advice(cx, r, env):
    types = dig(env.stats, "advice.types")
    total = dig(env.stats, "advice.count." + r["side"])
    if not isinstance(types, dict) or not total:
        return None
    skip = set(r.get("skip") or [])
    rows = sorted(((v.get(r["side"]) or 0, -i, k) for i, (k, v) in enumerate(types.items()) if k not in skip and isinstance(v, dict)), reverse=True)
    rows = [(n, k) for n, _, k in rows if n][:r["n"]]
    if not rows:
        return None
    values = {"total": show(total), "w_list": ", ".join("'%s'(%s건)" % (k, show(n)) for n, k in rows)}
    numbers = collections.OrderedDict(total=total, top=[collections.OrderedDict(name=k, count=n, pct=round(100.0 * n / total, 1)) for n, k in rows])
    return dict(values=values, numbers=numbers)


READERS = {"dist": read_dist, "share": read_share, "shares": read_shares, "rank": read_rank, "flow": read_flow, "patterns": read_patterns,
           "pattern_gaps": read_pattern_gaps, "words": read_words, "pairs": read_pairs, "advice": read_advice}


# ---------------------------------------------------------------- 카드 만들기

def make(stats, words, form) -> list:
    """통계, 낱말 통계(없으면 None), 조리법에서 카드를 만든다. 파일을 읽거나 쓰지 않는다. 같은 재료면 늘 같은 카드가 나온다."""
    if not isinstance(stats, dict) or not isinstance(stats.get("groups"), dict):
        raise CardError("분석 통계가 없다. python3 tools/jaso.py build 를 먼저 돌린다")
    env = Env(stats, words if isinstance(words, dict) else None, form, form["thresholds"])
    places = {p["key"]: p["name"] for p in form["places"]}
    made = collections.OrderedDict(form=form["version"], stats=dig(stats, "meta.made_at"),
                                   words=dig(env.words, "meta.made_at") if env.words else None)
    cards = []
    for cx in contexts(stats, form):
        for r in form["recipes"]:
            if (r.get("only_for") and cx.kind not in r["only_for"]) or cx.kind in (r.get("not_for") or []):
                continue
            got = READERS[r["kind"]](cx, r, env)
            if got is None:
                continue
            values = dict(got["values"])
            template = r["finding"][got["case"]] if isinstance(r["finding"], dict) else r["finding"]
            finding = fill(template, values, r["id"])
            shown = got.get("shown") or []
            for one in shown if isinstance(shown, list) else [shown]:
                finding += " " + fill(r["compare"]["text"], dict(values, **one), r["id"])
            expert = got.get("expert")
            if expert is None and r.get("expert"):
                expert = expert_measure(stats, r["expert"], form)
            limits = [form["limits"][k] for k in r["limits"] if k != "echo" or got.get("echo")]      # 되받은 말이 없는 카드에는 그 표시의 풀이를 붙이지 않는다
            if expert is not None:
                limits.append(form["limits"]["expert_all"])
            if cx.kind == "types":
                limits.append(form["limits"]["type_by_words"])
            if cx.g.get("small") or got.get("small"):
                limits.append(form["limits"]["small"])
            numbers = collections.OrderedDict(records=cx.g.get("records"), answers=cx.g.get("questions"))
            numbers.update(got["numbers"])
            cards.append(collections.OrderedDict(
                id="%s@%s" % (r["id"], LABELS[cx.kind] % cx.label), recipe=r["id"], name=r["name"], unit=r["unit"],
                type=cx.type, scope=cx.scope, place=places[r["place"]], slot=None,
                finding=finding, numbers=numbers, expert=expert, guide=fill(r["guide"], values, r["id"]),
                strength=r["strength"], limits=limits, apart=got.get("apart"), made=made))
    return cards


def build(root=ROOT) -> list:
    """작업 폴더의 통계와 조리법으로 카드를 만든다(파일로 쓰지는 않는다)."""
    root = pathlib.Path(root)
    stats = read_json(root / STATS)
    if stats is None:
        raise CardError("분석 통계(%s)가 없다. python3 tools/jaso.py build 를 먼저 돌린다" % STATS)
    return make(stats, read_json(root / WORDS), load_form(root))


def dumps(cards) -> str:
    return "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cards)


def write(root=ROOT) -> list:
    cards = build(root)
    path = pathlib.Path(root) / OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dumps(cards), encoding="utf-8")
    tmp.replace(path)
    return cards


def load(root=ROOT) -> list:
    """쌓아 둔 카드를 읽는다. 파일이 없으면 빈 목록."""
    path = pathlib.Path(root) / OUT
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    raise CardError("%s 의 %d번째 줄을 읽지 못했다" % (OUT, no))
    return out


def stale(root=ROOT):
    """쌓아 둔 카드가 지금의 통계와 조리법으로 만든 그대로인가. 그대로면 None, 아니면 까닭."""
    path = pathlib.Path(root) / OUT
    if not path.exists():
        return "아직 없다"
    want = dumps(build(root))
    if path.read_text(encoding="utf-8") != want:
        return "지금의 분석 통계와 조리법으로 만든 것과 다르다(통계나 조리법이 바뀌었거나 손으로 고쳤다)"
    return None


# ---------------------------------------------------------------- 꺼내기

def select(cards, type=None, scope=None, place=None, unit=None, recipe=None, strength=None, apart=False) -> list:
    """문맥으로 카드를 고른다. 주지 않은 조건은 따지지 않는다.

    type 은 문항 유형이다. scope 를 주지 않고 type 만 주면 그 유형의 카드만, type 도 scope 도 주지 않으면 모든 카드다.
    apart 가 참이면 전체와 눈에 띄게 다른 카드만 크게 다른 것부터 돌려준다.
    """
    out = [c for c in cards
           if (type is None or c.get("type") == type) and (scope is None or (c.get("scope") == scope and (type is not None or c.get("type") is None)))
           and (place is None or c.get("place") == place) and (unit is None or c.get("unit") == unit)
           and (recipe is None or c.get("recipe") == recipe) and (strength is None or c.get("strength") == strength)]
    if apart:
        out = sorted((c for c in out if c.get("apart")), key=lambda c: -c["apart"])
    return out


def card_text(c) -> str:
    """카드 한 장을 사람이 읽는 몇 줄로."""
    where = " · ".join(x for x in (c.get("type") or c.get("scope"), c.get("place")) if x)
    lines = ["[%s] %s (%s, %s) %s" % (c["strength"], c["name"], where, c["unit"], c["id"]), "  발견: " + c["finding"], "  쓸 때: " + c["guide"]]
    if c.get("expert"):
        lines.append("  전문가 신호: " + c["expert"]["text"])
    lines.append("  한계: " + " / ".join(c.get("limits") or []))
    return "\n".join(lines)


# ---------------------------------------------------------------- 칸마다의 안내 (글 쓰는 프로그램)

def slot_wheres(roles, title_role) -> list:
    """조립 틀의 칸들(차례대로의 role)에 자리를 단다: 소제목 칸은 title, 소제목을 뺀 첫 칸은 first, 마지막 칸은 last, 그 사이는 middle."""
    body = [i for i, r in enumerate(roles) if r != title_role]
    return ["title" if r == title_role else "first" if i == body[0] else "last" if i == body[-1] else "middle" for i, r in enumerate(roles)]


def expert_leans(expert) -> bool:
    """전문가 신호가 한쪽으로 기울었는가(좋다고 한 대목과 아쉽다고 한 대목이 비슷하면 거짓)."""
    if not isinstance(expert, dict):
        return False
    return bool(expert.get("lean")) if "lean" in expert else bool(expert.get("good") or expert.get("bad"))


def guide_for(cards, form, type_name, slots):
    """글 쓰는 프로그램이 조립 틀의 칸마다 보여 줄 카드를 고른다(조리법 파일의 slot_guides 규칙대로). 카드가 한 장도 없으면 None.

    slots 는 틀의 칸을 차례대로 적은 [(key, role)] 이다. 그 문항 유형의 카드를 쓰고, 그 유형의 카드가 없으면(유형을 모르거나
    카드를 만들지 않는 유형이면) 전체의 카드를 쓴다. 칸마다 규칙에 적힌 조리법의 카드를 적힌 차례대로 고른다(그 묶음에 없는 카드는 건너뛴다).
    카드의 문장은 끝맺음만 화면의 말투로 바꿔 옮긴다(조리법 파일의 screen_tone 표대로. 표가 없으면 그대로다). 숫자와 낱말은 손대지 않는다.
    전문가 신호는 한쪽으로 기운 것만 싣고, 한 번만 적는 한계(limits_shared)는 칸마다 모아서, 나머지 한계는 카드마다 싣는다.
    """
    G = form["slot_guides"]
    tone = form.get("screen_tone")

    def t(text):
        return say(text, tone)
    mine = select(cards, type=type_name) if type_name else []
    pool = mine or select(cards, scope=ALL)
    if not pool:
        return None
    by = {c["recipe"]: c for c in pool}
    rules = {w["key"]: w for w in G["wheres"]}
    shared = [form["limits"][k] for k in form["limits_shared"]["keys"]]
    why = {r["id"]: r.get("why") for r in form["recipes"]}

    def item(c):
        return collections.OrderedDict(
            id=c["id"], name=c["name"], place=c["place"], finding=t(c["finding"]), guide=t(c["guide"]), strength=c["strength"], why=t(why.get(c["recipe"])),
            expert=t(c["expert"]["text"]) if expert_leans(c.get("expert")) else None,
            notes=[t(x) for x in c.get("limits") or [] if x not in shared])
    out = collections.OrderedDict()
    for (key, role), where in zip(slots, slot_wheres([r for _, r in slots], G["title_role"])):
        rule = rules[where]
        found = [by[i] for i in (rule.get("by_role") or {}).get(role) or rule["recipes"] if i in by]
        out[key] = collections.OrderedDict(where=where, basis=rule["basis"], items=[item(c) for c in found],
                                           limits=[t(x) for x in shared if any(x in (c.get("limits") or []) for c in found)])
    numbers = pool[0].get("numbers") or {}
    return collections.OrderedDict(
        made=pool[0].get("made"),
        basis=collections.OrderedDict(name=type_name if mine else ALL, whole=not mine, fallback=bool(type_name) and not mine,
                                      records=numbers.get("records"), answers=numbers.get("answers")),
        shown=G["shown"], strengths=[dict(s, meaning=t(s.get("meaning"))) for s in form["strengths"]], slots=out)


# ---------------------------------------------------------------- 명령

def cmd_build(a) -> int:
    cards = write(a.root)
    by = collections.Counter(c["unit"] for c in cards)
    print("만듦: %s (카드 %d장. %s)" % (OUT, len(cards), ", ".join("%s %d" % kv for kv in by.most_common())))
    if not read_json(pathlib.Path(a.root) / WORDS):
        print("알림: 낱말 통계(%s)가 없어 낱말과 어구 카드는 만들지 않았다" % WORDS)
    return 0


def cmd_find(a) -> int:
    cards = load(a.root)
    if not cards:
        print("카드가 아직 없다. python3 tools/analyze/cards.py build 로 만든다")
        return 1
    found = select(cards, a.type, a.scope, a.place, a.unit, a.recipe, a.strength, a.apart)
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    else:
        print("\n".join(card_text(c) for c in found) if found else "그 문맥의 카드가 없다")
        print("\n카드 %d장" % len(found))
    return 0


def cmd_slots(a) -> int:
    cards = load(a.root)
    if not cards:
        print("카드가 아직 없다. python3 tools/analyze/cards.py build 로 만든다")
        return 1
    roles = [r.strip() for r in a.roles.split(",") if r.strip()]
    got = guide_for(cards, load_form(a.root), a.type, [("%d" % n, r) for n, r in enumerate(roles, 1)])
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0
    b = got["basis"]
    print("%s의 카드로 고른다(글 %s건, 답변 %s개)%s. 처음에 보이는 것은 칸마다 %d장이다"
          % (b["name"], show(b["records"]), show(b["answers"]), ". 그 유형의 카드가 없어 전체의 카드를 쓴다" if b["fallback"] else "", got["shown"]))
    for (n, s), role in zip(got["slots"].items(), roles):
        print("\n%s번째 칸(role %s) · %s" % (n, role, s["basis"]))
        for k, it in enumerate(s["items"], 1):
            print("  %d. [%s] %s%s %s" % (k, it["strength"], it["name"], "" if k <= got["shown"] else " (더 보기)", it["id"]))
            print("     발견: %s\n     쓸 때: %s" % (it["finding"], it["guide"]))
            if it["expert"]:
                print("     전문가 표시: %s" % it["expert"])
            if it["notes"]:
                print("     알아 둘 것: %s" % " / ".join(it["notes"]))
        if not s["items"]:
            print("  (이 칸에 보여 줄 카드가 없다)")
        elif s["limits"]:
            print("  한계: %s" % " / ".join(s["limits"]))
    return 0


def cmd_count(a) -> int:
    cards = load(a.root)
    if not cards:
        print("카드가 아직 없다. python3 tools/analyze/cards.py build 로 만든다")
        return 1
    print("카드 %d장" % len(cards))
    for label, key in (("말의 단위", "unit"), ("자리", "place"), ("근거의 세기", "strength")):
        by = collections.Counter(c[key] for c in cards)
        print("- %s: %s" % (label, ", ".join("%s %d" % kv for kv in by.most_common())))
    print("- 묶음: 문항 유형 %d가지, 그 밖 %d가지" % (len(set(c["type"] for c in cards if c["type"])), len(set(c["scope"] for c in cards if not c["type"]))))
    print("- 전체와 눈에 띄게 다른 카드 %d장, 전문가 신호가 붙은 카드 %d장" % (sum(1 for c in cards if c.get("apart")), sum(1 for c in cards if c.get("expert"))))
    why = stale(a.root)
    print("- 상태: %s" % ("지금의 통계와 조리법으로 만든 그대로다" if why is None else why))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="카드 도구: 합격 글 분석의 발견을 패턴 카드로 옮기고 문맥으로 꺼낸다")
    ap.add_argument("--root", default=str(ROOT), help="작업 폴더(시험할 때만 바꾼다)")
    sub = ap.add_subparsers(dest="cmd", metavar="명령")
    sub.add_parser("build", help="분석/패턴카드.jsonl 을 다시 만든다").set_defaults(fn=cmd_build)
    fp = sub.add_parser("find", help="문맥으로 카드를 꺼낸다")
    fp.add_argument("--type", help="문항 유형(예: 문제해결)")
    fp.add_argument("--scope", help="묶음(전체, 모범 집합, 제조 AI 직무, 지원 후보 회사, 그 밖의 제조)")
    fp.add_argument("--place", help="자리(글 전체, 첫 문장, 마지막 문장, 글의 앞에서 뒤로)")
    fp.add_argument("--unit", help="말의 단위(낱말, 표현 틀, 문장 …)")
    fp.add_argument("--recipe", help="조리법 번호(예: c06)")
    fp.add_argument("--strength", help="근거의 세기(꼭, 권장, 선택)")
    fp.add_argument("--apart", action="store_true", help="전체와 눈에 띄게 다른 카드만, 크게 다른 것부터")
    fp.add_argument("--json", action="store_true", help="카드를 JSON 으로 찍는다")
    fp.set_defaults(fn=cmd_find)
    sp = sub.add_parser("slots", help="조립 틀의 칸마다 글 쓰는 프로그램이 보여 줄 카드를 본다")
    sp.add_argument("--type", help="문항 유형(예: 문제해결). 주지 않으면 전체의 카드로 고른다")
    sp.add_argument("--roles", required=True, help="틀의 칸이 하는 일(role)을 차례대로 쉼표로 이어 적는다(예: H,K1,S,A,R,L,K2)")
    sp.add_argument("--json", action="store_true", help="JSON 으로 찍는다")
    sp.set_defaults(fn=cmd_slots)
    sub.add_parser("count", help="카드가 말의 단위, 자리, 근거의 세기마다 몇 장인지 본다").set_defaults(fn=cmd_count)
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        ap.print_help()
        return 1
    try:
        return a.fn(a)
    except CardError as e:
        print("멈춤: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

