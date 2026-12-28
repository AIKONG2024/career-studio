#!/usr/bin/env python3
"""16:9 슬라이드 포트폴리오 PDF & A4 이력서/경력기술서 PDF 생성기.

로컬에 번들된 프리텐다드 폰트(PretendardVariable.woff2)와 증빙 이미지를 포함한
완전 자급자족 HTML을 만들고, 이 Mac의 Google Chrome Headless(--print-to-pdf)로
픽셀 퍼펙트 벡터 PDF를 생성한다.
"""
import base64
import html
import mimetypes
import ntpath
import os
import posixpath
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import osutil  # noqa: E402

FONT_PATH = ROOT / "tools" / "writer" / "web" / "fonts" / "PretendardVariable.woff2"
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]
_USER_MAC_APP_SUBPATHS = [
    "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "Applications/Chromium.app/Contents/MacOS/Chromium",
    "Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]
_WIN_BROWSER_REL = [
    ("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
    ("LOCALAPPDATA", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
    ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
    ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"),
    ("ProgramFiles", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
    ("LOCALAPPDATA", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
]
_WHICH_BROWSERS_WIN = ("msedge", "chrome", "brave", "chromium")
_WHICH_BROWSERS_POSIX = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge", "brave-browser", "brave")
PDF_FALLBACK_HINT = "PDF를 만들 브라우저를 찾지 못했어요. 대신 미리 보기에서 브라우저의 인쇄(Mac은 ⌘P, 윈도우는 Ctrl+P)로 PDF로 저장할 수 있어요."

THEMES = {
    "editorial-paper": {
        "bg": "#FFFFFF", "surface": "#F6F6F6", "card": "#FFFFFF", "border": "#111111",
        "text": "#111111", "muted": "#5A5A5A", "accent": "#5E1F4F", "accent_soft": "#F5ECF2",
        "cover_bg": "#FFFFFF", "cover_text": "#111111", "cover_muted": "#5A5A5A", "cover_accent": "#5E1F4F",
    },
    "clean-light": {
        "bg": "#FFFFFF", "surface": "#F7F7F5", "card": "#FFFFFF", "border": "#E4E4E0",
        "text": "#18181B", "muted": "#52525B", "accent": "#1D4ED8", "accent_soft": "#EFF6FF",
        "cover_bg": "#111827", "cover_text": "#F9FAFB", "cover_muted": "#9CA3AF", "cover_accent": "#60A5FA",
    },
    "slate-dark": {
        "bg": "#0F172A", "surface": "#1E293B", "card": "#1E293B", "border": "#334155",
        "text": "#F8FAFC", "muted": "#94A3B8", "accent": "#38BDF8", "accent_soft": "#0C4A6E",
        "cover_bg": "#020617", "cover_text": "#F8FAFC", "cover_muted": "#94A3B8", "cover_accent": "#38BDF8",
    },
    "accent-navy": {
        "bg": "#FAF9F6", "surface": "#F2F0EB", "card": "#FFFFFF", "border": "#DDD9CE",
        "text": "#1A1F36", "muted": "#4F566B", "accent": "#1E3A8A", "accent_soft": "#E0E7FF",
        "cover_bg": "#1E3A8A", "cover_text": "#FFFFFF", "cover_muted": "#BFDBFE", "cover_accent": "#93C5FD",
    },
}


def _browser_candidates(env=None, platform=None) -> list:
    env_map = env if env is not None else os.environ
    plat = platform or sys.platform
    cands = []
    for k in ("JASO_CHROME", "CHROME_BIN"):
        v = (env_map.get(k) or "").strip()
        if v:
            cands.append(v)
    if plat.startswith("win"):
        for env_key, rel in _WIN_BROWSER_REL:
            base = (env_map.get(env_key) or "").strip()
            if base:
                cands.append(ntpath.join(base, rel))
        # 환경 변수가 비어 있을 때의 흔한 기본 위치
        cands.extend([
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ])
    elif plat == "darwin":
        cands.extend(CHROME_CANDIDATES)
        home = env_map.get("HOME") or str(pathlib.Path.home())
        for sub in _USER_MAC_APP_SUBPATHS:
            cands.append(posixpath.join(home, sub))
    return cands


def find_chrome(env=None, platform=None):
    env_map = env if env is not None else os.environ
    plat = platform or sys.platform
    for c in _browser_candidates(env=env_map, platform=plat):
        if c and os.path.isfile(c):
            return c
    names = _WHICH_BROWSERS_WIN if plat.startswith("win") else _WHICH_BROWSERS_POSIX
    path_str = env_map.get("PATH")
    for name in names:
        hit = shutil.which(name, path=path_str)
        if hit and os.path.isfile(hit):
            return hit
    return None


def _esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def _font_css() -> str:
    if FONT_PATH.is_file():
        return """@font-face {
  font-family: "Pretendard Variable";
  font-weight: 45 920;
  src: url("%s") format("woff2");
}""" % FONT_PATH.resolve().as_uri()
    return ""


def _embed_image_src(vault_root: pathlib.Path, rel_path: str) -> str:
    if not rel_path:
        return ""
    if rel_path.startswith(("data:", "http://", "https://")):
        return rel_path
    p = (vault_root / rel_path).resolve()
    try:
        p.relative_to(vault_root.resolve())
    except ValueError:
        return ""
    if not p.is_file():
        return ""
    mime = mimetypes.guess_type(str(p))[0] or "image/png"
    if not mime.startswith("image/"):
        return ""
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return "data:%s;base64,%s" % (mime, b64)


def render_portfolio_html(portfolio: dict, profile: dict, vault_root: pathlib.Path) -> str:
    theme_id = portfolio.get("theme") or "editorial-paper"
    t = THEMES.get(theme_id, THEMES["editorial-paper"])
    is_editorial = theme_id == "editorial-paper"
    slides = portfolio.get("slides") or []
    author = portfolio.get("author_line") or (" · ".join(x for x in [profile.get("name"), profile.get("role")] if x))
    contact = " · ".join(x for x in [profile.get("contact"), profile.get("github"), profile.get("blog")] if x)

    blocks = []
    total = len(slides)
    for idx, sl in enumerate(slides, 1):
        kind = sl.get("kind") or "project_overview"
        title = _esc(sl.get("title") or "")
        subtitle = _esc(sl.get("subtitle") or "")
        tags = "".join('<span class="tag">%s</span>' % _esc(x) for x in (sl.get("tags") or [])[:8])
        bullets = "".join("<li>%s</li>" % _esc(b) for b in (sl.get("bullets") or []) if str(b).strip())
        metrics = sl.get("metrics") or []
        arch_text = _esc(sl.get("architecture_text") or "")
        tradeoff = sl.get("tradeoff") if isinstance(sl.get("tradeoff"), dict) else None
        img_src = _embed_image_src(vault_root, sl.get("image") or "")
        img_cap = _esc(sl.get("image_caption") or "")

        if kind == "cover":
            cover_badge = "※ PORTFOLIO" if is_editorial else "PORTFOLIO"
            blocks.append(f"""
<section class="slide slide-cover">
  <div class="cover-inner">
    <div class="cover-badge">{cover_badge}</div>
    <h1>{title or _esc(portfolio.get("title") or "기술 포트폴리오")}</h1>
    <p class="cover-sub">{subtitle or _esc(portfolio.get("subtitle") or "")}</p>
    <div class="cover-tags">{tags}</div>
    <div class="cover-foot">
      <div class="cover-author">{_esc(author)}</div>
      <div class="cover-contact">{_esc(contact)}</div>
    </div>
  </div>
</section>""")
            continue

        if kind == "closing":
            blocks.append(f"""
<section class="slide slide-cover">
  <div class="cover-inner">
    <div class="cover-badge">THANK YOU</div>
    <h1>{title or "감사합니다"}</h1>
    <p class="cover-sub">{subtitle}</p>
    {f'<ul class="closing-bullets">{bullets}</ul>' if bullets else ''}
    <div class="cover-foot">
      <div class="cover-author">{_esc(author)}</div>
      <div class="cover-contact">{_esc(contact)}</div>
    </div>
  </div>
</section>""")
            continue

        # 일반 / 프로젝트 슬라이드
        metric_html = ""
        if metrics:
            cards = []
            for m in metrics[:4]:
                lbl = _esc(m.get("label") or m.get("name") or "")
                bef = _esc(m.get("before") or "")
                aft = _esc(m.get("after") or "")
                dlt = _esc(m.get("delta") or "")
                cond = _esc(m.get("condition") or m.get("note") or "")
                val_line = f"{bef} → {aft}" if (bef and aft) else (aft or bef or _esc(m.get("value") or ""))
                cards.append(
                    f'<div class="kpi"><div class="kpi-lbl">{lbl}</div>'
                    f'<div class="kpi-val">{val_line}</div>'
                    f'{f"<div class=kpi-delta>{dlt}</div>" if dlt else ""}'
                    f'{f"<div class=kpi-cond>{cond}</div>" if cond else ""}</div>'
                )
            metric_html = '<div class="kpi-row">%s</div>' % "".join(cards)

        tradeoff_html = ""
        if tradeoff and (tradeoff.get("decision") or tradeoff.get("why")):
            tradeoff_html = f"""
<div class="box tradeoff-box">
  <div class="box-title">기술적 선택과 트레이드오프</div>
  <div class="to-grid">
    <div><span class="to-k">선택</span><p>{_esc(tradeoff.get("decision"))}</p></div>
    <div><span class="to-k">비교 대안</span><p>{_esc(tradeoff.get("alternatives"))}</p></div>
    <div><span class="to-k">선택 이유</span><p>{_esc(tradeoff.get("why"))}</p></div>
  </div>
</div>"""

        arch_html = f'<div class="box"><div class="box-title">아키텍처 · 파이프라인</div><p class="pre-text">{arch_text}</p></div>' if arch_text else ""
        img_html = (
            f'<div class="media-box"><img src="{img_src}" alt="{img_cap}"/>'
            f'{f"<div class=media-cap>{img_cap}</div>" if img_cap else ""}</div>'
        ) if img_src else ""

        right_parts = [x for x in (img_html, arch_html, tradeoff_html) if x]
        has_two_col = bool(bullets and right_parts)

        body_html = ""
        if has_two_col:
            body_html = f"""
<div class="two-col">
  <div class="col-left">
    <ul class="bullets">{bullets}</ul>
  </div>
  <div class="col-right">
    {"".join(right_parts)}
  </div>
</div>"""
        else:
            body_html = f"""
<div class="one-col">
  {f'<ul class="bullets">{bullets}</ul>' if bullets else ''}
  {"".join(right_parts)}
</div>"""

        kind_label = {
            "profile": "PROFILE",
            "project_overview": "PROJECT · PROBLEM & ROLE",
            "project_arch": "PROJECT · ARCHITECTURE & TRADEOFF",
            "project_results": "PROJECT · RESULTS & EVIDENCE",
        }.get(kind, "PROJECT")

        blocks.append(f"""
<section class="slide">
  <header class="sl-head">
    <div>
      <div class="sl-kicker">{kind_label}</div>
      <h2>{title}</h2>
      {f'<p class="sl-sub">{subtitle}</p>' if subtitle else ''}
    </div>
    <div class="sl-tags">{tags}</div>
  </header>
  <div class="sl-body">
    {metric_html}
    {body_html}
  </div>
  <footer class="sl-foot">
    <span>{_esc(author)}</span>
    <span>{idx} / {total}</span>
  </footer>
</section>""")

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>{_esc(portfolio.get("title") or "포트폴리오")}</title>
<style>
{_font_css()}
@page {{ size: 1280px 720px; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{
  font-family: "Pretendard Variable", -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", sans-serif;
  background: {t["bg"]};
  color: {t["text"]};
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
  word-break: keep-all;
}}
.slide {{
  width: 1280px;
  height: 720px;
  padding: 44px 56px 32px;
  background: {t["bg"]};
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  page-break-after: always;
  break-after: page;
  overflow: hidden;
}}
.slide:last-child {{ page-break-after: auto; break-after: auto; }}
.slide-cover {{
  background: {t["cover_bg"]};
  color: {t["cover_text"]};
  justify-content: center;
  {"border: 2px solid #111111;" if theme_id == "editorial-paper" else ""}
}}
.cover-inner {{ display: flex; flex-direction: column; gap: 20px; max-width: 980px; }}
.cover-badge {{ font-size: 13px; font-weight: 700; letter-spacing: 0.16em; color: {t["cover_accent"]}; }}
.slide-cover h1 {{ font-size: 48px; font-weight: 800; line-height: 1.22; letter-spacing: -0.02em; }}
.cover-sub {{ font-size: 22px; color: {t["cover_muted"]}; line-height: 1.5; }}
.cover-tags {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }}
.slide-cover .tag {{ background: {"#F5ECF2" if theme_id == "editorial-paper" else "rgba(255,255,255,0.12)"}; color: {t["cover_accent"] if theme_id == "editorial-paper" else t["cover_text"]}; border: 1px solid {t["border"] if theme_id == "editorial-paper" else "rgba(255,255,255,0.18)"}; }}
.cover-foot {{ margin-top: 44px; padding-top: 20px; border-top: 1px solid {"#111111" if theme_id == "editorial-paper" else "rgba(255,255,255,0.16)"}; display: flex; justify-content: space-between; font-size: 16px; color: {t["cover_muted"]}; }}
.cover-author {{ font-weight: 600; color: {t["cover_text"]}; }}
.closing-bullets {{ list-style: none; display: flex; flex-direction: column; gap: 10px; margin-top: 8px; }}
.closing-bullets li {{ font-size: 19px; line-height: 1.5; padding-left: 20px; position: relative; }}
.closing-bullets li::before {{ content: "—"; position: absolute; left: 0; color: {t["cover_accent"]}; }}

.sl-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; padding-bottom: 16px; border-bottom: 1.5px solid {t["border"]}; }}
.sl-kicker {{ font-size: 12px; font-weight: 700; letter-spacing: 0.12em; color: {t["accent"]}; margin-bottom: 6px; }}
.sl-head h2 {{ font-size: 30px; font-weight: 700; line-height: 1.25; letter-spacing: -0.015em; }}
.sl-sub {{ margin-top: 4px; font-size: 16px; color: {t["muted"]}; }}
.sl-tags {{ display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; max-width: 340px; }}
.tag {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: {t["accent_soft"]}; color: {t["accent"]}; border: 1px solid {t["border"]}; }}

.sl-body {{ flex: 1; display: flex; flex-direction: column; gap: 18px; padding: 20px 0 12px; min-height: 0; }}
.kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; }}
.kpi {{ padding: 14px 18px; background: {t["surface"]}; border: 1px solid {t["border"]}; border-radius: 10px; }}
.kpi-lbl {{ font-size: 13px; color: {t["muted"]}; font-weight: 600; }}
.kpi-val {{ font-size: 24px; font-weight: 800; margin-top: 4px; color: {t["text"]}; }}
.kpi-delta {{ display: inline-block; margin-top: 4px; padding: 2px 8px; border-radius: 6px; font-size: 13px; font-weight: 700; background: {t["accent_soft"]}; color: {t["accent"]}; }}
.kpi-cond {{ margin-top: 5px; font-size: 11px; line-height: 1.35; color: {t["muted"]}; }}

