"""기업 분석에서 기업 포인트를 뽑고 문항에 맞춰 고르고 요약한다."""
import re

import dialogue
import research_notes

from ai_guides import detect_question_types, is_blank_cover_title, point_relevance  # noqa: E402


def strategy_attacks(strategy):
    return [(i, ap) for i, ap in enumerate(strategy.get("attack_points") or []) if isinstance(ap, dict)]


def company_strategy_line(value, source_titles=()):
    """기업용 문장에 경험 카드 제목이나 내부 번호가 섞인 경우 그 문장을 거른다."""
    if not isinstance(value, str):
        return ""
    normalized = re.sub(r"\s+", "", value).casefold()
    if re.search(r"\bsrc_[\w-]+", value) or any(
            title and re.sub(r"\s+", "", title).casefold() in normalized
            for title in source_titles if isinstance(title, str) and title.strip()):
        return ""
    return value.strip()


def extract_company_points(intel: dict, user_research_notes: str = "") -> list:
    """대시보드 기업분석(intel)에서 자소서 문항 작성 시 사용자가 체크해 녹일 수 있는 핵심 포인트 목록을 뽑는다.
    프론트엔드(TargetWriteView)와 동일한 ID 규칙을 사용해 1:1 매칭을 보장한다."""
    intel = intel if isinstance(intel, dict) else {}
    pts = []
    for i, row in enumerate(intel.get("research_items") or []):
        if not isinstance(row, dict) or not isinstance(row.get("citations"), list) or not row["citations"]:
            continue
        citation = row["citations"][0]
        text = row.get("text")
        if not isinstance(citation, dict) or not isinstance(text, str) or not text.strip() or citation.get("quote") != text:
            continue
        if row.get("basis") == "company" and row.get("kind") in ("customer", "solution", "change", "culture"):
            category = "회사 발표"
        elif row.get("basis") == "posting" and row.get("kind") == "duty":
            category = "공고 업무"
        else:
            continue
        # 인용의 끝이나 조건절이 잘리지 않게 본문은 그대로 둔다. 주소와 출처 ID는 문항 자료에 보내지 않는다.
        pts.append({"id": "fact_%d" % i, "category": category, "title": text[:90],
                    "detail": "%s · %s" % (str(citation.get("title") or category)[:90], text)})
    pb = intel.get("posting_breakdown") or {}
    for i, m in enumerate(pb.get("must_haves") or []):
        txt = str((m.get("text") if isinstance(m, dict) else m) or "").strip()
        if txt:
            pts.append({
                "id": "req_%d" % i,
                "category": "공고 요건",
                "title": txt[:90],
                "detail": "채용 공고 필수 요건",
            })

    for i, rm in enumerate(intel.get("role_must_knows") or []):
        if not isinstance(rm, dict):
            rm = {"title": str(rm or "")}
        title = str(rm.get("title") or "").strip()
        fact = str(rm.get("fact") or "").strip()
        how = str(rm.get("how_to_use") or "").strip()
        if title:
            detail = (fact + (" · 활용: " + how if how else "")).strip()
            pts.append({
                "id": "role_%d" % i,
                "category": "직무 핵심",
                "title": title[:90],
                "detail": detail[:280],
            })

    cs = intel.get("company_summary") or {}
    s_focus = [str(x).strip() for x in (cs.get("strategic_focus") or []) if str(x).strip()]
    if s_focus:
        pts.append({
            "id": "strat_focus",
            "category": "재무 · 사업",
            "title": "핵심 전략 방향: " + " · ".join(s_focus[:3])[:72],
            "detail": ", ".join(s_focus[:5])[:240],
        })
    fin = [f for f in (cs.get("financial_series") or []) if isinstance(f, dict) and f.get("period") and (f.get("revenue_label") or f.get("revenue_num"))]
    if fin:
        if len(fin) >= 2:
            f0, f1 = fin[0], fin[-1]
            r0 = f0.get("revenue_label") or ("%s%s" % (f0.get("revenue_num"), f0.get("unit") or ""))
            r1 = f1.get("revenue_label") or ("%s%s" % (f1.get("revenue_num"), f1.get("unit") or ""))
            m_note = ""
            if f0.get("margin_pct") is not None and f1.get("margin_pct") is not None:
                m_note = " (영업이익률 %s%% → %s%%)" % (f0["margin_pct"], f1["margin_pct"])
            pts.append({
                "id": "fin_trend",
                "category": "재무 · 사업",
                "title": "최근 실적 흐름 (%s → %s)" % (f0["period"], f1["period"]),
                "detail": "매출 %s → %s%s" % (r0, r1, m_note),
            })
        else:
            f0 = fin[0]
            r0 = f0.get("revenue_label") or ("%s%s" % (f0.get("revenue_num"), f0.get("unit") or ""))
            op = (" · 영업이익 %s" % f0["op_label"]) if f0.get("op_label") else ""
            pts.append({
                "id": "fin_trend",
                "category": "재무 · 사업",
                "title": "최근 실적 (%s)" % f0["period"],
                "detail": "매출 %s%s" % (r0, op),
            })

    mix = [x for x in (cs.get("revenue_mix") or []) if isinstance(x, dict) and x.get("segment")]
    if mix:
        mix_desc = ", ".join(
            "%s %s%%" % (x["segment"], x["share_pct"]) if x.get("share_pct") else x["segment"]
            for x in mix[:3]
        )
        pts.append({
            "id": "rev_mix",
            "category": "재무 · 사업",
            "title": "사업부 매출 구조: " + mix_desc[:75],
            "detail": " / ".join((x.get("trend") or "") for x in mix[:2] if x.get("trend"))[:220],
        })

    cm = cs.get("competitor_and_market") or {}
    if (cm.get("edge") or "").strip():
        pts.append({
            "id": "mkt_edge",
            "category": "재무 · 사업",
            "title": "경쟁사 대비 강점",
            "detail": cm["edge"].strip()[:240],
        })
    if (cm.get("risk") or "").strip():
        pts.append({
            "id": "mkt_risk",
            "category": "재무 · 사업",
            "title": "현재 업황 · 풀어야 할 과제",
            "detail": cm["risk"].strip()[:240],
        })

    for i, d in enumerate((cs.get("recent_disclosures") or [])[:3]):
        dt = (d.get("title") or "").strip()
        if dt:
            pts.append({
                "id": "disc_%d" % i,
                "category": "공시 · 투자",
                "title": "[%s] %s" % (d.get("source") or "공시", dt[:80]),
                "detail": (d.get("impact") or "").strip()[:220],
            })

    strategy = intel.get("strategy") or {}
    attacks = strategy_attacks(strategy)
    source_titles = [ap.get("source_title") for _, ap in attacks]
    if line := company_strategy_line(strategy.get("one_sentence"), source_titles):
        pts.append({"id": "pos_one_line", "category": "전략 · 공략", "title": "핵심 포지셔닝", "detail": line[:240]})
    for i, ap in attacks[:4]:
        title = company_strategy_line(ap.get("title"), source_titles)
        if title:
            detail = " · ".join(filter(None, (
                company_strategy_line(ap.get(key), source_titles) for key in ("why_company_cares", "how_to_frame")
            )))
            pts.append({"id": "atk_%d" % i, "category": "전략 · 공략", "title": title[:90], "detail": detail[:280]})
    if notes := research_notes.excerpt({research_notes.FIELD: user_research_notes}, 260):
        pts.append({"id": "user_notes", "category": "내 조사 메모", "title": "내가 직접 조사한 기업 메모", "detail": notes})
    return pts


