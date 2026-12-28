#!/usr/bin/env python3
"""커리어 스튜디오 배포 묶음(Mac · Windows) 만들기 도구.

쓰는 법:
  python3 tools/release/build.py --target mac|windows|all [--with-corpus] [--out <자리>]

만드는 것:
  - <out>/커리어 스튜디오 (Mac)/    및  <out>/커리어 스튜디오 (Mac).zip
  - <out>/커리어 스튜디오 (Windows)/ 및  <out>/커리어 스튜디오 (Windows).zip

지키는 것:
  - 넣는 파일과 빼는 파일의 목록은 tools/release/manifest.py 한 곳에서만 정한다.
  - 만든 화면(tools/studio_v3/web/dist)이 없거나 지금 소스 코드보다 오래됐으면 npm run build 로 다시 만든다.
  - 함께 넣는 파이썬은 고정 판만 받고(.release-cache/ 에 보관해 두 번 받지 않음) 공식 SHA-256 지문을 확인한다.
  - --with-corpus 를 켜면 정리한 합격 글 · 분석 결과 · 참고서 · 안내 문서를 함께 넣고, 묶음 맨 위에 개인 학습용 안내를 둔다.
  - 묶음 안의 모든 파일 목록과 SHA-256 지문을 '묶음 정보.json' 에 적는다.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import licenses  # noqa: E402
import manifest  # noqa: E402
import pythons  # noqa: E402

WEB_DIR = ROOT / "tools" / "studio_v3" / "web"
WEB_DIST_DIR = WEB_DIR / "dist"
WEB_SOURCE_ITEMS = (
    "src",
    "index.html",
    "public",
    "package.json",
    "package-lock.json",
    "vite.config.ts",
    "tsconfig.json",
)
ASSET_HREF_RE = re.compile(r"""(?:src|href)=["'](/assets/[^"']+)["']""")


class BuildError(RuntimeError):
    """묶음 만들기 중 멈춰야 하는 오류."""


def read_project_version(root: pathlib.Path = ROOT) -> str:
    channel = pathlib.Path(root) / "tools/release/channel/version.json"
    if channel.is_file():
        return json.loads(channel.read_text(encoding="utf-8"))["version"]
    pyproj = pathlib.Path(root) / "pyproject.toml"
    if not pyproj.is_file():
        return "0.1.0"
    m = re.search(r'(?m)^\s*version\s*=\s*"([^"]+)"', pyproj.read_text(encoding="utf-8"))
    return m.group(1) if m else "0.1.0"


def _iter_web_sources(web_dir: pathlib.Path):
    for item in WEB_SOURCE_ITEMS:
        p = web_dir / item
        if p.is_file():
            yield p
        elif p.is_dir():
            for fp in sorted(p.rglob("*")):
                if fp.is_file() and fp.name not in manifest.SKIP_NAMES:
                    yield fp


def _hash_files(base: pathlib.Path, paths) -> str:
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: x.relative_to(base).as_posix()):
        rel = unicodedata.normalize("NFC", p.relative_to(base).as_posix())
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(pythons.sha256_file(p).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def _check_dist_assets(dist_dir: pathlib.Path) -> list:
    idx = dist_dir / "index.html"
    if not idx.is_file():
        return []
    text = idx.read_text(encoding="utf-8", errors="replace")
    refs = ASSET_HREF_RE.findall(text)
    if not refs:
        return []
    missing = []
    for ref in refs:
        rel = ref.lstrip("/")
        if not (dist_dir / rel).is_file():
            missing.append(rel)
    if missing:
        return []
    return refs


def ensure_web_dist(root: pathlib.Path = ROOT, cache_dir: pathlib.Path = pythons.CACHE_DIR, allow_build: bool = True) -> dict:
    """만든 화면(web/dist)이 있고 지금 웹 코드와 맞는지 본다. 없거나 오래됐으면 npm run build 로 만든다."""
    web_dir = pathlib.Path(root) / "tools" / "studio_v3" / "web"
    dist_dir = web_dir / "dist"
    src_files = list(_iter_web_sources(web_dir))
    if not src_files:
        raise BuildError("웹 소스 폴더를 찾지 못했어요: %s" % web_dir)
    source_sha = _hash_files(web_dir, src_files)
    latest_src_mtime = max(p.stat().st_mtime for p in src_files)

    stamp_file = pathlib.Path(cache_dir) / "web_dist_stamp.json"
    stamp = {}
    if stamp_file.is_file():
        try:
            stamp = json.loads(stamp_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stamp = {}

    idx = dist_dir / "index.html"
    assets = _check_dist_assets(dist_dir)
    dist_files = [p for p in dist_dir.rglob("*") if p.is_file() and p.name not in manifest.SKIP_NAMES] if dist_dir.is_dir() else []
    dist_sha = _hash_files(dist_dir, dist_files) if dist_files else ""

    needs_build = False
    reason = ""
    if not idx.is_file() or not assets:
        needs_build = True
        reason = "web/dist 가 없거나 index.html 에 적힌 asset 파일이 비어 있어요"
    elif idx.stat().st_mtime + 1e-6 < latest_src_mtime:
        needs_build = True
        reason = "웹 소스 코드가 기존 web/dist 보다 새로워요"
    elif stamp.get("source_sha256") and stamp.get("dist_sha256") == dist_sha and stamp.get("source_sha256") != source_sha:
        needs_build = True
        reason = "웹 소스 코드 지문이 마지막 빌드 때와 달라졌어요"

    status = "up_to_date"
    if needs_build:
        if not allow_build:
            raise BuildError("화면 다시 만들기가 필요해요(%s). --no-web-build 를 빼고 다시 돌려 주세요." % reason)
        npm = shutil.which("npm")
        if not npm:
            raise BuildError("화면(web/dist)을 만들어야 하는데 npm 이 PATH 에 없어요: %s" % reason)
        if not (web_dir / "node_modules").is_dir():
            raise BuildError("화면(web/dist)을 만들려면 먼저 tools/studio_v3/web 에서 npm install 이 필요해요")
        proc = subprocess.run([npm, "run", "build"], cwd=str(web_dir), capture_output=True, text=True)
        if proc.returncode != 0:
            tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-1000:]
            raise BuildError("npm run build 가 실패했어요:\n%s" % tail)
        assets = _check_dist_assets(dist_dir)
        dist_files = [p for p in dist_dir.rglob("*") if p.is_file() and p.name not in manifest.SKIP_NAMES]
        if not assets or not dist_files:
            raise BuildError("npm run build 뒤에도 web/dist/index.html 과 asset 을 찾지 못했어요")
        dist_sha = _hash_files(dist_dir, dist_files)
        status = "rebuilt"

    try:
        stamp_file.parent.mkdir(parents=True, exist_ok=True)
        stamp_file.write_text(
            json.dumps({"source_sha256": source_sha, "dist_sha256": dist_sha}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass

    return {
        "status": status,
        "reason": reason or "최신 상태",
        "source_sha256": source_sha,
        "dist_sha256": dist_sha,
        "assets": assets,
    }


def _is_forbidden(rel_posix: str) -> bool:
    rel_n = unicodedata.normalize("NFC", rel_posix).strip("/")
    for pref in manifest.FORBIDDEN_PREFIXES:
        p = unicodedata.normalize("NFC", pref).strip("/")
        if rel_n == p or rel_n.startswith(p + "/"):
            return True
    return False


def _copy_one(src: pathlib.Path, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))


def stage_engine(root: pathlib.Path, engine_dst: pathlib.Path, with_corpus: bool = False, corpus_root: pathlib.Path = None) -> dict:
    """허용 목록(manifest.py)대로 묶음 안의 engine/ 폴더를 채우고, 금지된 파일이 없는지 검사한다."""
    root = pathlib.Path(root).resolve()
    corpus_root = pathlib.Path(corpus_root).resolve() if corpus_root else root
    if engine_dst.exists():
        shutil.rmtree(engine_dst)
    engine_dst.mkdir(parents=True, exist_ok=True)

    # 1) 명시된 파일 목록 복사
    for rel in manifest.ENGINE_INCLUDE_FILES:
        src = root / rel
        if not src.is_file():
            raise BuildError("묶음에 꼭 들어가야 하는 파일이 없어요: %s" % rel)
        _copy_one(src, engine_dst / rel)

    # 2) 명시된 디렉터리 복사(확장자 필터 포함)
    for rel_dir, exts in manifest.ENGINE_INCLUDE_DIRS:
        src_dir = root / rel_dir
        if not src_dir.is_dir():
            raise BuildError("묶음에 꼭 들어가야 하는 폴더가 없어요: %s" % rel_dir)
        files = manifest.dir_files(src_dir, exts)
        for fp in files:
            _copy_one(fp, engine_dst / rel_dir / fp.relative_to(src_dir))
        if not files:
            raise BuildError("묶음 폴더가 비어 있어요: %s" % rel_dir)

    # 3) 설치본 표시 파일(installed.toml) — tools/vault.py 가 금고 모드로 인식하게 한다
    pyproj = root / "pyproject.toml"
    if not pyproj.is_file():
        raise BuildError("pyproject.toml 이 없어요: %s" % pyproj)
    _copy_one(pyproj, engine_dst / "installed.toml")

    # 4) --with-corpus: 지정한 자리에서 합격 글 · 분석 결과 · 참고서 · 안내 문서 복사
    corpus_counts = {}
    if with_corpus:
        total_corpus_files = 0
        for rel_dir, exts in manifest.CORPUS_INCLUDE_DIRS:
            src_dir = corpus_root / rel_dir
            cnt = 0
            if src_dir.is_dir():
                for fp in manifest.dir_files(src_dir, exts):
                    _copy_one(fp, engine_dst / rel_dir / fp.relative_to(src_dir))
                    cnt += 1
            corpus_counts[rel_dir] = cnt
            total_corpus_files += cnt
        if total_corpus_files == 0:
            raise BuildError(
                "--with-corpus 를 켰지만 자료를 하나도 찾지 못했어요(찾은 자리: %s). "
                "모범/정리, 분석, 참고서, 안내/스튜디오 중 하나 이상이 있어야 해요." % corpus_root
            )

    # 5) 금지된 파일이 하나도 들어가지 않았는지 전수 검사
    for fp in engine_dst.rglob("*"):
        if not fp.is_file():
            continue
        rel = unicodedata.normalize("NFC", fp.relative_to(engine_dst).as_posix())
        if _is_forbidden(rel):
            raise BuildError("묶음에 들어가면 안 되는 파일이 섞였어요: %s" % rel)
        if not with_corpus:
            for c_dir, _ in manifest.CORPUS_INCLUDE_DIRS:
                cn = unicodedata.normalize("NFC", c_dir)
                if rel == cn or rel.startswith(cn + "/"):
                    raise BuildError("--with-corpus 가 꺼져 있는데 코퍼스 파일이 섞였어요: %s" % rel)

    return corpus_counts


def collect_bundle_inventory(bundle_dir: pathlib.Path) -> tuple:
    """묶음 폴더 안의 모든 파일 · 심볼릭 링크 목록과 SHA-256 지문을 모은다."""
    bundle_dir = pathlib.Path(bundle_dir)
    entries = []
    total_bytes = 0
    for root_s, dirnames, filenames in os.walk(str(bundle_dir), followlinks=False):
        dirnames.sort()
        filenames.sort()
        cur = pathlib.Path(root_s)
        for name in filenames:
            fp = cur / name
            rel = unicodedata.normalize("NFC", fp.relative_to(bundle_dir).as_posix())
            if rel == manifest.MANIFEST_FILENAME:
                continue
            if fp.is_symlink():
                target = os.readlink(str(fp))
                entries.append({
                    "path": rel,
                    "type": "symlink",
                    "target": target,
                    "size": 0,
                    "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest(),
                })
            else:
                sz = fp.stat().st_size
                total_bytes += sz
                entries.append({
                    "path": rel,
                    "type": "file",
                    "size": sz,
                    "sha256": pythons.sha256_file(fp),
                })
        # 디렉터리 심볼릭 링크도 누락하지 않는다
        for dname in list(dirnames):
            dp = cur / dname
            if dp.is_symlink():
                rel = unicodedata.normalize("NFC", dp.relative_to(bundle_dir).as_posix())
                target = os.readlink(str(dp))
                entries.append({
                    "path": rel,
                    "type": "symlink",
                    "target": target,
                    "size": 0,
                    "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest(),
                })
                dirnames.remove(dname)
    entries.sort(key=lambda r: r["path"])
    return entries, total_bytes


def make_zip(bundle_dir: pathlib.Path, zip_path: pathlib.Path) -> pathlib.Path:
    """묶음 폴더를 zip 으로 만든다(Unix 실행 권한과 심볼릭 링크를 그대로 보존한다)."""
    bundle_dir = pathlib.Path(bundle_dir).resolve()
    zip_path = pathlib.Path(zip_path).resolve()
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = zip_path.with_name(zip_path.name + ".part")
    top = bundle_dir.name

    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for root_s, dirnames, filenames in os.walk(str(bundle_dir), followlinks=False):
                dirnames.sort()
                filenames.sort()
                cur = pathlib.Path(root_s)

                # 디렉터리 심볼릭 링크 처리
                for dname in list(dirnames):
                    dp = cur / dname
                    if dp.is_symlink():
                        arc = unicodedata.normalize("NFC", top + "/" + dp.relative_to(bundle_dir).as_posix())
                        zi = zipfile.ZipInfo(arc)
                        zi.create_system = 3
                        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                        zf.writestr(zi, os.readlink(str(dp)).encode("utf-8"))
                        dirnames.remove(dname)

                for name in filenames:
                    fp = cur / name
                    arc = unicodedata.normalize("NFC", top + "/" + fp.relative_to(bundle_dir).as_posix())
                    if fp.is_symlink():
                        zi = zipfile.ZipInfo(arc)
                        zi.create_system = 3
                        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                        zf.writestr(zi, os.readlink(str(fp)).encode("utf-8"))
                    else:
                        st = fp.stat()
                        dt = datetime.datetime.fromtimestamp(st.st_mtime)
                        zi = zipfile.ZipInfo(arc, date_time=(
                            max(1980, dt.year), dt.month, dt.day, dt.hour, dt.minute, dt.second,
                        ))
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zi.create_system = 3
                        zi.external_attr = (st.st_mode & 0xFFFF) << 16
                        with fp.open("rb") as f:
                            zf.writestr(zi, f.read())
        os.replace(tmp_zip, zip_path)
        return zip_path
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise


def write_lines(path, text, eol="\n", encoding="utf-8"):
    """줄 끝을 정해서 쓴다. Path.write_text 의 newline 은 Python 3.10 부터라 쓰지 않는다"""
    with open(path, "w", encoding=encoding, newline=eol) as f:
        f.write(text)


def build_target(
    target: str,
    out_dir: pathlib.Path,
    root: pathlib.Path = ROOT,
    with_corpus: bool = False,
    corpus_root: pathlib.Path = None,
    cache_dir: pathlib.Path = pythons.CACHE_DIR,
    version: str = None,
    allow_download: bool = True,
    web_info: dict = None,
    make_archive: bool = True,
) -> dict:
    if target not in manifest.BUNDLE_NAMES:
        raise BuildError("지원하지 않는 대상이에요: %s (mac · windows 가운데 고르세요)" % target)

    root = pathlib.Path(root).resolve()
    out_dir = pathlib.Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    version = version or read_project_version(root)
    web_info = web_info or ensure_web_dist(root=root, cache_dir=cache_dir, allow_build=True)

    bundle_name = manifest.BUNDLE_NAMES[target]
    bundle_dir = out_dir / bundle_name
    if bundle_dir.exists():
        shutil.rmtree(bundle_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # 1) engine/ 채우기
    corpus_counts = stage_engine(root, bundle_dir / "engine", with_corpus=with_corpus, corpus_root=corpus_root)
    # --version으로 만든 로컬 시험판도 실행 중 표시와 묶음 정보의 판이 같아야 한다.
    # 설치할 사본만 바꾸고 배포 채널 원본과 이미 공개한 판은 그대로 둔다.
    embedded = bundle_dir / "engine" / "tools" / "release" / "channel" / "version.json"
    if embedded.is_file():
        channel = json.loads(embedded.read_text(encoding="utf-8"))
        if channel["version"] != version:
            channel["version"] = version
            embedded.write_text(json.dumps(channel, ensure_ascii=False) + "\n", encoding="utf-8")

    # 2) 내장 파이썬 풀기
    runtime_metas = []
    for key in pythons.TARGET_KEYS[target]:
        archive = pythons.ensure_archive(key, cache_dir=cache_dir, allow_download=allow_download)
        spec = pythons.RUNTIMES[key]
        pythons.extract_runtime(key, archive, bundle_dir / "runtime" / spec["dir_name"])
        runtime_metas.append(pythons.runtime_metadata(key))

    # 3) 열기 · 끄기 파일과 한 장 시작 안내
    if target == "mac":
        open_p = bundle_dir / manifest.MAC_OPEN_FILENAME
        stop_p = bundle_dir / manifest.MAC_STOP_FILENAME
        open_p.write_bytes(manifest.mac_open_script().encode("utf-8"))
        stop_p.write_bytes(manifest.mac_stop_script().encode("utf-8"))
        os.chmod(open_p, 0o755)
        os.chmod(stop_p, 0o755)
    else:
        open_p = bundle_dir / manifest.WIN_OPEN_FILENAME
        stop_p = bundle_dir / manifest.WIN_STOP_FILENAME
        open_p.write_bytes(manifest.win_open_script().encode("utf-8"))
        stop_p.write_bytes(manifest.win_stop_script().encode("utf-8"))

    eol = "\r\n" if target == "windows" else "\n"
    write_lines(bundle_dir / manifest.GUIDE_FILENAME,
                manifest.render_getting_started_html(target=target, version=version, with_corpus=with_corpus))
    if with_corpus:
        write_lines(bundle_dir / manifest.CORPUS_NOTICE_FILENAME, manifest.CORPUS_NOTICE_TEXT, eol)
    write_lines(bundle_dir / licenses.FILENAME, licenses.render(bundle_dir, root), eol, "utf-8-sig")

    # 4) 묶음 정보.json 기록
    entries, total_bytes = collect_bundle_inventory(bundle_dir)
    info = {
        "name": bundle_name,
        "version": version,
        "target": target,
        "built_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "with_corpus": bool(with_corpus),
        "corpus_counts": corpus_counts,
        "runtimes": runtime_metas,
        "web_dist": web_info,
        "total_files": len(entries),
        "total_bytes": total_bytes,
        "files": entries,
    }
    manifest_p = bundle_dir / manifest.MANIFEST_FILENAME
    manifest_p.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 5) zip 만들기
    zip_path = None
    zip_bytes = 0
    if make_archive:
        zip_path = make_zip(bundle_dir, out_dir / (bundle_name + ".zip"))
        zip_bytes = zip_path.stat().st_size

    return {
        "target": target,
        "bundle_dir": bundle_dir,
        "zip_path": zip_path,
        "manifest_path": manifest_p,
        "total_files": len(entries) + 1,
        "total_bytes": total_bytes + manifest_p.stat().st_size,
        "zip_bytes": zip_bytes,
        "with_corpus": bool(with_corpus),
        "corpus_counts": corpus_counts,
        "web_dist": web_info,
    }


def _fmt_mb(n: int) -> str:
    return "%.1f MB" % (n / (1024 * 1024))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="커리어 스튜디오 배포 묶음(Mac · Windows) 만들기")
    ap.add_argument("--target", choices=("mac", "windows", "all"), default="all", help="만들 대상(mac, windows, all)")
    ap.add_argument("--with-corpus", action="store_true", help="정리한 합격 글 · 분석 결과 · 참고서 · AI 안내 문서를 함께 넣는다")
    ap.add_argument("--corpus-root", default=None, help="--with-corpus 자료를 읽을 폴더(기본은 이 저장소 뿌리)")
    ap.add_argument("--out", default=str(ROOT / "dist" / "release"), help="묶음 폴더와 zip 을 둘 자리")
    ap.add_argument("--cache-dir", default=str(pythons.CACHE_DIR), help="내려받은 파이썬을 보관할 캐시 폴더")
    ap.add_argument("--version", default=None, help="판 번호(기본은 pyproject.toml 의 version)")
    ap.add_argument("--no-download", action="store_true", help="새로 내려받지 않고 캐시에 있는 파이썬만 쓴다")
    ap.add_argument("--no-web-build", action="store_true", help="npm run build 를 자동으로 돌리지 않고 검사만 한다")
    ap.add_argument("--no-zip", action="store_true", help="zip 압축 파일은 만들지 않고 폴더만 만든다")
    args = ap.parse_args(argv)

    targets = ("mac", "windows") if args.target == "all" else (args.target,)
    if os.name == "nt" and "mac" in targets:
        print("멈춤: Mac 묶음은 Mac이나 Linux에서 만들어요. Windows에서 만들면 실행 권한이 빠져 열리지 않아요.", file=sys.stderr)
        return 1
    out_dir = pathlib.Path(args.out).resolve()
    cache_dir = pathlib.Path(args.cache_dir).resolve()
    corpus_root = pathlib.Path(args.corpus_root).resolve() if args.corpus_root else ROOT

    try:
        web_info = ensure_web_dist(root=ROOT, cache_dir=cache_dir, allow_build=not args.no_web_build)
        print("화면 확인(%s): %s (asset %d개)" % (web_info["status"], web_info["reason"], len(web_info["assets"])))
        for t in targets:
            res = build_target(
                target=t,
                out_dir=out_dir,
                root=ROOT,
                with_corpus=args.with_corpus,
                corpus_root=corpus_root,
                cache_dir=cache_dir,
                version=args.version,
                allow_download=not args.no_download,
                web_info=web_info,
                make_archive=not args.no_zip,
            )
            line = "[%s] 폴더: %s (%d개 파일, %s)" % (t, res["bundle_dir"], res["total_files"], _fmt_mb(res["total_bytes"]))
            if res["zip_path"]:
                line += " | zip: %s (%s)" % (res["zip_path"].name, _fmt_mb(res["zip_bytes"]))
            print(line)
        return 0
    except (BuildError, pythons.RuntimeErrorWithHint, OSError) as e:
        print("멈춤: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
