"""회사 발표와 공고 문장, 지원자에게 남긴 질문을 수집한 원문에 연결한다."""
import re
from urllib.parse import urlsplit

import company_chat
import dialogue
import research_sources as materials

KINDS = {"customer", "solution", "change", "comparison", "culture", "reason", "experience", "interview", "duty", "document"}
COMPANY_KINDS = {"customer", "solution", "change", "culture"}
QUESTIONS = {"reason", "experience", "interview"}
_DOCUMENT = re.compile(r"이력서|경력\s*기술서|포트폴리오|자기\s*소개서|자소서|수행\s*프로젝트|제출\s*서류|resume\b|portfolio\b|\bCV\b", re.I)
_INSTRUCTION = re.compile(r"제출|첨부|기재|명시|작성|서류|선택|필수|포함|기술해|적어|보여|소개|준비|양식|보내|택일|지원\s*시")
_CUSTOMER = re.compile(r"고객|불편|과제|해결|오류|문제|한계|고장|손실|비용|지연|어려움|과부하|장애|위험|도입|challenge|customer|problem", re.I)
_PRODUCT = re.compile(r"제품|솔루션|서비스|플랫폼|개발|제공|지원|공급|생산|적용|구축|product|platform|solution", re.I)
_QUESTION = re.compile(r"[?？]$|까요[.]?$")
_SKIP = re.compile(r"개인정보|무단\s*전재|로그인|회원가입|쿠키|이용약관|copyright|메뉴 열기|바로가기", re.I)


def _clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _url(value):
    try:
        p = urlsplit(value or "")
        if p.scheme in ("http", "https") and p.hostname and not p.username and not p.password:
            return value
    except (ValueError, TypeError):
        pass
    return ""


def _text(s):
    return dialogue.prefix(s.get("body_excerpt") or s.get("snippet") or "", materials.LIMIT)


def _quote(source, quote):
    """반환한 인용은 해당 자료의 해당 발췌 안에서만 확인한다. 생략 경계를 넘는 문장은 받지 않는다."""
    quote = _clean(quote).strip('"“”')
    if 6 <= len(quote) <= 340 and any(quote in _clean(part) for part in source.split(dialogue.GAP)):
        return quote
    return ""


def _citation(s, quote, company):
    url = _url(s.get("url"))
    return {
        "key": materials.source_id(s), "quote": quote, "title": s.get("title") or s.get("kind") or "기업 자료",
        "url": url, "publisher": (company if s.get("official_section") else
                                   "OpenDART" if s.get("kind") == "OpenDART" else
                                   "직접 추가" if s.get("user_added") else urlsplit(url).hostname or "외부 자료"),
        "published": s.get("published_at") or "", "checked": (s.get("fetched_at") or s.get("added_at") or "")[:10],
    }


def _posting(t, text):
    return {"key": "posting", "quote": text, "title": "채용 공고", "url": _url(t.get("url")), "publisher": t.get("company") or ""}


def _duties(t):
    import posting_roles
    selected = (t.get("posting_focus") or {}).get("duties")
    if selected:
        return selected
    return posting_roles.labelled_fields(t.get("posting_text") or "").get("duties") or []


def _in_duties(t, quote):
    duties = _duties(t)
    return not duties or any(quote in _clean(d) or _clean(d) in quote for d in duties if _clean(d))


def _binding(kind, text, cited, t):
    """발행자가 말한 사실은 인용 그대로만 놓는다. 회사가 한 일을 내 성과나 채용 요건으로 옮기지 않는다."""
    if not cited or kind not in KINDS:
        return None
    posting = [x for x in cited if x[0] is None]
    official = [x for x in cited if x[0] and (materials.official_page(x[0]) or x[0].get("kind") == "OpenDART")]
    if kind in ("duty", "document"):
        if not posting:
            return None
        text, basis, cited = posting[0][1], "posting", posting[:1]
        if kind == "document":
            text = next((line for line in document_lines(t) if text in line), "")
            if not text:
                return None
            cited = [(None, text)]
        if kind == "duty" and ((_DOCUMENT.search(text) and _INSTRUCTION.search(text)) or not _in_duties(t, text)):
            return None
    elif kind in COMPANY_KINDS:
        if not official or (kind == "change" and not official[0][0].get("published_at")):
            return None
        text, basis, cited = official[0][1], "company", official[:1]
    elif kind == "comparison":
        # 비교에는 회사 원문과 별개 발행자가 공개한 근거가 모두 있어야 한다.
        if not official or not text or not any(s and materials.is_page(s) and not s.get("official_section")
                and urlsplit(_url(s.get("url"))).hostname != urlsplit(_url(official[0][0].get("url"))).hostname
                for s, _ in cited):
            return None
        basis = "interpretation"
    else:
        if not text or not _QUESTION.search(text):
            return None
        if kind in {"experience", "interview"} and not any(_in_duties(t, q) for _, q in posting):
            return None
        if kind == "reason" and not official:
            return None
        basis = "question"
    citations = [_citation(s, q, t.get("company") or "") if s else _posting(t, q) for s, q in cited]
    return {"kind": kind, "basis": basis, "text": text, "citations": citations}


