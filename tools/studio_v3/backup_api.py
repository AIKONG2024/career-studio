#!/usr/bin/env python3
"""커리어 스튜디오 v3 설정 창 백업 API(L-084).

지키는 것:
- 백업 담는 범위(tools/backup.py 의 MOVABLE · ENGINE_EXTRA · STUDIO_DB · STUDIO_EXTRA)는 절대 넓히지 않는다.
- 백업 자리는 사용자가 설정 창에서 직접 고르거나 입력해 요청할 때만 추가·삭제한다(자동 추가 없음).
- 바꾸는 요청(POST / DELETE)은 server.py 의 스튜디오 머리말(X-Jaso-Studio: 1)·같은 출처 검사를 거친 뒤 이 모듈로 들어온다.
"""
import hashlib
import os
import pathlib
import secrets
import shutil
import sqlite3
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import backup  # noqa: E402
import damaged  # noqa: E402
import db as v3_db  # noqa: E402
import osutil  # noqa: E402
import outbound as v3_outbound  # noqa: E402
import style_pack as v3_style_pack  # noqa: E402

MAX_UPLOAD = 8 * 1024 ** 3
LIST_LIMIT = 8                      # 목록에서 수까지 세어 보이는 백업의 수(동기화 폴더의 파일을 다 받지 않게)
_INFO_CACHE = {}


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

    out = {
        "practice": bool(practice),
        "running": bool(running),
        "every_hours": st["every_hours"],
        "due": bool(st["due"]),
        "places": places,
        "candidates": candidates,
        "last": _sanitize_last(st.get("last")),
    }
    if damaged.notice(root):
        out["paused"] = "자료 파일 알림이 남아 있어 자동 백업을 쉬고 있어요. 백업에서 되돌리거나 알림을 닫으면 다시 해요."
    return out


def _friendly_error(exc: backup.BackupError) -> str:
    if exc.code == "no_place":
        return "입력하신 폴더를 찾지 못했어요. 폴더가 실제로 있는지 확인해 주세요."
    if exc.code == "inside":
        return "내 자료 폴더 안에는 백업을 둘 수 없어요. 바깥의 다른 폴더를 골라 주세요."
    if exc.code == "bad_conf":
        return "백업 설정 파일을 읽지 못했어요. 설정 파일 형식을 확인해 주세요."
    return exc.message


# ---------------------------------------------------------------- 백업에서 되돌리기

def _entry(srv, path: pathlib.Path, kind: str, label: str, detail: bool = True) -> dict:
    """목록 한 줄. 화면에는 번호만 주고 경로는 서버가 기억한다(화면이 보낸 경로를 열지 않는다)."""
    st = path.stat()
    ident = hashlib.sha256(str(path).encode("utf-8", "surrogateescape")).hexdigest()[:16]
    ids = getattr(srv, "restore_ids", None)
    if ids is None:
        ids = srv.restore_ids = {}
    ids[ident] = path
    item = {"id": ident, "kind": kind, "label": label, "name": path.name, "size": st.st_size,
            "made": None, "sources": None, "targets": None, "error": None,
            "stamp": "%d-%d" % (st.st_size, st.st_mtime_ns)}
    if not detail:
        return item
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _INFO_CACHE:
        try:
            _INFO_CACHE[key] = (backup.backup_info(path), None)
        except backup.BackupError as e:
            _INFO_CACHE[key] = ({}, e.message)
        except OSError:
            return dict(item, error="파일을 읽지 못했어요. 동기화 폴더라면 다 받아졌는지 확인해 주세요.")
    info, error = _INFO_CACHE[key]
    item["files"] = info.get("files")
    item.update({k: info.get(k) for k in ("made", "sources", "targets")}, error=error)
    if info.get("schema") is not None and info["schema"] > v3_db.SCHEMA_VERSION:
        item["error"] = "더 새 판에서 만든 백업이에요. 먼저 업데이트해 주세요."
    return item


def _current(srv) -> dict:
    if backup.db_state(srv.db.db_path) == "damaged":
        return {"sources": None, "targets": None, "damaged": True}
    try:
        info = backup.db_info(srv.db.db_path)
    except backup.BackupError:
        return {"sources": None, "targets": None}
    return {"sources": info["sources"], "targets": info["targets"]}


