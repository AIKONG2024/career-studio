"""원래 문단의 질문과 내 경험 카드의 근거를 이 Mac에서 견준다."""

from collections import defaultdict
from dataclasses import dataclass, replace
import re

import ai_guides
import cover_prompt
import reference_fit
import reference_intent
import reference_sequence
import reference_style


_QUESTIONS = {
    "background": ("상황", "어떤 상황에서 시작한 일인가요?", "일이 시작된 상황과 그때 맡은 일을 알려 주세요.", "context"),
    "problem": ("문제·제약", "어떤 문제나 제약에 대응해야 했나요?", "그때 해결해야 했던 문제나 지켜야 했던 제약이 무엇이었나요?", "context"),
    "task": ("내 역할", "어디까지 직접 맡았나요?", "함께한 사람들의 일 가운데 직접 맡은 범위는 어디까지였나요?", "context"),
    "choice": ("판단 기준", "어떤 기준으로 대응 방법을 골랐나요?", "고려한 방법 중 무엇을 어떤 이유로 골랐나요?", "decision"),
    "action": ("직접 한 행동", "그 상황에서 직접 무엇을 했나요?", "그때 직접 한 일을 대상과 방법이 드러나게 알려 주세요.", "action"),
    "verify": ("확인 방법", "무엇을 어떻게 확인했나요?", "무엇을 비교하거나 점검했고, 어떤 기준으로 확인했나요?", "action"),
    "result": ("행동 뒤 확인한 변화", "직접 한 일 뒤 실제로 무엇이 달라졌나요?", "직접 한 일 뒤에 달라진 점을 무엇으로 확인했나요? 수치가 없다면 관찰한 장면을 알려 주세요.", "result_qual"),
    "operation": ("이후 사용·유지", "바꾼 방법이 이후에도 쓰였나요?", "바꾼 방법을 이후에 누가 어떻게 쓰거나 유지했나요?", "result_qual"),
    "lesson": ("경험에서 얻은 기준", "이 경험으로 일하는 기준이 어떻게 달라졌나요?", "이 일을 겪고 다음에 비슷한 일을 할 때 적용하게 된 기준이 있나요?", "insight"),
    "distinct": ("별도 경험", "이 문단은 어떤 별도 경험으로 뒷받침할 수 있나요?", "앞 사례와 다른 일 중 이 문단의 질문에 답할 수 있는 경험이 있나요? 당시 맡은 일과 직접 한 행동을 알려 주세요.", "summary"),
    "repeat": ("별도로 확인한 근거", "앞서 쓴 일과 구분되는 근거가 있나요?", "같은 경험에서 이 문단에 따로 보여 줄 행동이나 관찰한 결과가 있나요?", "action"),
}
_PRIORITY = ("operation", "result", "verify", "choice", "action", "lesson", "problem", "task", "background")
_ONCE = {"choice", "action", "verify", "result", "operation", "lesson"}
_FOCUS_FIELDS = {
    "choice": ("decision", "action"),
    "diagnose": ("action", "verification", "decision"),
    "knowledge": ("action", "verification", "insight"),
    "operation": ("operations", "operation", "result", "result_qual", "result_metric", "action"),
    "verify": ("verification", "action"),
}
_LABELS = dict(cover_prompt.SOURCE_LABELS, role="내 역할", result="결과 기록", result_metric="변화와 확인된 수치",
               decision="판단 이유", action="직접 한 일", insight="배운 점", operation="이후 운영 기록",
               operations="이후 운영 기록", situation="상황", constraint="제약", problem="문제",
               contribution="내 역할", numbers="확인된 결과 수치")