def bind(data, request):
    """모델이 돌려준 번호를 승인한 발췌 순서에 고정한다. 제목·주소·시점은 모델에게 받지 않는다."""
    raw = data.pop("research_items", None)
    data.pop("research_sources", None)
    if request is None:
        return
    target, sources = request
    data["research_sources"] = [materials.source_id(s) for s in sources]
    rows = []
    for item in (raw if isinstance(raw, list) else [])[:24]:
        if not isinstance(item, dict):
            continue
        kind = _clean(item.get("kind"))
        text = _clean(item.get("text"))[:340]
        refs = item.get("citations")
        cited = []
        for ref in (refs if isinstance(refs, list) else [])[:3]:
            if not isinstance(ref, dict):
                continue
            index = ref.get("source")
            if type(index) is not int or not 0 <= index <= len(sources):
                continue
            s = sources[index-1] if index else None
            if s and not materials.has_body(s):
                continue
            q = _quote(_text(s) if s else target.get("posting_text") or "", ref.get("quote"))
            if q:
                cited.append((s, q))
        row = _binding(kind, text, cited, target)
        if row and not any(r["kind"] == kind and r["text"] == row["text"] for r in rows):
            rows.append(row)
    # AI가 일부 항목을 생략해도 승인된 구절만으로 보이는 회사 사실과 업무를 매칭·문항에서도 같이 쓴다.
    pages = _pages(sources)
    rows.extend(_fallback_facts(target, rows, pages))
    data["research_items"] = rows


def checked_rows(t, saved, index):
    """삭제·제외·회사 변경 뒤와 예전 분석을 복원할 때도 모든 근거를 다시 확인한다."""
    rows = []
    for row in (saved if isinstance(saved, list) else []):
        if not isinstance(row, dict) or not isinstance(row.get("citations"), list):
            continue
        refs = []
        for c in row["citations"]:
            key = _clean(c.get("key")) if isinstance(c, dict) else ""
            source = index.get(key)
            if (not source and key != "posting") or (source and not materials.has_body(source)):
                break
            quote = _quote(_text(source) if source else t.get("posting_text") or "", c.get("quote"))
            if not quote:
                break
            refs.append((source, quote))
        else:
            item = _binding(_clean(row.get("kind")), _clean(row.get("text")), refs, t)
            if item:
                rows.append(item)
    return rows


def document_lines(t):
    """문서 이름과 제출 방식이 실제 공고에 함께 있는 줄만. AI 분석 없이도 서류 화면에서 다시 읽을 수 있다."""
    result = []
    lines = (t.get("posting_text") or "").splitlines()
    for n, line in enumerate(lines):
        line = _clean(line)
        if not _DOCUMENT.search(line) or _SKIP.search(line):
            continue
        nearby = n and re.match(r"^(?:제출\s*서류|지원\s*서류|제출\s*자료|지원\s*방법)\s*[:：]?$", _clean(lines[n-1]))
        if not (_INSTRUCTION.search(line) or nearby):
            continue
        if len(line) > 340:
            line = next((s for s in re.split(r"(?<=[.!?])\s+", line)
                         if len(s) <= 340 and _DOCUMENT.search(s) and _INSTRUCTION.search(s)), "")
        if line and line not in result:
            result.append(line)
            if len(result) >= 6:
                break
    return result


