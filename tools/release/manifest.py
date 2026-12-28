#!/usr/bin/env python3
"""커리어 스튜디오 배포 묶음에 넣는 목록 · 빼는 목록 · 열기 파일 · 시작 안내의 하나뿐인 자리."""
import html
import pathlib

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
    "tools/release/ed25519.py",
    "tools/release/signing.py",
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
    "tools/release/sign.py",
    "tools/release/notes.py",
    "tools/release/licenses.py",
    "tools/release/licenses",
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


def skipped(relative) -> bool:
    """넣는 폴더 안에서 빼는 이름인가. relative 는 그 폴더 기준의 경로다."""
    relative = pathlib.PurePath(relative)
    return any(part in SKIP_NAMES for part in relative.parts) or relative.name.endswith(SKIP_SUFFIXES)


def dir_files(folder, exts=None) -> list:
    """넣는 폴더의 파일(하위 폴더 포함). 설치 · 업데이트 묶음(build.py)과 공개 목록(publish.py)이 함께 쓴다.

    한쪽만 따로 훑으면 새 하위 폴더가 한쪽에서 빠진다.
    """
    folder = pathlib.Path(folder)
    return sorted(fp for fp in folder.rglob("*")
                  if fp.is_file() and not skipped(fp.relative_to(folder))
                  and (exts is None or fp.suffix.lower() in exts))

BUNDLE_NAMES = {
    "mac": "커리어 스튜디오 (Mac)",
    "windows": "커리어 스튜디오 (Windows)",
}

MAC_OPEN_FILENAME = "커리어 스튜디오 열기.command"
MAC_STOP_FILENAME = "커리어 스튜디오 끄기.command"
WIN_OPEN_FILENAME = "커리어 스튜디오 열기.bat"
WIN_STOP_FILENAME = "커리어 스튜디오 끄기.bat"
# 앞의 숫자는 푼 폴더에서 '열기'보다 위에 보이게 하려는 것이다
GUIDE_FILENAME = "1. 처음 읽어 주세요.html"
MANIFEST_FILENAME = "묶음 정보.json"
CORPUS_NOTICE_FILENAME = "개인 학습용 안내.txt"

