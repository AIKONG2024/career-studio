"""이력서 조립과 출력에서 공유하는 경험 순서와 표시 문구."""
import re
import unicodedata
from typing import NamedTuple

if __package__:
    from . import placeholders, records
else:
    import placeholders
    import records


_LEGACY_PREFIX = "핵심 경험: "
_NOTE = (r"(?:확인\s*필요|내부\s*메모|이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|"
         r"(?:비공개|미공개)(?:\s*(?:메모|수치))?\s*[:：])")
_INLINE_NOTE = re.compile(r"[ \t]*(?:\(" + _NOTE + r"[^)\r\n]*\)|\[" + _NOTE + r"[^\]\r\n]*\])\.?")
_NOTE_LINE = re.compile(r"^\s*[-*•]?\s*" + _NOTE)
_PLACEHOLDER = re.compile(
    r"\[(?:수치|숫자|내용|입력|작성\s*예정|추가\s*예정)\]|\{\{[^{}]+\}\}|"
    r"^\s*[-*•]?\s*(?:TODO|TBD|XXX)(?:\s*[:：]|\s*$)", re.I
)
_HINTS = {*placeholders.HINT_LINES, *placeholders.SOURCE_TITLES, *placeholders.NEW_SLIDE, _LEGACY_PREFIX.strip()}
_SENTENCE_BREAK = re.compile(r"((?<=[.!?。！？])[^\S\r\n]+|\s*[\r\n]+\s*)")
_OLD_LABEL = re.compile(r"^(?:배경|실행|결과|성과):\s*")
_LEGACY_PRIVATE = re.compile(r"[\[(]\s*(?:비공개|미공개|내부용)(?:\s*(?:메모|수치))?\s*(?:[:：][^\]\)]*)?[\])]")


class Experience(NamedTuple):
    title: str
    org: str
    period: str
    tags: list
    bullets: list


class Layout(NamedTuple):
    headline: str
    summary: str
    skills: list
    experiences: list
    excluded: set
    auto_skills: list


def source_ids(values):
    return [v for v in values if isinstance(v, str) and v] if isinstance(values, list) else []


def unlinked_bullets(content):
    saved = content.get("unlinked_bullets_by_source")
    return dict(saved) if isinstance(saved, dict) else {}


def save_unlinked_bullets(content, saved):
    if saved:
        content["unlinked_bullets_by_source"] = saved
    else:
        content.pop("unlinked_bullets_by_source", None)


def disconnected_sources(content, target_id, linked):
    snapshot = content.get("source_link_snapshot")
    if isinstance(snapshot, dict) and snapshot.get("target_id") == target_id:
        return set(source_ids(snapshot.get("ids"))) - set(linked)
    return set()


def retain_unlinked_rows(content, removed, *, missing=False):
    if not removed:
        return
    retained = unlinked_bullets(content)
    raw = content.get("bullets_by_source")
    bullets = dict(raw) if isinstance(raw, dict) else {}
    for sid in sorted(removed):
        if sid in bullets:
            retained[sid] = bullets.pop(sid)
        elif missing:
            retained.setdefault(sid, None)
    if isinstance(raw, dict):
        content["bullets_by_source"] = bullets
    order = content.get("source_order")
    if isinstance(order, list):
        content["source_order"] = [sid for sid in order if not isinstance(sid, str) or sid not in removed]
    lead = content.get("lead_source_id")
    if isinstance(lead, str) and lead in removed:
        content.pop("lead_source_id", None)
    save_unlinked_bullets(content, retained)


def linked_for_resume(db, target, content):
    """지원처에서 연결한 경험은 공유하고, 이력서에서 추가한 경험은 그 원고에 넣었을 때만 쓴다."""
    linked = source_ids(target.get("linked_source_ids"))
    tid = target.get("id")
    read_scope = getattr(db, "read_resume_link_scope", None)
    if not linked or not tid or read_scope is None:
        return linked
    live, scoped = read_scope(tid)
    live = set(live)
    return filter_linked([sid for sid in linked if sid in live], scoped, content)


