"""로컬에서 읽는 이력서·포트폴리오 레퍼런스와 문서별 좋아요."""
import json
import math
import os
import re
import sqlite3
import threading
import unicodedata
from collections import Counter, OrderedDict
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import db as studio_db
import doc_reference_schema as schema
import lexicon
import reference_catalog
import reference_guard
from http_base import ApiError

DOC_CORPUS_ROOT = None
_REPO_ROOT = Path(__file__).resolve().parents[2]
_CACHE = OrderedDict()
_LOCK = threading.Lock()
_METADATA = ("title", "company", "role", "role_group", "career_evidence", "source", "source_name")
_BLUEPRINT_LISTS = ("section_order", "flow_slots", "project_slots", "steps")
_BLUEPRINT_NUMBERS = ("section_count", "avg_bullets_per_item", "avg_bullet_chars",
                      "slide_count_est", "avg_bullets_per_slide")
_BLUEPRINT_TEXT = ("page_estimate", "summary_line", "guidance")
_BLUEPRINT_CODES = {
    "impact_style": schema.IMPACT_STYLE_LABELS,
    "skill_format": schema.SKILL_FORMAT_LABELS,
    "density": schema.DENSITY_LABELS,
}
_RATINGS = ("", "like", "dislike", "skip")
_UNAVAILABLE = "참고 문서를 열 수 없어요. 다시 고르거나 선택을 해제해 주세요."


def line(value, limit=200):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).split())[:limit]


def valid_year(year):
    return isinstance(year, str) and (
        year in ("all", "before_2024", "before_ai") or re.fullmatch(r"[0-9]{4}", year) is not None
    )


def choice_key(choice):
    if not schema.is_docref_choice(choice):
        raise ApiError(400, "bad_reference", "목록에서 참고 문서를 다시 골라 주세요.")
    return schema.parse_choice(choice)[0]


def valid_record(row, kind):
    return (isinstance(row, dict) and row.get("kind") == kind
            and schema.key_kind(row.get("item_key")) == kind
            and row.get("pii_checked") is True and isinstance(row.get("blueprint"), dict))


def _blueprint(raw, kind):
    blueprint = {"kind": kind, "steps": [], "summary_line": ""}
    for key in _BLUEPRINT_LISTS:
        if isinstance(raw.get(key), list):
            blueprint[key] = [value for part in raw[key][:12] if (value := line(part, 120))]
    for key in _BLUEPRINT_NUMBERS:
        value = raw.get(key)
        if type(value) in (int, float) and 0 < value <= 1_000_000 and math.isfinite(value):
            blueprint[key] = value
    for key in _BLUEPRINT_TEXT:
        if value := line(raw.get(key), 500):
            blueprint[key] = value
    for key, labels in _BLUEPRINT_CODES.items():
        code = line(raw.get(key), 30)
        if code in labels:
            blueprint[key] = code
            blueprint[key + "_label"] = labels[code]
    return blueprint


def _sections(values):
    sections = []
    for value in values if isinstance(values, list) else ():
        if not isinstance(value, dict):
            continue
        row = {"heading": line(value.get("heading"))}
        for key in ("kind", "slot", "text"):
            if isinstance(value.get(key), str):
                row[key] = value[key]
        if type(value.get("slide_no")) is int:
            row["slide_no"] = value["slide_no"]
        if isinstance(value.get("bullets"), list):
            row["bullets"] = [part for part in value["bullets"] if isinstance(part, str)]
        sections.append(row)
    return sections


def _section_texts(sections):
    return (text for row in sections for text in (row.get("text", ""), *row.get("bullets", ())) if text)


def _section_prose(sections):
    return "\n".join(_section_texts(sections))


