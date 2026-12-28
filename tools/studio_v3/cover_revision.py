"""대화에서 바꾼 내용을 본문과 함께 받을 수 있게 한다.

제안은 이번 문항에서 사용자가 직접 쓴 말만 발췌한다. AI는 위치를 제안할 수 있지만
그 문장이나 경험 번호를 정할 수 없다. 실제 저장은 proposals의 받기 트랜잭션에서만 한다.
"""
import re

MAX_PARAGRAPHS = 48
MAX_LINE = 600
MAX_CHANGES = 12
_FIELDS = ("claim", "scene", "link", "leave_out", "correction", "paragraph")
_LABELS = {
    "claim": r"핵심\s*(?:메시지|주장)|한\s*줄\s*주장|주장|주제",
    "scene": r"강조할\s*장면|중심\s*장면|핵심\s*장면",
    "link": r"직무와?의?\s*(?:연결|접점)|회사와?의?\s*(?:연결|접점)|지원\s*동기|입사\s*후\s*(?:계획|포부)",
    "leave_out": r"뺄\s*(?:말|내용|것)|제외할\s*내용",
}
_LABEL = {field: re.compile(r"^(?:이번\s*(?:글|문항)의?\s*)?(?:" + words + r")\s*(?:[:：]|[은는])\s*(.+)")
          for field, words in _LABELS.items()}
_CORRECTION = re.compile(
    r"정정|바로잡|사실과\s*달|실제로는|정확히는|잘못\s*(?:말|적|썼|됐)|"
    r"(?:제가|내가|저는|나는|제\s*역할|내\s*역할).{0,65}(?:맡|담당|했|아니|만들|직접|하기만|뿐|했어|했습)|"
    r"(?:역할|담당|결정|승인|보고|책임|수행|개발|참여).{0,40}(?:아니|않았|담당|였|했|했어|했습니다|맡)")
_EXCLUDE = re.compile(r"빼\s*(?:줘|주|달|고|자|야|겠|[.!]|$)|(?:삭제|제외)\s*(?:해|하|할)|(?:넣|쓰|언급하|적|포함하|담)지\s*(?:말|마)")
_KEEP = re.compile(r"빼지\s*마|(?:삭제|제외)하지\s*마|(?:기존|원래|나머지).{0,12}(?:그대로|유지해)")
_FORM_ONLY = re.compile(r"(?:오탈자|오타|줄바꿈|맞춤법|띄어쓰기|번역체|글자\s*수|글자수|문장\s*(?:수|길이)|어미|말투|문체|어투|분량|서식|줄여|늘려|짧게|간결하게|존댓말|반말|문장만|소제목)")
_REQUEST = re.compile(r"(?:해|써|줘|주세|달라|고쳐|바꿔|넣|강조|먼저|집중|위주|중심|앞세|부각|다루|시작|마무리|보여|끝내|살려|이어|진행|조정|대신|부터|이야기|설명|배치|쓰자|열자|빼)")
_SUBJECT_REQUEST = re.compile(
    r"(?:경험|사례|역할|장면|과정|근거|판단|선택|이유|계기|배경|성과|행동|결과|변화|갈등|교훈|배운 점|업무|계획|직무)"
    r"(?:을|를|은|는|도|만|부터|위주로)?\s*(?:강조|앞세|부각|보여|드러|다루|넣|빼|제외|추가|담아|설명|살려|이어)"
)
_ORDINALS = {"첫": 1, "한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4,
             "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
# '두 문단으로 써 줘'는 분량 요청이다. '두 번째 문단'처럼 위치를 지정한 경우만 받는다.
_PARAGRAPH = re.compile(
    r"(?<![0-9])([0-9]{1,2}|(?<![가-힣])(?:첫|(?:둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열|두|세|네)(?=\s*(?:번|째))))"
    r"\s*(?:번\s*째|째|번)?\s*문단")
_QUESTION = re.compile(r"[?？]|(?:일까|될까|어때|맞나|할까|나요|인가요|일지|할지|궁금해요)[.。!]*$")
_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]|<[/!]?\w|[\x60]{3}|\bsrc_[0-9a-f]{8,}")
_SPLIT = re.compile(r"(?<=[.?!。？！])\s+|\n+|(?<!\d,)(?<=,)\s+(?=(?:\d+|첫|두|둘|셋|세|넷|네)\s*(?:번째|째)?\s*문단)")
_HINT = (
    "이번 요청에서 사용자가 사실을 바로잡거나 글의 주장·장면·직무 연결·뺄 내용·특정 문단의 강조점을 "
    "직접 지정했을 때만 같은 초안 JSON에 plan_hints 배열을 덧붙일 수 있다. "
    "원소는 field(각각 correction, claim, scene, link, leave_out, paragraph)와 quote(이번 사용자 요청의 "
    "해당 문장을 그대로 발췌) 두 칸이다. 문장 표현·분량만 고치거나 질문하는 경우, 이전 대화나 AI가 "
    "제안한 내용은 넣지 않는다. 별도의 계획 블록은 출력하지 않는다."
)


