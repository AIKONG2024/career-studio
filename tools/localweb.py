#!/usr/bin/env python3
"""이 Mac에서만 열리는 화면들의 서버 바탕.

글 쓰는 프로그램(tools/writer/server.py)과 정답지 검토 화면(tools/annotate/review.py)이 같이 쓴다.
지키는 것을 한 곳에 두려고 뺐다. 화면마다 다른 것(주소마다 하는 일)은 Handler.api 를 채워서 만든다.

지키는 것:
  - 127.0.0.1 에만 묶는다. 다른 기기에서는 열리지 않는다.
  - Host 머리말이 127.0.0.1:<포트> 나 localhost:<포트> 가 아니면 403.
  - 바꾸는 요청(PUT, POST)은 화면마다 정한 머리말(예: X-Jaso-Writer: 1)과 Content-Type: application/json 이 있어야 한다.
    Origin 머리말이 있으면 같은 주소여야 한다. 아니면 403. (다른 웹 화면이 이 서버에 몰래 쓰지 못하게 한다.)
  - 화면 파일은 그 화면의 web 폴더 안의 것과, 따로 이름을 붙여 준 파일(extra)만 준다. 캐시하지 않게 해서 화면을 고치면 바로 보인다.
  - 화면이 바깥 주소(CDN, 글꼴, 그림)를 부르지 못하게 브라우저에 알린다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).

시험은 tools/tests/test_writer.py(글 쓰는 프로그램을 통해)와 tools/tests/test_review.py 에 있다.
"""
import hashlib
import http.client
import http.server
import json
import os
import pathlib
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse

_TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
import osutil  # noqa: E402

HOST = "127.0.0.1"
MAX_BODY = 8 * 1024 * 1024          # 받는 글의 가장 큰 크기
MAX_DRAIN_BODY = 64 * 1024          # 읽지 않은 작은 본문은 비워 연결을 살리고, 이보다 크면 연결을 닫는다
JSON_TYPE = "application/json"
# 화면이 바깥 주소(CDN, 글꼴, 그림)를 부르지 못하게 브라우저에 알린다. 화면 안에 적은 스크립트와 모양은 된다
CONTENT_POLICY = ("default-src 'self'; script-src 'self'; style-src 'self'; style-src-elem 'self'; "
                  "style-src-attr 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
                  "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'none'")
FILE_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
              ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8", ".map": "application/json; charset=utf-8",
              ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".ico": "image/x-icon",
              ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


class Refuse(Exception):
    """요청을 받지 않는다. 응답은 {"error": 한국어 설명, "code": 짧은 영어 코드}."""

    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


