#!/usr/bin/env python3
"""묶음에 넣는 파이썬이 부르는 tools 쪽 모듈이 모두 묶음에 들어 있는지 본다(새 모듈을 만들고 목록에 넣지 않으면 받는 분의 스튜디오가 뜨지 않는다)."""
import ast
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "release"))

import manifest  # noqa: E402


class TestBundleImports(unittest.TestCase):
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
