"""경력기술서와 프로젝트 정리. 선택한 카드에서 처음 한 번만 옮기고 이후에는 서류 원문만 쓴다."""
import html
import io
import ipaddress
import re
import sys
import zipfile
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

if __package__:
    from . import placeholders
else:
    import placeholders

# pdf_gen에서 불러온 로컬 폰트 도우미를 사용한다. DB나 브라우저 모듈은 가져오지 않는다.
base_pdf = None

ENTRY_KEYS = ("source_id", "title", "org", "period", "role", "context", "decision",
              "action", "result", "tools", "link")
_TITLES = {"career": "경력기술서", "project": "프로젝트 정리"}
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_ID = re.compile(r"[\w-]+")
_BAD_URL = re.compile(r"""[\s\x00-\x1f\x7f-\x9f<>"\\\u200b-\u200f\u202a-\u202e\u2066-\u2069]""")


def _text(value):
    return _BAD_XML.sub("\ufffd", value) if isinstance(value, str) else ""


def _public_url(value):
    """표시만 하는 웹 주소. DNS 조회나 링크 열기 없이 로컬 주소·인증 정보도 제외한다."""
    if not value or _BAD_URL.search(value):
        return ""
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or parts.username is not None:
            return ""
        host = (parts.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        if not host or "%" in host or parts.port == 0 or parts.netloc.endswith(":"):
            return ""
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if ("." not in host or host.endswith((".local", ".localhost", ".internal"))
                    or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", host.split(".")[-1])
                    or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
                               for label in host.split("."))):
                return ""
        else:
            if not address.is_global or address.is_multicast:
                return ""
    except ValueError:
        return ""
    return value


def _content(raw, allowed_ids, strict):
    def check(ok, message):
        if strict and not ok:
            raise ValueError(message)
        return ok

    def field(row, key):
        value = row.get(key, "")
        check(isinstance(value, str) and not _BAD_XML.search(value), "%s 칸의 글을 확인해 주세요." % key)
        return _text(value)

    if not check(isinstance(raw, dict), "서류 내용은 객체여야 합니다."):
        raw = {}
    check(raw.keys() <= {"headline", "summary", "entries"}, "서류에 알 수 없는 칸이 있습니다.")
    result = {"headline": field(raw, "headline"), "summary": field(raw, "summary"), "entries": []}
    rows = raw.get("entries", [])
    if not check(isinstance(rows, list), "경험을 목록으로 보내 주세요."):
        return result

    allowed = None
    if allowed_ids is not None:
        if isinstance(allowed_ids, str):
            allowed_ids = [allowed_ids]
        try:
            allowed = {sid for sid in allowed_ids if isinstance(sid, str)}
        except TypeError:
            check(False, "허용된 출처 목록을 확인해 주세요.")
            allowed = set()
    seen = set()
    for i, row in enumerate(rows, 1):
        if not check(isinstance(row, dict), "%d번째 경험의 형식을 확인해 주세요." % i):
            continue
        check(row.keys() <= set(ENTRY_KEYS), "%d번째 경험에 알 수 없는 칸이 있습니다." % i)
        sid = field(row, "source_id")
        if not check(_ID.fullmatch(sid) and (allowed is None or sid in allowed),
                     "%d번째 경험의 출처를 다시 선택해 주세요." % i):
            continue
        if not check(sid not in seen, "%d번째 경험의 출처가 중복됩니다." % i):
            continue
        seen.add(sid)
        entry = {key: field(row, key) for key in ENTRY_KEYS}
        link = entry["link"].strip()
        entry["link"] = _public_url(link)
        check(not link or entry["link"], "%d번째 경험에 공개된 웹 주소를 입력해 주세요." % i)
        result["entries"].append(entry)
    return result


def normalize_content(raw, allowed_ids=None) -> dict:
    """읽기용. 잘못된 값은 비우고 같은 출처는 처음 위치와 글을 유지한다."""
    return _content(raw, allowed_ids, False)


def validate_content(raw, allowed_ids=None):
    """저장 전 검사. 빈 칸은 생략해도 되지만 잘못된 입력을 조용히 버리지 않는다."""
    _content(raw, allowed_ids, True)


