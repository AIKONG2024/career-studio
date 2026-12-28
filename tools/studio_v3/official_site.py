"""Find possible corporate homepages and choose menus from a verified homepage."""
import re
import unicodedata
from functools import lru_cache
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

import exp_company
import exp_fetch
import lexicon
import posting_parser

_SECTION_TERMS = {
    "company": (
        r"회사\s*(?:소개|개요)|기업\s*(?:소개|개요|정보)|사업\s*소개|연혁|비전|경영\s*이념"
        r"|about(?: us)?|company(?: profile| overview| introduction)?|corporate profile|who we are|our (?:story|mission|vision)|overview"
    ),
    "product": (
        r"제품(?:\s*(?:소개|정보))?|상품|서비스(?:\s*소개)?|솔루션|플랫폼|사업\s*(?:분야|영역)"
        r"|products?|services?|solutions?|platforms?|business(?: areas)?|industries|offerings"
    ),
    "case": (
        r"고객\s*(?:사례|성공|스토리|적용|사|도입)|도입\s*(?:사례|기업)|적용\s*사례|활용\s*사례|성공\s*사례|사례\s*연구|레퍼런스|구축\s*사례"
        r"|case stud(?:y|ies)|use cases?|customer(?:s| (?:stories|cases?|success))|client(?:s| stories)|references?|success stories|cases?"
    ),
    "technology": (
        r"연구\s*(?:개발|소|센터)|기술(?:\s*(?:소개|블로그|연구소|센터))?|특허|테크\s*블로그"
        r"|technolog(?:y|ies)|research(?: and development)?|r\s*(?:&|and)?\s*d|rnd|innovation|engineering(?: blog)?|tech(?: blog)?|labs?"
    ),
    "careers": (
        r"직무(?:\s*(?:소개|탐색|인터뷰|상세))?|채용(?:\s*(?:안내|정보|공고|홈페이지|중인\s*직무))?|인재\s*(?:채용|영입|모집|상)"
        r"|입사\s*지원|커리어|지원하기|포지션"
        r"|careers?|jobs?|recruit(?:ing|ment)?|hiring|open (?:positions|roles)|job openings|roles?|vacancies|join us|talent|apply"
    ),
    "culture": (
        r"(?:기업\s*|조직\s*|업무\s*)?문화|일하는\s*방식|복지(?:\s*제도)?|구성원\s*(?:이야기|인터뷰)"
        r"|culture|life at|ways of working|how we work|people stories|benefits|values"
    ),
    "news": (
        r"뉴스(?:\s*룸)?|보도\s*(?:자료|기사)|홍보\s*(?:센터|실)|미디어(?:\s*센터)?|새\s*소식|소식"
        r"|news(?:\s*room)?|press(?: releases?| room)?|media(?: center| room)?|announcements|updates"
    ),
    "ir": (
        r"투자(?:자)?\s*(?:정보|관계|자료)|공시(?:\s*정보)?|재무\s*정보|실적\s*발표|주주\s*(?:정보|총회)"
        r"|ir(?:\s*(?:자료|정보))?|investors?|investor relations|financials|disclosures|earnings"
    ),
}
_SECTION_RE = {
    section: re.compile(r"(?<![a-z0-9가-힣])(?:" + names + r")(?![a-z0-9가-힣])", re.I)
    for section, names in _SECTION_TERMS.items()
}
_HOME = r"공식\s*(?:홈페이지|사이트)|홈페이지|공식|누리집|홈|official(?: (?:home\s*page|website|site))?|home\s*page|home|welcome"
_HOME_PART = re.compile(
    r"(?:[a-z]{2}[-_][a-z]{2}|ko|kr|en|cn|jp|zh|ja|global|index|main(?:page)?|home|default)(?:\.(?:html?|php|asp[x]?|do))?$",
    re.I,
)
_BRAND_QUALIFIER = "|".join((_HOME, _SECTION_TERMS["company"], _SECTION_TERMS["careers"], _SECTION_TERMS["ir"]))
_BRAND_EDGE = re.compile(r"^(?:" + _BRAND_QUALIFIER + r")\s+|\s+(?:" + _BRAND_QUALIFIER + r")$", re.I)
_ARTICLE_PATH = re.compile(r"(?:^|/)(?:articles?|stories|report(?:s|age)?|news|post(?:s)?|blog|press|보도자료)(?:/[^/]+(?:/|$)|\.[^/]+)", re.I)
_ARTICLE_CREDIT = re.compile(
    r"무단\s*전재|기사\s*(?:제보|입력|수정)|[가-힣]{2,5}\s*기자(?:\W|$)"
    r"|(?i:\breported by\b|(?:^|\n)by) [A-Z][\w.'-]+ [A-Z][\w.'-]+"
)
_ARTICLE_TITLE = re.compile(r"(?:^|\s)\[(?:단독|속보|인터뷰|특징주)\]|,\s|[…“”]|\b(?:raises|reports|launches|announces|acquires)\b|(?:뉴스|신문|일보|경제신문|헤럴드|times|daily|tribune)(?:\s*[-|–—:]|$)", re.I)
_HOST_SECTION = frozenset(("career", "careers", "recruit", "jobs", "news", "newsroom", "ir", "investors"))
_SHARED_HOSTS = frozenset((
    "github.io", "notion.site", "wixsite.com", "wordpress.com", "blogspot.com", "substack.com", "oopy.io",
    "pages.dev", "netlify.app", "webflow.io", "irgo.co.kr", "kirs.or.kr",
))
_HOSTING_OR_MEDIA = re.compile(r"^(?:news|search|wiki|(?:[a-z]+)?(?:news|daily|times|tribune|press)(?:[0-9]+)?|naver|daum|bing|yahoo|msn|reuters|bloomberg|chosun|joongang|donga|hankyung|mk|yna|zdnet|dart|fss|krx|sminfo)$")
_ATS_STEMS = frozenset(("ashbyhq", "workable", "myworkdayjobs", "smartrecruiters", "teamtailor", "recruitee", "workdayjobs", "recruiter", "linkareer", "rememberapp"))
_UTILITY = re.compile(
    r"privacy(?: policy)?|terms of (?:use|service)|cookies?(?: policy| settings)?|sign (?:in|up)|login|logout|register"
    r"|site\s*map|search|customer support|help center|contact(?: us)?"
    r"|개인\s*정보(?:\s*처리\s*방침)?|이용\s*약관|로그인|회원\s*가입|사이트\s*맵"
    r"|고객\s*(?:센터|지원|문의)|(?:찾아|오시는)\s*길|문의하기|통합\s*검색",
    re.I,
)
_UTILITY_PATH = re.compile(
    r"^(?:log[ -]?(?:in|out)|sign[ -]?(?:in|up)|register|search|site[ -]?map|contact|support|help"
    r"|privacy(?:[ -]policy)?|terms|cookies?)(?:\.[^/]+)?$",
    re.I,
)
_ASSET = re.compile(r"\.(?:pdf|zip|docx?|pptx?|xlsx?|svg|png|jpe?g|gif|webp|mp4|css|js|xml)$", re.I)
_OWNER_LABEL = re.compile(
    r"^(?:법인\s*명|회\s*사\s*명|상호(?:명)?|(?:legal )?company name|corporate name)\s*[:：]\s*"
    r"(.{2,100}?)(?=\s*[|;]|\s+(?:대표자?|사업자\s*등록|CEO)\s*[:：]|$)",
    re.I,
)
_COPYRIGHT_OWNER = re.compile(
    r"^(?:©|copyright\s*(?:©|\(c\))?)\s*(?:\d{4}\s+)?(.{2,100}?)(?=\s*[|;]|\s+all rights reserved|$)",
    re.I,
)
_COMPANY_INTRO = re.compile(r"^(?:about(?: us)?\s+|welcome to\s+|주식회사\s*)?(.{2,90}?)(?:은\s|는\s|(?:에서|에)\s*오신|\s+is\s|\s+builds\s|\s+develops\s|\s+(?:회사|기업)\s*소개)", re.I)
_CLIENT_CONTEXT = re.compile(r"고객\s*(?:사|기업|스토리|사례)|파트너(?:사)?|투자\s*기업|포트폴리오|\b(?:clients?|customers?|partners?|portfolio)\b", re.I)
_PARKED_PAGE = re.compile(r"domain (?:is )?for sale|buy this domain|website coming soon|도메인\s*(?:판매|매매)|사이트\s*준비\s*중", re.I)
_PORTAL_JOB_PATH = re.compile(
    r"/(?:wd|positions?|compan(?:y|ies)|postings?|recruit|jobs?|careers?|gi_read|vacancies|apply|recruitment)"
    r"/(?:view/)?([\w.-]+)(?:/|$)"
)
_PORTAL_GENERIC_PAGE = frozenset(("search", "list", "all", "home", "login", "article", "blog", "view"))
_BILINGUAL_LABEL = re.compile(r"([^()（）]{2,60})[（(]([^()（）]{2,60})[)）]")
_TITLE_SEPARATOR = re.compile(r"\s*[|–—]\s*|\s+[-·:]\s+|:\s+")
_SEARCH_PREFIX = re.compile(
    r"^\s*(?:(?:웹\s*)?검색\s*결과|web search results?)(?=\s|[|:：·–—]|$)[\s|:：·–—-]*",
    re.I,
)
_SEARCH_BRAND = re.compile(r"^([가-힣][가-힣 ]*?)\s*(?:[|:：·–—(]\s*|\s+)([a-zA-Z][a-zA-Z0-9./:_-]*)")
_LEGAL_KOREAN = r"(?:\(주\)|㈜|주식회사)"
_FOOTER_DETAIL = re.compile(r"사업자\s*등록\s*(?:번호)?|법인\s*등록|대표(?:자|이사)?\s*[:：]")
_DIRECTORY_HEADING = re.compile(r"(?:회사|기업|고객사)\s*(?:목록|리스트)|참여\s*기업|(?:company|customer) (?:directory|listings?)", re.I)


