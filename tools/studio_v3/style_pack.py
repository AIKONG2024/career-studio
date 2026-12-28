"""문체 예시 전용 캐시 설치 및 작업 상태. 개인 자료 DB와 독립적으로 관리한다."""
import io
import json
import os
import pathlib
import stat
import tempfile
import threading
import time
import unicodedata
import zipfile
import zlib

import doc_reference_schema
import osutil


PACK_DIR = "style_examples"
LK_MEMBER = "모범/정리/LK.jsonl"
QMETA_MEMBER = "분석/문항.jsonl"
GUIDE_MEMBER = "개인 학습용 안내 및 연결 방법.txt"
_MIB = 1024 * 1024
MAX_ZIP_BYTES = 96 * _MIB
MEMBER_LIMITS = {
    LK_MEMBER: 80 * _MIB,
    QMETA_MEMBER: 8 * _MIB,
    GUIDE_MEMBER: 128 * 1024,
}
OPTIONAL_MEMBER_LIMITS = doc_reference_schema.PACK_OPTIONAL_MEMBERS
DIRECTORIES = {"모범", "모범/정리", "분석"}
ACTIVE_PHASES = {"downloading", "installing", "indexing"}
_TRANSPORT_CODES = {"wrong", "wait", "off", "network", "damaged"}
_LOCK = threading.Lock()
_JOBS = {}


class PackError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _cache_is_safe(db):
    cache = pathlib.Path(db.cache_dir)
    # CareerDB.root 는 이미 resolve 된 경로다. 캐시 및 그 부모의 우회 경로를 막는다.
    try:
        return cache.is_dir() and cache.resolve() == cache
    except (OSError, RuntimeError):
        return False


def installed_root(db):
    """완전히 설치된 전용 폴더만 돌려준다. 심링크/부분 파일은 사용하지 않는다."""
    if not _cache_is_safe(db):
        return None
    root = db.cache_dir / PACK_DIR
    if root.is_symlink() or not root.is_dir():
        return None
    for directory in DIRECTORIES:
        path = root / directory
        if path.is_symlink() or not path.is_dir():
            return None
    for member, limit in MEMBER_LIMITS.items():
        path = root / member
        try:
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
                return None
        except OSError:
            return None
    return root


def _members(archive):
    found = {}
    seen = set()
    limits = {**MEMBER_LIMITS, **OPTIONAL_MEMBER_LIMITS}
    # 정해 둔 필수·선택 파일과 이를 담는 디렉터리만 받는다.
    for info in archive.infolist():
        name = unicodedata.normalize("NFC", info.orig_filename)
        is_dir = info.is_dir()
        key = name[:-1] if is_dir else name
        kind = stat.S_IFMT(info.external_attr >> 16)
        if key in seen or info.flag_bits & 1:
            raise PackError("damaged")
        seen.add(key)
        if is_dir:
            if key not in DIRECTORIES or kind not in (0, stat.S_IFDIR) or info.file_size != 0:
                raise PackError("damaged")
        else:
            if key not in limits or kind not in (0, stat.S_IFREG):
                raise PackError("damaged")
            if not 0 < info.file_size <= limits[key]:
                raise PackError("damaged")
            found[key] = info
    if not MEMBER_LIMITS.keys() <= found.keys():
        raise PackError("damaged")
    return found


def _scalar(value):
    return value is None or isinstance(value, (str, int))


def _validate_jsonl(path, corpus):
    """파일 손상과 소비자가 처리할 수 없는 레코드를 설치 전에 검출한다."""
    count = 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or not _scalar(row.get("id")):
                raise PackError("damaged")
            if corpus:
                parse = row.get("parse")
                questions = row.get("questions")
                if parse is not None and not isinstance(parse, dict):
                    raise PackError("damaged")
                if not _scalar(row.get("dup_key")) or (questions is not None and not isinstance(questions, list)):
                    raise PackError("damaged")
                for q in questions or []:
                    if not isinstance(q, dict) or not _scalar(q.get("no")):
                        raise PackError("damaged")
                    if any(q.get(k) is not None and not isinstance(q[k], str) for k in ("answer", "question")):
                        raise PackError("damaged")
                    if (parse or {}).get("confidence") == "높음" and 450 <= len((q.get("answer") or "").strip()) <= 1050:
                        if row.get("id") is None:
                            raise PackError("damaged")
                        count += 1
            else:
                types = row.get("q_types")
                if not _scalar(row.get("q_no")) or (types is not None and
                        (not isinstance(types, list) or any(not isinstance(t, str) for t in types))):
                    raise PackError("damaged")
                count += 1
    if not count:
        raise PackError("damaged")


def _validate_doc_jsonl(path, kind):
    from doc_reference_catalog import valid_record

    found = set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if not valid_record(row, kind) or row["item_key"] in found:
                raise PackError("damaged")
            # NaN, 무한대와 짝이 없는 surrogate는 JSON 응답으로 보낼 수 없다.
            json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8")
            found.add(row["item_key"])
    if not found:
        raise PackError("damaged")


