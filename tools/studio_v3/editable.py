"""이력서·자기소개서·포트폴리오를 편집 가능한 Office 문서로 내보낸다."""
import html
import io
import re
import struct
import unicodedata
import zipfile
import zlib
from typing import NamedTuple

if __package__:
    from . import placeholders, portfolio_images, records, resume_layout
else:
    import placeholders
    import portfolio_images
    import records
    import resume_layout

_W, _R, _PKG = records._W, records._R, records._PKG
_INK, _BLUE, _MUTED, _RULE = records._INK, records._BLUE, records._MUTED, records._RULE
_Para = records._Paragraph
_rels = records._relationships
_text = records._text
_NOTE = re.compile(r"[ \t]*\((?:이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|확인 필요[^)]*)\)\.?")
_HINTS = set(placeholders.HINT_LINES + (placeholders.NEW_SLIDE[0], placeholders.NEW_SLIDE[1]))


def _obj(value):
    return value if isinstance(value, dict) else {}


def _items(value):
    return value if isinstance(value, (tuple, list)) else []


def _clean(value):
    text = _text(value)
    if "(" in text:
        text = _NOTE.sub("", text)
    return text if text.strip() and text.strip() not in _HINTS else ""


def _join(*values):
    return "  ·  ".join(v for v in map(_clean, values) if v)


def _profile(db):
    return _obj(_obj(db.get_settings()).get("profile"))


def _target(target):
    return placeholders.company(_text(target.get("company"))), _clean(target.get("role"))