@lru_cache(maxsize=1)
def _research_rules():
    return exp_company.load_rules()


def _public_url(raw, *, bare=False):
    """Run the shared URL checks without DNS. The reader checks DNS and redirects."""
    raw = raw.strip() if isinstance(raw, str) else ""
    if not raw or any(ord(c) < 32 or c == "\\" for c in raw):
        return None
    if raw.startswith("//"):
        raw = "https:" + raw
    elif bare and "://" not in raw and re.match(r"^[^/?:#]+\.[^/?:#]+(?=[:/?#]|$)", raw):
        raw = "https://" + raw
    try:
        exp_fetch.check_url(raw, resolve=None)
        parsed = urlsplit(raw)
        host = parsed.hostname.rstrip(".").encode("idna").decode("ascii")
        port = parsed.port
    except (exp_fetch.exp.ExpError, ValueError):
        return None
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        return None
    netloc = f"{host}:{port}" if port is not None else host
    result = parsed._replace(netloc=netloc, fragment="")
    return None if exp_company.no_auto_read(result.geturl(), _research_rules()) else result


def _host_parts(host):
    site = exp_company.site_of(host, _research_rules())
    return site, site.split(".")[0]


def _portal(parsed):
    _, stem = _host_parts(parsed.hostname)
    return stem in posting_parser.PORTAL_NOISE or stem in _ATS_STEMS


