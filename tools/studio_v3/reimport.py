#!/usr/bin/env python3
"""커리어 스튜디오 v3 경험 일화 다시 옮기기 도구(tools/studio_v3/reimport.py).

사용법:
  python3 tools/studio_v3/reimport.py --root <폴더> plan
  python3 tools/studio_v3/reimport.py --root <폴더> apply [--unconfirm-auto] [--even-if-running]

원칙:
- 경험/(P*.json) 파일은 읽기만 하고 절대 고치거나 지우지 않는다.
- plan 은 DB 를 읽기 전용으로만 열어 아무것도 바꾸지 않는다.
- apply 는 시작 전에 SQLite 온라인 백업 API 로 career_db/휴지통/ 아래에 사본을 남기고,
  서버가 떠 있으면(--even-if-running 없이) 멈춘다.
- 한 번도 옮기지 않은 일화만 draft 로 더하고, 사용자가 지운 소스는 되살리지 않으며,
  이미 옮겨 온 소스의 제목·글·상태·태그는 건드리지 않고 빈 숫자만 채운다.
"""
import argparse
import datetime
import json
import pathlib
import secrets
import sqlite3
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT / "tools", ROOT / "tools" / "exp", ROOT / "tools" / "studio"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

import db as v3_db  # noqa: E402
import server as v3_server  # noqa: E402

# 일화 칸 -> 스튜디오 소스 칸 단일 대응표 (README '내 경험 옮겨 오기와 숫자의 확인' 절과 일치)
EPISODE_FIELD_MAP = (
    ("summary", ("one_line",), (), "한 줄 요약 그대로"),
    ("context", ("record.situation", "record.task"), ("answers.what", "answers.part"), "정리된 기록 우선, 없으면 물음의 답"),
    ("decision", ("record.why", "record.obstacle"), ("answers.why",), "정리된 기록 우선, 없으면 물음의 답"),
    ("action", ("record.action",), ("answers.how",), "정리된 기록 우선, 없으면 물음의 답 (+ my_part)"),
    ("result_metric", ("numbers[checked=확인됨]",), (), "확인됨이고 '쓰지 않음'이 아닌 숫자만 표시"),
    ("result_qual", ("record.result", "record.report"), ("answers.after",), "정리된 기록 우선, 없으면 물음의 답"),
    ("insight", ("record.learned", "record.regret", "record.link"), ("answers.learn",), "정리된 기록 우선, 없으면 물음의 답"),
)


def _clean_text(val) -> str:
    return v3_db.nfc(str(val or "")).strip()


def _join_parts(parts: list) -> str:
    kept = []
    for p in parts:
        s = _clean_text(p)
        if s and s not in kept:
            kept.append(s)
    return "\n\n".join(kept)


def _format_verified_metrics(numbers: list) -> str:
    """확인됨이면서 '쓰지 않음'이 아닌 숫자만 result_metric 문장으로 만든다."""
    schema = v3_db.get_number_schema()
    checks = schema["checks"]
    publics = schema["publics"]
    verified_val = checks[0] if checks else "확인됨"
    forbid_public = publics[-1] if publics else "쓰지 않음"
    parts = []
    for num in numbers:
        if num.get("checked") != verified_val:
            continue
        if num.get("public") == forbid_public:
            continue
        val = _clean_text(num.get("value"))
        meaning = _clean_text(num.get("meaning"))
        if val and meaning:
            parts.append("%s (%s)" % (val, meaning))
        elif val:
            parts.append(val)
    return ", ".join(parts)


def episode_to_source_payload(pdoc: dict, ep: dict, index: int = 1) -> dict:
    """경험 프로젝트(pdoc)의 일화 하나(ep)를 스튜디오 experience 소스 입력 모양으로 글자 그대로 옮긴다."""
    pid = _clean_text(pdoc.get("id")) or "P00"
    ep_id = _clean_text(ep.get("id")) or ("%s-E%d" % (pid, index))
    rec = ep.get("record") if isinstance(ep.get("record"), dict) else {}
    ans = ep.get("answers") if isinstance(ep.get("answers"), dict) else {}

    numbers = v3_db.normalize_numbers(ep.get("numbers") or [])

    ctx_rec = _join_parts([rec.get("situation"), rec.get("task")])
    ctx_val = ctx_rec if ctx_rec else _join_parts([ans.get("what"), ans.get("part")])

    dec_rec = _join_parts([rec.get("why"), rec.get("obstacle")])
    dec_val = dec_rec if dec_rec else _clean_text(ans.get("why"))

    act_rec = _clean_text(rec.get("action"))
    act_base = act_rec if act_rec else _clean_text(ans.get("how"))
    my_part = _clean_text(ep.get("my_part"))
    if my_part and my_part not in act_base and my_part not in ctx_val:
        act_val = _join_parts([act_base, my_part])
    else:
        act_val = act_base

    qual_rec = _join_parts([rec.get("result"), rec.get("report")])
    qual_val = qual_rec if qual_rec else _clean_text(ans.get("after"))

    ins_rec = _join_parts([rec.get("learned"), rec.get("regret"), rec.get("link")])
    ins_val = ins_rec if ins_rec else _clean_text(ans.get("learn"))

    blocks = {
        "summary": _clean_text(ep.get("one_line")),
        "context": ctx_val,
        "decision": dec_val,
        "action": act_val,
        "result_metric": _format_verified_metrics(numbers),
        "result_qual": qual_val,
        "insight": ins_val,
    }

    period = _clean_text(ep.get("when"))
    if not period:
        period = " ~ ".join(x for x in (_clean_text(pdoc.get("period_from")), _clean_text(pdoc.get("period_to"))) if x)

    raw_tags = (
        list(ep.get("types") or [])
        + list(ep.get("skills") or [])
        + list(ep.get("tech") or [])
        + list(pdoc.get("tools") or [])
    )
    tags = list(dict.fromkeys(_clean_text(t) for t in raw_tags if _clean_text(t)))[:60]

    return {
        "origin_ref": ep_id,
        "kind": "experience",
        "title": _clean_text(ep.get("title")) or _clean_text(pdoc.get("title")) or ep_id,
        "org": _clean_text(pdoc.get("org")),
        "period": period,
        "status": "draft",
        "blocks": blocks,
        "numbers": numbers,
        "tags": tags,
    }


