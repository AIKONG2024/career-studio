#!/usr/bin/env python3
"""업로드 파일 매직바이트 검증 및 poppler·Spotlight 비의존 PDF 글자 추출 도우미."""
import io
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import osutil  # noqa: E402

SAFE_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
ALLOWED_TEXT_EXTS = frozenset({".txt", ".md", ".markdown", ".csv", ".json", ".tsv", ".log", ".yaml", ".yml"})

_BINARY_PREFIXES = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"%PDF-",
    b"\x7fELF",
    b"MZ",
    b"\x1f\x8b",
    b"BZh",
    b"Rar!",
    b"7z\xbc\xaf",
    b"\xca\xfe\xba\xbe",
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
)

_PDFKIT_JXA = """ObjC.import("Foundation");
ObjC.import("PDFKit");
function run(argv) {
  if (!argv || !argv.length) return "";
  var url = $.NSURL.fileURLWithPath(argv[0]);
  var doc = $.PDFDocument.alloc.initWithURL(url);
  if (!doc || doc.isNil()) return "";
  var s = doc.string;
  return s ? ObjC.unwrap(s) : "";
}
"""


def detect_image_mime(raw: bytes) -> str:
    """실제 파일 머리(매직바이트)를 보고 안전한 래스터 이미지 MIME 형식을 돌려준다."""
    if not raw or len(raw) < 6:
        return ""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return ""


def is_valid_image(ext: str, raw: bytes) -> bool:
    return (ext or "").lower() in SAFE_IMAGE_EXTS and bool(detect_image_mime(raw))


def is_pdf_bytes(raw: bytes) -> bool:
    if not raw:
        return False
    return b"%PDF-" in raw[:1024]


def is_encrypted_pdf(raw: bytes) -> bool:
    return is_pdf_bytes(raw) and bool(re.search(rb"/Encrypt\b", raw))


