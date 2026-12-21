"""Approved posting-identity call may also rank the existing research purposes.

Only a permutation of fixed purposes is accepted. It supplies no queries,
URLs, tools or additional calls. Candidate discovery and filtering stay local.
"""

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
