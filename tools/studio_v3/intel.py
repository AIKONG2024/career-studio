#!/usr/bin/env python3
"""v3 공고 링크 파싱 + DART · KIND · 실적/재무 · 공식 IR/뉴스룸 수집기 (영문 ASCII 저장 경로).

Aside 조사 보고서(sources/2026-12-14_v3_blueprint/report.md)의 5단계 기업분석 프레임워크와
직무군별 DART 체크포인트를 그대로 반영하며, 타사 공시·일반 목록 페이지 노이즈를 걸러내고
실제 연간/분기 매출·영업이익·사업부 비중·현금흐름 수치가 담긴 원문을 우선 확보한다.
"""
import contextvars
import datetime
import functools
import json
import pathlib
import re
import secrets
import sys
import tempfile
import threading
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio", ROOT / "tools" / "studio_v3"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import company_intel as v2_intel  # noqa: E402
import exp_company  # noqa: E402
import exp_fetch  # noqa: E402
import posting_parser  # noqa: E402
import research_plan  # noqa: E402
import research_browser  # noqa: E402
import research_sources  # noqa: E402
import official_collection  # noqa: E402

# Aside 조사(310, 311, 312) 기반 직무군별 DART·공시 핵심 확인 포인트
ROLE_MUST_KNOW_LENS = {
    "생산·제조": {
        "dart_focus": "II. 사업의 내용 → 원재료 및 생산설비(공장 거점, 생산능력, 가동률, 설비투자 CAPEX)",
        "checklist": [
            "주요 생산 거점(국내·해외 공장)과 최근 증설·자동화(스마트팩토리) 투자",
            "주력 제품 원재료 수급 구조와 원가 변동 요인",
            "생산능력·가동률 흐름 및 현장 안전·품질·수율 과제",
        ],
    },
    "품질": {
        "dart_focus": "II. 사업의 내용 → 원재료·생산설비·주요 제품 / 우발부채·리콜·인증 이슈",
        "checklist": [
            "핵심 제품군의 품질 기준, 국제 인증, 규제 변화(환경·안전)",
            "최근 리콜·클레임·품질보증충당부채 등 품질 리스크와 개선 방향",
            "생산 공정·협력사 품질 관리 체계 및 데이터 기반 불량 예방 과제",
        ],
    },
    "연구개발": {
        "dart_focus": "II. 사업의 내용 → 주요 계약 및 연구개발활동(R&D 비용·매출 대비 비중·연구실적·특허)",
        "checklist": [
            "매출 대비 연구개발비(R&D) 투자 추이와 핵심 연구 과제",
            "사업보고서에 공식 표기된 차세대 기술·신제품 파이프라인 명칭",
            "경쟁사 대비 기술 격차·지식재산권(특허) 및 상용화 병목",
        ],
    },
    "IT·SW": {
        "dart_focus": "II. 사업의 내용 → 주요 서비스·디지털 전환(DX)·연구개발활동 및 플랫폼 지표",
        "checklist": [
            "핵심 서비스/플랫폼 아키텍처 방향성과 트래픽·고객 규모",
            "최근 IT·클라우드·보안·DX 투자 공시 및 신규 서비스 출시 이슈",
            "기술 부채·장애 안정성·개발 생산성 등 회사가 강조하는 엔지니어링 과제",
        ],
    },
    "데이터·AI": {
        "dart_focus": "II. 사업의 내용 → 연구개발활동·신사업(AI/데이터 전환)·기타 참고사항",
        "checklist": [
            "본업(제조·금융·플랫폼 등)에서 AI·데이터를 실제로 수익/효율에 연결하려는 지점",
            "R&D 투자 방향, AI/자동화 관련 공식 보도·파트너십·신규 인프라 투자",
            "현업 데이터 품질·실시간 운영·규제(개인정보/보안) 제약",
        ],
    },
    "영업·마케팅": {
        "dart_focus": "II. 사업의 내용 → 매출 및 수주상황(판매경로·내수/수출 비중·주요 고객사·판촉비)",
        "checklist": [
            "사업부별 매출 비중, 내수 대 수출 비율, 핵심 고객사·판매 채널",
            "광고선전비·판매촉진비 흐름 대비 매출 성장 효율",
            "경쟁사 대비 가격·브랜드 포지셔닝과 신규 시장 확장 전략",
        ],
    },
    "구매·물류": {
        "dart_focus": "II. 사업의 내용 → 원재료 및 생산설비(주요 원재료 가격 추이·매입처·수출입)",
        "checklist": [
            "핵심 원재료·부품의 조달처 구조와 단가 변동 리스크",
            "글로벌 공급망(관세·환율·물류비) 변화가 영업이익에 미치는 영향",
            "재고회전·납기 안정화·원가 절감 과제",
        ],
    },
    "경영지원": {
        "dart_focus": "III. 재무에 관한 사항 + 이사의 경영진단 및 분석의견 + 현금흐름표",
        "checklist": [
            "매출·영업이익·부채비율·현금흐름(영업/투자/재무 부호)으로 본 경영 체질",
            "경영진(이사의 경영진단·신년사)이 꼽은 올해 기회와 위협 요인",
            "신사업 투자 우선순위, 조직 확장·효율화 및 대외 규제 리스크",
        ],
    },
    "금융": {
        "dart_focus": "III. 재무에 관한 사항 + 위험관리·건전성 지표 + 이사의 경영진단",
        "checklist": [
            "수익 구조(이자·수수료·운용)와 금리·환율 변동에 따른 실적 민감도",
            "자본적정성·건전성 지표 및 디지털 금융 신사업 방향",
            "금융 규제·소비자 보호·리스크 관리 이슈",
        ],
    },
}

# DART/KIND 일반 목록 페이지(특정 회사 공시가 아닌 노이즈) 차단 패턴
GENERIC_DISC_RE = re.compile(
    r"^(오늘의 공시|최근공시|통합검색|공시서류검색|상세검색|정기공시 항목별 검색|전체\s*\d+건)",
    re.I,
)
BRACKET_CO_RE = re.compile(r"^\s*\[([^\]]{2,20})\]")
STOCK_CODE_TITLE_RE = re.compile(r"\(\s*\d{6}(?:\.[A-Za-z]{2})?\s*\)")
DEFAULT_DART_URL = "https://dart.fss.or.kr/dsab001/main.do"
DEFAULT_KIND_URL = "https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage"
OTHER_COMPANY_NOTE = "다른 회사의 자료일 수 있음"
USER_INTEL_KIND = "내가 넣은 자료"
MAX_USER_INTEL_CHARS = 80000

def clean_fetched_intel_body(body: str) -> str:
    """받은 기업 자료를 넣기 전에 다듬는 한 곳(모으기와 주소 읽기가 같이 쓴다)."""
    return exp_fetch.tidy(body)


ERROR_PAGE = "없는 페이지이거나 사이트가 오류 화면을 보여 읽지 않았어요. 주소가 맞는지 봐 주세요."
READ_FAILED = "이 페이지의 글을 다루다 문제가 생겨 읽지 못했어요."
NOT_PUBLIC = "공개된 인터넷 주소가 아니라 읽지 않았어요. http:// 또는 https:// 로 시작하는 주소인지 봐 주세요."


def _refused(url: str, rules: dict) -> str:
    """열거나 저장하면 안 되는 주소면 그 까닭, 아니면 빈 값."""
    try:
        skip = exp_company.no_auto_read(url, rules)
        if not skip:
            exp_fetch.check_url(url)
    except Exception:
        return NOT_PUBLIC
    return skip["reason"] if skip else ""


def _safe_browser_fetch_to(browser, url: str, dest: pathlib.Path, rules: dict, wait_ms: int = 4000, timeout: int = 45,
                           *, links=None) -> tuple:
    """페이지를 받는다. 넘어간 마지막 주소도 다시 보고, 내부망이나 자동으로 읽지 않는 곳이면 받은 것을 버린다.

    반환: (title, body, 읽지 않은 까닭). 까닭은 주소 때문에 읽지 않았을 때만 있고, 읽지 못한 까닭은 browser.unread 에 둔다.
    """
    why = _refused(url, rules)
    if why:
        return "", "", why
    txt_path = pathlib.Path(str(dest) + ".txt")
    try:
        linked = getattr(browser, "fetch_links_to", None)
        if links is not None and callable(linked):
            ftitle, fbody, menu = linked(url, dest, wait_ms=wait_ms, timeout=timeout)
            links.extend(item for item in menu or [] if isinstance(item, dict))
        else:
            ftitle, fbody = browser.fetch_to(url, dest, wait_ms=wait_ms, timeout=timeout)
    except v2_intel.exp.ExpError as e:
        return "", "", e.message if e.code == "no_auto_read" else NOT_PUBLIC
    except Exception:   # 한 쪽이 이상해도 나머지 주소는 읽는다
        ftitle, fbody, browser.unread[url] = "", "", READ_FAILED
    final_url = exp_fetch.saved_url(txt_path)
    why = _refused(final_url, rules) if final_url else ""
    if fbody and not why and exp_company.is_error_page(ftitle, exp_fetch.saved_status(txt_path), rules):
        ftitle, fbody, browser.unread[url] = "", "", ERROR_PAGE
    if why or not fbody:
        txt_path.unlink(missing_ok=True)
        return "", "", why
    return ftitle, fbody, ""


