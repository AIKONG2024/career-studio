#!/usr/bin/env python3
"""채용 공고 URL · DOM 메타데이터(JSON-LD/OG/Headings) · 본문 기반 회사명·직무·마감일 정밀 추출기.

설계 원칙:
1. 계층적 추출 우선순위:
   (1) JSON-LD schema.org/JobPosting (hiringOrganization.name / title / validThrough)
   (2) 국내·글로벌 주요 채용 플랫폼/ATS 전용 규칙 (사람인·잡코리아·원티드·점핏·그리팅·나인하이어·마이다스인·인크루트·캐치·자소설닷컴·랠릿·프로그래머스·로켓펀치·리멤버·링크드인·레버·그린하우스·애쉬비·대기업 채용관)
   (3) 도메인 스템 + 의미 점수(회사명 신호 vs 직무명 신호) 기반 일반 기업 채용 페이지 파싱
   (4) DOM 제목(h1/h2/h3) 및 본문 구조(라벨 · '채용공고'~'담당업무' 사이 게시판 제목 · 푸터 법인명) 보조 추출
2. 회사명·직무 뒤바뀜 자동 감지/교정 + 포털명·브레드크럼 노이즈('공고(상세페이지)', 'SK Careers', '채용공고' 등) 원천 차단.
3. 신뢰도(high | medium | low)를 함께 반환해, 애매한 링크만 서버에서 초경량 AI 보조 판독 또는 사용자 확인 창으로 넘긴다.
"""
import datetime
import re
import urllib.parse

# 포털·ATS·채용관 이름 (회사명 자리에 절대 들어가면 안 되는 노이즈)
PORTAL_NOISE = {
    "사람인", "잡코리아", "원티드", "점핏", "그리팅", "나인하이어", "인크루트", "캐치",
    "자소설닷컴", "자소설", "로켓펀치", "링크드인", "랠릿", "프로그래머스", "리멤버",
    "블라인드", "블라인드하이어", "잡플래닛", "알바몬", "알바천국", "워크넷", "고용24",
    "saramin", "jobkorea", "wanted", "jumpit", "greeting", "greetinghr", "ninehire",
    "incruit", "catch", "jasoseol", "rocketpunch", "linkedin", "rallit", "programmers",
    "remember", "blindhire", "jobplanet", "lever", "greenhouse", "ashby", "workday",
    "recruiter", "sk careers", "skcareers", "lg careers", "lgcareers",
    "samsung careers", "samsungcareers", "hanwhain", "career", "careers",
    "jobs", "job", "recruit", "recruitment", "hiring", "apply", "talent",
}

# 일반 페이지 제목·내비게이션 메뉴 노이즈 (회사명·직무명 둘 다 불가)
GENERIC_PAGE_NOISE_RE = re.compile(
    r"^(?:"
    r"(?:채용|모집|인재\s*채용|인재\s*영입)?\s*(?:공고|안내|정보)\s*(?:\(?상세\s*(?:페이지|보기|화면)?\)?|목록|현황|게시판|뷰|조회)?|"
    r"상세\s*(?:페이지|보기|화면)|채용\s*(?:홈페이지|사이트|포털|페이지|시스템)|"
    r"채용|인재\s*채용|인재\s*영입|입사\s*지원|지원하기|지원서\s*작성|공지\s*사항|게시판|목록|목록으로|"
    r"회사\s*소개|사업\s*소개|기업\s*소개|커뮤니케이션|홍보\s*센터|고객\s*지원|문의하기|윤리\s*경영|"
    r"개인정보\s*처리방침|이용\s*약관|오시는\s*길|전체\s*공고|진행\s*중인\s*공고|진행\s*공고|"
    r"커리어|홈|메인|home|jobs?|careers?|recruit(?:ment|ing)?|notice|announcement|view|detail|board|list|login|로그인|"
    r"새\s*기업|회사\s*미정|미정"
    r")$",
    re.I,
)

# 단일 기업 공식 채용 도메인 매핑 (본문에 더 구체적인 계열사가 없을 때 기본 회사명)
DIRECT_COMPANY_HOSTS = {
    "navercorp.com": "네이버",
    "navercloudcorp.com": "네이버클라우드",
    "naverlabs.com": "네이버랩스",
    "naverwebtoon.com": "네이버웹툰",
    "kakao.com": "카카오",
    "kakaobank.com": "카카오뱅크",
    "kakaopay.com": "카카오페이",
    "kakaomobility.com": "카카오모빌리티",
    "kakaoenterprise.com": "카카오엔터프라이즈",
    "toss.im": "토스",
    "coupang.jobs": "쿠팡",
    "coupang.com": "쿠팡",
    "woowahan.com": "우아한형제들",
    "linecorp.com": "라인플러스",
    "hyundai.com": "현대자동차",
    "hyundai-autoever.com": "현대오토에버",
    "mobis.co.kr": "현대모비스",
    "hyundai-mobis.com": "현대모비스",
    "kia.com": "기아",
    "krafton.com": "크래프톤",
    "ncsoft.com": "엔씨소프트",
    "nexon.com": "넥슨",
    "daangn.com": "당근",
    "musinsa.com": "무신사",
    "bucketplace.com": "오늘의집",
    "yanolja.com": "야놀자",
    "kurly.com": "컬리",
    "zigbang.com": "직방",
    "socar.kr": "쏘카",
    "sendbird.com": "센드버드",
    "dunamu.com": "두나무",
    "upstage.ai": "업스테이지",
    "lunit.io": "루닛",
    "rebellions.ai": "리벨리온",
    "furiosa.ai": "퓨리오사AI",
}

# 다수 계열사가 함께 올라오는 대기업 그룹 통합 채용관 (그룹명 대신 실제 계열사를 본문에서 탐색)
GROUP_PORTAL_HOSTS = {
    "skcareers.com": ("SK", r"\bSK\s*(?:하이닉스|이노베이션|텔레콤|에코플랜트|온|네트웍스|바이오팜|바이오사이언스|실트론|에너지|지오센트릭|엔무브|브로드밴드|스퀘어|가스|케미칼|머티리얼즈|디스커버리|실드|쉴더스|플래닛|렌터카|매직|증권|AX|C&C|E&S|IET|[가-힣]{2,8})"),
    "lg.com": ("LG", r"\bLG\s*(?:전자|에너지솔루션|화학|디스플레이|이노텍|유플러스|생활건강|CNS|AI연구원|헬로비전|하우시스|경영연구원|[가-힣]{2,8})"),
    "samsungcareers.com": ("삼성", r"삼성(?:전자|SDS|SDI|전기|바이오로직스|바이오에피스|물산|중공업|엔지니어링|E&A|생명|화재|증권|카드|디스플레이|웰스토리|글로벌리서치)"),
    "hanwhain.com": ("한화", r"한화(?:에어로스페이스|오션|솔루션|시스템|비전|생명|손해보험|투자증권|자산운용|엔진|정밀기계|호텔앤드리조트|커넥트|에너지|토탈에너지스|임팩트|[가-힣]{2,8})"),
    "lotte.co.kr": ("롯데", r"롯데(?:이노베이트|케미칼|쇼핑|웰푸드|칠성음료|에너지머티리얼즈|정밀화학|건설|글로벌로지스|렌탈|호텔|카드|손해보험|바이오로직스|정보통신|면세점|[가-힣]{2,8})"),
    "cj.net": ("CJ", r"\bCJ\s*(?:올리브네트웍스|올리브영|제일제당|대한통운|ENM|프레시웨이|푸드빌|CGV|바이오사이언스|[가-힣]{2,8})"),
    "posco.co.kr": ("포스코", r"포스코(?:퓨처엠|인터내셔널|이앤씨|DX|홀딩스|스틸리온|모빌리티솔루션|플로우|엠텍)?"),
    "hd.com": ("HD현대", r"HD현대(?:중공업|삼호|미포|일렉트릭|사이트솔루션|인프라코어|건설기계|오일뱅크|마린솔루션|로보틱스|에너지솔루션)?"),
    "hyundai.com": ("현대", r"현대(?:자동차|모비스|오토에버|글로비스|위아|트랜시스|로템|제철|건설|엔지니어링|카드|캐피탈|커머셜|해상|백화점|이지웰|엘리베이터|케피코)"),
}