def _local_company_rows(t, pages, missing):
    """근거가 있는 발췌만 보여 준다. 회사 소개에 고객 문제가 있다고 추정하지 않는다."""
    for kind, sections, pattern in (
        ("customer", ("case",), _CUSTOMER),
        ("solution", ("product", "technology", "company"), _PRODUCT),
        ("culture", ("culture",), re.compile("협업|문화|동료|소통|실험|일하는|공유|피드백")),
        ("change", ("news", "ir"), re.compile("출시|투자|확장|시작|공개|체결|발표|개발")),
    ):
        if kind not in missing:
            continue
        for section in sections:
            source = pages.get(section)
            if not source or (kind == "change" and not source.get("published_at")):
                continue
            quote = next((s for s in map(_clean, re.split(r"\n|(?<=[.!?])\s+", _text(source)))
                          if 22 <= len(s) <= 220 and pattern.search(s) and not _SKIP.search(s)), "")
            if quote and (bound := _binding(kind, "", [(source, quote)], t)):
                yield bound
                break


def _fallback_facts(t, current, pages):
    present = {r["kind"] for r in current}
    yield from _local_company_rows(t, pages, COMPANY_KINDS - present)
    if "duty" not in present:
        for duty in _duties(t)[:4]:
            q = _quote(t.get("posting_text") or "", duty)
            if q and not _DOCUMENT.search(q):
                item = _binding("duty", q, [(None, q)], t)
                if item:
                    yield item


def _pages(sources):
    # 이전 자료가 목록 뒤에 남아도 같은 종류의 새 본문을 덮지 않는다.
    ordered = sorted(sources, key=lambda s: (not s.get("previous"), bool(s.get("confirmed_home"))))
    return {s["official_section"]: s for s in ordered if materials.official_page(s)}


def build(t, intel=None):
    from intel import exp_company
    collected = t.get("collected") or {}
    if intel is None:
        intel = t.get("intel") or {}
    sources = [s for _, s in company_chat.eligible_sources(t)]
    pages = _pages(sources)
    site = collected.get("official_site") or {}
    home = pages.get("company") or {}
    site_url = _url(home.get("url")) if not home.get("previous") else ""
    state = "verified" if site_url else "ambiguous" if site.get("state") == "ambiguous" else "missing"
    coverage = []
    for key, label in exp_company.load_rules()["studio_sections"].items():
        s = pages.get(key) or {}
        coverage.append({"label": label, "state": materials.source_state(s) if s else "missing",
                         "title": s.get("title") or "", "fetched_at": s.get("fetched_at") or "", "url": _url(s.get("url"))})
    posting = t.get("posting_text") or ""
    coverage.insert(0, {"label": "공고", "state": "body" if posting.strip() else "missing", "url": _url(t.get("url"))})
    for s in sources:
        if not s.get("official_section"):
            coverage.append({"label": s.get("kind") or "기타 자료", "state": materials.source_state(s),
                             "title": s.get("title") or "", "fetched_at": s.get("fetched_at") or "", "url": _url(s.get("url"))})

    sent = intel.get("research_sources")
    index = {materials.source_id(s): s for s in sources}
    if isinstance(sent, list):
        index = {key: s for key, s in index.items() if key in sent}
        pages = _pages(index.values())
    rows = checked_rows(t, intel.get("research_items"), index)
    present = {r["kind"] for r in rows}
    rows.extend(_fallback_facts(t, rows, pages))
    for line in document_lines(t):
        if not any(row["kind"] == "document" and line in row["text"] for row in rows):
            rows.append({"kind": "document", "basis": "posting", "text": line, "citations": [_posting(t, line)]})
    duty = next((r for r in rows if r["kind"] == "duty"), None)
    role = t.get("role") or "지원 직무"
    if "experience" not in present and duty:
        rows.append({"kind": "experience", "basis": "question",
                     "text": "공고에는 ‘%s’라고 적혀 있어요. 비슷한 일을 할 때 어떤 판단을 직접 내렸고, 무엇이 달라졌나요?" % duty["text"],
                     "citations": duty["citations"]})
    if "interview" not in present and duty:
        rows.append({"kind": "interview", "basis": "question",
                     "text": "‘%s’ 업무에서 팀이 가장 먼저 확인하는 성과 기준은 무엇인가요?" % duty["text"],
                     "citations": duty["citations"]})
    if "reason" not in present and pages:
        basis = next((r for k in ("change", "culture", "solution", "customer") for r in rows if r["kind"] == k), None)
        if basis:
            rows.append({"kind": "reason", "basis": "question",
                         "text": "%s 직무를 고를 때 중요하게 보는 기준과 이 회사의 어떤 점이 맞나요?" % role,
                         "citations": basis["citations"]})
    return {"company": t.get("company") or "", "role": t.get("role") or "", "site_url": site_url,
            "site_state": state, "coverage": coverage, "items": rows}
