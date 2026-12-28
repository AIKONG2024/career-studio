"""Split Korean recruitment text by its structure, retaining the source wording."""

from collections import Counter
from dataclasses import dataclass, field
from hashlib import sha256
import re
import unicodedata


MAX_POSTING_CHARS = 200_000
MAX_ROLES = 100
_FIELDS = ("duties", "required", "preferred")
_LABELS = {
    "role": ("모집 분야", "모집 직무", "모집 부문", "채용 분야", "채용 직무", "채용 부문",
             "지원 직무", "직무명", "직무", "포지션", "Position", "Job Title"),
    "duties": ("담당 업무", "주요 업무", "수행 업무", "직무 내용", "업무 내용", "업무",
               "Responsibilities"),
    "required": ("필수 지원 자격", "필수 자격 요건", "필수 자격", "필수 요건", "필수 사항", "필수 조건",
                 "지원 자격", "자격 요건", "자격 조건", "경력 요건", "학력 요건", "필수", "Requirements", "Qualifications"),
    "preferred": ("우대 자격", "우대 조건", "우대 요건", "우대 사항", "우대", "Preferred"),
    "common": ("전 직무 공통", "모든 직무 공통", "공통 지원 자격", "공통 자격 요건", "공통 필수 요건",
               "공통 필수 자격", "공통 필수 사항", "공통 우대 사항", "공통 자격", "공통 요건", "공통 사항",
               "공통 지원 요건", "공통 안내", "공통"),
    "deadline": ("지원 마감 일시", "접수 마감 일시", "마감 일시", "접수 마감일", "지원 마감일",
                 "접수 마감", "지원 마감", "모집 마감", "마감일", "마감 일자", "마감", "접수 기간", "지원 기간", "모집 기간"),
    "footer": ("지원 방법", "접수 방법", "지원 안내", "전형 절차", "채용 절차", "전형 일정", "채용 일정",
               "제출 서류", "채용 문의", "회사 소개", "기업 소개", "복리 후생"),
    "section": ("근무 조건", "근무 환경", "근무지", "근무 형태", "근무 시간", "근무 방식", "고용 형태", "모집 인원",
                "회사명", "필요 기술", "자기소개서 문항", "자소서 항목", "지원서 질문",
                "채용 인원", "급여", "직무 소개", "팀 소개", "조직 소개", "참고 사항"),
}
_SENTENCE_LABELS = {
    "duties": ("이런 일을 함께 합니다", "이런 일을 함께 해요", "함께 이런 일을 해요", "이런 일을 합니다",
               "이런 일을 해요", "합류하면 이런 일을 해요", "합류하면 이런 일을 합니다"),
    "required": ("이런 분을 찾습니다", "이런 분을 찾아요", "이런 분과 함께하고 싶어요", "이런 분과 함께하고 싶습니다",
                 "이런 자격이 필요해요", "이런 역량이 필요해요"),
    "preferred": ("이런 분이면 더 좋습니다", "이런 분이면 더 좋아요", "이런 분이라면 더 좋습니다",
                  "이런 분이라면 더 좋아요", "이런 경험이 있다면 더 좋습니다", "이런 경험이 있다면 더 좋아요",
                  "이런 경험이 있으면 더 좋습니다", "이런 경험이 있으면 더 좋아요"),
    # 지원서에 적을 내용은 해당 직무의 원문에 남기는 안내다.
    "section": ("지원 시 이런 경험을 알려주세요", "지원할 때 이런 경험을 알려주세요",
                "지원 시 이런 내용을 알려주세요", "지원서에 이런 경험을 적어 주세요"),
}


def _label_key(text):
    return "".join(text.split()).casefold()


