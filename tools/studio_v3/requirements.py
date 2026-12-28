"""공고 요건 → 근거 소스 → 어느 문항에서 그 소스를 골랐는지. 점수는 만들지 않는다.

'충족'은 AI 의 판단이고, 문항에서 소스를 골랐다고 글에 썼다는 뜻은 아니다. 화면도 그렇게 적는다."""


def coverage(intel, outputs, source_titles: dict) -> list:
    """[{kind, text, match, source_id, source_title, questions:[문항 차례]}]"""
    breakdown = (intel or {}).get("posting_breakdown") or {}
    covers = sorted(
        (o for o in outputs or [] if o.get("kind") == "cover"),
        key=lambda o: o.get("sort_order", 0),      # 같은 값은 받은 차례(db.get_target_detail)
    )
    cited = [set(str(x) for x in ((o.get("content") or {}).get("cited_source_ids") or [])) for o in covers]
    out = []
    for key, kind in (("must_haves", "필수"), ("nice_to_haves", "우대")):
        for req in breakdown.get(key) or []:
            if not isinstance(req, dict) or not str(req.get("text") or "").strip():
                continue
            sid = str(req.get("source_id") or "").strip()
            title = source_titles.get(sid) if sid else None
            out.append({
                "kind": kind,
                "text": str(req["text"]).strip(),
                "match": str(req.get("match") or ""),
                "source_id": sid if title is not None else "",
                "source_title": title or "",
                "questions": [i for i, ids in enumerate(cited, 1) if sid and sid in ids],
            })
    return out
