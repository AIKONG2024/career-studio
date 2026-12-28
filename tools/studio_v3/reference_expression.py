"""참고 문장에서 문맥을 세우는 방법과 절의 짜임을 읽는다.

서술어의 말투(reference_tone), 부호(reference_marks)와 분리한다. 마침표 안에서
무엇을 어떤 관계로 이었는지 보되, 문장·인용·핵심어를 그대로 남기지 않는다.
"""
from functools import lru_cache
import re
import unicodedata


@lru_cache(maxsize=1)
def _patterns():
    import reference_intent
    data = reference_intent.dictionary()["phrasing"]
    return tuple({k: re.compile(v) for k, v in data[group].items()} for group in ("cues", "forms"))


@lru_cache(maxsize=1)
def _starts():
    import reference_intent
    words = reference_intent.dictionary()["phrasing"]["starts"]
    return re.compile("(?:" + "|".join(map(re.escape, sorted(words, key=len, reverse=True))) + r")(?:,|(?=\s))")


@lru_cache(maxsize=1)
def _cadence():
    """‘했지만’과 ‘하였고’처럼 같은 경험을 서로 다르게 잇는 실제 활용만 허용한다."""
    import reference_intent
    items = reference_intent.dictionary()["phrasing"]["cadence"]
    def choices(key):
        extra = set(_equivalents()) if key == "plain" else set()
        words = sorted(set(items[key]) | extra, key=lambda s: (-len(s), s))
        return "(?:" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in words) + ")"
    return (re.compile(choices("connectives") + r",?(?=\s)"),
            re.compile(choices("plain") + "$"),
            re.compile(choices("questions") + "$"))


@lru_cache(maxsize=1)
def _equivalents():
    import reference_intent
    pairs = reference_intent.dictionary()["phrasing"]["cadence"]["equivalent"]
    return {a: b for pair in pairs for a, b in (pair, pair[::-1])}


def spelling(step):
    """기록 내용과 시제·강도·높임을 바꾸지 않는 본말과 준말만 짝짓는다."""
    if step.get("adapted_tone") or step.get("role") in ("quote", "question"):
        return ""
    frame = (step.get("expression") or {}).get("frame", "").rstrip("!！.…。")
    return next((word for word in _equivalents() if frame.endswith(word)), "")


def spelling_edit(step, body):
    if (wanted := spelling(step)) and body.endswith(old := _equivalents()[wanted]):
        return old, wanted
    return None


def same_spelling(text):
    """활용만 달라진 답은 이전 초안을 그대로 되돌려 준 것으로 본다."""
    for original, short in _equivalents().items():
        if len(original) > len(short):
            text = text.replace(original, short)
    return text