# 회사명 강신호 패턴
LEGAL_ENTITY_RE = re.compile(r"(?:\(주\)|㈜|주식회사|\(유\)|유한회사|\bInc\.?\b|\bCorp\.?\b|\bCo\.,?\s*Ltd\.?|\bLLC\b|\bLtd\.?\b)", re.I)
COMPANY_SUFFIX_RE = re.compile(
    r"(?:전자|자동차|모비스|이노베이션|하이닉스|텔레콤|바이오|케미칼|제약|건설|중공업|물산|"
    r"생명|화재|증권|은행|카드|캐피탈|금융|네트웍스|솔루션즈?|시스템즈?|테크|랩스|소프트|"
    r"게임즈|엔터테인먼트|커머스|홀딩스|공사|공단|연구원|진흥원|재단|병원|대학교|에이치엔아이엑스|"
    r"오토에버|글로비스|이노베이트|퓨처엠|에너지|머티리얼즈|디스플레이|이노텍|플래닛|뱅크|페이|모빌리티|"
    r"클라우드|페이먼츠|엔터프라이즈|로보틱스|팩토리|파트너스|컴퍼니|스튜디오|코퍼레이션|인더스트리|로지스틱스|"
    r"인터내셔널|에어로스페이스|오션|시큐리티|메디컬|헬스케어|모터스|파워|에너테크)$"
)

# 직무명·공고명 강신호 패턴 (단일 브랜드명 '넥스트클라우드' 등에 포함된 일반 IT 단어는 단독 매칭하지 않음)
ROLE_KEYWORD_RE = re.compile(
    r"(?:"
    r"개발자?|엔지니어|매니저|기획자?|디자이너|마케터|마케팅|영업|분석가?|연구원|컨설턴트|아키텍트|"
    r"공정|설비|품질|생산|보안|인프라|운영|회계|재무|인사|법무|구매|물류|총무|홍보|전략|비서|행정|심사|"
    r"담당자?|연동|구축|설계|검증|테스트|자동화|고도화|최적화|유지보수|"
    r"백엔드|프론트엔드|풀스택|인공지능|머신러닝|딥러닝|모델링|파이프라인|"
    r"(?:^|\s)(?:서버|클라우드|데이터|플랫폼|서비스)(?=\s|$)|"
    r"\b(?:AI|ML|DL|LLM|NLP|RAG|CV|VLM|QA|QC|PM|PO|PD|UI|UX|BX|HR|IR|PR|SW|HW|FW|ERP|SAP|MES|PLC|BIM|CAD|CAE|SRE|DevOps|MLOps|iOS|Android|Backend|Frontend|Fullstack|Data|Cloud|Security|Product|Software|Hardware|System|Network|Research|R&D|AX|DX)\b|"
    r"\b(?:Engineer|Developer|Manager|Designer|Analyst|Specialist|Scientist|Lead|Architect|Consultant|Planner|Marketer|Operator|Coordinator|Recruiter|Intern)\b"
    r")",
    re.I,
)
POSTING_MARKER_RE = re.compile(
    r"(?:신입|경력|인턴|정규직|계약직|채용|모집|영입|공채|수시|상시|전환형|체험형|부문|분야|직무|포지션|담당|팀원|리드|파트장|책임|선임|주니어|시니어)",
    re.I,
)

# 본문 섹션 앵커 (이 바로 위 줄에 공고 제목/직무명이 오는 경우가 매우 많음)
SECTION_ANCHOR_RE = re.compile(
    r"^(?:[\[\(•\-·■▶★\d.)\s]*)(?:"
    r"담당\s*업무|주요\s*업무|업무\s*내용|직무\s*내용|직무\s*소개|포지션\s*소개|팀\s*소개|"
    r"지원\s*자격|자격\s*요건|필수\s*요건|우대\s*사항|모집\s*요강|모집\s*내용|채용\s*내용|"
    r"전형\s*절차|근무\s*조건|근무\s*환경|Responsibilities|What you will do|Qualifications"
    r")(?:\s*[:：]?)$",
    re.I,
)

# 게시판 상단 브레드크럼/네비게이션 행 스킵 패턴
NAV_OR_META_LINE_RE = re.compile(
    r"^(?:"
    r"home|홈|메인|인재채용|채용공고|채용|채용안내|채용정보|모집공고|회사소개|사업소개|기업소개|"
    r"이력서|교육\s*[•·/]\s*이벤트|콘텐츠|커뮤니티|기업\s*서비스|기업회원|기업\s*[•·/]\s*연봉|본문\s*바로가기|주메뉴\s*바로가기|"
    r"커뮤니케이션|홍보센터|고객지원|문의하기|윤리경영|로그인|회원가입|회원가입\s*/\s*로그인|전체메뉴|검색|목록|목록으로|"
    r"이전\s*글|다음\s*글|공유하기|스크랩|북마크|지원하기|입사지원|즉시지원|공고\s*공유|"
    r"~|[-–—|/·•*]+|\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}(?:\s*[~-]\s*(?:\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}|채용\s*시\s*마감|상시))?|"
    r"D-\d+|D-Day|상시\s*채용|수시\s*채용|채용\s*시\s*마감|마감\s*임박|접수중|진행중|"
    r"조회수?\s*[:：]?\s*\d+|작성일\s*[:：]?.*|등록일\s*[:：]?.*|마감일\s*[:：]?.*|"
    r"(?:신입|경력|신입/경력|경력무관|정규직|계약직|인턴|서울|경기|판교|강남|분당|인천|부산|대전|대구|울산|광주|수원|화성|평택|청주|구미|창원|재택|하이브리드)(?:\s*[·|,/]\s*(?:신입|경력|정규직|계약직|인턴|무관|서울|경기|판교|강남|분당|재택|하이브리드|\d+년.*))*"
    r")$",
    re.I,
)


# 마감일: 틀린 값보다 빈 값. 마감이라고 적힌 자리의 날짜만 읽는다
_DATE = r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})(?!\d)\s*일?"
_TIME = r"(?:\s*\([월화수목금토일]\))?,?(\s*\d{1,2}\s*[:시]\s*(?:\d{2}분?)?)?"
_MARK = r"(?:마감\s*(?:일시|일자|일|기한)|(?:접수|지원|모집)\s*마감(?:\s*(?:일시|일자|일|기한))?|End\s*Date|Application\s*Deadline|Closing\s*Date)"
_DEADLINE_AFTER_LABEL = re.compile(_MARK + r"\s*[:：]?\s*~?\s*" + _DATE, re.I)
_DEADLINE_RANGE = re.compile(_DATE + _TIME + r"\s*(?:부터\s*)?~\s*" + _DATE + _TIME)
_DEADLINE_DATE_THEN_MARK = re.compile(_DATE + _TIME + r"\s*(?:까지)?[ \t]*(?:접수[ \t]*)?마감")
_DEADLINE_UNTIL = re.compile(r"(?:접수|모집|지원)[^\n~]{0,12}~\s*" + _DATE)
_APPLY_WORDS = re.compile(r"접수|모집\s*기간|지원\s*기간|공고\s*기간|서류")
_NOT_APPLY_WORDS = re.compile(r"면접|근무|교육|입사|발표|계약")
_ALWAYS_OPEN = re.compile(
    r"(?:%s\s*[:：]?\s*(?:상시(?:\s*채용)?|수시\s*채용|채용\s*시))|"
    r"(?:^[ \t]*[*※·•\-]?[ \t]*(?:상시\s*채용|채용\s*시\s*마감)[ \t]*$)" % _MARK, re.I | re.M)


def _iso_date(y, mo, d) -> str:
    try:
        return datetime.date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return ""


# 마감일 칸 하나가 통째로 날짜인 모양. 본문에서 찾는 것과 달리 앞뒤에 다른 글이 있으면 읽지 않는다
_DEADLINE_FIELD = re.compile(
    r"~?\s*(?:(20\d{2})\s*[.\-/년]\s*)?(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*[.일]?\s*(?:\([월화수목금토일]\))?,?\s*"
    r"(?:(\d{1,2})\s*(?::\s*(\d{2})|시(?:\s*(\d{1,2})분)?))?\s*(?:까지|마감)?")