_PRIVATE = re.compile(
    r"file:|[a-z]:[\\/]|\\\\|(?:^|[\s('\"\[=])(?:~|\.{1,2})?[/\\]\S|"
    r"/(?:users|home|private|var|tmp|volumes|api/v3/files)/|"
    r"확인 필요(?!\s*(?:표식|표시|라벨|스티커|도장)(?=\s|[을를이가은는에]|$))|이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|AI 초안",
    re.I,
)
# 사람이 직접 적은 기간 칸에만 적용한다. 끝의 연·월을 생략해도 날짜를 추정해서 채우지 않는다.
_MONTH = r"(?:0?[1-9]|1[0-2])"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_KO_MONTH = rf"{_MONTH}\s*월(?:\s*{_DAY}\s*일)?"
_DATE = rf"(?:19|20)\d{{2}}(?:\s*년(?:\s*{_KO_MONTH})?|[./-]{_MONTH}(?:[./-]{_DAY})?\.?)?"
_UNTIL = rf"(?:{_DATE}|{_KO_MONTH}|{_DAY}\s*일|현재|진행\s*중|재직\s*중)(?:\s*까지)?"
_CALENDAR = re.compile(
    rf"{_DATE}(?:\s*(?:[~～–—-]\s*(?:{_UNTIL})?|부터\s*(?:{_UNTIL}|[1-9]\d?\s*개월간)?|까지))?"
)
_COUNT = re.compile(
    r"절반|(?<![가-힣])(?:반으로|수십|수백|수천|수만|"
    r"(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무|서른|"
    r"[일이삼사오육칠팔구]?[십백천만억][일이삼사오육칠팔구십백천만억]*)\s*"
    r"(?:명|건|배|퍼센트|회|번|개월|시간|분|초|개|원)"
    r"(?=$|[^가-힣]|[이가은는을를로에씩당만도]|으로)|[일이삼사오육칠팔구]\s*퍼센트)"
)
_MEASUREMENT = re.compile(r"\d+(?:[.,]\d+)*\s*(?:[%‰]|[가-힣a-zA-Z]+)")


_SENTENCE = re.compile(r"(?<=[.!?。！？])\s+|[\r\n]+")
_READ_AGAIN = re.compile(r"(?<![가-힣])한\s?번(?=\s*(?:더|다시|에\s))")
_PRODUCT_VERSION = re.compile(r"(?<![가-힣\d.])[A-Za-z]{1,24}[-_]?\d+(?:\.\d+)*(?![\d%.‰]|\s*(?:건|명|배|회|원|시간|분|초|개|년|개월|번))")


# AI에게 문맥을 보일 때만 쓴다. 인원·기간·맡은 분량은 기록한 말 그대로 남기되
# 측정 결과, 추정, 공개 제한은 제외한다. 새 서류의 자동 채우기에는 적용하지 않는다.
_SCOPE_QUANTITY = re.compile(
    r"(?<![\d.,가-힣])(?:\d{1,3}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무)\s*"
    r"(?:개월|달|년|명|개|장|편|가지|주|번|차례)(?=$|[^가-힣]|[과와이가은는을를에의만도씩]|으로|동안|간|중)"
)
_MEASURED_OR_UNCERTAIN = re.compile(
    r"%|퍼센트|증가|감소|초과|절감|단축|향상|개선|달성|이용자 수|거래액|효율|매출|처리량|줄였|줄었|늘었|늘렸|"
    r"쯤|가량|대략|추정|기억이|모르겠|확실하지|정도|약\s*\d"
)


