"""공개 이력서·포트폴리오 원문에서 섹션·경력 수준·구조 골격 설계도를 추출한다.

원문 문장이나 고유명사는 설계도(blueprint)에 포함하지 않고,
섹션 순서·불릿 밀도·성과 배치 방식·전개 슬롯 등 재사용 가능한 구조 지표만 산출한다.
"""

from __future__ import annotations

import datetime
import re
from typing import Any
from urllib.parse import unquote

try:
    from . import doc_reference_schema as schema
except ImportError:
    import doc_reference_schema as schema
try:
    import lexicon
except ImportError:
    from tools import lexicon


_BULLET_RE = re.compile(
    r"^\s*(?:[-*•·▪▸▹◦●○–—✓✔➤➢▶]|(?:\d{1,2}|[a-zA-Z])[.)])\s+(.+)$"
)
_MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*#*\s*$")
_BRACKET_HEADING_RE = re.compile(r"^\s*(?:\[|【)\s*([^\]】]{2,48})\s*(?:\]|】)\s*$")
_SLIDE_HEADING_RE = re.compile(
    r"^\s*(?:slide|page|part|step|chapter|section|슬라이드|장|페이지|파트|단계|섹션)\s*"
    r"(\d{1,2})\s*(?:[:.\-–—|]\s*(.+))?$",
    re.IGNORECASE,
)
_NUM_HEADING_RE = re.compile(r"^\s*(?:0?\d|[12]\d)\s*[.)]\s+(.{2,65})$")
_ALLCAPS_HEADING_RE = re.compile(r"^[A-Z][A-Z0-9 /&\-·]{2,42}$")

_RESUME_SECTION_PATTERNS: tuple[tuple[str, str, re.Pattern], ...] = (
    (
        "summary",
        "핵심 요약",
        re.compile(
            r"소개|요약|프로필|자기소개|한\s*줄|about\s*me|summary|profile|overview|objective|intro",
            re.I,
        ),
    ),
    (
        "experience",
        "경력 사항",
        re.compile(
            r"경력|업무\s*경험|직무\s*경험|근무|재직|이력|career|work\s*experience|experience|employment|professional\s*history",
            re.I,
        ),
    ),
    (
        "projects",
        "주요 프로젝트",
        re.compile(
            r"프로젝트|사례|케이스|구현|개발\s*경험|포트폴리오|연구\s*과제|project|case\s*stud|selected\s*work|research",
            re.I,
        ),
    ),
    (
        "skills",
        "기술 스택",
        re.compile(
            r"기술|스택|역량|도구|언어|핵심\s*역량|보유\s*기술|skill|tech\s*stack|competenc|tool|proficienc",
            re.I,
        ),
    ),
    (
        "education",
        "학력",
        re.compile(r"학력|교육|전공|학위|부트캠프|education|academic|degree|coursework|training", re.I),
    ),
    (
        "awards",
        "수상·자격",
        re.compile(
            r"수상|자격|어학|특허|논문|인증|award|honor|certif|license|patent|publication",
            re.I,
        ),
    ),
    (
        "activities",
        "대외활동·기여",
        re.compile(
            r"활동|동아리|오픈소스|커뮤니티|발표|봉사|기타|activit|leadership|volunteer|open\s*source|talk|community",
            re.I,
        ),
    ),
    (
        "guide",
        "작성 원칙",
        re.compile(r"원칙|팁|가이드|체크리스트|구조|작성법|요령|tip|guide|checklist|format|structure|bullet", re.I),
    ),
)

_PORTFOLIO_SLOT_PATTERNS: tuple[tuple[str, str, re.Pattern], ...] = (
    (
        "cover",
        "표지·개요",
        re.compile(r"표지|개요|소개|목차|cover|overview|intro|index|contents|summary", re.I),
    ),
    (
        "profile",
        "프로필·역할",
        re.compile(r"프로필|자기소개|역량|기술|역할|about|profile|role|team|skill|who\s*i\s*am", re.I),
    ),
    (
        "problem",
        "문제 정의",
        re.compile(
            r"문제|배경|과제|목표|가설|pain\s*point|problem|background|challenge|context|goal|hypothesis|why",
            re.I,
        ),
    ),
    (
        "research",
        "리서치·분석",
        re.compile(
            r"리서치|조사|분석|인사이트|인터뷰|데이터\s*탐색|사용자|research|discovery|insight|analysis|interview|user\s*study|eda",
            re.I,
        ),
    ),
    (
        "architecture",
        "아키텍처·설계",
        re.compile(
            r"아키텍처|구조|설계|시스템|파이프라인|알고리즘|모델|회로|하드웨어|인프라|architecture|system|design\s*system|pipeline|infra|diagram|schema|cad|spec",
            re.I,
        ),
    ),
    (
        "decision",
        "의사결정·트레이드오프",
        re.compile(
            r"의사결정|선택|대안|비교|트레이드오프|전략|접근|가설\s*수립|decision|trade-?off|approach|strategy|ideation|wireframe|iteration",
            re.I,
        ),
    ),
    (
        "implementation",
        "구현·작업물",
        re.compile(
            r"구현|해결|개발|작업물|시안|프로토타입|화면|제작|솔루션|solution|implementation|prototype|deliverable|ui|visual|demo|showcase|build",
            re.I,
        ),
    ),
    (
        "metrics",
        "성과·검증 지표",
        re.compile(
            r"성과|결과|지표|검증|실험|효과|임팩트|전후|개선|a/b|result|impact|metric|outcome|evaluation|experiment|validation|kpi",
            re.I,
        ),
    ),
    (
        "retrospective",
        "회고·한계",
        re.compile(
            r"회고|배운\s*점|아쉬운\s*점|한계|개선\s*방향|마무리|결론|retrospective|reflection|takeaway|lesson|next\s*step|limitation|conclusion",
            re.I,
        ),
    ),
)

_RESUME_KIND_LABELS = {code: label for code, label, _ in _RESUME_SECTION_PATTERNS}
_RESUME_KIND_LABELS["other"] = "세부 항목"

_PORTFOLIO_SLOT_LABELS = {code: label for code, label, _ in _PORTFOLIO_SLOT_PATTERNS}
_PORTFOLIO_SLOT_LABELS["other"] = "프로젝트 상세"

