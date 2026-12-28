#!/usr/bin/env python3
"""커리어 스튜디오 v3 2단계 RLHF (인간 피드백 기반 문체 학습) 엔진.

1단계 · 로컬 합격 자소서 문체 고르기 (corpus_rlhf):
- 이 컴퓨터 로컬의 모범/정리/LK.jsonl(전체 10개 직무군 · 전체 연도, 방법/사전/직무군.json 기준)을
  SQLite 디스크 색인 캐시로 빠르게 탐색하고, 글 전체 👍/👎/보류 평가와 문장 하이라이트를 기록한다.
- [절대 원칙] 남의 합격 자소서 원문 문장은 절대로 외부 AI 프롬프트에 넣거나 복사하지 않는다.
  오직 사용자가 고른 글들의 구조·호흡·도입·종결·하이라이트 태그 통계와 사용자 본인의 짧은 메모만
  집계해 문체 선호 규칙으로 변환한다.

2단계 · 내 자소서 초안 RLHF (draft_rlhf):
- 사용자가 본인 초안에서 문장별 👍/👎(이유 태그 포함)를 찍거나, A안 vs B안을 비교 선택한 이력을
  로컬 SQLite(career_db/career.db)에 저장하고, 다음 작성·윤문 프롬프트에 자동 주입한다.
"""
import json

import db as v3_db
from style_corpus import (
    HIGHLIGHT_TAGS, _get_corpus_item_fast, get_all_corpus_reviews, normalize_qtype, split_paragraphs_and_sentences,
)


DRAFT_GOOD_TAGS = ("내 말투 맞음", "자연스러운 호흡", "현장감 살아남", "담백한 마무리")
DRAFT_BAD_TAGS = ("AI 카피 느낌", "과장·억지 연결", "너무 압축됨", "내 말투 아님", "공고 용어 억지")


