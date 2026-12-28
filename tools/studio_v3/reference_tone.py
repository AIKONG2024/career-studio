"""한 편의 문장에서 읽은 말투를 작성·대조에 함께 쓴다.

인용을 뺀 문장에만 적용한다. 결과는 사전에 있는 표지만 담고, 일치한 어구나
어미 앞의 낱말은 보관하지 않는다. 말투로 역할·성과·의사를 추정하지 않는다.
"""
from collections import Counter
from functools import lru_cache
import re
import unicodedata

import reference_intent
import reference_style


def _compile(pattern):
    # 같은 활용은 한 번만 쓴다. '할 것이다'의 ㄹ 받침은 '한 것이다'와 구별한다.
    pattern = pattern.replace("{ㄹ}", reference_style._L)
    for key, value in reference_intent.dictionary()["tone"]["inflection"].items():
        pattern = pattern.replace(key, value)
    return re.compile(pattern)


@lru_cache(maxsize=1)
def _patterns():
    # 같은 역할 안에서도 '…고 싶다'와 '…고자 하다'는 따로 읽는다.
    groups = {}
    for name, group in reference_intent.dictionary()["tone"].items():
        if name in ("level", "context", "inflection"):
            continue
        rules = []
        for label, value in group.items():
            for form, pattern in (value if isinstance(value, dict) else {"": value}).items():
                rules.append((label, form, _compile(pattern)))
        groups[name] = rules
    return groups


@lru_cache(maxsize=1)
def _context():
    return {key: _compile(p) for key, p in reference_intent.dictionary()["tone"]["context"].items()}


def _volitional(text, form):
    """'것이다'만으로 내 다짐을 추정하지 않는다. 다른 주어가 나오면 전망으로 남긴다."""
    cues = _context()
    if cues["uncertain"].search(text) or cues["state"].search(text):
        return False
    # ‘…이 바뀌었듯이, 입사 후 …하겠습니다’에서 앞의 변화는 내 포부의 주어가 아니다.
    if transition := cues["past_to_goal"].search(text):
        text = text[transition.end():]
    speaker = None
    skip_to = 0
    for actor in cues["actor"].finditer(text):
        if actor.start() < skip_to or cues["non_actor"].fullmatch(actor[0]):
            continue
        # '입력값이 어디에 들어가는지 확인하여 …'의 주어는 확인하는 사람이 아니다.
        if (not actor["self"] and actor[0].endswith(("이", "가")) and (speaker or "겠" in form)
                and (embedded := cues["embedded_check"].match(text, actor.end()))
                and not cues["actor"].search(text, actor.end(), embedded.end())):
            continue
        # '저는 이용자가 두 번 적을 필요가 없도록 …을 이루어 낼 것입니다'의 목적절을 건너뛴다.
        if (not actor["self"] and (speaker or (actor[0].endswith(("이", "가")) and form != "…할 것이다"))
                and (purpose := cues["purpose_clause"].match(text, actor.end()))):
            skip_to = purpose.end()
            continue
        # '…하는 데 기여하겠다'와 '…되는 변화를 만들어 가겠다'의 관형형은 주어가 아니다.
        if actor[0].endswith("는") and not actor["self"] and cues["nominal"].match(text, actor.end()):
            continue
        # '…을 줄이는 현장 업무 자동화를'처럼 앞뒤에 명사구를 둔 동사를
        # 주제 전환으로 오인하지 않는다. 뒤에 새 주어가 나오면 그대로 다시 읽는다.
        if (actor[0].endswith("는") and not actor["self"]
                and cues["preceding_argument"].search(text, 0, actor.start())
                and cues["modified_noun"].match(text, actor.end())):
            continue
        # '다른 사람이 쓰는 도구를 만들겠다'에서 쓰는 사람은 문장 끝의 주어가 아니다.
        if (not actor["self"] and actor[0].endswith(("이", "가"))
                and (speaker or form != "…할 것이다")
                and (obj := cues["relative_object"].match(text, actor.end()))):
            skip_to = obj.end()
            continue
        if modifier := cues["modifier"].match(text, actor.end()):
            skip_to = modifier.end()
            continue
        if not actor["self"] and cues["complement"].match(text, actor.end()):
            continue
        # '해내다' 앞에서는 '제 몫은'처럼 목적어에 '은'을 붙이기도 한다.
        if form in ("…해 낼 것이다", "…해 내겠다", "…이루어 낼 것이다", "…이뤄 낼 것이다") and cues["topic"].fullmatch(actor[0]):
            continue
        speaker = bool(actor["self"])
    if speaker is not None:
        return speaker
    return form != "…할 것이다" or bool(cues["purpose"].search(text))


def _connections(patterns, text):
    """한 문장에 겹친 연결은 원래 순서로, 같은 어미의 짧은 부분 일치는 한 번만 센다."""
    hits = sorted((m.start(), -m.end(), i, label) for i, (label, _, pattern) in enumerate(patterns)
                  for m in pattern.finditer(text))
    labels, stop = [], 0
    for start, end, _, label in hits:
        if start < stop:
            continue
        stop = -end
        if label not in labels:
            labels.append(label)
    return labels


