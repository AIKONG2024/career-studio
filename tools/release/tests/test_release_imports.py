#!/usr/bin/env python3
"""묶음에 넣는 파이썬이 부르는 tools 쪽 모듈이 모두 묶음에 들어 있는지 본다(새 모듈을 만들고 목록에 넣지 않으면 받는 분의 스튜디오가 뜨지 않는다)."""
import ast
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "release"))

import build  # noqa: E402
import manifest  # noqa: E402


class TestBundleImports(unittest.TestCase):
    def test_decimal_with_zipped_stdlib_and_studio_first(self):
        # 새 프로세스에서 Windows 내장 Python처럼 표준 numbers를 ZIP에만 둔다.
        # unittest가 먼저 불러 둔 numbers나 decimal로 오류를 가리지 않는다.
        code = r"""
import pathlib, py_compile, runpy, sys, sysconfig, tempfile, zipfile
root = pathlib.Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    archive = pathlib.Path(tmp) / ("python%d%d.zip" % sys.version_info[:2])
    source = pathlib.Path(sysconfig.get_path("stdlib")) / "numbers.py"
    compiled = py_compile.compile(str(source), str(archive.with_suffix(".pyc")), doraise=True)
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(compiled, "numbers.pyc")
    sys.path.insert(0, str(archive))
    sys.base_prefix = tmp
    get_paths = sysconfig.get_paths
    sysconfig.get_paths = lambda *a, **kw: dict(get_paths(*a, **kw), stdlib=str(pathlib.Path(tmp) / "Lib"))
    for name in ("decimal", "_decimal", "numbers"):
        sys.modules.pop(name, None)
    launch = runpy.run_path(str(root / "tools/release/launch.py"))
    server = launch["_studio_server"]()
    import numbers, decimal
    assert isinstance(decimal.Decimal("2.0"), numbers.Number)
    assert isinstance(2, numbers.Integral)
    assert server.v3_numbers is not numbers
    assert server.v3_numbers.mask_dates_and_periods("2025.12").strip() == ""
"""
        with tempfile.TemporaryDirectory() as tmp:
            engine = pathlib.Path(tmp) / "engine"
            build.stage_engine(ROOT, engine)
            result = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", code, str(engine)],
                                    capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_imported_tools_module_is_bundled(self):
        files = set(manifest.ENGINE_INCLUDE_FILES)
        for rel, exts in manifest.ENGINE_INCLUDE_DIRS:
            for fp in (ROOT / rel).rglob("*"):
                if fp.is_file() and (exts is None or fp.suffix in exts) and not any(x in fp.parts for x in manifest.SKIP_NAMES):
                    files.add(fp.relative_to(ROOT).as_posix())
        py = sorted(f for f in files if f.endswith(".py"))
        bundled = {pathlib.PurePosixPath(f).stem for f in py}
        tools_mods = {}
        for p in (ROOT / "tools").rglob("*.py"):
            if "node_modules" in p.parts or "tests" in p.parts:
                continue
            tools_mods.setdefault(p.stem, p.relative_to(ROOT).as_posix())
        missing = []
        for f in py:
            tree = ast.parse((ROOT / f).read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                mods = []
                if isinstance(n, ast.Import):
                    mods = [a.name.split(".")[0] for a in n.names]
                elif isinstance(n, ast.ImportFrom) and n.module:
                    mods = [n.module.split(".")[-1]] + [a.name for a in n.names]
                for m in mods:
                    if m in tools_mods and m not in bundled:
                        missing.append("%s <- %s" % (tools_mods[m], f))
        self.assertEqual(sorted(set(missing)), [], "묶음 목록(tools/release/manifest.py)에 더해야 할 모듈")


if __name__ == "__main__":
    unittest.main()
