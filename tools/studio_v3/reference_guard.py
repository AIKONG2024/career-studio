"""참고 답변과 AI 응답을 메모리에서 검사한다.

ReferenceGuardError는 검사 불가를 뜻한다. 호출자는 전송이나 반환을 중단하고
고정된 안내만 보여 준다. 이 모듈은 검사한 문자열이나 일치한 구간을 반환하지 않는다.
"""

from datetime import date
import re
import unicodedata


_SAMPLE_LIMIT = 48_000
_REPLY_LIMIT = 256_000
_COPY_WIDTH = 30
_SHORT_MIN = 8
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))
_CONTACT_DASHES = str.maketrans({c: "-" for c in "‐‑‒–—−"})
_JSON_ESCAPE = re.compile(
    r'\\(?:u(?:[dD][89aAbB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}'
    r'|[0-9a-fA-F]{4})|["\\/bfnrt])'
)
_SIMPLE_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f",
                   "n": "\n", "r": "\r", "t": "\t"}

_EMAIL = re.compile(
    r"(?<![a-z0-9._%+@*●•-])([a-z0-9._%+-]{1,64})@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,5}[a-z]{2,24}"
    r"(?![a-z0-9_@-]|\.[a-z0-9])",
    re.ASCII | re.IGNORECASE,
)
_PHONE_SEPARATOR = r"[ .-]{1,3}"
_AREA_CODE = r"02|03[1-3]|04[1-4]|05[1-5]|06[1-4]|070|050[2-8]"
_PHONE = re.compile(
    r"(?<![0-9A-Za-z+])(?:"
    r"(?:010|\(010\))[ .-]{0,3}[0-9]{4}[ .-]{0,3}[0-9]{4}|"
    rf"(?:01[16789]|\(01[16789]\)){_PHONE_SEPARATOR}[0-9]{{3,4}}{_PHONE_SEPARATOR}[0-9]{{4}}|"
    rf"(?:(?:{_AREA_CODE}){_PHONE_SEPARATOR}|\((?:{_AREA_CODE})\)[ .-]{{0,3}})"
    rf"[0-9]{{3,4}}{_PHONE_SEPARATOR}[0-9]{{4}}|"
    r"\+82[ .-]{0,3}(?:\(0\)[ .-]{0,3})?10[ .-]{0,3}[0-9]{4}[ .-]{0,3}[0-9]{4}"
    r")(?![0-9A-Za-z])"
)
_INTERNATIONAL_PHONE = re.compile(
    rf"(?<![0-9A-Za-z+])\+[1-9][0-9]{{0,2}}{_PHONE_SEPARATOR}"
    rf"(?:\([0-9]{{1,4}}\)|[0-9]{{1,4}})(?:{_PHONE_SEPARATOR}[0-9]{{2,4}}){{2,3}}"
    r"(?![0-9A-Za-z]|[ .-]{1,3}[0-9])"
)
_RRN = re.compile(
    r"(?<![0-9A-Za-z])(?:"
    r"(?P<birth>[0-9]{6})[ \t]{0,3}-[ \t]{0,3}(?P<group>[1-8])|"
    r"(?:주민\s{0,3}(?:등록\s{0,3})?번호|외국인\s{0,3}등록\s{0,3}번호)"
    r"[ :\t]{0,6}(?P<label_birth>[0-9]{6})(?P<label_group>[1-8])"
    r")[0-9]{6}(?![0-9A-Za-z])"
)
_LABELED_ID = re.compile(
    r"(?:여권\s{0,3}번호[ :\t]{0,6}[a-z][0-9]{3}[a-z0-9][0-9]{4}|"
    r"운전\s{0,3}면허\s{0,3}번호[ :\t]{0,6}[0-9]{2}-[0-9]{2}-[0-9]{6}-[0-9]{2})"
    r"(?![0-9A-Za-z])",
    re.ASCII | re.IGNORECASE,
)