def lens_for_job_group(job_group: str) -> dict:
    return ROLE_MUST_KNOW_LENS.get(job_group) or {
        "dart_focus": "II. 사업의 내용(사업 개요·매출 구조) + III. 재무(매출·영업이익 추이) + 이사의 경영진단",
        "checklist": [
            "이 회사가 어떤 제품·서비스로 돈을 버는지(사업부별 매출 구조와 공식 명칭)",
            "최근 매출·영업이익 흐름과 현금흐름 체질",
            "최근 공시·뉴스룸에서 강조하는 신사업·핵심 과제와 지원 직무의 연결점",
        ],
    }


def _company_aliases(clean_co: str) -> list:
    base = exp_company._plain(clean_co)
    out = [base] if base else []
    # 영문+한글 병기 회사명 분리 (예: "HNIX 에이치엔아이엑스" -> ["hnix에이치엔아이엑스", "hnix", "에이치엔아이엑스"])
    for tok in re.split(r"[\s()/]+", clean_co or ""):
        pt = exp_company._plain(tok)
        if len(pt) >= 2:
            out.append(pt)
    # 흔한 약칭 보강 (예: 현대자동차 -> 현대차)
    if base.endswith("자동차") and len(base) > 3:
        out.append(base[:-3] + "차")
    if base.endswith("전자") and len(base) > 2:
        out.append(base)
    return list(dict.fromkeys(x for x in out if len(x) >= 2))


def _is_other_company_title(title: str, aliases: list) -> bool:
    """제목 앞에 [SK네트웍스] 등 명백한 타사 브래킷이 붙어 있으면 제외한다."""
    m = BRACKET_CO_RE.match(title or "")
    if not m:
        return False
    bracket = exp_company._plain(m.group(1))
    if not bracket or len(bracket) < 2:
        return False
    # 기사 말머리([단독], [속보], [기자수첩], [공시]) 등은 타사가 아님
    if bracket in ("단독", "속보", "공시", "특징주", "종합", "기자수첩", "인터뷰", "기획", "이슈", "리포트", "ir", "pr"):
        return False
    return not any(al in bracket or bracket in al for al in aliases)


def _body_belongs_to_other_company(body: str, aliases: list) -> bool:
    """KIND/DART 공시 본문의 '회 사 명 :' 줄이 명백히 다른 회사(예: 현대모비스)면 걸러낸다."""
    head = (body or "")[:1200]
    m = re.search(r"회\s*사\s*명\s*[:：]\s*([^\n]{2,40})", head)
    if not m:
        return False
    found = exp_company._plain(m.group(1))
    if not found:
        return False
    return not any(al in found or found in al for al in aliases)


def _build_company_aliases(clean_co: str, stock_name: str = "") -> list:
    out = _company_aliases(clean_co)
    if stock_name:
        clean_stock = v2_intel._clean_company_name(stock_name)
        for al in _company_aliases(clean_stock):
            if al not in out:
                out.append(al)
    return out


def is_likely_other_company_source(item: dict, aliases: list) -> bool:
    """받은 자료의 제목과 본문에서 대상 회사 이름을 확인해, 다른 회사의 자료로 보이면 True 를 돌려준다."""
    if not isinstance(item, dict) or not aliases:
        return False
    kind = str(item.get("kind") or "")
    if item.get("user_added") or kind == USER_INTEL_KIND or kind == "OpenDART":
        return False
    title = str(item.get("title") or "")
    body = str(item.get("body_excerpt") or item.get("snippet") or "")
    url = str(item.get("url") or "")
    title_plain = exp_company._plain(title)
    body_plain = exp_company._plain(body)
    in_title = any(al in title_plain for al in aliases)
    in_body = any(al in body_plain for al in aliases)

    if _is_other_company_title(title, aliases):
        return True
    if _body_belongs_to_other_company(body, aliases):
        return True
    if item.get("official_section") and exp_company._plain(item.get("source_company") or "") in aliases:
        # 확인한 본사 메뉴의 하위 페이지에 회사 이름이 매번 반복되지는 않는다.
        return False

    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    is_disclosure_snippet = kind in ("DART", "KIND") or "dart.fss.or.kr" in host or "kind.krx.co.kr" in host
    if is_disclosure_snippet:
        # DART/KIND 검색 결과는 스니펫에 타사 이름이 잠깐 언급된 보고서나 범용 검색 페이지가 섞이기 쉬우므로 제목에 회사 이름이 있어야 한다
        if not in_title:
            return True
        return False

    if STOCK_CODE_TITLE_RE.search(title) and not in_title:
        return True
    if not in_title and not in_body:
        return True
    return False


_HOMONYM_ENTITY_SUFFIXES = (
    "전자|바이오|시스템즈?|테크|건설|화학|에너지|제약|솔루션즈?|네트웍스|소프트|"
    "모빌리티|로보틱스|반도체|정밀|소재|금융|증권|생명|화재|홀딩스|물산|중공업|"
    "엔지니어링|메디컬|헬스케어|로지스틱스|커머스|게임즈|파트너스|인더스트리|"
    "코퍼레이션|랩스|스튜디오|팩토리|디스플레이|이노텍|글로벌|인터내셔널|모터스|파워"
)


def assess_company_identity(bundle: dict, company: str = "", opendart: dict = None) -> dict:
    """수집된 기업 자료가 정말 대상 회사의 것인지(없는 회사 · 동명이인 · 타사 과다 혼입) 판별해 확인 안내를 만든다."""
    clean_co = v2_intel._clean_company_name(company or (bundle or {}).get("company") or "")
    sources = [s for s in ((bundle or {}).get("sources") or []) if isinstance(s, dict)]
    suspects = [s for s in ((bundle or {}).get("other_company_sources") or []) if isinstance(s, dict)]
    auto_sources = [s for s in sources if not (s.get("user_added") or s.get("kind") == USER_INTEL_KIND)]
    user_sources = [s for s in sources if (s.get("user_added") or s.get("kind") == USER_INTEL_KIND)]
    has_official = bool((bundle or {}).get("opendart_enabled")) or any(
        s.get("kind") in ("OpenDART", "DART", "KIND") for s in auto_sources
    )

    # 0) OpenDART 에 같은 이름이 없거나 여럿이라 고르지 않은 경우
    listed = [c for c in ((bundle or {}).get("opendart_candidates") or []) if c]
    if listed:
        return {
            "needs_confirm": True,
            "status": "homonym",
            "headline": "이 회사가 맞는지 확인해 주세요",
            "message": "OpenDART에서 '%s' 회사를 하나로 정하지 못해 공시 · 재무 자료는 싣지 않았어요. "
                       "위쪽 '정보 수정'에서 정식 회사 이름으로 바꾼 뒤 다시 모아 주세요." % (clean_co or "이 회사"),
            "reasons": [],
            "candidates": listed[:6],
        }

    # 1) 자동 수집에서 대상 회사 이름이 확인된 자료가 0건인 경우 (없는 회사·오타·비상장 소규모 등)
    if len(auto_sources) == 0:
        reasons = ["자동 수집에서 '%s' 이름이 확인된 자료가 0건이에요." % (clean_co or "이 회사")]
        if suspects:
            reasons.append("다른 회사로 보여 제외된 자료가 %d건 있어요." % len(suspects))
        if user_sources:
            reasons.append("직접 넣어 두신 자료 %d건은 그대로 분석에 쓰여요." % len(user_sources))
        return {
            "needs_confirm": True,
            "status": "no_results",
            "headline": "이 회사가 맞는지 확인해 주세요",
            "message": (
                "'%s' 이름으로 확인된 공식 기업 자료를 찾지 못했어요. "
                "회사 이름(정식 법인명·띄어쓰기)이 맞는지 확인하거나, 직접 찾은 자료를 더해 주세요."
                % (clean_co or "이 회사")
            ),
            "reasons": reasons,
            "candidates": [],
        }

    # 2) 동명이인 / 복수 법인 혼입 감지:
    #    (a) 서로 다른 6자리 종목코드가 2개 이상 섞인 경우
    #    (b) 대상 회사 이름으로 시작하는 서로 다른 법인명(예: 한빛바이오 vs 한빛시스템)이 2개 이상 잡힌 경우
    stock_codes = {}
    entity_names = []
    entity_plain_seen = set()
    co_plain = exp_company._plain(clean_co)
    ent_rx = (
        re.compile(r"(%s(?:%s))" % (re.escape(clean_co), _HOMONYM_ENTITY_SUFFIXES))
        if clean_co and len(clean_co) >= 2
        else None
    )
    for s in auto_sources:
        if s.get("kind") == "OpenDART":
            continue
        blob = "%s %s" % (s.get("title") or "", (s.get("body_excerpt") or s.get("snippet") or "")[:400])
        for m in re.finditer(r"([가-힣A-Za-z0-9&.\-]{2,20})\s*\(\s*(\d{6})(?:\.[A-Za-z]{2})?\s*\)", blob):
            nm, code = m.group(1).strip(), m.group(2)
            stock_codes.setdefault(code, nm)
        if ent_rx:
            for m in ent_rx.finditer(blob):
                ent = m.group(1).strip()
                ep = exp_company._plain(ent)
                if ep and ep != co_plain and ep not in entity_plain_seen:
                    entity_plain_seen.add(ep)
                    entity_names.append(ent)

    candidates = []
    if len(stock_codes) >= 2:
        for code, nm in list(stock_codes.items())[:5]:
            lbl = "%s(%s)" % (nm, code)
            if lbl not in candidates:
                candidates.append(lbl)
    if len(entity_names) >= 2:
        for ent in entity_names[:5]:
            if not any(ent in c for c in candidates):
                candidates.append(ent)

    if len(stock_codes) >= 2 or len(entity_names) >= 2:
        reasons = ["수집된 자료에 이름이 비슷한 다른 회사가 함께 섞여 있을 수 있어요."]
        if len(stock_codes) >= 2:
            reasons.append("서로 다른 종목코드 %d개가 함께 나타났어요." % len(stock_codes))
        if len(entity_names) >= 2:
            reasons.append("비슷한 이름의 법인이 %d곳 이상 확인됐어요." % len(entity_names))
        return {
            "needs_confirm": True,
            "status": "homonym",
            "headline": "이 회사가 맞는지 확인해 주세요",
            "message": (
                "이름이 같거나 비슷한 다른 회사의 자료가 함께 잡혔을 수 있어요(%s). "
                "위쪽 '정보 수정'에서 정식 회사 이름으로 바꾸거나, 아래 출처를 먼저 확인해 주세요."
                % ", ".join(candidates[:4])
            ),
            "reasons": reasons,
            "candidates": candidates[:6],
        }

    # 3) 공식 공시(OpenDART·DART·KIND) 없이 타사 추정 제외 항목이 확인 자료보다 훨씬 많은 경우
    if not has_official and len(suspects) >= max(2, len(auto_sources) * 2):
        return {
            "needs_confirm": True,
            "status": "possible_mismatch",
            "headline": "이 회사가 맞는지 확인해 주세요",
            "message": (
                "공식 공시가 잡히지 않았고 다른 회사로 걸러진 자료가 많아요(확인 %d건 · 제외 %d건). "
                "아래 출처가 지원하려는 '%s' 자료가 맞는지 한 번 확인해 주세요."
                % (len(auto_sources), len(suspects), clean_co or "이 회사")
            ),
            "reasons": [
                "공식 공시(DART·KIND)에서 확인된 항목이 없어요.",
                "다른 회사로 추정되어 제외된 자료(%d건)가 확인된 자료(%d건)보다 많아요." % (len(suspects), len(auto_sources)),
            ],
            "candidates": [],
        }

    return {
        "needs_confirm": False,
        "status": "ok",
        "headline": "",
        "message": "",
        "reasons": [],
        "candidates": [],
    }


