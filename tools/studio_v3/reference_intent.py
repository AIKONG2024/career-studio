"""문단이 답할 질문과 그 질문을 뒷받침하는 근거를 구분한다.

제목·주장의 단서만으로 실행을 인정하지 않는다. 문단별로 응답이 달라질 수 있는
질문, 문장 위치와 내 기록의 칸만 남긴다. 원문의 단어와 경험 내용은 남기지 않는다.
"""
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

import reference_expression
import reference_style

_FIELDS = ("action", "decision", "verification", "task", "role", "context", "situation",
           "result_qual", "result_metric", "result", "operations", "operation", "insight", "summary")
_DONE = re.compile(r"했|하였|됐|되었|뒀|웠|겼|랐|렸|렀|났|녔|눴|췄|썼|봤|았|었|없어졌|커졌|완료|(?:함|됨|음)(?=$|[\s.,])")
_MENTION = re.compile(
    r"필요|계획|목표|예정|하고자|하려|하기\s*위|할\s*(?:수|방법|예정)|해야|담당|맡았|없음|안\s*함|"
    r"단어|용어|키워드|회의록|문서|자료|강의|주제|항목|교육|방안(?:을|은)|요청"
)
_CAUSE_MENTION = re.compile(r"원인(?:은|이[: ])$")


@lru_cache(maxsize=1)
def dictionary():
    path = Path(__file__).resolve().parents[2] / "방법" / "사전" / "참고글흐름.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _matchers():
    data = dictionary()
    return ({key: (re.compile(item["body"]), re.compile(item["hint"]))
             for key, item in data["intents"].items()},
            {key: re.compile(value) for key, value in data["intent_cues"].items()})


def _clean(text):
    text = unicodedata.normalize("NFC", text or "").strip()
    return text if len(text) <= 960 else text[:480] + " " + text[-480:]


def _signals(text, *, title=False):
    pairs, cues = _matchers()
    text = _clean(text)
    if not text or (not title and cues["not_done"].search(text)):
        return set()
    return {key for key, (body, hint) in pairs.items() if body.search(text) or (title and hint.search(text))}


def _argument(steps):
    """복합 문단에서 어떤 답을 어떤 근거로 내는가. 특정 순서로 문단을 만들지 않는다."""
    roles = [s["role"] for s in steps if s["strong"]]
    if not roles:
        return ""
    has = set(roles)
    personal = bool(has & {"action", "task", "choice", "background", "result", "problem", "verify"})
    if "motive" in has:
        company_value = any(reference_expression.move(s) == reference_expression.VALUES for s in steps)
        return "company_why" if "company" in has or company_value else "job_why"
    if "bridge" in has and roles[-1] != "future":
        return "fit"
    if "future" in has and "claim" in has and not personal:
        return "direction"
    if "future" in has and (personal or has & {"company", "job", "bridge"}):
        return "contribution"
    if "claim" in has and personal:
        if "action" in has or "result" in has:
            return "why_me"
        if roles[-1] == "claim":
            return "origin"
    if "lesson" in has and personal:
        return "lesson"
    if "problem" in has and "choice" in has:
        return "reaction"
    if roles[0] == "result" and "action" in has:
        return "outcome"
    if "job" in has and not personal:
        return "task"
    if "company" in has and not personal:
        return "brief"
    return ""


def _one(keys):
    return next(iter(keys)) if len(keys) == 1 else ""


