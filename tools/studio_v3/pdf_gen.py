#!/usr/bin/env python3
"""v3 맞춤 A4 이력서 및 16:9 자동 조립 포트폴리오 HTML/PDF 생성기."""
import base64
import copy
import html
import math
import mimetypes
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
_here = str(ROOT / "tools" / "studio_v3")
if _here not in sys.path:
    sys.path.insert(0, _here)
# pdf_export를 불러올 때 보관판의 server.py가 현재 서버보다 먼저 잡히지 않도록 한다.
_base = str(ROOT / "tools" / "studio")
if _base not in sys.path:
    sys.path.insert(sys.path.index(_here) + 1, _base)

import pdf_export as base_pdf  # noqa: E402
import db as v3_db  # noqa: E402
import placeholders  # noqa: E402
import portfolio_images  # noqa: E402
import resume_layout  # noqa: E402

find_chrome = base_pdf.find_chrome
html_to_pdf_bytes = base_pdf.html_to_pdf_bytes

_INTERNAL_NOTE_RE = re.compile(
    r"\s*(?:\((?:이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|확인\s*필요[^)]*|내부\s*메모[^)]*)\)"
    r"|\[(?:내부\s*메모[^\]]*|확인\s*필요[^\]]*)\])\.?"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)\s*|(?<=요\.)\s*|\n+")

# 16:9(297mm × 167mm) 본문 영역 안전 줄 예산 (1단위 ≈ 본문 1줄 ≈ 6mm)
_SLIDE_BODY_BUDGET = 16.5
_CONT_BODY_BUDGET = 18.0
_LONG_PROJ_BULLETS = 7
_LONG_PROJ_CHARS = 650


def _esc(s) -> str:
    return html.escape(str(s or ""))


def _clean_note(text) -> str:
    """서류 출력에 섞이면 안 되는 시스템/이관 내부 메모만 걷어내고 사용자 원문은 유지한다."""
    s = v3_db._clean_export_note(str(text or ""))
    if not s:
        return ""
    s = _INTERNAL_NOTE_RE.sub("", s)
    return s.strip()


def _embed_file_data_uri(attachment) -> str:
    if attachment is None:
        return ""
    try:
        fp = attachment.path
        ctype = mimetypes.guess_type(str(fp))[0] or "image/png"
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        return "data:%s;base64,%s" % (ctype, b64)
    except OSError:
        return ""


