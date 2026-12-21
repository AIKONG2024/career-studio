#!/usr/bin/env python3
"""커리어 스튜디오 배포 묶음에 넣는 목록 · 빼는 목록 · 열기 파일 · 시작 안내의 하나뿐인 자리."""
import html

# ---------------------------------------------------------------- 넣는 파일 목록 (한 곳에만 둔다)

ENGINE_INCLUDE_FILES = (
    # 공통 핵심 모듈
    "tools/vault.py",
    "tools/localweb.py",
    "tools/lexicon.py",
    "tools/backup.py",
    "tools/osutil.py",
    # 묶음 실행기
    "tools/release/__init__.py",
    "tools/release/launch.py",
    "tools/release/upgrade.py",
    "tools/release/channel/version.json",
    # 스튜디오 v3 가 부르는 공통 헬퍼 (v2 서버 · 화면 · Mac 앱 만들기 도구는 제외)
    "tools/studio/__init__.py",
    "tools/studio/ai_engine.py",
    "tools/studio/company_intel.py",
    "tools/studio/pdf_export.py",
    "tools/studio/playbooks.py",
    # 스튜디오 v3 본체 모듈은 아래 ENGINE_INCLUDE_DIRS 에서 폴더째(.py) 넣는다(새 모듈이 생겨도 빠지지 않게. tests 는 SKIP_NAMES 로 빠진다)
    # 경험 · 계측 · 공고/기업 조사 모듈 (v3 가 직접 또는 간접으로 import)
    "tools/exp/exp.py",
    "tools/exp/exp_company.py",
    "tools/exp/exp_fetch.py",
    "tools/exp/exp_gauge.py",
    "tools/exp/exp_mcp.py",
    "tools/exp/exp_now.py",
    "tools/exp/exp_render.py",
    "tools/exp/exp_sample.py",
    "tools/exp/exp_tidy.py",
    # 문장 계측 · 유형 비교 헬퍼 (합격 글 재정규화 도구 normalize.py 는 제외)
    "tools/analyze/cards.py",
    "tools/analyze/compare.py",
    "tools/analyze/measure.py",
    "tools/analyze/setup_words.py",
    "tools/analyze/stamp.py",
    "tools/analyze/words.py",
    # Aside 가 깔린 환경에서 공고/기업 조사를 돕는 스크립트
    "tools/aside/run.py",
    "tools/aside/search.js",
    "tools/aside/fetch.js",
    "tools/aside/download.js",
    # 화면 · PDF 내장 글꼴과 라이선스
    "tools/writer/web/fonts/PretendardVariable.woff2",
    "tools/writer/web/fonts/Pretendard-OFL.txt",
)

# 폴더째 넣는 것: (상대 경로, 허용 확장자 집합 또는 None=모두)
ENGINE_INCLUDE_DIRS = (
    ("tools/studio_v3", {".py"}),
    ("tools/studio_v3/web/dist", None),
    ("방법/사전", {".json"}),
    ("방법/양식", {".json"}),
)

# --with-corpus 일 때만 넣는 자료 폴더(엔진 폴더 아래 같은 자리에 둔다)
CORPUS_INCLUDE_DIRS = (
    ("모범/정리", {".jsonl"}),
    ("분석", {".json", ".jsonl", ".md"}),
    ("참고서", {".md", ".json", ".txt"}),
    ("안내/스튜디오", {".md", ".json", ".txt"}),
)

# 묶음 엔진 안에 절대로 들어가면 안 되는 주인 전용 도구 · 개인 자료 · 빌드 찌꺼기
FORBIDDEN_PREFIXES = (
    "tools/collect",
    "tools/publish",
    "tools/decide",
    "tools/annotate",
    "tools/overview",
    "tools/refbook",
    "tools/skills",
    "tools/check.py",
    "tools/jaso.py",
    "tools/release/build.py",
    "tools/release/pythons.py",
    "tools/release/manifest.py",
    "tools/release/tests",
    "tools/studio/server.py",
    "tools/studio/store.py",
    "tools/studio/preflight.py",
    "tools/studio/web",
    "tools/studio/macos",
    "tools/studio_v3/web/src",
    "tools/studio_v3/web/node_modules",
    "tools/studio_v3/tests",
    "tools/studio_v3/guides",
    "tools/analyze/normalize.py",
    "tools/writer/server.py",
    "tools/writer/web/app.js",
    "tools/writer/web/index.html",
    "tools/tests",
    "방법/기준서",
    "경험",
    "작성",
    "대상",
    "증빙",
    "넣는 곳",
    "휴지통",
    "결정",
    "sources",
    "대시보드",
    "career_db",
    "스튜디오",
    "금고자리.json",
    ".vendor",
    ".release-cache",
    "자소서_약속",
    "참고",
)