def is_zip_bytes(raw: bytes) -> bool:
    return bool(raw) and raw[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def looks_binary_data(raw: bytes) -> bool:
    """글자 파일이 아닌 바이너리(실행 파일·이미지·압축·널 바이트 다수)인지 판별한다."""
    if not raw:
        return False
    sample = raw[:8192]
    if any(sample.startswith(pfx) for pfx in _BINARY_PREFIXES):
        return True
    if len(sample) >= 12 and sample[:4] == b"RIFF" and sample[8:12] in (b"WEBP", b"WAVE", b"AVI "):
        return True
    # UTF-16 BOM 이 없는데 널 바이트가 있으면 바이너리
    has_utf16_bom = sample.startswith((b"\xff\xfe", b"\xfe\xff"))
    if not has_utf16_bom and b"\x00" in sample:
        return True
    if not has_utf16_bom:
        ctrl = sum(1 for b in sample if b < 32 and b not in (9, 10, 12, 13, 27))
        if len(sample) >= 16 and (ctrl / len(sample)) > 0.10:
            return True
    return False


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    """PDF 괄호 리터럴 문자열의 이스케이프를 푼다."""
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        ch = raw_bytes[i]
        if ch == 92 and i + 1 < n:  # backslash
            nxt = raw_bytes[i + 1]
            esc_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, 40: 40, 41: 41, 92: 92}
            if nxt in esc_map:
                out.append(esc_map[nxt])
                i += 2
                continue
            if nxt in (10, 13):
                i += 2
                if nxt == 13 and i < n and raw_bytes[i] == 10:
                    i += 1
                continue
            if 48 <= nxt <= 55:  # octal
                oct_digits = bytes([nxt])
                j = i + 2
                while j < min(n, i + 4) and 48 <= raw_bytes[j] <= 55:
                    oct_digits += bytes([raw_bytes[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    data = bytes(out)
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def _extract_pdf_text_stdlib(raw: bytes) -> str:
    """외부 도구가 전혀 없을 때(윈도우 등) 쓰는 순수 파이썬 PDF 텍스트 스트림 추출기."""
    streams = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        chunk = m.group(1)
        if not chunk:
            continue
        # FlateDecode 압축이면 해제 시도, 아니면 원문 스트림 사용
        decompressed = None
        try:
            decompressed = zlib.decompress(chunk)
        except zlib.error:
            try:
                decompressed = zlib.decompress(chunk, -15)
            except zlib.error:
                decompressed = None
        streams.append(decompressed if decompressed is not None else chunk)

    parts = []
    for st in streams:
        if b"BT" not in st or b"ET" not in st:
            continue
        for bt in re.finditer(rb"BT(.*?)ET", st, re.S):
            blk = bt.group(1)
            # (text) Tj 또는 [(text) -20 (text2)] TJ
            for tok in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ|<([0-9A-Fa-f\s]+)>\s*Tj", blk, re.S):
                full = tok.group(0)
                if full.endswith(b"TJ"):
                    inner = tok.group(1) or b""
                    seg = []
                    for sm in re.finditer(rb"\((?:\\.|[^\\()])*\)|<([0-9A-Fa-f\s]+)>", inner):
                        sraw = sm.group(0)
                        if sraw.startswith(b"("):
                            seg.append(_decode_pdf_literal(sraw[1:-1]))
                        else:
                            hx = re.sub(rb"\s+", b"", sm.group(1) or b"")
                            if len(hx) % 2:
                                hx += b"0"
                            try:
                                bts = bytes.fromhex(hx.decode("ascii"))
                                seg.append(bts[2:].decode("utf-16-be", errors="replace") if bts.startswith(b"\xfe\xff") else bts.decode("latin-1", errors="replace"))
                            except ValueError:
                                pass
                    joined = "".join(seg).strip()
                    if joined:
                        parts.append(joined)
                elif full.startswith(b"("):
                    lit = full[: full.rfind(b")")][1:]
                    dec = _decode_pdf_literal(lit).strip()
                    if dec:
                        parts.append(dec)
                else:
                    hx = re.sub(rb"\s+", b"", tok.group(2) or b"")
                    if len(hx) % 2:
                        hx += b"0"
                    try:
                        bts = bytes.fromhex(hx.decode("ascii"))
                        dec = (bts[2:].decode("utf-16-be", errors="replace") if bts.startswith(b"\xfe\xff") else bts.decode("latin-1", errors="replace")).strip()
                        if dec:
                            parts.append(dec)
                    except ValueError:
                        pass
    return "\n".join(parts).strip()


def extract_pdf_text(raw: bytes) -> str:
    """PDF 바이트에서 로컬로 글자를 뽑는다.
    차례: ① pdftotext → ② macOS PDFKit(Spotlight 미사용) → ③ pypdf/PyPDF2 → ④ 순수 파이썬 스트림 파서 → ⑤ mdls.
    """
    if not raw or not is_pdf_bytes(raw):
        return ""
    text = ""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        tf.write(raw)
        tpath = tf.name
    try:
        # 1) pdftotext (있으면 가장 정확)
        try:
            p = subprocess.run(
                ["pdftotext", tpath, "-"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                **osutil.no_window_kwargs(),
            )
            if p.returncode == 0 and (p.stdout or "").strip():
                text = p.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass

        # 2) macOS 네이티브 PDFKit (poppler·Spotlight 색인 없이 한글 PDF도 직접 추출)
        if not text and osutil.IS_MAC and not osutil.IS_WIN:
            try:
                p = subprocess.run(
                    ["osascript", "-l", "JavaScript", "-", tpath],
                    input=_PDFKIT_JXA,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
                if p.returncode == 0 and (p.stdout or "").strip():
                    text = p.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass

        # 3) pypdf / PyPDF2 (선택 설치 시)
        if not text:
            for mod_name in ("pypdf", "PyPDF2"):
                try:
                    mod = __import__(mod_name, fromlist=["PdfReader"])
                    rd = mod.PdfReader(io.BytesIO(raw))
                    got = "\n\n".join((pg.extract_text() or "") for pg in rd.pages).strip()
                    if got:
                        text = got
                        break
                except Exception:
                    continue

        # 4) 순수 파이썬 폴백 (윈도우·외부 도구 전무 환경)
        if not text:
            try:
                text = _extract_pdf_text_stdlib(raw)
            except Exception:
                text = ""

        # 5) 최후 수단: macOS mdls
        if not text and osutil.IS_MAC and not osutil.IS_WIN:
            try:
                p = subprocess.run(
                    ["mdls", "-raw", "-name", "kMDItemTextContent", tpath],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                )
                out = (p.stdout or "").strip()
                if p.returncode == 0 and out and out != "(null)":
                    text = out
            except (OSError, subprocess.SubprocessError):
                pass
    finally:
        try:
            os.unlink(tpath)
        except OSError:
            pass
    return text