_RESULT_PREFIX = re.compile(r"^(?:(?:그\s*결과|결과적으로|이로써|이로\s*인해|결국|덕분에)[,\s]*)+")
_OUTCOME_NOTE = re.compile(
    r"(?:감소|증가|향상|개선|완화|단축|절감|해소|채택|선정|수상|정착|유지|재발\s*없음|미발생|없어짐)"
    r"(?:\s*(?:함|됨|했음|되었음|됐음))?$"
)
_INTENT_ONLY = re.compile(
    r"^(?:목표|예상|계획|기대|가정|추정)(?:는|은|:|\s)|"
    r"(?:목표|예정|계획|기대|가정|추정)(?:임|함|이다|입니다|했다|[했였]습니다)?$|하기\s*위해$|"
    r"(?:수\s*있|것으로\s*보인)(?:다|습니다|어요)$"
)
_OPERATED = re.compile(r"유지(?:했|됐|되었)|(?:이후|그 뒤|계속|매주|매일|정기적).{0,50}(?:썼|사용했|운영했|활용했|적용했)")
_NUMBER = re.compile(r"(?<!\d)\d[\d,]*(?:\.\d+)?")
_MEASURED_CHANGE = re.compile(r"\d[\d,.]*\s*(?:%p?|[가-힣]+)?\s*(?:→|->)\s*\d[\d,.]*")
_COMPANY_KINDS = {"company_bridge", "motive"}
_COMPANY_ARGUMENTS = {"company_why", "job_why", "fit", "brief", "task"}


@dataclass(frozen=True)
class _Need:
    index: int
    case: int
    kind: str
    source_id: str
    question: str
    roles: tuple = ()
    focus: str = ""


def _need(slot, shape, question_focus, dictionary, *, asks_company, asks_future):
    seq = slot.get("sequence") or {}
    intent = seq.get("intent") or {}
    steps = [step for step in seq.get("steps", ()) if step.get("strong")]
    roles = {step.get(key) for step in steps for key in ("role", "also")}
    roles.update(answer for step in steps for answer in step.get("answers", ()))
    argument = intent.get("argument")
    original_kind = slot.get("slot_kind") or shape.get("slot_kind")
    closing = shape.get("closing_cue")
    if closing == "이후 운영·유지로 닫음":
        roles.add("operation")
    elif closing in ("수치·성과 확인으로 닫음", "전후 상태 변화로 닫음"):
        roles.add("result")
    personal = tuple(role for role in _PRIORITY if role in roles)
    index, case = slot["index"], slot.get("case_no") or 0
    shared = slot.get("shared_question")
    source_id = slot.get("source_id") or ""

    if asks_future and "future" in roles and (
            original_kind == "future_close" or not personal or argument == "contribution"):
        return _Need(index, case, "future", "", shared or "입사 후 어떤 과제를 맡아 무엇부터 할 계획인가요?")
    if (asks_company and roles & {"company", "job", "bridge", "motive"}
            and (original_kind in _COMPANY_KINDS or not personal or argument == "company_why")):
        detail = dictionary["arguments"].get(argument) or dictionary["arguments"]["fit"]
        return _Need(index, case, "company", "", shared or detail["question"])
    if not personal:
        return None
    # 결과나 회고만 쓰는 이어지는 문단에서 앞의 행동을 새로 요구하지 않는다.
    focus = intent.get("focus") or question_focus
    if focus not in dictionary["intents"] or (
        focus != "operation" and not set(personal) & {"action", "choice", "verify", "task"}
    ):
        focus = ""
    strongest = next((role for role in personal if role not in {"background", "problem", "task"}), personal[0])
    detail = dictionary["intents"].get(focus) or (
        dictionary["arguments"].get(argument) if argument not in _COMPANY_ARGUMENTS else None
    )
    return _Need(index, case, "experience", source_id,
                 shared or (detail["question"] if detail else _QUESTIONS[strongest][1]), personal, focus)


def _cards(rows):
    return {row["id"]: row for row in rows if isinstance(row, dict)
            and isinstance(row.get("id"), str) and row["id"] and row.get("kind", "experience") == "experience"}


def _actual(sentence, cues):
    return not (_INTENT_ONLY.search(sentence) or (
        cues["not_done"].search(sentence) and not reference_sequence._rules()[2]["no_recurrence"].search(sentence)
    ))