def hint():
    return _HINT


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def notes(plan):
    """직접 확인한 문단별 요청만 쓴다. AI가 준 근거의 원문 좌표와 별개인 내 글의 문단 번호다."""
    raw = plan.get("paragraph_notes") if isinstance(plan, dict) else None
    found = {}
    for row in raw[:MAX_PARAGRAPHS] if isinstance(raw, list) else ():
        if not isinstance(row, dict):
            continue
        n, text = row.get("index"), _text(row.get("text"))
        if type(n) is int and 1 <= n <= MAX_PARAGRAPHS and text and len(text) <= MAX_LINE:
            found[n] = text
    return [{"index": n, "text": found[n]} for n in sorted(found)]


def extras(plan):
    result = {}
    if isinstance(plan, dict):
        if correction := _text(plan.get("correction")):
            result["correction"] = correction
        if rows := notes(plan):
            result["paragraph_notes"] = rows
    return result


def _candidate(text, hints):
    if (not 3 <= len(text) <= MAX_LINE or _INVALID.search(text) or _QUESTION.search(text)
            or text in ("정정합니다.", "정정할게요.", "정정할게.", "정정입니다.")):
        return None
    if _KEEP.search(text):
        return None
    for field, label in _LABEL.items():
        match = label.match(text)
        if match and not _FORM_ONLY.search(text):
            return dict(field=field, text=match.group(1).strip())
    field = hints.get(text)
    if (_FORM_ONLY.search(text) and not _CORRECTION.search(text)
            and not (_PARAGRAPH.search(text) and _SUBJECT_REQUEST.search(text))):
        return None
    positions = list(_PARAGRAPH.finditer(text))
    if positions and (_REQUEST.search(text) or field == "paragraph" or re.search(r"문단\s*[:：]\s*\S", text)):
        if len(positions) != 1:
            return None
        position = positions[0]
        ordinal = position[1]
        # ‘2~3문단’, ‘총 3문단’, ‘3문단으로’는 한 문단의 자리를 지정하지 않는다.
        prefix, suffix = text[:position.start()], text[position.end():]
        if re.search(r"\d\s*(?:[~～,·–-]|과|와|에서)\s*제?\s*$", prefix):
            return None
        if (ordinal.isdecimal() and not re.search(r"[번째]", position[0])
                and (re.search(r"(?:총|최대|최소|전체|대략|모두)\s*$", prefix)
                     or re.match(r"\s*(?:으로|정도|내외|분량|이상|이하|모두|전체|씩|분할|구성)", suffix))):
            return None
        n = int(ordinal) if ordinal.isdecimal() else _ORDINALS[ordinal]
        if 1 <= n <= MAX_PARAGRAPHS:
            return dict(field="paragraph", index=n, text=text)
        return None
    if _EXCLUDE.search(text):
        return dict(field="leave_out", text=text)
    if _CORRECTION.search(text):
        return dict(field="correction", text=text)
    if field and field != "paragraph":
        return dict(field=field, text=text)
    return None


def suggest(message, raw_hints=None, *, plan=None, prior=()):
    """모델의 분류는 보조 단서다. 모델이 만든 문장, 문단 번호, 사실, 과거 대화는 받지 않는다."""
    hints = {}
    for item in raw_hints[:MAX_CHANGES] if isinstance(raw_hints, list) else ():
        if isinstance(item, dict) and item.get("field") in _FIELDS:
            hints[_text(item.get("quote"))] = item["field"]
    current = plan or {}
    existing = {row["index"]: row["text"] for row in notes(current)}
    changes = {}
    candidates = [_candidate(line.strip(), hints) for line in _SPLIT.split(_text(message))]
    for item in [*prior, *candidates]:
        if not isinstance(item, dict) or item.get("field") not in _FIELDS:
            continue
        field, text = item["field"], _text(item.get("text"))
        n = item.get("index") if field == "paragraph" else None
        if field == "paragraph" and (type(n) is not int or not 1 <= n <= MAX_PARAGRAPHS):
            continue
        if not text or len(text) > MAX_LINE or _INVALID.search(text):
            continue
        before = existing.get(n, "") if n else _text(current.get(field))
        multi = field in ("correction", "leave_out")
        key = field, n, text if multi else ""
        if text == before or (multi and text in before.splitlines()):
            changes.pop(key, None)
        else:
            changes[key] = {"field": field, "text": text, **({"index": n} if n else {})}
    return list(changes.values())[-MAX_CHANGES:]


