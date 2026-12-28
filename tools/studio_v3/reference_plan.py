"""구성에서 AI가 고른 문장을, 실제 전송한 경험의 위치로만 보존한다."""
import re
import unicodedata

import dialogue
import reference_style

KEY = "paragraph_evidence"
FIELDS = {
    "context": "배경과 문제", "decision": "핵심 선택과 이유", "action": "직접 한 일",
    "result_qual": "바뀐 모습", "insight": "배운 점", "summary": "한 줄 핵심",
    "verification": "확인 과정", "task": "맡은 일",
}
MAX_ROWS = 48


def experience_slots(slots):
    result = {}
    for slot in (slots or [])[:MAX_ROWS]:
        seq = slot.get("sequence") or {}
        steps = seq.get("steps") or []
        if slot.get("slot_kind") == "case" or (not slot.get("slot_kind") and any(s.get("side") == "experience" for s in steps)):
            result[slot["index"]] = slot.get("shared_question") or seq.get("purpose") or slot.get("original_role") or "경험의 근거"
    return result


def instructions(slots):
    targets = experience_slots(slots)
    if not targets:
        return ""
    questions = "\n".join(f"- 원본 {i}문단: {purpose}" for i, purpose in targets.items())
    return f"""<문단별 근거 선택>
{questions}
위 원본 문단 번호(index)로 각 질문의 답을 실제로 입증할 수 있는지 독립적으로 판단한다.
질문을 내 경험에 맞게 바꾸지 않는다. 주장을 어떤 행동·비교·검증으로 납득시키는지도 같은 역할의 내 근거로 보여야 한다.
고른 경험에서 주장을 뒷받침하는 문장을 찾아 같은 계획 JSON 안의 paragraph_evidence 배열에 넣는다.
각 원소의 index는 원본 문단 번호, source_id는 고른 경험 id, field는 blocks 안의 키, quote는 해당 칸 한 문장에서
연속된 8~60자를 띄어쓰기까지 그대로 발췌한다. 글 한 편에 같은 장면이 이어지면 서로 다른 근거를 찾는다.
사용 가능한 칸: {', '.join(FIELDS)}. 회사·직무 설명이나 포부에 경험을 억지로 배정하지 않는다.
경험을 하나만 묻는다면 같은 경험만, 대표 경험이 정해졌다면 그 경험을 먼저 검토한다.
상황만으로 내 판단을, 행동만으로 결과를 추측하지 않는다. 질문과 무관하거나 기록에 없는 문단은 배열에서 뺀다.
증거가 하나도 없으면 빈 배열로 둔다. 질문 여부는 이번 계획의 확인 원칙을 따른다.
id와 발췌는 JSON 내부에만 두고, 사용자에게는 이 근거가 어떤 주장을 뒷받침하는지 설명한다.
</문단별 근거 선택>"""


def _normal(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip() if isinstance(text, str) else ""


def _sentences(source, field):
    text = (source.get("blocks") or {}).get(field)
    return [_normal(value) for _, value, _ in reference_style._sentences(text)] if isinstance(text, str) else []


def _sources(selected):
    return {s["id"]: s for s in selected if s.get("kind") == "experience" and s.get("id")}


def _rows(raw):
    for row in raw[:MAX_ROWS] if isinstance(raw, list) else []:
        if (isinstance(row, dict) and type(row.get("index")) is int and row["index"] > 0
                and isinstance(row.get("source_id"), str) and isinstance(row.get("field"), str)
                and row["field"] in FIELDS):
            yield row


def locate(raw, slots, selected):
    """자유 서술과 모델이 써낸 위치는 버린다. 고른 칸에서 하나의 문장으로 확인되는 짧은 구절만 인정한다."""
    questions, sources = experience_slots(slots), _sources(selected)
    rows, seen = {}, set()
    for row in _rows(raw):
        index, sid, field = row["index"], row["source_id"], row["field"]
        if index not in questions or sid not in sources or index in rows:
            continue
        quote = _normal(row.get("quote"))
        if len(quote) > 180 or len(re.sub(r"[\W_]", "", quote)) < 6:
            continue
        # _sentences는 본문에서 문장 부호와 인용을 뺀다. 발췌 자체도 원문에 있는지 먼저 확인한다.
        if quote not in _normal((sources[sid].get("blocks") or {}).get(field)):
            continue
        quote = quote.rstrip(".!?。？！…").rstrip()
        hits = [(n, text) for n, text in enumerate(_sentences(sources[sid], field), 1) if quote in text]
        if len(hits) != 1:
            continue
        n, text = hits[0]
        if (sid, field, n) in seen:
            continue
        seen.add((sid, field, n))
        rows[index] = dict(index=index, source_id=sid, field=field, sentence=n,
                           mark=dialogue.token(sid, field, n, text))
    return [rows[i] for i in sorted(rows)]


def applicable(rows, slots, selected, *, primary="", single=False):
    """제안·근거 확인·초안에서 같은 카드, 같은 문단, 같은 역할을 가리키는 위치만 쓴다."""
    if not rows or not slots:
        return []
    import reference_fit
    cases = {s["index"]: s["case_no"] for s in slots if s.get("case_no") and s.get("slot_kind") == "case"}
    sequences = {s["index"]: s["sequence"] for s in slots if s["index"] in cases}
    sources = _sources(selected)
    chosen = reference_fit._approved_rows({KEY: rows}, cases, sequences, sources,
                                          primary if isinstance(primary, str) and primary in sources else "", single)
    return [r for r in rows if r["index"] in chosen]


def checked(raw, selected):
    """카드가 수정·제외되면 이전 위치를 다른 문장의 근거로 바꿔 쓰지 않는다."""
    sources, result = _sources(selected), {}
    for row in _rows(raw):
        index, sid, field, n = row["index"], row["source_id"], row["field"], row.get("sentence")
        if sid not in sources or index in result or type(n) is not int or n < 1:
            continue
        sentences = _sentences(sources[sid], field)
        if n <= len(sentences) and row.get("mark") == dialogue.token(sid, field, n, sentences[n - 1]):
            result[index] = {k: row[k] for k in ("index", "source_id", "field", "sentence", "mark")}
    return [result[i] for i in sorted(result)]


def for_fit(content, selected, plan):
    """화면과 쓰기 요청 양쪽에서 확인한 같은 구성만 사용한다."""
    if not isinstance(plan, dict):
        return None
    copy = dict(plan)
    raw = copy.pop(KEY, None)
    pick = content.get("reference_pick")
    saved = content.get("cover_plan") or {}
    if (raw and pick and content.get("plan_reference") == pick and not content.get("plan_needs_review")
            and isinstance(saved, dict) and raw == saved.get(KEY)):
        rows = checked(raw, selected)
        if rows:
            copy[KEY] = rows
    return copy