def restore_list(srv) -> dict:
    env, root = srv.backup.env, srv.db.root
    folders = {}
    for p in backup.load_conf(env)["places"]:
        folders.setdefault(pathlib.Path(p) / backup.FOLDER, _friendly_label(p))
    for c in backup.detect_candidates(root=root, env=env):        # 새 컴퓨터에는 정해 둔 자리가 없어 동기화 폴더도 본다(읽기만)
        folders.setdefault(pathlib.Path(c["path"]) / backup.FOLDER, c["label"])
    found = []
    for folder, label in folders.items():
        try:
            if folder.is_dir():
                found += [(p.stat().st_mtime_ns, p, label) for p in folder.glob(backup.PREFIX + "*.zip") if p.is_file()]
        except OSError:
            continue
    found.sort(key=lambda x: (x[0], x[1].name), reverse=True)
    items = [_entry(srv, p, "before_restore", "이 컴퓨터") for p in backup.list_copies(root)]
    # 깨진 채 빈 폴더에서 뜬 사본, 경험도 지원할 곳도 없는 사본은 고를 것이 없어 보이지 않는다(파일은 둔다)
    items = [i for i in items if i.get("files") != 0 and (i["sources"], i["targets"]) != (0, 0)]
    items += [_entry(srv, p, "backup", label) for _, p, label in found[:LIST_LIMIT]]
    return {"items": items, "more": max(0, len(found) - LIST_LIMIT), "current": _current(srv),
            "studio_only": pathlib.Path(root).resolve() == pathlib.Path(backup.vault.ENGINE).resolve()}


def busy_reason(srv):
    """지금 되돌리면 안 되는 까닭(없으면 None)."""
    import ai as v3_ai
    if srv.bg_runs.list_runs()["active"] or v3_ai.RUNS.active_count():
        return "AI가 아직 일하고 있어요. 끝나거나 중단한 뒤에 되돌려 주세요."
    if srv.restart_target or srv.updates.status().get("busy"):
        return "업데이트하는 중이에요. 끝난 뒤에 되돌려 주세요."
    try:
        phase = v3_style_pack.status(srv.db)["phase"]
    except sqlite3.DatabaseError:
        phase = None                                            # 깨진 자료에서는 준비하는 일도 없다
    if phase in v3_style_pack.ACTIVE_PHASES:
        return "문체 예시를 준비하고 있어요. 끝난 뒤에 되돌려 주세요."
    return None


def _upgrade_db(stage):
    v3_db.CareerDB(stage, auto_migrate=False)


def _apply(handler, body: dict):
    srv = handler.server
    path = getattr(srv, "restore_ids", {}).get(str(body.get("id") or ""))
    if not path or not path.is_file():
        return handler.send_json(404, {"error": "그 백업을 찾지 못했어요. 목록을 새로 불러와 주세요.", "code": "not_found"})
    st = path.stat()
    if body.get("stamp") != "%d-%d" % (st.st_size, st.st_mtime_ns):
        return handler.send_json(409, {"error": "검사한 뒤에 백업 파일이 바뀌었어요. 다시 골라 주세요.", "code": "changed"})
    reason = busy_reason(srv)
    if reason:
        return handler.send_json(409, {"error": reason, "code": "busy"})
    if not srv.backup.lock.acquire(blocking=False):
        return handler.send_json(409, {"error": "백업하는 중이에요. 끝난 뒤에 되돌려 주세요.", "code": "busy"})
    keep_closed = False
    try:
        srv.restoring = True
        deadline = time.monotonic() + 8
        while srv.update_requests > 1 or busy_reason(srv):          # 먼저 들어온 저장이 끝나기를 기다린다
            if time.monotonic() > deadline:
                return handler.send_json(409, {"error": "다른 창에서 하던 일이 아직 끝나지 않았어요. 잠시 뒤에 다시 해 주세요.", "code": "busy"})
            time.sleep(0.05)
        with srv.db._lock:
            try:
                got = backup.restore_here(srv.db.root, path, upgrade_db=_upgrade_db, max_schema=v3_db.SCHEMA_VERSION)
            except Exception as e:
                keep_closed = (srv.db.root / backup.WORK / "journal.json").exists()
                if keep_closed:
                    msg = "되돌리다 멈췄어요. 프로그램을 끄고 다시 열면 원래 자료로 돌려요."
                elif isinstance(e, backup.BackupError):
                    msg = "%s 지금 자료는 그대로예요." % e.message
                else:
                    msg = "되돌리지 못했어요. 지금 자료는 그대로예요."
                return handler.send_json(400, {"error": msg, "code": getattr(e, "code", "restore_failed")})
        damaged.clear(srv.db.root)
        srv.approvals = v3_outbound.ApprovalStore()                  # 앞의 승인은 앞의 자료에 준 것이다
        srv.bg_runs = type(srv.bg_runs)()
        shutil.rmtree(srv.db.root / backup.WORK / "upload", ignore_errors=True)      # 올린 파일은 다 썼다
        return handler.send_json(200, {"restored": dict(got, **_current(srv))})
    finally:
        srv.restoring = keep_closed
        srv.backup.lock.release()