def safe_field(numbers, *, recorded_only=False):
    """서류와 모델에 옮길 수 있는 문구를 같은 기준으로 판단한다."""
    approved, withheld = set(), set()
    for row in numbers if isinstance(numbers, list) else []:
        if isinstance(row, dict):
            value = _text(row.get("value")).strip()
            if not value:
                continue
            if row.get("checked") == "확인됨" and row.get("public") == "그대로 써도 됨":
                approved.add(value)
            else:
                withheld.add(value)

    # 단위까지 그대로 확인된 표현만 허용한다. '2건'으로 '12건'을 허용하지 않는다.
    measures = [re.compile(r"(?<![\d.,])" + re.escape(v) + (r"(?![pP])" if v.endswith("%") else ""))
                for v in sorted(approved, key=len, reverse=True) if _MEASUREMENT.fullmatch(v)]

    # 한글 수와 같은 단위의 확인값은 해당 카드에서만 인정한다. 공개 제한이 우선이다.
    import fact_guard
    def unit_keys(values):
        return {key for val in values for readings in fact_guard.numbers(val) for key in readings if key[1]}

    blocked = unit_keys(withheld)
    allowed = unit_keys(approved) - blocked

    def restricted(text):
        if any(item in text for item in withheld):
            return True
        if blocked:
            hard, soft = fact_guard.numbers(text)
            if blocked.intersection(hard) or blocked.intersection(soft):
                return True
        return False

    def safe_sentence(text, keep_scope=False):
        if restricted(text):
            return False
        if recorded_only:
            return True
        probe = _READ_AGAIN.sub(" ", text)
        if keep_scope and not _MEASURED_OR_UNCERTAIN.search(text):
            probe = _SCOPE_QUANTITY.sub(" ", probe)
        if _COUNT.search(probe) or fact_guard.has_spelled_count(probe):
            hard, soft = fact_guard.numbers(probe)
            for key, word in {**hard, **soft}.items():
                if any(c.isnumeric() for c in word):
                    continue
                if key not in allowed:
                    return False
                probe = re.sub(r"(?<![가-힣])" + re.escape(word), " ", probe)
        for measure in measures:
            probe = measure.sub(" ", probe)
        probe = _PRODUCT_VERSION.sub(" ", probe)
        return not any(c.isnumeric() for c in probe) and not _COUNT.search(probe)

    def copy(value, calendar=False, sentences=False, keep_scope=False):
        text = _text(value)
        if _PRIVATE.search(unquote(text)) or text.strip() in placeholders.HINT_LINES:
            return ""
        if calendar and _CALENDAR.fullmatch(text.strip()):
            return "" if restricted(text) else text
        if safe_sentence(text, keep_scope):
            return text
        if sentences:
            # 수치만 삭제하면 의미가 달라진다. 수치가 든 문장 전체를 빼고 독립된 문장만 옮긴다.
            return " ".join(x.strip() for x in _SENTENCE.split(text) if x.strip() and safe_sentence(x, keep_scope))
        return ""

    return copy


def seed_entry(source: dict) -> dict:
    """명시적으로 고른 SourceItem의 대응하는 칸만 복사한다. 숫자 표 자체로 문장을 만들지 않는다."""
    if not isinstance(source, dict) or not _ID.fullmatch(_text(source.get("id"))):
        raise ValueError("출처를 먼저 선택해 주세요.")
    blocks = source.get("blocks")
    if not isinstance(blocks, dict):
        blocks = {}
    numbers = source.get("numbers") or []
    copy = safe_field(numbers)
    entry = dict.fromkeys(ENTRY_KEYS, "")
    entry["source_id"] = source["id"]
    entry["title"] = placeholders.source_title(copy(source.get("title")))
    entry["org"] = copy(source.get("org"))
    entry["period"] = copy(source.get("period"), calendar=True)
    for key in ("role", "context", "decision", "action", "tools"):
        entry[key] = copy(blocks.get(key), sentences=True)
    entry["result"] = copy(blocks.get("result_qual") or blocks.get("result"), sentences=True)
    # result_metric은 이관 때 자동 조립되기도 한다. 태그, 원문, 메모, 첨부 경로도 옮기지 않는다.
    link = _public_url(_text(blocks.get("link_url") or blocks.get("link")).strip())
    decoded = unquote(link.partition("://")[2])
    withheld = [_text(n.get("value")).strip() for n in numbers if isinstance(n, dict)
                and (n.get("checked") != "확인됨" or n.get("public") != "그대로 써도 됨")]
    if link and not _PRIVATE.search(decoded) and not any(v and v in decoded for v in withheld):
        entry["link"] = link
    return entry