def render_resume_html(db, target: dict, output: dict) -> str:
    settings = db.get_settings()
    prof = settings.get("profile") or {}
    content = placeholders.clean_resume(dict(output.get("content") or {}))
    layout = resume_layout.build(db, target, content)
    creds = db.list_sources("credential") or []

    proj_html = []
    for title_txt, org_txt, period_txt, tags, blts in layout.experiences:
        li_html = "".join("<li>%s</li>" % _esc(x) for x in blts)
        tags_html = "".join("<span class='tag'>%s</span>" % _esc(t) for t in tags)

        # 매우 긴 항목은 문맥에 맞게 불릿 단위로 자연스럽게 다음 쪽으로 넘어가게 한다
        total_chars = sum(len(x) for x in blts)
        proj_cls = "proj is-long" if (len(blts) >= _LONG_PROJ_BULLETS or total_chars >= _LONG_PROJ_CHARS) else "proj"

        head_left_parts = []
        if title_txt:
            head_left_parts.append("<strong class='proj-title'>%s</strong>" % _esc(title_txt))
        if org_txt:
            head_left_parts.append("<span class='proj-org'>%s</span>" % _esc(org_txt))
        head_right = ("<span class='proj-period'>%s</span>" % _esc(period_txt)) if period_txt else ""
        head_html = (
            "<div class='proj-head'><div class='proj-title-group'>%s</div>%s</div>"
            % ("".join(head_left_parts), head_right)
        ) if (head_left_parts or head_right) else ""

        proj_html.append(
            "<article class='%s'>%s%s%s</article>"
            % (
                proj_cls,
                head_html,
                ("<div class='tags'>%s</div>" % tags_html) if tags_html else "",
                ("<ul>%s</ul>" % li_html) if li_html else "",
            )
        )

    cred_rows = []
    for c in creds:
        if c.get("id") in layout.excluded:
            continue
        cb = c.get("blocks") or {}
        org_txt = _clean_note(c.get("org") or placeholders.source_title(c.get("title") or ""))
        role_txt = _clean_note(cb.get("role") or placeholders.source_title(c.get("title") or ""))
        if role_txt == org_txt:
            role_txt = _clean_note(cb.get("detail") or "")
        period_txt = str(c.get("period") or "").strip()
        if not (org_txt or role_txt or period_txt):
            continue  # 빈 이력 카드는 인쇄하지 않는다
        cat_txt = _clean_note(cb.get("category") or "") or "이력"
        cred_rows.append(
            "<div class='cred-row'>"
            "<span class='cred-cat'>%s</span>"
            "<strong class='cred-org'>%s</strong>"
            "<span class='cred-role'>%s</span>"
            "<span class='cred-per'>%s</span>"
            "</div>"
            % (_esc(cat_txt), _esc(org_txt), _esc(role_txt), _esc(period_txt))
        )
    cred_html = "".join(cred_rows)
    skills_html = "".join(
        "<span class='tag skill-tag'>%s</span>" % _esc(sk) for sk in layout.skills
    )

    author_name = (prof.get("name") or "").strip()
    name_html = ("<h1>%s</h1>" % _esc(author_name)) if author_name else ""
    co = placeholders.company(target.get("company"))
    meta_txt = " · ".join(x.strip() for x in (str(prof.get("contact") or ""), str(prof.get("link") or "")) if x.strip())
    font_face = base_pdf._font_css()

    return """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>%s 이력서</title>
<style>
%s
@page { size: A4; margin: 15mm 16mm 16mm; }
* { box-sizing: border-box; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
body {
  font-family: "Pretendard Variable", "Apple SD Gothic Neo", "Malgun Gothic", "맑은 고딕", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: #162033;
  background: #FFFFFF;
  line-height: 1.58;
  font-size: 10pt;
  margin: 0;
  word-break: keep-all;
  overflow-wrap: break-word;
  orphans: 3;
  widows: 3;
}
header {
  border-top: 2.5px solid #2656CF;
  border-bottom: 1.5px solid #162033;
  padding: 10px 0 11px;
  margin-bottom: 14px;
  page-break-inside: avoid;
  break-inside: avoid;
}
h1 {
  margin: 0;
  font-size: 19.5pt;
  font-weight: 800;
  letter-spacing: -0.025em;
  line-height: 1.22;
  color: #162033;
}
.headline {
  font-size: 10.8pt;
  font-weight: 700;
  color: #2656CF;
  margin-top: 4px;
  letter-spacing: -0.01em;
}
.meta {
  font-size: 8.8pt;
  color: #5F6E85;
  margin-top: 5px;
  font-variant-numeric: tabular-nums;
}
h2 {
  font-size: 10.6pt;
  font-weight: 800;
  letter-spacing: -0.01em;
  color: #162033;
  border-bottom: 1px solid #D6DFEC;
  padding-bottom: 4px;
  margin: 16px 0 9px;
  page-break-after: avoid;
  break-after: avoid;
}
.summary {
  background: #F3F6FC;
  padding: 9px 13px;
  border-left: 3px solid #2656CF;
  font-size: 9.8pt;
  line-height: 1.62;
  color: #162033;
  margin-bottom: 12px;
  white-space: pre-wrap;
  page-break-inside: avoid;
  break-inside: avoid;
}
.proj {
  margin-bottom: 13px;
  padding-bottom: 10px;
  border-bottom: 1px solid #E8EDF5;
  page-break-inside: avoid;
  break-inside: avoid;
}
.proj:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}
.proj.is-long {
  page-break-inside: auto;
  break-inside: auto;
}
.proj-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
  page-break-after: avoid;
  break-after: avoid;
}
.proj-title-group {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 3px 8px;
  min-width: 0;
}
.proj-title {
  font-size: 10.8pt;
  font-weight: 700;
  color: #162033;
  letter-spacing: -0.01em;
}
.proj-org {
  font-size: 9.2pt;
  font-weight: 600;
  color: #475569;
}
.proj-period {
  flex: none;
  font-size: 8.8pt;
  font-weight: 600;
  color: #5F6E85;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 5px 0 2px;
  page-break-inside: avoid;
  break-inside: avoid;
}
.tag {
  font-size: 8.2pt;
  font-weight: 600;
  padding: 1.5px 7px;
  border: 1px solid #D6DFEC;
  background: #F8FAFD;
  color: #334155;
  border-radius: 2px;
}
.skill-tag {
  border-color: #C7D7F5;
  background: #F3F6FC;
  color: #1E3A8A;
}
ul {
  margin: 5px 0 0;
  padding-left: 16px;
}
li {
  margin-bottom: 3px;
  font-size: 9.6pt;
  line-height: 1.56;
  color: #1E293B;
  white-space: pre-wrap;
  page-break-inside: avoid;
  break-inside: avoid;
}
li::marker {
  color: #2656CF;
}
.cred-row {
  display: grid;
  grid-template-columns: 62px 1.05fr 1.65fr auto;
  gap: 8px 10px;
  align-items: baseline;
  padding: 5px 0;
  border-bottom: 1px solid #E8EDF5;
  font-size: 9.3pt;
  page-break-inside: avoid;
  break-inside: avoid;
}
.cred-row:last-child {
  border-bottom: 0;
}
.cred-cat {
  font-size: 8.4pt;
  font-weight: 700;
  color: #2656CF;
}
.cred-org {
  font-weight: 700;
  color: #162033;
}
.cred-role {
  color: #334155;
}
.cred-per {
  color: #5F6E85;
  font-size: 8.7pt;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  text-align: right;
}
</style></head><body>
<header>
  %s
  %s
  %s
</header>
%s
%s
%s
%s
</body></html>""" % (
        _esc(co),
        font_face,
        name_html,
        ("<div class=\"headline\">%s</div>" % _esc(layout.headline)) if layout.headline else "",
        ("<div class=\"meta\">%s</div>" % _esc(meta_txt)) if meta_txt else "",
        ("<div class='summary'>%s</div>" % _esc(layout.summary)) if layout.summary else "",
        ("<h2>핵심 역량 · 도구</h2><div class='tags'>%s</div>" % skills_html) if skills_html else "",
        ("<h2>핵심 경험 · 프로젝트</h2>" + "".join(proj_html)) if proj_html else "",
        ("<h2>이력 · 학력 · 자격</h2>" + cred_html) if cred_html else "",
    )