def filter_linked(linked, scoped, content):
    unlinked = unlinked_bullets(content)
    linked = [sid for sid in linked if sid not in unlinked] if unlinked else linked
    if not scoped:
        return linked
    bullets = content.get("bullets_by_source")
    chosen = set(source_ids(content.get("source_order")))
    if isinstance(bullets, dict):
        chosen.update(sid for sid, lines in bullets.items() if isinstance(lines, list))
    return [sid for sid in linked if sid not in scoped or sid in chosen]


def clean_text(value):
    """출력용 안내문과 메모만 걷는다. 저장된 원문은 바꾸지 않는다."""
    text = records._text(value)
    lines = []
    for line in text.splitlines():
        line = _INLINE_NOTE.sub("", line)
        if _NOTE_LINE.match(line) or _PLACEHOLDER.search(line) or line.strip() in _HINTS:
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _sentence_key(sentence):
    sentence = _OLD_LABEL.sub("", sentence.strip())
    return unicodedata.normalize("NFC", " ".join(sentence.split())).rstrip(".!?。！？")


def _unique_sentences(text, seen):
    parts = _SENTENCE_BREAK.split(text)
    kept = []
    for i in range(0, len(parts), 2):
        sentence = parts[i]
        key = _sentence_key(sentence)
        if not key or key in seen:
            continue
        seen.add(key)
        if kept:
            kept.append(parts[i - 1])
        kept.append(sentence)
    return "".join(kept)


def seed_bullets(source, level):
    """새로 조립할 때만 사용자가 적어 둔 카드 문장을 옮긴다."""
    clean = records.safe_field(source.get("numbers") or [])
    blocks = source.get("blocks") or {}

    def block(key):
        return clean(clean_text(blocks.get(key)), sentences=True)

    change = block("result_qual") or block("result_metric")
    if level == "entry":
        lines = (block("action"), change, block("insight"))
    elif level == "experienced":
        lines = (block("role"), block("decision"), block("action"), change)
    else:
        lines = (block("context"), block("action"), change or block("summary"))
    bullets = [line for line in lines if line]
    if bullets:
        return bullets
    summary = block("summary")
    return [summary] if summary else []


def source_tags(source, *, recorded_only=True):
    checked = records.safe_field(source.get("numbers") or [], recorded_only=recorded_only)
    clean = clean_text if recorded_only else _legacy_text
    return [v for tag in (source.get("tags") or []) if (v := checked(clean(tag)))]


def legacy_titles(db, content, known=()):
    """정확히 예전 자동 열거에 맞는 줄만 식별한다."""
    snapshot = content.get("source_link_snapshot")
    if "source_link_snapshot" in content and not (isinstance(snapshot, dict) and snapshot.get("legacy_summary")):
        return []
    summary = content.get("summary")
    if not isinstance(summary, str) or not summary.startswith(_LEGACY_PREFIX) or "\n" in summary or "\r" in summary:
        return []
    text = summary[len(_LEGACY_PREFIX):]
    titles = {*known, *placeholders.SOURCE_TITLES}
    lookup = getattr(db, "_known_resume_titles", None)
    if lookup is not None:
        titles.update(lookup(text))
    result = _match_title_list(text, titles)
    list_trash = getattr(db, "list_trash", None)
    if result or list_trash is None:
        return result
    # 삭제 후에도 예전 자동 요약은 저장돼 있을 수 있다. 제목 일치 판정에만 휴지통 이름을 쓴다.
    titles.update(item.get("title") for item in list_trash() if item.get("kind") == "source")
    return _match_title_list(text, titles)


def _match_title_list(text, titles):
    # 제목 자체에 구분점이 있는 옛 경험도 전체 제목으로 비교한다.
    separator = " · "
    parts_by_title = [(t, t.split(separator)) for t in sorted(t for t in titles if isinstance(t, str) and t)]
    parts_by_title.sort(key=lambda item: -len(item[1]))
    parts = text.split(separator)
    next_title = {len(parts): ("", len(parts))}
    for i in range(len(parts) - 1, -1, -1):
        for title, words in parts_by_title:
            end = i + len(words)
            if end in next_title and parts[i:end] == words:
                next_title[i] = (title, end)
                break
    result = []
    if 0 in next_title:
        i = 0
        while i < len(parts):
            title, i = next_title[i]
            result.append(title)
    return result