SKIP_NAMES = {".DS_Store", "__pycache__", ".git", "node_modules", "tests"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".meta.json")

BUNDLE_NAMES = {
    "mac": "커리어 스튜디오 (Mac)",
    "windows": "커리어 스튜디오 (Windows)",
}

MAC_OPEN_FILENAME = "커리어 스튜디오 열기.command"
MAC_STOP_FILENAME = "커리어 스튜디오 끄기.command"
WIN_OPEN_FILENAME = "커리어 스튜디오 열기.bat"
WIN_STOP_FILENAME = "커리어 스튜디오 끄기.bat"
GUIDE_FILENAME = "처음 읽어 주세요.html"
MANIFEST_FILENAME = "묶음 정보.json"
CORPUS_NOTICE_FILENAME = "개인 학습용 안내.txt"

CORPUS_NOTICE_TEXT = (
    "개인 학습용 안내\n"
    "========================================\n\n"
    "이 묶음에는 개인 학습을 돕기 위한 합격 자소서 정리 자료와 분석 결과, 참고서, 안내 문서가 함께 들어 있어요.\n\n"
    "- 이 자료는 받으신 분의 개인 학습과 자소서 작성 참고에만 사용해 주세요.\n"
    "- 다른 사람에게 다시 나누거나, 온라인(GitHub, 블로그, 커뮤니티, 클라우드 공개 링크 등)에 올리지 말아 주세요.\n"
    "- 스튜디오 안의 문체 선별과 겹침 검사는 이 컴퓨터 안에서만 돌아가며, 합격 글 원문 문장을 외부 AI 로 보내지 않아요.\n"
)


# ---------------------------------------------------------------- 열기 · 끄기 파일 내용

def mac_open_script() -> str:
    return """#!/bin/bash
set -u

BUNDLE_DIR="$(cd "$(dirname "$0")" && pwd)"

ARCH="$(uname -m)"
if [ "$ARCH" = "arm64" ] || [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = "1" ]; then
  PY="$BUNDLE_DIR/runtime/python-arm64/bin/python3"
else
  PY="$BUNDLE_DIR/runtime/python-x86_64/bin/python3"
fi

if [ ! -x "$PY" ]; then
  echo "함께 넣은 파이썬을 찾지 못했어요: $PY"
  echo "압축을 끝까지 풀었는지, 폴더 안의 runtime 폴더가 그대로 있는지 확인해 주세요."
  if [ -t 0 ] && [ -t 1 ]; then
    read -r -p "창을 닫으려면 Enter 키를 누르세요..."
  fi
  exit 1
fi

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PYTHONUTF8=1

echo "커리어 스튜디오를 여는 중이에요..."
"$PY" -X utf8 -B -s "$BUNDLE_DIR/engine/tools/release/launch.py" --open "$@"
CODE=$?

if [ "$CODE" -ne 0 ] && [ -t 0 ] && [ -t 1 ]; then
  echo ""
  read -r -p "위 안내를 확인한 뒤 Enter 키를 누르면 창이 닫혀요..."
fi
exit "$CODE"
"""


def mac_stop_script() -> str:
    return """#!/bin/bash
set -u

BUNDLE_DIR="$(cd "$(dirname "$0")" && pwd)"

ARCH="$(uname -m)"
if [ "$ARCH" = "arm64" ] || [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = "1" ]; then
  PY="$BUNDLE_DIR/runtime/python-arm64/bin/python3"
else
  PY="$BUNDLE_DIR/runtime/python-x86_64/bin/python3"
fi

if [ ! -x "$PY" ]; then
  echo "함께 넣은 파이썬을 찾지 못했어요: $PY"
  exit 1
fi

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PYTHONUTF8=1

"$PY" -X utf8 -B -s "$BUNDLE_DIR/engine/tools/release/launch.py" --stop "$@"
CODE=$?

if [ -t 0 ] && [ -t 1 ]; then
  echo ""
  read -r -p "Enter 키를 누르면 창이 닫혀요..."
fi
exit "$CODE"
"""


