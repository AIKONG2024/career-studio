#!/usr/bin/env python3
"""내 문체 취향: 좋아요 · 싫어요와 초안 의견을 모아 규칙으로 바꾸고, 끄거나 고친 설정을 저장한다(rlhf.py 에서 나눔)."""
import json
import re
import statistics
from collections import Counter

import db as v3_db
from style_corpus import (  # noqa: F401
    _get_corpus_items_map_fast,
    get_all_corpus_reviews,
    split_paragraphs_and_sentences,
)

MIN_LIKES_FOR_STAT_RULES = 3


_CLAUSAL_COMMA_RE = re.compile(r"[가-힣](?:고|며|면서|는데|인데|은데|ㄴ데|지만|서|보니|으니|므로|기에),")
_AMBIGUOUS_NOTE_RE = re.compile(r"^(?:애매|뭔가\s*애매|보통|그냥|무난|글쎄|잘\s*모르)[가-힣\s.!]*$")


# ==================== Stage 2: 내 초안 RLHF CRUD ====================

def list_draft_feedback(db: v3_db.CareerDB, output_id: str = "", limit: int = 100) -> list:
    with db._connect() as conn:
        if output_id:
            rows = conn.execute(
                "SELECT * FROM draft_rlhf WHERE output_id = ? ORDER BY created_at DESC LIMIT ?",
                (output_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM draft_rlhf ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
    return [dict(r) for r in rows]


# ==================== 사용자 문체 프로필 규칙 켜기·끄기·수정 (L-073) ====================

_PROFILE_PREFS_KEY = "rlhf_profile_prefs"


def get_profile_prefs(db: v3_db.CareerDB) -> dict:
    base = {"disabled_rules": [], "custom_rule_texts": {}, "disabled_memos": []}
    with db._connect() as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (_PROFILE_PREFS_KEY,)).fetchone()
    if not row:
        return base
    got = v3_db._safe_json_loads(row["value_json"], {})
    if isinstance(got.get("disabled_rules"), list):
        base["disabled_rules"] = [str(x).strip() for x in got["disabled_rules"] if str(x).strip()]
    if isinstance(got.get("custom_rule_texts"), dict):
        base["custom_rule_texts"] = {
            str(k).strip(): str(v).strip()[:200]
            for k, v in got["custom_rule_texts"].items()
            if str(k).strip() and str(v or "").strip()
        }
    if isinstance(got.get("disabled_memos"), list):
        base["disabled_memos"] = [str(x).strip() for x in got["disabled_memos"] if str(x).strip()]
    return base


def save_profile_prefs(db: v3_db.CareerDB, patch: dict) -> dict:
    """자동 생성 규칙 켜기/끄기·문구 수정, 메모 켜기/끄기를 저장하고 갱신된 프로필을 돌려준다(L-073)."""
    with db._lock:
        cur = get_profile_prefs(db)
        if isinstance(patch.get("disabled_rules"), list):
            cur["disabled_rules"] = list(dict.fromkeys(str(x).strip() for x in patch["disabled_rules"] if str(x).strip()))
        if isinstance(patch.get("custom_rule_texts"), dict):
            next_map = dict(cur["custom_rule_texts"])
            for k, v in patch["custom_rule_texts"].items():
                sk = str(k).strip()
                if not sk:
                    continue
                sv = str(v or "").strip()[:200]
                if sv:
                    next_map[sk] = sv
                else:
                    next_map.pop(sk, None)
            cur["custom_rule_texts"] = next_map
        if isinstance(patch.get("disabled_memos"), list):
            cur["disabled_memos"] = list(dict.fromkeys(str(x).strip() for x in patch["disabled_memos"] if str(x).strip()))
        with db._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value_json) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                (_PROFILE_PREFS_KEY, json.dumps(cur, ensure_ascii=False)),
            )
    return build_personal_style_profile(db)


