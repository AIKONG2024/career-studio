#!/usr/bin/env python3
"""Aside 수집 실행기.

Aside(aside repl)로 새 탭을 열어 검색 결과, 페이지 원문, 파일, 유튜브 자막을 받아 파일로 저장한다.
조사와 수집은 이 실행기로 하고, 인용은 저장된 파일에서만 한다.

사용법:
  python3 tools/aside/run.py search   --q "검색어" [--engine google|naver] [--start 0] --out <경로(확장자 없이)>
  python3 tools/aside/run.py fetch    --url "주소" [--wait 밀리초] [--links] [--selector "CSS"] --out <경로(확장자 없이)>
  python3 tools/aside/run.py download --url "파일 주소" --out <경로(확장자 포함)>
  python3 tools/aside/run.py youtube  (--q "검색어" | --video "주소 또는 ID") [--lang ko] --out <경로(확장자 없이)>

저장되는 것:
  search   -> <out>.json  검색어, 결과 목록(제목, 주소, 요약), 결과 화면 글자
  fetch    -> <out>.txt   머리(URL, TITLE, FETCHED_AT) + 본문 글자. --links면 <out>.links.json도
  download -> <out>       받은 파일 그대로
  youtube  -> <out>.json  검색 결과 / <out>.txt 영상 정보 + 자막
"""
import argparse
import base64
import datetime
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
_TOOLS_DIR = HERE.parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
import osutil  # noqa: E402

ASIDE_ENV_VAR = "JASO_ASIDE"
ASIDE_COMMAND_NAMES = ("aside",)   # 윈도우 등 다른 실행 파일 이름이 생기면 이 한 곳에만 더한다
WINDOWS_DEFAULT_PATHEXT = (".EXE", ".CMD", ".BAT", ".COM")
NO_ASIDE_MESSAGE = "Aside가 없어서 자동으로 받지 못했어요. 공고 글을 직접 붙여 넣어 주세요."
BEGIN = "<<<ASIDE_JSON_BEGIN>>>"
END = "<<<ASIDE_JSON_END>>>"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# 여러 실행이 겹치면 탭이 서로 닫혀 빈 화면이 저장된다(2026-11-23 조사에서 확인).
# 그래서 잠금 파일로 한 번에 한 건씩만 Aside를 쓴다. 나란히 실행해도 차례로 처리된다.
LOCK_PATH = os.path.join(tempfile.gettempdir(), "aside_run.lock")


def aside_candidates(env=None, platform=None) -> list:
    """Aside 실행 파일을 찾을 후보 경로 목록을 순서대로 만든다(환경 변수 → OS별 흔한 자리)."""
    env_map = env if env is not None else os.environ
    plat = platform or sys.platform
    cands = []
    override = (env_map.get("JASO_ASIDE") or "").strip()
    if override:
        cands.append(os.path.expanduser(override))
    if plat == "darwin":
        home = env_map.get("HOME") or str(pathlib.Path.home())
        cands.extend([
            os.path.join(home, ".local", "bin", "aside"),
            "/opt/homebrew/bin/aside",
            "/usr/local/bin/aside",
            "/Applications/Aside.app/Contents/MacOS/aside",
        ])
    elif plat.startswith("win"):
        local_app = (env_map.get("LOCALAPPDATA") or "").strip()
        roam_app = (env_map.get("APPDATA") or "").strip()
        user_prof = (env_map.get("USERPROFILE") or "").strip() or str(pathlib.Path.home())
        prog_files = (env_map.get("ProgramFiles") or "").strip()
        if local_app:
            cands.extend([
                os.path.join(local_app, "Programs", "Aside", "aside.exe"),
                os.path.join(local_app, "Aside", "aside.exe"),
            ])
        if user_prof:
            cands.extend([
                os.path.join(user_prof, ".local", "bin", "aside.exe"),
                os.path.join(user_prof, ".local", "bin", "aside.cmd"),
            ])
        if roam_app:
            cands.append(os.path.join(roam_app, "npm", "aside.cmd"))
        if prog_files:
            cands.append(os.path.join(prog_files, "Aside", "aside.exe"))
    else:
        home = env_map.get("HOME") or str(pathlib.Path.home())
        cands.extend([
            os.path.join(home, ".local", "bin", "aside"),
            "/usr/local/bin/aside",
        ])
    return cands


