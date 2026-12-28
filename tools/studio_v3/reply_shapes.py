"""AI 답의 칸 모양(B C-08). 답을 읽은 직후(ai_cards.parse_v3_patches)에 한 번 본다. 저장된 옛 대화에는 쓰지 않는다.
저장된 기업 분석 · 이력서 · 포트폴리오는 읽어서 내보낼 때 같은 표로 맞춘다(stored). 저장된 줄은 고치지 않는다.

- 뜻이 그대로인 작은 어긋남은 바로잡는다: 글이 올 자리의 글 목록은 잇고, 목록이 올 자리의 글 하나는 목록으로, 목록 속 null 은 뺀다.
- 곁가지 칸의 형이 틀려 쓸 수 없으면 그 칸만 뺀다.
- 알맹이 칸(CORE)이 없거나 형이 틀려 쓸 수 없으면 (None, 무엇이 문제인지)를 돌려준다. 다시 부르지는 않는다.
- 표에 없는 칸과 종류는 건드리지 않는다.
"""

_DROP = object()  # 쓸 수 없는 값


def _text(sep=" "):
    def fit(v):
        if isinstance(v, str):
            return v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return str(v)
        if isinstance(v, list):
            parts = [str(x) for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)]
            return sep.join(parts) if parts else _DROP
        return _DROP
    return fit


LINE = _text(" ")
LINES = _text("\n")
BODY = _text("\n\n")


def texts(v):
    """글의 목록."""
    if isinstance(v, (str, int, float)) and not isinstance(v, bool):
        v = [v]
    if not isinstance(v, list):
        return _DROP
    return [str(x) for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)]


def number(v):
    if isinstance(v, str) and len(v.strip()) <= 9 and v.strip().isdecimal():
        return int(v.strip())
    return v if isinstance(v, int) and not isinstance(v, bool) else _DROP


def obj(spec):
    """사전. 표에 있는 칸만 맞추고 쓸 수 없는 칸은 뺀다."""
    def fit(v):
        if not isinstance(v, dict):
            return _DROP
        out = dict(v)
        for key, rule in spec.items():
            if key in out and out[key] is not None:
                new = rule(out[key])
                if new is _DROP:
                    del out[key]
                else:
                    out[key] = new
        return out
    return fit


def items(spec):
    """사전의 목록. 사전 하나는 목록으로, 사전이 아닌 칸은 뺀다."""
    one = obj(spec)

    def fit(v):
        if isinstance(v, dict):
            if not any(k in v for k in spec):  # 항목 하나가 아니라 딴 모양의 사전
                return _DROP
            v = [v]
        if not isinstance(v, list):
            return _DROP
        return [one(x) for x in v if isinstance(x, dict)]
    return fit


def bullets(v):
    """{소스 번호: 글 목록}. 다 걸러져 빈 소스는 뺀다(빈 목록을 받으면 그 소스의 불릿이 지워진다)."""
    if not isinstance(v, dict):
        return _DROP
    out = {}
    for key, lines in v.items():
        fitted = texts(lines)
        if fitted is not _DROP and (fitted or lines == []):
            out[key] = fitted
    return out


def blocks(v):
    if not isinstance(v, dict):
        return _DROP
    out = {}
    for key, value in v.items():
        fitted = value if value is None else LINES(value)  # null 은 '바꾸지 않음'이라 둔다
        if fitted is not _DROP:
            out[key] = fitted
    return out


def self_checks(v):
    return v if isinstance(v, (list, dict)) else _DROP


_REQ = {"text": LINE, "match": LINE, "source_id": LINE, "evidence": LINE, "quote": LINE, "evidence_quote": LINE}
_COVER = {"note": LINE, "text": BODY, "used_sources": texts, "used_points": texts,
          "interview_watchouts": texts, "self_checks": self_checks}
_VARIANT = obj(dict(_COVER, style_label=LINE, summary=LINE))
_SLIDE = {"id": LINE, "kind": LINE, "source_id": LINE, "title": LINE, "subtitle": LINE, "tags": texts, "bullets": texts,
          "metric": LINE, "decision": LINE, "image_url": LINE, "image_caption": LINE}
_SUGGESTION = {"label": LINE, "prompt": LINE, "reason": LINE}


