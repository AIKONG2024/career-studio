"""Chrome·Edge용 Playwright 도구. 엔진·개인 브라우저 프로필을 변경하지 않는다."""
import hashlib
import io
import os
import pathlib
import platform
import shutil
import ssl
import sys
import tempfile
import threading
import urllib.request
import zipfile

import vault

Path = pathlib.Path
# Microsoft Playwright 1.66.1 공식 PyPI wheel의 드라이버와 라이선스만 사용한다.
WHEELS = {
    "macosx_10_13_x86_64": [
        "https://files.pythonhosted.org/packages/5e/95/68843e42572d0ff91cec511cde39a33c164abca3c74d25f7e6e1346c017d/playwright-1.66.1-py3-none-macosx_10_13_x86_64.whl",
        "eaa9ede6f1b3f2c8382717284e5380d0cca778bce853f2226f797a69fc48d1e1"
    ],
    "macosx_11_0_arm64": [
        "https://files.pythonhosted.org/packages/83/95/b4dcab5f199128fe8fadd86e9c28bffdd4125f81a380d1e6da8a9f422980/playwright-1.66.1-py3-none-macosx_11_0_arm64.whl",
        "b39d82771387f78de4e8af24663dfe2f521951c0438e2d99288e0a4d4c7585a3"
    ],
    "win_amd64": [
        "https://files.pythonhosted.org/packages/87/ce/8e0ad92509795caa7114e1111afeb4b50ed78d3fbf7481b83c38044663a3/playwright-1.66.1-py3-none-win_amd64.whl",
        "da81808829484d9986f571d8cf85781d12e9d747e44a77c2bc2abd5ae13e31db"
    ],
    "win_arm64": [
        "https://files.pythonhosted.org/packages/3c/fb/2a3140b761b0705684b0d7132bd515acfd5ffc206ae0abc71a8ed34af6f3/playwright-1.66.1-py3-none-win_arm64.whl",
        "5946c85d1bc1181fc87098c03314e75cb0db9039938f7b2bd10df3146f36ad8e"
    ]
}
_LOCK = threading.Lock()
_LIMIT = 80 * 1024 * 1024


class BrowserError(RuntimeError):
    pass


def platform_key():
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if sys.platform == "darwin":
        return "macosx_11_0_arm64" if arm else "macosx_10_13_x86_64"
    if sys.platform == "win32":
        return "win_arm64" if arm else "win_amd64"
    return ""


def installed_browsers():
    """고정된 OS 설치 자리만 확인한다. 경로나 실행 명령은 요청에서 받지 않는다."""
    if sys.platform == "darwin":
        dirs = (Path("/Applications"), Path.home() / "Applications")
        apps = {
            "Chrome": "Google Chrome.app/Contents/MacOS/Google Chrome",
            "Edge": "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        }
    elif sys.platform == "win32":
        dirs = [Path(os.environ[k]) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA", "ProgramW6432")
                if os.environ.get(k) and Path(os.environ[k]).is_absolute()]
        apps = {"Chrome": "Google/Chrome/Application/chrome.exe", "Edge": "Microsoft/Edge/Application/msedge.exe"}
    else:
        return {}
    found = {}
    for name, rel in apps.items():
        for folder in dirs:
            path = folder / rel
            if path.is_file() and os.access(path, os.X_OK):
                found[name] = str(path)
                break
    return found


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise BrowserError("도구를 받는 주소가 달라져 중단했어요.")


def _fetch(url):
    ctx = ssl.create_default_context()
    if sys.platform == "darwin" and not ctx.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        ctx.load_verify_locations(cafile="/etc/ssl/cert.pem")
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    with opener.open(url, timeout=90) as response:
        if response.status != 200:
            raise BrowserError("Playwright 도구를 받지 못했어요.")
        return response.read(_LIMIT + 1)


def cache_file():
    key = platform_key()
    if key not in WHEELS:
        raise BrowserError("이 운영체제에서는 공고를 직접 입력해 주세요.")
    return vault.config_dir() / "studio-browser" / (WHEELS[key][1] + ".whl")


def _driver_bytes():
    path = cache_file()
    url, digest = WHEELS[platform_key()]
    with _LOCK:
        if path.is_file() and path.stat().st_size <= _LIMIT:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == digest:
                return data
        data = _fetch(url)
        if len(data) > _LIMIT or hashlib.sha256(data).hexdigest() != digest:
            raise BrowserError("받은 브라우저 도구를 확인하지 못했어요. 다시 시도해 주세요.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            name = Path(tmp.name)
            try:
                tmp.write(data)
                tmp.close()
                os.replace(name, path)
            finally:
                name.unlink(missing_ok=True)
        return data


def prepare(folder):
    """검증한 바이트에서 요청별 임시 폴더에 새로 푼다. 기존 실행 파일을 신뢰하지 않는다."""
    try:
        with zipfile.ZipFile(io.BytesIO(_driver_bytes())) as archive:
            for entry in archive.infolist():
                if entry.is_dir() or not entry.filename.startswith("playwright/driver/"):
                    continue
                path = folder / entry.filename[len("playwright/driver/"):]
                if not path.resolve().is_relative_to(folder.resolve()):
                    raise BrowserError("브라우저 도구의 파일 경로를 확인할 수 없어요.")
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, path.open("xb") as dest:
                    shutil.copyfileobj(source, dest)
        node = folder / ("node.exe" if sys.platform == "win32" else "node")
        node.chmod(0o700)
        return node
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise BrowserError("Playwright 준비에 실패했어요. 인터넷 연결과 저장 공간을 확인해 주세요.") from exc
