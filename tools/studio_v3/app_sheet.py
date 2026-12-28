#!/usr/bin/env python3
"""L-149 지원서 한 장: 한 지원할 곳의 모든 자소서 문항 점검(글자 수 · 다른 회사 이름 · 중복/지운 소스)."""
import pathlib
import re
import sys
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import charcount  # noqa: E402
import lexicon as jaso_lexicon  # noqa: E402

BLANK_COMPANIES = {"", "새 기업", "회사 미정"}
BLANK_TITLES = {"", "새 항목", "새 문항"}

_LEGAL_RE = re.compile(
    r"(?:\(주\)|（주）|㈜|\(株\)|주식회사|\(유\)|（유）|유한책임회사|유한회사|"
    r"\(사\)|（사）|사단법인|\(재\)|（재）|재단법인|\(합\)|（합）|합자회사|합명회사|"
    r"(?<![A-Za-z0-9])Co\.?\s*,?\s*(?:Ltd|Limited)\.?(?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])(?:Inc|Corp|Corporation|Ltd|Limited|LLC|L\.L\.C|PLC|P\.L\.C|GmbH|K\.K)\.?(?![A-Za-z0-9]))",
    re.IGNORECASE,
)
_BILINGUAL_PAREN_RE = re.compile(r"^([^()（）]{2,80}?)[（(]([^()（）]{2,80})[)）]$")
_BILINGUAL_SLASH_RE = re.compile(r"^([^/]{2,80}?)\s*/\s*([^/]{2,80})$")
_EDGE_PUNCT_RE = re.compile(r"^[\s,·.\-_/|]+|[\s,·.\-_/|]+$")
_HAS_HANGUL_RE = re.compile(r"[가-힣]")
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_COMPACT_KEY_RE = re.compile(r"[^0-9A-Za-z가-힣]")

_GENERIC_COMPANIES = frozenset({
    "미상", "미정", "기타", "비공개", "익명", "무명", "알수없음",
    "대기업", "중견기업", "중소기업", "스타트업", "공기업", "공공기관", "외국계", "외국계기업",
    "회사", "기업", "법인", "그룹", "지주", "지주사", "자회사", "계열사",
    "연구소", "연구원", "센터", "사업부", "사업소", "본부", "지사", "지점", "공장",
    "은행", "증권", "보험", "카드", "병원", "학교", "대학교", "대학", "대학원", "학원",
    "협회", "재단", "공사", "공단", "기관", "단체", "조합", "청", "부처",
    "제조업", "금융권", "서비스업", "유통업", "건설업",
})
_GENERIC_ASCII = frozenset({
    "company", "corp", "corporation", "group", "holdings", "global", "korea",
    "tech", "data", "soft", "labs", "bank", "team", "core", "line", "plus",
    "next", "work", "life", "auto", "home", "care", "info", "news", "post",
    "cloud", "smart", "studio", "center", "system", "systems", "service",
    "services", "solution", "solutions", "network", "networks", "digital",
    "mobile", "energy", "motors", "finance", "capital", "partners", "ventures",
    "media", "design", "agency", "office", "market", "medical", "software",
    "hardware", "platform", "security", "research", "consulting", "engineering",
})

_LEX_CACHE = None


def _get_lexicon():
    global _LEX_CACHE
    if _LEX_CACHE is None:
        _LEX_CACHE = jaso_lexicon.Lexicon(ROOT / "방법" / "사전")
    return _LEX_CACHE


def _is_known_company(name: str) -> bool:
    return bool(isinstance(name, str) and name.strip() and name.strip() not in BLANK_COMPANIES)


def _is_blank_title(title: str) -> bool:
    return not isinstance(title, str) or title.strip() in BLANK_TITLES


