"""DB 의 표 만들기, 판 올리기, 옛 자료 옮기기(CareerDB 의 메서드 묶음)."""
import datetime
import json
import pathlib
import re
import secrets
import sqlite3

import application_level as v3_application_level
import output_history as v3_history
import results as v3_results
from db_common import MAX_UPLOAD_BYTES, SCHEMA_VERSION, SchemaMigrationError, _safe_json_loads, nfc

SCHEMA_SQL = """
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


class SchemaMixin:
    """표와 판, 옛 자료 옮기기."""

    @staticmethod
    def _ddl_statements() -> list:
        out = []
        schema = SCHEMA_SQL + v3_history.SCHEMA_SQL + v3_results.SCHEMA_SQL + v3_application_level.SCHEMA_SQL
        for raw in schema.split(";"):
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
