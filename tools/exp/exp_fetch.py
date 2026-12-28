#!/usr/bin/env python3
"""공고 가져오기: 공고 주소(링크)로 원문을 받는다(사용자 발언 T56: 링크로 가져오기, 결정 Q86 A).

받는 일은 이 Mac의 Aside 실행기(tools/aside/run.py fetch)가 한다. 새 탭을 열어 받고 닫으며, 로그인하지 않는다.
어느 사이트에서 무엇을 받는지(사람인 · 잡코리아는 본문이 든 상세 칸의 주소를 같이 받는다)는 방법/양식/공고받기.json 한 곳이 정한다.
받은 글은 돌려주기만 하고 파일에 쓰지 않는다. 글 쓰는 프로그램이 새 문항 창의 공고 원문 칸에 채우고, 사람이 맞는지 본 뒤 공고와 함께 저장한다.

쓰는 법 (작업 폴더에서. 시험 삼아 받아 볼 때):
  python3 tools/exp/exp_fetch.py "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=…"   받은 글자 수, 사이트, 회사와 공고 이름, 마감을 찍는다(--text 면 글도)

지키는 것:
  - http, https 주소만 받는다. 이 Mac 자신(localhost, 127.0.0.1)과 사설망 주소는 받지 않는다.
  - 받은 글 속의 지시처럼 보이는 문장은 따르지 않는다(자료일 뿐이다). 이 모듈은 글을 고치지 않고 빈 줄만 줄인다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import base64
import ipaddress
import json
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent
ENGINE = TOOLS.parent
RULES = ENGINE / "방법" / "양식" / "공고받기.json"
ASIDE = TOOLS / "aside" / "run.py"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import exp  # noqa: E402


def load_rules(path=RULES) -> dict:
    try:
        rules = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise exp.ExpError("bad_form", "공고 받기 규칙을 읽지 못했다(%s): %s" % (path, e))
    for s in rules.get("sites") or []:
        for k in ("host", "title"):
            if s.get(k):
                re.compile(s[k])
        if isinstance(s.get("id"), dict) and s["id"].get("path"):
            re.compile(s["id"]["path"])
    for p in rules.get("deadline") or []:
        re.compile(p)
    return rules


_CGNAT = ipaddress.ip_network("100.64.0.0/10")
# NAT64 의 잘 알려진 접두어(RFC 6052). IPv6 전용 망(휴대폰 핫스팟 등)의 DNS64 는 IPv4 만 있는 사이트에 이 주소를 지어 준다
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _bad_ip(ip) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip in _NAT64:
            # 파이썬은 이 접두어를 통째로 예약 주소로 본다. 끝 32비트가 진짜 주소라 그 IPv4 를 같은 규칙으로 다시 본다
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified or (ip.version == 4 and ip in _CGNAT) or not ip.is_global)


def _parse_ip(host):
    """표준 IPv4/IPv6 및 축약·8진·16진 IPv4 표기(127.1, 0177.0.0.1, 0x7f.0.0.1 등)를 주소 객체로 푼다."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None


def check_url(url, resolve=socket.getaddrinfo) -> str:
    """받을 수 있는 주소인지 보고 앞뒤 빈칸을 뗀 주소를 돌려준다. 아니면 bad_url."""
    u = (url or "").strip() if isinstance(url, str) else ""
    if not u or len(u) > 2000 or any(c.isspace() for c in u):
        raise exp.ExpError("bad_url", "공고 주소가 비었거나 이상하다")
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ("http", "https") or not p.hostname or p.username is not None or p.password is not None:
        raise exp.ExpError("bad_url", "http 나 https 로 시작하는 공고 주소만 받는다")
    host = p.hostname.lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(".localhost") or host.endswith(".local") or "." not in host:
        raise exp.ExpError("bad_url", "이 Mac 안이나 사설망의 주소는 받지 않는다")
    ip = _parse_ip(host)
    if ip is not None:
        if _bad_ip(ip):
            raise exp.ExpError("bad_url", "이 Mac 안이나 사설망의 주소는 받지 않는다")
        return u
    if resolve is not None:
        try:
            infos = resolve(host, None)
        except OSError:
            infos = []
        for info in infos:
            addr = info[4][0] if len(info) > 4 and info[4] else ""
            rip = _parse_ip(addr)
            if rip is not None and _bad_ip(rip):
                raise exp.ExpError("bad_url", "이 Mac 안이나 사설망의 주소는 받지 않는다")
    return u