_CANONICAL_HEADINGS = {
    "resume": {
        "summary": "한 줄 소개", "experience": "경력 사항", "projects": "핵심 프로젝트",
        "skills": "기술 스택", "education": "학력 · 교육", "awards": "자격 · 수상 · 활동",
    },
    "portfolio": {
        "cover": "개요 · 프로필", "overview": "프로젝트 개요 · 역할", "problem": "문제 정의 · 배경",
        "decision": "의사결정 · 해결 과정", "implementation": "아키텍처 · 구현 · 작업물",
        "metrics": "성과 · 검증 지표", "retrospective": "회고 · 배운 점",
    },
}
_ADVICE_TITLE = re.compile(
    r"취업\s*회고|취준기|이직(?:한)?\s*후기|생존기|쓰는\s*(?:법|방법)|작성(?:법|\s*(?:팁|가이드|원칙|후기))|"
    r"만드는\s*법|만들기|비법\s*대공개|자료\s*모음|포스트\s*모음|고쳐보기|해부|"
    r"how[\s_-]+to[\s_-]+(?:write|make|create|build)|guide[\s_-]+to[\s_-]+creating|tips[\s_-]+for|"
    r"steps[\s_-]+to[\s_-]+creating|inspiring[\s_-]+.*examples|what[\s_-]+hiring[\s_-]+managers[\s_-]+look[\s_-]+for|"
    r"\b(?:resume|portfolio|cv)[\s_-]+(?:guide|tips|examples|template)s?\b|포트폴리오란\s*무엇|"
    r"(?:샘플|가상|가짜)\s*(?:이력서|포트폴리오)", re.I,
)
_NON_DOCUMENT_TITLE = re.compile(
    r"\bVOD\b|클래스|강의|캠프|세미나|모집|스터디|채용\s*정보|신규\s*채용|채용\s*공고|스크랩|"
    r"취업\s*현실|취업\s*시장|총정리|로드맵|책\s*리뷰|서평|템플릿|마켓플레이스|"
    r"\bMCP\b|LaTeX|Awesome[-_ ]|자소설닷컴|PPT\s*양식|다운로드|"
    r"job[-_ ](?:posting|listing)|recruit[-_ ](?:scheduler|calendar)|marketplace|/jobs(?:[/#?]|$)|"
    r"/careers?/(?:openings|jobs)|notion\.(?:so|com)/templates(?:/|$)", re.I,
)
_CHROME = re.compile(
    r"repository navigation|type\s*/\s*to search|your privacy choices|we value your privacy|이 광고 그만 보기|"
    r"skip to (?:main )?nav(?:igation)?\b|새해\s*맞이\s*mega\s*sale", re.I,
)
_JUNK_HEADING = re.compile(
    r"^(?:license|licence|copyright|changelog|contributing|contribution guidelines|pr\s*규칙|about\s*(?:this|the)\s*repo(?:sitory)?|"
    r"installation|install|usage|getting started|download|quickstart|readme|index|(?:table of )?contents|"
    r"related(?:\s+(?:posts|articles|links))?|comments?|share|social|cookie\s*(?:policy|settings)?|"
    r"privacy\s*(?:policy|settings)?|footer|sidebar|navigation|menu|terms(?: of (?:use|service))?|references?|"
    r"댓글|목차|관련\s*글|추천\s*글|방문자\s*(?:통계|수)|캠프|메뉴|공유|소셜|위로|이용약관|개인정보\s*처리방침|"
    r"연락처|연락\s*방법|contact|참고\s*(?:자료|링크)|구독|라이선스|설치(?:\s*(?:방법|하기))?|사용법)(?:$|[\s:·|(\[])", re.I,
)
_BARE_JUNK_HEADING = re.compile(r"^(?:목차|캠프|메뉴|댓글(?:\s*\d+\s*개?)?|관련\s*글|방문자\s*(?:통계|수)|LICENSE|PR 규칙|About this repo|Table of Contents)\s*[:：]?$", re.I)
_BOILERPLATE = re.compile(
    r"^(?:skip to (?:main )?content|toggle navigation|search|menu|home|code\s*[·|]\s*issues|"
    r"로그인|회원가입|새 글|글쓰기|검색|홈|링크 복사|공유 URL|상단으로|이 광고 신고|"
    r"로그인|회원가입|공유하기|구독하기|팔로우(?:하기)?|목록보기|댓글\s*(?:\d+\s*개?|쓰기|남기기)?|"
    r"좋아요\s*\d*|스크랩|복사하기|닫기|이전\s*글|다음\s*글|본문 바로가기|맨 위로|"
    r"캠프\s*[·|]\s*강의|작성일|게시일|수정일|등록일|태그|해시태그|광고|이용약관|개인정보\s*처리방침|"
    r"cookie(?:s| settings| policy)?|accept (?:all )?cookies|reject (?:all )?cookies|privacy policy|terms of service|"
    r"copyright\b.*|©.*|all rights reserved\b.*|follow(?: me)?|follow us|subscribe|powered by\b.*|"
    r"posted on\b.*|last updated\b.*|written by\b.*|방문자\s*(?:수|통계).*|오늘\s*\d+\s*(?:명|회)?|"
    r"(?:이름|성명|작성자|연락처|주소|이메일|깃허브|github|linkedin|velog|name|author|address|email|phone)\s*[:：].*)"
    r"(?:[\s.]*$|\s*[:：|·/])", re.I,
)
_ADVICE_BODY = re.compile(
    r"(?:이력서|포트폴리오)란\s*무엇|(?:이력서|포트폴리오)(?:를|는|에는|에)\s*[^\n]{0,70}"
    r"(?:써야|적어야|쓰는\s*법|작성하세요|만들어야|포함해야|넣어야|추천|좋습니다|예시)|"
    r"(?:작성|기재|강조|포함|정리|배치|입력|사용|추가)(?:해\s*(?:주세요|보세요)|하세요|해야\s*합니다)|"
    r"이번\s*글에서는|이번\s*포스팅|오늘은.{0,50}(?:알아보|소개하)|"
    r"\b(?:your (?:resume|portfolio)|you should|how to (?:write|create)|this article|in this post)\b", re.I,
)
_SALES_BODY = re.compile(r"수강\s*신청|강의\s*구매|수강료|수강\s*혜택|수강\s*후기|장바구니|할인\s*쿠폰|enroll now|buy now|add to cart", re.I)
_JOB_BODY = re.compile(r"지원\s*자격|우대\s*사항|자격\s*요건|채용\s*절차|전형\s*절차|접수\s*기간|지원\s*마감|job requirements|apply now|equal opportunity employer", re.I)
_TOOL_BODY = re.compile(r"pip install|npm install|git clone|compile (?:your|the) (?:CV|resume)|latex template|pull requests? (?:are )?welcome|템플릿\s*(?:설치|다운로드)", re.I)
_DOCUMENT_ACTION = re.compile(
    r"담당|기여|적용|비교|측정|테스트|실험|배포|제작|작성|이전|제안|지원|협업|선택|통합|전환|"
    r"\b(?:managed|owned|tested|measured|compared|shipped|deployed|supported|collaborated|conducted|"
    r"coordinated|maintained|presented|delivered|ran|worked|authored|taught|mentored|resolved|fixed|saved|"
    r"mapped|reviewed|inspected|replaced|observed|identified|interviewed)\b", re.I,
)
_EMOJI = re.compile(r"[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d]")
_PRIVACY_TOKEN = re.compile(r"\[(?:지원자|(?:이메일|연락처|주소|개인정보|개인 링크|생년월일) 제외)\]")
_PERSONAL_MARKDOWN_LINK = re.compile(r"!?\[[^\]\n]+\]\(\[(?:개인 링크|이메일|연락처) 제외\][^\n)]*\)")
_MARKDOWN_LINK = re.compile(r"(!?)\[([^\]\n]*)\]\([^\n)]*\)")
_WEB_URL = re.compile(r"<?https?://[^\s<>\[\])]+>?", re.I)
_INLINE_JOB_ROLE = re.compile(
    r"(?:백엔드|프런트엔드|프론트엔드|풀스택|모바일|임베디드|소프트웨어|인프라|플랫폼|데이터|AI|ML|"
    r"머신러닝|서버|클라우드|펌웨어|로봇|프로덕트|서비스|제품|UX|UI|게임|공정|품질)\s*"
    r"(?:개발자|엔지니어|디자이너|기획자|분석가|연구원|매니저)"
    r"(?=(?:입니다|이며|으로|로)?(?![가-힣a-z]))|"
    r"\b(?:backend|front(?:-| )?end|full[ -]?stack|software|data|platform|devops|ML|product|UX) "
    r"(?:engineer|developer|analyst|scientist|designer|manager)\b", re.I,
)
_TITLE_KEYWORD = re.compile(
    r"결제|커머스|물류|추천 시스템|이상 탐지|검색 엔진|온보딩|데이터 파이프라인|디자인 시스템|로봇 제어|임베디드", re.I,
)
_TITLE_TECHNOLOGY = re.compile(r"(?<![a-z0-9])(?:Kubernetes|Kafka|Spring Boot|TypeScript|Python|React|Figma|Redis)(?![a-z0-9])", re.I)

_STANDALONE_HEADING_KEYWORDS = re.compile(
    r"^(?:"
    r"소개|요약|프로필|자기소개|경력|경력사항|업무\s*경험|프로젝트|주요\s*프로젝트|"
    r"기술\s*스택|보유\s*기술|핵심\s*역량|학력|교육|수상|자격증|대외활동|오픈소스|기타|"
    r"표지|목차|개요|배경|문제\s*정의|가설|리서치|사용자\s*조사|분석|아키텍처|시스템\s*설계|"
    r"의사결정|해결\s*과정|구현|작업물|결과|성과|검증|지표|회고|배운\s*점|결론|"
    r"Summary|Profile|About|Experience|Work\s+Experience|Projects?|Technical\s+Skills|Skills|"
    r"Education|Awards?|Certifications?|Activities|Publications?|"
    r"Overview|Problem|Challenge|Research|Architecture|Approach|Decision|Solution|"
    r"Implementation|Deliverables|Results?|Impact|Metrics|Retrospective|Takeaways|Conclusion"
    r")(?:\s*[:：\-–—].{0,35})?$",
    re.IGNORECASE,
)

