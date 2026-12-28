"""DB 를 나눈 파일들이 함께 쓰는 값과 작은 도우미. db.py 가 다시 내보낸다(여기서는 db.py 를 가져오지 않는다)."""
import copy
import datetime
import json
import pathlib
import re
import secrets
import sqlite3
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[2]

EXP_FORM_PATH = ROOT / "방법" / "양식" / "경험.json"

MAX_UPLOAD_BYTES = 50 * 1024 * 1024

SCHEMA_VERSION = 2


class SchemaMigrationError(sqlite3.DatabaseError):
    """DB 스키마 판 이관이 실패했거나 더 새 판의 DB를 열려 할 때."""


VALID_KINDS = ("experience", "credential", "perspective", "artifact")

VALID_STATUS = ("draft", "confirmed")

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")

SAFE_BUNDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{6,160}$")


class TrashAlreadyRestoredError(Exception):
    """이미 되살린 휴지통 항목을 다시 되살리려 할 때."""


class TrashParentMissingError(Exception):
    """서류가 속한 지원할 곳이 아직 없어 되살릴 수 없을 때."""


def _validate_id(val: str, label: str = "번호") -> str:
    if not isinstance(val, str) or not SAFE_ID_RE.fullmatch(val):
        raise ValueError("잘못된 %s 형식이에요." % label)
    return val


def _safe_child_dir(base: pathlib.Path, child: str) -> pathlib.Path:
    _validate_id(child)
    base_r = base.resolve()
    target = (base_r / child).resolve()
    if target == base_r:
        raise ValueError("잘못된 경로예요.")
    target.relative_to(base_r)
    return target


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def now_iso() -> str:
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    return "%s_%s" % (prefix, secrets.token_hex(6))


_NUMBER_SPEC_CACHE = None          # (파일 도장, episode.number)


def _number_spec() -> dict:
    """양식 파일은 바뀐 때만 다시 읽는다. 소스 하나마다 읽으면 목록과 승인 창이 몇 배 느려진다."""
    global _NUMBER_SPEC_CACHE
    stat = EXP_FORM_PATH.stat()
    stamp = (str(EXP_FORM_PATH), stat.st_mtime_ns, stat.st_size)
    cached = _NUMBER_SPEC_CACHE
    if cached is None or cached[0] != stamp:
        raw = json.loads(EXP_FORM_PATH.read_text(encoding="utf-8"))
        cached = _NUMBER_SPEC_CACHE = (stamp, (raw.get("episode") or {}).get("number") or {})
    return cached[1]


def get_number_schema() -> dict:
    """방법/양식/경험.json 의 episode.number 정의를 그대로 읽어 돌려준다(값과 규칙의 하나뿐인 자리)."""
    num_spec = _number_spec()
    return {
        "id_prefix": str(num_spec.get("id_prefix") or "N"),
        "checks": list(num_spec.get("checks") or []),
        "publics": list(num_spec.get("publics") or []),
        "hint": str(num_spec.get("hint") or ""),
        "fields": list(num_spec.get("fields") or []),
    }


def numbers_from_screen(incoming, existing=None) -> list:
    """화면(HTTP 요청)으로 들어온 숫자 목록을 정리한다.

    새로 더하는 숫자는 요청이 무엇이라 적었든 언제나 '확인 필요'로 넣는다. '확인됨'으로 바꿀 수 있는 것은 이미 있던 숫자뿐이다
    (확인은 사용자가 그 숫자를 본 뒤에 하는 일이라, 더하면서 한 번에 확인됨으로 넣는 길을 두지 않는다).
    경험 파일에서 옮겨 오는 길(migrate, reimport)은 파일에 적힌 확인 상태를 그대로 가져와야 하므로 이 함수를 쓰지 않는다.
    """
    clean = normalize_numbers(incoming)
    checks = get_number_schema()["checks"]
    unchecked = checks[1] if len(checks) >= 2 else (checks[-1] if checks else "")
    known = {n.get("id") for n in (existing or []) if isinstance(n, dict)}
    for n in clean:
        if n.get("id") not in known:
            n["checked"] = unchecked
    return clean


def normalize_numbers(items, default_checked_only: bool = False) -> list:
    """소스의 numbers 목록을 방법/양식/경험.json 의 episode.number 기준으로 정리한다."""
    if not isinstance(items, list):
        return []
    schema = get_number_schema()
    prefix = schema["id_prefix"]
    checks = schema["checks"]
    publics = schema["publics"]
    default_check = checks[1] if len(checks) >= 2 else (checks[-1] if checks else "")
    default_public = publics[0] if publics else ""
    out = []
    used_ids = set()
    seq = 1
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_id = nfc(str(item.get("id") or "")).strip()
        if raw_id and raw_id not in used_ids:
            nid = raw_id
        else:
            while ("%s%d" % (prefix, seq)) in used_ids:
                seq += 1
            nid = "%s%d" % (prefix, seq)
            seq += 1
        used_ids.add(nid)
        raw_checked = nfc(str(item.get("checked") or "")).strip()
        if default_checked_only:
            checked = default_check
        else:
            checked = raw_checked if raw_checked in checks else default_check
        raw_public = nfc(str(item.get("public") or "")).strip()
        pub = raw_public if raw_public in publics else default_public
        out.append({
            "id": nid,
            "value": nfc(str(item.get("value") or "")).strip(),
            "meaning": nfc(str(item.get("meaning") or "")).strip(),
            "basis": nfc(str(item.get("basis") or "")).strip(),
            "checked": checked,
            "public": pub,
        })
    return out


def default_blocks(kind: str) -> dict:
    if kind == "experience":
        return {
            "summary": "",        # 한 줄 핵심
            "context": "",        # 배경 · 해결하려던 문제
            "decision": "",       # 핵심 선택과 이유
            "action": "",         # 내가 직접 실행한 행동
            "result_metric": "",  # 전/후 수치 성과 (없으면 비움)
            "result_qual": "",    # 달라진 장면 · 정성 결과
            "insight": "",        # 배운 점 · 직무 연결
        }
    if kind == "credential":
        return {
            "category": "경력",    # 경력 | 학력 | 교육 | 수상 | 자격·어학
            "role": "",
            "detail": "",
            "proof": "",
        }
    if kind == "perspective":
        return {
            "topic": "",          # 예: 일하는 원칙, 직무에 끌린 이유, 강점/약점, 입사 후 방향
            "stance": "",         # 핵심 주장 1문장
            "story": "",          # 그렇게 생각하게 된 내 경험 근거
            "future": "",         # 일할 때 어떻게 적용할지
        }
    return {
        "caption": "",
        "link_url": "",
        "related_note": "",
    }


def _safe_json_loads(raw, fallback):
    if not raw:
        return copy.deepcopy(fallback)
    try:
        v = json.loads(raw)
        return v
    except (TypeError, ValueError):
        return copy.deepcopy(fallback)
