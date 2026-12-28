"""이력서·포트폴리오 실제 공개 레퍼런스의 공용 스키마·토큰·구조 설계도 포맷.

수집기(tools/collect/doc_collect.py), 카탈로그(doc_reference_catalog.py),
프롬프트 주입(document_examples.py), AI 추천(doc_reference_recommend.py)이
모두 이 한 곳의 상수와 규격을 공유한다.
"""

from __future__ import annotations

import hashlib
import pathlib
import re

DOC_KINDS = ("resume", "portfolio")

CORPUS_DIR = pathlib.Path("모범") / "정리"
RESUME_FILENAME = "DOC_RESUME.jsonl"
PORTFOLIO_FILENAME = "DOC_PORTFOLIO.jsonl"
DOC_FILENAMES = {
    "resume": RESUME_FILENAME,
    "portfolio": PORTFOLIO_FILENAME,
}
PACK_OPTIONAL_MEMBERS = {
    "모범/정리/" + RESUME_FILENAME: 32 * 1024 * 1024,
    "모범/정리/" + PORTFOLIO_FILENAME: 32 * 1024 * 1024,
}

CAREER_LEVELS = {
    "entry": "신입",
    "experienced": "경력",
    "common": "공통",
}

RESUME_LAYOUTS = {
    "1p_compact": "1페이지 압축형",
    "career_impact": "경력 성과형",
    "project_deep": "프로젝트 중심형",
    "skill_matrix": "기술·문제해결형",
}

PORTFOLIO_LAYOUTS = {
    "problem_case": "문제해결 케이스형",
    "tech_arch": "아키텍처·시스템형",
    "visual_deck": "작업물·시각 중심형",
    "metrics_growth": "실험·지표 개선형",
}

LAYOUTS_BY_KIND = {
    "resume": RESUME_LAYOUTS,
    "portfolio": PORTFOLIO_LAYOUTS,
}

IMPACT_STYLE_LABELS = {
    "metric_first": "수치·결과 선행",
    "action_result": "행동 → 결과",
    "problem_action": "문제 → 해결",
    "narrative": "서술·맥락형",
}

SKILL_FORMAT_LABELS = {
    "grouped": "분야별 묶음",
    "inline": "경험 내 병기",
    "list": "핵심 나열형",
}

DENSITY_LABELS = {
    "compact": "압축 밀도",
    "balanced": "균형 밀도",
    "detailed": "상세 서술형",
}

KEY_PREFIX = {
    "resume": "DR_",
    "portfolio": "DP_",
}

DOCREF_PREFIX = "docref:"
KEY_RE = re.compile(r"(?:DR|DP)_[A-Za-z0-9_-]{1,76}::[0-9]{1,7}")
CHOICE_RE = re.compile(r"docref:(?:DR|DP)_[A-Za-z0-9_-]{1,76}::[0-9]{1,7}@[0-9a-f]{24}")


def is_docref_choice(value) -> bool:
    return isinstance(value, str) and bool(CHOICE_RE.fullmatch(value))


def is_docref_key(value) -> bool:
    return isinstance(value, str) and bool(KEY_RE.fullmatch(value))


def choice_kind(value: str) -> str:
    if not is_docref_choice(value):
        return ""
    body = value[len(DOCREF_PREFIX):]
    if body.startswith("DR_"):
        return "resume"
    if body.startswith("DP_"):
        return "portfolio"
    return ""


def key_kind(key: str) -> str:
    if not is_docref_key(key):
        return ""
    if key.startswith("DR_"):
        return "resume"
    if key.startswith("DP_"):
        return "portfolio"
    return ""


def parse_choice(token: str) -> tuple[str, str]:
    """`docref:DR_...::1@<24hex>` -> (item_key, revision_hex)."""
    if not is_docref_choice(token):
        raise ValueError("참고 문서 선택 형식이 올바르지 않아요.")
    raw = token[len(DOCREF_PREFIX):]
    key, rev = raw.split("@", 1)
    return key, rev


def make_choice(item_key: str, rev: str) -> str:
    token = f"{DOCREF_PREFIX}{item_key}@{rev}"
    if not is_docref_choice(token):
        raise ValueError("참고 문서 선택 토큰을 만들 수 없어요.")
    return token


def revision(item: dict) -> str:
    """항목의 핵심 내용과 구조 설계도로 24자 hex 지문을 계산한다."""
    bp = item.get("blueprint") or {}
    parts = [
        str(item.get("item_key") or ""),
        str(item.get("kind") or ""),
        str(item.get("title") or ""),
        str(item.get("career_level") or ""),
        str(item.get("role_group") or ""),
        str(item.get("layout_type") or ""),
        str(item.get("year") or ""),
        str(item.get("body") or ""),
        str(bp.get("summary_line") or ""),
    ]
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:24]


def layout_label(kind: str, layout_type: str) -> str:
    table = LAYOUTS_BY_KIND.get(kind, {})
    return table.get(layout_type, "")