.two-col {{ flex: 1; display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 28px; min-height: 0; align-items: start; }}
.one-col {{ flex: 1; display: flex; flex-direction: column; gap: 16px; min-height: 0; }}
.bullets {{ list-style: none; display: flex; flex-direction: column; gap: 12px; }}
.bullets li {{ font-size: 18px; line-height: 1.55; padding-left: 18px; position: relative; }}
.bullets li::before {{ content: ""; position: absolute; left: 0; top: 10px; width: 7px; height: 7px; border-radius: 50%; background: {t["accent"]}; }}

.box {{ padding: 16px 20px; background: {t["surface"]}; border: 1px solid {t["border"]}; border-radius: 10px; }}
.box-title {{ font-size: 13px; font-weight: 700; color: {t["accent"]}; margin-bottom: 8px; letter-spacing: 0.04em; }}
.pre-text {{ font-size: 15px; line-height: 1.6; white-space: pre-wrap; color: {t["text"]}; }}
.to-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }}
.to-k {{ display: block; font-size: 12px; font-weight: 700; color: {t["muted"]}; margin-bottom: 4px; }}
.to-grid p {{ font-size: 14px; line-height: 1.5; }}

.media-box {{ background: {t["card"]}; border: 1px solid {t["border"]}; border-radius: 10px; padding: 10px; text-align: center; }}
.media-box img {{ max-width: 100%; max-height: 310px; object-fit: contain; border-radius: 6px; }}
.media-cap {{ margin-top: 6px; font-size: 12px; color: {t["muted"]}; }}