_PUBLISHED_LABEL = re.compile(
    r"(?:입력|등록|게시|작성|발행|승인|보도)(?:일자|일시|일)?[ \t]*[:：]?[ \t]*(20\d{2})[ \t]*[.\-/년][ \t]*(\d{1,2})[ \t]*[.\-/월][ \t]*(\d{1,2})")


def published_day(meta: dict, body: str) -> str:
    """글을 낸 날(YYYY-MM-DD). 화면 정보나 본문 머리의 '입력 · 등록' 날짜만 믿고, 모르면 빈 값."""
    tries = []
    m = re.match(r"\s*(20\d{2})-(\d{2})-(\d{2})", str((meta or {}).get("published") or ""))
    if m:
        tries.append(m.groups())
    m = _PUBLISHED_LABEL.search((body or "")[:600])
    if m:
        tries.append(m.groups())
    for y, mo, d in tries:
        try:
            day = datetime.date(int(y), int(mo), int(d))
        except ValueError:
            continue
        if day <= datetime.date.today():
            return day.isoformat()
    return ""


def _source_key(s: dict) -> tuple:
    """같은 자료인지 보는 값."""
    if s.get("user_added") or s.get("kind") == USER_INTEL_KIND:
        return ("user_added", str(s.get("id") or ""), str(s.get("title") or ""), str(s.get("file") or ""))
    return (str(s.get("kind") or ""), str(s.get("url") or ""), str(s.get("title") or ""))


def filter_collected_bundle(bundle: dict, company: str = "", stock_name: str = "") -> dict:
    """모아 둔 기업 자료 묶음에서 다른 회사로 보이는 항목을 지우지 않고 따로 표시해 분리한다.
    - 분리된 항목은 other_company_sources 에 저장하고 other_company=True 표시를 남긴다.
    - 기업 분석 요약에 쓰이는 sources 와 상단 DART/KIND 바로가기 주소에는 대상 회사 자료만 쓴다.
    """
    if not isinstance(bundle, dict):
        return bundle
    clean_co = v2_intel._clean_company_name(company or bundle.get("company") or "")
    aliases = _build_company_aliases(clean_co, stock_name=stock_name)
    combined = []
    seen_keys = set()
    for src_list in (bundle.get("sources") or [], bundle.get("other_company_sources") or []):
        for s in src_list:
            if not isinstance(s, dict):
                continue
            key = _source_key(s)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            combined.append(dict(s))

    matched = []
    suspects = []
    for s in combined:
        if (s.get("source_company") and _plain_name(s["source_company"]) != _plain_name(clean_co)) or is_likely_other_company_source(s, aliases):
            s["other_company"] = True
            s["other_company_note"] = OTHER_COMPANY_NOTE
            suspects.append(s)
        else:
            s.pop("other_company", None)
            s.pop("other_company_note", None)
            matched.append(s)

    matched_dart = [s for s in matched if s.get("kind") == "DART"]
    matched_kind = [s for s in matched if s.get("kind") == "KIND"]
    dart_url = (
        next((s["url"] for s in matched_dart if "naviCrpCik" in (s.get("url") or "") or "dsaf" in (s.get("url") or "")), "")
        or next((s["url"] for s in matched_dart if s.get("url")), "")
        or DEFAULT_DART_URL
    )
    kind_url = (
        next((s["url"] for s in matched_kind if s.get("url") and not str(s["url"]).lower().endswith(".pdf")), "")
        or DEFAULT_KIND_URL
    )

    old_counts = bundle.get("counts") or {}
    opendart_disc_cnt = max(0, int(old_counts.get("dart") or 0) - len([s for s in combined if s.get("kind") == "DART"]))
    fetched_pages = sum(1 for s in matched if research_sources.is_page(s) and not s.get("previous") and not s.get("outdated"))
    user_added_cnt = sum(1 for s in matched if s.get("user_added") or s.get("kind") == USER_INTEL_KIND)
    ai_web_cnt = sum(1 for s in matched if s.get("via") == "ai_web_search")

    out = dict(bundle)
    out["dart_url"] = dart_url
    out["kind_url"] = kind_url
    out["sources"] = matched
    out["other_company_sources"] = suspects
    out["counts"] = {
        "dart": len(matched_dart) + opendart_disc_cnt,
        "kind": len(matched_kind),
        "fetched_pages": fetched_pages,
        "user_added": user_added_cnt,
        "total_sources": len(matched),
        "other_company": len(suspects),
        **research_sources.counts(matched),
        **({"ai_web_sources": ai_web_cnt} if ai_web_cnt else {}),
    }
    out["company_verify"] = assess_company_identity(out, company=clean_co)
    return out


def _empty_collected_bundle(company: str) -> dict:
    return {
        "company": company,
        "collected_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        **research_browser.status(),
        "opendart_enabled": False,
        "opendart_note": "",
        "dart_url": DEFAULT_DART_URL,
        "kind_url": DEFAULT_KIND_URL,
        "sminfo_url": "https://sminfo.mss.go.kr/",
        "counts": {
            "dart": 0,
            "kind": 0,
            "fetched_pages": 0,
            "user_added": 0,
            "total_sources": 0,
            "other_company": 0,
        },
        "sources": [],
        "other_company_sources": [],
    }