def _suggestions(value):
    # 눌렀을 때 다음 메시지가 되므로 수나 여러 조각을 임의로 문장으로 만들지 않는다.
    if not isinstance(value, list):
        return _DROP
    return items(_SUGGESTION)([
        {k: row[k] for k in _SUGGESTION if isinstance(row.get(k), str)}
        for row in value if isinstance(row, dict)
    ])

SHAPES = {
    "v3-source-card": {"title": LINE, "org": LINE, "period": LINE, "blocks": blocks, "tags": texts, "next_chips": texts},
    "v3-card-split": {
        "cards": items({"kind": LINE, "title": LINE, "org": LINE, "period": LINE, "blocks": blocks, "tags": texts, "lines": texts}),
        "suggestions": _suggestions,
    },
    "v3-source-suggestions": {"items": _suggestions},
    "v3-target-intel": {
        "research_items": items({"kind": LINE, "text": LINE, "citations": items({"source": number, "quote": LINE})}),
        "company_summary": obj({
            "name": LINE, "industry": LINE, "one_liner": LINE, "official_terms": texts, "strategic_focus": texts,
            "financial_series": items({"period": LINE, "note": LINE}), "revenue_mix": items({"segment": LINE, "trend": LINE}),
            "cashflow_health": obj({"verdict": LINE, "explain": LINE}),
            "competitor_and_market": obj({"competitors": texts, "edge": LINE, "risk": LINE}),
            "recent_disclosures": items({"source": LINE, "date": LINE, "title": LINE, "impact": LINE, "url": LINE}),
        }),
        "role_must_knows": items({"category": LINE, "title": LINE, "fact": LINE, "how_to_use": LINE}),
        "posting_breakdown": obj({"mission": LINE, "deadline": LINE, "must_haves": items(_REQ), "nice_to_haves": items(_REQ)}),
        "strategy": obj({
            "one_sentence": LINE, "recommended_source_ids": texts, "watch_outs": texts,
            "attack_points": items({"title": LINE, "why_company_cares": LINE, "source_title": LINE, "how_to_frame": LINE}),
            "interview_questions": items({"question": LINE, "hint": LINE}),
        }),
    },
    "v3-resume-patch": {"headline": LINE, "summary": LINES, "skills": texts, "bullets_by_source": bullets},
    "v3-portfolio-patch": {"title": LINE, "subtitle": LINE, "theme": LINE, "slides": items(_SLIDE)},
    "v3-cover-draft": dict(_COVER, plan_hints=items({"field": LINE, "quote": LINE})),
    "v3-cover-ab": {"note": LINE, "used_sources": texts, "used_points": texts, "variant_a": _VARIANT, "variant_b": _VARIANT},
    "v3-cover-plan": {
        **{k: LINES for k in ("claim", "scene", "link", "leave_out", "ask_me",
                              "scene_source_id", "scene_source_title")},
        "paragraph_evidence": items({"index": number, "source_id": LINE, "field": LINE, "quote": LINE}),
    },
    "v3-sentence-rewrite": {"items": items({"n": number, "text": LINE})},
}

# 알맹이 칸과 화면에 보일 이름. 있는데 쓸 수 없으면 답 전체를 받지 않는다
CORE = {
    "v3-source-card": {"blocks": "카드 내용"},
    "v3-card-split": {"cards": "나눈 카드"},
    "v3-target-intel": {"company_summary": "회사 요약", "posting_breakdown": "공고 요건"},
    "v3-resume-patch": {"bullets_by_source": "경험 불릿"},
    "v3-portfolio-patch": {"slides": "슬라이드"},
    "v3-cover-draft": {"text": "본문"},
    "v3-cover-ab": {"variant_a": "A안", "variant_b": "B안"},
    "v3-sentence-rewrite": {"items": "바꾼 문장"},
}


