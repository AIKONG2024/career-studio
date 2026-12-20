#!/usr/bin/env python3
"""낱말 분석에 쓰는 형태소 분석기 Kiwi 를 이 작업 폴더 안에만 설치한다.

낱말 계측기(tools/analyze/words.py)는 형태소 분석기 Kiwi(파이썬 꾸러미 kiwipiepy)로 문장을 말 조각(형태소)으로 가른다.
이 도구는 그 꾸러미를 작업 폴더의 .vendor/<파이썬 판>/ 아래에만 깐다(파이썬 3.10 이면 .vendor/py310).
시스템의 파이썬 폴더(site-packages)는 건드리지 않는다. 어느 꾸러미의 어느 판을 까는지는 낱말 사전(방법/사전/낱말.json)의
analyzer 가 정한다. 분석기의 판이 바뀌면 낱말을 가르는 결과도 달라질 수 있어서 판을 사전에 적어 둔다.

쓰는 법 (작업 폴더에서):
  python3 tools/analyze/setup_words.py            지금 파이썬에 맞는 자리에 설치한다(이미 있으면 건너뛴다)
  python3 tools/analyze/setup_words.py --check    설치돼 있는지만 본다(있으면 종료 코드 0, 없으면 1)
  python3 tools/analyze/setup_words.py --force    그 자리에 다시 깐다(사전의 판을 올렸을 때)
  /usr/bin/python3 tools/analyze/setup_words.py   다른 파이썬에도 깔려면 그 파이썬으로 돌린다(자리가 따로다: .vendor/py39)

지키는 것:
  - 깔기 전에 무엇을 어디에 까는지 찍는다. 인터넷(PyPI)에서 받는다. 모델까지 받으므로 몇 분 걸릴 수 있다.
  - .vendor/ 는 git 에 기록하지 않고(.gitignore) GitHub 에도 올리지 않는다. 지워도 이 도구로 다시 만들 수 있다.
  - Kiwi 는 Apache-2.0 이다(kiwipiepy 0.24.0 부터. 그 앞의 판은 LGPL 이다).
  - 파이썬 표준 라이브러리만 쓴다(3.9 이상). 설치에는 그 파이썬의 pip 를 쓴다.
"""
import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import lexicon  # noqa: E402  사전 읽는 공용 모듈(tools/lexicon.py)

ROOT = pathlib.Path(__file__).resolve().parents[2]
VENDOR = ".vendor"                  # 작업 폴더 안에서 밖의 꾸러미를 두는 자리(.gitignore 에 있다)
COMMAND = "python3 tools/analyze/setup_words.py"      # 알림 글에 적는 "설치하는 명령"
NAME_RE = re.compile("[-_.]+")
# 깐 뒤에 실제로 불러 보는 짧은 코드. 지어낸 문장 하나를 갈라 보고 판을 찍는다
PROBE = ("import sys; sys.path.insert(0, sys.argv[1]); import kiwipiepy; k = kiwipiepy.Kiwi(); "
         "n = len(k.tokenize('시험 삼아 지어낸 문장을 갈라 봅니다.')); print(kiwipiepy.__version__, n)")


def tag() -> str:
    """지금 파이썬의 판을 자리 이름으로: 3.10 → py310."""
    return "py%d%d" % sys.version_info[:2]


def vendor_dir(root=ROOT) -> pathlib.Path:
    """지금 파이썬이 쓰는 설치 자리: <작업 폴더>/.vendor/<파이썬 판>."""
    return pathlib.Path(root) / VENDOR / tag()


def shown(path, root=ROOT) -> str:
    """알림 글에 적을 자리(작업 폴더 안이면 거기서부터)."""
    try:
        return str(pathlib.Path(path).relative_to(root))
    except ValueError:
        return str(path)


def wanted(lex=None) -> dict:
    """낱말 사전이 정한 형태소 분석기: name, package, version, license 가 든 dict."""
    return (lex or lexicon.default()).word_rules()["analyzer"]