def _upload(handler):
    """고른 파일을 임시 자리에 흘려 쓴다(메모리에 통째로 올리지 않는다)."""
    srv = handler.server
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except ValueError:
        length = 0
    folder = srv.db.root / backup.WORK / "upload"
    folder.mkdir(parents=True, exist_ok=True)
    if length <= 0 or length > MAX_UPLOAD or length > shutil.disk_usage(str(folder)).free - 64 * 1024 ** 2:
        handler.close_connection = True
        return handler.send_json(413, {"error": "파일이 비었거나 너무 커서 받을 수 없어요. 디스크의 남은 자리를 확인해 주세요.", "code": "too_large"})
    for old in folder.iterdir():
        old.unlink()
    dest = folder / ("%s.zip" % secrets.token_hex(8))
    left = length
    with dest.open("wb") as out:
        while left:
            chunk = handler.rfile.read(min(left, 1 << 20))
            if not chunk:
                break
            out.write(chunk)
            left -= len(chunk)
    handler._body_bytes_read = length - left
    if left:
        dest.unlink()
        handler.close_connection = True
        return handler.send_json(400, {"error": "전송이 도중에 끊겼어요. 다시 골라 주세요.", "code": "incomplete_body"})
    return handler.send_json(200, {"item": _entry(srv, dest, "upload", "직접 고른 파일")})


def _restore_api(handler, method: str, segs: list):
    srv = handler.server
    if segs == ["backup", "damaged"] and method == "GET":
        info = damaged.notice(srv.db.root)
        return handler.send_json(200, {"notice": info and {
            "reason": info.get("reason"), "folder": str(srv.db.root / backup.DAMAGED / info["folder"])}})
    if segs == ["backup", "damaged", "dismiss"] and method == "POST":
        handler._read_json()
        damaged.clear(srv.db.root)
        return handler.send_json(200, {"notice": None})
    if segs == ["backup", "epoch"] and method == "GET":
        return handler.send_json(200, {"ok": True})
    if segs == ["backup", "restore", "list"] and method == "GET":
        return handler.send_json(200, restore_list(srv))
    if segs == ["backup", "restore", "upload"] and method == "POST":
        return _upload(handler)
    if segs == ["backup", "restore", "inspect"] and method == "POST":
        body = handler._read_json()
        path = getattr(srv, "restore_ids", {}).get(str(body.get("id") or ""))
        if not path or not path.is_file():
            return handler.send_json(404, {"error": "그 백업을 찾지 못했어요. 목록을 새로 불러와 주세요.", "code": "not_found"})
        item = _entry(srv, path, "backup", "")
        if not item["error"]:
            check = backup.verify(path)                                  # 파일마다 지문까지 읽어 본다
            if not check["ok"]:
                item["error"] = "압축 속 파일이 깨졌어요. 다른 백업을 골라 주세요."
        return handler.send_json(200, {"item": item, "current": _current(srv), "busy": busy_reason(srv)})
    if segs == ["backup", "restore", "apply"] and method == "POST":
        return _apply(handler, handler._read_json())
    return handler.send_json(404, {"error": "요청하신 백업 기능을 찾을 수 없어요.", "code": "not_found"})


def handle_api(handler, method: str, segs: list, query: dict) -> None:
    """/api/v3/backup/... 요청 처리기."""
    srv = handler.server
    auto_bk = srv.backup
    env = auto_bk.env
    root = srv.db.root

    if segs[1:2] in (["epoch"], ["restore"], ["damaged"]):
        return _restore_api(handler, method, segs)

    # 설정의 '내 자료 폴더'. 여는 곳은 서버가 쓰고 있는 그 폴더 하나다(화면에서 경로를 받지 않는다)
    if len(segs) == 2 and segs[1] == "data-folder" and method == "GET":
        return handler.send_json(200, {"path": str(root), "sync": backup.sync_service(root, env=env)})

    if len(segs) == 3 and segs[1] == "data-folder" and segs[2] == "open" and method == "POST":
        handler._read_json()
        try:
            osutil.open_folder(root, env=env)
        except OSError:
            return handler.send_json(500, {"error": "폴더를 열지 못했어요. 적힌 자리를 파일 창에서 직접 열어 주세요.", "code": "open_failed"})
        return handler.send_json(200, {"ok": True})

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
            status, answer = 200, {
                "result": {
                    "at": got.get("at"),
                    "skipped": bool(got.get("skipped")),
                    "files": int(got.get("files") or 0),
                    "size": int(got.get("size") or 0),
                    "all_ok": bool(got.get("results")) and all(r.get("ok") for r in got["results"]),
                    "results": (_sanitize_last(got) or {}).get("results") or [],
                },
                "status": st,
            }
        except backup.BackupError as e:
            msg = "백업 자리가 아직 없어요. 먼저 백업할 곳을 골라 주세요." if e.code == "no_place" else _friendly_error(e)
            status, answer = 400, {"error": msg, "code": e.code}
        finally:
            auto_bk.running = False
            auto_bk.lock.release()
        # 잠금을 푼 뒤에 답한다. 답을 받고 곧바로 다시 눌러도 '백업하는 중'이 아니게
        return handler.send_json(status, answer)

    return handler.send_json(404, {"error": "요청하신 백업 기능을 찾을 수 없어요.", "code": "not_found"})