def normalize_deadline(value: str, today: datetime.date) -> str:
    """흔한 날짜 표기를 'YYYY-MM-DD'(시각이 있으면 뒤에 'HH:MM')로. 해가 없으면 today 부터 가장 가까운 앞날.
    읽지 못하는 글('상시채용', '채용 시 마감' 등)은 그대로 돌려준다."""
    m = _DEADLINE_FIELD.fullmatch(str(value or "").strip())
    if not m:
        return value
    year, mo, d, hour, mi, mi2 = m.groups()
    day = ""
    if year:
        day = _iso_date(year, mo, d)
    else:
        for y in range(today.year, today.year + 9):      # 2월 29일은 몇 해 뒤일 수 있다
            day = _iso_date(y, mo, d)
            if day and day >= today.isoformat():
                break
    if not day:
        return value
    if hour is None:
        return day
    h, mi = int(hour), int(mi or mi2 or 0)
    if (h, mi) == (24, 0):
        h, mi = 23, 59
    return "%s %02d:%02d" % (day, h, mi) if h < 24 and mi < 60 else value


def _with_time(day: str, text: str) -> str:
    """본문에서 그 날짜 옆에 적힌 시각이 있으면 붙인다(지금까지 'YYYY-MM-DD HH:MM' 으로 담아 왔다). 여럿이면 뒤의 것이 끝 시각이다."""
    out = day
    for m in re.finditer(_DATE + r"(?:\s*\([월화수목금토일]\))?,?\s*(\d{1,2})\s*(?::|시)\s*(\d{2})(?!\d)", text):
        if _iso_date(*m.group(1, 2, 3)) == day and int(m.group(4)) < 24 and int(m.group(5)) < 60:
            out = "%s %02d:%02d" % (day, int(m.group(4)), int(m.group(5)))
    return out


def find_posting_deadline(text: str, title: str = "", description: str = "") -> str:
    """메타 설명의 '마감일 : 날짜' → 본문에서 마감이라고 적힌 자리(가장 앞의 것) → 상시채용. 못 찾으면 빈 값."""
    m = re.search(r"마감일?\s*[:：]\s*" + _DATE, description or "")
    if m and _iso_date(*m.groups()):
        return _iso_date(*m.groups())
    found = []   # (본문에서의 자리, 날짜)
    for rx in (_DEADLINE_AFTER_LABEL, _DEADLINE_UNTIL):
        for m in rx.finditer(text):
            found.append((m.start(), _iso_date(*m.groups()[-3:])))
    for m in _DEADLINE_RANGE.finditer(text):
        g = m.groups()
        start, end = _iso_date(*g[0:3]), _iso_date(*g[4:7])
        before = text[max(0, m.start() - 40):m.start()]
        line = before.rsplit("\n", 1)[-1]
        # 끝이 앞서면 오타이고, 접수 말고 면접 · 근무 기간의 '~' 는 마감이 아니다
        if start and end >= start and not _NOT_APPLY_WORDS.search(line) and (_APPLY_WORDS.search(before) or (g[3] and g[7])):
            found.append((m.start(), end))
    for m in _DEADLINE_DATE_THEN_MARK.finditer(text):
        line = text[text.rfind("\n", 0, m.start()) + 1:m.end()]
        if (re.search(r"서류|접수|지원|모집", line) or "까지" in m.group(0)) and not re.search(r"면접|발표", line):
            found.append((m.start(), _iso_date(*m.group(1, 2, 3))))
    dated = sorted(x for x in found if x[1])
    if dated:
        return dated[0][1]
    if _ALWAYS_OPEN.search(text) or re.search(r"상시\s*채용|채용\s*시\s*마감", title or ""):
        return "상시채용"
    return ""


def _norm_plain(s: str) -> str:
    return re.sub(r"[\s\(\)\[\]·\-_/,.㈜]+", "", (s or "").lower())


def _trim_company_edges(s: str) -> str:
    """앞뒤의 꾸밈 글자를 떼되, 짝이 있는 괄호('다온커머스(다온ON)')는 남긴다."""
    edge = " -|·<>\"'©®"
    while True:
        before, s = s, s.strip(edge)
        for o, c in ("()", "[]"):
            if s.startswith(o) and s.endswith(c) and s.find(c) == len(s) - 1:
                s = s[1:-1]               # 통째로 감싼 괄호
            elif s.startswith((o, c)) and s.count(o) != s.count(c):
                s = s[1:]                 # 짝 없이 남은 괄호
            elif s.endswith((o, c)) and s.count(o) != s.count(c):
                s = s[:-1]
        if s == before:
            return s


def clean_company_name(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"\s+", " ", s)
    # 앞뒤 법인 표기 제거
    s = re.sub(r"^(?:\(주\)|㈜|주식회사|\(유\)|유한회사)\s*", "", s)
    s = re.sub(r"\s*(?:\(주\)|㈜|주식회사|\(유\)|유한회사)$", "", s)
    # 뒤따르는 채용/커리어 꼬리표 제거 (단, 회사명 자체가 비지 않도록)
    s2 = re.sub(r"\s*(?:채용\s*홈페이지|채용\s*사이트|채용\s*공고|인재\s*영입|인재\s*채용|채용|커리어|Careers?|Recruit(?:ment)?|Jobs?)$", "", s, flags=re.I).strip()
    if len(s2) >= 2:
        s = s2
    s = _trim_company_edges(s)
    return s


