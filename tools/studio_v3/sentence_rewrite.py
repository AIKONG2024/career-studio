"""고른 문장만 다시 쓰기(C-07). AI 에게는 바꿀 문장만 답하게 하고, 끼워 넣는 일은 여기서 해 나머지는 바이트까지 그대로 둔다.

카드에는 바뀐 글 전체와 함께 바꿀 곳(edits)을 담는다. 받을 때는 그 글이 아니라 **그때의 지금 글**에 바꿀 곳만 끼운다:
카드가 온 뒤 다른 곳을 고쳤어도 그 글이 사라지지 않는다. 끼우는 규칙은 화면(web/src/components/write/pure.ts)도 같은 것을 쓰고
두 쪽이 tests/sentence_edits.json 의 같은 표로 시험한다.
"""

import re

import ai_text
import charcount
import fact_guard
import prose_polish

# 화면의 splitCoverSentences 와 같은 나눔: 줄마다, 마침표·물음표·느낌표 뒤의 빈칸에서
_CUT_RE = re.compile(r"(?<=[.?!])\s+")
REPLY_KIND = "v3-sentence-rewrite"
# 고친 문장이 아니라 고치지 못한다는 답과 비워 둔 자리. 고른 문장에 이미 있던 말이면 지원자의 문장으로 본다
_NOT_A_SENTENCE = re.compile(r"^죄송(?:하지만|합니다)|(?:고칠|바꿀|수정할|다시 쓸|작성할) (?:수|필요|부분|곳|내용)[가-힣]* ?(?:없|않)|(?<![가-힣])(?:이|해당|원래|기존|고른|\d번) 문장[은는이을]"
                             r"|(?:자료|정보|기록|근거)[^.?!]{0,16}(?:부족|필요|없)[^.?!]{0,16}(?:고치|고칠|바꾸|바꿀|수정|작성|답할)|(?:알려|확인해|말씀해|입력해) ?주(?:세요|시면|십시오)"
                             r"|\[(?:구체적인? |실제 |정확한 |해당 )?(?:숫자|수치|이름|회사(?:명| 이름)?|기간|날짜|내용|결과)(?: ?(?:입력|기입|확인|필요|넣기))*\]|[○◯]{2,}|(?<![A-Za-z])[Xx]{2,}(?![A-Za-z])|_{2,}")


def sentence_spans(text: str) -> list:
    """(시작, 끝) 자리 목록. 앞뒤 빈칸은 문장에 넣지 않는다."""
    spans = []
    for line in re.finditer(r"[^\n]+", text or ""):
        piece, pos = line.group(), 0
        for start, end in [m.span() for m in _CUT_RE.finditer(piece)] + [(len(piece), len(piece))]:
            raw = piece[pos:start]
            body = raw.strip()
            if body:
                at = line.start() + pos + len(raw) - len(raw.lstrip())
                spans.append((at, at + len(body)))
            pos = end
    return spans


def _sentences(text: str) -> list:
    return [text[a:b] for a, b in sentence_spans(text)]


def _find(present: list, sentence: str, at: int):
    """그 문장의 자리. 앞에 글이 늘거나 줄어 밀렸으면 같은 문장이 하나뿐일 때만 찾는다. 없거나 어느 것인지 모르면 None."""
    if 0 <= at < len(present) and present[at] == sentence:
        return at
    same = [i for i, s in enumerate(present) if s == sentence]
    return same[0] if len(same) == 1 else None


def requested(body: dict) -> list:
    """요청에 담긴 바꿀 문장들 [(문장, 몇 번째 문장인지 | None)]. 자리(rewrite_at)가 없으면 같은 문장은 모두 바꾼다(👎 표시)."""
    raw, at = body.get("rewrite_sentences"), body.get("rewrite_at")
    if not isinstance(raw, list):
        return []
    if not isinstance(at, list) or len(at) != len(raw):
        at = [None] * len(raw)
    pairs = [(s.strip(), i if type(i) is int else None) for s, i in zip(raw, at) if isinstance(s, str) and s.strip()]
    return list(dict.fromkeys(pairs))


def chosen_in_order(text: str, wanted: list):
    """글에 나오는 차례의 [(바꿀 문장, 자리들)]. 하나라도 글에 없으면 None(그사이 글이 바뀐 것)."""
    present = _sentences(text)
    chosen = []
    for sentence, at in wanted:
        if at is None:
            places = [i for i, s in enumerate(present) if s == sentence]
        else:
            found = _find(present, sentence, at)
            places = [] if found is None else [found]
        if not places:
            return None
        chosen.append((sentence, places))
    return sorted(chosen, key=lambda c: c[1][0])


def apply_edits(text: str, edits: list):
    """지금 글의 고른 자리에만 새 문장을 끼운 글. 고른 문장이 그사이 바뀌었거나 어느 것인지 모르면 None."""
    spans = sentence_spans(text)
    present = [text[a:b] for a, b in spans]
    places = {}
    for e in edits:
        i = _find(present, e["old"], e["at"])
        if i is None or i in places:
            return None
        places[i] = e["new"]
    for i in sorted(places, reverse=True):
        a, b = spans[i]
        text = text[:a] + places[i] + text[b:]
    return text