def project_without_episodes_payload(pdoc: dict, fallback_id: str) -> dict:
    """일화가 아직 없는 프로젝트(P*.json)를 draft 경험 소스로 옮긴다."""
    pid = _clean_text(pdoc.get("id")) or _clean_text(fallback_id)
    summary_obj = pdoc.get("summary") if isinstance(pdoc.get("summary"), dict) else {}
    period = " ~ ".join(x for x in (_clean_text(pdoc.get("period_from")), _clean_text(pdoc.get("period_to"))) if x)
    tags = list(dict.fromkeys(_clean_text(t) for t in (pdoc.get("tools") or []) if _clean_text(t)))[:60]
    blocks = {
        "summary": _clean_text(summary_obj.get("did")),
        "context": _clean_text(summary_obj.get("background")),
        "decision": "",
        "action": _clean_text(summary_obj.get("role")),
        "result_metric": "",
        "result_qual": _clean_text(summary_obj.get("outcome")),
        "insight": "",
    }
    return {
        "origin_ref": pid,
        "kind": "experience",
        "title": _clean_text(pdoc.get("title")) or pid,
        "org": _clean_text(pdoc.get("org")),
        "period": period,
        "status": "draft",
        "blocks": blocks,
        "numbers": [],
        "tags": tags,
    }


def compute_episode_unmapped(ep: dict) -> dict:
    """소스의 일곱 칸으로 옮겨 가지 못하고 원래 경험 파일에 남는 글의 글자 수를 항목별로 센다."""
    rec = ep.get("record") if isinstance(ep.get("record"), dict) else {}
    ans = ep.get("answers") if isinstance(ep.get("answers"), dict) else {}

    by_field = {}

    def _add(name: str, chars: int):
        if chars > 0:
            by_field[name] = by_field.get(name, 0) + chars

    memo_chars = sum(len(_clean_text(m.get("text"))) for m in (ep.get("memos") or []) if isinstance(m, dict))
    _add("memos", memo_chars)

    piece_chars = sum(len(_clean_text(p.get("text"))) for p in (ep.get("pieces") or []) if isinstance(p, dict))
    _add("pieces", piece_chars)

    seed_chars = sum(len(_clean_text(s.get("text"))) for s in (ep.get("seed") or []) if isinstance(s, dict))
    _add("seed", seed_chars)

    _add("record.people", len(_clean_text(rec.get("people"))))

    ask_a_chars = sum(len(_clean_text(a.get("a"))) for a in (ep.get("asks") or []) if isinstance(a, dict))
    _add("asks.a", ask_a_chars)

    fup_a_chars = sum(len(_clean_text(f.get("a"))) for f in (ep.get("followups") or []) if isinstance(f, dict))
    _add("followups.a", fup_a_chars)

    # record 가 우선 쓰여서 덮이지 않고 남은 answers 글자 수
    shadow_pairs = (
        (bool(_clean_text(rec.get("situation")) or _clean_text(rec.get("task"))), ("what", "part")),
        (bool(_clean_text(rec.get("why")) or _clean_text(rec.get("obstacle"))), ("why",)),
        (bool(_clean_text(rec.get("action"))), ("how",)),
        (bool(_clean_text(rec.get("result")) or _clean_text(rec.get("report"))), ("after",)),
        (bool(_clean_text(rec.get("learned")) or _clean_text(rec.get("regret")) or _clean_text(rec.get("link"))), ("learn",)),
    )
    shadow_chars = 0
    for rec_used, ans_keys in shadow_pairs:
        if rec_used:
            for ak in ans_keys:
                shadow_chars += len(_clean_text(ans.get(ak)))
    _add("answers_shadowed", shadow_chars)

    return {
        "total_chars": sum(by_field.values()),
        "by_field": by_field,
    }