def _recalc_bundle_counts(bundle: dict) -> dict:
    sources = [s for s in (bundle.get("sources") or []) if isinstance(s, dict)]
    suspects = [s for s in (bundle.get("other_company_sources") or []) if isinstance(s, dict)]
    old_counts = bundle.get("counts") or {}
    matched_dart = [s for s in sources if s.get("kind") == "DART"]
    matched_kind = [s for s in sources if s.get("kind") == "KIND"]
    opendart_disc_cnt = max(0, int(old_counts.get("dart") or 0) - len(matched_dart))
    fetched_pages = sum(1 for s in sources if research_sources.is_page(s) and not s.get("previous") and not s.get("outdated"))
    user_added_cnt = sum(1 for s in sources if s.get("user_added") or s.get("kind") == USER_INTEL_KIND)
    out = dict(bundle)
    out["sources"] = sources
    out["other_company_sources"] = suspects
    out["counts"] = {
        "dart": len(matched_dart) + opendart_disc_cnt,
        "kind": len(matched_kind),
        "fetched_pages": fetched_pages,
        "user_added": user_added_cnt,
        "total_sources": len(sources),
        "other_company": len(suspects),
        **research_sources.counts(sources),
    }
    return out


def _is_user_source(s) -> bool:
    return isinstance(s, dict) and bool(s.get("user_added") or s.get("kind") == USER_INTEL_KIND)


def _user_source(title: str, text: str, url: str = "", filename: str = "") -> dict:
    src_id = "usrc_" + secrets.token_hex(6)
    return {
        "id": src_id,
        "kind": USER_INTEL_KIND,
        "user_added": True,
        "title": title,
        "url": url,
        "file": "user_%s.txt" % src_id,
        "filename": filename,
        "snippet": text[:360],
        "chars": len(text),
        "body_excerpt": text[:4800],
        "added_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _save_user_source(db, tid: str, entry: dict, text: str, *, expected_company="") -> dict:
    """자료 한 건을 지금 모아 둔 자료에 더한다. 주소에서 읽어 온 것은 같은 주소의 앞 자료를 그 자리에서 바꾼다.

    다시 읽고 합쳐 쓰는 동안 모으기 · 넣기 · 지우기가 끼어들면 한쪽이 사라지므로 한 번에 묶는다.
    """
    with db._write_transaction():
        det = db.get_target_detail(tid)
        if not det:
            raise KeyError("지원할 곳을 찾지 못했어요.")
        if expected_company and _plain_name(expected_company) != _plain_name(det["company"]):
            raise ValueError("자료를 읽는 동안 회사가 바뀌었어요. 지금 회사에 맞는 주소인지 확인해 주세요.")
        entry["source_company"] = det["company"]
        entry["body_excerpt"] = research_sources.focused_excerpt(text, det.get("role") or "",
                                                               (det.get("posting_focus") or {}).get("duties"))
        bundle = det.get("collected")
        if not isinstance(bundle, dict):
            bundle = _empty_collected_bundle(v2_intel._clean_company_name(det["company"]) or det["company"])
        sources = list(bundle.get("sources") or [])
        if entry.get("confirmed_home"):
            sources = [dict(s, confirmed_home=False, official_section="") if s.get("confirmed_home") else s for s in sources]
        # 사용자가 붙여 넣은 글은 주소가 같아도 덮지 않는다
        same = next((i for i, s in enumerate(sources) if entry.get("read_from_url") and _is_user_source(s)
                     and s.get("read_from_url") and s.get("url") == entry["url"]), None)
        if same is None:
            sources.append(entry)
        else:
            entry = dict(entry, id=sources[same]["id"], file=sources[same]["file"])
            sources[same] = entry
        raw_dir = db.raw_intel_dir / tid
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / entry["file"]).write_text(text, encoding="utf-8")
        bundle = _recalc_bundle_counts(dict(bundle, sources=sources))
        db.update_target(tid, {"collected": bundle})
    return bundle


def add_user_intel_source(
    db,
    tid: str,
    title: str = "",
    text: str = "",
    url: str = "",
    orig_filename: str = "",
) -> dict:
    """사용자가 직접 찾은 기업 자료(붙여 넣은 글 또는 올린 파일에서 뽑은 글)를 모아 둔 자료에 더한다."""
    if not db.get_target_detail(tid):
        raise KeyError("지원할 곳을 찾지 못했어요.")
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("추가할 자료 내용을 입력해 주세요.")
    clean_text = clean_text[:MAX_USER_INTEL_CHARS]
    clean_url = str(url or "").strip()
    if clean_url and not re.match(r"^https?://", clean_url, re.I):
        raise ValueError("출처 주소는 http:// 또는 https://로 시작해야 해요.")
    clean_title = str(title or "").strip()[:140]
    if not clean_title:
        clean_title = pathlib.Path(orig_filename).stem[:140] if orig_filename else "내가 넣은 기업 자료"
    filename = pathlib.Path(orig_filename).name[:120] if orig_filename else ""
    return _save_user_source(db, tid, _user_source(clean_title, clean_text, clean_url, filename), clean_text)


def typed_urls(raw) -> list:
    """사용자가 넣은 주소들. 앞머리(https://)가 없으면 붙이고 같은 주소는 하나로 한다."""
    if not isinstance(raw, list) or not all(isinstance(u, str) for u in raw):
        raise ValueError("읽어 올 주소를 목록으로 보내 주세요.")
    urls = [u if "://" in u else "https://" + u for u in map(str.strip, raw) if u]
    urls = list(dict.fromkeys(urls))
    if not urls:
        raise ValueError("읽어 올 주소를 넣어 주세요.")
    limit = exp_company.load_rules()["max_pick"]
    if len(urls) > limit:
        raise ValueError("주소는 한 번에 %d개까지 읽어요. 나눠서 넣어 주세요." % limit)
    return urls


def _read_user_url(db, tid: str, url: str, reader, dest: pathlib.Path, rules: dict, check, *, company="", confirm_home=False) -> dict:
    title, body, why = _safe_browser_fetch_to(reader, url, dest, rules)
    check()   # 읽는 동안 그만뒀으면 여기서 멈춰 넣지 않는다
    if why and why != NOT_PUBLIC:
        why += " 글을 복사해 붙여 넣어 주세요."
    text = clean_fetched_intel_body(body)[:MAX_USER_INTEL_CHARS]
    if not why and len(text) < rules["min_page_chars"]:
        why = (reader.dropped.get(url) or reader.unread.get(url)
               or ("페이지에서 읽을 글을 거의 찾지 못했어요. 그림이나 눌러야 열리는 글일 수 있어요." if text
                   else "페이지를 열지 못했어요. 주소가 맞는지 봐 주세요."))
        if not text and url.startswith("https://") and why.startswith((research_browser.NOT_OPENED, "페이지를 열지 못했어요")):
            why += " http:// 로 시작하는 곳이면 앞을 http:// 로 바꿔 다시 넣어 주세요."
    if why:
        return {"url": url, "ok": False, "title": "", "chars": 0, "reason": why}
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    actual = exp_fetch.saved_url(str(dest) + ".txt") or url
    entry = _user_source((title or re.sub(r"^www\.", "", host))[:140], text, actual)
    if confirm_home:
        from official_site import verify_site
        if (not official_collection._allowed(actual, rules)
                or not verify_site(company, actual, title or "", text, {"origin": "posting", "url": url})):
            return {"url": url, "ok": False, "title": "", "chars": 0,
                    "reason": "이 주소와 회사 이름을 연결할 근거가 부족해요. 회사 소개 주소를 확인하거나 일반 자료로 추가해 주세요."}
        entry.update(confirmed_home=True, official_section="company")
    entry.update(read_from_url=True, fetched_at=datetime.date.today().isoformat())
    published = published_day(exp_fetch.read_saved_full(str(dest) + ".txt")[2], text)
    if published:
        entry["published_at"] = published
    _save_user_source(db, tid, entry, text, expected_company=company)
    return {"url": url, "ok": True, "title": entry["title"], "chars": len(text), "reason": ""}


def read_user_urls(db, tid: str, urls: list, *, browser=None, confirm_home=False) -> list:
    """사용자가 넣은 주소를 읽어 '내가 넣은 자료'로 넣는다. 읽는 대로 하나씩 넣어, 하나가 안 되거나 그만둬도 먼저 읽은 것은 남는다."""
    rules = exp_company.load_rules()
    progress = PROGRESS.get() or (lambda *a, **k: None)
    results = []
    if confirm_home and len(urls) != 1:
        raise ValueError("공식 홈페이지로 확인할 주소 하나만 넣어 주세요.")
    company = (db.get_target_detail(tid) or {}).get("company") or ""
    with research_browser.ResearchBrowser(browser) as reader, \
            tempfile.TemporaryDirectory(prefix="studio-url-", ignore_cleanup_errors=True) as tmp:
        for n, url in enumerate(urls, 1):
            check = functools.partial(progress, "주소 %d/%d 읽는 중" % (n, len(urls)), [r["title"] for r in results if r["ok"]])
            check()
            results.append(_read_user_url(db, tid, url, reader, pathlib.Path(tmp) / str(n), rules, check,
                                         company=company, confirm_home=confirm_home))
    return results


