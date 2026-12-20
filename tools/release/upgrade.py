"""설치본 전용. 사용자가 요청한 때만 정해진 GitHub 저장소에서 프로그램을 받는다."""
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import ssl
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import vault

ROOT = Path(__file__).resolve().parents[2]
CHANNEL = "tools/release/channel/version.json"
LIMIT = 20 * 1024 * 1024
REPO = "AIKONG2024/career-studio"
LOCK = threading.Lock()
REQUIRED = {CHANNEL, "installed.toml", "tools/release/launch.py", "tools/release/upgrade.py",
            "tools/studio_v3/server.py", "tools/studio_v3/web/dist/index.html"}


class UpdateError(ValueError):
    pass


def version(v):
    if not isinstance(v, str) or not re.fullmatch(r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", v):
        raise UpdateError("올바른 판 번호를 확인할 수 없어요.")
    return tuple(map(int, v.split(".")))


def channel(root):
    c = json.loads((root / CHANNEL).read_text(encoding="utf-8"))
    if not isinstance(c, dict) or c.get("repo") != REPO:
        raise UpdateError("배포 저장소를 확인할 수 없어요.")
    version(c.get("version"))
    return c["version"]


def store(base):
    key = hashlib.sha256(str(base.resolve()).encode()).hexdigest()[:20]
    return vault.config_dir() / "studio-versions" / key


_RELEASES = "https://github.com/" + REPO + "/releases/"
_ASSET_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com",
                "github-releases.githubusercontent.com"}


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub의 같은 저장소와 배포 파일 전용 HTTPS 주소만 허용한다."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urllib.parse.urlsplit(newurl)
        if dest.scheme != "https" or not (
                dest.netloc in _ASSET_HOSTS
                or (dest.netloc == "github.com" and re.fullmatch(
                    "/" + re.escape(REPO) + r"/releases/download/v[0-9]+\.[0-9]+\.[0-9]+/studio\.json", dest.path))):
            raise UpdateError("업데이트 파일의 다운로드 주소가 예상과 달라 중단했어요.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_release(asset, limit):
    # 브라우저 프로필, GitHub 인증, 로컬 작업 자료 없이 공개된 두 파일만 읽는다.
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    client = urllib.request.build_opener(
        _ReleaseRedirect(), urllib.request.HTTPSHandler(context=context))
    req = urllib.request.Request(_RELEASES + asset, headers={"User-Agent": "Career-Studio-Updater",
                                                           "Accept": "application/octet-stream"})
    with client.open(req, timeout=30) as response:
        if response.status != 200 or response.headers.get_content_type() == "text/html":
            raise UpdateError("업데이트 파일 대신 다른 응답이 왔어요. 잠시 뒤 다시 확인해 주세요.")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > limit):
            raise UpdateError("업데이트 파일 크기가 허용 범위를 벗어났어요.")
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise UpdateError("업데이트 파일이 허용 크기를 넘었어요.")
        if not raw or (length is not None and len(raw) != int(length)):
            raise http.client.IncompleteRead(b"")
        return raw


def _bytes(asset, limit):
    if asset == "latest/download/studio.json":
        stage = "버전 정보"
    elif re.fullmatch(r"download/v[0-9]+\.[0-9]+\.[0-9]+/studio-engine\.zip", asset):
        stage = "프로그램 파일"
    else:
        raise UpdateError("지정된 업데이트 파일만 요청할 수 있어요.")
    for attempt in range(2):
        try:
            return _read_release(asset, limit)
        except urllib.error.HTTPError as exc:
            exc.close()
            status = exc.code
            if status == 429:
                raise UpdateError("GitHub 요청이 많아요(429). 잠시 뒤 다시 확인해 주세요.") from None
            message = f"{stage} 요청에 GitHub가 오류를 보냈어요({status}). 배포 페이지를 확인해 주세요."
            retry = status in (408, 500, 502, 503, 504)
            reason = str(status)
        except (OSError, http.client.HTTPException) as exc:
            failed = getattr(exc, "reason", exc)
            if isinstance(failed, ssl.SSLError):
                raise UpdateError(f"{stage} 연결의 보안 인증서를 확인할 수 없어요. 기존 판을 유지해요.") from None
            timed_out = isinstance(failed, TimeoutError)
            reason = "timeout" if timed_out else "network"
            message = (f"{stage} 요청 시간이 초과됐어요. 잠시 뒤 다시 확인해 주세요." if timed_out
                       else f"{stage} 전송 중 연결이 끊겼어요. 인터넷 연결을 확인해 주세요.")
            retry = True
        # 서명된 임시 주소나 응답 본문은 기록하지 않는다.
        print(f"[업데이트] {stage} 시도 {attempt + 1} {reason}", file=sys.stderr)
        if attempt or not retry:
            raise UpdateError(message)
        time.sleep(1)