_FULLWIDTH_ASCII = str.maketrans(
    {code: chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)}
)
_MAILTO_LINK = re.compile(
    r"\bmailto:[a-z0-9._%+-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,5}[a-z]{2,24}"
    r"(?:\?[^\s)\]>\"']*)?",
    re.ASCII | re.IGNORECASE,
)
_TEL_LINK = re.compile(
    r"\btel:[+]?[0-9][0-9().\- ]{6,22}[0-9]",
    re.ASCII | re.IGNORECASE,
)
_PERSONAL_URL = re.compile(
    r"(?<![\w@.-])(?:https?://)?(?:www\.)?(?:"
    r"(?:github\.com|raw\.githubusercontent\.com|instagram\.com|t\.me|open\.kakao\.com|linkedin\.com/in|"
    r"(?:m\.)?blog\.naver\.com|velog\.io|brunch\.co\.kr)/[^\s<>()\[\]{}|,\"']+"
    r"|(?:[\w-]+\.)*(?:tistory\.com|notion\.site|github\.io)"
    r"(?:/[^\s<>()\[\]{}|,\"']*)?)(?![\w.-])",
    re.I,
)
_PROFILE_HANDLE = re.compile(
    r"\b(?:GitHub|LinkedIn|Velog|Brunch|Instagram|Telegram)[ \t]*[:：][ \t]*(@?[\w.-]{2,80})(?![\w./])",
    re.I,
)
_BIRTH_DATE = r"(?:19|20)\d{2}\s*(?:[.\-/]|년)\s*(?:0?[1-9]|1[0-2])\s*(?:[.\-/]|월)\s*(?:0?[1-9]|[12]\d|3[01])(?:[일.]|\b)"
_BIRTH_INFO = re.compile(
    r"(?im)(?:\b(?:born|date of birth|birthdate|d\.o\.b\.|dob)[ \t]*[:：.]?[ \t]*"
    r"(?=\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b)"
    r"|생년\s*월일[ \t]*[:：]?[ \t]*(?=\d)|\b(?:age|나이|연령)[ \t]*[:：][ \t]*(?=\d))[^\n|;]+"
    r"|(?<!\d)(?:19|20)\d{2}\s*년\s*생\b|(?<!\w)만\s*\d{1,3}\s*(?:세|살)\b"
    rf"|^([ \t]*(?:[-*•][ \t]+|#{{1,6}}[ \t]+)?)[ \t]*{_BIRTH_DATE}[ \t]*$"
)
_PERSON_NAME = r"[가-힣]{2,4}|[A-Z][a-z]+(?:[ '-][A-Z][a-z]+){1,2}"
_NAME_LABEL = re.compile(
    rf"(?:이름|성명|(?i:name))[ \t]*[:：][ \t]*(?P<name>{_PERSON_NAME})(?![\w'-])"
    r"|(?:(?i:작성자|author))[ \t]*[:：][ \t]*(?P<author>[A-Z][a-z]+(?:[ '-][A-Z][a-z]+){1,2}|[@\w.-]+)"
)
_NAME_BYLINE = re.compile(
    rf"(?m)^[ \t]*(?:#{{1,6}}[ \t]+|[-*•][ \t]+)?(?:[Bb]y[ \t]+(?P<by>{_PERSON_NAME})(?=[ \t]*(?:$|[·|,]))"
    rf"|(?P<dated>{_PERSON_NAME})[ \t]*[·|][ \t]*(?:19|20)\d{{2}}(?:년|[.\-/]|$))"
)
_NAME_HEADER = re.compile(
    rf"(?m)^[ \t]*(?:#{{1,6}}[ \t]+)?[*_\[]*(?P<name>{_PERSON_NAME}|[A-Z]{{2,}}(?: [A-Z]{{2,}}){{1,3}})[*_\]]*"
    r"(?=[ \t]*(?:$|[|·–—]|-\s|(?:이력서|포트폴리오|(?i:resume|portfolio|cv))\b))"
)
_JOB_OR_SECTION = re.compile(
    r"(?:학교|대학|직무|개발|분석|개발자|엔지니어|디자이너|분석가|연구원)$|"
    r"\b(?:experience|skills|education|certifications?|projects?|activities|engineer|developer|analyst|designer|manager|"
    r"portfolio|researcher|summary|freelancer|specialist|consultant|profile|programmer|intern)$", re.I,
)
_NON_NAMES = set((
    "개발자 엔지니어 디자이너 기획자 분석가 연구원 연구자 관리자 전문가 신입 경력 인턴 주니어 시니어 지원자 작성자 "
    "이력서 소개 요약 프로필 학력 기술 기술스택 경력사항 업무경험 핵심역량 자기소개 대외활동 프로젝트 포트폴리오 "
    "교육 수상 자격 자격증 활동 경력기술 문제 결과 성과 배경 구현 회고 작업물 목차 연락처 깃허브 백엔드 프론트 "
    "대한민국 한국 서울 부산 채용공고 합격 공개 메뉴 댓글 문서 신청 기간 회사 팀원 연구개발 데이터 마케팅 디자인 "
    "국민대학교 컴퓨터 공통 직무 공고 작품 이력 예시 한줄소개 수상경력 커리어 학력사항 기타 역량 전공 인사 회계 시공 학위"
).split()) | {
    "work experience", "technical skills", "about me", "contact info", "personal information", "curriculum vitae",
    "case study", "software engineer", "backend engineer", "frontend engineer", "data scientist", "data analyst",
    "product designer", "web developer", "professional summary", "selected projects", "project overview",
}
_MESSENGER_HANDLE = re.compile(
    r"(?:(?:카카오톡?|카톡|Kakao(?:Talk)?|Line|라인|Telegram|텔레그램)"
    r"\s*(?:ID|아이디|계정|채널)?\s*[:：]\s*@?[A-Za-z0-9._-]{2,40}"
    r"|(?:카카오톡?|카톡|Kakao(?:Talk)?|Line|라인)\s+(?:ID|아이디)\s+[A-Za-z0-9._-]{3,40})",
    re.IGNORECASE,
)
_KR_PROVINCE = (
    r"(?:서울(?:특별시|시)?|부산(?:광역시|시)?|대구(?:광역시|시)?|인천(?:광역시|시)?|"
    r"광주(?:광역시|시)?|대전(?:광역시|시)?|울산(?:광역시|시)?|세종(?:특별자치시|시)?|"
    r"경기(?:도)?|강원(?:특별자치도|도)?|충청?[북남](?:도)?|전라?[북남](?:특별자치도|도)?|"
    r"경상?[북남](?:도)?|제주(?:특별자치도|도)?)"
)
_KR_FULL_ADDR = re.compile(
    rf"(?:\(\d{{5}}\)\s*)?{_KR_PROVINCE}\s+[가-힣]{{1,10}}(?:시|군|구)"
    r"(?:\s+[가-힣]{1,10}(?:구|읍|면|동|가))?"
    r"\s+[가-힣0-9·-]{1,20}(?:대로|번길|로|길|동|가)\s*\d+(?:-\d+)?"
    r"(?:[,\s]+(?:지하|지상)?\s*(?:\d+동\s*\d+호|\d+층|\d+호|[가-힣A-Za-z0-9]{1,15}(?:빌딩|타워|아파트|오피스텔)))?",
)
_KR_STREET_ADDR = re.compile(
    r"(?:[가-힣]{1,10}(?:시|군|구|읍|면)\s+[가-힣0-9]{1,15}(?:대로|번길|\d+길|로|길)\s+\d{1,4}(?:-\d{1,4})?"
    r"|[가-힣]{2,15}(?:\d{1,3})?(?:대로|번길|\d+길)\s+\d{1,4}(?:-\d{1,4})?"
    r"|[가-힣]{2,12}(?<!으)로\s+\d{1,4}-\d{1,4}"
    r"|[가-힣]{2,12}(?<!으)로\s+\d{1,4}\s*(?:번지|층|호|빌딩|타워|아파트|오피스텔)"
    r"|[가-힣]{0,8}(?:역|중앙|테헤란|강남|서초|올림픽|봉은사|선릉|삼성|논현|도산|언주|양재|여의|판교|분당|광교|송도|센텀|해운대|종|을지|퇴계|율곡|세종|충무|소공|남대문|마포|신촌|연세|대학|공항)로\s+\d{1,4}(?:-\d{1,4})?)"
    r"(?:\s*(?:번길|길)\s*\d{1,4}(?:-\d{1,4})?)?"
    r"(?:\s*(?:\d+동\s*\d+호|\d+층|\d+호))?",
)
_KR_LOT_ADDR = re.compile(
    r"(?:[가-힣]{1,10}(?:시|군|구|읍|면)\s+)?"
    r"[가-힣]{1,10}\d?동\s+\d{1,4}-\d{1,4}"
    r"(?:\s*(?:번지|\d+층|\d+호))?",
)
_POSTAL_CODE = re.compile(
    r"(?:우편번호|우\s*[:.)])\s*\d{5}(?:-\d{3})?",
)
_HEADER_ADDRESS_LINE = re.compile(
    r"(?m)^([ \t]*(?:주소|거주지|현주소|Address)\s*[:：][ \t]*)([^\n]{4,120})$",
    re.IGNORECASE,
)
_HEADER_CONTACT_LINE = re.compile(
    r"(?m)^([ \t]*(?:연락처|휴대폰|핸드폰|전화(?:번호)?|Phone|Mobile|Tel|Contact)\s*[:：][ \t]*)"
    r"([^\n]{5,80})$",
    re.IGNORECASE,
)
_HEADER_EMAIL_LINE = re.compile(
    r"(?m)^([ \t]*(?:이메일|E-?mail)\s*[:：][ \t]*)(\S+@\S+[^\n]*)$",
    re.IGNORECASE,
)