def recommend_default_point_ids(intel: dict, question_title: str) -> list:
    """회사·직무 문항은 확인한 회사 사실과 실제 업무를 한 가지씩 먼저 제안한다."""
    if is_blank_cover_title(question_title):
        return []
    pts = extract_company_points(intel)
    if not pts:
        return []
    avail = [p["id"] for p in pts]
    avail_set = set(avail)
    qtypes = detect_question_types(question_title or "")
    if not qtypes:
        return []

    relevance = point_relevance(qtypes)
    company = [p["id"] for p in pts if p["category"] == "회사 발표"][:1]
    duty = [p["id"] for p in pts if p["category"] == "공고 업무"][:1]
    if relevance == "company":
        pref = company + duty + ["atk_0", "pos_one_line", "mkt_risk", "strat_focus", "role_0", "disc_0", "mkt_edge", "fin_trend", "req_0"]
        picked = [pid for pid in pref if pid in avail_set][:3]
        return picked or avail[:2]
    if relevance == "role":
        pref = duty + company + ["atk_0", "pos_one_line", "role_0", "req_0", "strat_focus", "mkt_risk", "role_1"]
        picked = [pid for pid in pref if pid in avail_set][:2]
        return picked or avail[:2]
    return []


def _attack_point_matches_sources(ap: dict, linked_sources: list) -> bool:
    """공략을 만든 경험의 제목이 선택한 소스와 정확히 일치할 때만 보낸다."""
    def title(value):
        return " ".join(value.split()).casefold() if isinstance(value, str) else ""

    source_title = title(ap.get("source_title")) if isinstance(ap, dict) else ""
    return bool(source_title and any(source_title == title(s.get("title")) for s in linked_sources))