def _scaffold(phrase, step):
    """사전에 등록한 조사·연결어·활용만 잇고, 그 사이의 내용은 모두 말줄임표로 바꾼다."""
    import reference_tone
    import reference_style
    text = unicodedata.normalize("NFC", phrase).strip()
    if not text or len(text) > 640 or step.get("role") == "quote":
        return ""
    joining, plain, asking = _cadence()
    is_question = step.get("role") == "question"
    tone = step.get("tone") or {}
    marks = step.get("marks") or {}
    pairs = list(marks.get("quotes", ()))
    if text.count("◊") != len(pairs):
        return ""
    spans = []
    if opener := _starts().match(text):
        spans.append(opener.span())
    for label in step.get("expression", {}).get("forms", ()):
        pattern = _patterns()[1][label]
        if match := pattern.search(text):
            # ‘…려면’, ‘…수록’ 바로 앞의 가변 음절은 내용에 속한다.
            a = match.start() + int(pattern.pattern.startswith("[가-힣]"))
            if label in ("…의 일원으로서", "…의 구성원으로서") and (article := re.search(r"의\s*$", text[:a])):
                a = article.start()
            elif label.startswith("제가 ") and (article := re.search(r"[이가은는]\s+$", text[:a])):
                a = article.start()
            spans.append((a, match.end()))
    # 강한 형태가 없는 문장도 주어·대조·원인·시제와 높임이 어디에 있는지 보여 준다.
    # 일부 절에서 겹치는 표지는 아래에서 합치고, 긴 나열은 내용 없이 앞 네 곳만 남긴다.
    for i, joint in enumerate(joining.finditer(text)):
        if i == 4:
            break
        spans.append(joint.span())
    fixed = (asking if is_question else plain).search(text)
    if fixed:
        spans.append(fixed.span())
    for category, form, pattern in reference_tone._patterns()["ending"]:
        if not form or category != tone.get("ending") or form != tone.get("ending_form"):
            continue
        if match := pattern.search(text):
            # ㄹ 받침은 어떤 단어든 될 수 있다. 활용을 읽는 데 쓰고 그 음절은 보관하지 않는다.
            a = match.start()
            if pattern.pattern.startswith(reference_style._L) and text[a] not in ("할", "될"):
                a += 1
                while a < match.end() and text[a].isspace():
                    a += 1
            if match.group().startswith(("필수", "필요", "중요", "이루")):
                if particle := re.search(r"[이가을를은는]\s*$", text[:a]):
                    a = particle.start()
            spans.append((a, match.end()))
        break
    if not spans and not pairs:
        return ""
    # 같은 어구가 수단·문장 끝 등 여러 문법에 걸려도 한 번만 쓴다.
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    # 마침표만 놓인 한 문장에도 차이가 있는 종결어는 남긴다. 주어 하나로는 틀을 만들지 않는다.
    connector = opener and not tone.get("subject", "").endswith("로 시작")
    if len(merged) + len(pairs) < 2 and not (connector or fixed or tone.get("ending_form") or is_question):
        return ""
    units = []
    for a, b in merged:
        word = " ".join(text[a:b].split())
        if not re.fullmatch(r"[가-힣 ,]{1,24}", word):
            return ""
        units.append((a, b, word))
    units.extend((m.start(), m.end(), q["pair"]) for m, q in zip(re.finditer("◊", text), pairs))
    output = marks.get("prefix", "")
    previous = 0
    for a, b, word in sorted(units):
        gap = text[previous:a]
        if gap:
            if gap[0].isspace():
                output += " "
            if gap.strip():
                output += "…"
                if gap[-1].isspace():
                    output += " "
        output += word
        previous = b
    if rest := text[previous:]:
        output += " …" if rest[0].isspace() else "…"
    # 빈자리 없는 문장은 안내로도 옮기지 않는다. 긴 연속 표현은 원문 대조에만 맡긴다.
    if "…" not in output or any(len(part) > 24 for part in output.split("…")) or len(output) > 125:
        return ""
    return output + (marks.get("end") or ("?" if is_question else ""))


def annotate(phrase, step):
    if scaffold := _scaffold(phrase, step):
        step.setdefault("expression", {})["frame"] = scaffold


NEED = "여건과 목적을 들어 필요성을 밝힘"
VALUES = "회사의 방향과 내가 추구하는 가치를 연결함"
MEMBER = "조직의 일원으로서 수단과 목표를 밝힘"
MEANS = "수단을 앞세워 달성할 일을 밝힘"
ABILITY = "무엇을 하면서 어떤 역량을 쌓았는지 밝힘"

# 겪은 일과 지원 동기를 혼동하지 않는 데 필요한 구절만 표시한다.
_WRITING = {
    NEED: "무엇이 어떤 여건에 놓였고 어떤 목적에 왜 필요한지 쓴다. 공고나 기록에 없는 통계·사회 현황은 만들지 않는다.",
    VALUES: "회사가 실제로 하는 일과 내가 중요하게 여기는 일을 각각 짧은 개념으로 압축해 한 문장 안에서 잇는다. "
            "일의 명칭과 일하는 원칙을 구별하고, 개념을 둘 다 같은 말로 채우지 않는다. "
            "이 둘이 맞닿는 이유를 읽히게 쓴다. 공고의 업무를 회사의 공식 이념으로 부풀리거나 내 가치관을 새로 만들지 않는다.",
    MEMBER: "지원할 곳의 일원이라는 관점에서 내가 정한 방법을 거쳐 이루려는 목표까지 한 호흡으로 잇는다.",
    MEANS: "확인한 계획의 수단과 그 방법으로 이루려는 목표를 함께 쓴다.",
    ABILITY: "내가 한 일과 그 과정에서 익힌 방법이나 기술을 한 문장 안에서 연결한다. "
             "일반적인 생각이나 희망으로 바꾸지 않는다. 직접 확인할 수 없는 학력·활동·숙련도는 덧붙이지 않는다.",
}