def _operating(sentence, role):
    return role not in ("future", "choice", "claim") and (
        "operation" in reference_intent._signals(sentence) or
        bool(_OPERATED.search(sentence))
    )


def _result(sentence, field, verified, cues):
    """결과 칸에 실행·예상·기준 시점만 적은 경우는 결과로 세지 않는다."""
    observed = _RESULT_PREFIX.sub("", sentence)
    if cues["prior_period"].search(observed) and not (cues["change"].search(observed) or cues["time_change"].search(observed)):
        return False
    numbers = _numeric_values(observed)
    if numbers and not numbers <= verified:
        return False
    role, _ = reference_sequence._role(observed, False, opening=False, quoted=False, company="", previous=None)
    if role == "result" or cues["no_recurrence"].search(observed):
        return True
    if field not in (*reference_fit._RESULT_FIELDS, "numbers", "operation", "operations"):
        return False
    return bool(_OUTCOME_NOTE.search(observed) or _operating(observed, role) or (
        field == "result_metric" and len(numbers) >= 2 and _MEASURED_CHANGE.search(observed)
    ) or (
        numbers and cues["measurement_end"].search(observed) and cues["next_period"].search(observed)
    ))


def _numeric_values(text):
    return {value.replace(",", "") for value in _NUMBER.findall(text)}


def _evidence(card):
    """칸의 문장 위치만 남겨 같은 행동 한 줄을 여러 논거로 세지 않는다."""
    blocks = card.get("blocks") or {}
    _, intent_cues = reference_intent._matchers()
    cues = reference_sequence._rules()[2]
    base_fields = reference_intent.dictionary()["evidence_fields"]
    numbers = [row for row in card.get("numbers") or () if isinstance(row, dict)
               and row.get("checked") == "확인됨" and row.get("public") in ("", None, "그대로 써도 됨")
               and reference_fit._has_note(row.get("value"))]
    verified = set().union(*(_numeric_values(row["value"]) for row in numbers))
    roles, available, sentences = defaultdict(list), set(), {}
    outcome_values = set()
    indexed = reference_intent.record_positions(card)
    actions = {position for positions in indexed.values() for position in positions if position[0] == "action"}
    for field in _LABELS:
        value = blocks.get(field)
        if not reference_fit._has_note(value):
            continue
        for n, (_, text, _) in enumerate(reference_style._sentences(value), 1):
            if not _actual(text, intent_cues):
                continue
            pos = field, n
            sentences[pos] = " ".join(text.split())
            recognized, _ = reference_sequence._role(text, False, opening=False, quoted=False, company="", previous=None)
            if field in ("context", "situation"):
                roles["background"].append(pos)
            if field in ("problem", "constraint") or (
                    field in (*base_fields["problem"], "situation") and cues["problem"].search(text)):
                roles["problem"].append(pos)
            if field in ("role", "task", "contribution") or (field in base_fields["task"] and cues["task"].search(text)):
                roles["task"].append(pos)
            if field == "decision" and recognized not in ("future", "claim", "result"):
                roles["choice"].append(pos)
            is_action = recognized in ("action", "verify") or (
                recognized == "result" and cues["action"].search(text))
            if field == "action" and (is_action or pos in actions):
                roles["action"].append(pos)
            if (field == "verification" and recognized not in ("future", "claim")
                    or field == "action" and (recognized == "verify" or pos in indexed.get("verify", ()))):
                roles["verify"].append(pos)
            outcome = _result(text, field, verified, cues)
            if outcome:
                roles["result"].append(pos)
                outcome_values.update(_numeric_values(text))
            if outcome and _operating(text, recognized):
                roles["operation"].append(pos)
            if field == "insight" and recognized not in ("future", "result"):
                roles["lesson"].append(pos)
            if outcome or any(positions[-1] == pos for key, positions in roles.items()
                              if key in ("action", "verify", "choice", "lesson") and positions):
                available.add(pos)
    for n, row in enumerate(numbers, 1):
        meaning = row.get("meaning")
        values = _numeric_values(row["value"])
        if (values - outcome_values and reference_fit._has_note(meaning) and _actual(meaning, intent_cues)
                and (_result(meaning, "numbers", verified, cues) or cues["next_period"].search(meaning))):
            pos = "numbers", n
            roles["result"].append(pos)
            sentences[pos] = " ".join(meaning.split())
            outcome_values.update(values)

    # 이전 카드에서 남은 결과 칸과 별도 운영 칸도 같은 사전으로 판단한다.
    for field in ("result", "result_metric", "operations", "operation"):
        value = blocks.get(field)
        if not reference_fit._has_note(value):
            continue
        for n, (_, text, _) in enumerate(reference_style._sentences(value), 1):
            for focus in reference_intent._signals(text):
                indexed.setdefault(focus, []).append((field, n))
    focus_proof = {}
    if roles["operation"]:
        indexed["operation"] = roles["operation"]
    for focus, positions in indexed.items():
        fields = _FOCUS_FIELDS.get(focus, ("action", "verification"))
        eligible = roles["operation"] if focus == "operation" else available
        focus_proof[focus] = [p for p in positions if p in eligible and p[0] in fields]
    return roles, focus_proof, sentences


