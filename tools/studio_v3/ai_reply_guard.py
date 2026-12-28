"""AI 미완료 답(비정상 종료·빈 답) 및 깨진 초안 JSON 블록 감지와 보존 도우미(u9-07, u7-01, u9-08)."""

import json
import re

# 닫는 울타리는 줄 끝의 ``` 만 본다(글 안의 ``` 에서 끊어 나머지가 화면에 남지 않게)
_BROKEN_V3_FENCE_RE = re.compile(r"```[ \t]*v3-[a-z-]+[\s\S]*?(?:```[ \t]*(?=\r?\n|$)|$)", re.IGNORECASE)
_ANY_JSON_FENCE_RE = re.compile(r"```[ \t]*json\b[\s\S]*?(?:```|$)", re.IGNORECASE)


# 울타리 없이(또는 ```json 으로) 온 초안 JSON 의 첫머리
_LOOSE_OBJECT_RE = re.compile(r'(?:```[ \t]*(?:json)?[ \t]*\r?\n\s*|^[ \t]*)\{(?=\s*"[a-z_]+"\s*:)', re.MULTILINE | re.IGNORECASE)
_DRAFT_KEY_RE = re.compile(r'"(?:text|cards|blocks|slides|entries|bullets_by_source|variant_a|claim|company_summary)"\s*:')
_FENCE_TAIL_RE = re.compile(r"\s*,?\s*```[ \t]*")


def read_json_object(text: str, start: int):
    """text[start] 의 '{' 부터 짝이 맞는 '}' 까지를 읽어 (객체, 끝 자리)를 돌려준다. 못 읽으면 None.

    AI 가 흔히 어기는 두 가지(글 안의 실제 줄바꿈·탭, 끝 쉼표)만 너그럽게 읽는다.
    닫는 괄호가 오지 않은 답은 끊긴 것이므로 지어 닫지 않는다.
    """
    out, depth, in_str, escaped = [], 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
            if depth > 48:
                return None
        elif ch in "}]":
            depth -= 1
            last = len(out) - 1
            while last >= 0 and out[last].isspace():
                last -= 1
            if last >= 0 and out[last] == ",":
                del out[last]
        out.append(ch)
        if depth == 0:
            try:
                data = json.loads("".join(out), strict=False)
                # 저장한 뒤 다시 읽고 UTF-8 응답으로 내보낼 수 있는 값만 허용한다.
                json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except (ValueError, RecursionError, OverflowError):
                return None
            return (data, i + 1) if isinstance(data, dict) else None
    return None


def block_end(text: str, end: int):
    """객체가 끝난 자리 뒤를 보고 블록의 끝을 정한다. JSON 이 더 이어지면(너무 일찍 닫힘) None."""
    fence = _FENCE_TAIL_RE.match(text, end)
    if fence:
        return fence.end()
    rest = text[end:].lstrip()
    return None if rest[:1] and rest[:1] in ',":}]' else end


def _strip_loose_draft(text: str):
    """울타리 밖에 남은 초안 JSON 을 걷어낸 글을 돌려준다. 없으면 None."""
    for m in _LOOSE_OBJECT_RE.finditer(text):
        brace = m.end() - 1
        found = read_json_object(text, brace)
        end = block_end(text, found[1]) if found else None
        if _DRAFT_KEY_RE.search(text, brace, end or len(text)):
            return text[: m.start()] + (text[end:] if end else "")
    return None


# 단추로 부탁한 것의 방식. 말만 다시 보내면 '고른 문장만 · 계획만' 같은 약속이 빠져 글 전체의 초안이 온다
_ASK_KEYS = ("reader_review", "split_mode", "plan_mode", "ab_mode", "compare_mode", "rewrite_sentences", "rewrite_at",
             "exclude_items", "consult", "write_new", "fast_track")


def remember_ask(patch: dict, body: dict) -> dict:
    """못 쓴 답의 카드에 부탁한 방식을 남긴다. 화면의 '다시 부탁하기'가 같은 방식으로 다시 보낸다."""
    asked = {k: body[k] for k in _ASK_KEYS if body.get(k)}
    if asked and patch.get("kind") in ("v3-broken-patch", "v3-incomplete-reply") and isinstance(patch.get("data"), dict):
        patch["data"]["retry_opts"] = asked
    return patch


def make_incomplete_patch(
    user_msg: str,
    partial_text: str = "",
    returncode=None,
    reason: str = "incomplete",
    detail: str = "",
) -> dict:
    """AI가 답을 끝내지 못했을 때 대화에 남길 진단 패치를 만든다(정상 답과 구분)."""
    return {
        "kind": "v3-incomplete-reply",
        "data": {
            "reason": reason,
            "message": "AI가 답을 끝내지 못했어요.",
            "detail": (detail or "").strip(),
            "partial_text": (partial_text or "").strip(),
            "returncode": returncode,
            "retry_message": (user_msg or "").strip(),
        },
    }