# 경력 수준 판별 패턴
_ENTRY_STRONG = re.compile(
    r"(?:신입|취준|취업\s*준비|첫\s*이력서|대학생|졸업\s*예정|학부생|부트캠프|인턴(?:십)?|"
    r"0\s*[~\-]\s*1\s*년차|0\s*년차|1\s*년차|주니어\s*신입|"
    r"\b(?:new\s*grad|entry[\s\-]*level|undergraduate|recent\s*graduate|college\s*resume|student\s*resume|first\s*job|intern(?:ship)?)\b)",
    re.IGNORECASE,
)
_ENTRY_SOFT = re.compile(
    r"(?:주니어|졸업|전공\s*프로젝트|팀\s*프로젝트|캡스톤|동아리|대외활동|학점|공모전|"
    r"\b(?:junior|capstone|coursework|gpa|freshman|sophomore|student)\b)",
    re.IGNORECASE,
)
_EXP_STRONG = re.compile(
    r"(?:경력\s*기술서|경력직|경력\s*이력서|시니어|테크\s*리드|팀장|이직\s*이력서|이직\s*포트폴리오|"
    r"(?:[2-9]|1\d)\s*년\s*(?:차|이상)|"
    r"\b(?:senior|staff\s+engineer|principal|tech\s*lead|engineering\s*manager|experienced|mid[\s\-]*level|"
    r"(?:[2-9]|1\d)\+?\s*years?\s*(?:of\s*)?(?:experience|exp))\b)",
    re.IGNORECASE,
)
_EXP_SOFT = re.compile(
    r"(?:경력|이직|실무\s*경험|재직|리드|매니저|아키텍트|책임|수석|선임|"
    r"\b(?:lead|manager|architect|career\s*transition|work\s*history|full[\s\-]*time)\b)",
    re.IGNORECASE,
)
_DATE_RANGE_RE = re.compile(
    r"(20[0-2]\d|199\d)(?:[./\-]\s*(\d{1,2}))?\s*[~\-–—]\s*"
    r"(?:(20[0-2]\d|199\d)(?:[./\-]\s*(\d{1,2}))?|(현재|재직\s*중|진행\s*중|present|current|now))",
    re.IGNORECASE,
)

# 성과 표기·기술 표기·레이아웃 판별 패턴
_METRIC_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:%|배|ms|초|분|시간|만|억|천|건|명|개|원|달러|달러|\$|x\b|k\b|m\b|GB|MB|TB|RPS|TPS|QPS|DAU|MAU|CTR|CVR|ROI|KPI))",
    re.IGNORECASE,
)
_METRIC_START_RE = re.compile(
    r"^(?:약\s*)?(?:\d+(?:\.\d+)?\s*(?:%|배|만|억|천|건|명|개|ms|초|배)|"
    r"(?:매출|전환율|응답\s*속도|처리량|비용|오류율|지연\s*시간|정확도|성능|리텐션|트래픽|효율|latency|revenue|conversion|retention|throughput)\s*[^\n]{0,20}\d)",
    re.IGNORECASE,
)
_PROBLEM_RE = re.compile(
    r"(?:문제|병목|이슈|원인|장애|불편|한계|지연|오류|비효율|누락|과제|"
    r"\b(?:problem|bottleneck|issue|pain\s*point|root\s*cause|challenge|bug|defect)\b)",
    re.IGNORECASE,
)
_ACTION_VERB_RE = re.compile(
    r"(?:구축|설계|개선|최적화|자동화|도입|개발|리팩토링|분석|검증|줄임|단축|향상|달성|운영|주도|"
    r"\b(?:built|designed|improved|optimized|automated|led|reduced|increased|launched|implemented|developed|analyzed|created|migrated)\b)",
    re.IGNORECASE,
)
_SKILL_GROUP_RE = re.compile(
    r"(?:^|\n)\s*(?:[-*•·]\s*)?"
    r"(?:언어|프레임워크|라이브러리|백엔드|프론트엔드|데이터|인프라|클라우드|도구|협업|데이터베이스|설계\s*도구|하드웨어|"
    r"Languages?|Frameworks?|Libraries|Backend|Frontend|Database|Infra(?:structure)?|Cloud|DevOps|Tools?|Design|Data|ML/AI)\s*[:：]\s*[^\n]{4,}",
    re.IGNORECASE,
)
_TECH_ARCH_RE = re.compile(
    r"(?:아키텍처|시스템\s*설계|파이프라인|인프라|마이크로서비스|분산|데이터베이스|쿼리\s*최적화|트래픽|부하|캐시|"
    r"알고리즘|모델\s*구조|서빙|임베디드|펌웨어|회로|하드웨어|제어|로봇|공정|설비|CAD|PLC|API|"
    r"\b(?:architecture|system\s*design|pipeline|infrastructure|microservice|distributed|kubernetes|docker|kafka|redis|mlops|llm|backend|latency|throughput|hardware|firmware|robotics)\b)",
    re.IGNORECASE,
)
_METRICS_GROWTH_RE = re.compile(
    r"(?:a/b\s*테스트|실험\s*설계|퍼널|전환율|리텐션|코호트|지표\s*개선|그로스|kpi|ctr|cvr|dau|mau|roas|roi|"
    r"통계\s*검정|p-?value|가설\s*검증|매출\s*증대|이탈률|"
    r"\b(?:a/b\s*test|experiment|funnel|conversion|retention|cohort|growth|kpi|metrics|hypothesis\s*testing|uplift|analytics)\b)",
    re.IGNORECASE,
)
_VISUAL_DECK_RE = re.compile(
    r"(?:와이어프레임|프로토타입|시안|디자인\s*시스템|피그마|UI|UX|타이포그래피|컬러|인터랙션|시각화|모션|레이아웃|화면\s*설계|전후\s*비교|"
    r"\b(?:wireframe|prototype|mockup|figma|design\s*system|visual|typography|interaction|ui/ux|before\s*and\s*after|showcase|gallery|art\s*direction)\b)",
    re.IGNORECASE,
)
_PROBLEM_CASE_RE = re.compile(
    r"(?:문제\s*정의|사용자\s*인터뷰|페르소나|저니맵|의사결정|트레이드오프|근거|회고|배운\s*점|사례|케이스\s*스터디|"
    r"\b(?:case\s*study|problem\s*statement|user\s*research|interview|persona|journey\s*map|decision|trade-?off|retrospective|storytelling)\b)",
    re.IGNORECASE,
)
_ONE_PAGE_HINT = re.compile(
    r"(?:1\s*페이지|원\s*페이지|한\s*장(?:짜리)?|one[\s\-]*page|single[\s\-]*page|1[\s\-]*page)",
    re.IGNORECASE,
)
_SLIDE_COUNT_RE = re.compile(r"(?:총\s*)?(\d{1,2})\s*(?:장|페이지|슬라이드|slides?|pages?)", re.IGNORECASE)


def _clean_heading(raw: str) -> str:
    h = re.sub(r"\s+", " ", (raw or "").strip())
    h = h.strip("*_`~#|:：-–— ")
    return h[:120]


def _classify_resume_heading(heading: str, body: str = "") -> str:
    for code, _, pat in _RESUME_SECTION_PATTERNS:
        if pat.search(heading):
            return code
    if body:
        head_body = body[:300]
        for code, _, pat in _RESUME_SECTION_PATTERNS:
            if code != "guide" and pat.search(head_body):
                return code
    return "other"


def _classify_portfolio_slot(heading: str, body: str = "") -> str:
    for code, _, pat in _PORTFOLIO_SLOT_PATTERNS:
        if pat.search(heading):
            return code
    if body:
        head_body = body[:350]
        for code, _, pat in _PORTFOLIO_SLOT_PATTERNS:
            if pat.search(head_body):
                return code
    return "other"


