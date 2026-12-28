"""AI 실행 기록(C-05): 글은 한 글자도 넣지 않고 언제·어떤 도구·무슨 일·몇 초·어떻게 끝났는지만 내 자료 폴더에 적는다.

기다리는 화면이 '지난번에는 몇 분 걸렸어요'를 실제 시간으로만 말하는 데도 쓴다(C-06).
"""

import json
import os
import pathlib
import threading
import time

MAX_BYTES = 200 * 1024   # 넘으면 뒤의 절반만 남긴다(한 줄이 200바이트 안팎이라 수백 번 치)
OK_RESULTS = ("card", "chat")
_LOCK = threading.Lock()


def path_for(db) -> pathlib.Path:
    return pathlib.Path(db.db_dir) / "ai_runs.jsonl"


def append(path, record: dict) -> None:
    """기록은 덤이라 쓰지 못해도 AI 답은 그대로 간다."""
    try:
        path = pathlib.Path(path)
        with _LOCK:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            if path.stat().st_size > MAX_BYTES:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
                kept, size = [], 0
                for line in reversed(lines):
                    size += len(line.encode("utf-8"))
                    if size > MAX_BYTES // 2:
                        break
                    kept.append(line)
                tmp = path.with_suffix(".tmp")
                tmp.write_text("".join(reversed(kept)), encoding="utf-8")
                os.replace(tmp, path)
    except OSError:
        pass


def last_seconds(path, agent: str, task: str):
    """그 도구가 그 일을 마지막으로 끝까지 해낸 시간(초). 없으면 None."""
    try:
        lines = pathlib.Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
            if row["agent"] == agent and row["task"] == task and row["result"] in OK_RESULTS:
                return int(round(float(row["seconds"])))
        except (ValueError, KeyError, TypeError):
            continue
    return None


def _result_of(event: str, payload: dict) -> str:
    if event == "done":
        kinds = [p.get("kind") for p in payload.get("patches") or [] if isinstance(p, dict)]
        if "v3-incomplete-reply" in kinds:
            return "incomplete"
        if "v3-broken-patch" in kinds:
            return "broken"
        return "card" if any(p.get("proposal_id") for p in payload.get("patches") or []) else "chat"
    message = str(payload.get("message") or "")
    if payload.get("cancelled"):
        return "cancelled"
    if "넘어 중단" in message:
        return "timeout"
    return "login" if "로그인이 필요" in message else "error"


class Run:
    """한 번의 요청을 지켜본다. 서버가 화면에 보내는 이벤트를 그대로 넘겨받는다."""

    def __init__(self, path, agent: str, task: str):
        self.path, self.agent, self.task = path, agent, task
        self.started = time.monotonic()
        self.first = None
        self.stages = []
        self.retried = False
        self.written = False

    def last_seconds(self):
        return last_seconds(self.path, self.agent, self.task)

    def see(self, event: str, payload: dict) -> None:
        elapsed = round(time.monotonic() - self.started, 1)
        if event == "delta" and self.first is None:
            self.first = elapsed
        elif event == "reset":
            self.retried = True
        elif event == "status" and payload.get("stage"):
            self.stages.append([str(payload["stage"]), elapsed])
        elif event in ("done", "error") and not self.written:
            self.written = True
            record = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "agent": self.agent, "task": self.task,
                      "result": _result_of(event, payload), "seconds": elapsed}
            if self.first is not None:
                record["first_seconds"] = self.first
            if self.stages:
                record["stages"] = self.stages
            if self.retried:
                record["retried"] = True
            append(self.path, record)