def install(db, payload):
    """고정 멤버만 임시 폴더로 검증·복사하고, 완성 폴더를 한 번에 공개한다."""
    if not _cache_is_safe(db):
        raise PackError("storage")
    if installed_root(db):
        return
    target = db.cache_dir / PACK_DIR
    if target.exists() or target.is_symlink():
        raise PackError("storage")
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_ZIP_BYTES:
        raise PackError("damaged")
    try:
        with tempfile.TemporaryDirectory(prefix=".style-pack-", dir=db.cache_dir) as temp:
            stage = pathlib.Path(temp) / PACK_DIR
            stage.mkdir(mode=0o700)
            limits = {**MEMBER_LIMITS, **OPTIONAL_MEMBER_LIMITS}
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                for name, info in _members(archive).items():
                    path = stage / name
                    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    size = 0
                    with archive.open(info) as source, os.fdopen(
                        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                    ) as dest:
                        while True:
                            chunk = source.read(256 * 1024)
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > limits[name] or size > info.file_size:
                                raise PackError("damaged")
                            dest.write(chunk)
                        if size != info.file_size:
                            raise PackError("damaged")
                        dest.flush()
                        os.fsync(dest.fileno())
            _validate_jsonl(stage / LK_MEMBER, corpus=True)
            _validate_jsonl(stage / QMETA_MEMBER, corpus=False)
            for kind, name in doc_reference_schema.DOC_FILENAMES.items():
                path = stage / doc_reference_schema.CORPUS_DIR / name
                if path.is_file():
                    _validate_doc_jsonl(path, kind)
            # 완성된 다른 설치나 기존 수동 파일을 덮어쓰지 않는다. 동시 rename의
            # 경우에도 이미 공개된 비어 있지 않은 디렉터리는 교체할 수 없다.
            if installed_root(db):
                return
            if target.exists() or target.is_symlink() or not _cache_is_safe(db):
                raise PackError("storage")
            try:
                osutil.rename(stage, target)
            except OSError:
                if not installed_root(db):
                    raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, RuntimeError, EOFError, zlib.error):
        raise PackError("damaged") from None
    except OSError:
        raise PackError("storage") from None


def _download(password):
    # 다운로드 모듈은 승인 동작으로 이 함수에 진입한 때만 로드한다.
    import style_transport
    try:
        return style_transport.download(password)
    except style_transport.DownloadError as exc:
        code = exc.code
        raise PackError(code if code in _TRANSPORT_CODES else "network") from None


def _set_phase(key, phase, code=""):
    with _LOCK:
        job = _JOBS[key]
        job.update(phase=phase, code=code)
        if phase not in ACTIVE_PHASES:
            job["ended"] = time.monotonic()


def _status_locked(db):
    job = _JOBS.get(db.cache_dir)
    if job is None:
        return {"phase": "idle", "code": "", "elapsed": 0, "job": 0}
    end = job.get("ended", time.monotonic())
    return {
        "phase": job["phase"], "code": job["code"],
        "elapsed": max(0, int(end - job["started"])), "job": job["job"],
    }


def status(db):
    with _LOCK:
        return _status_locked(db)


def _run(db, password, prepare, download_needed):
    key = db.cache_dir
    try:
        if download_needed:
            try:
                payload = _download(password)
            finally:
                del password
            _set_phase(key, "installing")
            try:
                install(db, payload)
            finally:
                del payload
        _set_phase(key, "indexing")
        prepare()
        _set_phase(key, "ready")
    except PackError as exc:
        _set_phase(key, "error", exc.code)
    except Exception:
        # 다운로드 라이브러리/파일/색인 오류 원문에는 비밀번호나 경로가 들어갈 수 있다.
        # 예외를 서버 로그나 응답으로 넘기지 않는다.
        _set_phase(key, "error", "network" if status(db)["phase"] == "downloading" else "storage")


def start(db, password, prepare, corpus_available=False):
    """요청 한 번으로 시작하고, 진행 상태는 비밀번호 없는 GET 으로 확인한다."""
    key = db.cache_dir
    with _LOCK:
        previous = _status_locked(db)
        if previous["phase"] in ACTIVE_PHASES:
            return previous
        download_needed = not (corpus_available or installed_root(db))
        error = ""
        if download_needed and (not isinstance(password, str) or not password.strip() or len(password) > 64):
            error = "password"
        elif download_needed and (not _cache_is_safe(db) or
                                  (db.cache_dir / PACK_DIR).exists() or (db.cache_dir / PACK_DIR).is_symlink()):
            error = "storage"
        if error:
            now = time.monotonic()
            _JOBS[key] = {"phase": "error", "code": error, "started": now, "ended": now, "job": previous["job"] + 1}
            return _status_locked(db)
        _JOBS[key] = {
            "phase": "downloading" if download_needed else "indexing",
            "code": "", "started": time.monotonic(), "job": previous["job"] + 1,
        }
        try:
            threading.Thread(
                target=_run, args=(db, password if download_needed else None, prepare, download_needed),
                name="style-pack", daemon=True
            ).start()
        except Exception:
            _JOBS[key].update(phase="error", code="storage", ended=time.monotonic())
        return _status_locked(db)
