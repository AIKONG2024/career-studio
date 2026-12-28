"""한 편의 문단과 문장 순서를 읽어, 같은 기준으로 작성 전과 후를 비교한다.

반환값에는 원문의 낱말·숫자·회사명·문장 일부도 없다. 주어가 생략된 한국어 문장의
해석은 추정이므로 모호한 곳은 강제하지 않고, 원문과 대조할 자리를 남긴다.
"""
from functools import lru_cache
import re
import unicodedata

import reference_expression
import reference_intent
import reference_marks
from reference_intent import dictionary as _dictionary
import reference_style
import reference_tone


@lru_cache(maxsize=1)
def _rules():
    data = _dictionary()
    return data["roles"], data["links"], {k: re.compile(v, re.I) for k, v in data["cues"].items()}


def _compact(text):
    return re.sub(r"[\s㈜()·]+", "", unicodedata.normalize("NFC", text or "")).casefold()


def _role(sentence, question, *, opening, quoted, company, previous, tone=None):
    """한 문장 안에서 기업의 행동과 지원자의 경험을 구별한다. 지명·고객·현장만으로 회사를 추정하지 않는다."""
    if question:
        return "question", True
    if quoted:
        return "quote", True
    text = unicodedata.normalize("NFC", sentence).strip()
    if not text:
        return "detail", False
    _, _, cues = _rules()
    # 제목을 뺀 문장만 받는다. 검사 분량은 앞뒤로 한정하되 마지막 서술어는 남긴다.
    if len(text) > 640:
        text = text[:320] + " " + text[-320:]
    clue = {key for key, regex in cues.items() if regex.search(text)}
    verb = reference_style._role(text, opening=opening)
    compact = _compact(text)
    named = len(company) >= 2 and company in compact
    organization = named or "company" in clue
    # "고객이 직접 고르는 상품을 운영한다"의 주어는 회사일 수 있다.
    company_subject = "corporate_subject" in clue or (
        named and "direct" in clue and cues["subject_particle"].match(compact.partition(company)[2]))
    personal = "personal" in clue or ("direct" in clue and not company_subject)
    if named and cues["choosing"].search(compact.partition(company)[2]):
        return "motive", True
    if "outlook" in clue and not personal and not ({"background", "action", "task"} & clue):
        return ("company" if organization else "job"), True
    if "work_criterion" in clue and not ({"motive", "future"} & clue):
        return "claim", True
    if {"useful_work", "job_application"} & clue and not ({"motive", "future"} & clue):
        return "bridge", True
    if "connection_end" in clue and ("bridge" in clue or "경험" in text) and (organization or "job" in clue):
        return "bridge", True
    if "motive" in clue and not re.search(r"[을를]\s*지원(?:했|하였|합니)", text):
        return "motive", True
    # 경험으로 문장을 열어도 끝에서 무엇을 확신하는지 말했으면 관점을 밝힌 자리다.
    # '확신'이 들어간 사명·구호나 경험 중 상대의 말을 인용한 곳까지 넓히지 않는다.
    if tone is None:
        tone = reference_tone.read(text)
    if not company_subject and tone.get("ending_form") == "…고 확신하다":
        return "claim", True
    if "future" in clue or verb == "future":
        # '…라는 것입니다'는 판단, '…할 것입니다'는 전망 또는 계획이다.
        end = tone.get("ending")
        if end == "판단을 덧붙임" and not ("action" in clue or "lesson" in clue):
            return "claim", True
        if end == "전망으로 표현" and not personal and (organization or "job" in clue):
            return ("company" if organization else "job"), True
        return "future", True
    if "bridge" in clue and (organization or "job" in clue or "경험" in text or "역량" in text):
        return "bridge", True
    if organization and not personal and "background" not in clue:
        return "company", True
    if "job" in clue and not personal and not ({"background", "action", "task"} & clue):
        return "job", True
    # 역량을 길렀다는 주장은 다음 문장에서 제시할 실행 근거와 구별한다.
    if "ability_claim" in clue and "other_ability" not in clue:
        return "claim", True
    if "specific_task" in clue and "change" not in clue and "lesson" not in clue:
        return "task", True
    if "scene_end" in clue or ("context_end" in clue and not ({"problem", "change"} & clue)):
        return "background", True
    if "applied_learning" in clue and "realization" not in clue:
        return "action", True
    if "lesson" in clue or verb == "reflection":
        return "lesson", True
    # 단위가 붙은 수치만으로 성과라고 단정하지 않는다. 활동 전 현황과 활동 후 측정을 나눈다.
    if "measurement_end" in clue and "prior_period" in clue and "change" not in clue:
        return "background", True
    measured = bool({"measurement_end", "no_recurrence"} & clue and {"later", "next_period"} & clue)
    if "change" in clue or (measured and previous and previous["role"] in ("choice", "action", "verify")):
        return "result", True
    if verb == "choice" or ("choice" in clue and verb not in ("result", "own_action", "action", "process")):
        return "choice", True
    if "result" in clue or verb == "result":
        return "result", True
    if "task" in clue:
        return "task", True
    if (previous and previous["side"] == "company" and not personal and "ongoing" in clue
            and not ({"background", "action", "claim", "problem"} & clue)):
        # 앞 문장의 회사가 계속 주어인 현재형 설명. 사용자 행동으로 분류하지 않는다.
        return previous["role"], False
    if (not personal and "subject_other" in clue and "setting" in clue and "problem" not in clue
            and not ("action_clause" in clue and ("action" in clue or "verify" in clue))):
        # 장소·집단마다 하던 일은 지원자가 선택해 한 행동과 구분한다.
        return "background", True
    if "verify" in clue and "action" not in clue:
        return ("action" if "action_clause" in clue else "verify"), True
    if "problem" in clue and "action" not in clue:
        return "problem", True
    if "action" in clue or verb in ("own_action", "action", "process"):
        return "action", True
    if "claim" in clue or verb == "perspective":
        return "claim", True
    if "background" in clue or "setting" in clue or verb == "scene":
        return "background", True
    if organization or "job" in clue:
        return ("bridge" if personal else "job"), False
    if verb == "motive":
        return "motive", False
    if verb == "observation":
        return "background", False
    if previous and previous["side"] == "company" and not personal:
        return previous["role"], False
    if reference_style._SLOT_CASE.search(text) or personal:
        return "background", False
    return "detail", False


