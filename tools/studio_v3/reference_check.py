"""고른 한 편에서 유도한 순서와 실제 초안을 비교한다. 모델의 자체 평가는 쓰지 않는다."""
from collections import Counter
from itertools import groupby, zip_longest
import re
import unicodedata

import dialogue
import reference_argument
import reference_expression
import reference_marks
import reference_proof
import reference_sequence as sequence
import reference_style
import reference_tone


def _roles(flow, key="role"):
    return [s[key] for s in flow["steps"] if s["strong"] and s["side"] != "neutral"]


def _sides(flow):
    return [side for side, _ in groupby(s["side"] for s in flow["steps"] if s["side"] in ("company", "experience"))]


def _distance(expected, actual):
    """같은 역할을 한 문장으로 합치는 것은 허용한다. 서로 다른 역할의 순서가 바뀌면 남긴다."""
    left = [r for r, _ in groupby(expected)]
    right = [r for r, _ in groupby(actual)]
    if not left:
        return 0
    # 비정상적으로 긴 붙여넣기에도 메모리와 실행 시간을 한정한다.
    if len(left) * len(right) > 40000:
        return int(left != right)
    prev = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        row = [i]
        for j, b in enumerate(right, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + int(a != b)))
        prev = row
    return prev[-1]


def _connections(flow):
    """앞뒤 주체와 별도로 원문이 명시한 대조, 질문과 답, 이유와 예시를 대조한다."""
    links = sequence._rules()[1]
    special = {links[k] for k in ("contrast", "because", "example", "answer", "list_first", "list_last", "parallel", "later")}
    return [(i, s["link"]) for i, s in enumerate(flow["steps"], 1) if s["link"] in special]


def _connection_difference(expected, actual):
    """명시된 연결 중 추가·누락·이동한 부분만 알려서, 맞았던 문장까지 고치지 않게 한다."""
    links = _connections(expected)
    if not links:
        return ""
    observed = _connections(actual)
    if len(expected["steps"]) != len(actual["steps"]):
        # 글자 수에 맞춰 합친 문장은 연결 순서만 비교한다.
        order = " → ".join(label for _, label in links)
        seen = " → ".join(label for _, label in observed)
        return "" if order == seen else f"예정 {order} / 초안 {seen or '표시 없음'}"
    planned_links, actual_links = dict(links), dict(observed)
    changes = []
    for i in sorted(planned_links.keys() | actual_links.keys()):
        wanted, found = planned_links.get(i), actual_links.get(i)
        if wanted == found:
            continue
        if not wanted:
            changes.append(f"{i}번째 문장에 {found} 추가")
        elif not found:
            changes.append(f"{i}번째 문장 {wanted} 누락")
        else:
            changes.append(f"{i}번째 문장 {wanted} 대신 {found}")
    return " · ".join(changes)