TOKEN_EMAIL = "[이메일 제외]"
TOKEN_CONTACT = "[연락처 제외]"
TOKEN_ADDRESS = "[주소 제외]"
TOKEN_PII = "[개인정보 제외]"
TOKEN_LINK = "[개인 링크 제외]"
TOKEN_BIRTH = "[생년월일 제외]"
TOKEN_NAME = "[지원자]"


class ReferenceGuardError(ValueError):
    """잘못된 자료나 처리 한도 때문에 검사를 마치지 못했다."""


def _check_size(value: str, limit: int) -> None:
    if type(value) is not str or len(value) > limit:
        raise ReferenceGuardError("참고 글 검사에서 입력 형식이나 분량 한도를 벗어났어요.")


def _normalize(value: str, limit: int) -> str:
    value = value.translate(_INVISIBLE)
    # 정규화가 긴 결합문자 열을 재배열하는 비용을 제한한다.
    if not value.isascii():
        run = 0
        for char in value:
            # 일부 결합문자는 분해 전에는 결합 클래스가 0이다.
            for unit in unicodedata.normalize("NFKD", char):
                run = run + 1 if unicodedata.combining(unit) else 0
                if run > 32:
                    raise ReferenceGuardError("참고 글 검사에서 처리할 수 없는 문자 배열이 있어요.")
        value = unicodedata.normalize("NFKC", value)
    if len(value) > limit:
        raise ReferenceGuardError("참고 글 검사에서 정규화 분량 한도를 벗어났어요.")
    return value