def delete_user_intel_source(db, tid: str, src_id: str) -> dict:
    """사용자가 직접 더한 기업 자료 한 건을 모아 둔 자료에서 지운다."""
    with db._write_transaction():
        det = db.get_target_detail(tid)
        if not det:
            raise KeyError("지원할 곳을 찾지 못했어요.")
        bundle = det.get("collected") or {}
        sources = list(bundle.get("sources") or [])
        removed = next((s for s in sources if isinstance(s, dict) and s.get("user_added") and str(s.get("id") or "") == str(src_id)), None)
        if removed is None:
            raise KeyError("삭제할 자료를 찾지 못했어요.")
        bundle = _recalc_bundle_counts(dict(bundle, sources=[s for s in sources if s is not removed]))
        db.update_target(tid, {"collected": bundle})

    fname = str(removed.get("file") or "").strip()
    if fname and "/" not in fname and "\\" not in fname and ".." not in fname:
        try:
            (db.raw_intel_dir / tid / fname).unlink(missing_ok=True)
        except OSError:
            pass
    return bundle


def fetch_posting_from_url(url: str, browser=None) -> dict:
    with research_browser.ResearchBrowser(browser) as reader:
        got = reader.posting(url)
        return posting_parser.extract_posting_metadata(url, got)


def _gathered(bundle) -> list:
    """모으기로 얻은 자료(직접 넣은 것은 빼고)."""
    return [s for s in (bundle or {}).get("sources") or [] if isinstance(s, dict) and not _is_user_source(s)]


_plain_name = exp_company._plain   # 같은 회사인지 볼 때의 이름. (주) · 띄어쓰기 · 대소문자만 다른 것은 같은 회사다


def _without_guessed_company(old: dict, company: str, unsure: bool) -> dict:
    """0.2.5 까지는 OpenDART 에 똑같은 이름이 없거나 여럿이면 짐작해 골랐다. 그렇게 받은 공시와 실적은 이어 쓰지 않는다.

    unsure: 이번에 OpenDART 가 후보만 주고 고르지 않았는지. 이름이 같아도 전의 것이 짐작이었을 수 있다.
    """
    guessed = [s for s in _gathered(old) if s.get("kind") == "OpenDART"
               and (unsure or _plain_name(str(s.get("title") or "").split(" OpenDART")[0]) != _plain_name(company))]
    if not guessed:
        return old
    out = {k: v for k, v in old.items() if k not in ("dart_table", "stock_code", "home_url", "ir_url")}
    out["sources"] = [s for s in old["sources"] if s not in guessed]
    out["opendart_enabled"] = False
    out["counts"] = dict(old.get("counts") or {}, dart=sum(s.get("kind") == "DART" for s in _gathered(out)))
    return out


def _has_page(s: dict) -> bool:
    """검색 요약이 아니라 페이지를 읽은 자료인지."""
    return str(s.get("file") or "").endswith(".txt")


def _previous_materials(old, target):
    """보존한 이전 원문을 이번 방문으로 세거나, 전 직무의 채용 글을 섞지 않는다."""
    previous = dict(old)
    previous["sources"] = []
    for s in old.get("sources") or []:
        if not isinstance(s, dict):
            continue
        if _is_user_source(s):
            previous["sources"].append(dict(s, source_company=s.get("source_company") or old.get("company") or ""))
        elif not s.get("outdated") and ("source_role" not in s or s["source_role"] == target.get("role")):
            previous["sources"].append(dict(s, previous=True))
    return previous


def _kept_web(old: dict, fresh: dict, unread: set, rules: dict) -> tuple:
    """전에 찾은 웹 자료 가운데 이번에 대신할 것이 오지 않아 그대로 둘 것. (이 회사의 것, 다른 회사로 보여 따로 둔 것)

    검색이 막히거나 끊겨도, 읽지 못해 요약만 와도 전의 글을 지우지 않는다. 갈래마다 새것이 오면 그 갈래만 바꾸므로 쌓이지 않는다.
    unread: 이번에도 찾았지만 읽지 못해 요약조차 남기지 않은 주소(시간을 넘긴 PDF 등).
    """
    web = lambda items: [s for s in items or [] if isinstance(s, dict) and s.get("kind") != "OpenDART"]
    mine, others = web(_gathered(old)), web(old.get("other_company_sources"))
    new = web(_gathered(fresh))
    urls, came = {s.get("url") for s in new}, {s.get("kind") for s in new}
    read = {s.get("kind") for s in new if _has_page(s) or s.get("kind") in ("DART", "KIND")}
    never = lambda s: exp_company.no_auto_read(s.get("url"), rules)

    def keep(s):
        kind = s.get("kind")
        if s.get("url") in urls:
            return False
        if s.get("official_section"):
            return (not any(x.get("official_section") == s["official_section"] for x in new)
                    and not fresh.get("opendart_candidates")
                    and all(exp_company.site_of(official_collection._host(x.get("url"))) ==
                            exp_company.site_of(official_collection._host((old.get("official_site") or {}).get("url")))
                            for x in new if x.get("official_section") == "company"))
        if s.get("url") in unread and _has_page(s):
            return True
        if kind not in (*research_plan.PURPOSE_BY_KIND, "DART", "KIND"):   # 예전 판에만 있던 갈래
            return not new
        return kind not in came or (kind not in read and _has_page(s))

    # 이름의 띄어쓰기를 고쳤으면 다른 회사인지 가르는 말도 달라지므로, 따로 둔 것은 잇지 않는다
    others = others if old.get("company") == fresh.get("company") else []
    none_came = not new and not web(fresh.get("other_company_sources"))
    return [s for s in mine if never(s) or keep(s)], [s for s in others if never(s) or none_came]


def _opendart_excerpt(opendart: dict) -> str:
    """3개년 표와 IR 주소는 화면에서만 쓴다. AI 에 가는 범위는 지금까지와 같다."""
    return json.dumps({k: v for k, v in opendart.items() if k not in ("table", "ir_url")}, ensure_ascii=False)[:5500]


def _merge_old(old: dict, bundle: dict, fresh: dict, opendart: dict, searched: bool, unread: set, raw_dir: pathlib.Path, rules: dict) -> None:
    """같은 회사의 전 자료를 새 묶음(bundle)에 합친다. fresh 는 새 묶음에서 다른 회사로 보인 것을 가른 것."""
    mine, others = _kept_web(old, fresh, unread, rules)
    others = [s for s in others if not _is_user_source(s)]
    matched = {s.get("url") for s in _gathered(fresh)}
    pages = {s.get("url"): s for s in _gathered(old) if _has_page(s)}
    again = {s["url"] for s in bundle["sources"] if s.get("url") in matched and s["url"] in pages
             and not _has_page(s) and s.get("kind") not in ("OpenDART", "DART", "KIND")}   # 이번에는 요약만 온 페이지
    bundle["sources"] = [pages[s["url"]] if s.get("url") in again else s for s in bundle["sources"]] + mine + others
    stayed = len(again) + sum(not exp_company.no_auto_read(s.get("url"), rules) for s in mine)
    if searched and stayed:
        bundle["browser_notice"] = " ".join(x for x in (
            bundle["browser_notice"], "이번에 새로 받지 못한 웹 자료 %d건은 전에 모은 것을 그대로 두었어요." % stayed) if x)
    if opendart.get("candidates"):
        return
    # OpenDART 가 답하지 못했으면(한도 · 연결 · 인증키 없음) 전에 받은 공시와 3개년 표를 그대로 둔다. 까닭은 opendart_note 에 남는다
    before = [s for s in _gathered(old) if s.get("kind") == "OpenDART"]
    if old.get("dart_table") and not bundle.get("dart_table"):   # 재무제표만 못 받았을 때. 표에 해와 접수 번호가 적혀 있다
        bundle["dart_table"] = old["dart_table"]
        if before and opendart.get("disclosures"):
            bundle["opendart_note"] = bundle["opendart_note"] or "재무제표는 이번에 받지 못해 전에 받은 표를 그대로 두었어요."
            # 새 공시 파일에 옛 재무 값을 섞지 않는다. 전년도 표는 화면에서만 날짜와 함께 남긴다.
            bundle["previous_financials"] = True
    answered = opendart.get("corp_code") and not opendart.get("error")
    if before and not answered and not (opendart.get("disclosures") or opendart.get("table")):
        bundle["sources"] = before + [s for s in bundle["sources"] if s.get("kind") != "OpenDART"]
        bundle["opendart_enabled"] = True
        bundle.update({k: old[k] for k in ("stock_code", "home_url", "ir_url") if old.get(k)})
        linked = sum(s.get("kind") == "DART" for s in _gathered(old))
        bundle["counts"]["dart"] = max(0, int((old.get("counts") or {}).get("dart") or 0) - linked)