def clean_role_title(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*\(\s*(?:D-\d+|D-Day|오늘\s*마감|상시\s*채용)?\s*\)\s*", " ", s, flags=re.I)
    s = re.sub(r"\s*[-|·]\s*(?:사람인|잡코리아|원티드|점핏|인크루트|캐치|자소설닷컴|링크드인|그리팅|나인하이어)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -|·<>\"'")
    return s


def is_portal_or_noise(s: str) -> bool:
    t = (s or "").strip()
    if not t or len(t) < 2:
        return True
    tl = t.lower()
    if tl in PORTAL_NOISE:
        return True
    if GENERIC_PAGE_NOISE_RE.match(t):
        return True
    if re.fullmatch(r"(?:D-\d+|D-Day|20\d{2}[.\-/]\d{1,2}[.\-/]\d{1,2}|~|[\d\s.\-/~]+)", t, re.I):
        return True
    return False


def _host_info(url: str) -> tuple:
    """(host_lower, base_domain, primary_stem, subdomain_stem)"""
    p = urllib.parse.urlsplit(url or "")
    host = (p.hostname or "").lower()
    if not host:
        return "", "", "", ""
    labels = [x for x in host.split(".") if x]
    # co.kr / or.kr / go.kr / ac.kr / ne.kr 등 2단계 ccTLD 처리
    if len(labels) >= 3 and labels[-1] in ("kr", "jp", "uk", "cn", "au") and labels[-2] in ("co", "or", "go", "ac", "ne", "re", "pe", "go"):
        base_domain = ".".join(labels[-3:])
        primary_stem = labels[-3]
        sub_labels = labels[:-3]
    elif len(labels) >= 2:
        base_domain = ".".join(labels[-2:])
        primary_stem = labels[-2]
        sub_labels = labels[:-2]
    else:
        base_domain = host
        primary_stem = host
        sub_labels = []
    sub_clean = [x for x in sub_labels if x not in ("www", "m", "career", "careers", "recruit", "jobs", "job", "apply", "hire", "talent", "kr", "ko")]
    sub_stem = sub_clean[0] if sub_clean else ""
    return host, base_domain, primary_stem, sub_stem


def _matches_host_stem(candidate: str, stem: str) -> bool:
    if not candidate or not stem or len(stem) < 3:
        return False
    if stem in ("saramin", "jobkorea", "wanted", "jumpit", "greetinghr", "ninehire", "recruiter", "incruit", "catch", "jasoseol", "rocketpunch", "linkedin", "rallit", "programmers", "rememberapp", "lever", "greenhouse", "ashbyhq", "skcareers", "samsungcareers", "hanwhain", "naver", "kakao", "google", "notion", "oopy", "career"):
        return False
    cand_alnum = re.sub(r"[^a-z0-9]", "", candidate.lower())
    stem_alnum = re.sub(r"[^a-z0-9]", "", stem.lower())
    if not cand_alnum or not stem_alnum:
        return False
    return stem_alnum == cand_alnum or (len(stem_alnum) >= 4 and (stem_alnum in cand_alnum or cand_alnum in stem_alnum))


def score_company(s: str, host_stem: str = "", og_site_name: str = "") -> int:
    t = (s or "").strip()
    if not t or is_portal_or_noise(t):
        return -10
    sc = 0
    if LEGAL_ENTITY_RE.search(t):
        sc += 6
    if COMPANY_SUFFIX_RE.search(clean_company_name(t)):
        sc += 4
    if _matches_host_stem(t, host_stem):
        sc += 5
    if og_site_name and not is_portal_or_noise(og_site_name):
        on = _norm_plain(clean_company_name(og_site_name))
        tn = _norm_plain(clean_company_name(t))
        if on and tn and (on == tn or (len(on) >= 3 and (on in tn or tn in on))):
            sc += 4
    # 영문 약어 + 한글 음차 (예: "HNIX 에이치엔아이엑스", "LGU+ 엘지유플러스")
    if re.fullmatch(r"[A-Za-z0-9&+]{2,12}\s+[가-힣]{2,14}", t) and not ROLE_KEYWORD_RE.search(t):
        sc += 4
    # 너무 긴 문장형은 회사명 가능성 낮음
    if len(t) > 28:
        sc -= 4
    if "/" in t or "," in t:
        sc -= 2
    return sc


def score_role(s: str) -> int:
    t = (s or "").strip()
    if not t or is_portal_or_noise(t):
        return -10
    sc = 0
    hits = ROLE_KEYWORD_RE.findall(t)
    if hits:
        sc += min(10, 4 + 2 * (len(hits) - 1))
    pm = POSTING_MARKER_RE.findall(t)
    if pm:
        # '회사명 채용'처럼 단순 '채용' 1개만 끝에 붙은 경우 과대평가 방지
        non_generic_pm = [m for m in pm if m.lower() not in ("채용", "영입")]
        if non_generic_pm:
            sc += min(6, 3 * len(non_generic_pm))
        elif hits:
            sc += 2
    if re.search(r"및|/|\[.*\]|\(.*\)", t) and len(t) >= 6:
        sc += 1
    if LEGAL_ENTITY_RE.search(t):
        sc -= 5
    return sc


def is_invalid_company(s: str, host_stem: str = "") -> bool:
    raw = (s or "").strip()
    has_legal = bool(LEGAL_ENTITY_RE.search(raw))
    c = clean_company_name(raw)
    if not c or len(c) < 2 or len(c) > 45:
        return True
    if is_portal_or_noise(c):
        return True
    if re.search(r"[<>»›]", c):
        return True
    # '(주)/㈜/주식회사' 법인 표기가 원문에 있었으면 확실한 회사명
    if has_legal:
        return False
    # 순수 직무명/공고명처럼 보이고 회사 신호가 전혀 없으면 회사명 불가
    sc_r = score_role(c)
    sc_c = score_company(c, host_stem=host_stem)
    if sc_r >= 4 and sc_c <= 0:
        return True
    return False


def is_invalid_role(s: str, company: str = "") -> bool:
    r = clean_role_title(s)
    if not r or len(r) < 2 or len(r) > 120:
        return True
    if is_portal_or_noise(r):
        return True
    if re.search(r"공고\s*\(?상세\s*페이지\)?|상세\s*페이지", r):
        return True
    if company and _norm_plain(clean_company_name(r)) == _norm_plain(clean_company_name(company)):
        return True
    return False


def _extract_group_affiliate(base_domain: str, blob: str) -> str:
    spec = GROUP_PORTAL_HOSTS.get(base_domain)
    if not spec or not blob:
        return ""
    _, rx_str = spec
    counts = {}
    for m in re.finditer(rx_str, blob):
        cand = re.sub(r"\s+", " ", m.group(0)).strip()
        if is_portal_or_noise(cand):
            continue
        if re.search(r"(?:채용|커리어|그룹|공채|인재|신입|경력)$", cand):
            continue
        # 앞쪽(제목/상단)에 나올수록 가중치
        w = 3 if m.start() < 400 else 1
        counts[cand] = counts.get(cand, 0) + w
    if not counts:
        return ""
    return max(counts.items(), key=lambda kv: (kv[1], len(kv[0])))[0]


def _extract_company_from_body(text: str, footer_org: str, og_site_name: str, host_stem: str, base_domain: str) -> str:
    # 1) 그룹 통합 채용관이면 본문에서 실제 계열사 먼저 탐색
    if base_domain in GROUP_PORTAL_HOSTS:
        aff = _extract_group_affiliate(base_domain, text[:4000] + "\n" + footer_org)
        if aff:
            return clean_company_name(aff)

    # 2) 명시적 라벨 (기업명 / 회사명 / 법인명 / 소속회사 / 계열사 / 상호)
    for m in re.finditer(r"(?:기업명|회사명|법인명|소속\s*회사|계열사|모집\s*회사|근무\s*회사|상호명?)\s*[:：]\s*([^\n|]{2,36})", text[:5000]):
        cand = clean_company_name(m.group(1))
        if not is_invalid_company(cand, host_stem):
            return cand

    # 3) 원티드·점핏류 상단 패턴: "<회사명> · 서울..." 또는 "<회사명> | 서울..."
    for line in text.splitlines()[:25]:
        ln = line.strip()
        m_loc = re.match(r"^([^\n·|]{2,26})\s*[·|]\s*(?:서울|경기|인천|부산|대구|대전|광주|울산|세종|판교|강남|분당|수원|화성|평택|제주|대한민국|한국|Korea)", ln)
        if m_loc:
            cand = clean_company_name(m_loc.group(1))
            if not is_invalid_company(cand, host_stem):
                return cand

    # 4) 상단 브래킷 "[회사명] 공고제목" (공고 본문 앞 25줄)
    for line in text.splitlines()[:25]:
        ln = line.strip()
        m_br = re.match(r"^\[([^\]]{2,24})\]\s*(.{3,80})$", ln)
        if m_br:
            c1 = clean_company_name(m_br.group(1))
            if not is_invalid_company(c1, host_stem) and score_role(m_br.group(2)) >= 2:
                return c1

    # 5) 푸터·본문 법인명 ((주)XXX / ㈜XXX / 주식회사 XXX / Copyright © XXX)
    for src in (footer_org, text[-1200:], text[:2000]):
        if not src:
            continue
        for pat in (
            r"(?:\(주\)|㈜|주식회사)\s*([가-힣A-Za-z0-9&.\-]{2,24})",
            r"([가-힣A-Za-z0-9&.\-]{2,24})\s*(?:\(주\)|㈜|주식회사)",
            r"(?:Copyright|©)\s*(?:20\d{2}\s*[-~]?\s*(?:20\d{2}\s*)?)?([가-힣A-Za-z0-9&.\- ]{2,28}?)(?:\s*(?:Co\.?,?\s*Ltd\.?|Inc\.?|Corp\.?|All\s+rights|Reserved|\.|,|\n|$))",
        ):
            for m in re.finditer(pat, src, re.I):
                cand = clean_company_name(m.group(1))
                if not is_invalid_company(cand, host_stem):
                    return cand

    # 6) 본문 회사 소개 문장 예비 규칙 ("<회사명>은/는 ... 기업입니다" / "<회사명>에서 ... 찾고 있습니다")
    for pat in (
        r"(?:^|\n)\s*([가-힣A-Za-z0-9&.\-]{2,20})(?:은|는)\s+[^\n]{4,60}(?:기업|회사|스타트업|플랫폼|제조사|연구소|서비스|솔루션)(?:입니다|이에요|이다)",
        r"(?:^|\n)\s*([가-힣A-Za-z0-9&.\-]{2,20})에서\s+[^\n]{2,40}(?:찾고|모집하고|함께할)",
    ):
        m_intro = re.search(pat, text[:2000])
        if m_intro:
            cand = clean_company_name(m_intro.group(1))
            if not is_invalid_company(cand, host_stem):
                return cand

    # 7) og:site_name (포털명·일반어 제외)
    if og_site_name:
        cand = clean_company_name(og_site_name)
        if not is_invalid_company(cand, host_stem):
            return cand

    # 8) 알려진 단일 기업 공식 채용 도메인
    if base_domain in DIRECT_COMPANY_HOSTS:
        return DIRECT_COMPANY_HOSTS[base_domain]

    return ""


_PASTE_PORTALS = ("링커리어", "사람인", "잡코리아", "원티드", "점핏", "캐치", "자소설닷컴", "인크루트", "그리팅", "잡플래닛")
_PASTE_NOT_A_NAME = re.compile(r"[×/,]|신입|경력|인턴|보충역|채용|모집|전형|정규직|계약직|부문|직무")


def _extract_from_pasted(text: str, host_stem: str) -> tuple:
    """붙여 넣은 글에서 (회사, 직무). 라벨 · 제목 줄 · 하나뿐인 법인 표기처럼 근거가 뚜렷한 것만. 나머지는 빈칸."""
    def name(raw):
        cand = clean_company_name(raw)
        if (not cand or cand in _PASTE_PORTALS or _PASTE_NOT_A_NAME.search(cand)
                or is_invalid_company(cand, host_stem)):
            return ""
        return cand

    company = role = ""
    m = re.search(r"(?:기업명|회사명|법인명|모집\s*회사|근무\s*회사)[ \t]*[:：][ \t]*([^\n|]{2,36})", text)
    if m:
        company = name(m.group(1))
    m = re.search(r"(?:모집\s*부문|모집\s*분야|모집\s*직무|채용\s*분야|채용\s*직무|지원\s*분야|포지션)[ \t]*[:：][ \t]*([^\n|]{2,60})", text)
    if m:
        role = clean_role_title(m.group(1))
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()][:25]:
        m = re.match(r"^\[([^\]]{2,24})\]\s*(.{3,80})$", line)
        if m and name(m.group(1)) and POSTING_MARKER_RE.search(m.group(2)):
            company = company or name(m.group(1))
            role = role or clean_role_title(m.group(2))
            break
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:25]
    if not company:
        # 포스터에는 회사명 라벨 없이 같은 회사가 제목과 모집 머리에 반복된다.
        titles = [name(m[1]) for line in lines[:10] if (m := re.fullmatch(
            r"([가-힣A-Za-z0-9&.\-]{2,24})\s+(?:(?:신입|경력|상반기|하반기|공개)\s*){0,3}채용(?:\s*공고)?", line))]
        if len(titles) >= 2 and len(set(titles)) == 1:
            company = titles[0]
    for i, line in enumerate(lines):
        # 원티드 모양의 머리: 직무 줄 다음에 '<회사> · 지역'
        m = re.match(r"^([^·|]{2,26})\s*[·|]\s*(?:서울|경기|인천|부산|대구|대전|광주|울산|세종|판교|강남|분당|수원|화성|평택|제주)", line)
        if m and name(m.group(1)):
            company = company or name(m.group(1))
            above = clean_role_title(lines[i - 1]) if i else ""
            if above and score_role(above) >= 2 and not is_invalid_role(above, company):
                role = role or above
            break
    if not company:
        found = [name(re.sub(r"(?:에서(?:는|의)?|은|는)$", "", a or b)) for a, b in re.findall(
            r"(?:\(주\)|㈜|주식회사)[ \t]*([가-힣A-Za-z0-9&.\-]{2,24})|([가-힣A-Za-z0-9&.\-]{2,24})[ \t]*(?:\(주\)|㈜|주식회사)", text)]
        names = {n for n in found if n}
        if len(names) == 1:
            company = names.pop()
    return company, role