def legacy_bullets(source):
    """구판 편집 칸의 실행·결과를 공개 가능한 문장만 골라 표시한다."""
    blocks = source.get("blocks") or {}
    lines = (blocks.get("action"), blocks.get("result_metric") or blocks.get("result_qual"))
    checked = records.safe_field(source.get("numbers") or [])
    return [v for line in lines if (v := checked(_legacy_text(line), sentences=True))]


def _legacy_text(value):
    lines = (line for line in records._text(value).splitlines()
             if line.strip() not in ("비공개", "미공개", "내부용") and not _LEGACY_PRIVATE.search(line))
    return clean_text("\n".join(lines))


def _experience(source, lines):
    legacy = lines is None
    checked = records.safe_field(source.get("numbers") or [], recorded_only=not legacy)
    clean = _legacy_text if legacy else clean_text
    title = checked(clean(source.get("title")))
    org = checked(clean(source.get("org")))
    period = checked(clean(source.get("period")), calendar=True)
    tags = source_tags(source, recorded_only=not legacy)
    bullets = legacy_bullets(source) if legacy else [v for line in lines if (v := checked(clean_text(line), sentences=True))]
    return Experience(title, org, period, tags, bullets) if (org or period or tags or bullets) else None


def build(db, target, content):
    """편집용 경험 후보와 같은 순서로 인쇄할 내용만 모은다."""
    linked = linked_for_resume(db, target, content)
    excluded = set(source_ids(content.get("excluded_source_ids")))
    bullets = content.get("bullets_by_source")
    bullets = bullets if isinstance(bullets, dict) else {}
    order = dict.fromkeys([*source_ids(content.get("source_order")), *linked, *bullets])
    legacy = "source_link_snapshot" not in content
    fallback = set(linked).difference(bullets) if legacy else set()
    unlinked = unlinked_bullets(content)
    unlinked.update(dict.fromkeys(disconnected_sources(content, target.get("id"), linked)))
    active = [sid for sid in order if sid not in excluded and sid not in unlinked
              and (sid in fallback or isinstance(bullets.get(sid), list))]
    lead = content.get("lead_source_id")
    if lead in linked and lead in active:
        active.remove(lead)
        active.insert(0, lead)

    experiences = []
    for sid in active:
        source = db.get_source(sid)
        if source and source.get("kind") != "credential":
            row = _experience(source, bullets.get(sid))
            if row:
                experiences.append(row)

    company = placeholders.company(target.get("company"))
    role = clean_text(target.get("role"))
    headline = clean_text(content.get("headline"))
    if not headline and company:
        headline = " ".join(v for v in (company, role, "지원") if v)
    summary = clean_text(content.get("summary"))
    skills = [v for value in source_ids(content.get("skills")) if (v := clean_text(value))]
    auto_skills = set(source_ids(content.get("auto_skills")))

    # 과거 자동 열거는 인쇄할 수 있는 경험에 한해 남기고 당시 자동으로 붙인 태그도 확인한다.
    if summary.startswith(_LEGACY_PREFIX):
        linked_sources = [s for sid in linked if (s := db.get_source(sid))]
        titles = legacy_titles(db, content, (s.get("title") for s in linked_sources))
        if titles:
            visible = list(dict.fromkeys(row.title for row in experiences if row.title in titles))
            summary = _LEGACY_PREFIX + " · ".join(visible) if visible else ""
            legacy_skills = list(dict.fromkeys(t for s in linked_sources for t in source_ids(s.get("tags"))))[:14]
            if source_ids(content.get("skills")) == legacy_skills:
                auto_skills.update(map(clean_text, legacy_skills))
    auto_skills = [tag for tag in skills if tag in auto_skills]
    visible_tags = {tag for row in experiences for tag in row.tags}
    skills = [tag for tag in skills if tag not in auto_skills or tag in visible_tags]

    title_keys = {_sentence_key(row.title) for row in experiences}
    headline = _unique_sentences(headline, title_keys.copy())
    header_sentences = set()
    _unique_sentences(headline, header_sentences)
    summary = _unique_sentences(summary, header_sentences | title_keys)
    _unique_sentences(summary, header_sentences)
    for i, row in enumerate(experiences):
        seen = header_sentences | {_sentence_key(row.title)}
        lines = [text for line in row.bullets if (text := _unique_sentences(line, seen))]
        experiences[i] = row._replace(bullets=lines)
    return Layout(headline, summary, skills, experiences, excluded, auto_skills)