class Handler(http.server.BaseHTTPRequestHandler):
    """요청 하나를 받는다. 화면마다 api(method, segs, query, body)를 채우고, 아는 잘못은 app_error 에서 답한다."""
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30
    methods = ("GET", "PUT", "POST")

    def version_string(self):
        return self.server.server_label

    def log_message(self, fmt, *args):
        if self.server.verbose:
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    # ----- 보내기

    def _finalize_request_body(self):
        """요청 하나를 끝내기 전 읽지 않은 본문이 남아 있으면 작을 때는 비우고 클 때는 연결을 닫는다."""
        if getattr(self, "_body_finalized", False):
            return
        self._body_finalized = True
        if self.close_connection:
            return
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return
        raw_cl = self.headers.get("Content-Length")
        if raw_cl is None or not str(raw_cl).strip():
            return
        try:
            total = int(raw_cl)
        except ValueError:
            self.close_connection = True
            return
        if total < 0:
            self.close_connection = True
            return
        remaining = total - getattr(self, "_body_bytes_read", 0)
        if remaining <= 0:
            return
        if remaining > MAX_DRAIN_BODY:
            self.close_connection = True
            return
        try:
            left = remaining
            while left > 0:
                chunk = self.rfile.read(min(left, 8192))
                if not chunk:
                    self.close_connection = True
                    return
                self._body_bytes_read = getattr(self, "_body_bytes_read", 0) + len(chunk)
                left -= len(chunk)
        except (OSError, ValueError):
            self.close_connection = True

    def send(self, status, data: bytes, ctype, more=()):
        self._finalize_request_body()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        # 이 서버가 켜진 때(다시 켜지면 바뀐다)와, 켜진 뒤에 코드가 바뀌었는지. 화면이 보고 '새로 고침'이나 '다시 켜기'를 띄운다
        self.send_header("X-Jaso-Started", self.server.started)
        if self.server.stale():
            self.send_header("X-Jaso-Stale", "1")
        more_list = list(more or ())
        has_conn_hdr = any(k.lower() == "connection" for k, _ in more_list)
        if self.close_connection and not has_conn_hdr:
            self.send_header("Connection", "close")
        for k, v in more_list:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, status, obj):
        self.send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8", "replace"), JSON_TYPE + "; charset=utf-8")

    # ----- 받기

    def do_GET(self):
        self.answer("GET")

    def do_PUT(self):
        self.answer("PUT")

    def do_POST(self):
        self.answer("POST")

    def do_OTHER(self):
        self.answer(self.command)

    do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = do_OTHER

    def app_error(self, e) -> bool:
        """화면이 아는 잘못이면 여기서 답하고 True 를 돌려준다. 모르는 잘못이면 False(서버 안의 잘못으로 답한다)."""
        return False

    def answer(self, method):
        self._body_bytes_read = 0
        self._body_finalized = False
        try:
            self.route(method)
        except Refuse as r:
            self.close_connection = True         # 읽지 않은 몸통이 다음 요청으로 읽히지 않게 연결을 닫는다
            self.send_json(r.status, dict({"error": r.message, "code": r.code}, **r.extra))
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            self.close_connection = True
        except Exception as e:                   # 무엇이 잘못됐는지는 띄운 창에만 찍는다
            try:
                if self.app_error(e):
                    return
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
                return
            traceback.print_exc()
            self.close_connection = True
            self.send_json(500, {"error": "서버 안에서 잘못됐다. 서버를 띄운 창의 기록을 본다", "code": "server"})
        finally:
            self._finalize_request_body()

    def route(self, method):
        port = self.server.server_address[1]
        header, value = self.server.header
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in ("%s:%d" % (HOST, port), "localhost:%d" % port):
            raise Refuse(403, "bad_host", "이 주소로는 열 수 없다. http://%s:%d/ 로 연다" % (HOST, port))
        if method not in self.methods:
            raise Refuse(405, "bad_method", "쓸 수 없는 방법이다: %s" % method)
        parts = urllib.parse.urlsplit(self.path)
        try:
            segs = [urllib.parse.unquote(s, errors="strict") for s in parts.path.split("/")[1:]]
        except UnicodeDecodeError:
            raise Refuse(400, "bad_path", "주소를 읽지 못했다")
        if not parts.path.startswith("/") or any("\x00" in s for s in segs):
            raise Refuse(400, "bad_path", "주소가 틀렸다")
        is_api = segs[:1] == ["api"]
        if is_api or method != "GET":
            own = ("http://%s:%d" % (HOST, port), "http://localhost:%d" % port)
            origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")
            if (origin is not None and origin not in own) or (site is not None and site not in ("same-origin", "none")):
                raise Refuse(403, "bad_origin", "다른 화면에서 온 요청은 받지 않는다")
        if method != "GET":
            if self.headers.get(header) != value:
                raise Refuse(403, "no_header", "바꾸는 요청에는 머리말 %s: %s 이 있어야 한다" % (header, value))
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != JSON_TYPE:
                raise Refuse(403, "bad_type", "바꾸는 요청은 Content-Type: %s 이어야 한다" % JSON_TYPE)
        if not is_api:
            if method != "GET":
                raise Refuse(405, "bad_method", "화면 파일은 읽기만 한다")
            return self.static(segs)
        body = self.read_body() if method != "GET" else None
        return self.api(method, segs[1:], urllib.parse.parse_qs(parts.query), body)

    def read_body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Refuse(400, "no_length", "보낸 글의 길이(Content-Length)가 없다")
        if n < 0 or n > MAX_BODY:
            raise Refuse(400, "too_big", "보낸 글이 너무 길다")
        chunks = []
        remaining = n
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        self._body_bytes_read = getattr(self, "_body_bytes_read", 0) + len(raw)
        if len(raw) != n:
            raise Refuse(400, "incomplete_body", "보낸 글이 도중에 끊겼다")
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise Refuse(400, "bad_json", "보낸 글이 JSON 이 아니다")
        if not isinstance(obj, dict):
            raise Refuse(400, "bad_json", "보낸 글이 묶음({…})이 아니다")
        if json_depth(obj) > MAX_JSON_DEPTH:
            raise Refuse(400, "bad_json", "보낸 글이 너무 깊게 겹쳐 있다")
        try:
            json.dumps(obj, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            raise Refuse(400, "bad_json", "보낸 글에 깨진 글자가 있다")
        except RecursionError:
            raise Refuse(400, "bad_json", "보낸 글이 너무 깊게 겹쳐 있다")
        return obj

    # ----- 화면 파일

    def static(self, segs):
        rel = [s for s in segs if s] or ["index.html"]
        web = self.server.web
        missing = Refuse(404, "not_found", "그런 파일은 없다")
        if any(s.startswith(".") or "/" in s or "\\" in s for s in rel):
            raise missing
        html = [("Content-Security-Policy", CONTENT_POLICY)]
        path = web.joinpath(*rel)
        try:
            path.resolve().relative_to(web.resolve())
        except (ValueError, OSError):
            raise missing
        if not path.is_file() and "/".join(rel) in self.server.extra:
            path = pathlib.Path(self.server.extra["/".join(rel)])       # 따로 이름을 붙여 준 파일(다른 화면과 같이 쓰는 모양 파일, 글씨체 등)
        if not path.is_file():
            if rel == ["index.html"]:
                return self.send(200, self.server.waiting.encode("utf-8"), FILE_TYPES[".html"], html)
            raise missing
        ctype = FILE_TYPES.get(path.suffix.lower(), "application/octet-stream")
        return self.send(200, path.read_bytes(), ctype, html if path.suffix.lower() == ".html" else ())

    # ----- 자료

    def api(self, method, segs, query, body):
        raise Refuse(404, "not_found", "그런 주소는 없다")


class Server(http.server.ThreadingHTTPServer):
    """여러 요청을 함께 받는 서버. 127.0.0.1 에만 묶는다.

    server_label 은 응답의 Server 머리말에 적는 이름, header 는 바꾸는 요청에 있어야 하는 (머리말, 값),
    waiting 은 화면 파일이 아직 없을 때 보여 줄 글, extra 는 web 폴더 밖에서 이름을 붙여 내주는 파일({이름: 자리})이다.
    """
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port, web, handler, server_label, header, waiting="", extra=None, verbose=False, code_roots=None):
        self.web = pathlib.Path(web)
        self.server_label = server_label
        self.header = tuple(header)
        self.waiting = waiting
        self.extra = dict(extra or {})
        self.verbose = verbose
        # 코드의 지문: 켜진 뒤에 코드(.py)나 양식 · 사전(.json)이 바뀌면 화면 파일만 새것이고 서버는 옛것이라 새 기능이 막힌다(2026-11-26 사용자 T57).
        # 그래서 켤 때의 지문을 기억해 두고 몇 초마다 견준다
        self.code_roots = [pathlib.Path(p) for p in code_roots or []]
        self.started = "%d-%d" % (os.getpid(), int(time.time() * 1000))
        self.code0 = code_stamp(self.code_roots) if self.code_roots else ""
        self._stale_at, self._stale = 0.0, False
        self.restarter = None          # 시험에서 바꾼다. 없으면 os.execv 로 같은 명령을 다시 띄운다
        super().__init__((HOST, port), handler)

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)        # 이름을 찾아보느라 늦어지지 않게 주소만 적는다
        self.server_name, self.server_port = HOST, self.server_address[1]

    def stale(self) -> bool:
        """켜진 뒤에 코드가 바뀌었는가(3초에 한 번까지만 다시 잰다)."""
        if not self.code_roots:
            return False
        now = time.time()
        if now - self._stale_at > 3:
            self._stale_at = now
            self._stale = self._stale or code_stamp(self.code_roots) != self.code0
        return self._stale

    def restart_later(self, wait=0.5) -> None:
        """답을 보낸 뒤에 같은 명령으로 이 서버를 다시 띄운다(번호와 포트는 그대로다. 열려 있던 연결은 끊긴다)."""
        def go():
            time.sleep(wait)
            if self.restarter:
                self.restarter()
                return
            osutil.reexec_self(close_fn=self.server_close)
        threading.Thread(target=go, name="다시 켜기", daemon=True).start()