def _match(evidence, need, seen):
    roles, proof, sentences = evidence
    chosen, missing = {}, []
    focus = proof.get(need.focus, ())
    if need.focus:
        anchor = next((pos for pos in focus if sentences[pos] not in seen["proof"]), None)
        if anchor:
            chosen["proof"] = anchor
        else:
            missing.append("repeat" if focus else "focus")
    for role in need.roles:
        options = roles.get(role, ())
        preferred = chosen.get("proof")
        pos = preferred if preferred in options and sentences[preferred] not in seen[role] else next(
            (p for p in options if sentences[p] not in seen[role]), None)
        if pos:
            chosen[role] = pos
        else:
            missing.append("repeat" if options else role)
    return chosen, list(dict.fromkeys(missing))


def _remember(chosen, seen, evidence):
    sentences = evidence[2]
    for role, pos in chosen.items():
        if role == "proof" or role in _ONCE:
            seen[role].add(sentences[pos])
            if role in ("choice", "action", "verify"):
                seen["proof"].add(sentences[pos])


def _basis(chosen):
    labels = list(dict.fromkeys(_LABELS[field] for field, _ in chosen.values()))
    return " · ".join(labels[:3])


def _row(need, *, has=False, basis="", missing=(), ask="", candidates=(), field=""):
    row = dict(index=need.index, kind=need.kind, question=need.question,
               state="covered" if has else "recommend" if candidates else "ask", source_id=need.source_id,
               basis=basis, missing=list(missing), ask=ask, candidates=list(candidates))
    if field and need.kind == "experience":
        row["field"] = field
    return row


def _material_row(fit, need):
    if need.kind == "future":
        has = fit.get("has_future", False)
        basis, missing = "직접 적은 입사 후 계획", "입사 후 맡고 싶은 과제와 첫 실행"
        ask = "입사 후 먼저 맡고 싶은 과제는 무엇인가요? 그 일을 시작할 때 무엇부터 하실 계획인가요?"
    else:
        has = fit.get("has_company", False)
        basis, missing = "고른 회사 자료·공고 근거", "회사·직무의 구체적 과제"
        ask = "공고나 회사 자료에서 이 문단에 연결할 구체적인 과제나 회사의 선택을 한 가지 알려 주세요."
    return _row(need, has=has, basis=basis if has else "", missing=() if has else (missing,), ask="" if has else ask)


def _accepts(evidence, needs, *, allow_gap=False):
    seen = defaultdict(set)
    for need in needs:
        chosen, missing = _match(evidence, need, seen)
        if missing and not (allow_gap and missing == ["result"] and "proof" in chosen):
            return False
        _remember(chosen, seen, evidence)
    return True