def _norm_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def seed_omissions(source: dict, entry: dict = None) -> dict:
    """자동 채우기에서 원자료 일부가 빠진 칸과 사유 코드만 돌려준다. 가려진 글이나 숫자는 넣지 않는다."""
    if entry is None:
        entry = seed_entry(source)
    if not isinstance(source, dict) or not isinstance(entry, dict):
        return {"fields": [], "reasons": {}, "cleared": [], "partial": []}

    blocks = source.get("blocks")
    if not isinstance(blocks, dict):
        blocks = {}
    numbers = source.get("numbers") or []
    withheld = [
        _text(n.get("value")).strip()
        for n in numbers
        if isinstance(n, dict) and (n.get("checked") != "확인됨" or n.get("public") != "그대로 써도 됨")
    ]

    raw_fields = (
        ("title", _text(source.get("title")), "title"),
        ("org", _text(source.get("org")), "plain"),
        ("period", _text(source.get("period")), "calendar"),
        ("role", _text(blocks.get("role")), "sentences"),
        ("context", _text(blocks.get("context")), "sentences"),
        ("decision", _text(blocks.get("decision")), "sentences"),
        ("action", _text(blocks.get("action")), "sentences"),
        ("result", _text(blocks.get("result_qual") or blocks.get("result")), "sentences"),
        ("tools", _text(blocks.get("tools")), "sentences"),
        ("link", _text(blocks.get("link_url") or blocks.get("link")).strip(), "link"),
    )

    fields = []
    reasons = {}
    cleared = []
    partial = []

    for key, raw, mode in raw_fields:
        seeded = _text(entry.get(key))
        if mode == "title":
            base = placeholders.source_title(raw).strip()
            if not base or seeded.strip() == base:
                continue
        elif mode == "link":
            if not raw or seeded.strip() == raw:
                continue
        elif mode == "sentences":
            if not raw.strip() or _norm_ws(seeded) == _norm_ws(raw):
                continue
        else:
            if not raw.strip() or seeded.strip() == raw.strip():
                continue

        field_reasons = []
        if mode == "link":
            pub = _public_url(raw)
            if not pub:
                field_reasons.append("link")
            else:
                decoded = unquote(pub.partition("://")[2])
                if _PRIVATE.search(decoded):
                    field_reasons.append("private_or_hint")
                if any(v and v in decoded for v in withheld):
                    field_reasons.append("number")
        else:
            if _PRIVATE.search(unquote(raw)) or raw.strip() in placeholders.HINT_LINES:
                field_reasons.append("private_or_hint")
            else:
                has_num_signal = (
                    any(c.isnumeric() for c in raw)
                    or bool(_COUNT.search(raw))
                    or any(v and v in raw for v in withheld)
                )
                if not has_num_signal:
                    import fact_guard
                    has_num_signal = fact_guard.has_spelled_count(raw)
                field_reasons.append("number" if has_num_signal else "other")

        if not field_reasons:
            field_reasons.append("other")

        fields.append(key)
        reasons[key] = field_reasons
        if not seeded.strip():
            cleared.append(key)
        else:
            partial.append(key)

    return {"fields": fields, "reasons": reasons, "cleared": cleared, "partial": partial}


def seed_entry_with_notice(source: dict) -> dict:
    """11개 칸 entry와 별도 안내 메타(칸 이름·사유 코드)를 분리해 돌려준다."""
    entry = seed_entry(source)
    return {"entry": entry, "omitted": seed_omissions(source, entry)}


# 형식별로 내용을 조립하지 않는다. 각 묶음은 머리말 또는 사용자가 정한 순서의 경험 한 건이다.
class _Paragraph(NamedTuple):
    style: str
    text: str
    label: str = ""


_LABELS = {
    "career": (("role", "담당 역할"), ("context", "업무 배경"), ("decision", "선택과 이유"),
               ("action", "수행 업무"), ("result", "성과"), ("tools", "사용 기술"), ("link", "증빙")),
    "project": (("context", "문제와 배경"), ("role", "맡은 역할"), ("decision", "선택과 근거"),
                ("action", "직접 한 일"), ("result", "결과"), ("tools", "사용 기술"), ("link", "증빙")),
}


def _profile(db):
    settings = db.get_settings()
    raw = settings.get("profile") if isinstance(settings, dict) else None
    if not isinstance(raw, dict):
        return ""
    fields = [_text(raw.get(k)).strip() for k in ("name", "role", "contact")]
    fields.append(_public_url(_text(raw.get("link")).strip()))
    return "  ·  ".join(x for x in fields if x)


