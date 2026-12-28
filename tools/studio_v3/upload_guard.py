#!/usr/bin/env python3
"""업로드 파일 매직바이트 검증 및 poppler·Spotlight 비의존 PDF 글자 추출 도우미."""
import io
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import osutil  # noqa: E402
import pdf_text  # noqa: E402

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


_JUNK_CONTROL = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f]")
_JUNK_GLYPH = re.compile("[\ue000-\uf8ff\ufffd]")
_HANGUL = re.compile("[가-힣]")


def readable_text(text: str) -> str:
    """글꼴 번호를 글자로 잘못 옮긴 깨진 글이면 빈 값. 깨진 글을 '읽음'으로 치지 않는다."""
    text = (text or "").strip()
    n = len(text)
    if len(_JUNK_CONTROL.findall(text)) > n * 0.02 or len(_JUNK_GLYPH.findall(text)) > n * 0.2:
        return ""
    return text


def extract_pdf_text(raw: bytes) -> str:
    """PDF 바이트에서 로컬로 글자를 뽑는다.
    차례: ① pdftotext → ② 순수 파이썬(pdf_text) → ③ macOS PDFKit(Spotlight 미사용) → ④ pypdf/PyPDF2 → ⑤ mdls.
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
                # Git for Windows 에 딸린 pdftotext 는 기본 글자표가 Latin-1 이라 한글만 말없이 뺀다
                ["pdftotext", "-enc", "UTF-8", tpath, "-"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                **osutil.no_window_kwargs(),
            )
            if p.returncode == 0 and (p.stdout or "").strip():
                text = readable_text(p.stdout)
        except (OSError, subprocess.SubprocessError):
            pass

        # 2) 순수 파이썬. PDFKit 보다 글자 차례 · 띄어쓰기가 pdftotext 에 가깝다(한글 문서로 잰 값)
        #    한글이 하나도 없으면 빠뜨린 것일 수 있어 견줘 보고, 여기에 한글이 있으면 이것을 쓴다
        if not _HANGUL.search(text):
            try:
                own = readable_text(pdf_text.extract(raw))
            except Exception:
                own = ""
            if not text or _HANGUL.search(own):
                text = own

        # 3) macOS 네이티브 PDFKit (poppler·Spotlight 색인 없이 한글 PDF도 직접 추출)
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
                    text = readable_text(p.stdout)
            except (OSError, subprocess.SubprocessError):
                pass

        # 4) pypdf / PyPDF2 (선택 설치 시)
        if not text:
            for mod_name in ("pypdf", "PyPDF2"):
                try:
                    mod = __import__(mod_name, fromlist=["PdfReader"])
                    rd = mod.PdfReader(io.BytesIO(raw))
                    got = readable_text("\n\n".join((pg.extract_text() or "") for pg in rd.pages))
                    if got:
                        text = got
                        break
                except Exception:
                    continue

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
                    text = readable_text(out)
            except (OSError, subprocess.SubprocessError):
                pass
    finally:
        try:
            os.unlink(tpath)
        except OSError:
            pass
    return text
