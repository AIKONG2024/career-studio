#!/usr/bin/env python3
"""묶음에 함께 넣는 고정 판 내장 파이썬 내려받기 · SHA-256 검증 · 풀기.

- Mac (Apple 실리콘 · 인텔): Astral python-build-standalone (CPython 3.12.16+20261215, install_only)
  공식 지문 출처: https://github.com/astral-sh/python-build-standalone/releases/download/20261215/SHA256SUMS
- Windows (64비트 · ARM64): python.org Windows embeddable package (CPython 3.12.10)
  공식 지문 출처: https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-{amd64,arm64}.zip.{spdx.json,sigstore}

받은 파일은 저장소 안의 .release-cache/ 에 두고(git 에 넣지 않음), 이미 받은 파일도 매번 SHA-256 지문을 맞춰 본다.
"""
import hashlib
import os
import pathlib
import shutil
import tarfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / ".release-cache"

RUNTIMES = {
    "mac-arm64": {
        "os": "mac",
        "arch": "arm64",
        "dir_name": "python-arm64",
        "version": "3.12.16",
        "release": "20261215",
        "filename": "cpython-3.12.16+20261215-aarch64-apple-darwin-install_only.tar.gz",
        "url": "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-aarch64-apple-darwin-install_only.tar.gz",
        "sha256": "8f49cf65aeaf5f9e412ba809c8fd298bdd062e51995dcbe68fc566d70495ead4",
        "format": "tar.gz",
    },
    "mac-x86_64": {
        "os": "mac",
        "arch": "x86_64",
        "dir_name": "python-x86_64",
        "version": "3.12.16",
        "release": "20261215",
        "filename": "cpython-3.12.16+20261215-x86_64-apple-darwin-install_only.tar.gz",
        "url": "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-apple-darwin-install_only.tar.gz",
        "sha256": "b97d29d167d50b9e266b853edfcf8a2ff7923fb063cdf72c7e8f62e4ea9fc2f6",
        "format": "tar.gz",
    },
    "win-amd64": {
        "os": "windows",
        "arch": "amd64",
        "dir_name": "python-amd64",
        "version": "3.12.10",
        "release": "python.org",
        "filename": "python-3.12.10-embed-amd64.zip",
        "url": "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        "sha256": "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
        "format": "zip",
    },
    "win-arm64": {
        "os": "windows",
        "arch": "arm64",
        "dir_name": "python-arm64",
        "version": "3.12.10",
        "release": "python.org",
        "filename": "python-3.12.10-embed-arm64.zip",
        "url": "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-arm64.zip",
        "sha256": "3065efc3d382d1cda66757ac71ade11904fa6e350f5a97eb74811acd71ba5532",
        "format": "zip",
    },
}

TARGET_KEYS = {
    "mac": ("mac-arm64", "mac-x86_64"),
    "windows": ("win-amd64", "win-arm64"),
}