def _groups(output, profile=""):
    kind = output.get("kind")
    if not isinstance(kind, str) or kind not in _TITLES:
        raise ValueError("경력기술서나 프로젝트 정리를 선택해 주세요.")
    content = normalize_content(output.get("content"))
    header = [_Paragraph("Document", _TITLES[kind])]
    if profile:
        header.append(_Paragraph("Profile", profile))
    for key in ("headline", "summary"):
        if content[key].strip():
            header.append(_Paragraph(key.capitalize(), content[key]))
    groups = [header]
    for row in content["entries"]:
        group = []
        meta = ("period", "org") if kind == "career" else ("org", "period")
        line = "  ·  ".join(row[k] for k in meta if row[k].strip())
        title = _Paragraph("Entry", row["title"])
        info = _Paragraph("Period" if kind == "career" else "Meta", line)
        for p in ((info, title) if kind == "career" else (title, info)):
            if p.text.strip():
                group.append(p)
        for key, label in _LABELS[kind]:
            if not row[key].strip():
                continue
            style = {"result": "Outcome", "tools": "Detail", "link": "Link"}.get(key, "Body")
            if kind == "project" and key not in ("tools", "link"):
                group.append(_Paragraph("Label", label))
                group.append(_Paragraph(style, row[key]))
            else:
                group.append(_Paragraph(style, row[key], label))
        if group:
            groups.append(group)
    return groups


def render_record_text(target: dict, output: dict) -> str:
    """복사용 본문. 프로필, 지원처, 빈 항목이나 내부 번호는 넣지 않는다."""
    groups = _groups(output)
    groups[0] = groups[0][1:]  # 문서 종류는 인쇄용 표제다.
    return "\n\n".join("\n".join((p.label + "  " if p.label else "") + p.text for p in group)
                       for group in groups if group)


_INK, _BLUE, _MUTED, _RULE = "14243E", "214DA9", "41516A", "BCC8D8"


class _Style(NamedTuple):
    name: str
    size: float  # pt
    before: int
    color: str = _INK
    bold: bool = False
    keep_next: bool = False


_STYLES = {
    "Document": _Style("문서 제목", 21, 0, _INK, True, True),
    "Profile": _Style("프로필", 10, 5, _MUTED),
    "Headline": _Style("한 줄 소개", 14, 12, _BLUE, True, True),
    "Summary": _Style("요약", 11, 5),
    "Period": _Style("근무 기간과 소속", 10, 3, _BLUE, True, True),
    "Entry": _Style("경험 제목", 14, 2, _INK, True, True),
    "Meta": _Style("프로젝트 소속과 기간", 10, 2, _MUTED, False, True),
    "Label": _Style("항목 제목", 10, 7, _BLUE, True, True),
    "Body": _Style("본문", 10.5, 3),
    "Outcome": _Style("결과", 10.5, 3, _INK, True),
    "Detail": _Style("기술", 10, 5, _MUTED),
    "Link": _Style("증빙 주소", 10, 3, _BLUE),
}


def _css():
    rules = []
    for key, style in _STYLES.items():
        rules.append(".%s { font-size: %spt; margin-top: %dpt; color: #%s; font-weight: %s; %s }"
                     % (key, style.size, style.before, style.color, 700 if style.bold else 400,
                        "break-after: avoid;" if style.keep_next else ""))
    return """
@page {
  size: A4; margin: 17mm 19mm 18mm;
  @bottom-right { content: counter(page); font: 9pt sans-serif; color: #41516a; }
}
body {
  margin: 0 auto; max-width: 172mm; background: white; color: #14243e;
  font-family: "Pretendard Variable", "Apple SD Gothic Neo", "Malgun Gothic", "맑은 고딕", sans-serif;
  word-break: keep-all; overflow-wrap: anywhere; line-height: 1.55;
}
@media screen { body { padding: 17mm min(5vw, 19mm); } }
h1, h2, h3, p { margin: 0; white-space: pre-wrap; widows: 2; orphans: 2; }
h1 { letter-spacing: -.025em; padding-bottom: 6pt; border-bottom: 1.5pt solid #14243e; }
h2 { letter-spacing: -.015em; }
/* 한 쪽 안에 들어가는 항목은 제목과 본문을 함께 넘긴다.
   그보다 긴 항목은 브라우저가 문단 경계에서 나눌 수 있게 둔다. */
@media print { section.together { break-inside: avoid-page; } }
section > :first-child { margin-top: 14pt; border-top: .65pt solid #bcc8d8; padding-top: 8pt; }
section > :last-child { break-after: auto; }
.field { padding-left: 24mm; text-indent: -24mm; }
.field strong { display: inline-block; width: 24mm; text-indent: 0; font-size: 10pt; color: #214da9; }
.Link { word-break: break-all; }
""" + "\n".join(rules)


