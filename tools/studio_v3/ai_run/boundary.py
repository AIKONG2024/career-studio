"""미리 보기와 실제 실행에서 같은 요청을 확인하고, 재호출 직전에도 작업 승인을 확인한다."""
import json

import ai as v3_ai
import bg_runs
import dialogue
import request_model
from http_base import ApiError

_FLAGS = ("reader_review", "plan_mode", "compare_mode", "ab_mode", "split_mode", "consult", "include_credentials", "write_new", "subtitle", "fast_track")
_TEXT = ("source_id", "target_id", "output_id", "scope_key", "message", "model", "agent", "mode",
         "decision_type_id", "style_type_id", "request_key", "output_version", "target_version")
_LISTS = ("cited_source_ids", "selected_point_ids", "exclude_items", "rewrite_sentences")


def validate(body, *, sending=False):
    def invalid():
        raise ApiError(400, "bad_request", "보낼 글과 선택한 자료의 형식을 확인해 주세요.")

    if not isinstance(body, dict):
        invalid()
    for key in _TEXT:
        if body.get(key) is not None and not isinstance(body[key], str):
            invalid()
    body.update(request_model.request_options(body))
    for key in _FLAGS:
        if body.get(key) is not None and type(body[key]) is not bool:
            invalid()
    for key in _LISTS:
        if body.get(key) is not None and (
                not isinstance(body[key], list) or
                any(not isinstance(s, str) or not s.strip() for s in body[key])):
            invalid()
    if body.get("cover_plan") is not None and not isinstance(body["cover_plan"], dict):
        invalid()
    at = body.get("rewrite_at")
    if at is not None and (not isinstance(at, list) or len(at) != len(body.get("rewrite_sentences") or [])
                           or any(n is not None and (type(n) is not int or n < 0) for n in at)):
        invalid()
    mode = body.get("mode") or "source_chat"
    variants = sum(bool(body.get(key)) for key in ("reader_review", "plan_mode", "ab_mode", "compare_mode", "rewrite_sentences"))
    if (variants > 1 or (variants and mode != "write") or (body.get("reader_review") and body.get("write_new"))
            or (body.get("consult") and mode != "target_intel")
            or (body.get("split_mode") and mode != "source_chat")):
        raise ApiError(400, "bad_mode", "한 번에 한 작업만 선택해 주세요.")
    raw = body.get("message") or ""
    if sending and not raw.strip():
        raise ApiError(400, "empty", "메시지를 입력해 주세요.")
    if len(raw) > dialogue.REQUEST_CHARS:
        raise ApiError(413, "message_too_long",
                       f"한 번에 {dialogue.REQUEST_CHARS:,}자까지 보낼 수 있어요. 입력한 {len(raw):,}자를 나눠서 보내 주세요.",
                       extra={"limit": dialogue.REQUEST_CHARS, "chars": len(raw)})
    # JSON의 짝 없는 대리 문자·비유한 수는 UTF-8 저장이나 브라우저의 JSON 해석을 망가뜨린다.
    try:
        json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError, OverflowError, TypeError):
        invalid()
    if "\x00" in raw:
        raise ApiError(400, "bad_message", "붙여 넣은 글에 읽을 수 없는 문자가 있어요. 텍스트로 다시 붙여 넣어 주세요.")


def validate_kind(body, kind):
    if kind != "cover" and any(body.get(k) for k in ("plan_mode", "ab_mode", "compare_mode", "rewrite_sentences")):
        raise ApiError(400, "bad_mode", "자기소개서 문항에서만 쓸 수 있는 요청이에요.")


def validate_size(inputs, agent_id=None):
    budget = v3_ai.input_budget(agent_id, *(i.text for i in inputs))
    if budget.get("transport_notice"):
        raise ApiError(413, "materials_too_large", budget["transport_notice"], extra=budget)
    size = max(len(i.text) for i in inputs)
    if size > dialogue.PROMPT_CHARS:
        raise ApiError(413, "materials_too_long",
                       f"대화와 자료를 합쳐 {size:,}자예요. ‘보낼 자료’에서 일부를 빼서 {dialogue.PROMPT_CHARS:,}자 이내로 맞춰 주세요.",
                       extra={"limit": dialogue.PROMPT_CHARS, "chars": size})


class Stopped(Exception):
    """중단 또는 승인 취소. 이후 시도, 추가 교열, 기록 저장을 멈춘다."""


def ensure_active(job):
    if v3_ai.RUNS.is_cancelled(job.run_id):
        raise Stopped("응답을 중단했어요.")
    approval = getattr(job, "approval", None)
    if approval and not job.req.server.approvals.is_approved(*approval):
        raise Stopped("이 작업의 AI 전송 승인이 취소되어 중단했어요.")


def append_chat(job, *args, **kwargs):
    def write():
        ensure_active(job)
        return job.db.append_chat(*args, **kwargs)
    try:
        return job.bg_runs.save_if_current(job.run_id, write)
    except bg_runs.ChatChangedError:
        raise Stopped("이미 중단한 답은 대화에 남기지 않았어요.")


def document_snapshot(body, target, output):
    """요청이 저장된 자료를 좁힐 수는 있지만, 옛 탭의 선택을 다시 불러올 수는 없다."""
    def changed(label):
        raise ApiError(409, "stale_materials",
                       f"{label}이 저장된 내용과 달라요. 입력한 글은 그대로 두고 전송을 멈췄어요. "
                       "최신 지원서를 다시 열어 보낼 자료를 확인해 주세요.")

    if body.get("target_version") is not None and body["target_version"] != target.get("updated_at"):
        changed("지원 구분이나 연결한 경험")
    if body.get("output_version") is not None and body["output_version"] != output.get("updated_at"):
        changed("서류 내용이나 설정")
    if output["kind"] != "cover" or body.get("reader_review"):
        return
    content = output.get("content") or {}
    for field in ("cited_source_ids", "selected_point_ids"):
        selected = content.get(field)
        stored = {v for v in selected if isinstance(v, str)} if isinstance(selected, list) else set()
        if set(body.get(field) or ()) - stored:
            changed("이 문항에서 고른 경험이나 공고 요건")
    if body.get("include_credentials") and not content.get("include_credentials"):
        changed("이력·자격 사용 설정")
    if body.get("cover_plan") and "cover_plan" not in (body.get("exclude_items") or []):
        import focus_version
        if not focus_version.matches_plan(content, body):
            changed("이 문항의 계획")
