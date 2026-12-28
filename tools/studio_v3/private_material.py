"""저장한 수치의 상태와 출처를 전송 사본에서만 확인한다."""
import re
import unicodedata
from collections import defaultdict

import fact_guard
from http_base import ApiError


_SENTENCE = re.compile(r"(?<=[.!?。！？])[^\S\r\n]+|[\r\n]+")
_WORDS = re.compile(r"[가-힣A-Za-z]")
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?\s*[a-z%‰가-힣]*", re.I)
_CURRENT_NOTE = (
    "이번 요청에 직접 적은 수치 중 공개 제한 또는 확인 전인 값은 질문의 맥락으로만 읽는다. "
    "답이나 초안에 되풀이하거나 사실·계산의 근거로 쓰지 않고, 공개 범위나 확인 상태도 바꾸지 않는다."
)


def status(row):
    if row.get("public") in ("쓰지 않음", "비율로만"):
        return "restricted"
    if row.get("checked") != "확인됨":
        return "unverified"
    return ""


def _normalized(text):
    return unicodedata.normalize("NFKC", text).casefold()


def _split(text):
    return [part.strip() for part in _SENTENCE.split(text) if part.strip()]


def _keys(text):
    normalized = unicodedata.normalize("NFKC", text).replace("퍼센트포인트", "%p").replace("퍼센트", "%")
    hard, soft = fact_guard.numbers(normalized)
    return {key for key in (*hard, *soft) if key[1]}


def _value_pattern(value):
    """정규화할 수 없는 단위와 단위 없이 따로 기록한 값도 숫자 경계를 지킨다."""
    value = _normalized(value).strip()
    parts = re.fullmatch(r"([\d,.]+)(?:\s*(\S+))?", value)
    if not parts:
        if not _NUMBER.search(value):
            return None
        literal = r"\s+".join(map(re.escape, value.split()))
        return re.compile(r"(?<![\d.,a-z_])" + literal + r"(?!\d|[.,]\d)")
    digits, unit = parts.groups()
    body = re.escape(digits)
    if unit:
        body += r"\s*" + re.escape(unit)
        if unit[-1].isascii() and unit[-1].isalpha() or unit == "%":
            body += r"(?![a-z])"
        elif unit in ("만", "억", "조", "천"):
            body += r"(?![\d원])"
    else:
        body += r"(?=(?:은|는|이|가|을|를|으로|라고|에서|이었|였다)|[\s.,!?]?$|[^\w\s%‰])"
    return re.compile(r"(?<![\d.,a-z_])" + body + r"(?!\d|[.,]\d)")


class _Value:
    def __init__(self, row):
        self.status = status(row)
        value = str(row.get("value") or "").strip()
        self.literal_value = re.sub(r"\s+", "", _normalized(value))
        self.keys = _keys(value)
        self.literal = _value_pattern(value)

    def matches(self, text, keys):
        return bool(self.keys & keys or (self.literal and self.literal.search(text)))

    def same_as(self, other):
        return bool(self.keys & other.keys) or self.literal_value == other.literal_value


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            if key not in ("id", "source_id", "scene_source_id"):
                yield from _strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _strings(child)


def references(output):
    content = output.get("content") or {}
    kind = output.get("kind")
    ids = [content.get("lead_source_id")]
    if kind == "cover":
        cited = content.get("cited_source_ids")
        if isinstance(cited, list):
            ids.extend(cited)
        plan = content.get("cover_plan")
        if isinstance(plan, dict):
            ids.append(plan.get("scene_source_id"))
    if kind == "resume":
        ids += (list(content.get("source_order") or ()) + list(content.get("excluded_source_ids") or ())
                + list(content.get("bullets_by_source") or ()) + list(content.get("legacy_bullets_by_source") or ()))
        snapshot = content.get("source_link_snapshot")
        if isinstance(snapshot, dict) and snapshot.get("target_id") == output.get("target_id"):
            ids.extend(snapshot.get("ids") or [])
    for key in ("slides", "entries"):
        ids += [row.get("source_id") for row in content.get(key) or [] if isinstance(row, dict)]
    return tuple(dict.fromkeys(sid for sid in ids if isinstance(sid, str) and sid))


def _signature(sentence):
    normalized = " ".join(_normalized(sentence).split()).strip(" .!?。！？")
    return normalized if len(_WORDS.findall(_NUMBER.sub("", normalized))) >= 8 else ""


def _referenced_fields(output):
    content = output.get("content") or {}
    for key in ("entries", "slides"):
        for row in content.get(key) or []:
            if isinstance(row, dict) and row.get("source_id"):
                yield (row["source_id"],), row
    source_bullets = content.get("bullets_by_source")
    if isinstance(source_bullets, dict):
        for sid, bullets in source_bullets.items():
            yield (sid,), bullets
    ids = references(output)
    if ids:
        yield ids, [content.get(key) for key in ("text", "headline", "summary", "title", "subtitle", "cover_plan")]


