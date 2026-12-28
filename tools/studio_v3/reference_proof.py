"""초안을 쓰기 전에 AI가 짚은 근거가 실제로 배정한 내 기록과 해당 문단에 있는지 확인한다.

추상적인 역량 이름이 없어도 한 카드의 서로 다른 문장을 구별할 수 있다. 단어가
달라졌거나 여러 자리에 해당하면 판정을 보류한다. 문단의 기준 질문은 합격 글에서만 정한다.
"""
from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

import cover_prompt
import reference_style


@dataclass(frozen=True)
class Link:
    question: str
    location: str
    fragment: str
    aim: str = ""
    record: str = ""


def _normal(text):
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if c.isalnum())


def _grams(text):
    return {text[k:k + 3] for k in range(len(text) - 2)}


def slot_key(slot):
    """경험 id가 있는 새 배정은 id로만 찾는다. 예전 문단은 유일한 제목일 때만 잇는다."""
    if slot.get("source_id"):
        return ("id", slot["source_id"])
    return ("title", " ".join((slot.get("source_title") or "").split()))


def card_positions(sources):
    positions = {}
    for i, source in enumerate(sources):
        if source.get("kind") != "experience":
            continue
        for key in (("id", source.get("id")), ("title", " ".join((source.get("title") or "").split()))):
            if key[1]:
                positions[key] = i if key not in positions else None
    return {key: i for key, i in positions.items() if i is not None}


def _unique_cards(sources):
    return {key: sources[i] for key, i in card_positions(sources).items()}


def _records(source):
    blocks = source.get("blocks") or {}
    for key in ("action", "decision", "context", "task", "verification", "result_qual", "result_metric", "insight", "summary"):
        value = blocks.get(key)
        if not isinstance(value, str):
            continue
        for n, (_, sentence, _) in enumerate(reference_style._sentences(value), 1):
            yield key, n, _normal(sentence)


def recorded_roles(sources, targets):
    """결과를 나타내는 상투어가 없어도 배정한 기록과 뚜렷하게 겹치는 문장만 보완한다."""
    cards = _unique_cards(sources)
    assigned = [slot_key(s) if any(step["side"] == "experience" for step in s["flow"]["steps"])
                else "" for s in targets]
    index = {}
    labels = {"action": "action", "result_qual": "result", "result_metric": "result",
              "verification": "verify", "decision": "choice", "insight": "lesson"}

    def identify(i, sentence):
        if i >= len(assigned) or not (card := cards.get(assigned[i])):
            return ""
        title = assigned[i]
        if title not in index:
            # 같은 어구가 두 칸에 있으면 이유·행동·결과 중 하나를 임의로 고르지 않는다.
            markers = {}
            for key, n, value in _records(card):
                for term in _grams(value):
                    place = (key, n)
                    markers[term] = place if markers.get(term, place) == place else None
            index[title] = markers
        markers = index[title]
        parts = _grams(_normal(sentence))
        scores = Counter(markers[t] for t in parts if markers.get(t))
        top = scores.most_common(2)
        if not top or top[0][1] < max(5, len(parts) * .3) or (len(top) > 1 and top[0][1] < top[1][1] * 2):
            return ""
        return labels.get(top[0][0][0], "")

    return identify


def _question(value, reference, company):
    """의문문만 보인다. 회사명·수치·원문의 긴 구절을 거르고 재요청에는 싣지 않는다."""
    if not isinstance(value, str) or not 7 <= len(value) <= 72:
        return ""
    value = unicodedata.normalize("NFC", value.strip())
    if not re.fullmatch(r"[가-힣][가-힣 ,]{5,69}(?:나|까|요|지|가)\?", value):
        return ""
    compact = _normal(value)
    if (len(company) >= 2 and company in compact) or any(compact[i:i+8] in reference for i in range(len(compact) - 7)):
        return ""
    return value


def assigned(slots, sources):
    """모델이 틀린 문장을 지목해도 배정한 내 기록에서 확인된 위치를 먼저 본다."""
    cards = _unique_cards(sources)
    links = {}
    for i, slot in enumerate(slots):
        goal = (slot.get("flow") or {}).get("intent") or {}
        source = cards.get(slot_key(slot))
        if not source or not slot.get("shared_question") or not goal.get("anchored"):
            continue
        for field, n, record in _records(source):
            label = f"{cover_prompt.SOURCE_LABELS[field]} {n}번째 문장"
            if goal.get("basis") == label and 8 <= len(record) <= 300:
                links[i] = Link("", label, record, record=record)
                break
    return links


