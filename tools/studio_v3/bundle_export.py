#!/usr/bin/env python3
"""한 지원처에서 고른 제출용 파일과 편집본을 ZIP으로 내보낸다."""
import datetime
import io
import re
import zipfile
from typing import Callable, Optional, Tuple

import charcount
import placeholders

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


class ExportView:
    """요청 하나에만 적용되는 읽기 전용 보기. 원본 프로필과 경험, 직접 쓴 글은 바꾸지 않는다."""
    def __init__(self, db, *, omit_profile=False, omit_credentials=False):
        self._db = db
        self._omit_profile = omit_profile
        self._omit_credentials = omit_credentials

    def get_settings(self):
        if self._omit_profile:
            return {"profile": {"role": (self._db.get_settings().get("profile") or {}).get("role") or ""}}
        return self._db.get_settings()

    def list_sources(self, kind=""):
        if kind == "credential" and self._omit_credentials:
            return []
        items = self._db.list_sources(kind) if kind else self._db.list_sources()
        if self._omit_credentials:
            return [s for s in items if s.get("kind") != "credential"]
        return items

    def get_source(self, sid):
        source = self._db.get_source(sid)
        return None if self._omit_credentials and source and source.get("kind") == "credential" else source

    def read_resume_link_scope(self, tid):
        return self._db.read_resume_link_scope(tid)

    def resolve_source_file(self, sid, name):
        return self._db.resolve_source_file(sid, name)

    @property
    def files_dir(self):
        return self._db.files_dir

    def _view_output(self, out):
        if not self._omit_profile or not out or out.get("kind") != "portfolio":
            return out
        # 이전 판은 프로필 이름을 표지 부제에 복사했다. 자동 표지에서 이름만
        # 정확히 일치할 때만 뺀다. 이름이 들어간 문장은 직접 확인할 수 있게 둔다.
        name = str((self._db.get_settings().get("profile") or {}).get("name") or "").strip()
        content = out.get("content") or {}
        slides = content.get("slides")
        if not name or not isinstance(slides, list):
            return out
        def hide_author(slide):
            if (isinstance(slide, dict) and slide.get("id") == "s-cover"
                    and slide.get("kind") == "cover" and str(slide.get("subtitle") or "").strip() == name):
                return dict(slide, subtitle="")
            return slide
        return dict(out, content=dict(content, slides=[hide_author(s) for s in slides]))

    def get_target_detail(self, tid):
        target = self._db.get_target_detail(tid)
        if not self._omit_profile or not target:
            return target
        return dict(target, outputs=[self._view_output(o) for o in target.get("outputs") or []])

    def get_output(self, oid):
        return self._view_output(self._db.get_output(oid))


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
        key=lambda x: int(x.get("sort_order") or 0),      # 같은 값은 받은 차례(db.get_target_detail)
    )

    lines = [
    ]
    if placeholders.company(company):
        lines.append(f"지원 기업: {company}")
    if role:
        lines.append(f"지원 직무: {role}")
    lines.append(f"내보낸 날: {dt[:4]}-{dt[4:6]}-{dt[6:8]}")
    lines.append(f"문항 수: {len(ordered)}개")
    lines.append("=" * 60)
    lines.append("")

    for idx, cov in enumerate(ordered, 1):
        title = str(cov.get("title") or "").strip()
        if not title or title in placeholders.COVER_TITLES:
            title = f"문항 {idx}"
        content = cov.get("content") or {}
        text = str(content.get("text") or "").strip()
        limit_chars = cov.get("limit_chars")
        char_len = len(text)
        rule = str(cov.get("count_rule") or "공백 포함")
        limit_str = f" / 제한 {limit_chars}{charcount.unit(rule)}" if limit_chars else ""
        if charcount.is_bytes(rule):
            limit_str += f" · 지금 {charcount.count(text, rule)}바이트(어림)"
        lines.append(f"[{idx}] {title}")
        lines.append(f"(현재 {char_len}자 · 공백 포함{limit_str})")
        lines.append("-" * 60)
        lines.append(text)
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
    include: Optional[list] = None,
    editable: bool = False,
    cover_pdf: bool = False,
) -> Tuple[bytes, str, list]:
    """한 지원서에서 고른 제출용 서류와 선택한 편집본을 묶는다. 예전 호출도 그대로 받는다."""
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

    import records
    import record_flow
    import editable as office
    chosen = set(include) if include is not None else {"cover", "resume", "portfolio"}
    if not chosen or chosen - {"cover", "resume", "portfolio", *record_flow.LABELS}:
        raise ValueError("묶을 서류를 골라 주세요.")
    # 기존 단추는 세 가지를 담는다. 제출 준비에서 고를 때만 새 서류와 편집본을 포함한다.
    if include is not None and chosen - {o["kind"] for o in outputs}:
        raise ValueError("고른 서류가 없어졌어요. 다시 열어 확인해 주세요.")
    entries = []
    # 예전 요청에는 기존 문항별 정보와 TXT 한 부를 그대로 준다.
    if "cover" in chosen:
        cover_fname = make_doc_filename(company, "자소서", "txt", dt)
        cover_txt = office.render_cover_text(covers) if include is not None else build_cover_letters_txt(tgt, covers, dt)
        entries.append((cover_fname, cover_txt.encode("utf-8-sig")))
        if cover_pdf and include is not None:
            entries.append((make_doc_filename(company, "자소서", "pdf", dt),
                            to_pdf(office.render_cover_html(db, tgt, covers))))
        if editable:
            entries.append((make_doc_filename(company, "자소서", "docx", dt), office.render_cover_docx(db, tgt, covers)))

    # 2. 이력서(.pdf)
    if resume_out and "resume" in chosen:
        res_html = pdf_mod.render_resume_html(db, tgt, resume_out)
        res_pdf = to_pdf(res_html)
        res_fname = make_doc_filename(company, "이력서", "pdf", dt)
        entries.append((res_fname, res_pdf))
        if editable:
            entries.append((make_doc_filename(company, "이력서", "docx", dt), office.render_resume_docx(db, tgt, resume_out)))

    # 3. 포트폴리오(.pdf)
    if port_out and "portfolio" in chosen:
        port_html = pdf_mod.render_portfolio_html(db, tgt, port_out)
        port_pdf = to_pdf(port_html)
        port_fname = make_doc_filename(company, "포트폴리오", "pdf", dt)
        entries.append((port_fname, port_pdf))
        if editable:
            entries.append((make_doc_filename(company, "포트폴리오", "pptx", dt), office.render_portfolio_pptx(db, tgt, port_out)))

    for kind, label in record_flow.LABELS.items():
        if kind not in chosen:
            continue
        item = next(o for o in outputs if o["kind"] == kind)
        entries.append((make_doc_filename(company, label, "pdf", dt), to_pdf(records.render_record_html(db, tgt, item))))
        if editable:
            entries.append((make_doc_filename(company, label, "docx", dt), records.render_record_docx(db, tgt, item)))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, data in entries:
            zf.writestr(fname, data)

    zip_name = make_doc_filename(company, "지원서한벌", "zip", dt)
    return buf.getvalue(), zip_name, [fname for fname, _ in entries]