def read(sentence, *, company="", question=False, ability=False):
    """따옴표 바깥의 조사와 절을 살핀다. 한 단어로 지원 동기나 포부를 정하지 않는다."""
    if question or not sentence:
        return {}
    text = unicodedata.normalize("NFC", sentence).strip(" \n\t.!…。")
    if len(text) > 960:
        text = text[:480] + " " + text[-480:]
    cues, forms = _patterns()
    hits = {k for k, rule in cues.items() if rule.search(text)}
    move = ""
    if {"personal", "accord", "principle"} <= hits and (
            "company" in hits or (len(company) >= 2 and company in "".join(text.casefold().split()))):
        move = VALUES
    elif {"need", "setting"} <= hits and not ({"personal", "evidence"} & hits):
        move = NEED
    elif ability:
        move = ABILITY
    elif {"resolution", "means"} <= hits and not re.search(r"(?:같|있|없|보일|어려울|커질)\s*것입니다$", text):
        if "affiliation" in hits:
            move = MEMBER
        elif "personal" in hits or re.search(r"입사|앞으로|향후|겠(?:습니다|다)$", text):
            move = MEANS
    ordered = sorted((m.start(), label) for label, pattern in forms.items() if (m := pattern.search(text)))
    result = {}
    if move:
        result["move"] = move
    if ordered:
        result["forms"] = [form for _, form in ordered[:6]]
    return result


def role(expression):
    return {NEED: "job", VALUES: "motive", MEMBER: "future"}.get(expression.get("move"))


def move(step):
    return step.get("expression", {}).get("move")


def _phrases(sentence):
    """영역 고유어를 보관하지 않고, 멀리 떨어진 두 문장에서 같은 명사구를 되받았는지만 본다."""
    words = [w for w in re.findall(r"[가-힣]{2,}", sentence[:960]) if w not in ("있는", "위한")]
    stems = [re.sub(r"(?:을|를|의|은|는|이|가|에|과|와)$", "", w) if len(w) >= 3 else w for w in words]
    return {(a, b) for a, b in zip(stems, stems[1:])
            if len(a + b) >= 4 and not re.search(r"(?:니다|때문|하고|있었|하여|해서|위해|통해|으로|하는|제가|저는|하겠|것이)", a+b)}


def connect(steps, sentences):
    if (len(steps) >= 3 and move(steps[0]) == NEED and steps[-1]["role"] == "future"
            and _phrases(sentences[0]) & _phrases(sentences[-1])):
        steps[-1].setdefault("expression", {})["echo"] = True


def summary(steps):
    parts = []
    for n, step in enumerate(steps, 1):
        item = step.get("expression", {})
        text = " · ".join(filter(None, (item.get("move"), " → ".join(item.get("forms", [])),
                                       "첫 문장의 목적을 되받음" if item.get("echo") else "")))
        if text:
            parts.append(f"{n}번째 {text}")
    return " / ".join(parts)


def _sentence_line(n, step):
    """근거를 어디에 놓고 어떤 강도로 닫을지 한 문장 안에서 짝짓는다."""
    if step.get("adapted_tone"):
        return ""
    frame = step.get("expression", {}).get("frame", "")
    tone = step.get("tone", {})
    if not frame:
        return ""
    parts = [step.get("label", ""), move(step)]
    if tone.get("subject") == "나를 뒤에 밝힘":
        parts.append("문장 중간에 나를 밝힘")
    if tone.get("ending_form"):
        parts.append(tone.get("ending"))
    link = " · ".join(dict.fromkeys(filter(None, parts)))
    return f"    {n}번째 문장" + (f"({link})" if link else "") + f"  {frame}"


def sentence_lines(steps):
    return [line for n, step in enumerate(steps, 1) if (line := _sentence_line(n, step))]


