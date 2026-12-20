#!/usr/bin/env python3
"""커리어 스튜디오 v3 단일 SQLite 데이터베이스 (career_db/career.db).

설계 원칙:
1. 모든 DB 폴더·파일·첨부 저장 이름은 영문 ASCII 슬러그/ID만 사용해 한글 경로·NFD/NFC 크래시를 원천 차단한다.
   (사용자가 보는 한글 제목·원본 파일명은 SQLite UTF-8 NFC 텍스트로 보존한다.)
2. 테이블은 딱 5개: settings, sources(내 소스 DB 4종), targets(기업·공고 대시보드), outputs(자소서/이력서/포트폴리오), chats.
3. 최초 1회 기존 경험/(P*.json, me.json, views.json, 증빙/)을 원본 손상 없이 새 DB로 복사 이관한다.
"""
import contextlib
import copy
import datetime
import json
import os
import pathlib
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[2]
_TOOLS_DIR = ROOT / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
import vault  # noqa: E402
JOB_GROUP_DICT_PATH = ROOT / "방법" / "사전" / "직무군.json"
EXP_FORM_PATH = ROOT / "방법" / "양식" / "경험.json"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
DB_LOCK_TIMEOUT_SEC = 5.0
SCHEMA_VERSION = 2


class SchemaMigrationError(sqlite3.DatabaseError):
    """DB 스키마 판 이관이 실패했거나 더 새 판의 DB를 열려 할 때."""


def is_db_locked_error(exc: BaseException) -> bool:
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def is_db_readonly_error(exc: BaseException) -> bool:
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    return "readonly" in str(exc).lower()


def default_root(engine=ROOT, env=None) -> pathlib.Path:
    """스튜디오 자료(career_db/)의 기본 뿌리.

    - 설치본 · 나눠 준 묶음(installed.toml 이 있는 엔진): tools/vault.py 의 내 자료 폴더(기본 ~/Documents/자소서 금고).
    - git 으로 받은 작업 폴더(주인의 폴더):
      1) 환경 변수 JASO_VAULT 를 주면 그 금고.
      2) 엔진 폴더에 금고자리.json 이 있고 유효한 금고를 가리킬 때:
         엔진 폴더 안에 이미 career_db/career.db 가 있고 금고에는 아직 career_db/career.db 가 없다면
         주인의 기존 DB 가 빈 DB 로 바뀌지 않도록 엔진 폴더를 그대로 유지한다.
         그 밖(금고에 이미 career_db/career.db 가 있거나 엔진에 DB 가 없음)에는 금고를 쓴다.
      3) 금고를 정하지 않았으면 지금과 똑같이 엔진 폴더 자체(eng).
    """
    eng = pathlib.Path(engine).resolve()
    if vault.is_installed(eng):
        return vault.root(eng, env=env)
    w = vault.where(eng, env=env)
    if w["from"] == "env":
        return vault.root(eng, env=env)
    if w["from"] == "pointer":
        vroot = vault.root(eng, env=env)
        eng_db = eng / "career_db" / "career.db"
        vault_db = vroot / "career_db" / "career.db"
        if eng_db.is_file() and not vault_db.is_file():
            return eng
        return vroot
    return eng

VALID_KINDS = ("experience", "credential", "perspective", "artifact")
VALID_STATUS = ("draft", "confirmed")
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
SAFE_STORED_RE = re.compile(r"^[A-Za-z0-9_.-]{3,60}$")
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


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def now_iso() -> str:
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def today_str() -> str:
    return datetime.date.today().isoformat()


def new_id(prefix: str) -> str:
    return "%s_%s" % (prefix, secrets.token_hex(6))


def _load_job_dict() -> dict:
    try:
        return json.loads(JOB_GROUP_DICT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"groups": [], "default": "기타", "rules": []}


def get_number_schema() -> dict:
    """방법/양식/경험.json 의 episode.number 정의를 그대로 읽어 돌려준다(값과 규칙의 하나뿐인 자리)."""
    raw = json.loads(EXP_FORM_PATH.read_text(encoding="utf-8"))
    num_spec = (raw.get("episode") or {}).get("number") or {}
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


def list_job_groups() -> list:
    d = _load_job_dict()
    return [
        {"name": g.get("name", ""), "meaning": g.get("meaning", "")}
        for g in (d.get("groups") or [])
        if g.get("name")
    ]


def classify_job_group(text: str) -> str:
    blob = (text or "").strip()
    if not blob:
        return ""
    d = _load_job_dict()
    for rule in d.get("rules") or []:
        grp = rule.get("group") or ""
        for pat in rule.get("patterns") or []:
            try:
                if re.search(pat, blob, re.I):
                    return grp
            except re.error:
                continue
    return d.get("default") or "기타"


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


_VALID_AI_EFFORTS = {
    "claude": ("", "low", "medium", "high", "xhigh", "max"),
    "codex": ("", "low", "medium", "high"),
    "gemini": ("", "low", "medium", "high", "xhigh", "max"),
}
_SAFE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}$")


def _clean_ai_model(val) -> str:
    s = str(val or "").strip()
    if not s or not _SAFE_MODEL_RE.match(s):
        return ""
    return s


VALID_FONT_SIZES = (13, 15, 17)
DEFAULT_FONT_SIZE = 15


def normalize_font_size(raw) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_FONT_SIZE
    return n if n in VALID_FONT_SIZES else DEFAULT_FONT_SIZE


def default_settings() -> dict:
    return {
        "agent": "claude",
        "theme": "system",   # paper | tomoshibi | system
        "font_size": DEFAULT_FONT_SIZE,
        "dart_api_key": "",
        "ai_options": {
            "claude": {"model": "", "effort": ""},
            "codex": {"model": "", "effort": ""},
            "gemini": {"model": "", "effort": ""},
        },
        "last_used_models": {
            "claude": "",
            "codex": "",
            "gemini": "",
        },
        "profile": {
            "name": "",
            "role": "",
            "contact": "",
            "link": "",
        },
        "career_pivot": {
            "current_role": "",
            "target_role": "",
        },
    }


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    org TEXT NOT NULL DEFAULT '',
    period TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    blocks_json TEXT NOT NULL DEFAULT '{}',
    numbers_json TEXT NOT NULL DEFAULT '[]',
    legacy_result_metric TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    origin_ref TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sources_kind ON sources(kind);
CREATE INDEX IF NOT EXISTS idx_sources_updated ON sources(updated_at DESC);