def _unescape(match: re.Match) -> str:
    escape = match[0]
    if escape[1] != "u":
        return _SIMPLE_ESCAPES[escape[1]]
    code = int(escape[2:6], 16)
    if len(escape) == 12:
        tail = int(escape[8:12], 16)
        return chr(0x10000 + ((code - 0xD800) << 10) + tail - 0xDC00)
    return chr(code)


def _prose_only(text: str) -> str:
    return "".join(char for char in text if char.isalnum())


def _grams(text: str):
    for start in range(len(text) - _COPY_WIDTH + 1):
        yield text[start:start + _COPY_WIDTH]


def copied(sample: str, reply: str) -> bool:
    """30자 연속 복제나 짧은 답의 사실상 전체 복제를 찾는다.

    공백·구두점만 바꾼 복제도 검사한다. JSON 전체를 파싱하지 않고 응답 전체에서
    두 겹까지 이스케이프를 풀어, 깨진 코드펜스와 오류 메시지도 검사한다.
    """
    _check_size(sample, _SAMPLE_LIMIT)
    _check_size(reply, _REPLY_LIMIT)
    source = " ".join(_normalize(sample, _SAMPLE_LIMIT).casefold().split())
    compact = _prose_only(source)
    if len(compact) < _SHORT_MIN or len(set(compact)) < 4:
        return False
    verbatim = set()
    for gram in _grams(source):
        if gram[0] == " " or gram[-1] == " ":
            continue
        prose = _prose_only(gram)
        if len(prose) >= _SHORT_MIN and len(set(prose)) >= 4:
            verbatim.add(gram)
    reformatted = set(_grams(compact))
    short = (compact,) if len(compact) < _COPY_WIDTH else ()
    if 16 <= len(compact) < _COPY_WIDTH:
        # 짧은 답 앞뒤에서 잘린 글자만 허용하며 내부의 문구 변경은 대조하지 않는다.
        trim = len(compact) // 10
        short = (*short, compact[trim:], compact[:-trim])

    for depth in range(3):
        response = " ".join(_normalize(reply, _REPLY_LIMIT).casefold().split())
        if verbatim and any(gram in verbatim for gram in _grams(response)):
            return True
        compact_reply = _prose_only(response)
        if any(part in compact_reply for part in short):
            return True
        if reformatted and any(gram in reformatted for gram in _grams(compact_reply)):
            return True
        if depth < 2:
            decoded = _JSON_ESCAPE.sub(_unescape, reply)
            if decoded == reply:
                break
            reply = decoded
    return False


