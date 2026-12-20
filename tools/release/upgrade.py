"""설치본 전용. 사용자가 요청한 때만 정해진 GitHub 저장소에서 프로그램을 받는다."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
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


def _download_error(stage, reason, status):
    if reason == "http":
        if status in (401, 403, 404):
            return f"{stage} 요청에 GitHub가 응답했어요({status}). Aside의 GitHub 계정으로 비공개 저장소와 배포 파일을 열 수 있는지 확인해 주세요."
        if status == 429:
            return "GitHub의 요청 한도에 도달했어요(429). 잠시 뒤 다시 확인해 주세요."
        return f"{stage} 요청에 GitHub가 오류를 보냈어요({status}). 잠시 뒤 다시 확인해 주세요."
    return {
        "login": "Aside에서 저장소에 접근할 수 있는 GitHub 계정으로 로그인해 주세요.",
        "timeout": f"{stage} 요청 시간이 초과됐어요. 연결을 확인하고 잠시 뒤 다시 시도해 주세요.",
        "network": f"{stage} 전송 중 연결이 끊겼어요. 인터넷 연결을 확인해 주세요.",
        "origin": f"{stage} 다운로드 주소가 예상과 달라 중단했어요.",
        "size": f"{stage} 파일 크기가 허용 범위를 벗어났어요.",
        "corrupt": f"{stage} 응답이 손상됐어요. 기존 판은 그대로예요.",
        "tag": "GitHub에서 최신 배포의 버전 정보 파일을 찾지 못했어요.",
    }.get(reason, f"{stage} 요청을 실행하지 못했어요. Aside가 실행 중인지 확인해 주세요.")


def _bytes(asset, limit):
    from aside import run
    if not run.find_aside():
        raise UpdateError("업데이트하려면 Aside를 설치하고 GitHub에 로그인해 주세요.")
    metadata = asset == "latest/download/studio.json"
    stage = "버전 정보" if metadata else "프로그램 파일"
    for attempt in range(2):
        try:
            data = run.run_js(str(ROOT / "tools/release/update.js"), {
                "url": "https://github.com/" + REPO + "/releases/" + asset, "limit": limit,
                "resolveTag": metadata and attempt == 1,
            }, timeout=75)
        except (subprocess.TimeoutExpired, TimeoutError):
            data = {"error": "timeout"}
        except (RuntimeError, OSError, ValueError, SystemExit):
            # Aside의 원시 오류에는 일회용 URL이 포함될 수 있다.
            data = {"error": "aside"}
        if not isinstance(data, dict):
            data = {"error": "corrupt"}
        if data.get("ok") is True:
            try:
                raw = base64.b64decode(data["data"], validate=True)
            except (KeyError, TypeError, ValueError):
                raise UpdateError(_download_error(stage, "corrupt", None)) from None
            if not 0 < len(raw) <= limit:
                raise UpdateError(_download_error(stage, "size", None))
            return raw
        reason = data.get("error")
        if reason not in ("timeout", "network", "http", "login", "origin", "tag", "size", "corrupt"):
            reason = "aside"
        status = data.get("status")
        if type(status) is not int or not 100 <= status <= 599:
            status = 0
        transient = reason in ("timeout", "network") or (
            reason == "http" and status in (408, 500, 502, 503, 504))
        # 실패 시 단계와 정해진 분류만 남긴다. 본문, 계정, 주소는 남기지 않는다.
        print(f"[업데이트] {stage} 시도 {attempt + 1} {reason} {status or '-'}", file=sys.stderr)
        if attempt or not transient:
            raise UpdateError(_download_error(stage, reason, status))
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