def _strip_legal(name: str) -> str:
    """법인 표기와 양끝 구두점을 뗀다. 한영 괄호·슬래시는 유지한다."""
    s = unicodedata.normalize("NFKC", jaso_lexicon._clean(name)).strip()
    s = _LEGAL_RE.sub(" ", s)
    s = re.sub(r"\(\s*\)|（\s*）", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return _EDGE_PUNCT_RE.sub("", s).strip()


def _compact_key(name: str) -> str:
    return _COMPACT_KEY_RE.sub("", _strip_legal(name)).upper()


def _name_variants(name: str) -> list:
    """법인 표기를 뗀 본명과 한영 병기(괄호·슬래시) 조각을 순서대로 돌려준다."""
    cleaned = _strip_legal(name)
    if not cleaned:
        return []
    out = []

    def add(v: str):
        v = _EDGE_PUNCT_RE.sub("", re.sub(r"\s+", " ", v)).strip()
        if v and v not in out:
            out.append(v)

    pair = _BILINGUAL_PAREN_RE.fullmatch(cleaned) or _BILINGUAL_SLASH_RE.fullmatch(cleaned)
    if pair:
        left, right = _strip_legal(pair.group(1)), _strip_legal(pair.group(2))
        if left and right and bool(_HAS_HANGUL_RE.search(left)) != bool(_HAS_HANGUL_RE.search(right)):
            add(left)
            add(right)
            return out

    outer = jaso_lexicon.PAREN_RE.sub(" ", cleaned)
    add(outer)
    if cleaned != outer:
        add(cleaned)
    return out


def _lookup_company(lex, name: str):
    if not _is_known_company(name):
        return None
    hit = lex.company(name)
    if hit is not None:
        return hit
    for v in _name_variants(name):
        hit = lex.company(v)
        if hit is not None:
            return hit
    return None


def _company_keys(name: str, entry=None) -> set:
    keys = set()
    for raw in [name, *_name_variants(name)]:
        k = _compact_key(raw)
        if k:
            keys.add(k)
        ck = jaso_lexicon.company_key(raw)
        if ck:
            keys.add(ck)
    if entry is not None:
        for raw in [entry.get("name"), *(entry.get("aliases") or [])]:
            if isinstance(raw, str) and raw.strip():
                k = _compact_key(raw)
                if k:
                    keys.add(k)
                ck = jaso_lexicon.company_key(raw)
                if ck:
                    keys.add(ck)
    return keys


def _is_same_company(name: str, co: str, lex, me=None, entry=None) -> bool:
    if not co or not _is_known_company(name):
        return False
    e = entry if entry is not None else _lookup_company(lex, name)
    if me is not None and e is not None and e["name"] == me["name"]:
        return True
    return bool(_company_keys(name, e) & _company_keys(co, me))


def _plain_word_keys(lex) -> set:
    return {jaso_lexicon.company_key(it["word"]) for it in lex.load("회사").get("plain_words") or []}


def _is_safe_reference_term(term: str, plain_keys: set) -> bool:
    """사전 밖 참고 회사명에서 모호한 짧은 이름과 일반 분류어를 거른다."""
    t = _EDGE_PUNCT_RE.sub("", re.sub(r"\s+", " ", jaso_lexicon._clean(term))).strip()
    if not t or t in BLANK_COMPANIES:
        return False
    key = _compact_key(t)
    if not key or jaso_lexicon.company_key(t) in plain_keys or key in plain_keys:
        return False
    if key in _GENERIC_COMPANIES or t in _GENERIC_COMPANIES or key.lower() in _GENERIC_ASCII:
        return False
    if _HAS_HANGUL_RE.search(t):
        return len(key) >= 3
    letters = len(_ASCII_LETTER_RE.findall(key))
    return letters >= 2 and len(key) >= 4


def _reference_search_plan(ref_company: str, co: str, lex, me):
    """참고 글 회사명 하나에서 검색 후보와 사전 항목 연결을 만든다."""
    if not _is_known_company(ref_company):
        return [], [], None
    ref_entry = _lookup_company(lex, ref_company)
    if co and _is_same_company(ref_company, co, lex, me, ref_entry):
        return [], [], None

    plain_keys = _plain_word_keys(lex)
    co_keys = _company_keys(co, me) if co else set()
    extra_terms = []
    dict_fallback_terms = []

    def add_extra(term: str):
        if term not in extra_terms and not (_company_keys(term) & co_keys):
            extra_terms.append(term)

    for variant in _name_variants(ref_company):
        if co and _is_same_company(variant, co, lex, me):
            continue
        v_entry = _lookup_company(lex, variant)
        if v_entry is not None:
            # 사전 match 정규식으로만 잡히는 표기(예: KIA)는 aliases에 없으면 company_mentions가 건너뛴다.
            known_forms = {_compact_key(x) for x in [v_entry["name"], *(v_entry.get("aliases") or [])]}
            vkey = _compact_key(variant)
            if (len(vkey) >= 2 and vkey not in known_forms
                    and jaso_lexicon.company_key(variant) not in plain_keys
                    and variant not in dict_fallback_terms):
                dict_fallback_terms.append(variant)
            continue
        if _is_safe_reference_term(variant, plain_keys):
            add_extra(variant)
            if _HAS_HANGUL_RE.search(variant) and " " in variant:
                collapsed = variant.replace(" ", "")
                if _is_safe_reference_term(collapsed, plain_keys):
                    add_extra(collapsed)

    return extra_terms, dict_fallback_terms, ref_entry


def _find_dict_fallback_mention(text: str, terms: list, lex, entry: dict):
    """사전 aliases에 없지만 match로 같은 회사에 닿는 참고 회사명(예: KIA)을 경계·not 규칙으로 찾는다."""
    if not text or not terms or entry is None:
        return None
    _, nots = lex._mention_index()
    low = text.lower()
    barred = []
    for word, target in nots:
        w = word.lower()
        pos = low.find(w)
        while pos >= 0:
            barred.append((pos, pos + len(w), target))
            pos = low.find(w, pos + 1)
    for term in sorted(terms, key=len, reverse=True):
        w = term.lower()
        tail_ascii = bool(re.match(r"[0-9a-z]", w[-1]))
        pos = low.find(w)
        while pos >= 0:
            end = pos + len(w)
            before = low[pos - 1] if pos > 0 else ""
            after = low[end] if end < len(low) else ""
            ok = not re.match(r"[0-9a-z가-힣]", before) and not (tail_ascii and re.match(r"[0-9a-z]", after))
            no = any(a <= pos and end <= b and (g is None or g == entry["group"] or g == entry["name"])
                     for a, b, g in barred)
            if ok and not no:
                return {"text": text[pos:end], "name": entry["name"]}
            pos = low.find(w, pos + 1)
    return None


def _selected_reference_company(db, pick, item_cache: dict) -> str:
    """실제 선택한 자소서 참고 글의 판이 현재 원문과 일치할 때만 회사명 하나를 꺼낸다."""
    if not isinstance(pick, str) or not pick.strip():
        return ""
    import reference_catalog
    import reference_choice

    try:
        token = reference_choice.clean(pick)
    except ValueError:
        return ""
    if not token:
        return ""
    key = token.split("@", 1)[0]
    if key not in item_cache:
        try:
            item = reference_catalog.get_item(db, key)
        except (OSError, KeyError, ValueError, RuntimeError):
            item = None
        item_cache[key] = item if isinstance(item, dict) else None
    item = item_cache[key]
    if not item or not item.get("answer") or item.get("item_key") != key:
        return ""
    try:
        current = key + "@" + reference_choice.revision(item)
    except (TypeError, ValueError):
        return ""
    if current != token:
        return ""
    name = item.get("company")
    return name.strip() if isinstance(name, str) and name.strip() else ""


def check_company_names(text: str, company: str, extra_companies: list, *, reference_company: str = "") -> dict:
    """글 속의 회사 이름을 이 지원할 곳의 회사 이름과 견준다.

    - 회사 사전(방법/사전/회사.json)의 name · aliases (plain_words 제외)
    - 사용자가 만든 다른 지원할 곳의 이름(extra_companies)
    - 현재 문항이 선택한 자소서 참고 글의 회사명(reference_company, 선택 시)
    """
    lex = _get_lexicon()
    co = company.strip() if _is_known_company(company) else None
    me = _lookup_company(lex, co) if co else None

    extras = []
    for raw in extra_companies or []:
        if _is_known_company(raw):
            extras.append(raw.strip())
    if co:
        extras.append(co)
        for v in _name_variants(co):
            if v not in extras:
                extras.append(v)

    ref_extra, ref_dict_terms, ref_entry = (
        _reference_search_plan(reference_company, co, lex, me) if reference_company else ([], [], None)
    )
    ref_extra_keys = {_compact_key(t) for t in ref_extra}
    for term in ref_extra:
        if term not in extras:
            extras.append(term)

    mentions = lex.company_mentions(text or "", extras)
    if ref_dict_terms and ref_entry is not None and not any(m["name"] == ref_entry["name"] for m in mentions):
        fallback = _find_dict_fallback_mention(text or "", ref_dict_terms, lex, ref_entry)
        if fallback is not None:
            mentions.append(fallback)

    same, kin, other = [], [], []
    seen_buckets = {"same": set(), "kin": set(), "other": set()}
    ref_dedup_key = ("ref", _compact_key(reference_company)) if reference_company else None

    for m in mentions:
        e = _lookup_company(lex, m["name"])
        if e is None and ref_entry is not None and _compact_key(m["name"]) in ref_extra_keys:
            e = ref_entry
        if co and _is_same_company(m["name"], co, lex, me, e):
            bucket = "same"
            dest = same
        elif me is not None and e is not None and me.get("group") and e.get("group") == me["group"]:
            bucket = "kin"
            dest = kin
        else:
            bucket = "other"
            dest = other
        if e is not None:
            dedup = ("dict", e["name"])
        elif ref_dedup_key and _compact_key(m["name"]) in ref_extra_keys:
            dedup = ref_dedup_key
        else:
            dedup = ("raw", _compact_key(m["name"]) or m["name"])
        if dedup not in seen_buckets[bucket]:
            seen_buckets[bucket].add(dedup)
            dest.append(m["text"])

    return {
        "company": co,
        "same": same,
        "kin": kin,
        "other": other,
    }


def _trashed_source_titles(db) -> dict:
    """휴지통에 남아 있는 지운 소스의 번호 → {title, bundle_id} 사전을 만든다."""
    out = {}
    for item in db.list_trash():
        if item["kind"] == "source":
            out.setdefault(item["original_id"], {
                "title": item["title"],
                "bundle_id": item["bundle_id"],
            })
    return out


def build_app_sheet(db, target_id: str) -> dict:
    """지원할 곳 하나의 모든 자소서 문항을 한 장 요약으로 묶어 돌려준다."""
    det = db.get_target_detail(target_id)
    if not det:
        raise KeyError("지원할 곳을 찾을 수 없어요.")

    company = str(det.get("company") or "").strip()
    company_known = _is_known_company(company)

    # 사용자가 만든 다른 지원할 곳의 회사 이름 목록
    all_targets = db.list_targets()
    extra_companies = []
    for t in all_targets:
        if t.get("id") == target_id:
            continue
        cn = str(t.get("company") or "").strip()
        if _is_known_company(cn):
            extra_companies.append(cn)

    # 복구가 두 목록 사이에 끼어들면 옛 소스 목록과 새 휴지통 목록이 섞일 수 있다.
    with db._lock:
        all_sources = {s["id"]: s for s in db.list_sources()}
        trashed_sources = _trashed_source_titles(db)

    covers = [o for o in (det.get("outputs") or []) if o.get("kind") == "cover"]
    covers.sort(key=lambda o: o.get("sort_order", 0))      # 같은 값은 받은 차례(db.get_target_detail)

    items = []
    source_usage = {}
    ref_item_cache = {}
    filled_count = 0
    over_count = 0
    empty_count = 0
    other_company_question_count = 0
    total_chars_with_space = 0

    for idx, cov in enumerate(covers, 1):
        content = cov.get("content") if isinstance(cov.get("content"), dict) else {}
        text = str(content.get("text") or "")
        title = str(cov.get("title") or "").strip()
        title_blank = _is_blank_title(title)
        limit_chars = cov.get("limit_chars")
        limit_num = int(limit_chars) if isinstance(limit_chars, int) and limit_chars > 0 else None
        count_rule = str(cov.get("count_rule") or "공백 포함")

        chars_with_space = len(text)
        chars_no_space = len(re.sub(r"\s+", "", text))
        total_chars_with_space += chars_with_space

        effective_chars = charcount.count(text, count_rule)
        over_chars = max(0, effective_chars - limit_num) if limit_num else 0

        if chars_with_space == 0:
            status = "empty"
            empty_count += 1
        elif over_chars > 0:
            status = "over"
            filled_count += 1
            over_count += 1
        else:
            status = "ok"
            filled_count += 1

        ref_company = ""
        if company_known and text.strip():
            ref_company = _selected_reference_company(db, content.get("reference_pick"), ref_item_cache)
        cc = check_company_names(
            text,
            company if company_known else "",
            extra_companies,
            reference_company=ref_company,
        )
        has_other_company = bool(company_known and cc["other"])
        has_kin_company = bool(company_known and cc["kin"])
        if has_other_company:
            other_company_question_count += 1

        raw_cited = content.get("cited_source_ids") if isinstance(content.get("cited_source_ids"), list) else []
        cited_sources = []
        has_deleted_source = False
        seen_cid = set()
        for sid in raw_cited:
            sid_str = str(sid or "").strip()
            if not sid_str or sid_str in seen_cid:
                continue
            seen_cid.add(sid_str)
            live = all_sources.get(sid_str)
            if live:
                cited_sources.append({
                    "id": sid_str,
                    "title": live.get("title") or "이름 없는 소스",
                    "deleted": False,
                    "trash_bundle_id": None,
                })
                source_usage.setdefault(sid_str, []).append(idx)
            else:
                has_deleted_source = True
                tr = trashed_sources.get(sid_str) or {}
                cited_sources.append({
                    "id": sid_str,
                    "title": tr.get("title") or "",
                    "deleted": True,
                    "trash_bundle_id": tr.get("bundle_id"),
                })

        issues = []
        if has_other_company:
            issues.append("다른 회사 이름: %s" % ", ".join(cc["other"]))
        if over_chars > 0:
            issues.append("글자 수 %d%s 넘음" % (over_chars, charcount.unit(count_rule)))
        if has_deleted_source:
            issues.append("지운 소스 참조")
        if title_blank:
            issues.append("문항 제목 비어 있음")

        notes = [str(x) for x in content.get("interview_watchouts") or [] if str(x).strip()]
        items.append({
            **({"interview_notes": notes} if notes else {}),
            "id": cov["id"],
            "index": idx,
            "title": "" if title_blank else title,
            "title_blank": title_blank,
            "text": text,
            "limit_chars": limit_num,
            "count_rule": count_rule,
            "chars_with_space": chars_with_space,
            "chars_no_space": chars_no_space,
            "over_chars": over_chars,
            "counted": effective_chars,
            "unit": charcount.unit(count_rule),
            "status": status,
            "company_check": cc,
            "has_other_company": has_other_company,
            "has_kin_company": has_kin_company,
            "cited_sources": cited_sources,
            "has_deleted_source": has_deleted_source,
            "issues": issues,
        })

    repeated_sources = []
    for sid, q_indices in source_usage.items():
        if len(q_indices) >= 2:
            s_obj = all_sources.get(sid) or {}
            repeated_sources.append({
                "id": sid,
                "title": s_obj.get("title") or "이름 없는 소스",
                "question_indices": q_indices,
            })

    sheet = {
        "target_id": det["id"],
        "company": company,
        "role": str(det.get("role") or ""),
        "deadline": str(det.get("deadline") or ""),
        "dday": det.get("dday"),
        "company_known": company_known,
        "question_count": len(items),
        "filled_count": filled_count,
        "empty_count": empty_count,
        "over_count": over_count,
        "other_company_question_count": other_company_question_count,
        "total_chars_with_space": total_chars_with_space,
        "repeated_sources": repeated_sources,
        "items": items,
    }
    uncovered = [r for r in det.get("requirement_coverage") or [] if not r["questions"]]
    if uncovered:
        sheet["uncovered_requirements"] = uncovered
    asked = (((det.get("intel") or {}).get("strategy") or {}).get("interview_questions")) or []
    asked = [q for q in asked if isinstance(q, dict) and str(q.get("question") or "").strip()]
    if asked:
        sheet["interview_questions"] = [{"question": str(q["question"]), "hint": str(q.get("hint") or "")} for q in asked]
    if det.get("ai_notice"):
        sheet["ai_notice"] = det["ai_notice"]
    return sheet
