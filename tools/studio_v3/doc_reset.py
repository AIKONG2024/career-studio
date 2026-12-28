#!/usr/bin/env python3
"""맞춤 이력서·16:9 포트폴리오 개별 '소스 기준 초기화' 백업(career_db/휴지통/)과 1회성 되돌리기."""
import copy
import json
import pathlib
import re

VALID_RESET_SCOPES = ("all", "resume", "portfolio")
RESTORE_SCOPES = ("resume", "portfolio")
_BACKUP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,140}$")


class ResetAlreadyRestoredError(Exception):
    """이미 한 번 되돌린 초기화 백업을 다시 되돌리려 할 때."""


def normalize_scope(raw) -> str:
    scope = str(raw or "all").strip().lower()
    if scope not in VALID_RESET_SCOPES:
        raise ValueError("초기화 범위는 all, resume, portfolio 중 하나여야 합니다.")
    return scope


def archive_before_reset(db, target_id: str, doc_kind: str, output_obj: dict) -> dict:
    """초기화로 덮어쓰기 전에 기존 서류를 career_db/휴지통/ 에 한 벌 남긴다."""
    bundle = db._archive_to_trash(
        "output_reset",
        output_obj["id"],
        {
            "target_id": str(target_id),
            "doc_kind": str(doc_kind),
            "output": db.as_stored(output_obj),   # 맞춰 읽은 것이 아니라 저장된 것
        },
    )
    return {
        "backup_id": bundle.name,
        "output_id": output_obj["id"],
        "doc_kind": doc_kind,
    }


def restore_reset_backup(db, target_id: str, backup_id: str, scope: str, *,
                         expected_updated_at=None) -> dict:
    """career_db/휴지통/<backup_id>/meta.json 에서 직전 초기화 내용을 1회만 복구한다."""
    bid = str(backup_id or "").strip()
    sc = str(scope or "").strip().lower()
    if not _BACKUP_ID_RE.match(bid):
        raise ValueError("올바르지 않은 백업 번호예요.")
    if sc not in RESTORE_SCOPES:
        raise ValueError("되돌릴 서류 종류는 resume 또는 portfolio 여야 해요.")

    trash_root = db.trash_dir.resolve()
    meta_path = (trash_root / bid / "meta.json").resolve()
    try:
        meta_path.relative_to(trash_root)
    except ValueError:
        raise ValueError("올바르지 않은 백업 경로예요.")
    if not meta_path.is_file():
        raise KeyError("되돌릴 초기화 백업을 찾을 수 없어요.")

    with db._write_transaction():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            raise ValueError("백업 파일을 읽지 못했어요.")

        if meta.get("kind") != "output_reset":
            raise PermissionError("초기화 백업이 아니에요.")
        if str(meta.get("target_id") or "") != str(target_id):
            raise PermissionError("다른 지원 기업의 백업은 되돌릴 수 없어요.")
        if str(meta.get("doc_kind") or "") != sc:
            raise PermissionError("서류 종류가 맞지 않아 되돌릴 수 없어요.")
        if meta.get("restored_at") or bid in db._restored_bundle_ids():
            raise ResetAlreadyRestoredError("이미 되돌린 초기화예요.")

        saved_out = meta.get("output")
        if not isinstance(saved_out, dict) or not isinstance(saved_out.get("content"), dict):
            raise ValueError("백업에 복구할 서류 내용이 없어요.")

        det = db.get_target_detail(target_id)
        if not det:
            raise KeyError("지원 기업을 찾을 수 없어요.")

        saved_oid = str(saved_out.get("id") or "")
        cur_out = next(
            (o for o in (det.get("outputs") or []) if o["id"] == saved_oid and o["kind"] == sc),
            None,
        )
        if not cur_out:
            raise KeyError("되돌릴 대상 서류를 찾을 수 없어요.")

        import conflict
        conflict.check_document_version(cur_out, expected_updated_at)
        backup = archive_before_reset(db, target_id, sc, cur_out)
        db.update_output(cur_out["id"], {"content": copy.deepcopy(saved_out["content"]), "snapshot": True})
        db._mark_bundle_restored(bid, cur_out["id"])

        result = {
            "restored": True,
            "scope": sc,
            "output_id": cur_out["id"],
            "backup_id": bid,
            "backup": backup,
            "target": db.get_target_detail(target_id),
        }

    db._mirror_bundle_restored(bid, result["output_id"])
    return result