def _windows_pathext(env_map) -> list:
    raw = (env_map.get("PATHEXT") or "").strip()
    if not raw:
        return list(WINDOWS_DEFAULT_PATHEXT)
    exts = [e.strip() for e in raw.split(";") if e.strip()]
    return [e if e.startswith(".") else "." + e for e in exts] or list(WINDOWS_DEFAULT_PATHEXT)


def _which_windows(name: str, path_str: str, env_map):
    """윈도우 PATH + PATHEXT 규칙으로 실행 파일을 찾는다(Mac/Linux에서 platform='win32' 시험 때도 동작)."""
    if not path_str:
        return None
    exts = _windows_pathext(env_map)
    has_ext = bool(pathlib.PureWindowsPath(name).suffix)
    candidates = [name] if has_ext else [name] + [name + e for e in exts] + [name + e.lower() for e in exts]
    seen = set()
    uniq_cands = []
    for c in candidates:
        k = c.lower()
        if k not in seen:
            seen.add(k)
            uniq_cands.append(c)
    sep = ";" if ";" in path_str else os.pathsep
    for folder in path_str.split(sep):
        folder = folder.strip().strip('"')
        if not folder:
            continue
        pdir = pathlib.Path(folder)
        if not pdir.is_dir():
            continue
        for cand in uniq_cands:
            fp = pdir / cand
            if fp.is_file():
                return str(fp)
    return None