def _resolve_portfolio_theme(raw_theme: str) -> tuple:
    """포트폴리오 테마 이름과 색 묶음을 돌려준다(내장 base_pdf.THEMES + 스튜디오 paper/tomoshibi 지원)."""
    key = (raw_theme or "").strip()
    if key == "paper":
        key = "editorial-paper"
    if key == "tomoshibi":
        return (
            "tomoshibi",
            {
                "bg": "#141210",
                "surface": "#1E1A16",
                "card": "#1E1A16",
                "border": "#3A332A",
                "text": "#F3EDE2",
                "muted": "#C2B8A8",
                "accent": "#E6AA72",
                "accent_soft": "#282119",
                "cover_bg": "#141210",
                "cover_text": "#F3EDE2",
                "cover_muted": "#C2B8A8",
                "cover_accent": "#E6AA72",
            },
        )
    if key in base_pdf.THEMES:
        return key, base_pdf.THEMES[key]
    return "editorial-paper", base_pdf.THEMES["editorial-paper"]


def _estimate_lines(text: str, chars_per_line: int) -> float:
    s = str(text or "").strip()
    if not s:
        return 0.0
    total = 0.0
    for para in s.splitlines():
        p = para.strip()
        total += max(1.0, math.ceil(len(p) / float(max(12, chars_per_line)))) if p else 0.5
    return total