# 짧은 보충 질문 뒤에 설명이나 감사 인사가 붙은 답도 다음 차례로 이어야 한다.
# 형식이 깨진 카드나 본문이라고 명시된 글은 따로 진단한다. 이 판정으로 초안을 만들지는 않는다.
_ASK_USER = re.compile(
    r"(?:있었|없었|있|없|어땠|달라졌|였|했|같|됐|였던\s*건|맞)(?:나요|을까요|는지요|인가요|습니까)\s*[?？]"
    r"|(?:될|괜찮을|좋을|맞을)까요\s*[?？]|"
    r"(?:시|셨|이신|하실|하신|으실|신|실|주실|드릴|좋을)(?:가요|지요|나요|까요|는지요|습니까|세요|래요)\s*[?？]"
    r"|(?:알려|말씀해|들려|적어|공유해|답해)\s*주(?:실|시겠|실\s*수\s*있|실\s*수\s*있을|실\s*수\s*있으실)(?:나요|을까요|까요|어요|습니까|겠어요)\s*[?？]"
    r"|(?:어떤|무엇|언제|어디|왜|어떻게|누가|얼마나)[^\n?!？]{0,110}(?:인가요|나요|까요|세요|습니까|신지요|했어요)\s*[?？]"
)
_WAITING_FOR_USER = re.compile(
    r"(?:문항|목표|근거|계획|기록|답|자료|정보|이유|부분|내용|경험|사실|결과|설명)[^\n.?!？]{0,38}(?:없|부족|비어|빠졌|필요|담겨 있지|확인하기 어렵|알 수 없|드러나지)"
    r"|(?:한\s*가지|한\s*개|먼저|초안[을를]?\s*쓰기\s*전|쓰기\s*전에)[^\n.?!？]{0,32}(?:묻|물어|여쭙|여쭤|질문|확인|알려)"
    r"|(?:알려|말씀해|들려|적어|답해)\s*주(?:시면|세요|시겠|실\s*수|셔야)"
)


def asks_for_clarification(text):
    """초안 없이 남긴 실제 확인 질문만 다음 작성 요청으로 이어 준다."""
    text = (text or "").strip()
    if not text or looks_like_plain_draft(text):
        return False
    return bool(_ASK_USER.search(text) or re.search(
        r"(?:[까가나지]요|습니까|어요|될지|맞는지)\s*[?？]|"
        r"(?:알려|말씀해|들려|골라|정해|적어|답해|확인해)\s*주세요[.。!]?\s*$", text))


def looks_like_plain_draft(text):
    """일반 답이나 빠진 사실을 묻는 질문은 그대로 둔다. 서술한 초안을 제안으로 바꾸지 않는다."""
    text = (text or "").strip()
    if re.search(r"(?:초안|수정안|최종안)(?:입니다|을 보여|을 드립|을 준비|을 적었)|^\s*\[(경력|주요 업무|담당|프로젝트)", text, re.M):
        return True
    if len(text) < 90 or "\n" not in text or text.endswith(("?", "？")):
        return False
    return not (_ASK_USER.search(text) and _WAITING_FOR_USER.search(text))


def answer_text(clean):
    """대화만 부탁한 차례에 붙은 초안은 받기·복구·재시도 카드 어느 쪽에도 남기지 않는다."""
    text = _ANY_JSON_FENCE_RE.sub("", _BROKEN_V3_FENCE_RE.sub("", clean or ""))
    first = _LOOSE_OBJECT_RE.search(text)
    if first:
        text = text[:first.start()]
    return text.strip()


def inspect_broken_patches(
    mode: str,
    raw_text: str,
    clean_text: str,
    patches: list,
    user_msg: str,
    plan_mode: bool = False,
) -> tuple:
    """parse_v3_patches 뒤에도 깨져서 남은 v3-* 블록이나 필수 초안 누락을 찾아 v3-broken-patch로 보존한다."""
    raw = (raw_text or "").strip()
    clean = clean_text or ""
    out_patches = list(patches or [])
    for p in out_patches:  # 모양이 틀려 이미 카드가 된 것에는 다시 부탁할 말을 채운다
        if p.get("kind") == "v3-broken-patch" and not (p.get("data") or {}).get("retry_message"):
            p["data"]["retry_message"] = (user_msg or "").strip()
    has_broken = any(p.get("kind") == "v3-broken-patch" for p in out_patches)

    has_broken_v3_fence = bool(_BROKEN_V3_FENCE_RE.search(clean))
    missing_intel = (mode == "target_intel") and not any(
        p.get("kind") == "v3-target-intel" for p in out_patches
    )
    missing_plan = (
        mode == "write"
        and bool(plan_mode)
        and not any(p.get("kind") == "v3-cover-plan" for p in out_patches)
        and bool(_BROKEN_V3_FENCE_RE.search(clean) or _ANY_JSON_FENCE_RE.search(clean))
    )

    loose = None if out_patches else _strip_loose_draft(clean)

    if has_broken or not (has_broken_v3_fence or missing_intel or missing_plan or loose is not None):
        return clean, out_patches

    visible_note = _BROKEN_V3_FENCE_RE.sub("", clean if loose is None else loose)
    if missing_intel or missing_plan:
        visible_note = _ANY_JSON_FENCE_RE.sub("", visible_note)
    visible_note = visible_note.strip()

    out_patches.append(
        {
            "kind": "v3-broken-patch",
            "data": {
                "message": "초안의 모양이 깨져서 카드로 만들지 못했어요.",
                "raw_text": raw,
                "retry_message": (user_msg or "").strip(),
            },
        }
    )
    return visible_note, out_patches
