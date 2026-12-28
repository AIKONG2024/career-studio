"""프로그램이 넣은 안내문 · 기본 이름. 서류의 내용이 아니므로 화면 · PDF · 내보내기에 내지 않는다.

안내는 화면이 자료 없이 따로 보인다. 예전 판이 저장해 둔 것은 고쳐 쓰지 않고 읽을 때 뺀다.
글자 그대로 같을 때만 뺀다(사용자가 덧붙이거나 고친 글은 건드리지 않는다).
"""
import re

SLIDE_HINT = "경험 카드에서 배경과 직접 실행한 내용을 채워 주세요."   # 예전 판이 빈 슬라이드에 저장했다
COVER_SUBTITLE = "핵심 경험 및 실행 근거 요약"                       # 이름이 없을 때 표지에 저장했다
# 예전 판의 '슬라이드 추가'가 칸에 저장했다(제목, 부제, 불릿 둘)
NEW_SLIDE = ("새 프로젝트 슬라이드", "핵심 맥락 한 줄",
             "문제와 배경을 한 줄로 적어 주세요.", "내가 직접 실행한 핵심 행동을 적어 주세요.")
HINT_LINES = (SLIDE_HINT, *NEW_SLIDE[2:])
SOURCE_TITLES = ("새 경험", "새 이력", "새 관점", "새 자료", "새 소스")
COVER_TITLES = ("새 항목", "새 문항")
COMPANIES = ("새 기업", "회사 미정")

_CO = "(?:%s)(?: .*)?" % "|".join(COMPANIES)
_HEADLINE = re.compile(r"%s 지원(?: · .*)?\Z" % _CO)
_PORT_TITLE = re.compile(r"%s 지원 포트폴리오\Z" % _CO)
_COVER_SLIDE = re.compile(r"%s 포트폴리오\Z" % _CO)
_CLOSING = re.compile(r"%s 팀에서 문제를 끝까지 해결하겠습니다\Z" % _CO)


def source_title(title: str) -> str:
    return "" if str(title or "").strip() in SOURCE_TITLES else str(title or "")


def company(name: str) -> str:
    return "" if str(name or "").strip() in COMPANIES else str(name or "")


def is_empty_slide(slide: dict) -> bool:
    return not (slide.get("bullets") or slide.get("metric") or slide.get("decision"))


def has_slide_body(slide: dict) -> bool:
    """PDF 에 찍을 슬라이드인가. 경험의 제목만 저절로 들어온 슬라이드는 빈 쪽이 되므로 찍지 않는다(내가 만든 제목만 있는 쪽은 찍는다)."""
    if (slide.get("kind") or "project") != "project":
        return True
    def filled(value):
        return any(str(x or "").strip() for x in (value if isinstance(value, list) else [value]))
    body = ("subtitle", "bullets", "metric", "decision", "image_url", "tags", "ref_pdf_name")
    return any(filled(slide.get(k)) for k in body) or (filled(slide.get("title")) and not slide.get("auto_empty"))


def _lines(lines):
    return [x for x in lines if x not in HINT_LINES] if isinstance(lines, list) else lines


def _blank(holder: dict, key: str, matches) -> None:
    value = holder.get(key)
    if isinstance(value, str) and matches(value):
        holder[key] = ""


def has_resume_body(source: dict, lines=None) -> bool:
    """이력서에 제목 말고도 찍을 것이 있는가. lines 는 이 서류에 저장된 그 경험의 불릿."""
    b = source.get("blocks") or {}
    texts = [source.get("org"), source.get("period"), *(source.get("tags") or []), *(lines or [])]
    texts += [b.get(k) for k in ("summary", "context", "action", "result_metric", "result_qual")]
    return any(str(x or "").strip() for x in texts)


def clean_resume(content: dict) -> dict:
    _blank(content, "headline", _HEADLINE.match)
    _blank(content, "summary", lambda v: v.startswith("핵심 경험: ")
           and all(t in SOURCE_TITLES for t in v[len("핵심 경험: "):].split(" · ")))
    if isinstance(content.get("bullets_by_source"), dict):
        content["bullets_by_source"] = {k: _lines(v) for k, v in content["bullets_by_source"].items()}
    return content


def clean_portfolio(content: dict) -> dict:
    _blank(content, "title", _PORT_TITLE.match)
    for sl in content.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        bullets = sl.get("bullets")
        if isinstance(bullets, list):
            sl["bullets"] = _lines(bullets)
            if SLIDE_HINT in bullets and is_empty_slide(sl):
                sl["auto_empty"] = True          # 경험을 채우면 이 슬라이드에 들어오게 표시해 둔다
        kind = sl.get("kind")
        _blank(sl, "title", lambda v: v in SOURCE_TITLES or v == NEW_SLIDE[0])
        _blank(sl, "subtitle", lambda v: v == NEW_SLIDE[1])
        if kind == "cover":
            if isinstance(sl.get("title"), str) and _COVER_SLIDE.match(sl["title"]):
                sl["title"] = "포트폴리오"
            _blank(sl, "subtitle", lambda v: v == COVER_SUBTITLE)
        elif kind == "closing":
            _blank(sl, "subtitle", _CLOSING.match)
    return content
