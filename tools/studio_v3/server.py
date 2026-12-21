#!/usr/bin/env python3
"""커리어 스튜디오 v3 로컬 서버 (단일 SQLite DB career_db + 실시간 SSE 스트리밍 + 네이티브 Mac 앱)."""
import argparse
import http.server
import json
import mimetypes
import os
import pathlib
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import ai as v3_ai  # noqa: E402
import ai_preflight as v3_ai_preflight  # noqa: E402
import backup  # noqa: E402  내 자료의 백업(tools/backup.py). 떠 있는 동안 하루 한 번 스스로 한다
import bg_runs as v3_bg_runs  # noqa: E402
import conflict as v3_conflict  # noqa: E402
import db as v3_db  # noqa: E402
import intel as v3_intel  # noqa: E402
import localweb  # noqa: E402
import outbound as v3_outbound  # noqa: E402
import overlap as v3_overlap  # noqa: E402
import pdf_gen as v3_pdf  # noqa: E402
import posting_parser as v3_pp  # noqa: E402
import rlhf as v3_rlhf  # noqa: E402
from studio_v3 import numbers as v3_numbers  # noqa: E402
from studio_v3 import proposals as v3_proposals  # noqa: E402
import style_types as v3_style_types  # noqa: E402
import decisions as v3_decisions  # noqa: E402
import log_util as v3_log  # noqa: E402
import upload_guard as v3_upload  # noqa: E402
import vault  # noqa: E402


_FAVICON_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    b'<rect width="64" height="64" rx="14" fill="#5E1F4F"/>'
    b'<text x="32" y="45" text-anchor="middle" font-size="38" font-family="Georgia,serif" fill="#EFE9DD">&#x203B;</text>'
    b'</svg>'
)


def _build_minimal_ico() -> bytes:
    """16x16 32-bit BGRA ICO bytes (no external deps, valid on Mac & Windows browsers)."""
    w, h = 16, 16
    # BITMAPINFOHEADER (40 bytes): height is 2*h for XOR+AND masks
    import struct
    bg = (0x4F, 0x1F, 0x5E, 0xFF)   # #5E1F4F in BGRA
    fg = (0xDD, 0xE9, 0xEF, 0xFF)   # #EFE9DD in BGRA
    pixels = bytearray()
    for y in range(h - 1, -1, -1):  # bottom-up BMP
        for x in range(w):
            # Simple crisp cross/diamond mark in center
            cx, cy = abs(x - 7.5), abs(y - 7.5)
            is_mark = (
                (abs(cx - cy) < 1.3 and cx <= 4.5)
                or (cx <= 1.0 and abs(cy - 4.0) < 1.1)
                or (cy <= 1.0 and abs(cx - 4.0) < 1.1)
            )
            pixels.extend(fg if is_mark else bg)
    and_mask = b"\x00" * (h * 4)  # 16px row padded to 4 bytes
    bmp_hdr = struct.pack("<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, len(pixels) + len(and_mask), 0, 0, 0, 0)
    img_data = bmp_hdr + bytes(pixels) + and_mask
    icon_dir = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(img_data), 6 + 16)
    return icon_dir + entry + img_data


_FAVICON_ICO = _build_minimal_ico()


class StorageError(RuntimeError):
    """자료 폴더(career_db/)를 만들거나 열지 못했을 때. 포트 오류와 가른다."""


def _check_storage_writable(root: pathlib.Path) -> None:
    """서버를 띄우기 전에 자료 폴더와 PID 자리에 쓸 수 있는지 미리 확인한다(--bg 오안내 방지)."""
    root_p = pathlib.Path(root).resolve()
    try:
        db_dir = root_p / "career_db"
        db_dir.mkdir(parents=True, exist_ok=True)
        probe = db_dir / (".write_probe_%s" % secrets.token_hex(4))
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
    except OSError as e:
        raise StorageError("%s (%s)" % (root_p, getattr(e, "strerror", None) or e)) from e


def default_data_root(env=None, create: bool = True) -> pathlib.Path:
    """스튜디오 자료를 둘 기본 자리(tools/studio_v3/db.py 의 default_root 와 한곳에서 맞춘다)."""
    if vault.is_installed(ROOT) and create:
        vault.ensure(ROOT, env=env)
    return v3_db.default_root(ROOT, env=env)


def _overlap_root(db: v3_db.CareerDB) -> pathlib.Path:
    """겹침 검사가 읽을 합격 글과 색인 캐시의 자리.

    - 자료 폴더(db.root) 안에 모범/정리/ 가 있으면 그대로 쓴다(주인 폴더 · 연습 폴더).
    - 나눠 준 묶음처럼 모범/정리/ 는 엔진 폴더(ROOT)에만 있고 자료 폴더는 금고일 때는,
      금고 안 캐시 폴더(db.cache_dir/overlap_stage)를 거점으로 삼아 엔진 폴더에는 아무것도 쓰지 않는다.
    """
    import style_pack
    installed = style_pack.installed_root(db)
    if installed is not None and v3_rlhf._resolve_corpus_paths(db)[0] == installed / style_pack.LK_MEMBER:
        return installed
    if (db.root / "모범" / "정리").is_dir():
        return db.root
    src_corpus = pathlib.Path(os.environ.get("JASO_STUDIO_BASE") or ROOT) / "모범" / "정리"
    if not src_corpus.is_dir():
        return db.root
    stage = db.cache_dir / "overlap_stage"
    dst_parent = stage / "모범"
    dst_corpus = dst_parent / "정리"
    try:
        dst_parent.mkdir(parents=True, exist_ok=True)
        if dst_corpus.is_symlink():
            if dst_corpus.resolve() != src_corpus.resolve():
                dst_corpus.unlink()
        elif not dst_corpus.exists():
            try:
                os.symlink(str(src_corpus.resolve()), str(dst_corpus), target_is_directory=True)
            except OSError:
                dst_corpus.mkdir(parents=True, exist_ok=True)
                for fp in src_corpus.glob("*.jsonl"):
                    if fp.is_file():
                        dst_fp = dst_corpus / fp.name
                        if not dst_fp.exists() or dst_fp.stat().st_size != fp.stat().st_size:
                            shutil.copy2(str(fp), str(dst_fp))
        elif dst_corpus.is_dir():
            for fp in src_corpus.glob("*.jsonl"):
                if fp.is_file():
                    dst_fp = dst_corpus / fp.name
                    if not dst_fp.exists() or dst_fp.stat().st_size != fp.stat().st_size:
                        shutil.copy2(str(fp), str(dst_fp))
        return stage
    except OSError:
        return db.root

HOST = localweb.HOST
PORT = 4176
SERVER_NAME = "JasoStudioV3"
HEADER_NAME, HEADER_VALUE = "X-Jaso-Studio", "1"
WEB_DIST = HERE / "web" / "dist"
FONT_FILE = ROOT / "tools" / "writer" / "web" / "fonts" / "PretendardVariable.woff2"
PID_FILE_NAME = ".studio_v3.pid"
MARKS = ("studio_v3", "server.py")
TITLE = "커리어 스튜디오 v3"
STOP_HINT = "python3 tools/jaso.py studio --stop"
MAC_APP_BUILD = ROOT / "tools" / "studio" / "macos" / "build_mac_app.py"
MAC_APP_BUNDLE = ROOT / "tools" / "studio" / "macos" / "커리어 스튜디오.app"
MAX_JSON_BODY = 12 * 1024 * 1024
MAX_BIN_BODY = v3_db.MAX_UPLOAD_BYTES
MAX_DRAIN_BODY = 64 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ZIP_ENTRY_BYTES = 5 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 20 * 1024 * 1024
SAFE_INLINE_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _public_settings(s: dict) -> dict:
    """API 응답에 DART 인증키 평문이 나가지 않도록 마스킹하고 존재 여부만 알린다."""
    out = dict(s or {})
    has_key = bool(str(out.get("dart_api_key") or "").strip())
    out["dart_api_key"] = ""
    out["has_dart_api_key"] = has_key
    return out


def _read_zip_xml_safe(zf, name: str, total_state: list):
    """압축 폭탄(크기 초과)과 XML 엔티티 폭탄(DOCTYPE/ENTITY)을 막고 XML을 파싱한다."""
    import re as _re
    import xml.etree.ElementTree as _ET

    info = zf.getinfo(name)
    if info.file_size > MAX_ZIP_ENTRY_BYTES:
        raise ApiError(400, "zip_too_big", "압축 파일 안의 문서 크기가 너무 커요.")
    with zf.open(info, "r") as fp:
        raw = fp.read(MAX_ZIP_ENTRY_BYTES + 1)
    if len(raw) > MAX_ZIP_ENTRY_BYTES or total_state[0] + len(raw) > MAX_ZIP_TOTAL_BYTES:
        raise ApiError(400, "zip_too_big", "압축을 풀었을 때 문서 크기가 허용 한도를 넘었어요.")
    total_state[0] += len(raw)
    if _re.search(rb"<!\s*(?:doctype|entity)\b", raw, _re.I):
        raise ApiError(400, "unsafe_xml", "안전하지 않은 XML 선언이 들어 있는 파일이에요.")
    return _ET.fromstring(raw)


def _parse_int_param(raw: str, default: int, name: str) -> int:
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ApiError(400, "bad_request", "%s 값은 숫자로 넣어 주세요." % name)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


def _sse_chunk(event: str, data: dict) -> bytes:
    return ("event: %s\ndata: %s\n\n" % (event, json.dumps(data, ensure_ascii=False))).encode("utf-8")


