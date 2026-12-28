"""승인한 원문 수 안에서 회사가 직접 공개한 메뉴를 먼저 찾아 읽는다."""
from pathlib import Path
import re
from urllib.parse import urlsplit

import exp_company
import exp_fetch
import official_site
import research_sources


def _host(url):
    try:
        return (urlsplit(url).hostname or "").casefold().removeprefix("www.").rstrip(".")
    except (ValueError, TypeError):
        return ""


def _key(url):
    return exp_company._clean_url(url).split("#", 1)[0].rstrip("/")


def _allowed(url, rules):
    host = _host(url)
    if not host or any(re.search(rx, host) for rx in rules["exclude_hosts"]):
        return False
    try:
        exp_fetch.check_url(url, resolve=None)
        return not exp_company.no_auto_read(url, rules)
    except Exception:
        return False


def _menu_order(priorities, topics):
    # 홈은 이미 읽었다. 업무가 적힌 공고와 중복되는 직무 상세보다 제품과 도입 사례를 우선한다.
    extra = []
    if "technology" in topics:
        extra.append("technology")
    if priorities and priorities[0] == "finance":
        extra.append("ir")
    return list(dict.fromkeys(["product", "case", *extra, "careers", "news", "culture",
                               "technology", "ir", "company"]))


def _candidate_urls(target, company, dart, hits):
    previous = target.get("collected") or {}
    same = exp_company._plain(previous.get("company") or "") == exp_company._plain(company)
    confirmed = next((s.get("url") for s in (previous.get("sources") or [])
                      if s.get("user_added") and s.get("confirmed_home") and not s.get("outdated")
                      and not s.get("other_company") and same), "")
    if dart.get("candidates") and not confirmed:
        return [], True
    info = dart.get("company_info") or {}
    home = info.get("hm_url") or ""
    ranked = official_site.rank_sites(
        company, home_url=confirmed or home, ir_url=dart.get("ir_url") or info.get("ir_url") or "",
        posting_url=target.get("url") or "", hits=hits,
    )
    if confirmed:
        ranked = [x for x in ranked if _host(x["url"]) == _host(confirmed)]
    elif not home:
        # 같은 이름의 홈페이지가 여럿이면 검색 순위만으로 선택하지 않는다.
        domains = {exp_company.site_of(_host(x["url"])) for x in ranked if x["origin"] == "search"}
        if len(domains) > 1:
            posting = exp_company.site_of(_host(target.get("url") or ""))
            if posting not in domains:
                return [], True
            ranked = [x for x in ranked if exp_company.site_of(_host(x["url"])) == posting]
    return ranked, False


def gather(target, company, dart, hits, priorities, topics, rules, read):
    """read(url, label)만 네트워크를 연다. 실패도 읽기 한도를 소비한다."""
    candidates, ambiguous = _candidate_urls(target, company, dart, hits)
    labels = rules["studio_sections"]
    role = target.get("role") or ""
    duties = (target.get("posting_focus") or {}).get("duties") or []
    state = {"state": "ambiguous" if ambiguous else "missing", "url": "", "attempts": 0, "missed": []}
    pages, seen, fingerprints = [], set(), set()
    limit = rules["max_pick"]

    def page_for(url, section, candidate=None):
        if state["attempts"] >= limit or not _allowed(url, rules) or _key(url) in seen:
            return None
        seen.add(_key(url))
        state["attempts"] += 1
        label = "홈페이지" if candidate else labels[section]
        title, text, links, dest, published = read(url, label)
        file = Path(str(dest) + ".txt")
        final = exp_fetch.saved_url(file) or url
        fp = research_sources.digest("".join(text.split()))
        valid = (len(text) >= rules["min_page_chars"] and file.is_file() and _allowed(final, rules)
                 and fp not in fingerprints)
        if valid and candidate:
            valid = official_site.verify_site(company, final, title, text, candidate)
        elif valid:
            # 채용 플랫폼 등은 반드시 본사에서 직접 걸어 둔 바로 그 사이트여야 한다.
            valid = _host(final) == _host(url)
            if exp_company.site_of(_host(final)) != exp_company.site_of(_host(state["url"])):
                valid = (valid and section in ("culture", "careers") and
                         exp_company._plain(company) in exp_company._plain(title + " " + text))
        if not valid:
            file.unlink(missing_ok=True)
            state["missed"].append(label)
            return None
        seen.add(_key(final))
        fingerprints.add(fp)
        excerpt = research_sources.focused_excerpt(text, role, duties)
        pages.append({
            "kind": "공식 홈페이지 · " + label, "official_section": section,
            "title": (title or label)[:140], "url": final, "file": file.name, "snippet": "",
            "chars": len(text), "body_excerpt": excerpt, "source_company": company,
            **({"published_at": published} if published else {}),
            **({"source_role": role} if section == "careers" else {}),
        })
        return links

    for candidate in candidates[:2]:
        home_links = page_for(candidate["url"], "company", candidate)
        if home_links is None:
            continue
        state.update(state="verified", url=pages[0]["url"], origin=candidate["origin"])
        if dart.get("corp_code"):
            state["corp_code"] = dart["corp_code"]
        order = _menu_order(priorities, topics)
        menu = official_site.rank_sections(state["url"], home_links or [], role)
        # 한 쪽에 메뉴가 없거나 읽지 못했을 때는 같은 갈래의 다음 후보를 한 번만 더 시도한다.
        remaining = [item for item in menu if item.get("section") in order and item.get("url")]
        tried = {}
        while remaining and state["attempts"] < limit:
            visited = {s["official_section"] for s in pages}
            choices = [x for x in remaining if x["section"] not in visited and tried.get(x["section"], 0) < 2]
            if not choices:
                break
            item = min(choices, key=lambda x: order.index(x["section"]) + 2 * tried.get(x["section"], 0))
            remaining.remove(item)
            section = item["section"]
            if _key(item["url"]) in seen:
                continue
            tried[section] = tried.get(section, 0) + 1
            child_links = page_for(item["url"], section)
            # 하위 페이지에서만 찾을 수 있는 고객 사례나 문화 메뉴를 보완한다.
            if child_links and _host(pages[-1]["url"]) == _host(state["url"]):
                extras = official_site.rank_sections(state["url"], child_links, role)
                known = {x["url"] for x in remaining}
                remaining.extend(x for x in extras if x.get("url") and x["url"] not in known
                                 and x.get("section") in order)
        break
    state["missed"] = list(dict.fromkeys(state["missed"]))
    return state, pages, seen
