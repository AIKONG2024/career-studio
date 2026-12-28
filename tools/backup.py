#!/usr/bin/env python3
"""백업: 내 자료를 이 Mac 안의 다른 폴더와 구글 드라이브 같은 동기화 폴더에 zip 한 벌씩 남긴다(사용자 발언 T53, 약속 1-2).

담는 것: 내 자료 폴더(금고)의 경험, 작성, 대상, 증빙, 넣는 곳, 휴지통(고친 기록 .기록/ 도 함께), 금고 표시,
그리고 커리어 스튜디오 자료(career_db/career.db · career_db/files/ 와 스튜디오/ 의 settings.json · projects/ · applications/ · activity.json).
엔진 폴더가 곧 내 자료 폴더면(git 으로 받아 한 폴더에 섞어 둔 때) 결정/ 과 약속 문서 둘(자소서_약속.md, 자소서_약속_사용자발언.md)도 담는다.
담지 않는 것: 남의 합격 자소서(모범/)와 그 분석(분석/, index/), 조사 원문(sources/, career_db/raw_intel/),
다시 만들 수 있거나 임시인 스튜디오 파일(career_db/cache/, career_db/sessions/, career_db/server.log, -journal, -wal, -shm, 스튜디오/sessions/),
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
  - career_db/career.db 는 실행 중인 서버가 쓰고 있을 수 있으므로 읽기 전용으로 열어 sqlite3 Connection.backup 으로 임시 사본을 뜬 뒤 담는다. 사본을 뜨지 못하면 실패로 적는다.
  - 쓰는 동안은 .part 이름으로 쓰고, 다 쓴 뒤 이름을 바꾸고, 다시 열어 모든 파일의 지문을 맞춰 본다. 틀리면 실패로 적는다.
  - 내 자료 폴더 안에는 백업을 두지 않는다(백업이 백업 속에 들어가지 않게).
  - 백업을 지우지 않는다. 오래된 것을 솎는 일은 사용자가 정한다(되돌리기 전 사본만 최근 3벌을 남기고 솎는다).
  - 파일 내용은 찍지 않는다. 자리, 파일 수, 크기만 찍는다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import osutil  # noqa: E402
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
# - STUDIO_DB(career_db/career.db): 쓰는 중일 수 있는 SQLite 이므로 읽기 전용으로 열어 sqlite3 Connection.backup 으로 임시 사본을 뜬 뒤 담는다(-journal · -wal · -shm 제외. -wal · -shm 은 0.2.5 까지의 판이 남긴다).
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
    osutil.replace(tmp, p)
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


def sync_service(path, env=None, platform=None):
    """path 가 동기화되는 폴더 안이면 그 이름, 아니거나 확실하지 않으면 None.

    화면이 내 자료 폴더를 두고 알릴 때 쓴다. 틀린 알림이 더 나쁘므로 확실한 것만 본다(폴더 이름이 남아 있다는 것만으로는
    알리지 않는다). 윈도우의 OneDrive 는 켜져 있을 때 있는 환경 변수로, Mac 은 시스템이 정한 자리로 안다.
    """
    env_map = os.environ if env is None else env
    plat = platform or sys.platform
    target = _norm(path)

    def under(base) -> bool:
        a = os.path.normcase(str(target))
        b = os.path.normcase(str(_norm(base))).rstrip(os.sep)
        return a == b or a.startswith(b + os.sep)

    if plat.startswith("win"):
        for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            val = (env_map.get(key) or "").strip()
            if val and under(val):
                return "OneDrive"
    elif plat == "darwin":
        home = pathlib.Path(env_map.get("HOME") or pathlib.Path.home())
        if under(home / "Library" / "Mobile Documents"):
            return "iCloud"
        if under(home / "Library" / "CloudStorage"):
            return "클라우드"
        # iCloud 의 '데스크탑 및 문서' 를 켜면 iCloud Drive 안의 Documents 가 ~/Documents 와 같은 폴더가 된다
        cloud_docs = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "Documents"
        try:
            same = os.path.samefile(cloud_docs, home / "Documents")
        except OSError:
            same = False
        if same and under(home / "Documents"):
            return "iCloud"
    return None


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
        # 101 = SQLITE_DONE. 다 뜬 뒤에 시간이 지난 것은 잠긴 것이 아니다(느린 디스크의 큰 DB)
        if status != 101 and time.monotonic() > deadline:
            raise BackupError("db_backup", "커리어 스튜디오 DB가 잠겨 사본을 뜨지 못했다(%s)" % src_path.name)

    try:
        src = sqlite3.connect(uri, uri=True, timeout=wait)
        try:
            src.execute("SELECT 1 FROM sqlite_master LIMIT 1;").fetchone()
        except sqlite3.OperationalError as e:
            if "readonly" not in str(e).lower():
                raise
            # 쓰던 중에 죽으면 journal 이 남는다. 읽기 전용 연결은 되돌리지 못하므로, 여느 때 여는 것처럼
            # 한 번 쓰기로 열어 SQLite 가 되돌리게 한 뒤 다시 읽는다(내용을 고치는 것이 아니다)
            src.close()
            rw = sqlite3.connect(src_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=wait)
            try:
                rw.execute("SELECT 1 FROM sqlite_master LIMIT 1;").fetchone()
            finally:
                rw.close()
            src = sqlite3.connect(uri, uri=True, timeout=wait)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dst = sqlite3.connect(str(dst_path))
        # 한 번에 다 뜬다. 나눠 뜨면 되돌리기 저널에서는 사이에 저장이 낄 때마다 처음부터 다시 떠서,
        # 저장이 잇따르면 끝나지 않는다. 뜨는 동안(수십 MB 에 1초 안쪽) 저장은 busy_timeout 으로 기다린다
        src.backup(dst, progress=_guard, sleep=0.05)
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


def collect(root, engine=vault.ENGINE, tmp_dir=None, with_db=True) -> list:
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
    if with_db and db_path.is_file() and not db_path.is_symlink():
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
        osutil.replace(part, final)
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


# ---------------------------------------------------------------- 같은 자리에 되돌리기
#
# 지키는 것: 지금 자료의 사본을 먼저 만들고 지문을 맞춘 뒤에만 바꾼다. 바꾸는 동안에는 '바꾸는 중' 표(journal)를 남기고,
# 실패하거나 꺼지면 그 사본으로 원래대로 돌린다(recover). DB 는 파일을 바꿔치지 않고 SQLite 백업 기능으로 지금 DB 에 붓는다.
# 백업에 없는 파일은 지우지 않는다.

WORK = "career_db/.restore"                  # 임시 자리(풀어 놓은 것, 올린 파일, 표). 백업에 담지 않는다
COPIES = "career_db/되돌리기 전"              # 되돌리기 전 자료의 사본. 백업에 담지 않는다
EPOCH = "career_db/data_epoch"               # 되돌릴 때마다 바뀐다. 예전 화면의 저장을 막는 데 쓴다
DAMAGED = "career_db/깨진 자료"              # 깨진 자료 파일을 바이트 그대로 둔다. 여기 것은 어떤 길로도 지우지 않는다
SIDECARS = ("-journal", "-wal", "-shm")
_DAMAGE_WORDS = ("not a database", "malformed")     # SQLite 의 NOTADB · CORRUPT. 파이썬 3.9 에는 오류 번호가 없다
KEEP_COPIES = 3
MAX_ENTRIES = 100000
MAX_TOTAL = 20 * 1024 ** 3
MAX_MANIFEST = 32 * 1024 ** 2
BOMB_FLOOR = 200 * 1024 ** 2                 # 풀면 이보다 크면서 압축비가 BOMB_RATIO 를 넘으면 받지 않는다
BOMB_RATIO = 200
_WIN_BAD = re.compile(r'[<>:"|?*\x00-\x1f]|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', re.I)


def _bad(message, code="bad_backup"):
    return BackupError(code, message)


def _key(rel: str) -> str:
    return unicodedata.normalize("NFC", rel).casefold()


def read_manifest(zip_path) -> dict:
    """zip 을 풀지 않고 짜임만 본다. 남의 zip, 이상한 자리, 압축 폭탄, 목록에 없는 파일은 여기서 막는다."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            infos = z.infolist()
            if len(infos) > MAX_ENTRIES:
                raise _bad("파일이 너무 많은 압축이에요.")
            seen = {}
            for i in infos:
                if _key(i.filename) in seen:
                    raise _bad("같은 이름의 파일이 두 번 들어 있어요.")
                seen[_key(i.filename)] = i
                if (i.external_attr >> 16) & 0o170000 == 0o120000 or i.flag_bits & 1 \
                        or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise _bad("이 프로그램이 만든 백업이 아니에요.")
            names = {i.filename: i for i in infos}
            if LIST not in names or names[LIST].file_size > MAX_MANIFEST:
                raise _bad("커리어 스튜디오의 백업이 아니에요(백업 목록이 없어요).")
            meta = json.loads(z.read(LIST).decode("utf-8"))
    except (OSError, ValueError, KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error):
        raise _bad("압축을 열지 못했어요. 파일이 깨졌거나 다 받아지지 않았을 수 있어요.")
    if not isinstance(meta, dict) or meta.get("kind") != KIND or not isinstance(meta.get("files"), list):
        raise _bad("커리어 스튜디오의 백업이 아니에요.")
    if not isinstance(meta.get("version"), int) or meta["version"] > VERSION:
        raise _bad("더 새 판에서 만든 백업이에요. 먼저 업데이트해 주세요.", "newer")
    listed, total = set(), 0
    for f in meta["files"]:
        if not (isinstance(f, dict) and isinstance(f.get("path"), str) and isinstance(f.get("size"), int)
                and isinstance(f.get("sha256"), str)) or not _safe_member(f["path"]):
            raise _bad("자리가 이상한 파일이 들어 있어요.")
        parts = f["path"].split("/")
        if any(x in SKIP_NAMES for x in parts) or f["path"].endswith(SKIP_SUFFIX):
            raise _bad("백업에 들어갈 수 없는 파일이 있어요.")
        if os.name == "nt" and any(_WIN_BAD.search(x) for x in parts):
            raise _bad("이 컴퓨터에서 만들 수 없는 이름의 파일이 있어요: %s" % parts[-1])
        info = names.get(f["path"])
        if info is None or info.file_size != f["size"] or f["path"] in listed:
            raise _bad("백업 목록과 압축 안의 파일이 서로 달라요.")
        listed.add(f["path"])
        total += f["size"]
    if set(names) - listed - {LIST}:
        raise _bad("백업 목록에 없는 파일이 들어 있어요.")
    packed = sum(i.compress_size for i in infos)
    if total > MAX_TOTAL or (total > BOMB_FLOOR and total > BOMB_RATIO * max(1, packed)):
        raise _bad("풀면 지나치게 커지는 압축이에요.")
    return meta