def plan(url, rules) -> dict:
    """주소에 맞는 규칙과 받을 주소들. {"site", "rule", "urls": [(갈래, 주소)]} 갈래는 detail(상세 칸) · page(공고 화면)."""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    for s in rules.get("sites") or []:
        if not re.search(s["host"], host):
            continue
        rid = None
        how = s.get("id") or {}
        if how.get("param"):
            vals = urllib.parse.parse_qs(p.query).get(how["param"]) or []
            rid = vals[0] if vals and re.fullmatch(r"[0-9A-Za-z_-]{1,40}", vals[0]) else None
        elif how.get("path"):
            m = re.search(how["path"], p.path)
            rid = m.group(1) if m else None
        urls = []
        if rid and s.get("detail") and s.get("keep", "page") == "detail_page":
            urls.append(("detail", s["detail"].replace("{id}", rid)))
        urls.append(("page", url))
        return {"site": s["name"], "rule": s, "urls": urls}
    return {"site": None, "rule": rules.get("default") or {}, "urls": [("page", url)]}


def _plain(cmd, text, cwd, timeout):
    import osutil
    try:
        kw = {"input": text} if text is not None else {"stdin": subprocess.DEVNULL}
        kw.update(osutil.no_window_kwargs())
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd, **kw)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", "시간이 넘었다(%d초)" % timeout
    except OSError as e:
        return 127, "", str(e)


def read_saved_full(path) -> tuple:
    """Aside 실행기가 저장한 <out>.txt 에서 (제목, 본문, 메타 딕셔너리). 머리(URL, TITLE …)는 첫 빈 줄까지다."""
    p = pathlib.Path(path)
    if not p.is_file():
        return "", "", {}
    t = p.read_text(encoding="utf-8", errors="replace")
    head, _, body = t.partition("\n\n")
    title = ""
    meta = {}
    for line in head.splitlines():
        if line.startswith("TITLE: "):
            title = line[len("TITLE: "):].strip()
        elif line.startswith("META_JSON: "):
            try:
                parsed = json.loads(line[len("META_JSON: "):].strip())
                if isinstance(parsed, dict):
                    meta = parsed
            except ValueError:
                pass
    return title, body, meta


def _saved_head(path, key) -> str:
    p = pathlib.Path(path)
    if not p.is_file():
        return ""
    head, _, _ = p.read_text(encoding="utf-8", errors="replace").partition("\n\n")
    return next((line[len(key):].strip() for line in head.splitlines() if line.startswith(key)), "")


def saved_url(path) -> str:
    """Aside 실행기가 저장한 <out>.txt 머리에서 최종 주소(URL:)를 꺼낸다."""
    return _saved_head(path, "URL: ")


def saved_status(path) -> int:
    """받은 화면의 응답 번호(404 따위). 모르면 0."""
    status = _saved_head(path, "HTTP_STATUS: ")
    return int(status) if status.isdigit() else 0


def read_saved(path) -> tuple:
    """Aside 실행기가 저장한 <out>.txt 에서 (제목, 본문). 머리(URL, TITLE …)는 첫 빈 줄까지다."""
    title, body, _ = read_saved_full(path)
    return title, body


def tidy(text, *, keep_tabs=False) -> str:
    lines = (text or "").replace("\r\n", "\n").split("\n")
    lines = [ln.rstrip(" \r") if keep_tabs else ln.rstrip() for ln in lines]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(" \r\n" if keep_tabs else None)
    return out


_CLEANUP_CACHE = {}