def _nothing_gathered(old: dict, bundle: dict, reader, *, ai_attempted: bool = False) -> dict:
    """하나도 못 모았을 때. 까닭을 남기고, 같은 회사 이름으로 전에 모은 것이 있으면 그것을 그대로 둔다."""
    if reader.name != "Aside":
        reason = (
            "AI 웹검색으로도 이 회사 이름으로 확인된 공개 자료를 찾지 못했어요."
            if ai_attempted
            else "이 컴퓨터에서는 웹 검색을 대신 하지 않아요."
        )
    elif "보안 확인" in (reader.notice or ""):
        reason = "검색 사이트가 보안 확인을 요청해서 읽지 못했어요."
    else:
        reason = "이 회사 이름으로 확인된 자료를 찾지 못했어요."
    if _gathered(old) and _plain_name(old.get("company")) == _plain_name(bundle["company"]):
        kept = {k: v for k, v in old.items() if k not in ("empty_reason", "kept_previous", "unsafe_skipped", "pdf_skipped")}
        kept.update({k: bundle[k] for k in ("aside_available", "browser", "browser_available", "browser_notice", "opendart_note",
                                            "opendart_has_key", "unsafe_skipped", "pdf_skipped") if k in bundle})
        kept.update({k: bundle.get(k) for k in ("role", "research_engine", "official_site")})
        return dict(kept, empty_reason=reason, kept_previous=len(_gathered(old)))
    return dict(bundle, empty_reason=reason)


def _web_address(raw) -> str:
    """OpenDART 가 준 홈페이지 주소는 앞머리가 없을 때가 많다. 눌러 채울 수 있는 주소로 바꾸고, 주소가 아니면 빈 값."""
    url = str(raw or "").strip()
    try:
        return exp_fetch.check_url(url if re.match(r"https?://", url, re.I) else "http://" + url, resolve=None)
    except Exception:
        return ""


# 단계를 받을 곳(intel_run 이 요청마다 정한다). 부르는 모양을 바꾸지 않으려고 인자로 넘기지 않는다
PROGRESS = contextvars.ContextVar("intel_progress", default=None)


def collect_target_intel(
    db,
    tid: str,
    research_priorities=None,
    *,
    browser=None,
    planner=None,
    ai_researcher=None,
) -> dict:
    with research_browser.ResearchBrowser(browser) as reader:
        return _collect_target_intel(
            db,
            tid,
            research_priorities,
            reader,
            planner,
            PROGRESS.get() or (lambda *a, **k: None),
            ai_researcher=ai_researcher,
        )