def _record(raw, kind):
    # 파일의 핵심 내용으로 판을 매기며, 화면과 AI에 보일 필드는 별도로 고른다.
    key = raw["item_key"]
    value = {name: line(raw.get(name)) for name in _METADATA}
    value["title"] = value["title"] or ("이력서" if kind == "resume" else "포트폴리오")
    level = line(raw.get("career_level"), 30)
    level = level if level in schema.CAREER_LEVELS else "common"
    layout = line(raw.get("layout_type"), 40)
    layout = layout if layout in schema.LAYOUTS_BY_KIND[kind] else ""
    year = raw.get("year")
    if isinstance(year, str) and re.fullmatch(r"[0-9]{4}", year):
        year = int(year)
    year = year if type(year) is int and 0 < year <= 9999 else 0
    body = raw.get("body") if isinstance(raw.get("body"), str) else ""
    sections = _sections(raw.get("sections"))
    preview = line(body, 180) or line(_section_prose(sections), 180)
    value.update(item_key=key, kind=kind, choice=schema.make_choice(key, schema.revision(raw)),
                 career_level=level, career_level_label=schema.CAREER_LEVELS[level],
                 layout_type=layout, layout_label=schema.layout_label(kind, layout),
                 year=year, pii_checked=True, blueprint=_blueprint(raw["blueprint"], kind),
                 body=body, sections=sections, preview=preview)
    return value


def _scan(path, kind, stamp):
    by_key = {}
    try:
        with path.open("rb") as stream:
            if reference_catalog._stat_key(os.fstat(stream.fileno())) != stamp:
                return None
            for raw in stream:
                row = reference_catalog._decode(raw)
                if valid_record(row, kind):
                    try:
                        # Surrogate가 들어간 행은 JSONL 디코딩에 성공해도 응답으로 내보낼 수 없다.
                        item = _record(row, kind)
                        json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf-8")
                    except (ValueError, RecursionError):
                        continue
                    by_key.setdefault(item["item_key"], item)
            if reference_catalog._stat_key(os.fstat(stream.fileno())) == stamp:
                return by_key
    except OSError:
        pass
    return None


def _roots(db):
    if DOC_CORPUS_ROOT is not None:
        yield Path(DOC_CORPUS_ROOT).resolve()
        return
    import style_corpus
    import style_pack
    default_root = Path(style_corpus._DEFAULT_LK_PATH).parents[2].resolve()
    env_base = os.environ.get("JASO_STUDIO_BASE")
    if env_base:
        base_root = Path(env_base).resolve()
    elif _REPO_ROOT != Path(__file__).resolve().parents[2]:
        base_root = Path(_REPO_ROOT).resolve()
    else:
        base_root = default_root
    if style_corpus.LK_PATH != style_corpus._DEFAULT_LK_PATH:
        yield Path(style_corpus.LK_PATH).parents[2].resolve()
        if db is not None and (root := style_pack.installed_root(db)):
            yield root
        return
    if db is not None:
        yield Path(db.root).resolve()
    yield base_root
    if db is not None and (root := style_pack.installed_root(db)):
        yield root


def _catalog(db, kind):
    for root in _roots(db):
        path = root / schema.CORPUS_DIR / schema.DOC_FILENAMES[kind]
        stamp = reference_catalog._stamp(path)
        if stamp is None:
            continue
        with _LOCK:
            cached = _CACHE.get(path)
            if cached and cached[0] == stamp:
                _CACHE.move_to_end(path)
                return cached[1]
            if (items := _scan(path, kind, stamp)) is not None:
                _CACHE[path] = stamp, items
                _CACHE.move_to_end(path)
                if len(_CACHE) > 8:
                    _CACHE.popitem(last=False)
                return items
    return {}


def counts(db):
    return {kind: len(_catalog(db, kind)) for kind in schema.DOC_KINDS}


def warm(db):
    return counts(db)


def _review_revision(row):
    meta = studio_db._safe_json_loads(row["meta_json"], {})
    return meta.get("reference_revision") if isinstance(meta, dict) else None


def _rating_on_revision(row, choice):
    prior = _review_revision(row)
    rating = row["rating"] or ""
    return rating if rating in _RATINGS and (not prior or prior == schema.parse_choice(choice)[1]) else ""


def _ratings(db, catalog):
    # 조회에서 저널 설정을 바꾸거나 새 문체 DB를 만들지 않는다.
    try:
        uri = Path(db.db_path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT item_key, rating, meta_json FROM corpus_rlhf "
                                "WHERE item_key LIKE 'DR_%' OR item_key LIKE 'DP_%'")
            return {row["item_key"]: _rating_on_revision(row, item["choice"])
                    for row in rows if (item := catalog.get(row["item_key"]))}
    except sqlite3.Error:
        return {}


