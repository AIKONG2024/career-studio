#!/usr/bin/env python3
"""커리어 스튜디오 v3 뒤에서 계속되는 AI 실행 장부.

지키는 것:
- 같은 칸(scope_key)에 두 AI 실행이 겹치지 않게 막는다(RunConflictError -> 409).
- 화면의 SSE 연결이 끊겨도 실행 스레드가 끝까지 돌아 DB 에 대화와 AI 초안 카드를 남긴다.
- 사용자가 명시적으로 '중단'을 누르거나 서버가 꺼질 때만 실행을 끊는다.
- 장부는 서버 메모리에만 둔다.
"""
from collections import deque
import queue
import threading
import time

import db as v3_db


class RunConflictError(Exception):
    """같은 칸(scope_key)에 이미 실행 중인 AI 작업이 있을 때 발생한다."""

    def __init__(self, existing: dict):
        super().__init__("이 칸에서 AI가 이미 답하는 중이에요. 끝난 뒤 다시 보내거나 위쪽에서 중단해 주세요.")
        self.existing = dict(existing or {})


class ChatChangedError(Exception):
    """자료를 모으는 동안 대화를 비웠거나 다른 답이 도착했다."""


class _RunHandle:
    def __init__(self, meta: dict):
        self.meta = dict(meta)
        self.lock = threading.Lock()
        self.subscribers = []  # list[queue.Queue]
        self.finished = False
        self.live_delivered = False

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=258)  # 차례가 밀려도 마지막 답과 종료 표시는 남긴다.
        q.lagging = False
        with self.lock:
            if self.finished:
                q.put(None)
            else:
                self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def publish(self, event: str, payload: dict) -> None:
        # 읽기가 느린 창 때문에 다른 창과 작업 스레드를 붙들거나 메모리를 무한정 쌓지 않는다.
        # 완성 답과 실패한 답의 원문은 각각 done과 error의 카드에도 있다.
        with self.lock:
            for q in self.subscribers:
                if event in ("done", "error"):
                    if not q.full():
                        q.put_nowait((event, payload))
                elif not q.lagging:
                    if q.qsize() >= q.maxsize - 3:
                        q.lagging = True
                        q.put_nowait(("status", {"message": "답이 길어 완성된 글을 한 번에 보여 드릴게요."}))
                    else:
                        q.put_nowait((event, payload))

    def close_streams(self) -> None:
        with self.lock:
            self.finished = True
            for q in self.subscribers:
                if q.full():  # 중단과 완료가 동시에 도착해도 종료 표시가 밀리지 않는다.
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                q.put_nowait(None)
            self.subscribers.clear()


