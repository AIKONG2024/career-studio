"""참고 글과 전개가 크게 어긋난 새 초안에 한해 같은 승인 자료로 한 번만 더 쓴다."""
import re
import types

import ai
import ai_cards
import ai_reply_guard
import charcount
import dialogue
import fact_guard
import posting_ban
import proposals
import prose_polish
import reference_check
import reference_guard
import reference_marks
import reference_proof
import reference_style
from ai_run import boundary, call, retry_guard


def _draft(raw, titles):
    _, patches = ai_cards.parse_v3_patches(raw)
    if len(patches) != 1 or patches[0]["kind"] != "v3-cover-draft":
        return "", None
    data = patches[0].get("data")
    body = data.get("text") if isinstance(data, dict) else None
    if not isinstance(body, str):
        return "", None
    return ai_cards.sanitize_source_ids_in_text(body, titles).strip(), data.get("paragraph_links")


_USER_MARKS = re.compile(
    r"(?:기호|부호|대시|대쉬|하이픈|줄표|붙임표|글머리|따옴표|인용부호|첫머리|^[-–—])"
    r".{0,28}(?:빼|빼고|뺀|없이|생략|지[우워]|제외|삭제|없애|바[꿔꾸]|말[아고]|마세|쓰지|넣지|떼|다르게|바꿀)"
)
_USER_ENDING = re.compile(
    r"본말|준말|줄임말|줄인\s*말|풀어\s*쓰|축약|(?:습니다|했습니다|하였습니다|되었어요|됐어요|했다|하였다|됐다|되었다)"
    r"[’'”」\"]?(?:로|으로|체|처럼|라고|는\s*쓰지)|(?:끝말|종결|어미|말끝).{0,24}(?:유지|바[꿔꾸]|줄이|그대로|통일)"
)


def restore_marks(job, ctx, text):
    """검사하는 글과 제안 카드에 담는 글에 똑같이 적용한다. 기존 본문과 사용자가 고른 범위는 그대로 둔다."""
    slots = getattr(ctx, "reference_slots", None)
    if (not slots or not getattr(ctx, "fresh", False) or getattr(ctx, "picked", None)
            or _USER_MARKS.search(getattr(ctx, "message", "") or "")):
        return text
    if not getattr(job, "inputs", None):
        return text
    # 글자 수가 한계에 걸리거나 겹침이 생기면 기호만 복원할 수 있는지 본다.
    prescribed = _USER_ENDING.search(getattr(ctx, "message", "") or "")
    for spelling in ((False,) if prescribed else (True, False)):
        proposed = reference_marks.restore(text, slots, spelling=spelling)
        if proposed == text:
            return text
        if ctx.limit and charcount.count(proposed, ctx.count_rule) > ctx.limit >= charcount.count(text, ctx.count_rule):
            continue
        if not call.repeated_reference(job.inputs[0].items, proposed):
            return proposed
    return text


def _check(ctx, text):
    check = reference_check.compare(ctx.reference_slots, text, company=ctx.target.get("company"), sources=ctx.linked,
                                    links=getattr(ctx, "reference_links", None),
                                    question=(getattr(ctx, "prompt_output", None) or {}).get("title") or "")
    if check:
        markers = reference_check.body_marks(text)
        if any(m and m == s for m, s in zip(markers, reference_check.body_marks(getattr(ctx, "saved", "")))):
            check["unchanged"] = "저장한 글"
        elif any(m and m == p for m, p in zip(markers, getattr(ctx, "pending_body_marks", ()))):
            check["unchanged"] = "직전 AI 초안"
        # 직전 초안과 같고 길이만 넘겼으면 이 뒤의 분량 교정에서 확인한다.
        # 실제 문단이나 말투가 달라졌다면 초과 여부와 관계없이 재작성을 우선한다.
        if check.get("unchanged") and (not ctx.limit or charcount.count(text, ctx.count_rule) <= ctx.limit):
            check["retry"] = True
    return check