def _year_matches(year, wanted):
    if wanted == "before_2024":
        return 0 < year <= 2023
    if wanted == "before_ai":
        return 0 < year <= 2022
    return wanted == "all" or (year != 0 and int(wanted) == year)


def _facets(kind, items):
    levels = Counter(item["career_level"] for item in items)
    groups = Counter(item["role_group"] for item in items if item["role_group"])
    layouts = Counter(item["layout_type"] for item in items)
    return {
        "levels": {level: levels[level] for level in schema.CAREER_LEVELS},
        "role_groups": [{"name": group, "count": groups[group]} for group in sorted(groups)],
        "layouts": [{"id": key, "label": label, "count": layouts[key]}
                    for key, label in schema.LAYOUTS_BY_KIND[kind].items() if layouts[key]],
    }


def _summary(item, rating, reasons=()):
    return dict({key: value for key, value in item.items() if key not in ("body", "sections")},
                rating=rating, match_reasons=list(reasons))


def list_items(db, *, kind, career_level="", role_group="", role="", company="", layout="", year="all",
               term="", liked=False, page=1, size=12):
    if (kind not in schema.DOC_KINDS
            or any(not isinstance(v, str) for v in (career_level, role_group, role, company, layout, term))
            or career_level not in ("", "all", *schema.CAREER_LEVELS)
            or (layout and layout not in schema.LAYOUTS_BY_KIND[kind])
            or not valid_year(year) or type(liked) is not bool or type(page) is not int or type(size) is not int):
        raise ApiError(400, "bad_request", "찾을 참고 문서의 조건을 확인해 주세요.")
    page, size = max(1, page), max(1, min(24, size))
    catalog = _catalog(db, kind)
    ratings = _ratings(db, catalog)
    normalized_role = line(role).casefold()
    group = line(role_group).casefold()
    implied_group = studio_db.classify_job_group(role).casefold() if role else ""
    company_key = lexicon.company_key(line(company, 120))
    company_identity = lru_cache(maxsize=256)(reference_catalog.company_identity)
    name, _, industry, _ = company_identity(company) if company_key else ("", "", "", "")
    aliases = {company_key, lexicon.company_key(name)}
    search = line(term, 160).casefold().split()
    ranked = []
    for key, item in catalog.items():
        rating = ratings.get(key, "")
        level = item["career_level"]
        item_group = item["role_group"].casefold()
        if (career_level not in ("", "all", level) or (group and group != item_group)
                or (layout and layout != item["layout_type"]) or (liked and rating != "like")
                or not _year_matches(item["year"], year)):
            continue
        if search:
            searchable = line(" ".join([*(item[field] for field in _METADATA), item["body"],
                                       _section_prose(item["sections"]),
                                       item["blueprint"]["summary_line"]]), 256_000).casefold()
            if not all(word in searchable for word in search):
                continue
        item_role = item["role"].casefold()
        same_company = same_industry = False
        if company_key and item["company"]:
            other, _, other_industry, _ = company_identity(item["company"])
            same_company = bool(aliases & {lexicon.company_key(item["company"]), lexicon.company_key(other)})
            same_industry = bool(industry and industry == other_industry)
        matches = (
            (career_level == level == "entry", 8, "신입 맞춤"),
            (career_level == level == "experienced", 8, "경력 맞춤"),
            (bool(item_group) and (item_group == group or item_group == implied_group != "기타"), 4, "같은 직무군"),
            (bool(normalized_role and item_role) and
             (normalized_role in item_role or item_role in normalized_role), 8, "직무 일치"),
            (0 < item["year"] <= 2023, 1, "2024년 이전"),
            (same_company or same_industry, 10 if same_company else 5, "같은 회사/업종"),
        )
        score = sum(weight for match, weight, _ in matches if match)
        reasons = [label for match, _, label in matches if match]
        ranked.append((score, item["year"], key, rating, reasons))
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2]))
    start = (page - 1) * size
    return {
        "kind": kind, "total": len(ranked), "corpus_total": len(catalog),
        "page": page, "size": size, "has_more": start + size < len(ranked),
        "facets": _facets(kind, catalog.values()),
        "items": [_summary(catalog[key], rating, reasons) for _, _, key, rating, reasons in ranked[start:start + size]],
    }