def _differences(plan, actual):
    expected = plan["flow"]
    before, after = _roles(expected), _roles(actual)
    # 한 문장에 두 역할이 함께 있더라도 다른 문장의 근거를 끌어 와 맞았다고 보지 않는다.
    aligned = len(expected["steps"]) == len(actual["steps"])
    if aligned:
        # 분명한 첫·끝 역할과 그 사이의 문장끼리 대조한다. 불분명한 첫 문장을 한쪽에서만
        # 지우면 다음 문장을 첫 문장으로 읽어, 맞았던 마무리까지 다시 쓰게 된다.
        after = [want["role"] if want["role"] == got.get("also") else got["role"]
                 for want, got in zip(expected["steps"], actual["steps"])
                 if want["strong"] and want["side"] != "neutral"
                 and got["strong"] and got["side"] != "neutral"]
    elif before and after and before[-1] == "bridge" and actual["steps"][-1].get("also") == "bridge":
        after[-1] = "bridge"
    edits = _distance(before, after)
    a, b = _sides(expected), _sides(actual)
    company = "company" in _roles(expected, "side") or "company" in _roles(actual, "side")
    # 문장 수가 같으면 경계의 위치까지 대조한다. 회사 두 문장 다음의 경험 한 문장과
    # 회사 한 문장 다음의 경험 두 문장은 주체 전환의 횟수만으로 구별할 수 없다.
    if aligned:
        for index, (want, got) in enumerate(zip(expected["steps"], actual["steps"]), 1):
            if (want["strong"] and got["strong"] and {want["side"], got["side"]} == {"company", "experience"}):
                return f"회사와 경험을 배치한 순서({index}번째 문장)", 4 + edits
        a, b = (_sides({"steps": [s for s in flow["steps"] if s["strong"]]})
                for flow in (expected, actual))
    if a != b and company and before and (after or "company" in a):
        return "회사와 경험을 배치한 순서", 4 + edits
    if before and before[0] in ("question", "quote") and before[:1] != after[:1]:
        return "여는 방식", 4 + edits
    cue = _connection_difference(expected, actual)
    if cue:
        return f"문장을 잇는 방식({cue})", 2 + edits
    if before and after and before[0] != after[0] and (
            before[0] in ("result", "lesson", "motive", "future") or
            (before[0] in after[1:] and after[0] in before[1:])):
        return "첫 문장의 역할", 3 + edits
    if before and before[-1] in ("future", "bridge", "lesson", "result", "motive") and before[-1:] != after[-1:]:
        return "마지막 문장의 역할", 3 + edits
    if len(before) >= 2 and edits >= max(2, len(before) * .5):
        return "문장별 근거의 순서", 2 + edits
    if abs(len(expected["steps"]) - len(actual["steps"])) >= max(2, len(expected["steps"]) * .5):
        return "문장 수", 1 + edits
    return "", min(2, edits)


def _terms(source):
    """사실을 판정하거나 단어를 보내지 않고 경험 사이에서 구별되는 말만 대조한다."""
    blocks = source.get("blocks") or {}
    fields = {}
    for key in ("context", "task", "decision", "action", "result_qual", "result_metric"):
        tokens = re.findall(r"[가-힣a-zA-Z]{2,}", blocks.get(key) or "")
        terms = {re.sub(r"(?:으로|에서|에게|마다|은|는|이|가|과|와|을|를|도|의|에)$", "", w.casefold())
                 for w in tokens if not w.endswith(("다", "요", "며", "고", "해서"))}
        terms = {w for w in terms if len(w) >= 2} - {"같은", "다른", "때문", "이후", "제가", "저희", "함께", "당시"}
        if terms:
            fields[key] = terms
    return fields


def _evidence(sources, text, targets, rows):
    """서로 다른 카드의 위치가 뒤집힌 경우도 찾는다. 동명·공통어·짧은 기록은 보수적으로 처리한다."""
    body = sequence._compact(text)
    records = {i: _terms(s) for i, s in enumerate(sources) if s.get("kind") == "experience"}
    hits = {(i, key) for i, fields in records.items() for key, terms in fields.items() if any(w in body for w in terms)}
    total = sum(len(fields) for fields in records.values())
    if len(records) < 2 or len(targets) != len(rows):
        return hits, total, set()

    by_key = reference_proof.card_positions(sources)
    vocab = {index: set().union(*fields.values()) for index, fields in records.items()}
    counts = Counter(word for words in vocab.values() for word in words)
    assigned = {i: index for i, slot in enumerate(targets)
                if (index := by_key.get(reference_proof.slot_key(slot))) is not None
                and "experience" in _roles(slot["flow"], "side")}
    if len(set(assigned.values())) < 2:
        return hits, total, set()
    unique = {t: {w for w in vocab[t] if counts[w] == 1} for t in set(assigned.values())}
    misplaced = set()
    for i, owner_id in assigned.items():
        paragraph = sequence._compact(rows[i][0])
        if len(unique[owner_id]) < 2:
            continue
        hits_here = sum(w in paragraph for w in unique[owner_id])
        # 다른 카드의 본문을 붙이고 제 카드의 단어 하나를 얹은 경우도 구분한다.
        if hits_here <= 1 and any(sum(w in paragraph for w in words) >= 2 + hits_here * 2
                                  for owner, words in unique.items() if owner != owner_id):
            misplaced.add(i)
    return hits, total, misplaced