def _metadata(v):
    if not isinstance(v, dict) or v.get("repo") != REPO or v.get("format") != 1:
        raise UpdateError("업데이트 정보가 올바르지 않아요.")
    version(v.get("version"))
    if not re.fullmatch("[a-f0-9]{64}", str(v.get("sha256", ""))) or type(v.get("size")) is not int or not 0 < v["size"] <= LIMIT:
        raise UpdateError("파일 크기나 지문을 확인할 수 없어요.")
    return v


def _unpack(blob, out, meta):
    if len(blob) != meta["size"] or hashlib.sha256(blob).hexdigest() != meta["sha256"]:
        raise UpdateError("받은 파일이 배포본과 달라요. 기존 판을 유지해요.")
    names = set()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries = z.infolist()
        if len(entries) > 2000 or sum(f.file_size for f in entries) > 80 * 1024 * 1024:
            raise UpdateError("업데이트 파일이 너무 커요.")
        for f in entries:
            name = unicodedata.normalize("NFC", f.filename)
            parts = name.split("/")
            kind = stat.S_IFMT(f.external_attr >> 16)
            if (kind not in (0, stat.S_IFREG) or name.casefold() in names
                    or any(not x or x in (".", "..") or x.endswith((" ", ".")) or "\\" in x or ":" in x
                           or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", x) for x in parts)
                    or not (name == "installed.toml" or name.startswith(("tools/", "방법/")))):
                raise UpdateError("업데이트에 잘못된 파일이 들어 있어요.")
            names.add(name.casefold())
            dest = out.joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream, z.open(f) as source:
                shutil.copyfileobj(source, stream)
    if not REQUIRED.issubset(names) or channel(out) != meta["version"]:
        raise UpdateError("프로그램 파일이 빠졌거나 판 번호가 맞지 않아요.")


def _pointer(base):
    try:
        return _metadata(json.loads((store(base) / "next.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _publish(base, meta):
    folder = store(base)
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8") as f:
        json.dump(meta, f)
    try:
        os.replace(f.name, folder / "next.json")
    finally:
        Path(f.name).unlink(missing_ok=True)


def _checked_dir(base, meta):
    folder = store(base) / meta["sha256"]
    data = (folder / "program.zip").read_bytes()
    if len(data) != meta["size"] or hashlib.sha256(data).hexdigest() != meta["sha256"]:
        raise UpdateError("저장된 업데이트가 달라졌어요.")
    engine = folder / "engine"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        paths = {unicodedata.normalize("NFC", p.relative_to(engine).as_posix()) for p in engine.rglob("*")
                 if p.is_file() or p.is_symlink()}
        if paths != set(z.namelist()) or not REQUIRED.issubset(paths):
            raise UpdateError("새 판의 파일 목록이 달라졌어요.")
        for name in paths:
            p = engine / name
            if p.is_symlink() or p.read_bytes() != z.read(name):
                raise UpdateError("프로그램 파일이 바뀌었어요.")
    if channel(engine) != meta["version"]:
        raise UpdateError("설치된 판 번호가 달라요.")
    return engine


def active_engine(base):
    """다음 실행에서만 새 코드를 읽고, 손상됐으면 원래 실행기로 돌아간다."""
    if not (base / "installed.toml").is_file():
        return base
    meta = _pointer(base)
    try:
        if meta and version(meta["version"]) > version(channel(base)):
            return _checked_dir(base, meta)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
        pass
    return base


def request(action, expected=None, root=ROOT, base=None):
    current = channel(root)
    if base is None:
        base = Path(os.environ.get("JASO_STUDIO_BASE") or root).resolve()
    enabled = (base / "installed.toml").is_file() and (base.parent / "runtime").is_dir()
    result = {"version": current, "enabled": enabled}
    if not enabled:
        if action != "status":
            raise UpdateError("설치용 프로그램에서 업데이트할 수 있어요.")
        return result
    with LOCK:
        meta = _pointer(base)
        if meta and version(meta["version"]) > version(current) and active_engine(base) != base:
            result["pending"] = meta["version"]
        if action == "status":
            return result
        if action not in ("check", "install"):
            raise UpdateError("알 수 없는 요청이에요.")
        try:
            meta = _metadata(json.loads(_bytes("latest/download/studio.json", 4096)))
        except (KeyError, UnicodeError, json.JSONDecodeError):
            raise UpdateError("받은 버전 정보의 형식이 올바르지 않아요. 기존 판은 그대로예요.")
        ver = meta["version"]
        result["latest"] = ver
        if version(ver) <= version(result.get("pending", current)):
            return result
        if action == "check":
            return dict(result, available=True, digest=meta["sha256"])
        if expected != meta["sha256"]:
            raise UpdateError("확인한 뒤 새 판이 올라왔어요. 다시 확인해 주세요.")
        blob = _bytes("download/v" + ver + "/studio-engine.zip", LIMIT)
        folder = store(base)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = folder / meta["sha256"]
        with tempfile.TemporaryDirectory(dir=folder) as td:
            stage = Path(td) / "ready"
            _unpack(blob, stage / "engine", meta)
            (stage / "program.zip").write_bytes(blob)
            if not target.exists():
                stage.rename(target)
        _checked_dir(base, meta)
        _publish(base, meta)
        return dict(result, pending=ver)