def _link(before, role, sentence=""):
    if not before:
        return "start"
    roles, _, cues = _rules()
    side = roles[role][1]
    if before["role"] == "question":
        return "answer"
    for k in ("contrast", "because", "example", "list_first", "list_last", "parallel", "later"):
        if cues[k].search(sentence[:160]):
            return k
    if role == "result" and cues["time_change"].search(sentence[:160]):
        return "later"
    if before["side"] == "company" and side == "experience":
        return "company_to_experience"
    if before["side"] == "experience" and side == "company":
        return "experience_to_company"
    if role in ("bridge", "future") and before["side"] == "experience":
        return "bridge"
    if role == "motive":
        return "motive"
    if before["side"] in ("stance", "link") and side in ("experience", "company"):
        return "basis"
    if role == "result" and before["role"] in ("action", "verify", "choice"):
        return "result"
    if role == "lesson" and before["side"] == "experience":
        return "lesson"
    if role == "verify" and before["role"] in ("choice", "action"):
        return "test"
    if role in ("action", "choice") and before["role"] == "problem":
        return "response"
    return "continue"


def _step(role, strong, previous, sentence=""):
    roles, links, _ = _rules()
    item = {"role": role, "label": roles[role][0], "side": roles[role][1],
            "link": links[_link(previous, role, sentence)], "strong": strong}
    # 한 문장의 주된 서술과 그 근거를 구별한다. 단순한 포부를 과거 경험의 연결로 인정하지 않는다.
    if sentence:
        cues = _rules()[2]
        if role in ("future", "motive") and any(cues[k].search(sentence) for k in ("bridge", "past_link")):
            item["also"] = "bridge"
        elif role == "task" and (cues["background"].search(sentence) or cues["setting"].search(sentence)):
            item["also"] = "background"
        elif role == "action" and cues["problem"].search(sentence):
            item["also"] = "problem"
    if item.get("also"):
        item["also_label"] = roles[item["also"]][0]
    if sentence and role == "bridge":
        # 직무 접점을 문장의 중심으로 쓰면서 종속절에서 지원 동기나 계획에 답할 수 있다.
        answers = [key for key in ("motive", "future") if cues[key].search(sentence)]
        if answers:
            item["answers"] = answers
    return item


