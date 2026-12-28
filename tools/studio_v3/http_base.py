"""스튜디오 서버의 HTTP 바닥: 몸통 읽기 · 답 보내기 · 문 지키기 · 오류를 상태 번호로 바꾸기 · 화면 파일.

문 지키기와 오류 답은 여기 한 곳에만 둔다. 주소별 처리는 `_handle_api` 를 채우는 쪽(server.py)이 한다.
"""
import http.server
import json
import mimetypes
import pathlib
import re
import sqlite3
import urllib.parse

import conflict as v3_conflict
import db as v3_db
import localweb
import log_util as v3_log
import restore_guard as v3_restore_guard

ROOT = pathlib.Path(__file__).resolve().parents[2]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


HOST = localweb.HOST
SERVER_NAME = "JasoStudioV3"
HEADER_NAME, HEADER_VALUE = "X-Jaso-Studio", "1"
FONT_FILE = ROOT / "tools" / "writer" / "web" / "fonts" / "PretendardVariable.woff2"
MAX_JSON_BODY = 12 * 1024 * 1024
MAX_BIN_BODY = v3_db.MAX_UPLOAD_BYTES
MAX_DRAIN_BODY = 64 * 1024

# 어느 주소의 몸통에서든 글인 칸
TEXT_FIELDS = frozenset((
    "action", "agent", "choice", "company", "deadline", "digest", "kind", "message", "message_id", "note",
    "org", "output_id", "password", "period", "posting_text", "proposal_id", "questions_raw", "rating", "role",
    "scope", "scope_id", "scope_key", "source_id", "status", "target_id", "title", "undo_id", "url",
))

_FINGERPRINT = re.compile(r"-[A-Za-z0-9_-]{8}\.[a-z0-9]+$")          # 화면 빌드가 붙이는 내용 지문

_FAVICON_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
    b'<rect width="36" height="36" rx="11" fill="#0b6560"/>'
    b'<path d="M8 12.8c0-.82.5-1.56 1.26-1.86l9.22-3.67a1.31 1.31 0 0 1 1.8 1.22v4.35L8 17.72z" fill="#94d7c4"/>'
    b'<path d="M8 17.52 26.1 10.3c.92-.36 1.9.31 1.9 1.29v4.2L8 23.76z" fill="#ddf4ec"/>'
    b'<path d="M8 23.63 22 18.1v4.75a2.1 2.1 0 0 1-1.33 1.96L10.7 28.7A2 2 0 0 1 8 26.85z" fill="#fff"/>'
    b'</svg>'
)


def _build_minimal_ico() -> bytes:
    """16x16 32-bit BGRA ICO bytes (no external deps, valid on Mac & Windows browsers)."""
    w, h = 16, 16
    # BITMAPINFOHEADER (40 bytes): height is 2*h for XOR+AND masks
    import struct
    bg = (0x60, 0x65, 0x0B, 0xFF)
    pixels = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            level = y + (x - 3) * .39
            pixel = bg
            if 3 <= x <= 8 and 5 <= level < 7.5:
                pixel = (196, 215, 148, 255)
            if 3 <= x <= 12 and 7.5 <= level < 10:
                pixel = (236, 244, 221, 255)
            if 3 <= x <= 9 and 10 <= level < 13:
                pixel = (255, 255, 255, 255)
            pixels.extend(pixel)
    and_mask = b"\x00" * (h * 4)  # 16px row padded to 4 bytes
    bmp_hdr = struct.pack("<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, len(pixels) + len(and_mask), 0, 0, 0, 0)
    img_data = bmp_hdr + bytes(pixels) + and_mask
    icon_dir = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(img_data), 6 + 16)
    return icon_dir + entry + img_data


_FAVICON_ICO = _build_minimal_ico()


def _korean_or(msg: str, fallback: str) -> str:
    return msg if any("\uac00" <= c <= "\ud7a3" for c in msg) else fallback