_KINDS = {_label_key(label): kind for kind, labels in _LABELS.items() for label in labels}
_STANDALONE_KINDS = {
    _label_key(label): kind
    for kind, labels in _SENTENCE_LABELS.items()
    for label in labels
}
_STANDALONE_KINDS.update({
    label: kind for label, kind in _KINDS.items() if kind in _FIELDS and "가" <= label[0] <= "힣"
})
_LABEL = "|".join(
    r"[ \t]*".join(label.split())
    for label in sorted((label for labels in _LABELS.values() for label in labels), key=len, reverse=True)
)
_MARKER = re.compile(
    rf"(?:\[(?P<bracket>{_LABEL})[ \t]*[:：]?\]|\*\*(?P<bold>{_LABEL})[ \t]*[:：]?\*\*"
    rf"|(?P<plain>{_LABEL})(?=$|[ \t:：|｜]))(?P<separator>[ \t]*[:：|｜])?[ \t]*", re.I,
)
_WRAPPED_LABEL = rf"(?:\[(?:{_LABEL})[ \t]*[:：]?\]|\*\*(?:{_LABEL})[ \t]*[:：]?\*\*)"
_INLINE = re.compile(
    rf"(?<![ \t])(?:[ \t]*[|｜;；][ \t]*|[ \t]+[/·ㆍ–—-][ \t]+)"
    rf"(?=(?:{_WRAPPED_LABEL}|(?:{_LABEL})(?=[ \t:：|｜]|$)))"
    rf"|(?<![ \t])[ \t]+(?=(?:{_WRAPPED_LABEL}|(?:{_LABEL})[ \t]*[:：]))", re.I,
)
_HEADING = re.compile(r"^(?:#{1,6}[ \t]+|(?:\d{1,3}\.(?=[ \t])|\d{1,3}\)|\(\d{1,3}\)|\[\d{1,3}\]|[①-⑳])[ \t]*)")
_BULLET = re.compile(r"^(?:[-*+][ \t]+|[•●○■□▪▶▷※◆◇][ \t]*)")
_BRACKET_TITLE = re.compile(r"\[([^\[\]]+)\]")
_ALIGNMENT = re.compile(r":?-{2,}:?")
_ALIGN_GAP = re.compile(r" {2,}")
_PIPE = re.compile(r"(?<!\\)[|｜]")
_ROLE_LIST = re.compile(r"[,，;；·ㆍ、]|\s[/&+]\s|\s(?:및|또는|외\s*\d+)\s")
_TITLE_ASIDE = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_SENTENCE_END = re.compile(r"(?:합니다|됩니다|있습니다|입니다|없습니다|하세요|랍니다|습니다|십시오|한다|된다|있다|없다)[.!?]?$|[!?。]$")
_NON_TITLE = re.compile(r"^(?:\S+[ \t]+)*\d+[ \t]*(?:명|개)(?:[ \t]+.*)?$|(?:https?://|www\.)", re.I)
_GENERIC_TITLE = re.compile(r"^(?:(?:인재[ \t]*)?(?:채용|모집)(?:[ \t]*(?:공고|안내|정보))?|신입|경력|구분|분야|상세[ \t]*내용|설명)$")
_EVIDENCE_END = re.compile(r"(?:경험|보유자|이수자|수료자|가능자|숙련자|이상|이하|가능|보유|역량|우대|능력|학위)$")

_UNRESOLVED = "직무별 범위를 구분하기 어려운 부분이 있어 공고 원문을 확인해 주세요."
_NO_ROLES = "공고에서 직무 이름과 범위를 확인하기 어렵습니다."
_DUPLICATES = "같은 직무 이름에 서로 다른 내용이 있어 각 공고 내용으로 구분했습니다."
_LIMIT = "공고가 길거나 직무가 많아 범위를 구분하지 못했습니다."


@dataclass
class _Part:
    raw: str
    kind: str = ""
    value: str = ""
    label: str = ""
    marked: bool = False
    inline: bool = False
    table_fields: dict = field(default_factory=dict)


def _heading(text):
    match = _HEADING.match(text)
    return (text[match.end():].strip(), True) if match else (text, False)


def _standalone_label(text):
    bracket = _BRACKET_TITLE.fullmatch(text)
    if bracket:
        text = bracket.group(1)
    elif text.startswith("**") and text.endswith("**"):
        text = text[2:-2]
    for index, character in enumerate(text):
        if (character.isspace() or character in "\u200d\ufe0e\ufe0f"
                or "\U0001f3fb" <= character <= "\U0001f3ff" or unicodedata.category(character) == "So"):
            continue
        heading = text[index:].rstrip()
        if heading[-1:] in (".", "．", "。", "!", "！", ":", "："):
            heading = heading[:-1]
        label = _label_key(heading)
        return label if label in _STANDALONE_KINDS else ""
    return ""


