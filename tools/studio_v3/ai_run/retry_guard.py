"""AI 호출 직전의 전송문과 승인을 현재 상태에 대조한다."""
import outbound
from ai_run import prompt
from http_base import ApiError


_MATERIALS_CHANGED = "보낼 자료가 달라졌어요. ‘보낼 자료’를 다시 확인한 뒤 보내 주세요."
_APPROVAL_CHANGED = "AI 전송 승인 범위가 달라졌어요. 보낼 곳과 승인 범위를 다시 확인해 주세요."


def _current_input(job, input_index):
    history = outbound.request_history(job.db.get_chat(job.scope_key))
    return prompt.prepare_inputs(job.req, job.mode, job.body, history)[input_index]


def _sent_selection(items):
    # 실제로 보내는 항목을 비교한다. 제외되거나 공개 범위 때문에 빠진 항목은 모두 전송 범위 밖이다.
    sent = tuple(item["id"] for item in items.items if not item["excluded"])
    ctx = items.cover_ctx
    # 서로 다른 글에서 같은 구조 안내를 얻더라도, 보내기로 한 참고 글의 판은 같아야 한다.
    reference = (ctx.output.get("content") or {}).get("reference_pick") if ctx and ctx.reference_flow else None
    return sent, reference, getattr(items, "reference_binding", None)


def _choice(body):
    return {"ai_choice": body["ai_choice"]} if "ai_choice" in body else {}


def first_block_message(job):
    """첫 요청의 전송문과 실제 자료 선택, 승인된 AI 전송 대상을 확인한다."""
    try:
        current = _current_input(job, 0)
    except ApiError as exc:
        return exc.message
    original = job.inputs[0]
    if current.text != original.text or _sent_selection(current.items) != _sent_selection(original.items):
        return _MATERIALS_CHANGED
    approval = getattr(job, "approval", None)
    if approval:
        # 승인 장부는 이 대조의 앞뒤에서 확인한다. 승인 창 전체를 모을 필요 없이 AI 전송 대상만 대조한다.
        try:
            destination = outbound._agent_destination(job.db, job.body.get("agent"), scope=approval[0],
                                                      **_choice(job.body))
        except (ApiError, ValueError):
            return _APPROVAL_CHANGED
        if any(destination.get(key) != job.destination.get(key)
               for key in ("agent_id", "command", "model", "effort", "installed")):
            return _APPROVAL_CHANGED
    return None


def approval_block_message(job):
    """현재 경로의 전송 승인과 실행을 열 때의 승인이 같은지 확인한다."""
    approval = getattr(job, "approval", None)
    if not approval:
        return None
    scope, scope_id, digest = approval
    try:
        receipt = job.req._require_outbound_approval(
            scope, scope_id, agent=job.body.get("agent"), message=job.user_msg, **_choice(job.body))
    except KeyError:
        return _MATERIALS_CHANGED
    except ApiError as exc:
        return _APPROVAL_CHANGED if exc.code == "need_approval" else exc.message
    if receipt["digest"] != digest:
        return _APPROVAL_CHANGED
    return None


def block_message(job, *, input_index=0):
    """재시도나 견주기에 보낼 한 편을 현재 전송문과 대조한다."""
    if blocked := approval_block_message(job):
        return blocked
    try:
        current = _current_input(job, input_index)
    except ApiError as exc:
        return exc.message
    privacy = current.items.privacy
    # 사용자 요청을 반복 전송하는 작업에는 공개 범위가 걸린 직접 입력을 함께 보내지 않는다.
    if privacy and privacy.find(job.user_msg, related=True):
        return "이번 요청에 공개 범위나 수치 확인이 필요한 값이 있어요. 해당 부분을 확인한 뒤 보내 주세요."
    prior = job.inputs[input_index]
    if current.text != prior.text or _sent_selection(current.items) != _sent_selection(prior.items):
        return _MATERIALS_CHANGED
    return None