def _split_long_bullet(text: str, max_chars: int) -> list:
    """한 항목이 한 장을 넘기면 문장 경계를 우선해 나눈다."""
    s = str(text or "").strip()
    chunks = []
    while len(s) > max_chars or s.count("\n") > 9:
        end = max_chars
        if s.count("\n") > 9:
            end = min(end, sum(len(l) + 1 for l in s.split("\n", 10)[:10]))
        # 먼저 문장, 이어서 낱말, 긴 코드나 줄바꿈 없는 한 문장은 마지막에 글자 단위로 나눈다.
        candidates = [m.end() for m in _SENTENCE_SPLIT_RE.finditer(s[:end])]
        cut = candidates[-1] if candidates else 0
        if cut < end // 2:
            cut = max(cut, s.rfind(" ", 0, end))
        if cut < end // 2:
            cut = end
        if s[:cut].strip():
            chunks.append(s[:cut].strip())
        s = s[cut:].strip()
    return chunks + ([s] if s else [])


def _paginate_project_slide(sl: dict, has_img: bool) -> list:
    """긴 프로젝트 슬라이드를 잘라 버리지 않고, 16:9 한 장 예산을 넘을 때만 자연스럽게 이어지는 장으로 나눈다."""
    metric = _clean_note(sl.get("metric") or "")
    decision = _clean_note(sl.get("decision") or "")
    subtitle = _clean_note(sl.get("subtitle") or "")
    tags = [str(t).strip() for t in (sl.get("tags") or []) if str(t or "").strip()]
    raw_bullets = [
        _clean_note(b)
        for b in (sl.get("bullets") or [])
        if str(b or "").strip() and str(b or "").strip() not in placeholders.HINT_LINES
    ]
    raw_bullets = [b for b in raw_bullets if b]

    # 부제나 두 강조 칸만으로도 한 장을 넘길 수 있다. 긴 칸은 그 이름을 남기고 다음 장에 잇는다.
    cpl_first = 34 if has_img else 58
    lead = [("subtitle", subtitle), ("metric", metric), ("decision", decision)]
    if sum(_estimate_lines(value, cpl_first) for _, value in lead) > 10 or len(subtitle) > 135:
        pages = []
        for key, value in lead:
            width = 50 if key == "subtitle" else cpl_first
            for part in _split_long_bullet(value, width * 8):
                section = dict(sl, subtitle="", metric="", decision="", bullets=[], tags=tags if not pages else [])
                section[key] = part
                pages.append(section)
        if raw_bullets:
            pages.extend(_paginate_project_slide(dict(sl, metric="", decision="", subtitle="", tags=[]), False))
        for no, page in enumerate(pages, 1):
            page.update(_part=no, _parts=len(pages))
            if no > 1:
                page.update(image_url="", image_caption="")
        return pages

    # 짧은 문장은 한 장에서 읽을 수 있도록 둔다.
    bullets = []
    for b in raw_bullets:
        bullets.extend(_split_long_bullet(b, 520))

    cpl_cont = 58

    extra_top = 0.0
    if len(subtitle) > 75:
        extra_top += 1.0
    if len(tags) > 6:
        extra_top += 0.9

    metric_cost = (2.1 + _estimate_lines(metric, cpl_first)) if metric else 0.0
    dec_cost = (2.1 + _estimate_lines(decision, cpl_first)) if decision else 0.0
    bullet_costs_first = [0.55 + _estimate_lines(b, cpl_first) for b in bullets]

    first_budget = max(8.0, _SLIDE_BODY_BUDGET - extra_top)
    total_first = metric_cost + dec_cost + sum(bullet_costs_first)

    if total_first <= first_budget or not bullets:
        return [dict(sl, metric=metric, decision=decision, subtitle=subtitle, tags=tags, bullets=bullets, _part=1, _parts=1)]

    # 1장: 핵심 성과·결정·이미지 + 남은 예산 안에 자연스럽게 들어가는 불릿 배치
    used = metric_cost + dec_cost
    first_bullets = []
    rest_idx = 0
    for idx, (b, cost) in enumerate(zip(bullets, bullet_costs_first)):
        if first_bullets and used + cost > first_budget:
            break
        if not first_bullets and (metric or decision or has_img) and used + cost > first_budget + 1.0:
            break
        first_bullets.append(b)
        used += cost
        rest_idx = idx + 1

    remaining = bullets[rest_idx:]
    pages = [
        dict(
            sl,
            metric=metric,
            decision=decision,
            subtitle=subtitle,
            tags=tags,
            bullets=first_bullets,
        )
    ]

    # 2장~: 전체 폭(1단)으로 남은 불릿을 여유 있게 배치
    cur_bullets = []
    cur_used = 0.0
    for b in remaining:
        cost = 0.55 + _estimate_lines(b, cpl_cont)
        if cur_bullets and cur_used + cost > _CONT_BODY_BUDGET:
            pages.append(
                dict(
                    sl,
                    metric="",
                    decision="",
                    subtitle="",
                    tags=[],
                    image_url="",
                    image_caption="",
                    bullets=cur_bullets,
                )
            )
            cur_bullets = [b]
            cur_used = cost
        else:
            cur_bullets.append(b)
            cur_used += cost
    if cur_bullets:
        pages.append(
            dict(
                sl,
                metric="",
                decision="",
                subtitle="",
                tags=[],
                image_url="",
                image_caption="",
                bullets=cur_bullets,
            )
        )

    part_count = len(pages)
    for p_idx, pg in enumerate(pages, 1):
        pg["_part"] = p_idx
        pg["_parts"] = part_count
    return pages