def _intent_differences(targets, entries):
    """문단별 질문, 주장과 실제 근거를 따로 대조한다. 모호한 표현만으로 재작성을 요구하지 않는다."""
    wanted = [s["flow"].get("intent") or {} for s in targets]
    seen = [s.get("intent") or {} for s in entries]
    labels = sequence._rules()[0]
    required = {role: labels[role][0] for role in ("motive", "future")}
    answered = {k for s in entries for step in s["steps"]
                for k in (step["role"], step.get("also"), *step.get("answers", []))}
    planned = {p["focus"] for p in wanted if p.get("focus") and p.get("anchored")}
    found = {}
    for i, (slot, expect, actual) in enumerate(zip(targets, wanted, seen)):
        steps = slot["flow"]["steps"]
        missing = [label for role, label in required.items()
                   if role not in answered and any(label in s.get("include", []) for s in steps)]
        if missing:
            found[i] = "문항에서 함께 물은 " + "·".join(missing) + " 누락"
        elif "motive" not in answered and (subject := next((s["implicit_motive"] for s in steps if s.get("implicit_motive")), "")):
            leads = ("job", "company", "bridge") if subject == "회사·직무" else ("claim", "lesson", "bridge")
            if not (answered.intersection(leads) and "future" in answered):
                found[i] = f"지원 이유를 보여 주는 {subject}과 내 계획의 연결 누락"
        elif (actual.get("bare") and not expect.get("bare")
              and (expect.get("argument") in ("company_why", "job_why")
                   or any(required["motive"] in s.get("include", []) for s in steps))
              and not (i and seen[i - 1].get("argument") in ("job_why", "company_why", "origin", "fit"))):
            found[i] = "지원 이유가 빠지고 지원 사실만 남은 부분"
        if len(entries) != len(targets) or not expect.get("anchored"):
            continue
        key, other = expect.get("focus"), actual.get("focus")
        if key and other and key != other and actual.get("support") and expect.get("support"):
            if other in planned:
                found[i] = f"핵심 근거(예정 ‘{expect['name']}’, 초안 ‘{actual['name']}’)"
        if (expect.get("claim") and actual.get("claim") in planned
                and expect["claim"] != actual["claim"] and actual.get("support")):
            found[i] = "앞세운 주장과 배정된 근거의 연결"
    return found


def _changed_steps(planned, observed):
    """구조를 다시 쓸 정도의 차이와 문장별로 다르게 읽힌 곳을 구분한다."""
    if not planned or not observed:
        return []
    before, after = planned["flow"]["steps"], observed["steps"]
    if len(before) != len(after):
        return []  # 문장을 합쳤거나 나눈 뒤의 순번을 일대일 대응시키지 않는다.
    return [i for i, (a, b) in enumerate(zip(before, after), 1)
            if a["strong"] and b["strong"] and a["role"] != b["role"]]


def body_mark(text):
    """소제목, 공백, 구두점을 빼고 본문이 같은지 볼 때만 쓰는 값. 원문을 보관하지 않는다."""
    if not isinstance(text, str) or not text.strip():
        return ""
    paragraphs, _ = reference_style._paragraphs(text)
    content = "".join(c for c in sequence._compact("".join(paragraphs)) if c.isalnum())
    return dialogue.token(content) if content else ""


def body_marks(text):
    """부호만 고쳐 소제목 판정이 바뀐 경우도 찾는다. 원문 대신 이 요청 안에서만 쓸 지문을 돌려준다."""
    if not isinstance(text, str) or not text.strip():
        return ()
    text = reference_expression.same_spelling(text)
    full = "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())
    return body_mark(text), dialogue.token(full) if full else ""


def same_body(saved, proposed):
    return any(a and a == b for a, b in zip(body_marks(saved), body_marks(proposed)))