def _paragraph(steps):
    roles = _rules()[0]
    important = [s for s in steps if s["strong"]] or steps
    first, last = important[0], important[-1]
    # 끝 문장 하나로 혼합 문단을 통째로 '사례' 또는 '회사'로 덮지 않는다.
    purpose = roles[last["role"]][2]
    if first["side"] != last["side"] or (
            first["role"] != last["role"] and first["role"] in ("problem", "result", "question", "choice")):
        purpose = first["label"] + "에서 출발해 " + purpose
    elif first["role"] != last["role"] and first["side"] == last["side"] == "experience":
        purpose = first["label"] + "부터 짚고 " + purpose
    # 중간에 주체가 바뀌었다가 돌아오면 단일 주제 문단과 구별한다.
    if first["side"] == last["side"] == "experience" and any(s["side"] == "company" for s in important):
        purpose = "내 경험 사이에 회사 과제를 짚고 " + roles[last["role"]][2]
    elif first["side"] == last["side"] == "company" and any(s["side"] == "experience" for s in important):
        purpose = "회사 과제에 내 경험을 비춰 보고 " + roles[last["role"]][2]
    if last.get("also") == "bridge":
        purpose = "해 본 일을 근거로 " + roles[last["role"]][2]
    result = {"purpose": purpose, "transition": steps[0]["link"], "steps": steps}
    if voice := " / ".join(filter(None, (reference_marks.summary(steps), reference_expression.summary(steps),
                                         reference_tone.summary(steps)))):
        result["tone"] = voice
    return result


def _connect_evidence(previous, paragraph):
    """접속어가 없어도 결과까지 밝힌 두 논거의 초점이 바뀌면 그 차이를 보여 준다."""
    if not previous or paragraph["transition"] != _rules()[1]["continue"]:
        return
    before, after = (p.get("intent") or {} for p in (previous, paragraph))
    if (before.get("focus") == after.get("focus") or
            any(not goal.get("support") or goal.get("transfer") for goal in (before, after))):
        return
    if all(p["steps"][-1]["role"] == "result" for p in (previous, paragraph)):
        # 원문에 없던 접속어나 시간·인과관계를 쓰도록 요구하지 않는다.
        paragraph["transition"] = before["name"] + " → " + after["name"]


def _enumeration_starts(rows):
    """쉼표 없는 ‘먼저’는 뒤에서 열거를 닫을 때만 읽는다. 한 열거에는 첫 문단이 하나다."""
    cues = _rules()[2]
    starts = set()
    candidate = None
    for i, row in enumerate(rows):
        opening = row[3][0] if row[3] else ""
        if cues["list_first"].search(opening):
            starts.add(i)
            candidate = None
        elif cues["list_candidate"].search(opening):
            candidate = i
        elif cues["list_last"].search(opening) and candidate is not None:
            starts.add(candidate)
            candidate = None
    return starts


def without_prefix(sentence, marks):
    """'-저는'처럼 기호를 붙여 써도 문장 첫 주어와 이음말을 읽는다."""
    prefix = (marks or {}).get("prefix", "")
    return sentence.removeprefix(prefix.rstrip()).lstrip() if prefix else sentence


