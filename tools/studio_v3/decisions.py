#!/usr/bin/env python3
"""커리어 스튜디오 v3 글의 결정(방법/양식/글의결정.json) 읽기 · 유형 추천 · 프롬프트 조립 모듈.

설계 원칙:
- 기준 글(이름, 한 줄 풀이, 결정과 까닭, 계획의 칸, 쓴 뒤의 물음, 피할 것)의 하나뿐인 자리는
  방법/양식/글의결정.json 이다. 코드와 화면에 따로 적지 않고 여기서 읽어 쓴다.
- 양식 파일이 없는 자리(설치본, 빈 연습 폴더 등)에서는 빈 목록을 돌려주고 오류를 내지 않는다.
- 합격 글의 문장과 표현은 어디에도 넣지 않는다.
"""
import json
import pathlib
import re
import secrets
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
import exp_gauge  # noqa: E402
import rlhf as v3_rlhf  # noqa: E402

FORM_PATH = ROOT / "방법" / "양식" / "글의결정.json"
DEFAULT_GROUP = "기본"


def load_form(form_path=None) -> dict:
    """방법/양식/글의결정.json 을 읽는다. 파일이 없거나 깨져 있으면 빈 dict 를 돌려준다."""
    p = pathlib.Path(form_path) if form_path is not None else FORM_PATH
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get_plan_spec(form_path=None) -> dict:
    """쓰기 전 계획의 안내와 칸 목록(plan.fields)을 돌려준다."""
    form = load_form(form_path)
    plan = form.get("plan") if isinstance(form.get("plan"), dict) else {}
    fields = plan.get("fields") if isinstance(plan.get("fields"), list) else []
    ans_field = plan.get("answer_field") if isinstance(plan.get("answer_field"), dict) else None
    out = {
        "intro": str(plan.get("intro") or ""),
        "fields": [dict(f) for f in fields if isinstance(f, dict) and f.get("key")],
    }
    if ans_field and ans_field.get("key"):
        out["answer_field"] = dict(ans_field)
    return out


def get_checks_spec(form_path=None) -> list:
    """쓴 뒤의 점검 물음 목록(checks)을 돌려준다."""
    form = load_form(form_path)
    checks = form.get("checks") if isinstance(form.get("checks"), list) else []
    return [dict(c) for c in checks if isinstance(c, dict) and c.get("key")]


def get_avoid_list(form_path=None) -> list:
    """피할 것 목록(avoid)을 돌려준다."""
    form = load_form(form_path)
    avoid = form.get("avoid") if isinstance(form.get("avoid"), list) else []
    out = []
    for a in avoid:
        if isinstance(a, dict) and a.get("what"):
            entry = dict(a)
            if entry.get("seen"):
                entry["seen"] = _neutralize_owner_eval_text(entry["seen"])
            out.append(entry)
    return out


DEFAULT_ORIGIN_NOTE = "이 유형은 고른 합격 글 몇 편을 AI 가 읽고, 쓴 사람이 한 결정과 그 까닭을 정리한 거예요."


def _get_origin_note(form: dict) -> str:
    basis = form.get("basis") if isinstance(form.get("basis"), dict) else {}
    note = str(basis.get("origin_note") or "").strip()
    return note or DEFAULT_ORIGIN_NOTE


def _neutralize_owner_eval_text(text: str) -> str:
    """표준 파일 원문을 지우지 않되, 다른 사람이 쓰는 화면에서 '내가 평가한 글'로 오해되지 않게 표현만 중립화한다."""
    s = str(text or "")
    if not s:
        return ""
    replacements = (
        ("좋아요를 붙이신 글 가운데", "주인이 읽고 정리한 합격 글 가운데"),
        ("좋아요를 붙이신 글에서", "주인이 읽고 정리한 합격 글에서"),
        ("싫어요를 붙이신 글에서", "주인이 아쉬웠던 합격 글 사례에서"),
        ("좋다고 하신 글의 메모가", "주인이 참고한 합격 글 메모가"),
        ("판단이 보이는 문장에 좋음 표시를 붙이셨어요.", "판단이 드러난 문장이 읽기 좋다는 정리가 있었어요."),
    )
    for old, new in replacements:
        s = s.replace(old, new)
    return s


def _format_seen_text(seen: dict, origin_note: str = DEFAULT_ORIGIN_NOTE) -> str:
    if not isinstance(seen, dict):
        return origin_note
    like = seen.get("like")
    if isinstance(like, int) and like > 0:
        return origin_note
    return origin_note