def compare(slots, text, *, company="", sources=(), links=None, question=""):
    """계획에서 뺀 문단과 바꿔 쓴 역할은 원문과 다르다는 이유로 다시 요구하지 않는다."""
    profile, rows = reference_style.read_structure(text)
    targets = [s for s in slots if s.get("flow") and s["action"] in ("fill", "replace")]
    if not targets:
        return None
    recorded = reference_proof.recorded_roles(sources, targets) if sources and len(targets) == len(rows) else None
    entries = sequence.read(rows, company, recorded_role=recorded)
    hits, total, misplaced = _evidence(sources, text, targets, rows)
    intent_issues = _intent_differences(targets, entries)
    # 문장 역할이 같아도 선택의 이유 대신 무관한 협업을 꺼냈거나, 결과를 먼저 밝히던
    # 문단이 뒤집힌 경우를 가린다. 불명확한 대목·배정이 바뀐 자리는 추측하지 않는다.
    if len(targets) == len(entries) and any(s.get("move") for s in targets):
        expected = [dict(move=s.get("move", ""), bridge=s.get("bridge", ""),
                         task=(s.get("sequence", {}).get("answer_task") or {}).get("part", "")) for s in targets]
        observed = reference_argument.analyze(question, text, company or "")
        for i, reason in reference_argument.differences(expected, observed).items():
            planned = targets[i]
            if (planned.get("shared_question") and planned.get("action") == "fill"
                    and not (planned["flow"].get("intent") or {}).get("transfer")):
                intent_issues.setdefault(i, reason)
    anchors = reference_proof.assigned(targets, sources)
    if anchors:
        links = {**anchors, **{i: link for i, link in (links or {}).items()
                               if i not in anchors or link.location == anchors[i].location}}
    matched, swapped = reference_proof.locate(links, rows) if len(targets) == len(rows) else ({}, set())
    for i in swapped:
        intent_issues.setdefault(i, "다른 문단과 맞바뀐 경험 근거")
    lines, issues = [], []
    difference = abs(len(targets) - len(entries))
    cost = 8 * difference
    voices = ([reference_marks.differences(s["flow"]["steps"], a["steps"])
               + reference_expression.differences(s["flow"]["steps"], a["steps"])
               + reference_tone.differences(s["flow"]["steps"], a["steps"])
               for s, a in zip(targets, entries)] if not difference else [])
    # 한 문장의 주어·연결 차이만으로 추천 문안을 다시 쓰거나 다른 교정을 거부하지 않는다.
    tone_weights = [sum(points for _, points in group) for group in voices]
    tone_aligned = [len(s["flow"]["steps"]) == len(a["steps"])
                    for s, a in zip(targets, entries)] if not difference else []
    weight = sum(tone_weights)
    tone_cost = weight if weight >= 2 else 0
    anchors = [(i, label) for i, group in enumerate(voices) for label, score in group if score >= 2]
    if difference:
        issues.append(f"문단 수가 예정한 {len(targets)}개와 달라요. 초안은 {len(entries)}개예요.")
    headings = profile["paragraphs"]
    heading_cost = 0
    lost_roles = []
    for index, (slot, actual) in enumerate(zip_longest(targets, entries), 1):
        mismatch = []
        tone = voices[index - 1] if voices else []
        if slot and actual:
            heading = headings[index - 1].get("heading_template", "") if index <= len(headings) else ""
            if (slot.get("heading_template") or "") != heading:
                mismatch.append("소제목 위치·모양")
                heading_cost += 5
                cost += 5
            if index - 1 in misplaced:
                mismatch.append("배정한 경험과 다른 카드의 근거")
                cost += 6
            if index - 1 in intent_issues:
                mismatch.append(intent_issues[index - 1])
                cost += 6
            reason, points = _differences(slot, actual)
            cost += points
            if points >= 3 and reason != "문장 수":
                lost_roles.append(index)
            if reason:
                mismatch.append(reason)
            if tone and tone_cost:
                mismatch.append("말투(합격 글의 " + ", ".join(label for label, _ in tone[:3]) + ")")
            if mismatch:
                issues.append(f"{index}문단의 " + ", ".join(mismatch) + "에 차이가 있어요.")
        goal = slot["flow"].get("intent") or {} if slot else {}
        reading = actual.get("intent") or {} if actual else {}
        proof = matched.get(index - 1)
        task = slot.get("shared_question", "") if slot else ""
        lines.append({"index": index,
                      "shared_question": task,
                      "move": slot.get("move", "") if slot else "",
                      "bridge": slot.get("bridge", "") if slot else "",
                      "question_drift": index - 1 in intent_issues or index - 1 in misplaced,
                      "ai_aim": proof.aim if proof else "",
                      "ai_question": proof.question if proof else "",
                      "observed_basis": proof.location if proof else "",
                      "reference_index": slot.get("index", index) if slot else None,
                      "intent": goal.get("name", ""),
                      "observed_intent": reading.get("name", "") if reading.get("support") or not reading.get("focus") else "",
                      "basis": goal.get("basis", ""),
                      "transfer": bool(goal.get("transfer")),
                      "purpose": slot["flow"]["purpose"] if slot else "",
                      "transition": slot["flow"]["transition"] if slot else "",
                      "actual_transition": actual["transition"] if actual else "",
                      "expected": sequence._flow(slot["flow"]["steps"]) if slot else "",
                      "observed": sequence._flow(actual["steps"]) if actual else "",
                      "tone": slot["flow"].get("tone", "") if slot else "",
                      "observed_tone": actual.get("tone", "") if actual else "",
                      "tone_differences": [label for label, _ in tone],
                      "changed_steps": _changed_steps(slot, actual),
                      "differences": mismatch})
    if total >= 3 and not hits and any("experience" in _roles(slot["flow"], "side") for slot in targets):
        issues.append("선택한 경험의 배경·행동·결과에 쓴 구체적인 말이 초안에서 보이지 않아요.")
        cost += 6
    confident = sum(len(_roles(s["flow"])) for s in targets)
    return {"planned": len(targets), "actual": len(entries), "issues": issues,
            "misplaced": sorted(misplaced),
            "locations": {i: link.location for i, link in (links or {}).items()},
            "lines": lines, "cost": cost + tone_cost, "tone_cost": tone_cost, "tone_anchors": anchors,
            "tone_weights": tone_weights, "tone_aligned": tone_aligned,
            "logic_cost": cost - heading_cost, "lost_roles": lost_roles, "heading_cost": heading_cost,
            "evidence_hits": len(hits), "evidence_fields": sorted(hits),
            "intent_issues": sorted(intent_issues),
            "retry": bool(intent_issues or misplaced or tone_cost >= 2 or (issues and cost >= 4 and confident >= 2 and
                          sum(len(s["flow"]["steps"]) for s in targets) >= 3))}