def analyze(row, steps):
    """소제목, 내세운 주장과 본문 근거를 따로 읽는다. 두 해석이 경합하면 우열을 만들지 않는다."""
    cues = _matchers()[1]
    heading = _signals(row[7], title=True) if len(row) > 7 else set()
    declared, proof, claim_positions = set(), {}, []
    for n, (sentence, step) in enumerate(zip(row[3], steps), 1):
        text = _clean(sentence)
        if step["role"] == "claim" or cues["judgment"].search(text):
            declared.update(_signals(text, title=True))
            claim_positions.append(n)
        if step["side"] in ("experience", "neutral") and n not in claim_positions:
            for key in _signals(text):
                proof.setdefault(key, []).append(n)
    strongest = max(map(len, proof.values()), default=0)
    top = {k for k, indices in proof.items() if len(indices) == strongest}
    # 무엇을 하려 했는지와 실제로 한 일이 다르면 비교할 때 증거 쪽도 독립적으로 본다.
    claim = _one(declared) or _one(heading & proof.keys())
    focus = _one(top & (declared | heading)) or _one(top)
    argument = _argument(steps)
    chosen = focus or claim or _one(heading)
    if argument in ("company_why", "job_why"):
        chosen = ""  # 회사 선택의 이유가 중심인 문단을 역량 사례로 덮지 않는다.
    out = {}
    if argument:
        out["argument"] = argument
    if chosen:
        out["focus"] = chosen
        out["support"] = proof.get(chosen, [])
    if claim and claim in declared:
        out.update(claim=claim, claim_at=claim_positions)
    if argument in ("company_why", "job_why"):
        reasons = [_clean(t) for t, s in zip(row[3], steps) if s["role"] == "motive"]
        if (reasons and all(cues["bare_motive"].match(t) and not cues["reason"].search(t) for t in reasons)
                and not any(s["role"] in ("claim", "bridge", "lesson", "choice") for s in steps)):
            out["bare"] = True
    return out


def describe(intent):
    data = dictionary()
    return data["intents"].get(intent.get("focus")) or data["arguments"].get(intent.get("argument"), {})


def shared_question(part, seq):
    """문항의 명시된 요구를 먼저 읽고, 근거가 약한 문단의 소재를 임의로 정하지 않는다."""
    if part:
        particle = "은" if (ord(part[-1]) - 0xAC00) % 28 else "는"
        return f"{part}{particle} 무엇인가?"
    roles = [s["role"] for s in seq["steps"] if s["strong"]]
    # 말머리와 마무리를 겸하는 문단에서 사건의 구실을 지우지 않는다.
    if "action" in roles and "result" in roles:
        return "내가 무엇을 했고 그 뒤 무엇이 달라졌는가?"
    if "choice" in roles and "action" in roles:
        return "무슨 이유로 그 방법을 택해 어떻게 실행했는가?"
    if "future" in roles:
        # 포부 하나로 끝나는 문단에 앞 문단의 성과를 끌어와 기여 근거로 간주하지 않는다.
        return "앞으로 어떤 일을 어떻게 해 나가려 하는가?"
    if roles:
        from reference_evidence import _QUESTIONS
        for role in reversed(roles):
            if role in _QUESTIONS:
                return _QUESTIONS[role][1]
            if role in ("quote", "question"):
                return "첫머리에서 어떤 생각이나 장면에 눈길을 끄는가?"
            if role == "claim":
                return "어떤 생각을 앞세워 뒤의 사례로 보여 주는가?"
    return ""


def annotate(paragraph, intent):
    """판독 단서가 있을 때만 기존 문장 역할 설명을 문단 질문으로 바꾼다."""
    detail = describe(intent)
    if not detail:
        return
    paragraph["intent"] = dict(intent, name=detail["name"], question=detail["question"])
    paragraph["purpose"] = detail["question"]


def record_positions(source):
    """초안에 쓸 수 있는 경험의 실행·판단을 문장 단위로 색인한다. 결과만으로 원인을 짐작하지 않는다."""
    positions = {}
    pairs, cues = _matchers()
    for (field, n), sentence in _sentences(source).items():
        if (field in ("context", "situation", "summary", "role") or cues["judgment"].search(sentence)
                or cues["not_done"].search(sentence)):
            continue
        for key, (pattern, _) in pairs.items():
            for hit in pattern.finditer(sentence):
                # ‘조율 회의록 정리’, ‘원인을 파악할 계획’처럼 낱말만 지나가는 문장은 제외한다.
                if key == "diagnose" and _CAUSE_MENTION.fullmatch(hit.group()):
                    continue
                tail = sentence[hit.end():hit.end() + 22]
                done = _DONE.search(hit.group() + tail)
                mention = _MENTION.search(hit.group() + tail)
                if done and (not mention or done.start() < mention.start()):
                    positions.setdefault(key, []).append((field, n))
                    break
    return positions


def _sentences(source):
    blocks = source.get("blocks") or {}
    result = {}
    for field in _FIELDS:
        value = blocks.get(field)
        if isinstance(value, str):
            result.update({(field, n): _clean(text) for n, (_, text, question) in
                           enumerate(reference_style._sentences(value), 1) if text and not question})
    return result