def _decorate_type_item(group_name: str, raw: dict, origin_note: str = DEFAULT_ORIGIN_NOTE) -> dict:
    tid = str(raw.get("id") or "").strip()
    seen = raw.get("seen") if isinstance(raw.get("seen"), dict) else {}
    decs = raw.get("decisions") if isinstance(raw.get("decisions"), list) else []
    return {
        "key": "%s:%s" % (group_name, tid),
        "id": tid,
        "group": group_name,
        "name": str(raw.get("name") or ""),
        "one_line": str(raw.get("one_line") or ""),
        "seen": {
            "like": int(seen.get("like") or 0),
            "note": str(seen.get("note") or ""),
            "text": _format_seen_text(seen, origin_note=origin_note),
        },
        "decisions": [
            {
                "do": str(d.get("do") or ""),
                "why": _neutralize_owner_eval_text(d.get("why") or ""),
                "basis": "주인의 정리 메모" if str(d.get("basis") or "") in ("사용자의 메모", "사용자의 표시") else str(d.get("basis") or ""),
            }
            for d in decs
            if isinstance(d, dict) and d.get("do")
        ],
    }


def list_types_for_question(question_title: str, form_path=None) -> dict:
    """문항 제목에서 문항 유형을 읽어 맞는 글의 결정 유형 목록과 계획·점검 양식을 돌려준다."""
    form = load_form(form_path)
    plan_spec = get_plan_spec(form_path)
    checks_spec = get_checks_spec(form_path)
    avoid_list = get_avoid_list(form_path)
    basis = form.get("basis") if isinstance(form.get("basis"), dict) else {}

    if not form:
        return {
            "available": False,
            "qtype": "",
            "detected_qtypes": [],
            "fallback_group": "",
            "note": "글의 결정 양식 파일이 없어 유형을 불러오지 못했어요.",
            "items": [],
            "plan": plan_spec,
            "checks": checks_spec,
            "avoid": avoid_list,
            "basis": basis,
        }

    title = (question_title or "").strip()
    if v3_ai.is_blank_cover_title(title):
        return {
            "available": True,
            "qtype": "",
            "detected_qtypes": [],
            "fallback_group": "",
            "note": "문항을 먼저 적으면 맞는 글의 유형을 보여 드려요.",
            "items": [],
            "plan": plan_spec,
            "checks": checks_spec,
            "avoid": avoid_list,
            "basis": basis,
        }

    types_map = form.get("types") if isinstance(form.get("types"), dict) else {}
    detected = v3_ai.detect_question_types(title)
    chosen_group = ""
    raw_list = []
    for qt in detected:
        cand = types_map.get(qt)
        if isinstance(cand, list) and cand:
            chosen_group = qt
            raw_list = cand
            break

    fallback_group = ""
    if not raw_list:
        default_list = types_map.get(DEFAULT_GROUP)
        if isinstance(default_list, list) and default_list:
            chosen_group = DEFAULT_GROUP
            fallback_group = DEFAULT_GROUP
            raw_list = default_list

    origin_note = _get_origin_note(form)
    items = [_decorate_type_item(chosen_group, r, origin_note=origin_note) for r in raw_list if isinstance(r, dict) and r.get("id")]
    return {
        "available": True,
        "qtype": detected[0] if detected else chosen_group,
        "detected_qtypes": detected,
        "fallback_group": fallback_group,
        "note": "",
        "items": items,
        "plan": plan_spec,
        "checks": checks_spec,
        "avoid": avoid_list,
        "basis": basis,
    }


def get_decision_type(type_id: str, qtype_hint: str = "", form_path=None):
    """저장된 유형 키('<그룹>:<id>' 또는 '<id>')로 유형 하나를 찾는다."""
    raw_key = str(type_id or "").strip()
    if not raw_key:
        return None
    form = load_form(form_path)
    types_map = form.get("types") if isinstance(form.get("types"), dict) else {}
    if not types_map:
        return None

    origin_note = _get_origin_note(form)
    if ":" in raw_key:
        grp, tid = raw_key.split(":", 1)
        for item in types_map.get(grp) or []:
            if isinstance(item, dict) and item.get("id") == tid:
                return _decorate_type_item(grp, item, origin_note=origin_note)
        return None

    # 그룹 접두사가 없는 경우 qtype_hint 우선 검색 후 전체 검색
    search_order = []
    if qtype_hint and qtype_hint in types_map:
        search_order.append(qtype_hint)
    for grp in types_map.keys():
        if grp not in search_order:
            search_order.append(grp)
    for grp in search_order:
        for item in types_map.get(grp) or []:
            if isinstance(item, dict) and item.get("id") == raw_key:
                return _decorate_type_item(grp, item, origin_note=origin_note)
    return None


