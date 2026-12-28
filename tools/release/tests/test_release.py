#!/usr/bin/env python3
"""커리어 스튜디오 배포 묶음 도구(tools/release) 단위 · 통합 시험."""
import hashlib
import http.client
import io
import json
import os
import pathlib
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[3]
RELEASE_DIR = ROOT / "tools" / "release"
for _p in (ROOT / "tools", RELEASE_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import build as rel_build  # noqa: E402
import manifest as rel_manifest  # noqa: E402
import pythons as rel_pythons  # noqa: E402
import vault  # noqa: E402


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _wait_health(port: int, timeout: float = 15.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            con = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            con.request("GET", "/api/studio/health", headers={"Host": "127.0.0.1:%d" % port})
            res = con.getresponse()
            res.read()
            con.close()
            if res.status == 200:
                return True
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.15)
    return False


def _listing(base: pathlib.Path) -> list:
    out = []
    for root_s, dirs, files in os.walk(str(base), followlinks=False):
        dirs.sort()
        files.sort()
        cur = pathlib.Path(root_s)
        for d in dirs:
            p = cur / d
            out.append(("D", p.relative_to(base).as_posix()))
        for f in files:
            p = cur / f
            if p.is_symlink():
                out.append(("L", p.relative_to(base).as_posix(), os.readlink(str(p))))
            else:
                out.append(("F", p.relative_to(base).as_posix(), p.stat().st_size))
    return out


def _make_fake_mac_tarball(path: pathlib.Path) -> str:
    """실제 python3 실행기를 감싸는 아주 작은 가짜 Mac python-build-standalone tar.gz."""
    wrapper = ("#!/bin/sh\nexec %s \"$@\"\n" % sys.executable).encode("utf-8")
    with tarfile.open(path, "w:gz") as tf:
        ti = tarfile.TarInfo("python/bin/python3.12")
        ti.size = len(wrapper)
        ti.mode = 0o755
        tf.addfile(ti, io.BytesIO(wrapper))

        sym = tarfile.TarInfo("python/bin/python3")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "python3.12"
        tf.addfile(sym)

        lic = tarfile.TarInfo("python/lib/python3.12/LICENSE.txt")
        lic.size = len(b"PYTHON-LICENSE-SAMPLE")
        tf.addfile(lic, io.BytesIO(b"PYTHON-LICENSE-SAMPLE"))
    return rel_pythons.sha256_file(path)


def _make_fake_win_zip(path: pathlib.Path) -> str:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("python.exe", b"MZ-fake-python")
        zf.writestr("pythonw.exe", b"MZ-fake-pythonw")
        zf.writestr("LICENSE.txt", "PYTHON-LICENSE-SAMPLE")
        zf.writestr("python312._pth", "python312.zip\r\n.\r\n#import site\r\n")
    return rel_pythons.sha256_file(path)


class ReleaseUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_web_dist_staleness_and_up_to_date(self):
        fake_root = self.base / "repo"
        web_dir = fake_root / "tools" / "studio_v3" / "web"
        (web_dir / "src").mkdir(parents=True)
        (web_dir / "dist" / "assets").mkdir(parents=True)
        app_tsx = web_dir / "src" / "App.tsx"
        app_tsx.write_text("export default function App(){return null;}\n", encoding="utf-8")
        (web_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        (web_dir / "package.json").write_text("{}", encoding="utf-8")
        (web_dir / "package-lock.json").write_text("{}", encoding="utf-8")
        (web_dir / "vite.config.ts").write_text("", encoding="utf-8")
        (web_dir / "tsconfig.json").write_text("{}", encoding="utf-8")

        dist_idx = web_dir / "dist" / "index.html"
        dist_js = web_dir / "dist" / "assets" / "index-abc.js"
        dist_js.write_text("console.log(1);", encoding="utf-8")
        dist_idx.write_text('<script src="/assets/index-abc.js"></script>', encoding="utf-8")

        # dist 가 더 새로우면 up_to_date
        now = time.time()
        os.utime(app_tsx, (now - 30, now - 30))
        os.utime(dist_idx, (now, now))
        info = rel_build.ensure_web_dist(root=fake_root, cache_dir=self.base / "cache", allow_build=False)
        self.assertEqual(info["status"], "up_to_date")
        self.assertEqual(info["assets"], ["/assets/index-abc.js"])

        # 소스가 더 새로워지면 allow_build=False 에서 실패해야 한다
        os.utime(app_tsx, (now + 10, now + 10))
        with self.assertRaises(rel_build.BuildError):
            rel_build.ensure_web_dist(root=fake_root, cache_dir=self.base / "cache", allow_build=False)

    def test_pythons_sha256_mismatch_fails_loudly(self):
        cache = self.base / "cache"
        cache.mkdir()
        spec = rel_pythons.RUNTIMES["mac-arm64"]
        bad = cache / spec["filename"]
        bad.write_bytes(b"corrupted-payload")
        with self.assertRaises(rel_pythons.RuntimeErrorWithHint):
            rel_pythons.ensure_archive("mac-arm64", cache_dir=cache, allow_download=False)

    def test_stage_engine_excludes_owner_tools_and_includes_studio_modules(self):
        eng = self.base / "engine"
        rel_build.stage_engine(ROOT, eng, with_corpus=False)
        self.assertTrue((eng / "installed.toml").is_file())
        self.assertTrue((eng / "tools" / "studio_v3" / "server.py").is_file())
        self.assertTrue((eng / "tools" / "studio_v3" / "web" / "dist" / "index.html").is_file())
        self.assertTrue((eng / "tools" / "writer" / "web" / "fonts" / "PretendardVariable.woff2").is_file())
        self.assertTrue((eng / "방법" / "사전" / "문항유형.json").is_file())
        self.assertTrue((eng / "방법" / "양식" / "경험.json").is_file())

        # 주인 전용 도구 · 옛 v2 서버 · 기준묶음은 절대 들어가면 안 된다
        for forbidden in (
            "tools/collect", "tools/publish", "tools/decide", "tools/annotate",
            "tools/overview", "tools/refbook", "tools/studio/server.py", "tools/studio/macos",
            "tools/analyze/normalize.py", "tools/check.py", "tools/jaso.py",
            "방법/기준서/기준묶음/구성.jsonl", "모범", "분석", "참고서", "안내",
        ):
            self.assertFalse((eng / forbidden).exists(), "금지 항목이 섞임: %s" % forbidden)

    def test_mac_guide_tells_how_to_allow_the_first_open(self):
        text = rel_manifest.render_getting_started_html(target="mac", version="9.9.9", with_corpus=False)
        for words in ("열지 않음", "완료", "휴지통으로 이동", "개인정보 보호 및 보안", "그래도 열기", "1시간",
                      "암호", "보낸 사람", "출처"):
            self.assertIn(words, text)
        # 막히는 것을 먼저 읽게, 여는 법보다 앞에 둔다
        self.assertLess(text.index("그래도 열기"), text.index("화면이 자동으로 열려요"))
        windows = rel_manifest.render_getting_started_html(target="windows", version="9.9.9", with_corpus=False)
        self.assertNotIn("그래도 열기", windows)

    def test_guide_says_where_my_data_is_and_keeps_addresses_whole(self):
        mac = rel_manifest.render_getting_started_html(target="mac", version="9.9.9", with_corpus=False)
        windows = rel_manifest.render_getting_started_html(target="windows", version="9.9.9", with_corpus=False)
        for text in (mac, windows):
            for words in ("자소서 금고", "내 자료 폴더", "폴더 열기"):
                self.assertIn(words, text)
            self.assertNotIn("break-all", text)
        # 금고는 사용자 폴더의 Documents 다(tools/vault.py default_place). OneDrive 로 옮긴 '문서'가 아니다
        self.assertIn("사용자 폴더", windows)
        self.assertIn("OneDrive", windows)
        self.assertNotIn("OneDrive", mac)

    def test_windows_guide_unblocks_before_unzip_and_says_what_to_press(self):
        text = rel_manifest.render_getting_started_html(target="windows", version="9.9.9", with_corpus=False)
        for words in ("속성", "차단 해제", "파일 열기 - 보안 경고", "실행", "취소", "Enter", "비슷한", "보낸 사람", "출처",
                      "항상 확인", "다음부터 묻지 않아요", "끄기’ 파일도 처음 한 번은"):
            self.assertIn(words, text)
        # 풀고 난 뒤에는 늦으므로 푸는 법보다 앞에 둔다
        self.assertLess(text.index("차단 해제"), text.index("압축 풀기(모두 추출)"))
        # 프로그램이 인터넷 표시를 스스로 지우게 하지 않는다. 고르는 것은 사용자다
        self.assertNotIn("Unblock-File", rel_manifest.win_open_script())
        mac = rel_manifest.render_getting_started_html(target="mac", version="9.9.9", with_corpus=False)
        self.assertNotIn("차단 해제", mac)

    def test_guide_is_listed_before_the_launchers(self):
        for other in (rel_manifest.MAC_OPEN_FILENAME, rel_manifest.WIN_OPEN_FILENAME, "engine", "runtime",
                      "라이선스 고지.txt", rel_manifest.MANIFEST_FILENAME):
            self.assertLess(rel_manifest.GUIDE_FILENAME, other)

    def test_every_shipped_web_package_has_its_license_text(self):
        lock = json.loads((ROOT / "tools/studio_v3/web/package-lock.json").read_text(encoding="utf-8"))
        shipped = {key.split("node_modules/")[-1] for key, value in lock["packages"].items()
                   if key and not value.get("dev")}
        texts = {p.stem[4:] for p in (ROOT / "tools/release/licenses").glob("npm-*.txt")}
        self.assertEqual(shipped - texts, set())

    def test_owner_git_checkout_root_unchanged(self):
        sys.path.insert(0, str(ROOT / "tools" / "studio_v3"))
        import db as v3_db
        import server as v3_server
        self.assertFalse(vault.is_installed(ROOT))
        self.assertEqual(v3_db.default_root(), ROOT.resolve())
        self.assertEqual(v3_server.default_data_root(create=False), ROOT.resolve())


class ReleaseBuildAndLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmp.name)
        self.cache = self.base / "cache"
        self.cache.mkdir()

        # 가짜 파이썬 압축 파일을 만들고 RUNTIMES 해시를 시험 동안만 바꿔 끼운다
        self.orig_runtimes = {k: dict(v) for k, v in rel_pythons.RUNTIMES.items()}
        self.addCleanup(self._restore_runtimes)

        for key in ("mac-arm64", "mac-x86_64"):
            fp = self.cache / rel_pythons.RUNTIMES[key]["filename"]
            rel_pythons.RUNTIMES[key]["sha256"] = _make_fake_mac_tarball(fp)
        for key in ("win-amd64", "win-arm64"):
            fp = self.cache / rel_pythons.RUNTIMES[key]["filename"]
            rel_pythons.RUNTIMES[key]["sha256"] = _make_fake_win_zip(fp)

    def _restore_runtimes(self):
        rel_pythons.RUNTIMES.clear()
        rel_pythons.RUNTIMES.update(self.orig_runtimes)

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_version_is_embedded_only_in_installed_copy(self):
        channel = pathlib.Path("tools/release/channel/version.json")
        before = (ROOT / channel).read_bytes()
        built = rel_build.build_target(
            "mac", self.base / "trial", root=ROOT, version="2.0.0", cache_dir=self.cache,
            allow_download=False, web_info=rel_build.ensure_web_dist(root=ROOT, cache_dir=self.cache,
                                                                    allow_build=False), make_archive=False)
        installed = json.loads((built["bundle_dir"] / "engine" / channel).read_text(encoding="utf-8"))
        self.assertEqual(installed, dict(json.loads(before), version="2.0.0"))
        self.assertEqual((ROOT / channel).read_bytes(), before)

    def test_build_mac_and_windows_bundles_manifest_and_zip(self):
        out = self.base / "out"
        web_info = rel_build.ensure_web_dist(root=ROOT, cache_dir=self.cache, allow_build=False)

        mac_res = rel_build.build_target(
            "mac", out, root=ROOT, with_corpus=False, cache_dir=self.cache,
            allow_download=False, web_info=web_info, make_archive=True,
        )
        win_res = rel_build.build_target(
            "windows", out, root=ROOT, with_corpus=False, cache_dir=self.cache,
            allow_download=False, web_info=web_info, make_archive=True,
        )

        # Mac 묶음 검증
        mac_dir = mac_res["bundle_dir"]
        self.assertEqual(mac_dir.name, "커리어 스튜디오 (Mac)")
        self.assertTrue((mac_dir / rel_manifest.MAC_OPEN_FILENAME).is_file())
        self.assertTrue((mac_dir / rel_manifest.MAC_STOP_FILENAME).is_file())
        self.assertTrue(os.access(mac_dir / rel_manifest.MAC_OPEN_FILENAME, os.X_OK))
        self.assertFalse((mac_dir / rel_manifest.CORPUS_NOTICE_FILENAME).exists())

        for bundle in (mac_res, win_res):
            notice = (bundle["bundle_dir"] / "라이선스 고지.txt").read_text(encoding="utf-8-sig")
            for name in ("Pretendard", "Python", "OpenSSL", "Tcl/Tk", "React", "Lucide", "PYTHON-LICENSE-SAMPLE"):
                self.assertIn(name, notice)

        # 묶음 정보.json 지문 전수 확인
        mac_info = json.loads((mac_dir / rel_manifest.MANIFEST_FILENAME).read_text(encoding="utf-8"))
        self.assertEqual(mac_info["target"], "mac")
        self.assertFalse(mac_info["with_corpus"])
        self.assertEqual(len(mac_info["runtimes"]), 2)
        for item in mac_info["files"]:
            fp = mac_dir / item["path"]
            if item["type"] == "symlink":
                self.assertTrue(fp.is_symlink())
                self.assertEqual(os.readlink(str(fp)), item["target"])
            else:
                self.assertEqual(rel_pythons.sha256_file(fp), item["sha256"])

        # Mac zip 이 실행 권한과 심볼릭 링크를 보존하는지 확인
        with zipfile.ZipFile(mac_res["zip_path"], "r") as zf:
            open_zi = zf.getinfo("커리어 스튜디오 (Mac)/" + rel_manifest.MAC_OPEN_FILENAME)
            if os.name != "nt":     # Windows 에는 실행 권한이 없다. build.py 가 Mac 묶음을 거기서 만들지 않게 막는다
                self.assertTrue((open_zi.external_attr >> 16) & 0o111)
            sym_zi = zf.getinfo("커리어 스튜디오 (Mac)/runtime/python-arm64/bin/python3")
            self.assertTrue(stat.S_ISLNK(sym_zi.external_attr >> 16))
            self.assertEqual(zf.read(sym_zi).decode("utf-8"), "python3.12")

        # Windows 묶음 검증
        win_dir = win_res["bundle_dir"]
        self.assertEqual(win_dir.name, "커리어 스튜디오 (Windows)")
        open_bat_raw = (win_dir / rel_manifest.WIN_OPEN_FILENAME).read_bytes()
        self.assertFalse(open_bat_raw.startswith(b"\xef\xbb\xbf"), "bat 파일에 UTF-8 BOM 이 있으면 cmd 가 깨진다")
        self.assertIn(b"\r\n", open_bat_raw)
        open_bat = open_bat_raw.decode("utf-8")
        self.assertIn("chcp 65001", open_bat)
        self.assertIn("pythonw.exe", open_bat)
        self.assertIn('start ""', open_bat)
        self.assertIn("--gui", open_bat)
        self.assertTrue((win_dir / rel_manifest.WIN_STOP_FILENAME).is_file())
        # python312._pth 에서 import site 가 켜졌는지 확인
        pth = (win_dir / "runtime" / "python-amd64" / "python312._pth").read_text(encoding="utf-8")
        self.assertIn("\nimport site", "\n" + pth)

        # 한 장 시작 안내 확인 (공식 URL · 해요체 · 보안 경고)
        for d, sec_word in ((mac_dir, "오른쪽 단추"), (win_dir, "추가 정보")):
            g = (d / rel_manifest.GUIDE_FILENAME).read_text(encoding="utf-8")
            self.assertIn(sec_word, g)
            self.assertIn("https://code.claude.com", g)
            self.assertIn("https://developers.openai.com", g)
            self.assertIn("https://antigravity.google", g)
            self.assertIn("자소서 금고", g)
            self.assertIn("참고 서재 → 비밀번호로 참고 글 받기", g)
            self.assertIn("따로 받은", g)
            self.assertIn("자료실 비밀번호", g)
            self.assertIn("계정 비밀번호를 입력하지 마세요", g)
            self.assertNotIn("도구 → 문체 고르기", g)

    def test_launchers_preserve_download_security_metadata(self):
        for script in (rel_manifest.mac_open_script(), rel_manifest.mac_stop_script()):
            self.assertNotIn("xattr", script)
            self.assertNotIn("com.apple.quarantine", script)

    def test_with_corpus_adds_notice_and_copies_synthetic_corpus(self):
        fake_corpus = self.base / "synth_corpus"
        (fake_corpus / "모범" / "정리").mkdir(parents=True)
        (fake_corpus / "분석").mkdir(parents=True)
        (fake_corpus / "참고서").mkdir(parents=True)
        (fake_corpus / "안내" / "스튜디오" / "cover").mkdir(parents=True)

        sample_essay = {
            "id": "SYN-001",
            "company": "한빛시스템",
            "year": 2026,
            "role_group": "데이터·AI",
            "role": "AI 엔지니어",
            "items": [{
                "q": "지원 동기를 작성해 주세요.",
                "a": "공정 이상 탐지 모델의 오탐을 줄이기 위해 센서 결측 구간을 재정비했고 현장 검증에서 재현율을 높였습니다. 이 경험을 바탕으로 데이터 기반 품질 개선을 이어 가고 싶습니다.",
            }],
        }
        (fake_corpus / "모범" / "정리" / "LK.jsonl").write_text(
            json.dumps(sample_essay, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (fake_corpus / "분석" / "통계.json").write_text('{"total": 1}\n', encoding="utf-8")
        (fake_corpus / "참고서" / "요약.md").write_text("# 참고서 요약\n", encoding="utf-8")
        (fake_corpus / "안내" / "스튜디오" / "cover" / "core.md").write_text("# 안내\n", encoding="utf-8")

        out = self.base / "out_corpus"
        web_info = rel_build.ensure_web_dist(root=ROOT, cache_dir=self.cache, allow_build=False)
        res = rel_build.build_target(
            "mac", out, root=ROOT, with_corpus=True, corpus_root=fake_corpus,
            cache_dir=self.cache, allow_download=False, web_info=web_info, make_archive=False,
        )
        bdir = res["bundle_dir"]
        notice = (bdir / rel_manifest.CORPUS_NOTICE_FILENAME).read_text(encoding="utf-8")
        self.assertIn("개인 학습", notice)
        self.assertIn("다시 나누", notice)
        self.assertTrue((bdir / "engine" / "모범" / "정리" / "LK.jsonl").is_file())
        self.assertTrue((bdir / "engine" / "분석" / "통계.json").is_file())
        self.assertTrue((bdir / "engine" / "참고서" / "요약.md").is_file())
        self.assertTrue((bdir / "engine" / "안내" / "스튜디오" / "cover" / "core.md").is_file())
        info = json.loads((bdir / rel_manifest.MANIFEST_FILENAME).read_text(encoding="utf-8"))
        self.assertTrue(info["with_corpus"])
        self.assertEqual(info["corpus_counts"]["모범/정리"], 1)

        # 빈 코퍼스 폴더에 --with-corpus 를 주면 멈춰야 한다
        empty_corpus = self.base / "empty_corpus"
        empty_corpus.mkdir()
        with self.assertRaises(rel_build.BuildError):
            rel_build.build_target(
                "mac", self.base / "out_empty", root=ROOT, with_corpus=True, corpus_root=empty_corpus,
                cache_dir=self.cache, allow_download=False, web_info=web_info, make_archive=False,
            )

    @unittest.skipIf(os.name == "nt", "Mac 의 열기 파일(bash)을 실제로 눌러 보는 시험")
    def test_launcher_lifecycle_duplicate_port_blocked_and_unwritable_vault(self):
        out = self.base / "out_run"
        web_info = rel_build.ensure_web_dist(root=ROOT, cache_dir=self.cache, allow_build=False)
        res = rel_build.build_target(
            "mac", out, root=ROOT, with_corpus=False, cache_dir=self.cache,
            allow_download=False, web_info=web_info, make_archive=False,
        )
        bdir = res["bundle_dir"]
        before = _listing(bdir)

        home = self.base / "가짜 홈"
        (home / "Documents").mkdir(parents=True)
        browser_log = self.base / "opened_url.txt"
        env = {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "TMPDIR": str(self.base / "tmp"),
            "PATH": "/usr/bin:/bin",
            "JASO_BROWSER_LOG": str(browser_log),
        }
        (self.base / "tmp").mkdir()
        port = _free_port()
        # 실행기 시험에서는 실제 공개 서버에 버전을 묻지 않는다.
        from release import upgrade
        from unittest.mock import patch
        with patch.dict(os.environ, env):
            prefs = upgrade.store(bdir / "engine")
            prefs.mkdir(parents=True, exist_ok=True)
            (prefs / "auto.json").write_text('{"enabled":false}', encoding="utf-8")

        # 1) 첫 실행: 열기 파일 실행 → 스튜디오 기동 · 금고 생성 · 묶음 폴더 무변경
        proc = subprocess.Popen(
            ["/bin/bash", str(bdir / rel_manifest.MAC_OPEN_FILENAME), "--port", str(port)],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        self.addCleanup(lambda: proc.poll() is None and (proc.terminate(), proc.wait(timeout=10)))
        self.assertTrue(_wait_health(port), "묶음 열기 파일로 스튜디오가 뜨지 않았다")

        end = time.time() + 10
        while time.time() < end and not browser_log.is_file():
            time.sleep(0.1)
        self.assertTrue(browser_log.is_file(), "브라우저 열기 기록이 없다")
        self.assertEqual(browser_log.read_text(encoding="utf-8"), "http://127.0.0.1:%d/" % port)

        vault_dir = home / "Documents" / vault.DEFAULT_NAME
        self.assertTrue(vault.is_vault(vault_dir))
        self.assertTrue((vault_dir / "career_db" / "career.db").is_file())
        self.assertTrue((vault_dir / ".studio_v3.pid").is_file())
        self.assertEqual(_listing(bdir), before, "묶음 폴더에 파일이 쓰였다")

        # 2) 이미 떠 있을 때 다시 열기 → 새 서버를 띄우지 않고 기존 주소를 연다
        browser_log.unlink()
        dup = subprocess.run(
            ["/bin/bash", str(bdir / rel_manifest.MAC_OPEN_FILENAME)],
            env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(dup.returncode, 0, dup.stdout + dup.stderr)
        self.assertIn("이미 켜져 있어요", dup.stdout)
        self.assertEqual(browser_log.read_text(encoding="utf-8"), "http://127.0.0.1:%d/" % port)

        # 3) 끄기 파일로 종료
        stop_res = subprocess.run(
            ["/bin/bash", str(bdir / rel_manifest.MAC_STOP_FILENAME)],
            env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(stop_res.returncode, 0, stop_res.stdout + stop_res.stderr)
        proc.wait(timeout=10)
        proc.stdout.close()
        self.assertFalse(_wait_health(port, timeout=0.6))
        self.assertFalse((vault_dir / ".studio_v3.pid").exists())
        self.assertEqual(_listing(bdir), before)

        # 4) 포트가 막혔을 때 오류 안내
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = blocker.getsockname()[1]
        self.addCleanup(blocker.close)
        blocked = subprocess.run(
            ["/bin/bash", str(bdir / rel_manifest.MAC_OPEN_FILENAME), "--port", str(busy_port)],
            env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("다른 프로그램이 쓰고 있어", blocked.stdout + blocked.stderr)

        # 5) 자료 폴더를 만들거나 쓸 수 없을 때 오류 안내
        if os.name != "nt" and os.geteuid() != 0:
            ro_home = self.base / "ro_home"
            ro_docs = ro_home / "Documents"
            ro_docs.mkdir(parents=True)
            os.chmod(ro_docs, 0o555)
            try:
                ro_env = dict(env, HOME=str(ro_home), XDG_CONFIG_HOME=str(self.base / "ro_cfg"))
                ro_res = subprocess.run(
                    ["/bin/bash", str(bdir / rel_manifest.MAC_OPEN_FILENAME), "--port", str(_free_port())],
                    env=ro_env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(ro_res.returncode, 1)
                self.assertIn("내 자료 폴더를 만들거나 열지 못했어요", ro_res.stdout + ro_res.stderr)
            finally:
                os.chmod(ro_docs, 0o755)


if __name__ == "__main__":
    unittest.main()