def _extract_uploaded_text(filename: str, raw: bytes) -> dict:
    """PDF/PPTX/DOCX/TXT/MD 파일에서 텍스트를 추출한다(외부 전송 없이 로컬 처리)."""
    import io
    import re as _re
    import xml.etree.ElementTree as _ET
    import zipfile as _zf

    name = pathlib.Path(filename or "file.txt").name
    ext = pathlib.Path(name).suffix.lower()
    text = ""
    if ext == ".pptx":
        if not v3_upload.is_zip_bytes(raw):
            raise ApiError(400, "binary_file", "PPTX 형식의 파일이 아니에요. 파일이 손상됐거나 확장자가 다를 수 있어요.")
        try:
            with _zf.ZipFile(io.BytesIO(raw)) as zf:
                if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                    raise ApiError(400, "zip_too_many", "압축 파일 항목이 너무 많아요.")
                total_state = [0]
                slides = sorted(
                    [n for n in zf.namelist() if _re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
                    key=lambda s: int(_re.search(r"(\d+)", s).group(1)),
                )
                chunks_all = []
                for idx, sn in enumerate(slides, 1):
                    root = _read_zip_xml_safe(zf, sn, total_state)
                    parts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
                    note_path = "ppt/notesSlides/notesSlide%d.xml" % idx
                    if note_path in zf.namelist():
                        try:
                            nroot = _read_zip_xml_safe(zf, note_path, total_state)
                            nparts = [el.text.strip() for el in nroot.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
                            if nparts:
                                parts.append("(발표노트) " + " ".join(nparts))
                        except ApiError:
                            raise
                        except Exception:
                            pass
                    if parts:
                        chunks_all.append("[슬라이드 %d] %s" % (idx, " ".join(parts)))
                text = "\n".join(chunks_all)
        except ApiError:
            raise
        except Exception:
            text = ""
    elif ext == ".docx":
        if not v3_upload.is_zip_bytes(raw):
            raise ApiError(400, "binary_file", "DOCX 형식의 파일이 아니에요. 파일이 손상됐거나 확장자가 다를 수 있어요.")
        try:
            with _zf.ZipFile(io.BytesIO(raw)) as zf:
                if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                    raise ApiError(400, "zip_too_many", "압축 파일 항목이 너무 많아요.")
                total_state = [0]
                if "word/document.xml" in zf.namelist():
                    root = _read_zip_xml_safe(zf, "word/document.xml", total_state)
                    paras = []
                    for p_el in root.iter():
                        if p_el.tag.endswith("}p"):
                            ps = [el.text for el in p_el.iter() if el.tag.endswith("}t") and el.text]
                            joined = "".join(ps).strip()
                            if joined:
                                paras.append(joined)
                    text = "\n".join(paras)
        except ApiError:
            raise
        except Exception:
            text = ""
    elif ext == ".pdf":
        if not v3_upload.is_pdf_bytes(raw):
            raise ApiError(400, "binary_file", "PDF 형식의 파일이 아니에요. 파일이 손상됐거나 확장자가 다를 수 있어요.")
        text = v3_upload.extract_pdf_text(raw)
        if not text.strip():
            if v3_upload.is_encrypted_pdf(raw):
                raise ApiError(
                    400,
                    "encrypted_pdf",
                    "암호가 걸려 있는 PDF 파일이에요. 암호를 푼 뒤 다시 올리거나 내용을 복사해 붙여 넣어 주세요.",
                )
            raise ApiError(
                400,
                "empty_extract",
                "스캔 그림으로 된 PDF이거나 글자를 읽지 못했어요. 텍스트를 직접 복사해 대화창에 붙여 넣어 주세요.",
            )
    else:
        if ext and ext not in v3_upload.ALLOWED_TEXT_EXTS and v3_upload.looks_binary_data(raw):
            raise ApiError(
                400,
                "binary_file",
                "글자를 읽을 수 없는 바이너리 파일이에요. PDF, DOCX, PPTX, TXT, MD 파일을 올려 주세요.",
            )
        if v3_upload.looks_binary_data(raw):
            raise ApiError(
                400,
                "binary_file",
                "글자 파일이 아니라서 내용을 읽지 못했어요. 파일 형식을 확인해 주세요.",
            )
        for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    if not text.strip():
        raise ApiError(400, "empty_extract", "파일에서 글자를 읽지 못했어요. 텍스트를 직접 복사해 대화창에 붙여 넣어 주세요.")
    return {"filename": name, "text": text[:40000], "chars": len(text)}


def _extract_source_attachments_text(db: v3_db.CareerDB, src: dict) -> list:
    """소스 카드에 첨부된 문서 파일(PPTX/DOCX/PDF/TXT/MD)에서 로컬로 텍스트를 뽑아 캐싱한다."""
    out = []
    total_budget = 16000
    for att in (src.get("attachments") or [])[:4]:
        if att.get("is_image"):
            continue
        stored = att.get("stored") or ""
        name = att.get("name") or stored
        ext = pathlib.Path(name).suffix.lower()
        if ext not in (".pptx", ".docx", ".pdf", ".txt", ".md", ".csv", ".json"):
            continue
        cache_fp = db.cache_dir / ("att_%s.txt" % (att.get("id") or pathlib.Path(stored).stem))
        extracted = ""
        try:
            if cache_fp.is_file():
                extracted = cache_fp.read_text(encoding="utf-8", errors="replace")
            else:
                fp = db.resolve_source_file(src["id"], stored)
                got = _extract_uploaded_text(name, fp.read_bytes())
                extracted = got.get("text") or ""
                if extracted:
                    cache_fp.write_text(extracted, encoding="utf-8")
        except Exception:
            continue
        if extracted.strip():
            take = min(10000, total_budget)
            if take <= 0:
                break
            out.append({"id": att.get("id") or stored, "name": name, "chars": len(extracted), "text": extracted[:take]})
            total_budget -= len(extracted[:take])
    return out


class StudioV3Handler(http.server.BaseHTTPRequestHandler):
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

    def send_bytes(self, status: int, body: bytes, ctype: str, extra=None):
        self._finalize_request_body()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        # 이 서버가 켜진 때. 뒤로 띄우기(localweb.start_bg)가 방금 띄운 서버인지 이 머리말의 프로세스 번호로 알아본다
        self.send_header("X-Jaso-Started", getattr(self.server, "started", ""))
        extra_list = list(extra or [])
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
            self.send_json(404, {"error": str(e).strip("'"), "code": "not_found"})
        except ValueError as e:
            msg = str(e)
            safe_msg = msg if any("\uac00" <= c <= "\ud7a3" for c in msg) else "요청 값이 올바르지 않아요."
            self.send_json(400, {"error": safe_msg, "code": "bad_request"})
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
            self.server.note_update_page()
            ctype = "text/html; charset=utf-8"
            extra = html_extra
        elif target.suffix in (".js", ".mjs"):
            ctype = "text/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        self.send_bytes(200, target.read_bytes(), ctype, extra)

    def _handle_api(self, method: str, segs: list, query: dict):
        db: v3_db.CareerDB = self.server.db
        n = len(segs)
        head = segs[0] if n else ""

        if head == "updates" and n == 2:
            from release import upgrade
            action = segs[1]
            updates = self.server.updates
            try:
                if action == "status" and method == "GET":
                    result = updates.status()
                elif action in ("check", "install", "preference", "session", "restart") and method == "POST":
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise upgrade.UpdateError("업데이트 요청이 올바르지 않아요.")
                    if action in ("check", "install"):
                        result = updates.run(action, body.get("digest"))
                    elif action == "preference":
                        result = updates.preference(body.get("enabled"))
                    elif action == "session":
                        self.server.note_update_tab(body.get("tab"))
                        result = updates.status()
                    else:
                        result = self.server.prepare_update_restart(body.get("tab"))
                else:
                    raise ApiError(404, "not_found", "경로를 찾을 수 없어요.")
            except upgrade.UpdateError as exc:
                raise ApiError(400, "update", str(exc))
            except (OSError, ValueError, RuntimeError, upgrade.zipfile.BadZipFile):
                raise ApiError(400, "update", "새 판을 준비하지 못했어요. 기존 판은 그대로예요.")
            return self.send_json(200, dict(result, instance=self.server.started))

        if head == "health" and n == 1 and method == "GET":
            return self.send_json(200, {
                "ok": True,
                "version": 3,
                "db_dir": db.db_dir.name,
                "agents": v3_ai_preflight.enrich_agents(v3_ai.AGENTS.list()),
                "platform": v3_ai_preflight.current_platform(),
                "settings": _public_settings(db.get_settings()),
                "job_groups": v3_db.list_job_groups(),
                "chrome_available": bool(v3_pdf.find_chrome()),
            })

        if head == "agents":
            if n == 1 and method == "GET":
                return self.send_json(200, {
                    "agents": v3_ai_preflight.enrich_agents(v3_ai.AGENTS.list()),
                    "platform": v3_ai_preflight.current_platform(),
                })
            if n == 2 and segs[1] == "refresh" and method == "POST":
                return self.send_json(200, {
                    "agents": v3_ai_preflight.enrich_agents(v3_ai.AGENTS.refresh()),
                    "platform": v3_ai_preflight.current_platform(),
                })

        if head == "settings" and n == 1:
            if method == "GET":
                return self.send_json(200, _public_settings(db.get_settings()))
            if method == "PUT":
                patch = self._read_json()
                if "font_size" in patch and patch["font_size"] is not None:
                    try:
                        fs_val = int(patch["font_size"])
                    except (TypeError, ValueError):
                        fs_val = -1
                    if fs_val not in v3_db.VALID_FONT_SIZES:
                        return self.send_json(
                            400,
                            {"error": "글자 크기는 작게(13) · 보통(15) · 크게(17) 가운데 하나를 골라 주세요."},
                        )
                    patch["font_size"] = fs_val
                ai_opts = patch.get("ai_options")
                if isinstance(ai_opts, dict):
                    for aid in ("claude", "codex", "gemini"):
                        aopt = ai_opts.get(aid)
                        if not isinstance(aopt, dict):
                            continue
                        if "model" in aopt:
                            raw_m = str(aopt.get("model") or "").strip()
                            if raw_m and not v3_db._clean_ai_model(raw_m):
                                return self.send_json(
                                    400,
                                    {"error": "모델 이름은 영문이나 숫자로 시작하고, 영문·숫자·._:/@-만 넣을 수 있어요."},
                                )
                        if "effort" in aopt:
                            raw_e = str(aopt.get("effort") or "").strip()
                            if raw_e and raw_e not in v3_db._VALID_AI_EFFORTS[aid]:
                                return self.send_json(
                                    400,
                                    {"error": "선택한 생각하는 세기를 이 AI에서 쓸 수 없어요."},
                                )
                return self.send_json(200, _public_settings(db.save_settings(patch)))

        # --- 자동 백업 자리 설정 · 지금 백업 (L-084)
        if head == "backup":
            import backup_api as v3_backup_api  # noqa: E402
            return v3_backup_api.handle_api(self, method, segs, query)

        # --- 밖으로 보내기 전 승인 (작업을 열 때 한 번 · 메모리 장부)
        if head == "outbound":
            if n == 2 and segs[1] == "preview" and method in ("GET", "POST"):
                if method == "POST":
                    b = self._read_json()
                    scope = (b.get("scope") or "").strip()
                    sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
                    pv = v3_outbound.build_preview(
                        db,
                        self.server.approvals,
                        scope=scope,
                        scope_id=sid,
                        agent=b.get("agent"),
                        url=b.get("url") or "",
                        company=b.get("company") or "",
                        role=b.get("role") or "",
                        posting_text=b.get("posting_text") or "",
                        collect_intel=bool(b.get("collect_intel", True)),
                        att_extractor=_extract_source_attachments_text,
                    )
                else:
                    scope = (query.get("scope") or [""])[0].strip()
                    sid = ((query.get("scope_id") or query.get("target_id") or query.get("source_id") or [""])[0]).strip()
                    ci_raw = (query.get("collect_intel") or ["1"])[0].strip().lower()
                    pv = v3_outbound.build_preview(
                        db,
                        self.server.approvals,
                        scope=scope,
                        scope_id=sid,
                        agent=(query.get("agent") or [None])[0],
                        url=(query.get("url") or [""])[0],
                        company=(query.get("company") or [""])[0],
                        role=(query.get("role") or [""])[0],
                        collect_intel=ci_raw not in ("0", "false", "no"),
                        att_extractor=_extract_source_attachments_text,
                    )
                return self.send_json(200, pv)
            if n == 2 and segs[1] == "approve" and method == "POST":
                b = self._read_json()
                scope = (b.get("scope") or "").strip()
                sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
                given_digest = str(b.get("digest") or "").strip()
                pv = v3_outbound.build_preview(
                    db,
                    self.server.approvals,
                    scope=scope,
                    scope_id=sid,
                    agent=b.get("agent"),
                    url=b.get("url") or "",
                    company=b.get("company") or "",
                    role=b.get("role") or "",
                    posting_text=b.get("posting_text") or "",
                    collect_intel=bool(b.get("collect_intel", True)),
                    att_extractor=_extract_source_attachments_text,
                )
                if not given_digest or given_digest != pv["digest"]:
                    raise ApiError(
                        409,
                        "changed",
                        "보낼 곳이나 보내는 범위가 바뀌었어요. 내용을 다시 확인해 주세요.",
                        extra={"preview": pv},
                    )
                rec = self.server.approvals.approve(
                    scope=pv["scope"],
                    scope_id=pv["scope_id"],
                    digest=pv["digest"],
                    title=pv["title"],
                    agent_id=pv["destination"]["agent_id"],
                )
                return self.send_json(200, {"approved": True, **rec})
            if n == 2 and segs[1] == "status" and method == "GET":
                return self.send_json(200, {
                    "approved": self.server.approvals.list_approved(),
                    "paths": v3_outbound.OUTBOUND_PATHS,
                })
            if n == 2 and segs[1] == "revoke" and method == "POST":
                b = self._read_json()
                if b.get("all"):
                    self.server.approvals.clear()
                    return self.send_json(200, {"revoked": True, "all": True, "remaining": 0})
                scope = (b.get("scope") or "").strip()
                sid = (b.get("scope_id") or b.get("target_id") or b.get("source_id") or "").strip()
                if scope not in v3_outbound.SCOPES:
                    raise ApiError(400, "bad_request", "취소할 작업 종류가 올바르지 않아요.")
                ok = self.server.approvals.revoke(scope, sid)
                return self.send_json(200, {
                    "revoked": bool(ok),
                    "remaining": len(self.server.approvals.list_approved()),
                })

        # --- 소스 DB
        if head == "sources":
            if n == 1 and method == "GET":
                kind = (query.get("kind") or [""])[0]
                return self.send_json(200, {"items": db.list_sources(kind)})
            if n == 1 and method == "POST":
                b = self._read_json()
                return self.send_json(200, db.create_source(
                    kind=b.get("kind") or "experience",
                    title=b.get("title") or "",
                    org=b.get("org") or "",
                    period=b.get("period") or "",
                    status=b.get("status") or "draft",
                    blocks=b.get("blocks"),
                    tags=b.get("tags"),
                    # 새로 더하는 숫자는 언제나 '확인 필요'로 넣는다
                    numbers=v3_db.numbers_from_screen(b.get("numbers")) if isinstance(b.get("numbers"), list) else None,
                ))
            if n == 2 and segs[1] == "number-schema" and method == "GET":
                return self.send_json(200, v3_db.get_number_schema())
            if n == 2:
                sid = segs[1]
                if method == "GET":
                    s = db.get_source(sid)
                    if not s:
                        raise KeyError("경험을 찾을 수 없어요.")
                    return self.send_json(200, {"source": s, "chat": db.get_chat("source:" + sid)})
                if method == "PUT":
                    import conflict as v3_conflict
                    _src_patch = self._read_json()
                    if isinstance(_src_patch.get("numbers"), list):
                        # 새로 더하는 숫자는 언제나 '확인 필요'로 넣는다(있던 숫자만 확인 상태를 바꿀 수 있다)
                        _src_cur = db.get_source(sid) or {}
                        _src_patch["numbers"] = v3_db.numbers_from_screen(_src_patch["numbers"], _src_cur.get("numbers"))
                    try:
                        return self.send_json(200, db.update_source(sid, _src_patch))
                    except v3_conflict.ConflictError as ce:
                        return self.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})
                if method == "DELETE":
                    return self.send_json(200, db.delete_source(sid))
            if n == 3 and segs[2] == "upload" and method == "POST":
                sid = segs[1]
                fname = (query.get("name") or ["file.bin"])[0]
                raw = self._read_raw(MAX_BIN_BODY)
                saved = db.attach_file_to_source(sid, fname, raw)
                ext = pathlib.Path(fname or "").suffix.lower()
                claimed_img = ext in v3_upload.SAFE_IMAGE_EXTS
                is_img = bool((saved.get("attachments") or [{}])[-1].get("is_image"))
                doc_exts = {".pdf", ".pptx", ".docx", ".txt", ".md", ".markdown", ".csv", ".json"}
                extract_info = {
                    "chars": 0,
                    "attempted": False,
                    "is_image": is_img,
                    "warning": "",
                    "max_upload_mb": MAX_BIN_BODY // (1024 * 1024),
                }
                if claimed_img and not is_img:
                    extract_info["warning"] = "파일 이름 끝은 이미지지만 실제 이미지가 아니에요. 깨진 미리보기를 막기 위해 일반 첨부 파일로 저장했어요."
                elif is_img:
                    extract_info["warning"] = "이미지를 첨부했어요. 그림 속 글자는 AI가 직접 읽지 못해요."
                elif ext in doc_exts:
                    extract_info["attempted"] = True
                    try:
                        got = _extract_uploaded_text(fname, raw)
                        extract_info["chars"] = int(got.get("chars") or len(got.get("text") or ""))
                    except ApiError as ae:
                        extract_info["chars"] = 0
                        extract_info["warning"] = ae.message
                    except Exception:
                        extract_info["chars"] = 0
                        extract_info["warning"] = "파일을 첨부했어요. 다만 글자를 뽑지 못해 AI가 내용을 직접 읽지 못해요. 필요한 내용은 카드에 직접 적어 주세요."
                else:
                    extract_info["warning"] = "파일을 첨부했어요. 이 형식에서는 글자를 뽑지 못해 AI가 내용을 직접 읽지 못해요."
                out = dict(saved)
                out["upload_extract"] = extract_info
                return self.send_json(200, out)
            if n == 3 and segs[2] == "cleanup-if-empty" and method == "POST":
                return self.send_json(200, db.cleanup_empty_source(segs[1]))
            if n == 4 and segs[2] == "attachments" and method == "DELETE":
                return self.send_json(200, db.delete_source_attachment(segs[1], segs[3]))

        if head == "files" and n == 3 and method == "GET":
            fp = db.resolve_source_file(segs[1], segs[2])
            ext = fp.suffix.lower()
            raw_bytes = fp.read_bytes()
            file_csp = ("Content-Security-Policy", "default-src 'none'; sandbox")
            actual_mime = v3_upload.detect_image_mime(raw_bytes) if ext in SAFE_INLINE_IMAGE_TYPES else ""
            if actual_mime:
                return self.send_bytes(200, raw_bytes, actual_mime, [file_csp])
            fn = urllib.parse.quote(fp.name, safe="")
            return self.send_bytes(
                200,
                raw_bytes,
                "application/octet-stream",
                [file_csp, ("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)],
            )

        if head == "extract-file" and n == 1 and method == "POST":
            fname = (query.get("name") or ["doc.txt"])[0]
            raw = self._read_raw(MAX_BIN_BODY)
            return self.send_json(200, _extract_uploaded_text(fname, raw))

        # --- 기업 · 공고 타깃
        if head == "targets":
            if n == 1 and method == "GET":
                return self.send_json(200, {"items": db.list_targets()})
            if n == 1 and method == "POST":
                b = self._read_json()
                return self.send_json(200, db.create_target(
                    company=b.get("company") or "",
                    role=b.get("role") or "",
                    deadline=b.get("deadline") or "",
                    url=b.get("url") or "",
                    posting_text=b.get("posting_text") or "",
                    questions_raw=b.get("questions_raw") or "",
                ))
            if n == 2 and segs[1] == "from-url" and method == "GET":
                # 로컬 실행 파일 유무만 확인한다. 공고나 외부 사이트를 열지 않는다.
                return self.send_json(200, v3_intel.research_browser.status())
            if n == 2 and segs[1] == "from-url" and method == "POST":
                b = self._read_json()
                url = (b.get("url") or "").strip()
                company = (b.get("company") or "").strip()
                role = (b.get("role") or "").strip()
                deadline = (b.get("deadline") or "").strip()
                posting_text = (b.get("posting_text") or "").strip()
                questions_raw = (b.get("questions_raw") or "").strip()
                if url and not posting_text:
                    try:
                        # 승인 전에는 주소의 모양만 본다(이름을 인터넷에 물어보지 않는다). 사설망 검사는 승인 뒤 받을 때 다시 한다
                        url = v3_intel.exp_fetch.check_url(url, resolve=None)
                    except Exception:
                        raise ApiError(
                            400,
                            "bad_url",
                            "주소가 올바르지 않아요. http:// 또는 https://로 시작하는 공고 주소를 넣어 주세요.",
                        )
                _needs_outbound = v3_outbound.from_url_needs_approval(b)
                if _needs_outbound:
                    approval = self._require_outbound_approval(
                        "new_target",
                        url=url,
                        company=company,
                        role=role,
                        posting_text=posting_text,
                        collect_intel=bool(b.get("collect_intel", True)),
                    )
                steps = []
                fetched = None
                research_priorities = None
                if url and not posting_text:
                    try:
                        fetched = v3_intel.fetch_posting_from_url(url, browser=approval["browser"])
                    except Exception as fe:
                        v3_log.log_info(
                            getattr(self.server, "logger", None),
                            "[from-url] fetch failed: %s" % type(fe).__name__,
                            extra_roots=(ROOT, db.root),
                        )
                        is_no_browser = not approval["browser"]
                        hint_msg = (
                            "Aside, Chrome, Edge를 찾지 못했어요. 설치 후 다시 시도하거나 아래에 회사 이름·공고 본문을 붙여 넣어 주소를 보존한 채 등록할 수 있어요. 주소를 빼려면 '주소 없이 만들기'를 눌러 주세요."
                            if is_no_browser
                            else "이 공고 주소에서 내용을 받아오지 못했어요(로그인이 필요하거나 막힌 페이지일 수 있어요). 아래에 회사 이름이나 공고 본문을 넣어 주소를 보존한 채 등록하거나, 원하면 '주소 없이 만들기'를 눌러 주세요."
                        )
                        if not is_no_browser and isinstance(fe, v3_intel.research_browser.BrowserError):
                            hint_msg = str(fe) + " 주소는 남겨 두고 아래에 공고를 직접 입력할 수 있어요."
                        return self.send_json(200, {
                            "needs_confirm": True,
                            "fetch_failed": True,
                            **v3_intel.research_browser.status(),
                            "extracted": {
                                "url": url,
                                "company": company,
                                "role": role,
                                "deadline": deadline,
                                "posting_text": "",
                                "questions_raw": questions_raw,
                                "hint": hint_msg,
                            },
                        })
                    company = company or fetched.get("company") or ""
                    role = role or fetched.get("posting") or ""
                    deadline = deadline or fetched.get("deadline") or ""
                    posting_text = fetched.get("text") or ""
                    # 1차 규칙 추출 신뢰도가 낮거나 회사명·직무 중 하나가 비어 있으면 초경량 AI 보조 판독 1회 실행
                    if (fetched.get("confidence") != "high" or not company or not role) and len(posting_text) >= 120:
                        try:
                            _ag = db.get_settings().get("agent")
                            _wd = db.session_workdir("posting_id")
                            ai_id = v3_ai.extract_posting_identity_ai(
                                url,
                                fetched.get("title_raw") or "",
                                posting_text,
                                fetched.get("meta") or {},
                                company,
                                role,
                                _ag,
                                _wd,
                                include_research=bool(b.get("collect_intel", True)),
                            )
                            research_priorities = ai_id.get("research_priorities")
                            if ai_id.get("company") and (not company or v3_pp.is_invalid_company(company)):
                                company = ai_id["company"]
                            if ai_id.get("role") and (not role or v3_pp.is_invalid_role(role, company)):
                                role = ai_id["role"]
                            if ai_id.get("deadline") and not deadline:
                                deadline = ai_id["deadline"]
                        except Exception:
                            pass
                    # 최종 뒤바뀜·노이즈 교정
                    _, _, _ps, _ss = v3_pp._host_info(url)
                    _hstem = _ss if _ps in ("greetinghr", "ninehire", "recruiter", "oopy", "notion") and _ss else _ps
                    company, role = v3_pp.validate_and_fix_pair(
                        company, role, host_stem=_hstem, og_site_name=(fetched.get("meta") or {}).get("og_site_name") or ""
                    )
                    if not questions_raw and fetched.get("questions_detected"):
                        questions_raw = "\n".join(fetched["questions_detected"])
                    steps.append("공고 링크에서 '%s · %s' (%s자) 추출 완료" % (company or "회사명 확인", role or "직무 확인", format(len(posting_text), ",")))
                elif posting_text and (not company or not role):
                    # 사용자가 공고 본문을 직접 붙여 넣은 경우에도 회사명·직무·마감일을 자동 추출해 채운다
                    parsed_p = v3_pp.extract_posting_metadata(url or "", {"title": "", "text": posting_text, "meta": {}})
                    company = company or parsed_p.get("company") or ""
                    role = role or parsed_p.get("posting") or ""
                    deadline = deadline or parsed_p.get("deadline") or ""
                    if (not company or not role) and len(posting_text) >= 80:
                        try:
                            _ag = db.get_settings().get("agent")
                            _wd = db.session_workdir("posting_id")
                            ai_id = v3_ai.extract_posting_identity_ai(url or "", "", posting_text, {}, company, role, _ag, _wd)
                            if ai_id.get("company") and not company:
                                company = ai_id["company"]
                            if ai_id.get("role") and not role:
                                role = ai_id["role"]
                            if ai_id.get("deadline") and not deadline:
                                deadline = ai_id["deadline"]
                        except Exception:
                            pass
                    if not questions_raw and parsed_p.get("questions_detected"):
                        questions_raw = "\n".join(parsed_p["questions_detected"])
                # 링크에서 회사명을 정확히 못 뽑았으면 '새 기업'으로 엉뚱한 기사를 수집하지 않고 1줄 확인을 요청한다
                _, _, _ps2, _ss2 = v3_pp._host_info(url) if url else ("", "", "", "")
                _hstem2 = _ss2 if _ps2 in ("greetinghr", "ninehire", "recruiter", "oopy", "notion") and _ss2 else _ps2
                if (url or posting_text) and not (b.get("company") or "").strip() and v3_pp.is_invalid_company(company, _hstem2):
                    return self.send_json(200, {
                        "needs_confirm": True,
                        "extracted": {
                            "url": url,
                            "company": "",
                            "role": role,
                            "deadline": deadline,
                            "posting_text": posting_text,
                            "questions_raw": questions_raw,
                            "hint": "공고 페이지에서 회사 이름을 정확히 읽지 못했어요. 아래에 실제 회사 이름만 넣어 주시면 DART·실적 분석을 바로 시작해요.",
                        },
                    })
                det = db.create_target(company=company or "새 기업", role=role, deadline=deadline, url=url, posting_text=posting_text, questions_raw=questions_raw)
                if _needs_outbound:
                    _tpv = v3_outbound.build_preview(db, self.server.approvals, "target", det["id"], att_extractor=_extract_source_attachments_text)
                    if approval["browser"] == _tpv["browser"] and approval["destination"] == _tpv["destination"] and (not _tpv["research_note"] or approval["research_note"]):
                        self.server.approvals.transfer_new_target(det["id"], _tpv["digest"], _tpv["title"], _tpv["destination"]["agent_id"])
                    else:
                        self.server.approvals.revoke("new_target", "new")
                steps.append("내 경험에서 잘 맞는 경험 %d개를 자동으로 연결했어요" % len(det["linked_source_ids"]))
                collected = None
                # 기업 자료 모으기는 바깥 사이트를 부르는 일이라, 위에서 승인을 거친 요청일 때에만 한다(승인을 묻지 않은 길로는 모으지 않는다).
                # 회사 이름이 아직 없는 것으로 치는 이름은 outbound.py 한 곳(NO_COMPANY_NAMES)에 둔다
                if _needs_outbound and bool(b.get("collect_intel", True)) and det["company"] not in v3_outbound.NO_COMPANY_NAMES:
                    try:
                        collected = v3_intel.collect_target_intel(db, det["id"], research_priorities=research_priorities, browser=approval["browser"],
                                                                    planner=self._research_planner(det["id"], _tpv))
                        c = collected["counts"]
                        steps.append("DART %d건 · KIND %d건 · 공식 원문 %d건 수집 완료" % (c["dart"], c["kind"], c["fetched_pages"]))
                    except Exception as e:
                        steps.append("일부 기업 자료 수집 생략: %s" % str(e)[:80])
                return self.send_json(200, {"target": db.get_target_detail(det["id"]), "collected": collected, "steps": steps})
            if n == 2:
                tid = segs[1]
                if method == "GET":
                    det = db.get_target_detail(tid)
                    if not det:
                        raise KeyError("지원할 곳을 찾을 수 없어요.")
                    return self.send_json(200, det)
                if method == "PUT":
                    import conflict as v3_conflict
                    try:
                        return self.send_json(200, db.update_target(tid, self._read_json()))
                    except v3_conflict.ConflictError as ce:
                        return self.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})
                if method == "DELETE":
                    return self.send_json(200, db.delete_target(tid))
            if n == 3:
                tid, sub = segs[1], segs[2]
                if sub == "collect-intel" and method == "POST":
                    approval = self._require_outbound_approval("target", tid)
                    col = v3_intel.collect_target_intel(db, tid, browser=approval["browser"],
                                                               planner=self._research_planner(tid, approval))
                    return self.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})
                if sub == "intel-sources" and method == "POST":
                    full_ctype = self.headers.get("Content-Type") or ""
                    if full_ctype.split(";")[0].strip().lower() == "multipart/form-data":
                        import email.parser as _ep
                        import email.policy as _epol

                        raw_mp = self._read_raw(MAX_BIN_BODY)
                        header_bytes = ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % full_ctype).encode("latin-1", "replace")
                        msg = _ep.BytesParser(policy=_epol.default).parsebytes(header_bytes + raw_mp)
                        mp_title = ""
                        mp_url = ""
                        mp_filename = ""
                        mp_file_bytes = None
                        for part in msg.iter_parts():
                            field_name = part.get_param("name", header="content-disposition")
                            if field_name == "file":
                                mp_filename = part.get_filename() or "upload.txt"
                                mp_file_bytes = part.get_payload(decode=True) or b""
                            elif field_name == "title":
                                mp_title = (part.get_payload(decode=True) or b"").decode("utf-8", "replace").strip()
                            elif field_name == "url":
                                mp_url = (part.get_payload(decode=True) or b"").decode("utf-8", "replace").strip()
                        if mp_file_bytes is None or len(mp_file_bytes) == 0:
                            raise ApiError(400, "missing_file", "올릴 파일을 골라 주세요.")
                        ext_res = _extract_uploaded_text(mp_filename, mp_file_bytes)
                        col = v3_intel.add_user_intel_source(
                            db,
                            tid,
                            title=mp_title or ext_res["filename"],
                            text=ext_res["text"],
                            url=mp_url,
                            orig_filename=ext_res["filename"],
                        )
                        return self.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})
                    b = self._read_json()
                    col = v3_intel.add_user_intel_source(
                        db,
                        tid,
                        title=b.get("title") or "",
                        text=b.get("text") or "",
                        url=b.get("url") or "",
                    )
                    return self.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})
                if sub == "outputs" and method == "POST":
                    if not db.get_target_detail(tid):
                        raise KeyError("지원할 곳을 찾을 수 없어요.")
                    b = self._read_json()
                    o_kind = b.get("kind") or "cover"
                    o_title = (b.get("title") or "").strip() if o_kind == "cover" else (b.get("title") or "새 서류")
                    o_content = dict(b.get("content") or {"text": ""})
                    if o_kind == "cover" and "selected_point_ids" not in o_content and not v3_ai.is_blank_cover_title(o_title):
                        _t_det = db.get_target_detail(tid)
                        if _t_det and _t_det.get("intel"):
                            o_content["selected_point_ids"] = v3_ai.recommend_default_point_ids(_t_det["intel"], o_title)
                            o_content["points_initialized"] = True
                    raw_sort = b.get("sort_order")
                    sort_order = int(raw_sort) if raw_sort is not None else None
                    out = db.create_output(
                        tid, o_kind, o_title,
                        b.get("limit_chars"), b.get("count_rule") or "공백 포함",
                        sort_order, o_content,
                    )
                    return self.send_json(200, out)
                if sub == "app-sheet" and method == "GET":
                    import app_sheet as v3_app_sheet  # noqa: E402

                    return self.send_json(200, v3_app_sheet.build_app_sheet(db, tid))
                if sub == "rebuild-docs" and method == "POST":
                    # 연결한 소스가 바뀌었을 때 기존 편집을 유지하면서 이력서/포트폴리오 동기화(scope 로 개별 초기화 지원)
                    b = self._read_json()
                    scope = str(b.get("scope") or "all")
                    backups = db.sync_linked_sources_into_docs(
                        tid, force_reset=bool(b.get("reset")), scope=scope,
                        expected_updated_at=b.get("expected_updated_at"),
                    )
                    det = db.get_target_detail(tid)
                    if det and backups:
                        det["reset_backups"] = backups
                    return self.send_json(200, det)
                if sub == "restore-reset-doc" and method == "POST":
                    import doc_reset as v3_doc_reset  # noqa: E402

                    b = self._read_json()
                    try:
                        res = v3_doc_reset.restore_reset_backup(
                            db,
                            target_id=tid,
                            backup_id=b.get("backup_id") or "",
                            expected_updated_at=b.get("expected_updated_at"),
                            scope=b.get("scope") or "",
                        )
                        return self.send_json(200, res)
                    except v3_doc_reset.ResetAlreadyRestoredError as e:
                        raise ApiError(409, "already_restored", str(e))
                    except PermissionError as e:
                        raise ApiError(403, "forbidden", str(e))
                if sub == "import-doc-candidates" and method == "GET":
                    import doc_transfer as v3_doc_transfer  # noqa: E402

                    scope = (query.get("scope") or [""])[0]
                    return self.send_json(200, v3_doc_transfer.list_import_candidates(db, tid, scope))
                if sub == "import-doc" and method == "POST":
                    import doc_transfer as v3_doc_transfer  # noqa: E402

                    b = self._read_json()
                    res = v3_doc_transfer.import_doc_from_target(
                        db,
                        target_id=tid,
                        source_target_id=b.get("source_target_id") or "",
                        expected_updated_at=b.get("expected_updated_at"),
                        expected_source_updated_at=b.get("expected_source_updated_at"),
                        scope=b.get("scope") or "",
                    )
                    return self.send_json(200, res)

            if n == 4 and segs[2] == "intel-sources" and method == "DELETE":
                tid, src_id = segs[1], segs[3]
                col = v3_intel.delete_user_intel_source(db, tid, src_id)
                return self.send_json(200, {"collected": col, "target": db.get_target_detail(tid)})

        if head == "trash":
            if n == 1 and method == "GET":
                return self.send_json(200, {"items": db.list_trash()})
            if n == 2 and segs[1] == "restore" and method == "POST":
                b = self._read_json()
                try:
                    return self.send_json(200, db.restore_trash(b.get("bundle_id") or ""))
                except v3_db.TrashAlreadyRestoredError as e:
                    raise ApiError(409, "already_restored", str(e))
                except v3_db.TrashParentMissingError as e:
                    raise ApiError(409, "parent_missing", str(e))

        if head == "outputs" and n == 2:
            oid = segs[1]
            if method == "PUT":
                import conflict as v3_conflict
                try:
                    return self.send_json(200, db.update_output(oid, self._read_json()))
                except v3_conflict.ConflictError as ce:
                    return self.send_json(409, {"code": "conflict", "error": str(ce), "current": ce.current})
            if method == "DELETE":
                return self.send_json(200, db.delete_output(oid))

        if head == "chat" and n == 1:
            skey = (query.get("key") or [""])[0]
            if method == "GET":
                return self.send_json(200, v3_decisions.strip_pending_compare_from_chat(db.get_chat(skey)))
            if method == "DELETE":
                return self.send_json(200, db.reset_chat(skey))

        # --- AI 초안 받기 · 버리기 · 숫자 확인 ([고침 15])
        if head == "chat" and n == 3 and segs[1] == "proposals":
            if segs[2] == "pending" and method == "GET":
                skey = (query.get("key") or [""])[0]
                items = v3_proposals.list_pending_proposals(
                    db, skey, attachment_extractor=_extract_source_attachments_text
                )
                if items:
                    chat_rec = db.get_chat(skey)
                    msg_meta = {
                        str(m.get("id") or ""): (str(m.get("agent") or ""), str(m.get("model") or ""))
                        for m in (chat_rec.get("messages") or [])
                        if isinstance(m, dict) and m.get("role") == "assistant"
                    }
                    chat_agent = str(chat_rec.get("agent") or "")
                    for it in items:
                        m_agent, m_model = msg_meta.get(str(it.get("message_id") or ""), ("", ""))
                        if m_model:
                            it["model"] = m_model
                            it["agent"] = m_agent or chat_agent
                return self.send_json(200, {"items": items})
            if segs[2] == "decide" and method == "POST":
                b = self._read_json()
                try:
                    res = v3_proposals.decide_proposal(
                        db,
                        scope_key=b.get("scope_key") or "",
                        message_id=b.get("message_id") or "",
                        proposal_id=b.get("proposal_id") or "",
                        action=b.get("action") or "",
                        edited_data=b.get("edited_data"),
                        choice=b.get("choice") or "",
                    )
                    return self.send_json(200, res)
                except v3_proposals.ProposalConflictError as e:
                    raise ApiError(409, "proposal_conflict", str(e))
                except v3_proposals.ProposalAccessError as e:
                    raise ApiError(403, "proposal_forbidden", str(e))
            if segs[2] == "undo" and method == "GET":
                skey = (query.get("scope_key") or [""])[0]
                return self.send_json(200, v3_proposals.get_proposal_undo(db, skey))
            if segs[2] == "undo" and method == "POST":
                b = self._read_json()
                try:
                    return self.send_json(
                        200,
                        v3_proposals.undo_proposal(
                            db,
                            scope_key=b.get("scope_key") or "",
                            undo_id=b.get("undo_id") or "",
                        ),
                    )
                except v3_proposals.ProposalUndoExpiredError as e:
                    raise ApiError(409, "undo_expired", str(e))

        if head == "chat" and n == 2 and segs[1] == "numbers-check" and method == "POST":
            return self.send_json(
                200,
                v3_numbers.check_for_request(
                    db, self._read_json(), attachment_extractor=_extract_source_attachments_text
                ),
            )

        # --- PDF / HTML 내보내기 · 지원서 한 벌 묶음(ZIP)
        if head == "export" and n == 3 and method in ("GET", "POST"):
            kind, oid = segs[1], segs[2]
            # 무거운 PDF · 묶음 만들기는 POST 로만. 다만 이미 만들어 둔 Mac 앱은 내려받기를 GET 에 스튜디오 머리말을 붙여 부르므로
            # (tools/studio/macos/CareerStudioApp.swift 의 promptAndDownload), 그 머리말이 있는 GET 은 받는다(다른 화면은 이 머리말을 붙일 수 없다)
            if kind in ("resume-pdf", "portfolio-pdf", "bundle") and method != "POST" and self.headers.get(HEADER_NAME) != HEADER_VALUE:
                return self.send_bytes(
                    405,
                    json.dumps(
                        {
                            "error": "PDF와 지원서 한 벌 내보내기는 POST 요청으로만 할 수 있어요.",
                            "code": "method_not_allowed",
                        },
                        ensure_ascii=False,
                    ).encode("utf-8"),
                    "application/json; charset=utf-8",
                    [("Allow", "POST")],
                )
            if kind == "bundle":
                import bundle_export as v3_bundle  # noqa: E402

                try:
                    zip_bytes, zip_name, names = v3_bundle.build_application_bundle_zip(db, oid, v3_pdf)
                except RuntimeError as e:
                    raw_msg = str(e)
                    err_msg = (
                        raw_msg
                        if ("인쇄(" in raw_msg or "Ctrl+P" in raw_msg)
                        else (
                            "%s 대신 개별 서류의 '미리보기'에서 브라우저의 인쇄(Mac은 ⌘P, 윈도우는 Ctrl+P)로 PDF로 저장할 수 있어요."
                            % raw_msg
                        )
                    )
                    raise ApiError(503, "pdf_render_failed", err_msg)
                fn = urllib.parse.quote(zip_name, safe="")
                return self.send_bytes(
                    200,
                    zip_bytes,
                    "application/zip",
                    [
                        ("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn),
                        ("X-Bundle-File-Count", str(len(names))),
                    ],
                )
            out = db.get_output(oid)
            if not out:
                raise KeyError("서류를 찾을 수 없어요.")
            tgt = db.get_target_detail(out["target_id"])
            if kind in ("resume-html", "resume-pdf"):
                html_doc = v3_pdf.render_resume_html(db, tgt, out)
                if kind == "resume-html":
                    return self.send_bytes(200, html_doc.encode("utf-8"), "text/html; charset=utf-8")
                import osutil
                try:
                    pdf_bytes = v3_pdf.html_to_pdf_bytes(html_doc)
                except RuntimeError as e:
                    raise ApiError(503, "pdf_unavailable", str(e))
                safe_co = osutil.safe_filename(tgt["company"], "서류")
                fn = urllib.parse.quote("%s_이력서.pdf" % safe_co, safe="")
                return self.send_bytes(200, pdf_bytes, "application/pdf", [("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)])
            if kind in ("portfolio-html", "portfolio-pdf"):
                html_doc = v3_pdf.render_portfolio_html(db, tgt, out)
                if kind == "portfolio-html":
                    return self.send_bytes(200, html_doc.encode("utf-8"), "text/html; charset=utf-8")
                import osutil
                try:
                    pdf_bytes = v3_pdf.html_to_pdf_bytes(html_doc)
                except RuntimeError as e:
                    raise ApiError(503, "pdf_unavailable", str(e))
                safe_co = osutil.safe_filename(tgt["company"], "서류")
                fn = urllib.parse.quote("%s_포트폴리오.pdf" % safe_co, safe="")
                return self.send_bytes(200, pdf_bytes, "application/pdf", [("Content-Disposition", "attachment; filename*=UTF-8''%s" % fn)])

        # --- 합격 글과 겹침 검사 (로컬 전용)
        if head == "overlap" and n == 2 and segs[1] == "check" and method == "POST":
            b = self._read_json()
            oid = str(b.get("output_id") or "").strip()
            has_text = "text" in b and b.get("text") is not None
            text_val = str(b.get("text") or "") if has_text else ""
            ctx_texts = []
            if oid:
                out = db.get_output(oid)
                if not out:
                    raise KeyError("서류를 찾을 수 없어요.")
                if not has_text:
                    text_val = v3_overlap.extract_output_text(out)
                if out.get("title"):
                    ctx_texts.append(str(out["title"]))
                tgt = db.get_target_detail(out["target_id"])
                if tgt and tgt.get("posting_text"):
                    ctx_texts.append(str(tgt["posting_text"]))
            res = v3_overlap.check_text(_overlap_root(db), text_val, context_texts=ctx_texts)
            if oid:
                res["output_id"] = oid
            return self.send_json(200, res)

        # --- RLHF 1단계(합격작 문체 선별) · 2단계(내 초안 👍/👎 & A/B 선택)
        if head == "rlhf":
            if n == 2 and segs[1] == "style-pack":
                import style_pack
                if method == "GET":
                    return self.send_json(200, style_pack.status(db))
                if method == "POST":
                    password = self._read_json().get("password")
                    def prepare():
                        v3_rlhf.query_corpus(db, page_size=1)
                    return self.send_json(200, style_pack.start(
                        db, password, prepare,
                        corpus_available=v3_rlhf._resolve_corpus_paths(db)[0].is_file(),
                    ))
            if n == 2 and segs[1] == "corpus" and method == "GET":
                return self.send_json(
                    200,
                    v3_rlhf.query_corpus(
                        db,
                        role_group=(query.get("role_group") or [""])[0],
                        qtype=(query.get("qtype") or [""])[0],
                        year=(query.get("year") or [""])[0],
                        subtitle=(query.get("subtitle") or [""])[0],
                        status=(query.get("status") or [""])[0],
                        q=(query.get("q") or [""])[0],
                        sort=(query.get("sort") or ["recommended"])[0],
                        page=_parse_int_param((query.get("page") or ["1"])[0], 1, "페이지"),
                        page_size=_parse_int_param((query.get("page_size") or ["24"])[0], 24, "페이지 크기"),
                    ),
                )
            if n == 3 and segs[1] == "corpus":
                item_key = segs[2]
                if method == "GET":
                    return self.send_json(200, v3_rlhf.get_corpus_item_detail(db, item_key))
                if method == "PUT":
                    b = self._read_json()
                    saved = v3_rlhf.save_corpus_review(
                        db,
                        item_key,
                        rating=b.get("rating") or "",
                        highlights=b.get("highlights") or [],
                        note=b.get("note") or "",
                    )
                    return self.send_json(200, saved)
            if n == 4 and segs[1] == "corpus" and segs[3] == "memo" and method == "PUT":
                item_key = segs[2]
                b = self._read_json()
                return self.send_json(200, v3_rlhf.update_corpus_memo(db, item_key, b.get("note") or ""))
            if n == 2 and segs[1] == "profile" and method == "GET":
                return self.send_json(200, v3_rlhf.build_personal_style_profile(db))
            if n == 2 and segs[1] == "profile-prefs" and method == "PUT":
                return self.send_json(200, v3_rlhf.save_profile_prefs(db, self._read_json()))
            if n == 2 and segs[1] == "style-types" and method == "GET":
                oid = (query.get("output_id") or [""])[0]
                title = (query.get("title") or [""])[0]
                selected_id = ""
                if oid:
                    _out = db.get_output(oid)
                    if _out:
                        if not title:
                            title = _out.get("title") or ""
                        selected_id = str((_out.get("content") or {}).get("style_type_id") or "").strip()
                res = v3_style_types.recommend_for_question(db, title)
                res["selected_style_type_id"] = selected_id
                return self.send_json(200, res)
            if n == 2 and segs[1] == "draft-feedback":
                if method == "GET":
                    oid = (query.get("output_id") or [""])[0]
                    return self.send_json(200, {"items": v3_rlhf.list_draft_feedback(db, output_id=oid)})
                if method == "POST":
                    return self.send_json(201, v3_rlhf.add_draft_feedback(db, self._read_json()))
            if n == 3 and segs[1] == "draft-feedback" and method == "DELETE":
                v3_rlhf.delete_draft_feedback(db, segs[2])
                return self.send_json(200, {"deleted": segs[2]})

        # --- 글의 결정 (방법/양식/글의결정.json)
        if head == "decisions" and n == 2 and segs[1] == "types" and method == "GET":
            oid = (query.get("output_id") or [""])[0]
            title = (query.get("title") or [""])[0]
            selected_dec_id = ""
            saved_plan = None
            if oid:
                _out = db.get_output(oid)
                if _out:
                    if not title:
                        title = _out.get("title") or ""
                    _oc = _out.get("content") or {}
                    selected_dec_id = str(_oc.get("decision_type_id") or "").strip()
                    if isinstance(_oc.get("cover_plan"), dict):
                        saved_plan = _oc.get("cover_plan")
            res = v3_decisions.list_types_for_question(title)
            res["selected_decision_type_id"] = selected_dec_id
            res["saved_plan"] = saved_plan
            res["compare_stats"] = v3_decisions.get_compare_stats(db)
            return self.send_json(200, res)

        # --- AI SSE 스트리밍 및 뒤에서 계속되는 실행 관리
        if head == "ai":
            if n == 2 and segs[1] == "preview" and method == "POST":
                body = self._read_json()
                return self.send_json(200, self._request_material_preview(body))
            if n == 2 and segs[1] == "stream" and method == "POST":
                return self._handle_ai_stream(self._read_json())
            if n == 2 and segs[1] == "runs" and method == "GET":
                return self.send_json(200, self.server.bg_runs.list_runs())
            if n == 4 and segs[1] == "runs" and segs[3] == "ack" and method == "POST":
                return self.send_json(200, {"ok": self.server.bg_runs.ack(segs[2])})
            if n == 3 and segs[1] == "cancel" and method == "POST":
                rid = segs[2]
                c_run = v3_ai.RUNS.cancel(rid)
                c_bg = self.server.bg_runs.mark_cancelled(rid)
                return self.send_json(200, {"cancelled": bool(c_run or c_bg)})

        raise ApiError(404, "not_found", "지원하지 않는 요청 경로예요.")

    def _research_planner(self, tid, preview):
        if not preview.get("research_note"):
            return None
        def choose(company, role, posting, hits):
            if not self.server.approvals.is_approved("target", tid, preview["digest"]):
                return []
            options = preview["destination"]
            topics = v3_ai.choose_public_followups(
                company, role, posting, hits, options, self.server.db.session_workdir("public_research")
            )
            return topics if self.server.approvals.is_approved("target", tid, preview["digest"]) else []
        return choose

    def _require_outbound_approval(
        self,
        scope: str,
        scope_id: str = "",
        agent: str = None,
        url: str = "",
        company: str = "",
        role: str = "",
        posting_text: str = "",
        collect_intel: bool = True,
        message: str = "",
        imported_text: str = "",
        request_body: dict = None,
    ) -> dict:
        pv = v3_outbound.build_preview(
            self.server.db,
            self.server.approvals,
            scope=scope,
            scope_id=scope_id,
            agent=agent,
            url=url,
            company=company,
            role=role,
            posting_text=posting_text,
            collect_intel=collect_intel,
            att_extractor=_extract_source_attachments_text,
            message=message,
            imported_text=imported_text,
        )
        if request_body is not None and not pv["approved"]:
            detail = self._request_material_preview(request_body)
            pv.update(detail)
            difference = detail["request_total_chars"] - pv["total_chars"]
            if difference > 0:
                pv["sends"].append({"id": "request_extra", "label": "이번 요청에 함께 가는 재료와 안내",
                                    "detail": "이번 요청을 조립해 확인한 추가 분량이에요", "count": 1, "unit": "건", "chars": difference})
                pv["total_chars"] += difference
        if not pv["approved"]:
            raise ApiError(
                428,
                "need_approval",
                "바깥으로 보내기 전에 승인이 필요해요.",
                extra={"preview": pv},
            )
        return pv

    def _request_material_preview(self, body: dict) -> dict:
        mode = body.get("mode") or "source_chat"
        db = self.server.db
        if mode == "write":
            out = db.get_output(body.get("output_id") or "")
            if not out:
                raise ApiError(404, "not_found", "서류를 찾을 수 없어요.")
            tid = out["target_id"]
            if body.get("target_id") and body["target_id"] != tid:
                raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
            body = dict(body, target_id=tid)
            key = "target:%s:%s" % (tid, out["id"])
        elif mode == "source_chat":
            key = "source:%s" % (body.get("source_id") or "")
        elif mode == "target_intel":
            key = "target:%s:intel" % (body.get("target_id") or "")
        else:
            raise ApiError(400, "bad_mode", "알 수 없는 AI 모드예요.")
        if body.get("scope_key") and body["scope_key"] != key:
            raise ApiError(400, "bad_request", "이 대화는 그 작업의 것이 아니에요.")
        chat = db.get_chat(key)
        tail = v3_outbound.request_history(chat)
        if mode == "write" and out.get("kind") == "cover" and body.get("compare_mode"):
            first, second = v3_outbound.compare_request_bodies(body)
            a = self._measure_request_prompt(mode, first, tail)
            b = self._measure_request_prompt(mode, second, [])
            by_id = {item["id"]: item for item in a["request_items"]}
            for item in b["request_items"]:
                if item["id"] in by_id:
                    by_id[item["id"]]["chars"] += item["chars"]
                else:
                    by_id[item["id"]] = item
            return {"request_items": list(by_id.values()), "request_total_chars": a["request_total_chars"] + b["request_total_chars"]}
        return self._measure_request_prompt(mode, body, tail)

    def _measure_request_prompt(self, mode, body, tail):
        items = v3_outbound.RequestMaterials(body.get("exclude_items"))
        prompt = self._build_prompt(mode, body, tail, False, materials=items)
        for field, label, tag in (
            ("document", "현재 작성 중인 서류", "현재 작성 중인 서류"),
            ("company_brief", "회사와 직무의 기본 정보", "지원 기업 정보 브리프"),
            ("posting_info", "회사와 직무의 기본 정보", "채용 공고"),
            ("style_type", "고른 글의 유형", "참고할 전개 호흡 (내용 흐름에 맞게 자연스럽게 활용 — 억지로 칸 맞추기 금지)"),
            ("source_numbers", "고른 경험의 숫자와 확인 상태", "소스의 숫자와 확인 상태"),
            ("career_pivot", "설정에 적은 내 직무 · 바꾸려는 직무", "직무 전환 맥락 (사용자 설정)"),
        ):
            items.fixed_section(prompt, field, label, tag)
        # 공고 원문은 회사 정보 구획의 일부다. 중복 계산하지 않는다.
        posting = next((i for i in items.items if i["id"] == "posting_text" and not i["excluded"]), None)
        if posting:
            for item in items.items:
                if item["id"] in ("company_brief", "posting_info"):
                    item["chars"] = max(0, item["chars"] - posting["chars"])
        return items.finish(prompt)

    def _build_prompt(self, mode: str, body: dict, history_tail: list, is_resume: bool, materials=None) -> str:
        db: v3_db.CareerDB = self.server.db
        msg = (body.get("message") or "").strip()
        items = materials if materials is not None else v3_outbound.RequestMaterials(body.get("exclude_items"))
        items.take("current_message", "이번에 보내는 내 말", msg, optional=False, chars=len(v3_ai._escape_prompt_text(msg)))
        if mode != "target_intel" and not is_resume:
            history_tail = items.history(history_tail)
        if mode == "source_chat":
            src = db.get_source(body.get("source_id") or "")
            if not src:
                raise ApiError(404, "not_found", "경험을 찾을 수 없어요.")
            att_texts = _extract_source_attachments_text(db, src)
            items.take("source_card", "경험 카드 · " + (src.get("title") or "이름 없는 경험"), src, optional=False)
            att_texts = [a for a in att_texts if items.take(
                items.stable_key("attachment", a.get("id") or a),
                "첨부 문서 · " + (a.get("name") or "문서"), a.get("text"),
                chars=len(v3_ai._escape_prompt_text(a.get("text") or "")))]
            return v3_ai.build_source_chat_prompt(src, history_tail, msg, is_resume, attachments_text=att_texts)
        if mode == "target_intel":
            tgt = db.get_target_detail(body.get("target_id") or "")
            if not tgt:
                raise ApiError(404, "not_found", "지원할 곳을 찾을 수 없어요.")
            tgt = items.posting(tgt, 6000)
            collected = tgt.get("collected") or {}
            sources = []
            for source in collected.get("sources") or []:
                compact = {"kind": source.get("kind"), "title": source.get("title"), "url": source.get("url"),
                           "excerpt": (source.get("body_excerpt") or source.get("snippet") or "")[:4200]}
                key = items.stable_key("collected", {"id": source.get("id"), "material": compact})
                if items.take(key, "기업 자료 · " + (source.get("title") or "자료"), compact):
                    sources.append(source)
            brief_sources = items.cards("source", db.list_sources()[:v3_ai.INTEL_SOURCE_LIMIT], "내 경험 요약", compact=True)
            return v3_ai.build_target_intel_prompt(tgt, dict(collected, sources=sources), brief_sources, msg, is_resume)
        if mode == "write":
            tgt = db.get_target_detail(body.get("target_id") or "")
            out = db.get_output(body.get("output_id") or "")
            if not tgt or not out:
                raise ApiError(404, "not_found", "서류나 지원할 곳 정보를 찾을 수 없어요.")
            if out.get("target_id") != tgt["id"]:
                raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
            if out["kind"] == "cover":
                # 자소서는 사용자가 이 문항에 명시적으로 선택한 인용 소스만 전달한다(미선택 소스는 절대 전달하지 않음)
                if isinstance(body.get("cited_source_ids"), list):
                    raw_ids = body.get("cited_source_ids")
                else:
                    raw_ids = (out.get("content") or {}).get("cited_source_ids") or []
                picked_ids = list(dict.fromkeys(str(x) for x in raw_ids if str(x).strip()))
                linked = [db.get_source(sid) for sid in picked_ids]
                linked = items.cards("source", [s for s in linked if s])
                inc_cred = (
                    bool(body.get("include_credentials"))
                    if "include_credentials" in body
                    else bool((out.get("content") or {}).get("include_credentials"))
                )
                creds = items.cards("credential", db.list_sources("credential")[:12], "이력 · 자격") if inc_cred else []
                # 자소서는 사용자가 체크한 기업분석 포인트만 별도로 전달한다
                all_pts = v3_ai.extract_company_points(tgt.get("intel") or {})
                pt_map = {p["id"]: p for p in all_pts}
                if isinstance(body.get("selected_point_ids"), list):
                    raw_pids = body.get("selected_point_ids")
                else:
                    raw_pids = (out.get("content") or {}).get("selected_point_ids") or []
                sel_pts = [pt_map[pid] for pid in dict.fromkeys(str(x) for x in raw_pids) if pid in pt_map]
                sel_pts = [p for p in sel_pts if items.take("point:" + p["id"], "기업 포인트 · " + p["title"], p)]
                tgt = items.posting(tgt, 1800)
                # 공고 요건은 기본 회사 소개에도 들어가므로 제외한 요건은 거기서도 뺀다.
                tgt = v3_outbound.filter_cover_intel(tgt, items.applied_exclusions())
                raw_appeal = (
                    body.get("appeal_level")
                    if "appeal_level" in body
                    else (out.get("content") or {}).get("appeal_level")
                )
                appeal_lv = v3_ai.normalize_appeal_level(raw_appeal)
                rlhf_prof = v3_rlhf.build_personal_style_profile(db)
                rlhf_ov = rlhf_prof.get("overrides") or {}
                raw_style_id = (
                    body.get("style_type_id")
                    if "style_type_id" in body
                    else (out.get("content") or {}).get("style_type_id")
                )
                style_id = str(raw_style_id or "").strip()
                style_bp = v3_style_types.build_blueprint(db, style_id) if style_id else None
                raw_dec_id = (
                    body.get("decision_type_id")
                    if "decision_type_id" in body
                    else (out.get("content") or {}).get("decision_type_id")
                )
                dec_id = str(raw_dec_id or "").strip()
                if bool(body.get("plan_mode")):
                    plan_decision = v3_decisions.format_decision_type_prompt(dec_id, qtype_hint=(v3_ai.detect_question_types(out.get("title") or "") or [""])[0], include_avoid=True) if dec_id else ""
                    items.take("decision_type", "고른 글의 유형과 까닭", plan_decision, optional=False, chars=len(plan_decision))
                    raw_plan_for_replan = (
                        body.get("cover_plan")
                        if "cover_plan" in body
                        else (out.get("content") or {}).get("cover_plan")
                    )
                    if v3_decisions.has_saved_plan(raw_plan_for_replan):
                        raw_plan_for_replan = items.take("cover_plan", "받은 계획과 내 답", raw_plan_for_replan,
                            chars=len(v3_decisions.format_plan_prompt(raw_plan_for_replan)))
                    return v3_decisions.build_plan_prompt(
                        tgt,
                        out,
                        linked,
                        creds,
                        sel_pts,
                        history_tail,
                        msg,
                        decision_type_id=dec_id,
                        current_plan=raw_plan_for_replan if v3_decisions.has_saved_plan(raw_plan_for_replan) else None,
                    )
                _qts_h = v3_ai.detect_question_types(out.get("title") or "")
                dec_block = (
                    v3_decisions.format_decision_type_prompt(dec_id, qtype_hint=_qts_h[0] if _qts_h else "")
                    if dec_id
                    else ""
                )
                items.take("decision_type", "고른 글의 유형과 까닭", dec_block, optional=False, chars=len(dec_block))
                profile_block = rlhf_prof.get("prompt_block") or ""
                items.take("style_profile", "내 문체 취향 요약", profile_block, optional=False, chars=len(profile_block))
                raw_plan = (
                    body.get("cover_plan")
                    if "cover_plan" in body
                    else (out.get("content") or {}).get("cover_plan")
                )
                plan_block = v3_decisions.format_plan_prompt(raw_plan) if v3_decisions.has_saved_plan(raw_plan) else ""
                plan_block = items.take("cover_plan", "받은 계획과 내 답", plan_block, chars=len(plan_block), empty="")
                # 현재 문서 JSON에도 선택한 재료의 설정과 계획이 들어 있다. 제외는 사본에서만 적용한다.
                out = v3_outbound.filter_cover_output(out, linked, creds, sel_pts, bool(plan_block), items.applied_exclusions())
                checks_inst = (
                    v3_decisions.format_checks_instruction()
                    if (dec_block or plan_block) and not bool(body.get("ab_mode"))
                    else ""
                )
                return v3_ai.build_write_prompt(
                    tgt,
                    out,
                    linked,
                    creds,
                    history_tail,
                    msg,
                    is_resume,
                    selected_company_points=sel_pts,
                    appeal_level=appeal_lv,
                    rlhf_profile_block=profile_block,
                    rlhf_overrides=rlhf_ov,
                    blueprint=style_bp,
                    ab_mode=bool(body.get("ab_mode")),
                    decision_block=dec_block,
                    plan_block=plan_block,
                    checks_instruction=checks_inst,
                    career_pivot=(db.get_settings().get("career_pivot") or None),
                )
            else:
                linked = [db.get_source(sid) for sid in tgt["linked_source_ids"]]
                linked = items.cards("source", [s for s in linked if s])
                creds = items.cards("credential", db.list_sources("credential")[:12], "이력 · 자격")
                if not v3_ai._has_saved_intel(tgt.get("intel") or {}):
                    tgt = items.posting(tgt, 6000)
                return v3_ai.build_write_prompt(tgt, out, linked, creds, history_tail, msg, is_resume)
        raise ApiError(400, "bad_mode", "알 수 없는 AI 모드: %s" % mode)

    def _handle_ai_stream(self, body: dict):
        db: v3_db.CareerDB = self.server.db
        mode = body.get("mode") or "source_chat"
        scope_key = body.get("scope_key") or ("%s:%s" % (mode, body.get("source_id") or body.get("output_id") or body.get("target_id") or "default"))
        user_msg = (body.get("message") or "").strip()
        if not user_msg:
            raise ApiError(400, "empty", "메시지를 입력해 주세요.")

        settings = db.get_settings()
        _preflight_err = v3_ai_preflight.check_agent_installed(settings, body.get("agent"))
        if _preflight_err:
            raise ApiError(400, _preflight_err["code"], _preflight_err["error"], extra=_preflight_err)
        agent_id = v3_ai.AGENTS.default_id(body.get("agent") or settings.get("agent"))
        # 승인은 '그 작업'의 것이어야 한다: 서류는 제 지원할 곳의 승인으로만 나가고, 대화 기록도 그 작업의 것만 쓴다.
        # (승인한 지원할 곳의 번호에 다른 지원할 곳의 서류나 대화를 끼워 보내는 길을 막는다. 2026-12-19 다시 검증)
        if mode == "source_chat":
            _own_key = "source:%s" % (body.get("source_id") or "")
            self._require_outbound_approval("source", body.get("source_id") or "", agent=agent_id, message=user_msg, request_body=body)
        elif mode == "target_intel":
            _appr_tid = body.get("target_id") or ""
            _own_key = "target:%s:intel" % _appr_tid
            self._require_outbound_approval("target", _appr_tid, agent=agent_id, message=user_msg, request_body=body)
        elif mode == "write":
            _appr_out = db.get_output(body.get("output_id") or "")
            if not _appr_out:
                raise ApiError(404, "not_found", "서류를 찾을 수 없어요.")
            _appr_tid = _appr_out.get("target_id") or ""
            if body.get("target_id") and body.get("target_id") != _appr_tid:
                raise ApiError(400, "bad_request", "이 서류는 그 지원할 곳의 것이 아니에요.")
            _own_key = "target:%s:%s" % (_appr_tid, _appr_out["id"])
            body["target_id"] = _appr_tid      # 지원할 곳 번호를 빼고 보낸 요청도 서류의 제 지원할 곳으로 돈다(흐름을 연 뒤에 실패하지 않게)
            self._require_outbound_approval("target", _appr_tid, agent=agent_id, message=user_msg, request_body=body)
        else:
            raise ApiError(400, "bad_mode", "알 수 없는 AI 모드: %s" % mode)
        if body.get("scope_key") and body.get("scope_key") != _own_key:
            raise ApiError(400, "bad_request", "이 대화는 그 작업의 것이 아니에요.")
        scope_key = _own_key                   # 열쇠를 빼고 보낸 요청도 그 작업의 대화에 남긴다(제안을 받고 버리는 주소가 이 열쇠로 찾는다)
        chat = db.get_chat(scope_key)
        # 자소서 문항 작성은 사용자가 인용 소스를 수시로 켜고 끄므로 이전 CLI 세션 메모리에 미선택 소스가 남지 않게 매 턴 깨끗한 컨텍스트로 호출한다
        is_cover_write = False
        if mode == "write" and body.get("output_id"):
            _out_chk = db.get_output(body.get("output_id") or "")
            is_cover_write = bool(_out_chk and _out_chk.get("kind") == "cover")
        # 매 요청에 보여 준 재료만 전달한다. 앞 CLI 세션의 보이지 않는 기억은 이어 쓰지 않는다.
        cli_sid = None
        history_tail = v3_outbound.request_history(chat)

        run_id = secrets.token_hex(8)
        run_company = ""
        run_doc_kind = "source"
        run_label = ""
        if mode == "source_chat":
            _s_meta = db.get_source(body.get("source_id") or "") or {}
            run_doc_kind = "source"
            run_label = (_s_meta.get("title") or "").strip() or "경험 카드"
        elif mode == "target_intel":
            _t_meta = db.get_target_detail(body.get("target_id") or "") or {}
            run_company = (_t_meta.get("company") or "").strip()
            run_doc_kind = "intel"
            run_label = "기업 분석"
        else:
            _t_meta = db.get_target_detail(body.get("target_id") or "") or {}
            _o_meta = db.get_output(body.get("output_id") or "") or {}
            run_company = (_t_meta.get("company") or "").strip()
            run_doc_kind = (_o_meta.get("kind") or "cover").strip()
            _raw_title = (_o_meta.get("title") or "").strip()
            if run_doc_kind == "resume":
                run_label = "맞춤 이력서"
            elif run_doc_kind == "portfolio":
                run_label = "포트폴리오"
            else:
                run_label = (_raw_title[:36] + ("…" if len(_raw_title) > 36 else "")) if _raw_title else "자소서 문항"

        bg_runs = self.server.bg_runs
        try:
            handle, sub_q = bg_runs.reserve(
                run_id,
                scope_key,
                mode=mode,
                agent_id=agent_id,
                target_id=str(body.get("target_id") or ""),
                source_id=str(body.get("source_id") or ""),
                output_id=str(body.get("output_id") or ""),
                doc_kind=run_doc_kind,
                company=run_company,
                label=run_label,
            )
        except v3_bg_runs.RunConflictError as ce:
            raise ApiError(409, "run_in_progress", str(ce), extra={"run": ce.existing})

        v3_ai.RUNS.register(run_id, scope_key)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        body_copy = dict(body)

        def emit(event: str, payload: dict):
            bg_runs.publish(run_id, event, payload)
            if event == "done":
                _ps = payload.get("patches") or []
                _inc = bool(payload.get("incomplete"))
                _has_prop = any(isinstance(p, dict) and bool(p.get("proposal_id")) for p in _ps)
                bg_runs.complete(
                    run_id,
                    status="error" if _inc else "done",
                    has_proposals=_has_prop,
                    error_message="AI가 답을 끝내지 못했어요." if _inc else "",
                )
            elif event == "error":
                _is_cancel = bool(payload.get("cancelled")) or v3_ai.RUNS.is_cancelled(run_id)
                bg_runs.complete(
                    run_id,
                    status="cancelled" if _is_cancel else "error",
                    has_proposals=False,
                    error_message="" if _is_cancel else str(payload.get("message") or ""),
                )

        def _run_worker():
            body = body_copy
            try:
                workdir = db.session_workdir(scope_key)
                attempt_sid = cli_sid
                done_text = None
                final_sid = attempt_sid

                stream_timeout = 240 if mode == "target_intel" else (210 if mode == "write" else 180)
                ai_opts = (settings.get("ai_options") or {}).get(agent_id) or {}
                stream_model = str(ai_opts.get("model") or "").strip()
                custom_effort = str(ai_opts.get("effort") or "").strip()
                if agent_id == "claude":
                    stream_effort = custom_effort or ("medium" if mode in ("target_intel", "write") else "low")
                else:
                    stream_effort = custom_effort or None

                def _cli_kwargs(t_sec, eff):
                    kw = {"timeout": t_sec, "effort": eff}
                    if stream_model:
                        kw["model"] = stream_model
                    return kw

                # 두 방식으로 써서 견주기: (가) 결정·계획 방식 1번 + (나) 지금 방식 1번을 각각 부르고 자리를 섞어 방식을 가린 채 제안한다
                if is_cover_write and bool(body.get("compare_mode")):
                    _tgt_c = db.get_target_detail(body.get("target_id") or "")
                    _out_c = db.get_output(body.get("output_id") or "")
                    if not _tgt_c or not _out_c:
                        emit("error", {"message": "서류나 기업 정보를 찾을 수 없어요.", "cancelled": False})
                        return
                    _oc_c = _out_c.get("content") or {}
                    if not v3_decisions.has_saved_plan(_oc_c.get("cover_plan")):
                        emit("error", {"message": "먼저 쓰기 전 계획을 받아 둔 문항에서 견주기를 쓸 수 있어요.", "cancelled": False})
                        return

                    _all_pts_c = v3_ai.extract_company_points(_tgt_c.get("intel") or {})
                    _pt_map_c = {p["id"]: p for p in _all_pts_c}
                    _raw_pids_c = body.get("selected_point_ids") if isinstance(body.get("selected_point_ids"), list) else (_oc_c.get("selected_point_ids") or [])
                    _sel_pts_c = [_pt_map_c[pid] for pid in dict.fromkeys(str(x) for x in _raw_pids_c) if pid in _pt_map_c]
                    _lim_c = int(_out_c.get("limit_chars") or 0)
                    _qtypes_c = v3_ai.detect_question_types(_out_c.get("title") or "")
                    _rlhf_ov_c = (v3_rlhf.build_personal_style_profile(db).get("overrides") or {})
                    _id_to_title_c = {s["id"]: s["title"] for s in db.list_sources()}

                    _body_dp, _body_base = v3_outbound.compare_request_bodies(body)

                    def _call_one_draft(req_body: dict, step_label: str, call_history: list):
                        emit("status", {"message": step_label})
                        p_txt = self._build_prompt("write", req_body, call_history, False)
                        out_txt = None
                        got_model = ""
                        for ev in v3_ai.stream_cli(agent_id, p_txt, workdir, run_id, None, **_cli_kwargs(stream_timeout, stream_effort)):
                            et = ev["type"]
                            if et == "model" and ev.get("model"):
                                got_model = str(ev["model"])
                            elif et == "done":
                                if ev.get("model"):
                                    got_model = str(ev["model"])
                                if ev.get("incomplete") or not (ev.get("text") or "").strip():
                                    return None, {"message": "AI가 답을 끝내지 못했어요.", "cancelled": False}, got_model
                                out_txt = ev["text"]
                            elif et == "error":
                                return None, ev, got_model
                        if not out_txt:
                            return None, {"message": "응답을 받지 못했어요.", "cancelled": False}, got_model
                        c_txt, c_patches = v3_ai.parse_v3_patches(out_txt)
                        dp = next((p for p in c_patches if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict) and p["data"].get("text")), None)
                        draft_text = dp["data"]["text"] if dp else c_txt
                        draft_text = v3_ai.sanitize_source_ids_in_text(draft_text, _id_to_title_c).strip()
                        if not draft_text:
                            return None, {"message": "초안 본문을 꺼내지 못했어요.", "cancelled": False}, got_model
                        # 견주기에서는 AI가 스스로 답한 것을 싣지 않는다: '쓴 뒤의 물음'은 계획 방식에만 주므로,
                        # 그 답이 한쪽에만 보이면 고르기 전에 어느 쪽이 어느 방식인지 드러난다. 두 글 모두 서버가 글에서 센 값만 보인다
                        self_chks = None
                        slot_obj = {
                            "text": draft_text,
                            "similarity": v3_rlhf.score_passing_similarity(
                                draft_text, qtypes=_qtypes_c, limit_chars=_lim_c, target=_tgt_c, selected_points=_sel_pts_c, rlhf_overrides=_rlhf_ov_c
                            ),
                        }
                        _d_chk = v3_decisions.evaluate_draft_checks(
                            draft_text, ai_self_checks=self_chks, target=_tgt_c, selected_points=_sel_pts_c
                        )
                        if _d_chk:
                            slot_obj["decision_checks"] = _d_chk
                        return slot_obj, None, got_model

                    dp_slot, err1, m1 = _call_one_draft(_body_dp, "첫 번째 초안을 쓰는 중이에요 (1/2)…", history_tail)
                    if err1 or not dp_slot:
                        emit("error", {"message": (err1 or {}).get("message") or "첫 번째 초안 생성 실패", "cancelled": bool((err1 or {}).get("cancelled"))})
                        return
                    base_slot, err2, m2 = _call_one_draft(_body_base, "두 번째 초안을 쓰는 중이에요 (2/2)…", [])
                    if err2 or not base_slot:
                        emit("error", {"message": (err2 or {}).get("message") or "두 번째 초안 생성 실패", "cancelled": bool((err2 or {}).get("cancelled"))})
                        return
                    cmp_model = m1 or m2
                    if cmp_model:
                        db.record_last_used_model(agent_id, cmp_model)

                    swap = v3_decisions._should_swap_compare_slots()
                    if swap:
                        slot_a = dict(base_slot, slot="a", label="첫 번째 글")
                        slot_b = dict(dp_slot, slot="b", label="두 번째 글")
                        method_map = {"a": "baseline", "b": "decision_plan"}
                    else:
                        slot_a = dict(dp_slot, slot="a", label="첫 번째 글")
                        slot_b = dict(base_slot, slot="b", label="두 번째 글")
                        method_map = {"a": "decision_plan", "b": "baseline"}

                    cmp_patch = {
                        "kind": "v3-cover-compare",
                        "data": {
                            "note": "같은 문항을 두 가지 방식으로 써서 자리를 섞었어요. 어느 쪽이 나은지 먼저 골라 주세요.",
                            "slots": {"a": slot_a, "b": slot_b},
                            "_method_map": method_map,
                        },
                    }
                    if v3_ai.RUNS.is_cancelled(run_id):
                        emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                        return
                    stored_patches = v3_proposals.prepare_patches_for_storage([cmp_patch], mode, body, db)
                    summary_txt = "같은 문항을 두 가지 방식으로 써서 나란히 준비했어요. 어느 방식인지는 가려 두었으니 읽고 더 나은 쪽을 골라 주세요."
                    saved_chat = db.append_chat(scope_key, agent_id, None, user_msg, summary_txt, stored_patches, model=cmp_model or None)
                    visible_patches = [
                        dict(p, data=v3_decisions.strip_compare_secrets(p["data"]))
                        if p.get("kind") == "v3-cover-compare"
                        else p
                        for p in stored_patches
                    ]
                    done_cmp_payload = {
                        "run_id": run_id,
                        "text": summary_txt,
                        "patches": visible_patches,
                        "chat": v3_decisions.strip_pending_compare_from_chat(saved_chat),
                    }
                    if cmp_model:
                        done_cmp_payload["model"] = cmp_model
                    emit("done", done_cmp_payload)
                    return
                import ai_reply_guard as v3_reply_guard
                done_incomplete = False
                done_rc = None
                used_model = ""
                for attempt in range(2):
                    prompt_text = self._build_prompt(mode, body, history_tail, bool(attempt_sid))
                    retry_fresh = False
                    emitted_any_delta = False
                    done_incomplete = False
                    done_rc = None
                    for ev in v3_ai.stream_cli(agent_id, prompt_text, workdir, run_id, attempt_sid, **_cli_kwargs(stream_timeout, stream_effort)):
                        et = ev["type"]
                        if et == "delta":
                            emitted_any_delta = True
                            emit("delta", {"text": ev["text"]})
                        elif et == "status":
                            emit("status", {"message": ev.get("message") or ""})
                        elif et == "session":
                            final_sid = ev["cli_session_id"]
                        elif et == "model" and ev.get("model"):
                            used_model = str(ev["model"])
                        elif et == "done":
                            done_text = ev["text"]
                            done_incomplete = bool(ev.get("incomplete"))
                            done_rc = ev.get("returncode")
                            final_sid = ev.get("cli_session_id") or final_sid
                            if ev.get("model"):
                                used_model = str(ev["model"])
                        elif et == "error":
                            can_retry_once = (
                                attempt == 0
                                and not ev.get("cancelled")
                                and (ev.get("resume_failed") or (not emitted_any_delta))
                            )
                            if can_retry_once:
                                attempt_sid = None
                                retry_fresh = True
                                emit("reset", {})
                                emit("status", {"message": "연결이 잠시 끊겨 새 세션으로 다시 요청하는 중이에요…"})
                                break
                            print("[ai-stream] error scope=%s msg=%s" % (scope_key, ev.get("message")), file=sys.stderr, flush=True)
                            err_payload = {"message": ev["message"], "cancelled": bool(ev.get("cancelled"))}
                            if not ev.get("cancelled"):
                                inc_patch = v3_reply_guard.make_incomplete_patch(
                                    user_msg, partial_text="", returncode=None, reason="error", detail=str(ev.get("message") or "")
                                )
                                saved_err_chat = db.append_chat(scope_key, agent_id, None, user_msg, "", [inc_patch])
                                err_payload["patches"] = [inc_patch]
                                err_payload["chat"] = v3_decisions.strip_pending_compare_from_chat(saved_err_chat)
                            emit("error", err_payload)
                            return
                    if not retry_fresh:
                        break

                if done_text is None or done_incomplete or not (done_text or "").strip():
                    inc_reason = "exit_nonzero" if done_incomplete else "empty"
                    inc_patch = v3_reply_guard.make_incomplete_patch(
                        user_msg,
                        partial_text=done_text or "",
                        returncode=done_rc,
                        reason=inc_reason,
                    )
                    saved_inc_chat = db.append_chat(scope_key, agent_id, None, user_msg, "", [inc_patch])
                    emit(
                        "done",
                        {
                            "run_id": run_id,
                            "text": "",
                            "patches": [inc_patch],
                            "chat": v3_decisions.strip_pending_compare_from_chat(saved_inc_chat),
                            "incomplete": True,
                        },
                    )
                    return

                clean_text, patches = v3_ai.parse_v3_patches(done_text)
                clean_text, patches = v3_reply_guard.inspect_broken_patches(
                    mode, done_text, clean_text, patches, user_msg, plan_mode=bool(body.get("plan_mode"))
                )
                id_to_title = {s["id"]: s["title"] for s in db.list_sources()}
                clean_text = v3_ai.sanitize_source_ids_in_text(clean_text, id_to_title)

                # 기업분석 대시보드 패치는 자동 저장하지 않고 내부 ID만 정화해 AI 초안 카드로 제안한다(저장 로직은 proposals.apply_target_intel)
                if mode == "target_intel" and body.get("target_id"):
                    for p in patches:
                        if p.get("kind") == "v3-target-intel" and isinstance(p.get("data"), dict):
                            p["data"] = v3_ai.sanitize_intel_obj(p["data"], id_to_title)
                            break
                elif mode == "write":
                    # 자소서 1차 초안에 객관적 결함(글자 수 이탈, 금지 기호, AI 지문, 기업분석 누락, 6축 80% 합격작 유사도 미달 등)이 있을 때만 최대 1회 보정
                    _cover_ctx = None
                    if is_cover_write and body.get("target_id") and body.get("output_id"):
                        _tgt = db.get_target_detail(body["target_id"])
                        _out = db.get_output(body["output_id"])
                        if _tgt and _out:
                            _raw_ids = body.get("cited_source_ids") if isinstance(body.get("cited_source_ids"), list) else ((_out.get("content") or {}).get("cited_source_ids") or [])
                            _linked = [s for s in (db.get_source(sid) for sid in dict.fromkeys(str(x) for x in _raw_ids if str(x).strip())) if s]
                            _all_pts = v3_ai.extract_company_points(_tgt.get("intel") or {})
                            _pt_map = {p["id"]: p for p in _all_pts}
                            _raw_pids = body.get("selected_point_ids") if isinstance(body.get("selected_point_ids"), list) else ((_out.get("content") or {}).get("selected_point_ids") or [])
                            _sel_pts = [_pt_map[pid] for pid in dict.fromkeys(str(x) for x in _raw_pids) if pid in _pt_map]
                            _excluded = v3_outbound.RequestMaterials(body.get("exclude_items")).excluded
                            _linked = [src for src in _linked if "source:" + src["id"] not in _excluded]
                            excluded_points = {"point:" + pt["id"] for pt in _sel_pts} & _excluded
                            _sel_pts = [pt for pt in _sel_pts if "point:" + pt["id"] not in excluded_points]
                            if "posting_text" in _excluded:
                                _tgt = dict(_tgt, posting_text="")
                            _tgt = v3_outbound.filter_cover_intel(_tgt, excluded_points)
                            _raw_ap = body.get("appeal_level") if "appeal_level" in body else ((_out.get("content") or {}).get("appeal_level"))
                            _ap_lv = v3_ai.normalize_appeal_level(_raw_ap)
                            _lim_v = int(_out.get("limit_chars") or 0)
                            _qtypes = v3_ai.detect_question_types(_out.get("title") or "")
                            _base_t = ((_out.get("content") or {}).get("text") or "").strip()
                            _is_rw = v3_ai._is_rewrite_request(_out, body.get("message") or "")
                            _thin_only = (not _linked) and bool(_base_t) and (_is_rw or (_lim_v > 0 and len(_base_t) < int(_lim_v * 0.7)))
                            _rlhf_ov = (v3_rlhf.build_personal_style_profile(db).get("overrides") or {})
                            _cover_ctx = (_tgt, _out, _linked, _sel_pts, _ap_lv, _lim_v, _qtypes, _thin_only, _rlhf_ov)

                        _cover_p = next((p for p in patches if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict)), None)
                        if v3_ai.RUNS.is_cancelled(run_id):
                            emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                            return
                        if _cover_ctx and _cover_p and _cover_p["data"].get("text"):
                            _tgt, _out, _linked, _sel_pts, _ap_lv, _lim_v, _qtypes, _thin_only, _rlhf_ov = _cover_ctx
                            _defects = v3_ai.check_cover_calibration(
                                _cover_p["data"],
                                _lim_v,
                                _ap_lv,
                                thin_polish_only=_thin_only,
                                rlhf_overrides=_rlhf_ov,
                                target=_tgt,
                                qtypes=_qtypes,
                                selected_points=_sel_pts,
                            )
                            # 번역체 연결 쉼표만 있는 경우에는 무거운 전체 내용 보정을 건너뛰고 아래 초경량 2단계 번역체 핀셋 수술로 직행한다
                            _heavy_defects = [d for d in _defects if not d.startswith("연결어미+쉼표")]
                            if _heavy_defects and not v3_ai.RUNS.is_cancelled(run_id):
                                emit("delta", {"text": "\n\n(기업 분석 반영과 문장 호흡 기준에 맞춰 다듬는 중…)"})
                                _old_sim = v3_rlhf.score_passing_similarity(
                                    _cover_p["data"]["text"], qtypes=_qtypes, limit_chars=_lim_v, target=_tgt, selected_points=_sel_pts, rlhf_overrides=_rlhf_ov
                                )
                                _cal_prompt = v3_ai.build_cover_calibration_prompt(
                                    _tgt, _out, _linked, _sel_pts, _ap_lv, _cover_p["data"], _heavy_defects
                                )
                                # 고른 글의 유형과 받은 계획이 있으면 뒤에서 다시 부르는 보정에도 같이 준다
                                # (보정이 계획의 주장과 장면을 바꾸거나, 쓴 뒤의 물음의 답이 빠진 글로 바뀌지 않게)
                                _oc_dp = _out.get("content") or {}
                                _dec_id_dp = str((body.get("decision_type_id") if "decision_type_id" in body else _oc_dp.get("decision_type_id")) or "").strip()
                                _plan_dp = body.get("cover_plan") if "cover_plan" in body else _oc_dp.get("cover_plan")
                                _dec_blk_dp = v3_decisions.format_decision_type_prompt(_dec_id_dp, qtype_hint=_qtypes[0] if _qtypes else "") if _dec_id_dp else ""
                                _plan_blk_dp = v3_decisions.format_plan_prompt(_plan_dp) if v3_decisions.has_saved_plan(_plan_dp) and "cover_plan" not in _excluded else ""
                                if (_dec_blk_dp or _plan_blk_dp) and not bool(body.get("ab_mode")):
                                    _cal_prompt += "\n\n" + "\n\n".join(x for x in (
                                        "아래 글의 유형과 계획은 그대로 지킨다. 고치면서 계획의 주장과 장면을 바꾸거나 계획에 없는 사실과 숫자를 보태지 않는다.",
                                        _dec_blk_dp,
                                        _plan_blk_dp,
                                        v3_decisions.format_checks_instruction(),
                                    ) if x)
                                _cal_text = None
                                _cal_eff = "medium" if agent_id == "claude" else None
                                for _ev in v3_ai.stream_cli(agent_id, _cal_prompt, workdir, run_id, None, **_cli_kwargs(150, _cal_eff)):
                                    if _ev["type"] == "done":
                                        if _ev.get("model") and not used_model:
                                            used_model = str(_ev["model"])
                                        if _ev.get("incomplete"):
                                            _cal_text = None
                                            break
                                        _cal_text = _ev["text"]
                                    elif _ev["type"] == "error":
                                        if _ev.get("cancelled") or v3_ai.RUNS.is_cancelled(run_id):
                                            emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                                            return
                                        break
                                if v3_ai.RUNS.is_cancelled(run_id):
                                    emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                                    return
                                if _cal_text:
                                    _, _cal_patches = v3_ai.parse_v3_patches(_cal_text)
                                    _new_p = next((p for p in _cal_patches if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict) and p["data"].get("text")), None)
                                    if _new_p:
                                        _new_defects = v3_ai.check_cover_calibration(
                                            _new_p["data"],
                                            _lim_v,
                                            _ap_lv,
                                            thin_polish_only=_thin_only,
                                            rlhf_overrides=_rlhf_ov,
                                            target=_tgt,
                                            qtypes=_qtypes,
                                            selected_points=_sel_pts,
                                        )
                                        _new_sim = v3_rlhf.score_passing_similarity(
                                            _new_p["data"]["text"], qtypes=_qtypes, limit_chars=_lim_v, target=_tgt, selected_points=_sel_pts, rlhf_overrides=_rlhf_ov
                                        )
                                        _new_heavy = [d for d in _new_defects if not d.startswith("연결어미+쉼표")]
                                        # 결함이 줄었거나 제한 초과를 해소했거나 합격작 유사도가 뚜렷이 상승한 경우 교체
                                        _old_over = _lim_v > 0 and len(_cover_p["data"]["text"].strip()) > _lim_v
                                        _new_over = _lim_v > 0 and len(_new_p["data"]["text"].strip()) > _lim_v
                                        if (
                                            (len(_new_heavy) < len(_heavy_defects))
                                            or (_old_over and not _new_over)
                                            or ((_new_sim["score"] >= _old_sim["score"] + 4) and not _new_over)
                                        ):
                                            _cover_p["data"] = _new_p["data"]

                            # 2단계 전용 패스: '~했는데, / ~인데, / ~했고, / ~하고,' 번역체 문장 및 25자 미만 토막 단문 핀셋 수술 + Python 검증 게이트
                            if v3_ai.RUNS.is_cancelled(run_id):
                                emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                                return
                            _trans_rep = v3_ai.detect_translationese_sentences(_cover_p["data"].get("text") or "")
                            if _trans_rep["needs_surgery"] and not v3_ai.RUNS.is_cancelled(run_id):
                                emit(
                                    "delta",
                                    {
                                        "text": "\n\n(번역체 구문 %d곳을 자연스러운 한국어 문장으로 다듬는 중…)"
                                        % max(1, len(_trans_rep["flagged"]))
                                    },
                                )
                                _dt_prompt = v3_ai.build_detranslation_prompt(
                                    _tgt, _out, _cover_p["data"], _trans_rep, limit_chars=_lim_v
                                )
                                _dt_text = None
                                _dt_eff = "low" if agent_id == "claude" else None
                                for _ev in v3_ai.stream_cli(agent_id, _dt_prompt, workdir, run_id, None, **_cli_kwargs(90, _dt_eff)):
                                    if _ev["type"] == "done":
                                        if _ev.get("model") and not used_model:
                                            used_model = str(_ev["model"])
                                        if _ev.get("incomplete"):
                                            _dt_text = None
                                            break
                                        _dt_text = _ev["text"]
                                    elif _ev["type"] == "error":
                                        if _ev.get("cancelled") or v3_ai.RUNS.is_cancelled(run_id):
                                            emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                                            return
                                        break
                                if v3_ai.RUNS.is_cancelled(run_id):
                                    emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                                    return
                                if _dt_text:
                                    _, _dt_patches = v3_ai.parse_v3_patches(_dt_text)
                                    _dt_p = next(
                                        (p for p in _dt_patches if p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict) and p["data"].get("text")),
                                        None,
                                    )
                                    if _dt_p:
                                        _ok_dt, _ = v3_ai.verify_detranslation_gate(
                                            _cover_p["data"]["text"],
                                            _dt_p["data"]["text"],
                                            limit_chars=_lim_v,
                                            qtypes=_qtypes,
                                            target=_tgt,
                                            selected_points=_sel_pts,
                                            rlhf_overrides=_rlhf_ov,
                                        )
                                        if _ok_dt:
                                            # 기존 메타(watchouts 등)는 유실하지 않고 본문 중심으로 안전 교체
                                            if _cover_p["data"].get("interview_watchouts") and not _dt_p["data"].get("interview_watchouts"):
                                                _dt_p["data"]["interview_watchouts"] = _cover_p["data"]["interview_watchouts"]
                                            if _cover_p["data"].get("self_checks") and not _dt_p["data"].get("self_checks"):
                                                _dt_p["data"]["self_checks"] = _cover_p["data"]["self_checks"]
                                            _cover_p["data"] = _dt_p["data"]
                    for p in patches:
                        if p.get("kind") == "v3-cover-plan" and isinstance(p.get("data"), dict):
                            _sel_srcs = _cover_ctx[2] if _cover_ctx else []
                            p["data"] = v3_decisions.validate_plan_scene(
                                p["data"], _sel_srcs, all_sources=db.list_sources()
                            )
                        elif p.get("kind") == "v3-cover-draft" and isinstance(p.get("data"), dict):
                            if p["data"].get("text"):
                                p["data"]["text"] = v3_ai.sanitize_source_ids_in_text(p["data"]["text"], id_to_title)
                                if _cover_ctx:
                                    _tgt, _out, _linked, _sel_pts, _ap_lv, _lim_v, _qtypes, _thin_only, _rlhf_ov = _cover_ctx
                                    p["data"]["similarity"] = v3_rlhf.score_passing_similarity(
                                        p["data"]["text"], qtypes=_qtypes, limit_chars=_lim_v, target=_tgt, selected_points=_sel_pts, rlhf_overrides=_rlhf_ov
                                    )
                                    _sid = str(body.get("style_type_id") if "style_type_id" in body else ((_out.get("content") or {}).get("style_type_id") or "")).strip()
                                    if _sid:
                                        _s_chk = v3_style_types.compare_draft_to_type(db, p["data"]["text"], _sid)
                                        if _s_chk:
                                            p["data"]["style_check"] = _s_chk
                                    _d_chk = v3_decisions.evaluate_draft_checks(
                                        p["data"]["text"],
                                        ai_self_checks=p["data"].get("self_checks"),
                                        target=_tgt,
                                        selected_points=_sel_pts,
                                    )
                                    if _d_chk:
                                        p["data"]["decision_checks"] = _d_chk
                            if p["data"].get("note"):
                                p["data"]["note"] = v3_ai.sanitize_source_ids_in_text(p["data"]["note"], id_to_title)
                        elif p.get("kind") == "v3-cover-ab" and isinstance(p.get("data"), dict):
                            if p["data"].get("note"):
                                p["data"]["note"] = v3_ai.sanitize_source_ids_in_text(p["data"]["note"], id_to_title)
                            for vk in ("variant_a", "variant_b"):
                                vobj = p["data"].get(vk)
                                if isinstance(vobj, dict) and vobj.get("text"):
                                    vobj["text"] = v3_ai.sanitize_source_ids_in_text(vobj["text"], id_to_title)
                                    if _cover_ctx:
                                        _tgt, _out, _linked, _sel_pts, _ap_lv, _lim_v, _qtypes, _thin_only, _rlhf_ov = _cover_ctx
                                        vobj["similarity"] = v3_rlhf.score_passing_similarity(
                                            vobj["text"], qtypes=_qtypes, limit_chars=_lim_v, target=_tgt, selected_points=_sel_pts, rlhf_overrides=_rlhf_ov
                                        )
                                        _sid = str(body.get("style_type_id") if "style_type_id" in body else ((_out.get("content") or {}).get("style_type_id") or "")).strip()
                                        if _sid:
                                            _s_chk = v3_style_types.compare_draft_to_type(db, vobj["text"], _sid)
                                            if _s_chk:
                                                vobj["style_check"] = _s_chk
                                        _d_chk = v3_decisions.evaluate_draft_checks(
                                            vobj["text"],
                                            ai_self_checks=vobj.get("self_checks"),
                                            target=_tgt,
                                            selected_points=_sel_pts,
                                        )
                                        if _d_chk:
                                            vobj["decision_checks"] = _d_chk

                if v3_ai.RUNS.is_cancelled(run_id):
                    emit("error", {"message": "응답을 중단했어요.", "cancelled": True})
                    return
                patches = v3_proposals.prepare_patches_for_storage(patches, mode, body, db)
                if used_model:
                    db.record_last_used_model(agent_id, used_model)
                saved_chat = db.append_chat(scope_key, agent_id, final_sid, user_msg, clean_text, patches, model=used_model or None)
                done_payload = {"run_id": run_id, "text": clean_text, "patches": patches, "chat": saved_chat}
                if used_model:
                    done_payload["model"] = used_model
                emit("done", done_payload)
            except Exception as e:
                v3_log.log_exception(getattr(self.server, "logger", None), "ai stream error", e, extra_roots=(ROOT, db.root))
                try:
                    emit("error", {"message": "스트리밍 오류: %s" % str(e)[:200], "cancelled": False})
                except Exception:
                    pass
            finally:
                v3_ai.RUNS.finish(run_id)
                bg_runs.ensure_closed(run_id)

        threading.Thread(target=_run_worker, name="ai-run-%s" % run_id[:6], daemon=True).start()

        try:
            self.wfile.write(_sse_chunk("meta", {"run_id": run_id, "agent": agent_id, "scope_key": scope_key}))
            self.wfile.flush()
            while True:
                item = sub_q.get()
                if item is None:
                    break
                ev_name, ev_payload = item
                self.wfile.write(_sse_chunk(ev_name, ev_payload))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            # 화면 이동 등으로 연결이 끊겨도 서버의 AI 실행은 취소하지 않고 뒤에서 끝까지 마친다.
            pass
        finally:
            handle.unsubscribe(sub_q)