def save_corpus_review(
    db: v3_db.CareerDB,
    item_key: str,
    rating: str = "",
    highlights: list = None,
    note: str = "",
) -> dict:
    found = _get_corpus_item_fast(db, item_key)
    if not found:
        raise KeyError("합격 자소서 항목을 찾을 수 없습니다.")
    # 모르는 값을 빈 값으로 바꾸면 남겨 둔 평가가 지워진다
    if rating not in ("like", "dislike", "skip", ""):
        raise ValueError("평가 값이 올바르지 않아요.")
    clean_rating = rating
    import reference_choice
    review_meta = dict(found["meta"], reference_revision=reference_choice.revision(found))
    valid_tag_ids = {t["id"]: t for t in HIGHLIGHT_TAGS}
    max_sent_idx = len(split_paragraphs_and_sentences(found["answer"])["sentences"])
    clean_hl = []
    seen_hl = set()
    for h in highlights or []:
        if not isinstance(h, dict):
            continue
        try:
            sidx = int(h.get("sent_idx"))
        except (TypeError, ValueError):
            continue
        if sidx < 0 or sidx >= max_sent_idx:
            continue
        tag = str(h.get("tag") or "").strip()
        if tag not in valid_tag_ids:
            continue
        k = (sidx, tag)
        if k in seen_hl:
            continue
        seen_hl.add(k)
        clean_hl.append({
            "sent_idx": sidx,
            "tag": tag,
            "label": valid_tag_ids[tag]["label"],
            "polarity": valid_tag_ids[tag]["polarity"],
            "note": str(h.get("note") or "").strip()[:160],
        })
    clean_note = str(note or "").strip()[:300]
    now = v3_db.now_iso()
    with db._lock:
        with db._connect() as conn:
            if not clean_rating and not clean_hl and not clean_note:
                conn.execute("DELETE FROM corpus_rlhf WHERE item_key = ?", (item_key,))
            else:
                conn.execute(
                    """
                    INSERT INTO corpus_rlhf (item_key, rating, highlights_json, note, meta_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(item_key) DO UPDATE SET
                        rating = excluded.rating,
                        highlights_json = excluded.highlights_json,
                        note = excluded.note,
                        meta_json = excluded.meta_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        item_key,
                        clean_rating,
                        json.dumps(clean_hl, ensure_ascii=False),
                        clean_note,
                        json.dumps(review_meta, ensure_ascii=False),
                        now,
                    ),
                )
    return {
        "item_key": item_key,
        "rating": clean_rating,
        "highlights": clean_hl,
        "note": clean_note,
        "updated_at": now,
    }


def patch_corpus_review(db: v3_db.CareerDB, item_key: str, patch: dict) -> dict:
    """보낸 것(rating · note · mark)만 바꾸고 나머지는 저장된 대로 둔다. 먼저 열어 둔 창이 다른 창의 것을 지우지 않게.

    mark({"sent_idx", "tag", "on"}) 는 문장 하나의 표시만 켜고 끈다. 한 문장의 표시는 하나다.
    """
    with db._lock:
        saved = get_all_corpus_reviews(db).get(item_key) or {"rating": "", "highlights": [], "note": ""}
        rating, note = (patch[k] if k in patch else saved[k] for k in ("rating", "note"))
        highlights, mark = saved["highlights"], patch.get("mark")
        if isinstance(mark, dict):
            if mark.get("tag") not in {t["id"] for t in HIGHLIGHT_TAGS}:
                raise ValueError("문장 표시가 올바르지 않아요.")   # 모르는 표시로 바꾸면 있던 표시만 지워진다
            on = bool(mark.get("on"))
            highlights = [h for h in highlights if h["sent_idx"] != mark.get("sent_idx")
                          or (not on and h["tag"] != mark.get("tag"))] + ([mark] if on else [])
        return save_corpus_review(db, item_key, rating or "", highlights, note or "")


def update_corpus_memo(db: v3_db.CareerDB, item_key: str, note: str) -> dict:
    """내 문체 프로필에서 기존 평가의 메모만 바로 고치거나 비운다(L-073)."""
    clean_note = str(note or "").strip()[:300]
    now = v3_db.now_iso()
    with db._lock:
        with db._connect() as conn:
            row = conn.execute("SELECT * FROM corpus_rlhf WHERE item_key = ?", (item_key,)).fetchone()
            if not row:
                raise KeyError("수정할 평가 기록을 찾을 수 없어요.")
            rating = row["rating"] or ""
            hl = v3_db._safe_json_loads(row["highlights_json"], [])
            if not rating and not hl and not clean_note:
                conn.execute("DELETE FROM corpus_rlhf WHERE item_key = ?", (item_key,))
            else:
                conn.execute(
                    "UPDATE corpus_rlhf SET note = ?, updated_at = ? WHERE item_key = ?",
                    (clean_note, now, item_key),
                )
    return {
        "item_key": item_key,
        "rating": rating,
        "highlights": hl,
        "note": clean_note,
        "updated_at": now,
    }


def add_draft_feedback(db: v3_db.CareerDB, data: dict) -> dict:
    kind = str(data.get("kind") or "sentence").strip()
    if kind not in ("sentence", "ab_choice"):
        raise ValueError("kind는 sentence 또는 ab_choice여야 합니다.")
    # 평가한 문장도 고른 쪽도 없으면 남길 것이 없다
    judged = ("sentence_text",) if kind == "sentence" else ("polarity", "chosen_style", "chosen_excerpt")
    if not any(str(data.get(key) or "").strip() for key in judged):
        raise ValueError("평가할 문장이나 고른 쪽이 없어요.")
    fid = v3_db.new_id("rlhf")
    now = v3_db.now_iso()
    output_id = str(data.get("output_id") or "").strip()
    raw_qtype = str(data.get("qtype") or "").strip()
    fallback_title = ""
    if output_id:
        try:
            out_row = db.get_output(output_id)
            if out_row and out_row.get("title"):
                fallback_title = str(out_row["title"])
        except Exception:
            fallback_title = ""
    norm_qtype = normalize_qtype(raw_qtype, fallback_title=fallback_title)
    rec = {
        "id": fid,
        "kind": kind,
        "target_id": str(data.get("target_id") or "").strip(),
        "output_id": output_id,
        "qtype": norm_qtype,
        "polarity": str(data.get("polarity") or "").strip()[:16],
        "sentence_text": str(data.get("sentence_text") or "").strip()[:320],
        "reason_tag": str(data.get("reason_tag") or "").strip()[:60],
        "note": str(data.get("note") or "").strip()[:240],
        "chosen_style": str(data.get("chosen_style") or "").strip()[:80],
        "rejected_style": str(data.get("rejected_style") or "").strip()[:80],
        "chosen_excerpt": str(data.get("chosen_excerpt") or "").strip()[:220],
        "rejected_excerpt": str(data.get("rejected_excerpt") or "").strip()[:220],
        "created_at": now,
    }
    with db._lock:
        with db._connect() as conn:
            conn.execute(
                """
                INSERT INTO draft_rlhf (
                    id, kind, target_id, output_id, qtype, polarity, sentence_text,
                    reason_tag, note, chosen_style, rejected_style, chosen_excerpt, rejected_excerpt, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"], rec["kind"], rec["target_id"], rec["output_id"], rec["qtype"],
                    rec["polarity"], rec["sentence_text"], rec["reason_tag"], rec["note"],
                    rec["chosen_style"], rec["rejected_style"], rec["chosen_excerpt"],
                    rec["rejected_excerpt"], rec["created_at"],
                ),
            )
    return rec


def delete_draft_feedback(db: v3_db.CareerDB, fid: str) -> None:
    with db._lock:
        with db._connect() as conn:
            if not conn.execute("DELETE FROM draft_rlhf WHERE id = ?", (fid,)).rowcount:
                raise KeyError("지울 평가를 찾지 못했어요.")
