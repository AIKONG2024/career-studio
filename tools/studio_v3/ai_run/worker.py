"""작업 스레드: 견주기면 compare, 아니면 call → post → save. 무슨 일이 나도 실행은 닫는다."""
import ai as v3_ai
import log_util as v3_log
from ai_run import boundary, call, compare, post, reference_revision, save

# 같은 부탁에도 답까지 걸리는 시간이 도구마다 다르다. Gemini 는 글을 내기 전에 오래 생각해 Claude 의 서너 배가 걸린다(지어낸 지원자로 잰 값)
_PATIENCE = {"gemini": 2.5}


def time_limit(agent_id: str, seconds: int) -> int:
    return int(seconds * _PATIENCE.get(agent_id, 1))


def run(job, root) -> None:
    req, db, mode, body, settings, agent_id = job.req, job.db, job.mode, job.body, job.settings, job.agent_id
    scope_key, is_cover_write, run_id, bg_runs, emit = job.scope_key, job.is_cover_write, job.run_id, job.bg_runs, job.emit
    try:
        job.workdir = db.session_workdir(scope_key)

        stream_timeout = 240 if mode == "target_intel" else (210 if mode == "write" else 300 if body.get("split_mode") else 180)  # 나누기는 문서 한 편을 옮겨 적어 답이 길다
        ai_opts = getattr(job, "destination", None) or (settings.get("ai_options") or {}).get(agent_id) or {}
        stream_model = str(ai_opts.get("model") or "").strip()
        default_effort = None
        if agent_id == "claude":
            default_effort = "medium" if mode in ("target_intel", "write") else "low"
        elif agent_id == "gemini" and is_cover_write:
            default_effort = "medium"
        stream_effort = v3_ai.effort_for(ai_opts, default_effort)

        def cli_kwargs(t_sec, eff):
            kw = {"timeout": v3_ai.choice_timeout(ai_opts, time_limit(agent_id, t_sec)), "effort": eff}
            if stream_model:
                kw["model"] = stream_model
            return kw
        job.stream_timeout, job.stream_effort, job.cli_kwargs = stream_timeout, stream_effort, cli_kwargs

        # 두 방식으로 써서 견주기
        if is_cover_write and bool(body.get("compare_mode")):
            compare.run(job)
            return
        if is_cover_write and agent_id in _PATIENCE:
            emit("status", {"message": "Gemini는 글을 내기 전에 오래 생각해요. 초안 한 편에 2~4분쯤 걸려요…"})
        reply = call.run(job)
        if reply is None:
            return
        if is_cover_write:
            reply = reference_revision.improve(job, reply)
        polished = post.run(job, reply)
        if polished is None:
            return
        save.run(job, reply, *polished)
    except boundary.Stopped as exc:
        emit("error", {"message": str(exc), "cancelled": True})
    except Exception as e:
        v3_log.log_exception(getattr(req.server, "logger", None), "ai stream error", e, extra_roots=(root, db.root))
        try:
            message = ("응답을 저장하지 못했어요. 저장 공간과 폴더 권한을 확인한 뒤 다시 시도해 주세요."
                       if isinstance(e, OSError) else "AI 응답을 처리하지 못했어요. 입력을 확인하고 다시 시도해 주세요.")
            emit("error", {"message": message, "cancelled": False})
        except Exception:
            pass
    finally:
        v3_ai.RUNS.finish(run_id)
        bg_runs.ensure_closed(run_id)