def _legacy_would_auto_confirm_project(pdoc: dict, old_studio_dir: pathlib.Path) -> bool:
    """옛 migrate_legacy_if_needed 의 규칙(채워진 블록 >= 4)으로 자동 확정 대상이었는지 계산한다."""
    pid = _clean_text(pdoc.get("id"))
    ext_path = old_studio_dir / "projects" / ("%s.json" % pid)
    ext = {}
    if ext_path.is_file():
        try:
            ext = json.loads(ext_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            ext = {}
    summary_obj = pdoc.get("summary") or {}
    eps = pdoc.get("episodes") or []
    first_ep = eps[0] if eps else {}
    ep_rec = first_ep.get("record") or {}

    metrics = ext.get("metrics") or []
    metric_str = ""
    if metrics:
        m0 = metrics[0]
        if m0.get("before") and m0.get("after"):
            metric_str = "%s: %s → %s" % (m0.get("name") or "성과", m0["before"], m0["after"])
        else:
            metric_str = "%s %s" % (m0.get("name") or "", m0.get("after") or m0.get("delta") or "")
        if m0.get("note"):
            metric_str += " (%s)" % m0["note"]

    tradeoffs = ext.get("tradeoffs") or []
    dec_str = ""
    if tradeoffs:
        t0 = tradeoffs[0]
        dec_str = ("%s — %s" % (t0.get("decision") or "", t0.get("why") or "")).strip(" —")
    elif ep_rec.get("why"):
        dec_str = ep_rec["why"]

    blocks = {
        "summary": ext.get("tagline") or summary_obj.get("did") or first_ep.get("one_line") or "",
        "context": ext.get("problem") or summary_obj.get("background") or ep_rec.get("situation") or "",
        "decision": dec_str,
        "action": ext.get("my_share") or ep_rec.get("action") or "",
        "result_metric": metric_str.strip(),
        "result_qual": summary_obj.get("outcome") or ep_rec.get("result") or (" / ".join(ext.get("highlights") or [])[:180]),
        "insight": ep_rec.get("learned") or ext.get("limitations") or "",
    }
    filled_cnt = sum(1 for v in blocks.values() if str(v).strip())
    return filled_cnt >= 4


def _assemble_legacy_slots(qdoc: dict) -> str:
    """예전 글 쓰는 프로그램의 조립본(Q*.json) slots 를 exp.py:final_text 와 같은 규칙으로 잇는다."""
    slots = qdoc.get("slots") if isinstance(qdoc.get("slots"), list) else []
    out = ""
    after_subtitle = False
    for s in slots:
        if not isinstance(s, dict):
            continue
        t = _clean_text(s.get("text"))
        if not t:
            continue
        is_sub = str(s.get("key") or "") == "H" or _clean_text(s.get("label")) == "소제목"
        if not out:
            out = t
        else:
            sep = "\n" if (after_subtitle or bool(s.get("para"))) else " "
            out = out + sep + t
        after_subtitle = is_sub
    return out


def _scan_legacy_applications(root_p: pathlib.Path) -> list:
    """작성/<공고 폴더>/ 아래의 공고.json 과 Q*.json(자소서 문항)을 읽기 전용으로 훑어 목록을 만든다."""
    write_dir = next((p for p in root_p.iterdir() if p.is_dir() and v3_db.nfc(p.name) == "작성"), None) if root_p.is_dir() else None
    if not write_dir or not write_dir.is_dir():
        return []
    apps = []
    for folder in sorted(write_dir.iterdir(), key=lambda p: v3_db.nfc(p.name)):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        folder_key = v3_db.nfc(folder.name)
        posting_fp = next((p for p in folder.iterdir() if p.is_file() and v3_db.nfc(p.name) == "공고.json"), None)
        pdoc = {}
        if posting_fp is not None:
            try:
                loaded = json.loads(posting_fp.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    pdoc = loaded
            except Exception:
                pdoc = {}

        q_files = sorted(
            [p for p in folder.iterdir() if p.is_file() and p.name.startswith("Q") and p.suffix == ".json"],
            key=lambda p: v3_db.nfc(p.name),
        )
        essays = []
        for idx, qfp in enumerate(q_files, 1):
            try:
                qdoc = json.loads(qfp.read_text(encoding="utf-8"))
                if not isinstance(qdoc, dict):
                    continue
            except Exception:
                continue
            essay_key = _clean_text(qdoc.get("id")) or ("%s/%s" % (folder_key, v3_db.nfc(qfp.stem)))
            raw_qno = qdoc.get("q_no")
            try:
                q_no = int(raw_qno) if raw_qno is not None else idx
            except (TypeError, ValueError):
                q_no = idx
            raw_lim = qdoc.get("limit")
            try:
                lim = int(raw_lim) if raw_lim is not None and int(raw_lim) > 0 else None
            except (TypeError, ValueError):
                lim = None
            raw_rule = _clean_text(qdoc.get("count_rule"))
            count_rule = "바이트" if "바이트" in raw_rule else "공백 제외" if "제외" in raw_rule else "공백 포함"
            eps = [_clean_text(e) for e in (qdoc.get("episodes") or []) if _clean_text(e)]
            essays.append({
                "essay_key": essay_key,
                "folder_key": folder_key,
                "q_no": q_no,
                "title": _clean_text(qdoc.get("question")) or ("문항 %d" % q_no),
                "limit_chars": lim,
                "count_rule": count_rule,
                "text": _assemble_legacy_slots(qdoc),
                "episodes": eps,
                "claim": _clean_text(qdoc.get("claim")),
                "why_episode": _clean_text(qdoc.get("why_episode")),
                "company_hint": _clean_text(qdoc.get("company")),
                "role_hint": _clean_text(qdoc.get("posting")),
            })
        essays.sort(key=lambda e: (e["q_no"], e["essay_key"]))

        if not pdoc and not essays:
            continue

        parts = folder_key.split("_", 1)
        company = (
            _clean_text(pdoc.get("company"))
            or (essays[0]["company_hint"] if essays else "")
            or parts[0].strip()
            or "새 기업"
        )
        role = (
            _clean_text(pdoc.get("title"))
            or (essays[0]["role_hint"] if essays else "")
            or (parts[1].strip() if len(parts) > 1 else "")
        )
        apps.append({
            "folder_key": folder_key,
            "company": company,
            "role": role,
            "deadline": _clean_text(pdoc.get("deadline")),
            "url": _clean_text(pdoc.get("url")),
            "posting_text": _clean_text(pdoc.get("text")),
            "essays": essays,
        })
    return apps


def _read_db_snapshot(root: pathlib.Path) -> dict:
    """DB 파일을 전혀 고치지 않고(읽기 전용 URI) sources · targets · outputs · settings 를 읽는다."""
    db_path = root / "career_db" / "career.db"
    if not db_path.is_file():
        return {
            "exists": False,
            "has_numbers_col": False,
            "sources": [],
            "targets": [],
            "outputs": [],
            "legacy_migrated": None,
            "reimport_history": [],
            "reimport_legacy_targets": {},
            "reimport_legacy_essays": {},
        }
    uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        sources = []
        targets = []
        outputs = []
        has_numbers_col = False
        if "sources" in tables:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(sources)").fetchall()}
            has_numbers_col = "numbers_json" in cols
            rows = conn.execute("SELECT * FROM sources").fetchall()
            for r in rows:
                nums = v3_db.normalize_numbers(json.loads(r["numbers_json"] or "[]")) if has_numbers_col else []
                sources.append({
                    "id": r["id"],
                    "kind": r["kind"],
                    "title": r["title"],
                    "status": r["status"],
                    "blocks": json.loads(r["blocks_json"] or "{}"),
                    "numbers": nums,
                    "origin_ref": r["origin_ref"] or "",
                    "created_at": r["created_at"] or "",
                    "updated_at": r["updated_at"] or "",
                })
        if "targets" in tables:
            for r in conn.execute("SELECT id, company, role, stage FROM targets").fetchall():
                targets.append({
                    "id": r["id"],
                    "company": v3_db.nfc(r["company"] or ""),
                    "role": v3_db.nfc(r["role"] or ""),
                    "stage": r["stage"] or "",
                })
        if "outputs" in tables:
            for r in conn.execute("SELECT id, target_id, kind, title, content_json FROM outputs").fetchall():
                try:
                    cobj = json.loads(r["content_json"] or "{}")
                    if not isinstance(cobj, dict):
                        cobj = {}
                except ValueError:
                    cobj = {}
                outputs.append({
                    "id": r["id"],
                    "target_id": r["target_id"],
                    "kind": r["kind"],
                    "title": v3_db.nfc(r["title"] or ""),
                    "legacy_origin": v3_db.nfc(str(cobj.get("legacy_origin") or "")),
                })
        legacy_migrated = None
        reimport_history = []
        reimport_legacy_targets = {}
        reimport_legacy_essays = {}
        if "settings" in tables:
            lm_row = conn.execute("SELECT value_json FROM settings WHERE key='legacy_migrated'").fetchone()
            if lm_row:
                try:
                    legacy_migrated = json.loads(lm_row["value_json"])
                except ValueError:
                    legacy_migrated = lm_row["value_json"]
            rh_row = conn.execute("SELECT value_json FROM settings WHERE key='reimport_history'").fetchone()
            if rh_row:
                try:
                    got = json.loads(rh_row["value_json"])
                    if isinstance(got, list):
                        reimport_history = [str(x) for x in got]
                except ValueError:
                    pass
            rt_row = conn.execute("SELECT value_json FROM settings WHERE key='reimport_legacy_targets'").fetchone()
            if rt_row:
                try:
                    got = json.loads(rt_row["value_json"])
                    if isinstance(got, dict):
                        reimport_legacy_targets = {v3_db.nfc(str(k)): str(v) for k, v in got.items()}
                except ValueError:
                    pass
            re_row = conn.execute("SELECT value_json FROM settings WHERE key='reimport_legacy_essays'").fetchone()
            if re_row:
                try:
                    got = json.loads(re_row["value_json"])
                    if isinstance(got, dict):
                        reimport_legacy_essays = {v3_db.nfc(str(k)): str(v) for k, v in got.items()}
                except ValueError:
                    pass
        return {
            "exists": True,
            "has_numbers_col": has_numbers_col,
            "sources": sources,
            "targets": targets,
            "outputs": outputs,
            "legacy_migrated": legacy_migrated,
            "reimport_history": reimport_history,
            "reimport_legacy_targets": reimport_legacy_targets,
            "reimport_legacy_essays": reimport_legacy_essays,
        }
    finally:
        conn.close()


def build_plan(root) -> dict:
    """경험/(P*.json) 과 career_db/career.db 를 견줘 (가)~(라) 와 미이관 글 통계를 계산한다(읽기 전용)."""
    root_p = pathlib.Path(root).resolve()
    exp_dir = root_p / "경험"
    old_studio = root_p / "스튜디오"
    snap = _read_db_snapshot(root_p)

    sources = snap["sources"]
    exp_by_ref = {s["origin_ref"]: s for s in sources if s["kind"] == "experience" and s["origin_ref"]}
    has_legacy_migrated = snap["legacy_migrated"] is not None
    history_set = set(snap["reimport_history"])

    to_add = []
    deleted_in_db = []
    numbers_to_fill = []
    auto_confirmed = []
    user_confirmed_migrated = []
    already_present = 0
    unmapped_ep_count = 0
    unmapped_total_chars = 0
    unmapped_by_field = {}
    pdoc_by_id = {}

    if exp_dir.is_dir():
        for fp in sorted(exp_dir.glob("P*.json")):
            try:
                pdoc = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            pid = _clean_text(pdoc.get("id")) or fp.stem
            pdoc_by_id[pid] = pdoc
            eps = pdoc.get("episodes") or []

            if not eps:
                if pid in exp_by_ref:
                    already_present += 1
                elif has_legacy_migrated or pid in history_set:
                    deleted_in_db.append({
                        "project_id": pid,
                        "origin_ref": pid,
                        "reason": "이전 이관에 포함되었으나 현재 DB에 없음(삭제 추정)",
                    })
                else:
                    to_add.append({
                        "project_id": pid,
                        "origin_ref": pid,
                        "payload": project_without_episodes_payload(pdoc, pid),
                        "unmapped_chars": 0,
                    })
                continue

            for idx, ep in enumerate(eps):
                ep_id = _clean_text(ep.get("id")) or ("%s-E%d" % (pid, idx + 1))

                # 이미 ep_id 로 들어 있는 경우
                if ep_id in exp_by_ref:
                    already_present += 1
                    existing = exp_by_ref[ep_id]
                    ep_nums = v3_db.normalize_numbers(ep.get("numbers") or [])
                    if not existing["numbers"] and ep_nums:
                        numbers_to_fill.append({
                            "source_id": existing["id"],
                            "origin_ref": ep_id,
                            "episode_id": ep_id,
                            "numbers": ep_nums,
                        })
                    continue

                # 첫 일화이면서 옛 이관(origin_ref == pid)으로 들어와 있는 경우
                if idx == 0 and pid in exp_by_ref:
                    already_present += 1
                    existing = exp_by_ref[pid]
                    ep_nums = v3_db.normalize_numbers(ep.get("numbers") or [])
                    if not existing["numbers"] and ep_nums:
                        numbers_to_fill.append({
                            "source_id": existing["id"],
                            "origin_ref": pid,
                            "episode_id": ep_id,
                            "numbers": ep_nums,
                        })
                    continue

                # 이전에 이관되었는데 현재 DB에 없는 경우 -> 삭제 추정(되살리지 않음)
                if (idx == 0 and has_legacy_migrated) or (ep_id in history_set):
                    deleted_in_db.append({
                        "project_id": pid,
                        "origin_ref": ep_id,
                        "reason": "이전 이관에 포함되었으나 현재 DB에 없음(삭제 추정)",
                    })
                    continue

                # (가) 한 번도 옮기지 않은 일화
                payload = episode_to_source_payload(pdoc, ep, idx + 1)
                unmapped = compute_episode_unmapped(ep)
                if unmapped["total_chars"] > 0:
                    unmapped_ep_count += 1
                    unmapped_total_chars += unmapped["total_chars"]
                    for fk, fv in unmapped["by_field"].items():
                        unmapped_by_field[fk] = unmapped_by_field.get(fk, 0) + fv
                to_add.append({
                    "project_id": pid,
                    "origin_ref": ep_id,
                    "payload": payload,
                    "unmapped_chars": unmapped["total_chars"],
                })

    # (라) 옮기면서 스스로 확정이 된 소스 검사
    for s in sources:
        if s["status"] != "confirmed":
            continue
        ref = s["origin_ref"]
        if not ref:
            continue
        if s["kind"] == "experience" and ref in pdoc_by_id:
            untouched = bool(s["created_at"] and s["created_at"] == s["updated_at"])
            would_auto = _legacy_would_auto_confirm_project(pdoc_by_id[ref], old_studio)
            if untouched or would_auto:
                auto_confirmed.append({
                    "source_id": s["id"],
                    "kind": s["kind"],
                    "origin_ref": ref,
                    "untouched": untouched,
                    "legacy_rule": would_auto,
                })
            else:
                user_confirmed_migrated.append({
                    "source_id": s["id"],
                    "kind": s["kind"],
                    "origin_ref": ref,
                })
        elif s["kind"] == "perspective" and ref == "views":
            untouched = bool(s["created_at"] and s["created_at"] == s["updated_at"])
            story_len = len(_clean_text((s.get("blocks") or {}).get("story")))
            if untouched or story_len >= 30:
                auto_confirmed.append({
                    "source_id": s["id"],
                    "kind": s["kind"],
                    "origin_ref": ref,
                    "untouched": untouched,
                    "legacy_rule": story_len >= 30,
                })

    # (마) 예전 프로그램 작성/(공고·자소서) 이관 계획 (한 번도 옮기지 않은 것만, 지운 것은 되살리지 않음)
    live_targets_by_id = {t["id"]: t for t in snap.get("targets") or []}
    live_outputs_by_id = {o["id"]: o for o in snap.get("outputs") or []}
    live_outputs_by_origin = {
        o["legacy_origin"]: o["id"] for o in (snap.get("outputs") or []) if o.get("legacy_origin")
    }
    hist_targets = snap.get("reimport_legacy_targets") or {}
    hist_essays = snap.get("reimport_legacy_essays") or {}

    targets_to_add = []
    targets_deleted_in_db = []
    targets_already_present = 0
    essays_to_add = []
    essays_deleted_in_db = []
    essays_already_present = 0

    for app in _scan_legacy_applications(root_p):
        fkey = app["folder_key"]
        if fkey in hist_targets:
            tid = hist_targets[fkey]
            if tid not in live_targets_by_id:
                targets_deleted_in_db.append({
                    "folder_key": fkey,
                    "company": app["company"],
                    "role": app["role"],
                    "reason": "이전에 옮겼으나 현재 DB에 없음(삭제 추정 · 되살리지 않음)",
                })
                continue
            targets_already_present += 1
            bound_tid = tid
        else:
            bound_tid = None
            targets_to_add.append({
                "folder_key": fkey,
                "company": app["company"],
                "role": app["role"],
                "deadline": app["deadline"],
                "url": app["url"],
                "posting_text": app["posting_text"],
                "essay_count": len(app["essays"]),
            })

        for es in app["essays"]:
            ekey = es["essay_key"]
            if ekey in hist_essays:
                oid = hist_essays[ekey]
                if oid not in live_outputs_by_id:
                    essays_deleted_in_db.append({
                        "essay_key": ekey,
                        "folder_key": fkey,
                        "title": es["title"],
                        "reason": "이전에 옮겼으나 현재 DB에 없음(삭제 추정 · 되살리지 않음)",
                    })
                else:
                    essays_already_present += 1
                continue
            if ekey in live_outputs_by_origin:
                essays_already_present += 1
                continue
            essays_to_add.append({
                **es,
                "existing_target_id": bound_tid,
            })

    return {
        "root": str(root_p),
        "db_exists": snap["exists"],
        "has_numbers_col": snap["has_numbers_col"],
        "to_add": to_add,
        "deleted_in_db": deleted_in_db,
        "numbers_to_fill": numbers_to_fill,
        "auto_confirmed": auto_confirmed,
        "user_confirmed_migrated": user_confirmed_migrated,
        "already_present": already_present,
        "unmapped": {
            "episode_count": unmapped_ep_count,
            "total_chars": unmapped_total_chars,
            "by_field": unmapped_by_field,
        },
        "targets_to_add": targets_to_add,
        "targets_deleted_in_db": targets_deleted_in_db,
        "targets_already_present": targets_already_present,
        "essays_to_add": essays_to_add,
        "essays_deleted_in_db": essays_deleted_in_db,
        "essays_already_present": essays_already_present,
    }


def _backup_sqlite_db(root: pathlib.Path) -> pathlib.Path:
    """SQLite 온라인 백업 API 로 career_db/휴지통/ 아래에 DB 사본을 남긴다."""
    db_path = root / "career_db" / "career.db"
    trash_dir = root / "career_db" / v3_db.nfc("휴지통")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bundle = trash_dir / ("%s_reimport_backup_%s" % (stamp, secrets.token_hex(3)))
    bundle.mkdir(parents=True, exist_ok=True)
    dest = bundle / "career.db"
    src_conn = sqlite3.connect(str(db_path), timeout=20)
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return dest


def apply_reimport(root, unconfirm_auto: bool = False, even_if_running: bool = False) -> dict:
    """plan 대로 빠진 일화 추가 · 빈 숫자 채우기 · (선택 시) 자동 확정 되돌리기를 실행한다."""
    root_p = pathlib.Path(root).resolve()

    if not even_if_running:
        running_info = v3_server.running(root_p)
        if running_info:
            pid, port = running_info
            raise RuntimeError(
                "스튜디오 서버가 이 자리에서 떠 있어요(PID %d, 포트 %d). "
                "서버를 먼저 끄거나 --even-if-running 옵션을 주세요." % (pid, port)
            )

    plan = build_plan(root_p)
    backup_path = ""
    db_file = root_p / "career_db" / "career.db"
    if db_file.is_file():
        backup_path = str(_backup_sqlite_db(root_p))

    db = v3_db.CareerDB(root_p, auto_migrate=False)

    added_refs = []
    for item in plan["to_add"]:
        pl = item["payload"]
        db.create_source(
            kind=pl["kind"],
            title=pl["title"],
            org=pl["org"],
            period=pl["period"],
            status="draft",
            blocks=pl["blocks"],
            numbers=pl["numbers"],
            tags=pl["tags"],
            origin_ref=pl["origin_ref"],
        )
        added_refs.append(pl["origin_ref"])

    # 예전 프로그램 작성/(공고·자소서) 이관 (한 번도 옮기지 않은 것만 추가, 기존 글 덮지 않음, 확정으로 넣지 않음)
    src_by_origin = {
        v3_db.nfc(str(s.get("origin_ref") or "")): s["id"]
        for s in db.list_sources("experience")
        if s.get("origin_ref")
    }
    added_targets_map = {}
    added_essays_map = {}
    new_target_placeholder_covers = {}

    for t_item in plan.get("targets_to_add") or []:
        det = db.create_target(
            company=t_item["company"],
            role=t_item["role"],
            deadline=t_item["deadline"],
            url=t_item["url"],
            posting_text=t_item["posting_text"],
            questions_raw="",
        )
        added_targets_map[t_item["folder_key"]] = det["id"]
        # 자동 생성된 빈 기본 문항 1개는 실제 레거시 문항이 들어올 때만 대체한다
        init_covers = [o for o in (det.get("outputs") or []) if o.get("kind") == "cover"]
        if len(init_covers) == 1 and not (init_covers[0].get("content") or {}).get("text"):
            new_target_placeholder_covers[det["id"]] = init_covers[0]["id"]

    replaced_placeholders = set()
    for e_item in plan.get("essays_to_add") or []:
        target_id = e_item.get("existing_target_id") or added_targets_map.get(e_item["folder_key"])
        if not target_id or not db.get_target_detail(target_id):
            continue
        cited_ids = []
        for ep_ref in e_item.get("episodes") or []:
            sid = src_by_origin.get(ep_ref)
            if not sid and "-" in ep_ref:
                sid = src_by_origin.get(ep_ref.split("-", 1)[0])
            if sid and sid not in cited_ids:
                cited_ids.append(sid)
        content = {
            "text": e_item.get("text") or "",
            "cited_source_ids": cited_ids,
            "legacy_origin": e_item["essay_key"],
        }
        if e_item.get("claim"):
            content["legacy_claim"] = e_item["claim"]
        if e_item.get("why_episode"):
            content["legacy_why_episode"] = e_item["why_episode"]

        # 방금 만든 새 공고에 딸려 있던 빈 자리 문항이 있으면 첫 레거시 문항 넣기 전에 깔끔히 제거(휴지통 없이 DB에서 정리)
        if target_id in new_target_placeholder_covers and target_id not in replaced_placeholders:
            ph_oid = new_target_placeholder_covers[target_id]
            with db._lock:
                with db._connect() as conn:
                    conn.execute("DELETE FROM outputs WHERE id = ?", (ph_oid,))
            replaced_placeholders.add(target_id)

        created_out = db.create_output(
            target_id,
            "cover",
            e_item["title"],
            limit_chars=e_item.get("limit_chars"),
            count_rule=e_item.get("count_rule") or "공백 포함",
            sort_order=e_item.get("q_no"),
            content=content,
        )
        added_essays_map[e_item["essay_key"]] = created_out["id"]

    # 기존 소스의 빈 숫자만 채운다(제목·글·상태·태그·수정시각은 건드리지 않음)
    filled_count = 0
    unconfirmed_count = 0
    with db._lock:
        with db._connect() as conn:
            for item in plan["numbers_to_fill"]:
                cur_row = conn.execute(
                    "SELECT numbers_json FROM sources WHERE id = ?",
                    (item["source_id"],),
                ).fetchone()
                if not cur_row:
                    continue
                cur_nums = v3_db.normalize_numbers(json.loads(cur_row["numbers_json"] or "[]"))
                if cur_nums:
                    continue
                conn.execute(
                    "UPDATE sources SET numbers_json = ? WHERE id = ?",
                    (json.dumps(item["numbers"], ensure_ascii=False), item["source_id"]),
                )
                filled_count += 1

            if unconfirm_auto:
                for item in plan["auto_confirmed"]:
                    cur = conn.execute(
                        "UPDATE sources SET status = 'draft' WHERE id = ? AND status = 'confirmed'",
                        (item["source_id"],),
                    )
                    unconfirmed_count += cur.rowcount

            if added_refs:
                rh_row = conn.execute("SELECT value_json FROM settings WHERE key = 'reimport_history'").fetchone()
                hist = []
                if rh_row:
                    try:
                        got = json.loads(rh_row["value_json"])
                        if isinstance(got, list):
                            hist = [str(x) for x in got]
                    except ValueError:
                        pass
                merged_hist = list(dict.fromkeys(hist + added_refs))
                conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES('reimport_history', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (json.dumps(merged_hist, ensure_ascii=False),),
                )

            if added_targets_map:
                rt_row = conn.execute("SELECT value_json FROM settings WHERE key = 'reimport_legacy_targets'").fetchone()
                cur_rt = {}
                if rt_row:
                    try:
                        got = json.loads(rt_row["value_json"])
                        if isinstance(got, dict):
                            cur_rt = dict(got)
                    except ValueError:
                        pass
                cur_rt.update(added_targets_map)
                conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES('reimport_legacy_targets', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (json.dumps(cur_rt, ensure_ascii=False),),
                )

            if added_essays_map:
                re_row = conn.execute("SELECT value_json FROM settings WHERE key = 'reimport_legacy_essays'").fetchone()
                cur_re = {}
                if re_row:
                    try:
                        got = json.loads(re_row["value_json"])
                        if isinstance(got, dict):
                            cur_re = dict(got)
                    except ValueError:
                        pass
                cur_re.update(added_essays_map)
                conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES('reimport_legacy_essays', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (json.dumps(cur_re, ensure_ascii=False),),
                )

    return {
        "backup_path": backup_path,
        "added": len(added_refs),
        "numbers_filled": filled_count,
        "deleted_skipped": len(plan["deleted_in_db"]),
        "auto_confirmed_found": len(plan["auto_confirmed"]),
        "unconfirmed": unconfirmed_count,
        "already_present": plan["already_present"],
        "unmapped": plan["unmapped"],
        "targets_added": len(added_targets_map),
        "essays_added": len(added_essays_map),
        "targets_deleted_skipped": len(plan.get("targets_deleted_in_db") or []),
        "essays_deleted_skipped": len(plan.get("essays_deleted_in_db") or []),
        "targets_already_present": int(plan.get("targets_already_present") or 0),
        "essays_already_present": int(plan.get("essays_already_present") or 0),
    }


def _print_plan(plan: dict) -> None:
    print("== 경험 다시 옮기기 계획 (plan · DB 무변경) ==")
    print("자리: %s" % plan["root"])
    print("(가) 새로 옮길 일화: %d개" % len(plan["to_add"]))
    if plan["to_add"]:
        print("     목록: %s" % ", ".join(x["origin_ref"] for x in plan["to_add"]))
    print("(나) 옮겼으나 DB에 없음(삭제 추정 · 되살리지 않음): %d개" % len(plan["deleted_in_db"]))
    if plan["deleted_in_db"]:
        print("     목록: %s" % ", ".join(x["origin_ref"] for x in plan["deleted_in_db"]))
    print("(다) 기존 소스에 숫자만 채울 대상: %d개 (숫자 총 %d개)" % (
        len(plan["numbers_to_fill"]),
        sum(len(x["numbers"]) for x in plan["numbers_to_fill"]),
    ))
    if plan["numbers_to_fill"]:
        print("     목록: %s" % ", ".join("%s(%d개)" % (x["origin_ref"], len(x["numbers"])) for x in plan["numbers_to_fill"]))
    print("(라) 옮기면서 스스로 확정된 소스(기본 유지 · --unconfirm-auto 시 draft): %d개" % len(plan["auto_confirmed"]))
    if plan["auto_confirmed"]:
        print("     목록: %s" % ", ".join(x["origin_ref"] for x in plan["auto_confirmed"]))
    if plan["user_confirmed_migrated"]:
        print("     (참고) 옮긴 뒤 수정·확정된 소스: %d개 (건드리지 않음)" % len(plan["user_confirmed_migrated"]))
    unm = plan["unmapped"]
    print("옮기지 못하는 글(원래 경험/ 파일에 보존): 일화 %d개, 합계 %d자" % (unm["episode_count"], unm["total_chars"]))
    if unm["by_field"]:
        detail = ", ".join("%s=%d자" % (k, v) for k, v in sorted(unm["by_field"].items()))
        print("     항목별: %s" % detail)
    t_add = plan.get("targets_to_add") or []
    e_add = plan.get("essays_to_add") or []
    t_del = plan.get("targets_deleted_in_db") or []
    e_del = plan.get("essays_deleted_in_db") or []
    print("(마) 새로 옮길 공고(작성/): %d곳 · 자소서 문항: %d개" % (len(t_add), len(e_add)))
    if t_add:
        print("     공고 목록: %s" % ", ".join("%s (%s)" % (x["company"], x["role"] or "직무 미입력") for x in t_add))
    if t_del or e_del:
        print("     삭제 추정으로 건너뜀(되살리지 않음): 공고 %d곳 · 문항 %d개" % (len(t_del), len(e_del)))


def main(argv=None) -> int:
    import osutil
    osutil.configure_utf8_stdio()
    ap = argparse.ArgumentParser(description="커리어 스튜디오 v3 경험 일화 다시 옮기기 도구")
    ap.add_argument("--root", default=str(ROOT), help="작업 폴더 자리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="무엇을 할지 보기만 한다(DB 를 고치지 않음)")
    ap_apply = sub.add_parser("apply", help="실제로 빠진 일화를 옮기고 빈 숫자를 채운다")
    ap_apply.add_argument("--unconfirm-auto", action="store_true", help="옮기면서 스스로 확정된 소스를 draft 로 되돌린다")
    ap_apply.add_argument("--even-if-running", action="store_true", help="서버가 떠 있어도 진행한다")
    args = ap.parse_args(argv)

    if args.cmd == "plan":
        plan = build_plan(args.root)
        _print_plan(plan)
        return 0

    try:
        res = apply_reimport(
            args.root,
            unconfirm_auto=bool(args.unconfirm_auto),
            even_if_running=bool(args.even_if_running),
        )
    except RuntimeError as e:
        print("멈춤: %s" % e, file=sys.stderr)
        return 1

    print("== 경험 다시 옮기기 완료 ==")
    if res["backup_path"]:
        print("사전 백업: %s" % res["backup_path"])
    print("더한 일화: %d개" % res["added"])
    print("숫자 채운 기존 소스: %d개" % res["numbers_filled"])
    print("건너뛴 삭제 추정 소스: %d개" % res["deleted_skipped"])
    print("자동 확정 되돌림: %d개 (후보 %d개)" % (res["unconfirmed"], res["auto_confirmed_found"]))
    print("더한 공고: %d곳 · 더한 자소서 문항: %d개" % (res.get("targets_added", 0), res.get("essays_added", 0)))
    if res.get("targets_deleted_skipped") or res.get("essays_deleted_skipped"):
        print(
            "건너뛴 삭제 추정(되살리지 않음): 공고 %d곳 · 문항 %d개"
            % (res.get("targets_deleted_skipped", 0), res.get("essays_deleted_skipped", 0))
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
