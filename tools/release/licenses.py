"""설치 폴더에 넣는 '라이선스 고지' 한 장을 만든다.

파이썬의 글은 묶음에 방금 푼 것에서 읽는다. Mac 파이썬에 함께 빌드된 라이브러리의 글은 배포처가 묶음에
넣어 주지 않아, 같은 판(python-build-standalone 20261215)의 원문을 licenses/ 에 두었다.
licenses/npm-*.txt 는 화면이 쓰는 꾸러미의 LICENSE 를 옮긴 것이다. 꾸러미를 더하거나 바꾸면 함께 고친다
(시험이 package-lock.json 과 맞춰 본다).
"""
from pathlib import Path

FILENAME = "라이선스 고지.txt"
TEXTS = Path(__file__).resolve().parent / "licenses"
NAMES = {
    "npm-react": "React", "npm-react-dom": "React DOM", "npm-scheduler": "scheduler",
    "npm-lucide-react": "Lucide (아이콘)", "npm-loose-envify": "loose-envify", "npm-js-tokens": "js-tokens",
    "openssl-3": "OpenSSL", "sqlite": "SQLite", "libffi": "libffi", "bzip2": "bzip2", "liblzma": "liblzma (XZ)",
    "zlib": "zlib", "zlib-ng": "zlib-ng", "zstd": "Zstandard", "expat": "Expat", "mpdecimal": "libmpdec",
    "libedit": "libedit", "ncurses": "ncurses", "tcl": "Tcl/Tk",
}


class LicenseError(ValueError):
    pass


def render(bundle_dir, root):
    bundle_dir, root = Path(bundle_dir), Path(root)
    parts = [("Pretendard (글꼴)", root / "tools/writer/web/fonts/Pretendard-OFL.txt")]
    # 두 CPU 의 파이썬은 같은 글이라 하나만 싣는다
    for runtime in sorted((bundle_dir / "runtime").iterdir())[:1]:
        found = [runtime / "LICENSE.txt"] + sorted(runtime.glob("lib/python3*/LICENSE.txt"))
        found = [p for p in found if p.is_file()]
        if not found:
            raise LicenseError("함께 넣은 파이썬에 LICENSE.txt 가 없어요: %s" % runtime.name)
        parts.append(("Python", found[0]))
    parts += [(NAMES.get(p.stem, p.stem), p) for p in sorted(TEXTS.glob("*.txt"))]

    out = ["커리어 스튜디오 설치 폴더에 함께 넣은 것들의 라이선스",
           "",
           "아래는 다른 사람들이 만든 것과 그 이용 조건이에요. 파이썬에 든 pip 와 그 안의 꾸러미의 글은",
           "runtime 폴더 안에 함께 있어요.",
           "",
           "담긴 것: " + ", ".join(name for name, _ in parts)]
    for name, path in parts:
        if not path.is_file():
            raise LicenseError("라이선스 글이 없어요: %s" % path.name)
        out += ["", "=" * 70, name, "=" * 70, "", path.read_text(encoding="utf-8", errors="replace").strip()]
    return "\n".join(out) + "\n"