def mark(ctx, text):
    """오직 최종 본문에서 다시 잰 값만 화면에 보인다. 수치 점수나 원문은 저장하지 않는다."""
    if not getattr(ctx, "reference_slots", None):
        return None
    result = _check(ctx, text)
    if not result:
        return None
    if result.get("unchanged"):
        result["issues"].insert(0, f"소제목과 문장 부호를 제외하면 {result['unchanged']}과 본문이 같아요.")
    content = (getattr(ctx, "output", {}) or {}).get("content") or {}
    return {k: result[k] for k in ("planned", "actual", "issues", "lines")} | {
        "paragraph_ends": reference_style.reading_ends(text),
        "reference_version": (content.get("reference_pick") or "").partition("@")[2],
        "opening": content.get("reference_opening") or "",
        "revised": bool(getattr(ctx, "structure_revised", False)),
    }


def _safe_improvement(ctx, before, after, first, second):
    if not second or second.get("unchanged") or second["evidence_hits"] < first["evidence_hits"]:
        return False
    # 모양이 개선되어도 원래 맞던 문단의 주장을 다른 근거로 바꾸지 않는다.
    if reference_check.lost_purpose(first, second) or reference_check.lost_tone(first, second):
        return False
    # 소제목을 맞춘 대가로 문단의 역할이 틀리거나 논거를 되찾으며 끝말이 약해진 답은 쓰지 않는다.
    if second["logic_cost"] > first["logic_cost"]:
        return False
    if second["cost"] > first["cost"] or (second["cost"] == first["cost"] and not first.get("unchanged")):
        return False
    if (reference_check.same_body(before, after) and second["heading_cost"] >= first["heading_cost"]
            and second["tone_cost"] >= first["tone_cost"]):
        return False
    if first.get("unchanged") and len(second["issues"]) > len(first["issues"]):
        return False
    # 전체 일치 수가 같아도 다른 카드의 일반적인 말로 내 행동·판단·결과를 대신하면 안 된다.
    if any(key in ("decision", "action", "result_qual", "result_metric")
           for _, key in set(first["evidence_fields"]) - set(second["evidence_fields"])):
        return False
    if abs(second["planned"] - second["actual"]) > abs(first["planned"] - first["actual"]):
        return False
    if ctx.limit and charcount.count(after, ctx.count_rule) > ctx.limit:
        return False
    if ctx.privacy and ctx.privacy.refresh().find(after, related=True):
        return False
    banned = posting_ban.banned(ctx.target.get("posting_text"))
    if banned:
        old = posting_ban.shown(before, banned)
        if any(set(words) - set(old.get(key, ())) for key, words in posting_ban.shown(after, banned).items()):
            return False
    # 참고 글·이전 본문은 사실 근거에서 제외한다. 이미 지켰던 역할 경계와 확인 수치도 보호한다.
    sources = ctx.linked + ctx.credentials
    own = "\n".join(str(v) for source in sources for v in (source.get("blocks") or {}).values())
    context = [ctx.company_brief, ctx.points, ctx.plan_block, ctx.message,
               *(row.get("text") or "" for row in ctx.history if row.get("role") == "user")]
    if fact_guard.broken_facts(before, after, sources, context):
        return False
    confirmed = {k for s in sources for row in s.get("numbers") or []
                 if row.get("checked") == "확인됨" and row.get("public") in (None, "", "그대로 써도 됨")
                 for k in fact_guard.numbers(row.get("value") or "")[0]}
    if (confirmed & fact_guard.numbers(before)[0].keys()) - fact_guard.numbers(after)[0].keys():
        return False
    return not prose_polish.changed_in_rewrite(before, after, "\n".join((own, *context[2:])))