def guide(steps):
    notes = list(dict.fromkeys(_WRITING[move(s)] for s in steps if move(s) in _WRITING))
    frames = sentence_lines(steps)
    if frames:
        notes.append("이 문단의 문장별 표현. 각 줄의 … 자리에만 내 일을 대입해 읽어 보고 조사는 앞말에 맞춘다. "
                     "각 줄의 끝말은 바로 그 문장에서 쓴다. 이웃 문장의 서술어와 바꾸지 않는다.\n"
                     + "\n".join(frames))
    if any(move(s) == ABILITY and "…에 대한" in s["expression"].get("forms", ()) for s in steps):
        notes.append("‘…에 대한’ 앞에는 경험으로 익힌 업무나 방법을 짧게 이름 붙여, 한 일을 나열하는 데서 그치지 않는다.")
    if any(s.get("expression", {}).get("echo") for s in steps):
        notes.append("첫 문장의 목적을 담은 짧은 명사구를 마지막 문장에서 한 번 더 써서 내가 이루려는 일로 닫는다.")
    if any("…을 이루어 낼" in s.get("expression", {}).get("forms", ())
           or "…을 이뤄 낼" in s.get("expression", {}).get("forms", ()) for s in steps):
        notes.append("‘이루다’의 목적어에는 내가 완성할 변화나 목표를 자연스러운 명사구로 둔다. "
                     "앞에서 붙인 개념 이름이나 ‘…하기’를 그대로 조사에 붙여 끝내지 않는다.")
    return "\n  ".join(notes)


def _opening(step):
    """첫머리의 연결어만 본다. 명시적 주어는 주어 비교에서 따로 본다."""
    frame = (step.get("expression") or {}).get("frame") or ""
    prefix = (step.get("marks") or {}).get("prefix") or ""
    found = _starts().match(frame.removeprefix(prefix))
    if not found or (step.get("tone") or {}).get("subject", "").endswith("로 시작"):
        return ""
    return found[0]


def differences(expected, actual):
    """명확한 관계의 누락과 말투상의 차이를 구별한다. 합쳐 쓴 문장은 어구의 위치로 벌하지 않는다."""
    issues = []
    aligned = len(expected) == len(actual)
    for n, step in enumerate(expected, 1):
        wanted = step.get("expression")
        if not wanted or step.get("adapted_tone"):
            continue
        peers = actual[n-1:n] if aligned else actual
        forms = wanted.get("forms", [])
        seen = [form for s in peers for form in s.get("expression", {}).get("forms", [])]
        label = f"{n}번째 문장 " if aligned else ""
        if move(step) and all(move(s) != move(step) for s in peers):
            issues.append((label + move(step), 2 if move(step) in (NEED, VALUES, MEMBER) else 1))
        if wanted.get("echo") and not any(s.get("expression", {}).get("echo") for s in peers):
            issues.append((label + "첫 문장의 목적을 되받는 마무리", 1))
        if aligned and step["role"] == "question" and peers[0]["role"] == "question":
            # 같은 물음도 격식 있는 반문과 독자에게 부드럽게 건네는 말은 다르게 들린다.
            def closing(s):
                frame = s.get("expression", {}).get("frame", "").rstrip("?？!！")
                hit = _cadence()[2].search(frame)
                return hit[0] if hit else ""
            prompt, answer = closing(step), closing(peers[0])
            if prompt and answer and prompt != answer:
                issues.append((label + f"물음의 끝말(…{prompt}) 대신 …{answer}", 2))
        if aligned and (first := _opening(step)) and first != _opening(peers[0]):
            issues.append((label + f"첫머리 ‘{first}’", 1))
        if not forms:
            continue
        absent = [form for form in forms if form not in seen]
        if absent and (move(step) or len(forms) >= 2 or len(absent[0]) >= 9):
            issues.append((label + "절을 잇는 표현 " + " → ".join(absent), min(2, len(absent))))
        elif aligned and not absent and [f for f in seen if f in forms] != forms:
            issues.append((label + "절의 순서 " + " → ".join(forms), 1))
    return issues
