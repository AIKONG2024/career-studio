#!/usr/bin/env python3
"""백업: 내 자료를 이 Mac 안의 다른 폴더와 구글 드라이브 같은 동기화 폴더에 zip 한 벌씩 남긴다(사용자 발언 T53, 약속 1-2).

담는 것: 내 자료 폴더(금고)의 경험, 작성, 대상, 증빙, 넣는 곳, 휴지통(고친 기록 .기록/ 도 함께), 금고 표시,
그리고 커리어 스튜디오 자료(career_db/career.db · career_db/files/ 와 스튜디오/ 의 settings.json · projects/ · applications/ · activity.json).
엔진 폴더가 곧 내 자료 폴더면(git 으로 받아 한 폴더에 섞어 둔 때) 결정/ 과 약속 문서 둘(자소서_약속.md, 자소서_약속_사용자발언.md)도 담는다.
담지 않는 것: 남의 합격 자소서(모범/)와 그 분석(분석/, index/), 조사 원문(sources/, career_db/raw_intel/),
다시 만들 수 있거나 임시인 스튜디오 파일(career_db/cache/, career_db/sessions/, career_db/server.log, -wal, -shm, 스튜디오/sessions/),
엔진(tools/, 방법/. GitHub 비공개 저장소에 있다), git 기록(.git. 모범/_표시 가 들어 있다). 그래서 남의 글과 조사 원문은 이 Mac 밖으로 나가지 않는다(약속 3장).

자리: 사용자 설정 폴더의 백업.json(~/.config/jaso/백업.json. tools/vault.py 의 config_dir)
  {"places": ["<폴더>", …], "every_hours": 24, "last": {"at", "fingerprint", "results": [...]}}
백업은 자리마다 <폴더>/자소서 백업/자소서-백업-YYYYMMDD-HHMMSS.zip 하나다. zip 안의 '백업 목록.json' 에 파일마다 크기와 sha256 을 적는다.

쓰는 법 (작업 폴더에서. 설치본은 jaso backup …):
  python3 tools/jaso.py backup                     지금 백업한다(지난 백업과 내용이 같으면 건너뛴다)
  python3 tools/jaso.py backup --force             같아도 새로 만든다
  python3 tools/jaso.py backup status              자리, 마지막 백업, 다음 백업이 언제인지 본다(--json)
  python3 tools/jaso.py backup add <폴더>           백업 자리를 더한다(그 안에 '자소서 백업' 폴더를 만든다)
  python3 tools/jaso.py backup remove <폴더>        백업 자리를 뺀다(이미 만든 백업은 지우지 않는다)
  python3 tools/jaso.py backup restore <zip> <새 폴더>   백업을 비어 있는 새 폴더에 풀고 지문을 맞춰 본다(지금 자료를 덮지 않는다)
글 쓰는 프로그램과 커리어 스튜디오 v3 서버는 떠 있는 동안 한 시간마다 보고, 마지막 백업에서 every_hours 가 지났으면 스스로 백업한다(연습 폴더에서는 하지 않는다).

지키는 것:
  - career_db/career.db 는 실행 중인 서버가 WAL 로 쓸 수 있으므로 읽기 전용으로 열어 sqlite3 Connection.backup 으로 임시 사본을 뜬 뒤 담는다. 사본을 뜨지 못하면 실패로 적는다.
  - 쓰는 동안은 .part 이름으로 쓰고, 다 쓴 뒤 이름을 바꾸고, 다시 열어 모든 파일의 지문을 맞춰 본다. 틀리면 실패로 적는다.
  - 내 자료 폴더 안에는 백업을 두지 않는다(백업이 백업 속에 들어가지 않게).
  - 백업을 지우지 않는다. 오래된 것을 솎는 일은 사용자가 정한다.
  - 파일 내용은 찍지 않는다. 자리, 파일 수, 크기만 찍는다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import time
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import vault  # noqa: E402  내 자료의 자리와 사용자 설정 폴더를 아는 한 곳

CONF = "백업.json"
FOLDER = "자소서 백업"
PREFIX = "자소서-백업-"
LIST = "백업 목록.json"
KIND = "jaso-backup"
VERSION = 1
EVERY_HOURS = 24
ENGINE_EXTRA = ["결정", "자소서_약속.md", "자소서_약속_사용자발언.md"]     # 엔진 폴더가 곧 내 자료 폴더일 때만 담는다
VAULT_EXTRA = [vault.MARK, vault.GUIDE]
# 커리어 스튜디오 자료의 담는 범위(이 한 곳에서만 정한다).
# - STUDIO_DB(career_db/career.db): SQLite(WAL) 이므로 읽기 전용으로 열어 sqlite3 Connection.backup 으로 임시 사본을 뜬 뒤 담는다(-wal · -shm 제외).
# - STUDIO_EXTRA: career_db/files/(올린 첨부 파일)와 스튜디오/ 의 설정·프로젝트·지원서·활동만 담는다.
# - 담지 않는 것: career_db/raw_intel/(받은 기업 조사 원문), career_db/cache/(다시 만들 수 있음),
#   career_db/sessions/(빈 CLI 작업 폴더), career_db/server.log, 스튜디오/sessions/(v2 임시 기록. .gitignore 에도 빠져 있다).
STUDIO_DB = "career_db/career.db"
STUDIO_EXTRA = [
    "career_db/files",
    "스튜디오/settings.json",
    "스튜디오/projects",
    "스튜디오/applications",
    "스튜디오/activity.json",
]
SQLITE_TIMEOUT = 5.0                                                     # SQLite DB 잠김을 기다리는 가장 긴 시간(초)
SKIP_NAMES = {".DS_Store", ".writer.pid", ".review.pid", ".studio.pid", ".studio_v3.pid", "__pycache__"}
SKIP_SUFFIX = (".pyc", ".part")


class BackupError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def now_local() -> datetime.datetime:
    return datetime.datetime.now().astimezone().replace(microsecond=0)


# ---------------------------------------------------------------- 설정

def conf_path(env=None) -> pathlib.Path:
    return vault.config_dir(env) / CONF


def load_conf(env=None) -> dict:
    p = conf_path(env)
    conf = {"places": [], "every_hours": EVERY_HOURS, "last": None}
    if p.is_file():
        try:
            got = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise BackupError("bad_conf", "백업 설정을 읽지 못했다(%s): %s" % (p, e))
        if isinstance(got, dict):
            conf.update({k: got[k] for k in ("places", "every_hours", "last") if k in got})
    if not isinstance(conf["places"], list) or not all(isinstance(x, str) for x in conf["places"]):
        raise BackupError("bad_conf", "백업 설정의 places 가 글의 목록이 아니다: %s" % p)
    if not isinstance(conf["every_hours"], (int, float)) or isinstance(conf["every_hours"], bool) or conf["every_hours"] <= 0:
        conf["every_hours"] = EVERY_HOURS
    return conf


def save_conf(conf, env=None) -> pathlib.Path:
    p = conf_path(env)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


def _norm(p) -> pathlib.Path:
    return pathlib.Path(os.path.expanduser(str(p))).resolve()


def add_place(path, root, env=None) -> dict:
    place = _norm(path)
    if not place.is_dir():
        raise BackupError("no_place", "백업 자리가 없다(폴더를 먼저 만든다): %s" % place)
    if vault.inside(place, _norm(root)):
        raise BackupError("inside", "내 자료 폴더 안에는 백업을 두지 않는다: %s" % place)
    conf = load_conf(env)
    if str(place) not in conf["places"]:
        conf["places"].append(str(place))
        save_conf(conf, env)
    return conf


def remove_place(path, env=None) -> dict:
    place = str(_norm(path))
    conf = load_conf(env)
    conf["places"] = [p for p in conf["places"] if p != place and p != str(path)]
    save_conf(conf, env)
    return conf


def detect_candidates(root=None, env=None, platform=None) -> list:
    """이 컴퓨터에서 찾은 구글 드라이브·클라우드 동기화 폴더 후보 목록(실제로 있는 폴더만. 자동 추가하지 않는다)."""
    env_map = os.environ if env is None else env
    plat = platform or sys.platform
    is_win = plat.startswith("win")
    home_raw = (env_map.get("USERPROFILE") or env_map.get("HOME")) if is_win else env_map.get("HOME")
    home = pathlib.Path(home_raw) if home_raw else pathlib.Path.home()
    root_norm = _norm(root) if root else None

    raw_cands = []
    if plat == "darwin":
        cs = home / "Library" / "CloudStorage"
        if cs.is_dir():
            for gd in sorted(cs.glob("GoogleDrive-*")):
                if not gd.is_dir():
                    continue
                for sub in ("내 드라이브", "My Drive"):
                    d = gd / sub
                    if d.is_dir():
                        raw_cands.append(("구글 드라이브 (%s)" % sub, d, "google_drive"))
        for sub in ("내 드라이브", "My Drive"):
            d = home / "Google Drive" / sub
            if d.is_dir():
                raw_cands.append(("구글 드라이브 (%s)" % sub, d, "google_drive"))
        if (home / "Google Drive").is_dir() and not any(k == "google_drive" for _, _, k in raw_cands):
            raw_cands.append(("구글 드라이브", home / "Google Drive", "google_drive"))
        icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
        if icloud.is_dir():
            raw_cands.append(("iCloud Drive", icloud, "icloud"))
        for label, d, kind in (("OneDrive", home / "OneDrive", "onedrive"), ("Dropbox", home / "Dropbox", "dropbox")):
            if d.is_dir():
                raw_cands.append((label, d, kind))
    elif is_win:
        for drv in ("G:", "H:"):
            for sub in ("내 드라이브", "My Drive"):
                d = pathlib.Path(drv + os.sep + sub)
                try:
                    if d.is_dir():
                        raw_cands.append(("구글 드라이브 (%s)" % sub, d, "google_drive"))
                except OSError:
                    pass
        for sub in ("Google Drive", "Google 드라이브"):
            d = home / sub
            if d.is_dir():
                raw_cands.append(("구글 드라이브", d, "google_drive"))
        for env_key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            val = (env_map.get(env_key) or "").strip()
            if val:
                d = pathlib.Path(val)
                if d.is_dir():
                    raw_cands.append(("OneDrive", d, "onedrive"))
        if (home / "OneDrive").is_dir():
            raw_cands.append(("OneDrive", home / "OneDrive", "onedrive"))
        if (home / "Dropbox").is_dir():
            raw_cands.append(("Dropbox", home / "Dropbox", "dropbox"))
    else:
        for label, d, kind in (
            ("구글 드라이브", home / "Google Drive", "google_drive"),
            ("OneDrive", home / "OneDrive", "onedrive"),
            ("Dropbox", home / "Dropbox", "dropbox"),
        ):
            if d.is_dir():
                raw_cands.append((label, d, kind))

    out = []
    seen = set()
    for label, d, kind in raw_cands:
        try:
            resolved = d.resolve()
        except OSError:
            continue
        key = str(resolved)
        if key in seen:
            continue
        if root_norm is not None and vault.inside(resolved, root_norm):
            continue
        seen.add(key)
        out.append({"label": label, "path": key, "kind": kind})
    return out


# ---------------------------------------------------------------- 담을 파일

def items(root, engine=vault.ENGINE) -> list:
    """담을 맨 위 이름과 커리어 스튜디오 항목들(있는 것만. SQLite DB 는 collect 에서 사본을 뜬다)."""
    root = _norm(root)
    names = list(vault.MOVABLE) + VAULT_EXTRA + STUDIO_EXTRA
    if root == _norm(engine):
        names += ENGINE_EXTRA
    return [n for n in names if (root / n).exists()]


def _sha(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha_stream(fp) -> str:
    h = hashlib.sha256()
    for chunk in iter(lambda: fp.read(1 << 20), b""):
        h.update(chunk)
    return h.hexdigest()


def _snapshot_sqlite(src_path: pathlib.Path, dst_path: pathlib.Path, timeout=None) -> None:
    """SQLite DB 를 읽기 전용으로 열어 Connection.backup 으로 한결같은 사본을 dst_path 에 뜬다."""
    wait = SQLITE_TIMEOUT if timeout is None else timeout
    uri = src_path.resolve().as_uri() + "?mode=ro"
    deadline = time.monotonic() + wait
    src = None
    dst = None

    def _guard(status, remaining, total):
        if time.monotonic() > deadline:
            raise BackupError("db_backup", "커리어 스튜디오 DB가 잠겨 사본을 뜨지 못했다(%s)" % src_path.name)

    try:
        src = sqlite3.connect(uri, uri=True, timeout=wait)
        src.execute("SELECT 1 FROM sqlite_master LIMIT 1;").fetchone()
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dst = sqlite3.connect(str(dst_path))
        src.backup(dst, pages=128, progress=_guard, sleep=0.05)
        check = dst.execute("PRAGMA integrity_check;").fetchall()
        if check != [("ok",)]:
            why = check[0][0] if check else "unknown"
            raise BackupError("db_backup", "커리어 스튜디오 DB 사본이 온전하지 않다(%s): %s" % (src_path.name, why))
    except BackupError:
        raise
    except (sqlite3.Error, OSError) as e:
        raise BackupError("db_backup", "커리어 스튜디오 DB 사본을 뜨지 못했다(%s): %s" % (src_path.name, e))
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()


def collect(root, engine=vault.ENGINE, tmp_dir=None) -> list:
    """[{"path": zip 안의 자리(root 에서 본 posix), "size", "sha256", "file": 실제 자리}] 자리 차례.
    career_db/career.db 가 있으면 tmp_dir 안에 SQLite 사본을 떠서 담는다(tmp_dir 이 없으면 임시 폴더에서 지문만 잰다)."""
    root = _norm(root)
    out = []
    for name in items(root, engine):
        top = root / name
        paths = [top] if top.is_file() else sorted(p for p in top.rglob("*") if p.is_file())
        for p in paths:
            rel = p.relative_to(root)
            if any(part in SKIP_NAMES for part in rel.parts) or p.name.endswith(SKIP_SUFFIX) or p.is_symlink():
                continue
            out.append({"path": rel.as_posix(), "size": p.stat().st_size, "sha256": _sha(p), "file": p})
    db_path = root / STUDIO_DB
    if db_path.is_file() and not db_path.is_symlink():
        if tmp_dir is not None:
            snap = pathlib.Path(tmp_dir) / STUDIO_DB
            _snapshot_sqlite(db_path, snap)
            out.append({"path": STUDIO_DB, "size": snap.stat().st_size, "sha256": _sha(snap), "file": snap})
        else:
            with tempfile.TemporaryDirectory(prefix="jaso-backup-") as td:
                snap = pathlib.Path(td) / STUDIO_DB
                _snapshot_sqlite(db_path, snap)
                out.append({"path": STUDIO_DB, "size": snap.stat().st_size, "sha256": _sha(snap), "file": db_path})
    out.sort(key=lambda x: x["path"])
    return out


def fingerprint(files) -> str:
    h = hashlib.sha256()
    for f in files:
        h.update(("%s\0%s\n" % (f["path"], f["sha256"])).encode("utf-8"))
    return h.hexdigest()


# ---------------------------------------------------------------- 만들기와 맞춰 보기

def _safe_member(name) -> bool:
    if not isinstance(name, str) or not name or "\\" in name or name.endswith("/") or name.startswith("/"):
        return False
    raw_parts = name.split("/")
    if any(part in ("", ".", "..") for part in raw_parts):
        return False
    if ":" in raw_parts[0]:
        return False
    p = pathlib.PurePosixPath(name)
    return bool(p.parts) and not p.is_absolute() and ".." not in p.parts and "." not in p.parts


def verify(zip_path) -> dict:
    """zip 을 열어 목록의 모든 파일이 있고 지문이 같은지 본다. {"ok", "files", "size", "error"}."""
    zip_path = pathlib.Path(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as z:
            listed = json.loads(z.read(LIST).decode("utf-8"))
            if listed.get("kind") != KIND:
                return {"ok": False, "files": 0, "size": 0, "error": "자소서 백업이 아니다"}
            bad = z.testzip()
            if bad:
                return {"ok": False, "files": 0, "size": 0, "error": "깨진 파일이 있다: %s" % bad}
            for f in listed["files"]:
                if not _safe_member(f["path"]):
                    return {"ok": False, "files": 0, "size": 0, "error": "자리가 이상한 파일이 있다: %s" % f["path"]}
                with z.open(f["path"]) as fp:
                    if _sha_stream(fp) != f["sha256"]:
                        return {"ok": False, "files": 0, "size": 0, "error": "지문이 다른 파일이 있다: %s" % f["path"]}
            return {"ok": True, "files": len(listed["files"]), "size": sum(f["size"] for f in listed["files"]), "error": None,
                    "made": listed.get("made"), "fingerprint": listed.get("fingerprint")}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        return {"ok": False, "files": 0, "size": 0, "error": "열지 못했다: %s" % e}


def _write_zip(dest_dir, stamp, files, meta) -> pathlib.Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = PREFIX + stamp
    final = dest_dir / (name + ".zip")
    n = 2
    while final.exists():
        final = dest_dir / ("%s-%d.zip" % (name, n))
        n += 1
    part = final.with_name(final.name + ".part")
    try:
        with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(f["file"], f["path"])
            z.writestr(LIST, json.dumps(dict(meta, files=[{k: f[k] for k in ("path", "size", "sha256")} for f in files]),
                                        ensure_ascii=False, indent=1))
        os.replace(part, final)
    finally:
        if part.exists():
            part.unlink()
    return final


def run(root, env=None, force=False, engine=vault.ENGINE, when=None) -> dict:
    """백업 자리마다 zip 한 벌. {"at", "skipped", "files", "size", "results": [{"place", "ok", "file", "size", "error"}]}.
    자리가 없으면 no_place 로 멈춘다. 지난 백업과 내용이 같고 그 파일이 자리에 남아 있으면 그 자리는 건너뛴다(force 면 새로 만든다)."""
    conf = load_conf(env)
    if not conf["places"]:
        raise BackupError("no_place", "백업 자리가 없다. %s backup add <폴더> 로 더한다" % vault.command(engine))
    root = _norm(root)
    when = when or now_local()
    with tempfile.TemporaryDirectory(prefix="jaso-backup-") as td:
        try:
            files = collect(root, engine, tmp_dir=pathlib.Path(td))
        except BackupError as e:
            results = [{"place": place, "ok": False, "file": None, "size": 0, "error": e.message, "at": when.isoformat()}
                       for place in conf["places"]]
            conf = load_conf(env)
            conf["last"] = {"at": when.isoformat(), "fingerprint": None, "files": 0, "size": 0, "results": results}
            save_conf(conf, env)
            return {"at": when.isoformat(), "skipped": False, "files": 0, "size": 0, "results": results}
        fp = fingerprint(files)
        total = sum(f["size"] for f in files)
        last = conf.get("last") if isinstance(conf.get("last"), dict) else {}
        before = dict((r.get("place"), r) for r in last.get("results") or [] if isinstance(r, dict) and r.get("ok"))
        meta = {"kind": KIND, "version": VERSION, "made": when.isoformat(), "from": root.name, "fingerprint": fp}
        results, skipped = [], 0
        for place in conf["places"]:
            dest = _norm(place) / FOLDER
            old = before.get(place)
            if not force and old and last.get("fingerprint") == fp and old.get("file") and pathlib.Path(old["file"]).is_file():
                results.append(dict(old, skipped=True))
                skipped += 1
                continue
            try:
                if not _norm(place).is_dir():
                    raise BackupError("no_place", "백업 자리가 없다: %s" % place)
                if vault.inside(dest, root):
                    raise BackupError("inside", "내 자료 폴더 안에는 백업을 두지 않는다: %s" % place)
                made = _write_zip(dest, when.strftime("%Y%m%d-%H%M%S"), files, meta)
                check = verify(made)
                results.append({"place": place, "ok": check["ok"], "file": str(made), "size": made.stat().st_size,
                                "error": check["error"], "at": when.isoformat()})
            except (OSError, BackupError) as e:
                results.append({"place": place, "ok": False, "file": None, "size": 0, "error": getattr(e, "message", None) or str(e),
                                "at": when.isoformat()})
    conf = load_conf(env)          # 그사이 자리를 바꿨을 수 있어 다시 읽는다
    conf["last"] = {"at": when.isoformat(), "fingerprint": fp, "files": len(files), "size": total, "results": results}
    save_conf(conf, env)
    return {"at": when.isoformat(), "skipped": skipped == len(results), "files": len(files), "size": total, "results": results}


def due(env=None, when=None) -> bool:
    """자동 백업을 할 때인가: 자리가 있고, 마지막 백업이 없거나 실패했거나 every_hours 가 지났다."""
    try:
        conf = load_conf(env)
    except BackupError:
        return False
    if not conf["places"]:
        return False
    last = conf.get("last") if isinstance(conf.get("last"), dict) else None
    if not last or not last.get("at"):
        return True
    if any(isinstance(r, dict) and not r.get("ok") for r in last.get("results") or []):
        return True
    if set(conf["places"]) - {r.get("place") for r in last.get("results") or [] if isinstance(r, dict)}:
        return True
    try:
        at = datetime.datetime.fromisoformat(last["at"])
    except (TypeError, ValueError):
        return True
    return (when or now_local()) - at >= datetime.timedelta(hours=conf["every_hours"])


def status(env=None, when=None) -> dict:
    """{"places": [{"place", "folder", "exists", "count", "newest"}], "every_hours", "last", "due"}. folder 는 백업이 쌓이는 자리. 파일 내용은 싣지 않는다."""
    conf = load_conf(env)
    places = []
    for place in conf["places"]:
        dest = _norm(place) / FOLDER
        zips = sorted(dest.glob(PREFIX + "*.zip")) if dest.is_dir() else []
        places.append({"place": place, "folder": str(dest), "exists": _norm(place).is_dir(), "count": len(zips),
                       "newest": str(zips[-1]) if zips else None})
    return {"places": places, "every_hours": conf["every_hours"], "last": conf.get("last"), "due": due(env, when)}


def restore(zip_path, target) -> dict:
    """백업을 비어 있는 새 폴더에 푼다. 지금 자료를 덮지 않는다. 푼 뒤 파일마다 지문을 다시 맞춘다."""
    check = verify(zip_path)
    if not check["ok"]:
        raise BackupError("bad_backup", "이 백업은 풀지 않는다: %s" % check["error"])
    target = _norm(target)
    if target.exists() and not target.is_dir():
        raise BackupError("not_dir", "폴더가 아니라 파일이 이미 있다: %s" % target)
    if target.exists() and any(target.iterdir()):
        raise BackupError("not_empty", "비어 있는 새 폴더에만 푼다(지금 자료를 덮지 않으려고): %s" % target)
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        listed = json.loads(z.read(LIST).decode("utf-8"))
        for f in listed["files"]:
            if not _safe_member(f["path"]):
                raise BackupError("bad_backup", "자리가 이상한 파일이 있다: %s" % f["path"])
            dest = (target / f["path"]).resolve()
            try:
                dest.relative_to(target)
            except ValueError:
                raise BackupError("bad_backup", "자리가 이상한 파일이 있다: %s" % f["path"])
            if dest == target:
                raise BackupError("bad_backup", "자리가 이상한 파일이 있다: %s" % f["path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(f["path"]) as src_fp, dest.open("wb") as dst_fp:
                for chunk in iter(lambda: src_fp.read(1 << 20), b""):
                    dst_fp.write(chunk)
            if _sha(dest) != f["sha256"]:
                raise BackupError("bad_restore", "푼 파일의 지문이 다르다: %s" % f["path"])
    return {"target": str(target), "files": len(listed["files"]), "made": listed.get("made")}


# ---------------------------------------------------------------- 명령

def _size(n) -> str:
    return "%.1fMB" % (n / 1048576) if n >= 1048576 else "%dKB" % max(1, n // 1024)


def _say_run(got) -> int:
    bad = 0
    for r in got["results"]:
        if r.get("skipped"):
            print("건너뜀  %s  (지난 백업과 내용이 같다: %s)" % (r["place"], pathlib.Path(r["file"]).name))
        elif r["ok"]:
            print("만듦    %s  (%s, 지문 확인함)" % (r["file"], _size(r["size"])))
        else:
            bad += 1
            print("실패    %s  %s" % (r["place"], r["error"]))
    print("담은 파일 %d개 · %s" % (got["files"], _size(got["size"])))
    return 1 if bad else 0


def main(argv=None) -> int:
    import osutil
    osutil.configure_utf8_stdio()
    ap = argparse.ArgumentParser(description="내 자료를 이 컴퓨터 안의 다른 폴더와 동기화 폴더(구글 드라이브 등)에 zip 으로 백업한다")
    ap.add_argument("what", nargs="?", default="run", choices=["run", "status", "add", "remove", "restore"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--force", action="store_true", help="지난 백업과 내용이 같아도 새로 만든다")
    ap.add_argument("--json", action="store_true", help="결과를 JSON 으로 찍는다")
    a = ap.parse_args(argv)
    try:
        if a.what == "restore":
            if len(a.args) != 2:
                print("멈춤: restore <zip> <새 폴더> 로 준다")
                return 1
            got = restore(a.args[0], a.args[1])
            print(json.dumps(got, ensure_ascii=False) if a.json else "풀었다: %s (파일 %d개, %s에 만든 백업). 지문을 모두 맞춰 봤다." % (got["target"], got["files"], got["made"]))
            return 0
        if a.what == "status":
            got = status()
            if a.json:
                print(json.dumps(got, ensure_ascii=False, indent=1))
                return 0
            if not got["places"]:
                print("백업 자리가 없다. %s backup add <폴더> 로 더한다" % vault.command())
            for p in got["places"]:
                print("자리 %s  %s  백업 %d개%s" % (p["folder"], "" if p["exists"] else "(폴더가 없다)", p["count"],
                                                ", 가장 새것 " + pathlib.Path(p["newest"]).name if p["newest"] else ""))
            last = got["last"]
            if last:
                ok = all(r.get("ok") for r in last.get("results") or [])
                print("마지막 백업 %s · %s · 파일 %s개" % (last.get("at"), "모두 됨" if ok else "실패가 있다", last.get("files")))
            print("다음 자동 백업: %s" % ("지금 할 때다" if got["due"] else "%d시간마다" % got["every_hours"]))
            return 0
        if a.what == "remove":
            if len(a.args) != 1:
                print("멈춤: remove <폴더> 로 준다")
                return 1
            conf = remove_place(a.args[0])
            print("백업 자리: %s" % (", ".join(conf["places"]) or "없음"))
            return 0
        root = vault.root()
        if a.what == "add":
            if len(a.args) != 1:
                print("멈춤: add <폴더> 로 준다")
                return 1
            conf = add_place(a.args[0], root)
            print("백업 자리: %s" % (", ".join(conf["places"]) or "없음"))
            return 0
        got = run(root, force=a.force)
        if a.json:
            print(json.dumps(got, ensure_ascii=False, indent=1))
            return 0 if all(r["ok"] for r in got["results"]) else 1
        return _say_run(got)
    except (BackupError, vault.VaultError) as e:
        print("멈춤: %s" % e.message)
        return 1


if __name__ == "__main__":
    sys.exit(main())

