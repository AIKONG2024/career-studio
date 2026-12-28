"""SSE 로 내보내기. 작업 스레드는 emit 으로 사건을 싣고, 요청 스레드는 pump 로 흘려 보낸다."""
import json
import queue

import ai as v3_ai


def _sse_chunk(event: str, data: dict) -> bytes:
    return ("event: %s\ndata: %s\n\n" % (event, json.dumps(data, ensure_ascii=False))).encode("utf-8")


def send_headers(req) -> None:
    req.send_response(200)
    req.send_header("Content-Type", "text/event-stream; charset=utf-8")
    req.send_header("Cache-Control", "no-cache")
    req.send_header("X-Content-Type-Options", "nosniff")
    req.send_header("Referrer-Policy", "no-referrer")
    req.send_header("Cross-Origin-Resource-Policy", "same-origin")
    req.send_header("Connection", "close")
    req.end_headers()
    req.close_connection = True


def emitter(bg_runs, run_id: str, run_log):
    """사건을 실행 장부에 싣고, done · error 면 실행을 끝난 것으로 적는 함수를 돌려준다."""
    def emit(event: str, payload: dict):
        run_log.see(event, payload)
        bg_runs.publish(run_id, event, payload)
        if event == "done":
            _ps = payload.get("patches") or []
            _inc = bool(payload.get("incomplete"))
            _has_prop = any(isinstance(p, dict) and bool(p.get("proposal_id")) for p in _ps)
            bg_runs.complete(
                run_id,
                status="error" if _inc else "done",
                has_proposals=_has_prop,
                error_message="AI가 답을 끝내지 못했어요." if _inc else "",
            )
        elif event == "error":
            _is_cancel = bool(payload.get("cancelled")) or v3_ai.RUNS.is_cancelled(run_id)
            bg_runs.complete(
                run_id,
                status="cancelled" if _is_cancel else "error",
                has_proposals=False,
                error_message="" if _is_cancel else str(payload.get("message") or ""),
            )

    return emit


def pump(req, job) -> None:
    """meta 를 먼저 보내고, 작업이 끝날 때까지 사건을 흘려 보낸다."""
    run_id, agent_id, scope_key, handle, sub_q = job.run_id, job.agent_id, job.scope_key, job.handle, job.sub_q
    try:
        meta = {"run_id": run_id, "agent": agent_id, "scope_key": scope_key}
        if job.before is not None:
            meta["last_seconds"] = job.before
        req.wfile.write(_sse_chunk("meta", meta))
        req.wfile.flush()
        while True:
            try:
                item = sub_q.get(timeout=15)
            except queue.Empty:
                # 모델이 생각하는 동안에도 떠난 창의 구독은 정리한다.
                req.wfile.write(b": keepalive\n\n")
                req.wfile.flush()
                continue
            if item is None:
                break
            ev_name, ev_payload = item
            req.wfile.write(_sse_chunk(ev_name, ev_payload))
            req.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        # 화면 이동 등으로 연결이 끊겨도 서버의 AI 실행은 취소하지 않고 뒤에서 끝까지 마친다.
        pass
    finally:
        handle.unsubscribe(sub_q)