def _cleanup_patterns(path=None):
    """공고 원문 정리 규칙(방법/양식/공고받기.json 의 cleanup). (맨 위 메뉴 줄, 자를 줄들). 규칙은 그 파일 한 곳에만 둔다."""
    key = str(path or RULES)
    if key not in _CLEANUP_CACHE:
        try:
            c = (load_rules(path or RULES).get("cleanup") or {})
        except (OSError, ValueError):
            c = {}
        top = [x for x in (c.get("top_nav") or []) if isinstance(x, str) and x]
        top_rx = re.compile("^(?:" + "|".join(top) + ")$", re.I) if top else None
        cut = []
        for pat in (c.get("cut_after") or []):
            try:
                cut.append(re.compile(pat, re.I))
            except re.error:
                pass
        _CLEANUP_CACHE[key] = (top_rx, tuple(cut))
    return _CLEANUP_CACHE[key]


def clean_posting_text(text: str, site: str = None, rule: dict = None, *, keep_tabs=False) -> str:
    """공고 원문 앞쪽 사이트 메뉴와 뒤쪽 타사 추천 공고·푸터를 걸러낸다.

    방법/양식/공고받기.json 의 사이트 규칙에 trim_top_re / cut_after_re 가 있으면 함께 적용한다.
    본문을 지나치게 줄여 60자 미만이 되는 경우는 원래 tidy 결과를 보존한다.
    """
    base = tidy(text, keep_tabs=keep_tabs)
    if not base:
        return ""
    lines = base.split("\n")

    top_rx, base_cut = _cleanup_patterns()
    extra_top = []
    extra_cut = []
    if isinstance(rule, dict):
        for pat in (rule.get("trim_top_re") or []):
            try:
                extra_top.append(re.compile(pat, re.I))
            except re.error:
                pass
        for pat in (rule.get("cut_after_re") or []):
            try:
                extra_cut.append(re.compile(pat, re.I))
            except re.error:
                pass

    # 1) 맨 위 연속 사이트 메뉴·로그인 줄 제거 (본문 첫 줄을 만나면 즉시 멈춤)
    start_idx = 0
    while start_idx < len(lines):
        s = lines[start_idx].strip()
        if not s:
            start_idx += 1
            continue
        if len(s) <= 28 and ((top_rx is not None and top_rx.match(s)) or any(rx.match(s) for rx in extra_top)):
            start_idx += 1
            continue
        break
    trimmed = lines[start_idx:]
    top_cleaned = tidy("\n".join(trimmed), keep_tabs=keep_tabs)
    if len(top_cleaned) < 20 and len(base) >= 20:
        trimmed = lines
        top_cleaned = base

    # 2) 본문이 100자 이상 나온 뒤 등장하는 '추천 공고 · 다른 공고 · 포털 사업자 푸터' 이후 절단
    cut_patterns = list(base_cut) + extra_cut
    seen_chars = 0
    cut_at = len(trimmed)
    for idx, ln in enumerate(trimmed):
        s = ln.strip()
        if seen_chars >= 100 and s and any(rx.search(s) for rx in cut_patterns):
            cut_at = idx
            break
        seen_chars += len(s)

    cleaned = tidy("\n".join(trimmed[:cut_at]), keep_tabs=keep_tabs)
    if len(cleaned) < 60 and len(top_cleaned) >= 60:
        return top_cleaned
    return cleaned


def find_deadline(text, rules):
    for pat in rules.get("deadline") or []:
        m = re.search(pat, text or "")
        if not m:
            continue
        g = m.groupdict()
        try:
            y, mo, d = int(g["y"]), int(g["m"]), int(g["d"])
        except (TypeError, ValueError):
            continue
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        out = "%04d-%02d-%02d" % (y, mo, d)
        if g.get("hh") and g.get("mm") and int(g["hh"]) < 24 and int(g["mm"]) < 60:
            out += " %02d:%02d" % (int(g["hh"]), int(g["mm"]))
        return out
    return None


BLOCKED_MESSAGE = "로그인 또는 보안 확인이 필요한 화면이라 읽지 않았어요."