def _under(rel: str, name: str) -> bool:
    return rel == name or rel.startswith(name + "/")


def restore_kind(rel: str, studio_only: bool) -> str:
    """백업 속 자리 하나를 'take'(되돌린다) · 'leave'(손대지 않는다)로 가른다. 백업 범위 밖이면 BackupError."""
    n = unicodedata.normalize("NFC", rel)
    if n == STUDIO_DB or any(_under(n, s) for s in STUDIO_EXTRA):
        return "take"
    if any(_under(n, s) for s in vault.MOVABLE) or n in VAULT_EXTRA:
        return "leave" if studio_only else "take"
    if any(_under(n, s) for s in ENGINE_EXTRA):
        return "leave"
    raise _bad("백업에 들어갈 수 없는 파일이 있어요: %s" % n.split("/")[0])


def is_damage_error(exc) -> bool:
    return isinstance(exc, sqlite3.DatabaseError) and any(w in str(exc).lower() for w in _DAMAGE_WORDS)


def _probe_once(path: pathlib.Path) -> str:
    conn = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=2)   # rw: 남은 journal 은 SQLite 가 되돌린다
        if conn.execute("PRAGMA quick_check(3)").fetchall() != [("ok",)]:
            return "damaged"
        return "ok" if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone() else "empty"
    except sqlite3.Error as e:
        return "damaged" if is_damage_error(e) else "unknown"      # 잠김 · 권한 · 디스크 오류는 깨짐이 아니다
    finally:
        if conn is not None:
            conn.close()