def win_open_script() -> str:
    lines = [
        "@echo off",
        "setlocal",
        "chcp 65001 >nul",
        'set "BUNDLE_DIR=%~dp0"',
        'if "%BUNDLE_DIR:~-1%"=="\\" set "BUNDLE_DIR=%BUNDLE_DIR:~0,-1%"',
        'set "ARCH=%PROCESSOR_ARCHITECTURE%"',
        'if /I "%PROCESSOR_ARCHITEW6432%"=="ARM64" set "ARCH=ARM64"',
        'if /I "%ARCH%"=="ARM64" (',
        '  set "PYW=%BUNDLE_DIR%\\runtime\\python-arm64\\pythonw.exe"',
        ") else (",
        '  set "PYW=%BUNDLE_DIR%\\runtime\\python-amd64\\pythonw.exe"',
        ")",
        'set "PYTHONDONTWRITEBYTECODE=1"',
        'set "PYTHONNOUSERSITE=1"',
        'set "PYTHONUTF8=1"',
        'if not exist "%PYW%" (',
        '  echo 함께 넣은 파이썬을 찾지 못했어요: "%PYW%"',
        "  echo 압축을 끝까지 풀었는지 확인한 뒤 다시 열어 주세요.",
        "  pause",
        "  exit /b 1",
        ")",
        'start "" "%PYW%" -X utf8 -B -s "%BUNDLE_DIR%\\engine\\tools\\release\\launch.py" --open --gui %*',
        "exit /b 0",
    ]
    return "\r\n".join(lines) + "\r\n"


def win_stop_script() -> str:
    lines = [
        "@echo off",
        "setlocal",
        "chcp 65001 >nul",
        'set "BUNDLE_DIR=%~dp0"',
        'if "%BUNDLE_DIR:~-1%"=="\\" set "BUNDLE_DIR=%BUNDLE_DIR:~0,-1%"',
        'set "ARCH=%PROCESSOR_ARCHITECTURE%"',
        'if /I "%PROCESSOR_ARCHITEW6432%"=="ARM64" set "ARCH=ARM64"',
        'if /I "%ARCH%"=="ARM64" (',
        '  set "PYW=%BUNDLE_DIR%\\runtime\\python-arm64\\pythonw.exe"',
        ") else (",
        '  set "PYW=%BUNDLE_DIR%\\runtime\\python-amd64\\pythonw.exe"',
        ")",
        'set "PYTHONDONTWRITEBYTECODE=1"',
        'set "PYTHONNOUSERSITE=1"',
        'set "PYTHONUTF8=1"',
        'if not exist "%PYW%" (',
        '  echo 함께 넣은 파이썬을 찾지 못했어요: "%PYW%"',
        "  pause",
        "  exit /b 1",
        ")",
        'start "" "%PYW%" -X utf8 -B -s "%BUNDLE_DIR%\\engine\\tools\\release\\launch.py" --stop --gui %*',
        "exit /b 0",
    ]
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- 한 장 시작 안내 (해요체)