class StudioAutoBackup:
    """커리어 스튜디오 v3 서버가 떠 있는 동안 한 시간마다 보고, 백업이 밀렸으면(backup.due) 스스로 백업한다.
    연습 자리(--root 를 준 때)에서는 하지 않고, 실패해도 서버가 죽지 않게 막는다."""

    CHECK_EVERY = 3600          # 초(글 쓰는 프로그램과 같음)
    FIRST_WAIT = 60             # 띄우고 이만큼 뒤에 처음 본다

    def __init__(self, root, practice: bool = False, env=None, data_lock=None):
        self.root = pathlib.Path(root).resolve()
        self.practice = bool(practice)
        self.env = env
        self.lock = threading.Lock()
        self.data_lock = data_lock if data_lock is not None else threading.RLock()
        self.running = False

    def run_if_due(self) -> bool:
        if self.practice:
            return False
        if not self.lock.acquire(blocking=False):
            return False
        self.running = True
        try:
            if not backup.due(self.env):
                return False
            # 수동 백업과 같은 순서로 백업 잠금 뒤 자료 잠금을 잡는다.
            with self.data_lock:
                backup.run(self.root, env=self.env)
            return True
        except Exception:
            return False
        finally:
            self.running = False
            self.lock.release()

    def loop(self, sleep=time.sleep) -> None:
        if self.practice:
            return
        sleep(self.FIRST_WAIT)
        while True:
            self.run_if_due()
            sleep(self.CHECK_EVERY)

    def start(self) -> None:
        if not self.practice:
            threading.Thread(target=self.loop, name="자동 백업", daemon=True).start()