# ==================== 통합 개인 문체 선호 DNA 집계 & 실시간 대조 학습 (L-042, L-044, L-073) ====================

# 문장 길이와 문단 수를 맞추라는 규칙. 수를 맞추게 하면 글이 토막 나서 초안 부탁에는 보내지 않는다(직접 고쳐 쓴 규칙은 보낸다)
_SHAPE_RULES = frozenset(("stat:para", "contrast:long_sent", "contrast:short_punch", "contrast:comma_free", "contrast:comma_list"))
_SHAPE_NOTE = " · 글이 이어지는 것을 먼저 지키려고 AI에게는 보내지 않아요. 직접 고쳐 쓰면 보내요"
# 소제목은 문항마다 켜고 끈다. 끈 문항에 '소제목 선호'를, 켠 문항에 '소제목 생략'을 보내면 켜고 끈 것과 부딪친다(직접 고쳐 쓴 규칙은 늘 보낸다)
_NO_TITLE, _TITLED = "소제목 생략 선호", "담백한 소제목 선호"
_TITLE_NOTES = {_NO_TITLE: " · 소제목은 문항마다 켜고 꺼요. 켠 문항에는 이 줄을 보내지 않아요. 직접 고쳐 쓰면 늘 보내요",
                _TITLED: " · 소제목은 문항마다 켜고 꺼요. 그래서 이 줄은 AI에게 보내지 않아요. 직접 고쳐 쓰면 보내요"}
_DIRECTION = "- 선호 문체 방향: "

_CONTRAST_FEATURES = [
    (
        "clausal_comma",
        "연결어미+쉼표 번역체(~고, / ~며, / ~는데, / ~보니,)",
        lambda t: bool(_CLAUSAL_COMMA_RE.search(t)),
        None,
        "'~하고, ~했다 / ~인데, ~였다 / ~보니, ~했다' 식 연결어미 뒤 쉼표 금지 — 쉼표를 빼서 깔끔한 한국어 통문장으로 쓰기",
    ),
    (
        "comma_free",
        "쉼표 없는 직결 통문장",
        lambda t: "," not in t,
        "쉼표 없이 한 호흡에 끝나는 간결한 한국어 통문장 위주로 서술",
        None,
    ),
    (
        "go_comma",
        "'~고,' 나열·연결 쉼표",
        lambda t: bool(re.search(r"[가-힣]고,", t)),
        None,
        "'~맞추고, ~한다 / ~고치고, ~했다' 식 '~고,' 쉼표 연결 줄이기",
    ),
    (
        "long_sent",
        "85자 초과 긴 문장",
        lambda t: len(t) > 85,
        "긴 호흡의 복문(85자+)을 자연스럽게 활용",
        "85자를 넘는 긴 만연체 지양 (45~78자 중심으로 간결하게 끊기)",
    ),
    (
        "short_punch",
        "45자 미만 짧은 포인트 문장",
        lambda t: len(t) < 45,
        "핵심 강조·전환 지점에 45자 미만의 간결한 포인트 문장 활용",
        "45자 미만의 짧은 단문 남발 지양",
    ),
    (
        "comma_list",
        "쉼표·나열형 문장",
        lambda t: t.count(",") >= 2 or bool(re.search(r"[·/]|\s및\s", t)),
        None,
        "한 문장에 쉼표나 '및'으로 여러 내용을 나열하지 말고 한 문장 한 메시지로 끊기",
    ),
    (
        "wish_end",
        "'~고 싶습니다' 희망형 종결",
        lambda t: bool(re.search(r"고\s*싶습니다\.?$", t)),
        "'~고 싶습니다' 같은 솔직한 희망 종결 자연 활용",
        "'~고 싶습니다' 종결 반복을 줄이고 담백한 평서형·실행형 종결 위주로 마무리",
    ),
    (
        "tonghae_batang",
        "'~를 통해 / ~을 바탕으로' 연결",
        lambda t: bool(re.search(r"(?:을|를)\s*(?:통해|바탕으로)", t)),
        None,
        "'~를 통해 / ~을 바탕으로' 같은 틀에 박힌 연결어 반복 최소화",
    ),
    (
        "trial_pivot",
        "장황한 어려움·고민 서술",
        lambda t: bool(re.search(r"하지만|그러나|어려|한계|실패|고민|문제|막막|오류|부족|쉽지", t)),
        "어려움·시행착오 전환 호흡 적극 살리기",
        "어려움·문제 설명을 길고 무겁게 늘어놓지 말고 핵심 쟁점만 간결히 짚고 해결로 넘어가기",
    ),
    (
        "cliche_praise",
        "추상 덕목·미사여구",
        lambda t: bool(re.search(r"최선|열정|성실|선도|글로벌|혁신|시너지|극대화|도약|비전|패러다임|밑거름|초석", t)),
        None,
        "추상적 포부·미사여구(최선·열정·선도·혁신·극대화 등) 배제",
    ),
    (
        "ai_jargon",
        "보고서·AI 관념어",
        lambda t: bool(re.search(r"구조적|선제적|체화|마찰|유기적|본질적|온전히|지점|극대화|효율화|고도화|최적화|내재화", t)),
        None,
        "보고서·AI 관념어(구조적·선제적·고도화·최적화·온전히 등) 배제",
    ),
]