def render_getting_started_html(target: str, version: str, with_corpus: bool) -> str:
    is_mac = (target == "mac")
    os_label = "Mac" if is_mac else "Windows"
    open_file = MAC_OPEN_FILENAME if is_mac else WIN_OPEN_FILENAME
    stop_file = MAC_STOP_FILENAME if is_mac else WIN_STOP_FILENAME
    vault_path = "문서(Documents) &rsaquo; 자소서 금고" if is_mac else "문서(Documents) &rsaquo; 자소서 금고"
    log_path = "~/.config/jaso/studio_launcher.log" if is_mac else "%APPDATA%\\jaso\\studio_launcher.log"

    if is_mac:
        open_steps = (
            "<li>내려받은 <code>zip</code> 파일의 압축을 풀어요.</li>"
            "<li>폴더 안의 <strong><code>%s</code></strong> 파일을 두 번 눌러요.</li>"
            "<li>잠시 뒤 브라우저에 커리어 스튜디오 화면이 자동으로 열려요. 이미 켜져 있으면 새 서버를 띄우지 않고 열려 있는 화면으로 바로 이동해요.</li>"
        ) % html.escape(open_file)
        security_steps = (
            "<p>macOS에서 개발자를 확인할 수 없다고 알리면 실행을 멈추고 파일을 보낸 사람과 출처를 먼저 확인해 주세요.</p>"
            "<p><code>%s</code> 파일을 오른쪽 단추로 눌러 ‘정보 가져오기’에서 이름과 내려받은 위치를 확인할 수 있어요. "
            "실행 파일은 다운로드 보안 표시를 지우지 않아요. 계속 차단되면 보낸 사람에게 문의해 주세요.</p>"
        ) % html.escape(open_file)
        stop_steps = (
            "<ul>"
            "<li>스튜디오를 켤 때 열린 터미널 창을 닫거나, 그 창에서 <code>Ctrl + C</code> 를 누르면 깔끔하게 꺼져요.</li>"
            "<li>또는 폴더 안의 <strong><code>%s</code></strong> 파일을 두 번 눌러 끌 수도 있어요.</li>"
            "</ul>"
        ) % html.escape(stop_file)
    else:
        open_steps = (
            "<li>내려받은 <code>zip</code> 파일을 <strong>압축 풀기(모두 추출)</strong>로 먼저 풀어요. 압축 파일 안에서 바로 누르면 열리지 않아요.</li>"
            "<li>풀린 폴더 안의 <strong><code>%s</code></strong> 파일을 두 번 눌러요.</li>"
            "<li>검은 명령 창 없이 조용히 켜지고, 잠시 뒤 브라우저에 커리어 스튜디오 화면이 자동으로 열려요. 이미 켜져 있으면 열려 있는 화면을 바로 띄워요.</li>"
        ) % html.escape(open_file)
        security_steps = (
            "<p>Windows의 PC 보호 경고가 뜨면 ‘추가 정보’에서 프로그램 이름과 게시자를 확인해 주세요. "
            "출처가 불분명하거나 계속 차단되면 실행하지 말고 파일을 보낸 사람에게 문의해 주세요.</p>"
        )
        stop_steps = (
            "<ul>"
            "<li>검은 창 없이 배경에서 돌고 있기 때문에, 브라우저 탭만 닫아도 서버는 켜져 있어요.</li>"
            "<li>완전히 끄려면 폴더 안의 <strong><code>%s</code></strong> 파일을 두 번 눌러 주세요. 꺼졌다는 안내 창이 뜬 뒤 종료돼요.</li>"
            "</ul>"
        ) % html.escape(stop_file)

    corpus_banner = ""
    if with_corpus:
        corpus_banner = (
            '<section class="notice">'
            "<h2>개인 학습용 자료 안내</h2>"
            "<p>이 묶음에는 합격 자소서 정리 자료와 분석 결과, 참고서, AI 안내 문서가 함께 들어 있어요. "
            "<strong>개인 학습에만 쓰고 다른 사람에게 다시 나누거나 온라인에 올리지 말아 주세요.</strong></p>"
            "</section>"
        )
    else:
        corpus_banner = (
            '<section class="card muted-card">'
            "<h2>합격 글 · 분석 자료에 대해</h2>"
            "<p>이 기본 묶음에는 합격 글과 분석 자료가 들어 있지 않아요. "
            "문체 예시를 따로 받으신 분은 도구 → 문체 고르기 → 문체 예시 받기에서 자료 비밀번호를 입력하고 다운로드를 누르세요. 자동으로 설치되어 바로 목록에 나타나요. 비밀번호와 자료는 개인 학습용으로만 사용하고 재배포하지 마세요.</p>"
            "</section>"
        )

    return """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>커리어 스튜디오 처음 읽어 주세요 (%(os)s)</title>
<style>
  :root {
    --bg: #f8f9fb; --card: #ffffff; --ink: #18181b; --muted: #52525b;
    --line: #e4e4e7; --accent: #1d4ed8; --warn-bg: #fffbeb; --warn-line: #f59e0b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 32px 18px 64px; background: var(--bg); color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", "Segoe UI", sans-serif;
    line-height: 1.68;
  }
  main { max-width: 760px; margin: 0 auto; }
  header { margin-bottom: 24px; }
  h1 { font-size: 26px; margin: 0 0 6px; letter-spacing: -0.02em; }
  .meta { color: var(--muted); font-size: 14px; margin: 0; }
  section.card, section.notice {
    background: var(--card); border: 1px solid var(--line); border-radius: 12px;
    padding: 20px 22px; margin-bottom: 16px;
  }
  section.notice { background: var(--warn-bg); border-color: var(--warn-line); }
  section.muted-card { background: #f4f4f5; }
  h2 { font-size: 17px; margin: 0 0 10px; letter-spacing: -0.01em; }
  p { margin: 6px 0 10px; }
  ol, ul { margin: 6px 0 0; padding-left: 20px; }
  li { margin: 5px 0; }
  code {
    background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 5px;
    padding: 1px 6px; font-size: 0.92em;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  a { color: var(--accent); text-decoration: none; word-break: break-all; }
  a:hover { text-decoration: underline; }
</style>
</head>
<body>
<main>
  <header>
    <h1>커리어 스튜디오 처음 읽어 주세요</h1>
    <p class="meta">%(os)s 용 묶음 · 판 %(ver)s · 파이썬이 함께 들어 있어 따로 깔지 않아도 돼요</p>
  </header>

  %(corpus_banner)s

  <section class="card">
    <h2>1. 여는 법</h2>
    <ol>
      %(open_steps)s
    </ol>
  </section>

  <section class="card">
    <h2>2. 보안 경고가 뜰 때</h2>
    %(security_steps)s
  </section>

  <section class="card">
    <h2>3. AI 를 함께 쓰려면</h2>
    <p>AI 대화 · 기업 분석 · 자소서/이력서 초안 기능을 쓰려면 <strong>Claude Code</strong>, <strong>Codex</strong>, <strong>Antigravity</strong> 가운데 하나를 설치하고 로그인해 두어야 해요. 설치와 로그인 방법은 아래 공식 문서를 참고해 주세요.</p>
    <ul>
      <li>Claude Code 공식 문서: <a href="https://code.claude.com" target="_blank" rel="noopener">https://code.claude.com</a></li>
      <li>Codex 공식 문서: <a href="https://developers.openai.com" target="_blank" rel="noopener">https://developers.openai.com</a> · <a href="https://github.com/openai/codex" target="_blank" rel="noopener">https://github.com/openai/codex</a></li>
      <li>Antigravity 공식 문서: <a href="https://antigravity.google" target="_blank" rel="noopener">https://antigravity.google</a></li>
    </ul>
  </section>

  <section class="card">
    <h2>공고와 기업 자료 읽기</h2>
    <p>공고 주소를 붙여 넣고 ‘링크로 기업 분석 시작’을 누르세요. 설치된 브라우저 중 Aside, Chrome, Edge 순으로 선택해요. 승인 전에 사용할 브라우저와 전송 항목을 확인하세요.</p>
    <p>Chrome과 Edge는 임시 창에서 공개 자료를 읽어요. 처음에는 승인 후 PyPI에서 Playwright 도구를 한 번 받아요(약 40~51MB). 로그인이나 보안 확인이 필요하면 주소를 남겨 두고 직접 입력하세요.</p>
    <h2>업데이트하기</h2>
    <p>새 버전이 뜨면 상단의 업데이트 버튼을 누르세요. 설정에서도 업데이트를 확인할 수 있어요. 로그인이나 Aside 설치는 필요 없어요. 작업을 저장하고 화면에 나온 안내를 따라 주세요.</p>
    <p>연결이 잠시 끊기면 한 번 더 시도해요. 계속 실패하면 <a href="https://github.com/AIKONG2024/career-studio/releases/latest">최신 배포 페이지</a>에서 운영체제에 맞는 설치 ZIP을 받으세요.</p>
    <p>앱 안에서 업데이트하면 내 글과 문체 예시가 유지돼요. 새 ZIP으로 교체할 때는 기존 폴더를 보관하고 내 글과 예시가 보이는지 확인해 주세요.</p>
  </section>
  <section class="card">
    <h2>4. 내 자료가 쌓이는 자리</h2>
    <ul>
      <li>경험, 올린 파일, 기업 분석, 자소서 · 이력서 · 포트폴리오는 모두 <strong>%(vault_path)s</strong> 폴더에 저장돼요.</li>
      <li>내려받은 묶음 폴더(이 폴더)에는 아무 자료도 쓰지 않아요. 나중에 새 판을 받아 폴더를 바꿔도 내 자료는 그대로 남아요.</li>
    </ul>
  </section>

  <section class="card">
    <h2>5. 끄는 법</h2>
    %(stop_steps)s
  </section>

  <section class="card">
    <h2>6. 문제가 생겼을 때 보는 곳</h2>
    <ul>
      <li>실행 기록 파일: <code>%(log_path)s</code></li>
      <li><strong>열리지 않거나 파이썬을 못 찾는다고 나올 때</strong>: <code>zip</code> 파일 안에서 바로 누르지 말고 압축을 끝까지 푼 폴더에서 다시 열어 주세요.</li>
      <li><strong>포트가 쓰이고 있다고 나올 때</strong>: 다른 프로그램이 같은 포트를 쓰고 있어요. 잠시 뒤 다시 열거나 안 쓰는 프로그램을 닫아 주세요.</li>
      <li><strong>자료 폴더를 못 만든다고 나올 때</strong>: 문서 폴더의 쓰기 권한과 저장 공간이 충분한지 확인해 주세요.</li>
    </ul>
  </section>
</main>
</body>
</html>
""" % {
        "os": html.escape(os_label),
        "ver": html.escape(str(version)),
        "corpus_banner": corpus_banner,
        "open_steps": open_steps,
        "security_steps": security_steps,
        "vault_path": vault_path,
        "stop_steps": stop_steps,
        "log_path": html.escape(log_path),
    }