def _markers(tone, name):
    return tone.get(name + "s") or ([tone[name]] if tone.get(name) else [])


def read(sentence, question=False):
    """제목·인용·끝나지 않은 구절에는 높임이나 주어를 억지로 부여하지 않는다."""
    text = unicodedata.normalize("NFC", sentence).strip(" \t\n.!?…。！？")
    level = reference_style._ending(text)
    if not level or (level == "spoken" and text.endswith(("개요", "필요", "수요", "주요", "중요"))):
        return {}
    tone = {"level": reference_intent.dictionary()["tone"]["level"][level]}
    for name, patterns in _patterns().items():
        if name in ("join", "relation"):
            markers = _connections(patterns, text)
            if markers:
                tone[name] = markers[0]
                if len(markers) > 1:
                    tone[name + "s"] = markers
            continue
        if question and name == "ending":
            tone["ending"] = "물음으로 맺음"
            continue
        for label, form, pattern in patterns:
            if pattern.search(text):
                if name == "ending" and form and _context()["negative"].search(text):
                    break
                if label in ("의지로 표현", "다짐을 밝힘") and not _volitional(text, form):
                    continue
                tone[name] = label
                if form:
                    tone["ending_form"] = form
                break
    return tone


def _ending_cue(tone):
    ending = tone.get("ending", "")
    return f"{ending}({tone['ending_form']})" if tone.get("ending_form") else ending


def _words(tone):
    return " · ".join(filter(None, (tone.get("subject"), *_markers(tone, "join"), *_markers(tone, "relation"),
                                    _ending_cue(tone), tone.get("form"))))


def summary(steps):
    """공통 높임은 한 번만 쓴다. 문장 순번은 제목을 제외한 본문 기준이다."""
    tones = [s.get("tone") or {} for s in steps]
    levels = {t["level"] for t in tones if t}
    if not levels:
        return ""
    common = next(iter(levels)) if len(levels) == 1 else ""
    parts = []
    for number, (step, tone) in enumerate(zip(steps, tones), 1):
        if tone:
            detail = "" if step.get("adapted_tone") else _words(tone)
            word = " · ".join(filter(None, ("" if common else tone["level"], detail)))
            if word:
                parts.append(f"{number}번째 {word}")
    # 이름·직책을 옮기지 않고도 명시적 1인칭이 없는 경험 문단을 구별한다.
    implicit = (all(tones) and not any(t.get("subject") for t in tones)
                and not any(s.get("adapted_tone") for s in steps)
                and any(s.get("side") == "experience" for s in steps))
    subject = "저는·제가·나는·내가 없이 서술" if implicit else ""
    return " · ".join(filter(None, (common, subject, " → ".join(parts))))


GUIDE = (
    "각 문장을 쓸 때 그 자리의 말투도 따라간다. ‘저는’이나 ‘제가’로 여는 위치, 주어를 생략하는 흐름, "
    "절을 잇는 방식과 끝말을 맞춘다. 다른 사람이 한 일 뒤에 내 행동이 이어지면 주어를 생략해 그 사람이 둘 다 한 것처럼 쓰지 않는다. "
    "주체가 헷갈릴 때는 1인칭을 밝혀서라도 누구의 몫인지 분명히 한다. "
    "짧게 단정한 곳마다 생각이나 다짐을 보태지 않는다. "
    "문장별 표현은 그 자리에서 쓸 골격이다. ‘…’ 사이의 연결어와 쉼표, 맨 끝의 짧은 서술어까지 먼저 남겨 둔다. "
    "새 글을 쓴 다음 말끝만 맞추면 근거가 놓인 위치와 문장의 길고 짧음이 달라진다. "
    "‘…’가 든 표지는 그 문장에 실제로 쓰인 문법을 나타낸다. ‘…’에는 내 내용을 넣고, 조사와 어미는 앞말과 시제·높임에 맞춰 활용한다. "
    "그 문장의 근거와 뜻에 맞을 때만 같은 방식으로 잇고 맺는다. "
    "판단을 덧붙인 곳, 말을 풀거나 줄인 곳은 그 어감을 살린다. "
    "뜻이 달라지면 내 사실·시제·주체·확신의 정도를 우선한다. 경험이나 희망을 지어내지 않는다. "
    "목표와 다짐은 내가 직접 밝힌 범위에서만 쓴다. 희망이나 남의 전망을 내 약속으로 바꾸거나 이미 이룬 일처럼 쓰지 않는다. "
    "말투 표시는 추정이며 표시가 없는 곳은 억지로 채우지 않는다."
)


