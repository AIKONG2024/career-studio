#!/usr/bin/env python3
"""v3 공고 링크 파싱 + DART · KIND · 실적/재무 · 공식 IR/뉴스룸 수집기 (영문 ASCII 저장 경로).

Aside 조사 보고서(sources/2026-12-14_v3_blueprint/report.md)의 5단계 기업분석 프레임워크와
직무군별 DART 체크포인트를 그대로 반영하며, 타사 공시·일반 목록 페이지 노이즈를 걸러내고
실제 연간/분기 매출·영업이익·사업부 비중·현금흐름 수치가 담긴 원문을 우선 확보한다.
"""
import datetime
import json
import pathlib
import re
import secrets
import sys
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

def clean_fetched_intel_body(url: str, body: str, rules: dict = None) -> str:
    """수집한 기업 자료 원문에서 사이트의 로그인 상단 바 · 하단 법적 고지 같은 브라우저 잡음을 걷어낸다.

    규칙은 방법/양식/회사조사.json 의 site_cleaners 한 곳에 있다(지금은 네이버 증권). rules 를 주지 않으면 그 파일을 읽는다.
    """
    base = exp_fetch.tidy(body)
    if not base:
        return ""
    if rules is None:
        try:
            rules = exp_company.load_rules()
        except Exception:
            rules = {}
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    top_pats, foot_pats, stop_pats = [], [], []
    for sc in ((rules or {}).get("site_cleaners") or []):
        if not (isinstance(sc, dict) and sc.get("host")):
            continue
        try:
            if not re.search(sc["host"], host, re.I):
                continue
        except re.error:
            continue
        for key, bucket in (("strip_top_re", top_pats), ("cut_footer_re", foot_pats)):
            for pat in (sc.get(key) or []):
                try:
                    bucket.append(re.compile(pat, re.I))
                except re.error:
                    pass
        if sc.get("stop_top_re"):
            try:
                stop_pats.append(re.compile(sc["stop_top_re"]))
            except re.error:
                pass
    if not top_pats and not foot_pats:
        return base

    lines = base.split("\n")
    start_idx = 0
    while start_idx < len(lines):
        s = lines[start_idx].strip()
        if not s:
            start_idx += 1
            continue
        # 본문 줄(규칙의 stop_top_re)이나 40자 이상의 줄을 만나면 상단 바 지우기를 멈춘다
        if any(rx.search(s) for rx in stop_pats) or len(s) >= 40:
            break
        if any(rx.match(s) for rx in top_pats):
            start_idx += 1
            continue
        break

    trimmed = lines[start_idx:]
    cut_at = len(trimmed)
    for idx, ln in enumerate(trimmed):
        s = ln.strip()
        if s and any(rx.search(s) for rx in foot_pats):
            cut_at = idx
            break

    cleaned = exp_fetch.tidy("\n".join(trimmed[:cut_at]))
    return cleaned or base


def _safe_browser_fetch_to(browser, url: str, dest: pathlib.Path, wait_ms: int = 4000, timeout: int = 45) -> tuple:
    """페이지를 받은 뒤 리다이렉트 최종 URL을 SSRF 방어(exp_fetch.check_url)로 재검사한다.

    반환: (title, body, ssrf_blocked)
    """
    txt_path = pathlib.Path(str(dest) + ".txt")
    try:
        exp_fetch.check_url(url)
    except Exception:
        return "", "", True
    ftitle, fbody = browser.fetch_to(url, dest, wait_ms=wait_ms, timeout=timeout)
    final_url = exp_fetch.saved_url(txt_path)
    if final_url:
        try:
            exp_fetch.check_url(final_url)
        except Exception:
            try:
                txt_path.unlink(missing_ok=True)
            except OSError:
                pass
            return "", "", True
    return ftitle, fbody, False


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
            if s.get("user_added") or s.get("kind") == USER_INTEL_KIND:
                key = ("user_added", str(s.get("id") or ""), str(s.get("title") or ""), str(s.get("file") or ""))
            else:
                key = (str(s.get("kind") or ""), str(s.get("url") or ""), str(s.get("title") or ""))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            combined.append(dict(s))

    matched = []
    suspects = []
    for s in combined:
        if is_likely_other_company_source(s, aliases):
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
    fetched_pages = sum(1 for s in matched if not s.get("user_added") and s.get("file") and str(s.get("file")).endswith(".txt"))
    user_added_cnt = sum(1 for s in matched if s.get("user_added") or s.get("kind") == USER_INTEL_KIND)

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
    fetched_pages = sum(1 for s in sources if not s.get("user_added") and s.get("file") and str(s.get("file")).endswith(".txt"))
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
    }
    return out


