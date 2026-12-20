#!/usr/bin/env python3
"""지원할 곳 하나의 자소서 문항 · 이력서 PDF · 포트폴리오 PDF 를 한 벌(ZIP)로 묶어 내보낸다."""
import datetime
import io
import re
import zipfile
from typing import Callable, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\r\n\t]+')
_MULTI_SPACE_RE = re.compile(r"\s+")


def today_stamp(now: Optional[datetime.datetime] = None) -> str:
    """겹치지 않는 날짜 표기(YYYYMMDD, 한국 시간 기준)를 돌려준다."""
    if now is None:
        if ZoneInfo is not None:
            try:
                now = datetime.datetime.now(ZoneInfo("Asia/Seoul"))
            except Exception:
                now = datetime.datetime.now()
        else:
            now = datetime.datetime.now()
    return now.strftime("%Y%m%d")


def safe_filename_part(raw: str, fallback: str = "지원서") -> str:
    """운영체제 파일 이름에 쓸 수 없는 기호를 안전한 문자로 정리한다."""
    txt = _UNSAFE_FILENAME_RE.sub("_", str(raw or "").strip())
    txt = _MULTI_SPACE_RE.sub(" ", txt).strip(" ._")
    if not txt:
        return fallback
    return txt[:60].strip(" ._") or fallback


def make_doc_filename(company: str, doc_label: str, ext: str, stamp: Optional[str] = None) -> str:
    """회사 · 서류 · 날짜 형식으로 겹치지 않는 파일 이름을 만든다."""
    c = safe_filename_part(company, "지원기업")
    d = safe_filename_part(doc_label, "서류")
    dt = stamp or today_stamp()
    ext_clean = str(ext or "").lstrip(".")
    return f"{c}_{d}_{dt}.{ext_clean}"


def build_cover_letters_txt(target: dict, covers: list, stamp: Optional[str] = None) -> str:
    """지원할 곳의 모든 자소서 문항(제목과 글)을 차례로 담은 텍스트 파일 내용을 만든다."""
    dt = stamp or today_stamp()
    company = str(target.get("company") or "지원 기업").strip()
    role = str(target.get("role") or "").strip()
    ordered = sorted(
        [c for c in (covers or []) if isinstance(c, dict)],
        key=lambda x: (int(x.get("sort_order") or 0), str(x.get("id") or "")),
    )

    lines = [
        f"지원 기업: {company}",
    ]
    if role:
        lines.append(f"지원 직무: {role}")
    lines.append(f"내보낸 날: {dt[:4]}-{dt[4:6]}-{dt[6:8]}")
    lines.append(f"문항 수: {len(ordered)}개")
    lines.append("=" * 60)
    lines.append("")

    if not ordered:
        lines.append("아직 작성한 자소서 문항이 없어요.")
        return "\n".join(lines).rstrip() + "\n"

    for idx, cov in enumerate(ordered, 1):
        title = str(cov.get("title") or "").strip() or f"문항 {idx}"
        content = cov.get("content") or {}
        text = str(content.get("text") or "").strip()
        limit_chars = cov.get("limit_chars")
        char_len = len(text)
        limit_str = f" / 제한 {limit_chars}자" if limit_chars else ""
        lines.append(f"[{idx}] {title}")
        lines.append(f"(현재 {char_len}자 · 공백 포함{limit_str})")
        lines.append("-" * 60)
        lines.append(text if text else "(아직 작성한 내용이 없어요)")
        lines.append("")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_application_bundle_zip(
    db,
    target_id: str,
    pdf_mod,
    *,
    stamp: Optional[str] = None,
    html_to_pdf_fn: Optional[Callable[[str], bytes]] = None,
) -> Tuple[bytes, str, list]:
    """지원할 곳 하나의 자소서(.txt) · 이력서(.pdf) · 포트폴리오(.pdf)를 ZIP 바이트로 묶는다."""
    tgt = db.get_target_detail(target_id)
    if not tgt:
        raise KeyError("지원 기업을 찾을 수 없어요.")

    dt = stamp or today_stamp()
    company = str(tgt.get("company") or "지원기업")
    outputs = tgt.get("outputs") or []
    covers = [o for o in outputs if o.get("kind") == "cover"]
    resume_out = next((o for o in outputs if o.get("kind") == "resume"), None)
    port_out = next((o for o in outputs if o.get("kind") == "portfolio"), None)

    to_pdf = html_to_pdf_fn or pdf_mod.html_to_pdf_bytes

    entries = []
    # 1. 자소서 문항 전체(.txt)
    cover_fname = make_doc_filename(company, "자소서", "txt", dt)
    cover_txt = build_cover_letters_txt(tgt, covers, dt)
    entries.append((cover_fname, cover_txt.encode("utf-8-sig")))

    # 2. 이력서(.pdf)
    if resume_out:
        res_html = pdf_mod.render_resume_html(db, tgt, resume_out)
        res_pdf = to_pdf(res_html)
        res_fname = make_doc_filename(company, "이력서", "pdf", dt)
        entries.append((res_fname, res_pdf))

    # 3. 포트폴리오(.pdf)
    if port_out:
        port_html = pdf_mod.render_portfolio_html(db, tgt, port_out)
        port_pdf = to_pdf(port_html)
        port_fname = make_doc_filename(company, "포트폴리오", "pdf", dt)
        entries.append((port_fname, port_pdf))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, data in entries:
            zf.writestr(fname, data)

    zip_name = make_doc_filename(company, "지원서한벌", "zip", dt)
    return buf.getvalue(), zip_name, [fname for fname, _ in entries]
