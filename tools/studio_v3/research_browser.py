"""커리어 스튜디오에서 승인된 공고와 공개 기업 자료만 읽는 브라우저 어댑터."""
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.parse

import browser_bridge
import browser_runtime as runtime
import company_intel as legacy
import exp_fetch
import osutil

BrowserError = runtime.BrowserError


def status():
    name = "Aside" if legacy.has_aside() else next(iter(runtime.installed_browsers()), "")
    return {"aside_available": name == "Aside", "browser": name, "browser_available": bool(name)}


def _blocked(result):
    title = result.get("title") or ""
    preview = (result.get("text") or "")[:600]
    path = urllib.parse.urlsplit(result.get("url") or "").path
    return (re.search(r"^/sorry/|/(?:login|signin)(?:/|$)", path, re.I)
            or re.search(r"^(?:로그인|sign in|log in|just a moment|access denied|보안 확인)", title, re.I)
            or re.search(r"비정상적인 트래픽|unusual traffic|verify you are human|로봇이 아닙니다|"
                         r"로그인(?:이 필요| 후 (?:확인|열람|이용))|자동입력 방지", preview, re.I))


class ResearchBrowser:
    def __init__(self, selected=None):
        self.name = status()["browser"] if selected is None else selected
        self._temp = None
        self._node = None
        self.stopped = False
        self.notice = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._temp:
            self._temp.cleanup()

    def _run(self, action, args):
        if self.stopped:
            raise BrowserError(self.notice)
        executable = runtime.installed_browsers().get(self.name)
        if not executable:
            raise BrowserError("승인한 브라우저를 찾지 못했어요. 설치 상태를 확인해 주세요.")
        if self._node is None:
            self._temp = tempfile.TemporaryDirectory(prefix="studio-public-", ignore_cleanup_errors=True)
            self._node = runtime.prepare(Path(self._temp.name))
        folder = self._node.parent
        source = folder / (action + ".cjs")
        source.write_text(browser_bridge.script(action), encoding="utf-8")
        # CLI 개인 설정, API 키, 디버거 옵션, 브라우저 프로필을 넘기지 않는다.
        env = {k: os.environ[k] for k in (
            "PATH", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SYSTEMROOT",
            "WINDIR", "TEMP", "TMP", "TMPDIR", "COMSPEC", "LANG", "SYSTEMDRIVE",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "PROGRAMW6432",
            "ALLUSERSPROFILE", "PUBLIC", "HOMEDRIVE", "HOMEPATH"
        ) if k in os.environ}
        try:
            data = json.dumps({"executable": executable, "args": args}, ensure_ascii=False).encode()
            child = subprocess.run([str(self._node), str(source)], input=data, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, timeout=70, env=env, cwd=folder,
                                   **osutil.no_window_kwargs())
            if child.returncode:
                raise BrowserError("공개 페이지를 열지 못했어요. 접근 제한이나 브라우저 설정을 확인해 주세요.")
            msg = child.stdout.decode("utf-8").split("<<<ASIDE_JSON_BEGIN>>>", 1)[-1]
            result = json.loads(msg.rsplit("<<<ASIDE_JSON_END>>>", 1)[0])
            if not isinstance(result, dict):
                raise ValueError()
            exp_fetch.check_url(result.get("url"))
        except (ValueError, OSError, subprocess.TimeoutExpired, legacy.exp.ExpError) as exc:
            raise BrowserError("공개 페이지의 내용을 확인하지 못했어요.") from exc
        if _blocked(result):
            raise BrowserError("로그인 또는 보안 확인이 필요해 자동 수집을 멈췄어요.")
        return result

    def search(self, query):
        if not self.name or self.stopped:
            return []
        if self.name == "Aside":
            return legacy._aside_search(query, timeout=50)
        try:
            data = self._run("search", {"engine": "google", "q": query})
            return [r for r in data.get("results", []) if isinstance(r, dict) and isinstance(r.get("url"), str)]
        except BrowserError as exc:
            self.notice, self.stopped = str(exc), True
            return []

    def _fetch(self, url, dest, wait, posting=False):
        url = exp_fetch.check_url(url)
        result = self._run("fetch", {"url": url, "waitMs": wait, "posting": posting})
        title = " ".join(str(result.get("title") or "").split())[:350]
        body = str(result.get("text") or "").strip()
        if not body:
            return "", ""
        meta = json.dumps(result.get("meta") or {}, ensure_ascii=False)
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        record = "URL: %s\nTITLE: %s\nFETCHED_AT: %s\nMETA_JSON: %s\n\n%s" % (
            result["url"], title, stamp, meta, body)
        Path(str(dest) + ".txt").write_text(record, encoding="utf-8")
        return title, body

    def fetch_to(self, url, dest, wait_ms, timeout):
        if self.name == "Aside":
            return legacy._aside_fetch_to(url, dest, wait_ms=wait_ms, timeout=timeout)
        try:
            return self._fetch(url, dest, wait_ms)
        except BrowserError as exc:
            self.notice = str(exc)
            return "", ""

    def posting(self, url):
        if not self.name:
            raise BrowserError("사용 가능한 브라우저를 찾지 못했어요.")
        if self.name == "Aside":
            return exp_fetch.fetch(url)

        def runner(cmd, text, cwd, timeout):
            get = lambda key: cmd[cmd.index(key) + 1]
            _, body = self._fetch(get("--url"), get("--out"), int(get("--wait")), posting=True)
            return (0 if body else 1), "", ""

        return exp_fetch.fetch(url, runner=runner)