def _extract_company_from_ats_path(url: str) -> str:
    """Lever·Greenhouse·Ashby·Workable 같은 ATS 경로의 첫 구간에서 회사 슬러그를 예비 추출한다."""
    p = urllib.parse.urlsplit(url or "")
    host = (p.hostname or "").lower()
    segs = [s for s in p.path.split("/") if s]
    if not segs:
        return ""
    if host in ("jobs.lever.co", "boards.greenhouse.io", "job-boards.greenhouse.io", "jobs.ashbyhq.com", "apply.workable.com"):
        slug = urllib.parse.unquote(segs[0]).replace("-", " ").replace("_", " ").strip()
        if 2 <= len(slug) <= 36 and not is_portal_or_noise(slug):
            return slug
    return ""


def _extract_role_from_headings_and_body(text: str, headings: list, company: str) -> str:
    # 1) 본문 명시적 라벨 (모집부문 / 모집분야 / 모집직무 / 채용직무 / 포지션 / 공고명)
    lines = [ln.strip() for ln in (text or "").splitlines()]
    non_empty = [ln for ln in lines if ln]

    for idx, ln in enumerate(non_empty[:60]):
        m_kv = re.match(r"^(?:모집\s*부문|모집\s*분야|모집\s*직무|채용\s*직무|채용\s*부문|지원\s*분야|포지션|공고명|모집\s*공고명|직무명)\s*[:：]\s*(.{2,90})$", ln)
        if m_kv:
            cand = clean_role_title(m_kv.group(1))
            if not is_invalid_role(cand, company):
                return cand
        # 라벨 단독 줄 → 바로 다음 줄이 값
        if re.fullmatch(r"(?:모집\s*부문|모집\s*분야|모집\s*직무|채용\s*직무|포지션|공고명|지원\s*분야)", ln) and idx + 1 < len(non_empty):
            cand = clean_role_title(non_empty[idx + 1])
            if not is_invalid_role(cand, company) and not SECTION_ANCHOR_RE.match(cand) and not NAV_OR_META_LINE_RE.match(cand):
                return cand

    # 1-b) 원티드·점핏형 상단 구조: "<직무명>\n<회사명> · 서울..."
    for idx in range(1, min(len(non_empty), 25)):
        ln = non_empty[idx]
        if re.match(r"^[^\n·|]{2,26}\s*[·|]\s*(?:서울|경기|인천|부산|대구|대전|광주|울산|세종|판교|강남|분당|수원|화성|평택|제주|대한민국|한국|Korea)", ln):
            prev = clean_role_title(non_empty[idx - 1])
            if not is_invalid_role(prev, company) and not NAV_OR_META_LINE_RE.match(prev) and score_role(prev) >= 2:
                return prev

    # 2) DOM headings (h1, h2, h3) 중 직무 신호가 가장 뚜렷하고 노이즈가 아닌 항목
    best_h = ("", -99)
    for i, h in enumerate(headings or []):
        cand = clean_role_title(h)
        # "[회사명] 직무명" 형태면 앞 회사명 브래킷 정리
        m_br = re.match(r"^\[([^\]]{1,30})\]\s*(.+)$", cand)
        if m_br and company and _norm_plain(clean_company_name(m_br.group(1))) == _norm_plain(company):
            cand = clean_role_title(m_br.group(2))
        if is_invalid_role(cand, company) or NAV_OR_META_LINE_RE.match(cand) or SECTION_ANCHOR_RE.match(cand):
            continue
        sc = score_role(cand) + (2 if i == 0 else 0)
        if len(cand) > 75:
            sc -= 3
        if sc > best_h[1]:
            best_h = (cand, sc)
    if best_h[0] and best_h[1] >= 2:
        return best_h[0]

    # 3) 게시판 구조 추출 (예: hnix.co.kr — '채용공고' 아래 & '담당업무/주요업무/지원자격' 바로 위 제목 줄)
    anchor_idx = -1
    for i, ln in enumerate(non_empty[:80]):
        if SECTION_ANCHOR_RE.match(ln):
            anchor_idx = i
            break

    candidates = []
    if anchor_idx > 0:
        # 앵커 위 최대 12줄을 역순 탐색
        for j in range(anchor_idx - 1, max(-1, anchor_idx - 13), -1):
            ln = non_empty[j]
            if NAV_OR_META_LINE_RE.match(ln) or SECTION_ANCHOR_RE.match(ln):
                continue
            if ln.startswith(("-", "•", "·", "*", "※", "○", "ㅇ")):
                continue
            cand = clean_role_title(ln)
            m_br = re.match(r"^\[([^\]]{1,30})\]\s*(.+)$", cand)
            if m_br and company and _norm_plain(clean_company_name(m_br.group(1))) in _norm_plain(company):
                cand = clean_role_title(m_br.group(2))
            if is_invalid_role(cand, company) or len(cand) < 3 or len(cand) > 85:
                continue
            # 서술형 소개 문장("...기업입니다.", "...하고 있습니다.")은 직무명이 아님
            if re.search(r"(?:입니다|합니다|있습니다|됩니다|이에요|예요|해요)[.!?]?\s*$", cand):
                continue
            # 회사명과 유사한 헤더 줄 제외
            if company and (_norm_plain(cand) in _norm_plain(company) or _norm_plain(company) in _norm_plain(cand)) and score_role(cand) <= 0:
                continue
            dist_bonus = max(0, 6 - (anchor_idx - j))
            sc = score_role(cand) + dist_bonus
            candidates.append((sc, cand))

    # '채용공고' / '모집공고' 브레드크럼 바로 다음 줄 후보도 추가
    for i, ln in enumerate(non_empty[:35]):
        if re.fullmatch(r"(?:채용\s*공고|모집\s*공고|진행\s*중인\s*공고|채용\s*상세)", ln):
            for k in range(i + 1, min(len(non_empty), i + 5)):
                nxt = non_empty[k]
                if NAV_OR_META_LINE_RE.match(nxt) or SECTION_ANCHOR_RE.match(nxt):
                    continue
                cand = clean_role_title(nxt)
                if not is_invalid_role(cand, company) and 3 <= len(cand) <= 85:
                    candidates.append((score_role(cand) + 5, cand))
                    break

    if candidates:
        candidates.sort(key=lambda x: -x[0])
        if candidates[0][0] >= 2:
            return candidates[0][1]

    # 4) headings 폴백 (직무 키워드 없더라도 깨끗한 h1이 있으면 사용)
    if best_h[0] and best_h[1] >= 0:
        return best_h[0]

    return ""


