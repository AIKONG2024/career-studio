#!/usr/bin/env python3
"""금고: 내 자료를 엔진(도구와 표준) 밖의 폴더 하나에 둔다(약속 1-2, 결정 Q64).

엔진은 누구나 받아 쓰는 도구와 표준(tools/, 방법/)이고, 금고는 사용자마다 따로 두는 내 자료 폴더다.
엔진이 내 자료의 자리를 찾는 곳은 이 파일 한 곳이다. 엔진을 어떻게 받았느냐에 따라 찾는 차례가 다르다.

git 으로 받은 엔진 폴더(python3 tools/jaso.py …):
  1. 환경 변수 JASO_VAULT (시험이나 잠깐 다른 금고를 볼 때)
  2. 엔진 폴더의 금고자리.json  {"path": "<금고 폴더>"}  (이 Mac에만 둔다. git 에 넣지 않는다)
  3. 둘 다 없으면 엔진 폴더 자체(예전처럼 한 폴더에 섞어 둔 때)
설치해서 쓰는 엔진(uvx --from <엔진 폴더나 git 주소> jaso. 꾸러미에만 든 표시 installed.toml 로 안다. 엔진 폴더에는 아무것도 쓰지 않는다):
  1. 환경 변수 JASO_VAULT
  2. 사용자 설정 폴더의 금고자리.json (~/.config/jaso/. XDG_CONFIG_HOME 이 있으면 그 아래, 윈도우는 APPDATA 아래의 jaso/)
  3. 기본 자리: 문서 폴더의 '자소서 금고'. 아직 없으면 글 쓰는 프로그램을 띄울 때 만들고 2의 파일에 적는다(ensure)
금고에는 표시 파일(금고.json)이 있다. 표시가 없는 폴더는 금고로 치지 않는다(연습 폴더와 가르기 위해서다).

쓰는 법:
  python3 tools/jaso.py vault                       지금 내 자료를 어디서 읽는지 본다(설치본은 jaso vault)
  python3 tools/jaso.py init <폴더>                  새 금고를 만들고 엔진이 그 금고를 보게 한다(설치본은 사용자 설정 폴더에 적는다)
  python3 tools/jaso.py vault move <폴더> --dry       엔진 폴더의 내 자료(경험, 작성, 대상, 증빙, 넣는 곳, 휴지통)를 금고로 옮길 때 무엇이 옮겨지는지 본다
  python3 tools/jaso.py vault move <폴더>             복사하고 같은지 확인한 뒤 엔진이 금고를 보게 한다(원래 것은 지우지 않는다)

지키는 것:
  - 엔진 폴더 안에는 금고를 만들지 않는다(엔진을 GitHub에 나눌 때 내 자료가 섞이지 않게).
  - 설치본은 엔진 폴더(uv 의 저장소 안)에 쓰지 않는다. 금고의 자리는 사용자 설정 폴더에 적는다.
  - 옮기기는 복사다. 원래 것은 그대로 두고, 지우는 일은 사용자가 확인한 뒤 따로 한다.
  - 금고 안의 파일 내용은 찍지 않는다. 파일 수와 자리만 찍는다.
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상).
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

ENGINE = pathlib.Path(__file__).resolve().parents[1]
ENV = "JASO_VAULT"
POINTER = "금고자리.json"          # 금고의 자리를 적는 파일. git 으로 받은 엔진은 엔진 폴더에, 설치본은 사용자 설정 폴더에 둔다
MARK = "금고.json"                 # 금고의 표시. 이 파일이 있는 폴더가 금고다
GUIDE = "금고 안내.md"              # 금고를 만들 때 쓰는 읽는 문서
KIND = "jaso-vault"
VERSION = 1
DEFAULT_NAME = "자소서 금고"
DEFAULT_PLACE = pathlib.Path.home() / "Documents" / DEFAULT_NAME
INSTALLED_MARK = "installed.toml"  # 설치본(uvx, pip)에만 있는 표시. pyproject.toml 이 꾸러미를 만들 때 엔진 맨 위에 넣는다
APP = "jaso"                       # 사용자 설정 폴더의 이름
DIST = "jasoseo-system"            # pyproject.toml 의 이름. 설치본을 어디서 받았는지(direct_url.json) 찾을 때 쓴다

# 금고의 짜임. (폴더, 무엇을 두나). 화면과 안내 문서가 이 표를 그대로 쓴다
FOLDERS = [
    ("넣는 곳", "이력서, 포트폴리오, 지난 자소서, 증명서 파일을 그냥 넣는 곳이에요. 대화에서 '넣은 거 분석해 줘'라고 하면 AI가 읽고 경험의 씨앗(확인 필요)을 만들어요."),
    ("경험", "프로젝트와 에피소드예요. 글 쓰는 프로그램이 읽고 써요."),
    ("증빙", "증명서, 사진, 결과물 파일이에요. 넣는 곳에서 복사해 와 경험과 이어요."),
    ("작성", "자소서, 이력서, 포트폴리오예요."),
    ("대상", "지원할 회사와 공고예요."),
]
MOVABLE = ["경험", "작성", "대상", "증빙", "넣는 곳", "휴지통"]     # 이 판에서 엔진 폴더에서 금고로 옮기는 것(있는 것만). 백업 범위(tools/backup.py)도 이 목록을 쓰므로 넓히지 않는다
STUDIO_MOVABLE = ["career_db", "스튜디오"]                          # vault move 때 함께 옮기는 스튜디오 자료 폴더(임시/캐시/로그 제외)
STUDIO_SKIP_DIRS = {"cache", "sessions", "logs"}
STUDIO_SKIP_SUFFIX = ("-wal", "-shm", ".log", ".part")
SKIP_NAMES = {".DS_Store", ".studio.pid", ".studio_v3.pid"}


class VaultError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- 자리 찾기

def _norm(p) -> pathlib.Path:
    return pathlib.Path(os.path.expanduser(str(p))).resolve()


def is_vault(path) -> bool:
    """표시 파일(금고.json)이 있고 그 종류가 금고인 폴더인가."""
    try:
        data = json.loads((pathlib.Path(path) / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("kind") == KIND


def is_installed(engine=ENGINE) -> bool:
    """설치해서 쓰는 엔진인가(uvx --from <엔진> jaso). 꾸러미에만 담기는 표시(installed.toml)로 안다. git 으로 받은 폴더에는 없다."""
    return (pathlib.Path(engine) / INSTALLED_MARK).is_file()


def _home(env) -> pathlib.Path:
    raw = (env.get("USERPROFILE") or env.get("HOME")) if os.name == "nt" else env.get("HOME")
    return pathlib.Path(raw) if raw else pathlib.Path.home()


def config_dir(env=None, windows=None) -> pathlib.Path:
    """사용자 설정 폴더: 윈도우는 APPDATA 아래의 jaso, 그 밖은 XDG_CONFIG_HOME(없거나 절대 경로가 아니면 ~/.config) 아래의 jaso."""
    env = os.environ if env is None else env
    windows = os.name == "nt" if windows is None else windows
    if windows:
        base = env.get("APPDATA")
        return (pathlib.Path(base) if base else _home(env) / "AppData" / "Roaming") / APP
    xdg = env.get("XDG_CONFIG_HOME") or ""
    return (pathlib.Path(xdg) if os.path.isabs(xdg) else _home(env) / ".config") / APP


def user_pointer(env=None) -> pathlib.Path:
    """설치본이 금고의 자리를 적는 파일(사용자 설정 폴더의 금고자리.json)."""
    return config_dir(env) / POINTER


def default_place(env=None) -> pathlib.Path:
    """설치본의 기본 금고 자리: 문서 폴더의 '자소서 금고'."""
    return _home(os.environ if env is None else env) / "Documents" / DEFAULT_NAME


def pointer_file(engine=ENGINE, env=None) -> pathlib.Path:
    """금고의 자리를 적는 파일: git 으로 받은 엔진은 엔진 폴더의 금고자리.json, 설치본은 사용자 설정 폴더의 것."""
    return user_pointer(env) if is_installed(engine) else _norm(engine) / POINTER


def _read_pointer_file(file):
    try:
        data = json.loads(pathlib.Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    path = data.get("path") if isinstance(data, dict) else None
    return _norm(path) if isinstance(path, str) and path.strip() else None


def read_pointer(engine=ENGINE):
    """엔진 폴더의 금고자리.json 이 가리키는 폴더. 없거나 읽히지 않으면 None."""
    return _read_pointer_file(pathlib.Path(engine) / POINTER)


def where(engine=ENGINE, env=None) -> dict:
    """내 자료를 어디서 읽는지와 그 까닭.

    {"path", "from", "vault": 금고 표시가 있나, "problem", "installed": 설치본인가, "pointer": 금고의 자리를 적는 파일}.
    from 은 git 으로 받은 엔진이면 env · pointer · engine, 설치본이면 env · user(사용자 설정의 금고자리) · default(기본 자리)다.
    """
    env = os.environ if env is None else env
    engine = _norm(engine)
    installed = is_installed(engine)
    pointer = pointer_file(engine, env)
    raw = env.get(ENV, "").strip()
    if raw:
        path, src = _norm(raw), "env"
    elif installed:
        path = _read_pointer_file(pointer)
        src = "user" if path else "default"
        path = path or _norm(default_place(env))
    else:
        path = _read_pointer_file(pointer)
        src = "pointer" if path else "engine"
        path = path or engine
    out = {"path": path, "from": src, "vault": is_vault(path), "problem": None, "installed": installed, "pointer": pointer}
    if src != "engine":
        if not path.is_dir():
            out["problem"] = "금고 폴더가 없다: %s" % path
        elif not out["vault"]:
            out["problem"] = "금고 표시(%s)가 없는 폴더다: %s" % (MARK, path)
    return out


def root(engine=ENGINE, env=None) -> pathlib.Path:
    """내 자료의 자리. 금고자리가 틀렸으면 멈춘다(엉뚱한 폴더에 쓰지 않으려고)."""
    w = where(engine, env)
    if w["from"] == "default" and not w["path"].exists():
        cmd = command(engine)
        raise VaultError("no_vault", "내 자료 폴더가 아직 없어요(%s). %s 를 한 번 부르면 만들어요(다른 자리에 두려면 %s init <폴더>)"
                         % (w["path"], cmd, cmd))
    if w["problem"]:
        raise VaultError("bad_vault", w["problem"] + ". 고치려면 %s vault 로 보고, init 으로 다시 만든다" % command(engine))
    return w["path"]


def inside(child, parent) -> bool:
    try:
        _norm(child).relative_to(_norm(parent))
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- 설치본이 어디서 왔나

def source_spec(info):
    """설치할 때 적힌 받은 곳(direct_url.json 의 내용)을 uvx --from 에 다시 줄 말로. 폴더면 그 경로, git 이면 git+주소[@가지]."""
    if not isinstance(info, dict) or not isinstance(info.get("url"), str) or not info["url"]:
        return None
    url, vcs = info["url"], info.get("vcs_info")
    if isinstance(vcs, dict) and vcs.get("vcs") == "git":
        rev = vcs.get("requested_revision")
        return "git+%s%s" % (url, "@" + rev if isinstance(rev, str) and rev else "")
    if url.startswith("file:"):
        return urllib.request.url2pathname(urllib.parse.urlsplit(url).path)
    return url


def install_source(dist=DIST):
    """이 설치본을 어디서 받았나(uvx --from 에 다시 줄 말). 설치 기록이 이 엔진의 것이 아니거나 모르면 None."""
    try:
        from importlib import metadata
        got = metadata.distribution(dist)
        mine = pathlib.Path(str(got.locate_file("%s/tools/vault.py" % ENGINE.name))).resolve()
        if mine != pathlib.Path(__file__).resolve():
            return None
        raw = got.read_text("direct_url.json")
        return source_spec(json.loads(raw)) if raw else None
    except (ImportError, OSError, ValueError):
        return None


def command(engine=ENGINE) -> str:
    """사람에게 보일, 이 엔진을 다시 부르는 명령의 앞부분. git 으로 받은 폴더면 python3 tools/jaso.py, 설치본이면 uvx --from <받은 곳> jaso."""
    if not is_installed(engine):
        return "python3 tools/jaso.py"
    spec = install_source()
    if not spec:
        return "jaso"
    return "uvx --from %s jaso" % ('"%s"' % spec if any(c.isspace() for c in spec) else spec)


# ---------------------------------------------------------------- 만들기

def _git_ok() -> bool:
    """git 을 불러도 되나. 맥에서 개발 도구 없이 /usr/bin/git 을 부르면 설치하라는 창이 뜨므로 그때는 부르지 않는다."""
    exe = shutil.which("git")
    if not exe:
        return False
    if sys.platform == "darwin" and os.path.realpath(exe) == "/usr/bin/git":
        try:
            return subprocess.run(["xcode-select", "-p"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return True


def ensure(engine=ENGINE, env=None, today=None, git=True):
    """설치본에서 글 쓰는 프로그램을 띄우기 전에 부른다. 환경 변수도 사용자 설정의 금고자리도 없고, 기본 자리(문서 폴더의
    '자소서 금고')가 아직 없거나 비어 있으면 거기에 금고를 만들고 사용자 설정의 금고자리.json 에 적는다.
    만들었으면 init 의 결과를, 아니면 None 을 돌려준다. git 으로 받은 엔진에서는 아무것도 하지 않는다."""
    if not is_installed(engine):
        return None
    w = where(engine, env)
    if w["from"] != "default" or w["vault"]:
        return None
    place = w["path"]
    if place.exists() and (not place.is_dir() or any(p.name not in SKIP_NAMES for p in place.iterdir())):
        return None                  # 무엇이 든 폴더는 금고로 바꾸지 않는다(root 가 문제를 알린다)
    return init(place, engine, today, git, env)


def guide_text(today, engine=ENGINE) -> str:
    rows = "\n".join("- %s/: %s" % (name, what) for name, what in FOLDERS)
    run = command(engine) if is_installed(engine) else "python3 tools/jaso.py write"
    return ("# 금고 안내\n\n"
            "이 폴더는 자소서 시스템의 내 자료 금고예요. 엔진(도구와 표준)은 다른 폴더에 있고, 엔진은 이 폴더를 읽고 써요.\n"
            "이 폴더는 이 컴퓨터 밖(GitHub, 클라우드)에 올리지 않아요.\n\n"
            "## 폴더\n\n%s\n\n"
            "## 처음 쓰는 차례\n\n"
            "1. 넣는 곳/ 에 이력서, 포트폴리오, 지난 자소서를 넣어요.\n"
            "2. 대화에서 '넣은 거 분석해 줘'라고 해요. AI가 경험의 씨앗을 만들어요(모두 확인 필요로 들어와요).\n"
            "3. 글 쓰는 프로그램(%s)에서 물음에 답하며 경험을 채워요.\n"
            "4. 자소서 완성에서 문항과 글자 수를 넣고, 써 둔 조각을 끼워 완성해요.\n\n"
            "만든 날: %s\n" % (rows, run, today))


def init(path, engine=ENGINE, today=None, git=True, env=None, write_ptr=True) -> dict:
    """금고를 만들고(이미 금고면 그대로 두고) 엔진이 그 금고를 보게 한다. 돌려주는 것: {"path", "made": [만든 폴더], "fresh", "pointer": 적은 파일}

    금고의 자리는 git 으로 받은 엔진이면 엔진 폴더의 금고자리.json 에, 설치본이면 사용자 설정 폴더의 것에 적는다(pointer_file).
    """
    engine = _norm(engine)
    path = _norm(path)
    today = today or datetime.date.today().isoformat()
    if path == engine or inside(path, engine):
        raise VaultError("inside_engine", "엔진 폴더 안에는 금고를 만들지 않는다: %s" % path)
    if inside(engine, path):
        raise VaultError("around_engine", "엔진 폴더를 품는 폴더는 금고로 쓰지 않는다: %s" % path)
    if path.exists() and not path.is_dir():
        raise VaultError("not_dir", "폴더가 아니다: %s" % path)
    fresh = not is_vault(path)
    if fresh and path.exists() and any(p.name not in SKIP_NAMES for p in path.iterdir()):
        raise VaultError("not_empty", "비어 있지 않은 폴더다. 빈 폴더나 새 이름을 준다: %s" % path)
    made = []
    path.mkdir(parents=True, exist_ok=True)
    for name, _ in FOLDERS:
        d = path / name
        if not d.exists():
            d.mkdir(exist_ok=True)      # 다른 실행이 그 사이에 만들었을 수 있다
            made.append(name)
    if fresh:
        mark = {"kind": KIND, "version": VERSION, "made": today,
                "note": "자소서 시스템의 내 자료 금고. 이 파일이 있는 폴더를 엔진이 금고로 안다"}
        (path / MARK).write_text(json.dumps(mark, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (path / GUIDE).write_text(guide_text(today, engine), encoding="utf-8")
        if git and not (path / ".git").exists() and _git_ok():
            import osutil       # 창 없는 실행기(pythonw)에서 검은 창이 뜨지 않게
            subprocess.run(["git", "init", "-q"], cwd=str(path), check=False, **osutil.no_window_kwargs())
            (path / ".gitignore").write_text(
                ".DS_Store\n.기록/\n.writer.pid\n.studio.pid\n.studio_v3.pid\n"
                "career_db/cache/\ncareer_db/sessions/\ncareer_db/logs/\n",
                encoding="utf-8",
            )
    pointer = write_pointer(path, engine, env) if write_ptr else None
    return {"path": path, "made": made, "fresh": fresh, "pointer": pointer}


def write_pointer(path, engine=ENGINE, env=None) -> pathlib.Path:
    p = pointer_file(engine, env)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"path": str(_norm(path))}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------- 옮기기

def _files(base: pathlib.Path, is_studio: bool = False):
    for p in sorted(base.rglob("*")):
        if not p.is_file() or any(part in SKIP_NAMES for part in p.parts):
            continue
        if is_studio:
            rel_parts = p.relative_to(base).parts
            if any(part in STUDIO_SKIP_DIRS for part in rel_parts):
                continue
            if p.name.endswith(STUDIO_SKIP_SUFFIX):
                continue
        yield p


def _sha(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def move_plan(dest, engine=ENGINE) -> dict:
    """엔진 폴더의 내 자료를 dest 금고로 옮길 때의 계획. 파일 내용은 읽지 않고(같은 이름이 있을 때만 견준다) 수와 자리만 센다."""
    engine = _norm(engine)
    dest = _norm(dest)
    if is_installed(engine):
        raise VaultError("installed", "설치해서 쓰는 엔진에는 옮길 내 자료가 없어요. 새 자리는 %s init <폴더> 로 만들어요" % command(engine))
    if dest == engine or inside(dest, engine):
        raise VaultError("inside_engine", "엔진 폴더 안에는 금고를 만들지 않는다: %s" % dest)
    if inside(engine, dest):
        raise VaultError("around_engine", "엔진 폴더를 품는 폴더는 금고로 쓰지 않는다: %s" % dest)
    if dest.exists() and not is_vault(dest) and any(p.name not in SKIP_NAMES for p in dest.iterdir()):
        raise VaultError("not_empty", "금고가 아니고 비어 있지도 않은 폴더다: %s" % dest)
    folders, copy, same, clash = [], [], [], []
    for name, is_studio in [(n, False) for n in MOVABLE] + [(n, True) for n in STUDIO_MOVABLE]:
        src = engine / name
        if not src.is_dir():
            continue
        n = 0
        for f in _files(src, is_studio=is_studio):
            rel = f.relative_to(engine)
            to = dest / rel
            n += 1
            if to.exists():
                (same if _sha(f) == _sha(to) else clash).append(rel.as_posix())
            else:
                copy.append(rel.as_posix())
        folders.append({"name": name, "files": n})
    return {"from": engine, "to": dest, "folders": folders, "copy": copy, "same": same, "clash": clash,
            "writer_running": (engine / ".writer.pid").exists(),
            "studio_running": (engine / ".studio_v3.pid").exists() or (engine / ".studio.pid").exists()}


def move(dest, engine=ENGINE, today=None, dry=False) -> dict:
    """복사하고 같은지 확인한 뒤 엔진이 금고를 보게 한다. 원래 것은 지우지 않는다. 다른 내용의 같은 이름이 있으면 멈춘다."""
    plan = move_plan(dest, engine)
    if plan["clash"]:
        raise VaultError("clash", "금고에 같은 이름의 다른 파일이 %d개 있다(예: %s). 옮기지 않았다" % (len(plan["clash"]), plan["clash"][0]))
    if dry:
        return plan
    has_studio_copy = any(rel.startswith(("career_db/", "스튜디오/")) for rel in plan["copy"])
    if plan.get("studio_running") and has_studio_copy:
        raise VaultError(
            "studio_running",
            "커리어 스튜디오가 켜져 있어 자료를 옮기지 않았어요. 먼저 끈 뒤 다시 옮겨 주세요(python3 tools/jaso.py studio --stop)",
        )
    init(plan["to"], engine, today, write_ptr=False)
    for rel in plan["copy"]:
        src, to = plan["from"] / rel, plan["to"] / rel
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, to)
        if _sha(src) != _sha(to):
            raise VaultError("copy_differs", "복사한 파일이 원래와 다르다: %s. 엔진은 아직 예전 자리를 본다" % rel)
    write_pointer(plan["to"], engine)
    return plan


# ---------------------------------------------------------------- 명령

def _say_where(w) -> None:
    label = {"env": "환경 변수 %s" % ENV, "pointer": "엔진 폴더의 %s" % POINTER, "engine": "엔진 폴더 자체(금고를 아직 따로 두지 않음)",
             "user": "사용자 설정의 %s(%s)" % (POINTER, w.get("pointer")), "default": "설치해서 쓰는 엔진의 기본 자리"}[w["from"]]
    print("내 자료의 자리: %s" % w["path"])
    print("정한 곳: %s" % label)
    if w["from"] == "default" and not w["path"].exists():
        cmd = command()
        print("아직 없어요. %s 를 부르면 이 자리에 만들어요(다른 자리에 두려면 %s init <폴더>)" % (cmd, cmd))
    elif w["problem"]:
        print("문제: %s" % w["problem"])
    elif w["from"] == "engine":
        print("금고를 따로 두려면: python3 tools/jaso.py init \"%s\"  (지금 자료를 옮기려면 vault move)" % DEFAULT_PLACE)
    else:
        counts = ", ".join("%s %d" % (name, sum(1 for _ in _files(w["path"] / name))) for name, _ in FOLDERS if (w["path"] / name).is_dir())
        print("파일 수: %s" % counts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="금고: 내 자료를 엔진 밖의 폴더 하나에 둔다")
    sub = ap.add_subparsers(dest="cmd", metavar="명령")
    sub.add_parser("where", help="지금 내 자료를 어디서 읽는지 본다")
    ip = sub.add_parser("init", help="새 금고를 만들고 엔진이 그 금고를 보게 한다")
    ip.add_argument("path", nargs="?", default=str(DEFAULT_PLACE), help="금고 폴더(기본: 문서 폴더의 '자소서 금고')")
    mp = sub.add_parser("move", help="엔진 폴더의 내 자료(%s)를 금고로 복사하고 엔진이 금고를 보게 한다(원래 것은 그대로 둔다)" % ", ".join(MOVABLE))
    mp.add_argument("path", nargs="?", default=str(DEFAULT_PLACE), help="금고 폴더(기본: 문서 폴더의 '자소서 금고')")
    mp.add_argument("--dry", action="store_true", help="옮기지 않고 무엇이 옮겨지는지만 본다")
    a = ap.parse_args(argv)
    try:
        if a.cmd in (None, "where"):
            _say_where(where())
            return 0
        if a.cmd == "init":
            got = init(a.path)
            print("%s: %s" % ("만들었다" if got["fresh"] else "이미 금고다", got["path"]))
            if got["made"]:
                print("만든 폴더: %s" % ", ".join(got["made"]))
            if is_installed():
                print("이제 이 폴더를 내 자료 폴더로 써요(적어 둔 곳: %s). 글 쓰는 프로그램을 띄워 두었으면 껐다 켜요" % got["pointer"])
            else:
                print("엔진이 이 금고를 본다(%s). 글 쓰는 프로그램을 띄워 두었으면 껐다 켠다" % POINTER)
            return 0
        plan = move(a.path, dry=a.dry)
        rows = ", ".join("%s %d" % (f["name"], f["files"]) for f in plan["folders"]) or "없음"
        print("%s → %s" % (plan["from"], plan["to"]))
        print("파일: %s (새로 복사 %d, 이미 같음 %d)" % (rows, len(plan["copy"]), len(plan["same"])))
        if plan["writer_running"]:
            print("알림: 글 쓰는 프로그램이 떠 있다. 옮긴 뒤에는 껐다 켜야 금고를 본다(python3 tools/jaso.py write --stop)")
        if a.dry:
            print("옮기지 않았다(--dry). 옮기려면 --dry 를 빼고 다시 부른다")
        else:
            print("옮겼다. 엔진은 이제 금고를 본다. 원래 자리의 %s 는 그대로 두었다(확인한 뒤 지운다)" % ", ".join(MOVABLE))
        return 0
    except VaultError as e:
        print("멈춤: %s" % e.message)
        return 1


if __name__ == "__main__":
    sys.exit(main())