def find_aside(env=None, platform=None):
    """환경 변수(JASO_ASIDE) → PATH(윈도우는 PATHEXT 포함) → OS별 후보 경로 순서로 Aside를 찾는다."""
    env_map = env if env is not None else os.environ
    plat = platform or sys.platform
    is_win = plat.startswith("win")
    path_str = env_map.get("PATH") or ""

    override = (env_map.get(ASIDE_ENV_VAR) or "").strip()
    if override:
        ov_path = os.path.expanduser(override)
        if os.path.isfile(ov_path):
            return ov_path
        if is_win:
            hit = _which_windows(override, path_str, env_map)
            if hit:
                return hit
        else:
            hit = shutil.which(override, path=path_str)
            if hit and os.path.isfile(hit):
                return hit

    if is_win:
        for base_name in ASIDE_COMMAND_NAMES:
            hit = _which_windows(base_name, path_str, env_map)
            if hit:
                return hit
    else:
        for base_name in ASIDE_COMMAND_NAMES:
            hit = shutil.which(base_name, path=path_str)
            if hit and os.path.isfile(hit):
                return hit

    for c in aside_candidates(env=env_map, platform=plat):
        if c and os.path.isfile(c):
            return c
    return None


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def run_js(script: str, args: dict, timeout: int = 170):
    """JS 파일 앞에 ARGS를 붙여 aside repl로 한 번 실행하고 결과 JSON을 돌려준다.
    script는 이 폴더의 파일 이름이거나 다른 폴더의 전체 경로다."""
    js_path = pathlib.Path(script)
    if not js_path.is_absolute():
        js_path = HERE / script
    js = js_path.read_text(encoding="utf-8")
    begin_mark, end_mark = BEGIN, END
    if BEGIN in js and END in js:
        nonce = secrets.token_hex(12)
        begin_mark = "<<<ASIDE_JSON_BEGIN_%s>>>" % nonce
        end_mark = "<<<ASIDE_JSON_END_%s>>>" % nonce
        js = js.replace(BEGIN, begin_mark).replace(END, end_mark)
    code = "const ARGS = " + json.dumps(args, ensure_ascii=True) + ";\n" + js
    exe = find_aside()
    if not exe:
        raise RuntimeError(NO_ASIDE_MESSAGE)
    with osutil.file_lock(LOCK_PATH):
        proc = subprocess.run(
            [exe, "repl", "--file", "-"] if len(code.encode("utf-8")) > 24000 else [exe, "repl", code],
            **({"input": code} if len(code.encode("utf-8")) > 24000 else {"stdin": subprocess.DEVNULL}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **osutil.no_window_kwargs(),
        )
    out = ANSI.sub("", proc.stdout or "")
    matches = list(re.finditer(re.escape(begin_mark) + r"(.*?)" + re.escape(end_mark), out, re.S))
    if not matches:
        tail = (out + "\n" + ANSI.sub("", proc.stderr or "")).strip()[-1200:]
        raise RuntimeError("Aside가 결과를 내지 않음: " + tail)
    return json.loads(matches[-1].group(1))


def normalize_url(url: str) -> str:
    """네이버 블로그는 본문이 안쪽 틀(iframe)에 있어 모바일 주소로 바꿔 읽는다."""
    m = re.match(r"https?://blog\.naver\.com/([^/?#]+)/(\d+)", url)
    if m:
        return "https://m.blog.naver.com/%s/%s" % (m.group(1), m.group(2))
    m = re.match(r"https?://blog\.naver\.com/PostView\.(?:naver|nhn)\?(.*)", url)
    if m:
        q = dict(p.split("=", 1) for p in m.group(1).split("&") if "=" in p)
        if q.get("blogId") and q.get("logNo"):
            return "https://m.blog.naver.com/%s/%s" % (q["blogId"], q["logNo"])
    return url


def write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def cmd_search(a) -> int:
    res = run_js("search.js", {"q": a.q, "engine": a.engine, "start": a.start})
    rec = {"fetched_at": now(), "via": "aside repl", "engine": a.engine, "q": a.q, **res}
    out = pathlib.Path(a.out + ".json")
    write(out, json.dumps(rec, ensure_ascii=False, indent=1))
    print("SAVED %s | 결과 %d건 | %s" % (out, len(res.get("results", [])), res.get("title", "")))
    if res.get("truncated"):
        print("WARN 검색 결과 화면 글자가 길어 잘렸습니다(%d자 가운데 %d자 저장)." % (
            int(res.get("text_length") or len(res.get("text", ""))), len(res.get("text", ""))))
    for i, r in enumerate(res.get("results", [])[: a.show], 1):
        print("%2d. %s\n    %s\n    %s" % (i, r["title"][:100], r["url"], r["snippet"][:200]))
    return 0


def cmd_fetch(a) -> int:
    url = normalize_url(a.url)
    js_args = {"url": url, "waitMs": a.wait, "links": a.links, "selector": a.selector}
    res = run_js("fetch.js", js_args)
    if res.get("url", "").startswith("about:") or not res.get("text", "").strip():
        # 빈 화면이면 조금 쉬고 한 번만 다시 받는다.
        time.sleep(3)
        js_args["waitMs"] = max(a.wait, 4000)
        res = run_js("fetch.js", js_args)
    fetched = now()
    head = ["URL: " + res.get("url", url), "TITLE: " + res.get("title", ""), "FETCHED_AT: " + fetched]
    if url != a.url:
        head.append("REQUESTED_URL: " + a.url)
    if res.get("note"):
        head.append("NOTE: " + res["note"])
    if isinstance(res.get("meta"), dict):
        meta_clean = {k: v for k, v in res["meta"].items() if v}
        if meta_clean:
            head.append("META_JSON: " + json.dumps(meta_clean, ensure_ascii=False, separators=(",", ":")))
    out = pathlib.Path(a.out + ".txt")
    text = res.get("text", "")
    write(out, "\n".join(head) + "\n\n" + text)
    if a.links:
        write(pathlib.Path(a.out + ".links.json"), json.dumps(res.get("links", []), ensure_ascii=False, indent=1))
    print("SAVED %s | %d자 | 링크 %d개 | %s %s" % (out, len(text), len(res.get("links", [])), res.get("title", ""), res.get("note", "")))
    if len(text) < 400:
        print("WARN 본문이 짧다(막힘, 로그인 필요, 늦게 뜨는 화면일 수 있다). --wait 6000 으로 다시 해 본다.")
        print(text[:400])
    return 0


def cmd_download(a) -> int:
    res = run_js("download.js", {"url": a.url})
    if not res.get("b64"):
        print("DOWNLOAD_FAILED status=%s type=%s size=%s %s" % (res.get("status"), res.get("contentType"), res.get("size"), res.get("note", "")))
        return 1
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(res["b64"]))
    meta = {"url": a.url, "final_url": res.get("finalUrl"), "status": res.get("status"), "content_type": res.get("contentType"), "size": res.get("size"), "fetched_at": now(), "via": "aside repl fetch"}
    write(pathlib.Path(a.out + ".meta.json"), json.dumps(meta, ensure_ascii=False, indent=1))
    print("SAVED %s | %s바이트 | %s" % (out, res.get("size"), res.get("contentType")))
    return 0