def _package(parts, overrides, media=None):
    types = [
        f'<Types xmlns="{_PKG}/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
    ]
    for ext in sorted({name.rsplit(".", 1)[1] for name in media or {}}):
        types.append(f'<Default Extension="{ext}" ContentType="image/{ext}"/>')
    for path, kind in overrides.items():
        types.append(f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.{kind}+xml"/>')
    parts["[Content_Types].xml"] = "".join(types) + "</Types>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, xml in parts.items():
            archive.writestr(path, (records._XML + xml).encode("utf-8"))
        for path, binary in (media or {}).items():
            archive.writestr(path, binary, compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


# Word: 동일한 A4 문단 스타일, 쪽 번호, 편집 가능한 목록 번호를 쓴다.
def _word(groups):
    paragraphs = []
    for i, group in enumerate(groups):
        for j, p in enumerate(group):
            first = i > 0 and j == 0
            xml = records._word_paragraph(p, first and p.style != "Bullet", j == len(group) - 1)
            paragraphs.append(xml)
    styles = records._word_styles("Pretendard").replace(
        "</w:styles>",
        '<w:style w:type="paragraph" w:styleId="Bullet"><w:name w:val="경험 목록"/>'
        '<w:basedOn w:val="Body"/><w:qFormat/><w:pPr><w:numPr>'
        '<w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr></w:style></w:styles>')
    numbering = (
        f'<w:numbering xmlns:w="{_W}"><w:abstractNum w:abstractNumId="0">'
        '<w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:pStyle w:val="Bullet"/><w:lvlText w:val="•"/>'
        '<w:lvlJc w:val="left"/><w:pPr><w:tabs><w:tab w:val="num" w:pos="320"/></w:tabs>'
        '<w:ind w:left="320" w:hanging="320"/></w:pPr>'
        f'<w:rPr><w:color w:val="{_BLUE}"/></w:rPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    )
    return records._word_package("".join(paragraphs), styles, numbering)


def _add(group, style, text):
    value = _clean(text)
    if value:
        group.append(_Para(style, value))


def _heading(db, title, headline):
    profile = _profile(db)
    name = _clean(profile.get("name"))
    # 미리보기와 같은 머리말. 프로필의 관심 직무를 이번 지원 직무 옆에 임의로 적지 않는다.
    contact = _join(profile.get("contact"), records._public_url(_text(profile.get("link")).strip()))
    group = [_Para("Document", _join(title, name))]
    _add(group, "Profile", contact)
    _add(group, "Headline", headline)
    return group


def render_resume_docx(db, target: dict, output: dict) -> bytes:
    content = placeholders.clean_resume(dict(_obj(output.get("content"))))
    layout = resume_layout.build(db, target, content)
    header = _heading(db, "이력서", layout.headline)
    _add(header, "Summary", layout.summary)
    groups = [header]
    skills = _join(*layout.skills)
    if skills:
        groups.append([_Para("Entry", "핵심 역량 · 도구"), _Para("Body", skills)])

    experience = []
    for title, org, period, tags, lines in layout.experiences:
        _add(experience, "Headline", title)
        _add(experience, "Meta", _join(org, period))
        _add(experience, "Detail", _join(*tags))
        experience.extend(_Para("Bullet", value) for value in lines)
    if experience:
        groups.append([_Para("Entry", "핵심 경험 · 프로젝트"), *experience])

    credentials = []
    for item in db.list_sources("credential") or []:
        if not isinstance(item, dict) or _text(item.get("id")) in layout.excluded:
            continue
        blocks = _obj(item.get("blocks"))
        title = placeholders.source_title(_clean(item.get("title")))
        org = _clean(item.get("org")) or title
        role = _clean(blocks.get("role")) or title
        if org == role:
            role = _clean(blocks.get("detail"))
        info = _join(org, role, item.get("period"))
        if info:
            credentials.append(_Para("Body", info, _clean(blocks.get("category")) or "이력"))
    if credentials:
        groups.append([_Para("Entry", "이력 · 학력 · 자격"), *credentials])
    return _word(groups)


def _answers(covers):
    """모든 제출 형식에서 같은 순서로 답이 있는 문항만 읽는다."""
    for cover in covers or []:
        if not isinstance(cover, dict) or cover.get("kind", "cover") != "cover":
            continue
        title = _text(cover.get("title")).strip()
        if title.strip() in placeholders.COVER_TITLES:
            title = ""
        # 답변은 사용자가 검토한 원문이다. 본문 안의 괄호를 이력서의 작성 메모로 오인하지 않는다.
        text = _text(_obj(cover.get("content")).get("text"))
        if text.strip():
            yield title, text


def render_cover_text(covers: list) -> str:
    """채용 사이트에 복사할 파일에는 이름, 분량, 작성 날짜, 내부 상태를 붙이지 않는다."""
    result = "\n\n\n".join("\n\n".join(v for v in (title.strip(), text.strip()) if v)
                            for title, text in _answers(covers))
    if not result:
        raise ValueError("먼저 자소서에 글을 적어 주세요.")
    return result


def _cover_groups(db, target, covers):
    groups = [_heading(db, "자기소개서", _join(*_target(target)))]
    for n, (title, text) in enumerate(_answers(covers), 1):
        heading = f"{n:02d}   {title}" if title else f"문항 {n}"
        groups.append([_Para("Entry", heading), _Para("Summary", text)])
    if len(groups) == 1:
        raise ValueError("먼저 자소서에 글을 적어 주세요.")
    return groups


def render_cover_docx(db, target: dict, covers: list) -> bytes:
    return _word(_cover_groups(db, target, covers))


def render_cover_html(db, target: dict, covers: list) -> str:
    # 짧은 문답은 묶고, 반 쪽을 넘는 긴 답변은 제목과 첫 줄만 묶어 자연스럽게 넘긴다.
    return records._a4_html(_cover_groups(db, target, covers), keep_height=360)


_PNG = b"\x89PNG\r\n\x1a\n"


class _Image(NamedTuple):
    ext: str
    width: int
    height: int
    data: bytes


def _png(data):
    if not data.startswith(_PNG) or data[8:16] != b"\0\0\0\rIHDR":
        return None
    width, height = struct.unpack_from(">II", data, 16)
    out = bytearray(_PNG)
    pos, pixels = 8, False
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + length
        if end > len(data) or zlib.crc32(data[pos + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            return None
        if kind == b"IDAT" and length:
            pixels = True
        if kind not in (b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"):
            out.extend(data[pos:end])
        if kind == b"IEND":
            return _Image("png", width, height, bytes(out)) if pixels and not length else None
        pos = end
    return None


def _jpeg(data):
    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        return None
    pos, width, height = 2, 0, 0
    out = bytearray(data[:2])
    while pos + 4 <= len(data) and data[pos] == 255:
        if data[pos + 1] == 255:
            pos += 1
            continue
        marker, size = struct.unpack_from(">BH", data, pos + 1)
        end = pos + 2 + size
        if size < 2 or end > len(data):
            return None
        if marker in (0xc0, 0xc1, 0xc2) and size >= 8:
            height, width = struct.unpack_from(">HH", data, pos + 5)
        if marker == 0xda and width and height and end < len(data) - 2:
            out.extend(data[pos:])
            return _Image("jpeg", width, height, bytes(out))
        if marker not in (0xe1, 0xed, 0xfe):  # EXIF·XMP, IPTC, 주석
            out.extend(data[pos:end])
        pos = end
    return None


def _gif(data):
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 14:
        return None
    width, height, flags = struct.unpack_from("<HHB", data, 6)
    pos = 13 + (3 << ((flags & 7) + 1) if flags & 128 else 0)
    out, pixels = bytearray(data[:pos]), False
    while pos < len(data):
        start = pos
        if data[pos] == 0x3b:
            return _Image("gif", width, height, bytes(out) + b";") if pixels else None
        if data[pos] == 0x2c and pos + 11 < len(data):
            flags = data[pos + 9]
            pos += 11 + (3 << ((flags & 7) + 1) if flags & 128 else 0)
            if pos >= len(data) or not data[pos]:
                return None
            pixels, keep = True, True
        elif data[pos] == 0x21 and pos + 2 < len(data):
            # 프레임 제어와 반복 횟수만 남기고 주석·애플리케이션 메타데이터는 뺀다.
            keep = data[pos + 1] == 0xf9 or data[pos + 1:pos + 14] == b"\xff\x0bNETSCAPE2.0"
            pos += 2
        else:
            return None
        while pos < len(data) and data[pos]:
            pos += 1 + data[pos]
        if pos >= len(data):
            return None
        pos += 1
        if keep:
            out.extend(data[start:pos])
    return None


def _raster(ext, data):
    if ext == "png":
        return _png(data)
    if ext in ("jpg", "jpeg"):
        return _jpeg(data)
    if ext == "gif":
        return _gif(data)
    if (ext == "webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            and int.from_bytes(data[4:8], "little") + 8 == len(data)):
        if data[12:16] == b"VP8X" and len(data) >= 30 and not data[20] & 12:
            width = int.from_bytes(data[24:27], "little") + 1
            height = int.from_bytes(data[27:30], "little") + 1
        elif data[12:16] == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
            width, height = (n & 0x3fff for n in struct.unpack_from("<HH", data, 26))
        elif data[12:16] == b"VP8L" and data[20:21] == b"/":
            bits = struct.unpack_from("<I", data, 21)[0]
            width, height = (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
        else:
            return None
        return _Image("webp", width, height, data)
    return None


def _image(attachment):
    if attachment is None:
        return None
    try:
        limit = 50 * 1024 * 1024  # Studio 첨부 상한
        with attachment.path.open("rb") as stream:
            data = stream.read(limit + 1)
        picture = _raster(attachment.ext, data) if len(data) <= limit else None
        if picture and 0 < picture.width * picture.height <= 100_000_000:
            return picture
    except (AttributeError, KeyError, OSError, ValueError, struct.error):
        pass
    return None


# PowerPoint 좌표는 pt 단위로 계산한 뒤 EMU로 바꾼다. 960 × 540 pt = 16:9.
_LEFT, _WIDTH, _TOP, _BOTTOM = 52, 856, 52, 462
_IMG_X, _IMG_W = 550, 358
_WHITE, _LIGHT, _SKY = "FFFFFF", "DAE5F6", "9CC4FF"


class _Block(NamedTuple):
    text: str
    size: int
    color: str
    bold: bool = False
    gap: int = 10
    bullet: bool = False


class _Box(NamedTuple):
    block: _Block
    lines: list
    x: int
    y: int
    width: int
    height: int


class _Page(NamedTuple):
    dark: bool
    boxes: list
    footer: str
    picture: object = None
    caption: object = None


def _advance(ch):
    # OS 글꼴을 열지 않고 대체 글꼴 여유까지 포함한다. 좁은 영문과 전각 한글을 구분한다.
    if ch == "\t":
        return 4
    if ch == " ":
        return .42
    if ch in "ijlI.:,;!'|":
        return .48
    if ch.isascii() and ch not in "MWmw@%":
        return .84
    if unicodedata.combining(ch):
        return 0
    return 1.13


def _wrap(text, width, size, line_starts=None):
    """공백을 우선하되 띄어쓰기 없는 한글·URL도 나눈다. 줄 경계에서 글자를 버리지 않는다."""
    limit = (width - 8) / size
    lines = []
    offset = 0
    for original in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        start = 0
        while start < len(original):
            end, boundary, used = start, start, 0
            while end < len(original):
                advance = _advance(original[end])
                if used + advance > limit and end > start:
                    break
                used += advance
                end += 1
                if original[end - 1].isspace():
                    boundary = end
            if end < len(original) and boundary - start > (end - start) // 2:
                end = boundary
            if line_starts is not None:
                line_starts.append(offset + start)
            lines.append(original[start:end])
            start = end
        if not original:
            if line_starts is not None:
                line_starts.append(offset)
            lines.append("")
        offset += len(original) + 1
    return lines


def _step(size):
    return (size * 3 + 1) // 2


def _paginate(blocks, dark, footer, picture=None, caption=""):
    """문단이 한 장에 들어가면 통째로 옮기고, 더 길면 줄 단위로 나눈다."""
    cap = None
    if picture and caption:
        lines = _wrap(caption, _IMG_W, 14)
        if len(lines) <= 3:
            h = _step(14) * len(lines) + 5
            cap = _Box(_Block(caption, 14, _LIGHT if dark else _MUTED), lines, _IMG_X, _BOTTOM - h, _IMG_W, h)
        else:
            blocks.append(_Block(caption, 16, _LIGHT if dark else _MUTED))
    if len(_wrap(footer, 712, 12)) > 1:
        blocks.append(_Block(footer, 16, _LIGHT if dark else _MUTED))
        footer = ""
    pages = [_Page(dark, [], footer, picture, cap)]
    y = _TOP
    for block in blocks:
        step = _step(block.size)
        width = _IMG_X - _LEFT - 32 if pages[-1].picture else _WIDTH
        indent = 24 if block.bullet else 0
        offsets = [] if pages[-1].picture else None
        lines = _wrap(block.text, width - indent, block.size, offsets)
        start = 0
        while start < len(lines):
            gap = block.gap if pages[-1].boxes else 0
            count = (_BOTTOM - y - gap - 5) // step
            remaining = len(lines) - start
            if count <= 0 or (remaining > count and remaining * step + 5 <= _BOTTOM - _TOP):
                pages.append(_Page(dark, [], footer))
                y, width = _TOP, _WIDTH
                if offsets:
                    # 그림 다음 장부터는 원문의 개행을 보존한 채 전체 폭으로 다시 흐르게 한다.
                    rest = block.text.replace("\r\n", "\n").replace("\r", "\n")[offsets[start]:]
                    if start:
                        block = block._replace(bullet=False)
                    lines = _wrap(rest, width - indent, block.size)
                    start, offsets = 0, None
                continue
            if remaining == count + 1 and count > 2:
                count -= 1  # 다음 장에 마지막 한 줄만 남지 않도록 한다.
            shown = lines[start:start + count]
            height = step * len(shown) + 5
            style = block if start == 0 else block._replace(bullet=False)
            pages[-1].boxes.append(_Box(style, shown, _LEFT, y + gap, width, height))
            y += gap + height
            start += len(shown)
    if dark:
        for page in pages:
            if page.boxes and not page.picture:
                last = page.boxes[-1]
                dy = (_BOTTOM - last.y - last.height) // 2
                page.boxes[:] = [b._replace(y=b.y + dy) for b in page.boxes]
    return pages


def _paired_project(blocks, start, highlights, footer):
    """성과와 선택을 나란히 읽을 수 있을 때만 두 칸으로 배치한다.

    텍스트 상자의 줄 수와 높이를 모두 잰다. 양쪽의 내용이 길면 기존의
    순차 조판에 맡긴다. 글자 수를 잘라 내거나 자동 맞춤으로 축소하지 않는다.
    """
    if len(_wrap(footer, 712, 12)) > 1 or len(blocks) > 11:
        return None
    after = blocks[start + 2:]
    width = (_WIDTH - 32) // 2
    for body, gap in ((18, 10), (17, 7), (16, 5)):
        boxes = []
        y = _TOP

        def place(block, x, top, w):
            lines = _wrap(block.text, w - (24 if block.bullet else 0), block.size)
            height = _step(block.size) * len(lines) + 5
            boxes.append(_Box(block, lines, x, top, w, height))
            return top + height

        for block in blocks[:start]:
            size = block.size if block.size >= 24 else min(block.size, body)
            y = place(block._replace(size=size), _LEFT, y, _WIDTH) + gap
        ends = []
        for index, (label, value) in enumerate(highlights):
            x = _LEFT + index * (width + 32)
            top = place(_Block(label, 13, _BLUE, True), x, y + gap, width)
            ends.append(place(_Block(value, body, _INK, not index), x, top, width))
        y = max(ends) + 2 * gap
        for block in after:
            y = place(block._replace(size=min(block.size, body)), _LEFT, y, _WIDTH) + gap
        if all(box.y + box.height <= _BOTTOM for box in boxes):
            return _Page(False, boxes, footer)
    return None


def _pages(db, target, output):
    content = dict(_obj(output.get("content")))
    content["slides"] = [dict(s) for s in _items(content.get("slides")) if isinstance(s, dict)]
    placeholders.clean_portfolio(content)
    excluded = portfolio_images.excluded_sources(content)
    allowed_images = portfolio_images.allowed_sources(db, target, output, excluded)
    company, role = _target(target)
    author = _clean(_profile(db).get("name"))
    pages = []
    for slide in content["slides"]:
        if _text(slide.get("source_id")).strip() in excluded or not placeholders.has_slide_body(slide):
            continue
        dark = slide.get("kind") in ("cover", "closing")
        attachment = portfolio_images.resolve(db, slide, allowed_images)
        picture = _image(attachment)
        primary, muted, accent = (_WHITE, _LIGHT, _SKY) if dark else (_INK, _MUTED, _BLUE)
        blocks = []

        def add(text, size, color, bold=False, gap=10, bullet=False):
            text = _clean(text)
            if text:
                blocks.append(_Block(text, size, color, bold, gap, bullet))

        add(slide.get("title"), 37 if dark else 28, primary, True)
        add(slide.get("subtitle"), 21 if dark else 18, muted)
        add(_join(*_items(slide.get("tags"))), 15, accent, True)
        pair_start = len(blocks)
        highlights = []
        for k, label in (("metric", "핵심 성과"), ("decision", "핵심 선택과 이유")):
            value = _clean(slide.get(k))
            if value:
                highlights.append((label, value))
                add(label + "   " + value, 19, accent if k == "metric" else primary, True, 16)
        for line in _items(slide.get("bullets")):
            add(line, 18, primary, bullet=True)
        ref = _clean(slide.get("ref_pdf_name"))
        if ref and not re.search(r"[/\\:]", ref):
            add("참고 자료: " + ref, 15, muted, gap=15)
        if not blocks and not picture:
            continue
        title = _clean(slide.get("title"))
        subtitle = _clean(slide.get("subtitle"))
        eyebrow = _join(*(v for v in (company, role) if v and v not in title and v not in subtitle))
        if dark and eyebrow:
            blocks.insert(0, _Block(eyebrow, 16, accent, True))
        footer = _join(company, author)
        if dark:
            footer = author if author not in title and author not in subtitle else ""
        if not dark and not picture and len(highlights) == 2:
            pair = _paired_project(blocks, pair_start, highlights, footer)
            if pair is not None:
                pages.append(pair)
                continue
        caption = _clean(attachment.caption) if picture else ""
        pages.extend(_paginate(blocks, dark, footer, picture, caption))
    if not pages and not content["slides"]:
        blocks = [_Block(_clean(content[k]), size, _WHITE, True)
                  for k, size in (("title", 37), ("subtitle", 21)) if _clean(content.get(k))]
        if blocks:
            pages.extend(_paginate(blocks, True, author))
    return pages or [_Page(False, [], "")]


_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS = f'xmlns:a="{_A}" xmlns:p="{_P}" xmlns:r="{_R}"'
_TREE = (
    '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)
_MAP = '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'


def _fill(color):
    return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'


def _geometry(x, y, width, height):
    return (
        f'<a:xfrm><a:off x="{round(x * 12700)}" y="{round(y * 12700)}"/>'
        f'<a:ext cx="{max(1, round(width * 12700))}" cy="{max(1, round(height * 12700))}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    )


def _shape(ident, name, geometry, text="", fill="<a:noFill/>"):
    flag = ' txBox="1"' if text else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="{name} {ident}"/>'
        f'<p:cNvSpPr{flag}/><p:nvPr/></p:nvSpPr><p:spPr>{geometry}{fill}'
        f'<a:ln><a:noFill/></a:ln></p:spPr>{text}</p:sp>'
    )


def _textbox(ident, box, alignment="l"):
    b = box.block
    size, line = b.size * 100, _step(b.size) * 100
    style = (
        f'<a:rPr lang="ko-KR" sz="{size}" b="{int(b.bold)}">{_fill(b.color)}'
        '<a:latin typeface="Pretendard"/><a:ea typeface="맑은 고딕"/></a:rPr>'
    )
    runs = ("<a:br>" + style + "</a:br>").join(
        "<a:r>" + style + "<a:t>" + html.escape(text) + "</a:t></a:r>" for text in box.lines)
    indent = ' marL="304800" indent="-304800"' if b.bullet else ""
    bullet = '<a:buChar char="•"/>' if b.bullet else '<a:buNone/>'
    text = (
        '<p:txBody><a:bodyPr wrap="none" lIns="0" rIns="0" tIns="0" bIns="0" anchor="t">'
        '<a:noAutofit/></a:bodyPr><a:lstStyle/><a:p>'
        f'<a:pPr algn="{alignment}" defTabSz="{b.size * 4 * 12700}"{indent}>'
        f'<a:lnSpc><a:spcPts val="{line}"/></a:lnSpc>'
        '<a:spcBef><a:spcPts val="0"/></a:spcBef><a:spcAft><a:spcPts val="0"/></a:spcAft>'
        f'{bullet}</a:pPr>{runs}<a:endParaRPr lang="ko-KR" sz="{size}"/></a:p></p:txBody>'
    )
    return _shape(ident, "텍스트", _geometry(box.x, box.y, box.width, box.height), text)


def _picture(ident, page):
    image = page.picture
    bottom = page.caption.y - 12 if page.caption else _BOTTOM
    ratio = min(_IMG_W / image.width, (bottom - _TOP) / image.height)
    w, h = image.width * ratio, image.height * ratio
    x, y = _IMG_X + (_IMG_W - w) / 2, _TOP + (bottom - _TOP - h) / 2
    return (
        f'<p:pic><p:nvPicPr><p:cNvPr id="{ident}" name="증빙 이미지"/>'
        '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr>{_geometry(x, y, w, h)}</p:spPr></p:pic>'
    )


def _slide(page, index, total, palette):
    # 배치 계산에는 의미별로 고유한 색을 붙이고 그리기 직전에 PDF의 실제 테마로 치환한다.
    prefix = "cover_" if page.dark else ""
    paper, accent, muted = (palette[prefix + key] for key in ("bg", "accent", "muted"))
    line = muted if page.dark else palette["border"]
    colors = {_INK: palette["text"], _MUTED: palette["muted"], _BLUE: palette["accent"],
              _WHITE: palette["cover_text"], _LIGHT: palette["cover_muted"], _SKY: palette["cover_accent"]}

    def themed(box):
        return box._replace(block=box.block._replace(color=colors.get(box.block.color, box.block.color)))
    shapes = [
        _shape(2, "강조선", _geometry(_LEFT, 30, 46, 4), fill=_fill(accent)),
        _shape(3, "구분선", _geometry(_LEFT, 481, _WIDTH, 1), fill=_fill(line)),
    ]
    for box in page.boxes:
        shapes.append(_textbox(len(shapes) + 2, themed(box)))
    if page.picture:
        shapes.append(_picture(len(shapes) + 2, page))
    if page.caption:
        shapes.append(_textbox(len(shapes) + 2, themed(page.caption), "ctr"))
    if page.footer:
        shapes.append(_textbox(len(shapes) + 2, _Box(_Block(page.footer, 12, muted), [page.footer],
                                                        _LEFT, 493, 712, 24)))
    number = f"{index} / {total}"
    shapes.append(_textbox(len(shapes) + 2, _Box(_Block(number, 12, muted, True), [number],
                                                  778, 493, 130, 24), "r"))
    return (f'<p:sld {_NS}><p:cSld><p:bg><p:bgPr>{_fill(paper)}<a:effectLst/></p:bgPr></p:bg>'
            f'{_TREE}{"".join(shapes)}</p:spTree></p:cSld>{_MAP}</p:sld>')


def _theme(theme):
    colors = {"dk1": _INK, "lt1": _WHITE, "dk2": theme["text"], "lt2": theme["surface"], "accent1": theme["accent"],
              "accent2": "196C73", "accent3": "7D548E", "accent4": "A35526", "accent5": "507944",
              "accent6": "8B445C", "hlink": _BLUE, "folHlink": "754595"}
    palette = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in colors.items())
    fonts = ('<a:latin typeface="Pretendard"/><a:ea typeface="맑은 고딕"/><a:cs typeface="Pretendard"/>'
             '<a:font script="Hang" typeface="맑은 고딕"/>')
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    lines = "".join(f'<a:ln w="{w}">{fill}<a:prstDash val="solid"/></a:ln>' for w in (6350, 12700, 25400))
    effects = '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
    return (
        f'<a:theme xmlns:a="{_A}" name="커리어 스튜디오"><a:themeElements>'
        f'<a:clrScheme name="남색">{palette}</a:clrScheme><a:fontScheme name="한국어">'
        f'<a:majorFont>{fonts}</a:majorFont><a:minorFont>{fonts}</a:minorFont></a:fontScheme>'
        f'<a:fmtScheme name="기본"><a:fillStyleLst>{fill * 3}</a:fillStyleLst>'
        f'<a:lnStyleLst>{lines}</a:lnStyleLst><a:effectStyleLst>{effects}</a:effectStyleLst>'
        f'<a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>'
    )


def render_portfolio_pptx(db, target: dict, output: dict) -> bytes:
    import pdf_gen
    _, theme = pdf_gen._resolve_portfolio_theme(_obj(output.get("content")).get("theme") or "")
    palette = {key: value.lstrip("#").upper() for key, value in theme.items()}
    pages = _pages(db, target, output)
    master = (
        f'<p:sldMaster {_NS}><p:cSld>{_TREE}</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>'
    )
    layout = (f'<p:sldLayout {_NS} type="blank" preserve="1"><p:cSld name="빈 화면">'
              f'{_TREE}</p:spTree></p:cSld>{_MAP}</p:sldLayout>')
    parts = {
        "_rels/.rels": _rels([("rId1", "officeDocument", "ppt/presentation.xml")]),
        "ppt/theme/theme1.xml": _theme(palette),
        "ppt/slideMasters/slideMaster1.xml": master,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([
            ("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]),
    }
    overrides = {
        "ppt/presentation.xml": "presentationml.presentation.main", "ppt/theme/theme1.xml": "theme",
        "ppt/slideMasters/slideMaster1.xml": "presentationml.slideMaster",
        "ppt/slideLayouts/slideLayout1.xml": "presentationml.slideLayout",
    }
    links = [("rId1", "slideMaster", "slideMasters/slideMaster1.xml")]
    ids, media = [], {}
    for index, page in enumerate(pages, 1):
        name = f"slides/slide{index}.xml"
        links.append((f"rId{index + 1}", "slide", name))
        ids.append(f'<p:sldId id="{255 + index}" r:id="rId{index + 1}"/>')
        parts["ppt/" + name] = _slide(page, index, len(pages), palette)
        overrides["ppt/" + name] = "presentationml.slide"
        relations = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]
        if page.picture:
            image = f"media/image{index}.{page.picture.ext}"
            media["ppt/" + image] = page.picture.data
            relations.append(("rId2", "image", "../" + image))
        parts[f"ppt/slides/_rels/slide{index}.xml.rels"] = _rels(relations)
    parts["ppt/_rels/presentation.xml.rels"] = _rels(links)
    parts["ppt/presentation.xml"] = (
        f'<p:presentation {_NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
        f'</p:sldMasterIdLst><p:sldIdLst>{"".join(ids)}</p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000" type="screen16x9"/><p:notesSz cx="6858000" cy="9144000"/>'
        '</p:presentation>'
    )
    return _package(parts, overrides, media)