def db_state(path, max_schema=None) -> str:
    """'ok' · 'empty'(0바이트이거나 표가 없음) · 'damaged'(두 번 다 깨짐) · 'newer' · 'missing' · 'unknown'."""
    path = pathlib.Path(path)
    try:
        if not path.is_file():
            return "missing"
        with path.open("rb") as f:
            head = f.read(100)
    except OSError:
        return "unknown"
    if max_schema is not None and head[:16] == b"SQLite format 3\x00" and int.from_bytes(head[60:64], "big") > max_schema:
        return "newer"                                              # 더 새 판의 자료는 건드리지 않는다
    state = _probe_once(path)
    return _probe_once(path) if state == "damaged" else state


def new_damaged_dir(root) -> pathlib.Path:
    base = pathlib.Path(root) / DAMAGED
    stamp = now_local().strftime("%Y%m%d-%H%M%S")
    d, n = base / stamp, 2
    while d.exists():
        d, n = base / ("%s-%d" % (stamp, n)), n + 1
    return d


def db_files(root) -> list:
    """지금 있는 DB 와 곁 파일. 곁 파일이 먼저다."""
    db = pathlib.Path(root) / STUDIO_DB
    return [p for p in [db.with_name(db.name + s) for s in SIDECARS] + [db] if p.is_file()]