def get_item(db, key, *, expected_choice=""):
    if not schema.is_docref_key(key):
        raise ApiError(400, "bad_reference", "목록에서 읽을 참고 문서를 선택해 주세요.")
    item = _catalog(db, schema.key_kind(key)).get(key) if db is not None else None
    if item is None:
        raise ApiError(409, "reference_unavailable", _UNAVAILABLE)
    if expected_choice and item["choice"] != expected_choice:
        raise ApiError(409, "reference_changed", "선택한 참고 문서가 달라졌어요. 다시 읽고 골라 주세요.")
    return item


def detail(db, key, expected_choice=""):
    item = get_item(db, key, expected_choice=expected_choice)
    source = item["source_name"]
    if not source or re.search(r"(?i)://|www\.|[\w-]+\.[a-z]{2,}(?:\b|/)", source):
        source = "공개 자료"
    note = " · ".join(filter(None, (source, f"{item['year']}년" if item["year"] else "")))
    return dict(item, rating=_ratings(db, {key: item}).get(key, ""),
                match_reasons=[], blueprint_text=schema.format_blueprint_prompt(item), source_note=note)


def check_structure(item, text):
    """구조 칸에 실수로 들어간 원문·연락처도 AI 경계에서 검사한다."""
    body = item.get("body") or ""
    sections = tuple(_section_texts(item.get("sections") or []))
    try:
        if (reference_guard.contact(body) or reference_guard.contact("\n".join(sections))
                or reference_guard.contact(text)):
            raise reference_guard.ReferenceGuardError()
        copied = any(reference_guard.copied(part, text) for part in (body, *sections) if part)
    except reference_guard.ReferenceGuardError:
        raise ApiError(409, "reference_contact",
                       "참고 문서의 개인정보를 확인할 수 없어요. 다른 문서를 골라 주세요.") from None
    if copied:
        raise ApiError(409, "reference_unavailable",
                       "참고 문서의 구성에 원문이 섞여 있어요. 다른 문서를 골라 주세요.")


def rate(db, request):
    if (not isinstance(request, dict) or type(request.get("liked")) is not bool
            or request.get("expected_rating") not in _RATINGS):
        raise ApiError(400, "bad_request", "평가할 참고 문서를 다시 선택해 주세요.")
    choice = request.get("choice")
    key = choice_key(choice)
    get_item(db, key, expected_choice=choice)
    value = "like" if request["liked"] else ""
    revision = schema.parse_choice(choice)[1]
    with db._write_transaction(), db._connect() as conn:
        saved = conn.execute("SELECT rating,note,highlights_json,meta_json FROM corpus_rlhf WHERE item_key=?", (key,)).fetchone()
        previous = _rating_on_revision(saved, choice) if saved else ""
        has_notes = saved and (saved["note"] or saved["highlights_json"] != "[]")
        prior = _review_revision(saved) if saved else None
        if has_notes and prior and prior != revision:
            raise ApiError(409, "replaced_review", "같은 자리에 있던 예전 문서의 메모가 있어요. 평가는 바꾸지 않았어요.")
        if previous == value:
            return {"rating": value}
        if previous != request["expected_rating"] or (not value and previous != "like"):
            raise ApiError(409, "changed_rating", "다른 창에서 평가가 바뀌었어요. 문서를 다시 열어 확인해 주세요.")
        if not value and not has_notes:
            conn.execute("DELETE FROM corpus_rlhf WHERE item_key=?", (key,))
        else:
            meta = json.dumps({"reference_revision": revision})
            conn.execute(
                "INSERT INTO corpus_rlhf (item_key,rating,meta_json,updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT(item_key) DO UPDATE SET rating=excluded.rating,meta_json=excluded.meta_json,updated_at=excluded.updated_at",
                (key, value, meta, studio_db.now_iso()))
    return {"rating": value}