def contact(sample: str) -> bool:
    """명백한 연락처나 신분번호 형식이 있는지 확인한다."""
    _check_size(sample, _SAMPLE_LIMIT)
    text = _normalize(sample, _SAMPLE_LIMIT).translate(_CONTACT_DASHES)
    for match in _EMAIL.finditer(text):
        local = match[1]
        if not (local.startswith(".") or local.endswith(".") or ".." in local):
            return True
    if _PHONE.search(text) or _LABELED_ID.search(text):
        return True
    for match in _INTERNATIONAL_PHONE.finditer(text):
        if 8 <= sum(char.isdecimal() for char in match[0]) <= 15:
            return True
    for match in _RRN.finditer(text):
        birth = match["birth"] or match["label_birth"]
        group = match["group"] or match["label_group"]
        century = 1900 if group in "1256" else 2000
        try:
            date(century + int(birth[:2]), int(birth[2:4]), int(birth[4:6]))
        except ValueError:
            continue
        return True
    return False


def _valid_rrn_match(match: re.Match) -> bool:
    birth = match["birth"] or match["label_birth"]
    group = match["group"] or match["label_group"]
    century = 1900 if group in "1256" else 2000
    try:
        date(century + int(birth[:2]), int(birth[2:4]), int(birth[4:6]))
    except ValueError:
        return False
    return True