def copy_aside(root) -> pathlib.Path:
    """DB 와 곁 파일을 바이트 그대로 베끼고 지문을 맞춘다. 원본은 그대로 둔다."""
    folder = new_damaged_dir(root)
    folder.mkdir(parents=True)
    for p in db_files(root):
        dest = folder / p.name
        with p.open("rb") as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
            out.flush()
            os.fsync(out.fileno())
        if _sha(dest) != _sha(p):
            raise BackupError("no_copy", "깨진 자료 파일을 그대로 옮겨 두지 못해 시작하지 않았어요.")
    return folder


def checked_state(root, max_schema=None):
    """(db_state, 살펴보기 전에 떠 둔 자리 또는 None). 곁 파일이 있으면 SQLite 가 열면서 바꿀 수 있어 먼저 베껴 둔다."""
    db = pathlib.Path(root) / STUDIO_DB
    saved = None
    if any(p != db and p.stat().st_size for p in db_files(root)):
        try:
            saved = copy_aside(root)
        except (OSError, BackupError):
            pass                                                    # 다른 프로그램이 쓰는 중. 상태는 아래에서 본다
    state = db_state(db, max_schema)
    if saved and state != "damaged" and state != "empty":
        shutil.rmtree(saved, ignore_errors=True)                    # 멀쩡한 자료의 사본일 뿐이다
        saved = None
    return state, saved


def _put_back_raw(root: pathlib.Path, folder: pathlib.Path) -> None:
    """되돌리기 전의 깨진 파일을 다시 놓는다. 베껴 놓으므로 보관한 것은 남는다."""
    db = root / STUDIO_DB
    for s in SIDECARS:                                              # 지금 있는 곁 파일은 끊긴 되돌리기의 것이다
        side = db.with_name(db.name + s)
        if side.is_file():
            side.unlink()
    for p in sorted(folder.iterdir(), key=lambda p: p.name != db.name):
        if p.is_file() and p.name.startswith(db.name):
            tmp = root / WORK / "raw.part"
            shutil.copyfile(p, tmp)
            osutil.replace(tmp, db.with_name(p.name))