def code_stamp(roots) -> str:
    """roots 아래의 .py 와 .json 파일의 자리 · 크기 · 고친 때로 만든 지문(시험 폴더와 캐시는 뺀다)."""
    h = hashlib.sha1()
    for root in roots:
        root = pathlib.Path(root)
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.suffix not in (".py", ".json") or "__pycache__" in p.parts or "tests" in p.parts or not p.is_file():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            h.update(("%s\0%d\0%d\n" % (p.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns)).encode("utf-8"))
    return h.hexdigest()


# ---------------------------------------------------------------- 띄워 두기와 끄기

def running(root, pid_file, marks):
    """띄워 둔 서버가 살아 있으면 (번호, 포트), 아니면 None. 번호가 다른 프로그램의 것이 됐으면 없는 것으로 본다.

    marks 는 그 프로그램의 명령 줄에 모두 들어 있어야 하는 말이다(예: ("writer", "server.py")).
    """
    try:
        words = (pathlib.Path(root) / pid_file).read_text(encoding="utf-8").split()
        pid, port = int(words[0]), int(words[1])
    except (OSError, ValueError, IndexError):
        return None
    if not osutil.is_pid_alive(pid):
        return None
    cmd = osutil.pid_cmdline(pid)
    if cmd is not None:
        if not all(m in cmd for m in marks):
            return None
        raw_root, resolved = str(pathlib.Path(root)), str(pathlib.Path(root).resolve())
        if "--root" in cmd:
            if osutil.IS_WIN:
                cmd_n = cmd.replace("/", "\\").lower()
                if resolved.replace("/", "\\").lower() not in cmd_n and raw_root.replace("/", "\\").lower() not in cmd_n:
                    return None
            elif resolved not in cmd and raw_root not in cmd:
                return None
        elif not is_ours(port, "Jaso", pid=pid):
            return None
        return (pid, port)
    # 윈도우 등에서 명령줄 조회가 막히면 실제 포트 응답의 X-Jaso-Started(PID)로 우리 서버인지 확인한다
    if is_ours(port, "Jaso", pid=pid):
        return (pid, port)
    return None