def _apply_pii_masks(text: str) -> tuple[str, int]:
    total = 0
    styled = any(ord(ch) in _CONTACT_DASHES for ch in text)

    def _sub(pattern: re.Pattern, repl, s: str, *, counted=False) -> str:
        nonlocal total
        if not styled:
            out, n = pattern.subn(repl, s)
            if not counted:
                total += n
            return out
        # 전화번호 등의 구분 기호는 같은 길이의 검사본에서 통일한다. 가리지 않은
        # 자리(특히 문단 첫 –·—)는 원래 문자 그대로 남긴다.
        pieces = []
        previous = 0
        for m in pattern.finditer(s.translate(_CONTACT_DASHES)):
            replacement = repl(m) if callable(repl) else m.expand(repl)
            if replacement == m[0]:
                continue
            pieces.extend((s[previous:m.start()], replacement))
            previous = m.end()
            if not counted:
                total += 1
        return "".join(pieces) + s[previous:]

    # 1. 명시적 링크·메신저·신분번호·이메일·전화번호를 정밀하게 마스킹한다
    text = _sub(_MAILTO_LINK, TOKEN_LINK, text)
    text = _sub(_TEL_LINK, TOKEN_LINK, text)
    text = _sub(_PERSONAL_URL, TOKEN_LINK, text)
    text = _sub(_PROFILE_HANDLE, TOKEN_LINK, text)
    text = _sub(_MESSENGER_HANDLE, TOKEN_CONTACT, text)

    def _mask_rrn(m: re.Match) -> str:
        nonlocal total
        if _valid_rrn_match(m):
            total += 1
            return TOKEN_PII
        return m.group(0)

    text = _sub(_RRN, _mask_rrn, text, counted=True)
    text = _sub(_LABELED_ID, TOKEN_PII, text)

    def _mask_email(m: re.Match) -> str:
        nonlocal total
        local = m.group(1)
        if local.startswith(".") or local.endswith(".") or ".." in local:
            return m.group(0)
        total += 1
        return TOKEN_EMAIL

    text = _sub(_EMAIL, _mask_email, text, counted=True)
    text = _sub(_PHONE, TOKEN_CONTACT, text)

    def _mask_intl(m: re.Match) -> str:
        nonlocal total
        if 8 <= sum(char.isdecimal() for char in m.group(0)) <= 15:
            total += 1
            return TOKEN_CONTACT
        return m.group(0)

    text = _sub(_INTERNATIONAL_PHONE, _mask_intl, text, counted=True)

    # 2. 상세 도로명·지번 주소 및 우편번호
    text = _sub(_KR_FULL_ADDR, TOKEN_ADDRESS, text)
    text = _sub(_KR_STREET_ADDR, TOKEN_ADDRESS, text)
    text = _sub(_KR_LOT_ADDR, TOKEN_ADDRESS, text)
    text = _sub(_POSTAL_CODE, TOKEN_ADDRESS, text)

    # 3. 헤더 줄에 남은 미마스킹 개인정보(주소·연락처·이메일 라벨 줄)를 보완 마스킹한다
    def _mask_header_address(m: re.Match) -> str:
        nonlocal total
        val = m.group(2)
        if TOKEN_ADDRESS in val:
            return m.group(0)
        total += 1
        return m.group(1) + TOKEN_ADDRESS

    def _mask_header_email(m: re.Match) -> str:
        nonlocal total
        val = m.group(2)
        if TOKEN_EMAIL in val:
            return m.group(0)
        total += 1
        return m.group(1) + TOKEN_EMAIL

    def _mask_header_contact(m: re.Match) -> str:
        nonlocal total
        val = m.group(2)
        if TOKEN_CONTACT in val or TOKEN_EMAIL in val:
            return m.group(0)
        if re.search(r"[0-9@]|카카오|카톡|kakao|line", val, re.I):
            total += 1
            return m.group(1) + TOKEN_CONTACT
        return m.group(0)

    text = _sub(_HEADER_ADDRESS_LINE, _mask_header_address, text, counted=True)
    text = _sub(_HEADER_EMAIL_LINE, _mask_header_email, text, counted=True)
    text = _sub(_HEADER_CONTACT_LINE, _mask_header_contact, text, counted=True)

    search = text.translate(_CONTACT_DASHES) if styled else text
    names = {next(value for value in m.groups() if value)
             for pattern in (_NAME_LABEL, _NAME_BYLINE) for m in pattern.finditer(search)}
    # 본문 첫머리 자기소개("5년차 백엔드 개발자 홍길동입니다", "안녕하세요, 홍길동입니다")의 실명을 마스킹한다.
    _self_intro = re.compile(
        r"(?:(?:개발자|엔지니어|디자이너|분석가|기획자|연구원|프로그래머|지원자|아키텍트|사이언티스트|매니저)|안녕하세요[,.\s!]*)\s+"
        r"([가-힣]{2,4})(?=(?:입니다|이에요|예요|라고\s*합니다)\b)"
    )
    for m in _self_intro.finditer(search[:4000]):
        cand = m.group(1)
        if cand.casefold() not in _NON_NAMES and not _JOB_OR_SECTION.search(cand):
            names.add(cand)
    # 문서의 첫 제목 또는 이력서 제목 바로 아래에 붙은 이름을 찾는다.
    top = [line.strip() for line in search.splitlines() if line.strip()][:2]
    if top:
        scan = top if re.search(r"이력서|포트폴리오|\b(?:resume|portfolio|cv|profile|summary)\b|프로필|한 줄 소개", top[0], re.I) else top[:1]
        for line in scan:
            line = re.sub(r"^<h[1-6]\b[^>]*>|</h[1-6]>$", "", line, flags=re.I)
            line = re.sub(r"\(\[개인 링크 제외\]\)", "", line)
            header = _NAME_HEADER.match(line)
            if header:
                name = header["name"]
                if name.casefold() not in _NON_NAMES and not _JOB_OR_SECTION.search(name):
                    names.add(name)
    if names:
        alternatives = "|".join(map(re.escape, sorted(names, key=lambda name: (-len(name), name))))
        text = _sub(re.compile(rf"(?<!\w)(?:{alternatives})(?=$|[^\w]|(?:입니다|이며|님|은|는|이|가|의|과|와)(?!\w))", re.I),
                    TOKEN_NAME, text)
    text = _sub(re.compile(rf"(\[지원자\][ \t]*[|·,][ \t]*){_BIRTH_DATE}"), lambda m: m[1] + TOKEN_BIRTH, text)
    text = _sub(_BIRTH_INFO, lambda m: (m[1] or "") + TOKEN_BIRTH, text)

    return text, total