def _parse_title_by_platform(url: str, title_raw: str, host_stem: str, base_domain: str, og_site_name: str) -> tuple:
    """플랫폼 규칙 + 의미 점수 기반으로 <title> 에서 (company, posting) 추출."""
    t = (title_raw or "").strip()
    if not t:
        return "", ""

    # 1) 링크드인: "Company hiring Role in Location | LinkedIn"
    if "linkedin.com" in base_domain:
        m = re.match(r"^(?P<co>.+?)\s+hiring\s+(?P<role>.+?)(?:\s+in\s+.+?)?\s*[|｜-]\s*LinkedIn\s*$", t, re.I)
        if m:
            return clean_company_name(m.group("co")), clean_role_title(m.group("role"))

    # 2) Greenhouse: "Job Application for Role at Company"
    if "greenhouse.io" in base_domain:
        m = re.match(r"^Job\s+Application\s+for\s+(?P<role>.+?)\s+at\s+(?P<co>.+?)\s*$", t, re.I)
        if m:
            return clean_company_name(m.group("co")), clean_role_title(m.group("role"))

    # 3) 사람인: "[회사] 공고 (D-10) - 사람인" 또는 "회사 - 공고 - 사람인"
    if "saramin.co.kr" in base_domain and not url.lower().startswith("https://jumpit."):
        m = re.match(r"^\[(?P<co>[^\]]+)\]\s*(?P<role>.+?)\s*(?:\([^)]*(?:D-\d+|D-Day)?[^)]*\))?\s*[-|｜]\s*사람인\s*$", t, re.I)
        if m:
            return clean_company_name(m.group("co")), clean_role_title(m.group("role"))

    # 4) 잡코리아: "회사 채용 - 공고 | 잡코리아" / "[회사] 공고 | 잡코리아" / "공고 - 회사 | 잡코리아"
    if "jobkorea.co.kr" in base_domain:
        for pat, rev in (
            (r"^(?P<co>.+?)\s+채용\s*[-|｜]\s*(?P<role>.+?)\s*[|｜·-]\s*잡코리아\s*$", False),
            (r"^\[(?P<co>[^\]]+)\]\s*(?P<role>.+?)\s*[|｜·-]\s*잡코리아\s*$", False),
            (r"^(?P<role>.+?)\s*[-|｜]\s*(?P<co>[^-|｜]+?)\s*[|｜·-]\s*잡코리아\s*$", True),
        ):
            m = re.match(pat, t, re.I)
            if m:
                return clean_company_name(m.group("co")), clean_role_title(m.group("role"))

    # 5) 원티드: "[회사] 직무 채용 | 원티드" OR "직무 - 회사 | 원티드" (Role first!)
    if "wanted.co.kr" in base_domain:
        m = re.match(r"^\[(?P<co>[^\]]+)\]\s*(?P<role>.+?)(?:\s*채용)?\s*[|｜-]\s*원티드\s*$", t, re.I)
        if m and not is_invalid_company(m.group("co"), host_stem) and not POSTING_MARKER_RE.fullmatch(re.sub(r"[/,\s·]", "", m.group("co"))):
            # "[신입/경력] 데이터 분석가 - 당근 | 원티드" 처럼 대괄호가 채용구분이고 뒤에 '- 회사'가 붙은 경우 제외
            if not (re.search(r"신입|경력|인턴|정규직|계약직|수시|상시|공채|채용|긴급|추천", m.group("co")) and " - " in m.group("role")):
                return clean_company_name(m.group("co")), clean_role_title(m.group("role"))
        m = re.match(r"^(?P<a>.+?)\s*[-|｜]\s*(?P<b>[^-|｜]+?)\s*[|｜]\s*원티드\s*$", t, re.I)
        if m:
            a, b = m.group("a").strip(), m.group("b").strip()
            # 원티드 기본은 "직무 - 회사 | 원티드" 이지만 의미 점수로 역순도 검증
            if score_company(a) > score_company(b) and score_role(b) > score_role(a):
                return clean_company_name(a), clean_role_title(b)
            return clean_company_name(b), clean_role_title(a)

    # 6) 점핏 / 랠릿 / 프로그래머스: "직무 - 회사 | 점핏" 또는 "[회사] 직무 | 점핏"
    if any(d in url.lower() for d in ("jumpit.saramin.co.kr", "rallit.com", "programmers.co.kr")):
        m = re.match(r"^\[(?P<co>[^\]]+)\]\s*(?P<role>.+?)\s*[|｜-]\s*(?:점핏|랠릿|프로그래머스)\s*$", t, re.I)
        if m:
            return clean_company_name(m.group("co")), clean_role_title(m.group("role"))
        m = re.match(r"^(?P<role>.+?)\s*[-|｜]\s*(?P<co>[^-|｜]+?)\s*[|｜]\s*(?:점핏|랠릿|프로그래머스)\s*$", t, re.I)
        if m:
            return clean_company_name(m.group("co")), clean_role_title(m.group("role"))

    # 7) 브래킷 일반형: "[회사명] 공고명 - 포털"
    m_br = re.match(r"^\[([^\]]{1,36})\]\s*(.+?)(?:\s*[|｜]\s*[^|｜]{1,24}|\s+-\s+(?:사람인|잡코리아|원티드|점핏|인크루트|캐치|자소설닷컴|링크드인|그리팅|나인하이어))?$", t, re.I)
    if m_br:
        c_raw, r_raw = m_br.group(1).strip(), m_br.group(2).strip()
        # "[신입/경력]" 같은 채용구분 브래킷은 회사명이 아님!
        if not is_invalid_company(c_raw, host_stem):
            return clean_company_name(c_raw), clean_role_title(r_raw)

    # 8) 범용 구분자 분리 (| · — – < > » › 및 공백 하이픈 ' - ')
    parts = [p.strip() for p in re.split(r"\s*[|｜—–<>»›]\s*|\s+-\s+", t) if p.strip()]
    clean_parts = [p for p in parts if not is_portal_or_noise(p)]

    if not clean_parts:
        return "", ""

    if len(clean_parts) == 1:
        p0 = clean_parts[0]
        sc_c = score_company(p0, host_stem=host_stem, og_site_name=og_site_name)
        sc_r = score_role(p0)
        # 예: "HNIX 에이치엔아이엑스" (on hnix.co.kr) -> sc_c=9, sc_r=0 -> 반드시 회사명!
        if sc_c > sc_r and sc_c >= 1:
            return clean_company_name(p0), ""
        if sc_r > sc_c and sc_r >= 2:
            return "", clean_role_title(p0)
        # 애매하지만 도메인에 맞는 회사 홈페이지 형태(짧고 직무어 없음)면 회사명으로 보류
        if len(p0) <= 20 and sc_r <= 0 and not re.search(r"채용|모집|공고", p0):
            return clean_company_name(p0), ""
        return "", clean_role_title(p0)

    # 2개 이상 구간: ATS(그리팅·나인하이어·리크루터) 및 일반 사이트 모두 의미 점수 + 위치 휴리스틱으로 회사/직무 매칭
    best_co_idx = -1
    best_co_score = -99
    best_role_idx = -1
    best_role_score = -99

    is_ats_role_first = any(d in base_domain for d in ("greetinghr.com", "ninehire.site", "wanted.co.kr", "rallit.com", "ashbyhq.com"))
    for idx, p in enumerate(clean_parts):
        sc_c = score_company(p, host_stem=host_stem, og_site_name=og_site_name)
        sc_r = score_role(p)
        # 그리팅/나인하이어는 보통 "직무 | 회사명" 순서
        if is_ats_role_first:
            if idx == len(clean_parts) - 1:
                sc_c += 2
            elif idx == 0:
                sc_r += 2
        if sc_c - sc_r > best_co_score:
            best_co_score = sc_c - sc_r
            best_co_idx = idx
        if sc_r - sc_c > best_role_score:
            best_role_score = sc_r - sc_c
            best_role_idx = idx

    if best_co_idx == best_role_idx:
        # 둘 다 같은 구간을 가리켰으면 나머지 구간과 비교해 분리
        other_idx = 1 if best_co_idx == 0 else 0
        if score_role(clean_parts[best_co_idx]) > score_company(clean_parts[best_co_idx], host_stem, og_site_name):
            best_role_idx = best_co_idx
            best_co_idx = other_idx
        else:
            best_role_idx = other_idx

    co_cand = clean_company_name(clean_parts[best_co_idx]) if best_co_idx >= 0 else ""
    role_cand = clean_role_title(clean_parts[best_role_idx]) if best_role_idx >= 0 and best_role_idx != best_co_idx else ""
    return co_cand, role_cand