def add_user_intel_source(
    db,
    tid: str,
    title: str = "",
    text: str = "",
    url: str = "",
    orig_filename: str = "",
) -> dict:
    """사용자가 직접 찾은 기업 자료(붙여 넣은 글 또는 올린 파일에서 뽑은 글)를 모아 둔 자료에 더한다."""
    det = db.get_target_detail(tid)
    if not det:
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

    src_id = "usrc_" + secrets.token_hex(6)
    raw_dir = db.raw_intel_dir / tid
    raw_dir.mkdir(parents=True, exist_ok=True)
    fname = "user_%s.txt" % src_id
    (raw_dir / fname).write_text(clean_text, encoding="utf-8")

    entry = {
        "id": src_id,
        "kind": USER_INTEL_KIND,
        "user_added": True,
        "title": clean_title,
        "url": clean_url,
        "file": fname,
        "filename": pathlib.Path(orig_filename).name[:120] if orig_filename else "",
        "snippet": clean_text[:360],
        "chars": len(clean_text),
        "body_excerpt": clean_text[:4800],
        "added_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    cur_bundle = det.get("collected")
    if isinstance(cur_bundle, dict):
        bundle = dict(cur_bundle)
        sources = list(bundle.get("sources") or [])
    else:
        bundle = _empty_collected_bundle(v2_intel._clean_company_name(det["company"]) or det["company"])
        sources = []
    sources.append(entry)
    bundle["sources"] = sources
    bundle = _recalc_bundle_counts(bundle)
    db.update_target(tid, {"collected": bundle})
    return bundle


def delete_user_intel_source(db, tid: str, src_id: str) -> dict:
    """사용자가 직접 더한 기업 자료 한 건을 모아 둔 자료에서 지운다."""
    det = db.get_target_detail(tid)
    if not det:
        raise KeyError("지원할 곳을 찾지 못했어요.")
    cur_bundle = det.get("collected")
    if not isinstance(cur_bundle, dict):
        raise KeyError("삭제할 자료를 찾지 못했어요.")
    sources = list(cur_bundle.get("sources") or [])
    removed = None
    kept = []
    for s in sources:
        if isinstance(s, dict) and s.get("user_added") and str(s.get("id") or "") == str(src_id):
            removed = s
        else:
            kept.append(s)
    if removed is None:
        raise KeyError("삭제할 자료를 찾지 못했어요.")

    fname = str(removed.get("file") or "").strip()
    if fname and "/" not in fname and "\\" not in fname and ".." not in fname:
        try:
            (db.raw_intel_dir / tid / fname).unlink(missing_ok=True)
        except OSError:
            pass

    bundle = dict(cur_bundle)
    bundle["sources"] = kept
    bundle = _recalc_bundle_counts(bundle)
    db.update_target(tid, {"collected": bundle})
    return bundle


def fetch_posting_from_url(url: str, browser=None) -> dict:
    with research_browser.ResearchBrowser(browser) as reader:
        got = reader.posting(url)
        return posting_parser.extract_posting_metadata(url, got)


def collect_target_intel(db, tid: str, research_priorities=None, *, browser=None, planner=None) -> dict:
    with research_browser.ResearchBrowser(browser) as reader:
        return _collect_target_intel(db, tid, research_priorities, reader, planner)


def _collect_target_intel(db, tid, research_priorities, reader, planner):
    """대상 기업(target_id)의 DART · KIND · 재무/실적 · 사업구조 · 공식 IR/뉴스룸 자료를 Aside(및 선택 OpenDART)로
    수집하고 career_db/raw_intel/<target_id>/ 아래 영문 ASCII 파일명으로 원문 저장한다."""
    det = db.get_target_detail(tid)
    if not det:
        raise KeyError("지원할 곳을 찾을 수 없어요.")
    clean_co = v2_intel._clean_company_name(det["company"])
    if not clean_co or clean_co in ("새 기업", "회사 미정"):
        raise ValueError("회사 이름이 아직 비어 있어요. 위쪽 '정보 수정'에서 실제 회사 이름을 넣은 뒤 기업 분석을 시작해 주세요.")
    aliases = _company_aliases(clean_co)
    priorities = research_plan.validate_priorities(research_priorities)
    aside_available = reader.name == "Aside"

    existing_user_sources = [
        dict(s)
        for s in ((det.get("collected") or {}).get("sources") or [])
        if isinstance(s, dict) and (s.get("user_added") or s.get("kind") == USER_INTEL_KIND)
    ]

    raw_dir = db.raw_intel_dir / tid
    raw_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    settings = db.get_settings()
    dart_key = (settings.get("dart_api_key") or "").strip()
    opendart = v2_intel._opendart_lookup(clean_co, dart_key, db.cache_dir)

    saved_sources = []
    if opendart.get("corp_code"):
        od_file = raw_dir / ("%s_0_opendart.json" % stamp)
        od_file.write_text(json.dumps(opendart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        saved_sources.append({
            "kind": "OpenDART",
            "title": "%s OpenDART 기업개황 · 최근 공시 · 연결 재무제표" % (opendart.get("corp_name") or clean_co),
            "url": "https://dart.fss.or.kr/dsab001/main.do",
            "file": od_file.name,
            "snippet": "",
            "chars": od_file.stat().st_size,
            "body_excerpt": json.dumps(opendart, ensure_ascii=False)[:5500],
        })

    rules = exp_company.load_rules()
    exclude_res = [re.compile(p) for p in (rules.get("exclude_hosts") or [])]

    role_kw = (det["role"] or "")[:24]
    yr = datetime.date.today().year
    # 영문+한글 병기 회사명(예: "HNIX 에이치엔아이엑스")은 OR 검색으로 묶어 DART·뉴스 적중률을 높인다
    m_bi = re.fullmatch(r"([A-Za-z0-9&+.]{2,14})\s+([가-힣]{2,16})", clean_co)
    if m_bi:
        q_co = '("%s" OR "%s")' % (m_bi.group(1), m_bi.group(2))
        q_co_single = m_bi.group(1)
    else:
        q_co = '"%s"' % clean_co
        q_co_single = clean_co
    search_specs = [
        ("재무·실적", '%s %d %d 연간 매출 영업이익 영업이익률 실적' % (q_co, yr - 2, yr - 1)),
        ("재무·종목", 'site:finance.naver.com/item/main.naver "%s"' % q_co_single),
        ("사업구조·IR", '%s 사업부별 매출 비중 사업보고서 현금흐름 R&D' % q_co),
        ("DART", 'site:dart.fss.or.kr %s 사업보고서 OR 분기보고서 OR 주요사항보고서' % q_co),
        ("KIND", 'site:kind.krx.co.kr %s 영업실적 OR 공시 OR 투자' % q_co),
        ("뉴스룸·전략", '%s %d OR %d 신규 투자 전략 %s' % (q_co, yr - 1, yr, role_kw)),
    ]

    dart_hits, kind_hits = [], []
    fin_candidates, ir_candidates, news_candidates = [], [], []
    seen = set()
    seen_titles = set()

    ordered_specs = research_plan.ordered_search_specs(search_specs, priorities)
    def search(kind, q, extra=False):
        limit_n = 4 if kind in ("재무·종목", "KIND") else 6
        for r in reader.search(q)[:limit_n]:
            u = (r.get("url") or "").strip()
            try:
                u = exp_fetch.check_url(u)
            except Exception:
                continue
            cu = exp_company._clean_url(u)
            if cu in seen:
                continue
            host = (urllib.parse.urlsplit(cu).hostname or "").lower()
            title = str(r.get("title") or "").strip()[:140]
            snippet = str(r.get("snippet") or "").strip()[:360]

            if kind not in ("DART", "KIND", "재무·종목") and any(rx.search(host) for rx in exclude_res):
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
            if kind == "DART" or "dart.fss.or.kr" in host:
                if not GENERIC_DISC_RE.search(title) or any(al in exp_company._plain(title + " " + snippet) for al in aliases):
                    dart_hits.append(entry)
            elif kind == "KIND" or "kind.krx.co.kr" in host:
                if any(al in exp_company._plain(title + " " + snippet) for al in aliases):
                    kind_hits.append(entry)
            elif kind in ("재무·실적", "재무·종목"):
                if not cu.lower().endswith(".pdf"):
                    fin_candidates.append(entry)
            elif kind == "사업구조·IR":
                if not cu.lower().endswith(".pdf"):
                    ir_candidates.append(entry)
            else:
                if not cu.lower().endswith(".pdf"):
                    news_candidates.append(entry)

    followups = []
    if reader.name:
        for kind, query in ordered_specs:
            search(kind, query)
        if planner and not reader.stopped and det.get("posting_text"):
            # 검색 결과만 사용한다. 기존 저장 자료와 직접 추가한 원문은 전달하지 않는다.
            hits = [item for pool in (fin_candidates, ir_candidates, news_candidates, dart_hits, kind_hits)
                    for item in pool[:2]]
            topics = planner(clean_co, det["role"], det["posting_text"], hits)
            for kind, query, label in research_plan.followup_specs(topics, q_co, role_kw):
                if reader.stopped:
                    break
                search(kind, query, extra=True)
                followups.append(label)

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
            if "finance.naver.com/item/main" in it["url"]:
                sc += 12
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

    # 기존 최대 5건에서 공고 판독기가 정한 우선순위가 있으면 목적별 읽기 수를 조절한다.
    chosen_fetch = []
    used_urls = set()

    def _pick(pool, k):
        cnt = 0
        for c in pool:
            if c["url"] in used_urls:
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
    if len(chosen_fetch) < 5:
        remaining = [candidate for purpose, _ in allocations for candidate in pools[purpose]]
        _pick(remaining, 5 - len(chosen_fetch))

    fetched_pages = 0
    for idx, cand in enumerate(chosen_fetch, 1):
        host_slug = re.sub(r"[^0-9A-Za-z.-]", "", cand["host"])[:30] or "site"
        dest = raw_dir / ("%s_%d_%s" % (stamp, idx, host_slug))
        ftitle, fbody, ssrf_blocked = _safe_browser_fetch_to(reader, cand["url"], dest, wait_ms=4000, timeout=45)
        if ssrf_blocked:
            continue
        fbody = clean_fetched_intel_body(cand["url"], fbody, rules=rules)
        txt_path = pathlib.Path(str(dest) + ".txt")
        if len(fbody) >= 180 and not _body_belongs_to_other_company(fbody, aliases):
            # 네이버 증권 로그인 헤더 등 정제된 본문으로 저장 파일도 덮어 개인정보 잡음을 남기지 않는다
            if txt_path.is_file():
                try:
                    head_raw, sep, _ = txt_path.read_text(encoding="utf-8", errors="replace").partition("\n\n")
                    if sep:
                        txt_path.write_text(head_raw + "\n\n" + fbody + "\n", encoding="utf-8")
                except OSError:
                    pass
            saved_sources.append({
                "kind": cand["kind"],
                "title": (ftitle or cand["title"] or cand["host"])[:140],
                "url": cand["url"],
                "file": dest.name + ".txt",
                "snippet": cand["snippet"],
                "chars": len(fbody),
                "body_excerpt": fbody[:4800],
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
            elif cand["snippet"]:
                saved_sources.append({
                    "kind": cand["kind"],
                    "title": cand["title"] or cand["host"],
                    "url": cand["url"],
                    "file": "",
                    "snippet": cand["snippet"],
                    "chars": len(cand["snippet"]),
                    "body_excerpt": "%s\n%s" % (cand["title"], cand["snippet"]),
                })

    if existing_user_sources:
        saved_sources.extend(existing_user_sources)

    dart_url = next((h["url"] for h in clean_dart if "naviCrpCik" in h["url"] or "dsaf" in h["url"]), "") or DEFAULT_DART_URL
    kind_url = next((h["url"] for h in clean_kind), "") or DEFAULT_KIND_URL

    bundle = {
        "company": clean_co,
        "collected_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "aside_available": aside_available,
        "browser": reader.name,
        "browser_available": bool(reader.name),
        "browser_notice": reader.notice,
        "opendart_enabled": bool(opendart.get("corp_code")),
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
    if followups:
        bundle["research_followups"] = followups
    if priorities and reader.name:
        bundle["research_priorities"] = list(priorities)
    stock_alias = opendart.get("stock_name") or opendart.get("corp_name") or ""
    bundle = filter_collected_bundle(bundle, company=clean_co, stock_name=stock_alias)
    db.update_target(tid, {"collected": bundle})
    return bundle