def instruction(text: str, chosen: list, limit: int, rule: str) -> str:
    limit_line = ""
    if limit > 0:
        now = charcount.count(text, rule)
        u = charcount.unit(rule)
        limit_line = "\n- 글은 지금 %d%s이고 제한은 %d%s(%s)다. 바꾼 뒤에도 제한을 넘지 않게 쓴다." % (now, u, limit, u, rule or "공백 포함")
    numbered = "\n".join("%d) %s" % (i, ai_text._escape_prompt_text(s)) for i, (s, _) in enumerate(chosen, 1))
    return (
        "<이번 요청의 답하는 방식: 고른 문장만 바꾸기 (위의 초안 블록 지시보다 앞선다)>\n"
        "- 글 전체를 다시 쓰지 말고 `v3-cover-draft` 를 붙이지 않는다. 아래 번호의 문장만 고쳐 다음 블록 1개로 답한다.\n"
        "```%s\n{\"items\": [{\"n\": 1, \"text\": \"바꾼 문장\"}]}\n```\n"
        "- 앞뒤 문장과 자연스럽게 이어지게 쓰고, 없는 사실과 숫자는 보태지 않는다. 생략된 대상이나 단위를 짐작해 채우지 않는다.\n"
        "- 하지 못한 일, 모르는 것, 하려던 일, 함께 한 일은 사용자가 바꾸라고 한 때가 아니면 그 뜻대로 둔다. 기록에 없어 고칠 수 없는 번호는 items 에서 빼고 까닭을 블록 밖에 적는다.%s%s\n"
        "%s\n"
        "</이번 요청의 답하는 방식: 고른 문장만 바꾸기 (위의 초안 블록 지시보다 앞선다)>"
    ) % (REPLY_KIND, "\n- 이 글의 끝말은 `했다`다. 바꾼 문장도 `했다`로 쓴다(위의 합니다체 지시보다 앞선다)." if prose_polish.speech(text) == "했다" else "", limit_line, numbered)


def _is_sentence(old: str, new: str) -> bool:
    """고친 문장인가. '자료가 부족해 고칠 수 없습니다' 같은 답이나 '[숫자]' 를 글에 끼우지 않는다."""
    return all(m.group() in old for m in _NOT_A_SENTENCE.finditer(prose_polish._QUOTE.sub("", new)))


def to_draft(text: str, chosen: list, patches: list, limit: int, rule: str, raw_reply: str, user_msg: str) -> list:
    """AI 의 문장 답을 글 전체의 초안 카드(v3-cover-draft)로 바꾼다. 쓸 수 없으면 깨짐 카드."""
    replacements = {}
    for p in patches:
        if p.get("kind") != REPLY_KIND:
            continue
        for item in (p.get("data") or {}).get("items") or []:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            n, new = item.get("n"), " ".join(item["text"].split())
            n = int(n) if isinstance(n, str) and re.fullmatch(r"[0-9]{1,3}", n.strip()) else n
            if type(n) is int and 0 < n <= len(chosen) and new and _is_sentence(chosen[n - 1][0], new):
                replacements[n] = new
    others = [p for p in patches if p.get("kind") not in (REPLY_KIND, "v3-cover-draft", "v3-broken-patch")]
    if not replacements:
        return others + [{
            "kind": "v3-broken-patch",
            "data": {
                "message": "고른 문장만 바꾼 답이 아니라서 카드로 만들지 않았어요.",
                "raw_text": (raw_reply or "").strip(),
                "retry_message": user_msg,
            },
        }]
    edits = [{"at": at, "old": chosen[n - 1][0], "new": new} for n, new in sorted(replacements.items()) for at in chosen[n - 1][1]]
    out = apply_edits(text, edits)
    note = "고른 문장 %d개만 다시 썼어요" % len(replacements)
    if len(replacements) < len(chosen):
        note += " (%d개는 답이 없어 그대로예요)" % (len(chosen) - len(replacements))
    if limit > 0 and charcount.count(out, rule) > limit:
        note += ". 바꾼 뒤 글자 수를 넘었어요"
    facts = fact_guard.compare_facts(text, out)
    names = [w for w in facts["added"] + facts["removed"] if not re.search(r"\d", w) and not fact_guard.has_spelled_count(w)]
    voice = prose_polish.speech(text)
    moved = [r for n, new in sorted(replacements.items()) for r in prose_polish.changed(chosen[n - 1][0], new, whole=text)]
    moved += ["끝말이 달라짐"] if voice and any((prose_polish.speech(new) or voice) != voice for new in replacements.values()) else []
    # 부탁한 고침이라 막지 않고 알리기만 한다
    if facts["numbers_changed"]:
        note += ". 숫자가 바뀌었어요. 받기 전에 확인해 주세요"
    if names:
        note += ". 이름이 달라졌어요(%s)" % ", ".join(names[:3])
    if moved:
        note += ". 뜻이 달라졌을 수 있어요(%s)" % ", ".join(list(dict.fromkeys(moved))[:3])
    return others + [{"kind": "v3-cover-draft", "data": {"note": note, "text": out, "rewrite": True, "edits": edits}}]
