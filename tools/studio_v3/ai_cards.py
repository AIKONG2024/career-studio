"""AI 답에서 카드(v3-* 블록)를 뽑고 글에 섞인 소스 번호를 제목으로 바꾼다."""
import re

import ai_reply_guard as v3_reply_guard  # noqa: E402
import reply_shapes as v3_reply_shapes  # noqa: E402


V3_OPEN_RE = re.compile(r"```[ \t]*(v3-[a-z-]+)\s*(?=\{)")
JSON_OPEN_RE = re.compile(r"```[ \t]*(?:json)?[ \t]*\r?\n\s*(?=\{)", re.I)
TOOL_XML_RE = re.compile(
    r"<((?:antml:)?(?:function_calls|invoke))\b[\s\S]*?</\1>"
    r"|<antml:(?:function_calls|invoke)\b[\s\S]*$"
    r"|<function_calls\b[\s\S]*$",
    re.I,
)
SRC_ID_RE = re.compile(r"\bsrc_[0-9a-f]{8,16}\b", re.ASCII)


def _take_blocks(text: str, open_re, kind_of) -> str:
    """open_re 로 시작하는 JSON 블록마다 kind_of(여는 자리, 객체)를 불러, 종류를 받은 블록만 글에서 뺀다."""
    kept, pos = [], 0
    for m in open_re.finditer(text):
        if m.start() < pos:
            continue
        found = v3_reply_guard.read_json_object(text, m.end())
        end = v3_reply_guard.block_end(text, found[1]) if found else None
        if end is None or not kind_of(m, found[0]):
            continue
        kept.append(text[pos:m.start()])
        pos = end
    kept.append(text[pos:])
    return "".join(kept)


def parse_v3_patches(text: str) -> tuple:
    patches = []

    def _collect(m, data):
        kind = m.group(1)
        # 상태와 재시도 내용은 서버가 만든다. 모델이 보낸 같은 이름의 블록은 신뢰하지 않는다.
        if kind in ("v3-broken-patch", "v3-incomplete-reply"):
            return False
        patches.append({"kind": kind, "data": data})
        return True

    clean = _take_blocks(text or "", V3_OPEN_RE, _collect)

    # 에이전트가 ```v3-... 대신 실수로 ```json 으로 패치를 내보낸 경우도 자동 구출해 채팅창 코드 노출을 차단한다
    if not patches:
        def _collect_json(m, data):
            if isinstance(data.get("cards"), list):
                patches.append({"kind": "v3-card-split", "data": data})
                return True
            if "blocks" in data or "next_chips" in data:
                patches.append({"kind": "v3-source-card", "data": data})
                return True
            if "claim" in data and "scene" in data and "text" not in data:
                patches.append({"kind": "v3-cover-plan", "data": data})
                return True
            if "variant_a" in data and "variant_b" in data:
                patches.append({"kind": "v3-cover-ab", "data": data})
                return True
            if "text" in data and ("used_sources" in data or "note" in data):
                patches.append({"kind": "v3-cover-draft", "data": data})
                return True
            if "company_summary" in data and "posting_breakdown" in data:
                patches.append({"kind": "v3-target-intel", "data": data})
                return True
            if isinstance(data.get("entries"), list):
                patches.append({"kind": "v3-record-patch", "data": data})
                return True
            if "bullets_by_source" in data:
                patches.append({"kind": "v3-resume-patch", "data": data})
                return True
            if "slides" in data and isinstance(data.get("slides"), list):
                patches.append({"kind": "v3-portfolio-patch", "data": data})
                return True
            return False

        clean = _take_blocks(clean, JSON_OPEN_RE, _collect_json)

    # 혹시 도구 호출 XML(<invoke>, <function_calls>)이 텍스트로 흘러나왔으면 말끔히 제거
    clean = TOOL_XML_RE.sub("", clean).strip()
    # 칸의 모양은 읽은 직후에 한 번만 본다. 뒤의 다듬기·저장·화면은 맞는 모양만 받는다
    return clean, v3_reply_shapes.check_patches(patches, text or "")


def sanitize_source_ids_in_text(text: str, id_to_title: dict) -> str:
    """사용자가 읽는 자연어 문장에 실수로 섞인 내부 src_... ID를 한글 제목으로 치환한다."""
    if not text or "src_" not in text:
        return text or ""

    def _repl(m):
        sid = m.group(0)
        return id_to_title.get(sid) or "선택하지 않은 경험"

    # '(src_xxxx)' 처럼 제목 뒤에 괄호로 중복 표기된 경우 깔끔히 정리
    out = re.sub(r"\s*\((src_[0-9a-f]{8,16})\)", lambda m: "" if m.group(1) in id_to_title else m.group(0), text)
    return SRC_ID_RE.sub(_repl, out)


def sanitize_intel_obj(obj, id_to_title: dict, _key: str = ""):
    """v3-target-intel JSON에서 구조적 ID 필드를 제외한 모든 사용자 노출 문자열의 src_... ID를 치환한다."""
    if _key in ("source_id", "recommended_source_ids"):
        return obj
    if isinstance(obj, str):
        return sanitize_source_ids_in_text(obj, id_to_title)
    if isinstance(obj, list):
        return [sanitize_intel_obj(x, id_to_title, "") for x in obj]
    if isinstance(obj, dict):
        return {k: sanitize_intel_obj(v, id_to_title, k) for k, v in obj.items()}
    return obj