def _is_heading_line(line: str, prev_blank: bool) -> tuple[bool, str, int | None]:
    """줄이 섹션/슬라이드 제목인지 판별한다. (is_heading, cleaned_title, explicit_slide_no)"""
    s = line.strip()
    if not s or len(s) > 90:
        return False, "", None

    m = _MD_HEADING_RE.match(s)
    if m:
        title = _clean_heading(m.group(1))
        if len(title) >= 2:
            return True, title, None

    m = _SLIDE_HEADING_RE.match(s)
    if m:
        no = int(m.group(1))
        rest = _clean_heading(m.group(2) or f"슬라이드 {no}")
        return True, rest, no

    m = _BRACKET_HEADING_RE.match(s)
    if m:
        title = _clean_heading(m.group(1))
        # PII 마스킹 토큰은 제목으로 취급하지 않는다
        if title and not title.endswith("제외") and len(title) >= 2:
            return True, title, None

    if prev_blank and len(s) <= 45 and _ALLCAPS_HEADING_RE.match(s) and any(c.isalpha() for c in s):
        return True, _clean_heading(s), None

    if prev_blank and len(s) <= 48 and not s.endswith((".", "다", "요", "니다", "?", "!")):
        if _STANDALONE_HEADING_KEYWORDS.match(s):
            return True, _clean_heading(s), None

    m = _NUM_HEADING_RE.match(s)
    if prev_blank and m:
        cand = _clean_heading(m.group(1))
        if 2 <= len(cand) <= 55 and not cand.endswith(("다.", "요.", "니다.")):
            # 번호가 매겨진 불릿 목록과 구분하기 위해 섹션/슬라이드 키워드이거나 짧고 끝마침이 없는 경우만
            if len(cand) <= 35 or _STANDALONE_HEADING_KEYWORDS.search(cand):
                return True, cand, None

    return False, "", None