class Scope:
    """서류·칸의 참조가 먼저다. 출처가 없는 옛 복사본은 같은 문장으로 확인한다."""

    def __init__(self, db=None, target=None, output=None, *, ids=(), sources=()):
        target = target or {}
        self.db = db
        self.target = target
        self.output = output or {}
        self.ids = tuple(dict.fromkeys((*references(self.output), *ids)))
        self.related = tuple(dict.fromkeys((*(target.get("linked_source_ids") or ()),
                            *(sid for out in target.get("outputs") or [] for sid in references(out)))))
        self.sources = {source["id"]: source for source in sources}
        self.rows = {}
        self.copies = None

    def refresh(self):
        return Scope(self.db, self.target, self.output, ids=self.ids) if self.db else self

    def _source(self, sid):
        if sid not in self.sources:
            self.sources[sid] = self.db.get_source(sid) if self.db else None
        return self.sources[sid] or {}

    def _values(self, source):
        sid = source.get("id")
        if sid not in self.rows:
            self.rows[sid] = tuple(_Value(row) for row in source.get("numbers") or []
                                   if isinstance(row, dict) and row.get("value"))
        return self.rows[sid]

    def _copied(self):
        if self.copies is not None:
            return self.copies
        self.copies = defaultdict(set)
        def index(fields, rows):
            for value in _strings(fields):
                for sentence in _split(value):
                    if (signature := _signature(sentence)):
                        keys = _keys(sentence)
                        self.copies[signature].update(row for row in rows if row.matches(signature, keys))

        for source in self.db.list_sources() if self.db else self.sources.values():
            rows = [row for row in self._values(source) if row.status]
            if rows:
                index([source.get("title"), source.get("blocks")], rows)
        for out in self.target.get("outputs") or []:
            if out.get("id") != self.output.get("id"):
                for ids, fields in _referenced_fields(out):
                    rows = [row for sid in ids for row in self._values(self._source(sid)) if row.status]
                    if rows:
                        index(fields, rows)
        return self.copies

    def writing_direction(self, output, items):
        content = output.get("content") or {}
        if self.find(content.get("focus_line"), related=True):
            items.note("보여 줄 점은 공개 범위나 수치 확인이 필요해 이번에 보내지 않아요.")
            return dict(output, content=dict(content, focus_line=""))
        return output

    def company_strategy(self, target, items):
        intel = target.get("intel") or {}
        strategy = intel.get("strategy") or {}
        if self.find(strategy, related=True):
            items.note("기업 분석의 지원 전략은 공개 범위나 수치 확인이 필요해 이번에 보내지 않아요.")
            return dict(target, intel=dict(intel, strategy={}))
        return target

    def find(self, value, *, source_id=None, related=False, copied=True):
        kinds = set()
        primary = (source_id,) if source_id else self.ids
        exact = [row for sid in primary for row in self._values(self._source(sid))]
        wider = [row for sid in self.related if sid not in primary
                 for row in self._values(self._source(sid))] if related else ()
        for text in (part for field in _strings(value) for part in _split(field)):
            normalized = _normalized(text)
            keys = _keys(text)
            known = [row for row in exact if row.matches(normalized, keys)]
            kinds.update(row.status for row in known if row.status)
            attributed = [row for row in wider if row.status and row.matches(normalized, keys)]
            if copied and (keys or _NUMBER.search(normalized)):
                if (signature := _signature(text)):
                    attributed.extend(self._copied().get(signature, ()))
            kinds.update(row.status for row in attributed if not any(row.same_as(own) for own in known))
        return kinds

    def without(self, text, **where):
        """읽기 전용 전송 사본에 온전한 독립 문장만 남긴다."""
        if not isinstance(text, str) or not self.find(text, **where):
            return text
        return " ".join(part for part in _split(text) if not self.find(part, **where))

    def current_note(self, message):
        return _CURRENT_NOTE if self.find(message, related=True) else ""


def block(kinds, key, label):
    if not kinds:
        return
    cause = "공개할 수 없는 원수치" if "restricted" in kinds else "아직 확인하지 않은 수치"
    action = ("해당 칸을 직접 확인해 공개할 수 있는 표현으로 저장한 뒤 다시 요청해 주세요."
              if "restricted" in kinds else
              "해당 칸의 수치를 먼저 확인하거나 수치 없이 직접 정리한 뒤 다시 요청해 주세요.")
    if key == "source_card" and label == "가져온 원문":
        action = ("같은 문장이 있는 경험 카드의 공개 범위를 살펴보세요. 원문에서 해당 수치를 빼도 됩니다."
                  if "restricted" in kinds else
                  "이 원문에서 나눈 카드에도 같은 문장이 있다면 해당 카드의 ‘숫자와 근거’에서 수치를 확인해 주세요.")
    if key == "waiting_draft":
        action = "요청에 ‘저장한 글’이라고 적어 대상을 바꾸거나 새 초안을 요청해 주세요."
    if key == "cover_plan":
        action = "계획에서 해당 부분을 직접 확인해 정리한 뒤 다시 견줘 주세요."
    raise ApiError(409, "restricted_material", f"‘{label}’에 {cause}가 있어 이번 요청을 멈췄어요. {action}",
                   extra={"material": key, "material_label": label})
