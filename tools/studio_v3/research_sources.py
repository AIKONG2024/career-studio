"""기업 자료 원문과 발췌를 구분하고 같은 자료인지 대조한다. 파일이나 원고는 변경하지 않는다."""
import hashlib
import json
import re

import dialogue

LIMIT = 4200
_ROLE = re.compile(r"[가-힣a-zA-Z0-9+#]{2,}")
_PASSAGE = re.compile(
    r"담당\s*업무|주요\s*업무|담당하|지원\s*자격|함께할|이런 일을|업무 내용|직무 소개|역할|담당할"
    r"|고객사?|도입|적용|과제|해결|현장|도전|솔루션|사례|문제|절감|개선|성과|기술|출시"
    r"|사업 부문|영업이익|신규|투자|responsibilit\w*|customer|case study|solution|challenge|impact",
    re.I,
)


def focused_excerpt(body, role="", duties=(), limit=LIMIT):
    """긴 원문은 머리와 업무·고객 단서가 뚜렷한 대목을 원래 순서대로 남긴다."""
    if len(body) <= limit:
        return body
    terms = set(_ROLE.findall((str(role or "") + " " + " ".join(str(x) for x in (duties or [])[:6])).casefold()))
    anchors = [str(x).strip().casefold() for x in (role, *(duties or [])[:6]) if x and len(str(x).strip()) >= 3]
    terms.difference_update(("업무", "직무", "담당", "관련", "해당", "및", "경력", "신입", "채용", "지원", "우대"))
    terms = sorted(terms, key=lambda s: (-len(s), s))[:24]
    best = (0, 0)
    # 인접 구간을 겹쳐서 표제와 그 아래의 설명이 갈라지지 않게 한다.
    for start in range(0, min(len(body), 400000), 460):
        chunk = body[start:start+920].casefold()
        score = (150 * sum(anchor in chunk for anchor in anchors) +
                 5 * sum(term in chunk for term in terms) + len(set(_PASSAGE.findall(chunk))))
        if score > best[0]:
            best = score, start
    if not best[0] or best[1] + 920 <= limit:
        return dialogue.prefix(body, limit)
    head = min(1200, limit // 3)
    size = limit - head - len(dialogue.GAP)
    start = min(len(body) - size, max(head, best[1] - (size - 920) // 2))
    if start <= head:
        return dialogue.prefix(body, limit)
    return dialogue._pieces(body, [(0, head), (start, start + size)])


def is_page(s):
    return bool(not s.get("user_added") and str(s.get("file") or "").endswith(".txt"))


def official_page(s):
    return bool(s.get("official_section") and (is_page(s) or
                (s.get("confirmed_home") and s.get("read_from_url") and s.get("user_added"))))


def has_body(s):
    return bool(s.get("user_added") or is_page(s) or s.get("kind") == "OpenDART")


def source_state(s):
    if s.get("previous"):
        return "previous"
    if has_body(s):
        return "body"
    return "summary"


def counts(sources):
    """새로 방문한 웹 본문, 공시 API, 사용자 자료와 요약을 중복해 세지 않는다."""
    fresh = [s for s in sources if not s.get("previous") and not s.get("outdated")]
    return {
        "official_pages": sum(is_page(s) and bool(s.get("official_section")) for s in fresh),
        "external_pages": sum(is_page(s) and not s.get("official_section") for s in fresh),
        "summaries": sum(source_state(s) == "summary" for s in fresh),
        "previous": sum(bool(s.get("previous")) for s in sources),
    }


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]


def source_id(s):
    # 파일명·확인일은 재수집마다 바뀐다. 회사·주소·발행일·발췌·자료 종류 중 하나가 바뀔 때만 다른 근거다.
    return digest([s.get(k) or "" for k in (
        "id", "source_company", "url", "title", "published_at", "kind", "official_section",
    )] + [bool(is_page(s)), dialogue.prefix(s.get("body_excerpt") or s.get("snippet") or "", LIMIT)])


def company_key(name):
    return re.sub(r"\s+|\(주\)|㈜|주식회사|\(株\)", "", name or "").casefold()


def hide_previous_company(bundle, company):
    """회사 이름을 바꿔도 사용자가 붙인 자료는 지우지 않는다. 옛 법인 자료는 별도 보관한다."""
    if not isinstance(bundle, dict) or not bundle.get("company") or company_key(bundle["company"]) == company_key(company):
        return bundle
    kept, excluded = [], []
    for s in (bundle.get("sources") or []) + (bundle.get("other_company_sources") or []):
        if not isinstance(s, dict):
            continue
        if (s.get("user_added") and s.get("source_company") and
                company_key(s["source_company"]) == company_key(company) and not s.get("outdated")):
            kept.append({k: v for k, v in s.items() if k not in ("other_company", "other_company_note")})
        else:
            excluded.append(dict(s, other_company=True, source_company=s.get("source_company") or bundle["company"],
                                 other_company_note="이전에 조사한 회사의 자료"))
    return {"company": company, "sources": kept, "other_company_sources": excluded,
            "counts": {"fetched_pages": 0, "dart": 0, "kind": 0, "total_sources": len(kept),
                       "user_added": len(kept), "other_company": len(excluded)},
            "empty_reason": "회사 이름이 바뀌어 이전 기업 자료를 제외했어요. 새 이름으로 조사해 주세요.",
            "review_needed": True}


def update_bundle(cur, patch, company, role, job_group, deadline, url, posting_text):
    """회사 자료 자체와 선택한 직무에만 속한 자료의 수명을 구분한다."""
    old = cur.get("collected") or {}
    new = patch.get("collected", cur.get("collected"))
    if isinstance(new, dict):
        new = hide_previous_company(new, company)
        # 화면을 위해 붙인 발췌와 표시를 원본 묶음에 다시 쓰지 않는다.
        # source_role이 있으면 화면에서 다시 계산한다. 원본에 명시된 만료 표시는 살린다.
        rows = [{k: v for k, v in s.items() if k not in ("analysis_state", "analysis_excerpt")
                 and not (k == "outdated" and "source_role" in s and s.get("source_role") != cur.get("role"))}
                for s in new.get("sources") or [] if isinstance(s, dict)]
        if "sources" in new:
            new = dict(new, sources=rows)
    if "intel" in patch:
        if isinstance(new, dict) and new.get("review_needed"):
            new = dict(new)
            new.pop("review_needed", None)
        return new
    cur_scope = (company_key(cur.get("company")), cur.get("role"), cur.get("job_group"), cur.get("deadline"),
                 cur.get("url"), cur.get("posting_text"))
    changed = cur_scope != (company_key(company), role, job_group, deadline, url, posting_text)
    before = (cur.get("intel") or {}).get("research_sources")
    if not isinstance(before, list):
        before = [source_id(s) for s in old.get("sources") or [] if isinstance(s, dict)]
    if cur.get("has_intel") and (changed or ("collected" in patch and
            set(before) - {source_id(s) for s in (new or {}).get("sources") or [] if isinstance(s, dict)})):
        new = dict(new or {}, review_needed=True)
    elif old.get("review_needed"):
        new = dict(new or {}, review_needed=True)
    return new


def project_sources(bundle, intel, role):
    """자료별 전송 및 인용 여부는 받은 분석을 기준으로만 표시한다."""
    if not isinstance(bundle, dict) or not bundle.get("sources"):
        return bundle
    sent = (intel or {}).get("research_sources")
    cited = {c.get("key") for item in (intel or {}).get("research_items") or [] if isinstance(item, dict)
             for c in item.get("citations") or [] if isinstance(c, dict)}
    sources = []
    for s in bundle["sources"]:
        if not isinstance(s, dict):
            continue
        item = dict(s)
        if "source_role" in s and s["source_role"] != role:
            item["outdated"] = True
        if isinstance(sent, list):
            key = source_id(s)
            item["analysis_state"] = "cited" if key in cited else "sent" if key in sent else "excluded"
            if key in sent:
                item["analysis_excerpt"] = dialogue.prefix(s.get("body_excerpt") or s.get("snippet") or "", LIMIT)
        sources.append(item)
    return dict(bundle, sources=sources)


def posting_id(t):
    return digest([t.get(k) or "" for k in ("company", "role", "job_group", "url", "posting_text", "deadline")])


def evidence_mark(t):
    import company_chat
    return digest([posting_id(t), [source_id(s) for _, s in company_chat.eligible_sources(t)],
                   t.get("user_research_notes") or ""])


def label(s):
    kind = s.get("kind") or "기업 자료"
    if s.get("previous"):
        kind = "이전 자료 · " + kind
    if s.get("user_added"):
        return kind
    if not is_page(s) and s.get("kind") != "OpenDART":
        return ("AI 검색 요약 · " if s.get("via") == "ai_web_search" else "검색 요약 · ") + kind
    if is_page(s) and not s.get("official_section"):
        return "외부 원문 · " + kind
    return kind
