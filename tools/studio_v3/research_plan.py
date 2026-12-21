"""AI는 조사 목적만 선택한다. 검색어·외부 주소·호출 횟수는 스튜디오가 통제한다."""

PURPOSES = ("finance", "business", "strategy")
PURPOSE_BY_KIND = {
    "재무·실적": "finance",
    "재무·종목": "finance",
    "사업구조·IR": "business",
    "뉴스룸·전략": "strategy",
}


def validate_priorities(value):
    if not isinstance(value, list) or len(value) != len(PURPOSES):
        return None
    if not all(isinstance(item, str) and item in PURPOSES for item in value):
        return None
    if len(set(value)) != len(PURPOSES):
        return None
    return tuple(value)


def ordered_search_specs(specs, priorities):
    """Keep all six approved searches; only change their order."""
    if not priorities:
        return specs
    return sorted(specs, key=lambda spec: priorities.index(PURPOSE_BY_KIND[spec[0]])
                  if spec[0] in PURPOSE_BY_KIND else -1)


def fetch_allocations(priorities):
    """Keep broad coverage and assign two extra reads to the top purposes."""
    if not priorities:
        return (("finance", 2), ("business", 1), ("strategy", 2))
    return tuple((purpose, 2 if index < 2 else 1)
                 for index, purpose in enumerate(priorities))

# 기존 기업 자료 검색 대상 안에서만 보강한다. 자유 입력, URL과 검색 연산자는 받지 않는다.
FOLLOWUPS = {
    "technology": ("사업구조·IR", "직무 관련 기술", "기술 개발 적용 사례"),
    "product": ("사업구조·IR", "제품과 고객", "주요 제품 고객 사업보고서"),
    "investment": ("뉴스룸·전략", "신규 투자", "신규 설비 투자 증설 공식 발표"),
    "strategy": ("뉴스룸·전략", "사업 전략", "사업 전략 신규 사업 뉴스룸"),
    "results": ("재무·실적", "실적 변동", "실적 발표 매출 변동 원인"),
}


def followup_specs(value, company_term, role):
    if not isinstance(value, list) or len(value) > 2:
        return []
    if any(not isinstance(t, str) or t not in FOLLOWUPS for t in value) or len(set(value)) != len(value):
        return []
    return [(FOLLOWUPS[t][0], " ".join([company_term, role[:24], FOLLOWUPS[t][2]]), FOLLOWUPS[t][1])
            for t in value]
