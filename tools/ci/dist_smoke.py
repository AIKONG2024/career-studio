#!/usr/bin/env python3
"""배포본 하나를 처음부터 끝까지 써 보는 검사기(Mac · Windows 공통, 표준 라이브러리만, 3.9 이상).

지어낸 홈에서 묶음의 '열기' · '끄기' 파일을 그대로 부르고, 단계마다 됨 · 안 됨 · 건너뜀과 걸린 시간을 남긴다.
하나가 안 되어도 뒤의 것을 이어서 본다. 실제 AI와 바깥 사이트는 부르지 않는다(AI는 흉내 명령).

  python3 tools/ci/dist_smoke.py <묶음.zip 또는 푼 폴더> --work <빈 작업 폴더> --out <결과 폴더> [--port 5220]
  업데이트 시험: --update-from <이전 판 zip> --update-release <studio.json 과 studio-engine.zip 이 든 폴더>

--port 를 주면 JASO_PORT 로 그 포트 하나만 쓴다. 주지 않으면 제품의 기본 포트(4176부터)를 쓰므로,
사용자의 스튜디오가 떠 있는 컴퓨터에서는 반드시 --port 를 준다(CI 기계에서만 뺀다).
"""
import argparse
import hashlib
import http.client
import io
import json
import os
import pathlib
import platform
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IS_WIN = os.name == "nt"
MANIFEST = "묶음 정보.json"
SUFFIX = ".command" if sys.platform == "darwin" else ".bat"
OPEN_NAME = "커리어 스튜디오 열기" + SUFFIX
STOP_NAME = "커리어 스튜디오 끄기" + SUFFIX
# 받는 사람의 폴더에 흔히 있을 글자들. cmd 가 잘못 읽기 쉬운 것만 모았다
ODD_DIR = "내려받기 (새 폴더) & 모음!"
ODD_USER = "홍 길동 (시험)"
DEFAULT_PORT = 4176
OPEN_WAIT = 150          # 부하가 높은 컴퓨터에서도 흔들리지 않게 넉넉히 기다린다
NEW_WINDOW_HINTS = ("is not recognized", "내부 또는 외부 명령", "cannot find the path", "지정된 경로를 찾을 수 없")


class Skip(Exception):
    """이 컴퓨터나 이 판에서는 볼 수 없는 단계."""


class Fail(Exception):
    pass


def need(cond, message):
    if not cond:
        raise Fail(message)


def nfc(s):
    return unicodedata.normalize("NFC", s)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def longpath(p):
    """윈도우에서 260자를 넘는 자리도 읽고 쓸 수 있게 한다(검사기 쪽 사정이며 제품에는 영향이 없다)."""
    s = os.path.abspath(str(p))
    return "\\\\?\\" + s if IS_WIN and not s.startswith("\\\\?\\") else s


# ---------------------------------------------------------------- 풀기와 목록 견주기

def extract(zip_path, dest):
    """zip 을 dest 에 풀고 묶음 폴더를 돌려준다. Mac 묶음의 실행 권한과 심볼릭 링크를 살린다(Finder 의 압축 풀기처럼)."""
    dest = pathlib.Path(dest)
    os.makedirs(longpath(dest), exist_ok=True)
    tops = set()
    with zipfile.ZipFile(zip_path) as z:
        links = []
        for info in z.infolist():
            name = info.filename
            parts = [p for p in name.split("/") if p]
            need(parts and not name.startswith("/") and ".." not in parts and "\\" not in name and ":" not in name,
                 "압축 파일에 잘못된 경로가 있다: %s" % name)
            tops.add(parts[0])
            out = dest.joinpath(*parts)
            if info.is_dir():
                os.makedirs(longpath(out), exist_ok=True)
                continue
            os.makedirs(longpath(out.parent), exist_ok=True)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode) and not IS_WIN:
                links.append((out, z.read(info).decode("utf-8")))
                continue
            with z.open(info) as src, open(longpath(out), "wb") as dst:
                shutil.copyfileobj(src, dst)
            if not IS_WIN and mode & 0o777:
                os.chmod(out, mode & 0o777)
        for out, target in links:
            need(not os.path.isabs(target) and dest.resolve() in (out.parent / target).resolve().parents,
                 "묶음 밖을 가리키는 링크가 있다: %s" % out.name)
            os.symlink(target, out)
    need(len(tops) == 1, "압축의 맨 위 폴더가 하나가 아니다: %s" % sorted(tops))
    return dest / tops.pop()


def unflagged_names(zip_path):
    """한글 이름인데 UTF-8 표시(0x800)가 없으면 윈도우 탐색기에서 이름이 깨진다."""
    with zipfile.ZipFile(zip_path) as z:
        return [i.filename for i in z.infolist() if not i.filename.isascii() and not i.flag_bits & 0x800]


def check_manifest(bundle):
    """'묶음 정보.json' 의 목록 · 크기 · 지문과 실제 폴더를 견준다. 돌려주는 것: 문제 목록."""
    bundle = pathlib.Path(bundle)
    with open(longpath(bundle / MANIFEST), encoding="utf-8") as f:
        info = json.load(f)
    want = {nfc(e["path"]): e for e in info["files"]}
    have = {}
    base = longpath(bundle)
    for root, dirs, files in os.walk(base):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            full = os.path.join(root, name)
            rel = nfc(os.path.relpath(full, base).replace(os.sep, "/"))
            if rel != MANIFEST:
                have[rel] = full
    problems = []
    for rel in sorted(set(want) - set(have)):
        # 윈도우에서 링크는 만들지 않지만 Windows 묶음에는 링크가 없으므로 그대로 빠진 것으로 본다
        problems.append("빠졌다: %s" % rel)
    for rel in sorted(set(have) - set(want)):
        problems.append("목록에 없다: %s" % rel)
    for rel in sorted(set(want) & set(have)):
        entry, full = want[rel], have[rel]
        if entry.get("type") == "symlink":
            if not os.path.islink(full) or os.readlink(full) != entry["target"]:
                problems.append("링크가 다르다: %s" % rel)
        elif os.path.getsize(full) != entry["size"] or sha256(full) != entry["sha256"]:
            problems.append("내용이 다르다: %s" % rel)
    return problems


# ---------------------------------------------------------------- 보낼 파일 만들기

def make_docx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
                   'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:body></w:document>' % text)
    return buf.getvalue()


def make_pdf(text):
    """ASCII 한 줄이 든 가장 작은 PDF."""
    stream = ("BT /F1 12 Tf 72 720 Td (%s) Tj ET" % text).encode("ascii")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


