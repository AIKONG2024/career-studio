#!/usr/bin/env python3
"""v3 맞춤 A4 이력서 및 16:9 자동 조립 포트폴리오 HTML/PDF 생성기."""
import base64
import html
import mimetypes
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (ROOT / "tools" / "studio", ROOT / "tools" / "studio_v3"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pdf_export as base_pdf  # noqa: E402

find_chrome = base_pdf.find_chrome
html_to_pdf_bytes = base_pdf.html_to_pdf_bytes


def _esc(s) -> str:
    return html.escape(str(s or ""))


def _embed_file_data_uri(db, url: str) -> str:
    if not url or not url.startswith("/api/v3/files/"):
        return ""
    parts = url.split("/")
    if len(parts) < 6:
        return ""
    sid, fname = parts[4], parts[5]
    try:
        fp = db.resolve_source_file(sid, fname)
        ctype = mimetypes.guess_type(str(fp))[0] or "image/png"
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        return "data:%s;base64,%s" % (ctype, b64)
    except Exception:
        return ""


def render_resume_html(db, target: dict, output: dict) -> str:
    settings = db.get_settings()
    prof = settings.get("profile") or {}
    content = output.get("content") or {}
    bullets_map = content.get("bullets_by_source") or {}
    custom_order = content.get("source_order") or []
    excluded_set = set(str(x) for x in (content.get("excluded_source_ids") or []) if x)

    candidate_ids = []
    seen_ids = set()
    for raw_list in (custom_order, target.get("linked_source_ids") or [], list(bullets_map.keys())):
        for sid in raw_list:
            sid_s = str(sid or "").strip()
            if not sid_s or sid_s in seen_ids or sid_s in excluded_set:
                continue
            seen_ids.add(sid_s)
            candidate_ids.append(sid_s)

    linked = [db.get_source(sid) for sid in candidate_ids]
    linked = [s for s in linked if s and s.get("kind") != "credential"]
    creds = db.list_sources("credential")

    proj_html = []
    for s in linked:
        b = s["blocks"]
        blts = bullets_map.get(s["id"]) or [x for x in (b.get("context"), b.get("action"), b.get("result_metric") or b.get("result_qual")) if x]
        li_html = "".join("<li>%s</li>" % _esc(x) for x in blts if str(x or "").strip())
        tags_html = "".join("<span class='tag'>%s</span>" % _esc(t) for t in (s["tags"] or []) if str(t or "").strip())
        proj_html.append(
            "<div class='proj'>"
            "<div class='proj-head'><strong>%s</strong><span>%s</span></div>"
            "%s"
            "<div class='tags'>%s</div>"
            "<ul>%s</ul>"
            "</div>"
            % (
                _esc(s["title"]),
                _esc(" · ".join(x for x in (s["org"], s["period"]) if x)),
                ("<div class='sub'>%s</div>" % _esc(b.get("summary"))) if b.get("summary") else "",
                tags_html,
                li_html,
            )
        )

    cred_rows = []
    for c in creds:
        org_txt = (c["org"] or c["title"] or "").strip()
        role_txt = (c["blocks"].get("role") or c["title"] or "").strip()
        if role_txt == org_txt:
            role_txt = (c["blocks"].get("detail") or "").strip()
        cred_rows.append(
            "<div class='cred-row'><span class='cred-cat'>%s</span><strong>%s</strong><span>%s</span><span class='cred-per'>%s</span></div>"
            % (_esc(c["blocks"].get("category") or "이력"), _esc(org_txt), _esc(role_txt), _esc(c["period"]))
        )
    cred_html = "".join(cred_rows)
    skills_html = "".join("<span class='tag'>%s</span>" % _esc(sk) for sk in (content.get("skills") or []) if str(sk or "").strip())

    author_name = (prof.get("name") or "").strip()
    name_html = ("<h1>%s</h1>" % _esc(author_name)) if author_name else ""
    font_face = base_pdf._font_css()

    return """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>%s 이력서</title>
<style>
%s
@page { size: A4; margin: 14mm 15mm; }
* { box-sizing: border-box; }
body { font-family: "Pretendard Variable", "Apple SD Gothic Neo", "Malgun Gothic", "맑은 고딕", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #111; line-height: 1.55; font-size: 10.5pt; margin: 0; word-break: keep-all; overflow-wrap: break-word; }
header { border-bottom: 2px solid #111; padding-bottom: 10px; margin-bottom: 14px; }
h1 { margin: 0; font-size: 20pt; font-family: "Pretendard Variable", "AppleMyungjo", "Batang", "바탕", "Malgun Gothic", "맑은 고딕", Georgia, serif; }
.headline { font-size: 11pt; font-weight: 700; color: #5E1F4F; margin-top: 3px; }
.meta { font-size: 9pt; color: #555; margin-top: 4px; }
h2 { font-size: 11.5pt; border-bottom: 1px solid #ddd; padding-bottom: 4px; margin: 16px 0 8px; }
.summary { background: #f8f7f4; padding: 9px 12px; border-left: 3px solid #111; font-size: 10pt; margin-bottom: 10px; white-space: pre-wrap; }
.proj { margin-bottom: 12px; page-break-inside: avoid; break-inside: avoid; }
.proj-head { display: flex; justify-content: space-between; font-size: 11pt; }
.proj-head span { font-size: 9pt; color: #666; }
.sub { font-size: 9.5pt; color: #444; margin: 2px 0 4px; }
.tags { display: flex; flex-wrap: wrap; gap: 4px; margin: 4px 0; }
.tag { font-size: 8.5pt; padding: 1px 6px; border: 1px solid #ccc; background: #fafafa; }
ul { margin: 4px 0 0; padding-left: 16px; }
li { margin-bottom: 2px; font-size: 9.8pt; }
.cred-row { display: grid; grid-template-columns: 62px 1.1fr 1.6fr auto; gap: 8px; align-items: start; padding: 4px 0; border-bottom: 1px solid #eee; font-size: 9.5pt; page-break-inside: avoid; break-inside: avoid; }
.cred-cat { font-weight: 700; color: #5E1F4F; }
.cred-per { color: #666; font-size: 9pt; }
</style></head><body>
<header>
  %s
  <div class="headline">%s</div>
  <div class="meta">%s</div>
</header>
%s
%s
<h2>핵심 경험 · 프로젝트</h2>
%s
%s
</body></html>""" % (
        _esc(target["company"]),
        font_face,
        name_html,
        _esc(
            content.get("headline")
            or (("%s %s 지원" % (target["company"], target["role"])) if (target.get("role") or "").strip() else ("%s 지원" % target["company"]))
        ),
        _esc(" · ".join(x for x in (prof.get("contact"), prof.get("link")) if x)),
        ("<div class='summary'>%s</div>" % _esc(content.get("summary"))) if content.get("summary") else "",
        ("<h2>핵심 역량 · 도구</h2><div class='tags'>%s</div>" % skills_html) if skills_html else "",
        "".join(proj_html) or "<p>연결된 경험이 없습니다.</p>",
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


def render_portfolio_html(db, target: dict, output: dict) -> str:
    content = output.get("content") or {}
    slides = content.get("slides") or []
    prof = (db.get_settings().get("profile") or {})
    author = (prof.get("name") or "").strip()
    theme_id, theme = _resolve_portfolio_theme(content.get("theme") or "")
    proj_foot_left = " · ".join(x for x in (target["company"], author) if x)
    slide_blocks = []
    total = max(1, len(slides))
    for i, sl in enumerate(slides, 1):
        kind = sl.get("kind") or "project"
        img_uri = _embed_file_data_uri(db, sl.get("image_url") or "")
        tags_html = "".join("<span class='tag'>%s</span>" % _esc(t) for t in (sl.get("tags") or []) if str(t or "").strip())
        if kind in ("cover", "closing"):
            eyebrow_txt = " · ".join(x for x in ((target.get("company") or "").strip(), (target.get("role") or "").strip()) if x)
            slide_blocks.append(
                "<section class='slide is-cover'>"
                "<div class='eyebrow'>%s</div>"
                "<h1>%s</h1>"
                "<p class='sub'>%s</p>"
                "<div class='tags'>%s</div>"
                "<div class='foot'><span>%s</span><span>%d / %d</span></div>"
                "</section>"
                % (
                    _esc(eyebrow_txt),
                    _esc(sl.get("title") or ""), _esc(sl.get("subtitle") or ""),
                    tags_html, _esc(author), i, total,
                )
            )
        else:
            li_html = "".join("<li>%s</li>" % _esc(b) for b in (sl.get("bullets") or []) if str(b or "").strip())
            img_col = (
                "<div class='img-col'><img src='%s' alt='' />%s</div>"
                % (img_uri, ("<div class='cap'>%s</div>" % _esc(sl.get("image_caption"))) if sl.get("image_caption") else "")
            ) if img_uri else ""
            metric_box = ("<div class='metric'><strong>핵심 성과</strong> %s</div>" % _esc(sl.get("metric"))) if sl.get("metric") else ""
            dec_box = ("<div class='dec'><strong>핵심 선택과 이유</strong> %s</div>" % _esc(sl.get("decision"))) if sl.get("decision") else ""
            ref_pdf = str(sl.get("ref_pdf_name") or "").strip()
            foot_left_txt = " · ".join(
                x for x in (proj_foot_left, ("참고 자료: %s" % ref_pdf) if ref_pdf else "") if x
            )
            slide_blocks.append(
                "<section class='slide'>"
                "<div class='top'><h2>%s</h2><div class='sub2'>%s</div><div class='tags'>%s</div></div>"
                "<div class='body %s'>"
                "<div class='txt-col'>%s%s<ul>%s</ul></div>"
                "%s"
                "</div>"
                "<div class='foot'><span>%s</span><span>%d / %d</span></div>"
                "</section>"
                % (
                    _esc(sl.get("title") or ""), _esc(sl.get("subtitle") or ""), tags_html,
                    "has-img" if img_uri else "",
                    metric_box, dec_box, li_html, img_col,
                    _esc(foot_left_txt), i, total,
                )
            )

    font_face = base_pdf._font_css()

    return """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>%s 포트폴리오</title>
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
body { margin: 0; font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #e8e6e1; word-break: keep-all; overflow-wrap: break-word; }
.slide { width: 297mm; min-height: 167mm; height: auto; margin: 0 auto 12px; padding: 14mm 18mm 10mm; background: var(--slide-bg); color: var(--slide-text); display: flex; flex-direction: column; justify-content: space-between; page-break-after: always; break-after: page; }
.slide:last-child { page-break-after: auto; break-after: auto; margin-bottom: 0; }
@media print { body { background: var(--slide-bg); } .slide { margin: 0; } }
.slide.is-cover { background: #141210; background: var(--cover-bg); color: var(--cover-text); justify-content: center; gap: 10px; }
.eyebrow { font-size: 10pt; letter-spacing: 0.08em; color: #E6AA72; color: var(--cover-accent); font-weight: 700; }
h1 { margin: 0; font-size: 28pt; font-weight: 800; font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif; }
h2 { margin: 0; font-size: 19pt; font-weight: 700; font-family: "Pretendard Variable", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif; }
.sub { margin: 4px 0 8px; font-size: 13pt; color: var(--cover-muted); opacity: 0.92; }
.sub2 { margin: 4px 0 6px; font-size: 11pt; color: var(--slide-muted); }
.tags { display: flex; gap: 5px; flex-wrap: wrap; }
.tag { font-size: 8.5pt; padding: 2px 7px; border: 1px solid currentColor; opacity: 0.82; }
.body { flex: 1; display: grid; grid-template-columns: 1fr; gap: 14px; margin: 12px 0; align-items: start; }
.body.has-img { grid-template-columns: 1.1fr 0.9fr; }
.metric { background: var(--slide-accent-soft); border-left: 3px solid var(--slide-accent); padding: 7px 10px; font-size: 10.5pt; margin-bottom: 8px; }
.dec { background: var(--slide-surface); border: 1px solid var(--slide-border); padding: 7px 10px; font-size: 10pt; margin-bottom: 8px; }
ul { margin: 6px 0 0; padding-left: 18px; }
li { font-size: 10.5pt; line-height: 1.55; margin-bottom: 5px; }
.img-col img { width: 100%%; max-height: 92mm; object-fit: contain; border: 1px solid var(--slide-border); background: var(--slide-surface); }
.cap { font-size: 8.5pt; color: var(--slide-muted); margin-top: 4px; text-align: center; }
.foot { display: flex; justify-content: space-between; font-size: 8.5pt; opacity: 0.7; border-top: 1px solid currentColor; padding-top: 6px; }
</style></head><body data-theme='%s'>%s</body></html>""" % (
        _esc(target["company"]),
        font_face,
        theme["bg"], theme["text"], theme["muted"],
        theme["surface"], theme["border"],
        theme["accent"], theme["accent_soft"],
        theme["cover_bg"], theme["cover_text"], theme["cover_muted"], theme["cover_accent"],
        _esc(theme_id),
        "".join(slide_blocks),
    )