.sl-foot {{ display: flex; justify-content: space-between; font-size: 12px; color: {t["muted"]}; padding-top: 10px; border-top: 1px solid {t["border"]}; }}
</style>
</head>
<body>
{"".join(blocks)}
</body>
</html>"""


def render_resume_html(resume: dict, profile: dict, me_doc: dict, selected_projects: list) -> str:
    name = _esc(profile.get("name") or "이름")
    role = _esc(resume.get("headline") or profile.get("role") or "")
    contact = " · ".join(_esc(x) for x in [profile.get("contact"), profile.get("github"), profile.get("blog")] if x)
    summary = _esc(resume.get("summary") or "")

    skills_html = ""
    if resume.get("skills_grouped"):
        rows = []
        for g in resume["skills_grouped"]:
            rows.append(f'<div class="sk-row"><span class="sk-g">{_esc(g.get("group"))}</span><span>{_esc(", ".join(g.get("items") or []))}</span></div>')
        skills_html = f'<section class="sec"><h2>핵심 기술</h2><div class="sk-list">{"".join(rows)}</div></section>'

    proj_bullets = resume.get("project_bullets") or {}
    proj_blocks = []
    for item in selected_projects:
        pdoc = item["project"]
        ext = item["portfolio_ext"]
        pid = pdoc["id"]
        period = " ~ ".join(x for x in [pdoc.get("period_from"), pdoc.get("period_to")] if x)
        bullets = proj_bullets.get(pid) or ext.get("highlights") or []
        bl_html = "".join(f"<li>{_esc(b)}</li>" for b in bullets if str(b).strip())
        tools = ", ".join(pdoc.get("tools") or [])
        proj_blocks.append(f"""