def with_emphasis(sequence, note):
    """사용자가 내 문단에 명시한 한 가지 주제만 바꾼다. 경험을 실제로 입증하는지는 별도로 본다."""
    if not note or re.search(r"빼|제외|말고|하지\s*마|쓰지|넣지|아니", note):
        return sequence
    intent = sequence.get("intent") or {}
    focus = _one(_signals(note, title=True))
    if not focus or focus == intent.get("focus") or intent.get("argument") in ("company_why", "job_why"):
        return sequence
    changed = dict(sequence)
    # 원문의 문장 번호는 새 강조점의 증거가 아니다.
    annotate(changed, dict(focus=focus, support=[], requested=True, argument=intent.get("argument", "")))
    return changed


def paragraph_focus(sequence):
    intent = sequence.get("intent") or {}
    return intent.get("focus") if intent.get("support") or intent.get("requested") else None


def evidence_roles(sequence):
    """문단의 질문에 직접 답하는 칸을 첫째로, 문단을 보조하는 칸을 뒤에 둔다."""
    fields = dictionary()["evidence_fields"]
    roles = [step["role"] for step in reversed(sequence["steps"]) if step["strong"]]
    return {role: tuple(fields[role]) for role in roles if role in fields}


def approved_position(source, sequence, field, sentence):
    """승인된 위치라도 읽을 수 있는 칸인지, 이 문단에서 쓸 역할인지 다시 확인한다."""
    if not isinstance(field, str) or type(sentence) is not int or sentence < 1:
        return None
    pair = field, sentence
    text = _sentences(source).get(pair)
    if not text or _matchers()[1]["not_done"].search(text):
        return None
    if any(field in fields for fields in evidence_roles(sequence).values()):
        return pair
    return None


def adapt(slot, positions, labels, *, job_ok, company_ok, future_ok):
    """원문과 조정안을 분리한다. 선택한 자료에서 같은 근거가 보일 때만 그 근거 위치를 지정한다."""
    flow = slot["flow"]
    before = slot["sequence"].get("intent") or {}
    steps = flow["steps"]
    intent = {}
    argument = _argument(steps)
    if argument:
        intent["argument"] = argument
    if (before.get("bare") and before.get("argument") == argument
            and not flow.get("changes")):
        intent["bare"] = True
    if argument == "company_why" and not company_ok:
        intent["argument"] = "job_why"
    if not job_ok and intent.get("argument") in ("company_why", "job_why", "fit", "task", "brief"):
        intent.pop("argument")
    if not future_ok and intent.get("argument") == "contribution":
        intent.pop("argument")
    focus = before.get("focus")
    if focus and any(s["side"] == "experience" or s["role"] == "claim" for s in steps):
        intent["focus"] = focus
        if before.get("requested"):
            intent["requested"] = True
        intent["support"] = [i for i in before.get("support", ())
                             if steps[i - 1]["role"] == slot["sequence"]["steps"][i - 1]["role"]]
        if before.get("claim") == focus:
            intent["claim"] = focus
        matches = positions.get(focus, [])
        basis = slot.get("_evidence_position", matches[0] if matches else None)
        if not basis or basis not in matches:
            intent["transfer"] = True
    else:
        basis = slot.get("_evidence_position")
    if basis:
        field, n = basis
        if field in labels:
            intent["basis"] = f"{labels[field]} {n}번째 문장"
            if not intent.get("transfer"):
                intent["anchored"] = True
    annotate(flow, intent)
    if intent.get("anchored") and "intent" not in flow:
        flow["intent"] = intent


def instruction(slot):
    """참고 글의 질문을 실제로 지지할 수 있는 자료와 연결한다."""
    intent = slot["flow"].get("intent") or {}
    hints = []
    if intent.get("support"):
        hints.append("원문 " + "·".join(map(str, intent["support"])) + "번째 문장이 근거")
    if intent.get("basis"):
        hints.append("내 기록에서 먼저 볼 곳은 ‘" + intent["basis"] + "’")
    if intent.get("transfer"):
        hints.append("같은 역량의 직접 근거가 불분명하다. 질문과 다른 강점으로 돌리지 않는다. "
                     "같은 질문에 대한 답으로 실제로 보일 수 있는 사실을 찾고 모자란 근거는 지어내지 않는다")
    if not slot.get("shared_question") and intent.get("focus") and intent.get("argument"):
        hints.append(dictionary()["arguments"][intent["argument"]]["question"])
    return " · ".join(hints)