def structure_only(prompt, flow):
    """승인된 한 편을 덜고 작성 지시도 남아 있는 설계도만 가리키게 한다."""
    if not flow or prompt.count(flow) != 1 or "\n<참고 답변 원문>\n" not in flow:
        return ""
    structure, sep, _ = flow.partition("\n바로 아래 한 편은")
    if not sep or "<참고 답변 원문>" in structure:
        return ""
    without_sample = prompt.replace(flow, structure + "\n</참고 글의 흐름>", 1)
    return without_sample.replace("<참고 글의 흐름>과 <참고 답변 원문>", "<참고 글의 흐름>과 문장별 표현")


def _retry(job, previous_model, prompt, reason):
    """같은 작업의 승인·취소·원문 겹침 검사를 공유하고 새 대화를 한 번만 호출한다."""
    if len(prompt) > dialogue.PROMPT_CHARS or ai.input_budget(job.agent_id, prompt).get("transport_notice"):
        return None
    boundary.ensure_active(job)
    if retry_guard.block_message(job):
        return None
    boundary.ensure_active(job)
    job.emit("status", {"stage": "checking", "message": reason})
    raw, model = "", ""
    try:
        for event in ai.stream_cli(job.agent_id, prompt, job.workdir, job.run_id, None,
                                   **job.cli_kwargs(job.stream_timeout, job.stream_effort)):
            if event["type"] == "error":
                if event.get("cancelled"):
                    raise boundary.Stopped("응답을 중단했어요.")
                return None
            if event["type"] == "model":
                model = event.get("model") or model
            if event["type"] == "done":
                if event.get("incomplete") or event.get("returncode"):
                    return None
                raw = event.get("text") or ""
                model = event.get("model") or model
    except (OSError, TimeoutError):
        return None
    boundary.ensure_active(job)
    if not isinstance(raw, str) or not raw or call.repeated_reference(job.inputs[0].items, raw):
        return None
    return types.SimpleNamespace(done_text=raw, final_sid=None, used_model=model or previous_model)


def _single_reference_sample(job, ctx):
    return (getattr(ctx, "reference_slots", None) and ctx.fresh and not ctx.picked and not ctx.plan_mode
            and not ctx.ab_mode and not job.answer_only and getattr(job.inputs[0].items, "reference_answer", ""))


def replace_copy(job, rejected, used_model):
    """겹친 초안은 폐기하고, 원문·이전 답변·세션 없이 같은 승인 자료로 한 번만 다시 쓴다."""
    ctx = getattr(job, "cover_ctx", None)
    sample = _single_reference_sample(job, ctx)
    if not sample:
        return None
    request = job.inputs[0]
    base = structure_only(request.text, ctx.reference_flow)
    if not base:
        return None
    try:
        # 검사 한도 오류, 문항·설명만 겹친 때, 내 기존 원고에 이미 같은 대목이 있는 때에는
        # 원래의 차단을 유지한다. 구조 이외의 자료에도 원문이 남아 있으면 다시 부르지 않는다.
        if (not reference_guard.copied(sample, rejected) or reference_guard.copied(sample, base)
                or reference_guard.copied(sample, ctx.saved or "")):
            return None
        body, _ = _draft(rejected, job.source_titles)
        if not body or not reference_guard.copied(sample, body):
            return None
    except reference_guard.ReferenceGuardError:
        return None
    prompt = base + ("\n\n[내 자료로 새로 쓰기]\n참고 답변 원문은 다시 보내지 않는다. 문장별 표현에 남은 짧은 "
                     "연결·서술어와 글머리, 개념을 감싼 기호만 살린다. 각 문장의 주체·일·판단·결과와 따옴표 안은 "
                     "이번 회사와 내 기록에서만 골라 새로 쓴다. 위의 실제 문항에 답하되 문항 자체를 되풀이하지 않는다.")
    reply = _retry(job, used_model, prompt, "참고 글과 겹친 초안을 버리고 원문 없이 한 번 더 쓰고 있어요.")
    if not reply:
        return None
    text, _ = _draft(reply.done_text, job.source_titles)
    if not text or call.repeated_reference(request.items, text) or reference_check.same_body(ctx.saved, text):
        return None
    ctx.structure_revised = True
    return reply


