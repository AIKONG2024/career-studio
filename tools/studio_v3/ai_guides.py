"""문항 유형 가려내기, 어필 강도, 직무 전환."""
import functools
import json
import re
import unicodedata
from pathlib import Path

from ai_text import _escape_prompt_text  # noqa: E402

APPEAL_LEVELS = (0, 25, 50, 75, 100)
APPEAL_LABELS = {
    0: "건조·사실",
    25: "담백",
    50: "표준",
    75: "근거 강조",
    100: "임팩트 선택",
}


def normalize_appeal_level(val) -> int:
    """어필 강도를 5단계 스냅 눈금(0·25·50·75·100)으로 정규화한다. 미지정 시 50(표준)."""
    if val is None or val == "":
        return 50
    try:
        n = float(val)
    except (TypeError, ValueError):
        return 50
    return min(APPEAL_LEVELS, key=lambda x: abs(x - n))


_BLANK_COVER_TITLE_RE = re.compile(
    r"^(?:새\s*(?:자소서\s*)?문항(?:을\s*적어\s*주세요\.?)?|새\s*항목|문항\s*\d+|제목\s*없음)$"
)


def is_blank_cover_title(title: str) -> bool:
    """자소서 문항 제목이 비어 있거나 아직 입력 전 플레이스홀더 상태인지 판별한다."""
    q = (title or "").strip()
    return (not q) or bool(_BLANK_COVER_TITLE_RE.match(q))


QUESTION_PATH = Path(__file__).resolve().parents[2] / "방법" / "사전" / "문항유형.json"


@functools.lru_cache(maxsize=1)
def question_rules():
    """화면과 같은 사전. 파일을 읽지 못한 경우 유형을 추정하지 않는다."""
    try:
        data = json.loads(QUESTION_PATH.read_text(encoding="utf-8"))["writing"]
        return re.compile(data["ignore"]), tuple(
            (r["name"], re.compile(r["pattern"], re.I), r["points"]) for r in data["rules"])
    except (OSError, KeyError, TypeError, ValueError, re.error):
        return None, ()


def detect_question_types(question_title: str) -> list:
    """여러 물음이 섞여도 모두 살린다. 제목이 비어 있으면 유형을 임의로 정하지 않는다."""
    text = unicodedata.normalize("NFC", (question_title or "").strip())
    if is_blank_cover_title(text):
        return []
    ignore, rules = question_rules()
    if ignore:
        text = ignore.sub("", text)
    return [name for name, pattern, _ in rules if pattern.search(text)]


def point_relevance(qtypes):
    tags = {t for name, _, t in question_rules()[1] if name in qtypes}
    return "company" if "company" in tags else "role" if "role" in tags else ""


def has_quant_metric(sources: list) -> bool:
    """결과 메모 자체로는 실제 측정과 공개 여부를 알 수 없다."""
    return any(isinstance(row, dict) and row.get("checked") == "확인됨"
               and row.get("public") == "그대로 써도 됨"
               and str(row.get("value") or "").strip()
               for source in sources or [] for row in source.get("numbers") or [])


def _has_configured_career_pivot(career_pivot: dict = None) -> bool:
    if not isinstance(career_pivot, dict):
        return False
    cur_r = str(career_pivot.get("current_role") or "").strip()
    tgt_r = str(career_pivot.get("target_role") or "").strip()
    if not cur_r or not tgt_r:
        return False
    return re.sub(r"\s+", "", cur_r).lower() != re.sub(r"\s+", "", tgt_r).lower()


def career_pivot_for(target, setting):
    """직무 전환은 신입·경력과 별개다. 설정한 도착 직무가 일치하는 곳에서만 쓴다."""
    if not _has_configured_career_pivot(setting):
        return None

    def key(value):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or ""))).casefold()

    if not key(target.get("role")) or key(target.get("role")) != key(setting["target_role"]):
        return None
    if key(setting["current_role"]) == key(setting["target_role"]):
        return None
    return {field: setting[field].strip() for field in ("current_role", "target_role")}


def career_pivot_block(career_pivot: dict = None) -> str:
    """설정에 적은 두 직무로 만드는 직무 전환 맥락. 비어 있으면 빈 글(승인 창도 이 글의 길이를 센다)."""
    if not _has_configured_career_pivot(career_pivot):
        return ""
    return (
        "<직무 전환 맥락 (사용자 설정)>\n"
        "- 지금 직무: %s\n- 바꾸려는 직무: %s\n"
        "- 이 정보는 새 직무에 쓸 수 있는 경험을 고를 때만 참고한다. 옮기려는 이유나 새 직무의 이력으로 간주하지 않는다.\n"
        "</직무 전환 맥락 (사용자 설정)>"
        % (
            _escape_prompt_text(str(career_pivot.get("current_role") or "").strip()),
            _escape_prompt_text(str(career_pivot.get("target_role") or "").strip()),
        )
    )