def edit_guide(slots):
    """말투 고침에는 저장한 질문이나 참고 원문을 다시 보내지 않는다."""
    import reference_expression
    flows = [s["flow"] for s in slots if s.get("flow") and s["action"] in ("fill", "replace")]
    lines = []
    for n, flow in enumerate(flows, 1):
        if flow.get("tone"):
            lines.append(f"{n}문단 말투 · {flow['tone']}")
            if guide := reference_expression.guide(flow.get("steps", ())):
                lines.append(guide)
    return "\n".join(["<참고 글의 말투>", GUIDE, *lines, "</참고 글의 말투>"]) if lines else ""


def _dominant(steps):
    counts = Counter(s["tone"]["level"] for s in steps if s.get("tone"))
    if len(counts) == 1:
        return next(iter(counts))
    return ""


def _ending_change(want, got, *, aligned):
    """끝말이 양쪽에서 뚜렷하면 역할 분류와 별개로 본다. 모호한 자리는 일대일로만 본다."""
    a, b = want.get("tone") or {}, got.get("tone") or {}
    if (not a or not b or want.get("adapted_tone") or got.get("adapted_tone") or want.get("include")
            or _ending_cue(a) == _ending_cue(b)):
        return ""
    # 직무와의 접점을 적용 가능성으로 풀거나 다른 답과 함께 담은 경우다.
    if want.get("role") == "bridge":
        if got.get("also") == "bridge":
            return ""
        if got.get("role") == "bridge" and a.get("ending") == "접점을 밝힘" and b.get("ending") != a["ending"]:
            return ""
    # ‘마쳐야 한다’, ‘줄여야 한다’, ‘해야 한다’의 앞모음은 앞말에 따른 활용이다.
    if a.get("ending") == b.get("ending") == "필요성을 밝힘" and all(
            (t.get("ending_form") or "").endswith("야 한다") for t in (a, b)):
        return ""
    if a.get("ending_form") and b.get("ending_form"):
        return f"{_ending_cue(a)} 대신 {_ending_cue(b)}"
    # 끝말이 불분명하거나 부정한 곳에 희망·다짐을 채워 넣게 하지 않는다.
    if a.get("ending") in ("의지로 표현", "희망으로 표현", "다짐을 밝힘", "목표를 밝힘"):
        return ""
    if (aligned and want.get("role") == got.get("role") and want.get("side") == got.get("side")
            and "명사로 설명" not in (a.get("ending"), b.get("ending"))
            and (a.get("ending") or want.get("role") != "bridge")):
        return _ending_cue(a) or "바로 서술"
    return ""


def differences(expected, actual):
    """뚜렷한 차이와, 둘 이상 겹칠 때만 교정을 권할 차이를 나눈다.

    문장 수가 달라지면 공통 높임과 확실한 마지막 끝말만 비교한다. 근거가
    없어 역할을 바꾼 자리에는 원래 화자의 관점이나 희망을 강요하지 않는다.
    """
    found = []
    if len(expected) != len(actual):
        left, right = _dominant(expected), _dominant(actual)
        if left and right and left != right:
            found.append((f"{left} 대신 {right}", 2))
        if expected and actual and (change := _ending_change(expected[-1], actual[-1], aligned=False)):
            found.append(("마지막 문장 " + change, 2))
        return found
    # 경험을 설명하면서 바로 이웃한 문장에서 같은 주어를 한 번 밝힌 경우는 허용한다.
    def subjects(steps):
        return [(i, s["tone"]["subject"]) for i, s in enumerate(steps)
                if (s.get("tone") or {}).get("subject") and not s.get("adapted_tone")]

    left, right = subjects(expected), subjects(actual)
    kept_subjects = len(left) == len(right) and all(
        abs(i - j) <= 1 and (a == b or (i != j and len(left) == 1))
        for (i, a), (j, b) in zip(left, right))
    for num, (want, got) in enumerate(zip(expected, actual), 1):
        a, b = want.get("tone"), got.get("tone")
        if not a or not b:
            continue
        prefix = f"{num}번째 문장 "
        if a["level"] != b["level"]:
            found.append((prefix + f"{a['level']} 대신 {b['level']}", 2))
        if change := _ending_change(want, got, aligned=True):
            # 읽히는 종결 표지가 없다는 이유만으로 이웃 문장에 있던 판단을 지우지 않는다.
            found.append((prefix + change, 2 if a.get("ending") else 1))
        if a["level"] != b["level"] or want.get("adapted_tone") or got.get("adapted_tone"):
            continue
        if want.get("side") != got.get("side"):
            continue
        if a.get("form") and b.get("form") and a["form"] != b["form"]:
            found.append((prefix + a["form"], 2))
        if not kept_subjects and a.get("subject") != b.get("subject"):
            found.append((prefix + a.get("subject", "나를 주어로 내세우지 않음"), 1))
        for key in ("join", "relation"):
            expected_markers = _markers(a, key)
            present = [m for m in _markers(b, key) if m in expected_markers]
            absent = [m for m in expected_markers if m not in present]
            if absent:
                found.append((prefix + " · ".join(absent), 1))
            elif expected_markers != present:
                found.append((prefix + "이어지는 순서 " + " → ".join(expected_markers), 1))
    return found