def read(ctx, proposed):
    """모델이 쓴 구절을 그대로 받지 않고 실제 보내진 한 카드의 한 문장 안에서만 찾는다."""
    slots = [s for s in ctx.reference_slots if s.get("flow") and s["action"] in ("fill", "replace")]
    links = assigned(slots, ctx.linked)
    if not isinstance(proposed, list) or not 1 <= len(slots) == len(proposed) <= 40:
        return links
    sources = _unique_cards(ctx.linked)
    records = {}
    # 원문과 겹치지 않는 짧은 의문문만 허용한다. 지어낸 근거나 '맞음' 판정 등은 버린다.
    reference = _normal(ctx.reference_flow.partition("\n<참고 답변 원문>\n")[2])
    company = _normal(ctx.target.get("company") or "")
    for i, (slot, item) in enumerate(zip(slots, proposed)):
        source = sources.get(slot_key(slot))
        if not source or not isinstance(item, dict) or not any(
                step["side"] == "experience" or step["role"] == "bridge" for step in slot["flow"]["steps"]):
            continue
        uses_reference = bool(slot.get("shared_question") or (slot.get("sequence") or {}).get("answer_task"))
        if uses_reference and (
                type(item.get("reference_index")) is not int or item["reference_index"] != slot["index"]):
            continue
        phrase = item.get("basis")
        if not isinstance(phrase, str) or not 8 <= len(phrase) <= 48:
            continue
        fragment = _normal(phrase)
        if len(fragment) < 7 or fragment in reference:
            continue
        title = slot_key(slot)
        if title not in records:
            records[title] = list(_records(source))
        hits = [(f"{cover_prompt.SOURCE_LABELS[key]} {n}번째 문장", sentence)
                for key, n, sentence in records[title] if fragment in sentence]
        if len(hits) == 1:
            location, sentence = hits[0]
            if uses_reference:
                # 응답의 질문·판정은 믿지 않는다. 승인한 근거와 같은 문장의 정확한 어구만 보강한다.
                if i not in links or links[i].location == location:
                    links[i] = Link("", location, fragment, record=sentence)
                continue
            question = _question(item.get("question"), reference, company)
            aim = _question(item.get("aim"), reference, company)
            privacy = getattr(ctx, "privacy", None)
            if privacy and privacy.find([question, aim], related=True):
                question = aim = ""
            if not question:
                aim = ""
            links[i] = Link(question, location, fragment, aim, sentence)
    return links


def locate(links, rows):
    """고유한 어구의 위치를 확인한다. 서로의 증거가 바뀐 경우에만 바꿔 쓰도록 한다."""
    if not links:
        return {}, set()
    bodies = [_grams(_normal(row[0])) for row in rows]
    counts = Counter(link.fragment for link in links.values())
    unique = {}
    matched = {}
    for i, link in links.items():
        if i >= len(rows):
            continue
        # 서술어 어미가 달라져도 긴 고유 표현의 대부분이 남으면 근거 위치를 표시한다.
        terms = _grams(link.fragment)
        if len(terms) < 5:
            continue
        scores = [len(terms & body) / len(terms) for body in bodies]
        found = [n for n, score in enumerate(scores) if score >= .6 and score * len(terms) >= 5]
        if not found and link.record:
            # 짚은 부분의 어미가 달라진 경우, 같은 원문 문장에도 충분한 단서가 있어야 한다.
            full = _grams(link.record)
            found = [n for n, score in enumerate(scores) if score >= .4 and len(terms & bodies[n]) >= 4
                     and len(full & bodies[n]) >= max(8, len(full) * .45)]
        if len(found) != 1 or counts[link.fragment] != 1:
            continue
        if found[0] == i:
            matched[i] = link
        elif scores[i] < .2 and scores[found[0]] >= .8:
            unique[i] = found[0]
    # 세 문단 이상이 한 칸씩 밀린 경우도, 돌아오는 고리가 닫힌 부분만 어긋남으로 본다.
    swapped = set()
    for start in unique:
        path, current = set(), start
        while current in unique and current not in path:
            path.add(current)
            current = unique[current]
        if current == start:
            swapped.update(path)
    return matched, swapped
