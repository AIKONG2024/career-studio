#!/usr/bin/env python3
"""공개된 판마다에서 이 소스의 판으로 앱 안 업데이트를 해 본다(배포 관문).

  python tools/ci/upgrade_from_published.py --release <studio.json · studio-engine.zip 이 든 폴더> \
      --work <빈 폴더> --out <결과 폴더> [--port N] [--cache <받아 둔 ZIP 폴더>]

어느 판에서 올려 볼지는 published_releases.json 한 곳에 있다. 새 판을 공개했으면 거기에 지문을 더한다.
이미 공개했지만 그 운영체제에서 열리지도 않는 판은 같은 파일의 cannot_open 에 까닭과 함께 적고 건너뛴다.
GitHub 에 since 이후의 공개 판이 있는데 목록에 없으면 멈춘다(--skip-list-check 로 끈다).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
LIST = HERE / "published_releases.json"


def parts(version):
    return tuple(int(x) for x in version.split("."))


def fetch(url, token=""):
    headers = {"User-Agent": "release-check"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return r.read()


def missing_from_list(listed, published, since):
    """published: GitHub 의 releases 응답. 초안과 시험판은 사용자가 받지 않으므로 세지 않는다."""
    found = [r["tag_name"].lstrip("v") for r in published if not r.get("draft") and not r.get("prerelease")]
    return sorted((v for v in found if parts(v) >= parts(since) and v not in listed), key=parts)


def package(repo, version, name, want, cache):
    path = cache / ("%s-%s" % (version, name))
    if not path.is_file():
        path.write_bytes(fetch("https://github.com/%s/releases/download/v%s/%s" % (repo, version, name)))
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != want:
        raise SystemExit("지문이 달라요: %s %s %s" % (version, name, got))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--cache")
    ap.add_argument("--skip-list-check", action="store_true")
    args = ap.parse_args(argv)
    data = json.loads(LIST.read_text(encoding="utf-8"))
    new = json.loads((Path(args.release) / "studio.json").read_text(encoding="utf-8"))["version"]
    if not args.skip_list_check:
        published = json.loads(fetch("https://api.github.com/repos/%s/releases?per_page=100" % data["repo"],
                                     os.environ.get("GH_TOKEN", "")))
        missing = missing_from_list(data["releases"], published, data["since"])
        if missing:
            raise SystemExit("published_releases.json 에 없는 공개 판: " + ", ".join(missing))
    olds = sorted((v for v in data["releases"] if parts(v) < parts(new)), key=parts)
    if not olds:
        raise SystemExit("올려 볼 이전 판이 없어요(새 판 %s)." % new)
    work, out = Path(args.work).resolve(), Path(args.out).resolve()
    cache = Path(args.cache).resolve() if args.cache else work / "packages"
    cache.mkdir(parents=True, exist_ok=True)
    name = "Studio-Windows.zip" if sys.platform == "win32" else "Studio-Mac.zip"
    failed = []
    dead = data.get("cannot_open", {}).get(sys.platform, {})
    for old in olds:
        print("=== %s → %s" % (old, new), flush=True)
        if old in dead:
            print("[건너뜀] 이 운영체제에서 열리지 않는 판이라 앱 안에서 올릴 수 없다: " + dead[old], flush=True)
            continue
        cmd = [sys.executable, str(HERE / "dist_smoke.py"), "--update-from",
               str(package(data["repo"], old, name, data["releases"][old][name], cache)),
               "--update-release", str(Path(args.release).resolve()),
               "--work", str(work / old), "--out", str(out / ("from-" + old))]
        if args.port:
            cmd += ["--port", str(args.port)]
        if subprocess.run(cmd).returncode:
            failed.append(old)
    print("올리기 %d개 중 실패 %d개 %s" % (len(olds), len(failed), ", ".join(failed)), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