def read(rows, company="", *, recorded_role=None):
    """reference_style에서 문단·제목·인용·소수점 경계를 한 번만 정한다."""
    previous = None
    result = []
    company = _compact(re.sub(r"주식회사|\(주\)", "", company or ""))
    rows = list(rows)
    starts = _enumeration_starts(rows)
    links = _rules()[1]
    for i, row in enumerate(rows):
        text, _, _, sentences, questions = row[:5]
        steps = []
        notation = list(reference_marks.annotated(text))
        for j, (sentence, question) in enumerate(zip(sentences, questions)):
            marks, phrase = notation[j] if j < len(notation) else ({}, "")
            sentence = without_prefix(sentence, marks)
            quote = not sentence.strip() and len(sentences) == 1 and reference_style._HEADING_QUOTE.match(text)
            tone = reference_tone.read(sentence, question)
            role, strong = _role(sentence, question, opening=i == j == 0, quoted=quote,
                                 company=company, previous=steps[-1] if steps else None, tone=tone)
            ability = role == "claim" and bool(_rules()[2]["ability_claim"].search(sentence[-320:]))
            expression = reference_expression.read(sentence, company=company, question=question, ability=ability)
            if specific := reference_expression.role(expression):
                role, strong = specific, True
            if recorded_role and role in ("background", "detail"):
                field_role = recorded_role(i, sentence)
                # '처음 온 사람도 …', '다음 방문 때 …'는 배경처럼 열어도 실제로는 행동 이후의 결과일 수 있다.
                if field_role and (not strong or (j and field_role == "result" and not _rules()[2]["prior_period"].search(sentence))):
                    role, strong = field_role, True
            previous = _step(role, strong, previous, sentence)
            if marks:
                previous["marks"] = marks
            if expression:
                previous["expression"] = expression
            if tone:
                previous["tone"] = tone
            reference_expression.annotate(phrase, previous)
            if j == 0 and i in starts and previous["link"] != links["answer"]:
                previous["link"] = links["list_first"]
            steps.append(previous)
        if steps:
            reference_expression.connect(steps, sentences)
            paragraph = _paragraph(steps)
            reference_intent.annotate(paragraph, reference_intent.analyze(row, steps))
            _connect_evidence(result[-1] if result else None, paragraph)
            result.append(paragraph)
    return result


def describe(answer, company=""):
    return read(reference_style.read_structure(answer)[1], company)


def _available(source):
    """원문·수치 값 없이 확인할 수 있는 근거의 종류만 고른다. 비공개 자료는 호출 전에 빠진다."""
    blocks = source.get("blocks") or {}
    def has(*keys):
        return any(isinstance(blocks.get(k), str) and blocks[k].strip() for k in keys)

    present = {
        "background": has("context", "situation", "summary", "task"),
        "problem": has("context", "situation", "task", "constraint", "problem"),
        "task": has("task", "role", "contribution"),
        "choice": has("decision"), "action": has("action"),
        "verify": has("verification") or bool(_rules()[2]["verify"].search(str(blocks.get("action", "")))),
        "result": has("result", "result_qual", "result_metric", "operations", "operation") or any(
            n.get("checked") == "확인됨" and n.get("public") in ("", None, "그대로 써도 됨") and n.get("value")
            for n in source.get("numbers") or [] if isinstance(n, dict)),
        "lesson": has("insight"),
    }
    return [k for k, yes in present.items() if yes]


def _flow(steps):
    """같은 역할이 여러 번 이어져도 몇 번째 문장인지 드러나게 한다."""
    return " → ".join("·".join(dict.fromkeys(x for x in (s["label"], s.get("also_label"),
                                                          *s.get("include", [])) if x)) for s in steps)