def _part(raw, *, clean=None, inline=False, whole_line=False):
    line = (raw if clean is None else clean).strip()
    body, marked = _heading(line)
    # A numbered qualification remains evidence. A bullet can introduce a label,
    # but an unlabeled bullet is never promoted by the plain-heading heuristic.
    content = _BULLET.sub("", body)
    if whole_line and (label := _standalone_label(content)):
        return _Part(raw, kind=_STANDALONE_KINDS[label], label=label, marked=marked)
    marker = _MARKER.match(content)
    if marker:
        label = _label_key(marker.group("bracket") or marker.group("bold") or marker.group("plain"))
        value = marker.string[marker.end():]
        kind = _KINDS[label]
        explicit = any(marker.group("separator", "bracket", "bold"))
        if not value or kind != "role" or explicit or _title(value):
            return _Part(raw, kind, value, label, marked, inline)
    bracket = _BRACKET_TITLE.fullmatch(body)
    if bracket:
        body, marked = bracket.group(1).strip(), True
    elif body.startswith("**") and body.endswith("**") and len(body) > 4:
        body, marked = body[2:-2].strip(), True
    value = body if marked else line
    return _Part(raw, value=value, marked=marked, inline=inline)


def _title(value):
    return (
        1 <= len(value) <= 80 and len(value.split()) <= 10
        and any(character.isalpha() for character in value)
        and not _BULLET.match(value) and not _GENERIC_TITLE.fullmatch(value)
        and not _NON_TITLE.search(value) and not _SENTENCE_END.search(value)
        and not any(character in value for character in "\ufffd\x00:：|｜")
        and not value.endswith(".")
    )


def _role_name(value):
    bracket = _BRACKET_TITLE.fullmatch(value)
    if bracket:
        value = bracket.group(1).strip()
    return value if _title(value) and not _is_role_list(value) else ""


def _is_role_list(value):
    return bool(_ROLE_LIST.search(_TITLE_ASIDE.sub("", value)))


def _parts_on_line(raw):
    first = _part(raw, whole_line=True)
    leading = len(raw) - len(raw.lstrip(" \t"))
    heading, _ = _heading(raw[leading:])
    content = _BULLET.sub("", heading)
    start_of_label = raw.find(content, leading) if first.kind and content else leading
    marker = _MARKER.match(raw, start_of_label)
    start_of_value = marker.end() if marker else leading
    breaks = []
    for boundary in _INLINE.finditer(raw, leading):
        if boundary.start() < start_of_value:
            continue
        breaks.append(boundary)
        marker = _MARKER.match(raw, boundary.end())
        start_of_value = marker.end() if marker else boundary.end()
    if not breaks:
        return [first]
    prefix = _part(raw[:breaks[0].start()])
    next_part = _part(raw[breaks[0].end():])
    delimiter = bool(breaks[0].group().strip())
    if not prefix.kind and not ((prefix.marked or delimiter) and _title(prefix.value) and next_part.kind == "duties"):
        return [first]
    parts = []
    start = 0
    for boundary in breaks:
        if boundary.start() > start:
            parts.append(_part(raw[start:boundary.end()], clean=raw[start:boundary.start()], inline=start > 0))
        start = boundary.end()
    parts.append(_part(raw[start:], inline=start > 0))
    return parts


def _cells(raw, separator):
    text = raw.strip(" \r\n" if separator == "\t" else None)
    if separator == "|":
        cells = _PIPE.split(text)
        if len(cells) > 1 and not cells[0]:
            cells = cells[1:]
        if len(cells) > 1 and not cells[-1]:
            cells = cells[:-1]
    else:
        cells = text.split("\t") if separator == "\t" else _ALIGN_GAP.split(text)
    return [cell.strip() for cell in cells]


def _table_header(raw):
    for separator in ("|", "\t", "spaces"):
        cells = _cells(raw, separator)
        kinds = [_KINDS.get(_label_key(cell.strip("[]*:：")), "") for cell in cells]
        if kinds.count("role") == 1 and any(kind in _FIELDS for kind in kinds):
            return separator, kinds
    return None