def format_decision_type_prompt(
    type_id: str,
    qtype_hint: str = "",
    include_avoid: bool = True,
    form_path=None,
) -> str:
    """고른 글의 유형(결정과 까닭 + 피할 것)을 AI 프롬프트에 넣을 블록 문자열로 만든다.
    outbound.py 의 글자 수 계산에서도 이 함수를 그대로 쓴다.
    """
    dtype = get_decision_type(type_id, qtype_hint=qtype_hint, form_path=form_path)
    if not dtype:
        return ""
    lines = [
        "<고른 글의 유형: 결정과 까닭>",
        "유형: %s — %s" % (dtype["name"], dtype["one_line"]),
        "아래 결정의 차례와 까닭을 따라 글을 구성하라(합격 글의 문장을 흉내 내거나 옮겨 쓰지 말고, 결정의 뜻만 따른다):",
    ]
    for idx, dec in enumerate(dtype["decisions"], 1):
        basis_txt = (" [%s]" % dec["basis"]) if dec.get("basis") else ""
        lines.append("%d. %s" % (idx, dec["do"]))
        if dec.get("why"):
            lines.append("   - 까닭: %s%s" % (dec["why"], basis_txt))
    if include_avoid:
        avoid = get_avoid_list(form_path)
        if avoid:
            lines.append("피할 것:")
            for a in avoid:
                seen_txt = (" (%s)" % a["seen"]) if a.get("seen") else ""
                lines.append("- %s%s" % (a["what"], seen_txt))
    lines.append("</고른 글의 유형: 결정과 까닭>")
    return "\n".join(lines)


PLAN_FIELD_KEYS = ("claim", "scene", "link", "leave_out", "ask_me")
_INLINE_Q_SPLIT_RE = re.compile(r"\s+(?=(?:\d+[.)]|[①-⑩]|Q\d+[.:]?)\s*)")
_LEADING_Q_MARKER_RE = re.compile(r"^\s*(?:[-·•*]\s+|\d+[.)]\s*|[①-⑩]\s*|Q\d+[.:]?\s*)")


def split_ask_me_questions(ask_me: str) -> list:
    """'나에게 물어볼 것' 문자열을 줄바꿈이나 번호 기준으로 개별 물음 목록으로 나눈다.
    나누지 못하면 원문 하나를 그대로 돌려준다.
    """
    raw = str(ask_me or "").strip()
    if not raw:
        return []
    parts = []
    for line in raw.splitlines():
        ln = line.strip()
        if not ln:
            continue
        sub_items = _INLINE_Q_SPLIT_RE.split(ln)
        for sub in sub_items:
            cleaned = _LEADING_Q_MARKER_RE.sub("", sub.strip()).strip()
            if cleaned:
                parts.append(cleaned)
    return parts if parts else [raw]


def normalize_ask_answers(raw_answers) -> list:
    """사용자가 '나에게 물어볼 것'에 적은 답 목록을 정리한다."""
    if not isinstance(raw_answers, list):
        return []
    out = []
    for entry in raw_answers:
        if not isinstance(entry, dict):
            continue
        q = str(entry.get("question") or "").strip()
        a = str(entry.get("answer") or "").strip()
        if q or a:
            out.append({"question": q, "answer": a})
    return out


def partition_plan_questions(plan: dict) -> tuple:
    """계획의 ask_me 물음과 ask_answers 를 대조해 (답한 목록, 답하지 않은 물음 목록)을 돌려준다."""
    norm = normalize_plan_data(plan)
    questions = split_ask_me_questions(norm.get("ask_me") or "")
    raw_answers = norm.get("ask_answers") or []

    by_q = {}
    for item in raw_answers:
        q_key = item.get("question") or ""
        if q_key and q_key not in by_q:
            by_q[q_key] = item.get("answer") or ""

    answered = []
    unanswered = []
    used_qs = set()
    for idx, q in enumerate(questions):
        ans = by_q.get(q, "")
        if not ans and idx < len(raw_answers) and not raw_answers[idx].get("question"):
            ans = raw_answers[idx].get("answer") or ""
        if ans:
            answered.append({"question": q, "answer": ans})
        else:
            unanswered.append(q)
        used_qs.add(q)

    # ask_me 가 비워졌거나 문구가 바뀌었더라도 사용자가 직접 적어 둔 답은 유실하지 않고 포함한다
    for item in raw_answers:
        q_txt = item.get("question") or ""
        a_txt = item.get("answer") or ""
        if a_txt and q_txt not in used_qs:
            answered.append({"question": q_txt, "answer": a_txt})
            if q_txt:
                used_qs.add(q_txt)

    return answered, unanswered


