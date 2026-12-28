#!/usr/bin/env python3
"""자료 파일이 깨졌거나 비어 있을 때: 지우지 않고 따로 옮긴 뒤 빈 자료로 열고, 알림을 남긴다.

- 옮기는 것은 확실할 때만이다. 잠김 · 권한 · 디스크 오류 · 더 새 판의 자료는 지금처럼 멈춘다.
- 알림(career_db/damaged.json)은 되돌리거나 사용자가 닫을 때까지 남는다. 옮기기 전에 먼저 적어, 도중에 꺼져도 이어서 옮긴다.
"""
import errno
import json
import pathlib
import sqlite3
import sys

_TOOLS = pathlib.Path(__file__).resolve().parents[1]
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import backup  # noqa: E402
import osutil  # noqa: E402

NOTICE = "career_db/damaged.json"
USED = "career_db/used"                 # 경험이나 지원할 곳이 한 번이라도 있었던 자리의 표
_PLACE_ERRNOS = (errno.EACCES, errno.EPERM, errno.EROFS, errno.ENOTDIR, errno.ENOENT, errno.EEXIST, errno.ENOSPC)


def notice(root):
    """남아 있는 알림 {"folder", "reason": "corrupt"|"empty", "at", "state"} 또는 None."""
    try:
        got = json.loads((pathlib.Path(root) / NOTICE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("folder") else None


def clear(root) -> None:
    try:
        (pathlib.Path(root) / NOTICE).unlink()
    except FileNotFoundError:
        pass


def remember_use(root) -> None:
    """자료가 있으면 표를 남긴다. 켤 때와 끌 때 부른다. 붙인 파일도 AI 도 안 쓴 사람의 0바이트 파일을 알아보기 위해서다."""
    root = pathlib.Path(root)
    if (root / USED).is_file():
        return
    try:
        info = backup.db_info(root / backup.STUDIO_DB)
        if info["sources"] or info["targets"]:
            (root / USED).write_text("1\n", encoding="utf-8")
    except (backup.BackupError, sqlite3.Error, OSError):
        pass


def used_before(root) -> bool:
    """이 자료 폴더를 써 온 확실한 흔적. 처음 쓰는 사람에게는 하나도 없다."""
    db_dir = pathlib.Path(root) / "career_db"
    if (db_dir / "data_epoch").is_file() or (pathlib.Path(root) / USED).is_file() or backup.list_copies(root):
        return True
    try:
        if (db_dir / "ai_runs.jsonl").stat().st_size:
            return True
    except OSError:
        pass
    return any(p.is_file() and not p.name.startswith(".")
               for name in ("files", "휴지통") for p in (db_dir / name).rglob("*"))


def _move(root: pathlib.Path, info: dict, step) -> None:
    folder = root / backup.DAMAGED / info["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    for src in backup.db_files(root):                       # 곁 파일 먼저, DB 는 마지막
        dest, n = folder / src.name, 2
        while dest.exists():                                # 살펴보기 전에 떠 둔 사본이 있다
            dest, n = folder / ("%s.%d" % (src.name, n)), n + 1
        osutil.replace(src, dest)
        step("moved")
    backup._write_json(root / NOTICE, dict(info, state="moved"))


def prepare(root, max_schema: int, step=None) -> None:
    """서버가 DB 를 열기 전에 부른다."""
    step = step or (lambda name: None)
    root = pathlib.Path(root).resolve()
    info = notice(root)
    if info and info.get("state") == "moving":
        _move(root, info, step)
        return
    if not (root / backup.STUDIO_DB).is_file():
        return
    state, saved = backup.checked_state(root, max_schema)
    if state == "empty" and not used_before(root):
        state = "ok"                                        # 처음 여는 중에 꺼진 것
        if saved:
            for p in saved.iterdir():
                p.unlink()
            saved.rmdir()
    if state not in ("damaged", "empty"):
        if state == "ok":
            remember_use(root)
        return
    folder = saved or backup.new_damaged_dir(root)
    info = {"folder": folder.name, "reason": "corrupt" if state == "damaged" else "empty",
            "at": backup.now_local().isoformat(), "state": "moving"}
    backup._write_json(root / NOTICE, info)
    step("noticed")
    _move(root, info, step)


def open_error(exc: BaseException, target) -> tuple:
    """자료를 열지 못한 까닭 → (안내, 권한 · 자리 문제인가). 권한을 보라는 말은 정말 그럴 때만 한다."""
    import db as v3_db
    if v3_db.is_db_locked_error(exc):
        return ("다른 프로그램이 자료 파일(career.db)을 잠그고 있어 열지 못했어요(%s). 잠시 뒤에 다시 시도해 주세요." % target, False)
    if isinstance(exc, v3_db.SchemaMigrationError):
        return (str(exc), False)
    place = (isinstance(exc, OSError) and exc.errno in _PLACE_ERRNOS) or v3_db.is_db_readonly_error(exc) \
        or (isinstance(exc, sqlite3.OperationalError) and "unable to open" in str(exc).lower())
    why = getattr(exc, "message", None) or getattr(exc, "strerror", None) or str(exc)
    if place:
        return ("%s (%s)" % (target, why), True)
    return ("자료를 열지 못했어요(%s). 컴퓨터를 다시 켠 뒤 다시 열어 주세요. 까닭: %s" % (target, why), False)