def is_ours(port, server_label, probe="/", pid=None) -> bool:
    """그 포트에서 이 서버가 답하는가. pid 를 주면 X-Jaso-Started 의 프로세스 번호도 견준다."""
    try:
        con = http.client.HTTPConnection(HOST, port, timeout=2)
        con.request("GET", probe, headers={"Host": "%s:%d" % (HOST, port)})
        res = con.getresponse()
        res.read()
        con.close()
        if not (res.getheader("Server") or "").startswith(server_label):
            return False
        if pid is not None and not (res.getheader("X-Jaso-Started") or "").startswith("%d-" % pid):
            return False
        return True
    except (OSError, http.client.HTTPException):
        return False


def start_bg(root, port, script, pid_file, marks, server_label, stop_hint, probe="/", more=()) -> int:
    """서버를 띄워 두고 돌아온다. script 는 띄울 파이썬 파일, more 는 그 뒤에 더 붙일 말, stop_hint 는 끄는 명령(사람에게 보일 글)."""
    got = running(root, pid_file, marks)
    if got:
        print("이미 떠 있다: http://%s:%d/ (끄려면 %s)" % (HOST, got[1], stop_hint))
        return 0
    cmd = [sys.executable, str(pathlib.Path(script).resolve()), "--port", str(port), "--root", str(pathlib.Path(root).resolve())] + [str(x) for x in more]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **osutil.detached_popen_kwargs())
    for _ in range(50):
        if proc.poll() is not None:
            break
        if is_ours(port, server_label, probe, pid=proc.pid):
            time.sleep(0.2)
            if proc.poll() is None:
                (pathlib.Path(root) / pid_file).write_text("%d\n%d\n" % (proc.pid, port), encoding="utf-8")
                print("여는 주소: http://%s:%d/ (이 컴퓨터에서만 열린다. 창을 닫아도 떠 있다. 끄려면 %s)" % (HOST, port, stop_hint))
                return 0
            break
        time.sleep(0.1)
    if proc.poll() is None:
        proc.terminate()
    print("띄우지 못했다. 포트 %d 을 다른 프로그램이 쓰고 있을 수 있다(다른 포트는 --port 로 준다). 까닭은 --bg 없이 돌려 보면 나온다." % port)
    return 1