def _extract_doc_paragraph_stats(answer: str) -> dict:
    parsed = split_paragraphs_and_sentences(answer)
    p_lens = [sum(len(s["text"]) for s in p["sentences"]) for p in parsed["paragraphs"]]
    has_one_sent_para = any(len(p["sentences"]) == 1 for p in parsed["paragraphs"])
    return {
        "para_count": parsed["para_count"],
        "para_len_med": int(round(statistics.median(p_lens))) if p_lens else 0,
        "has_one_sent_para": has_one_sent_para,
        "parsed": parsed,
    }


PROMPT_MAX = 1100  # 부탁 글에 넣는 문체 취향의 길이(앞뒤 표지는 빼고). 승인 창도 이 수를 보인다
_OPEN = "<내가 직접 고른 RLHF 문체 취향 (내용·논리의 자연스러움을 해치지 않는 선에서 반영)>\n"
_CLOSE = "\n</내가 직접 고른 RLHF 문체 취향>"


def _block(lines: list) -> str:
    kept, used = [], 0
    for ln in lines:
        add = len(ln) + (1 if kept else 0)
        if used + add > PROMPT_MAX and kept:
            break
        kept.append(ln)
        used += add
    # 내 메모·문장 속의 닫는 태그가 이 구획을 닫지 못하게 중화한다(L-041)
    return _OPEN + "\n".join(kept).replace("</", "< /") + _CLOSE if kept else ""


def taste_block(db: v3_db.CareerDB, profile: dict, output_id: str, subtitle: bool = False) -> str:
    """이 문항의 부탁 글에 넣을 문체 취향. 👍 👎를 붙인 문장은 그 문항의 것만 넣는다(다른 문항의 글은 보내지 않는다고 약속했다).
    소제목을 켠 문항(subtitle)이면 '소제목 생략 선호'를 뺀다."""
    base = profile.get("prompt_block") or ""
    lines = base[len(_OPEN):-len(_CLOSE)].split("\n") if base else []
    if subtitle and lines and lines[0].startswith(_DIRECTION):
        bits = [b for b in lines[0][len(_DIRECTION):].split(" / ") if b != _NO_TITLE]
        lines[0:1] = [_DIRECTION + " / ".join(bits)] if bits else []
    marked = [f for f in list_draft_feedback(db, output_id=output_id, limit=120) if f["kind"] == "sentence" and f["sentence_text"]] if output_id else []
    for fb in [f for f in marked if f["polarity"] == "bad"][:2]:
        why = fb["note"] or fb["reason_tag"]
        lines.append('  · 피할 말투(내 초안 👎): "%s"%s' % (fb["sentence_text"][:75], (" — 이유: %s" % why)[:40] if why else ""))
    for fb in [f for f in marked if f["polarity"] == "good"][:2]:
        why = fb["reason_tag"] or fb["note"]
        lines.append('  · 유지할 말투(내 초안 👍): "%s"%s' % (fb["sentence_text"][:75], (" (%s)" % why)[:35] if why else ""))
    return _block(lines)