def render_portfolio_html(db, target: dict, output: dict) -> str:
    content = placeholders.clean_portfolio(copy.deepcopy(output.get("content") or {}))
    excluded = portfolio_images.excluded_sources(content)
    allowed_images = portfolio_images.allowed_sources(db, target, output, excluded)
    raw_slides = [sl for sl in content.get("slides") or []
                  if isinstance(sl, dict) and str(sl.get("source_id") or "").strip() not in excluded
                  and placeholders.has_slide_body(sl)]
    prof = db.get_settings().get("profile") or {}
    author = (prof.get("name") or "").strip()
    theme_id, theme = _resolve_portfolio_theme(content.get("theme") or "")
    co = placeholders.company(target.get("company"))
    role = (target.get("role") or "").strip()
    cover_title = next((str(sl["title"]).strip() for sl in raw_slides
                        if sl.get("kind") == "cover" and sl.get("title")), "")
    proj_foot_left = " · ".join(x for x in (co, author) if x)

    # 긴 프로젝트 슬라이드를 사전 분장하여 전체 쪽 번호(i / total)가 정확하게 맞도록 구성한다
    expanded_slides = []
    for sl in raw_slides:
        kind = sl.get("kind") or "project"
        attachment = portfolio_images.resolve(db, sl, allowed_images)
        img_uri = _embed_file_data_uri(attachment)
        sl["image_caption"] = attachment.caption if img_uri else ""
        # 표지·맺음에 본문을 쓴 경우에도 누락 없이 일반 슬라이드와 같은 방식으로 나눈다.
        if (kind in ("cover", "closing") and not (sl.get("bullets") or sl.get("metric") or sl.get("decision")
                or sl.get("ref_pdf_name") or img_uri) and len(sl.get("subtitle") or "") < 300):
            expanded_slides.append((sl, ""))
        else:
            sl = dict(sl, kind="project")
            parts = _paginate_project_slide(sl, has_img=bool(img_uri))
            for p in parts:
                expanded_slides.append((p, img_uri if p.get("_part", 1) == 1 else ""))

    slide_blocks = []
    total = max(1, len(expanded_slides))
    for i, (sl, img_uri) in enumerate(expanded_slides, 1):
        kind = sl.get("kind") or "project"
        tags_html = "".join(
            "<span class='tag'>%s</span>" % _esc(t.strip())
            for t in (sl.get("tags") or [])
            if str(t or "").strip()
        )
        if kind in ("cover", "closing"):
            title_txt = _clean_note(sl.get("title") or "")
            sub_txt = _clean_note(sl.get("subtitle") or "")
            eyebrow_txt = " · ".join(x for x in (co.strip(), role) if x and x not in title_txt and x not in sub_txt)
            slide_blocks.append(
                "<section class='slide is-cover'>"
                "<div class='cover-main'>"
                "%s"
                "%s"
                "%s"
                "%s"
                "</div>"
                "<div class='foot'><span>%s</span><span>%d / %d</span></div>"
                "</section>"
                % (
                    ("<div class='eyebrow'>%s</div>" % _esc(eyebrow_txt)) if eyebrow_txt else "",
                    ("<h1>%s</h1>" % _esc(title_txt)) if title_txt else "",
                    ("<p class='sub'>%s</p>" % _esc(sub_txt)) if sub_txt else "",
                    ("<div class='tags'>%s</div>" % tags_html) if tags_html else "",
                    _esc(author if author not in title_txt and author not in sub_txt else ""),
                    i,
                    total,
                )
            )
        else:
            part_no = sl.get("_part", 1)
            part_total = sl.get("_parts", 1)
            cont_badge = (
                "<span class='cont-badge'>이어서 %d/%d</span>" % (part_no, part_total)
                if part_total > 1 and part_no > 1
                else (
                    "<span class='cont-badge'>%d/%d</span>" % (part_no, part_total)
                    if part_total > 1
                    else ""
                )
            )
            title_txt = _clean_note(sl.get("title") or "")
            sub_txt = _clean_note(sl.get("subtitle") or "")
            li_html = "".join("<li>%s</li>" % _esc(b) for b in (sl.get("bullets") or []) if str(b or "").strip())
            cap_txt = _clean_note(sl.get("image_caption") or "")
            img_col = (
                "<div class='img-col'><img src='%s' alt='' />%s</div>"
                % (img_uri, ("<div class='cap'>%s</div>" % _esc(cap_txt)) if cap_txt else "")
            ) if img_uri else ""
            metric_txt = _clean_note(sl.get("metric") or "")
            dec_txt = _clean_note(sl.get("decision") or "")
            metric_box = (
                "<div class='metric'><span class='box-label'>핵심 성과</span><div class='box-text'>%s</div></div>"
                % _esc(metric_txt)
            ) if metric_txt else ""
            dec_box = (
                "<div class='dec'><span class='box-label'>핵심 선택과 이유</span><div class='box-text'>%s</div></div>"
                % _esc(dec_txt)
            ) if dec_txt else ""
            fields = [metric_txt, dec_txt, *(sl.get("bullets") or [])]
            short = (len(title_txt) <= 42 and len(sub_txt) < 60 and len(sl.get("tags") or []) <= 6
                     and len(fields) <= 6 and sum(_estimate_lines(t, 28 if img_uri else 45) for t in fields) <= 7
                     and sum(len(t) for t in fields) <= (170 if img_uri else 260))
            # 그림 없는 보통 길이의 장은 결과·판단을 나란히 놓을 수 있다.
            # 실제 두 열에서 더 긴 쪽과 아랫줄 본문의 높이로 여백을 정한다.
            if (not short and not img_uri and metric_txt and dec_txt and len(fields) <= 5
                    and _estimate_lines(title_txt, 31) <= 1 and _estimate_lines(sub_txt, 52) <= 1
                    and sum(len(tag) + 4 for tag in sl.get("tags") or []) <= 48):
                notes = max(_estimate_lines(t, 24) for t in fields[:2])
                points = sum(_estimate_lines(t, 49) for t in fields[2:])
                short = notes + points <= 9 and notes <= 4
            ref_pdf = str(sl.get("ref_pdf_name") or "").strip()
            if re.search(r"[/\\:]", ref_pdf):
                ref_pdf = ""
            foot_left_txt = " · ".join(
                x for x in (proj_foot_left, ("참고 자료: %s" % ref_pdf) if ref_pdf else "") if x
            )
            top_title_row = (
                "<div class='top-head'><h2>%s</h2>%s</div>" % (_esc(title_txt), cont_badge)
                if (title_txt or cont_badge)
                else ""
            )
            slide_blocks.append(
                "<section class='slide%s'>"
                "<div class='top'>%s%s%s</div>"
                "<div class='body %s'>"
                "<div class='txt-col'>%s%s%s</div>"
                "%s"
                "</div>"
                "<div class='foot'><span>%s</span><span>%d / %d</span></div>"
                "</section>"
                % (
                    (" is-continuation" if part_no > 1 else "") + (" is-short" if short else ""),
                    top_title_row,
                    ("<div class='sub2'>%s</div>" % _esc(sub_txt)) if sub_txt else "",
                    ("<div class='tags'>%s</div>" % tags_html) if tags_html else "",
                    "has-img" if img_uri else "",
                    metric_box,
                    dec_box,
                    ("<ul>%s</ul>" % li_html) if li_html else "",
                    img_col,
                    _esc(foot_left_txt),
                    i,
                    total,
                )
            )

    font_face = base_pdf._font_css()

    return """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>%s</title>
<style>
%s
:root {
  --slide-bg: %s;
  --slide-text: %s;
  --slide-muted: %s;
  --slide-surface: %s;
  --slide-border: %s;
  --slide-accent: %s;
  --slide-accent-soft: %s;
  --cover-bg: %s;
  --cover-text: %s;
  --cover-muted: %s;
  --cover-accent: %s;
}
@page { size: 297mm 167mm; margin: 0; }
* { box-sizing: border-box; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
body {
  margin: 0;
  font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: #e8e6e1;
  word-break: keep-all;
  overflow-wrap: break-word;
}
.slide {
  width: 297mm;
  min-height: 167mm;
  height: auto;
  margin: 0 auto 12px;
  padding: 13mm 18mm 10mm;
  background: var(--slide-bg);
  color: var(--slide-text);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  page-break-after: always;
  break-after: page;
  page-break-inside: avoid;
  break-inside: avoid;
}
.slide:last-child { page-break-after: auto; break-after: auto; margin-bottom: 0; }
@media print { body { background: var(--slide-bg); } .slide { margin: 0; } }
.slide.is-cover {
  background: #141210;
  background: var(--cover-bg);
  color: var(--cover-text);
  border-left: 5px solid var(--cover-accent);
  padding: 16mm 22mm 11mm;
}
.cover-main {
  margin: auto 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-width: 88%%;
}
.eyebrow {
  font-size: 9.8pt;
  letter-spacing: 0.08em;
  color: #E6AA72;
  color: var(--cover-accent);
  font-weight: 700;
}
h1 {
  margin: 0;
  font-size: 27pt;
  line-height: 1.24;
  letter-spacing: -0.025em;
  font-weight: 800;
  font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif;
}
.top {
  flex: none;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--slide-border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.top-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
h2 {
  margin: 0;
  font-size: 17.5pt;
  line-height: 1.28;
  letter-spacing: -0.02em;
  font-weight: 800;
  font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif;
}
.cont-badge {
  flex: none;
  font-size: 8.4pt;
  font-weight: 700;
  color: var(--slide-accent);
  background: var(--slide-accent-soft);
  border: 1px solid var(--slide-accent);
  padding: 1.5px 8px;
  border-radius: 2px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.sub {
  margin: 2px 0 4px;
  font-size: 12.5pt;
  line-height: 1.56;
  color: var(--cover-muted);
  opacity: 0.94;
}
.sub2 {
  font-size: 10.2pt;
  line-height: 1.46;
  color: var(--slide-muted);
}
.tags {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
  margin-top: 2px;
}
.tag {
  font-size: 8.2pt;
  font-weight: 600;
  padding: 1.5px 7px;
  border: 1px solid currentColor;
  border-radius: 2px;
  opacity: 0.84;
}
.body {
  flex: 1 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  margin: 2px 0;
  align-items: start;
}
.body.has-img {
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
}
.txt-col {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.metric {
  background: var(--slide-accent-soft);
  border-left: 3.5px solid var(--slide-accent);
  padding: 8px 11px;
  font-size: 10pt;
  line-height: 1.5;
  border-radius: 0 2px 2px 0;
}
.dec {
  background: var(--slide-surface);
  border: 1px solid var(--slide-border);
  padding: 8px 11px;
  font-size: 9.8pt;
  line-height: 1.5;
  border-radius: 2px;
}
.box-label {
  display: block;
  font-size: 8pt;
  font-weight: 800;
  letter-spacing: 0.03em;
  color: var(--slide-accent);
  margin-bottom: 2px;
}
.box-text {
  white-space: pre-wrap;
  font-variant-numeric: tabular-nums;
}
ul {
  margin: 2px 0 0;
  padding-left: 17px;
}
li {
  font-size: 10pt;
  line-height: 1.58;
  margin-bottom: 5px;
  white-space: pre-wrap;
}
li::marker {
  color: var(--slide-accent);
}
.is-short .top { padding-bottom: 4mm; }
.is-short h2 { font-size: 22pt; line-height: 1.3; }
.is-short .sub2 { font-size: 12pt; }
.is-short .body { margin-top: 4mm; gap: 6mm; }
.is-short .txt-col { gap: 4mm; }
.is-short .body:not(.has-img) .txt-col:has(.metric):has(.dec) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0,1fr));
}
.is-short ul { grid-column: 1/-1; padding-left: 6mm; }
.is-short li { font-size: 13pt; line-height: 1.55; margin-bottom: 2mm; }
.is-short .box-label { font-size: 9.5pt; margin-bottom: 1.5mm; }
.is-short .metric, .is-short .dec { padding: 3.6mm 4mm; font-size: 13.2pt; line-height: 1.5; }
.is-short .metric .box-text { font-weight: 650; }
.is-short .tag { font-size: 9pt; }
.is-short .has-img .txt-col { gap: 3mm; }
.is-short .has-img .metric, .is-short .has-img .dec { padding: 2mm 3mm; font-size: 12pt; }
.img-col {
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  padding: 6px;
  border: 1px solid var(--slide-border);
  background: var(--slide-surface);
  border-radius: 2px;
}
.img-col img {
  max-width: 100%%;
  max-height: 88mm;
  width: auto;
  height: auto;
  object-fit: contain;
  display: block;
}
.cap {
  font-size: 8.3pt;
  line-height: 1.4;
  color: var(--slide-muted);
  text-align: center;
}
.foot {
  flex: none;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  font-size: 8.4pt;
  opacity: 0.76;
  border-top: 1px solid var(--slide-border);
  padding-top: 6px;
  font-variant-numeric: tabular-nums;
}
.slide.is-cover .foot {
  border-top-color: currentColor;
}
</style></head><body data-theme='%s'>%s</body></html>""" % (
        _esc(cover_title or (co + " 포트폴리오").strip()),
        font_face,
        theme["bg"], theme["text"], theme["muted"],
        theme["surface"], theme["border"],
        theme["accent"], theme["accent_soft"],
        theme["cover_bg"], theme["cover_text"], theme["cover_muted"], theme["cover_accent"],
        _esc(theme_id),
        "".join(slide_blocks),
    )