def lost_purpose(first, second):
    """이미 맞췄던 주장이나 경험의 자리가 교정 때문에 흐트러진 경우만 가린다."""
    for field in ("intent_issues", "misplaced"):
        if set(second.get(field, ())) - set(first.get(field, ())):
            return True
    if first["planned"] == first["actual"] == second["actual"]:
        if set(second.get("lost_roles", ())) - set(first.get("lost_roles", ())):
            return True
        for old, new in zip(first.get("lines", ()), second.get("lines", ())):
            if (old.get("observed_basis") and not new.get("observed_basis") and not (
                    old.get("intent") and old["intent"] == new.get("observed_intent"))):
                return True
    return False


def lost_tone(first, second):
    """다른 차이 하나가 사라져도 이미 맞았던 기호나 진술 강도를 새로 잃으면 되돌린다."""
    if first["planned"] != first["actual"]:
        return False
    if second["actual"] != first["actual"]:
        return True
    if set(second.get("tone_anchors", ())) - set(first.get("tone_anchors", ())):
        return True
    if second.get("tone_cost", 0) <= first.get("tone_cost", 0):
        return False
    # 문장 수와 근거 순서를 복원한 문단의 약한 단서는 처음으로 비교할 수 있게 됐다.
    # 새로 드러난 차이는 전체 비용과 화면에는 남기되, 이미 맞춘 표현의 손실로 보지 않는다.
    if second.get("logic_cost", 0) >= first.get("logic_cost", 0):
        return True
    restored = {i for i, (old, new) in enumerate(zip(first.get("tone_aligned", ()),
                                                    second.get("tone_aligned", ()))) if new and not old}
    if not restored:
        return True
    return any(after > before for i, (before, after) in enumerate(
        zip(first["tone_weights"], second["tone_weights"])) if i not in restored)