def _alternatives(need, pool, used, *, as_lead, preserve, linked, dictionary, allow_partial):
    # 문단과 문항에 함께 쓸 수 있는 구체적인 근거가 잡힐 때만 카드를 띄운다.
    alternatives, partial = [], []
    for sid in sorted(pool, key=lambda sid: (sid not in linked, sid)):
        if sid in used:
            continue
        evidence = pool[sid]
        chosen, missing = _match(evidence, need, defaultdict(set))
        name = dictionary["intents"][need.focus]["name"]
        # 실제 행동은 분명하지만 결과를 적지 않은 카드는, 더 온전한 후보가 없을 때만 제안한다.
        if allow_partial and missing == ["result"] and "proof" in chosen and (
                not as_lead or _accepts(evidence, preserve, allow_gap=True)):
            partial.append(dict(source_id=sid, reason=f"{name} 근거 · {_basis(chosen)}. 결과는 직접 적어 주세요.",
                                action="lead" if as_lead else "add"))
        if missing or (as_lead and not _accepts(evidence, preserve)):
            continue
        alternatives.append(dict(source_id=sid, reason=f"{name} 근거 · {_basis(chosen)}",
                                 action="lead" if as_lead else "add"))
        if len(alternatives) == 2:
            break
    alternatives = alternatives or partial[:1]
    used.update(item["source_id"] for item in alternatives)
    return alternatives


def _reorder(need, active, selected, used, primary, needs, dictionary, single):
    """이미 고른 카드끼리 바꿀 수 있으면 다른 기록을 더 요청하지 않는다."""
    if not active or not primary:
        return []
    required = primary if not single else [n for n in needs if n.kind == "experience"]
    for sid, evidence in selected.items():
        if sid == active or sid in used or not _accepts(evidence, required):
            continue
        # 이미 잘 맞은 뒤쪽 문단을 희생하는 교환은 제시하지 않는다.
        displaced = [n for n in needs if n.kind == "experience" and n.source_id == sid and n.case > 1]
        if not single and any(_accepts(evidence, [n]) and not _accepts(selected[active], [n]) for n in displaced):
            continue
        matched, missing = _match(evidence, need, defaultdict(set))
        if not missing and "proof" in matched:
            used.add(sid)
            name = dictionary["intents"][need.focus]["name"]
            return [dict(source_id=sid, action="move", reason=f"이미 고른 경험 · {name} 근거 · {_basis(matched)}")]
    return []


def _follow_up(need, matched, missing, dictionary, *, single):
    primary = missing[0]
    if primary == "focus":
        name = dictionary["intents"][need.focus]["name"]
        label = f"{name} 근거"
        field = "decision" if need.focus == "choice" else "result_qual" if need.focus == "operation" else "action"
        ask = "그때 어떤 일을 직접 했고 무엇을 확인했나요?"
    else:
        label, _, ask, field = _QUESTIONS[primary]
        if primary == "distinct" and need.focus:
            ask = "앞 사례와 다른 경험 중 다음 질문에 답할 수 있는 일이 있나요? " + need.question
        elif primary == "repeat" and ("proof" in matched or not need.focus):
            role = next((role for role in need.roles if role not in matched), None)
            if role:
                _, _, ask, field = _QUESTIONS[role]
                ask = "앞 문단에서 쓴 근거와 구분해 주세요. " + ask
    if single:
        ask = "대표 경험 한 가지 안에서 답해 주세요. " + ask
    labels = [label]
    for gap in missing[1:]:
        name = dictionary["intents"][need.focus]["name"] if gap == "focus" else _QUESTIONS[gap][0]
        labels.append(name)
    return labels, ask, field