def build_personal_style_profile(db: v3_db.CareerDB) -> dict:
    """1단계(합격 글 👍 vs 👎 · 좋은 구간 vs 어색한 구간 실시간 대조 학습 — 원문 문장 0% 포함)
    + 2단계(내 초안 👍/👎·A/B 선택)를 집계해
    편집·끄기 가능한 규칙(rules), 메모(memos), 동적 오버라이드(overrides), AI 프롬프트 블록을 생성한다.
    """
    reviews = get_all_corpus_reviews(db)
    draft_fbs = list_draft_feedback(db, limit=120)
    prefs = get_profile_prefs(db)
    disabled_rules = set(prefs["disabled_rules"])
    custom_texts = dict(prefs["custom_rule_texts"])
    disabled_memos = set(prefs["disabled_memos"])

    needed_keys = [
        k for k, r in reviews.items()
        if r.get("highlights") or r.get("note") or r.get("rating") in ("like", "dislike")
    ]
    items_map = _get_corpus_items_map_fast(db, needed_keys) if needed_keys else {}

    liked_revs = [r for r in reviews.values() if r["rating"] == "like"]
    disliked_revs = [r for r in reviews.values() if r["rating"] == "dislike"]

    sub_yes = sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_subtitle"))
    sub_pct = round(sub_yes / len(liked_revs) * 100, 1) if liked_revs else None
    dis_sub_yes = sum(1 for r in disliked_revs if (r.get("meta") or {}).get("has_subtitle"))
    dis_sub_pct = round(dis_sub_yes / len(disliked_revs) * 100, 1) if disliked_revs else None

    slens = [int((r.get("meta") or {}).get("sent_len_med") or 0) for r in liked_revs if (r.get("meta") or {}).get("sent_len_med")]
    sent_med = int(round(statistics.median(slens))) if slens else None
    paras = [int((r.get("meta") or {}).get("para_count") or 0) for r in liked_revs if (r.get("meta") or {}).get("para_count")]
    para_med = int(round(statistics.median(paras))) if paras else None
    trial_pct = round(sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_trial")) / len(liked_revs) * 100, 1) if liked_revs else None
    reflect_pct = round(sum(1 for r in liked_revs if (r.get("meta") or {}).get("has_reflect")) / len(liked_revs) * 100, 1) if liked_revs else None

    liked_para_lens = []
    liked_one_sent_docs = 0
    for r in liked_revs:
        m = r.get("meta") or {}
        if m.get("para_len_med"):
            liked_para_lens.append(int(m["para_len_med"]))
            if m.get("has_one_sent_para"):
                liked_one_sent_docs += 1
        else:
            it = items_map.get(r["item_key"])
            if not it:
                continue
            ps = _extract_doc_paragraph_stats(it["answer"])
            if ps["para_len_med"]:
                liked_para_lens.append(ps["para_len_med"])
            if ps["has_one_sent_para"]:
                liked_one_sent_docs += 1
    para_len_med = int(round(statistics.median(liked_para_lens))) if liked_para_lens else None
    one_sent_para_pct = round(liked_one_sent_docs / len(liked_revs) * 100, 1) if liked_revs else None

    open_cnt = Counter((r.get("meta") or {}).get("open_cat") for r in liked_revs if (r.get("meta") or {}).get("open_cat"))
    end_cnt = Counter((r.get("meta") or {}).get("end_cat") for r in liked_revs if (r.get("meta") or {}).get("end_cat"))
    dis_open_cnt = Counter((r.get("meta") or {}).get("open_cat") for r in disliked_revs if (r.get("meta") or {}).get("open_cat"))
    dis_end_cnt = Counter((r.get("meta") or {}).get("end_cat") for r in disliked_revs if (r.get("meta") or {}).get("end_cat"))

    hl_good_tags = Counter()
    hl_bad_tags = Counter()
    good_sent_texts = []
    bad_sent_texts = []
    memo_entries = []

    for r in sorted(reviews.values(), key=lambda x: str(x.get("updated_at") or ""), reverse=True):
        it = items_map.get(r["item_key"])
        smap = {}
        if it and (r.get("highlights") or []):
            parsed = split_paragraphs_and_sentences(it["answer"])
            smap = {s["idx"]: s["text"] for s in parsed["sentences"]}
        for h in r.get("highlights") or []:
            lbl = h.get("label") or h.get("tag")
            stxt = smap.get(h.get("sent_idx"), "")
            if h.get("polarity") == "bad":
                hl_bad_tags[lbl] += 1
                if stxt:
                    bad_sent_texts.append(stxt)
            else:
                hl_good_tags[lbl] += 1
                if stxt:
                    good_sent_texts.append(stxt)
        note_txt = (r.get("note") or "").strip()
        # 읽다가 남긴 중립 메모나 건너뛴 글을 선호로 단정하지 않는다.
        if r.get("rating") in ("like", "dislike") and note_txt and not _AMBIGUOUS_NOTE_RE.match(note_txt):
            pol = "bad" if r["rating"] == "dislike" else "good"
            memo_entries.append({
                "item_key": r["item_key"],
                "polarity": pol,
                "text": note_txt,
                "enabled": r["item_key"] not in disabled_memos,
                "company": (it or {}).get("company") or "",
                "role_group": (it or {}).get("role_group") or (r.get("meta") or {}).get("role_group") or "",
            })

    user_good_notes = list(dict.fromkeys(m["text"] for m in memo_entries if m["polarity"] == "good" and m["enabled"]))
    user_bad_notes = list(dict.fromkeys(m["text"] for m in memo_entries if m["polarity"] == "bad" and m["enabled"]))

    good_len_med = int(round(statistics.median(len(s) for s in good_sent_texts))) if good_sent_texts else None
    bad_len_med = int(round(statistics.median(len(s) for s in bad_sent_texts))) if bad_sent_texts else None
    contrast_rules_prefer = []
    contrast_rules_avoid = []
    contrast_metrics = []
    contrast_rule_defs = []
    bad_long_delta = 0.0
    bad_clausal_comma_delta = 0.0

    if len(good_sent_texts) >= 3 and len(bad_sent_texts) >= 3:
        ng, nb = len(good_sent_texts), len(bad_sent_texts)
        for fid, label, fn, prefer_msg, avoid_msg in _CONTRAST_FEATURES:
            gr = round(sum(1 for t in good_sent_texts if fn(t)) / ng * 100, 1)
            br = round(sum(1 for t in bad_sent_texts if fn(t)) / nb * 100, 1)
            diff = round(gr - br, 1)
            if fid == "long_sent":
                bad_long_delta = br - gr
            if fid == "clausal_comma":
                bad_clausal_comma_delta = br - gr
            if abs(diff) >= 10.0:
                contrast_metrics.append({
                    "id": fid,
                    "label": label,
                    "good_pct": gr,
                    "bad_pct": br,
                    "diff": diff,
                })
                if diff >= 10.0 and prefer_msg:
                    contrast_rules_prefer.append("%s (좋음 %.0f%% vs 어색 %.0f%%)" % (prefer_msg, gr, br))
                    contrast_rule_defs.append(("contrast:" + fid, "대조 강화 · " + label, prefer_msg, "좋음 %.0f%% vs 어색 %.0f%%" % (gr, br)))
                elif diff <= -10.0 and avoid_msg:
                    contrast_rules_avoid.append("%s (어색 %.0f%% vs 좋음 %.0f%%)" % (avoid_msg, br, gr))
                    contrast_rule_defs.append(("contrast:" + fid, "대조 회피 · " + label, avoid_msg, "어색 %.0f%% vs 좋음 %.0f%%" % (br, gr)))
        contrast_metrics.sort(key=lambda x: -abs(x["diff"]))

    seen_cids = {d[0] for d in contrast_rule_defs}
    if "contrast:clausal_comma" in seen_cids and "contrast:go_comma" in seen_cids:
        contrast_rule_defs = [d for d in contrast_rule_defs if d[0] != "contrast:go_comma"]

    rules = []

    def _add_rule(rid: str, category: str, label: str, default_text: str, basis: str):
        custom = custom_texts.get(rid, "")
        rules.append({
            "id": rid,
            "category": category,
            "label": label,
            "default_text": default_text,
            "text": custom or default_text,
            "enabled": rid not in disabled_rules,
            "customized": bool(custom),
            "basis": basis + ("" if custom else _SHAPE_NOTE if rid in _SHAPE_RULES else _TITLE_NOTES.get(default_text, "")),
        })

    stat_ready = len(liked_revs) >= MIN_LIKES_FOR_STAT_RULES
    if stat_ready:
        if sub_pct is not None and sub_pct < 35:
            if not (len(disliked_revs) >= 3 and dis_sub_pct is not None and dis_sub_pct < 15 and sub_pct >= dis_sub_pct):
                _add_rule("stat:subtitle", "stat", "소제목 쓰기", _NO_TITLE, "좋아요 %d편 중 %.0f%% 소제목 없음" % (len(liked_revs), 100 - sub_pct))
        elif sub_pct is not None and sub_pct > 65:
            if not (len(disliked_revs) >= 3 and dis_sub_pct is not None and dis_sub_pct > 85 and sub_pct <= dis_sub_pct):
                _add_rule("stat:subtitle", "stat", "소제목 쓰기", _TITLED, "좋아요 %d편 중 %.0f%% 소제목 있음" % (len(liked_revs), sub_pct))

        if para_med is not None and para_med >= 5:
            if one_sent_para_pct is not None and one_sent_para_pct >= 55:
                p_txt = "문단을 답답하지 않게 자유롭게 나누며, 강조·전환이 필요한 곳에서 1문장 문단 활용(억지 분할 금지)"
            else:
                p_txt = "내용 흐름에 맞춰 자연스럽게 4~6문단으로 나누기"
            _add_rule("stat:para", "stat", "문단 호흡", p_txt, "좋아요 %d편 중앙 %d문단" % (len(liked_revs), para_med))

        if open_cnt:
            top_open, top_open_n = open_cnt.most_common(1)[0]
            if top_open_n >= 2 and (top_open_n / len(liked_revs)) >= 0.5:
                dis_open_ratio = (dis_open_cnt.get(top_open, 0) / len(disliked_revs)) if len(disliked_revs) >= 3 else 0.0
                if dis_open_ratio < 0.75:
                    _add_rule("stat:opening", "stat", "도입 방식", "도입은 %s" % top_open, "좋아요 %d편 중 %d편" % (len(liked_revs), top_open_n))

        if end_cnt:
            top_end, top_end_n = end_cnt.most_common(1)[0]
            if top_end_n >= 2 and (top_end_n / len(liked_revs)) >= 0.5:
                dis_end_ratio = (dis_end_cnt.get(top_end, 0) / len(disliked_revs)) if len(disliked_revs) >= 3 else 0.0
                if dis_end_ratio < 0.75:
                    _add_rule("stat:ending", "stat", "마무리 방식", "마무리는 %s" % top_end, "좋아요 %d편 중 %d편" % (len(liked_revs), top_end_n))

    if hl_good_tags:
        top_hl_good = ", ".join("%s(%d회)" % (k, v) for k, v in hl_good_tags.most_common(3))
        _add_rule("hl:good", "highlight", "닮고 싶은 문장 요소", "강조할 문체 요소: %s" % top_hl_good, "좋은 구간 표시 %d개" % sum(hl_good_tags.values()))
    if hl_bad_tags:
        top_hl_bad = ", ".join("%s(%d회)" % (k, v) for k, v in hl_bad_tags.most_common(2))
        _add_rule("hl:bad", "highlight", "피할 문장 요소", "피할 문체 요소: %s" % top_hl_bad, "어색 구간 표시 %d개" % sum(hl_bad_tags.values()))

    # AI 에게 보낼 규칙이 먼저다. 화면에만 보이는 모양 규칙은 남는 자리에만 둔다
    contrast_rule_defs.sort(key=lambda d: d[0] in _SHAPE_RULES and not custom_texts.get(d[0]))
    for cid, clabel, ctext, cbasis in contrast_rule_defs[:4]:
        _add_rule(cid, "contrast", clabel, ctext, cbasis)

    sent_goods = [f for f in draft_fbs if f["kind"] == "sentence" and f["polarity"] == "good"]
    sent_bads = [f for f in draft_fbs if f["kind"] == "sentence" and f["polarity"] == "bad"]
    ab_choices = [f for f in draft_fbs if f["kind"] == "ab_choice"]

    bad_reason_cnt = Counter(f["reason_tag"] for f in sent_bads if f["reason_tag"])
    good_reason_cnt = Counter(f["reason_tag"] for f in sent_goods if f["reason_tag"])
    ab_style_cnt = Counter(f["chosen_style"] for f in ab_choices if f["chosen_style"])

    if ab_choices:
        top_ab = ", ".join("%s(%d회)" % (k, v) for k, v in ab_style_cnt.most_common(2))
        if top_ab:
            _add_rule("draft:ab", "draft", "A/B 비교 선호", "A/B 선택 경향: %s 선호" % top_ab, "A/B 비교 %d회" % len(ab_choices))
    if bad_reason_cnt:
        top_bad_r = ", ".join("%s(%d회)" % (k, v) for k, v in bad_reason_cnt.most_common(3))
        _add_rule("draft:bad_tags", "draft", "초안에서 자주 피한 표현", "초안에서 피할 말투: %s" % top_bad_r, "내 초안 👎 %d건" % len(sent_bads))
    if good_reason_cnt:
        top_good_r = ", ".join("%s(%d회)" % (k, v) for k, v in good_reason_cnt.most_common(3))
        _add_rule("draft:good_tags", "draft", "초안에서 잘 맞았던 표현", "초안에서 살릴 말투: %s" % top_good_r, "내 초안 👍 %d건" % len(sent_goods))

    enabled_rule_ids = {r["id"] for r in rules if r["enabled"]}

    overrides = {
        "subtitle_pref": "optional",
        "active_rules": [],
    }
    if bad_clausal_comma_delta >= 15.0 and len(bad_sent_texts) >= 4 and "contrast:clausal_comma" in enabled_rule_ids:
        overrides["active_rules"].append(
            "번역체 쉼표 습관 지양 ('~하고, ~한다 / ~인데, ~였다' 반복 회피 · 억지 단문 쪼개기는 금지)"
        )
    if stat_ready:
        if "stat:subtitle" in enabled_rule_ids:
            if sub_pct is not None and sub_pct < 35:
                overrides["subtitle_pref"] = "none"
                overrides["active_rules"].append("소제목 생략 선호 (선호 글 %.0f%% 소제목 없음)" % (100 - sub_pct))
            elif sub_pct is not None and sub_pct > 65:
                overrides["subtitle_pref"] = "yes"
                overrides["active_rules"].append("담백한 소제목 선호 (선호 글 %.0f%% 소제목 있음)" % sub_pct)
        if "stat:para" in enabled_rule_ids and para_med is not None and para_med >= 5:
            overrides["active_rules"].append("자유로운 문단 호흡 선호 (선호 글 중앙 %d문단)" % para_med)

    if bad_long_delta >= 15.0 and len(bad_sent_texts) >= 5 and ("contrast:long_sent" in enabled_rule_ids or "contrast:long_sent" not in disabled_rules):
        overrides["active_rules"].append("긴 만연체 지양 (좋음 중앙 %d자 vs 어색 중앙 %d자)" % (good_len_med or 65, bad_len_med or 88))
    elif good_len_med and bad_len_med and (bad_len_med - good_len_med) >= 12 and "contrast:long_sent" not in disabled_rules:
        overrides["active_rules"].append("간결한 문장 호흡 선호 (좋음 중앙 %d자 vs 어색 중앙 %d자)" % (good_len_med, bad_len_med))

    lines = []
    dir_bits = [r["text"] for r in rules if r["enabled"] and r["category"] in ("stat", "highlight", "contrast") and (r["customized"] or (r["id"] not in _SHAPE_RULES and r["text"] != _TITLED))]
    if dir_bits:
        lines.append(_DIRECTION + " / ".join(dir_bits))

    if user_good_notes:
        lines.append("- 사용자가 직접 적은 선호 메모:")
        for nt in user_good_notes[:3]:
            lines.append("  · %s" % nt[:130])
    if user_bad_notes:
        lines.append("- 사용자가 피하고 싶다고 적은 메모:")
        for nt in user_bad_notes[:2]:
            lines.append("  · %s" % nt[:130])

    for r in rules:
        if r["enabled"] and r["category"] == "draft":
            lines.append("- %s" % r["text"])

    prompt_block = _block(lines)

    return {
        "active": bool(prompt_block),
        "blueprints": [],
        "rules": rules,
        "memos": memo_entries,
        "prefs": prefs,
        "corpus": {
            "liked_count": len(liked_revs),
            "disliked_count": len(disliked_revs),
            "min_likes_needed": MIN_LIKES_FOR_STAT_RULES,
            "highlight_good_count": sum(hl_good_tags.values()),
            "highlight_bad_count": sum(hl_bad_tags.values()),
            "subtitle_pct": sub_pct,
            "sent_len_med": sent_med,
            "para_med": para_med,
            "para_len_med": para_len_med,
            "one_sent_para_pct": one_sent_para_pct,
            "good_sent_len_med": good_len_med,
            "bad_sent_len_med": bad_len_med,
            "trial_pct": trial_pct,
            "reflect_pct": reflect_pct,
            "top_openings": [{"name": k, "count": v} for k, v in open_cnt.most_common(3)],
            "top_endings": [{"name": k, "count": v} for k, v in end_cnt.most_common(3)],
            "top_highlight_tags": [{"name": k, "count": v} for k, v in hl_good_tags.most_common(5)],
            "top_bad_highlight_tags": [{"name": k, "count": v} for k, v in hl_bad_tags.most_common(5)],
            "contrast_metrics": contrast_metrics[:6],
            "contrast_prefer": contrast_rules_prefer,
            "contrast_avoid": contrast_rules_avoid,
            "user_good_notes": user_good_notes[:5],
            "user_bad_notes": user_bad_notes[:5],
        },
        "overrides": overrides,
        "draft": {
            "total_count": len(draft_fbs),
            "good_sentence_count": len(sent_goods),
            "bad_sentence_count": len(sent_bads),
            "ab_choice_count": len(ab_choices),
            "top_good_tags": [{"name": k, "count": v} for k, v in good_reason_cnt.most_common(4)],
            "top_bad_tags": [{"name": k, "count": v} for k, v in bad_reason_cnt.most_common(4)],
            "ab_styles": [{"name": k, "count": v} for k, v in ab_style_cnt.most_common(3)],
            "recent_items": draft_fbs[:20],
        },
        "prompt_block": prompt_block,
    }