def installed_version(folder, package):
    """그 자리에 깔린 꾸러미의 판. 없으면 None. 꾸러미를 부르지 않고 설치 기록(dist-info)의 이름으로 본다."""
    folder = pathlib.Path(folder)
    want = NAME_RE.sub("_", package).lower()
    for info in sorted(folder.glob("*.dist-info")) if folder.is_dir() else []:
        name, _, version = info.name[:-len(".dist-info")].rpartition("-")
        if NAME_RE.sub("_", name).lower() == want and (folder / package).is_dir():
            return version
    return None


def use(root=ROOT):
    """설치 자리가 있으면 꾸러미를 찾는 길(sys.path) 맨 앞에 더한다. 더한 자리를 돌려준다(없으면 None)."""
    folder = vendor_dir(root)
    if not folder.is_dir():
        return None
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    return folder


def probe(folder):
    """깔린 꾸러미를 새 파이썬에서 실제로 불러 본다. (됐는가, 찍힌 글)"""
    try:
        out = subprocess.run([sys.executable, "-c", PROBE, str(folder)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    text = out.stdout.decode("utf-8", "replace").strip()
    return out.returncode == 0, text.splitlines()[-1] if text else ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="낱말 분석에 쓰는 형태소 분석기 Kiwi 를 작업 폴더의 .vendor/ 아래에 설치한다")
    ap.add_argument("--check", action="store_true", help="설치돼 있는지만 본다(있으면 종료 코드 0, 없으면 1)")
    ap.add_argument("--force", action="store_true", help="이미 있어도 그 자리에 다시 깐다")
    a = ap.parse_args(argv)
    try:
        want = wanted()
    except lexicon.LexiconError as e:
        print("멈춤: %s" % e)
        return 1
    package, version = want["package"], want["version"]
    folder = vendor_dir()
    have = installed_version(folder, package)
    print("까는 것: %s %s (형태소 분석기 %s, %s)과 그것이 쓰는 꾸러미(모델, numpy, tqdm)" % (package, version, want["name"], want["license"]))
    print("까는 자리: %s (이 작업 폴더 안. 시스템의 파이썬 폴더는 건드리지 않는다)" % shown(folder))
    print("파이썬: %d.%d.%d" % sys.version_info[:3])
    if a.check:
        if have is None:
            print("없다. 설치한다: %s" % COMMAND)
            return 1
        print("있다: %s %s%s" % (package, have, "" if have == version else " (사전이 정한 판은 %s 다. 맞추려면 --force)" % version))
        return 0
    if have == version and not a.force:
        print("이미 있다(%s %s). 건너뛴다. 다시 깔려면 --force 를 붙인다." % (package, have))
        return 0
    if have is not None and not a.force:
        print("다른 판이 있다(%s %s). 사전이 정한 판(%s)으로 다시 깐다." % (package, have, version))
    folder.mkdir(parents=True, exist_ok=True)
    # --target 은 그 자리에만 깔고 시스템의 꾸러미는 보지도 고치지도 않는다. --upgrade 는 그 자리에 이미 있는 것을 덮어 깔게 한다
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--upgrade", "--target", str(folder),
           "%s==%s" % (package, version)]
    print("받는 중이다(인터넷에서 받는다. 모델이 커서 몇 분 걸릴 수 있다) …", flush=True)
    try:
        code = subprocess.call(cmd)
    except OSError as e:
        print("멈춤: pip 를 돌리지 못했다: %s" % e)
        return 1
    if code:
        print("멈춤: 설치하지 못했다(pip 종료 코드 %d). 인터넷이 되는지, 이 파이썬에 pip 가 있는지 본다." % code)
        return 1
    ok, said = probe(folder)
    if not ok:
        print("멈춤: 깔았지만 불러 보니 안 된다: %s" % said)
        return 1
    print("다 깔았다: %s (불러 본 결과: 판과 갈라 본 조각 수 %s)" % (shown(folder), said))
    print("이제 낱말 분석을 돌릴 수 있다: python3 tools/analyze/words.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