CORPUS_NOTICE_TEXT = (
    "개인 학습용 안내\n"
    "========================================\n\n"
    "이 묶음에는 개인 학습을 돕기 위한 합격 자소서 정리 자료와 분석 결과, 참고서, 안내 문서가 함께 들어 있어요.\n\n"
    "- 이 자료는 받으신 분의 개인 학습과 자소서 작성 참고에만 사용해 주세요.\n"
    "- 다른 사람에게 다시 나누거나, 온라인(GitHub, 블로그, 커뮤니티, 클라우드 공개 링크 등)에 올리지 말아 주세요.\n"
    "- 겹침 검사는 이 컴퓨터에서 해요. AI로 글을 쓸 때는 직접 고른 한 편의 개인정보를 가린 뒤 승인한 범위에서만 전달해요.\n"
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
    # Windows 는 사용자 폴더의 Documents 로 정해져 있다(tools/vault.py default_place). OneDrive 로 '문서'를 옮긴 PC 와 다르다
    if is_mac:
        vault_path = "문서(Documents) &rsaquo; 자소서 금고"
        vault_note = "정확한 자리는 화면의 설정 &rsaquo; ‘내 자료 폴더’에서 보고 ‘폴더 열기’로 열 수 있어요."
    else:
        vault_path = "사용자 폴더(C:&#92;Users&#92;내 이름) &rsaquo; Documents &rsaquo; 자소서 금고"
        vault_note = ("OneDrive 로 ‘문서’를 옮긴 PC 에서는 탐색기의 ‘문서’와 다른 곳이에요. "
                      "화면의 설정 &rsaquo; ‘내 자료 폴더’에서 ‘폴더 열기’를 누르면 바로 열려요.")
    log_path = "~/.config/jaso/studio_launcher.log" if is_mac else "%APPDATA%\\jaso\\studio_launcher.log"

    if is_mac:
        open_steps = (
            "<li>내려받은 <code>zip</code> 파일의 압축을 풀어요.</li>"
            "<li>폴더 안의 <strong><code>%s</code></strong> 파일을 두 번 눌러요.</li>"
            "<li>잠시 뒤 브라우저에 커리어 스튜디오 화면이 자동으로 열려요. 이미 켜져 있으면 새 서버를 띄우지 않고 열려 있는 화면으로 바로 이동해요.</li>"
        ) % html.escape(open_file)
        # 창의 글은 macOS 26.7.3 에서 공개 0.2.5 를 눌러 읽은 그대로다(.github/workflows/mac-first-open.yml).
        # 그때 '열기' 파일 하나만 허락하면 안의 파이썬과 라이브러리는 다시 묻지 않았다.
        # 시스템 설정의 말은 Apple 안내 support.apple.com/ko-kr/guide/mac-help/mh40616/mac,
        # support.apple.com/ko-kr/102445 에서 가져왔다. 14 이하는 같은 안내의 14.0 판이다.
        security_title = "처음 한 번은 Mac이 막아요"
        security_steps = (
            "<p>이 프로그램은 Apple에 등록(공증)하지 않아서, 처음 두 번 누르면 Mac이 막아요. 아래처럼 <strong>한 번만</strong> 허락하면 "
            "다음부터는 두 번 눌러 바로 열려요. <strong>보낸 사람과 내려받은 출처가 믿을 만할 때만</strong> 허락해 주세요. "
            "공식 배포 페이지는 <a href=\"https://github.com/AIKONG2024/career-studio/releases\">github.com/AIKONG2024/career-studio/releases</a> 예요.</p>"
            "<figure class=\"dialog\" aria-label=\"Mac의 경고 창. 완료를 누르고, 휴지통으로 이동은 누르지 않아요\">"
            "<p><strong>'%(name)s'을(를) 열지 않음</strong></p>"
            "<p>Apple은 '%(name)s'에 사용자의 Mac에 손상을 입히거나 사용자의 개인정보에 침입할 수 있는 악성 코드가 없음을 확인할 수 없습니다.</p>"
            "<div class=\"buttons\"><span class=\"trash\">휴지통으로 이동<small>누르지 마세요</small></span>"
            "<span class=\"done\">완료<small>이것을 눌러요</small></span></div>"
            "</figure>"
            "<ol>"
            "<li>경고 창에서 <strong>‘완료’</strong>를 눌러요. 파란 <strong>‘휴지통으로 이동’</strong>을 누르면 파일이 지워져요. "
            "이미 눌렀다면 <code>zip</code> 압축을 다시 풀어요.</li>"
            "<li>왼쪽 위 Apple 메뉴 &rsaquo; <strong>시스템 설정 &rsaquo; 개인정보 보호 및 보안</strong>에서 아래 ‘보안’까지 내려가 "
            "<strong>‘그래도 열기’</strong>를 눌러요. 이 단추는 열려고 한 때부터 약 1시간 동안만 보여요.</li>"
            "<li>Mac 로그인 암호를 넣거나 Touch ID를 대요. 경고 창이 한 번 더 나오면 ‘열기’(또는 ‘그래도 열기’)를 눌러요.</li>"
            "</ol>"
            "<p>macOS 14와 그 이전이라면 <code>%(name)s</code> 파일을 Control 키를 누른 채 누르거나 오른쪽 단추로 눌러 "
            "‘열기’를 고르고, 다시 ‘열기’를 눌러요.</p>"
            "<p>‘끄기’ 파일도 처음 한 번은 똑같이 막혀요. 터미널 창을 닫아도 꺼지니 그렇게 하셔도 돼요. "
            "이렇게 해도 열리지 않으면 보낸 사람에게 문의해 주세요.</p>"
        ).replace("%(name)s", html.escape(open_file))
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
        # Windows Server 2025 와 Windows 11(26200)에서 잰 것(.github/workflows/win-first-open.yml):
        # ZIP 을 먼저 차단 해제하고 풀면 창 없이 열리고, 아니면 'Open File - Security Warning'(기본 단추 Cancel)이 뜬다.
        # 한국어 Windows 의 창은 직접 보지 못해 '비슷한 글'이라고 적는다. 표시를 지우는 것은 사용자가 고른다.
        security_title = "압축을 풀기 전에 한 번만"
        security_steps = (
            "<p>인터넷에서 받은 파일이라 그냥 풀면 ‘열기’를 누를 때 Windows가 경고해요. "
            "<strong>보낸 사람과 내려받은 출처가 믿을 만할 때만</strong> 아래처럼 허락해 주세요. 공식 배포 페이지는 "
            "<a href=\"https://github.com/AIKONG2024/career-studio/releases\">github.com/AIKONG2024/career-studio/releases</a> 예요.</p>"
            "<ol>"
            "<li>내려받은 <code>zip</code> 파일을 <strong>오른쪽 단추</strong>로 눌러 <strong>‘속성’</strong>을 골라요.</li>"
            "<li>맨 아래 <strong>‘차단 해제’</strong>에 체크하고 <strong>‘확인’</strong>을 눌러요. 그다음 압축을 풀면 경고 없이 열려요. 벌써 풀었다면 이렇게 한 뒤 새 폴더에 다시 풀어요.</li>"
            "</ol>"
            "<p>‘차단 해제’를 하지 않았거나 그 칸이 없으면 ‘열기’를 눌렀을 때 아래와 비슷한 글의 창이 떠요. <strong>‘실행’</strong>을 눌러요. "
            "처음 골라져 있는 단추가 ‘취소’라서 Enter 키만 누르면 열리지 않아요. "
            "창 아래의 체크(‘이 파일을 열기 전에 항상 확인’과 비슷한 글)를 풀고 ‘실행’을 누르면 다음부터 묻지 않아요. "
            "‘끄기’ 파일도 처음 한 번은 물어요.</p>"
            "<figure class=\"dialog\" aria-label=\"Windows의 경고 창. 실행을 누르고, 취소는 누르지 않아요\">"
            "<p><strong>파일 열기 - 보안 경고</strong></p>"
            "<p>게시자를 확인할 수 없습니다. 이 소프트웨어를 실행하시겠습니까?</p>"
            "<div class=\"buttons\"><span class=\"done\">실행<small>이것을 눌러요</small></span>"
            "<span class=\"other\">취소<small>처음 골라져 있어요</small></span></div>"
            "</figure>"
            "<p>파란 ‘Windows의 PC 보호’ 창이 뜨는 PC라면 ‘추가 정보’를 누른 뒤 ‘실행’을 눌러요. "
            "이렇게 해도 열리지 않으면 보낸 사람에게 문의해 주세요.</p>"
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
            "<h2>합격 자소서 받기 (선택)</h2>"
            "<p>설치 파일에는 합격 글과 분석 자료가 없어요. 비밀번호가 없어도 내 경험과 서류를 작성할 수 있어요.</p>"
            "<ol><li>스튜디오에서 <strong>참고 서재 → 비밀번호로 참고 글 받기</strong>를 누르세요.</li>"
            "<li>자료를 공유한 분에게 따로 받은 <strong>자료실 비밀번호</strong>를 입력하고 <strong>다운로드</strong>를 누르세요. "
            "Google이나 GitHub 계정 비밀번호를 입력하지 마세요.</li>"
            "<li>자동 설치가 끝나면 참고 서재에서 바로 읽을 수 있어요. 파일을 옮기거나 다시 실행할 필요가 없어요.</li></ol>"
            "<p>개인 학습용 자료예요. 자료와 비밀번호를 다른 사람에게 전달하지 마세요.</p>"
            "</section>"
        )

    open_card = ("여는 법", "<ol>\n      %s\n    </ol>" % open_steps)
    security_card = (security_title, security_steps)
    # 둘 다 허락하는 일이 먼저다. Windows 의 '차단 해제'는 압축을 풀고 나면 늦다
    first_cards = "\n\n  ".join(
        '<section class="card">\n    <h2>%d. %s</h2>\n    %s\n  </section>' % (number, title, body)
        for number, (title, body) in enumerate(
            (security_card, open_card), 1))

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
  a { color: var(--accent); text-decoration: none; display: inline-block; max-width: 100%%; overflow-wrap: anywhere; }
  a:hover { text-decoration: underline; }
  figure.dialog { max-width: 340px; margin: 12px 0; padding: 14px 18px; background: #f4f4f5; border: 1px solid #a1a1aa; border-radius: 14px; font-size: 14px; }
  .buttons { display: flex; gap: 10px; }
  .buttons span { flex: 1; text-align: center; border-radius: 8px; padding: 6px; font-weight: 700; }
  .buttons small { display: block; font-size: 12px; font-weight: 400; }
  .trash { background: #0a58ca; color: #fff; }
  .done { background: #fff; border: 3px solid #b45309; }
  .other { background: #fff; border: 1px solid #a1a1aa; }
</style>
</head>
<body>
<main>
  <header>
    <h1>커리어 스튜디오 처음 읽어 주세요</h1>
    <p class="meta">%(os)s 용 묶음 · 판 %(ver)s · 파이썬이 함께 들어 있어 따로 깔지 않아도 돼요</p>
  </header>

  %(corpus_banner)s

  %(first_cards)s

  <section class="card">
    <h2>홈에서 지원 서류 만들기</h2>
    <ol>
      <li><strong>경험 기록</strong>에 기억나는 장면을 적어 보세요. 예를 들어 ‘고객에게 조금 더 기다려 달라고 답했는데, 확인해 보니 물건은 아직 창고에 있었다’처럼 짧아도 돼요.</li>
      <li><strong>AI와 정리하기</strong>를 누르면 이어서 질문받을 수 있어요. 내가 쓴 메모는 그대로 남고 AI가 제안한 글은 검토하고 받은 뒤 저장돼요.</li>
      <li><strong>공고 분석</strong>에서 주소나 공고 내용을 넣고 기업 분석을 시작하세요. 공고의 요건과 경험을 대조하고, 궁금한 점은 기업 분석 화면에서 물어보세요.</li>
      <li><strong>서류 작성</strong>에서 필요한 서류와 경험을 고르세요. 자소서는 문항을 먼저 읽고 ‘먼저 짜기’로 쓸 방향을 정할 수 있어요.</li>
      <li><strong>제출 준비</strong>에서 글자 수와 숫자를 살피고 파일을 받으세요. 이름을 빼는 경우에는 직접 쓴 문장과 이미지도 확인한 뒤 채용 사이트에서 직접 제출하세요.</li>
    </ol>
  </section>

  <section class="card">
    <h2>3. AI 를 함께 쓰려면</h2>
    <p>AI 대화와 기업 분석, 서류 초안 기능을 쓰려면 <strong>Claude Code</strong>, <strong>Codex</strong>, <strong>Antigravity</strong> 가운데 하나를 설치하고 로그인해 두어야 해요. 설치와 로그인 방법은 아래 공식 문서를 참고해 주세요.</p>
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
      <li>경험, 올린 파일, 기업 분석과 지원 서류(이력서, 자기소개서, 경력기술서, 프로젝트 정리, 포트폴리오)는 모두 <strong>%(vault_path)s</strong> 폴더에 저장돼요. %(vault_note)s</li>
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
        "first_cards": first_cards,
        "vault_path": vault_path,
        "vault_note": vault_note,
        "stop_steps": stop_steps,
        "log_path": html.escape(log_path),
    }