class StudioV3Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port=PORT, root=None, verbose=False, practice=None):
        import osutil
        osutil.configure_utf8_stdio()
        try:
            self.db = v3_db.CareerDB(root)
        except (OSError, sqlite3.Error) as e:
            target = pathlib.Path(root).resolve() if root else v3_db.default_root()
            if v3_db.is_db_locked_error(e):
                raise StorageError(
                    "다른 프로그램이 자료 파일(career.db)을 잠그고 있어 열지 못했어요(%s). 잠시 뒤에 다시 시도해 주세요."
                    % target
                ) from e
            raise StorageError("%s (%s)" % (target, getattr(e, "strerror", None) or e)) from e
        self.approvals = v3_outbound.ApprovalStore()
        self.bg_runs = v3_bg_runs.BackgroundRunRegistry()
        self.web_dist = WEB_DIST
        self.verbose = verbose
        self.started = "%d-%d" % (os.getpid(), int(time.time() * 1000))
        self.logger = v3_log.make_server_logger(self.db.db_dir / "logs", logger_id=self.started)
        # 연습 자리에서는 스스로 백업하지 않는다. 연습 자리인지는 --root 를 줬는지가 아니라 자리로 가린다(is_practice):
        # 뒤로 띄우기(localweb.start_bg)는 실제 자리로 띄울 때에도 늘 --root 를 넘긴다
        practice = is_practice(self.db.root) if practice is None else bool(practice)
        self.backup = StudioAutoBackup(
            self.db.root,
            practice=practice,
            data_lock=self.db._lock,
        )
        from release import upgrade
        installed_for_update = upgrade.eligible(ROOT, upgrade.installation_base(ROOT))
        self.updates = upgrade.UpdateState(root=ROOT, practice=practice or (
            installed_for_update and is_practice(self.db.root)
        ))
        self.update_lock = threading.Lock()
        self.update_requests = 0
        self.update_tabs = set()
        self.update_pages = 0
        self.restart_allowed = False  # 설치본 launch.py만 켠다.
        self.restart_target = None
        self.restart_scheduled = False
        # 연습 서버는 실제 자료로 임시 색인을 만들지 않는다. 종료 뒤 캐시 쓰기도 막는다.
        if not practice:
            v3_rlhf.warm_corpus_cache_async(self.db)
        super().__init__(("127.0.0.1", port), StudioV3Handler)

    def begin_update_request(self):
        with self.update_lock:
            if self.restart_target:
                return False
            self.update_requests += 1
            return True

    def end_update_request(self):
        with self.update_lock:
            self.update_requests -= 1
            if self.restart_target and not self.restart_scheduled and self.update_requests == 0:
                self.restart_scheduled = True
                threading.Thread(target=self.shutdown, name="업데이트 재시작", daemon=True).start()

    def note_update_page(self):
        with self.update_lock:
            self.update_pages += 1

    def note_update_tab(self, tab):
        from release import upgrade
        if not isinstance(tab, str) or len(tab) != 32 or any(c not in "0123456789abcdef" for c in tab):
            raise upgrade.UpdateError("브라우저 창을 확인할 수 없어요.")
        with self.update_lock:
            # 닫혔거나 잠든 창도 서버가 그 안전을 확인할 수 없으므로 기억한다.
            if len(self.update_tabs) < 2:
                self.update_tabs.add(tab)

    def prepare_update_restart(self, tab):
        import style_pack
        from release import upgrade
        info = self.updates.status()
        def defer(reason):
            return dict(info, restart=False, reason=reason)
        if not self.restart_allowed or not self.updates.enabled:
            return defer("설치 실행기로 다시 열 때 적용할 수 있어요.")
        if info.get("busy") or not info.get("pending"):
            return defer("받은 새 판을 확인하지 못했어요.")
        with self.update_lock:
            if not isinstance(tab, str) or self.update_tabs != {tab} or self.update_pages != 1:
                return defer("다른 창이 있거나 창 상태를 확인할 수 없어요.")
            if self.update_requests != 1:
                return defer("다른 요청을 처리 중이에요.")
            if style_pack.status(self.db)["phase"] in style_pack.ACTIVE_PHASES:
                return defer("문체 예시를 준비하고 있어요.")
            if self.bg_runs.list_runs()["active"] or v3_ai.RUNS.active_count():
                return defer("AI 작업이 진행 중이에요.")
            if not self.backup.lock.acquire(blocking=False):
                return defer("자료 백업이 진행 중이에요.")
            try:
                meta = upgrade._pointer(self.updates.base)
                if not meta or meta["version"] != info["pending"] or meta["sha256"] != info.get("pending_digest"):
                    return defer("받은 새 판이 달라졌어요.")
                upgrade._checked_dir(self.updates.base, meta)
                self.restart_target = meta
                return dict(info, restart=True)
            except (OSError, ValueError, RuntimeError, upgrade.zipfile.BadZipFile):
                return defer("받은 새 판의 파일을 확인하지 못했어요.")
            finally:
                if not self.restart_target:
                    self.backup.lock.release()

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if exc is not None and v3_log.is_client_disconnect(exc):
            return
        v3_log.log_exception(
            getattr(self, "logger", None),
            "socket request error",
            exc,
            extra_roots=(ROOT, self.db.root),
        )

    def server_close(self):
        try:
            try:
                self.bg_runs.cancel_all(v3_ai.RUNS)
                v3_ai.RUNS.cancel_all()
            except Exception:
                pass
            super().server_close()
        finally:
            v3_log.close_server_logger(getattr(self, "logger", None))


