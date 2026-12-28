"""현재 빌드에서 프로그램만 묶는다. 원본 자료나 운영체제별 실행 환경을 읽지 않는다."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unicodedata
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/release"))
import build  # noqa: E402
import notes  # noqa: E402
import upgrade  # noqa: E402


def make_update(out, root=ROOT):
    out = Path(out)
    out.mkdir(exist_ok=True, parents=True)
    ver = upgrade.channel(root)
    with tempfile.TemporaryDirectory() as td:
        engine = Path(td) / "engine"
        build.stage_engine(root, engine)
        package = out / "studio-engine.zip"
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for f in sorted(engine.rglob("*")):
                if f.is_file():
                    z.write(f, unicodedata.normalize("NFC", f.relative_to(engine).as_posix()))
        blob = package.read_bytes()
        metadata = dict(format=1, repo=upgrade.REPO, version=ver, size=len(blob),
                        sha256=hashlib.sha256(blob).hexdigest())
        # 엔진만 바뀌고 파이썬은 설치 파일의 것을 계속 쓴다. 더 새 파이썬이 필요한 판은 판 정보 파일에 적는다
        need = json.loads((engine / upgrade.CHANNEL).read_text(encoding="utf-8")).get("min_python")
        if need:
            metadata["min_python"] = need
        short = notes.short(ver, root)     # 그 판의 절이 없으면 여기서 멈춘다
        if short:
            metadata["notes"] = short
        upgrade._unpack(blob, Path(td) / "verified", upgrade._metadata(metadata))
        (out / "studio.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return metadata


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, default=ROOT / "dist/update")
    dest = args.parse_args().out
    build.ensure_web_dist(ROOT)
    print(make_update(dest))