def recommend(fit, selected, candidates, *, question="", lead_id="", linked_ids=()):
    """GET 화면의 근거 안내. 문단 계약·카드·입력 자료는 수정하지 않는다."""
    if not fit.get("slots"):
        return {"rows": []}
    dictionary = reference_intent.dictionary()
    chosen = _cards(selected)
    by_id = {sid: _evidence(card) for sid, card in chosen.items()}
    shapes = {p["index"]: p for p in (fit.get("dna") or {}).get("paragraphs", ()) if "index" in p}
    question = fit.get("reference_question") or question
    question_signals = reference_intent._signals(question, title=True)
    question_focus = next(iter(question_signals)) if len(question_signals) == 1 else ""
    asks_company = fit.get("asks_company")
    if asks_company is None:
        asks_company = not ai_guides.is_blank_cover_title(question) and cover_prompt.asks_company(
            question, ai_guides.detect_question_types(question))
    asks_future = fit.get("asks_future", bool(reference_fit._FUTURE.search(question)))
    needs = [need for slot in fit.get("slots", ()) if slot.get("index") and (
        need := _need(slot, shapes.get(slot["index"], {}), question_focus, dictionary,
                      asks_company=asks_company, asks_future=asks_future)
    )]
    single = fit.get("single_case_question", False)
    # 한 카드 안에서도 문단별로 다른 행동과 결과가 분명하면 그 배정을 그대로 쓴다.
    # 여러 경험을 요구한 문항이나 실제로 합치거나 뺀 사례에는 이 예외를 쓰지 않는다.
    separate = bool(reference_fit._PLURAL.search(question))
    kept = {s["index"] for s in fit["slots"] if s.get("action") == "fill" and s.get("flow")}
    lead = lead_id if lead_id in chosen else next(
        (need.source_id for need in needs if need.kind == "experience" and need.source_id in chosen), "")
    primary = [need for need in needs if need.kind == "experience" and need.case == 1]
    primary_roles = {role for need in primary for role in need.roles}
    rows, asked, used = [], set(), set()
    by_source, first_case = defaultdict(lambda: defaultdict(set)), {}
    linked = set(linked_ids)
    pool = None
    for need in needs:
        if need.kind != "experience":
            row = _material_row(fit, need)
        else:
            if single and need.case > 1 and not need.focus and set(need.roles) <= primary_roles:
                continue
            sid = need.source_id if need.source_id in chosen else ""
            if need.source_id != sid:
                need = replace(need, source_id=sid)
            eligible = sid or (lead if single else "")
            seen = by_source[eligible] if eligible else defaultdict(set)
            evidence = by_id.get(eligible, ({}, {}, {}))
            matched, missing = _match(evidence, need, seen)
            case = first_case.setdefault(sid, need.case) if sid and need.case else need.case
            distinct = not single and need.case > 1 and (not sid or case < need.case)
            if distinct and sid and not separate and need.index in kept and "proof" in matched and not missing:
                distinct = False
            if distinct:
                missing.insert(0, "distinct")
            else:
                _remember(matched, seen, evidence)
            if not missing:
                row = _row(need, has=True, basis=_basis(matched))
            else:
                as_lead = single or (not distinct and need.case <= 1 and (not sid or sid == lead))
                alternatives = []
                if need.focus and as_lead:
                    alternatives = _reorder(need, lead, by_id, used, primary, needs, dictionary, single)
                if need.focus and not alternatives:
                    if pool is None:
                        pool = {cid: _evidence(card) for cid, card in _cards(candidates).items() if cid not in chosen}
                    preserve = primary if need.case == 1 else [*primary, need]
                    alternatives = _alternatives(need, pool, used, as_lead=as_lead, preserve=preserve,
                                                 linked=linked, dictionary=dictionary, allow_partial="focus" in missing)
                labels, ask, field = _follow_up(need, matched, missing, dictionary, single=single)
                row = _row(need, basis=_basis(matched), missing=labels,
                           ask=ask, candidates=alternatives, field=field)
        if row["ask"] in asked:
            row["ask"] = ""
        elif row["ask"]:
            asked.add(row["ask"])
        rows.append(row)
    return {"rows": rows}
