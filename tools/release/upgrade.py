"""설치본 전용. 정해진 공개 버전 정보를 확인하고, 사용자 요청으로만 프로그램을 받는다."""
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
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import osutil
import vault

ROOT = Path(__file__).resolve().parents[2]
CHANNEL = "tools/release/channel/version.json"
LIMIT = 20 * 1024 * 1024
REPO = "AIKONG2024/career-studio"
LOCK = threading.Lock()
AUTO_INTERVAL = 6 * 60 * 60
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


def _python_version(v):
    if not isinstance(v, str) or not re.fullmatch(r"\d{1,2}(?:\.\d{1,3}){1,2}", v):
        raise UpdateError("업데이트 정보가 올바르지 않아요.")
    return tuple(map(int, v.split(".")))


def _notes(value):
    """'바뀐 것' 한두 줄. 바깥에서 온 글이라 한 줄로 접고, 글이 아니거나 길거나 보이지 않는 글자가 있으면 뺀다."""
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text if len(text) <= 200 and text.isprintable() else ""


def _metadata(v):
    if not isinstance(v, dict) or v.get("repo") != REPO or v.get("format") != 1:
        raise UpdateError("업데이트 정보가 올바르지 않아요.")
    version(v.get("version"))
    if not re.fullmatch("[a-f0-9]{64}", str(v.get("sha256", ""))) or type(v.get("size")) is not int or not 0 < v["size"] <= LIMIT:
        raise UpdateError("파일 크기나 지문을 확인할 수 없어요.")
    if "min_python" in v:
        _python_version(v["min_python"])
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


def _probe(engine):
    """받은 새 판을 게시하기 전에 다른 프로세스에서 한 번 불러 본다. 지어낸 홈이라 내 자료에는 닿지 않는다."""
    with tempfile.TemporaryDirectory(prefix="studio-probe-") as td:
        env = dict(os.environ, HOME=td, USERPROFILE=td, APPDATA=td, LOCALAPPDATA=td, XDG_CONFIG_HOME=td,
                   JASO_VAULT=str(Path(td) / "vault"), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                   JASO_NO_GUI="1", JASO_NO_BROWSER="1")
        env.pop("JASO_STUDIO_BASE", None)
        try:
            done = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", "-s", str(engine / "tools/release/launch.py"),
                 "--status", "--root", str(Path(td) / "data")],
                env=env, cwd=td, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                **osutil.no_window_kwargs())
        except (OSError, subprocess.TimeoutExpired):
            raise UpdateError("새 판을 시험해 보지 못했어요. 지금 판을 그대로 써요. 잠시 뒤 다시 받아 주세요.") from None
    if done.returncode != 0:
        print("[업데이트] 새 판 시험 실패: %s" % done.stderr.decode("utf-8", "replace")[-500:], file=sys.stderr)
        raise UpdateError("새 판이 이 컴퓨터에서 실행되지 않아 받지 않았어요. 지금 판을 그대로 써요.")


def prune(base, running):
    """새 판이 잘 뜬 뒤, 지금 · 다음 · 이전 판이 아닌 받아 둔 판을 치운다. 자료는 건드리지 않는다."""
    with LOCK:
        folder = store(base)
        keep = {running.parent.name}
        keep.update(str(_read_json(folder, name).get("sha256")) for name in ("next.json", "previous.json"))
        try:
            entries = list(folder.iterdir())
        except OSError:
            return
        for entry in entries:
            if re.fullmatch("[a-f0-9]{64}", entry.name) and entry.name not in keep and entry.is_dir():
                try:
                    osutil.rmtree(entry)
                except OSError:
                    pass