def parse_sections(text: str, kind: str) -> list[dict[str, Any]]:
    """이력서·포트폴리오 텍스트를 구조화된 섹션 목록으로 분할한다."""
    if not isinstance(text, str) or not text.strip():
        return []
    kind = kind if kind in schema.DOC_KINDS else "resume"
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    raw_blocks: list[dict[str, Any]] = []
    cur_heading = ""
    cur_slide_no: int | None = None
    cur_lines: list[str] = []
    prev_blank = True

    def _flush() -> None:
        nonlocal cur_heading, cur_slide_no, cur_lines
        body_lines = [ln for ln in cur_lines if ln.strip()]
        if cur_heading or body_lines:
            raw_blocks.append({
                "heading": cur_heading,
                "slide_no": cur_slide_no,
                "lines": list(cur_lines),
            })
        cur_heading = ""
        cur_slide_no = None
        cur_lines = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if cur_lines:
                cur_lines.append("")
            prev_blank = True
            continue
        is_head, title, slide_no = _is_heading_line(line, prev_blank)
        if is_head:
            _flush()
            cur_heading = title
            cur_slide_no = slide_no
        else:
            cur_lines.append(line)
        prev_blank = False
    _flush()

    # 명시적 제목이 1개 이하로만 잡힌 긴 글은 문단 묶음으로 의미 단위 분할
    if len(raw_blocks) <= 1:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
        if len(paragraphs) >= 2:
            raw_blocks = []
            # 최대 10개 섹션으로 적절히 병합
            group_size = max(1, (len(paragraphs) + 7) // 8)
            for idx in range(0, len(paragraphs), group_size):
                chunk = "\n\n".join(paragraphs[idx : idx + group_size])
                first_line = paragraphs[idx].split("\n", 1)[0].strip()
                heading = (
                    _clean_heading(first_line)
                    if 2 <= len(first_line) <= 45 and not first_line.endswith(("다.", "요."))
                    else ""
                )
                raw_blocks.append({"heading": heading, "slide_no": None, "lines": chunk.split("\n")})

    sections: list[dict[str, Any]] = []
    for idx, blk in enumerate(raw_blocks, 1):
        blk_lines = blk["lines"]
        bullets: list[str] = []
        prose_lines: list[str] = []
        for ln in blk_lines:
            m = _BULLET_RE.match(ln)
            if m:
                b = " ".join(m.group(1).strip().split())
                if b:
                    bullets.append(b[:400])
            elif ln.strip():
                prose_lines.append(ln.strip())
        sec_text = "\n".join(prose_lines).strip()
        if not sec_text and bullets:
            sec_text = "\n".join("- " + b for b in bullets)
        if not sec_text and not blk["heading"]:
            continue

        heading = blk["heading"]
        if kind == "resume":
            sec_kind = _classify_resume_heading(heading, sec_text)
            slot = sec_kind
            if not heading:
                heading = _RESUME_KIND_LABELS.get(sec_kind, f"섹션 {idx}")
        else:
            slot = _classify_portfolio_slot(heading, sec_text)
            sec_kind = slot
            if not heading:
                heading = _PORTFOLIO_SLOT_LABELS.get(slot, f"슬라이드 {idx}")

        slide_no = blk["slide_no"] if isinstance(blk["slide_no"], int) and blk["slide_no"] > 0 else len(sections) + 1
        sections.append({
            "heading": heading[:120],
            "kind": sec_kind,
            "slot": slot,
            "slide_no": slide_no,
            "bullets": bullets[:40],
            "text": sec_text[:3000],
        })

    if not sections:
        trimmed = text.strip()[:3000]
        sec_kind = _classify_resume_heading("", trimmed) if kind == "resume" else _classify_portfolio_slot("", trimmed)
        sections.append({
            "heading": _RESUME_KIND_LABELS.get(sec_kind, "개요") if kind == "resume" else _PORTFOLIO_SLOT_LABELS.get(sec_kind, "개요"),
            "kind": sec_kind,
            "slot": sec_kind,
            "slide_no": 1,
            "bullets": [],
            "text": trimmed,
        })
    return sections[:24]


def _canonical_slot(kind: str, heading: str) -> str:
    labels = _CANONICAL_HEADINGS[kind]
    if _JUNK_HEADING.search(heading) or _ADVICE_TITLE.search(heading):
        return ""
    for key, label in labels.items():
        if heading == label:
            return key
    if re.search(r"\b(?:resume|curriculum vitae|cv|portfolio)\b|이력서|포트폴리오", heading, re.I):
        return ""
    if kind == "resume":
        slot = _classify_resume_heading(heading)
        if heading.lower() in {"about", "objective"}:
            slot = "summary"
        elif slot == "activities" or re.search(r"\blicenses\b", heading, re.I):
            slot = "awards"
    elif re.search(r"^(?:프로젝트(?:\s*(?:개요|소개|정보|요약|역할))?|역할|개인\s*역할|담당\s*(?:역할|업무)|"
                   r"projects?|project\s+(?:overview|scope)|case study|my role|role|team|scope)$", heading, re.I):
        slot = "overview"
    elif re.search(r"결과|검증|성과|지표|테스트|\b(?:results?|validation|metrics|impact|benchmark)\b", heading, re.I):
        slot = "metrics"
    elif re.search(r"해결\s*과정|\b(?:process|solution rationale)\b", heading, re.I):
        slot = "decision"
    else:
        slot = _classify_portfolio_slot(heading)
        slot = {"research": "problem", "profile": "cover", "architecture": "implementation"}.get(slot, slot)
    return slot if slot in labels else ""


def _line_without_chrome(line: str) -> str:
    line = _PERSONAL_MARKDOWN_LINK.sub("", line)
    line = _MARKDOWN_LINK.sub(lambda m: "" if m[1] else m[2], line)
    line = _WEB_URL.sub("", line)
    if _CHROME.search(line):
        return ""
    item = _BULLET_RE.match(line)
    line = _EMOJI.sub("", item[1] if item else line)
    line = re.sub(r"(?:[ \t]+#[\w-]+)+\s*$", "", line).strip()
    content = line.strip("*_` ")
    meaningful = _PRIVACY_TOKEN.sub("", content).strip("[]<>*:|∣·–—-/., ")
    if (not meaningful or not any(c.isalnum() for c in meaningful) or _BOILERPLATE.match(meaningful)
            or re.fullmatch(r"[#@][\w.-]+", meaningful) or re.match(r"^!?\[[^\]]+\]\[", meaningful)):
        return ""
    if re.match(r"^(?:by\s+|\[지원자\]\s*[·|]\s*(?:19|20)\d{2})", content, re.I):
        return ""
    return "- " + content if item else content


def standard_document_title(kind: str, body: str, role: str, role_group: str, career_level: str, layout_type: str) -> str:
    """직무·주제 어휘와 표준 분류값에서만 제목을 만든다."""
    if _INLINE_JOB_ROLE.fullmatch(role or "") and role.casefold() in body.casefold():
        subject = role
    elif found_role := _INLINE_JOB_ROLE.search(body):
        subject = found_role[0]
    else:
        groups = set(lexicon.default().role_groups())
        subject = role_group if role_group in groups - {"기타"} else "공통 직무"
    specialty = _TITLE_KEYWORD.search(body) or _TITLE_TECHNOLOGY.search(body)
    qualifier = f" ({specialty[0]})" if specialty and specialty[0].casefold() not in subject.casefold() else ""
    label = schema.layout_label(kind, layout_type)
    document = "이력서" if kind == "resume" else "포트폴리오"
    return f"[{schema.career_level_label(career_level)}] {subject}{qualifier} · {' '.join(filter(None, (label, document)))}"


def standardize_document(kind: str, raw_text: str, raw_title: str, role: str, role_group: str,
                         career_level: str, layout_type: str) -> tuple[str, list[dict], str]:
    """제목과 내용에서 문서의 표준 섹션만 남긴다. 호출자가 먼저 원문의 개인정보를 가린다."""
    if kind not in _CANONICAL_HEADINGS:
        return "", [], ""
    labels = _CANONICAL_HEADINGS[kind]
    sections: list[dict] = []
    prose: list[str] = []
    bullets: list[str] = []
    slot = ""
    depth = 0

    def flush() -> None:
        if slot and (prose or bullets):
            sections.append({"heading": labels[slot], "kind": slot, "slot": slot, "slide_no": len(sections) + 1,
                             "text": "\n".join(prose), "bullets": bullets.copy()})
        prose.clear()
        bullets.clear()

    # GitHub 원문은 Markdown이므로 서식용 메타데이터와 코드펜스도 먼저 가린다.
    text = re.sub(r"\A[ \t\n]*---[ \t]*\n(?=\w+[ \t]*:).*?\n---[ \t]*(?=\n|$)", "", raw_text or "", flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<h([1-6])(?:\s[^>]*)?>(.*?)</h\1\s*>",
                  lambda m: "\n" + "#" * int(m[1]) + " " + re.sub(r"<[^>]+>", "", m[2]) + "\n",
                  text, flags=re.I | re.S)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>\n]*(?:>|$)", lambda m: "" if re.match(r"</?[A-Za-z]+(?:[ /]|>)", m[0]) else m[0], text)
    text = re.sub(r"(?m)^([^\n#-][^\n]*)\n(?:={3,}|-{3,})[ \t]*$", r"## \1", text)
    fence = ""
    prev_blank = True
    for raw in text.splitlines():
        line = raw.strip()
        marker = re.match(r"(`{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif line.strip(fence[0]) == "" and len(line) >= len(fence):
                fence = ""
            continue
        if fence:
            continue
        if not line:
            prev_blank = True
            continue
        md = re.match(r"(#{1,6})\s+(.+)", line)
        is_head, heading, _ = _is_heading_line(line, prev_blank)
        if md:
            heading = _clean_heading(md[2])
        elif _BARE_JUNK_HEADING.fullmatch(line):
            heading = _clean_heading(line)
        elif not is_head and _STANDALONE_HEADING_KEYWORDS.fullmatch(line) and not re.search(r"[:：]\s*\S", line):
            heading = _clean_heading(line)
        elif raw_title and line == raw_title.strip():
            continue
        # 번호가 붙은 항목은 알려진 섹션 제목일 때만 섹션으로 연다.
        if heading and _BULLET_RE.match(line) and not _canonical_slot(kind, heading):
            heading = ""
        prev_blank = False
        if heading:
            heading = _EMOJI.sub("", heading).strip()
            new_slot = _canonical_slot(kind, heading)
            new_depth = len(md[1]) if md else 0
            if new_slot:
                flush()
                slot, depth = new_slot, new_depth
            elif slot and not _JUNK_HEADING.search(heading) and (
                _DATE_RANGE_RE.search(heading) or (depth and new_depth > depth and not _ADVICE_TITLE.search(heading))
            ):
                flush()
                if entry := _line_without_chrome(heading):
                    prose.append(entry)
            else:
                flush()
                slot = ""
            continue
        if slot and (clean := _line_without_chrome(line)):
            item = _BULLET_RE.match(clean)
            if item:
                bullets.append(item[1])
            else:
                if bullets and _DATE_RANGE_RE.search(clean):
                    flush()
                prose.append(clean)
    flush()
    body = "\n\n".join("\n".join(filter(None, (f"## {s['heading']}", s["text"], *('- ' + b for b in s["bullets"]))))
                       for s in sections)
    title = standard_document_title(kind, body, role, role_group, career_level, layout_type)
    return body, sections, title


def _substantive_lines(lines, min_chars: int = 8) -> set[str]:
    content = {_PRIVACY_TOKEN.sub("", re.sub(r"^[-*•]\s+", "", line)).strip() for line in lines}
    return {line for line in content if sum(char.isalnum() for char in line) >= min_chars and not _ADVICE_BODY.search(line)}


def is_real_document(kind: str, title: str, url: str, text: str, sections: list[dict]) -> tuple[bool, str]:
    """제목/주소/남은 원문과 표준 섹션에 실제 문서 내용이 있는지 확인한다."""
    if kind not in _CANONICAL_HEADINGS:
        return False, "invalid_kind"
    identity = re.sub(r"케이스\s*스터디", "", f"{title}\n{unquote(url)}")
    if _ADVICE_TITLE.search(identity):
        return False, "advice_or_essay"
    if _NON_DOCUMENT_TITLE.search(identity):
        return False, "non_document_title_or_url"
    if _CHROME.search(text):
        return False, "chrome_noise"
    if len(set(match.lower() for match in _SALES_BODY.findall(text))) >= 2:
        return False, "sales_page"
    if len(set(match.lower() for match in _JOB_BODY.findall(text))) >= 2:
        return False, "job_posting"
    tool_hits = set(match.lower() for match in _TOOL_BODY.findall(text))
    if len(tool_hits) >= 2 and (kind == "resume" or any(tok in tool_hits for tok in ("compile your cv", "compile the cv", "compile your resume", "compile the resume", "latex template", "템플릿 설치", "템플릿 다운로드"))):
        return False, "tool_readme"
    full_lines = [line.strip() for line in text.splitlines() if len(line.strip()) >= 12]
    advice_lines = sum(bool(_ADVICE_BODY.search(line)) for line in full_lines)
    if advice_lines >= 2 and advice_lines * 3 >= len(full_lines):
        return False, "advice_or_essay"

    slots: dict[str, set[str]] = {}
    bullet_lines: list[str] = []
    for section in sections:
        heading = section.get("heading") or ""
        slot = _canonical_slot(kind, heading) if heading else section.get("slot") or section.get("kind")
        if slot not in _CANONICAL_HEADINGS[kind]:
            continue
        bullets = section.get("bullets") or []
        lines = (section.get("text") or "").splitlines()
        content = _substantive_lines([*lines, *bullets], min_chars=3 if kind == "resume" and slot not in {"experience", "projects"} else 8)
        if content:
            slots.setdefault(slot, set()).update(content)
            bullet_lines.extend(bullets)
    if kind == "resume":
        work = slots.get("experience", set()) | slots.get("projects", set())
        if not work or not slots.keys() & {"skills", "education", "summary", "awards"}:
            return False, "too_few_canonical_slots"
        dated = {line for line in work if _DATE_RANGE_RE.search(line)}
        entries = {line for line in work if _DATE_RANGE_RE.search(line) or _ACTION_VERB_RE.search(line) or _DOCUMENT_ACTION.search(line)}
        if len(dated) >= 2 or len(_substantive_lines(bullet_lines) | entries) >= 4:
            return True, "ok"
        return False, "not_real_resume"
    if len(tool_hits) >= 2 and not (slots.keys() & {"problem", "metrics", "decision"}):
        return False, "tool_readme"
    concrete_slots = slots.keys() & {"problem", "decision", "implementation", "metrics"}
    if len(slots) < 2 or not concrete_slots:
        return False, "too_few_canonical_slots"
    core = set().union(*(slots[slot] for slot in concrete_slots))
    specific = sum(bool(_ACTION_VERB_RE.search(line) or _DOCUMENT_ACTION.search(line) or _METRIC_RE.search(line))
                   for line in core)
    if len(set().union(*slots.values())) >= 4 and specific >= 2:
        return True, "ok"
    return False, "not_real_portfolio"


def _estimate_work_tenure_months(sections: list[dict[str, Any]], text: str) -> tuple[int, int]:
    """경력 섹션(없으면 학력 제외 본문)에서 추정 재직 기간(개월)과 기간 개수를 반환한다."""
    now_year = datetime.date.today().year
    now_month = datetime.date.today().month

    exp_texts = [
        (s.get("heading", "") + "\n" + s.get("text", "") + "\n" + "\n".join(s.get("bullets") or []))
        for s in sections
        if s.get("kind") == "experience"
    ]
    non_edu_texts = [
        (s.get("heading", "") + "\n" + s.get("text", "") + "\n" + "\n".join(s.get("bullets") or []))
        for s in sections
        if s.get("kind") != "education"
    ]
    target_text = "\n".join(exp_texts) if exp_texts else ("\n".join(non_edu_texts) if non_edu_texts else text)

    total_months = 0
    span_count = 0
    for m in _DATE_RANGE_RE.finditer(target_text):
        # 인턴·학력 맥락 바로 옆의 기간은 정규 경력 산정에서 제외한다
        start_ctx = target_text[max(0, m.start() - 40) : min(len(target_text), m.end() + 40)]
        if re.search(r"대학교|대학원|학사|석사|고등학교|인턴|부트캠프|교육과정|university|college|bachelor|intern", start_ctx, re.I):
            continue
        y1 = int(m.group(1))
        m1 = int(m.group(2)) if m.group(2) and 1 <= int(m.group(2)) <= 12 else 1
        if m.group(5):
            y2, m2 = now_year, now_month
        else:
            y2 = int(m.group(3))
            m2 = int(m.group(4)) if m.group(4) and 1 <= int(m.group(4)) <= 12 else 12
        months = (y2 - y1) * 12 + (m2 - m1)
        if 1 <= months <= 240:
            total_months += months
            span_count += 1
    return total_months, span_count


def classify_career_level(
    title: str,
    text: str,
    sections: list[dict[str, Any]],
    hints: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """문서의 대상 경력 수준(entry/experienced/common)과 판별 근거를 반환한다."""
    title_s = (title or "").strip()
    body_s = (text or "")[:8000]
    hints = hints or {}

    entry_score = 0.0
    exp_score = 0.0
    ev_entry: list[str] = []
    ev_exp: list[str] = []

    # 1. 제목 신호 (가중치 높음)
    t_entry = _ENTRY_STRONG.findall(title_s)
    t_entry_soft = _ENTRY_SOFT.findall(title_s)
    t_exp = _EXP_STRONG.findall(title_s)
    t_exp_soft = _EXP_SOFT.findall(title_s)

    if t_entry:
        entry_score += 4.0
        ev_entry.append("제목에 신입·인턴 표현")
    elif t_entry_soft:
        entry_score += 2.0
        ev_entry.append("제목에 주니어·프로젝트 표현")

    if t_exp:
        exp_score += 4.0
        ev_exp.append("제목에 경력·시니어·연차 표현")
    elif t_exp_soft:
        exp_score += 2.0
        ev_exp.append("제목에 경력·이직·실무 표현")

    # 2. 본문 신호
    b_entry = len(_ENTRY_STRONG.findall(body_s))
    b_entry_soft = len(_ENTRY_SOFT.findall(body_s))
    b_exp = len(_EXP_STRONG.findall(body_s))
    b_exp_soft = len(_EXP_SOFT.findall(body_s))

    if b_entry:
        entry_score += min(4.0, 1.2 * b_entry)
        ev_entry.append(f"본문 신입·인턴 신호 {b_entry}회")
    if b_entry_soft:
        entry_score += min(2.0, 0.4 * b_entry_soft)
    if b_exp:
        exp_score += min(4.5, 1.3 * b_exp)
        ev_exp.append(f"본문 경력·시니어 신호 {b_exp}회")
    if b_exp_soft:
        exp_score += min(2.0, 0.4 * b_exp_soft)

    # 3. 섹션 구조 및 재직 기간 추정
    has_exp_sec = any(s.get("kind") == "experience" for s in sections)
    has_edu_or_proj = any(s.get("kind") in ("education", "projects", "activities") for s in sections)
    tenure_months, span_count = _estimate_work_tenure_months(sections, body_s)

    if has_exp_sec and tenure_months >= 24:
        exp_score += 3.5
        ev_exp.append(f"경력 섹션·추정 재직 기간 약 {tenure_months // 12}년+")
    elif tenure_months >= 30 and span_count >= 2:
        exp_score += 3.0
        ev_exp.append(f"복수 재직 기간 합계 약 {tenure_months // 12}년+")
    elif has_exp_sec and tenure_months >= 12:
        exp_score += 1.5
        ev_exp.append("경력 섹션 및 1년 이상 재직 기록")
    elif has_edu_or_proj and not has_exp_sec and tenure_months < 12:
        entry_score += 1.5
        ev_entry.append("프로젝트·학력 중심 구성")

    # 4. 출처 힌트 (본문에 뚜렷한 반대 신호가 없을 때 출처 검증 레벨을 반영)
    hint_level = str(hints.get("career_hint") or "").strip().lower()
    if hint_level == "entry":
        entry_score += 1.6 if exp_score < 1.5 else 1.2
        if not ev_entry:
            ev_entry.append("출처 검증 신입·주니어 기준")
    elif hint_level == "experienced":
        exp_score += 1.6 if entry_score < 1.5 else 1.2
        if not ev_exp:
            ev_exp.append("출처 검증 경력·현직 기준")
    elif hint_level == "common":
        if abs(entry_score - exp_score) < 2.0:
            return "common", "신입·경력 공통 가이드 구성"

    # 5. 최종 판별
    if entry_score >= 2.0 and exp_score >= 2.0 and abs(entry_score - exp_score) <= 1.2:
        return "common", "신입·경력 신호가 균형 있게 나타나 공통 참고 자료로 분류"
    if entry_score > exp_score and entry_score >= 1.5:
        ev = ", ".join(ev_entry[:2]) or "신입·주니어 지향 구성"
        return "entry", ev
    if exp_score > entry_score and exp_score >= 1.5:
        ev = ", ".join(ev_exp[:2]) or "경력·실무 성과 지향 구성"
        return "experienced", ev
    return "common", "특정 연차 편중이 적어 신입·경력 공통 자료로 분류"


def _bullet_stats(sections: list[dict[str, Any]], text: str) -> tuple[float, int]:
    """섹션당 평균 불릿 수와 불릿 평균 글자 수를 산출한다."""
    all_bullets: list[str] = []
    sec_with_bullets = 0
    for s in sections:
        bl = [b for b in (s.get("bullets") or []) if isinstance(b, str) and b.strip()]
        if bl:
            sec_with_bullets += 1
            all_bullets.extend(bl)
    if all_bullets:
        denom = max(1, sec_with_bullets)
        avg_per = round(max(1.0, min(12.0, len(all_bullets) / denom)), 1)
        avg_chars = int(round(sum(len(b) for b in all_bullets) / len(all_bullets)))
        return avg_per, max(18, min(180, avg_chars))
    # 불릿 마커가 없는 서술문은 문장 단위로 추정한다
    sents = [s.strip() for s in re.split(r"(?<=[.!?다요])\s+|\n+", text) if len(s.strip()) >= 12]
    if not sents:
        return 3.0, 55
    avg_per = round(max(1.5, min(8.0, len(sents) / max(1, len(sections)))), 1)
    avg_chars = int(round(sum(len(s) for s in sents[:60]) / min(len(sents), 60)))
    return avg_per, max(20, min(160, avg_chars))


def _detect_impact_style(text: str, sections: list[dict[str, Any]]) -> str:
    bullets = [b for s in sections for b in (s.get("bullets") or [])]
    sample_lines = bullets[:40] if len(bullets) >= 3 else [
        ln.strip() for ln in text.splitlines() if len(ln.strip()) >= 15
    ][:40]
    if not sample_lines:
        return "action_result"

    metric_first = sum(1 for ln in sample_lines if _METRIC_START_RE.search(ln))
    metric_any = sum(1 for ln in sample_lines if _METRIC_RE.search(ln))
    problem_hits = sum(1 for ln in sample_lines if _PROBLEM_RE.search(ln))
    action_hits = sum(1 for ln in sample_lines if _ACTION_VERB_RE.search(ln))
    n = len(sample_lines)

    if metric_first >= max(2, int(n * 0.18)) or (metric_any >= max(3, int(n * 0.40)) and metric_first >= 1):
        return "metric_first"
    if problem_hits >= max(2, int(n * 0.25)) and problem_hits >= metric_first:
        return "problem_action"
    if action_hits >= max(2, int(n * 0.20)) or metric_any >= max(2, int(n * 0.20)):
        return "action_result"
    return "narrative"


_BULLET_COLLABORATION = re.compile(
    r"협업|조율|조정|공유|인계|담당|리드|운영|지원|유지\s*보수|동료|팀원|"
    r"\b(?:collaborated|coordinated|partnered|operated|maintained|supported|mentored|team)\b", re.I,
)


def _bullet_syntax_flow(sections: list[dict[str, Any]], text: str) -> list[str]:
    experience = {"experience", "projects", "activities", "other"}
    eligible = [s for s in sections if s.get("kind") in experience]
    bullets = [line for s in (eligible or sections) for line in (s.get("bullets") or []) if line.strip()]
    if not bullets and not sections:
        bullets = [match[1] for line in text.splitlines() if (match := _BULLET_RE.match(line))]
    roles = []
    for line in bullets[:6]:
        if _METRIC_START_RE.search(line):
            roles.append("수치 성과 선행")
        elif _METRIC_RE.search(line):
            roles.append("행동 뒤 수치·성과")
        elif _BULLET_COLLABORATION.search(line):
            roles.append("협업·운영 맥락")
        elif _ACTION_VERB_RE.search(line):
            roles.append("구현·기술 행동")
        elif _PROBLEM_RE.search(line):
            roles.append("문제·제약 제시")
        else:
            roles.append("역할·대상 설명")
    return roles


def _detect_skill_format(text: str, sections: list[dict[str, Any]]) -> str:
    if len(_SKILL_GROUP_RE.findall(text)) >= 2:
        return "grouped"
    skill_secs = [s for s in sections if s.get("kind") == "skills"]
    if skill_secs:
        combined = "\n".join(s.get("text", "") for s in skill_secs)
        if combined.count(":") >= 2 or combined.count("：") >= 2:
            return "grouped"
        return "list"
    # 별도 기술 섹션 없이 경험·프로젝트 본문에 기술명이 병기된 경우
    if re.search(r"\b(?:Python|Java|TypeScript|React|SQL|PyTorch|AWS|Docker|Figma|Excel|C\+\+)\b", text, re.I):
        return "inline"
    return "list"


def _detect_density(char_count: int, avg_bullets: float, avg_chars: int) -> str:
    if char_count <= 1700 or (avg_bullets <= 3.2 and avg_chars <= 55):
        return "compact"
    if char_count >= 4800 or avg_chars >= 95 or avg_bullets >= 6.5:
        return "detailed"
    return "balanced"


def extract_resume_blueprint(
    text: str,
    sections: list[dict[str, Any]],
    career_level: str,
) -> tuple[str, dict[str, Any]]:
    """이력서 원문과 섹션에서 레이아웃 유형 및 구조 골격 설계도를 추출한다."""
    clean_text = (text or "").strip()
    char_count = len(clean_text)
    avg_bullets, avg_chars = _bullet_stats(sections, clean_text)
    impact_style = _detect_impact_style(clean_text, sections)
    bullet_flow = _bullet_syntax_flow(sections, clean_text)
    skill_format = _detect_skill_format(clean_text, sections)
    density = _detect_density(char_count, avg_bullets, avg_chars)

    # 분량 기준 추정
    if _ONE_PAGE_HINT.search(clean_text[:1500]) or char_count <= 1850:
        page_estimate = "1p"
    elif char_count <= 4600:
        page_estimate = "2p"
    else:
        page_estimate = "3p+"

    # 섹션 순서(원문 고유명사 없이 표준 라벨만 추출)
    section_order: list[str] = []
    canonical = bool(sections) and all(s.get("heading") and s["heading"] == _CANONICAL_HEADINGS["resume"].get(s.get("kind"))
                                       for s in sections)
    for s in sections:
        lbl = s["heading"] if canonical else _RESUME_KIND_LABELS.get(str(s.get("kind") or "other"), "세부 항목")
        if lbl not in section_order:
            section_order.append(lbl)
    if not canonical and len(section_order) < 3:
        defaults = (
            ["핵심 요약", "경력 사항", "기술 스택", "학력"]
            if career_level == "experienced"
            else ["핵심 요약", "주요 프로젝트", "기술 스택", "학력"]
        )
        for d in defaults:
            if d not in section_order:
                section_order.append(d)
    section_order = section_order[:8]

    # 섹션별 비중 계산
    kind_chars: dict[str, int] = {}
    for s in sections:
        k = str(s.get("kind") or "other")
        kind_chars[k] = kind_chars.get(k, 0) + len(s.get("text") or "")
    total_sec_chars = max(1, sum(kind_chars.values()))
    exp_ratio = kind_chars.get("experience", 0) / total_sec_chars
    proj_ratio = kind_chars.get("projects", 0) / total_sec_chars
    skill_ratio = kind_chars.get("skills", 0) / total_sec_chars

    # 4가지 레이아웃 판별: 1p_compact / career_impact / project_deep / skill_matrix
    scores = {
        "1p_compact": 0.0,
        "career_impact": 0.0,
        "project_deep": 0.0,
        "skill_matrix": 0.0,
    }
    if page_estimate == "1p":
        scores["1p_compact"] += 3.0
    if density == "compact":
        scores["1p_compact"] += 1.5
    if _ONE_PAGE_HINT.search(clean_text[:1500]):
        scores["1p_compact"] += 2.0

    if career_level == "experienced":
        scores["career_impact"] += 2.5
    if exp_ratio >= 0.25:
        scores["career_impact"] += 2.5
    if impact_style == "metric_first":
        scores["career_impact"] += 2.0

    if proj_ratio >= 0.22:
        scores["project_deep"] += 3.0
    if career_level == "entry":
        scores["project_deep"] += 1.5
    if impact_style == "problem_action":
        scores["project_deep"] += 1.5

    if skill_format == "grouped":
        scores["skill_matrix"] += 2.5
    if skill_ratio >= 0.16:
        scores["skill_matrix"] += 2.5
    if impact_style == "problem_action" and len(_TECH_ARCH_RE.findall(clean_text)) >= 3:
        scores["skill_matrix"] += 1.8

    layout_type = max(scores.items(), key=lambda kv: kv[1])[0]
    if layout_type not in schema.RESUME_LAYOUTS:
        layout_type = "career_impact"

    steps_by_layout = {
        "1p_compact": ["한 줄 핵심 요약", "직무 핵심 경험 압축", "정량 성과 한 줄 배치", "기술·학력 간결 정리"],
        "career_impact": ["핵심 역량 요약", "경력별 역할과 범위", "수치·비교 기준 성과 선행", "보유 기술·학력 정리"],
        "project_deep": ["프로필 요약", "대표 프로젝트 문제 정의", "구현·의사결정과 기여도", "검증 결과와 기술 스택"],
        "skill_matrix": ["직무 핵심 역량 요약", "분야별 기술 스택 매트릭스", "기술 적용 문제해결 사례", "경력·학력 요약"],
    }
    guidance_by_layout = {
        "1p_compact": (
            "1페이지 안에 핵심이 한눈에 들어오도록 경험당 2~3개 불릿으로 압축한다. "
            "각 불릿은 동사와 구체적 대상·결과를 짧게 잇고 중복 배경 설명을 뺀다."
        ),
        "career_impact": (
            "경력 항목을 최신순으로 두고, 각 역할에서 확인된 변화와 비교 기준을 앞줄에 배치한다. "
            "팀 성과와 본인이 직접 맡은 기여 범위를 분명히 구분한다."
        ),
        "project_deep": (
            "대표 프로젝트 2~3개를 중심으로 문제 상황, 본인의 해결 접근, 구현 범위, 확인된 결과를 순서대로 서술한다. "
            "단순 나열보다 기술 선택 이유와 검증된 변화를 강조한다."
        ),
        "skill_matrix": (
            "보유 기술을 영역별로 묶어 가독성을 높이고, 각 기술을 실제 적용해 문제를 해결한 경험과 바로 연결한다. "
            "숙련도를 과장하지 않고 확인 가능한 활용 맥락을 병기한다."
        ),
    }

    steps = bullet_flow or steps_by_layout[layout_type]
    if 0 < len(bullet_flow) < 3:
        steps = (["경험 항목의 역할과 범위"] if len(bullet_flow) == 1 else []) + bullet_flow + ["확인 가능한 근거 점검"]

    lay_lbl = schema.layout_label("resume", layout_type)
    impact_lbl = schema.IMPACT_STYLE_LABELS[impact_style]
    skill_lbl = schema.SKILL_FORMAT_LABELS[skill_format]
    order_preview = "→".join(section_order[:4])
    summary_line = f"{lay_lbl} · {page_estimate} · {order_preview} ({len(section_order)}개 섹션) · {impact_lbl}"

    blueprint = {
        "kind": "resume",
        "page_estimate": page_estimate,
        "section_order": section_order,
        "section_count": len(section_order),
        "avg_bullets_per_item": avg_bullets,
        "avg_bullet_chars": avg_chars,
        "impact_style": impact_style,
        "impact_style_label": impact_lbl,
        "skill_format": skill_format,
        "skill_format_label": skill_lbl,
        "steps": steps,
        "bullet_syntax_flow": bullet_flow,
        "density": density,
        "summary_line": summary_line,
        "guidance": guidance_by_layout[layout_type],
    }
    return layout_type, blueprint


def extract_portfolio_blueprint(
    text: str,
    sections: list[dict[str, Any]],
    career_level: str,
) -> tuple[str, dict[str, Any]]:
    """포트폴리오 원문과 섹션에서 레이아웃 유형 및 구조 골격 설계도를 추출한다."""
    clean_text = (text or "").strip()
    char_count = len(clean_text)
    avg_bullets, avg_chars = _bullet_stats(sections, clean_text)
    density = _detect_density(char_count, avg_bullets, avg_chars)

    # 추정 슬라이드 장수
    explicit_slides = [
        int(m.group(1))
        for m in _SLIDE_COUNT_RE.finditer(clean_text[:2000])
        if 4 <= int(m.group(1)) <= 40
    ]
    if explicit_slides:
        slide_count_est = explicit_slides[0]
    else:
        by_sections = max(6, min(20, len(sections) * 2))
        by_length = max(6, min(20, int(round(char_count / 380))))
        slide_count_est = int(round((by_sections + by_length) / 2))

    # 흐름에는 원문의 제목 대신 분류된 역할을 등장 순서대로 남긴다.
    canonical_labels = _CANONICAL_HEADINGS["portfolio"]
    canonical = bool(sections) and all(s.get("heading") == canonical_labels.get(s.get("slot"), "")
                                       for s in sections)
    transition_flow: list[str] = []
    for s in sections:
        slot = str(s.get("slot") or "")
        label = (canonical_labels if canonical else _PORTFOLIO_SLOT_LABELS).get(slot)
        if label and (not transition_flow or label != transition_flow[-1]):
            transition_flow.append(label)
            if len(transition_flow) == 8:
                break
    flow_slots = list(transition_flow)
    if not canonical and len(flow_slots) < 4:
        for label in ("표지·개요", "문제 정의", "의사결정·트레이드오프", "구현·작업물", "성과·검증 지표", "회고·한계"):
            if label not in flow_slots:
                flow_slots.append(label)
    flow_slots = flow_slots[:9]

    # 4가지 포트폴리오 레이아웃 판별: problem_case / tech_arch / visual_deck / metrics_growth
    scores = {
        "problem_case": float(len(_PROBLEM_CASE_RE.findall(clean_text))) * 1.1,
        "tech_arch": float(len(_TECH_ARCH_RE.findall(clean_text))) * 1.15,
        "visual_deck": float(len(_VISUAL_DECK_RE.findall(clean_text))) * 1.15,
        "metrics_growth": float(len(_METRICS_GROWTH_RE.findall(clean_text))) * 1.35,
    }
    slot_set = {s.get("slot") for s in sections}
    if "architecture" in slot_set:
        scores["tech_arch"] += 2.5
    if "metrics" in slot_set:
        scores["metrics_growth"] += 1.5
    if "problem" in slot_set and ("decision" in slot_set or "research" in slot_set):
        scores["problem_case"] += 2.0
    if "implementation" in slot_set and density == "compact":
        scores["visual_deck"] += 1.5

    if max(scores.values()) <= 0.5:
        layout_type = "problem_case"
    else:
        layout_type = max(scores.items(), key=lambda kv: kv[1])[0]
    if layout_type not in schema.PORTFOLIO_LAYOUTS:
        layout_type = "problem_case"

    project_slots_by_layout = {
        "problem_case": ["문제 정의", "원인 분석·리서치", "의사결정 근거", "해결·구현", "검증 결과·회고"],
        "tech_arch": ["시스템 과제", "아키텍처·설계 선택", "핵심 구현·트레이드오프", "성능·안정성 검증"],
        "visual_deck": ["대표 작업물", "개선 전후 비교", "핵심 디테일·기여도", "사용자·팀 피드백"],
        "metrics_growth": ["현황 지표·가설", "실험 설계·변수", "개선 실행", "전후 수치 검증·학습"],
    }
    steps_by_layout = {
        "problem_case": ["프로젝트 배경과 문제 정의", "탐색·근거 수집", "선택지와 결정 이유", "결과 검증과 회고"],
        "tech_arch": ["기술적 제약과 목표", "구조·시스템 설계", "구현 및 병목 해소", "정량 검증과 한계"],
        "visual_deck": ["대표 산출물 선제시", "핵심 변경 포인트 확대", "본인 기여 범위 구분", "관찰된 변화 요약"],
        "metrics_growth": ["기준선 지표와 문제 포착", "가설 수립과 실험 설계", "실행 및 데이터 측정", "지표 변화와 다음 과제"],
    }
    guidance_by_layout = {
        "problem_case": (
            "각 프로젝트를 '문제 발견 → 대안 비교와 의사결정 → 실행 → 검증·회고' 흐름으로 전개한다. "
            "팀 결정과 본인 기여를 분리하고 확인되지 않은 효과는 단정하지 않는다."
        ),
        "tech_arch": (
            "시스템 구조·데이터 흐름·하드웨어/SW 제약을 도식 중심으로 정리하고, "
            "기술 선택의 트레이드오프와 벤치마크·테스트로 확인된 개선 수치를 함께 제시한다."
        ),
        "visual_deck": (
            "장마다 대표 작업물이나 전후 비교 화면을 중심에 두고 텍스트는 핵심 포인트 2~3줄로 절제한다. "
            "보는 이가 주목해야 할 변경 지점과 본인 담당 범위를 바로 읽히게 배치한다."
        ),
        "metrics_growth": (
            "개선 전 기준선(Baseline)과 가설을 먼저 밝히고 실험 조건·표본·기간과 함께 전후 지표를 비교한다. "
            "단순 상관관계를 인과로 과장하지 않고 실험에서 얻은 학습을 회고에 남긴다."
        ),
    }

    lay_lbl = schema.layout_label("portfolio", layout_type)
    density_lbl = schema.DENSITY_LABELS[density]
    slot_preview = "→".join(project_slots_by_layout[layout_type][:4])
    summary_line = f"{lay_lbl} · 약 {slide_count_est}장 · {slot_preview} · {density_lbl}"

    blueprint = {
        "kind": "portfolio",
        "slide_count_est": slide_count_est,
        "flow_slots": flow_slots,
        "slide_transition_flow": transition_flow,
        "project_slots": project_slots_by_layout[layout_type],
        "avg_bullets_per_slide": avg_bullets,
        "avg_bullet_chars": avg_chars,
        "density": density,
        "density_label": density_lbl,
        "steps": transition_flow[:6] or steps_by_layout[layout_type],
        "summary_line": summary_line,
        "guidance": guidance_by_layout[layout_type],
    }
    return layout_type, blueprint