def normalize_plan_data(raw: dict) -> dict:
    """계획 5칸과 장면 출처 칸, 사용자 답 칸을 안전하게 정리한다."""
    d = raw if isinstance(raw, dict) else {}
    out = {}
    for k in PLAN_FIELD_KEYS:
        v = d.get(k)
        if isinstance(v, list):
            out[k] = "\n".join(str(x).strip() for x in v if str(x).strip())
        else:
            out[k] = str(v or "").strip()
    out["scene_source_id"] = str(d.get("scene_source_id") or "").strip()
    out["scene_source_title"] = str(d.get("scene_source_title") or "").strip()
    if "scene_source_valid" in d:
        out["scene_source_valid"] = bool(d.get("scene_source_valid"))
    if "scene_warning" in d:
        out["scene_warning"] = str(d.get("scene_warning") or "").strip()
    ask_answers = normalize_ask_answers(d.get("ask_answers"))
    if ask_answers or "ask_answers" in d:
        out["ask_answers"] = ask_answers
    if d.get("updated_at"):
        out["updated_at"] = str(d["updated_at"])
    return out


def has_saved_plan(plan) -> bool:
    if not isinstance(plan, dict):
        return False
    if any(str(plan.get(k) or "").strip() for k in PLAN_FIELD_KEYS):
        return True
    for item in normalize_ask_answers(plan.get("ask_answers")):
        if item.get("answer"):
            return True
    return False


def validate_plan_scene(plan_data: dict, selected_sources: list, all_sources: list = None) -> dict:
    """AI가 짠 계획의 '근거로 쓸 장면'이 이 문항에 고른 소스 안에 있는지 확인한다.
    고르지 않은 소스를 가리키거나 고른 소스와 맞지 않으면 계획은 그대로 보이되
    scene_source_valid=False 와 '고른 소스에 없는 장면이에요' 경고를 붙인다.
    """
    norm = normalize_plan_data(plan_data)
    id_to_title = {s["id"]: s.get("title") or "" for s in (all_sources or selected_sources or []) if isinstance(s, dict) and s.get("id")}
    for k in PLAN_FIELD_KEYS:
        norm[k] = v3_ai.sanitize_source_ids_in_text(norm[k], id_to_title)
    if norm.get("ask_answers"):
        norm["ask_answers"] = [
            {
                "question": v3_ai.sanitize_source_ids_in_text(it.get("question") or "", id_to_title),
                "answer": v3_ai.sanitize_source_ids_in_text(it.get("answer") or "", id_to_title),
            }
            for it in norm["ask_answers"]
        ]

    sel_list = [s for s in (selected_sources or []) if isinstance(s, dict) and s.get("id")]
    sel_by_id = {s["id"]: s for s in sel_list}
    sel_by_title = {(s.get("title") or "").strip().lower(): s for s in sel_list if (s.get("title") or "").strip()}

    sid = norm["scene_source_id"]
    stitle = norm["scene_source_title"]
    scene_txt = norm["scene"]

    if sid and sid in sel_by_id:
        norm["scene_source_id"] = sid
        norm["scene_source_title"] = sel_by_id[sid].get("title") or stitle
        norm["scene_source_valid"] = True
        norm["scene_warning"] = ""
        return norm

    if not sid and stitle and stitle.lower() in sel_by_title:
        matched = sel_by_title[stitle.lower()]
        norm["scene_source_id"] = matched["id"]
        norm["scene_source_title"] = matched.get("title") or stitle
        norm["scene_source_valid"] = True
        norm["scene_warning"] = ""
        return norm

    # 장면을 비워 두고 나에게 물음으로 남긴 경우는 정상
    if not scene_txt and not sid and not stitle:
        norm["scene_source_valid"] = True
        norm["scene_warning"] = ""
        return norm

    # 고른 소스에 없는 ID/제목을 가리켰거나, 장면을 적었는데 고른 소스를 가리키지 못한 경우
    if sid and sid in id_to_title and not stitle:
        norm["scene_source_title"] = id_to_title[sid]
    norm["scene_source_valid"] = False
    norm["scene_warning"] = "고른 소스에 없는 장면이에요"
    return norm