def _finish_with_known_facts(job, reply, ctx):
    """이미 답했는데 또 확인만 요구하면 원문과 새 질문 없이 한 차례만 바로잡는다."""
    clean, patches = ai_cards.parse_v3_patches(reply.done_text)
    if patches or not ai_reply_guard.asks_for_clarification(clean):
        return None
    request = job.inputs[0]
    base = (structure_only(request.text, ctx.reference_flow)
            if getattr(request.items, "reference_answer", "") else request.text)
    if not base:
        return None
    prompt = base + ("\n\n[이미 마친 확인]\n추가 질문 없이 위에서 정한 형식의 " +
                     ("구성 하나를 낸다. ask_me는 빈 문자열이다." if ctx.plan_mode else "초안 한 편을 낸다.") +
                     " 모르는 사실은 쓰지 않는다. 정보가 부족하면 확인된 행동과 기록의 범위까지만 쓴다.")
    retry = _retry(job, reply.used_model, prompt, "더 묻지 않고 확인한 내용으로 이어 쓰고 있어요.")
    if retry:
        _, cards = ai_cards.parse_v3_patches(retry.done_text)
        kind = "v3-cover-plan" if ctx.plan_mode else "v3-cover-draft"
        if len(cards) == 1 and cards[0]["kind"] == kind:
            return retry
    return None


def improve(job, reply):
    ctx = getattr(job, "cover_ctx", None)
    if (getattr(ctx, "finished_questions", False) and (ctx.fresh or ctx.plan_mode)
            and not (ctx.picked or ctx.ab_mode or job.answer_only)):
        retry = _finish_with_known_facts(job, reply, ctx)
        if retry:
            reply = retry
    if not _single_reference_sample(job, ctx):
        return reply
    before, plan = _draft(reply.done_text, job.source_titles)
    if not before:
        return reply
    # 자료 선택을 바꾸면 대화의 문맥이 끊겨도 직전 제안의 반복을 잡는다.
    # 전송문 조립이 끝난 뒤에 현재 문항만 읽고, 원문은 문맥이나 재시도에 넣지 않는다.
    latest = proposals.pending_cover_draft(job.db.get_chat(job.scope_key), ctx.output)
    if latest:
        ctx.pending_body_marks = reference_check.body_marks((latest[1].get("data") or {}).get("text"))
    ctx.reference_links = reference_proof.read(ctx, plan)
    if getattr(ctx, "structure_revised", False):
        return reply
    before = restore_marks(job, ctx, before)
    first = _check(ctx, before)
    if not first or not first["retry"]:
        return reply
    # 초안이나 원문을 되싣지 않고, 전개가 달라진 위치만 안내한다.
    base = structure_only(job.inputs[0].text, ctx.reference_flow)
    if not base:
        return reply
    prompt = base + reference_check.feedback(first, ctx.reference_slots)
    if len(prompt) > dialogue.PROMPT_CHARS or ai.input_budget(job.agent_id, prompt).get("transport_notice"):
        prompt = base + reference_check.feedback(first)
    reason = (f"{first['unchanged']}과 본문이 같아 고른 구성에 맞춰 한 번 더 쓰고 있어요." if first.get("unchanged")
              else "고른 글과 달라진 문단을 확인해 한 번 더 쓰고 있어요.")
    retry = _retry(job, reply.used_model, prompt, reason)
    if not retry:
        return reply
    after, after_plan = _draft(retry.done_text, job.source_titles)
    if not after or call.repeated_reference(job.inputs[0].items, after):
        return reply
    after = restore_marks(job, ctx, after)
    # 새 제안이 밝힌 근거를 자기 글과 대조한다. 근거를 생략해도 첫 제안에서 확인한 위치는 잃지 않는다.
    previous = ctx.reference_links
    ctx.reference_links = {**previous, **reference_proof.read(ctx, after_plan)}
    if not _safe_improvement(ctx, before, after, first, _check(ctx, after)):
        ctx.reference_links = previous
        return reply
    ctx.structure_revised = True
    return retry