class RuntimeErrorWithHint(RuntimeError):
    """내장 파이썬 내려받기 · 검증 실패."""


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with pathlib.Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_archive(key: str, cache_dir: pathlib.Path = CACHE_DIR, allow_download: bool = True) -> pathlib.Path:
    """고정 판 파이썬 압축 파일을 cache_dir 에 받아 두고 공식 SHA-256 지문을 확인한다."""
    if key not in RUNTIMES:
        raise RuntimeErrorWithHint("알 수 없는 파이썬 묶음 이름이에요: %s" % key)
    spec = RUNTIMES[key]
    cache_dir = pathlib.Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dst = cache_dir / spec["filename"]
    if dst.is_file():
        got = sha256_file(dst)
        if got == spec["sha256"]:
            return dst
        if not allow_download:
            raise RuntimeErrorWithHint("캐시 파일 지문이 다릅니다(%s): 기대 %s, 실제 %s" % (dst.name, spec["sha256"], got))
        dst.unlink()

    if not allow_download:
        raise RuntimeErrorWithHint("캐시에 파이썬 파일이 없어요: %s" % dst)

    part = dst.with_name(dst.name + ".part")
    req = urllib.request.Request(spec["url"], headers={"User-Agent": "JasoReleaseBuilder/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp, part.open("wb") as out:
            shutil.copyfileobj(resp, out, length=1 << 20)
        got = sha256_file(part)
        if got != spec["sha256"]:
            part.unlink(missing_ok=True)
            raise RuntimeErrorWithHint(
                "내려받은 파일의 SHA-256 지문이 공식 값과 달라 멈췄어요(%s): 기대 %s, 실제 %s"
                % (spec["filename"], spec["sha256"], got)
            )
        os.replace(part, dst)
        return dst
    except Exception:
        part.unlink(missing_ok=True)
        raise


def _safe_join(base: pathlib.Path, rel: str) -> pathlib.Path:
    base_r = base.resolve()
    target = (base_r / rel).resolve()
    if target != base_r:
        try:
            target.relative_to(base_r)
        except ValueError:
            raise RuntimeErrorWithHint("압축 파일에 잘못된 경로가 들어 있어요: %s" % rel)
    return target


def extract_runtime(key: str, archive: pathlib.Path, dest_dir: pathlib.Path) -> pathlib.Path:
    """검증된 파이썬 압축 파일을 dest_dir 에 안전하게 푼다."""
    spec = RUNTIMES[key]
    dest_dir = pathlib.Path(dest_dir)
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if spec["format"] == "tar.gz":
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                parts = pathlib.PurePosixPath(member.name).parts
                if not parts:
                    continue
                # python-build-standalone 은 맨 위 폴더 이름이 'python/' 이다. 이를 벗겨 dest_dir 바로 아래에 둔다.
                rel_parts = parts[1:] if parts[0] == "python" else parts
                if not rel_parts or any(p in ("..", "") for p in rel_parts):
                    continue
                rel = pathlib.PurePosixPath(*rel_parts).as_posix()
                out_p = _safe_join(dest_dir, rel)
                if member.isdir():
                    out_p.mkdir(parents=True, exist_ok=True)
                elif member.issym():
                    link = member.linkname
                    if os.path.isabs(link):
                        raise RuntimeErrorWithHint("절대 심볼릭 링크는 풀지 않아요: %s -> %s" % (rel, link))
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    if out_p.exists() or out_p.is_symlink():
                        out_p.unlink()
                    os.symlink(link, out_p)
                elif member.isfile():
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    src_f = tf.extractfile(member)
                    if src_f is not None:
                        with src_f, out_p.open("wb") as dst_f:
                            shutil.copyfileobj(src_f, dst_f)
                        os.chmod(out_p, member.mode & 0o777)
        py_bin = dest_dir / "bin" / "python3"
        if not py_bin.exists():
            raise RuntimeErrorWithHint("푼 Mac 파이썬에 bin/python3 이 없어요: %s" % dest_dir)
        return dest_dir

    if spec["format"] == "zip":
        with zipfile.ZipFile(archive, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                out_p = _safe_join(dest_dir, info.filename)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, out_p.open("wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
        # 윈도우 내장 파이썬의 python312._pth: site 활성화 + 상위 engine 폴더가 모듈 탐색에 잡히도록 확인
        for pth in dest_dir.glob("python*._pth"):
            lines = [ln.rstrip("\r\n") for ln in pth.read_text(encoding="utf-8").splitlines()]
            new_lines = []
            has_site = False
            for ln in lines:
                if ln.strip() == "#import site":
                    new_lines.append("import site")
                    has_site = True
                else:
                    if ln.strip() == "import site":
                        has_site = True
                    new_lines.append(ln)
            if not has_site:
                new_lines.append("import site")
            pth.write_text("\r\n".join(new_lines) + "\r\n", encoding="utf-8")
        py_exe = dest_dir / "python.exe"
        if not py_exe.is_file():
            raise RuntimeErrorWithHint("푼 Windows 파이썬에 python.exe 가 없어요: %s" % dest_dir)
        return dest_dir

    raise RuntimeErrorWithHint("지원하지 않는 압축 형식이에요: %s" % spec["format"])


def runtime_metadata(key: str) -> dict:
    spec = RUNTIMES[key]
    return {
        "key": key,
        "os": spec["os"],
        "arch": spec["arch"],
        "dir": "runtime/" + spec["dir_name"],
        "version": spec["version"],
        "release": spec["release"],
        "filename": spec["filename"],
        "url": spec["url"],
        "sha256": spec["sha256"],
    }