class BackgroundRunRegistry:
    """실행 중인 AI 작업과 최근 끝난 작업의 알림 상태를 서버 메모리에 기록한다."""

    def __init__(self, max_recent: int = 40):
        self._lock = threading.Lock()
        self._revisions = {}
        self._busy = set()
        self._active = {}       # run_id -> _RunHandle
        self._by_scope = {}     # scope_key -> run_id
        self._recent = deque(maxlen=max_recent)  # dict snapshots (newest at right)

    def revision(self, scope_key):
        with self._lock:
            return self._revisions.get(scope_key, 0)

    def _idle(self, key):
        existing = self._active.get(self._by_scope.get(key))
        if existing or key in self._busy:
            raise RunConflictError(self._public_meta(existing.meta) if existing else {"scope_key": key})

    def reset_idle(self, key, reset):
        """대화 읽기와 예약 사이에 비웠어도 옛 대화로 전송되지 않게 한다."""
        with self._lock:
            self._idle(key)
            self._busy.add(key)
        try:
            return reset(key)
        finally:
            with self._lock:
                self._busy.remove(key)
                self._revisions[key] = self._revisions.get(key, 0) + 1

    def save_if_current(self, run_id, write):
        """이미 중단한 실행은 새 대화에 끼어들지 못한다. DB를 쓰는 동안 같은 칸의 초기화만 막는다."""
        with self._lock:
            handle = self._active.get(run_id)
            if not handle:
                raise ChatChangedError()
            key = handle.meta["scope_key"]
            self._busy.add(key)
        try:
            return write()
        finally:
            with self._lock:
                self._busy.discard(key)

    def reserve(
        self,
        run_id: str,
        scope_key: str,
        *,
        mode: str,
        agent_id: str,
        target_id: str = "",
        source_id: str = "",
        output_id: str = "",
        doc_kind: str = "",
        company: str = "",
        label: str = "",
        revision=None,
    ) -> tuple:
        """같은 scope_key 실행이 없으면 예약하고 (handle, subscriber_queue)를 돌려준다."""
        now_ts = time.time()
        meta = {
            "run_id": run_id,
            "scope_key": scope_key,
            "mode": mode,
            "agent_id": agent_id,
            "target_id": target_id or "",
            "source_id": source_id or "",
            "output_id": output_id or "",
            "doc_kind": doc_kind or "",
            "company": company or "",
            "label": label or "",
            "status": "running",
            "started_at": v3_db.now_iso(),
            "started_ts": now_ts,
            "finished_at": "",
            "error_message": "",
            "has_proposals": False,
            "unread": False,
        }
        handle = _RunHandle(meta)
        sub_q = handle.subscribe()
        with self._lock:
            self._idle(scope_key)
            if revision is not None and revision != self._revisions.get(scope_key, 0):
                raise ChatChangedError()
            self._active[run_id] = handle
            self._by_scope[scope_key] = run_id
        return handle, sub_q

    @staticmethod
    def _public_meta(m: dict) -> dict:
        out = dict(m)
        out.pop("started_ts", None)
        return out

    def publish(self, run_id: str, event: str, payload: dict) -> None:
        with self._lock:
            h = self._active.get(run_id)
        if h is not None:
            h.publish(event, payload)

    def note(self, run_id: str, **fields) -> bool:
        """도는 실행에 단계 따위를 적는다. 그만둔(장부에서 빠진) 실행이면 False."""
        with self._lock:
            h = self._active.get(run_id)
            if h is None:
                return False
            h.meta.update(fields)
            return True

    def mark_live_delivered(self, run_id: str) -> None:
        """열려 있는 SSE 화면이 최종 응답을 바로 받았을 때 unread 알림을 끄기 위해 표시한다."""
        with self._lock:
            h = self._active.get(run_id)
            if h is not None:
                h.live_delivered = True
                h.meta["unread"] = False
                return
            for rec in self._recent:
                if rec.get("run_id") == run_id:
                    rec["unread"] = False
                    return

    def complete(
        self,
        run_id: str,
        *,
        status: str,
        has_proposals: bool = False,
        error_message: str = "",
        notify_cancel: bool = False,
    ) -> bool:
        """먼저 완료한 쪽만 True. 늦은 취소와 완료가 서로 덮어쓰지 않게 한다."""
        with self._lock:
            h = self._active.pop(run_id, None)
            if h is None:
                # 이미 mark_cancelled 등으로 옮겨졌다면 뒤늦은 응답은 무시
                return False
            scope_key = h.meta.get("scope_key")
            if self._by_scope.get(scope_key) == run_id:
                self._by_scope.pop(scope_key, None)
                self._revisions[scope_key] = self._revisions.get(scope_key, 0) + 1
            h.meta["status"] = status
            h.meta["finished_at"] = v3_db.now_iso()
            h.meta["has_proposals"] = bool(has_proposals)
            h.meta["error_message"] = str(error_message or "")[:240]
            h.meta["unread"] = (status in ("done", "error")) and (not h.live_delivered)
            self._recent.append(self._public_meta(h.meta))
        if notify_cancel:
            h.publish("error", {"message": "응답을 중단했어요.", "cancelled": True})
        h.close_streams()
        return True

    def ensure_closed(self, run_id: str) -> None:
        with self._lock:
            still_active = run_id in self._active
        if still_active:
            self.complete(run_id, status="error", error_message="AI 응답이 예기치 않게 끝났어요.")

    def mark_cancelled(self, run_id: str) -> bool:
        return self.complete(run_id, status="cancelled", notify_cancel=True)

    def cancel_all(self, runs_mgr) -> int:
        with self._lock:
            active_ids = list(self._active.keys())
        cancelled = 0
        for rid in active_ids:
            try:
                runs_mgr.cancel(rid)
            except Exception:
                pass
            if self.mark_cancelled(rid):
                cancelled += 1
        return cancelled

    def list_runs(self) -> dict:
        with self._lock:
            now_ts = time.time()
            active = []
            for h in self._active.values():
                item = self._public_meta(h.meta)
                item["elapsed_sec"] = max(0, int(now_ts - float(h.meta.get("started_ts") or now_ts)))
                active.append(item)
            recent = [dict(r) for r in reversed(self._recent)]
        return {"active": active, "recent": recent}

    def ack(self, run_id: str) -> bool:
        with self._lock:
            for rec in self._recent:
                if rec.get("run_id") == run_id:
                    rec["unread"] = False
                    return True
            h = self._active.get(run_id)
            if h is not None:
                h.live_delivered = True
                h.meta["unread"] = False
                return True
        return False

    def ack_scope(self, scope_key: str) -> int:
        """그 자리에 초안을 두고 끝난 작업을 본 것으로 둔다. 초안을 받거나 버렸으면 '초안이 왔어요'를 더 보일 까닭이 없다.

        실패한 작업의 알림은 그대로 둔다(왜 실패했는지는 그 알림에만 있다).
        """
        seen = 0
        with self._lock:
            for rec in self._recent:
                if (scope_key and rec.get("scope_key") == scope_key
                        and rec.get("status") == "done" and rec.get("unread")):
                    rec["unread"] = False
                    seen += 1
        return seen