def format_plan_prompt(plan: dict, form_path=None) -> str:
    """사용자가 받은(또는 직접 적은) 계획을 AI 프롬프트에 넣을 블록 문자열로 만든다.
    outbound.py 의 글자 수 계산에서도 이 함수를 그대로 쓴다.
    """
    if not has_saved_plan(plan):
        return ""
    norm = normalize_plan_data(plan)
    spec = get_plan_spec(form_path)
    label_map = {f["key"]: f.get("label") or f["key"] for f in spec["fields"]}
    lines = [
        "<먼저 짠 글의 계획>",
        "- 계획의 주장과 장면으로 쓴다. 계획에 없는 사실과 숫자를 보태지 않는다.",
        "- '뺄 것'에 적힌 내용은 넣지 않는다.",
    ]
    for k in PLAN_FIELD_KEYS:
        if k == "ask_me":
            continue
        val = norm.get(k) or ""
        if not val:
            continue
        lbl = label_map.get(k, k)
        if k == "scene" and norm.get("scene_source_title"):
            lines.append("- %s (출처 소스: %s): %s" % (lbl, norm["scene_source_title"], val))
        else:
            lines.append("- %s: %s" % (lbl, val))
    answered, unanswered = partition_plan_questions(norm)
    if answered:
        lines.append(
            "- 사용자가 직접 답한 것 (사용자의 기록과 같은 무게의 사실로 쓰되, 답에 없는 것은 보태지 않는다):"
        )
        for item in answered:
            if item.get("question"):
                lines.append("  · 물음: %s" % item["question"])
            lines.append("    답: %s" % item["answer"])
    if unanswered:
        lines.append(
            "- 아직 답하지 않은 물음 (이 물음에는 아직 답이 없다. 지어내 채우지 말고 그 부분은 쓰지 않는다):"
        )
        for q in unanswered:
            lines.append("  · %s" % q)
    lines.append("</먼저 짠 글의 계획>")
    return "\n".join(lines)