def _read_parts(text):
    parts = []
    header = None
    for raw in text.splitlines(keepends=True):
        layout = _table_header(raw)
        if layout:
            header = raw
            separator, columns = layout
            role_column = columns.index("role")
            expecting_alignment = separator == "|"
            parts.append(_Part(raw, "table_header"))
            continue
        if header is not None:
            cells = _cells(raw, separator)
            if expecting_alignment and len(cells) == len(columns) and all(_ALIGNMENT.fullmatch(cell) for cell in cells):
                header += raw
                expecting_alignment = False
                continue
            expecting_alignment = False
            has_columns = len(cells) > 1 or (separator == "|" and raw.lstrip().startswith(("|", "｜")))
            label = _part(raw, whole_line=True)
            if has_columns and not label.kind:
                if len(cells) != len(columns):
                    parts.append(_Part(raw, "unresolved"))
                    continue
                name = _role_name(cells[role_column])
                fields = {kind: [] for kind in _FIELDS}
                for kind, cell in zip(columns, cells):
                    if kind in fields and cell:
                        fields[kind].append(cell)
                parts.append(_Part(raw, "table_role" if name else "unresolved", name,
                                   label=header, table_fields=fields))
                continue
            if label.kind:
                header = None
        parts.extend(_parts_on_line(raw))
    return parts


