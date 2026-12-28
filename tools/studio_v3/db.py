#!/usr/bin/env python3
"""커리어 스튜디오 v3 단일 SQLite 데이터베이스 (career_db/career.db).

설계 원칙:
1. 모든 DB 폴더·파일·첨부 저장 이름은 영문 ASCII 슬러그/ID만 사용해 한글 경로·NFD/NFC 크래시를 원천 차단한다.
   (사용자가 보는 한글 제목·원본 파일명은 SQLite UTF-8 NFC 텍스트로 보존한다.)
2. 테이블은 딱 5개: settings, sources(내 소스 DB 4종), targets(기업·공고 대시보드), outputs(자소서/이력서/포트폴리오), chats.
3. 최초 1회 기존 경험/(P*.json, me.json, views.json, 증빙/)을 원본 손상 없이 새 DB로 복사 이관한다.
"""
import contextlib
import datetime
import functools
import json
import pathlib
import re
import secrets
import shutil
import sqlite3
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
_TOOLS_DIR = ROOT / "tools"
for _p in (_TOOLS_DIR, pathlib.Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import osutil  # noqa: E402
import ai_policy as v3_ai_policy  # noqa: E402
import writing_focus
import application_level as v3_application_level  # noqa: E402
import charcount  # noqa: E402
import conflict as v3_conflict  # noqa: E402
import dialogue
import research_notes
import research_sources
import posting_review
import target_decision
from db_common import (  # noqa: E402,F401  밖에서 db 의 이름으로도 부른다
    EXP_FORM_PATH, MAX_UPLOAD_BYTES, SAFE_BUNDLE_RE, SAFE_ID_RE, SCHEMA_VERSION, VALID_KINDS, VALID_STATUS,
    SchemaMigrationError, TrashAlreadyRestoredError, TrashParentMissingError, _safe_child_dir, _safe_json_loads, _validate_id,
    default_blocks, get_number_schema, new_id, nfc, normalize_numbers, now_iso, numbers_from_screen,
)
from db_docs import DocsMixin, _clean_export_note  # noqa: E402,F401
from db_schema import SCHEMA_SQL, SchemaMixin  # noqa: E402,F401
from db_trash import TrashMixin  # noqa: E402
import output_history as v3_history  # noqa: E402
import posting_parser  # noqa: E402
import reply_shapes as v3_reply_shapes  # noqa: E402
import requirements as v3_requirements  # noqa: E402
import results as v3_results  # noqa: E402
import vault  # noqa: E402
JOB_GROUP_DICT_PATH = ROOT / "방법" / "사전" / "직무군.json"
DB_LOCK_TIMEOUT_SEC = 5.0
_SELECT_TARGETS = (
    "SELECT t.*, a.application_level, notes.value_json AS user_research_notes_json, "
    "decision.value_json AS decision_json FROM targets AS t "
    "LEFT JOIN target_application AS a ON a.target_id = t.id "
    f"LEFT JOIN settings AS notes ON notes.key = '{research_notes.KEY_PREFIX}' || t.id "
    f"LEFT JOIN settings AS decision ON decision.key = '{target_decision.KEY_PREFIX}' || t.id"
)
_TARGET_ROW_FIELDS = {
    "company", "role", "job_group", "deadline", "url", "posting_text",
    "stage", "intel", "collected", "linked_source_ids",
}
# 저널은 되돌리기 저널(TRUNCATE)을 쓴다. 까닭:
# - SQLite 3.7.0~3.51.2 의 WAL-reset 결함(드문 파일 손상)은 WAL 에서만 난다. 나간 설치본의 SQLite 는 앱 안 업데이트가
#   못 바꾸므로(엔진만 바뀐다) 저널을 바꿔야 고쳐진다. https://sqlite.org/wal.html 11장
# - 평소에 career.db 한 파일만 남는다(journal 은 0바이트). 폴더째 옮기거나 동기화 도구가 -wal 을 따로 옮길 일이 없다.
# - DELETE 와 달리 파일을 지우고 만들지 않아 더 빠르고, FULL 에서 커밋 직후 전원이 꺼지는 경우에 더 낫다.
# WAL 과 달리 TRUNCATE 는 DB 에 남지 않으므로 연결마다 정한다. 예전 판이 WAL 로 되돌려 놓아도 다음 연결이 다시 바꾼다.
JOURNAL_MODE = "TRUNCATE"


def _cover_progress(cover_rows):
    progress = []
    summary = {"total": 0, "done": 0, "writing": 0, "empty": 0, "over": 0}
    for idx, cr in enumerate(cover_rows, 1):
        content = _safe_json_loads(cr["content_json"], {})
        raw_text = str((content or {}).get("text") or "")
        rule = str(cr["count_rule"] or "공백 포함")
        chars = charcount.count(raw_text, "공백 제외" if "제외" in rule else rule) if raw_text.strip() else 0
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
    return progress, summary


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

SAFE_STORED_RE = re.compile(r"^[A-Za-z0-9_.-]{3,60}$")
def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def today_str() -> str:
    return datetime.date.today().isoformat()


def _load_job_dict() -> dict:
    try:
        return json.loads(JOB_GROUP_DICT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"groups": [], "default": "기타", "rules": []}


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


_VALID_AI_EFFORTS = {
    "claude": ("", "low", "medium", "high", "xhigh", "max"),
    "codex": ("", "minimal", "low", "medium", "high", "xhigh", "max"),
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


@functools.lru_cache(maxsize=256)
def _intel_fits(text: str) -> bool:
    """저장된 분석이 이미 맞는 모양인가. 목록은 열 때마다 모든 분석을 읽으므로 같은 글은 한 번만 본다."""
    data = _safe_json_loads(text, None)
    out, lost = v3_reply_shapes.stored("intel", data)
    return not lost and out == data


class CareerDB(SchemaMixin, TrashMixin, DocsMixin):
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
        self._last_writes = v3_conflict.LastWrites()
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
        try:
            self._apply_journal_mode(conn)
        except Exception:
            conn.close()
            raise
        return conn

    @staticmethod
    def _apply_journal_mode(conn: sqlite3.Connection) -> None:
        try:
            conn.execute("PRAGMA journal_mode = %s;" % JOURNAL_MODE).fetchone()
        except sqlite3.OperationalError as e:
            # 다른 연결이 WAL 로 쓰는 중(예전 판이 함께 떠 있다)이면 지금 방식 그대로 쓰고 다음 연결에서 다시 해 본다.
            # 잠김은 이 뒤의 읽기 · 쓰기가 기다려 보고 알린다
            if not is_db_locked_error(e):
                raise
        conn.execute("PRAGMA synchronous = FULL;")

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

    def session_workdir(self, scope_key: str) -> pathlib.Path:
        slug = re.sub(r"[^A-Za-z0-9_-]", "_", scope_key)[:48] or "sess"
        p = self.sessions_dir / slug
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ---------------------------------------------------------------- 휴지통 읽기 · 되살리기 (L-154)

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

    def source_versions(self, source_ids) -> dict:
        """대기 제안의 자료 변경을 먼저 확인한다. 카드 본문이나 첨부는 읽지 않는다."""
        ids = list(dict.fromkeys(sid for sid in source_ids if isinstance(sid, str) and sid))
        versions = dict.fromkeys(ids)
        if ids:
            with self._connect() as conn:
                for start in range(0, len(ids), 500):
                    batch = ids[start:start + 500]
                    query = "SELECT id, updated_at FROM sources WHERE id IN (" + ",".join("?" * len(batch)) + ")"
                    versions.update((row["id"], row["updated_at"]) for row in conn.execute(query, batch))
        return versions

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

    def check_version(self, rid: str, cur: dict, patch: dict) -> None:
        """patch 가 나온 판 뒤로 글이 바뀌었으면 ConflictError. 붙인 파일만 바뀐 것은 겹침이 아니다."""
        if not self._last_writes.only_attached_since(rid, cur, patch):
            v3_conflict.check_expected_updated_at(cur, patch)

    def update_source(self, sid: str, patch: dict, _allow_attachments: bool = False, _replace_blocks: bool = False) -> dict:
        with self._write_transaction():
            cur = self.get_source(sid)
            if not cur:
                raise KeyError("이 경험은 지워졌어요. 지금 글은 복사해 두고, 위쪽 '휴지통'에서 살리면 이어서 저장할 수 있어요.")
            if self._last_writes.has(sid, cur, patch):
                return cur
            self.check_version(sid, cur, patch)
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
            if set(patch) == {"attachments"}:
                self._last_writes.note_attached(sid, cur.get("updated_at"), now)
            else:
                self._last_writes.note(sid, cur.get("updated_at"), now, patch)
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
        # 예전에 적은 그대로 담긴 값도 읽는다(고쳐 쓰지 않는다). 해가 없으면 만든 날이 기준이다(지난 마감이 내년이 되지 않게)
        try:
            anchor = datetime.date.fromisoformat(str(row["created_at"])[:10])
        except ValueError:
            anchor = osutil.kst_today()
        m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", posting_parser.normalize_deadline(deadline, anchor))
        if m:
            try:
                d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                dday = (d - osutil.kst_today()).days
            except ValueError:
                dday = None
        intel, lost = _safe_json_loads(row["intel_json"], None), []
        collected = _safe_json_loads(row["collected_json"], None)
        collected = research_sources.hide_previous_company(collected, row["company"])
        if (collected or {}).get("review_needed"):
            intel = None
        metrics = target_decision.summarize_intel_metrics(intel, collected)
        # 옛 판이 저장한 틀린 모양은 읽을 때만 맞춘다(reply_shapes.py)
        if intel is not None and not _intel_fits(row["intel_json"]):
            intel, lost = v3_reply_shapes.stored("intel", intel)
        target = {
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
            "intel_metrics": metrics,
            "has_intel": bool(intel),
            "linked_source_ids": _safe_json_loads(row["linked_source_ids_json"], []),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if lost:
            target["shape_notice"] = lost
        if row["application_level"]:
            target["application_level"] = row["application_level"]
        target.update(target_decision.read(row["decision_json"]))
        return target

    def list_targets(self) -> list:
        with self._connect() as conn:
            rows = conn.execute(_SELECT_TARGETS + " ORDER BY t.updated_at DESC").fetchall()
            out_counts = {}
            cover_rows_by_tid = {}
            for r in conn.execute(
                "SELECT target_id, kind, title, limit_chars, count_rule, content_json "
                "FROM outputs ORDER BY sort_order, rowid"
            ):
                tid = r["target_id"]
                kind = r["kind"]
                out_counts.setdefault(tid, {})[kind] = out_counts.setdefault(tid, {}).get(kind, 0) + 1
                if kind == "cover":
                    cover_rows_by_tid.setdefault(tid, []).append(r)
        with self._connect() as conn:
            results = v3_results.read_all(conn)
        items = []
        for r in rows:
            t = self._row_to_target(r)
            if t["id"] in results:
                t["result"] = results[t["id"]]
            c = out_counts.get(t["id"], {})
            t["cover_count"] = c.get("cover", 0)
            t["has_resume"] = c.get("resume", 0) > 0
            t["has_portfolio"] = c.get("portfolio", 0) > 0
            t["output_counts"] = {
                "cover": c.get("cover", 0),
                "resume": c.get("resume", 0),
                "portfolio": c.get("portfolio", 0),
            }
            t["cover_progress"], t["cover_summary"] = _cover_progress(cover_rows_by_tid.get(t["id"], []))
            t.update(research_notes.guided_progress(t, research_notes.read(r["user_research_notes_json"]), t["cover_summary"]))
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
            row = conn.execute(
                "SELECT detail.*, s.value_json AS resume_focus_links_json FROM ("
                + _SELECT_TARGETS + " WHERE t.id = ?) AS detail LEFT JOIN settings AS s ON s.key = ?",
                (tid, "resume_focus_links:" + tid),
            ).fetchone()
            if not row:
                return None
            posting_record = posting_review.read(conn, tid)
            out_rows = conn.execute(
                "SELECT * FROM outputs WHERE target_id = ? ORDER BY kind, sort_order, rowid",   # 문항 차례의 하나뿐인 자리
                (tid,),
            ).fetchall()
        t = self._row_to_target(row)
        posting_review.attach_focus(t, posting_record)
        if t.get("collected") or t.get("posting_text") or (t.get("intel") or {}).get("research_items"):
            import research_brief
            t["collected"] = research_sources.project_sources(t.get("collected"), t["intel"], t.get("role"))
            brief = research_brief.build(t)
            if t["collected"] or t.get("posting_focus") or brief["items"]:
                t["research_brief"] = brief
        stored_scope = _safe_json_loads(row["resume_focus_links_json"], [])
        if isinstance(stored_scope, list) and isinstance(t["linked_source_ids"], list):
            scoped = {sid for sid in stored_scope if isinstance(sid, str) and sid}
            resume_only = list(dict.fromkeys(sid for sid in t["linked_source_ids"]
                                             if isinstance(sid, str) and sid in scoped))
            if resume_only:
                t["resume_only_source_ids"] = resume_only
        outputs = []
        for r in out_rows:
            outputs.append(self._shaped(r["kind"], {
                "id": r["id"],
                "target_id": r["target_id"],
                "kind": r["kind"],
                "sort_order": r["sort_order"],
                "title": r["title"],
                "limit_chars": r["limit_chars"],
                "count_rule": r["count_rule"],
                "content": _safe_json_loads(r["content_json"], {}),
                "updated_at": r["updated_at"],
            }))
        t["outputs"] = outputs
        notes = research_notes.read(row["user_research_notes_json"])
        t["user_research_notes"] = notes
        _, summary = _cover_progress(r for r in out_rows if r["kind"] == "cover")
        t.update(research_notes.guided_progress(t, notes, summary))
        with self._connect() as conn:
            res = v3_results.read_all(conn).get(tid)
        if res:
            t["result"] = res
        if ((t.get("intel") or {}).get("posting_breakdown") or {}):
            titles = {s["id"]: s.get("title") or "이름 없는 소스" for s in self.list_sources()}
            reqs = v3_requirements.coverage(t.get("intel"), outputs, titles)
            if reqs:
                t["requirement_coverage"] = reqs
        notice = v3_ai_policy.find_ai_restrictions(t.get("posting_text") or "")
        if notice:
            t["ai_notice"] = notice
        return t

    def create_target(
        self,
        company: str,
        role: str = "",
        deadline: str = "",
        url: str = "",
        posting_text: str = "",
        questions_raw: str = "",
        *,
        application_level: str = "",
        user_research_notes: str = "",
    ) -> dict:
        notes = research_notes.validate(user_research_notes)
        level = v3_application_level.validate(application_level)
        tid = new_id("tgt")
        now = now_iso()
        co = nfc(company).strip() or "새 기업"
        rl = nfc(role).strip()
        jg = classify_job_group("%s %s" % (rl, (posting_text or "")[:1000]))
        # 공고와 어휘가 겹치는 카드는 화면에서 근거와 함께 추천한다. 서류에는 사용자가 고른 경험만 넣는다.

        with self._write_transaction():
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO targets(id, company, role, job_group, deadline, url, posting_text, stage, intel_json, collected_json, linked_source_ids_json, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, '준비중', NULL, NULL, ?, ?, ?)",
                    (tid, co, rl, jg, posting_parser.normalize_deadline(nfc(deadline).strip(), osutil.kst_today()), (url or "").strip(), nfc(posting_text).strip(), "[]", now, now),
                )
                if level:
                    v3_application_level.write(conn, tid, level)
                if notes:
                    research_notes.write(conn, tid, notes)

            import questions as v3_questions

            # 자소서 문항 자동 분리 생성 (나누기와 제한 읽기는 questions.py 한 곳)
            questions, dropped = v3_questions.parse_questions(questions_raw)
            if not questions:
                # 문항을 입력하지 않은 상태에서 임의로 '지원동기' 문항을 만들어 두지 않고 빈 문항 슬롯으로 열어 둔다
                self.create_output(tid, "cover", "", sort_order=1, content={"text": ""})
            for idx, q in enumerate(questions, 1):
                content = {"text": ""}
                if q["limit_unread"]:
                    content["limit_unread"] = True
                self.create_output(
                    tid, "cover", q["title"], limit_chars=q["limit_chars"], count_rule=q["count_rule"],
                    sort_order=idx, content=content,
                )

            # 기본 맞춤 이력서 & 16:9 포트폴리오 자동 조립 (사실 기반)
            self._rebuild_auto_resume_and_portfolio(tid)
            detail = self.get_target_detail(tid)
        if dropped:
            detail["questions_dropped"] = dropped
        return detail

    def update_target(self, tid: str, patch: dict, *, sync_docs=False) -> dict:
        has_level = "application_level" in patch
        has_notes = research_notes.FIELD in patch
        notes = research_notes.validate(patch[research_notes.FIELD]) if has_notes else ""
        level = v3_application_level.validate(patch["application_level"]) if has_level else ""
        status = target_decision.validate_status(patch["decision_status"]) if "decision_status" in patch else None
        memo = target_decision.validate_memo(patch["decision_memo"]) if "decision_memo" in patch else None
        has_decision = status is not None or memo is not None
        with self._write_transaction():
            cur = self.get_target_detail(tid)
            if not cur:
                raise KeyError("지원할 곳을 찾을 수 없어요.")
            if not has_decision and self._last_writes.has(tid, cur, patch):
                return cur
            v3_conflict.check_expected_updated_at(cur, patch)
            now = v3_conflict.next_updated_at(cur.get("updated_at") or "")
            if has_level or has_notes or has_decision:
                metadata_only = _TARGET_ROW_FIELDS.isdisjoint(patch)
                with self._connect() as conn:
                    if has_level:
                        v3_application_level.write(conn, tid, level)
                    if has_notes:
                        research_notes.write(conn, tid, notes)
                    if has_decision:
                        target_decision.write(conn, tid, cur["decision_status"] if status is None else status,
                                              cur["decision_memo"] if memo is None else memo)
                    if metadata_only:
                        conn.execute("UPDATE targets SET updated_at = ? WHERE id = ?", (now, tid))
                if metadata_only:
                    self._last_writes.note(tid, cur.get("updated_at"), now, patch)
                    return self.get_target_detail(tid)
            company = nfc(patch["company"]).strip() if "company" in patch and patch["company"] is not None else cur["company"]
            role = nfc(patch["role"]).strip() if "role" in patch and patch["role"] is not None else cur["role"]
            deadline = nfc(patch["deadline"]).strip() if "deadline" in patch and patch["deadline"] is not None else cur["deadline"]
            if deadline != cur["deadline"]:          # 그대로 다시 온 예전 값은 고쳐 쓰지 않는다
                deadline = posting_parser.normalize_deadline(deadline, osutil.kst_today())
            url = (patch["url"] or "").strip() if "url" in patch else cur["url"]
            posting_text = nfc(patch["posting_text"]) if "posting_text" in patch and patch["posting_text"] is not None else cur["posting_text"]
            if "job_group" in patch and patch.get("job_group") is not None:
                job_group = str(patch.get("job_group")).strip()
            elif ("role" in patch or "posting_text" in patch) and cur["job_group"] in ("", "기타"):
                job_group = classify_job_group("%s %s" % (role, posting_text[:1000]))
            else:
                job_group = cur["job_group"] or classify_job_group("%s %s" % (role, posting_text[:1000]))
            stage = patch.get("stage") or cur["stage"]
            # 분석을 보내지 않았으면 저장된 것 그대로 둔다(읽을 때 맞춘 것을 되쓰지 않는다)
            intel = patch["intel"] if "intel" in patch else self.stored_intel(tid)
            collected = research_sources.update_bundle(cur, patch, company, role, job_group, deadline, url, posting_text)
            linked = patch["linked_source_ids"] if isinstance(patch.get("linked_source_ids"), list) else cur["linked_source_ids"]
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
            previous = cur.get("linked_source_ids") or []
            linked_set = {sid for sid in linked if isinstance(sid, str)}
            removed = set(previous) - linked_set
            if removed:
                _, scoped = self.read_resume_link_scope(tid)
                if scoped & removed:
                    self.save_resume_focus_links(tid, scoped - removed)
            if sync_docs and set(previous) != linked_set:
                # 연결과 그에 딸린 변경을 한 번에 커밋한다. 어느 쪽이든 실패하면 모두 되돌린다.
                self._sync_linked_sources_into_docs(tid, False, "all", previous_ids=previous)
            self._last_writes.note(tid, cur.get("updated_at"), now, patch)
            return self.get_target_detail(tid)

    def set_target_result(self, tid: str, result=None, interview_date=None, seen=None) -> dict:
        """지원 결과와 면접 날짜. 지원할 곳의 저장 시각은 바꾸지 않아 다른 저장과 부딪치지 않는다.

        오지 않은 칸(None)은 저장된 그대로 둔다. seen 은 화면이 그 칸에서 보고 있던 값이고, 그 뒤에 다른 창이
        그 칸을 바꿨으면 ConflictError 를 낸다(없으면 예전처럼 저장한다)."""
        tid = _validate_id(tid, "지원 번호")
        with self._write_transaction():
            cur = self.get_target_detail(tid)
            if not cur:
                raise KeyError("지원할 곳을 찾을 수 없어요.")
            new = {"result": "", "interview_date": "", **(cur.get("result") or {})}
            for key, value in (("result", result), ("interview_date", interview_date)):
                if value is None:
                    continue
                if isinstance(seen, dict) and key in seen and new[key] not in (str(seen[key] or ""), str(value).strip()):
                    raise v3_conflict.ConflictError(cur)
                new[key] = value
            with self._connect() as conn:
                v3_results.write(conn, tid, new["result"], new["interview_date"])
        return self.get_target_detail(tid)

    def delete_target(self, tid: str) -> dict:
        tid = _validate_id(tid, "지원할 곳 번호")
        rdir = _safe_child_dir(self.raw_intel_dir, tid)
        like_pat = "target:" + _escape_like(tid) + ":%"
        with self._lock:
            bundle = None
            try:
                # 휴지통에 담을 판을 읽은 뒤 다른 연결에서 먼저 저장할 수 없게 한다.
                with self._write_transaction(), self._connect() as conn:
                    cur = self.get_target_detail(tid)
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
                        detail_only = ("outputs", "shape_notice", "resume_only_source_ids", "intel_metrics", "research_brief")
                        tgt_only = {k: v for k, v in cur.items() if k not in detail_only} if cur else None
                        if tgt_only:
                            tgt_only["intel"] = self.stored_intel(tid)
                        outs_only = [self.as_stored(o) for o in (cur.get("outputs") or [])] if cur else []
                        bundle = self._archive_to_trash(
                            "target",
                            tid,
                            {
                                "target": tgt_only, "outputs": outs_only, "chats": chats_list,
                                "posting_review": posting_review.read(conn, tid),
                                "history": {o["id"]: self.output_history(o["id"]) for o in outs_only},
                                "result": (cur or {}).get("result"),
                            },
                            copy_paths=[rdir] if rdir.is_dir() else None,
                        )
                    research_notes.write(conn, tid, "")
                    posting_review.write(conn, tid, {})
                    target_decision.write(conn, tid, "", "")
                    conn.execute("DELETE FROM targets WHERE id = ?", (tid,))
                    conn.execute("DELETE FROM chats WHERE scope_key LIKE ? ESCAPE '\\'", (like_pat,))
            except Exception:
                if bundle is not None:
                    shutil.rmtree(bundle, ignore_errors=True)
                raise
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
        content = writing_focus.check_content(kind, content)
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

    def reorder_covers(self, target_id: str, ids: list, expected_ids: list = None) -> tuple:
        """자소서 문항의 차례를 ids 대로 바꾼다. 돌려주는 값은 (바꿨는가, 지금 차례).

        ids 가 그 지원할 곳의 문항 전부를 한 번씩 담지 않으면 아무것도 바꾸지 않는다.
        expected_ids 를 받으면 같은 트랜잭션에서 현재 차례와 비교한다.
        updated_at 은 올리지 않는다(열어 둔 다른 창의 글 저장이 충돌로 막힌다).
        """
        with self._write_transaction():
            with self._connect() as conn:
                current = [r["id"] for r in conn.execute(
                    "SELECT id FROM outputs WHERE target_id = ? AND kind = 'cover' ORDER BY sort_order, rowid",
                    (target_id,))]
                if expected_ids is not None and expected_ids != current:
                    return False, current
                if sorted(ids) != sorted(current):
                    return False, current
                conn.executemany("UPDATE outputs SET sort_order = ? WHERE id = ?",
                                 [(n, oid) for n, oid in enumerate(ids, 1)])
        return True, list(ids)

    def get_output(self, oid: str):
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM outputs WHERE id = ?", (oid,)).fetchone()
        if not r:
            return None
        return self._shaped(r["kind"], {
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

    def update_output(self, oid: str, patch: dict, *, accepted_evidence=False) -> dict:
        with self._write_transaction():
            cur = self.get_output(oid)
            if not cur:
                raise KeyError("이 문항(서류)은 지워졌어요. 지금 글은 복사해 두고, 위쪽 '휴지통'에서 살리면 이어서 저장할 수 있어요.")
            if self._last_writes.has(oid, cur, patch):
                return cur
            v3_conflict.check_expected_updated_at(cur, patch)
            title = nfc(patch["title"]).strip() if "title" in patch and patch["title"] is not None else cur["title"]
            limit_chars = patch["limit_chars"] if "limit_chars" in patch else cur["limit_chars"]
            count_rule = patch.get("count_rule") or cur["count_rule"]
            content = patch["content"] if isinstance(patch.get("content"), dict) else None
            content = writing_focus.check_content(cur["kind"], content)
            if cur["kind"] == "cover" and content is not None:
                import reference_choice
                content = reference_choice.bind_plan(cur.get("content"), content, patch.get("reviewed_reference"),
                                                     accepted_evidence=accepted_evidence)
            if cur["kind"] in ("career", "project") and "content" in patch:
                import record_flow
                content = record_flow.validate_save(self, cur, patch["content"])
            now = v3_conflict.next_updated_at(cur.get("updated_at") or "")
            with self._connect() as conn:
                if content is None:      # 내용을 보내지 않았으면 저장된 글 그대로 둔다(읽을 때 걷어 낸 것을 되쓰지 않는다)
                    content = _safe_json_loads(
                        conn.execute("SELECT content_json FROM outputs WHERE id=?", (oid,)).fetchone()[0], {})
                if cur["kind"] == "cover":
                    # 문항 제목만 바꾸는 저장도 포함한다. 줄바꿈·들여쓰기만 다듬었으면
                    # 확인은 유지한다. 원래 계획과 직접 쓴 답은 어느 경우에도 지우지 않는다.
                    if title.split() != (cur.get("title") or "").split():
                        import decisions
                        if (decisions.has_saved_plan((cur.get("content") or {}).get("cover_plan"))
                                and decisions.has_saved_plan(content.get("cover_plan"))):
                            content = dict(content, plan_needs_review=True)
                            content.pop("plan_reference", None)
                    v3_history.remember(
                        conn, oid, str(cur["content"].get("text") or ""), str(content.get("text") or ""),
                        cur["updated_at"], force=bool(patch.get("snapshot")),
                    )
                conn.execute(
                    "UPDATE outputs SET title=?, limit_chars=?, count_rule=?, content_json=?, updated_at=? WHERE id=?",
                    (title, int(limit_chars) if limit_chars else None, count_rule, json.dumps(content, ensure_ascii=False), now, oid),
                )
            self._last_writes.note(oid, cur.get("updated_at"), now, patch)
            return self.get_output(oid)

    def output_history(self, oid: str) -> list:
        with self._connect() as conn:
            return v3_history.rows(conn, _validate_id(oid, "서류 번호"))

    def restore_output_history(self, oid: str, hid: str, expected_updated_at: str) -> dict:
        """지난 글을 지금 글로. 저장과 같은 충돌 규칙을 따르고, 바꾸기 전 글도 남긴다."""
        with self._write_transaction():
            cur = self.get_output(oid)
            item = next((h for h in self.output_history(oid) if h["id"] == hid), None) if cur else None
            if not item:
                raise KeyError("되살릴 지난 글을 찾을 수 없어요.")
            return self.update_output(oid, {
                "content": dict(cur["content"], text=item["text"]),
                "expected_updated_at": expected_updated_at,
                "snapshot": True,
            })

    def delete_output(self, oid: str) -> dict:
        oid = _validate_id(oid, "서류 번호")
        with self._write_transaction():
            cur = self.get_output(oid)
            if cur:
                scope = "target:%s:%s" % (cur["target_id"], oid)
                self._archive_to_trash(
                    "output", oid,
                    {"output": self.as_stored(cur), "chat": self.get_chat(scope), "history": self.output_history(oid)}
                )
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

    def append_chat(self, scope_key: str, agent: str, cli_session_id, user_text: str, ai_text: str, patches: list, model: str = None, *, context_token: str = "", citations=None, reference_question: str = "") -> dict:
        with self._write_transaction():
            cur = self.get_chat(scope_key)
            msgs = list(cur["messages"])
            now = now_iso()
            msgs.append({"id": new_id("m"), "role": "user", "text": user_text, "at": now})
            ai_msg = {"id": new_id("m"), "role": "assistant", "text": ai_text, "patches": patches, "at": now}
            if citations:
                ai_msg["citations"] = citations
            if context_token:
                msgs[-1]["context_token"] = ai_msg["context_token"] = context_token
            if reference_question and not patches and context_token:
                ai_msg["reference_question"] = reference_question
            if agent:
                ai_msg["agent"] = str(agent)
            clean_m = str(model or "").strip()
            if clean_m:
                ai_msg["model"] = clean_m[:120]
            msgs.append(ai_msg)
            # 대화 보관 길이와 초안의 수명은 다르다. 사용자가 결정하지 않은 초안은 건드리지 않는다.
            earlier = msgs[:-dialogue.MESSAGE_COUNT]
            waiting = [m for m in earlier if (m.get("role") == "user" and m.get("pinned") is True)
                       or any(p.get("proposal_status") == "pending"
                              for p in m.get("patches") or [] if isinstance(p, dict))]
            msgs = msgs[-dialogue.MESSAGE_COUNT:]
            if earlier:
                msgs[0]["older_omitted"] = True
            msgs = waiting + msgs
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO chats(scope_key, agent, cli_session_id, messages_json, updated_at) VALUES(?, ?, ?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET agent=excluded.agent, cli_session_id=excluded.cli_session_id, messages_json=excluded.messages_json, updated_at=excluded.updated_at",
                    (scope_key, agent, cli_session_id, json.dumps(msgs, ensure_ascii=False), now),
                )
        return self.get_chat(scope_key)

    def pin_chat(self, scope_key, message_id, pinned):
        """원문을 복제하거나 새 사실을 만들지 않고, 직접 쓴 말에만 고정 표시를 붙인다."""
        if type(pinned) is not bool:
            raise ValueError("고정 여부를 확인해 주세요.")
        with self._write_transaction():
            messages = self.get_chat(scope_key)["messages"]
            row = next((m for m in messages if m.get("id") == message_id and m.get("role") == "user"), None)
            if not row:
                raise KeyError("이 대화에서 직접 쓴 말만 고정할 수 있어요.")
            if pinned and not row.get("pinned"):
                if sum(m.get("pinned") is True for m in messages) >= dialogue.PIN_LIMIT:
                    raise ValueError(f"이 대화에서 내 말은 {dialogue.PIN_LIMIT}개까지 고정할 수 있어요. 하나를 먼저 풀어 주세요.")
                row["pinned"] = True
            elif not pinned:
                row.pop("pinned", None)
            with self._connect() as conn:
                conn.execute("UPDATE chats SET messages_json = ?, updated_at = ? WHERE scope_key = ?",
                             (json.dumps(messages, ensure_ascii=False), now_iso(), scope_key))
        return {"message_id": message_id, "pinned": pinned}

    def reset_chat(self, scope_key: str) -> dict:
        with self._lock:
            cur = self.get_chat(scope_key)
            if cur.get("messages"):
                self._archive_to_trash("chat", scope_key, {"chat": cur})
            with self._connect() as conn:
                conn.execute("DELETE FROM chats WHERE scope_key = ?", (scope_key,))
        return self.get_chat(scope_key)

    # ---------------------------------------------------------------- 기존 자료 1회 안전 이관 (원본 무손상!)