CREATE TABLE IF NOT EXISTS targets (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    job_group TEXT NOT NULL DEFAULT '',
    deadline TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    posting_text TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '준비중',
    intel_json TEXT,
    collected_json TEXT,
    linked_source_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_targets_updated ON targets(updated_at DESC);

CREATE TABLE IF NOT EXISTS outputs (
    id TEXT PRIMARY KEY,
    target_id TEXT NOT NULL REFERENCES targets(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    limit_chars INTEGER,
    count_rule TEXT NOT NULL DEFAULT '공백 포함',
    content_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outputs_target ON outputs(target_id, kind, sort_order);

CREATE TABLE IF NOT EXISTS chats (
    scope_key TEXT PRIMARY KEY,
    agent TEXT,
    cli_session_id TEXT,
    messages_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS corpus_rlhf (
    item_key TEXT PRIMARY KEY,
    rating TEXT NOT NULL DEFAULT '',
    highlights_json TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_corpus_rlhf_rating ON corpus_rlhf(rating);

CREATE TABLE IF NOT EXISTS draft_rlhf (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL DEFAULT '',
    output_id TEXT NOT NULL DEFAULT '',
    qtype TEXT NOT NULL DEFAULT '',
    polarity TEXT NOT NULL DEFAULT '',
    sentence_text TEXT NOT NULL DEFAULT '',
    reason_tag TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    chosen_style TEXT NOT NULL DEFAULT '',
    rejected_style TEXT NOT NULL DEFAULT '',
    chosen_excerpt TEXT NOT NULL DEFAULT '',
    rejected_excerpt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_draft_rlhf_created ON draft_rlhf(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_draft_rlhf_output ON draft_rlhf(output_id);
"""


def _safe_json_loads(raw, fallback):
    if not raw:
        return copy.deepcopy(fallback)
    try:
        v = json.loads(raw)
        return v
    except (TypeError, ValueError):
        return copy.deepcopy(fallback)


def _clean_export_note(text: str) -> str:
    """이관 메모에 섞여 있는 내부 확인 문구를 서류 자동 조립 텍스트에서 걷어낸다."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = re.sub(r"\s*\((?:이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|확인 필요[^)]*)\)\.?", "", s)
    return s.strip()


def _clip_phrase(text: str, limit: int) -> str:
    """단어·문장 중간에서 어색하게 잘리지 않도록 공백 경계에 맞춰 자연스럽게 줄인다."""
    s = str(text or "").strip()
    if len(s) <= limit:
        return s
    cut = s[: max(1, limit - 1)].rstrip()
    sp = cut.rfind(" ")
    if sp >= int(limit * 0.6):
        cut = cut[:sp].rstrip(" ,·;:-")
    return cut + "…"


class CareerDB:
    """단일 영문 경로(career_db/career.db) SQLite 저장소."""

    def __init__(self, root=None, auto_migrate: bool = True, lock_timeout: float = None):
        self.root = pathlib.Path(root).resolve() if root else default_root()
        self.db_dir = self.root / "career_db"
        self.files_dir = self.db_dir / "files"
        self.raw_intel_dir = self.db_dir / "raw_intel"
        self.cache_dir = self.db_dir / "cache"
        self.sessions_dir = self.db_dir / "sessions"
        self.trash_dir = self.db_dir / nfc("휴지통")
        for d in (self.db_dir, self.files_dir, self.raw_intel_dir, self.cache_dir, self.sessions_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.db_path = self.db_dir / "career.db"
        self._lock_timeout = max(0.2, float(DB_LOCK_TIMEOUT_SEC if lock_timeout is None else lock_timeout))
        self.last_migration_backup = None
        self._lock = threading.RLock()
        self._transaction_local = threading.local()
        self._init_schema()
        if auto_migrate:
            self.migrate_legacy_if_needed()

    def _raw_connect(self, isolation_level="DEFERRED") -> sqlite3.Connection:
        timeout_sec = max(0.2, float(getattr(self, "_lock_timeout", DB_LOCK_TIMEOUT_SEC)))
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=timeout_sec,
            check_same_thread=False,
            isolation_level=isolation_level,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = %d;" % int(timeout_sec * 1000))
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextlib.contextmanager
    def _connect(self):
        active = getattr(self._transaction_local, "connection", None)
        if active is not None:
            yield active
            return
        conn = self._raw_connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextlib.contextmanager
    def _write_transaction(self):
        """여러 DB 읽기·쓰기를 한 번에 확정한다. 이미 시작한 작업 안에서는 같은 연결을 쓴다."""
        with self._lock:
            if getattr(self._transaction_local, "connection", None) is not None:
                yield
                return
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                self._transaction_local.connection = conn
                try:
                    yield
                finally:
                    del self._transaction_local.connection

    @staticmethod
    def _ddl_statements() -> list:
        out = []
        for raw in SCHEMA_SQL.split(";"):
            stmt = raw.strip()
            if not stmt:
                continue
            if stmt.upper().startswith("PRAGMA "):
                continue
            out.append(stmt)
        return out

    def _backup_db_before_migration(self, from_ver: int, to_ver: int) -> pathlib.Path:
        """스키마 이관 전에 SQLite 온라인 백업 API 로 career_db/휴지통/ 아래에 사본을 남긴다."""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bundle = self.trash_dir / ("%s_schema_v%d_to_v%d_%s" % (stamp, from_ver, to_ver, secrets.token_hex(3)))
        bundle.mkdir(parents=True, exist_ok=True)
        dest = bundle / "career.db"
        src_conn = self._raw_connect()
        dst_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        return dest

    def _mig_v1_numbers_json(self, conn: sqlite3.Connection) -> None:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(sources)").fetchall()}
        if "numbers_json" not in cols:
            conn.execute("ALTER TABLE sources ADD COLUMN numbers_json TEXT NOT NULL DEFAULT '[]'")

    def _mig_v2_legacy_result_metric(self, conn: sqlite3.Connection) -> None:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(sources)").fetchall()}
        if "legacy_result_metric" not in cols:
            conn.execute("ALTER TABLE sources ADD COLUMN legacy_result_metric TEXT NOT NULL DEFAULT ''")
        self._migrate_result_metric_blocks(conn)

    @classmethod
    def _schema_migrations(cls) -> tuple:
        return (
            (1, "sources.numbers_json 추가", cls._mig_v1_numbers_json),
            (2, "sources.legacy_result_metric 추가 및 result_metric 무손실 이관", cls._mig_v2_legacy_result_metric),
        )

    def _init_schema(self) -> None:
        with self._lock:
            self.last_migration_backup = None
            ddl = self._ddl_statements()
            conn = self._raw_connect(isolation_level=None)
            try:
                cur_ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
                existing_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                }
            finally:
                conn.close()

            if cur_ver > SCHEMA_VERSION:
                raise SchemaMigrationError(
                    "이 자료 파일(v%d)은 더 새 판의 커리어 스튜디오에서 만들었어요(지금 프로그램은 v%d까지 읽어요). 프로그램을 최신 판으로 올려 주세요."
                    % (cur_ver, SCHEMA_VERSION)
                )

            if not existing_tables and cur_ver == 0:
                conn = self._raw_connect(isolation_level=None)
                try:
                    conn.execute("PRAGMA journal_mode = WAL;")
                    conn.execute("BEGIN IMMEDIATE")
                    for stmt in ddl:
                        conn.execute(stmt)
                    conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
                    conn.execute("COMMIT")
                except Exception:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
                finally:
                    conn.close()
                return

            if cur_ver == SCHEMA_VERSION:
                conn = self._raw_connect(isolation_level=None)
                try:
                    conn.execute("PRAGMA journal_mode = WAL;")
                    conn.execute("BEGIN IMMEDIATE")
                    for stmt in ddl:
                        conn.execute(stmt)
                    self._migrate_result_metric_blocks(conn)
                    conn.execute("COMMIT")
                except Exception:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
                finally:
                    conn.close()
                return

            # 기존 DB(cur_ver < SCHEMA_VERSION): 반드시 온라인 백업 뒤 원자적으로 이관한다
            backup_path = self._backup_db_before_migration(cur_ver, SCHEMA_VERSION)
            conn = self._raw_connect(isolation_level=None)
            try:
                conn.execute("BEGIN IMMEDIATE")
                for stmt in ddl:
                    conn.execute(stmt)
                for ver, _desc, mig_fn in self._schema_migrations():
                    if ver > cur_ver:
                        mig_fn(self, conn)
                conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
                conn.execute("COMMIT")
                conn.execute("PRAGMA journal_mode = WAL;")
                self.last_migration_backup = backup_path
            except Exception as e:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise SchemaMigrationError(
                    "자료 구조(v%d → v%d)를 옮기다 오류가 났어요. 원래 DB는 건드리지 않았고, 사본을 %s에 남겨 두었어요. (%s)"
                    % (cur_ver, SCHEMA_VERSION, backup_path.as_posix(), e)
                ) from e
            finally:
                conn.close()

    def _migrate_result_metric_blocks(self, conn: sqlite3.Connection) -> int:
        """경험 카드의 옛 '수치 변화'(result_metric) 글을 '바뀐 모습(글)'(result_qual)로 한 글자도 잃지 않고 옮기고 원본을 남긴다."""
        rows = conn.execute(
            "SELECT id, blocks_json, legacy_result_metric FROM sources WHERE kind = 'experience'"
        ).fetchall()
        migrated = 0
        for r in rows:
            if (r["legacy_result_metric"] or "").strip():
                continue
            blocks = _safe_json_loads(r["blocks_json"], {})
            if not isinstance(blocks, dict):
                continue
            orig_metric = str(blocks.get("result_metric") or "").strip()
            if not orig_metric:
                continue
            orig_qual = str(blocks.get("result_qual") or "").strip()
            if not orig_qual:
                merged_qual = orig_metric
            elif orig_metric in orig_qual:
                merged_qual = orig_qual
            else:
                merged_qual = orig_qual + "\n" + orig_metric
            blocks["result_qual"] = merged_qual
            blocks["result_metric"] = ""
            conn.execute(
                "UPDATE sources SET blocks_json = ?, legacy_result_metric = ? WHERE id = ?",
                (json.dumps(blocks, ensure_ascii=False), orig_metric, r["id"]),
            )
            migrated += 1
        return migrated

    def session_workdir(self, scope_key: str) -> pathlib.Path:
        slug = re.sub(r"[^A-Za-z0-9_-]", "_", scope_key)[:48] or "sess"
        p = self.sessions_dir / slug
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _archive_to_trash(self, kind: str, item_id: str, payload: dict, copy_paths=None) -> pathlib.Path:
        """지우기 전에 DB 줄(JSON)과 관련 파일을 career_db/휴지통/ 아래 한 묶음으로 남긴다."""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(item_id or ""))[:40] or "item"
        bundle = self.trash_dir / ("%s_%s_%s_%s" % (stamp, kind, safe_id, secrets.token_hex(3)))
        staging = bundle.with_name(bundle.name + ".part")
        staging.mkdir(parents=True)
        try:
            meta = {"kind": kind, "id": item_id, "deleted_at": now_iso()}
            meta.update(payload)
            if copy_paths:
                fdir = staging / "files"
                for src in copy_paths:
                    sp = pathlib.Path(src)
                    if sp.is_dir():
                        shutil.copytree(sp, fdir, dirs_exist_ok=True)
                    elif sp.is_file():
                        fdir.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(sp, fdir / sp.name)
            (staging / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staging.rename(bundle)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return bundle

    # ---------------------------------------------------------------- 휴지통 읽기 · 되살리기 (L-154)

    def _resolve_trash_bundle(self, bundle_id: str) -> tuple:
        bid = str(bundle_id or "").strip()
        if not bid or ".." in bid or "/" in bid or "\\" in bid or bid.endswith(".part") or not SAFE_BUNDLE_RE.fullmatch(bid):
            raise ValueError("올바르지 않은 휴지통 번호예요.")
        trash_root = self.trash_dir.resolve()
        bdir = (trash_root / bid).resolve()
        try:
            bdir.relative_to(trash_root)
        except ValueError:
            raise ValueError("올바르지 않은 휴지통 경로예요.")
        meta_path = bdir / "meta.json"
        if not meta_path.is_file():
            raise KeyError("휴지통에서 해당 자료를 찾을 수 없어요.")
        return bdir, meta_path

    def _restored_bundle_ids(self) -> set:
        with self._connect() as conn:
            rows = conn.execute("SELECT key FROM settings WHERE key LIKE 'trash-restore:%'").fetchall()
        return {row["key"].split(":", 1)[1] for row in rows}

    def _mark_bundle_restored(self, bundle_id: str, restored_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value_json) VALUES(?, ?)",
                ("trash-restore:" + bundle_id, json.dumps({"restored_id": restored_id, "restored_at": now_iso()})),
            )

    def _mirror_bundle_restored(self, bundle_id: str, restored_id: str) -> None:
        """DB 확정 뒤 이전 코드가 읽는 휴지통 표시도 갱신한다."""
        try:
            _, meta_path = self._resolve_trash_bundle(bundle_id)
            staging = meta_path.with_name("meta.json.part")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta.update(restored_at=now_iso(), restored_id=restored_id)
            staging.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staging.replace(meta_path)
        except (OSError, ValueError, KeyError):
            # DB 안의 복원 표시가 먼저 확정되어 이미 되살린 자료는 중복 복구하지 않는다.
            pass

    def list_trash(self) -> list:
        """career_db/휴지통/ 에 남아 있는 지운 소스 · 지원할 곳 · 서류 목록을 최신순으로 돌려준다."""
        if not self.trash_dir.is_dir():
            return []
        source_kind_labels = {
            "experience": "경험 · 프로젝트",
            "credential": "이력 · 자격",
            "perspective": "내 관점 · 생각",
            "artifact": "증빙 · 자료",
        }
        output_kind_labels = {
            "cover": "자소서 문항",
            "resume": "맞춤 이력서",
            "portfolio": "16:9 포트폴리오",
        }
        with self._lock:
            restored_bundles = self._restored_bundle_ids()
            live_targets = {t["id"]: t["company"] for t in self.list_targets()}
            trashed_targets = {}
            raw_entries = []
            for bdir in sorted(self.trash_dir.iterdir(), reverse=True):
                if not bdir.is_dir() or bdir.name.endswith(".part"):
                    continue
                mp = bdir / "meta.json"
                if not mp.is_file():
                    continue
                try:
                    meta = json.loads(mp.read_text(encoding="utf-8"))
                except Exception:
                    continue
                kind = str(meta.get("kind") or "")
                if kind not in ("source", "target", "output"):
                    continue
                if meta.get("restored_at") or bdir.name in restored_bundles:
                    continue
                if kind == "target" and isinstance(meta.get("target"), dict):
                    tid = str(meta["target"].get("id") or meta.get("id") or "")
                    if tid:
                        trashed_targets[tid] = str(meta["target"].get("company") or "")
                raw_entries.append((bdir.name, meta))

        items = []
        for bid, meta in raw_entries:
            kind = str(meta.get("kind") or "")
            deleted_at = str(meta.get("deleted_at") or "")
            orig_id = str(meta.get("id") or "")
            if kind == "source":
                src = meta.get("source") if isinstance(meta.get("source"), dict) else {}
                sk = str(src.get("kind") or "experience")
                title = str(src.get("title") or "").strip() or "이름 없는 경험"
                sub_parts = [p for p in (src.get("org"), src.get("period")) if str(p or "").strip()]
                att_cnt = len(src.get("attachments") or [])
                if att_cnt:
                    sub_parts.append("첨부 %d개" % att_cnt)
                items.append({
                    "bundle_id": bid,
                    "kind": "source",
                    "kind_label": source_kind_labels.get(sk, "경험"),
                    "original_id": orig_id,
                    "title": title,
                    "subtitle": " · ".join(sub_parts),
                    "deleted_at": deleted_at,
                })
            elif kind == "target":
                tgt = meta.get("target") if isinstance(meta.get("target"), dict) else {}
                outs = meta.get("outputs") if isinstance(meta.get("outputs"), list) else []
                co = str(tgt.get("company") or "").strip() or "이름 없는 지원할 곳"
                rl = str(tgt.get("role") or "").strip()
                title = ("%s · %s" % (co, rl)) if rl else co
                cov_cnt = sum(1 for o in outs if isinstance(o, dict) and o.get("kind") == "cover")
                sub_parts = ["문항 %d개" % cov_cnt, "서류 %d건" % len(outs)]
                if str(tgt.get("deadline") or "").strip():
                    sub_parts.append("마감 %s" % tgt["deadline"])
                items.append({
                    "bundle_id": bid,
                    "kind": "target",
                    "kind_label": "지원할 곳",
                    "original_id": orig_id,
                    "title": title,
                    "subtitle": " · ".join(sub_parts),
                    "deleted_at": deleted_at,
                })
            elif kind == "output":
                out = meta.get("output") if isinstance(meta.get("output"), dict) else {}
                okind = str(out.get("kind") or "cover")
                raw_t = str(out.get("title") or "").strip()
                title = raw_t if raw_t and raw_t not in ("새 항목", "새 문항") else "제목 없는 문항"
                parent_tid = str(out.get("target_id") or "")
                parent_missing = parent_tid not in live_targets
                parent_name = live_targets.get(parent_tid) or trashed_targets.get(parent_tid) or ""
                content = out.get("content") if isinstance(out.get("content"), dict) else {}
                sub_parts = []
                if parent_name:
                    sub_parts.append(parent_name + (" (휴지통에 있음)" if parent_missing else ""))
                elif parent_missing:
                    sub_parts.append("지원할 곳이 지워져 있어요")
                if okind == "cover":
                    txt_len = len(str(content.get("text") or ""))
                    sub_parts.append("%d자" % txt_len)
                items.append({
                    "bundle_id": bid,
                    "kind": "output",
                    "kind_label": output_kind_labels.get(okind, "서류"),
                    "original_id": orig_id,
                    "title": title,
                    "subtitle": " · ".join(sub_parts),
                    "deleted_at": deleted_at,
                    "parent_target_id": parent_tid,
                    "parent_missing": parent_missing,
                })

        items.sort(key=lambda x: (x.get("deleted_at") or "", x.get("bundle_id") or ""), reverse=True)
        return items

    def _restore_archived_chat(self, conn, chat, scope_key: str, ref_changes: dict, now: str) -> None:
        if not isinstance(chat, dict) or not chat.get("messages"):
            return
        messages = copy.deepcopy(chat["messages"])
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            for patch in msg.get("patches") or []:
                ref = patch.get("target_ref") if isinstance(patch, dict) else None
                if not isinstance(ref, dict):
                    continue
                for key, (old_id, new_id) in ref_changes.items():
                    if ref.get(key) == old_id:
                        ref[key] = new_id
        conn.execute(
            "INSERT OR IGNORE INTO chats(scope_key, agent, cli_session_id, messages_json, updated_at) VALUES(?, ?, ?, ?, ?)",
            (scope_key, chat.get("agent"), chat.get("cli_session_id"),
             json.dumps(messages, ensure_ascii=False), str(chat.get("updated_at") or now)),
        )

    def restore_trash(self, bundle_id: str) -> dict:
        """휴지통의 소스 · 지원할 곳 · 서류를 DB와 파일로 되살린다. 같은 번호가 이미 있으면 새 번호로 배정한다."""
        with self._lock:
            result = self._restore_trash(bundle_id)
            self._mirror_bundle_restored(bundle_id, result["id"])
            return result

    def _restore_trash(self, bundle_id: str) -> dict:
        import conflict as v3_conflict
        with self._write_transaction():
            bdir, meta_path = self._resolve_trash_bundle(bundle_id)
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                raise ValueError("휴지통 파일을 읽지 못했어요.")

            if meta.get("restored_at") or bdir.name in self._restored_bundle_ids():
                raise TrashAlreadyRestoredError("이미 되살린 자료예요.")

            kind = str(meta.get("kind") or "")
            if kind not in ("source", "target", "output"):
                raise ValueError("되살릴 수 없는 휴지통 항목이에요.")

            now = now_iso()
            files_backup = bdir / "files"

            if kind == "source":
                src = meta.get("source")
                if not isinstance(src, dict):
                    raise ValueError("되살릴 경험 내용이 비어 있어요.")
                orig_id = str(src.get("id") or meta.get("id") or "")
                can_reuse = bool(orig_id and SAFE_ID_RE.fullmatch(orig_id) and self.get_source(orig_id) is None)
                restored_id = orig_id if can_reuse else new_id("src")
                reassigned = restored_id != orig_id

                sk = src.get("kind") if src.get("kind") in VALID_KINDS else "experience"
                st = src.get("status") if src.get("status") in VALID_STATUS else "draft"
                blocks = default_blocks(sk)
                if isinstance(src.get("blocks"), dict):
                    for k, v in src["blocks"].items():
                        if v is not None:
                            blocks[k] = nfc(str(v))
                numbers = normalize_numbers(src.get("numbers") or [])
                tags = list(dict.fromkeys(nfc(str(t)).strip() for t in (src.get("tags") or []) if str(t).strip()))[:60]
                atts = copy.deepcopy(src.get("attachments") or [])
                if reassigned:
                    for a in atts:
                        if isinstance(a, dict) and a.get("stored"):
                            a["url"] = "/api/v3/files/%s/%s" % (restored_id, a["stored"])

                with self._connect() as conn:
                    conn.execute(
                        "INSERT INTO sources(id, kind, title, org, period, status, blocks_json, numbers_json, tags_json, attachments_json, origin_ref, created_at, updated_at) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            restored_id,
                            sk,
                            nfc(str(src.get("title") or "")).strip() or "새 경험",
                            nfc(str(src.get("org") or "")).strip(),
                            nfc(str(src.get("period") or "")).strip(),
                            st,
                            json.dumps(blocks, ensure_ascii=False),
                            json.dumps(numbers, ensure_ascii=False),
                            json.dumps(tags, ensure_ascii=False),
                            json.dumps(atts, ensure_ascii=False),
                            nfc(str(src.get("origin_ref") or "")).strip(),
                            str(src.get("created_at") or now),
                            v3_conflict.next_updated_at(src.get("updated_at") or ""),
                        ),
                    )
                    self._restore_archived_chat(
                        conn, meta.get("chat"), "source:" + restored_id,
                        {"source_id": (orig_id, restored_id)}, now,
                    )

                if files_backup.is_dir():
                    dest_dir = _safe_child_dir(self.files_dir, restored_id)
                    shutil.copytree(files_backup, dest_dir, dirs_exist_ok=True)

                self._mark_bundle_restored(bdir.name, restored_id)
                return {
                    "restored": True,
                    "kind": "source",
                    "id": restored_id,
                    "original_id": orig_id,
                    "reassigned": reassigned,
                    "item": self.get_source(restored_id),
                }

            if kind == "target":
                tgt = meta.get("target")
                if not isinstance(tgt, dict):
                    raise ValueError("되살릴 지원할 곳 내용이 비어 있어요.")
                outs = meta.get("outputs") if isinstance(meta.get("outputs"), list) else []
                chats = meta.get("chats") if isinstance(meta.get("chats"), list) else []

                orig_tid = str(tgt.get("id") or meta.get("id") or "")
                can_reuse_t = bool(orig_tid and SAFE_ID_RE.fullmatch(orig_tid) and self.get_target_detail(orig_tid) is None)
                restored_tid = orig_tid if can_reuse_t else new_id("tgt")
                reassigned = restored_tid != orig_tid

                oid_map = {}
                with self._connect() as conn:
                    conn.execute(
                        "INSERT INTO targets(id, company, role, job_group, deadline, url, posting_text, stage, intel_json, collected_json, linked_source_ids_json, created_at, updated_at) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            restored_tid,
                            nfc(str(tgt.get("company") or "")).strip() or "새 기업",
                            nfc(str(tgt.get("role") or "")).strip(),
                            nfc(str(tgt.get("job_group") or "")).strip(),
                            nfc(str(tgt.get("deadline") or "")).strip(),
                            str(tgt.get("url") or "").strip(),
                            nfc(str(tgt.get("posting_text") or "")),
                            str(tgt.get("stage") or "준비중"),
                            json.dumps(tgt["intel"], ensure_ascii=False) if tgt.get("intel") is not None else None,
                            json.dumps(tgt["collected"], ensure_ascii=False) if tgt.get("collected") is not None else None,
                            json.dumps(tgt.get("linked_source_ids") or [], ensure_ascii=False),
                            str(tgt.get("created_at") or now),
                            v3_conflict.next_updated_at(tgt.get("updated_at") or ""),
                        ),
                    )
                    for o in outs:
                        if not isinstance(o, dict):
                            continue
                        orig_oid = str(o.get("id") or "")
                        exists_o = conn.execute("SELECT 1 FROM outputs WHERE id = ?", (orig_oid,)).fetchone() if orig_oid else None
                        new_oid = orig_oid if (orig_oid and SAFE_ID_RE.fullmatch(orig_oid) and not exists_o) else new_id("out")
                        if orig_oid:
                            oid_map[orig_oid] = new_oid
                        conn.execute(
                            "INSERT INTO outputs(id, target_id, kind, sort_order, title, limit_chars, count_rule, content_json, updated_at) "
                            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                new_oid,
                                restored_tid,
                                str(o.get("kind") or "cover"),
                                int(o.get("sort_order") or 0),
                                nfc(str(o.get("title") or "")).strip() or "새 항목",
                                int(o["limit_chars"]) if o.get("limit_chars") else None,
                                str(o.get("count_rule") or "공백 포함"),
                                json.dumps(o.get("content") or {}, ensure_ascii=False),
                                v3_conflict.next_updated_at(o.get("updated_at") or ""),
                            ),
                        )
                    for ch in chats:
                        if not isinstance(ch, dict):
                            continue
                        prefix = "target:" + orig_tid + ":"
                        old_sk = str(ch.get("scope_key") or "")
                        if not old_sk.startswith(prefix):
                            continue
                        tail = old_sk[len(prefix):]
                        new_tail = oid_map.get(tail, tail)
                        self._restore_archived_chat(
                            conn, ch, "target:%s:%s" % (restored_tid, new_tail),
                            {"target_id": (orig_tid, restored_tid), "output_id": (tail, new_tail)}, now,
                        )

                if files_backup.is_dir():
                    rdir = _safe_child_dir(self.raw_intel_dir, restored_tid)
                    shutil.copytree(files_backup, rdir, dirs_exist_ok=True)

                self._mark_bundle_restored(bdir.name, restored_tid)
                return {
                    "restored": True,
                    "kind": "target",
                    "id": restored_tid,
                    "original_id": orig_tid,
                    "reassigned": reassigned,
                    "item": self.get_target_detail(restored_tid),
                }

            # kind == "output"
            out = meta.get("output")
            if not isinstance(out, dict):
                raise ValueError("되살릴 서류 내용이 비어 있어요.")
            parent_tid = str(out.get("target_id") or "")
            if not parent_tid or not self.get_target_detail(parent_tid):
                raise TrashParentMissingError("이 서류가 속한 지원할 곳이 지금 없어요. 휴지통에서 지원할 곳을 먼저 되살려 주세요.")

            orig_oid = str(out.get("id") or meta.get("id") or "")
            can_reuse_o = bool(orig_oid and SAFE_ID_RE.fullmatch(orig_oid) and self.get_output(orig_oid) is None)
            restored_oid = orig_oid if can_reuse_o else new_id("out")
            reassigned = restored_oid != orig_oid
            okind = str(out.get("kind") or "cover")

            with self._connect() as conn:
                raw_ord = out.get("sort_order")
                if isinstance(raw_ord, int):
                    sort_order = raw_ord
                else:
                    row = conn.execute(
                        "SELECT MAX(sort_order) FROM outputs WHERE target_id = ? AND kind = ?",
                        (parent_tid, okind),
                    ).fetchone()
                    sort_order = int(row[0] or 0) + 1
                conn.execute(
                    "INSERT INTO outputs(id, target_id, kind, sort_order, title, limit_chars, count_rule, content_json, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        restored_oid,
                        parent_tid,
                        okind,
                        sort_order,
                        nfc(str(out.get("title") or "")).strip() or "새 항목",
                        int(out["limit_chars"]) if out.get("limit_chars") else None,
                        str(out.get("count_rule") or "공백 포함"),
                        json.dumps(out.get("content") or {}, ensure_ascii=False),
                        v3_conflict.next_updated_at(out.get("updated_at") or ""),
                    ),
                )

                self._restore_archived_chat(
                    conn, meta.get("chat"), "target:%s:%s" % (parent_tid, restored_oid),
                    {"output_id": (orig_oid, restored_oid)}, now,
                )

            self._mark_bundle_restored(bdir.name, restored_oid)
            return {
                "restored": True,
                "kind": "output",
                "id": restored_oid,
                "original_id": orig_oid,
                "reassigned": reassigned,
                "target_id": parent_tid,
                "item": self.get_output(restored_oid),
            }

    # ---------------------------------------------------------------- 설정

    def get_settings(self) -> dict:
        base = default_settings()
        with self._connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = 'app'").fetchone()
        if row:
            got = _safe_json_loads(row["value_json"], {})
            for k in ("agent", "theme", "dart_api_key"):
                if k in got and got[k] is not None:
                    base[k] = got[k]
            if "font_size" in got and got["font_size"] is not None:
                base["font_size"] = normalize_font_size(got["font_size"])
            if isinstance(got.get("ai_options"), dict):
                for aid in ("claude", "codex", "gemini"):
                    aopt = got["ai_options"].get(aid)
                    if isinstance(aopt, dict):
                        base["ai_options"][aid]["model"] = _clean_ai_model(aopt.get("model"))
                        eff = str(aopt.get("effort") or "").strip()
                        base["ai_options"][aid]["effort"] = eff if eff in _VALID_AI_EFFORTS[aid] else ""
            if isinstance(got.get("last_used_models"), dict):
                for aid in ("claude", "codex", "gemini"):
                    lm = str(got["last_used_models"].get(aid) or "").strip()
                    if lm:
                        base["last_used_models"][aid] = lm[:120]
            if isinstance(got.get("profile"), dict):
                base["profile"].update({k: str(v or "") for k, v in got["profile"].items()})
            # 직무 전환 설정(L-158): 기존 DB에 저장된 career_pivot 또는 레거시 키가 있으면 손실 없이 읽는다
            raw_cp = got.get("career_pivot")
            if isinstance(raw_cp, dict):
                base["career_pivot"]["current_role"] = str(raw_cp.get("current_role") or "").strip()[:120]
                base["career_pivot"]["target_role"] = str(raw_cp.get("target_role") or "").strip()[:120]
            else:
                prof_raw = got.get("profile") if isinstance(got.get("profile"), dict) else {}
                leg_cur = str(got.get("current_role") or prof_raw.get("current_role") or "").strip()[:120]
                leg_tgt = str(got.get("target_role") or prof_raw.get("target_role") or "").strip()[:120]
                if leg_cur or leg_tgt:
                    base["career_pivot"]["current_role"] = leg_cur
                    base["career_pivot"]["target_role"] = leg_tgt
        if base["theme"] not in ("paper", "tomoshibi", "system"):
            if base["theme"] == "dark":
                base["theme"] = "tomoshibi"
            elif base["theme"] == "light":
                base["theme"] = "paper"
            else:
                base["theme"] = "system"
        return base

    def save_settings(self, patch: dict) -> dict:
        with self._lock:
            cur = self.get_settings()
            for k in ("agent", "theme"):
                if k in patch:
                    cur[k] = str(patch[k] or "")
            if "font_size" in patch and patch["font_size"] is not None:
                cur["font_size"] = normalize_font_size(patch["font_size"])
            if patch.get("clear_dart_api_key"):
                cur["dart_api_key"] = ""
            elif "dart_api_key" in patch:
                new_key = str(patch["dart_api_key"] or "").strip()
                if new_key:
                    cur["dart_api_key"] = new_key
            if isinstance(patch.get("ai_options"), dict):
                for aid in ("claude", "codex", "gemini"):
                    aopt = patch["ai_options"].get(aid)
                    if isinstance(aopt, dict):
                        if "model" in aopt:
                            cur["ai_options"][aid]["model"] = _clean_ai_model(aopt.get("model"))
                        if "effort" in aopt:
                            eff = str(aopt.get("effort") or "").strip()
                            cur["ai_options"][aid]["effort"] = eff if eff in _VALID_AI_EFFORTS[aid] else ""
            if isinstance(patch.get("profile"), dict):
                for pk in ("name", "role", "contact", "link"):
                    if pk in patch["profile"]:
                        cur["profile"][pk] = str(patch["profile"][pk] or "")
            if isinstance(patch.get("career_pivot"), dict):
                for ck in ("current_role", "target_role"):
                    if ck in patch["career_pivot"]:
                        cur["career_pivot"][ck] = str(patch["career_pivot"][ck] or "").strip()[:120]
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES('app', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (json.dumps(cur, ensure_ascii=False),),
                )
            return cur

    def record_last_used_model(self, agent_id: str, model_name: str) -> None:
        """실제 AI 응답 이벤트에서 확인된 모델 이름을 스튜디오 설정 DB에만 기록한다."""
        aid = str(agent_id or "").strip()
        m = str(model_name or "").strip()[:120]
        if aid not in ("claude", "codex", "gemini") or not m:
            return
        with self._lock:
            cur = self.get_settings()
            if cur["last_used_models"].get(aid) == m:
                return
            cur["last_used_models"][aid] = m
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES('app', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (json.dumps(cur, ensure_ascii=False),),
                )

    # ---------------------------------------------------------------- 소스 DB (CRUD + 파일 첨부)

    def _row_to_source(self, row: sqlite3.Row) -> dict:
        kind = row["kind"]
        blocks = default_blocks(kind)
        saved_blocks = _safe_json_loads(row["blocks_json"], {})
        if isinstance(saved_blocks, dict):
            blocks.update(saved_blocks)
        keys = row.keys()
        raw_numbers = _safe_json_loads(row["numbers_json"], []) if "numbers_json" in keys else []
        return {
            "id": row["id"],
            "kind": kind,
            "title": row["title"],
            "org": row["org"],
            "period": row["period"],
            "status": row["status"],
            "blocks": blocks,
            "numbers": normalize_numbers(raw_numbers),
            "tags": _safe_json_loads(row["tags_json"], []),
            "attachments": _safe_json_loads(row["attachments_json"], []),
            "origin_ref": row["origin_ref"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_sources(self, kind: str = "") -> list:
        with self._connect() as conn:
            if kind in VALID_KINDS:
                rows = conn.execute(
                    "SELECT * FROM sources WHERE kind = ? ORDER BY updated_at DESC, created_at DESC",
                    (kind,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM sources ORDER BY updated_at DESC, created_at DESC"
                ).fetchall()
        return [self._row_to_source(r) for r in rows]

    def get_source(self, sid: str):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
        return self._row_to_source(row) if row else None

    def create_source(
        self,
        kind: str = "experience",
        title: str = "",
        org: str = "",
        period: str = "",
        status: str = "draft",
        blocks: dict = None,
        tags: list = None,
        attachments: list = None,
        origin_ref: str = "",
        numbers: list = None,
    ) -> dict:
        kind = kind if kind in VALID_KINDS else "experience"
        status = status if status in VALID_STATUS else "draft"
        sid = new_id("src")
        now = now_iso()
        merged_blocks = default_blocks(kind)
        if isinstance(blocks, dict):
            for k, v in blocks.items():
                if v is not None:
                    merged_blocks[k] = str(v)
        clean_numbers = normalize_numbers(numbers) if isinstance(numbers, list) else []
        clean_tags = list(dict.fromkeys(nfc(str(t)).strip() for t in (tags or []) if str(t).strip()))[:60]
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO sources(id, kind, title, org, period, status, blocks_json, numbers_json, tags_json, attachments_json, origin_ref, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        sid, kind, nfc(title).strip() or "새 경험",
                        nfc(org).strip(), nfc(period).strip(), status,
                        json.dumps(merged_blocks, ensure_ascii=False),
                        json.dumps(clean_numbers, ensure_ascii=False),
                        json.dumps(clean_tags, ensure_ascii=False),
                        json.dumps(attachments or [], ensure_ascii=False),
                        nfc(origin_ref).strip(), now, now,
                    ),
                )
        return self.get_source(sid)

    def update_source(self, sid: str, patch: dict, _allow_attachments: bool = False, _replace_blocks: bool = False) -> dict:
        import conflict as v3_conflict
        with self._write_transaction():
            cur = self.get_source(sid)
            if not cur:
                raise KeyError("경험을 찾을 수 없어요: %s" % sid)
            v3_conflict.check_expected_updated_at(cur, patch)
            kind = patch.get("kind") if patch.get("kind") in VALID_KINDS else cur["kind"]
            title = nfc(patch["title"]).strip() if "title" in patch and patch["title"] is not None else cur["title"]
            org = nfc(patch["org"]).strip() if "org" in patch and patch["org"] is not None else cur["org"]
            period = nfc(patch["period"]).strip() if "period" in patch and patch["period"] is not None else cur["period"]
            status = patch.get("status") if patch.get("status") in VALID_STATUS else cur["status"]
            blocks = dict(default_blocks(kind)) if kind != cur["kind"] else {}
            if not _replace_blocks:
                blocks.update(cur["blocks"])
            if isinstance(patch.get("blocks"), dict):
                for k, v in patch["blocks"].items():
                    if v is not None:
                        blocks[k] = nfc(str(v))
            if "numbers" in patch and isinstance(patch.get("numbers"), list):
                numbers = normalize_numbers(patch["numbers"])
            else:
                numbers = cur["numbers"]
            tags = cur["tags"]
            if isinstance(patch.get("tags"), list):
                tags = list(dict.fromkeys(nfc(str(t)).strip() for t in patch["tags"] if str(t).strip()))[:60]
            attachments = patch["attachments"] if (_allow_attachments and isinstance(patch.get("attachments"), list)) else cur["attachments"]
            now = v3_conflict.next_updated_at(cur.get("updated_at") or "")
            with self._connect() as conn:
                conn.execute(
                    "UPDATE sources SET kind=?, title=?, org=?, period=?, status=?, blocks_json=?, numbers_json=?, tags_json=?, attachments_json=?, updated_at=? WHERE id=?",
                    (
                        kind, title or cur["title"], org, period, status,
                        json.dumps(blocks, ensure_ascii=False),
                        json.dumps(numbers, ensure_ascii=False),
                        json.dumps(tags, ensure_ascii=False),
                        json.dumps(attachments, ensure_ascii=False),
                        now, sid,
                    ),
                )
            return self.get_source(sid)

    def cleanup_empty_source(self, sid: str) -> dict:
        """열기만 하고 아무것도 적지 않은 새 소스를 휴지통 사본을 남기고 정리한다."""
        sid = _validate_id(sid, "경험 번호")
        default_titles = {"", "새 경험", "새 이력", "새 관점", "새 자료", "새 소스"}
        with self._lock:
            cur = self.get_source(sid)
            if not cur:
                return {"cleaned": False, "id": sid}
            if cur.get("status") == "confirmed":
                return {"cleaned": False, "id": sid}
            if (cur.get("title") or "").strip() not in default_titles:
                return {"cleaned": False, "id": sid}
            if (cur.get("org") or "").strip() or (cur.get("period") or "").strip():
                return {"cleaned": False, "id": sid}
            if cur.get("numbers") or cur.get("tags") or cur.get("attachments"):
                return {"cleaned": False, "id": sid}
            blocks = cur.get("blocks") or {}
            for bk, bv in blocks.items():
                val = str(bv or "").strip()
                if cur.get("kind") == "credential" and bk == "category" and val == "경력":
                    continue
                if val:
                    return {"cleaned": False, "id": sid}
            chat = self.get_chat("source:" + sid)
            if chat.get("messages"):
                return {"cleaned": False, "id": sid}
            self.delete_source(sid)
            return {"cleaned": True, "id": sid}

    def delete_source(self, sid: str) -> dict:
        sid = _validate_id(sid, "경험 번호")
        att_dir = _safe_child_dir(self.files_dir, sid)
        with self._lock:
            cur = self.get_source(sid)
            chat = self.get_chat("source:" + sid)
            if cur or chat.get("messages") or att_dir.is_dir():
                self._archive_to_trash(
                    "source",
                    sid,
                    {"source": cur, "chat": chat},
                    copy_paths=[att_dir] if att_dir.is_dir() else None,
                )
            with self._connect() as conn:
                conn.execute("DELETE FROM sources WHERE id = ?", (sid,))
                conn.execute("DELETE FROM chats WHERE scope_key = ?", ("source:" + sid,))
            if att_dir.is_dir():
                shutil.rmtree(att_dir, ignore_errors=True)
        return {"deleted": sid}

    def attach_file_to_source(self, sid: str, original_name: str, raw: bytes) -> dict:
        sid = _validate_id(sid, "경험 번호")
        if not raw:
            raise ValueError("비어 있는 파일은 올릴 수 없어요.")
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValueError("파일 크기는 50MB 이하만 올릴 수 있어요.")
        import osutil
        import upload_guard
        orig = osutil.safe_filename_with_ext(original_name or "file.bin", fallback="file.bin", max_len=120)
        ext = re.sub(r"[^A-Za-z0-9.]", "", pathlib.Path(orig).suffix.lower())[:10]
        stored_name = "file_%s%s" % (secrets.token_hex(6), ext)
        dest_dir = _safe_child_dir(self.files_dir, sid)
        dest = dest_dir / stored_name
        is_image = upload_guard.is_valid_image(ext, raw)
        entry = {
            "id": new_id("att"),
            "stored": stored_name,
            "name": orig,
            "size": len(raw),
            "is_image": is_image,
            "url": "/api/v3/files/%s/%s" % (sid, stored_name),
            "added_at": now_iso(),
        }
        try:
            with self._write_transaction():
                cur = self.get_source(sid)
                if not cur:
                    raise KeyError("경험을 찾을 수 없어요.")
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                atts = list(cur["attachments"]) + [entry]
                return self.update_source(sid, {"attachments": atts}, _allow_attachments=True)
        except Exception:
            dest.unlink(missing_ok=True)
            raise

    def delete_source_attachment(self, sid: str, att_id: str) -> dict:
        sid = _validate_id(sid, "경험 번호")
        att_id = _validate_id(att_id, "첨부 번호")
        with self._lock:
            with self._write_transaction():
                cur = self.get_source(sid)
                if not cur:
                    raise KeyError("경험을 찾을 수 없어요.")
                keep = []
                removed = None
                for a in cur["attachments"]:
                    if a.get("id") == att_id:
                        removed = a
                    else:
                        keep.append(a)
                fp = None
                if removed:
                    if removed.get("stored"):
                        try:
                            fp = self.resolve_source_file(sid, removed["stored"])
                        except Exception:
                            fp = None
                    self._archive_to_trash(
                        "attachment",
                        att_id,
                        {"source_id": sid, "attachment": removed},
                        copy_paths=[fp] if fp else None,
                    )
                result = self.update_source(sid, {"attachments": keep}, _allow_attachments=True)
            if fp:
                try:
                    fp.unlink(missing_ok=True)
                except OSError:
                    pass
            return result

    def resolve_source_file(self, sid: str, stored_name: str) -> pathlib.Path:
        if not SAFE_ID_RE.fullmatch(sid) or not SAFE_STORED_RE.fullmatch(stored_name):
            raise FileNotFoundError("잘못된 파일 경로예요.")
        target = (self.files_dir / sid / stored_name).resolve()
        target.relative_to(self.files_dir.resolve())
        if not target.is_file():
            raise FileNotFoundError("파일을 찾을 수 없어요.")
        return target

    # ---------------------------------------------------------------- 기업·공고 타깃 (CRUD)

    def _row_to_target(self, row: sqlite3.Row) -> dict:
        deadline = row["deadline"] or ""
        dday = None
        m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", deadline)
        if m:
            try:
                import osutil
                d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                dday = (d - osutil.kst_today()).days
            except ValueError:
                dday = None
        intel = _safe_json_loads(row["intel_json"], None)
        collected = _safe_json_loads(row["collected_json"], None)
        return {
            "id": row["id"],
            "company": row["company"],
            "role": row["role"],
            "job_group": row["job_group"],
            "deadline": deadline,
            "dday": dday,
            "url": row["url"],
            "posting_text": row["posting_text"],
            "stage": row["stage"],
            "archived": bool(row["stage"] == "지원완료"),
            "intel": intel,
            "collected": collected,
            "has_intel": bool(intel),
            "linked_source_ids": _safe_json_loads(row["linked_source_ids_json"], []),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_targets(self) -> list:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM targets ORDER BY updated_at DESC").fetchall()
            out_counts = {}
            cover_rows_by_tid = {}
            for r in conn.execute(
                "SELECT target_id, kind, title, limit_chars, count_rule, content_json "
                "FROM outputs ORDER BY sort_order, updated_at"
            ):
                tid = r["target_id"]
                kind = r["kind"]
                out_counts.setdefault(tid, {})[kind] = out_counts.setdefault(tid, {}).get(kind, 0) + 1
                if kind == "cover":
                    cover_rows_by_tid.setdefault(tid, []).append(r)
        items = []
        for r in rows:
            t = self._row_to_target(r)
            c = out_counts.get(t["id"], {})
            t["cover_count"] = c.get("cover", 0)
            t["has_resume"] = c.get("resume", 0) > 0
            t["has_portfolio"] = c.get("portfolio", 0) > 0
            t["output_counts"] = {
                "cover": c.get("cover", 0),
                "resume": c.get("resume", 0),
                "portfolio": c.get("portfolio", 0),
            }
            progress = []
            summary = {"total": 0, "done": 0, "writing": 0, "empty": 0, "over": 0}
            for idx, cr in enumerate(cover_rows_by_tid.get(t["id"], []), 1):
                content = _safe_json_loads(cr["content_json"], {})
                raw_text = str((content or {}).get("text") or "")
                rule = str(cr["count_rule"] or "공백 포함")
                if "제외" in rule:
                    chars = len(re.sub(r"\s+", "", raw_text))
                else:
                    chars = len(raw_text.strip()) if not raw_text.strip() else len(raw_text)
                limit = cr["limit_chars"]
                within_limit = True
                if chars == 0:
                    st = "empty"
                elif isinstance(limit, int) and limit > 0 and chars > limit:
                    st = "over"
                    within_limit = False
                elif isinstance(limit, int) and limit > 0 and chars >= int(limit * 0.7):
                    st = "done"
                elif (not isinstance(limit, int) or limit <= 0) and chars >= 300:
                    st = "done"
                else:
                    st = "writing"
                summary["total"] += 1
                summary[st] += 1
                progress.append({
                    "title": (cr["title"] or "").strip() or ("문항 %d" % idx),
                    "chars": chars,
                    "limit_chars": limit if isinstance(limit, int) and limit > 0 else None,
                    "count_rule": rule,
                    "status": st,
                    "within_limit": within_limit,
                })
            t["cover_progress"] = progress
            t["cover_summary"] = summary
            items.append(t)
        def _target_sort_key(x):
            dd = x["dday"]
            if dd is not None and dd >= 0:
                return (0, dd, x["company"])
            if dd is None:
                return (1, 0, x["company"])
            return (2, -dd, x["company"])

        items.sort(key=_target_sort_key)
        return items

    def get_target_detail(self, tid: str):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM targets WHERE id = ?", (tid,)).fetchone()
            if not row:
                return None
            out_rows = conn.execute(
                "SELECT * FROM outputs WHERE target_id = ? ORDER BY kind, sort_order, updated_at",
                (tid,),
            ).fetchall()
        t = self._row_to_target(row)
        outputs = []
        for r in out_rows:
            outputs.append({
                "id": r["id"],
                "target_id": r["target_id"],
                "kind": r["kind"],
                "sort_order": r["sort_order"],
                "title": r["title"],
                "limit_chars": r["limit_chars"],
                "count_rule": r["count_rule"],
                "content": _safe_json_loads(r["content_json"], {}),
                "updated_at": r["updated_at"],
            })
        t["outputs"] = outputs
        return t

    def create_target(
        self,
        company: str,
        role: str = "",
        deadline: str = "",
        url: str = "",
        posting_text: str = "",
        questions_raw: str = "",
    ) -> dict:
        tid = new_id("tgt")
        now = now_iso()
        co = nfc(company).strip() or "새 기업"
        rl = nfc(role).strip()
        jg = classify_job_group("%s %s" % (rl, (posting_text or "")[:1000]))
        # 공고 키워드 기반으로 내 소스 DB에서 상위 3개 경험 자동 매칭
        all_sources = self.list_sources()
        q_tokens = set(re.findall(r"[가-힣a-z0-9]{2,}", ("%s %s %s" % (co, rl, posting_text)).lower()))
        scored = []
        for s in all_sources:
            if s["kind"] != "experience":
                continue
            blob = " ".join([s["title"], s["org"], " ".join(s["tags"]), " ".join(s["blocks"].values())]).lower()
            s_tokens = set(re.findall(r"[가-힣a-z0-9]{2,}", blob))
            ov = len(q_tokens & s_tokens) if q_tokens else 0
            filled = sum(1 for v in s["blocks"].values() if str(v).strip())
            bonus = 10 if s["status"] == "confirmed" else 0
            scored.append((ov * 12 + filled * 3 + bonus, s["id"]))
        scored.sort(reverse=True)
        picked = [sid for _, sid in scored[:3]]

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO targets(id, company, role, job_group, deadline, url, posting_text, stage, intel_json, collected_json, linked_source_ids_json, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, '준비중', NULL, NULL, ?, ?, ?)",
                    (tid, co, rl, jg, nfc(deadline).strip(), (url or "").strip(), nfc(posting_text).strip(), json.dumps(picked), now, now),
                )

            # 자소서 문항 자동 분리 생성
            q_lines = []
            raw_q = (questions_raw or "").strip()
            if raw_q:
                for ch in re.split(r"\n\s*\n|(?=\n\s*(?:\d+[.)]|Q\d+))", raw_q):
                    cl = re.sub(r"^\s*(?:\d+[.)]|Q\d+[.:]?)\s*", "", ch.strip()).strip()
                    if len(cl) >= 4:
                        q_lines.append(cl)
            if not q_lines:
                # 문항을 입력하지 않은 상태에서 임의로 '지원동기' 문항을 만들어 두지 않고 빈 문항 슬롯으로 열어 둔다
                self.create_output(tid, "cover", "", limit_chars=700, sort_order=1, content={"text": ""})
            else:
                for idx, qtxt in enumerate(q_lines[:6], 1):
                    lim = 700
                    m_lim = re.search(r"(\d{3,4})\s*자", qtxt)
                    if m_lim:
                        lim = int(m_lim.group(1))
                    self.create_output(tid, "cover", qtxt, limit_chars=lim, sort_order=idx, content={"text": ""})

            # 기본 맞춤 이력서 & 16:9 포트폴리오 자동 조립 (사실 기반)
            self._rebuild_auto_resume_and_portfolio(tid)
        return self.get_target_detail(tid)

    def _default_source_bullets_and_slide(self, s: dict) -> tuple:
        b = s["blocks"]
        metric = _clean_export_note(b.get("result_metric") or b.get("result_qual") or "")
        if not metric:
            verified_nums = [
                "%s (%s)" % (n.get("value"), n.get("meaning")) if n.get("meaning") else str(n.get("value") or "")
                for n in (s.get("numbers") or [])
                if n.get("checked") == "확인됨" and n.get("public") != "쓰지 않음" and str(n.get("value") or "").strip()
            ]
            if verified_nums:
                metric = ", ".join(verified_nums[:3])
        ctx = _clean_export_note(b.get("context") or "")
        act = _clean_export_note(b.get("action") or "")
        dec = _clean_export_note(b.get("decision") or "")
        summ = _clean_export_note(b.get("summary") or "")
        ins = _clean_export_note(b.get("insight") or "")

        resume_blts = []
        if ctx:
            resume_blts.append("배경: " + ctx)
        if act:
            resume_blts.append("실행: " + act)
        if metric:
            resume_blts.append("성과: " + metric)
        elif summ:
            resume_blts.append(summ)

        # 포트폴리오 슬라이드에서는 상단 metric 박스에 성과를 이미 보여 주므로 불릿 중복을 피한다
        slide_blts = []
        if ctx:
            slide_blts.append("문제: " + _clip_phrase(ctx, 110))
        if act:
            slide_blts.append("실행: " + _clip_phrase(act, 110))
        if ins:
            slide_blts.append("인사이트: " + _clip_phrase(ins, 110))
        if not slide_blts and summ:
            slide_blts.append(_clip_phrase(summ, 120))

        img_att = next((a for a in s["attachments"] if a.get("is_image")), None)
        slide = {
            "id": "s-" + s["id"],
            "kind": "project",
            "source_id": s["id"],
            "title": s["title"],
            "subtitle": _clip_phrase(summ or s["org"] or "", 90),
            "tags": s["tags"][:5],
            "bullets": slide_blts[:3] or ["경험 카드에서 배경과 직접 실행한 내용을 채워 주세요."],
            "metric": _clip_phrase(metric, 130),
            "decision": _clip_phrase(dec, 110),
            "image_url": img_att["url"] if img_att else "",
            "image_caption": img_att["name"] if img_att else "",
        }
        return resume_blts[:4], slide

    def _rebuild_auto_resume_and_portfolio(self, tid: str) -> None:
        self.sync_linked_sources_into_docs(tid, force_reset=True)

    def sync_linked_sources_into_docs(self, tid: str, force_reset: bool = False, scope: str = "all", *,
                                      expected_updated_at=None) -> dict:
        """연결된 소스 목록이 바뀌었을 때 사용자가 수정한 이력서·포트폴리오 내용을 보존하면서
        새로 추가된 소스는 보태고 빠진 소스만 정리한다(force_reset=True 일 때만 초기화).
        scope='resume' | 'portfolio' | 'all' 로 범위를 나눌 수 있으며, 초기화 전 사본을 휴지통에 남긴다."""
        with self._write_transaction():
            if expected_updated_at is not None:
                import conflict
                if scope not in ("resume", "portfolio"):
                    raise ValueError("교체할 서류를 하나 골라 주세요.")
                outputs = (self.get_target_detail(tid) or {}).get("outputs", [])
                conflict.check_document_version(next((o for o in outputs if o["kind"] == scope), None),
                                                expected_updated_at)
            return self._sync_linked_sources_into_docs(tid, force_reset, scope)

    def _sync_linked_sources_into_docs(self, tid: str, force_reset: bool, scope: str) -> dict:
        import doc_reset as v3_doc_reset

        norm_scope = v3_doc_reset.normalize_scope(scope)
        det = self.get_target_detail(tid)
        if not det:
            return {}
        picked_ids = list(dict.fromkeys(sid for sid in (det["linked_source_ids"] or []) if isinstance(sid, str)))
        picked = [self.get_source(sid) for sid in picked_ids]
        picked = [s for s in picked if s]
        picked_set = set(s["id"] for s in picked)
        settings = self.get_settings()
        prof = settings.get("profile") or {}
        backups = {}

        tags = []
        default_bullets = {}
        default_slides_by_src = {}
        for s in picked:
            for tg in s["tags"]:
                if tg not in tags:
                    tags.append(tg)
            r_blts, sl = self._default_source_bullets_and_slide(s)
            if r_blts:
                default_bullets[s["id"]] = r_blts
            default_slides_by_src[s["id"]] = sl

        if norm_scope in ("all", "resume"):
            existing_resume = next((o for o in det["outputs"] if o["kind"] == "resume"), None)
            if not existing_resume or force_reset:
                if force_reset and existing_resume:
                    backups["resume"] = v3_doc_reset.archive_before_reset(self, tid, "resume", existing_resume)
                head_base = ("%s %s 지원" % (det["company"], det["role"])) if det["role"] else ("%s 지원" % det["company"])
                resume_content = {
                    "headline": "%s%s" % (head_base, (" · " + prof["role"]) if prof.get("role") else ""),
                    "summary": "핵심 경험: " + " · ".join(s["title"] for s in picked) if picked else "",
                    "skills": tags[:14],
                    "bullets_by_source": default_bullets,
                }
                if existing_resume:
                    self.update_output(existing_resume["id"], {"content": resume_content})
                else:
                    self.create_output(tid, "resume", "맞춤 이력서", content=resume_content)
            else:
                rc = copy.deepcopy(existing_resume.get("content") or {})
                old_skills = list(rc.get("skills") or [])
                for tg in tags:
                    if tg not in old_skills:
                        old_skills.append(tg)
                rc["skills"] = old_skills
                old_bmap = dict(rc.get("bullets_by_source") or {})
                new_bmap = {}
                for s in picked:
                    sid = s["id"]
                    new_bmap[sid] = old_bmap.get(sid, default_bullets.get(sid) or [])
                rc["bullets_by_source"] = new_bmap
                self.update_output(existing_resume["id"], {"content": rc})

        if norm_scope in ("all", "portfolio"):
            existing_port = next((o for o in det["outputs"] if o["kind"] == "portfolio"), None)
            if not existing_port or force_reset:
                if force_reset and existing_port:
                    backups["portfolio"] = v3_doc_reset.archive_before_reset(self, tid, "portfolio", existing_port)
                cover_title = ("%s %s 포트폴리오" % (det["company"], det["role"])) if det["role"] else ("%s 포트폴리오" % det["company"])
                closing_sub = (
                    "%s %s 팀에서 문제를 끝까지 해결하겠습니다" % (det["company"], det["role"])
                    if det["role"]
                    else "%s 팀에서 문제를 끝까지 해결하겠습니다" % det["company"]
                )
                slides = [
                    {
                        "id": "s-cover",
                        "kind": "cover",
                        "title": cover_title,
                        "subtitle": prof.get("name") or "핵심 경험 및 실행 근거 요약",
                        "tags": tags[:6],
                        "bullets": [],
                        "metric": "",
                        "decision": "",
                        "image_url": "",
                        "image_caption": "",
                    }
                ]
                for s in picked:
                    slides.append(default_slides_by_src[s["id"]])
                slides.append({
                    "id": "s-closing",
                    "kind": "closing",
                    "title": "감사합니다",
                    "subtitle": closing_sub,
                    "tags": [],
                    "bullets": [],
                    "metric": "",
                    "decision": "",
                    "image_url": "",
                    "image_caption": "",
                })
                port_content = {
                    "title": "%s 지원 포트폴리오" % det["company"],
                    "subtitle": det["role"],
                    "theme": "editorial-paper",
                    "slides": slides,
                }
                if existing_port:
                    self.update_output(existing_port["id"], {"content": port_content})
                else:
                    self.create_output(tid, "portfolio", "16:9 포트폴리오", content=port_content)
            else:
                pc = copy.deepcopy(existing_port.get("content") or {})
                old_slides = list(pc.get("slides") or [])
                # 기존 편집 슬라이드 보존 + 연결 해제된 소스 슬라이드만 제거 + 신규 소스 슬라이드 삽입
                kept = []
                seen_src_slides = set()
                closing_slides = []
                for sl in old_slides:
                    skind = sl.get("kind")
                    ssid = sl.get("source_id") or ""
                    if skind == "closing":
                        closing_slides.append(sl)
                    elif skind == "project" and ssid:
                        if ssid in picked_set:
                            kept.append(sl)
                            seen_src_slides.add(ssid)
                    else:
                        kept.append(sl)
                for s in picked:
                    if s["id"] not in seen_src_slides:
                        kept.append(default_slides_by_src[s["id"]])
                pc["slides"] = kept + closing_slides
                self.update_output(existing_port["id"], {"content": pc})

        return backups

    def update_target(self, tid: str, patch: dict) -> dict:
        import conflict as v3_conflict
        with self._write_transaction():
            cur = self.get_target_detail(tid)
            if not cur:
                raise KeyError("지원할 곳을 찾을 수 없어요.")
            v3_conflict.check_expected_updated_at(cur, patch)
            company = nfc(patch["company"]).strip() if "company" in patch and patch["company"] is not None else cur["company"]
            role = nfc(patch["role"]).strip() if "role" in patch and patch["role"] is not None else cur["role"]
            deadline = nfc(patch["deadline"]).strip() if "deadline" in patch and patch["deadline"] is not None else cur["deadline"]
            url = (patch["url"] or "").strip() if "url" in patch else cur["url"]
            posting_text = nfc(patch["posting_text"]) if "posting_text" in patch and patch["posting_text"] is not None else cur["posting_text"]
            if "job_group" in patch and patch.get("job_group") is not None:
                job_group = str(patch.get("job_group")).strip()
            elif ("role" in patch or "posting_text" in patch) and cur["job_group"] in ("", "기타"):
                job_group = classify_job_group("%s %s" % (role, posting_text[:1000]))
            else:
                job_group = cur["job_group"] or classify_job_group("%s %s" % (role, posting_text[:1000]))
            stage = patch.get("stage") or cur["stage"]
            intel = patch["intel"] if "intel" in patch else cur["intel"]
            collected = patch["collected"] if "collected" in patch else cur["collected"]
            linked = patch["linked_source_ids"] if isinstance(patch.get("linked_source_ids"), list) else cur["linked_source_ids"]
            now = v3_conflict.next_updated_at(cur.get("updated_at") or "")
            with self._connect() as conn:
                conn.execute(
                    "UPDATE targets SET company=?, role=?, job_group=?, deadline=?, url=?, posting_text=?, stage=?, intel_json=?, collected_json=?, linked_source_ids_json=?, updated_at=? WHERE id=?",
                    (
                        company, role, job_group, deadline, url, posting_text, stage,
                        json.dumps(intel, ensure_ascii=False) if intel is not None else None,
                        json.dumps(collected, ensure_ascii=False) if collected is not None else None,
                        json.dumps(list(dict.fromkeys(sid for sid in linked if isinstance(sid, str))), ensure_ascii=False), now, tid,
                    ),
                )
            return self.get_target_detail(tid)

    def delete_target(self, tid: str) -> dict:
        tid = _validate_id(tid, "지원할 곳 번호")
        rdir = _safe_child_dir(self.raw_intel_dir, tid)
        like_pat = "target:" + _escape_like(tid) + ":%"
        with self._lock:
            cur = self.get_target_detail(tid)
            with self._connect() as conn:
                chat_rows = conn.execute(
                    "SELECT * FROM chats WHERE scope_key LIKE ? ESCAPE '\\'",
                    (like_pat,),
                ).fetchall()
            chats_list = [
                {
                    "scope_key": r["scope_key"],
                    "agent": r["agent"],
                    "cli_session_id": r["cli_session_id"],
                    "messages": _safe_json_loads(r["messages_json"], []),
                    "updated_at": r["updated_at"],
                }
                for r in chat_rows
            ]
            if cur or chats_list or rdir.is_dir():
                tgt_only = {k: v for k, v in cur.items() if k != "outputs"} if cur else None
                outs_only = (cur.get("outputs") or []) if cur else []
                self._archive_to_trash(
                    "target",
                    tid,
                    {"target": tgt_only, "outputs": outs_only, "chats": chats_list},
                    copy_paths=[rdir] if rdir.is_dir() else None,
                )
            with self._connect() as conn:
                conn.execute("DELETE FROM targets WHERE id = ?", (tid,))
                conn.execute("DELETE FROM chats WHERE scope_key LIKE ? ESCAPE '\\'", (like_pat,))
            if rdir.is_dir():
                shutil.rmtree(rdir, ignore_errors=True)
        return {"deleted": tid}

    # ---------------------------------------------------------------- 제출 서류 (Outputs)

    def create_output(
        self,
        target_id: str,
        kind: str,
        title: str,
        limit_chars: int = None,
        count_rule: str = "공백 포함",
        sort_order: int = None,
        content: dict = None,
    ) -> dict:
        oid = new_id("out")
        now = now_iso()
        with self._lock:
            with self._connect() as conn:
                if sort_order is None:
                    row = conn.execute(
                        "SELECT MAX(sort_order) FROM outputs WHERE target_id = ? AND kind = ?",
                        (target_id, kind),
                    ).fetchone()
                    max_ord = row[0] if row and row[0] is not None else 0
                    sort_order = int(max_ord) + 1
                conn.execute(
                    "INSERT INTO outputs(id, target_id, kind, sort_order, title, limit_chars, count_rule, content_json, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        oid, target_id, kind, sort_order, nfc(title).strip() or "새 항목",
                        int(limit_chars) if limit_chars else None,
                        count_rule or "공백 포함",
                        json.dumps(content or {}, ensure_ascii=False), now,
                    ),
                )
        return self.get_output(oid)

    def get_output(self, oid: str):
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM outputs WHERE id = ?", (oid,)).fetchone()
        if not r:
            return None
        return {
            "id": r["id"],
            "target_id": r["target_id"],
            "kind": r["kind"],
            "sort_order": r["sort_order"],
            "title": r["title"],
            "limit_chars": r["limit_chars"],
            "count_rule": r["count_rule"],
            "content": _safe_json_loads(r["content_json"], {}),
            "updated_at": r["updated_at"],
        }

    def update_output(self, oid: str, patch: dict) -> dict:
        import conflict as v3_conflict
        with self._write_transaction():
            cur = self.get_output(oid)
            if not cur:
                raise KeyError("서류 항목을 찾을 수 없어요.")
            v3_conflict.check_expected_updated_at(cur, patch)
            title = nfc(patch["title"]).strip() if "title" in patch and patch["title"] is not None else cur["title"]
            limit_chars = patch["limit_chars"] if "limit_chars" in patch else cur["limit_chars"]
            count_rule = patch.get("count_rule") or cur["count_rule"]
            content = patch["content"] if isinstance(patch.get("content"), dict) else cur["content"]
            now = v3_conflict.next_updated_at(cur.get("updated_at") or "")
            with self._connect() as conn:
                conn.execute(
                    "UPDATE outputs SET title=?, limit_chars=?, count_rule=?, content_json=?, updated_at=? WHERE id=?",
                    (title, int(limit_chars) if limit_chars else None, count_rule, json.dumps(content, ensure_ascii=False), now, oid),
                )
            return self.get_output(oid)

    def delete_output(self, oid: str) -> dict:
        oid = _validate_id(oid, "서류 번호")
        with self._write_transaction():
            cur = self.get_output(oid)
            if cur:
                scope = "target:%s:%s" % (cur["target_id"], oid)
                self._archive_to_trash("output", oid, {"output": cur, "chat": self.get_chat(scope)})
                with self._connect() as conn:
                    conn.execute("DELETE FROM outputs WHERE id = ?", (oid,))
                    conn.execute("DELETE FROM chats WHERE scope_key = ?", (scope,))
        return {"deleted": oid}

    # ---------------------------------------------------------------- 대화 세션

    def get_chat(self, scope_key: str) -> dict:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM chats WHERE scope_key = ?", (scope_key,)).fetchone()
        if not r:
            return {"scope_key": scope_key, "agent": None, "cli_session_id": None, "messages": [], "updated_at": ""}
        return {
            "scope_key": r["scope_key"],
            "agent": r["agent"],
            "cli_session_id": r["cli_session_id"],
            "messages": _safe_json_loads(r["messages_json"], []),
            "updated_at": r["updated_at"],
        }

    def append_chat(self, scope_key: str, agent: str, cli_session_id, user_text: str, ai_text: str, patches: list, model: str = None) -> dict:
        with self._lock:
            cur = self.get_chat(scope_key)
            msgs = list(cur["messages"])
            now = now_iso()
            msgs.append({"id": new_id("m"), "role": "user", "text": user_text, "at": now})
            ai_msg = {"id": new_id("m"), "role": "assistant", "text": ai_text, "patches": patches, "at": now}
            if agent:
                ai_msg["agent"] = str(agent)
            clean_m = str(model or "").strip()
            if clean_m:
                ai_msg["model"] = clean_m[:120]
            msgs.append(ai_msg)
            msgs = msgs[-40:]
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO chats(scope_key, agent, cli_session_id, messages_json, updated_at) VALUES(?, ?, ?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET agent=excluded.agent, cli_session_id=excluded.cli_session_id, messages_json=excluded.messages_json, updated_at=excluded.updated_at",
                    (scope_key, agent, cli_session_id, json.dumps(msgs, ensure_ascii=False), now),
                )
        return self.get_chat(scope_key)

    def reset_chat(self, scope_key: str) -> dict:
        with self._lock:
            cur = self.get_chat(scope_key)
            if cur.get("messages"):
                self._archive_to_trash("chat", scope_key, {"chat": cur})
            with self._connect() as conn:
                conn.execute("DELETE FROM chats WHERE scope_key = ?", (scope_key,))
        return self.get_chat(scope_key)

    # ---------------------------------------------------------------- 기존 자료 1회 안전 이관 (원본 무손상!)

    def migrate_legacy_if_needed(self) -> dict:
        """최초 1회만 기존 경험/(P*.json, me.json, views.json) 및 스튜디오 설정을 career_db 로 안전 복사 이관한다."""
        with self._lock:
            with self._connect() as conn:
                done = conn.execute("SELECT value_json FROM settings WHERE key = 'legacy_migrated'").fetchone()
                if done:
                    return {"skipped": True}
                cnt = conn.execute("SELECT COUNT(*) AS c FROM sources").fetchone()["c"]
                if cnt > 0:
                    conn.execute("INSERT OR REPLACE INTO settings(key, value_json) VALUES('legacy_migrated', '\"1\"')")
                    return {"skipped": True}

            imported = {"experiences": 0, "credentials": 0, "perspectives": 0}
            exp_dir = self.root / "경험"
            old_studio = self.root / "스튜디오"

            # 0) 기존 설정(테마·에이전트·프로필·OpenDART 키) 승계
            old_set_path = old_studio / "settings.json"
            if old_set_path.is_file():
                oset = _safe_json_loads(old_set_path.read_text(encoding="utf-8", errors="replace"), {})
                prof = oset.get("profile") or {}
                self.save_settings({
                    "agent": oset.get("agent") or "claude",
                    "theme": "tomoshibi" if oset.get("theme") in ("tomoshibi", "dark") else "paper",
                    "dart_api_key": oset.get("dart_api_key") or "",
                    "profile": {
                        "name": prof.get("name") or "",
                        "role": prof.get("role") or "",
                        "contact": prof.get("contact") or "",
                        "link": prof.get("github") or prof.get("blog") or "",
                    },
                })

            # 1) 기존 프로젝트(경험/P*.json) 일화 단위 이관 (일화 1개당 소스 1개, 항상 draft, 확인된 숫자만 result_metric)
            import reimport as v3_reimport
            if exp_dir.is_dir():
                root_r = self.root.resolve()
                for fp in sorted(exp_dir.glob("P*.json")):
                    try:
                        pdoc = json.loads(fp.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    eps = pdoc.get("episodes") or []
                    payloads = (
                        [v3_reimport.episode_to_source_payload(pdoc, ep, idx) for idx, ep in enumerate(eps, 1)]
                        if eps
                        else [v3_reimport.project_without_episodes_payload(pdoc, fp.stem)]
                    )
                    for idx_p, pl in enumerate(payloads):
                        created = self.create_source(
                            kind="experience",
                            title=pl["title"],
                            org=pl["org"],
                            period=pl["period"],
                            status="draft",
                            blocks=pl["blocks"],
                            numbers=pl["numbers"],
                            tags=pl["tags"],
                            origin_ref=pl["origin_ref"],
                        )
                        # 증빙 파일 안전 복사 (작업 폴더 내부 파일만 허용, 첫 일화/프로젝트 소스에 1회 첨부)
                        if idx_p == 0:
                            for art in (pdoc.get("artifacts") or []):
                                rel = str(art.get("where") or "").strip()
                                if not rel or pathlib.Path(rel).is_absolute():
                                    continue
                                try:
                                    src_f = (root_r / rel).resolve()
                                    src_f.relative_to(root_r)
                                except (ValueError, OSError):
                                    continue
                                if src_f.is_file() and src_f.stat().st_size <= MAX_UPLOAD_BYTES:
                                    try:
                                        att_name = art.get("what") or src_f.name
                                        if src_f.suffix and not pathlib.Path(att_name).suffix:
                                            att_name += src_f.suffix
                                        self.attach_file_to_source(created["id"], att_name, src_f.read_bytes())
                                    except Exception:
                                        pass
                        imported["experiences"] += 1

                # 2) 기존 이력 연표(경험/나.json 또는 me.json) → credential 소스
                me_path = next((p for p in exp_dir.glob("*.json") if nfc(p.name) in ("나.json", "me.json")), None)
                if me_path and me_path.is_file():
                    me_doc = _safe_json_loads(me_path.read_text(encoding="utf-8", errors="replace"), {})
                    cat_map = {"career": "경력", "education": "학력", "training": "교육", "awards": "수상", "certs": "자격·어학"}
                    for sec_key, cat_lbl in cat_map.items():
                        for row in (me_doc.get(sec_key) or []):
                            org = (row.get("org") or "").strip()
                            role = (row.get("role") or "").strip()
                            note = (row.get("note") or "").strip()
                            if not (org or role):
                                continue
                            per = " ~ ".join(x for x in (row.get("period_from") or "", row.get("period_to") or "") if x)
                            if not per and note:
                                m_yr = re.search(r"(19\d{2}|20\d{2})\s*[-~.]\s*(19\d{2}|20\d{2}|현재)", note)
                                if m_yr:
                                    per = "%s ~ %s" % (m_yr.group(1), m_yr.group(2))
                            self.create_source(
                                kind="credential",
                                title=role or org,
                                org=org,
                                period=per,
                                status="confirmed" if row.get("checked") == "확인됨" else "draft",
                                blocks={"category": cat_lbl, "role": role, "detail": note, "proof": row.get("proof") or ""},
                                tags=[cat_lbl],
                                origin_ref="me:" + sec_key,
                            )
                            imported["credentials"] += 1

                # 3) 기존 내 생각(경험/생각.json 또는 views.json) → perspective 소스 (항상 draft)
                vw_path = next((p for p in exp_dir.glob("*.json") if nfc(p.name) in ("생각.json", "views.json")), None)
                if vw_path and vw_path.is_file():
                    vw_doc = _safe_json_loads(vw_path.read_text(encoding="utf-8", errors="replace"), {})
                    for vw in (vw_doc.get("views") or []):
                        vt = (vw.get("title") or "").strip()
                        vtxt = (vw.get("text") or "").strip()
                        if not (vt or vtxt):
                            continue
                        self.create_source(
                            kind="perspective",
                            title=vt or "내 관점",
                            status="draft",
                            blocks={"topic": vt, "stance": vtxt[:240], "story": vtxt, "future": ""},
                            tags=["내 관점"],
                            origin_ref="views",
                        )
                        imported["perspectives"] += 1

            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO settings(key, value_json) VALUES('legacy_migrated', ?)",
                    (json.dumps(imported, ensure_ascii=False),),
                )
            return imported
