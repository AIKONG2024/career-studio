#!/usr/bin/env python3
"""공고 링크 파싱 + DART · KIND · 공식 IR/뉴스룸 기반 기업분석 자료 수집기.

원칙:
- 모든 웹 검색과 원문 수집은 이 Mac의 Aside(tools/aside/run.py)를 통해 수행하고,
  받은 원문은 그대로 <vault>/대상/<회사>/원문/ 에 저장한다(AGENTS.md 규칙 4).
- 사용자가 설정에 무료 OpenDART API 키(dart_api_key)를 입력한 경우,
  공식 opendart.fss.or.kr API에서 기업개황·최근 공시 목록·연결 재무제표를 함께 수집해 원문 폴더에 저장한다.
- 외부 검색에는 공개 회사명과 직무명만 쓰며, 사용자의 경험·자소서·개인정보는 절대 보내지 않는다.
"""
import datetime
import io
import json
import os
import pathlib
import posixpath
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import exp  # noqa: E402
import exp_company  # noqa: E402
import exp_fetch  # noqa: E402

ASIDE_SCRIPT = ROOT / "tools" / "aside" / "run.py"
OPENDART_BASE = "https://opendart.fss.or.kr/api"


def has_aside() -> bool:
    aside_dir = str(ROOT / "tools" / "aside")
    if aside_dir not in sys.path:
        sys.path.insert(0, aside_dir)
    import run as aside_run  # noqa: E402
    return bool(aside_run.find_aside())


