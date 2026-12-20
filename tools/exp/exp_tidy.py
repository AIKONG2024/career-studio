#!/usr/bin/env python3
"""경험 일괄 정리(exp tidy)의 사본 백업 · 일괄 되돌리기(롤백) · 양식 버전 이관기(L-129).

사용자의 글을 한꺼번에 고치기 전에 원본 사본을 `.기록/tidy/<시각>/`에 남기고,
원할 때 한 번에 되돌릴 수 있게 한다. 모든 파일 쓰기는 원자적 저장과 UTF-8,
경로는 pathlib 과 posix 표기를 써서 Mac 과 윈도우에서 똑같이 돈다.
"""
import copy
import hashlib
import json
import pathlib
import re
import shutil

TIDY_SUBDIR = "tidy"
MANIFEST = "manifest.json"
STAMP_RE = re.compile(r"^\d{8}-\d{6}(?:_\d{2})?$")
KEEP_BACKUPS = 20


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ver_tuple(ver) -> tuple:
    parts = []
    for bit in str(ver or "0").split("."):
        try:
            parts.append(int(bit))
        except ValueError:
            parts.append(0)
    return tuple(parts) or (0,)


def _safe_rel(rel: str) -> pathlib.PurePosixPath:
    p = pathlib.PurePosixPath(str(rel or ""))
    if not rel or p.is_absolute() or ".." in p.parts or "\\" in rel:
        raise ValueError("잘못된 상대 경로: %s" % rel)
    return p


def backup_root(ws) -> pathlib.Path:
    return ws.root / ".기록" / TIDY_SUBDIR


# ---------------------------------------------------------------- 양식 버전 자동 이관 훅

def _migrate_project_to_0_8(raw: dict) -> dict:
    """예전 프로젝트 양식(0.8 이전)을 0.8 호환 모양으로 보강한다(기존 글은 지우지 않는다)."""
    out = copy.deepcopy(raw)
    eps = out.get("episodes")
    if isinstance(eps, list):
        for ep in eps:
            if not isinstance(ep, dict):
                continue
            if "answers" not in ep or not isinstance(ep.get("answers"), dict):
                ep["answers"] = {}
            if "answers_from" not in ep or not isinstance(ep.get("answers_from"), dict):
                ep["answers_from"] = {}
            if "ai_made" not in ep or not isinstance(ep.get("ai_made"), dict):
                ep["ai_made"] = {}
            if "arrange" not in ep or not isinstance(ep.get("arrange"), dict):
                ep["arrange"] = {"state": "없음", "asked": None, "made": None, "decided": None, "by": None}
            if "arranged" not in ep or not isinstance(ep.get("arranged"), dict):
                ep["arranged"] = {}
    return out


def _migrate_draft_to_0_7(raw: dict) -> dict:
    """예전 조립본 양식(0.7 이전)을 0.7 호환 모양으로 보강한다(기존 글은 지우지 않는다)."""
    out = copy.deepcopy(raw)
    if "sub_questions" not in out or not isinstance(out.get("sub_questions"), list):
        out["sub_questions"] = []
    slots = out.get("slots")
    if isinstance(slots, list):
        for sl in slots:
            if isinstance(sl, dict) and "ai_draft" not in sl:
                sl["ai_draft"] = False
    return out


# (종류, 목표 판, 변환 함수): 현재 양식 판보다 오래된 문서에 차례로 적용한다.
MIGRATIONS = [
    ("project", "0.8", _migrate_project_to_0_8),
    ("draft", "0.7", _migrate_draft_to_0_7),
]


def migrate_doc(ws, kind: str, raw: dict) -> tuple:
    """오래된 양식 문서를 현재 판에 맞게 단계별로 이관한다. (이관된 문서, 적용한 이관 목록)."""
    if not isinstance(raw, dict):
        return raw, []
    cur_ver = _ver_tuple(raw.get("form"))
    target_ver = _ver_tuple(ws.forms.draft_version if kind in ("draft", "posting", "company") else ws.forms.version)
    doc = raw
    applied = []
    for m_kind, m_ver, fn in MIGRATIONS:
        if m_kind != kind:
            continue
        mv = _ver_tuple(m_ver)
        if cur_ver < mv <= target_ver:
            doc = fn(doc)
            applied.append("%s->%s" % (raw.get("form") or "0", m_ver))
    return doc, applied


# ---------------------------------------------------------------- 사본 만들기 · 목록 · 되돌리기

def _prune_old_backups(base: pathlib.Path) -> None:
    if not base.is_dir():
        return
    dirs = sorted([p for p in base.iterdir() if p.is_dir() and STAMP_RE.fullmatch(p.name)], key=lambda p: p.name, reverse=True)
    for old in dirs[KEEP_BACKUPS:]:
        shutil.rmtree(old, ignore_errors=True)


