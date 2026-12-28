"""포트폴리오 제출본에서 사용할 수 있는 증빙 그림과 설명."""
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple


_ATTACHMENT = re.compile(r"/api/v3/files/([\w-]+)/([\w-][\w.-]*\.(png|jpe?g|gif|webp))", re.I)


class Attachment(NamedTuple):
    path: Path
    ext: str
    caption: str


def _ids(value):
    if not isinstance(value, (list, tuple)):
        return set()
    return {sid.strip() for sid in value if isinstance(sid, str) and sid.strip()}


def excluded_sources(content):
    return _ids(content.get("excluded_source_ids"))


def allowed_sources(db, target, output, excluded):
    """현재 지원서에서 포트폴리오와 공유하는 경험만 그림의 원본으로 쓴다."""
    linked = _ids(target.get("linked_source_ids"))
    tid, output_tid = target.get("id"), output.get("target_id")
    if not linked or (tid and output_tid and tid != output_tid):
        return set()
    resume_only = _ids(target.get("resume_only_source_ids"))
    read_scope = getattr(db, "read_resume_link_scope", None)
    if (tid or output_tid) and read_scope is not None:
        live, scoped = read_scope(tid or output_tid)
        linked.intersection_update(live)
        resume_only.update(scoped)
    return linked - resume_only - excluded


def resolve(db, slide, allowed):
    """슬라이드와 첨부 소유 경험의 범위를 확인한 뒤 해당 경험 폴더의 그림만 연다."""
    url = slide.get("image_url")
    match = _ATTACHMENT.fullmatch(url) if isinstance(url, str) else None
    if not match or ".." in match[2] or match[1] not in allowed:
        return None
    slide_source = slide.get("source_id") or ""
    if not isinstance(slide_source, str) or (slide_source.strip() and slide_source.strip() != match[1]):
        return None

    sid, name, ext = match.groups()
    source = db.get_source(sid)
    if not source or source.get("kind") == "credential":
        return None
    attachments = source.get("attachments")
    if not isinstance(attachments, list):
        return None
    attachments = [att for att in attachments if isinstance(att, dict)]
    if not any(att.get("is_image") and
               (att.get("url") == url or (not att.get("url") and att.get("stored") == name))
               for att in attachments):
        return None
    try:
        path = db.resolve_source_file(sid, name)
        files_dir = getattr(db, "files_dir", None)
        if files_dir is not None and path.resolve() != files_dir.resolve() / sid / name:
            return None
    except (OSError, ValueError, RuntimeError):
        return None

    caption = slide.get("image_caption")
    caption = caption if isinstance(caption, str) else ""
    # 구판이 설명 칸에 그대로 복사한 파일명은 출력하지 않는다. 저장본과 직접 쓴 문장은 유지한다.
    copied_names = {unicodedata.normalize("NFC", value.strip()) for att in attachments
                    for value in (att.get("name"), att.get("stored")) if isinstance(value, str)}
    if unicodedata.normalize("NFC", caption.strip()) in copied_names or caption.strip() == name:
        caption = ""
    return Attachment(path, ext.lower(), caption)