def feedback(check, slots=()):
    """원문·초안은 되싣지 않는다. 달라진 위치와 요구할 역할 이름만 있다."""
    fixes = check["issues"][:5]
    targets = [slot["flow"] for slot in slots if slot.get("flow") and slot["action"] in ("fill", "replace")]
    patterns = []
    preserve = []
    if check.get("tone_cost"):
        fixes.append("말투 차이는 문단별로 표시한 첫 기호와 뒤 공백, 개념을 감싼 따옴표의 수와 모양, 주어, 절 연결, 끝말을 다시 확인한다. "
                     "내 사실과 논거는 그대로 두고 해당 위치의 관용 표현과 서술어를 살린다. "
                     "본인이 밝힌 계획을 다짐으로 닫는 자리를 희망으로 흐리거나, 가능성을 성과로 단정하지 않는다.")
    if check.get("unchanged"):
        fixes.append("소제목·기호만 바꾸지 말고 문장마다 지정된 역할에 맞춰 도입과 근거의 흐름을 새로 짠다.")
    for line in check["lines"]:
        # 문단에 필요한 표현을 통째로 나열하면 이웃 문장으로 끝말이 밀리기도 한다.
        # 처음 허용한 문법과 자리만 다시 짝짓는다. 역할을 바꾼 문장은 원래 말투를 강요하지 않는다.
        if (line.get("tone_differences") and line["index"] <= len(targets)
                and (frames := reference_expression.sentence_lines(targets[line["index"] - 1]["steps"]))):
            patterns.append(f"{line['index']}문단\n" + "\n".join(frames))
        # 재시도에는 모델이 만든 문구 대신 실제 카드에서 확인한 위치만 남긴다.
        location = check.get("locations", {}).get(line["index"] - 1)
        if location and not line["differences"] and line.get("observed_basis"):
            preserve.append(f"{line['index']}문단은 ‘{location}’의 근거를 유지")
        if line["expected"] and (line["differences"] or not line["observed"]):
            focus = line.get("shared_question") or (line.get("purpose") if line.get("intent") and not line.get("transfer") else "")
            basis = line.get("basis") or location
            observed = f" (앞서 쓴 순서 {line['observed']})" if line["observed"] else ""
            tone = " / ".join(line.get("tone_differences") or [])
            fixes.append(f"{line['index']}문단 " + (f"핵심 질문 {focus} " if focus else "") +
                         (f"답하는 방식 {line['move']} " if line.get("move") else "") +
                         (f"배정 자료 ‘{basis}’ " if basis else "") + f"순서 {line['expected']}{observed}"
                         + (f" / 되살릴 표현 {tone}" if tone else ""))
    reminder = ""
    if patterns and check.get("tone_cost"):
        reminder = ("\n[표현이 달라진 문단]\n아래 줄마다 해당 문장이 할 말과 끝말을 한 쌍으로 읽는다. "
                    "그 서술어를 앞뒤로 옮기지 말고, 내 근거에 맞는 줄은 끝말과 연결 표현을 먼저 잡은 뒤 빈자리를 채운다. "
                    "그대로 쓰면 없는 사실을 만들거나 내가 말한 뜻이 달라지는 자리에서는 내 기록을 따른다.\n"
                    + "\n".join(patterns))
    return ("\n\n[구성 재확인]\n" + "\n".join((fixes + preserve)[:10]) + reminder +
            "\n이번에는 참고 답변 원문을 다시 보내지 않는다. 위 문단의 목적과 문장별 순서를 기준으로 "
            "해당 위치를 바로잡아 같은 형식의 완전한 초안 한 편으로 다시 답한다. "
            "내 기록의 구체적인 일, 주체와 제약, 확인된 변화는 보존한다. "
            "기록에 없는 행동·대사·성과나 의지를 채워 넣지 않는다. 검사 내용은 본문에 적지 않는다.")