def adapt(slots, *, sources, company_ok, job_ok, future_ok, opening="", field_labels=None):
    """보존하는 문장의 순서를 정하고 근거가 없는 자리만 바꾼다. 이미 생략한 문단은 다시 붙이지 않는다."""
    previous = None
    relink = True
    kept = []
    lessons = set()
    indexed = {}
    # 순번마다 배정한 카드를 그대로 받는다. 동명 경험을 제목으로 다시 찾지 않는다.
    for slot, source in zip(slots, sources):
        seq = slot.get("sequence")
        if not seq or slot["action"] not in ("fill", "replace"):
            relink = True
            continue
        available = _available(source)
        owner = source.get("id") or id(source)
        steps = []
        changed = []
        for j, step in enumerate(seq["steps"]):
            role = original = step["role"]
            custom_start = bool(not kept and not j and opening)
            if custom_start:
                # 사용자가 첫 문장 방식을 직접 바꾸면 그 자리는 원문 일치 검사의 대상이 아니다.
                role = "detail"
            elif role in ("company", "job") and not company_ok:
                role = "job" if job_ok else "claim"
            elif role == "future" and not future_ok:
                role = "bridge" if job_ok else "claim"
            elif role in ("bridge", "motive") and not job_ok:
                role = "claim"
            elif role in ("result", "lesson") and (role not in available or (role == "lesson" and owner in lessons)):
                # 한 카드의 같은 교훈을 다음 사례에 다시 쓰거나 없는 성과를 만들지 않는다.
                role = next((k for k in ("result", "verify", "action", "choice", "task", "background") if k in available), "detail")
            if role == "lesson" and step["strong"]:
                lessons.add(owner)
            if role != original:
                changed.append(step["label"] + " 대신 " + ("고른 첫머리" if opening and not kept and not j
                                                        else _rules()[0][role][0]))
            if role != original or custom_start:
                item = _step(role, role != "detail" and step["strong"], previous)
                if not custom_start and (prefix := (step.get("marks") or {}).get("prefix")):
                    item["marks"] = {"prefix": prefix}
                if step.get("tone"):
                    item["tone"] = {"level": step["tone"]["level"]}
                    item["adapted_tone"] = True
            else:
                item = step.copy()
                if relink:
                    item["link"] = _rules()[1][_link(previous, role)]
            if not job_ok and item.get("also") == "bridge":
                item.pop("also", None)
                item.pop("also_label", None)
            # 전달 가능한 카드의 실제 칸만 가리킨다. 칸의 원문이나 값은 전개 정보에 넣지 않는다.
            if field_labels and item["side"] == "experience":
                blocks = source.get("blocks") or {}
                keys = _dictionary()["evidence_fields"].get(role, ())
                basis = [field_labels[key] for key in keys if key in field_labels
                         and isinstance(blocks.get(key), str) and blocks[key].strip()]
                if basis:
                    item["basis"] = basis[:2]
            steps.append(item)
            relink = role != original
            previous = item
        slot["flow"] = _paragraph(steps)
        slot["flow"]["changes"] = list(dict.fromkeys(changed))
        slot["flow"]["evidence"] = [_rules()[0][k][0] for k in available]
        if owner not in indexed:
            indexed[owner] = reference_intent.record_positions(source)
        reference_intent.adapt(slot, indexed[owner], field_labels or {}, job_ok=job_ok,
                               company_ok=company_ok, future_ok=future_ok)
        _connect_evidence(kept[-1]["flow"] if kept else None, slot["flow"])
        kept.append(slot)
    return kept


def include_answers(kept, *, motive, future, same_question=False):
    """묻는 내용은 빠뜨리지 않되 회사·직무 선택을 계획으로 보여 준 문단을 결론형으로 바꾸지 않는다."""
    steps = [s for slot in kept for s in slot["flow"]["steps"]]
    for required, role, candidates in (
        (motive, "motive", ("claim", "bridge", "job", "company")),
        (future, "future", ("bridge", "job", "claim", "motive")),
    ):
        if not required or any(role in (s["role"], s.get("also"), *s.get("answers", ())) for s in steps):
            continue
        if role == "motive" and same_question and future and any(s["role"] == "future" for s in steps):
            # 한 편을 그 글의 실제 문항에 맞춰 옮길 때만 적용한다. 사라진 지원 이유를 면제하지 않는다.
            original = [step for slot in kept for step in slot["sequence"]["steps"]]
            subject = next((s for group in (("company", "job"), ("claim", "lesson"))
                            for s in steps if s["role"] in group and s["strong"]), None)
            if (subject and any(s["role"] == "future" for s in original)
                    and not any(s["role"] == "motive" for s in original)):
                subject["implicit_motive"] = "회사·직무" if subject["side"] == "company" else "내 관점"
                continue
        ordered = steps if role == "motive" else steps[::-1]
        fit = next((s for kind in candidates for s in ordered if s["role"] == kind), None)
        if fit:
            fit.setdefault("include", []).append(_rules()[0][role][0])