def career_level_label(level: str) -> str:
    return CAREER_LEVELS.get(level, "공통")


def _clean_list(values, limit: int = 12) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    out = []
    for v in values:
        if isinstance(v, str) and v.strip():
            out.append(" ".join(v.strip().split())[:120])
            if len(out) >= limit:
                break
    return out


def format_blueprint_prompt(item: dict) -> str:
    """AI 프롬프트용 구조 골격 설계도 텍스트. 원문 문장·고유명사·실제 사례는 절대 포함하지 않는다."""
    kind = item.get("kind") or ""
    bp = item.get("blueprint") if isinstance(item.get("blueprint"), dict) else {}
    level_lbl = career_level_label(str(item.get("career_level") or "common"))
    lay_lbl = layout_label(kind, str(item.get("layout_type") or "")) or str(item.get("layout_label") or "")

    if kind == "resume":
        page_est = str(bp.get("page_estimate") or "1p")
        sections = _clean_list(bp.get("section_order"), 10) or ["요약", "핵심 프로젝트", "기술 스택", "학력"]
        avg_bullets = bp.get("avg_bullets_per_item")
        avg_chars = bp.get("avg_bullet_chars")
        impact_code = str(bp.get("impact_style") or "action_result")
        impact_lbl = str(bp.get("impact_style_label") or IMPACT_STYLE_LABELS.get(impact_code, "행동 → 결과"))
        skill_code = str(bp.get("skill_format") or "grouped")
        skill_lbl = str(bp.get("skill_format_label") or SKILL_FORMAT_LABELS.get(skill_code, "분야별 묶음"))
        steps = _clean_list(bp.get("steps"), 6)
        guidance = " ".join(str(bp.get("guidance") or "").split())[:500]
        lines = [
            "[선택한 이력서 레퍼런스의 구조 골격 설계도 (원문 제외)]",
            f"- 대상 수준 · 유형: {level_lbl}" + (f" · {lay_lbl}" if lay_lbl else ""),
            f"- 분량 기준: {page_est} 기준 · 섹션 {len(sections)}개",
            f"- 섹션 순서: {' → '.join(sections)}",
            f"- 성과 배치 방식: {impact_lbl}",
            f"- 기술 스택 표기: {skill_lbl}",
        ]
        if isinstance(avg_bullets, (int, float)) and avg_bullets > 0:
            char_note = f" (줄당 평균 {int(round(avg_chars))}자 안팎)" if isinstance(avg_chars, (int, float)) and avg_chars > 0 else ""
            lines.append(f"- 경험당 불릿 밀도: 약 {avg_bullets:.1f}줄{char_note}")
        if steps:
            lines.append(f"- 항목 전개 순서: {' → '.join(steps)}")
        if guidance:
            lines.append(f"- 구성 지침: {guidance}")
        return "\n".join(lines)

    if kind == "portfolio":
        slides_est = bp.get("slide_count_est")
        slides_txt = f"약 {int(slides_est)}장" if isinstance(slides_est, (int, float)) and slides_est > 0 else "8~12장"
        flow_slots = _clean_list(bp.get("flow_slots"), 12) or ["표지", "프로필", "문제 정의", "의사결정", "작업물", "검증 지표", "회고"]
        proj_slots = _clean_list(bp.get("project_slots"), 8) or ["문제 정의", "의사결정", "구현·작업물", "검증 지표"]
        avg_bullets = bp.get("avg_bullets_per_slide")
        avg_chars = bp.get("avg_bullet_chars")
        density_code = str(bp.get("density") or "balanced")
        density_lbl = str(bp.get("density_label") or DENSITY_LABELS.get(density_code, "균형 밀도"))
        steps = _clean_list(bp.get("steps"), 6)
        guidance = " ".join(str(bp.get("guidance") or "").split())[:500]
        lines = [
            "[선택한 포트폴리오 레퍼런스의 구조 골격 설계도 (원문 제외)]",
            f"- 대상 수준 · 유형: {level_lbl}" + (f" · {lay_lbl}" if lay_lbl else ""),
            f"- 추정 장수 · 밀도: {slides_txt} · {density_lbl}",
            f"- 전체 흐름 슬롯: {' → '.join(flow_slots)}",
            f"- 프로젝트당 전개 슬롯: {' → '.join(proj_slots)}",
        ]
        if isinstance(avg_bullets, (int, float)) and avg_bullets > 0:
            char_note = f" (줄당 평균 {int(round(avg_chars))}자 안팎)" if isinstance(avg_chars, (int, float)) and avg_chars > 0 else ""
            lines.append(f"- 장당 텍스트 밀도: 불릿 약 {avg_bullets:.1f}줄{char_note}")
        if steps:
            lines.append(f"- 핵심 전개 단계: {' → '.join(steps)}")
        if guidance:
            lines.append(f"- 구성 지침: {guidance}")
        return "\n".join(lines)

    return ""