def points_for_cover(target, linked_sources):
    intel = target.get("intel") or {}
    attacks = strategy_attacks(intel.get("strategy") or {})
    excluded = {"atk_%d" % i for i, ap in attacks
                if ap.get("source_title") and not _attack_point_matches_sources(ap, linked_sources)}
    return [point for point in extract_company_points(intel, target.get(research_notes.FIELD) or "")
            if point["id"] not in excluded]


def matched_strategy_attacks(strategy, linked_sources):
    attacks = strategy_attacks(strategy)
    titles = [ap.get("source_title") for _, ap in attacks]
    kept = []
    for _, ap in attacks:
        if _attack_point_matches_sources(ap, linked_sources):
            item = {key: company_strategy_line(ap.get(key), titles)
                    for key in ("title", "why_company_cares", "how_to_frame")}
            if any(item.values()):
                kept.append(item)
    return kept


def posting_mission(target: dict) -> str:
    """예전 분석의 추측이 입사 동기로 바뀌지 않게 공고 원문 안에서 찾은 목적만 전한다."""
    source = (target.get("intel") or {}).get("posting_breakdown") or {}
    mission = source.get("mission")
    mission = mission.strip() if isinstance(mission, str) else ""
    return mission if mission and mission in (target.get("posting_text") or "") else ""