<div class="item">
  <div class="item-head">
    <strong>{_esc(pdoc.get("title"))}</strong>
    <span class="meta">{_esc(pdoc.get("org"))} {f"· {_esc(pdoc.get('role'))}" if pdoc.get("role") else ""} {f"· {_esc(period)}" if period else ""}</span>
  </div>
  {f'<p class="item-sub">{_esc(ext.get("tagline"))}</p>' if ext.get("tagline") else ''}
  {f'<p class="item-tools">내 담당 범위: {_esc(ext.get("my_share"))}</p>' if ext.get("my_share") else ''}
  {f'<p class="item-tools">기술: {_esc(tools)}</p>' if tools else ''}
  {f'<ul>{bl_html}</ul>' if bl_html else ''}
</div>""")

    def _me_sec(title_label, key):
        rows = me_doc.get(key) or []
        if not rows:
            return ""
        trs = []
        for r in rows:
            per = " ~ ".join(x for x in [r.get("period_from"), r.get("period_to")] if x)
            trs.append(f'<div class="me-row"><span class="me-per">{_esc(per)}</span><strong>{_esc(r.get("org"))}</strong><span>{_esc(r.get("role"))}</span><span class="meta">{_esc(r.get("note"))}</span></div>')
        return f'<section class="sec"><h2>{title_label}</h2>{"".join(trs)}</section>'

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>{name} 이력서·경력기술서</title>
<style>
{_font_css()}
@page {{ size: A4 portrait; margin: 14mm 16mm; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  font-family: "Pretendard Variable", -apple-system, BlinkMacSystemFont, sans-serif;
  color: #18181B;
  font-size: 10.5pt;
  line-height: 1.55;
  word-break: keep-all;
}}
header {{ padding-bottom: 12px; border-bottom: 2px solid #18181B; margin-bottom: 16px; }}
header h1 {{ font-size: 22pt; font-weight: 800; }}
.headline {{ margin-top: 4px; font-size: 11.5pt; font-weight: 600; color: #1D4ED8; }}
.contact {{ margin-top: 4px; font-size: 9.5pt; color: #52525B; }}
.sec {{ margin-bottom: 16px; }}
.sec h2 {{ font-size: 12pt; font-weight: 700; padding-bottom: 4px; border-bottom: 1px solid #D4D4D8; margin-bottom: 8px; color: #18181B; }}
.summary {{ white-space: pre-wrap; color: #27272A; }}
.sk-list {{ display: flex; flex-direction: column; gap: 4px; }}
.sk-row {{ display: grid; grid-template-columns: 120px 1fr; gap: 10px; }}
.sk-g {{ font-weight: 700; color: #3F3F46; }}
.item {{ margin-bottom: 12px; page-break-inside: avoid; }}
.item-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }}
.item-head strong {{ font-size: 11pt; }}
.meta {{ font-size: 9.5pt; color: #52525B; }}
.item-sub {{ margin-top: 2px; color: #3F3F46; font-weight: 500; }}
.item-tools {{ font-size: 9.2pt; color: #52525B; margin-top: 2px; }}
ul {{ margin-top: 5px; padding-left: 16px; }}
li {{ margin-bottom: 3px; }}
.me-row {{ display: grid; grid-template-columns: 118px 150px 1fr auto; gap: 8px; padding: 3px 0; font-size: 9.8pt; }}
.me-per {{ color: #52525B; font-variant-numeric: tabular-nums; }}
</style>
</head>
<body>
<header>
  <h1>{name}</h1>
  {f'<div class="headline">{role}</div>' if role else ''}
  {f'<div class="contact">{contact}</div>' if contact else ''}
</header>
{f'<section class="sec"><h2>요약</h2><p class="summary">{summary}</p></section>' if summary else ''}
{skills_html}
{f'<section class="sec"><h2>주요 프로젝트 · 경력기술</h2>{"".join(proj_blocks)}</section>' if proj_blocks else ''}
{_me_sec("경력", "career")}
{_me_sec("학력", "education")}
{_me_sec("교육 · 훈련", "training")}
{_me_sec("수상 · 자격", "awards")}
{_me_sec("자격증", "certs")}
</body>
</html>"""


