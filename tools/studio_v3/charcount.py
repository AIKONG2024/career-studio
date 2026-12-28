"""자소서 글자 수 세는 곳(파이썬 쪽 하나뿐인 자리). 화면 쪽은 web/src/utils/charCount.ts 가 같은 규칙이다.

기준: '공백 포함' · '공백 제외' · '바이트'(한글 2, 영문과 숫자 1). 모르는 기준은 '공백 포함'으로 센다.
바이트는 지원 사이트마다 줄바꿈을 1 또는 2 로 세므로 어림이다. 여기서는 1 로 센다."""

BYTES = "바이트"
NO_SPACE = "공백 제외"

# AI 에게 바이트 제한을 글자 목표로 옮길 때, 견줄 글이 없으면 쓰는 값. 띄어 쓴 한글 글은 글자당 1.8 바이트 안팎이다
_DEFAULT_BYTES_PER_CHAR = 1.8


def is_bytes(rule: str) -> bool:
    return str(rule or "") == BYTES


def unit(rule: str) -> str:
    return "바이트" if is_bytes(rule) else "자"


def count(text: str, rule: str = "") -> int:
    text = (text or "").replace("\r\n", "\n")
    if is_bytes(rule):
        # 두 칸씩 세고 한 칸인 ASCII 수만 뺀다. 서재 색인에서도 같은 규칙을 쓴다.
        return len(text) * 2 - len(text.encode("ascii", errors="ignore"))
    if str(rule or "") == NO_SPACE:
        return len("".join(text.split()))
    return len(text)


def len_limit(limit, rule: str, text: str = "") -> int:
    """제한을 '이 글의 len()' 으로 옮긴 값. len(글) <= 이 값 이 곧 count(글, 기준) <= 제한 이다."""
    limit = int(limit or 0)
    text = (text or "").replace("\r\n", "\n")
    if limit <= 0 or (not is_bytes(rule) and str(rule or "") != NO_SPACE):
        return max(limit, 0)
    size = count(text, rule)
    if size > 0:
        return limit * len(text) // size
    return int(limit / _DEFAULT_BYTES_PER_CHAR) if is_bytes(rule) else limit


def for_prompt(output: dict) -> dict:
    """AI 지시와 분량 가이드는 글자 수로 말한다. 바이트 제한만 글자 목표로 옮긴 사본을 준다."""
    if not is_bytes((output or {}).get("count_rule")) or not output.get("limit_chars"):
        return output
    limit = int(output["limit_chars"])
    text = str((output.get("content") or {}).get("text") or "").strip()
    # 짧은 글의 비율은 믿을 수 없다
    return dict(
        output,
        limit_chars=len_limit(limit, BYTES, text if len(text) >= 100 else ""),
        count_rule="공백 포함, 지원 사이트의 %d바이트 제한을 옮긴 어림" % limit,
    )