def _build_cover_company_brief(
    target: dict,
    linked_sources: list,
    selected_points: list,
    qtypes: list,
    *, company_facing: bool = False,
) -> tuple:
    """자소서 작성·교정에 전달할 기업분석 브리프를 조립한다 (화면 체크 상태와 100% 일치하는 단일 진실 원칙).
    - Layer A (기본 회사·공고 맥락 — 항상 포함): 회사명, 직무, 한 줄 소개, 채용 미션, 공고 요건/원문, 주의사항.
    - Layer B (구체 기업분석 소재 — 체크한 포인트만 100% 엄격 반영):
      · 사용자가 체크한 포인트(`selected_points`)가 1개 이상일 때만 해당 포인트와 공식 용어·선택 소스 매칭 공략 포인트를 전달하고,
        체크하지 않은 재무·공시·경쟁 과제·전략 키워드는 넘기지 않는다.
      · 체크한 포인트가 0개일 때(`전체 해제` 또는 경험 중심 문항)는 Layer A 기본 맥락만 전달해 내 경험 중심으로 작성하게 한다.
    Returns: (brief_dict, has_selected_points)
    """
    intel = (target or {}).get("intel") or {}
    cs = intel.get("company_summary") or {}
    pb_data = intel.get("posting_breakdown") or {}
    strat = intel.get("strategy") or {}
    has_selected = bool(selected_points)

    brief = {
        "company": (target or {}).get("company") or "",
        "role": (target or {}).get("role") or "",
        "job_group": (target or {}).get("job_group") or "",
        "one_liner": cs.get("one_liner") or "",
        "posting_mission": posting_mission(target or {}),
        "must_haves": [m.get("text") for m in (pb_data.get("must_haves") or []) if m.get("text")][:6],
        "nice_to_haves": [m.get("text") for m in (pb_data.get("nice_to_haves") or []) if m.get("text")][:4],
        "posting_excerpt": dialogue.prefix((target or {}).get("posting_text") or "", 1_800),
        "watch_outs": strat.get("watch_outs") or [],
    }
    if company_facing or point_relevance(qtypes) or any(p.get("id") == "user_notes" for p in selected_points):
        if notes := research_notes.excerpt(target or {}, research_notes.COVER_CHARS):
            brief[research_notes.FIELD] = notes
    if any(point.get("id") != "user_notes" for point in selected_points):
        brief["official_terms"] = (cs.get("official_terms") or [])[:8]
        matched_aps = matched_strategy_attacks(strat, linked_sources)
        if matched_aps:
            brief["matched_attack_points"] = matched_aps[:3]
    else:
        brief["official_terms"] = []
    return brief, has_selected


# 어느 회사/IT·제조 자소서에도 공통으로 나오는 범용 단어는 '기업 고유 분석 키워드'에서 제외한다
_COMMON_WORDS = frozenset({
    "회사", "기업", "직무", "업무", "기반", "관련", "활용", "통해", "구축", "운영",
    "개발", "시스템", "경험", "역량", "가능", "필요", "중심", "확대", "강화", "기술",
    "분야", "지원", "채용", "공고", "해결", "문제", "개선", "진행", "수행", "관리",
    "제공", "적용", "분석", "설계", "구현", "최적화", "고도화", "현재", "최근", "핵심",
    "전략", "방향", "과제", "성장", "사업", "시장", "고객", "서비스", "솔루션", "플랫폼",
    "프로젝트", "국내", "해외", "글로벌", "지속", "위한", "대한", "있는", "하는", "되는",
    "있습니다", "합니다", "입니다", "그리고", "또한", "통한", "바탕으로", "수준", "정도",
    "포함", "이상", "이하", "기준", "방식", "환경", "과정", "결과", "목표", "계획",
    # 범용 기술·현장어 (기업 고유 전략·사업·이슈와 구분)
    "데이터", "모델", "학습", "인공지능", "ai", "ml", "sw", "it", "센서", "현장",
    "품질", "성능", "자동화", "예측", "분류", "탐지", "수집", "처리", "파이프라인",
    "알고리즘", "코드", "서버", "클라우드", "소프트웨어", "엔지니어", "엔지니어링",
    "실무", "협업", "소통", "표준", "표준화", "검증", "테스트", "배포", "모니터링",
    "효율", "효율화", "안정", "안정화", "정확도", "오차", "결측", "시계열", "로그",
    "대시보드", "리포트", "api", "python", "sql", "llm", "rag", "gpu", "실시간",
    "전반", "구간", "수치", "지표", "성과", "역할", "조직", "고객사", "매출", "영업이익",
    "비중", "규모", "확보", "도입", "전환", "확장", "진출", "경쟁", "경쟁사", "리스크",
    "이슈", "트렌드", "변화", "유지", "감소", "증가", "향상", "절감", "단축", "실제",
    "다양", "다양한", "높은", "주요", "신규", "기존", "자체", "전체", "부분", "경우",
    "통합", "연계", "연동", "대응", "적극", "집중", "추진", "달성", "기여", "강점",
    "약점", "한계", "요구", "요건", "우대", "필수", "이해", "능력", "보유", "기회",
    "초기", "속도", "조건", "차이", "다수", "여러", "직접", "먼저", "이후", "반복",
    "작업", "작업자", "오류", "장애", "불편", "기록", "정리", "확인", "유형", "단위",
    "단계", "항목", "방안", "체계", "구조", "특성", "요소", "영역", "측면", "관점",
    "이유", "계기", "경향", "흐름", "상태", "상황", "시간", "기간", "비용", "인력",
})
_JOSA_TAIL = re.compile(
    r"(?:에서|으로|에게|까지|부터|보다|처럼|만큼|이나|라도|은|는|이|가|을|를|의|에|로|과|와|도|만|며|고)$"
)


