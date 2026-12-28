"""커리어 스튜디오에서 승인된 공고와 공개 기업 자료만 읽는 브라우저 어댑터."""
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

import browser_bridge
import browser_runtime as runtime
import company_intel as legacy
import exp_company
import exp_fetch
import osutil
import pdf_fetch

BrowserError = runtime.BrowserError


def temporary_directory(prefix):
    # Python 3.9에는 ignore_cleanup_errors 인자가 없다.
    options = {"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}
    return tempfile.TemporaryDirectory(prefix=prefix, **options)


def status():
    name = "Aside" if legacy.has_aside() else next(iter(runtime.installed_browsers()), "")
    return {"aside_available": name == "Aside", "browser": name, "browser_available": bool(name)}


def _blocked(result):
    return exp_fetch.blocked_reason(result.get("url"), result.get("title"), result.get("text"))


NOT_OPENED = "공개 페이지를 열지 못했어요. 주소가 맞는지 먼저 봐 주세요. 맞다면 접근을 막아 둔 곳일 수 있어요."
ERROR_PAGE = "없는 페이지이거나 사이트가 오류 화면을 보여 읽지 않았어요. 주소가 맞는지 봐 주세요."


class ResearchBrowser:
    def __init__(self, selected=None):
        self.name = status()["browser"] if selected is None else selected
        self._temp = None
        self._node = None
        self.notice = ""
        self._walls = []          # 로그인 · 보안 확인 화면이라 읽지 않은 곳(사이트 이름)
        self.dropped = {}         # 읽지 못해 버린 PDF 주소 → 까닭
        self.unread = {}          # 읽지 못한 그 밖의 주소 → 까닭

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._temp:
            self._temp.cleanup()

    def _run(self, action, args, *, timeout=70):
        executable = runtime.installed_browsers().get(self.name)
        if not executable:
            raise BrowserError("승인한 브라우저를 찾지 못했어요. 설치 상태를 확인해 주세요.")
        if self._node is None:
            self._temp = temporary_directory("studio-public-")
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
                                   stderr=subprocess.DEVNULL, timeout=timeout, env=env, cwd=folder,
                                   **osutil.no_window_kwargs())
            if child.returncode:
                raise BrowserError(NOT_OPENED)
            msg = child.stdout.decode("utf-8").split("<<<ASIDE_JSON_BEGIN>>>", 1)[-1]
            result = json.loads(msg.rsplit("<<<ASIDE_JSON_END>>>", 1)[0])
            if not isinstance(result, dict):
                raise ValueError()
            exp_fetch.check_url(result.get("url"))
        except (ValueError, OSError, subprocess.TimeoutExpired, legacy.exp.ExpError) as exc:
            raise BrowserError("공개 페이지의 내용을 확인하지 못했어요.") from exc
        if _blocked(result):
            self._wall(args.get("url") or result.get("url"))
            raise BrowserError(exp_fetch.BLOCKED_MESSAGE)
        return result

    def _wall(self, url):
        host = urllib.parse.urlsplit(url or "").hostname or "google.com"
        if host not in self._walls:
            self._walls.append(host)
        self.notice = "로그인 또는 보안 확인 화면이라 읽지 않은 곳: %s." % ", ".join(self._walls[:5])

    def search(self, query):
        """웹 검색은 Aside 로만 한다. Chrome · Edge 의 Google 자동 검색은 번번이 보안 확인에 막혔다."""
        if self.name != "Aside":
            return []
        del legacy.SEARCH_WALLS[:]
        found = legacy._aside_search(query, timeout=50)
        for url in legacy.SEARCH_WALLS:
            self._wall(url)
        return found

    def _fetch(self, url, dest, wait, posting=False, deep=False):
        url = exp_fetch.check_url(url)
        args = {"url": url, "waitMs": wait, "posting": posting and not deep, "settle": not posting}
        if deep:
            args["deep"] = True  # 상세 읽기는 페이지의 기존 내용만 읽으므로 예전 펼치기 동작을 부르지 않는다.
        result = self._run("fetch", args)
        return self._save_page(result, dest, deep=deep)

    def _save_page(self, result, dest, *, deep=False):
        title = " ".join(str(result.get("title") or "").split())[:350]
        body = str(result.get("text") or "").strip(" \r\n" if deep else None)
        if not body and not deep:
            return "", ""
        meta = json.dumps(result.get("meta") or {}, ensure_ascii=False)
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        head = "URL: %s\nTITLE: %s\nFETCHED_AT: %s\nHTTP_STATUS: %s\nMETA_JSON: %s" % (
            result["url"], title, stamp, result.get("status") or 0, meta)
        if deep and result.get("note"):
            head += "\nNOTE: " + result["note"]
        record = head + "\n\n" + body
        Path(str(dest) + ".txt").write_text(record, encoding="utf-8")
        if deep and isinstance(result.get("deep"), dict):
            Path(str(dest) + ".deep.json").write_text(json.dumps(result["deep"], ensure_ascii=False), encoding="utf-8")
        return title, body

    def _pdf_to(self, url, dest):
        """PDF 면 (제목, 본문), 아니면 None."""
        got = pdf_fetch.read(url)
        if got is None:
            return None
        if not got["text"]:
            self.dropped[url] = got["reason"]
            return "", ""
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        Path(str(dest) + ".txt").write_text(
            "URL: %s\nTITLE: \nFETCHED_AT: %s\n\n%s" % (got["url"], stamp, got["text"]), encoding="utf-8")
        return "", got["text"]

    def fetch_to(self, url, dest, wait_ms, timeout):
        legacy.check_research_url(url, exp_company.load_rules(), resolve=False)
        read = self._pdf_to(url, dest)
        if read is not None:
            return read
        if not self.name:
            self.unread[url] = "이 컴퓨터에 웹 페이지를 읽을 브라우저(Chrome이나 Edge)가 없어요."
            return "", ""
        if self.name == "Aside":
            title, body = legacy._aside_fetch_to(url, dest, wait_ms=wait_ms, timeout=timeout)
            saved = Path(str(dest) + ".txt")
            if body and exp_fetch.blocked_reason(exp_fetch.saved_url(str(saved)) or url, title, body):
                saved.unlink(missing_ok=True)
                self._wall(url)
                self.unread[url] = exp_fetch.BLOCKED_MESSAGE
                return "", ""
            return title, body
        try:
            return self._fetch(url, dest, wait_ms)
        except BrowserError as exc:
            self.unread[url] = str(exc)
            return "", ""

    def _check_link_page(self, source_url, page, rules):
        status = page.get("status") or 0
        if status in (401, 403, 429) or page.get("note") == "research_blocked" or _blocked(page):
            self._wall(source_url)
            raise BrowserError(exp_fetch.BLOCKED_MESSAGE)
        try:
            legacy.check_research_url(page.get("url"), rules)
        except legacy.exp.ExpError as exc:
            if exc.message == exp_fetch.BLOCKED_MESSAGE:
                self._wall(source_url)
            raise
        if exp_company.is_error_page(page.get("title"), status, rules):
            raise BrowserError(ERROR_PAGE)

    @staticmethod
    def _public_links(rows, rules):
        if not isinstance(rows, list):
            return []
        seen = set()
        links = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                url = legacy.check_research_url(row.get("url"), rules, resolve=False)
            except (ValueError, legacy.exp.ExpError):
                continue
            url = urllib.parse.urldefrag(url).url
            if url in seen:
                continue
            seen.add(url)
            label = row.get("text")
            text = " ".join(label.split())[:160] if isinstance(label, str) else ""
            links.append({"url": url, "text": text})
        return links

    def fetch_links_to(self, url, dest, wait_ms=4000, timeout=45) -> tuple:
        """공개 HTML 원문을 남기고 (제목, 본문, 페이지에 달린 링크)를 돌려준다."""
        rules = exp_company.load_rules()
        try:
            if not self.name:
                raise BrowserError("이 컴퓨터에 웹 페이지를 읽을 브라우저(Chrome이나 Edge)가 없어요.")
            requested = legacy.check_research_url(url, rules)
            policy = legacy.research_page_policy(rules)
            if self.name == "Aside":
                with tempfile.TemporaryDirectory(prefix="studio-links-") as folder:
                    staged = Path(folder) / "page"
                    title, body = legacy._aside_fetch_to(requested, staged, wait_ms=wait_ms, timeout=timeout, link_policy=policy)
                    saved = staged.with_suffix(".txt")
                    page = {"url": exp_fetch.saved_url(saved), "status": exp_fetch.saved_status(saved),
                            "title": title, "text": body, "note": exp_fetch._saved_head(saved, "NOTE: ")}
                    if not page["url"]:
                        raise BrowserError(NOT_OPENED)
                    self._check_link_page(requested, page, rules)
                    if not body:
                        raise BrowserError(NOT_OPENED)
                    sidecar = staged.with_suffix(".links.json")
                    links = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else []
                    links = self._public_links(links, rules)
                    shutil.copyfile(saved, str(dest) + ".txt")
                    return title, body, links
            page = self._run("fetch", {"url": requested, "waitMs": wait_ms, "settle": True,
                                       "links": True, "researchLinks": policy}, timeout=timeout)
            self._check_link_page(requested, page, rules)
            if not str(page.get("text") or "").strip():
                raise BrowserError(NOT_OPENED)
            links = self._public_links(page.get("links"), rules)
            title, body = self._save_page(page, dest)
            return title, body, links
        except (BrowserError, legacy.exp.ExpError) as exc:
            self.unread[url] = str(exc)
        except (OSError, TypeError, ValueError):
            self.unread[url] = NOT_OPENED
        return "", "", []

    def posting(self, url, *, deep=False):
        """승인한 브라우저로 공고를 읽는다. Studio의 상세 모드는 그림에서 얻은 글을 따로 돌려준다."""
        if not self.name:
            raise BrowserError("사용 가능한 브라우저를 찾지 못했어요.")
        if self.name == "Aside":
            if deep:
                return exp_fetch.fetch(url, deep=True, read_image=_read_posting_image)
            return exp_fetch.fetch(url)

        def runner(cmd, text, cwd, timeout):
            get = lambda key: cmd[cmd.index(key) + 1]
            if deep:
                self._fetch(get("--url"), get("--out"), int(get("--wait")), posting=True, deep=True)
                return 0, "", ""
            _, body = self._fetch(get("--url"), get("--out"), int(get("--wait")), posting=True)
            return (0 if body else 1), "", ""

        if deep:
            return exp_fetch.fetch(url, runner=runner, deep=True)
        return exp_fetch.fetch(url, runner=runner)


def _read_posting_image(raw):
    try:
        from posting_ocr import read_image
    except ImportError as exc:
        raise ValueError("로컬 그림 읽기 도구를 불러오지 못했어요.") from exc
    return read_image(raw)