class BaseStudioHandler(http.server.BaseHTTPRequestHandler):
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30                 # tools/localweb.py 와 같다: 요청을 붙들고 끝내지 않는 연결을 끊는다

    def version_string(self):
        return SERVER_NAME

    def log_message(self, fmt, *args):
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _cors_headers(self) -> list:
        # localweb.py 와 같은 원칙: 이 Mac 의 다른 포트나 외부 화면에 CORS 를 열어 주지 않는다.
        return []

    def _finalize_request_body(self):
        """요청 하나를 끝내기 전 읽지 않은 본문이 남아 있으면 작을 때는 비우고 클 때는 연결을 닫는다."""
        if getattr(self, "_body_finalized", False):
            return
        self._body_finalized = True
        # 닫을 연결이어도 작은 본문은 비운다. 읽지 않은 것이 남은 채 닫으면 Windows 는 RST 를 보내 답까지 버린다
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

    def send_bytes(self, status: int, body: bytes, ctype: str, extra=None):
        self._finalize_request_body()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        extra_list = list(extra or [])
        # 두 줄로 보내면 no-store 가 이겨 글꼴(2MB)까지 열 때마다 다시 받는다
        if not any(k.lower() == "cache-control" for k, _ in extra_list):
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        # 이 서버가 켜진 때. 뒤로 띄우기(localweb.start_bg)가 방금 띄운 서버인지 이 머리말의 프로세스 번호로 알아본다
        self.send_header("X-Jaso-Started", getattr(self.server, "started", ""))
        self.send_header(v3_restore_guard.HEADER, v3_restore_guard.epoch(self.server))
        has_conn_hdr = any(k.lower() == "connection" for k, _ in extra_list)
        if self.close_connection and not has_conn_hdr:
            self.send_header("Connection", "close")
        for k, v in extra_list:
            self.send_header(k, v)
        try:
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def send_json(self, status: int, obj: dict):
        self.send_bytes(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_raw(self, limit: int) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "bad_len", "잘못된 Content-Length")
        if length < 0:
            raise ApiError(400, "bad_len", "잘못된 Content-Length")
        if length > limit:
            limit_mb = max(1, limit // (1024 * 1024))
            raise ApiError(413, "too_large", "파일 크기가 너무 커요. 한 번에 %dMB 이하만 올릴 수 있어요." % limit_mb)
        if length <= 0:
            return b""
        chunks = []
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        self._body_bytes_read = getattr(self, "_body_bytes_read", 0) + len(raw)
        if len(raw) != length:
            self.close_connection = True
            raise ApiError(400, "incomplete_body", "전송이 도중에 끊겼어요. 다시 시도해 주세요.")
        return raw

    def _read_json(self) -> dict:
        raw = self._read_raw(MAX_JSON_BODY)
        if not raw:
            return {}
        try:
            v = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise ApiError(400, "bad_json", "보낸 데이터 형식이 올바르지 않아요.")
        if not isinstance(v, dict):
            raise ApiError(400, "bad_json", "보낸 데이터 형식이 올바르지 않아요.")
        # 글 칸에 숫자나 묶음이 오면 처리하다 500 이 된다. 어느 주소든 여기서 거절한다(null 은 빈 칸)
        if any(not isinstance(v[key], (str, type(None))) for key in TEXT_FIELDS.intersection(v)):
            raise ApiError(400, "bad_type_value", "글자로 보내야 하는 값의 형식이 올바르지 않아요.")
        return v

    def _check_request_guards(self, method: str, segs: list):
        """tools/localweb.py 와 같은 수준으로 Host · Origin · Sec-Fetch-Site · 커스텀 머리말 · Content-Type 을 검사한다."""
        port = self.server.server_address[1]
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in ("%s:%d" % (HOST, port), "localhost:%d" % port):
            raise ApiError(403, "bad_host", "이 주소로는 열 수 없어요. http://%s:%d/ 로 열어 주세요." % (HOST, port))
        is_api = segs[:1] == ["api"]
        if is_api or method != "GET":
            own = ("http://%s:%d" % (HOST, port), "http://localhost:%d" % port)
            origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")
            if (origin is not None and origin not in own) or (site is not None and site not in ("same-origin", "none")):
                raise ApiError(403, "bad_origin", "다른 화면에서 온 요청은 받지 않아요.")
        if method in ("POST", "PUT", "DELETE"):
            if not is_api:
                raise ApiError(405, "bad_method", "화면 파일은 읽기만 해요.")
            if self.headers.get(HEADER_NAME) != HEADER_VALUE:
                raise ApiError(403, "no_header", "바꾸는 요청에는 %s 머리말이 필요해요." % HEADER_NAME)
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            is_bin_upload = (
                method == "POST"
                and segs[:2] == ["api", "v3"]
                and (
                    (len(segs) == 5 and segs[2] == "sources" and segs[4] == "upload")
                    or (len(segs) == 3 and segs[2] == "extract-file")
                    or segs[2:] == ["postings", "image"]
                    or segs[2:] == ["backup", "restore", "upload"]
                )
            )
            is_intel_source_post = (
                method == "POST"
                and len(segs) == 5
                and segs[:3] == ["api", "v3", "targets"]
                and segs[4] == "intel-sources"
            )
            if is_bin_upload:
                if ctype != "application/octet-stream":
                    raise ApiError(403, "bad_type", "파일 올리기 요청은 Content-Type: application/octet-stream 이어야 해요.")
            elif is_intel_source_post:
                if ctype not in (localweb.JSON_TYPE, "multipart/form-data"):
                    raise ApiError(403, "bad_type", "기업 자료 추가는 JSON 또는 파일 올리기 형식이어야 해요.")
            elif method in ("POST", "PUT"):
                if ctype != localweb.JSON_TYPE:
                    raise ApiError(403, "bad_type", "바꾸는 요청은 Content-Type: %s 이어야 해요." % localweb.JSON_TYPE)
            elif method == "DELETE":
                if ctype not in ("", localweb.JSON_TYPE):
                    raise ApiError(403, "bad_type", "잘못된 Content-Type 이에요.")

    def do_OPTIONS(self):
        self._dispatch("OPTIONS")

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str):
        self._body_bytes_read = 0
        self._body_finalized = False
        tracked = False
        try:
            tracked = self.server.begin_update_request()
            if not tracked:
                raise ApiError(503, "restarting", "새 판으로 다시 여는 중이에요.")
            parsed = urllib.parse.urlsplit(self.path)
            try:
                path = urllib.parse.unquote(parsed.path, errors="strict")
            except UnicodeDecodeError:
                raise ApiError(400, "bad_path", "주소를 읽지 못했어요.")
            if not parsed.path.startswith("/") or "\x00" in path:
                raise ApiError(400, "bad_path", "주소가 올바르지 않아요.")
            query = urllib.parse.parse_qs(parsed.query)
            segs = [s for s in path.split("/") if s]
            self._check_request_guards(method, segs)
            refused = v3_restore_guard.check(self, method, segs)
            if refused:
                raise ApiError(*refused)
            if method == "OPTIONS":
                self.send_bytes(204, b"", "text/plain")
                return
            if segs[:2] == ["api", "v3"]:
                self._handle_api(method, segs[2:], query)
                return
            if segs == ["api", "studio", "health"] and method == "GET":
                return self.send_json(200, {"ok": True, "version": 3})
            if method == "GET":
                self._serve_static(segs)
                return
            raise ApiError(404, "not_found", "경로를 찾을 수 없어요.")
        except ApiError as e:
            self.close_connection = True
            payload = {"error": e.message, "code": e.code}
            if e.extra:
                payload.update(e.extra)
            self.send_json(e.status, payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except v3_conflict.ConflictError as e:
            self.send_json(409, {"error": str(e), "code": "conflict"})
        except KeyError as e:
            # str(KeyError) 는 글을 따옴표로 싸서 준다. 한글이 없으면 사람에게 하는 말이 아니라 코드의 이름이다
            self.send_json(404, {"error": _korean_or(str(e.args[0]) if e.args else "", "찾는 자료가 없어요."), "code": "not_found"})
        except ValueError as e:
            self.send_json(400, {"error": _korean_or(str(e), "요청 값이 올바르지 않아요."), "code": "bad_request"})
        except FileNotFoundError:
            self.send_json(404, {"error": "파일을 찾을 수 없어요.", "code": "not_found"})
        except sqlite3.OperationalError as e:
            if v3_db.is_db_locked_error(e):
                self.send_json(
                    503,
                    {
                        "error": "다른 창이나 백업 프로그램이 자료를 잠깐 쓰고 있어요. 몇 초 뒤에 다시 시도해 주세요.",
                        "code": "db_locked",
                    },
                )
                return
            if v3_db.is_db_readonly_error(e):
                self.send_json(
                    503,
                    {
                        "error": "자료 파일이 읽기 전용이라 저장할 수 없어요. 폴더와 파일 권한을 확인해 주세요.",
                        "code": "db_readonly",
                    },
                )
                return
            v3_log.log_exception(getattr(self.server, "logger", None), "dispatch sqlite error", e, extra_roots=(ROOT, self.server.db.root))
            self.close_connection = True
            self.send_json(500, {"error": "서버 안에서 오류가 났어요. 서버 기록을 확인해 주세요.", "code": "server"})
        except Exception as e:
            if isinstance(e, sqlite3.DatabaseError) and any(w in str(e).lower() for w in ("not a database", "malformed")):
                v3_log.log_exception(getattr(self.server, "logger", None), "dispatch damaged db", e, extra_roots=(ROOT, self.server.db.root))
                self.close_connection = True
                self.send_json(500, {"error": "자료 파일이 깨져서 읽거나 저장하지 못했어요. 설정 › 백업의 '백업에서 되돌리기'를 눌러 주세요.", "code": "db_damaged"})
                return
            if type(e).__name__ in ("ExpError", "FetchError", "UrlError"):
                self.send_json(400, {"error": str(e), "code": "bad_request"})
                return
            v3_log.log_exception(getattr(self.server, "logger", None), "dispatch unhandled error", e, extra_roots=(ROOT, self.server.db.root))
            self.close_connection = True
            self.send_json(500, {"error": "서버 안에서 오류가 났어요. 서버 기록을 확인해 주세요.", "code": "server"})
        finally:
            self._finalize_request_body()
            if tracked:
                self.server.end_update_request()

    def _opens_page(self) -> bool:
        """이 GET 으로 창이 열리는가. 다른 사이트의 그림 · fetch · 액자 요청은 업데이트의 다시 열기를 미루지 않는다."""
        if self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site"):
            return True
        return (self.headers.get("Sec-Fetch-Mode"), self.headers.get("Sec-Fetch-Dest")) == ("navigate", "document")

    def _serve_static(self, segs: list):
        if segs == ["favicon.ico"]:
            return self.send_bytes(200, _FAVICON_ICO, "image/x-icon", [("Cache-Control", "public, max-age=86400")])
        if segs == ["favicon.svg"]:
            return self.send_bytes(200, _FAVICON_SVG, "image/svg+xml; charset=utf-8", [("Cache-Control", "public, max-age=86400")])
        if segs == ["fonts", "PretendardVariable.woff2"] and FONT_FILE.is_file():
            return self.send_bytes(200, FONT_FILE.read_bytes(), "font/woff2", [("Cache-Control", "public, max-age=86400")])
        dist = self.server.web_dist
        html_extra = [("Content-Security-Policy", localweb.CONTENT_POLICY)]
        if not dist.is_dir() or not (dist / "index.html").is_file():
            missing_html = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>커리어 스튜디오 — 화면 준비 안내</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Pretendard Variable", -apple-system, BlinkMacSystemFont, "Malgun Gothic", "맑은 고딕", sans-serif; font-size: 15px; line-height: 1.65; background: #faf9f6; color: #1a1917; display: flex; min-height: 100vh; align-items: center; justify-content: center; padding: 24px; }
  .card { max-width: 560px; width: 100%; background: #ffffff; border: 1px solid #d9d4cb; border-radius: 10px; padding: 28px; color: #1a1917; }
  h1 { margin: 0 0 12px; font-size: 20px; }
  p { margin: 0 0 12px; }
  code { padding: 2px 6px; background: #f2efe9; border-radius: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13.5px; }
  pre { margin: 8px 0 0; padding: 10px 12px; background: #f2efe9; border-radius: 6px; overflow-x: auto; }
  pre code { padding: 0; background: transparent; font-size: 13px; }
  details { margin-top: 14px; font-size: 14px; }
  summary { cursor: pointer; font-weight: 600; min-height: 28px; line-height: 28px; }
  @media (prefers-color-scheme: dark) {
    body { background: #141210; color: #f3ede2; }
    .card { background: #1f1c18; border-color: #4a4238; color: #f3ede2; }
    code, pre { background: #2d2821; color: #f3ede2; }
  }
</style></head><body><main class="card">
  <h1>화면 파일이 아직 준비되지 않았어요</h1>
  <p>커리어 스튜디오 서버는 켜졌지만, 브라우저에 보여 줄 화면 파일(<code>web/dist</code>)을 찾지 못했어요.</p>
  <p>프로그램을 받아 쓰시는 분이라면 설치가 덜 끝났을 수 있어요. 처음 안내서대로 다시 설치하거나, 나눠 주신 분께 화면이 담긴 묶음을 요청해 주세요.</p>
  <details><summary>직접 빌드해서 쓰시는 분을 위한 안내</summary>
    <p>터미널에서 아래 명령을 실행한 뒤 이 페이지를 새로 고쳐 주세요.</p>
    <pre><code>cd tools/studio_v3/web &amp;&amp; npm install &amp;&amp; npm run build</code></pre>
  </details>
</main></body></html>"""
            return self.send_bytes(200, missing_html.encode("utf-8"), "text/html; charset=utf-8", html_extra)
        rel = segs or ["index.html"]
        if any(s.startswith(".") or "/" in s or "\\" in s for s in rel):
            raise ApiError(404, "not_found", "파일을 찾을 수 없어요.")
        target = dist.joinpath(*rel).resolve()
        try:
            target.relative_to(dist.resolve())
        except ValueError:
            raise ApiError(404, "not_found", "잘못된 경로예요.")
        if not target.is_file():
            if "." in rel[-1]:
                raise ApiError(404, "not_found", "파일을 찾을 수 없어요.")
            target = dist / "index.html"
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        extra = None
        if target.suffix == ".html":
            if self._opens_page():
                self.server.note_update_page()
            ctype = "text/html; charset=utf-8"
            extra = html_extra
        elif target.suffix in (".js", ".mjs"):
            ctype = "text/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        # 내용이 바뀌면 이름도 바뀌는 파일만 오래 둔다. index.html 은 그대로 no-store 라 업데이트하면 새 화면이 뜬다
        if target.parent.name == "assets" and _FINGERPRINT.search(target.name):
            extra = [("Cache-Control", "public, max-age=31536000, immutable")]
        self.send_bytes(200, target.read_bytes(), ctype, extra)