def company_words(target: dict = None, selected_points: list = None) -> list:
    """체크된 기업분석 포인트(또는 오프라인 평가 시 target.intel 전체)에서 범용 직무어를 제외한 고유 사업·제품·과제 키워드를 추출한다.
    - selected_points 가 비어 있지 않은 리스트이면: 체크한 포인트(+ 회사 한 줄 소개)만 기준으로 추출 (단일 진실 원칙).
    - selected_points 가 빈 리스트([])이면: 사용자가 기업 포인트를 해제한 상태이므로 체크 안 한 DART/공시 키워드를 추출하지 않음.
    - selected_points 가 None 이면: 오프라인/과거 분석 호환 모드로 target.intel 전체에서 추출.
    """
    blobs = []
    intel = (target or {}).get("intel") or {}
    cs = intel.get("company_summary") or {}
    if selected_points is not None:
        if len(selected_points) == 0:
            return []
        if cs.get("one_liner"):
            blobs.append(str(cs["one_liner"]))
        for pt in selected_points:
            if isinstance(pt, dict):
                blobs.append(str(pt.get("title") or ""))
                blobs.append(str(pt.get("detail") or ""))
    else:
        if cs.get("one_liner"):
            blobs.append(str(cs["one_liner"]))
        for kw in cs.get("strategic_focus") or []:
            blobs.append(str(kw))
        for ot in cs.get("official_terms") or []:
            blobs.append(str(ot))
        cm = cs.get("competitor_and_market") or {}
        if cm.get("edge"):
            blobs.append(str(cm["edge"]))
        if cm.get("risk"):
            blobs.append(str(cm["risk"]))
        for m in (cs.get("revenue_mix") or [])[:4]:
            if isinstance(m, dict):
                blobs.append(str(m.get("segment") or ""))
                blobs.append(str(m.get("trend") or ""))
        for d in (cs.get("recent_disclosures") or [])[:3]:
            if isinstance(d, dict):
                blobs.append(str(d.get("title") or ""))
                blobs.append(str(d.get("impact") or ""))
        for rm in (intel.get("role_must_knows") or [])[:4]:
            if isinstance(rm, dict):
                blobs.append(str(rm.get("title") or ""))
                blobs.append(str(rm.get("fact") or ""))

    comp_low = ((target or {}).get("company") or "").strip().lower()
    raw = " ".join(blobs)
    if not raw.strip():
        return []
    tokens = []
    seen = set()
    for m in re.findall(r"[가-힣]{2,10}|[A-Za-z][A-Za-z0-9+_-]{2,14}", raw):
        t = m
        if re.match(r"^[가-힣]+$", t):
            stem = _JOSA_TAIL.sub("", t)
            if len(stem) >= 2:
                t = stem
        low = t.lower()
        if len(t) < 2 or low in _COMMON_WORDS or t in _COMMON_WORDS:
            continue
        if comp_low and (low == comp_low or low in comp_low):
            continue
        if low in ("the", "and", "for", "with", "from", "that", "this", "using", "based", "dart", "kind"):
            continue
        if low not in seen:
            seen.add(low)
            tokens.append(t)
    return tokens