# 이전 판에 든 업데이트 코드를 그대로 쓰고, GitHub 에서 읽는 자리만 이 컴퓨터의 파일로 바꾼다(제품에 시험용 구멍을 내지 않는다)
OVERLAY = r'''
import pathlib, runpy, sys
engine, release = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
sys.path[:0] = [str(engine / "tools")]
from release import upgrade
def local(asset, limit):
    name = asset.rsplit("/", 1)[-1]
    if name not in ("studio.json", "studio-engine.zip"):
        raise upgrade.UpdateError("unexpected asset")
    data = (release / name).read_bytes()
    if len(data) > limit:
        raise upgrade.UpdateError("too large")
    return data
assert hasattr(upgrade, "_read_release"), "_read_release"
upgrade._read_release = local
sys.argv = [str(engine / "tools/release/launch.py"), "--open"]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


# ---------------------------------------------------------------- 지어낸 컴퓨터

class Sandbox:
    """지어낸 홈과 환경 변수. 묶음의 실행 파일은 이 환경에서만 부른다."""

    def __init__(self, work, port, codepage=None):
        self.work = pathlib.Path(work).resolve()
        self.port = port
        self.codepage = codepage
        self.home = self.work / "Users" / ODD_USER
        self.appdata = self.home / "AppData" / "Roaming"
        self.localappdata = self.home / "AppData" / "Local"
        self.tmp = self.localappdata / "Temp"
        self.documents = self.home / "Documents"
        self.browser_log = self.work / "browser-url.txt"
        self.launch_log = self.work / "launch-output.txt"
        for d in (self.documents, self.appdata, self.tmp):
            d.mkdir(parents=True, exist_ok=True)
        self.fake_bin = (self.appdata / "npm") if IS_WIN else (self.home / ".local" / "bin")
        self._make_fakes()
        self.env = self._env()
        self.procs = []

    def _make_fakes(self):
        sys.path.insert(0, str(HERE))
        import fake_claude
        fake_claude.create_fake_claude_bin(self.fake_bin)
        # 실제 codex · agy 가 깔린 컴퓨터에서도 앱이 그것을 부르지 않게 빈 흉내를 앞에 둔다
        for name in ("codex", "agy"):
            if IS_WIN:
                (self.fake_bin / (name + ".cmd")).write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")
            else:
                p = self.fake_bin / name
                p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                p.chmod(0o755)

    def _env(self):
        drop = ("JASO_", "PYTHON", "XDG_", "OneDrive", "ONEDRIVE", "CLAUDE", "CODEX", "ANTHROPIC", "OPENAI")
        env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
        base_path = os.environ.get("PATH", "") if IS_WIN else "/usr/bin:/bin:/usr/sbin:/sbin"
        env.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home), "APPDATA": str(self.appdata),
            "LOCALAPPDATA": str(self.localappdata), "TEMP": str(self.tmp), "TMP": str(self.tmp),
            "TMPDIR": str(self.tmp), "JASO_BROWSER_LOG": str(self.browser_log), "JASO_NO_GUI": "1",
            "PATH": str(self.fake_bin) + os.pathsep + base_path, "LANG": "en_US.UTF-8",
        })
        if self.port:
            env["JASO_PORT"] = str(self.port)
        wrapper = self._quiet_chrome()
        if wrapper:
            env["JASO_CHROME"] = str(wrapper)
        return env

    def _quiet_chrome(self):
        """Mac 에서 지어낸 홈으로 크롬을 띄우면 열쇠고리를 찾을 수 없다는 창이 뜬다.

        옛 묶음의 PDF 만들기는 막는 옵션이 없어, 옵션을 더해 부르는 껍데기를 지정한다.
        """
        if sys.platform != "darwin":
            return None
        sys.path.insert(0, str(HERE.parent / "studio"))
        import pdf_export
        real = pdf_export.find_chrome()
        if not real:
            return None
        wrapper = self.work / "quiet-chrome"
        wrapper.write_text('#!/bin/sh\nexec "%s" --use-mock-keychain --password-store=basic "$@"\n' % real,
                           encoding="utf-8")
        wrapper.chmod(0o755)
        return wrapper

    @property
    def vault(self):
        return self.documents / "자소서 금고"

    @property
    def config(self):
        return (self.appdata if IS_WIN else self.home / ".config") / "jaso"

    def pid_record(self):
        try:
            words = (self.vault / ".studio_v3.pid").read_text(encoding="utf-8").split()
            return int(words[0]), int(words[1])
        except (OSError, ValueError, IndexError):
            return None

    def run_file(self, path, extra=None):
        """사용자가 두 번 누르는 것처럼 묶음의 실행 파일을 부른다. 돌려주는 것: Popen(출력은 파일로)."""
        env = dict(self.env, **(extra or {}))
        with open(self.launch_log, "ab") as log:
            if IS_WIN:
                call = '"%s"' % path
                if self.codepage:
                    call = "chcp %d >nul & %s" % (self.codepage, call)
                cmd = 'cmd.exe /d /s /c "%s"' % call
                proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        cwd=str(self.work), creationflags=0x08000000)
            else:
                proc = subprocess.Popen([str(path)], env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        cwd=str(self.work))
        self.procs.append(proc)
        return proc


def studio_processes(bundle):
    """이 묶음의 파이썬으로 떠 있는 프로세스 {pid: 명령 줄}. 검사기가 띄운 것만 잡힌다(묶음 자리가 하나뿐이다)."""
    runtime = str(pathlib.Path(bundle).resolve() / "runtime")
    out = {}
    if IS_WIN:
        script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | "
                  "Where-Object { $_.Name -like 'python*' } | ForEach-Object { \"$($_.ProcessId)`t$($_.ExecutablePath)`t$($_.CommandLine)\" }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if r.returncode:
            raise Fail("프로세스 목록을 읽지 못했다")
        for line in r.stdout.replace("\ufeff", "").splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[1].lower().startswith(runtime.lower()):
                out[int(parts[0])] = parts[2]
        return out
    r = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, encoding="utf-8",
                       errors="replace", env={"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}, timeout=30)
    for line in r.stdout.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if nfc(cmd).startswith(nfc(runtime)):
            out[int(pid)] = cmd
    return out


def kill_pid(pid):
    if IS_WIN:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=20)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def wait_for(predicate, seconds, step=0.25):
    deadline = time.monotonic() + seconds
    while True:
        got = predicate()
        if got or time.monotonic() >= deadline:
            return got
        time.sleep(step)


# ---------------------------------------------------------------- HTTP

class Api:
    def __init__(self, url):
        self.url = url.rstrip("/")
        # 러너의 프록시 설정이 127.0.0.1 요청을 가로채지 않게 한다
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def raw(self, method, path, body=None, ctype="application/json", timeout=90):
        data = body if isinstance(body, bytes) else (None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        headers = {"X-Jaso-Studio": "1"}
        if data is not None:
            headers["Content-Type"] = ctype
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers.items()), e.read()

    def call(self, method, path, body=None, expect=200, **kw):
        status, _, raw = self.raw(method, path, body, **kw)
        need(status == expect, "%s %s → HTTP %s (기대 %s): %s" % (method, path, status, expect, raw[:200].decode("utf-8", "replace")))
        return json.loads(raw.decode("utf-8")) if raw else {}


def parse_sse(text):
    events = []
    for block in text.split("\n\n"):
        name, data = "message", []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if data:
            events.append((name, json.loads("\n".join(data))))
    return events


# ---------------------------------------------------------------- 검사

class Checker:
    def __init__(self, args):
        self.args = args
        self.results = []
        self.out = pathlib.Path(args.out).resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.work = pathlib.Path(args.work).resolve()
        need(not self.work.exists() or not any(self.work.iterdir()), "작업 폴더가 비어 있지 않다: %s" % self.work)
        self.work.mkdir(parents=True, exist_ok=True)
        self.sb = Sandbox(self.work, args.port, codepage=args.codepage)
        self.bundle = None
        self.api = None
        self.data = {}          # 뒤 단계가 쓰는 번호들
        self.facts = {}

    # ----- 기록

    def clean(self, text):
        """개인 경로가 로그와 결과에 남지 않게 가린다."""
        text = str(text)
        for path, label in ((self.work, "<작업>"), (self.out, "<결과>"), (ROOT, "<저장소>"), (pathlib.Path.home(), "<홈>")):
            for form in (str(path), str(path).replace("\\", "\\\\"), path.as_posix()):
                text = text.replace(form, label)
        return re.sub(r"(?i)([a-z]:\\Users\\|/Users/)(?!%s)[^\\/\s\"']+" % re.escape(ODD_USER.split()[0]), r"\1<이름>", text)

    def step(self, key, title, fn, needs_server=False):
        start = time.monotonic()
        try:
            if needs_server and self.api is None:
                raise Skip("앞 단계에서 스튜디오가 뜨지 않았다")
            note = fn() or ""
            state = "됨"
        except Skip as e:
            state, note = "건너뜀", str(e)
        except Fail as e:
            state, note = "안 됨", str(e)
        except Exception as e:
            state, note = "안 됨", "%s: %s" % (type(e).__name__, e)
            with open(self.out / "errors.log", "a", encoding="utf-8") as f:
                f.write("== %s ==\n%s\n" % (key, self.clean(traceback.format_exc())))
        row = {"key": key, "title": title, "state": state, "seconds": round(time.monotonic() - start, 2), "note": self.clean(note)}
        self.results.append(row)
        print("[%s] %s (%.1fs) %s" % (state, title, row["seconds"], row["note"]), flush=True)
        return state == "됨"

    # ----- 1. 풀기

    def unpack(self, source, where):
        source = pathlib.Path(source).resolve()
        if source.is_dir():
            dest = where / source.name
            shutil.copytree(longpath(source), longpath(dest), symlinks=True)
            return dest
        return extract(source, where)

    def s_extract(self):
        where = self.work / ODD_DIR
        if self.args.long_path:
            with zipfile.ZipFile(self.args.bundle) as z:
                longest = max(len(i.filename) for i in z.infolist())
            pad = self.args.long_path - len(str(where)) - 1 - longest
            need(pad > 2, "작업 폴더가 이미 길어 %d자를 맞출 수 없다" % self.args.long_path)
            while pad > 1:
                n = min(pad - 1, 80)
                where = where / ("긴" * n)
                pad -= n + 1
        self.bundle = self.unpack(self.args.bundle, where)
        need((self.bundle / OPEN_NAME).exists() or os.path.exists(longpath(self.bundle / OPEN_NAME)), "'열기' 파일이 없다")
        if pathlib.Path(self.args.bundle).is_file():
            bad = unflagged_names(self.args.bundle)
            need(not bad, "UTF-8 표시가 없는 이름 %d개: %s" % (len(bad), bad[:3]))
        return "가장 긴 파일 경로 %d자" % max(len(os.path.join(r, f)) - (4 if IS_WIN else 0)
                                         for r, _, fs in os.walk(longpath(self.bundle)) for f in fs)

    def s_manifest(self):
        problems = check_manifest(self.bundle)
        need(not problems, "%d건: %s" % (len(problems), "; ".join(problems[:5])))
        with open(longpath(self.bundle / MANIFEST), encoding="utf-8") as f:
            info = json.load(f)
        self.facts["bundle"] = {"version": info["version"], "target": info["target"], "files": info["total_files"],
                                "runtimes": [r["version"] for r in info["runtimes"]]}
        host = "windows" if IS_WIN else "mac"
        need(info["target"] == host, "이 컴퓨터(%s)용 묶음이 아니다: %s" % (host, info["target"]))
        return "판 %s, 파일 %d개" % (info["version"], info["total_files"])

    def mark_internet(self):
        """탐색기로 풀면 따라붙는 '인터넷에서 받음' 표시를 모든 파일에 단다."""
        if not IS_WIN:
            raise Skip("Windows 에서만")
        n = 0
        for root, _, files in os.walk(longpath(self.bundle)):
            for name in files:
                with open(os.path.join(root, name) + ":Zone.Identifier", "w", encoding="ascii") as f:
                    f.write("[ZoneTransfer]\r\nZoneId=3\r\n")
                n += 1
        return "%d개에 표시. 이 검사는 cmd 로 부르므로 SmartScreen 경고 창은 재현하지 않는다" % n

    # ----- 2. 열기

    def open_studio(self, how=None, expect_version=None):
        """'열기' 파일을 부르고 브라우저에 넘긴 주소와 health 를 기다린다."""
        sb = self.sb
        sb.browser_log.unlink(missing_ok=True)
        proc = how() if how else sb.run_file(self.bundle / OPEN_NAME)
        log = sb.config / "studio_launcher.log"
        before = log.stat().st_size if log.is_file() else 0

        def ready():
            if sb.browser_log.is_file() and sb.browser_log.read_text(encoding="utf-8").strip():
                return "url"
            if log.is_file() and "[ERROR]" in log.read_bytes()[before:].decode("utf-8", "replace"):
                return "error"
            if proc.poll() not in (None, 0):
                return "exit"
            return None

        state = wait_for(ready, OPEN_WAIT)
        need(state == "url", "열리지 않았다(%s): %s" % (state or "시간 초과", self.tail()))
        url = sb.browser_log.read_text(encoding="utf-8").strip()
        need(re.fullmatch(r"http://127\.0\.0\.1:\d+/", url), "주소 모양이 이상하다: %s" % url)
        self.api = Api(url)
        health = self.api.call("GET", "/api/studio/health", timeout=15)
        need(health.get("ok") and health.get("version") == 3, "health: %s" % health)
        if expect_version:
            status = self.api.call("GET", "/api/v3/updates/status")
            need(status.get("version") == expect_version, "판이 %s 다(기대 %s)" % (status.get("version"), expect_version))
        return url

    def tail(self, chars=600):
        texts = []
        for p in (self.sb.launch_log, self.sb.config / "studio_launcher.log"):
            if p.is_file():
                texts.append(p.read_bytes()[-chars:].decode("utf-8", "replace"))
        return " | ".join(t.strip().replace("\n", " / ") for t in texts if t.strip())

    def s_open(self):
        url = self.open_studio()
        record = self.sb.pid_record()
        need(record is not None, "번호 파일이 기본 금고에 없다")
        output = self.sb.launch_log.read_bytes().decode("utf-8", "replace")
        need(not any(h in output for h in NEW_WINDOW_HINTS), "실행 파일이 명령을 잘못 읽었다: %s" % self.tail())
        return url

    def s_assets(self):
        status, _, page = self.api.raw("GET", "/")
        need(status == 200 and b'id="root"' in page, "첫 화면이 아니다(HTTP %s)" % status)
        refs = set(re.findall(r'(?:src|href)="(/[^"]+)"', page.decode("utf-8")))
        with open(longpath(self.bundle / MANIFEST), encoding="utf-8") as f:
            prefix = "engine/tools/studio_v3/web/dist/"
            refs |= {"/" + e["path"][len(prefix):] for e in json.load(f)["files"] if e["path"].startswith(prefix)}
        refs.add("/fonts/PretendardVariable.woff2")
        refs.discard("/index.html")
        for css in [r for r in refs if r.endswith(".css")]:
            text = self.api.raw("GET", css)[2].decode("utf-8", "replace")
            for url in re.findall(r"url\(['\"]?([^'\")]+)", text):
                if not url.startswith(("data:", "http")):
                    refs.add(urllib.parse.urljoin(css, url.split("?")[0].split("#")[0]))
        bad = []
        for ref in sorted(refs):
            status, headers, raw = self.api.raw("GET", urllib.parse.quote(ref, safe="/%"))
            kind = headers.get("Content-Type", "")
            if status != 200 or not raw or (ref.endswith((".js", ".css", ".woff2")) and "text/html" in kind):
                bad.append("%s(%s)" % (ref, status))
            elif ref.endswith(".js") and "javascript" not in kind:
                bad.append("%s(형식 %s)" % (ref, kind))
        need(not bad, "못 받은 파일: %s" % bad[:5])
        return "%d개 모두 200" % (len(refs) + 1)

    # ----- 3. 글의 흐름

    def s_sources(self):
        api = self.api
        made = api.call("POST", "/api/v3/sources", {
            "kind": "experience", "title": "검사용 경험 · 한글 ‘따옴표’ & 😀", "org": "가상정밀", "period": "2025.03 - 2025.08",
            "numbers": [{"value": "12%", "meaning": "불량 검출률 향상", "checked": "확인됨"}]})
        sid = made["id"]
        self.data["source"] = sid
        number = made["numbers"][0]
        need(number["checked"] == "확인 필요", "새 숫자가 '%s' 로 들어갔다" % number["checked"])
        edited = api.call("PUT", "/api/v3/sources/" + sid, {
            "title": made["title"] + " (고침)", "numbers": [dict(number, checked="확인됨")],
            "expected_updated_at": made["updated_at"]})
        need(edited["numbers"][0]["checked"] == "확인됨", "숫자 확인이 저장되지 않았다")
        time.sleep(1.1)     # updated_at 은 초 단위다
        api.call("PUT", "/api/v3/sources/" + sid, {"org": "가상정밀 2"})
        api.call("PUT", "/api/v3/sources/" + sid, {"org": "옛 창", "expected_updated_at": made["updated_at"]}, expect=409)
        self.data["title"] = edited["title"]
        return "만들기 · 숫자 확인 · 고치기 · 충돌 409"

    def s_upload(self):
        api = self.api
        sid = self.data.get("source")
        need(sid, "경험이 없다")
        files = {"메모 (1) & 2.txt": "검사용 메모예요.".encode("utf-8"), "이력.docx": make_docx("검사용 문서 글"),
                 "resume.pdf": make_pdf("Synthetic resume text for checking")}
        notes = []
        for name, raw in files.items():
            got = api.call("POST", "/api/v3/sources/%s/upload?name=%s" % (sid, urllib.parse.quote(name)), raw,
                           ctype="application/octet-stream")
            ex = got["upload_extract"]
            need(ex["chars"] > 0, "%s 에서 글자를 못 뽑았다: %s" % (name, ex.get("warning")))
            att = got["attachments"][-1]
            notes.append("%s %d자" % (pathlib.Path(name).suffix, ex["chars"]))
        self.data["attachments"] = len(got["attachments"])
        return ", ".join(notes) + (" (%s)" % att.get("name", ""))

    def s_target(self):
        api = self.api
        tgt = api.call("POST", "/api/v3/targets", {
            "company": "가상정밀", "role": "AI 엔지니어", "deadline": "2027-03-01",
            "posting_text": "공정 데이터 기반 AI 모델 개발", "questions_raw": "1. 지원 동기를 적어 주세요. (700자)"})
        tid = tgt["id"]
        api.call("PUT", "/api/v3/targets/" + tid, {"linked_source_ids": [self.data["source"]]})
        det = api.call("POST", "/api/v3/targets/%s/rebuild-docs" % tid, {"reset": True, "scope": "all"})
        outs = {o["kind"]: o for o in det["outputs"]}
        need("cover" in outs and "resume" in outs, "서류가 만들어지지 않았다: %s" % list(outs))
        api.call("PUT", "/api/v3/outputs/" + outs["cover"]["id"], {"content": {
            "text": "검사용으로 저장한 첫 글이에요.", "cited_source_ids": [self.data["source"]],
            "cover_plan": {"claim": "기준을 먼저 맞춘다", "scene": "검사용 경험", "company_link": "공정 자동화", "exclude": ""}}})
        back = api.call("GET", "/api/v3/targets/" + tid)
        text = next(o for o in back["outputs"] if o["id"] == outs["cover"]["id"])["content"]["text"]
        need(text == "검사용으로 저장한 첫 글이에요.", "서류가 저장되지 않았다")
        self.data.update(target=tid, cover=outs["cover"]["id"], resume=outs["resume"]["id"],
                         portfolio=(outs.get("portfolio") or {}).get("id"))
        return "지원할 곳 · 서류 저장"

    def s_approval(self):
        need(self.data.get("cover"), "서류가 없다")
        for path, body in (
            ("/api/v3/ai/stream", {"mode": "write", "scope_key": "target:%s:%s" % (self.data["target"], self.data["cover"]),
                                   "target_id": self.data["target"], "output_id": self.data["cover"], "agent": "claude",
                                   "message": "초안", "selected_source_ids": [self.data["source"]]}),
            ("/api/v3/targets/from-url", {"company": "가상", "role": "검사", "posting_text": "글", "collect_intel": True}),
        ):
            got = self.api.call("POST", path, body, expect=428)
            need(got.get("code") == "need_approval" and got.get("preview"), "승인 안내가 없다: %s" % got.get("code"))
        return "AI · 공고 받기 모두 428"

    def s_trash(self):
        api = self.api
        made = api.call("POST", "/api/v3/sources", {"kind": "experience", "title": "버렸다 되살릴 경험"})
        api.call("POST", "/api/v3/sources/%s/upload?name=%s" % (made["id"], urllib.parse.quote("첨부.txt")),
                 "첨부".encode("utf-8"), ctype="application/octet-stream")
        api.call("DELETE", "/api/v3/sources/" + made["id"])
        api.call("GET", "/api/v3/sources/" + made["id"], expect=404)
        items = api.call("GET", "/api/v3/trash")["items"]
        need(items, "휴지통이 비었다")
        back = api.call("POST", "/api/v3/trash/restore", {"bundle_id": items[0]["bundle_id"]})
        got = api.call("GET", "/api/v3/sources/" + back["id"])["source"]
        need(got["title"] == "버렸다 되살릴 경험" and len(got["attachments"]) == 1, "되살린 내용이 다르다")
        return "지우기 · 되살리기(첨부 포함)"

    def s_backup(self):
        place = self.sb.home / "백업 (외장)"
        place.mkdir(exist_ok=True)
        self.api.call("POST", "/api/v3/backup/places", {"path": str(place)})
        got = self.api.call("POST", "/api/v3/backup/run", {"force": True})["result"]
        need(got["all_ok"], "백업 실패: %s" % got["results"])
        zips = list(place.rglob("*.zip"))
        need(zips, "백업 파일이 없다")
        with zipfile.ZipFile(zips[0]) as z:
            need(z.testzip() is None, "백업 파일이 깨졌다")
        need(not list(place.rglob("*.part")), "쓰다 만 파일이 남았다")
        return "파일 %d개" % got["files"]

    def s_settings(self):
        profile = {"name": "김가상", "role": "AI 엔지니어", "contact": "지어낸 연락처", "link": ""}
        self.api.call("PUT", "/api/v3/settings", {"profile": profile, "font_size": 17})
        got = self.api.call("GET", "/api/v3/settings")
        need(got["profile"]["name"] == "김가상" and got["font_size"] == 17, "설정이 저장되지 않았다")
        return "저장 확인"

    # ----- 4. 흉내 AI

    def s_ai(self):
        api = self.api
        tid, oid = self.data.get("target"), self.data.get("cover")
        need(oid, "서류가 없다")
        key = "target:%s:%s" % (tid, oid)
        preview = api.call("GET", "/api/v3/outbound/preview?" + urllib.parse.urlencode(
            {"scope": "target", "target_id": tid, "agent": "claude"}))
        api.call("POST", "/api/v3/outbound/approve", preview["approve_payload"])
        status, _, raw = api.raw("POST", "/api/v3/ai/stream", {
            "mode": "write", "scope_key": key, "target_id": tid, "output_id": oid, "agent": "claude",
            "message": "세워 둔 계획대로 지원 동기 초안을 써 줘.", "selected_source_ids": [self.data["source"]]}, timeout=120)
        need(status == 200, "AI 요청 HTTP %s: %s" % (status, raw[:200].decode("utf-8", "replace")))
        events = parse_sse(raw.decode("utf-8", "replace"))
        need(any(n == "done" for n, _ in events), "끝 신호가 없다: %s" % str(events[-2:])[:300])

        def text():
            det = api.call("GET", "/api/v3/targets/" + tid)
            return next(o for o in det["outputs"] if o["id"] == oid)["content"].get("text", "")

        before = text()
        pending = api.call("GET", "/api/v3/chat/proposals/pending?" + urllib.parse.urlencode({"key": key}))["items"]
        need(pending, "AI 초안 카드가 없다")
        need(text() == before, "받기 전에 글이 바뀌었다")
        item = pending[-1]
        api.call("POST", "/api/v3/chat/proposals/decide", {
            "scope_key": key, "message_id": item["message_id"], "proposal_id": item["proposal_id"], "action": "accept"})
        accepted = text()
        need(accepted != before and len(accepted) > 50, "받은 글이 저장되지 않았다")
        undo = api.call("GET", "/api/v3/chat/proposals/undo?" + urllib.parse.urlencode({"scope_key": key}))
        need(undo.get("available"), "되돌리기가 없다")
        api.call("POST", "/api/v3/chat/proposals/undo", {"scope_key": key, "undo_id": undo["undo"]["undo_id"]})
        need(text() == before, "되돌린 글이 원래와 다르다")
        return "승인 → 초안 → 받기(%d자) → 되돌리기" % len(accepted)

    # ----- 5. PDF

    def require_browser(self):
        if not self.api.call("GET", "/api/v3/health").get("chrome_available"):
            raise Skip("Chrome · Edge 를 찾지 못했다")

    def export(self, kind, oid):
        status, _, raw = self.api.raw("POST", "/api/v3/export/%s/%s" % (kind, oid), {}, timeout=150)
        need(status == 200, "%s HTTP %s: %s" % (kind, status, raw[:200].decode("utf-8", "replace")))
        return raw

    def s_pdf(self):
        """가끔만 실패하는 일이 있어 세 번까지 눌러 본다. 한 번이라도 실패하면 '안 됨'이고, 뒤 단계는 성공한 것으로 본다."""
        self.require_browser()
        errors = []
        for _ in range(3):
            try:
                pdf = self.export("resume-pdf", self.data["resume"])
                need(pdf.startswith(b"%PDF-") and len(pdf) > 2000, "PDF 가 아니다(%d바이트)" % len(pdf))
                break
            except Fail as e:
                errors.append(str(e))
        else:
            raise Fail("3번 모두 실패: %s" % errors[-1])
        (self.out / "resume.pdf").write_bytes(pdf)
        self.data["pdf"] = pdf
        if errors:
            raise Fail("%d번 실패한 뒤에야 만들어졌다: %s" % (len(errors), errors[0]))
        return "이력서 %d바이트" % len(pdf)

    def s_portfolio_pdf(self):
        self.require_browser()
        if not self.data.get("portfolio"):
            raise Skip("포트폴리오 서류가 없다")
        # 요청마다 끊는 연결(close)과 이어 쓰는 연결(keep-alive)을 둘 다, 여러 번. 답을 받다 끊기는 것을 잡는다
        url = urllib.parse.urlsplit(self.api.url)
        path = "/api/v3/export/portfolio-pdf/%s" % self.data["portfolio"]
        headers = {"X-Jaso-Studio": "1", "Content-Type": "application/json"}
        size, errors = 0, []
        for mode in ("close", "keep-alive"):
            con = http.client.HTTPConnection(url.hostname, url.port, timeout=150)
            for n in range(3):
                try:
                    con.request("POST", path, b"{}", dict(headers, Connection=mode))
                    res = con.getresponse()
                    pdf = res.read()
                    need(res.status == 200 and pdf.startswith(b"%PDF-"), "HTTP %s" % res.status)
                    size = len(pdf)
                except (OSError, http.client.HTTPException, Fail) as e:
                    errors.append("%s %d번째: %s %s" % (mode, n + 1, type(e).__name__, e))
                    con.close()
            con.close()
        need(not errors, "%d번 실패: %s" % (len(errors), "; ".join(errors[:2])))
        return "포트폴리오 %d바이트 · close 3번 · keep-alive 3번" % size

    def s_bundle_export(self):
        self.require_browser()
        raw = self.export("bundle", self.data["target"])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            need(z.testzip() is None and names, "한 벌 압축이 깨졌다")
        return "%d개 파일" % len(names)

    def s_pdf_korean(self):
        """받는 사람이 자기 한글 이력서(PDF)를 올렸을 때 글자가 읽히는지. 방금 만든 PDF 를 다시 올려 본다."""
        if "pdf" not in self.data:
            raise Skip("PDF 가 없다")
        got = self.api.call("POST", "/api/v3/extract-file?name=korean.pdf", self.data["pdf"], ctype="application/octet-stream")
        text = got.get("text") or ""
        hangul = len(re.findall("[가-힣]", text))
        need("김가상" in text, "한글 PDF 의 글이 읽히지 않는다(한글 %d자, 이름 없음)" % hangul)
        return "한글 %d자" % hangul

    def s_shots(self):
        if not self.args.shots:
            raise Skip("--shots 를 주지 않았다")
        self.require_browser()
        sys.path.insert(0, str(HERE))
        import cdp_shots
        got = cdp_shots.capture_studio_screens(self.api.url + "/", self.out, company_name="가상정밀")
        return "%s" % (got.get("shots"),)

    # ----- 6. 다시 열기 · 끄기

    def count_servers(self):
        return {p: c for p, c in studio_processes(self.bundle).items() if "launch.py" in c}

    def s_open_again(self):
        first = self.sb.pid_record()
        url = self.api.url + "/"
        self.open_studio()
        time.sleep(2)
        need(self.api.url + "/" == url and self.sb.pid_record() == first, "다른 서버로 바뀌었다")
        servers = self.count_servers()
        need(len(servers) == 1, "프로세스가 %d개다" % len(servers))
        return "같은 주소, 프로세스 1개"

    def stop(self):
        record = self.sb.pid_record()
        proc = self.sb.run_file(self.bundle / STOP_NAME)
        proc.wait(timeout=150)
        # 서버만이 아니라 묶음의 파이썬으로 도는 것은 모두 끝나야 한다(업데이트 뒤 기다리던 부모 포함)
        gone = wait_for(lambda: not studio_processes(self.bundle), 60, step=0.5)
        left = studio_processes(self.bundle)
        need(gone, "끈 뒤에도 프로세스 %d개가 남았다(번호 파일의 번호 %s)" % (len(left), record and record[0]))
        need(self.sb.pid_record() is None, "번호 파일이 남았다")

    def s_stop(self):
        need(self.count_servers(), "끄기 전에 떠 있는 것이 없다")
        self.stop()
        self.api = None
        return "프로세스와 번호 파일 없음"

    def s_stop_when_off(self):
        self.stop()
        return "꺼진 상태에서 눌러도 문제 없음"

    def s_reopen(self):
        self.open_studio()
        got = self.api.call("GET", "/api/v3/sources/" + self.data["source"])["source"]
        need(got["title"] == self.data["title"], "경험의 제목이 달라졌다")
        need(got["numbers"][0]["checked"] == "확인됨", "숫자 확인이 사라졌다")
        need(len(got["attachments"]) == self.data["attachments"], "첨부가 달라졌다")
        tgt = self.api.call("GET", "/api/v3/targets/" + self.data["target"])
        need(any(o["id"] == self.data["cover"] for o in tgt["outputs"]), "서류가 사라졌다")
        need(self.api.call("GET", "/api/v3/settings")["profile"]["name"] == "김가상", "설정이 사라졌다")
        return "자료 그대로"

    def s_port_blocked(self):
        """쓰려는 포트를 남이 잡고 있을 때. --port 를 주면 '까닭을 알리고 멈춤', 아니면 '다음 포트로 열림'을 본다."""
        port = self.sb.port or DEFAULT_PORT
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            if not IS_WIN:      # 방금 끈 서버의 TIME_WAIT 때문에 못 잡는 것을 막는다(윈도우에서는 이 옵션이 뜻이 다르다)
                blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                blocker.bind(("127.0.0.1", port))
            except OSError:
                raise Skip("포트 %d 이 이미 쓰이고 있다" % port)
            blocker.listen(1)
            if not self.sb.port:
                url = self.open_studio()
                need(url != "http://127.0.0.1:%d/" % port, "막힌 포트를 그대로 썼다")
                self.stop()
                return "기본 포트가 막히면 %s" % url
            log = self.sb.config / "studio_launcher.log"
            before = log.stat().st_size if log.is_file() else 0
            self.sb.browser_log.unlink(missing_ok=True)
            self.sb.run_file(self.bundle / OPEN_NAME)
            said = wait_for(lambda: log.is_file() and "다른 프로그램" in log.read_bytes()[before:].decode("utf-8", "replace"), 30)
            need(said, "까닭을 적지 않았다: %s" % self.tail())
            need(wait_for(lambda: not self.count_servers(), 10), "열지 못했는데 프로세스가 남았다")
            need(not self.sb.browser_log.exists(), "열지 못했는데 브라우저를 열었다")
        return "지정 포트가 막히면 까닭을 알리고 멈춘다(기본 포트 이동은 --port 없이)"

    def s_double_open(self):
        """아직 뜨기 전에 '열기'를 두 번 누른다. 서버는 하나, 오류 없이 둘째는 그 화면을 열고 끝난다."""
        log = self.sb.config / "studio_launcher.log"
        before = log.stat().st_size if log.is_file() else 0
        try:
            self.sb.browser_log.unlink(missing_ok=True)
            first, second = self.sb.run_file(self.bundle / OPEN_NAME), self.sb.run_file(self.bundle / OPEN_NAME)
            wait_for(lambda: self.sb.browser_log.is_file(), OPEN_WAIT)
            wait_for(lambda: first.poll() is not None or second.poll() is not None, OPEN_WAIT)
            time.sleep(3)
            servers = self.count_servers()
            need(len(servers) == 1, "서버 프로세스가 %d개 떴다. 기록: %s" % (len(servers), self.tail(300)))
            said = log.read_bytes()[before:].decode("utf-8", "replace") if log.is_file() else ""
            need("[ERROR]" not in said, "오류를 알렸다: %s" % said[-300:])
            need(first.poll() in (None, 0) and second.poll() in (None, 0), "실패한 누름이 있다")
            return "서버 1개, 오류 없음"
        finally:
            self.cleanup_processes()

    def s_leftovers(self):
        """끈 뒤에 남는 것과, 도중에 꺼져 남은 찌꺼기를 다음에 열 때 치우는지."""
        stray = [p for p in self.sb.config.glob("run/*.stop")]
        need(not stray, "끄기 알림 파일이 남았다")
        place = self.sb.home / "백업 (외장)" / "자소서 백업"
        if not place.is_dir():
            raise Skip("백업 자리가 없다")
        junk = place / "자소서-백업-19990101-000000.zip.part"
        junk.write_text("x", encoding="utf-8")
        os.utime(junk, (time.time() - 3600,) * 2)
        self.open_studio()
        try:
            need(wait_for(lambda: not junk.exists(), 30), "쓰다 만 백업 파일이 그대로다")
        finally:
            self.stop()
            self.api = None
            junk.unlink(missing_ok=True)
        return "열 때 치움"

    def readable_after_move(self, expect_version=None):
        """폴더 이름을 바꾸고 다른 자리로 옮겨 연다. 돌려주는 것: 옮긴 뒤 열린 판."""
        home = self.bundle
        moved = self.work / "옮긴 곳 (새 이름)" / "커리어 스튜디오 새 이름"
        moved.parent.mkdir(exist_ok=True)
        os.rename(longpath(home), longpath(moved))
        self.bundle = moved
        try:
            self.open_studio(expect_version=expect_version)
            got = self.api.call("GET", "/api/v3/sources/" + self.data["source"])["source"]
            need(got["title"] == self.data["title"], "옮긴 뒤 경험의 제목이 달라졌다")
            version = self.api.call("GET", "/api/v3/updates/status").get("version")
            self.stop()
            return version
        finally:
            self.api = None
            self.cleanup_processes()
            os.rename(longpath(moved), longpath(home))
            self.bundle = home

    def s_folder_move(self):
        if "source" not in self.data:
            raise Skip("만든 자료가 없다")
        if self.args.long_path:
            raise Skip("긴 경로 회차에서는 옮기지 않는다")
        return "옮겨도 %s 판으로 열리고 자료 그대로" % self.readable_after_move()

    def s_untouched(self):
        problems = check_manifest(self.bundle)
        need(not problems, "프로그램 폴더가 바뀌었다 %d건: %s" % (len(problems), "; ".join(problems[:5])))
        return "받은 폴더에 아무것도 쓰지 않았다"

    def s_vault_place(self):
        """탐색기의 '문서'를 옮겨 둔 PC 에서도 자료는 홈의 Documents 에 두고(동기화 폴더 밖), 그 자리를 안내에 적었는지."""
        if not self.args.moved_documents:
            raise Skip("--moved-documents 를 주지 않았다")
        shell = pathlib.Path(self.args.moved_documents)
        need(self.sb.vault.is_dir(), "홈의 Documents 에 '자소서 금고'가 없다")
        need(not (shell / "자소서 금고").exists(), "동기화되는 문서 폴더에 자료가 생겼다")
        guide = "".join(p.read_text(encoding="utf-8-sig") for p in self.bundle.glob("1. 처음 읽어 주세요*"))
        need("OneDrive" in guide, "안내에 자료의 실제 자리가 없다")
        return "홈의 Documents 에 있고 안내에도 적혀 있다"

    def cleanup_processes(self):
        """검사기가 띄운 것만 번호로 끈다."""
        if self.bundle is None:
            return
        for pid in studio_processes(self.bundle):
            kill_pid(pid)
        for proc in self.sb.procs:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        (self.sb.vault / ".studio_v3.pid").unlink(missing_ok=True)

    # ----- 차례

    def run_bundle(self):
        if not self.step("extract", "한글 · 특수 글자 폴더에 풀기", self.s_extract):
            return
        self.step("manifest", "묶음 정보의 목록과 지문", self.s_manifest)
        if self.args.zone:
            self.step("zone", "인터넷 표시 붙이기", self.mark_internet)
        try:
            if not self.step("open", "'열기' → 주소 → health", self.s_open):
                self.api = None
            for key, title, fn in (
                ("assets", "첫 화면과 js · css · 글꼴", self.s_assets),
                ("sources", "경험 만들기 · 고치기 · 충돌 · 숫자", self.s_sources),
                ("upload", "파일 올리기 txt · docx · pdf", self.s_upload),
                ("target", "지원할 곳과 서류 저장", self.s_target),
                ("approval", "승인 없이 보내면 428", self.s_approval),
                ("trash", "휴지통과 되살리기", self.s_trash),
                ("backup", "백업", self.s_backup),
                ("settings", "설정 저장", self.s_settings),
                ("ai", "흉내 AI: 승인 → 초안 → 받기 → 되돌리기", self.s_ai),
                ("pdf", "이력서 PDF", self.s_pdf),
                ("portfolio_pdf", "포트폴리오 PDF", self.s_portfolio_pdf),
                ("bundle_export", "지원서 한 벌 내보내기", self.s_bundle_export),
                ("pdf_korean", "한글 PDF 올려 글 뽑기", self.s_pdf_korean),
                ("shots", "화면 사진", self.s_shots),
                ("vault_place", "옮긴 '문서' 폴더에 금고", self.s_vault_place),
                ("open_again", "떠 있을 때 또 열기", self.s_open_again),
                ("stop", "'끄기' 뒤 남는 것 없음", self.s_stop),
            ):
                self.step(key, title, fn, needs_server=True)
            self.step("stop_off", "꺼진 상태에서 '끄기'", self.s_stop_when_off)
            if "target" in self.data:
                self.step("reopen", "다시 열면 자료 그대로", self.s_reopen)
                self.step("stop2", "다시 '끄기'", self.s_stop_when_off)
                self.api = None
                self.step("leftovers", "끈 뒤 남는 것과 다음에 치우기", self.s_leftovers)
                self.step("folder_move", "프로그램 폴더를 옮기고 열기", self.s_folder_move)
            self.cleanup_processes()
            self.step("port_blocked", "포트가 막혔을 때", self.s_port_blocked)
            self.cleanup_processes()
            self.step("double_open", "뜨기 전에 '열기' 두 번", self.s_double_open)
            self.step("untouched", "받은 폴더는 그대로", self.s_untouched)
        finally:
            self.api = None
            self.cleanup_processes()

    # ----- 7. 업데이트

    def run_update(self):
        args = self.args
        release = pathlib.Path(args.update_release).resolve()
        meta = json.loads((release / "studio.json").read_text(encoding="utf-8"))
        new = meta["version"]
        state = {}

        def u_old():
            self.bundle = self.unpack(args.update_from, self.work / ("이전 판 & (%s)!" % new))
            need(not check_manifest(self.bundle), "이전 판 묶음이 목록과 다르다")
            with open(self.bundle / "engine/tools/release/channel/version.json", encoding="utf-8") as f:
                state["old"] = json.load(f)["version"]
            # 자동 확인은 끈다. 검사 중 GitHub 의 실제 최신 판을 읽어 결과가 흔들리지 않게 한다
            base = (self.bundle / "engine").resolve()
            folder = self.sb.config / "studio-versions" / hashlib.sha256(str(base).encode()).hexdigest()[:20]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "auto.json").write_text('{"enabled": false}', encoding="utf-8")
            self.open_studio(expect_version=state["old"])
            self.s_sources()
            self.s_upload()
            self.s_target()
            self.s_settings()
            self.stop()
            self.api = None
            return "판 %s 에서 자료 만듦" % state["old"]

        def u_download():
            overlay = self.work / "overlay.py"
            overlay.write_text(OVERLAY, encoding="utf-8")
            arch = platform.machine().lower()
            if IS_WIN:
                py = self.bundle / "runtime" / ("python-arm64" if arch == "arm64" else "python-amd64") / "python.exe"
            else:
                py = self.bundle / "runtime" / ("python-arm64" if arch == "arm64" else "python-x86_64") / "bin/python3"

            def start():
                with open(self.sb.launch_log, "ab") as log:
                    proc = subprocess.Popen(
                        [str(py), "-X", "utf8", "-B", "-s", str(overlay), str(self.bundle / "engine"), str(release)],
                        env=self.sb.env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=str(self.work),
                        creationflags=0x08000000 if IS_WIN else 0)
                self.sb.procs.append(proc)
                return proc

            self.open_studio(how=start, expect_version=state["old"])
            found = self.api.call("POST", "/api/v3/updates/check", {}, timeout=120)
            need(found.get("available") and found.get("latest") == new, "새 판을 찾지 못했다: %s" % found)
            got = self.api.call("POST", "/api/v3/updates/install", {"digest": found["digest"]}, timeout=180)
            need(got.get("pending") == new, "받지 못했다: %s" % got)
            return "%s → %s 받음" % (state["old"], new)

        def u_restart():
            tab = "0123456789abcdef" * 2
            need(self.api.raw("GET", "/")[0] == 200, "첫 화면")
            status, _, raw = self.api.raw("POST", "/api/v3/updates/session", {"tab": tab})
            if status == 404:
                raise Skip("이전 판에는 '다시 열기'가 없다")
            status, _, raw = self.api.raw("POST", "/api/v3/updates/restart", {"tab": tab})
            if status == 404:
                raise Skip("이전 판에는 '다시 열기'가 없다")
            got = json.loads(raw)
            need(status == 200 and got.get("restart"), "다시 열지 않았다: %s" % got.get("reason", got))

            def switched():
                try:
                    s, _, body = self.api.raw("GET", "/api/v3/updates/status", timeout=3)
                    return s == 200 and json.loads(body).get("version") == new
                except (OSError, ValueError):
                    return False

            need(wait_for(switched, 150, step=0.5), "새 판이 뜨지 않았다: %s" % self.tail())
            return "같은 주소에 %s" % new

        def u_reopen():
            self.stop()
            self.api = None
            self.open_studio(expect_version=new)
            self.s_reopen()
            status, _, page = self.api.raw("GET", "/")
            need(status == 200 and b'id="root"' in page, "화면이 없다")
            self.stop()
            self.api = None
            need(not check_manifest(self.bundle), "받은 폴더가 바뀌었다")
            return "%s 로 열리고 자료 그대로, 받은 폴더 그대로" % new

        def u_moved():
            # 옮긴 뒤에도 새 판이어야 하는 것은 그 기능이 든 묶음(새 실행기)뿐이다. 옛 묶음은 자료가 읽히는지만 본다
            upgrade = self.bundle / "engine/tools/release/upgrade.py"
            adopts = "def _adopt(" in upgrade.read_text(encoding="utf-8")
            got = self.readable_after_move()
            if not adopts and got != new:
                raise Skip("옛 묶음의 실행기는 옮기면 %s 판으로 열린다(자료는 읽힘)" % got)
            need(got == new, "옮긴 뒤 %s 판으로 열렸다(기대 %s)" % (got, new))
            return "옮겨도 %s" % new

        try:
            if self.step("update_old", "이전 판 열어 자료 만들기", u_old):
                if self.step("update_download", "이전 판의 업데이트 코드로 새 판 받기", u_download):
                    self.step("update_restart", "앱 안에서 다시 열기", u_restart)
                    if self.step("update_reopen", "끄고 '열기'로 다시 열기", u_reopen):
                        self.step("update_moved", "업데이트 뒤 폴더를 옮기고 열기", u_moved)
        finally:
            self.api = None
            self.cleanup_processes()

    def finish(self):
        for name, path in (("launcher.log", self.sb.config / "studio_launcher.log"),
                           ("launch-output.log", self.sb.launch_log),
                           ("server.log", self.sb.vault / "career_db" / "logs" / "server.log")):
            if path.is_file():
                (self.out / name).write_text(self.clean(path.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        count = {s: sum(r["state"] == s for r in self.results) for s in ("됨", "안 됨", "건너뜀")}
        report = {"ok": not count["안 됨"] and bool(self.results), "count": count, "platform": sys.platform,
                  "os": platform.platform(), "facts": self.facts,
                  "options": {k: bool(v) if k in ("moved_documents",) else v for k, v in vars(self.args).items()
                              if k in ("codepage", "zone", "long_path", "moved_documents", "port")},
                  "steps": self.results}
        (self.out / "dist_smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        failed = [r["key"] for r in self.results if r["state"] == "안 됨"]
        print("\n요약: 됨 %d · 안 됨 %d · 건너뜀 %d · 안 된 칸: %s"
              % (count["됨"], count["안 됨"], count["건너뜀"], ", ".join(failed) or "없음"), flush=True)
        return 0 if report["ok"] else 1


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="커리어 스튜디오 배포본 검사기")
    ap.add_argument("bundle", nargs="?", help="검사할 묶음 zip 또는 푼 폴더")
    ap.add_argument("--work", required=True, help="빈 작업 폴더(지어낸 홈과 푼 묶음을 둔다)")
    ap.add_argument("--out", required=True, help="결과 JSON · 로그 · PDF · 화면 사진을 둘 폴더")
    ap.add_argument("--port", type=int, default=0, help="JASO_PORT 로 줄 포트. 0이면 제품의 기본 포트")
    ap.add_argument("--update-from", help="이전 판 묶음 zip")
    ap.add_argument("--update-release", help="시험할 studio.json · studio-engine.zip 이 든 폴더")
    ap.add_argument("--codepage", type=int, help="(Windows) 이 콘솔 코드 페이지에서 bat 을 연다. 예: 949")
    ap.add_argument("--zone", action="store_true", help="(Windows) 모든 파일에 인터넷 표시를 단다")
    ap.add_argument("--long-path", type=int, default=0, help="가장 긴 파일 경로가 이 글자 수가 되는 깊이에 푼다")
    ap.add_argument("--moved-documents", help="탐색기의 '문서'를 옮겨 둔 자리(레지스트리는 부르는 쪽이 바꾼다)")
    ap.add_argument("--shots", action="store_true", help="화면 사진을 찍는다")
    args = ap.parse_args(argv)
    if not args.bundle and not args.update_from:
        ap.error("묶음이나 --update-from 가운데 하나는 있어야 한다")
    if bool(args.update_from) != bool(args.update_release):
        ap.error("--update-from 과 --update-release 는 함께 준다")
    try:
        checker = Checker(args)
    except Fail as e:
        print(e, file=sys.stderr)
        return 2
    try:
        if args.bundle:
            checker.run_bundle()
        if args.update_from:
            if args.bundle:
                # 앞 검사의 자료가 섞이지 않게 새 홈에서 시작한다
                checker.data = {}
                checker.sb = Sandbox(checker.work / "update", args.port, codepage=args.codepage)
            checker.run_update()
    finally:
        code = checker.finish()
    return code


if __name__ == "__main__":
    sys.exit(main())