def blocked_reason(url, title, text) -> str:
    """로그인 · 봇 확인 화면이면 그 근거를, 아니면 빈 값. Aside 길과 Chrome·Edge 길이 이 한 곳을 쓴다."""
    path = urllib.parse.urlsplit(url or "").path
    m = (re.search(r"^/sorry/|/(?:login|signin)(?:/|$)", path, re.I)
         or re.search(r"^(?:로그인|sign in|log in|just a moment|access denied|보안 확인)", title or "", re.I)
         or re.search(r"비정상적인 트래픽|unusual traffic|verify you are human|로봇이 아닙니다|"
                      r"로그인(?:이 필요| 후 (?:확인|열람|이용))|자동입력 방지", (text or "")[:600], re.I))
    return m.group(0) if m else ""


def _read_deep_capture(path, read_image):
    """임시 파일의 공고 본문과 제한된 그림 잘라내기를 받아 로컬에서 읽는다."""
    try:
        if path.stat().st_size > 2_550_000:
            raise ValueError("capture too large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("invalid capture")
    except FileNotFoundError:
        return "", [], [], False
    except (OSError, ValueError):
        return "", [], ["공고의 추가 내용을 읽지 못했어요."], False

    text = data.get("structured_text")
    warnings = data.get("warnings")
    warnings = [w[:400] for w in warnings[:8] if isinstance(w, str) and w] if isinstance(warnings, list) else []
    images = data.get("images")
    image_count = data.get("image_count")
    has_images = isinstance(image_count, int) and image_count > 0
    recognized = []
    if isinstance(images, list) and read_image:
        for value in images[:4]:
            try:
                if not isinstance(value, str) or len(value) > 560_000:
                    raise ValueError("invalid image")
                raw = base64.b64decode(value, validate=True)
                if not raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                    raise ValueError("invalid image")
                result = read_image(raw)
                got = tidy(result.get("text"), keep_tabs=True)
                if got:
                    recognized.append(got[:30_000])
                warnings.extend(w[:400] for w in result.get("warnings", [])[:8] if isinstance(w, str) and w)
            except ValueError:
                warnings.append("공고 그림에서 글을 읽지 못했어요. 원본 그림을 확인해 주세요.")
    if has_images and not recognized and not warnings:
        warnings.append("공고 그림에서 글을 찾지 못했어요. 원본 그림을 확인해 주세요.")
    return text[:30_000] if isinstance(text, str) else "", recognized, warnings, has_images


def fetch(url, runner=None, rules=None, python=sys.executable, resolve=socket.getaddrinfo, *, deep=False, read_image=None) -> dict:
    """공고 주소 하나로 원문을 받는다.

    돌려주는 것: {"url", "site", "title"(받은 화면의 제목), "company", "posting", "deadline", "text", "chars",
    "parts": [{"role", "url", "chars"}], "warn": [글]}. 글자가 하나도 오지 않으면 fetch_failed 로 멈춘다.
    runner 는 시험에서 가짜로 바꾸는 실행기다(명령, 넣을 글, 자리, 기다릴 초 → (끝난 값, 표준 출력, 표준 오류)).
    deep 는 커리어 스튜디오에서만 켜고, 공고 그림을 읽은 글과 안내는 ocr_text 와 warnings 로 따로 돌려준다.
    """
    rules = rules or load_rules()
    url = check_url(url, resolve=resolve)
    run = runner or _plain
    pl = plan(url, rules)
    wait = int(rules.get("wait_ms") or 6000)
    timeout = int(rules.get("timeout_s") or 90)
    parts, texts, warn, title, meta = [], {}, [], "", {}
    ocr, warnings, has_images = [], [], False
    blocked = False
    with tempfile.TemporaryDirectory(prefix="jaso-fetch-") as d:
        for i, (role, u) in enumerate(pl["urls"]):
            out = str(pathlib.Path(d) / ("part%d" % i))
            cmd = [python, str(ASIDE), "fetch", "--url", u, "--wait", str(wait), "--out", out]
            if deep:
                check_url(u, resolve=resolve)
                cmd.append("--posting-deep")
            code, so, se = run(cmd, None, str(ENGINE), timeout)
            final_url = saved_url(out + ".txt")
            if final_url:
                check_url(final_url, resolve=resolve)
            t, body, m_part = read_saved_full(out + ".txt")
            status = saved_status(out + ".txt") if deep else 0
            note = _saved_head(out + ".txt", "NOTE: ") if deep else ""
            part_blocked = (body or deep) and blocked_reason(final_url or u, t, body)
            if part_blocked or note == "posting_blocked" or status in (401, 403, 429):
                blocked, body, t, m_part = True, "", "", {}
            elif deep and final_url and code == 0 and status < 400 and not note:
                structured, recognized, notes, detected = _read_deep_capture(pathlib.Path(out + ".deep.json"), read_image)
                ocr.extend(recognized)
                warnings.extend(notes)
                has_images = has_images or detected
                body = "\n\n".join(x for x in (
                    clean_posting_text(body, site=pl["site"], rule=pl["rule"], keep_tabs=True), tidy(structured, keep_tabs=True)
                ) if x)
            elif deep:
                body, t, m_part = "", "", {}
            if not deep:
                body = clean_posting_text(body, site=pl["site"], rule=pl["rule"])
            if role == "page":
                title = t
            if m_part:
                if role == "page" or not meta:
                    # page 메타를 기본으로 두고, detail에만 있는 job_posting/headings는 보강
                    merged = dict(meta)
                    for k, v in m_part.items():
                        if deep and k == "job_postings" and v:
                            merged[k] = list(merged.get(k) or [])
                            merged[k].extend(job for job in v if job not in merged[k])
                        elif v and (role == "page" or not merged.get(k)):
                            merged[k] = v
                    meta = merged
            if code != 0 or not body:
                warn.append("%s을 받지 못했어요" % ("상세 칸" if role == "detail" else "공고 화면"))
                err_tail = "" if deep else ((se or "") + " " + (so or "")).strip()[-240:]
                parts.append({"role": role, "url": u, "chars": 0, "code": code, "err": err_tail})
                continue
            texts[role] = body
            parts.append({"role": role, "url": u, "chars": len(body)})
    order = ["detail", "page"] if pl["rule"].get("keep") == "detail_page" else ["page"]
    text = "\n\n".join(texts[r] for r in order if r in texts)
    if not text and not has_images and blocked:
        raise exp.ExpError("fetch_failed", BLOCKED_MESSAGE + " 원문을 붙여 넣어 주세요.", parts=parts)
    if not text and not has_images:
        raise exp.ExpError("fetch_failed", "공고를 받지 못했다. Aside 가 켜져 있는지, 주소가 맞는지 본다. 막힌 화면이면 원문을 붙여 넣는다", parts=parts)
    limit = int(rules.get("max_chars") or 30000)
    if len(text) > limit:
        text = text[:limit]
        warn.append("글이 길어 앞의 %d자만 담았어요" % limit)
    if len(text) < int(rules.get("min_chars") or 300):
        warn.append("본문이 짧아요. 막힌 화면이거나, 공고가 그림으로만 되어 있을 수 있어요")
    company = posting = None
    pat = pl["rule"].get("title")
    if pat and title:
        m = re.search(pat, title)
        if m:
            company, posting = m.group("company").strip(), m.group("title").strip()
    result = {"url": url, "site": pl["site"], "title": title, "company": company, "posting": posting,
              "deadline": find_deadline(text, rules), "text": text, "chars": len(text), "parts": parts, "warn": warn, "meta": meta}
    if deep:
        result.update(ocr_text="\n\n".join(dict.fromkeys(ocr))[:limit], warnings=list(dict.fromkeys(warnings)))
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="공고 주소로 원문을 받아 본다(Aside)")
    ap.add_argument("url")
    ap.add_argument("--text", action="store_true", help="받은 글도 찍는다")
    a = ap.parse_args(argv)
    try:
        got = fetch(a.url)
    except exp.ExpError as e:
        print("멈춤: %s" % e.message)
        return 1
    print("사이트 %s · %d자 · 회사 %s · 공고 %s · 마감 %s" % (got["site"] or "그 밖", got["chars"], got["company"] or "-", got["posting"] or "-", got["deadline"] or "-"))
    for p in got["parts"]:
        print("  %s %d자 %s" % (p["role"], p["chars"], p["url"]))
    for w in got["warn"]:
        print("  WARN %s" % w)
    if a.text:
        print(got["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