def validate_and_fix_pair(company: str, posting: str, host_stem: str = "", og_site_name: str = "") -> tuple:
    """추출된 (company, posting) 쌍에서 뒤바뀜·노이즈·중복을 최종 교정한다."""
    co = clean_company_name(company)
    role = clean_role_title(posting)

    # 1) 뒤바뀜 자동 감지 및 교정
    if co and role:
        co_as_role = score_role(co)
        co_as_co = score_company(co, host_stem=host_stem, og_site_name=og_site_name)
        role_as_co = score_company(role, host_stem=host_stem, og_site_name=og_site_name)
        role_as_role = score_role(role)
        if (co_as_role >= 4 and co_as_co <= 0) and (role_as_co >= 2 and role_as_role <= 0):
            co, role = clean_company_name(role), clean_role_title(co)

    # 2) 회사명 자리에 직무명이 잘못 들어간 경우 구출
    if co and is_invalid_company(co, host_stem):
        if not role and not is_portal_or_noise(co) and score_role(co) >= 2:
            role = clean_role_title(co)
        co = ""

    # 3) 직무명 자리에 회사명·노이즈가 들어간 경우 정리
    if role and is_invalid_role(role, co):
        # 만약 company가 비어있고 role 자리에 진짜 회사명이 들어가 있었다면 구출!
        if not co and not is_invalid_company(role, host_stem) and score_company(role, host_stem, og_site_name) >= 2 and score_role(role) <= 0:
            co = clean_company_name(role)
        role = ""

    return co, role