def instruction(kept):
    """선택한 한 편의 순서와 이음을 설명한다. 숨은 기본 목차는 만들지 않는다."""
    if not kept:
        return ""
    import prose_guide
    guide = prose_guide.form()
    lines = ["[문단의 목적과 문장별 근거 순서]", guide["reference_reading"], guide["reference_sequence"]]
    hints = {_rules()[1][key]: value for key, value in _dictionary()["link_instructions"].items()}
    if any(s["flow"].get("tone") for s in kept):
        lines.append(reference_tone.GUIDE)
    assigned_tasks = set()
    for n, slot in enumerate(kept, 1):
        flow = slot["flow"]
        detail = []
        for j, step in enumerate(flow["steps"], 1):
            link = step["link"]
            qualifier = "추정" if not step["strong"] else ""
            if step.get("also"):
                qualifier = _rules()[0][step["also"]][0] + "도 포함"
            extra = "·".join(x for x in (link if j > 1 and link != _rules()[1]["continue"] else "", qualifier) if x)
            if link in hints:
                extra = "·".join(filter(None, (extra, hints[link])))
            note = "·".join(step.get("include") or [])
            if step.get("implicit_motive"):
                subject = "이 회사나 직무의 구체적인 일" if step["implicit_motive"] == "회사·직무" else "내 경험을 거쳐 갖게 된 생각"
                note = (f"{subject}과 내가 하려는 일을 이어 지원한 이유가 드러나게 쓴다. "
                        "지원 이유를 따로 선언하는 문장을 더하거나 원래 서술어를 바꾸지 않는다")
            if step["role"] == "task" and slot.get("source_title"):
                if slot["source_title"] in assigned_tasks:
                    extra = "·".join(filter(None, (extra, "같은 경험에서 내가 맡은 세부 범위와 역할 분담을 서술. 공동 작업은 기록에 있을 때만")))
                else:
                    extra = "·".join(filter(None, (extra, "기록에서 내가 책임진 범위")))
                assigned_tasks.add(slot["source_title"])
            if note and not step.get("implicit_motive"):
                if step["role"] == "bridge":
                    note = (f"{note}도 이 자리에 담는다. 앞서 실제로 한 행동과 지원 직무의 과제를 한 문장 안에서 "
                            "직접 비교하고, 두 일에서 맞닿은 지점을 서술한다. 지원했다는 말이나 포부만으로 대체하지 않는다")
                elif step["role"] == "claim":
                    note = f"{note}가 드러나게 쓰되 문장은 내가 중요하게 여기는 구체적인 기준을 밝히며 끝낸다"
                else:
                    note = f"{note}도 여기에 담되, 중심과 끝은 {step['label']}"
            if step["role"] == "bridge" and not note:
                if j > 1 and any(s["side"] == "experience" for s in flow["steps"][:j - 1]):
                    note = ("이 문단에서 방금 다룬 업무나 배운 기술이 지원 직무의 어떤 일에 왜 도움이 되는지 밝힌다. "
                            "다른 사례의 교훈으로 넘기지 않는다")
                else:
                    note = "앞의 경험과 이 회사의 실제 과제가 만나는 지점을 말한다. 다른 문단에서 이미 말한 연결이나 포부는 되풀이하지 않는다"
            if step["role"] == "background" and not step["strong"]:
                extra = "·".join(filter(None, (extra, "상황인지 구체적인 행동인지 원문에서 읽고, 내 경험의 대응하는 사실을 배치")))
            elif step["role"] == "background":
                repeated = j > 1 and flow["steps"][j - 2]["role"] == "background"
                situation = ("앞서 말한 때·장소의 사정이나 제약을 구체화" if repeated
                             else "상황 기록에서 확인한 시점·장소나 당시 여건. 맡은 일과 결과는 각각 지정된 자리에서")
                extra = "·".join(filter(None, (extra, situation)))
            if step.get("basis"):
                extra = "·".join(filter(None, ("배정 카드 ‘" + " / ".join(step["basis"]) + "’", extra)))
            detail.append(f"{j} {step['label']}" + (f"({extra})" if extra else "")
                          + (f"〔{note}〕" if note else ""))
        lines.append(f"{n}문단 · {flow['transition']} · {flow['purpose']} / " + " → ".join(detail))
        if flow.get("tone"):
            lines.append(f"  {n}문단 말투 · " + flow["tone"])
        if writing := reference_expression.guide(flow["steps"]):
            lines.append("  " + writing)
        if hint := reference_intent.instruction(slot):
            lines.append(f"  참고 글 {slot.get('index', n)}문단 · " + hint)
        if flow["changes"]:
            lines.append("  조정 " + ", ".join(flow["changes"]))
    return "\n".join(lines)