def _clean_company_name(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^(?:\(주\)|㈜|주식회사)\s*", "", s)
    s = re.sub(r"\s*(?:\(주\)|㈜|주식회사)$", "", s)
    return s.strip()


def extract_posting_metadata(url: str, fetched: dict) -> dict:
    """v3 통합 정밀 파서(tools/studio_v3/posting_parser.py)로 회사명 · 직무명 · 마감일 · 자소서 문항을 추출한다."""
    v3_dir = ROOT / "tools" / "studio_v3"
    if str(v3_dir) not in sys.path:
        sys.path.insert(0, str(v3_dir))
    import posting_parser  # noqa: E402
    return posting_parser.extract_posting_metadata(url, fetched)


def fetch_posting_smart(url: str) -> dict:
    """공고 링크 1개로 Aside 원문 수집 + 메타데이터 정밀 추출을 한 번에 수행한다."""
    if not has_aside():
        raise exp.ExpError(
            "no_aside",
            "Aside가 없어서 공고 링크를 자동으로 받지 못했어요. 공고 글을 직접 붙여 넣어 주세요.",
        )
    try:
        got = exp_fetch.fetch(url)
    except exp.ExpError as e:
        if e.code in ("bad_url", "bad_id", "ssrf", "no_aside"):
            raise
        raise exp.ExpError(
            e.code or "fetch_failed",
            "공고 페이지를 자동으로 가져오지 못했어요. 공고 글을 직접 붙여 넣어 주세요.",
        ) from e
    return extract_posting_metadata(url, got)


SEARCH_WALLS = []   # 검색이 로그인 · 봇 확인 화면이었던 주소. 부른 쪽이 읽고 비운다
_SEARCH_HOST = r"(?:^|\.)google\.(?:com|co\.kr)$"
_SEARCH_RELAY = r"^/(?:goto|url|imgres|aclk)(?:[/.;]|$)"
_PRIVATE_HOST = r"^(?:accounts?|auth|login|sso)\."
_PRIVATE_PATH = r"(?:^|/)(?:accounts?|auth|authorize|login|log-in|log_in|signin|sign-in|sign_in|sso|oauth2?|captcha|challenge|sorry|mypage|my-page|dashboard|private|admin)(?:[/.;]|$)"


def research_page_policy(rules):
    """브라우저에서도 마지막 주소가 금지된 곳이면 본문을 읽지 않도록 같은 규칙을 보낸다."""
    return {"noAutoHosts": [rule["host"] for rule in rules.get("no_auto_read", [])],
            "bodyMin": rules.get("min_page_chars", 180),
            "privateHost": _PRIVATE_HOST, "privatePath": _PRIVATE_PATH,
            "relayHost": _SEARCH_HOST, "relayPath": _SEARCH_RELAY}


def check_research_url(url, rules, *, resolve=True) -> str:
    """공개 자료 주소를 확인한다. 검색이나 DOM에서 읽은 후보는 접근 직전에 DNS도 확인한다."""
    if not isinstance(url, str) or re.search(r"[\\\x00-\x1f\x7f]", url):
        raise exp.ExpError("bad_url", "주소에 사용할 수 없는 문자가 있어요.")
    url = exp_fetch.check_url(url, resolve=None)
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        raise exp.ExpError("bad_url", "공개 사이트의 전체 주소를 확인해 주세요.")
    host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    if "%" in parts.netloc or (parts.port is not None and parts.port == 0):
        raise exp.ExpError("bad_url", "주소에 사용할 수 없는 호스트나 포트예요.")
    path = "/" + posixpath.normpath(urllib.parse.unquote(parts.path).lower()).lstrip("/")
    skip = exp_company.no_auto_read(parts.scheme + "://" + host, rules)
    if skip:
        raise exp.ExpError("no_auto_read", skip["reason"])
    if re.search(_SEARCH_HOST, host) and re.search(_SEARCH_RELAY, path):
        raise exp.ExpError("no_auto_read", "검색 결과의 경유 주소는 열지 않아요.")
    if re.search(_PRIVATE_HOST, host) or re.search(_PRIVATE_PATH, path):
        raise exp.ExpError("no_auto_read", exp_fetch.BLOCKED_MESSAGE)
    if resolve:
        exp_fetch.check_url(url)
    return url


def _public_search_results(rows):
    rules = exp_company.load_rules()
    for row in rows:
        if not isinstance(row, dict):
            continue
        urls = {}
        for key in ("url", "site_url"):
            if key == "site_url" and key not in row:
                continue
            try:
                url = check_research_url(row.get(key) or "", rules, resolve=False)
            except (ValueError, exp.ExpError):
                url = ""
            urls[key] = url
        if urls.get("site_url"):
            site = urllib.parse.urlsplit(urls["site_url"])
            if site.path not in ("", "/") or site.query or site.fragment:
                urls["site_url"] = ""
        if any(urls.values()):
            yield {**row, **urls}


def _aside_search(query: str, timeout: int = 60) -> list:
    if not has_aside():
        return []
    with tempfile.TemporaryDirectory(prefix="jaso-intel-") as d:
        out = str(pathlib.Path(d) / "s")
        code, _, _ = exp_fetch._plain(
            [sys.executable, str(ASIDE_SCRIPT), "search", "--studio", "--q", query, "--out", out],
            None,
            str(ROOT),
            timeout,
        )
        if code != 0:
            return []
        try:
            got = json.loads(pathlib.Path(out + ".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    found = list(_public_search_results(got.get("results") or []))
    # 결과가 하나라도 있으면 막힌 화면이 아니다(결과 글에 '로그인 후 이용' 같은 말이 있을 수 있다)
    if not found and exp_fetch.blocked_reason(got.get("url"), got.get("title"), got.get("text")):
        SEARCH_WALLS.append(got.get("url") or "")
    return found


def _aside_fetch_to(url: str, dest_no_ext: pathlib.Path, wait_ms: int = 4500, timeout: int = 60, *,
                    link_policy=None) -> tuple:
    if not has_aside():
        return "", ""
    check_research_url(url, exp_company.load_rules(), resolve=False)
    cmd = [sys.executable, str(ASIDE_SCRIPT), "fetch", "--url", url, "--wait", str(wait_ms), "--settle", "--out", str(dest_no_ext)]
    if link_policy is not None:
        cmd += ["--links", "--research-links", json.dumps(link_policy)]
    code, _, _ = exp_fetch._plain(cmd, None, str(ROOT), timeout)
    if code != 0:
        return "", ""
    return exp_fetch.read_saved(str(dest_no_ext) + ".txt")


def _http_get_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "JasoStudio/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# OpenDART 의 status 값을 사람 말로. '013'(자료 없음)은 오류가 아니다
_OPENDART_STATUS = {
    "010": "등록되지 않은 인증키예요. 설정의 OpenDART 인증키를 확인해 주세요.",
    "011": "지금 쓸 수 없는 인증키예요. OpenDART 에서 키 상태를 확인해 주세요.",
    "012": "이 인터넷 주소에서는 쓸 수 없는 인증키예요.",
    "020": "요청 한도를 넘었어요. 잠시 뒤나 내일 다시 모아 주세요.",
    "800": "OpenDART 가 점검 중이에요. 잠시 뒤 다시 모아 주세요.",
    "901": "인증키의 사용 기간이 끝났어요. OpenDART 에서 키를 확인해 주세요.",
}


def _opendart_status(status) -> str:
    status = str(status or "")
    if status in ("", "000", "013"):
        return ""
    return "OpenDART: " + _OPENDART_STATUS.get(status, "자료를 받지 못했어요(오류 번호 %s)." % status[:3])


def _opendart_refusal(raw: bytes) -> str:
    """기업 목록 대신 온 답(XML 또는 JSON)에서 status 를 읽는다."""
    m = re.search(r'status\W{0,4}(\d{3})', raw[:600].decode("utf-8", errors="replace"))
    return (m and _opendart_status(m.group(1))) or "OpenDART 기업코드 목록을 받지 못했어요."


def _opendart_table(rows: list, year: int, basis: str) -> dict:
    """사업보고서 한 번의 답(당기 · 전기 · 전전기)으로 3개년 표를 만든다. 없는 계정은 빈 값. AI 를 거치지 않고 그린다."""
    names = {"revenue": ("매출액", "영업수익", "수익(매출액)"), "op": ("영업이익", "영업이익(손실)"),
             "net": ("당기순이익", "당기순이익(손실)")}
    found = {key: next((r for r in rows if (r.get("account_nm") or "").strip() in want), {}) for key, want in names.items()}
    first = next((r for r in found.values() if r), {})
    years = [
        {"year": year - back, **{key: (r.get(column) or "").strip() for key, r in found.items()}}
        for back, column in ((2, "bfefrmtrm_amount"), (1, "frmtrm_amount"), (0, "thstrm_amount"))
    ]
    return {"years": years, "basis": basis, "unit": first.get("currency") or "KRW", "rcept_no": first.get("rcept_no") or ""}


def _opendart_lookup(company: str, api_key: str, cache_dir: pathlib.Path) -> dict:
    """선택적 OpenDART 공식 API 연동(사용자가 API 키를 설정했을 때만 동작)."""
    key = (api_key or "").strip()
    if not key:
        return {}
    clean_co = _clean_company_name(company)
    if not clean_co:
        return {}
    out = {"enabled": True, "corp_code": "", "company_info": None, "disclosures": [], "financials": [], "error": ""}
    try:
        # 1) corpCode.xml 7일 캐싱 (로컬 스튜디오 캐시)
        cache_dir.mkdir(parents=True, exist_ok=True)
        corp_xml = cache_dir / "opendart_corpcode.xml"
        stale = True
        if corp_xml.is_file():
            age_s = datetime.datetime.now().timestamp() - corp_xml.stat().st_mtime
            stale = age_s > 7 * 86400
        if stale:
            raw_zip = _http_get_bytes(
                "%s/corpCode.xml?crtfc_key=%s" % (OPENDART_BASE, urllib.parse.quote(key)),
                timeout=30,
            )
            if not zipfile.is_zipfile(io.BytesIO(raw_zip)):
                out["error"] = _opendart_refusal(raw_zip)
                return out
            with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
                xml_name = next((n for n in zf.namelist() if n.lower().endswith(".xml")), None)
                if xml_name:
                    corp_xml.write_bytes(zf.read(xml_name))
        if not corp_xml.is_file():
            out["error"] = "OpenDART 기업코드 목록을 받지 못했어요."
            return out

        tree = ET.parse(str(corp_xml))
        root_el = tree.getroot()
        target_plain = re.sub(r"\s+", "", clean_co).lower()
        exact = {}        # 이름이 똑같은 법인은 고유 기업코드로 센다.
        similar = []      # 이름을 품은 상장 회사들(고르지 않고 보여 주기만 한다)
        for item in root_el.findall("list"):
            cname = (item.findtext("corp_name") or "").strip()
            ccode = (item.findtext("corp_code") or "").strip()
            scode = (item.findtext("stock_code") or "").strip()
            cplain = re.sub(r"\(주\)|㈜|주식회사|\s+", "", cname).lower()
            if not ccode:
                continue
            if cplain == target_plain:
                exact[ccode] = (ccode, cname, scode)
            elif target_plain in cplain and scode:
                similar.append((ccode, cname, scode))

        if len(exact) != 1:
            # 다른 회사를 말없이 고르지 않는다. 후보를 보여 주고 정식 이름은 사용자가 정한다
            if exact:
                rows = sorted(exact.values(), key=lambda row: not row[2])[:6]
                out["candidates"] = ["%s(%s, 기업코드 %s)" % (n, "종목코드 " + s if s else "비상장", c)
                                     for c, n, s in rows]
                out["error"] = "OpenDART에 '%s' 이름의 회사가 %d곳이라 고르지 않았어요." % (clean_co, len(exact))
            elif similar:
                out["candidates"] = ["%s(%s)" % (n, s) for _, n, s in similar[:6]]
                out["error"] = ("OpenDART에 '%s' 이름과 똑같은 회사가 없어 고르지 않았어요. 비슷한 이름: %s"
                                % (clean_co, ", ".join(out["candidates"][:4])))
            else:
                out["error"] = "OpenDART에서 '%s' 회사를 찾지 못했어요(비상장이나 외국 법인일 수 있어요)." % clean_co
            return out

        corp_code, corp_name, stock_code = next(iter(exact.values()))
        out["corp_code"] = corp_code
        out["corp_name"] = corp_name
        out["stock_code"] = stock_code

        # 2) 기업개황
        info_raw = json.loads(
            _http_get_bytes(
                "%s/company.json?crtfc_key=%s&corp_code=%s" % (OPENDART_BASE, urllib.parse.quote(key), corp_code)
            ).decode("utf-8", errors="replace")
        )
        out["error"] = _opendart_status(info_raw.get("status"))
        if info_raw.get("status") == "000":
            out["company_info"] = {
                "corp_name": info_raw.get("corp_name") or corp_name,
                "ceo_nm": info_raw.get("ceo_nm") or "",
                "corp_cls": {"Y": "유가증권(KOSPI)", "K": "코스닥(KOSDAQ)", "N": "코넥스", "E": "기타법인"}.get(
                    info_raw.get("corp_cls") or "", ""
                ),
                "hm_url": info_raw.get("hm_url") or "",
                "est_dt": info_raw.get("est_dt") or "",
                "adres": info_raw.get("adres") or "",
                "induty_code": info_raw.get("induty_code") or "",
            }
            out["ir_url"] = info_raw.get("ir_url") or ""

        # 3) 최근 1년 주요 공시 목록 (최대 12건)
        bgn = (datetime.date.today() - datetime.timedelta(days=365)).strftime("%Y%m%d")
        list_raw = json.loads(
            _http_get_bytes(
                "%s/list.json?crtfc_key=%s&corp_code=%s&bgn_de=%s&page_count=15"
                % (OPENDART_BASE, urllib.parse.quote(key), corp_code, bgn)
            ).decode("utf-8", errors="replace")
        )
        out["error"] = out["error"] or _opendart_status(list_raw.get("status"))
        if list_raw.get("status") == "000":
            for r in (list_raw.get("list") or [])[:12]:
                rno = r.get("rcept_no") or ""
                dt = r.get("rcept_dt") or ""
                dt_fmt = "%s-%s-%s" % (dt[:4], dt[4:6], dt[6:8]) if len(dt) == 8 else dt
                out["disclosures"].append({
                    "source": "DART",
                    "date": dt_fmt,
                    "title": r.get("report_nm") or "",
                    "flr_nm": r.get("flr_nm") or "",
                    "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=%s" % rno if rno else "",
                })

        # 4) 최근 결산 주요 재무제표 (사업보고서 11011 기준 최근 2개년 시도)
        cur_year = datetime.date.today().year
        for yr in (cur_year - 1, cur_year - 2):
            try:
                fin_raw = json.loads(
                    _http_get_bytes(
                        "%s/fnlttSinglAcnt.json?crtfc_key=%s&corp_code=%s&bsns_year=%d&reprt_code=11011"
                        % (OPENDART_BASE, urllib.parse.quote(key), corp_code, yr)
                    ).decode("utf-8", errors="replace")
                )
            except Exception:
                continue
            out["error"] = out["error"] or _opendart_status(fin_raw.get("status"))
            if fin_raw.get("status") == "000" and fin_raw.get("list"):
                rows = [r for r in fin_raw["list"] if r.get("fs_div") == "CFS"] or fin_raw["list"]
                picked_fin = {}
                for r in rows:
                    nm = (r.get("account_nm") or "").strip()
                    if nm in ("매출액", "영업수익", "수익(매출액)") and "revenue" not in picked_fin:
                        picked_fin["revenue"] = r.get("thstrm_amount") or ""
                        picked_fin["prev_revenue"] = r.get("frmtrm_amount") or ""
                    elif nm in ("영업이익", "영업이익(손실)") and "op" not in picked_fin:
                        picked_fin["op"] = r.get("thstrm_amount") or ""
                        picked_fin["prev_op"] = r.get("frmtrm_amount") or ""
                    elif nm in ("당기순이익", "당기순이익(손실)") and "net" not in picked_fin:
                        picked_fin["net"] = r.get("thstrm_amount") or ""
                if picked_fin:
                    basis = "연결" if rows[0].get("fs_div") == "CFS" else "별도"
                    out["financials"].append({"year": str(yr), "basis": basis + " 사업보고서", **picked_fin})
                    out["table"] = _opendart_table(rows, yr, basis)
                    break
    except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as e:
        # 오류 글에는 인증키가 든 주소가 섞일 수 있어 그대로 옮기지 않는다
        out["error"] = ("OpenDART 에 연결하지 못했어요. 인터넷 연결을 확인하고 다시 모아 주세요." if isinstance(e, OSError)
                        else "OpenDART 의 답을 읽지 못했어요. 잠시 뒤 다시 모아 주세요.")
    return out


def collect_company_intel_sources(
    ws,
    company: str,
    role_title: str = "",
    posting_url: str = "",
    dart_api_key: str = "",
    cache_dir: pathlib.Path = None,
) -> dict:
    """DART · KIND · 공식 IR/실적 · 뉴스룸 · 인재상을 Aside(및 선택 OpenDART)로 수집하고
    <vault>/대상/<회사>/원문/ 에 원문 그대로 저장한다."""
    clean_co = _clean_company_name(company)
    if not clean_co:
        raise exp.ExpError("bad_id", "기업 분석을 하려면 회사 이름이 필요합니다.")

    rules = exp_company.load_rules()
    exclude_res = [re.compile(p) for p in (rules.get("exclude_hosts") or [])]

    raw_folder = ws.root / ws.forms.company_dir / exp.nfc(clean_co) / "원문"
    raw_folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    # 1) 선택적 OpenDART 공식 API 조회
    opendart = _opendart_lookup(clean_co, dart_api_key, cache_dir or (ws.root / "스튜디오" / "cache"))
    aside_ok = has_aside()
    if not aside_ok and not opendart.get("corp_code"):
        raise exp.ExpError(
            "no_aside",
            "Aside가 없어서 기업 자료를 자동으로 모으지 못했어요. OpenDART 인증키를 설정하거나 회사 자료를 직접 붙여 넣어 주세요.",
        )
    saved_sources = []
    if opendart.get("corp_code"):
        od_file = raw_folder / ("%s_0_opendart.json" % stamp)
        od_file.write_text(json.dumps(opendart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        saved_sources.append({
            "kind": "OpenDART",
            "title": "%s OpenDART 기업개황 · 공시 · 재무제표" % (opendart.get("corp_name") or clean_co),
            "url": "https://dart.fss.or.kr/dsab001/main.do",
            "file": od_file.resolve().relative_to(ws.root.resolve()).as_posix(),
            "snippet": "",
            "chars": od_file.stat().st_size,
            "body_excerpt": json.dumps(opendart, ensure_ascii=False)[:4500],
        })

    # 2) Aside 웹 검색 — DART / KIND / 공식 실적·IR / 뉴스룸·전략 / 회사소개·인재상
    search_specs = [
        ("DART", 'site:dart.fss.or.kr "%s" 사업보고서 OR 분기보고서 OR 주요사항보고서' % clean_co),
        ("KIND", 'site:kind.krx.co.kr "%s" 공시 OR 실적 OR 수주 OR 투자' % clean_co),
        ("IR·실적", '"%s" 경영실적 매출 영업이익 IR 사업보고서' % clean_co),
        ("뉴스룸·전략", '"%s" 뉴스룸 보도자료 신규 투자 사업 전략' % clean_co),
        ("회사·직무", '"%s" 회사소개 핵심사업 인재상 %s' % (clean_co, (role_title or "")[:24])),
    ]

    dart_hits = []
    kind_hits = []
    fetch_candidates = []
    seen_urls = set()

    for kind, q in search_specs:
        results = _aside_search(q, timeout=55)
        for r in results[:6]:
            u = (r.get("url") or "").strip()
            try:
                u = exp_fetch.check_url(u)
            except exp.ExpError:
                continue
            clean_u = exp_company._clean_url(u)
            if clean_u in seen_urls or exp_company.no_auto_read(clean_u, rules):
                continue
            host = (urllib.parse.urlsplit(clean_u).hostname or "").lower()
            # DART/KIND는 예외로 항상 보존, 그 외는 리뷰/블로그/커뮤니티 제외
            if kind not in ("DART", "KIND") and any(rx.search(host) for rx in exclude_res):
                continue
            seen_urls.add(clean_u)
            entry = {
                "kind": kind,
                "title": str(r.get("title") or "")[:140],
                "url": clean_u,
                "host": host,
                "snippet": str(r.get("snippet") or "")[:320],
            }
            if kind == "DART" or "dart.fss.or.kr" in host:
                dart_hits.append(entry)
            elif kind == "KIND" or "kind.krx.co.kr" in host:
                kind_hits.append(entry)
                if clean_u.lower().endswith((".htm", ".html")):
                    fetch_candidates.append(entry)
            else:
                if not clean_u.lower().endswith(".pdf"):
                    fetch_candidates.append(entry)

    # DART / KIND 검색 스니펫·링크 장부도 원문 폴더에 보존 (근거 추적!)
    if dart_hits or kind_hits:
        disc_file = raw_folder / ("%s_dart_kind_search.json" % stamp)
        disc_payload = {"company": clean_co, "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "dart": dart_hits, "kind": kind_hits}
        disc_file.write_text(json.dumps(disc_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rel_disc = disc_file.resolve().relative_to(ws.root.resolve()).as_posix()
        for h in (dart_hits[:5] + kind_hits[:5]):
            saved_sources.append({
                "kind": "DART" if "dart.fss.or.kr" in h["host"] else "KIND",
                "title": h["title"] or h["url"],
                "url": h["url"],
                "file": rel_disc,
                "snippet": h["snippet"],
                "chars": len(h["snippet"]),
                "body_excerpt": "%s\n%s" % (h["title"], h["snippet"]),
            })

    # 3) 공식 IR·실적·뉴스룸·회사소개·KIND HTML 중 상위 4건 원문 본문 수집 (Aside fetch)
    # 공식 도메인·IR·뉴스룸 우선 정렬
    plain_co = exp_company._plain(clean_co)
    def _rank_cand(it):
        sc = 0
        if it["kind"] == "IR·실적":
            sc += 4
        elif it["kind"] == "뉴스룸·전략":
            sc += 3
        elif it["kind"] == "KIND":
            sc += 3
        if plain_co and plain_co in exp_company._plain(it["title"] + " " + it["host"]):
            sc += 2
        if any(w in (it["url"] + " " + it["title"]).lower() for w in ("ir", "earning", "실적", "news", "뉴스", "about", "company", "business", "sustainability")):
            sc += 2
        return -sc

    fetch_candidates.sort(key=_rank_cand)
    fetched_count = 0
    for idx, cand in enumerate(fetch_candidates[:4], 1):
        host_slug = re.sub(r"[^0-9A-Za-z.-]", "", cand["host"])[:36] or "site"
        dest = raw_folder / ("%s_%d_%s" % (stamp, idx, host_slug))
        ftitle, fbody = _aside_fetch_to(cand["url"], dest, wait_ms=4200, timeout=50)
        fbody = exp_fetch.tidy(fbody)
        saved_path = pathlib.Path(str(dest) + ".txt")
        if exp_company.no_auto_read(exp_fetch.saved_url(saved_path), rules):   # 그리로 넘어간 것도 남기지 않는다
            saved_path.unlink(missing_ok=True)
            continue
        if len(fbody) >= rules["min_page_chars"]:
            rel = saved_path.resolve().relative_to(ws.root.resolve()).as_posix()
            saved_sources.append({
                "kind": cand["kind"],
                "title": (ftitle or cand["title"] or cand["host"])[:140],
                "url": cand["url"],
                "file": rel,
                "snippet": cand["snippet"],
                "chars": len(fbody),
                "body_excerpt": fbody[:4200],
            })
            fetched_count += 1
        else:
            # 본문이 막혀 있거나 짧으면 검색 스니펫만 출처로 남김 (추측 금지)
            try:
                pathlib.Path(str(dest) + ".txt").unlink(missing_ok=True)
            except OSError:
                pass
            if cand["snippet"]:
                saved_sources.append({
                    "kind": cand["kind"],
                    "title": cand["title"] or cand["host"],
                    "url": cand["url"],
                    "file": "",
                    "snippet": cand["snippet"],
                    "chars": len(cand["snippet"]),
                    "body_excerpt": "%s\n%s" % (cand["title"], cand["snippet"]),
                })

    # DART / KIND 직접 바로가기 링크
    dart_direct = next((h["url"] for h in dart_hits if "naviCrpCik" in h["url"] or "dsaf" in h["url"]), "") or (
        "https://dart.fss.or.kr/dsab001/main.do"
    )
    kind_direct = next((h["url"] for h in kind_hits), "") or (
        "https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage"
    )

    return {
        "company": clean_co,
        "collected_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "aside_available": has_aside(),
        "opendart_enabled": bool(opendart.get("corp_code")),
        "opendart_note": opendart.get("error") or "",
        "dart_url": dart_direct,
        "kind_url": kind_direct,
        "counts": {
            "dart": len(dart_hits) + len(opendart.get("disclosures") or []),
            "kind": len(kind_hits),
            "fetched_pages": fetched_count,
            "total_sources": len(saved_sources),
        },
        "sources": saved_sources,
    }