def extract_posting_metadata(url: str, fetched: dict) -> dict:
    """exp_fetch 결과(제목·본문·DOM 메타)에서 회사명·직무명·마감일·자소서 문항·신뢰도를 정밀 추출한다."""
    title_raw = (fetched.get("title") or "").strip()
    raw_text = (fetched.get("text") or "").strip()
    try:
        import exp_fetch as _ef
        text = _ef.clean_posting_text(raw_text) if raw_text else ""
    except Exception:
        text = raw_text
    meta = fetched.get("meta") if isinstance(fetched.get("meta"), dict) else {}
    og_site_name = (meta.get("og_site_name") or "").strip()
    og_title = (meta.get("og_title") or "").strip()
    headings = [str(h).strip() for h in (meta.get("headings") or []) if str(h).strip()]
    footer_org = (meta.get("footer_org") or "").strip()
    jp = meta.get("job_posting") if isinstance(meta.get("job_posting"), dict) else {}

    host, base_domain, primary_stem, sub_stem = _host_info(url)
    # ATS 서브도메인(예: lunit.greetinghr.com)은 sub_stem을 우선 호스트 스템으로 사용
    host_stem = sub_stem if primary_stem in ("greetinghr", "ninehire", "recruiter", "oopy", "notion") and sub_stem else primary_stem

    company = (fetched.get("company") or "").strip()
    posting = (fetched.get("posting") or "").strip()
    deadline = ""   # exp_fetch 가 '~ 날짜' 로 잡은 값은 쓰지 않고 8) 의 차례로 다시 읽는다
    source_used = "exp_fetch" if (company and posting) else ""

    # 0) 붙여 넣은 글(제목도 화면 정보도 없음)은 근거가 뚜렷한 것만 채우고 나머지는 비운다. 아래의 어림 규칙을 타지 않는다
    pasted = bool(fetched.get("pasted")) or not (url or title_raw or meta)
    if pasted and not (company or posting):
        company, posting = _extract_from_pasted(text, host_stem)
        source_used = "pasted" if (company or posting) else ""

    # 1) JSON-LD JobPosting 최우선 적용
    entity_name = False
    if jp:
        raw_jp_co = (jp.get("company") or "").strip()
        # Workday 는 법인 번호를 붙인 이름('1530 Korea')을 주기도 한다. 회사 이름이 아니므로 버리고 아래 길로 찾는다
        if host.endswith("myworkdayjobs.com") and re.match(r"\d{2,}[\s_\-]+\D", raw_jp_co):
            entity_name = True
            if company == raw_jp_co:
                company, source_used = "", ""
            raw_jp_co = ""
        jp_co = clean_company_name(raw_jp_co)
        jp_role = clean_role_title(jp.get("title") or "")
        if not company and jp_co and not is_invalid_company(raw_jp_co, host_stem):
            company = jp_co
            source_used = "json_ld"
        if not posting and jp_role and not is_invalid_role(jp_role, company):
            posting = jp_role
            source_used = source_used or "json_ld"
        if not deadline and jp.get("validThrough"):
            m_iso = re.match(r"^(20\d{2}-\d{2}-\d{2})", str(jp["validThrough"]).strip())
            if m_iso:
                deadline = m_iso.group(1)

    # 1-2) 화면이 담은 상태 자료(fetch.js 가 이 공고 번호의 객체만 담는다). 없으면 아래의 지금 길로 간다
    state = meta.get("state") if isinstance(meta.get("state"), dict) else {}
    state_co = clean_company_name(state.get("company") or "")
    state_role = clean_role_title(state.get("title") or "")
    if not company and state_co and not is_invalid_company(state_co, host_stem):
        company = state_co
        source_used = source_used or "state"
    if not posting and state_role and not is_invalid_role(state_role, company):
        posting = state_role
        source_used = source_used or "state"
    if not deadline and re.fullmatch(r"20\d{2}-\d{2}-\d{2}", str(state.get("deadline") or "")):
        deadline = state["deadline"]

    # 2) 단일 기업 자체/커스텀 ATS 채용관(Greeting/Ninehire/직접 도메인)에서 og:site_name 이 확실한 회사명인 경우
    #    (예: career.hyundai-autoever.com -> og:site_name="현대오토에버", title="[SDx] Service Engineer - 스마트팩토리...")
    #    제목 앞의 부서·트랙 브래킷([SDx], [AI], [IoT])을 회사명으로 오인하지 않도록 og:site_name을 먼저 확정한다.
    multi_company_portals = (
        "saramin.co.kr", "jobkorea.co.kr", "wanted.co.kr", "incruit.com", "catch.co.kr",
        "jasoseol.com", "rallit.com", "programmers.co.kr", "rocketpunch.com", "rememberapp.co.kr",
        "linkedin.com", "skcareers.com", "lg.com", "samsungcareers.com", "hanwhain.com",
        "lotte.co.kr", "cj.net", "posco.co.kr", "hd.com",
    )
    is_multi_portal = any(base_domain == d or base_domain.endswith("." + d) for d in multi_company_portals)
    if not company and not is_multi_portal and og_site_name:
        og_co = clean_company_name(og_site_name)
        og_confirmed = (
            (footer_org and _norm_plain(og_co) in _norm_plain(footer_org))
            or _matches_host_stem(og_co, host_stem)
            or base_domain in DIRECT_COMPANY_HOSTS
            or "made with greeting" in footer_org.lower()
            or "ninehire" in footer_org.lower()
        )
        if og_co and not is_invalid_company(og_site_name, host_stem) and og_confirmed:
            company = og_co
            source_used = source_used or "og_site_name"
            # 회사명이 이미 확정된 단일 기업 채용관에서는 <title> 자체가 직무명인 경우가 대부분
            if not posting and title_raw:
                cand_r = clean_role_title(title_raw)
                # 끝에 "| 회사명" 또는 "- 회사명"이 붙어 있으면 떼어낸다
                cand_r = re.sub(r"\s*[|｜\-—–]\s*" + re.escape(og_co) + r"(?:\s*채용)?\s*$", "", cand_r, flags=re.I).strip()
                if not is_invalid_role(cand_r, company) and score_role(cand_r) >= 2:
                    posting = cand_r

    # 3) <title> 및 og:title 플랫폼별 + 의미 점수 파싱
    if not company or not posting:
        for cand_title in (title_raw, og_title):
            if not cand_title:
                continue
            t_co, t_role = _parse_title_by_platform(url, cand_title, host_stem, base_domain, og_site_name)
            if not company and t_co and not is_invalid_company(t_co, host_stem):
                company = t_co
                source_used = source_used or "title"
            if not posting and t_role and not is_invalid_role(t_role, company):
                posting = t_role
                source_used = source_used or "title"
            if company and posting:
                break

    # 3) 중간 검증/교정 (회사명↔직무 뒤바뀜이나 단일 기업 <title> 오배치 즉시 교정)
    company, posting = validate_and_fix_pair(company, posting, host_stem=host_stem, og_site_name=og_site_name)

    # 4) 대기업 그룹 통합 채용관인데 company가 여전히 비었거나 일반 그룹명('SK', 'LG')뿐이면 계열사 정밀 탐색
    if not pasted and base_domain in GROUP_PORTAL_HOSTS and (not company or company in ("SK", "LG", "삼성", "한화", "롯데", "CJ", "포스코", "HD현대")):
        aff = _extract_group_affiliate(base_domain, title_raw + "\n" + " ".join(headings) + "\n" + text[:4000] + "\n" + footer_org)
        if aff:
            company = clean_company_name(aff)
            source_used = source_used or "group_affiliate"

    # 5) 본문·푸터·OG·도메인·ATS 경로에서 누락된 회사명 보강
    if not pasted and not company:
        body_co = _extract_company_from_body(text, footer_org, og_site_name, host_stem, base_domain)
        if body_co:
            company = body_co
            source_used = source_used or "body"
    if not company and entity_name:
        company = host.split(".")[0]   # 채용관 주소의 이름. 정식 이름과 다를 수 있어 신뢰도를 high 로 두지 않는다
        source_used = source_used or "workday_host"
    if not company and url:
        ats_co = _extract_company_from_ats_path(url)
        if ats_co and not is_invalid_company(ats_co, host_stem):
            company = ats_co
            source_used = source_used or "ats_path"

    # 6) DOM headings·본문 게시판 구조에서 누락된 직무명 보강
    if not pasted and not posting:
        body_role = _extract_role_from_headings_and_body(text, headings, company)
        if body_role:
            posting = body_role

    # 7) 최종 검증/교정 + 알려진 단일 기업 공식 채용 도메인의 영문 표기를 DART용 국문 공식명으로 정규화 (예: NAVER -> 네이버)
    company, posting = validate_and_fix_pair(company, posting, host_stem=host_stem, og_site_name=og_site_name)
    if base_domain in DIRECT_COMPANY_HOSTS and company and re.fullmatch(r"[A-Za-z0-9 &.\-]+", company):
        if _matches_host_stem(company, primary_stem) or primary_stem.startswith(re.sub(r"[^a-z]", "", company.lower())):
            company = DIRECT_COMPANY_HOSTS[base_domain]

    # 7-2) 그룹 채용관은 사이트 이름이 그룹 이름이다. 제목 앞 [ ] 가 그 이름으로 시작하는 계열사면 그쪽이 회사다
    m_aff = re.match(r"\s*\[([^\]\s]+)\]", title_raw)
    if m_aff and company and og_site_name:
        aff = clean_company_name(m_aff.group(1))
        if (_norm_plain(company) == _norm_plain(clean_company_name(og_site_name))
                and len(aff) > len(company) and _norm_plain(aff).startswith(_norm_plain(company))
                and not is_invalid_company(aff, host_stem) and not ROLE_KEYWORD_RE.search(aff)
                and not POSTING_MARKER_RE.search(aff)):
            company = aff

    # 8) 마감일: JSON-LD validThrough 가 없으면 메타 설명 → 본문의 마감 자리
    if not deadline:
        deadline = find_posting_deadline(text, title_raw, meta.get("description") or "")
    if re.fullmatch(r"20\d{2}-\d{2}-\d{2}", deadline):
        deadline = _with_time(deadline, text)

    # 9) 본문에 자기소개서 문항이 포함된 경우 자동 추출
    found_qs = posting_questions(text)

    # 10) 신뢰도 산정
    if (company and posting and not is_invalid_company(company, host_stem) and not is_invalid_role(posting, company)
            and not (entity_name and source_used)):
        confidence = "high"
    elif company or posting:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "url": url,
        "site": fetched.get("site") or host or "",
        "title_raw": title_raw,
        "company": company,
        "posting": posting,
        "deadline": deadline,
        "text": text,
        "chars": len(text),
        "meta": meta,
        "confidence": confidence,
        "source_used": source_used,
        "questions_detected": found_qs,
        "warn": fetched.get("warn") or [],
    }


def posting_questions(text: str) -> list:
    found_qs = []
    m_qsec = re.search(r"(?:자기소개서\s*문항|자소서\s*항목|지원서\s*질문)(.{20,6000})", text, re.S)
    if m_qsec:
        for line in m_qsec.group(1).splitlines():
            ln = line.strip()
            if re.match(r"^(?:\d+[.)]|Q\d+|[①-⑳])\s*.{8,}", ln):
                found_qs.append(ln)
            elif found_qs and re.match(r"^\(.*(?:자|byte|바이트).*\)$", ln, re.I):
                # 제한을 다음 줄에 적은 공고가 있다
                found_qs[-1] += " " + ln
            # 몇 개를 못 넣었는지는 문항을 만드는 곳(questions.py)이 알린다. 여기서는 터무니없는 길이만 막는다
            if len(found_qs) >= 40:
                break

    return found_qs