def _pointer(base):
    try:
        return _metadata(json.loads((store(base) / "next.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _write_json(folder, name, data):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8") as f:
        json.dump(data, f)
    try:
        osutil.replace(f.name, folder / name)
    finally:
        Path(f.name).unlink(missing_ok=True)


def _read_json(folder, name):
    try:
        value = json.loads((folder / name).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _publish(base, meta, root):
    folder = store(base)
    # 실제 실행 중인 판을 이전 판으로 기록한다. 한 번도 열지 않은 대기판은 제외한다.
    previous = None
    engine = root.resolve()
    if engine != base.resolve():
        archive = engine.parent / "program.zip"
        try:
            data = archive.read_bytes()
            previous = _metadata({"format": 1, "repo": REPO, "version": channel(engine),
                                  "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            if _checked_dir(base, previous).resolve() != engine:
                previous = None
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
            previous = None
    if previous:
        _write_json(folder, "previous.json", previous)
    else:
        (folder / "previous.json").unlink(missing_ok=True)
    _write_json(folder, "next.json", meta)


def rollback(base, digest):
    """실패한 판이 아직 선택되어 있을 때만 검증된 이전 판(또는 묶음)으로 돌아간다."""
    with LOCK:
        selected = _pointer(base)
        if not selected or selected["sha256"] != digest:
            return False
        folder = store(base)
        try:
            previous = _metadata(_read_json(folder, "previous.json"))
            if version(previous["version"]) >= version(selected["version"]):
                raise UpdateError("이전 판이 아니에요.")
            _checked_dir(base, previous)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
            (folder / "next.json").unlink(missing_ok=True)
        else:
            _write_json(folder, "next.json", previous)
        _write_json(folder, "failed.json", {"version": selected["version"]})
        return True


def installation_base(root=ROOT):
    return Path(os.environ.get("JASO_STUDIO_BASE") or root).resolve()


def installed(base):
    return (base / "installed.toml").is_file() and (base.parent / "runtime").is_dir()


def eligible(root, base):
    if not installed(base) or not (root / "installed.toml").is_file():
        return False
    root = root.resolve()
    return root == base.resolve() or (
        root.name == "engine" and root.parent.parent == store(base).resolve()
        and re.fullmatch("[a-f0-9]{64}", root.parent.name) is not None
    )


def _checked_dir(base, meta):
    folder = store(base) / meta["sha256"]
    archive = folder / "program.zip"
    if archive.stat().st_size != meta["size"]:
        raise UpdateError("저장된 업데이트가 달라졌어요.")
    data = archive.read_bytes()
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


def _adopt(base):
    """프로그램 폴더를 옮기거나 이름을 바꿨을 때. 다른 경로에서 받아 둔 새 판을 이 경로의 것으로 가져온다.

    DB 판을 올린 새 판을 쓰던 사람이 묶음의 옛 판으로 열면 자료를 열지 못한다.
    """
    own = store(base)
    skip = _read_json(own, "failed.json").get("version")
    try:
        floor = version(channel(base))
        if skip:
            floor = max(floor, version(skip))
        found = []
        for other in own.parent.iterdir():
            if other == own:
                continue
            try:
                meta = _metadata(_read_json(other, "next.json"))
                if version(meta["version"]) > floor and meta["version"] != _read_json(other, "failed.json").get("version"):
                    found.append((version(meta["version"]), other, meta))
            except (OSError, ValueError, TypeError):
                pass
        if not found:
            return
        _, other, meta = max(found, key=lambda f: f[0])
        blob = (other / meta["sha256"] / "program.zip").read_bytes()
        target = own / meta["sha256"]
        own.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=own) as td:
                stage = Path(td) / "ready"
                _unpack(blob, stage / "engine", meta)     # 지문과 내용을 받을 때처럼 다시 본다
                (stage / "program.zip").write_bytes(blob)
                osutil.rename(stage, target)
        _checked_dir(base, meta)
        _write_json(own, "next.json", meta)
    except (OSError, ValueError, TypeError, RuntimeError, zipfile.BadZipFile):
        pass


def active_engine(base):
    """다음 실행에서만 새 코드를 읽고, 손상됐으면 원래 실행기로 돌아간다."""
    if not installed(base):
        return base
    if not (store(base) / "next.json").exists():
        _adopt(base)
    meta = _pointer(base)
    try:
        if not meta or version(meta["version"]) <= version(channel(base)):
            return base
        return _checked_dir(base, meta)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
        pass
    if meta:
        try:
            rollback(base, meta["sha256"])
            previous = _pointer(base)
            if previous and version(previous["version"]) > version(channel(base)):
                return _checked_dir(base, previous)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
            pass
    return base


def request(action, expected=None, root=ROOT, base=None, practice=False):
    current = channel(root)
    if base is None:
        base = installation_base(root)
    enabled = eligible(root, base) and not practice
    result = {"version": current, "enabled": enabled}
    if not enabled:
        if action != "status":
            raise UpdateError("설치용 프로그램에서 업데이트할 수 있어요.")
        return result
    with LOCK:
        meta = _pointer(base)
        if meta and version(meta["version"]) > version(current):
            try:
                _checked_dir(base, meta)
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
                pass
            else:
                result["pending"] = meta["version"]
                result["pending_digest"] = meta["sha256"]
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
        if "min_python" in meta and sys.version_info[:3] < _python_version(meta["min_python"]):
            raise UpdateError("새 판(%s)은 앱 안에서 받을 수 없어요. 배포 페이지에서 새 설치 파일을 받아 주세요. "
                              "내 자료는 그대로예요." % ver)
        if action == "check":
            if _notes(meta.get("notes")):
                result["notes"] = _notes(meta["notes"])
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
            # 오래된 실행기도 새 launch.py를 읽을 수 있도록 문법 오류를 먼저 찾는다.
            for source in (stage / "engine/tools").rglob("*.py"):
                try:
                    compile(source.read_bytes(), str(source), "exec")
                except (SyntaxError, ValueError):
                    raise UpdateError("새 판의 프로그램을 읽을 수 없어요.") from None
            (stage / "program.zip").write_bytes(blob)
            _probe(stage / "engine")
            if target.exists():
                try:
                    _checked_dir(base, meta)
                except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
                    # 같은 지문의 손상된 대기 폴더만 교체한다. 실행 중인 엔진은 건드리지 않는다.
                    if root.resolve() == (target / "engine").resolve():
                        raise UpdateError("실행 중인 판을 다시 준비할 수 없어요.")
                    osutil.rmtree(target)
            if not target.exists():
                osutil.rename(stage, target)
        _checked_dir(base, meta)
        _publish(base, meta, root)
        return dict(result, pending=ver, pending_digest=meta["sha256"])


class UpdateState:
    """서버당 하나. 상태 조회는 다운로드나 검증이 끝날 때까지 기다리지 않는다."""

    def __init__(self, root=ROOT, base=None, practice=False):
        self.root = root
        self.base = base if base is not None else installation_base(root)
        self.practice = practice
        self.enabled = eligible(self.root, self.base) and not practice
        self.lock = threading.Lock()
        self.info = request("status", root=root, base=self.base, practice=practice)
        self.busy = False
        self.folder = store(self.base) if self.enabled else None
        self.prefs = _read_json(self.folder, "auto.json") if self.enabled else {}
        self.auto = self.prefs.get("enabled", True) is not False
        if self.enabled:
            self._merge_cached(self.prefs.get("result"))
            failed = _read_json(self.folder, "failed.json").get("version")
            if isinstance(failed, str) and failed != self.info["version"]:
                self.info["failed"] = failed

    def _merge_cached(self, cached):
        if not isinstance(cached, dict):
            return
        try:
            version(cached.get("latest"))
            if version(cached["latest"]) > version(self.info.get("pending", self.info["version"])):
                if re.fullmatch("[a-f0-9]{64}", str(cached.get("digest", ""))):
                    self.info.update(latest=cached["latest"], available=True, digest=cached["digest"])
                    if _notes(cached.get("notes")):
                        self.info["notes"] = _notes(cached["notes"])
            else:
                self.info["latest"] = cached["latest"]
        except ValueError:
            pass

    def status(self):
        with self.lock:
            return dict(self.info, busy=self.busy, auto=self.auto)

    def preference(self, enabled):
        if not self.enabled or type(enabled) is not bool:
            raise UpdateError("자동 확인 설정을 바꿀 수 없어요.")
        with self.lock:
            prefs = dict(self.prefs, enabled=enabled)
            _write_json(self.folder, "auto.json", prefs)
            self.prefs, self.auto = prefs, enabled
        return self.status()

    def start(self):
        if not self.enabled or not self.auto:
            return
        # 실패한 자동 확인도 같은 설치본에서 반복 호출하지 않는다.
        last = self.prefs.get("last")
        now = time.time()
        if type(last) in (int, float) and 0 <= now - last < AUTO_INTERVAL:
            return
        try:
            self.prefs = dict(self.prefs, last=now)
            _write_json(self.folder, "auto.json", self.prefs)
        except OSError:
            return
        with self.lock:
            self.busy = True
        threading.Thread(target=self._automatic, name="새 판 자동 확인", daemon=True).start()

    def _automatic(self):
        try:
            self._perform("check", None)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
            pass

    def run(self, action, digest):
        if not self.enabled:
            raise UpdateError("설치용 프로그램에서 업데이트할 수 있어요.")
        with self.lock:
            if self.busy:
                raise UpdateError("이미 업데이트를 확인하거나 받고 있어요. 잠시 뒤 다시 눌러 주세요.")
            self.busy = True
        return self._perform(action, digest)

    def _perform(self, action, digest):
        try:
            result = request(action, digest, root=self.root, base=self.base, practice=self.practice)
            with self.lock:
                failed = self.info.get("failed")
                self.info = result
                if failed:
                    self.info["failed"] = failed
                if action == "check":
                    self.prefs = dict(self.prefs, last=time.time(), result=result, enabled=self.auto)
                    try:
                        _write_json(self.folder, "auto.json", self.prefs)
                    except OSError:
                        pass
        finally:
            with self.lock:
                self.busy = False
        return self.status()