def build_plan_prompt(
    target: dict,
    output: dict,
    linked_sources: list,
    credentials: list,
    selected_company_points: list,
    history_tail: list,
    user_message: str,
    decision_type_id: str = "",
    form_path=None,
    current_plan: dict = None,
) -> str:
    """쓰기 전 계획(v3-cover-plan)을 짜기 위한 전용 프롬프트를 조립한다."""
    qtypes = v3_ai.detect_question_types(output.get("title") or "")
    strategy_brief, _ = v3_ai._build_cover_company_brief(
        target, linked_sources, list(selected_company_points or []), qtypes
    )
    spec = get_plan_spec(form_path)
    avoid = get_avoid_list(form_path)
    dec_block = (
        format_decision_type_prompt(
            decision_type_id,
            qtype_hint=qtypes[0] if qtypes else "",
            include_avoid=True,
            form_path=form_path,
        )
        if (decision_type_id or "").strip()
        else ""
    )

    field_lines = []
    for f in spec["fields"]:
        field_lines.append(
            "- %s(%s): %s / 까닭: %s / 찾을 곳: %s"
            % (f.get("label", ""), f.get("key", ""), f.get("ask", ""), f.get("why", ""), f.get("from", ""))
        )

    avoid_block = ""
    if (not dec_block) and avoid:
        avoid_block = (
            "<피할 것>\n"
            + "\n".join("- %s (%s)" % (a["what"], a.get("seen") or "") for a in avoid)
            + "\n</피할 것>"
        )

    schema_hint = """
지금은 완성된 자소서 본문을 쓰지 말고, 쓰기 전 계획만 짜서 아래 JSON 블록(`v3-cover-plan`) 1개로 제안하라:
```v3-cover-plan
{
  "claim": "한 줄 주장 (기록에 없으면 빈 문자열로 두고 ask_me 에 묻기)",
  "scene": "근거로 쓸 경험의 한 장면 (고른 소스에 있는 내가 맡은 일 · 한 일 · 본 것만)",
  "scene_source_id": "위 장면이 들어 있는 고른 소스의 id (src_... 형태, 없으면 빈 문자열)",
  "scene_source_title": "위 장면이 들어 있는 고른 소스의 한글 제목 (없으면 빈 문자열)",
  "link": "이 회사의 구체적인 일 하나와 잇는 점 (고른 기업 포인트와 공고 안에서만)",
  "leave_out": "이 문항에서는 쓰지 않고 뺄 것",
  "ask_me": "기록에 없어서 사용자가 직접 정해야 할 물음 (없으면 빈 문자열)"
}
```
절대 규칙:
1. 주장과 장면은 반드시 `<이번 문항에 인용하도록 선택한 소스>`에 있는 것에서만 찾는다. 고르지 않은 경험이나 없는 사실·숫자를 절대 지어내지 않는다.
2. 확인 필요인 숫자는 계획에도 쓰지 않는다.
3. 기록에 없어서 정할 수 없는 것은 추측해 채우지 말고 해당 칸을 비우거나 `ask_me`(나에게 물어볼 것)에 짧은 물음으로 적는다.
4. `scene_source_id`와 `scene_source_title`은 반드시 `<이번 문항에 인용하도록 선택한 소스>` 안의 항목으로 적는다(사용자가 읽는 설명 글에는 `src_...` ID를 쓰지 말고 한글 제목으로 말한다).
5. 답변 본문에는 계획을 요약하는 2~3줄 설명만 담백하게 적고 맨 끝에 `v3-cover-plan` 블록 1개만 출력한다.
"""

    parts = [
        v3_ai.CORE_RULES,
        "지금 역할: **자소서 쓰기 전 계획 설계 도우미**. 완성 글을 쓰기 전에 사용자의 기록과 고른 기업 포인트로 이 문항을 어떻게 풀지 다섯 칸 계획만 짠다.",
    ]
    if field_lines:
        parts.append("<계획의 다섯 칸 안내>\n" + "\n".join(field_lines) + "\n</계획의 다섯 칸 안내>")
    if dec_block:
        parts.append(dec_block)
    elif avoid_block:
        parts.append(avoid_block)
    parts.append(
        "<지원 기업 정보 브리프>\n" + json.dumps(strategy_brief, ensure_ascii=False, indent=1) + "\n</지원 기업 정보 브리프>"
    )
    parts.append(
        "<이번 문항에 녹일 기업분석 포인트>\n"
        + json.dumps(list(selected_company_points or []), ensure_ascii=False, indent=1)
        + "\n</이번 문항에 녹일 기업분석 포인트>"
    )
    parts.append(
        "<이번 문항에 인용하도록 선택한 소스 (이 목록 밖의 경험은 절대 언급 금지)>\n"
        + json.dumps(list(linked_sources or []), ensure_ascii=False, indent=1)
        + "\n</이번 문항에 인용하도록 선택한 소스 (이 목록 밖의 경험은 절대 언급 금지)>"
    )
    num_sec = v3_ai.format_source_numbers_section(linked_sources)
    if num_sec:
        parts.append(num_sec)
    if credentials:
        parts.append(
            "<이력 · 자격 소스 (사용자가 참고 허용함)>\n"
            + json.dumps(credentials[:12], ensure_ascii=False, indent=1)
            + "\n</이력 · 자격 소스 (사용자가 참고 허용함)>"
        )
    parts.append(
        "<현재 작성 중인 서류>\n"
        + json.dumps(
            {
                "id": output.get("id"),
                "title": output.get("title"),
                "limit_chars": output.get("limit_chars"),
                "count_rule": output.get("count_rule"),
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n</현재 작성 중인 서류>"
    )
    parts.append(schema_hint)
    if has_saved_plan(current_plan):
        answered, unanswered = partition_plan_questions(current_plan)
        cur_block = format_plan_prompt(current_plan, form_path=form_path)
        replan_lines = [
            "<지금 계획과 사용자의 답 (이 답을 반영해 계획을 다시 짜기)>",
            cur_block,
        ]
        if answered:
            replan_lines.append(
                "지시: 위 '사용자가 직접 답한 것'을 사용자의 기록과 같은 무게의 사실로 반영해 한 줄 주장 · 근거로 쓸 장면 · 회사 · 직무와 잇는 점 등을 다시 짜라. 답에 없는 사실과 숫자는 보태지 않는다. 이미 답을 받은 물음은 새 계획의 ask_me 에서 빼고, 여전히 기록과 답에 없어 사용자가 정해야 하는 것만 ask_me 에 남긴다."
            )
        if unanswered:
            replan_lines.append(
                "아직 답이 없는 물음은 지어내 채우지 말고 필요하면 ask_me 에 남기거나 해당 내용을 빼고 짠다."
            )
        replan_lines.append("</지금 계획과 사용자의 답 (이 답을 반영해 계획을 다시 짜기)>")
        parts.append("\n".join(replan_lines))
    if history_tail:
        parts.append("<이전 대화>\n" + json.dumps(history_tail[-8:], ensure_ascii=False, indent=1) + "\n</이전 대화>")
    parts.append("<사용자 요청>\n" + (user_message or "이 문항의 계획을 먼저 짜 줘.") + "\n</사용자 요청>")
    return "\n\n".join(parts)


_VAGUE_PLAIN_RE = re.compile(
    r"기여하겠습니다|성장하겠습니다|최선을\s*다하|열정을\s*가지|밑거름|초석이|시너지를|선도하겠습니다|도약하겠습니다|발전에\s*이바지"
)
AI_CHECKS_NOTICE = "AI가 스스로 답한 것이에요. 맞는지 직접 보세요."
SELF_CHECK_NOTICE = "면접에서 이렇게 물을 수 있어요. AI 판정이 아니라, 직접 읽어 보고 내 말로 답할 수 있는지 확인해 보세요."
SERVER_ONLY_CHECKS_NOTICE = "프로그램이 글에서 바로 센 값이에요. 맞는지 직접 읽어 보세요."


def format_checks_instruction(form_path=None) -> str:
    """초안 JSON(v3-cover-draft) 안에 '쓴 뒤의 물음' 5개에 대한 AI 스스로 답(self_checks)을 함께 내도록 지시한다."""
    checks = get_checks_spec(form_path)
    if not checks:
        return ""
    lines = [
        "<쓴 뒤의 점검 물음 (v3-cover-draft JSON 안에 self_checks 배열로 함께 답하기)>",
        'v3-cover-draft JSON 객체에 `"self_checks": [{"key": "키", "answer": "그렇다 또는 아니다", "where": "글의 어느 문장·대목인지 한 줄"}]` 를 함께 넣어라:',
    ]
    for c in checks:
        lines.append('- key="%s" | 물음: %s | 볼 곳: %s' % (c["key"], c.get("ask", ""), c.get("look", "")))
    lines.append("</쓴 뒤의 점검 물음>")
    return "\n".join(lines)


def _normalize_ai_answer(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if s in ("그렇다", "예", "네", "맞다", "O", "o", "yes", "Yes", "true", "True"):
        return "그렇다"
    if s in ("아니다", "아니오", "아니요", "X", "x", "no", "No", "false", "False"):
        return "아니다"
    if "아니다" in s or "아니오" in s or "없" in s[:6]:
        return "아니다"
    if "그렇다" in s or "있" in s[:6]:
        return "그렇다"
    return s[:20]


def evaluate_draft_checks(
    text: str,
    ai_self_checks=None,
    target: dict = None,
    selected_points: list = None,
    form_path=None,
):
    """쓴 뒤의 물음 5개에 대해 AI 스스로 답과 서버가 글만 보고 센 객관 수치를 합쳐 돌려준다."""
    checks = get_checks_spec(form_path)
    if not checks or not (text or "").strip():
        return None

    ai_map = {}
    if isinstance(ai_self_checks, list):
        for entry in ai_self_checks:
            if not isinstance(entry, dict):
                continue
            k = str(entry.get("key") or "").strip()
            if not k:
                continue
            ai_map[k] = {
                "answer": _normalize_ai_answer(entry.get("answer") or ""),
                "where": str(entry.get("where") or "").strip()[:180],
            }
    elif isinstance(ai_self_checks, dict):
        for k, v in ai_self_checks.items():
            if isinstance(v, dict):
                ai_map[str(k)] = {
                    "answer": _normalize_ai_answer(v.get("answer") or ""),
                    "where": str(v.get("where") or "").strip()[:180],
                }
            elif isinstance(v, str):
                ai_map[str(k)] = {"answer": _normalize_ai_answer(v), "where": ""}

    parsed = v3_rlhf.split_paragraphs_and_sentences(text)
    sents = [s["text"].strip() for s in parsed["sentences"] if (s.get("text") or "").strip()]
    sent_cnt = len(sents)

    # 1) scene: 구체 행동·경험 단어가 든 문장 수 + 글 속 숫자 개수
    scene_sents = sum(1 for s in sents if v3_rlhf._SIM_EXPERIENCE_RE.search(s))
    num_tokens = list(dict.fromkeys(n.shown for n in exp_gauge.find_numbers(text)))

    # 2) link & only_here: 회사 이름 · 직무 낱말 · 고른 기업 포인트 낱말이 든 문장 수
    comp_name = ((target or {}).get("company") or "").strip()
    role_name = ((target or {}).get("role") or "").strip()
    role_toks = [t for t in re.findall(r"[가-힣]{2,}|[A-Za-z0-9]{2,}", role_name) if len(t) >= 2]
    pt_kws = v3_rlhf._extract_intel_keywords(target, selected_points) if selected_points is not None else v3_rlhf._extract_intel_keywords(target, None)

    comp_sents = sum(1 for s in sents if comp_name and len(comp_name) >= 2 and comp_name in s)
    pt_sents = sum(1 for s in sents if any(kw.lower() in s.lower() for kw in pt_kws)) if pt_kws else 0
    role_sents = sum(
        1 for s in sents
        if (comp_name and len(comp_name) >= 2 and comp_name in s)
        or any(rt.lower() in s.lower() for rt in role_toks)
        or any(kw.lower() in s.lower() for kw in pt_kws)
    )

    # 3) plain: 막연한 다짐·상투 표현 개수
    vague_hits = list(dict.fromkeys(m.group(0) for m in _VAGUE_PLAIN_RE.finditer(text)))

    server_notes = {
        "scene": "경험·행동 표현이 든 문장 %d개(전체 %d문장) · 숫자 %d개" % (scene_sents, sent_cnt, len(num_tokens)),
        "link": "회사·직무·고른 기업 포인트와 닿는 문장 %d개(전체 %d문장)" % (role_sents, sent_cnt),
        "only_here": (
            "회사 이름 %d문장 · 고른 기업 포인트 낱말이 든 문장 %d개" % (comp_sents, pt_sents)
            if selected_points
            else "회사 이름 %d문장 (고른 기업 포인트 없음)" % comp_sents
        ),
        "plain": (
            "막연한 다짐·상투 표현 %d곳(%s)" % (len(vague_hits), ", ".join(vague_hits[:3]))
            if vague_hits
            else "막연한 다짐·상투 표현 0곳"
        ),
        "explain": "전체 %d문장이에요. 문장마다 면접에서 내 말로 풀 수 있는지 직접 읽어 보세요." % sent_cnt,
    }

    items = []
    has_ai = False
    for c in checks:
        k = c["key"]
        ai_info = ai_map.get(k) or {"answer": "", "where": ""}
        if ai_info["answer"] or ai_info["where"]:
            has_ai = True
        items.append({
            "key": k,
            "ask": str(c.get("ask") or ""),
            "look": str(c.get("look") or ""),
            "why": str(c.get("why") or ""),
            "basis": str(c.get("basis") or ""),
            "ai_answer": ai_info["answer"],
            "ai_where": ai_info["where"],
            "server_note": server_notes.get(k, ""),
        })

    return {
        "ai_notice": AI_CHECKS_NOTICE if has_ai else SERVER_ONLY_CHECKS_NOTICE,
        "self_check_notice": SELF_CHECK_NOTICE if has_ai else SERVER_ONLY_CHECKS_NOTICE,
        "has_ai_answers": has_ai,
        "items": items,
    }


COMPARE_METHOD_LABELS = {
    "decision_plan": "결정·계획 방식",
    "baseline": "지금 방식",
}


def _should_swap_compare_slots() -> bool:
    """두 방식 견주기에서 자리를 무작위로 섞을지 정한다(시험에서 mock 가능)."""
    return bool(secrets.randbelow(2))


def strip_compare_secrets(data: dict) -> dict:
    """받기 전 클라이언트에 내려갈 v3-cover-compare 데이터에서 방식 매핑 정보를 완전히 제거한다."""
    if not isinstance(data, dict):
        return {}
    clean = {k: v for k, v in data.items() if k != "_method_map"}
    slots = clean.get("slots")
    if isinstance(slots, dict):
        clean_slots = {}
        for sk in ("a", "b"):
            sv = slots.get(sk)
            if isinstance(sv, dict):
                clean_slots[sk] = {
                    k: v for k, v in sv.items()
                    if k not in ("method", "method_label", "_method")
                }
        clean["slots"] = clean_slots
    return clean


def strip_pending_compare_from_chat(chat: dict) -> dict:
    """대화 객체 안의 아직 pending 인 v3-cover-compare 패치에서 _method_map 을 가린다."""
    if not isinstance(chat, dict):
        return chat
    out = dict(chat)
    msgs = []
    for m in chat.get("messages") or []:
        if not isinstance(m, dict):
            msgs.append(m)
            continue
        m_copy = dict(m)
        patches = m.get("patches")
        if isinstance(patches, list):
            new_p = []
            for p in patches:
                if (
                    isinstance(p, dict)
                    and p.get("kind") == "v3-cover-compare"
                    and p.get("proposal_status") == "pending"
                    and isinstance(p.get("data"), dict)
                ):
                    p_copy = dict(p)
                    p_copy["data"] = strip_compare_secrets(p["data"])
                    new_p.append(p_copy)
                else:
                    new_p.append(p)
            m_copy["patches"] = new_p
        msgs.append(m_copy)
    out["messages"] = msgs
    return out


def get_compare_stats(db) -> dict:
    """기존 draft_rlhf 표에서 두 방식 견주기 선택 기록을 집계한다."""
    dp_label = COMPARE_METHOD_LABELS["decision_plan"]
    base_label = COMPARE_METHOD_LABELS["baseline"]
    dp_cnt = 0
    base_cnt = 0
    if db is not None:
        with db._connect() as conn:
            rows = conn.execute(
                "SELECT chosen_style FROM draft_rlhf WHERE kind = 'ab_choice' AND chosen_style IN (?, ?)",
                (dp_label, base_label),
            ).fetchall()
        for r in rows:
            st = r["chosen_style"]
            if st == dp_label:
                dp_cnt += 1
            elif st == base_label:
                base_cnt += 1
    total = dp_cnt + base_cnt
    summary = (
        "지금까지 견주기 %d번 가운데 %s %d번 · %s %d번을 고르셨어요."
        % (total, dp_label, dp_cnt, base_label, base_cnt)
        if total > 0
        else ""
    )
    return {
        "total": total,
        "decision_plan": dp_cnt,
        "baseline": base_cnt,
        "summary": summary,
    }
