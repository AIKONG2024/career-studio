"""휴지통: 지우기 전 사본 남기기, 목록, 되살리기(CareerDB 의 메서드 묶음)."""
import copy
import datetime
import json
import pathlib
import re
import secrets
import shutil

import application_level as v3_application_level
import research_notes
import posting_review
import target_decision
import osutil
import output_history as v3_history
import results as v3_results
from db_common import (
    SAFE_BUNDLE_RE, SAFE_ID_RE, VALID_KINDS, VALID_STATUS, TrashAlreadyRestoredError, TrashParentMissingError,
    _safe_child_dir, default_blocks, new_id, nfc, normalize_numbers, now_iso,
)



class TrashMixin:
    """휴지통."""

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
            osutil.rename(staging, bundle)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return bundle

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
            osutil.replace(staging, meta_path)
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
        """휴지통의 소스 · 지원할 곳 · 서류를 DB와 파일로 되살린다. 같은 번호가 이미 있으면 새 번호로 배정한다.

        고친 시각(updated_at)은 지우기 전 그대로 둔다: 내용이 같은 판이므로, 지워진 동안 치고 있던 창이 이어서 저장할 수 있다.
        지우기 전보다 오래된 판을 보던 창은 그대로 충돌로 알린다.
        """
        with self._lock:
            result = self._restore_trash(bundle_id)
            self._mirror_bundle_restored(bundle_id, result["id"])
            return result

    def _restore_trash(self, bundle_id: str) -> dict:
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
                            src.get("updated_at") or now,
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
                            tgt.get("updated_at") or now,
                        ),
                    )
                    if "application_level" in tgt:
                        v3_application_level.write(conn, restored_tid, tgt["application_level"])
                    notes = tgt.get(research_notes.FIELD)
                    if isinstance(meta.get("posting_review"), dict):
                        posting_review.write(conn, restored_tid, meta["posting_review"])
                    if isinstance(notes, str) and notes:
                        research_notes.write(conn, restored_tid, research_notes.validate(notes))
                    status = target_decision.validate_status(tgt.get("decision_status", ""))
                    memo = target_decision.validate_memo(tgt.get("decision_memo", ""))
                    if status or memo:
                        target_decision.write(conn, restored_tid, status, memo)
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
                                o.get("updated_at") or now,
                            ),
                        )
                    res = meta.get("result") or {}
                    if res:
                        v3_results.write(conn, restored_tid, res.get("result"), res.get("interview_date"))
                    for old_oid, items in (meta.get("history") or {}).items():
                        if old_oid in oid_map:
                            v3_history.insert(conn, oid_map[old_oid], list(reversed(items)))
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
                        out.get("updated_at") or now,
                    ),
                )

                v3_history.insert(conn, restored_oid, list(reversed(meta.get("history") or [])))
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
