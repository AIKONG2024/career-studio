#!/usr/bin/env python3
"""L-149 지원서 한 장: 한 지원할 곳의 모든 자소서 문항 점검(글자 수 · 다른 회사 이름 · 중복/지운 소스)."""
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lexicon as jaso_lexicon  # noqa: E402

BLANK_COMPANIES = {"", "새 기업", "회사 미정"}
BLANK_TITLES = {"", "새 항목", "새 문항"}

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


def check_company_names(text: str, company: str, extra_companies: list) -> dict:
    """글 속의 회사 이름을 이 지원할 곳의 회사 이름과 견준다.

    - 회사 사전(방법/사전/회사.json)의 name · aliases (plain_words 제외)
    - 사용자가 만든 다른 지원할 곳의 이름(extra_companies)
    """
    lex = _get_lexicon()
    co = company.strip() if _is_known_company(company) else None
    me = lex.company(co) if co else None

    extras = []
    for raw in extra_companies or []:
        if _is_known_company(raw):
            extras.append(raw.strip())
    if co:
        extras.append(co)

    same, kin, other = [], [], []
    for m in lex.company_mentions(text or "", extras):
        e = lex.company(m["name"])
        if co and (
            jaso_lexicon.company_key(m["name"]) == jaso_lexicon.company_key(co)
            or (me is not None and e is not None and e["name"] == me["name"])
        ):
            same.append(m["text"])
        elif me is not None and e is not None and me.get("group") and e.get("group") == me["group"]:
            kin.append(m["text"])
        else:
            other.append(m["text"])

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
    covers.sort(key=lambda o: (o.get("sort_order", 0), o.get("id", "")))

    items = []
    source_usage = {}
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

        effective_chars = chars_no_space if count_rule == "공백 제외" else chars_with_space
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

        cc = check_company_names(text, company if company_known else "", extra_companies)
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
            issues.append("글자 수 %d자 넘음" % over_chars)
        if has_deleted_source:
            issues.append("지운 소스 참조")
        if title_blank:
            issues.append("문항 제목 비어 있음")

        items.append({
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

    return {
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
