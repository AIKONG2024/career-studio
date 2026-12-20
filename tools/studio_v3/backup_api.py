#!/usr/bin/env python3
"""커리어 스튜디오 v3 설정 창 백업 API(L-084).

지키는 것:
- 백업 담는 범위(tools/backup.py 의 MOVABLE · ENGINE_EXTRA · STUDIO_DB · STUDIO_EXTRA)는 절대 넓히지 않는다.
- 백업 자리는 사용자가 설정 창에서 직접 고르거나 입력해 요청할 때만 추가·삭제한다(자동 추가 없음).
- 바꾸는 요청(POST / DELETE)은 server.py 의 스튜디오 머리말(X-Jaso-Studio: 1)·같은 출처 검사를 거친 뒤 이 모듈로 들어온다.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import backup  # noqa: E402


def _friendly_label(place_path: str) -> str:
    p = pathlib.Path(place_path)
    parts = p.parts
    for part in parts:
        if part.startswith("GoogleDrive-"):
            sub = p.name or "내 드라이브"
            return "구글 드라이브 (%s)" % sub
    if "com~apple~CloudDocs" in parts:
        return "iCloud Drive"
    if p.name:
        return p.name
    return place_path


def _sanitize_last(last):
    if not isinstance(last, dict):
        return None
    results = []
    for r in last.get("results") or []:
        if not isinstance(r, dict):
            continue
        place = str(r.get("place") or "")
        fname = pathlib.Path(r["file"]).name if r.get("file") else None
        results.append({
            "place": place,
            "label": _friendly_label(place),
            "ok": bool(r.get("ok")),
            "skipped": bool(r.get("skipped")),
            "file_name": fname,
            "size": int(r.get("size") or 0),
            "error": r.get("error"),
            "at": r.get("at"),
        })
    return {
        "at": last.get("at"),
        "files": int(last.get("files") or 0),
        "size": int(last.get("size") or 0),
        "all_ok": bool(results) and all(r["ok"] for r in results),
        "results": results,
    }


def get_status(root, practice: bool = False, env=None, running: bool = False) -> dict:
    """설정 창의 백업 칸에 보여 줄 상태와 구글 드라이브 등 후보 목록."""
    st = backup.status(env=env)
    added_norm = set()
    places = []
    for item in st["places"]:
        raw_place = item["place"]
        try:
            added_norm.add(str(pathlib.Path(raw_place).resolve()))
        except OSError:
            added_norm.add(raw_place)
        places.append({
            "place": raw_place,
            "label": _friendly_label(raw_place),
            "folder_name": backup.FOLDER,
            "exists": bool(item["exists"]),
            "count": int(item["count"]),
            "newest_name": pathlib.Path(item["newest"]).name if item.get("newest") else None,
        })

    candidates = []
    for c in backup.detect_candidates(root=root, env=env):
        candidates.append({
            "label": c["label"],
            "path": c["path"],
            "kind": c["kind"],
            "already_added": c["path"] in added_norm,
        })

    return {
        "practice": bool(practice),
        "running": bool(running),
        "every_hours": st["every_hours"],
        "due": bool(st["due"]),
        "places": places,
        "candidates": candidates,
        "last": _sanitize_last(st.get("last")),
    }


def _friendly_error(exc: backup.BackupError) -> str:
    if exc.code == "no_place":
        return "입력하신 폴더를 찾지 못했어요. 폴더가 실제로 있는지 확인해 주세요."
    if exc.code == "inside":
        return "내 자료 폴더 안에는 백업을 둘 수 없어요. 바깥의 다른 폴더를 골라 주세요."
    if exc.code == "bad_conf":
        return "백업 설정 파일을 읽지 못했어요. 설정 파일 형식을 확인해 주세요."
    return exc.message


def handle_api(handler, method: str, segs: list, query: dict) -> None:
    """/api/v3/backup/... 요청 처리기."""
    srv = handler.server
    auto_bk = srv.backup
    env = auto_bk.env
    root = srv.db.root

    if len(segs) == 2 and segs[1] == "status" and method == "GET":
        try:
            return handler.send_json(200, get_status(root, practice=auto_bk.practice, env=env, running=auto_bk.running))
        except backup.BackupError as e:
            return handler.send_json(500, {"error": _friendly_error(e), "code": e.code})

    if len(segs) == 2 and segs[1] == "places" and method == "POST":
        b = handler._read_json()
        raw_path = str(b.get("path") or "").strip()
        if not raw_path:
            return handler.send_json(400, {"error": "백업할 폴더 경로를 입력해 주세요.", "code": "bad_request"})
        try:
            with auto_bk.lock:
                backup.add_place(raw_path, root, env=env)
            return handler.send_json(200, get_status(root, practice=auto_bk.practice, env=env, running=auto_bk.running))
        except backup.BackupError as e:
            return handler.send_json(400, {"error": _friendly_error(e), "code": e.code})

    if (
        (len(segs) == 3 and segs[1] == "places" and segs[2] == "remove" and method == "POST")
        or (len(segs) == 2 and segs[1] == "places" and method == "DELETE")
    ):
        if method == "POST":
            b = handler._read_json()
            raw_path = str(b.get("path") or "").strip()
        else:
            raw_path = str((query.get("path") or [""])[0]).strip()
            if not raw_path:
                b = handler._read_json()
                raw_path = str(b.get("path") or "").strip()
        if not raw_path:
            return handler.send_json(400, {"error": "뺄 백업 자리를 지정해 주세요.", "code": "bad_request"})
        try:
            with auto_bk.lock:
                backup.remove_place(raw_path, env=env)
            return handler.send_json(200, get_status(root, practice=auto_bk.practice, env=env, running=auto_bk.running))
        except backup.BackupError as e:
            return handler.send_json(400, {"error": _friendly_error(e), "code": e.code})

    if len(segs) == 2 and segs[1] == "run" and method == "POST":
        b = handler._read_json()
        force = bool(b.get("force"))
        if not auto_bk.lock.acquire(blocking=False):
            return handler.send_json(409, {"error": "이미 백업하는 중이에요. 끝난 뒤 다시 시도해 주세요.", "code": "busy"})
        auto_bk.running = True
        try:
            # 파일 목록과 SQLite 사본을 만드는 동안 스튜디오의 첨부 변경을 기다리게 한다.
            with srv.db._lock:
                got = backup.run(root, env=env, force=force)
            st = get_status(root, practice=auto_bk.practice, env=env, running=False)
            return handler.send_json(200, {
                "result": {
                    "at": got.get("at"),
                    "skipped": bool(got.get("skipped")),
                    "files": int(got.get("files") or 0),
                    "size": int(got.get("size") or 0),
                    "all_ok": bool(got.get("results")) and all(r.get("ok") for r in got["results"]),
                    "results": (_sanitize_last(got) or {}).get("results") or [],
                },
                "status": st,
            })
        except backup.BackupError as e:
            msg = "백업 자리가 아직 없어요. 먼저 백업할 곳을 골라 주세요." if e.code == "no_place" else _friendly_error(e)
            return handler.send_json(400, {"error": msg, "code": e.code})
        finally:
            auto_bk.running = False
            auto_bk.lock.release()

    return handler.send_json(404, {"error": "요청하신 백업 기능을 찾을 수 없어요.", "code": "not_found"})