def history_for_request(rows, chat):
    """정한 내용을 옛 대화에서 중복 발췌하지 않는다. 화면과 저장된 대화는 바꾸지 않는다.

    아직 초안을 받지 않은 상담은 후보로 표시만 한다. 실제로 요청에 포함된 사용자 원문만
    요청 재료를 고르는 곳에서 확인하고, 이전 AI의 답은 구성 후보에서 제외한다.
    """
    if not any(str(row.get("context_token") or "").startswith("cover2:") for row in rows):
        return rows
    # 본문 없이 초안 카드만 있던 응답은 rows에 없다. 원래의 문답 순서에서 경계를 찾는다.
    users = {r.get("id"): r for r in rows if r.get("role") == "user" and r.get("id")}
    resolved, result = set(), {}
    consulting, reply = True, None
    for message in reversed(chat.get("messages") or []):
        if not isinstance(message, dict):
            continue
        if message.get("role") == "assistant":
            reply = message
            for patch in reply.get("patches") or []:
                if not isinstance(patch, dict):
                    continue
                consulting = False
                if (patch.get("proposal_status") in ("accepted", "edited", "discarded")
                        and (patch.get("target_ref") or {}).get("revision_schema") == 1):
                    resolved.update(r["text"] for r in (patch.get("data") or {}).get("plan_changes") or []
                                    if isinstance(r, dict) and isinstance(r.get("text"), str))
            continue
        row = users.get(message.get("id"))
        if not row:
            reply = None
            continue
        if resolved and not row.get("pinned"):
            original = _SPLIT.split(row["text"])
            kept = []
            for part in original:
                line = part.strip()
                match = _candidate(line, {}) or {}
                if line not in resolved and match.get("text") not in resolved:
                    kept.append(part)
            if len(kept) != len(original):
                row = dict(row, text="\n".join(kept).strip())
        if consulting and reply and not reply.get("patches") and reply.get("context_token") == row.get("context_token"):
            row = dict(row, consultation=True)
        result[row["id"]] = row
        reply = None
    return [item for row in rows if (item := result.get(row.get("id"), row))["text"]]


def apply(plan, offered, indices):
    """사용자가 확인한 줄만 합친다. 요청으로 임의의 경험이나 근거 좌표를 지정할 수 없다."""
    if (not isinstance(indices, list) or not isinstance(offered, list) or not indices
            or len(indices) > MAX_CHANGES or any(type(i) is not int or i < 0 or i >= len(offered) for i in indices)
            or len(set(indices)) != len(indices)):
        raise ValueError("본문과 함께 받을 구성을 다시 확인해 주세요.")
    updated = dict(plan or {})
    ordered = {row["index"]: row["text"] for row in notes(updated)}
    for i in sorted(indices):
        row = offered[i]
        if not isinstance(row, dict):
            raise ValueError("다시 확인할 수 없는 구성이에요.")
        field, text = row.get("field"), _text(row.get("text"))
        if (not text or len(text) > MAX_LINE or _INVALID.search(text)
                or (field == "paragraph" and (type(row.get("index")) is not int or not 1 <= row["index"] <= MAX_PARAGRAPHS))):
            raise ValueError("지금 초안의 요청을 다시 확인해 주세요.")
        if field == "paragraph":
            ordered[row["index"]] = text
        elif field in ("correction", "leave_out"):
            lines = _text(updated.get(field)).splitlines()
            if text not in lines:
                updated[field] = "\n".join([*lines, text])
        elif field in ("scene", "link", "claim"):
            updated[field] = text
            if field == "scene":
                for meta in ("scene_source_valid", "scene_warning", "scene_match_level"):
                    updated.pop(meta, None)
        else:
            raise ValueError("이 문항의 구성에 넣을 수 없는 항목이에요.")
    if ordered:
        updated["paragraph_notes"] = [dict(index=n, text=ordered[n]) for n in sorted(ordered)]
    return updated