def cmd_youtube(a) -> int:
    if a.video:
        res = run_js("youtube.js", {"video": a.video, "lang": a.lang})
        meta = res.get("meta", {})
        head = [
            "URL: " + str(meta.get("url", a.video)),
            "TITLE: " + str(meta.get("title", "")),
            "CHANNEL: " + str(meta.get("channelName", "")),
            "PUBLISHED: " + str(meta.get("publishDate", "")),
            "FETCHED_AT: " + now(),
            "",
            "[설명]",
            str(meta.get("description", "")),
            "",
            "[자막]",
        ]
        out = pathlib.Path(a.out + ".txt")
        write(out, "\n".join(head) + "\n" + str(res.get("text", "")))
        print("SAVED %s | 자막 %d자 | %s" % (out, len(str(res.get("text", ""))), meta.get("title", "")))
        return 0
    res = run_js("youtube.js", {"q": a.q, "limit": a.limit})
    out = pathlib.Path(a.out + ".json")
    write(out, json.dumps({"fetched_at": now(), "via": "aside repl youtube", "q": a.q, **res}, ensure_ascii=False, indent=1))
    print("SAVED %s | 결과 %d건" % (out, len(res.get("results", []))))
    for i, r in enumerate(res.get("results", []), 1):
        print("%2d. %s | %s | %s" % (i, r.get("title", "")[:90], r.get("channelName", ""), r.get("url", "")))
    return 0


def main() -> int:
    osutil.configure_utf8_stdio()
    p = argparse.ArgumentParser(description="Aside 수집 실행기")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("--q", required=True)
    s.add_argument("--engine", default="google", choices=["google", "naver"])
    s.add_argument("--start", type=int, default=0)
    s.add_argument("--show", type=int, default=12)
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_search)
    f = sub.add_parser("fetch")
    f.add_argument("--url", required=True)
    f.add_argument("--wait", type=int, default=0)
    f.add_argument("--links", action="store_true")
    f.add_argument("--selector", default="")
    f.add_argument("--out", required=True)
    f.set_defaults(fn=cmd_fetch)
    d = sub.add_parser("download")
    d.add_argument("--url", required=True)
    d.add_argument("--out", required=True)
    d.set_defaults(fn=cmd_download)
    y = sub.add_parser("youtube")
    y.add_argument("--q")
    y.add_argument("--video")
    y.add_argument("--lang", default="")
    y.add_argument("--limit", type=int, default=10)
    y.add_argument("--out", required=True)
    y.set_defaults(fn=cmd_youtube)
    a = p.parse_args()
    if a.cmd == "youtube" and not (a.q or a.video):
        p.error("youtube는 --q 나 --video 가 필요하다")
    try:
        return a.fn(a)
    except subprocess.TimeoutExpired:
        print("RUN_TIMEOUT (Aside가 170초 안에 끝나지 않음)")
        return 1
    except RuntimeError as e:
        print("RUN_FAILED", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