def _collect_target_intel(db, tid, research_priorities, reader, planner, progress, *, ai_researcher=None):
    """대상 기업(target_id)의 DART · KIND · 재무/실적 · 사업구조 · 공식 IR/뉴스룸 자료를 Aside(및 선택 OpenDART)로
    수집하고 career_db/raw_intel/<target_id>/ 아래 영문 ASCII 파일명으로 원문 저장한다.
    Aside 가 없으면 웹을 찾지 않고 OpenDART 만 받는다(주소는 사용자가 넣는다. read_user_urls)."""
    det = db.get_target_detail(tid)
    if not det:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    clean_co = v2_intel._clean_company_name(det["company"])
    if not clean_co or clean_co in ("새 기업", "회사 미정"):
        raise ValueError("회사 이름이 아직 비어 있어요. 위쪽 '정보 수정'에서 실제 회사 이름을 넣은 뒤 기업 분석을 시작해 주세요.")
    aliases = _company_aliases(clean_co)
    priorities = research_plan.validate_priorities(research_priorities)
    aside_available = reader.name == "Aside"

    raw_dir = db.raw_intel_dir / tid
    raw_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    settings = db.get_settings()
    dart_key = (settings.get("dart_api_key") or "").strip()
    # OpenDART 는 브라우저를 쓰지 않으므로 검색과 나란히 받는다. 결과는 검색을 마친 뒤에 합친다
    dart_answer = {}

    def _ask_opendart():
        try:
            dart_answer["ok"] = v2_intel._opendart_lookup(clean_co, dart_key, db.cache_dir)
        except Exception as e:
            dart_answer["error"] = e

    dart_thread = threading.Thread(target=_ask_opendart, name="opendart", daemon=True)
    dart_thread.start()
    saved_sources = []

    rules = exp_company.load_rules()
    exclude_res = [re.compile(p) for p in (rules.get("exclude_hosts") or [])]

    role_kw = (det["role"] or "")[:24]
    yr = datetime.date.today().year
    # 영문+한글 병기 회사명(예: "HNIX 에이치엔아이엑스")은 OR 검색으로 묶어 DART·뉴스 적중률을 높인다
    m_bi = re.fullmatch(r"([A-Za-z0-9&+.]{2,14})\s+([가-힣]{2,16})", clean_co)
    if m_bi:
        q_co = '("%s" OR "%s")' % (m_bi.group(1), m_bi.group(2))
    else:
        q_co = '"%s"' % clean_co
    search_specs = [
        ("재무·실적", '%s %d %d 연간 매출 영업이익 영업이익률 실적' % (q_co, yr - 2, yr - 1)),
        ("사업구조·IR", '%s 공식 홈페이지 회사소개 제품 고객 사례 사업부별 소개' % q_co),
        ("DART", 'site:dart.fss.or.kr %s 사업보고서 OR 분기보고서 OR 주요사항보고서' % q_co),
        ("KIND", 'site:kind.krx.co.kr %s 영업실적 OR 공시 OR 투자' % q_co),
        ("뉴스룸·전략", '%s %d OR %d 신규 투자 전략 %s' % (q_co, yr - 1, yr, role_kw)),
    ]

    dart_hits, kind_hits = [], []
    fin_candidates, ir_candidates, news_candidates = [], [], []
    site_hits = []
    seen = set()
    seen_titles = set()
    unsafe = set()   # 안전 검사(내부망 주소 등)에 걸려 읽지 않은 주소. 말없이 버리지 않고 개수를 알린다

    ordered_specs = research_plan.ordered_search_specs(search_specs, priorities)
    def search(kind, q, extra=False):
        limit_n = 4 if kind == "KIND" else 6
        for r in reader.search(q)[:limit_n]:
            u = (r.get("url") or "").strip()
            if kind not in ("DART", "KIND"):
                site_hits.append(r)
            try:
                u = exp_fetch.check_url(u)
            except Exception:
                if u:
                    unsafe.add(u)
                continue
            cu = exp_company._clean_url(u)
            if cu in seen or exp_company.no_auto_read(cu, rules):
                continue
            host = (urllib.parse.urlsplit(cu).hostname or "").lower()
            title = str(r.get("title") or "").strip()[:140]
            snippet = str(r.get("snippet") or "").strip()[:360]

            if any(rx.search(host) for rx in exclude_res):
                continue
            if kind in ("DART", "KIND") and host not in ("dart.fss.or.kr", "kind.krx.co.kr"):
                continue
            if _is_other_company_title(title, aliases):
                continue

            # DART/KIND 일반 목록 노이즈 차단 (중복 '오늘의 공시' 등)
            if kind in ("DART", "KIND") or "dart.fss.or.kr" in host or "kind.krx.co.kr" in host:
                if GENERIC_DISC_RE.search(title):
                    if not any(al in exp_company._plain(snippet) for al in aliases):
                        continue
                norm_t = re.sub(r"\s+", " ", title).lower()
                if norm_t in seen_titles and ("오늘의 공시" in title or "항목별 검색" in title):
                    continue
                seen_titles.add(norm_t)

            seen.add(cu)
            entry = {
                "kind": kind,
                "followup": extra,
                "title": title,
                "url": cu,
                "host": host,
                "snippet": snippet,
            }
            if host == "dart.fss.or.kr":
                if not GENERIC_DISC_RE.search(title) or any(al in exp_company._plain(title + " " + snippet) for al in aliases):
                    dart_hits.append(entry)
            elif host == "kind.krx.co.kr":
                if any(al in exp_company._plain(title + " " + snippet) for al in aliases):
                    kind_hits.append(entry)
            elif kind == "재무·실적":
                fin_candidates.append(entry)
            elif kind == "사업구조·IR":
                ir_candidates.append(entry)
            else:
                news_candidates.append(entry)

    def _titles():
        return [c["title"] for c in (dart_hits + kind_hits + fin_candidates + ir_candidates + news_candidates)]

    followups, topics = [], []
    ai_web_used = False
    ai_web_agent = ""
    ai_web_file = ""
    ai_web_count = 0
    if aside_available:
        for n, (kind, query) in enumerate(ordered_specs, 1):
            progress("검색 %d/%d · %s" % (n, len(ordered_specs), kind), _titles())
            search(kind, query)
        # 검색 결과만 사용한다. 기존 저장 자료와 직접 추가한 원문은 전달하지 않는다.
        hits = [item for pool in (fin_candidates, ir_candidates, news_candidates, dart_hits, kind_hits)
                for item in pool[:2]]
        if planner and hits and det.get("posting_text"):
            topics = planner(clean_co, det["role"], det["posting_text"], hits)
            for kind, query, label in research_plan.followup_specs(topics, q_co, role_kw):
                progress("추가 검색 · %s" % label, _titles())
                search(kind, query, extra=True)
                followups.append(label)
    elif ai_researcher:
        progress("AI 웹검색으로 공개 기업 자료 탐색 중", _titles())
        ai_res = ai_researcher(clean_co, det["role"], det.get("posting_text") or "") or {}
        ai_web_used = True
        ai_web_agent = str(ai_res.get("agent_name") or ai_res.get("agent_id") or "").strip()
        raw_ai_sources = ai_res.get("sources") or []
        kept_ai = []
        for row in raw_ai_sources:
            if not isinstance(row, dict):
                continue
            u = str(row.get("url") or "").strip()
            try:
                u = exp_fetch.check_url(u)
            except Exception:
                if u:
                    unsafe.add(u)
                continue
            cu = exp_company._clean_url(u)
            if cu in seen or exp_company.no_auto_read(cu, rules):
                continue
            host = (urllib.parse.urlsplit(cu).hostname or "").lower()
            kind = str(row.get("kind") or "뉴스룸·전략").strip()
            if any(rx.search(host) for rx in exclude_res):
                continue
            title = str(row.get("title") or host).strip()[:140]
            if _is_other_company_title(title, aliases):
                continue
            summary = str(row.get("summary") or row.get("snippet") or "").strip()[:1800]
            seen.add(cu)
            entry = {
                "kind": kind,
                "followup": False,
                "title": title,
                "url": cu,
                "host": host,
                "snippet": summary[:360],
                "summary": summary,
                "published_at": str(row.get("published_at") or "").strip(),
                "via": "ai_web_search",
            }
            kept_ai.append(entry)
            site_hits.append(entry)
            if host == "dart.fss.or.kr":
                dart_hits.append(entry)
            elif host == "kind.krx.co.kr":
                kind_hits.append(entry)
            elif kind in ("DART", "KIND"):
                continue
            elif kind == "재무·실적":
                fin_candidates.append(entry)
            elif kind == "사업구조·IR":
                ir_candidates.append(entry)
            else:
                news_candidates.append(entry)
        ai_web_count = len(kept_ai)
        if kept_ai:
            ai_web_file = "%s_ai_web_research.json" % stamp
            (raw_dir / ai_web_file).write_text(
                json.dumps(
                    {
                        "company": clean_co,
                        "agent": ai_web_agent,
                        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
                        "sources": kept_ai,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            progress("AI 웹검색 완료 · 출처 %d건 확인" % len(kept_ai), _titles())

    progress("OpenDART 확인 중")
    dart_thread.join()
    if "error" in dart_answer:
        raise dart_answer["error"]
    opendart = dart_answer.get("ok") or {}

    dart_got = any(opendart.get(k) for k in ("company_info", "disclosures", "financials", "table"))
    if opendart.get("corp_code") and (dart_got or not opendart.get("error")):   # 번호만 알고 답을 못 받은 것은 자료가 아니다
        od_file = raw_dir / ("%s_0_opendart.json" % stamp)
        od_file.write_text(json.dumps(opendart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        saved_sources.insert(0, {
            "kind": "OpenDART",
            "title": "%s OpenDART 기업개황 · 최근 공시 · 연결 재무제표" % (opendart.get("corp_name") or clean_co),
            "url": "https://dart.fss.or.kr/dsab001/main.do",
            "file": od_file.name,
            "snippet": "",
            "chars": od_file.stat().st_size,
            "body_excerpt": _opendart_excerpt(opendart),
        })

    # 중복·일반목록을 덜어낸 DART/KIND만 저장
    clean_dart = [h for h in dart_hits if not GENERIC_DISC_RE.search(h["title"])][:4]
    if not clean_dart:
        clean_dart = dart_hits[:2]
    clean_kind = kind_hits[:4]

    if clean_dart or clean_kind:
        disc_file = raw_dir / ("%s_dart_kind.json" % stamp)
        disc_file.write_text(
            json.dumps(
                {"company": clean_co, "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "dart": clean_dart, "kind": clean_kind},
                ensure_ascii=False, indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        for h in (clean_dart + clean_kind):
            saved_sources.append({
                "kind": "DART" if "dart.fss.or.kr" in h["host"] else "KIND",
                "title": h["title"] or h["url"],
                "url": h["url"],
                "file": disc_file.name,
                "snippet": h["snippet"],
                "chars": len(h["snippet"]),
                "body_excerpt": "%s\n%s" % (h["title"], h["snippet"]),
            })

    def _score(it, boost_finance=False):
        sc = 3 if it.get("followup") else 0
        blob = (it["title"] + " " + it["snippet"] + " " + it["url"]).lower()
        pblob = exp_company._plain(it["title"] + " " + it["host"])
        if any(al in pblob for al in aliases):
            sc += 5
        if boost_finance:
            if any(w in blob for w in ("매출", "영업이익", "실적", "조원", "억원", "이익률")):
                sc += 6
            if str(yr - 1) in blob or str(yr) in blob or str(yr - 2) in blob:
                sc += 4
        else:
            if any(w in blob for w in ("ir", "사업부", "비중", "현금흐름", "전략", "r&d", "투자", "뉴스룸")):
                sc += 4
            if str(yr - 1) in blob or str(yr) in blob:
                sc += 4
        # 너무 오래된 기사(2019~2022) 감점
        if re.search(r"20(1[89]|2[012])[-./년]", blob) and not (str(yr) in blob or str(yr - 1) in blob):
            sc -= 6
        return -sc

    fin_candidates.sort(key=lambda x: _score(x, boost_finance=True))
    ir_candidates.sort(key=lambda x: _score(x, boost_finance=True))
    news_candidates.sort(key=lambda x: _score(x, boost_finance=False))

    # 승인한 다섯 곳에는 홈페이지와 실패한 시도도 포함한다. 검색 요약은 방문으로 세지 않는다.
    official = {"state": "missing", "url": "", "attempts": 0}
    site_seen = set()
    official_pages = []

    def read_menu(url, label):
        progress("공식 사이트 확인 · " + label, [s["title"] for s in saved_sources])
        dest = raw_dir / ("%s_site_%s" % (stamp, secrets.token_hex(4)))
        links = []
        title, body, refused = _safe_browser_fetch_to(reader, url, dest, rules, wait_ms=6000, links=links)
        if refused == NOT_PUBLIC:
            unsafe.add(url)
        if _body_belongs_to_other_company(body, aliases):
            body = ""
        txt = pathlib.Path(str(dest) + ".txt")
        published = published_day(exp_fetch.read_saved_full(str(txt))[2], body) if txt.is_file() else ""
        return title, clean_fetched_intel_body(body), links, dest, published

    if reader.name and (aside_available or ai_web_used):
        official, official_pages, site_seen = official_collection.gather(
            det, clean_co, opendart, site_hits, priorities, topics or (), rules, read_menu)
        saved_sources.extend(official_pages)
    remaining_reads = max(0, rules["max_pick"] - official["attempts"]) if reader.name else rules["max_pick"]
    chosen_fetch = []
    used_urls = set()

    def _pick(pool, k):
        cnt = 0
        for c in pool:
            if c["url"] in used_urls or official_collection._key(c["url"]) in site_seen:
                continue
            chosen_fetch.append(c)
            used_urls.add(c["url"])
            cnt += 1
            if cnt >= k:
                break

    pools = {"finance": fin_candidates, "business": ir_candidates, "strategy": news_candidates}
    allocations = research_plan.fetch_allocations(priorities)
    for purpose, count in allocations:
        _pick(pools[purpose], count)
    if len(chosen_fetch) < remaining_reads:
        remaining = [candidate for purpose, _ in allocations for candidate in pools[purpose]]
        _pick(remaining, remaining_reads - len(chosen_fetch))
    chosen_fetch = chosen_fetch[:remaining_reads]

    fetched_pages = len(official_pages)
    fingerprints = {research_sources.digest("".join(s["body_excerpt"].split())) for s in official_pages}
    pdf_skipped = []
    for idx, cand in enumerate(chosen_fetch, 1):
        host_slug = re.sub(r"[^0-9A-Za-z.-]", "", cand["host"])[:30] or "site"
        dest = raw_dir / ("%s_%d_%s" % (stamp, idx, host_slug))
        progress("읽기 %d/%d" % (idx, len(chosen_fetch)), [s["title"] for s in saved_sources])
        if cand.get("via") == "ai_web_search" and not reader.name:
            summary_body = str(cand.get("summary") or cand.get("snippet") or "").strip()
            if summary_body:
                saved_sources.append({
                    "kind": cand["kind"],
                    "title": cand["title"] or cand["host"],
                    "url": cand["url"],
                    "file": ai_web_file,
                    "snippet": cand["snippet"],
                    "chars": len(summary_body),
                    "body_excerpt": "%s\n%s" % (cand["title"], summary_body),
                    "via": "ai_web_search",
                    **({"published_at": cand["published_at"]} if cand.get("published_at") else {}),
                })
            continue
        ftitle, fbody, refused = _safe_browser_fetch_to(reader, cand["url"], dest, rules)
        if refused:
            if refused == NOT_PUBLIC:
                unsafe.add(cand["url"])
            continue
        why = getattr(reader, "dropped", {}).get(cand["url"])
        if why:
            # 글이 없는 PDF 는 검색 요약으로도 남기지 않는다. 까닭은 화면에 알린다
            pdf_skipped.append({"url": cand["url"], "reason": why})
            continue
        txt_path = pathlib.Path(str(dest) + ".txt")
        actual = exp_fetch.saved_url(txt_path) or cand["url"]
        if not official_collection._allowed(actual, rules):
            txt_path.unlink(missing_ok=True)
            continue
        published = published_day(exp_fetch.read_saved_full(str(txt_path))[2], fbody) if txt_path.is_file() else ""
        fbody = clean_fetched_intel_body(fbody)
        if len(fbody) >= rules["min_page_chars"] and not _body_belongs_to_other_company(fbody, aliases):
            excerpt = research_sources.focused_excerpt(fbody, det.get("role"), (det.get("posting_focus") or {}).get("duties"))
            fingerprint = research_sources.digest("".join(excerpt.split()))
            if official_pages and fingerprint in fingerprints:
                txt_path.unlink(missing_ok=True)
                continue
            fingerprints.add(fingerprint)
            saved_sources.append({
                "kind": cand["kind"],
                "title": (ftitle or cand["title"] or cand["host"])[:140],
                "url": actual,
                "file": dest.name + ".txt",
                "snippet": cand["snippet"],
                "chars": len(fbody),
                "body_excerpt": excerpt,
                **({"via": "ai_web_search"} if cand.get("via") == "ai_web_search" else {}),
                **({"published_at": published or cand.get("published_at")} if (published or cand.get("published_at")) else {}),
            })
            fetched_pages += 1
        else:
            try:
                txt_path.unlink(missing_ok=True)
            except OSError:
                pass
            if _body_belongs_to_other_company(fbody, aliases):
                saved_sources.append({
                    "kind": cand["kind"],
                    "title": (ftitle or cand["title"] or cand["host"])[:140],
                    "url": cand["url"],
                    "file": "",
                    "snippet": cand["snippet"],
                    "chars": len(fbody),
                    "body_excerpt": fbody[:1200],
                })
            elif cand.get("summary") or cand["snippet"]:
                fallback_body = str(cand.get("summary") or cand["snippet"]).strip()
                saved_sources.append({
                    "kind": cand["kind"],
                    "title": cand["title"] or cand["host"],
                    "url": cand["url"],
                    "file": ai_web_file if cand.get("via") == "ai_web_search" else "",
                    "snippet": cand["snippet"],
                    "chars": len(fallback_body),
                    "body_excerpt": "%s\n%s" % (cand["title"], fallback_body),
                    **({"via": "ai_web_search"} if cand.get("via") == "ai_web_search" else {}),
                    **({"published_at": cand["published_at"]} if cand.get("published_at") else {}),
                })

    if ai_web_used and ai_web_count > 0:
        # AI 웹검색으로 찾았지만 상위 5건 읽기에서 빠진 추가 출처도 요약으로 보존한다
        saved_urls = {s.get("url") for s in saved_sources if s.get("url")}
        for cand in (fin_candidates + ir_candidates + news_candidates):
            if cand.get("via") != "ai_web_search" or cand["url"] in saved_urls:
                continue
            summary_body = str(cand.get("summary") or cand.get("snippet") or "").strip()
            if not summary_body:
                continue
            saved_sources.append({
                "kind": cand["kind"],
                "title": cand["title"] or cand["host"],
                "url": cand["url"],
                "file": ai_web_file,
                "snippet": cand["snippet"],
                "chars": len(summary_body),
                "body_excerpt": "%s\n%s" % (cand["title"], summary_body),
                "via": "ai_web_search",
                **({"published_at": cand["published_at"]} if cand.get("published_at") else {}),
            })
            saved_urls.add(cand["url"])

    today = datetime.date.today().isoformat()
    for s in saved_sources:
        s["fetched_at"] = today
        s["source_company"] = clean_co

    dart_url = next((h["url"] for h in clean_dart if "naviCrpCik" in h["url"] or "dsaf" in h["url"]), "") or DEFAULT_DART_URL
    kind_url = next((h["url"] for h in clean_kind), "") or DEFAULT_KIND_URL

    bundle = {
        "company": clean_co,
        "official_site": official,
        "role": det.get("role") or "",
        "collected_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "aside_available": aside_available,
        "browser": reader.name,
        "browser_available": bool(reader.name),
        "browser_notice": reader.notice,
        "opendart_enabled": any(s["kind"] == "OpenDART" for s in saved_sources),
        "opendart_note": opendart.get("error") or "",
        "dart_url": dart_url,
        "kind_url": kind_url,
        "sminfo_url": "https://sminfo.mss.go.kr/",
        "counts": {
            "dart": len(clean_dart) + len(opendart.get("disclosures") or []),
            "kind": len(clean_kind),
            "fetched_pages": fetched_pages,
            "total_sources": len(saved_sources),
        },
        "sources": saved_sources,
    }
    company_info = opendart.get("company_info") or {}
    for key, value in (("stock_code", opendart.get("stock_code")),
                       ("home_url", _web_address(company_info.get("hm_url"))),
                       ("ir_url", _web_address(opendart.get("ir_url")))):
        if value:
            bundle[key] = value
    if opendart.get("table"):
        bundle["dart_table"] = dict(opendart["table"], company=opendart.get("corp_name") or clean_co)
    if opendart.get("candidates"):
        bundle["opendart_candidates"] = opendart["candidates"]
    if unsafe:
        bundle["unsafe_skipped"] = len(unsafe)
    if pdf_skipped:
        bundle["pdf_skipped"] = pdf_skipped
    if followups:
        bundle["research_followups"] = followups
    if priorities and aside_available:
        bundle["research_priorities"] = list(priorities)
    if aside_available:
        bundle["research_engine"] = "aside"
    elif ai_web_used and ai_web_count > 0:
        bundle["research_engine"] = "ai_web_search"
        if ai_web_agent:
            bundle["research_agent"] = ai_web_agent
        bundle["counts"]["ai_web_sources"] = ai_web_count
    else:
        bundle["research_engine"] = "opendart_only"
    stock_alias = opendart.get("stock_name") or opendart.get("corp_name") or ""
    bundle["opendart_has_key"] = bool(dart_key)
    progress("저장 중", [s["title"] for s in saved_sources])   # 그만뒀으면 여기서 멈춰 전 자료를 덮지 않는다
    # 모으는 사이에 넣거나 지운 자료가 사라지거나 되살아나지 않게, 저장하기 바로 전에 다시 읽어 합친다
    with db._write_transaction():
        now = db.get_target_detail(tid)
        if not now:
            raise KeyError("지원할 곳을 찾을 수 없어요.")
        if _plain_name(now["company"]) != _plain_name(clean_co):
            raise ValueError("모으는 동안 회사 이름이 바뀌어 모은 자료를 넣지 않았어요. 바뀐 이름으로 다시 모아 주세요.")
        if any((now.get(k) or "") != (det.get(k) or "") for k in ("url", "role", "posting_text", "job_group", "deadline")):
            raise ValueError("모으는 동안 공고나 직무가 바뀌었어요. 선택한 직무로 다시 조사해 주세요.")
        old = _without_guessed_company(now.get("collected") or {}, clean_co, bool(opendart.get("candidates")))
        old = _previous_materials(old, now)
        bundle["other_company_sources"] = [s for s in old.get("other_company_sources") or []
                                            if _is_user_source(s)]
        fresh = filter_collected_bundle(bundle, company=clean_co, stock_name=stock_alias)
        found = _gathered(fresh)
        bundle["counts"]["dart"] = len(opendart.get("disclosures") or [])
        if _plain_name(old.get("company")) == _plain_name(clean_co):
            unread = {c["url"] for c in chosen_fetch} - {s["url"] for s in saved_sources} - unsafe
            _merge_old(old, bundle, fresh, opendart, aside_available or ai_web_used, unread, raw_dir, rules)
        merged = {_source_key(s): s for s in bundle["sources"] + [s for s in old.get("sources") or [] if _is_user_source(s)]}
        bundle["sources"] = list(merged.values())
        bundle["counts"]["dart"] += sum(s.get("kind") == "DART" for s in bundle["sources"])
        bundle = filter_collected_bundle(bundle, company=clean_co, stock_name=stock_alias)
        if not found:
            bundle = _nothing_gathered(old, bundle, reader, ai_attempted=ai_web_used)
        bundle["counts"] = {**(bundle.get("counts") or {}), **research_sources.counts(bundle["sources"])}
        bundle["counts"]["fetched_pages"] = bundle["counts"]["official_pages"] + bundle["counts"]["external_pages"]
        db.update_target(tid, {"collected": bundle})
    return bundle