def stop_bg(root, pid_file, marks, title) -> int:
    """띄워 둔 서버를 끈다. title 은 사람에게 보일 이름(예: 글 쓰는 프로그램)."""
    got = running(root, pid_file, marks)
    if got is None:
        print("띄워 둔 %s이 없다." % title if has_final(title) else "띄워 둔 %s가 없다." % title)
    else:
        osutil.terminate_pid(got[0])
        osutil.wait_pid_exit(got[0])
        print("%s을 껐다." % title if has_final(title) else "%s를 껐다." % title)
    try:
        (pathlib.Path(root) / pid_file).unlink()
    except OSError:
        pass
    return 0


MAX_JSON_DEPTH = 64      # 화면이 보내는 묶음은 몇 겹이면 끝난다. 파이썬 판마다 다른 재귀 한도에 기대지 않는다


def json_depth(obj) -> int:
    """묶음이 몇 겹 겹쳤는지 재귀 없이 잰다."""
    deepest, stack = 0, [(obj, 1)]
    while stack:
        cur, d = stack.pop()
        if isinstance(cur, dict):
            deepest = max(deepest, d)
            stack.extend((v, d + 1) for v in cur.values())
        elif isinstance(cur, list):
            deepest = max(deepest, d)
            stack.extend((v, d + 1) for v in cur)
    return deepest


def has_final(word) -> bool:
    """한글로 끝나는 말에 받침이 있는가(을·를, 이·가를 고르는 데 쓴다)."""
    ch = (word or " ")[-1]
    return "가" <= ch <= "힣" and (ord(ch) - ord("가")) % 28 != 0


def serve_forever(srv, pid_file=None) -> int:
    """띄운 서버를 Ctrl+C 까지 돌린다. pid_file 을 주면 떠 있는 동안 번호와 포트를 적고 끝날 때 지운다."""
    osutil.configure_utf8_stdio()
    pf = pathlib.Path(pid_file) if pid_file else None
    if pf is not None:
        try:
            pf.write_text("%d\n%d\n" % (os.getpid(), srv.server_address[1]), encoding="utf-8")
        except OSError:
            pf = None
    print("여는 주소: http://%s:%d/ (이 컴퓨터에서만 열린다. 끄려면 Ctrl+C)" % (HOST, srv.server_address[1]))
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("")
    finally:
        srv.server_close()
        if pf is not None:
            try:
                words = pf.read_text(encoding="utf-8").split()
                if words and int(words[0]) == os.getpid():
                    pf.unlink()
            except (OSError, ValueError):
                pass
    return 0