def mask_pii(text: str) -> tuple[str, int]:
    """연락처·신분번호·주소·개인 링크·이름·생년월일을 표준 토큰으로 가린다.

    반환값은 (마스킹된 문자열, 마스킹된 항목 수)다.
    """
    if type(text) is not str:
        raise ReferenceGuardError("참고 글 검사에서 입력 형식이 올바르지 않아요.")
    if not text:
        return "", 0
    cleaned = text.translate(_INVISIBLE).translate(_FULLWIDTH_ASCII)
    masked, count = _apply_pii_masks(cleaned)
    # 전각 외 호환 유니코드(수학 숫자 등)가 남아 contact()에 걸릴 수 있으면 NFKC로 2차 마스킹한다.
    if len(masked) <= _SAMPLE_LIMIT:
        try:
            if contact(masked):
                norm = _normalize(masked, _SAMPLE_LIMIT)
                masked2, count2 = _apply_pii_masks(norm)
                if count2 > 0:
                    return masked2, count + count2
        except ReferenceGuardError:
            pass
    return masked, count


def sanitize_document_reference(text: str) -> tuple[str, int, bool]:
    """공개 이력서·포트폴리오 참고 자료에서 PII를 마스킹하고 잔여 연락처 없음을 검증한다.

    반환값: (masked_text, masked_count, passed)
    passed가 True인 항목만 표준화 JSONL에 수록해야 한다.
    """
    if type(text) is not str:
        return "", 0, False
    try:
        masked, count = mask_pii(text)
    except ReferenceGuardError:
        return "", 0, False
    try:
        leaked = contact(masked)
    except ReferenceGuardError:
        return masked, count, False
    return masked, count, (not leaked)