def fit(kind: str, data):
    """(바로잡은 data, None) 이거나 (None, 쓸 수 없는 까닭이 된 칸의 이름)."""
    spec = SHAPES.get(kind)
    if spec is None or not isinstance(data, dict):
        return data, None
    if kind == "v3-resume-patch":
        # 새 제안에 들어온 수를 문자열 제목이나 소개로 바꾸지 않는다. 구판 저장본은 stored에서 따로 읽는다.
        for key, label in (("headline", "제목"), ("summary", "소개")):
            value = data.get(key)
            if value is not None and not isinstance(value, str) and not (
                    isinstance(value, list) and all(isinstance(x, str) for x in value)):
                return None, label
    out = obj(spec)(data)
    for key, label in CORE.get(kind, {}).items():
        if data.get(key) not in (None, "", [], {}) and (key not in out or (not out[key] and kind != "v3-target-intel")):
            return None, label

    has = lambda *keys: any(str(out.get(k) or "").strip() if isinstance(out.get(k), str) else out.get(k) for k in keys)
    if kind == "v3-cover-draft" and not has("text"):
        return None, "본문"
    if kind == "v3-cover-ab":
        for key, label in CORE[kind].items():
            if not str((out.get(key) or {}).get("text") or "").strip():
                return None, label + " 본문"
    if kind == "v3-cover-plan" and not has("claim", "scene", "link", "leave_out", "ask_me"):
        return None, "계획의 내용"
    if kind == "v3-sentence-rewrite" and not out.get("items"):
        return None, "바꾼 문장"
    if kind == "v3-card-split" and data.get("cards") != [] and not any(c.get("blocks") for c in out.get("cards") or []):
        return None, "나눈 카드"
    if kind == "v3-resume-patch" and not has("headline", "summary", "skills", "bullets_by_source"):
        return None, "이력서 내용"
    if kind == "v3-portfolio-patch" and "slides" in out and not out["slides"]:
        del out["slides"]  # 빈 목록을 받으면 있던 슬라이드가 지워진다
    if kind == "v3-portfolio-patch" and not has("title", "subtitle", "slides"):
        return None, "슬라이드"
    return out, None


def check_patches(patches: list, raw_reply: str) -> list:
    """patches 마다 모양을 맞추고, 쓸 수 없는 것은 '끊긴 초안'과 같은 자리의 카드로 바꾼다."""
    out = []
    for p in patches:
        data, problem = fit(p.get("kind"), p.get("data"))
        if problem is None:
            out.append(dict(p, data=data))
        else:
            out.append({"kind": "v3-broken-patch", "data": {
                "message": "AI 답의 ‘%s’ 부분이 비었거나 모양이 달라 초안 카드로 만들지 못했어요." % problem,
                "raw_text": (raw_reply or "").strip(),
                "retry_message": "",
            }})
    return out


# 저장된 자료를 내보낼 때 쓰는 표와, 비운 칸을 알릴 때의 이름
_STORED = {"intel": "v3-target-intel", "resume": "v3-resume-patch", "portfolio": "v3-portfolio-patch"}
_NAMES = {"company_summary": "회사 요약", "role_must_knows": "직무 핵심", "posting_breakdown": "공고 요건",
          "strategy": "지원 전략", "headline": "한 줄 소개", "summary": "요약", "skills": "기술",
          "bullets_by_source": "경험 불릿", "title": "제목", "subtitle": "부제", "theme": "테마", "slides": "슬라이드"}
_EMPTY = (None, "", [], {})


def _lost(raw, out) -> bool:
    """맞추면서 사라진 값이 있는가. 빈 값과 목록 속 null 은 사라져도 잃은 것이 아니다."""
    if raw in _EMPTY or raw == out:
        return False
    if isinstance(raw, dict):
        if isinstance(out, list):  # 항목 하나를 목록으로 감쌌다
            return not out or _lost(raw, out[0])
        return any(raw[k] not in _EMPTY and (k not in out or _lost(raw[k], out[k])) for k in raw)
    if isinstance(raw, list):
        kept = [x for x in raw if x is not None]
        if isinstance(out, str):
            return any(not isinstance(x, (str, int, float)) for x in kept)
        return len(out) < len(kept) or any(_lost(a, b) for a, b in zip(kept, out))
    return False


def stored(kind: str, data):
    """저장된 값 → (내보낼 값, 비운 칸의 이름들). 맞는 모양의 값은 그대로다."""
    spec = SHAPES.get(_STORED.get(kind))
    if spec is None or data is None:
        return data, []
    out = obj(spec)(data)
    if out is _DROP:  # 통째로 딴 모양
        return (None if kind == "intel" else {}), ([] if data in _EMPTY else ["전체"])
    lost = [_NAMES.get(k, k) for k in data if data[k] not in _EMPTY and (k not in out or _lost(data[k], out[k]))]
    return out, lost
