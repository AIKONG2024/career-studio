"""AI 미완료 답(비정상 종료·빈 답) 및 깨진 초안 JSON 블록 감지와 보존 도우미(u9-07, u7-01, u9-08)."""

import re

_BROKEN_V3_FENCE_RE = re.compile(r"```[ \t]*v3-[a-z-]+[\s\S]*?(?:```|$)", re.IGNORECASE)
_ANY_JSON_FENCE_RE = re.compile(r"```[ \t]*json\b[\s\S]*?(?:```|$)", re.IGNORECASE)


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

    if not (has_broken_v3_fence or missing_intel or missing_plan):
        return clean, out_patches

    visible_note = _BROKEN_V3_FENCE_RE.sub("", clean)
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