def _identity(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _find_headings(parts, role_hint):
    significant = [index for index, part in enumerate(parts) if part.kind or part.value]
    for offset, index in enumerate(significant):
        part = parts[index]
        previous_index = significant[offset - 1] if offset else None
        previous = parts[previous_index] if previous_index is not None else None
        following = parts[significant[offset + 1]] if offset + 1 < len(significant) else None
        if part.kind == "role" and part.value:
            part.value = _role_name(part.value)
            if not part.value:
                part.kind = "unresolved"
        if part.kind:
            continue
        starts_with_duties = following is not None and following.kind == "duties"
        starts_with_qualification = following is not None and following.kind in ("required", "preferred")
        matches_hint = bool(role_hint) and _identity(part.value) == role_hint
        under_role_label = previous is not None and previous.kind == "role" and not previous.value
        is_field_value = (previous is not None and previous.kind in (*_FIELDS, "common", "deadline", "footer")
                          and not previous.value and previous_index == index - 1)
        if is_field_value:
            continue
        styled = part.marked and (not _HEADING.match(part.raw.strip()) or part.raw.lstrip().startswith("#"))
        separated = previous_index is None or previous_index < index - 1
        qualification_heading = starts_with_qualification and (styled or matches_hint or (part.marked and separated))
        has_intro = styled and _has_following_fields(parts, significant[offset + 1:offset + 5])
        if under_role_label or starts_with_duties or qualification_heading or has_intro:
            name = _role_name(part.value)
            consecutive_titles = (under_role_label and following is not None and not following.kind
                                  and not following.marked and _role_name(following.value))
            if consecutive_titles:
                part.kind = "unresolved"
            elif name and (under_role_label or matches_hint or not _EVIDENCE_END.search(name)):
                part.kind, part.value = "role", name
            elif under_role_label or "\ufffd" in part.value or (_title(part.value) and _is_role_list(part.value)):
                part.kind = "unresolved"


def _has_following_fields(parts, indices):
    for index in indices:
        part = parts[index]
        if part.kind in _FIELDS:
            return True
        if part.marked or part.kind not in ("", "section") or (not part.kind and _title(part.value)):
            return False
    return False


def _source(parts):
    return "".join(part.raw for part in parts).strip()


def _common_text(blocks):
    return "\n\n".join(text for block in blocks if (text := _source(block)))


def _partition(parts):
    common = [[]]
    roles = []
    current = common[0]
    for part in parts:
        if part.kind in ("table_header", "unresolved"):
            if current and current[-1].kind == "role" and not current[-1].value:
                current.pop()
            current = []
            continue
        if part.kind in ("role", "table_role") and part.value:
            # A label on the preceding line belongs with the role it introduces.
            prefix = []
            if current and current[-1].kind == "role" and not current[-1].value:
                prefix = [current.pop()]
            current = prefix
            roles.append((part, current))
        elif part.kind == "common":
            current = []
            common.append(current)
        current.append(part)
    return common, roles


def _move_footer(common, roles):
    """A trailing application section can be shared; repeated or inline labels stay scoped."""
    prior_labels = set()
    for _, block in roles[:-1]:
        prior_labels.update(part.label if part.kind == "footer" else "deadline"
                            for part in block if part.kind in ("footer", "deadline"))
    block = roles[-1][1]
    last_field = max((index for index, part in enumerate(block) if part.kind in _FIELDS), default=0)
    for index in range(last_field + 1, len(block)):
        part = block[index]
        label = part.label if part.kind == "footer" else part.kind
        if part.kind in ("footer", "deadline") and not part.inline and label not in prior_labels:
            # Never move a suffix that contains a label already used inside another role.
            suffix = block[index:]
            if not any((item.kind in ("footer", "deadline") and
                        (item.label if item.kind == "footer" else item.kind) in prior_labels) for item in suffix):
                common.append(suffix)
                del block[index:]
            break


def _evidence(block, table_fields):
    evidence = {kind: list(table_fields.get(kind, ())) for kind in _FIELDS}
    current = ""
    for part in block:
        if part.kind:
            current = part.kind
            # '공통 안내' 자체에는 종류를 붙이지 않는다. 지원 자격과 우대가 명시된 줄만 쓴다.
            if current == "common":
                if part.label == "공통우대사항":
                    current = "preferred"
                elif part.label in ("공통지원자격", "공통자격요건", "공통필수요건", "공통필수자격",
                                     "공통필수사항", "공통자격", "공통요건", "공통지원요건"):
                    current = "required"
        if current in evidence and part.value:
            line = part.value if part.kind else _heading(part.raw.strip())[0]
            value = _BULLET.sub("", line).strip()
            if value:
                evidence[current].append(value)
    return {key: list(dict.fromkeys(values)) for key, values in evidence.items()}


def labelled_fields(text):
    """직접 보완한 글도 같은 필드로 읽되, 이름표 없는 문장은 임의로 분류하지 않는다."""
    return _evidence(_read_parts(text), {})


def _role_output(heading, block):
    text = _source(block)
    if heading.kind == "table_role":
        text = (heading.label + "".join(part.raw for part in block)).rstrip("\r\n")
    return {"name": heading.value, "text": text, **_evidence(block, heading.table_fields)}


def split_posting(text: str, *, role_hint: str = "") -> dict:
    """Return common text, role blocks and verbatim evidence, and Korean warnings.

    The hint can corroborate a heading already in the text. With no reliable
    boundaries, no role is offered. Keep the original posting for manual review.
    """
    if len(text) > MAX_POSTING_CHARS:
        return {"common": "", "roles": [], "warnings": [_LIMIT]}
    parts = _read_parts(text)
    _find_headings(parts, _identity(role_hint[:80]))
    common, roles = _partition(parts)
    if len(roles) > MAX_ROLES:
        return {"common": "", "roles": [], "warnings": [_LIMIT]}
    unresolved = any(part.kind == "unresolved" for part in parts)
    if unresolved or not roles:
        safe_common = [block for block in common if block and block[0].kind == "common"
                       and all(part.kind != "unresolved" for part in block)]
        return {"common": _common_text(safe_common), "roles": [], "warnings": [_UNRESOLVED if unresolved else _NO_ROLES]}
    _move_footer(common, roles)
    unique = {}
    for heading, block in roles:
        role = _role_output(heading, block)
        key = (_identity(role["name"]), " ".join(role["text"].split()))
        unique.setdefault(key, role)
    names = Counter(name for name, _ in unique)
    warnings = [_DUPLICATES] if len(names) < len(unique) else []
    for (name, block), role in unique.items():
        identity = f"{name}\x00{block}" if names[name] > 1 else name
        role["id"] = "role_" + sha256(identity.encode(errors="surrogatepass")).hexdigest()[:16]
    return {"common": _common_text(common), "roles": list(unique.values()), "warnings": warnings}