def is_practice(root) -> bool:
    """연습 자리인가: 실제 자료를 두는 기본 자리(git 폴더면 ROOT, 설치본·묶음이면 금고)가 아닌 곳. 연습 자리에서는 스스로 백업하지 않는다."""
    try:
        real_root = v3_db.default_root().resolve()
    except vault.VaultError:
        real_root = ROOT.resolve()
    return pathlib.Path(root).resolve() != real_root


def pid_path(root) -> pathlib.Path:
    return pathlib.Path(root) / PID_FILE_NAME


def running(root):
    """띄워 둔 서버가 살아 있으면 (번호, 포트), 아니면 None."""
    return localweb.running(root, PID_FILE_NAME, MARKS)


def is_ours(port) -> bool:
    """그 포트에서 이 서버가 답하는가."""
    return localweb.is_ours(port, SERVER_NAME, "/api/studio/health")


def start_bg(root, port) -> int:
    return localweb.start_bg(root, port, __file__, PID_FILE_NAME, MARKS, SERVER_NAME, STOP_HINT, probe="/api/studio/health")


def stop_bg(root) -> int:
    return localweb.stop_bg(root, PID_FILE_NAME, MARKS, TITLE)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="커리어 스튜디오 v3 로컬 서버")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--root", default=None)
    ap.add_argument("--bg", action="store_true")
    ap.add_argument("--from-bg", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--app", action="store_true")
    ap.add_argument("--build-app", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    try:
        root = pathlib.Path(args.root).resolve() if args.root else default_data_root(create=not args.stop)
    except (vault.VaultError, OSError) as e:
        msg = getattr(e, "message", None) or str(e)
        print("내 자료 폴더를 준비하지 못했어요: %s" % msg)
        return 1

    if args.stop:
        return stop_bg(root)

    if args.build_app:
        subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
        return 0

    if args.app:
        if not MAC_APP_BUNDLE.is_dir():
            subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
        res = subprocess.run(["open", str(MAC_APP_BUNDLE)], capture_output=True, text=True)
        if res.returncode != 0:
            subprocess.run([sys.executable, str(MAC_APP_BUILD), "--force"], check=True)
            subprocess.run(["open", str(MAC_APP_BUNDLE)], check=True)
        return 0

    if args.bg:
        try:
            _check_storage_writable(root)
        except StorageError as e:
            print("자료 폴더에 쓸 수 없어요: %s. 쓰기 가능한 폴더를 --root 로 주거나 폴더 권한을 확인해 주세요." % e)
            return 1
        return start_bg(root, args.port)

    got = running(root)
    if got and got[0] != os.getpid():
        print("이미 떠 있어요: http://%s:%d/ (끄려면 %s)" % (HOST, got[1], STOP_HINT))
        return 1
    try:
        srv = StudioV3Server(port=args.port, root=str(root), verbose=args.verbose, practice=is_practice(root))
    except StorageError as e:
        print("자료 폴더에 쓸 수 없어요: %s. 쓰기 가능한 폴더를 --root 로 주거나 폴더 권한을 확인해 주세요." % e)
        return 1
    except OSError as e:
        print("띄우지 못했어요: 포트 %d 을 쓸 수 없어요(%s). 다른 포트는 --port 로 주세요." % (args.port, e.strerror or e))
        return 1
    srv.updates.start()
    srv.backup.start()          # 떠 있는 동안 한 시간마다 보고, 백업이 밀렸으면 스스로 백업한다(연습 자리에서는 하지 않는다)
    return localweb.serve_forever(srv, pid_file=pid_path(root))


if __name__ == "__main__":
    sys.exit(main())