def _non_corporate(parsed):
    host = parsed.hostname
    site, stem = _host_parts(host)
    return (
        _portal(parsed) or site in _SHARED_HOSTS or _HOSTING_OR_MEDIA.fullmatch(stem)
        or any(re.search(pattern, host) for pattern in _research_rules()["exclude_hosts"])
    )


def _name_key(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = posting_parser.LEGAL_ENTITY_RE.sub("", text)
    return re.sub(r"[^a-z0-9가-힣]", "", lexicon.company_plain(text).casefold())


def _name_keys(company):
    clean = posting_parser.clean_company_name(company)
    keys = {_name_key(clean)}
    company_entry = lexicon.company(clean) or {}
    known = {_name_key(name) for name in [company_entry.get("name"), *company_entry.get("aliases", ())]}
    if keys & known:
        keys.update(known)
    # Alternate scripts in a supplied name can identify the same brand independently.
    korean = re.sub(r"[^가-힣]", "", clean)
    latin = re.sub(r"[^A-Za-z0-9]", "", clean).lower()
    if len(korean) >= 2 and len(latin) >= 3 and re.search(r"[()（）/]", clean):
        keys.update((korean, latin))
    return {key for key in keys if len(key) >= 2}


def _brand_keys(text):
    keys = set()
    for part in _TITLE_SEPARATOR.split(text.strip()):
        brand = _BRAND_EDGE.sub("", part.strip()).strip()
        keys.add(_name_key(brand))
        pair = _BILINGUAL_LABEL.fullmatch(brand)
        if pair and bool(re.search(r"[가-힣]", pair[1])) != bool(re.search(r"[가-힣]", pair[2])):
            keys.update(_name_key(name) for name in pair.groups())
    return keys - {""}


def _head_mentions(text, names, stem):
    """Find a name in a heading, a self-introduction or a bilingual brand label."""
    lines = [line.strip() for line in text.splitlines()[:90] if line.strip()][:60]
    section = ""
    for index, line in enumerate(lines):
        if re.match(r"^(?:©|copyright\b|footer\b)", line, re.I):
            break
        section = _identity_scope(line, section)
        if section or len(line) > 240 or any(_CLIENT_CONTEXT.search(s) for s in lines[max(0, index - 2):index]):
            continue
        identity = _COMPANY_INTRO.match(line)
        if identity and _name_key(identity[1]) in names:
            return True
        if len(line) <= 100 and _brand_keys(line) & names:
            return True
        pair = _BILINGUAL_LABEL.match(line)
        if pair:
            keys = {_name_key(part) for part in pair.groups()}
            if stem in keys and keys & names:
                return True
    return False


def _root(parsed, origin):
    site, _ = _host_parts(parsed.hostname)
    prefix = parsed.hostname.removesuffix("." + site)
    if origin in ("posting", "ir") and parsed.hostname != site and prefix in _HOST_SECTION:
        parsed = parsed._replace(netloc=site)
    return parsed._replace(path="/", query="", fragment="")


def _host_key(parsed):
    port = parsed.port
    if port == {"http": 80, "https": 443}[parsed.scheme]:
        port = None
    return parsed.hostname.removeprefix("www."), port


def _search_card_matches(snippet, shown, names, stem):
    """A company label next to the displayed homepage's brand or domain."""
    match = _SEARCH_BRAND.match(" ".join(snippet.split()))
    if not match or _name_key(match[1]) not in names:
        return False
    if _name_key(match[2]) == stem:
        return True
    label_url = _public_url(match[2], bare=True)
    return bool(label_url and _host_key(label_url) == _host_key(shown))


def rank_sites(company: str, *, home_url="", ir_url="", posting_url="", hits=()) -> list[dict]:
    """Return homepage candidates in source order, retaining stronger search hits."""
    names = _name_keys(company)
    if not names:
        return []
    ranked = {}

    def add(parsed, origin, score):
        root = _root(parsed, origin)
        key = _host_key(root)
        prior = ranked.get(key)
        if prior is None or score > prior[0]:
            ranked[key] = (score, {"url": root.geturl(), "origin": origin})

    for origin, raw, score in (("dart", home_url, 300), ("ir", ir_url, 200), ("posting", posting_url, 100)):
        parsed = _public_url(raw, bare=True)
        if not parsed or _non_corporate(parsed):
            continue
        site, stem = _host_parts(parsed.hostname)
        if origin == "posting" and not (
            _name_key(stem) in names or _name_key(posting_parser.DIRECT_COMPANY_HOSTS.get(site)) in names
        ):
            continue
        add(parsed, origin, score)

    for hit in hits:
        if not isinstance(hit, dict):
            continue
        parsed = _public_url(hit.get("url"), bare=True)
        shown = _public_url(hit.get("site_url"), bare=True)
        if parsed is None and not hit.get("url"):
            parsed = shown
        if not parsed or _non_corporate(parsed):
            continue
        site, stem = _host_parts(parsed.hostname)
        if shown and _host_parts(shown.hostname)[0] != site:
            continue
        stem = _name_key(stem)
        title = _SEARCH_PREFIX.sub("", str(hit.get("title") or ""))
        snippet = _SEARCH_PREFIX.sub("", str(hit.get("snippet") or ""))
        brands = _brand_keys(title)
        title_match = bool(brands & names)
        host_match = stem in names
        bilingual = stem in brands and _head_mentions(snippet, names, stem)
        if not (title_match or bilingual) or (_ARTICLE_TITLE.search(title) and not host_match):
            continue
        if _ARTICLE_PATH.search(parsed.path) and not (host_match or bilingual):
            continue
        card_match = bool(shown and title_match and not _path_parts(parsed.path)
                          and _search_card_matches(snippet, shown, names, stem))
        if not (host_match or bilingual or card_match or _head_mentions(snippet, names, stem)
                or re.search(_HOME, title, re.I)):
            continue
        if shown and _host_key(shown)[0] == site:
            parsed = shown
        score = 10 + 4 * host_match + 3 * bilingual + 2 * title_match + (not _path_parts(parsed.path))
        add(parsed, "search", score)

    return [candidate for _, candidate in sorted(ranked.values(), key=lambda row: -row[0])]


def _path_parts(path):
    return [part for part in unquote(path).strip("/").split("/") if part and not _HOME_PART.fullmatch(part)]


def _menu_label(part):
    return re.sub(r"[-_]+", " ", re.sub(r"\.(?:html?|php|aspx?|do)$", "", part, flags=re.I))


def _content_section(label):
    label = re.sub(r"^(?:our|latest|recent|related|최근|최신|관련)\s+", "", label.strip(), flags=re.I)
    if label == "기사" or _SECTION_RE["news"].fullmatch(label):
        return "news"
    if _SECTION_RE["case"].fullmatch(label) or _CLIENT_CONTEXT.fullmatch(label) or _DIRECTORY_HEADING.fullmatch(label):
        return "case"
    return ""


def _identity_scope(line, current):
    if heading := _content_section(line):
        return heading
    if any(_SECTION_RE[key].fullmatch(line) for key in ("company", "product", "technology")):
        return ""
    return current


def _homepage_korean_identity(body, names):
    """Find the Korean identity in company copy or legal details outside story lists."""
    aliases = "|".join(r"[ \t]*".join(name) for name in sorted(names, key=len, reverse=True))
    subject = re.compile(rf"(?<!\w)(?:{aliases})(?:은|는)(?=\s)")
    legal_name = re.compile(rf"(?<!\w){_LEGAL_KOREAN}\s*(?:{aliases})(?!\w)")
    section = ""
    lines = body.splitlines()
    for index, raw in enumerate(lines):
        line = raw.strip()
        section = _identity_scope(line, section)
        legal = legal_name.search(line)
        if legal and section != "case" and not _CLIENT_CONTEXT.search(line):
            copyright_near = _COPYRIGHT_OWNER.match(line) or (
                index + 1 < len(lines) and _COPYRIGHT_OWNER.match(lines[index + 1].strip())
            )
            legal_label_end = not line[legal.end():].strip(" .")
            if _FOOTER_DETAIL.search(line) or ((not section or copyright_near) and legal_label_end):
                return True
        if section or _ARTICLE_CREDIT.search(line):
            continue
        for sentence in re.split(r"(?<=[.!?。])\s+", line):
            if subject.search(sentence) and not _CLIENT_CONTEXT.search(sentence):
                return True
    return False


def verify_site(company, url, title, body, candidate) -> bool:
    """Require a matching site and evidence that the page belongs to the company."""
    expected = _public_url(candidate.get("url"), bare=True) if isinstance(candidate, dict) else None
    final = _public_url(url)
    if not final or not expected or _host_key(final) != _host_key(expected) or _non_corporate(final):
        return False
    title, body = str(title or ""), str(body or "")
    if not title or not body.strip() or exp_company.is_error_page(title, 0, _research_rules()):
        return False
    path = _path_parts(final.path)
    if _ARTICLE_PATH.search(final.path) or _PARKED_PAGE.search(title + "\n" + body[:2000]):
        return False
    if len(path) > 1 or (path and not any(
        _SECTION_RE[key].fullmatch(_menu_label(path[0])) for key in ("company", "careers", "ir")
    )):
        return False

    names = _name_keys(company)
    stem = _name_key(_host_parts(final.hostname)[1])
    brands = _brand_keys(title)
    in_title = bool(brands & names)
    in_head = _head_mentions(body, names, stem)
    owners = set()
    copyright_names = set()
    for line in body.splitlines():
        if owner := _OWNER_LABEL.match(line.strip()):
            owners.update(_brand_keys(owner[1]))
        if copyright := _COPYRIGHT_OWNER.match(line.strip()):
            copyright_names.update(_brand_keys(copyright[1]))
    if owners and not (owners & names or (stem in owners and stem in brands)):
        return False
    article_title = _ARTICLE_TITLE.search(title)
    if article_title and not in_title:
        return False
    navigation = sum(bool(pattern.search(body[:6000])) for pattern in _SECTION_RE.values()) >= 2
    korean_home_title = (
        stem in brands and bool(names) and all(re.fullmatch(r"[가-힣]+", name) for name in names)
        and not any(_content_section(part) for part in _TITLE_SEPARATOR.split(title))
    )
    if (korean_home_title and stem in copyright_names and navigation and not article_title
            and _homepage_korean_identity(body, names)):
        return True
    if _ARTICLE_CREDIT.search(body):
        return False
    if in_title and (in_head or (owners | copyright_names) & names):
        return True
    trusted = candidate.get("origin") in ("dart", "ir")
    if in_title and navigation and (trusted or stem in names):
        return True
    if not korean_home_title:
        return False
    if copyright_names and not (stem in copyright_names or copyright_names & names):
        return False
    return in_head or bool((owners | copyright_names) & names)


def _portal_job(parsed):
    if not _portal(parsed):
        return False
    site, _ = _host_parts(parsed.hostname)
    path = unquote(parsed.path).lower().rstrip("/")
    ats_company = posting_parser._extract_company_from_ats_path(parsed.geturl())
    if ats_company and path.split("/")[1] not in _PORTAL_GENERIC_PAGE:
        return True
    if site == "linkedin.com":
        return bool(re.fullmatch(r"/jobs/view/[\w.-]+", path))
    if any(match[1] not in _PORTAL_GENERIC_PAGE for match in _PORTAL_JOB_PATH.finditer(path)):
        return True
    if re.search(r"(?:^|[&])(?:rec_idx|gno|jobid|job_id|posting_id)=[\w-]+(?:&|$)", parsed.query, re.I):
        return True
    tenant = parsed.hostname.removesuffix("." + site)
    return (
        site in ("greetinghr.com", "ninehire.site") and tenant not in (site, "www", "jobs", "help", "support")
        and (not path or bool(_SECTION_RE["careers"].search(_menu_label(path))))
    )


def rank_sections(home_url, links, role="") -> list[dict]:
    """Return primary menus first, followed by alternatives in each section."""
    home = _public_url(home_url, bare=True)
    if not home or _non_corporate(home):
        return []
    home_site, _ = _host_parts(home.hostname)
    role_key = _name_key(role)
    role_group = lexicon.role_group(role) if role_key else None
    other_group = lexicon.load("직무군")["default"] if role_group else None
    ranked = {}

    for link in links:
        if not isinstance(link, dict):
            continue
        href = link.get("url")
        if not isinstance(href, str) or not href.strip() or href.strip().startswith("#"):
            continue
        if any(ord(c) < 32 or c == "\\" for c in href):
            continue
        try:
            parsed = _public_url(urljoin(home.geturl(), href.strip()))
        except ValueError:
            continue
        if not parsed:
            continue
        path = unquote(parsed.path)
        parts = _path_parts(path)
        title = " ".join(str(link.get("text") or "").split())
        if _UTILITY.fullmatch(title) or any(_UTILITY_PATH.fullmatch(_menu_label(part)) for part in parts) or _ASSET.search(path):
            continue
        external = _host_parts(parsed.hostname)[0] != home_site
        if external and not _portal_job(parsed):
            continue
        section_scores = {}
        path_labels = [_menu_label(part) for part in parts]
        for section, pattern in _SECTION_RE.items():
            path_scores = [
                (10 if pattern.fullmatch(label) else 5) + index
                for index, label in enumerate(path_labels) if pattern.search(label)
            ]
            if parsed.hostname != home_site and pattern.fullmatch(parsed.hostname.split(".")[0]):
                path_scores.append(5)
            score = max(path_scores, default=0)
            if pattern.search(title):
                score += 12 if pattern.fullmatch(title) else 8
            if score and (not external or section == "careers"):
                section_scores[section] = score
        if external:
            section_scores.setdefault("careers", 5)
        if not section_scores:
            continue
        section = max(section_scores, key=section_scores.get)
        score = section_scores[section] - 2 * max(0, len(parts) - 1) - 3 * external
        if section == "careers" and role_key:
            if role_key in _name_key(title + " " + path):
                score += 25
            elif role_group != other_group and role_group == lexicon.role_group(title):
                score += 4
        cleaned = exp_company._clean_url(parsed.geturl(), _research_rules())
        key = (_host_key(parsed), parsed.path.rstrip("/"), urlsplit(cleaned).query)
        if key == (_host_key(home), home.path.rstrip("/"), home.query):
            continue
        if key not in ranked or score > ranked[key][0]:
            ranked[key] = (score, {"url": cleaned, "section": section, "title": title or (parts[-1] if parts else parsed.hostname)})

    groups = {section: [] for section in _SECTION_RE}
    for _, item in sorted(ranked.values(), key=lambda row: -row[0]):
        groups[item["section"]].append(item)
    return [item for index in range(max(map(len, groups.values()))) for group in groups.values() for item in group[index:index + 1]]