def _complete_pdf(path: pathlib.Path) -> bytes:
    """끝까지 쓴 PDF 면 그 내용, 아니면 빈 값."""
    try:
        data = path.read_bytes()
    except OSError:
        return b""
    return data if data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:] else b""


def html_to_pdf_bytes(html_content: str) -> bytes:
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError(PDF_FALLBACK_HINT)
    td = tempfile.mkdtemp(prefix="jaso-pdf-")
    try:
        in_html = pathlib.Path(td) / "doc.html"
        in_html.write_text(html_content, encoding="utf-8")
        # 브라우저는 PDF 를 다 쓰고도 뒷정리에서 오류 코드로 끝나거나 끝나지 않는 일이 있다(부하가 높을 때).
        # 그래서 종료 코드가 아니라 결과 파일을 보고, 온전하지 않으면 새 프로필로 한 번만 더 만든다
        why = ""
        for attempt in (1, 2):
            out_pdf = pathlib.Path(td) / ("out%d.pdf" % attempt)
            prof = pathlib.Path(td) / ("profile%d" % attempt)
            prof.mkdir(parents=True, exist_ok=True)
            cmd = [
                chrome,
                "--headless=new",
                "--user-data-dir=%s" % prof,
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--disable-gpu",
                # 쓰고 버리는 프로필이라 암호 저장소가 필요 없다. 빠지면 Mac 이 '키체인을 찾을 수 없습니다' 창을 띄우기도 한다
                "--use-mock-keychain",
                "--password-store=basic",
                "--disable-crash-reporter",
                "--disable-breakpad",
                "--no-pdf-header-footer",
                "--allow-file-access-from-files",
                "--print-to-pdf=%s" % out_pdf,
                in_html.resolve().as_uri(),
            ]
            try:
                # stdout/stderr 파이프를 자식 프로세스(crashpad 등)가 물고 있어 EOF를 못 받는 멈춤을 막기 위해 버린다
                subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                    **osutil.no_window_kwargs(),
                )
            except (OSError, subprocess.TimeoutExpired) as e:
                why = "(%s)" % type(e).__name__
            data = _complete_pdf(out_pdf)
            if data:
                return data
        raise RuntimeError(
            "PDF를 만들지 못했어요%s. 대신 미리 보기에서 브라우저의 인쇄(Mac은 ⌘P, 윈도우는 Ctrl+P)로 PDF로 저장할 수 있어요."
            % why
        )
    finally:
        # 윈도우 Edge/Chrome은 종료 직후 Crashpad가 profile 폴더를 잠깐 잡을 수 있어 정리 오류를 무시한다
        shutil.rmtree(td, ignore_errors=True)