def db_info(db_path) -> dict:
    """{"sources", "targets", "schema"}. 없는 표는 0."""
    conn = sqlite3.connect(pathlib.Path(db_path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        out = {t: conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] if t in have else 0 for t in ("sources", "targets")}
        out["schema"] = conn.execute("PRAGMA user_version").fetchone()[0]
        return out
    except sqlite3.Error:
        raise _bad("백업 속 자료 파일(career.db)이 깨져 있어요.")
    finally:
        conn.close()


def _extract(z, rel, dest: pathlib.Path, size: int, sha: str) -> None:
    """한 파일을 흘려 풀며 크기와 지문을 맞춘다(메모리에 통째로 올리지 않는다)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    h, got = hashlib.sha256(), 0
    try:
        with z.open(rel) as src, dest.open("wb") as out:
            for chunk in iter(lambda: src.read(1 << 20), b""):
                got += len(chunk)
                if got > size:
                    raise _bad("압축 속 파일이 적힌 크기보다 커요.")
                h.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
    except (zipfile.BadZipFile, zlib.error, EOFError):
        raise _bad("압축 속 파일이 깨졌어요.")
    if got != size or h.hexdigest() != sha:
        raise _bad("압축 속 파일의 지문이 달라요.")


def backup_info(zip_path) -> dict:
    """목록 한 줄에 보일 것: 만든 때, 소스와 지원할 곳의 수, 크기."""
    meta = read_manifest(zip_path)
    out = {"made": meta.get("made"), "size": pathlib.Path(zip_path).stat().st_size, "files": len(meta["files"]),
           "sources": None, "targets": None, "schema": None}
    db = next((f for f in meta["files"] if f["path"] == STUDIO_DB), None)
    if db:
        with tempfile.TemporaryDirectory(prefix="jaso-restore-") as td, zipfile.ZipFile(zip_path) as z:
            p = pathlib.Path(td) / "career.db"
            _extract(z, STUDIO_DB, p, db["size"], db["sha256"])
            out.update(db_info(p))
    return out


def _write_json(path: pathlib.Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    osutil.replace(tmp, path)
    if os.name != "nt":
        fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def read_epoch(root) -> str:
    try:
        return (pathlib.Path(root) / EPOCH).read_text(encoding="utf-8").strip() or "0"
    except OSError:
        return "0"


def _new_epoch(root) -> None:
    _write_json(pathlib.Path(root) / EPOCH, secrets.token_hex(12))


def _pour(src_db: pathlib.Path, dst_db: pathlib.Path, timeout: float = 15.0) -> None:
    """src_db 의 내용을 지금 DB 에 붓는다. SQLite 백업은 한 거래라 다 되거나 안 된다."""
    deadline = time.monotonic() + timeout

    def guard(status, remaining, total):
        if remaining and time.monotonic() > deadline:
            raise BackupError("db_busy", "다른 프로그램이 자료 파일을 쓰고 있어요. 잠시 뒤에 다시 해 주세요.")

    dst_db.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_db))
    dst = sqlite3.connect(str(dst_db), timeout=timeout)
    try:
        want = dst.execute("PRAGMA page_size").fetchone()[0]
        if src.execute("PRAGMA page_size").fetchone()[0] != want:        # 예전 판의 WAL 인 DB 에는 페이지 크기가 같아야 부을 수 있다
            src.execute("PRAGMA journal_mode=DELETE")
            src.execute("PRAGMA page_size=%d" % want)
            src.execute("VACUUM")
        src.backup(dst, progress=guard, sleep=0.1)
        dst.execute("PRAGMA journal_mode=TRUNCATE")       # 예전 판의 백업은 WAL 표시를 담고 있다. db.py 의 저널 방식으로 맞춘다
    finally:
        dst.close()
        src.close()


def _inside_root(root: pathlib.Path, rel: str) -> pathlib.Path:
    dest = root / rel
    if dest.is_symlink() or dest.is_dir() or not vault.inside(dest.parent.resolve(), root):
        raise BackupError("blocked", "이 자리에는 넣을 수 없어요(바로 가기나 폴더가 있어요): %s" % rel)
    for parent in dest.parents:
        if parent == root:
            break
        if parent.exists() and not parent.is_dir():
            raise BackupError("blocked", "폴더가 있어야 할 자리에 파일이 있어요: %s" % rel)
    return dest


def _clear_work(root: pathlib.Path) -> None:
    work = root / WORK
    shutil.rmtree(work / "stage", ignore_errors=True)
    shutil.rmtree(work / "undo", ignore_errors=True)
    for p in (work / "journal.json",):
        if p.exists():
            p.unlink()


def _roll_back(root: pathlib.Path, journal: dict) -> None:
    """'바꾸는 중' 표를 보고 되돌리기 전 사본으로 원래대로 돌린다. 여러 번 해도 결과가 같다."""
    copy = root / COPIES / journal["copy"]
    meta = read_manifest(copy)
    by_key = {_key(f["path"]): f for f in meta["files"]}
    undo = root / WORK / "undo"
    with zipfile.ZipFile(copy) as z:
        for rel in journal["replaced"]:
            f = by_key[_key(rel)]
            dest = root / rel
            if dest.is_file() and dest.stat().st_size == f["size"] and _sha(dest) == f["sha256"]:
                continue                                  # 아직 바꾸지 않은 파일은 건드리지 않는다(잠긴 파일일 수 있다)
            _extract(z, f["path"], undo / "file", f["size"], f["sha256"])
            osutil.replace(undo / "file", dest)
        for rel in journal["added"]:
            if (root / rel).is_file():
                (root / rel).unlink()
        if journal["db"] and journal.get("raw"):
            _put_back_raw(root, root / DAMAGED / journal["raw"])
        elif journal["db"]:
            f = by_key.get(_key(STUDIO_DB))
            if f:
                _extract(z, f["path"], undo / "career.db", f["size"], f["sha256"])
                _pour(undo / "career.db", root / STUDIO_DB)


def recover(root) -> bool:
    """되돌리다 꺼진 자리를 원래대로 돌린다. 서버가 DB 를 열기 전에 부른다. 원래대로 돌렸으면 True."""
    root = _norm(root)
    work = root / WORK
    if not work.is_dir():
        return False
    with osutil.file_lock(work / "lock"):
        journal_file = work / "journal.json"
        rolled = False
        if journal_file.is_file():
            journal = json.loads(journal_file.read_text(encoding="utf-8"))
            if journal.get("phase") != "done":
                _roll_back(root, journal)
                rolled = True
        _clear_work(root)
    return rolled


def list_copies(root) -> list:
    d = pathlib.Path(root) / COPIES
    return sorted(d.glob(PREFIX + "*.zip"), key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True) if d.is_dir() else []


def restore_here(root, zip_path, engine=vault.ENGINE, upgrade_db=None, max_schema=None, step=None) -> dict:
    """백업을 지금 자료 자리에 되돌린다.
    upgrade_db(폴더): 풀어 둔 예전 판 DB 를 그 자리에서 지금 판으로 올린다. step(이름): 시험이 단계마다 끊어 보는 자리."""
    step = step or (lambda name: None)
    root, zip_path = _norm(root), pathlib.Path(zip_path).resolve()
    studio_only = root == _norm(engine)
    recover(root)
    meta = read_manifest(zip_path)
    take = [f for f in meta["files"] if restore_kind(f["path"], studio_only) == "take"]
    left = sorted({f["path"].split("/")[0] for f in meta["files"] if restore_kind(f["path"], studio_only) == "leave"})
    if not take:
        raise _bad("이 백업에는 되돌릴 자료가 없어요.")
    work, stage = root / WORK, root / WORK / "stage"
    with osutil.file_lock(work / "lock"):
        try:
            _clear_work(root)
            need = sum(f["size"] for f in take)
            now_size = sum(p.stat().st_size for n in items(root, engine) for p in
                           ([root / n] if (root / n).is_file() else (root / n).rglob("*")) if p.is_file())
            if shutil.disk_usage(str(root)).free < need * 1.1 + now_size + 64 * 1024 ** 2:
                raise BackupError("no_space", "디스크의 남은 자리가 모자라요. 비운 뒤에 다시 해 주세요.")
            with zipfile.ZipFile(zip_path) as z:
                for f in take:
                    _extract(z, f["path"], stage / f["path"], f["size"], f["sha256"])
                    step("extract")
            staged_db = stage / STUDIO_DB
            if staged_db.is_file():
                info = db_info(staged_db)
                if max_schema is not None and info["schema"] > max_schema:
                    raise BackupError("newer", "더 새 판에서 만든 백업이에요. 먼저 업데이트해 주세요.")
                if upgrade_db:
                    upgrade_db(stage)
            added, replaced, same = [], [], 0
            for f in take:
                if f["path"] == STUDIO_DB:
                    continue
                dest = _inside_root(root, f["path"])
                if not dest.exists():
                    added.append(f["path"])
                elif dest.stat().st_size == f["size"] and _sha(dest) == f["sha256"]:
                    same += 1
                else:
                    replaced.append(f["path"])
            step("staged")

            # 지금 DB 가 깨져 있으면 사본을 뜰 수 없다. 바이트 그대로 베껴 두고 새 파일에 되돌린다
            raw = None
            if db_state(root / STUDIO_DB, max_schema) == "damaged":
                raw = copy_aside(root)
                step("raw")

            # 지금 자료의 사본. 지문까지 맞지 않으면 시작하지 않는다
            when = now_local()
            with tempfile.TemporaryDirectory(prefix="snap-", dir=str(work)) as td:
                files = collect(root, engine, tmp_dir=pathlib.Path(td), with_db=not raw)
                copy = _write_zip(root / COPIES, when.strftime("%Y%m%d-%H%M%S"), files,
                                  {"kind": KIND, "version": VERSION, "made": when.isoformat(), "from": root.name,
                                   "fingerprint": fingerprint(files), "before_restore": True})
            check = verify(copy)
            if not check["ok"]:
                raise BackupError("no_copy", "지금 자료의 사본을 만들지 못해 시작하지 않았어요.")
            step("copied")

            journal = {"phase": "applying", "copy": copy.name, "added": added, "replaced": replaced,
                       "db": staged_db.is_file(), "raw": raw.name if raw else None}
            _write_json(work / "journal.json", journal)
            step("journal")
            try:
                _new_epoch(root)                      # 바꾸기 전에 올려 둔다. 도중에 꺼져도 예전 화면이 덮지 못한다
                for rel in added + replaced:
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    osutil.replace(stage / rel, root / rel)
                    step("file")
                step("files_done")
                if journal["db"] and raw:
                    for side in db_files(root):               # 깨진 파일의 곁 파일은 raw 에 있다
                        if side.name != staged_db.name:
                            side.unlink()
                    osutil.replace(staged_db, root / STUDIO_DB)
                elif journal["db"]:
                    _pour(staged_db, root / STUDIO_DB)
                step("db")
                _write_json(work / "journal.json", dict(journal, phase="done"))
            except Exception:
                _roll_back(root, journal)             # 다시 실패하면 표가 남아, 다음에 열 때 이어서 돌린다
                _clear_work(root)
                raise
            step("done")
            for old in [] if raw else list_copies(root)[KEEP_COPIES:]:      # 이번 사본에 DB 가 없으면 예전 것을 남긴다
                if old != copy and old != zip_path:
                    old.unlink()
            _clear_work(root)
        except Exception:
            shutil.rmtree(stage, ignore_errors=True)
            raise
    return {"files_added": len(added), "files_replaced": len(replaced), "files_same": same, "db": staged_db.name if journal["db"] else None,
            "left": left, "studio_only": studio_only, "copy": copy.name, "damaged_kept": raw.name if raw else None, "made": meta.get("made")}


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

