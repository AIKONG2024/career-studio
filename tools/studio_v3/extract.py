"""올린 파일과 경험 첨부에서 글자를 뽑는다(이 컴퓨터 안에서만)."""
import pathlib

import db as v3_db
import upload_guard as v3_upload
from http_base import ApiError

MAX_ZIP_ENTRIES = 500
MAX_ZIP_ENTRY_BYTES = 5 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 20 * 1024 * 1024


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


def _extract_uploaded_text(filename: str, raw: bytes) -> dict:
    """PDF/PPTX/DOCX/TXT/MD 파일에서 텍스트를 추출한다(외부 전송 없이 로컬 처리)."""
    import io
    import re as _re
    import xml.etree.ElementTree as _ET
    import zipfile as _zf

    name = pathlib.Path(filename or "file.txt").name
    ext = pathlib.Path(name).suffix.lower()
    text = ""
    # 까닭과 할 일을 한 줄로: 첫 화면의 첫 단추가 올리기라 여기서 막히면 처음부터 막힌다
    ole = raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # 옛 오피스·한글, 암호 걸린 DOCX·PPTX
    if not raw:
        raise ApiError(400, "empty_extract", "내용이 없는 빈 파일이에요. 원본을 열어 확인한 뒤 다시 올려 주세요.")
    if ext in (".hwp", ".hwpx"):
        raise ApiError(400, "binary_file", "한글 파일은 읽지 못해요. 한글에서 PDF로 저장해 올려 주세요.")
    if ext in (".doc", ".ppt"):
        raise ApiError(400, "binary_file", "옛 오피스 형식은 읽지 못해요. DOCX, PPTX, PDF 가운데 하나로 저장해 올려 주세요.")
    if ole and ext in (".docx", ".pptx"):
        raise ApiError(400, "binary_file", "암호가 걸렸거나 옛 형식인 파일이에요. 암호를 풀고 다시 저장해 올려 주세요.")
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
                "그림으로만 된 PDF라 글자를 읽지 못했어요. 원본 문서를 PDF로 저장해 올리거나 내용을 붙여 넣어 주세요.",
            )
    else:
        if ext and ext not in v3_upload.ALLOWED_TEXT_EXTS and v3_upload.looks_binary_data(raw):
            raise ApiError(
                400,
                "binary_file",
                "글자를 읽을 수 없는 파일이에요. PDF, DOCX, PPTX, TXT, MD 파일을 올려 주세요.",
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