def run_tidy(ws) -> list:
    """일괄 정리 전에 모든 대상 파일의 사본을 남기고, 양식 이관과 정리를 실행한다.

    실제로 바뀐 파일이 하나도 없으면 빈 사본 폴더는 치우고, 바뀐 파일이 있으면
    `ws.last_tidy_backup` 에 되돌리기 시각(stamp)을 남긴다.
    """
    import exp

    keys = (
        ws.project_ids()
        + [k for k in ("me", "views") if ws.ref(k).path.exists()]
        + ws.draft_keys()
        + ws.posting_keys()
        + ws.company_keys()
    )
    refs = [ws.ref(k) for k in keys]
    base = backup_root(ws)
    base.mkdir(parents=True, exist_ok=True)
    stamp0 = ws.clock().strftime("%Y%m%d-%H%M%S")
    stamp, n = stamp0, 1
    while (base / stamp).exists():
        n += 1
        stamp = "%s_%02d" % (stamp0, n)
    snap_dir = base / stamp
    snap_files_dir = snap_dir / "files"

    snapshots = []
    for ref in refs:
        if not ref.path.is_file():
            continue
        rel = ref.path.resolve().relative_to(ws.root.resolve()).as_posix()
        raw_bytes = ref.path.read_bytes()
        dest = snap_files_dir.joinpath(*rel.split("/"))
        ws._atomic_write(dest, raw_bytes, prefix=".사본-")
        snapshots.append({"rel": rel, "sha256": _sha(raw_bytes), "size": len(raw_bytes)})

    out = []
    changed = []
    for ref in refs:
        try:
            raw, h = ws.load_raw(ref)
            migrated, _ = migrate_doc(ws, ref.kind, raw)
            ws.save(migrated, h, ref.key)
            now_h = exp.file_hash(ref.path.read_bytes())
            if now_h == h:
                out.append((ref.file, "그대로"))
            else:
                out.append((ref.file, "맞췄다"))
                changed.append(ref.path.resolve().relative_to(ws.root.resolve()).as_posix())
        except exp.ExpError as e:
            out.append((ref.file, "못 맞췄다: %s" % e.message))

    if changed:
        manifest = {
            "stamp": stamp,
            "created_at": ws.now_stamp(),
            "changed": changed,
            "files": snapshots,
        }
        ws._atomic_write(snap_dir / MANIFEST, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), prefix=".목록-")
        ws.last_tidy_backup = stamp
        _prune_old_backups(base)
    else:
        shutil.rmtree(snap_dir, ignore_errors=True)
        ws.last_tidy_backup = None

    ws.write_rendered()
    return out


def list_backups(ws) -> list:
    """남아 있는 일괄 정리 사본 목록(최신순)."""
    base = backup_root(ws)
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir(), key=lambda p: p.name, reverse=True):
        if not d.is_dir() or not STAMP_RE.fullmatch(d.name):
            continue
        mf = d / MANIFEST
        if not mf.is_file():
            continue
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        out.append({
            "stamp": d.name,
            "created_at": str(data.get("created_at") or ""),
            "count": len(data.get("files") or []),
            "changed": list(data.get("changed") or []),
        })
    return out


def rollback(ws, stamp=None) -> dict:
    """일괄 정리 직전 사본으로 모든 파일을 되돌린다. stamp 가 없으면 가장 최근 사본을 쓴다."""
    import exp

    backups = list_backups(ws)
    if not backups:
        raise exp.ExpError("not_found", "되돌릴 일괄 정리 사본이 없다")
    target_stamp = stamp if stamp else backups[0]["stamp"]
    if not isinstance(target_stamp, str) or not STAMP_RE.fullmatch(target_stamp):
        raise exp.ExpError("bad", "사본의 시각 이름이 틀렸다: %s" % target_stamp)
    snap_dir = backup_root(ws) / target_stamp
    mf = snap_dir / MANIFEST
    if not mf.is_file():
        raise exp.ExpError("not_found", "그런 일괄 정리 사본이 없다: %s" % target_stamp)
    try:
        manifest = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise exp.ExpError("bad_file", "사본 목록을 읽지 못했다: %s" % e)

    entries = manifest.get("files") or []
    snap_files_dir = snap_dir / "files"
    prepared = []
    for item in entries:
        rel = item.get("rel")
        try:
            pure = _safe_rel(rel)
        except ValueError as e:
            raise exp.ExpError("bad_file", str(e))
        src = snap_files_dir.joinpath(*pure.parts)
        if not src.is_file():
            raise exp.ExpError("bad_file", "사본 파일이 빠져 있다: %s" % rel)
        raw_bytes = src.read_bytes()
        expected_sha = item.get("sha256")
        if expected_sha and _sha(raw_bytes) != expected_sha:
            raise exp.ExpError("bad_file", "사본 파일의 지문이 맞지 않는다: %s" % rel)
        dst = ws.root.joinpath(*pure.parts)
        prepared.append((rel, dst, raw_bytes))

    restored = []
    with ws.lock():
        for rel, dst, raw_bytes in prepared:
            ws._atomic_write(dst, raw_bytes, prefix=".복구-")
            restored.append(rel)
    ws.write_rendered()
    return {"stamp": target_stamp, "files": restored}