def _group_fits(group, available=694):
    """첫 쪽의 표제, 개행과 여백을 고려한다. 긴 항목은 문단을 따라 나눈다."""
    height = 22
    for paragraph in group:
        style = _STYLES[paragraph.style]
        width = 36 if paragraph.label else 42
        rows = sum(1 + max(0, len(line) - 1) // width for line in paragraph.text.split("\n"))
        height += style.before + 1.55 * style.size * rows
    return height <= available


def render_record_html(db, target: dict, output: dict) -> str:
    return _a4_html(_groups(output, _profile(db)))


def _a4_html(groups, *, keep_height=694):
    """표제와 본문을 같은 크기로 미리 보고 인쇄한다. 모든 사용자 입력은 글자로만 둔다."""
    provider = base_pdf or sys.modules.get("pdf_export")
    font = getattr(provider, "_font_css", None)
    font_css = font() if callable(font) else ""
    lines = [
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; """
        """style-src 'unsafe-inline'; font-src file: data:; base-uri 'none'">""",
        "<title>%s</title><style>%s\n%s</style></head><body>" % (html.escape(groups[0][0].text), font_css, _css()),
    ]
    for i, group in enumerate(groups):
        wrapper = "section" if i else "header"
        keep = i and _group_fits(group, keep_height)
        lines.append('<%s%s>' % (wrapper, ' class="together"' if keep else ''))
        for p in group:
            tag = {"Document": "h1", "Entry": "h2", "Label": "h3"}.get(p.style, "p")
            classes = p.style + (" field" if p.label else "")
            label = "<strong>%s</strong>" % html.escape(p.label) if p.label else ""
            lines.append('<%s class="%s">%s%s</%s>' % (tag, classes, label, html.escape(p.text), tag))
        lines.append("</%s>" % wrapper)
    lines.append("</body></html>")
    return "\n".join(lines)


# Word 문서는 표나 텍스트 상자 없이 문단과 내어쓰기로 구성한다.
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def _word_styles(latin="Calibri"):
    lines = [
        f'<w:styles xmlns:w="{_W}">',
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        f'<w:rFonts w:ascii="{latin}" w:hAnsi="{latin}" w:eastAsia="맑은 고딕" w:cs="{latin}"/>'
        '<w:lang w:val="en-US" w:eastAsia="ko-KR"/>'
        '</w:rPr></w:rPrDefault></w:docDefaults>',
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/><w:pPr>'
        '<w:widowControl/><w:wordWrap w:val="0"/><w:snapToGrid w:val="0"/>'
        '<w:spacing w:after="0" w:line="336" w:lineRule="atLeast"/><w:jc w:val="left"/>'
        '</w:pPr><w:rPr><w:sz w:val="21"/></w:rPr></w:style>',
    ]
    for key, style in _STYLES.items():
        lines.append(f'<w:style w:type="paragraph" w:styleId="{key}"><w:name w:val="{style.name}"/>'
                     '<w:basedOn w:val="Normal"/><w:next w:val="Body"/><w:qFormat/><w:pPr>')
        if style.keep_next:
            lines.append("<w:keepNext/>")
        if key == "Document":
            lines.append(f'<w:pBdr><w:bottom w:val="single" w:sz="12" w:space="6" w:color="{_INK}"/></w:pBdr>')
        # 한글 글꼴마다 달라지는 자동 배수 대신 최소 줄 높이를 포인트의 1/20로 지정한다.
        # 큰 글자로 고쳐 쓰거나 다른 글꼴이 섞일 때는 줄이 늘어날 수 있다.
        line = round(style.size * (29 if style.size >= 14 else 32))
        lines.append(f'<w:spacing w:line="{line}" w:lineRule="atLeast" '
                     f'w:before="{style.before * 20}" w:after="{160 if key == "Document" else 0}"/>')
        if key in ("Entry", "Label"):
            lines.append('<w:outlineLvl w:val="%d"/>' % (0 if key == "Entry" else 1))
        lines.append("</w:pPr><w:rPr>")
        if style.bold:
            lines.append("<w:b/>")
        lines.append(f'<w:color w:val="{style.color}"/><w:sz w:val="{int(2 * style.size)}"/>'
                     '</w:rPr></w:style>')
    lines.append("</w:styles>")
    return "".join(lines)


def _word_paragraph(p, first, last, keep=False):
    props = [f'<w:pStyle w:val="{p.style}"/>']
    if last:
        props.append('<w:keepNext w:val="0"/>')
    elif keep:
        props.append('<w:keepNext/>')
    if keep:
        props.append('<w:keepLines/>')
    if first:
        props.append(f'<w:pBdr><w:top w:val="single" w:sz="5" w:space="8" w:color="{_RULE}"/></w:pBdr>')
    if p.label:
        props.append('<w:tabs><w:tab w:val="left" w:pos="1361"/></w:tabs>')
    if first:
        props.append('<w:spacing w:before="400"/>')
    if p.label:
        props.append('<w:ind w:left="1361" w:hanging="1361"/>')
    lines = ["<w:p><w:pPr>", *props, "</w:pPr>"]
    if p.label:
        lines.append(f'<w:r><w:rPr><w:b/><w:color w:val="{_BLUE}"/><w:sz w:val="20"/></w:rPr>'
                     f'<w:t>{html.escape(p.label)}</w:t><w:tab/></w:r>')
    lines.append("<w:r>")
    for part in re.split(r"(\r\n?|\n|\t)", p.text):
        if part == "\t":
            lines.append("<w:tab/>")
        elif part in ("\r", "\n", "\r\n"):
            lines.append("<w:br/>")
        elif part:
            lines.append('<w:t xml:space="preserve">%s</w:t>' % html.escape(part))
    lines.append("</w:r></w:p>")
    return "".join(lines)


def _relationships(links):
    rows = [f'<Relationship Id="{rid}" Type="{_R}/{role}" Target="{path}"/>'
            for rid, role, path in links]
    return f'<Relationships xmlns="{_PKG}/relationships">' + "".join(rows) + "</Relationships>"


def render_record_docx(db, target: dict, output: dict) -> bytes:
    groups = _groups(output, _profile(db))
    parts = []
    for i, group in enumerate(groups):
        keep = i > 0 and _group_fits(group, 470 if i == 1 else 580)
        parts.extend(_word_paragraph(p, i > 0 and j == 0, j == len(group) - 1, keep)
                     for j, p in enumerate(group))
    return _word_package("".join(parts), _word_styles())


def _word_package(body, styles, numbering=None):
    """네 종류의 DOCX에 같은 A4 판형과 Word 호환 설정을 쓴다."""
    document = (
        f'<w:document xmlns:w="{_W}" xmlns:r="{_R}"><w:body>{body}'
        '<w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="964" w:right="1077" w:bottom="1020" w:left="1077" '
        'w:header="510" w:footer="510" w:gutter="0"/>'
        '</w:sectPr></w:body></w:document>'
    )
    footer = (
        f'<w:ftr xmlns:w="{_W}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr>'
        '<w:fldSimple w:instr="PAGE"><w:r><w:rPr>'
        f'<w:color w:val="{_MUTED}"/><w:sz w:val="18"/>'
        '</w:rPr><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>'
    )
    settings = (
        f'<w:settings xmlns:w="{_W}"><w:compat>'
        '<w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
        '</w:compat></w:settings>'
    )
    links = [("rId1", "styles", "styles.xml"), ("rId2", "footer", "footer1.xml"),
             ("rId4", "settings", "settings.xml")]
    overrides = {"document": "document.main", "styles": "styles", "footer1": "footer", "settings": "settings"}
    if numbering:
        links.append(("rId3", "numbering", "numbering.xml"))
        overrides["numbering"] = "numbering"
    types = (
        f'<Types xmlns="{_PKG}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + "".join(f'<Override PartName="/word/{name}.xml" ContentType="{_MIME}{kind}+xml"/>'
                  for name, kind in overrides.items()) + "</Types>"
    )
    parts = {
        "[Content_Types].xml": types,
        "_rels/.rels": _relationships([("rId1", "officeDocument", "word/document.xml")]),
        "word/document.xml": document,
        "word/styles.xml": styles,
        "word/footer1.xml": footer,
        "word/settings.xml": settings,
        "word/_rels/document.xml.rels": _relationships(links),
    }
    if numbering:
        parts["word/numbering.xml"] = numbering
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for path, part in parts.items():
            package.writestr(path, (_XML + part).encode("utf-8"))
    return buf.getvalue()
