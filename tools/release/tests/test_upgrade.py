"""인터넷·실제 금고 없이 갱신과 다음 실행을 검사한다."""
from email.message import Message
import hashlib
import io
import http.client
import socket
import time
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/release")]
import build
import upgrade as up
import make_update
import notes


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        home = self.folder / "home"
        home.mkdir()
        env = patch.dict(os.environ, {"HOME":str(home), "APPDATA":str(home), "XDG_CONFIG_HOME":str(home),
                                      "JASO_VAULT":"", "PYTHONDONTWRITEBYTECODE":"1", "JASO_STUDIO_BASE":""})
        env.start()
        self.addCleanup(env.stop)
        self.base = self.folder / "install" / "engine"
        (self.base.parent / "runtime").mkdir(parents=True)
        build.stage_engine(ROOT, self.base)
        (self.base / up.CHANNEL).write_text(json.dumps({"version":"0.0.1","repo":up.REPO}))
        self.meta = make_update.make_update(self.folder / "out")
        self.payload = (self.folder / "out/studio-engine.zip").read_bytes()

    def request(self, action, digest=None):
        return up.request(action, digest, root=self.base, base=self.base)

    def supply(self, name, limit):
        return json.dumps(self.meta).encode() if name.endswith(".json") else self.payload

    def test_offline_status_and_confirmed_install(self):
        marker = self.base / "모범/정리/LK.jsonl"
        marker.parent.mkdir(parents=True)
        marker.write_text("synthetic")
        with patch.object(up, "_bytes", side_effect=self.supply) as download:
            self.assertTrue(self.request("status")["enabled"])
            download.assert_not_called()
            check = self.request("check")
            self.assertTrue(check["available"])
            self.assertEqual(up.active_engine(self.base), self.base)
            with self.assertRaises(up.UpdateError):
                self.request("install", "invalid")
            self.assertEqual(self.request("install", check["digest"])["pending"], self.meta["version"])
        new = up.active_engine(self.base)
        self.assertNotEqual(new, self.base)
        self.assertFalse((new / "모범").exists())
        self.assertFalse((new / "career_db").exists())
        self.assertEqual(marker.read_text(), "synthetic")
        self.assertEqual(self.request("status")["pending"], self.meta["version"])
        # 진짜 실행기로 다음 판의 코드가 선택되는지 확인한다.
        result = subprocess.run([sys.executable, "-B", str(self.base / "tools/release/launch.py"), "--help"],
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr[-300:])
        (new / "tools/studio_v3/server.py").write_bytes(b"corrupt")
        self.assertEqual(up.active_engine(self.base), self.base)

    def test_wrong_digest_and_downgrade(self):
        with patch.object(up, "_bytes", side_effect=self.supply):
            self.payload += b"corrupt"
            with self.assertRaises(up.UpdateError):
                self.request("install", self.meta["sha256"])
            self.meta["version"] = "0.0.0"
            self.assertNotIn("available", self.request("check"))
            self.assertNotIn("pending", self.request("install", self.meta["sha256"]))
            self.assertEqual(up.active_engine(self.base), self.base)

    def test_invalid_member(self):
        for path in ("../evil.py", "tools/../x", "tools/C:/x", "tools/aux.txt", "career_db/career.db"):
            data = io.BytesIO()
            with zipfile.ZipFile(data,"w") as z:
                z.writestr(path,b"bad")
            blob = data.getvalue()
            with self.assertRaises(up.UpdateError):
                up._unpack(blob, self.folder / "out", dict(self.meta, size=len(blob), sha256=hashlib.sha256(blob).hexdigest()))
        self.assertFalse((self.folder / "evil.py").exists())

    def test_dev_checkout_does_not_download(self):
        with patch.object(up, "_bytes") as fetch:
            self.assertFalse(up.request("status",root=ROOT,base=ROOT)["enabled"])
            with self.assertRaises(up.UpdateError):
                up.request("check",root=ROOT,base=ROOT)
            fetch.assert_not_called()

    def test_versions(self):
        self.assertGreater(up.version("1.10.0"),up.version("1.9.9"))
        for bad in ("", "-1.0.0", "1.0.3/../", "x.y.z", None):
            with self.assertRaises(up.UpdateError):
                up.version(bad)

    def test_public_check_uses_only_the_fixed_url_without_aside_or_auth(self):
        from aside import run
        metadata = self.supply("studio.json", 4096)
        stream = self._response(metadata)
        with patch.object(run, "run_js", side_effect=AssertionError("browser called")), \
                patch.object(up.urllib.request, "build_opener") as build_client:
            client = build_client.return_value
            client.open.return_value = stream
            self.assertTrue(self.request("check")["available"])
            req = client.open.call_args.args[0]
            self.assertEqual(req.full_url, "https://github.com/AIKONG2024/career-studio/releases/latest/download/studio.json")
            self.assertEqual(req.get_method(), "GET")
            self.assertIsNone(req.data)
            self.assertEqual(set(k.lower() for k,v in req.header_items()), {"user-agent","accept"})
            self.assertFalse((self.base/"tools/release/update.js").exists())
            self.assertFalse(up.store(self.base).exists())

    def _response(self, data, mime="application/octet-stream", size=None):
        r = io.BytesIO(data)
        r.status = 200
        r.headers = Message()
        r.headers["Content-Type"] = mime
        if size is not None:
            r.headers["Content-Length"] = str(size)
        return r

    def test_only_trusted_github_redirects(self):
        redirect = up._ReleaseRedirect()
        req = up.urllib.request.Request(up._RELEASES+"latest/download/studio.json")
        for url in (up._RELEASES+"download/v0.2.2/studio.json",
                    "https://release-assets.githubusercontent.com/test"):
            self.assertEqual(redirect.redirect_request(req, None, 302, "", {}, url).full_url, url)
        for url in ("https://github.com/other/repo/releases/latest", "http://github.com/test",
                    "https://untrusted.invalid/test", "https://release-assets.githubusercontent.com.untrusted.invalid/test"):
            with self.assertRaises(up.UpdateError):
                redirect.redirect_request(req, None, 302, "", {}, url)
        with patch.object(up, "_read_release") as read:
            with self.assertRaises(up.UpdateError):
                up._bytes("https://untrusted.invalid", 4096)
            read.assert_not_called()

    def test_response_limits_and_truncation(self):
        with patch.object(up.urllib.request, "build_opener") as mock, patch.object(up.time,"sleep"):
            client = mock.return_value
            for response in (self._response(b"not a release","text/html"),
                             self._response(b"a",size=5000), self._response(b"a"*4097)):
                client.open.return_value = response
                with self.assertRaises(up.UpdateError):
                    self.request("check")
            client.open.side_effect = [self._response(b"short",size=77),
                                       self._response(self.supply("x.json",4096))]
            self.assertTrue(self.request("check")["available"])

    def test_retry_uses_same_asset_and_checks_integrity(self):
        with patch.object(up.time, "sleep"), patch.object(up, "_read_release",
                side_effect=[self.supply("x.json",4096), self.http_error(503), self.payload]) as read:
            self.assertEqual(self.request("install", self.meta["sha256"])["pending"],self.meta["version"])
            self.assertEqual(read.call_count,3)
            self.assertEqual(read.call_args_list[1],read.call_args_list[2])

    @staticmethod
    def http_error(status):
        return up.urllib.error.HTTPError("https://example.com/private-detail",status,"error",{},io.BytesIO())

    def test_retry_is_bounded_and_reports_the_stage(self):
        for error in (TimeoutError(),up.urllib.error.URLError(TimeoutError()),ConnectionResetError()):
            with patch.object(up.time, "sleep"), patch.object(up, "_read_release",side_effect=error) as read:
                with self.assertRaisesRegex(up.UpdateError, "버전 정보.*(시간|연결)"):
                    self.request("check")
                self.assertEqual(read.call_count,2)
                self.assertFalse(up.store(self.base).exists())

    def test_permanent_failures_do_not_retry_or_disclose_details(self):
        for error,reason in [(self.http_error(code),str(code)) for code in (401,403,404,429)] + [
                (up.urllib.error.URLError(up.ssl.SSLError("private-detail")),"인증서")]:
            with patch.object(up,"_read_release",side_effect=error) as read:
                with self.assertRaisesRegex(up.UpdateError,reason) as exc:
                    self.request("check")
                self.assertNotIn("private-detail",str(exc.exception))
                self.assertEqual(read.call_count,1)
                self.assertFalse(up.store(self.base).exists())


    def test_automatic_check_cached_and_opt_out(self):
        with patch.object(up, "_bytes", side_effect=self.supply) as fake:
            state = up.UpdateState(root=self.base, base=self.base)
            self.assertTrue(state.status()["auto"])
            state.start()
            deadline = time.monotonic() + 5
            while state.status()["busy"] and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(state.status()["available"])
            self.assertEqual(fake.call_args_list[0].args[0], "latest/download/studio.json")
            self.assertEqual(fake.call_count, 1)
            second = up.UpdateState(root=self.base, base=self.base)
            second.start()
            self.assertTrue(second.status()["available"])
            self.assertEqual(fake.call_count, 1)
            second.preference(False)
            disabled = up.UpdateState(root=self.base, base=self.base)
            disabled.start()
            self.assertFalse(disabled.status()["auto"])
            self.assertEqual(fake.call_count, 1)
            self.assertTrue(disabled.run("check", None)["available"])
            self.assertEqual(fake.call_count, 2)
            practice = up.UpdateState(root=self.base, base=self.base, practice=True)
            practice.start()
            self.assertFalse(practice.status()["enabled"])
            with self.assertRaises(up.UpdateError):
                practice.run("install", self.meta["sha256"])
            self.assertEqual(fake.call_count, 2)

    def test_change_note_comes_with_the_check_and_survives_reopening(self):
        self.meta["notes"] = "  글자를 고쳤어요.\n\n더 빨라졌어요.  "
        want = "글자를 고쳤어요. 더 빨라졌어요."
        with patch.object(up, "_bytes", side_effect=self.supply):
            state = up.UpdateState(root=self.base, base=self.base)
            self.assertEqual(state.run("check", None)["notes"], want)
            self.assertEqual(up.UpdateState(root=self.base, base=self.base).status()["notes"], want)

    def test_a_bad_change_note_is_dropped_and_the_update_still_works(self):
        for bad in (None, 3, ["글"], {"a": 1}, "", "   ", "가" * 201, "글\x00자", "거꾸로\u202e글", "\ud800"):
            with self.subTest(bad=repr(bad)[:20]):
                self.meta["notes"] = bad
                with patch.object(up, "_bytes", side_effect=self.supply):
                    found = self.request("check")
                self.assertTrue(found["available"])
                self.assertNotIn("notes", found)
        with patch.object(up, "_bytes", side_effect=self.supply):
            self.assertEqual(self.request("install", self.meta["sha256"])["pending"], self.meta["version"])

    def test_saved_check_result_is_cleaned_again(self):
        with patch.object(up, "_bytes", side_effect=self.supply):
            up.UpdateState(root=self.base, base=self.base).run("check", None)
        saved = up.store(self.base) / "auto.json"
        data = json.loads(saved.read_text(encoding="utf-8"))
        data["result"]["notes"] = ["손댄 값"]
        saved.write_text(json.dumps(data), encoding="utf-8")
        state = up.UpdateState(root=self.base, base=self.base).status()
        self.assertTrue(state["available"])
        self.assertNotIn("notes", state)

    def test_the_longest_change_note_still_fits_the_version_file(self):
        """버전 정보는 4096바이트까지만 읽는다(0.2.2~0.2.5 도). 보내는 쪽의 한도가 그 안이어야 한다."""
        self.meta["notes"] = "가" * notes.SHORT_LIMIT
        self.assertLessEqual(len(json.dumps(self.meta).encode()), 4096)

    def test_failed_auto_check_is_quiet_and_throttled(self):
        with patch.object(up, "_bytes", side_effect=up.UpdateError("offline")) as fake:
            state = up.UpdateState(root=self.base, base=self.base)
            state.start()
            deadline = time.monotonic() + 5
            while state.status()["busy"] and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertFalse(state.status()["busy"])
            self.assertNotIn("available", state.status())
            up.UpdateState(root=self.base, base=self.base).start()
            self.assertEqual(fake.call_count, 1)

    def test_corruption_can_be_reinstalled_and_rolls_back(self):
        with patch.object(up, "_bytes", side_effect=self.supply):
            self.request("install", self.meta["sha256"])
            new = up.active_engine(self.base)
            (new / "tools/studio_v3/server.py").write_text("corrupt")
            self.assertEqual(up.active_engine(self.base), self.base)
            self.assertEqual(self.request("install", self.meta["sha256"])["pending"], self.meta["version"])
            self.assertEqual(up.active_engine(self.base), new)
            self.assertTrue(up.rollback(self.base, self.meta["sha256"]))
            self.assertEqual(up.active_engine(self.base), self.base)

    def _http(self, port, path, body=None):
        # 받기는 새 판을 다른 프로세스에서 한 번 불러 보므로 몇 초 걸린다(부하가 높으면 더)
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        try:
            con.request("GET" if body is None else "POST", path,
                        None if body is None else json.dumps(body),
                        {"Content-Type": "application/json", "X-Jaso-Studio": "1"})
            res = con.getresponse()
            raw = res.read()
            return res.status, json.loads(raw) if path != "/" else raw
        finally:
            con.close()

    def _wait_status(self, port, version=None, timeout=90):
        # 깨진 판을 띄워 보고 이전 판을 다시 여는 데에는 서버를 세 번 띄운다. 느린 Windows에서 25초를 넘긴 적이 있다
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                status, data = self._http(port, "/api/v3/updates/status")
                if status == 200 and (version is None or data["version"] == version):
                    return data
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(.1)
        self.fail("synthetic server did not start")

    def _restart_fixture(self, broken=False, practice=False):
        # 자동 확인은 꺼 두고 두 파일을 합성 응답으로만 제공한다. 실 GitHub 호출 경로가 없다.
        up._write_json(up.store(self.base), "auto.json", {"enabled": False})
        if broken:
            data = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.payload)) as old, zipfile.ZipFile(data, "w") as out:
                for info in old.infolist():
                    payload = old.read(info.filename)
                    if info.filename == "tools/studio_v3/server.py":
                        payload += b"\nraise RuntimeError('synthetic startup failure')\n"
                    out.writestr(info, payload)
            self.payload = data.getvalue()
            self.meta.update(size=len(self.payload), sha256=hashlib.sha256(self.payload).hexdigest())
            # 깨진 판은 이제 받을 때 거절된다. 여기서는 그 검사가 없던 판이 이미 받아 둔 뒤를 본다
            with (self.base / "tools/release/upgrade.py").open("a") as f:
                f.write("\ndef _probe(engine):\n    pass\n")
        (self.folder / "metadata.json").write_text(json.dumps(self.meta))
        (self.folder / "package.zip").write_bytes(self.payload)
        with (self.base / "tools/release/upgrade.py").open("a") as f:
            f.write("\ndef _bytes(asset, limit):\n")
            f.write("    return Path(" + repr(str(self.folder / "metadata.json")) + ").read_bytes() if asset.endswith('.json') else Path(" + repr(str(self.folder / "package.zip")) + ").read_bytes()\n")

        root = self.folder / "vault"
        root.mkdir()
        (root / "금고.json").write_text(json.dumps({"kind": "jaso-vault"}))
        os.environ["JASO_VAULT"] = str(root)
        if practice:
            root = self.folder / "practice"
            root.mkdir()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        command = [sys.executable, "-B", str(self.base / "tools/release/launch.py"),
                   "--root", str(root), "--port", str(port), "--no-open"]
        log = (self.folder / "launcher.log").open("wb")
        self.addCleanup(log.close)
        child = subprocess.Popen(command, stdout=log, stderr=log)
        def stop():
            if child.poll() is None:
                subprocess.run(command[:3] + ["--root", str(root), "--stop"],
                               stdout=log, stderr=log, timeout=15)
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait(timeout=10)
        self.addCleanup(stop)
        return port, root

    def test_one_click_restart_and_same_vault_port(self):
        port, root = self._restart_fixture()
        initial = self._wait_status(port)
        self.assertEqual(initial["version"], "0.0.1")
        self.assertEqual(self._http(port, "/")[0], 200)
        tab = "a" * 32
        self.assertEqual(self._http(port, "/api/v3/updates/session", {"tab": tab})[0], 200)
        code, result = self._http(port, "/api/v3/updates/check", {})
        self.assertEqual(code, 200, result)
        code, result = self._http(port, "/api/v3/updates/install", {"digest": result["digest"]})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["pending"], self.meta["version"])
        marker = root / "synthetic.txt"
        marker.write_text("same vault")
        code, result = self._http(port, "/api/v3/updates/restart", {"tab": tab})
        self.assertEqual(code, 200, result)
        self.assertTrue(result["restart"], result)
        latest = self._wait_status(port, self.meta["version"])
        self.assertNotEqual(initial["instance"], latest["instance"])
        self.assertEqual(marker.read_text(), "same vault")
        self.assertTrue((root / "career_db/career.db").is_file())

    def test_multiple_tabs_defer(self):
        port, _ = self._restart_fixture()
        self._wait_status(port)
        for tab in ("a" * 32, "b" * 32):
            self.assertEqual(self._http(port, "/")[0], 200)
            self.assertEqual(self._http(port, "/api/v3/updates/session", {"tab": tab})[0], 200)
        code, result = self._http(port, "/api/v3/updates/install", {"digest": self.meta["sha256"]})
        self.assertEqual(code, 200, result)
        code, result = self._http(port, "/api/v3/updates/restart", {"tab": "a" * 32})
        self.assertEqual(code, 200)
        self.assertFalse(result["restart"])
        self.assertIn("다른 창", result["reason"])
        self.assertEqual(self._wait_status(port)["version"], "0.0.1")

    def test_practice_server_cannot_install(self):
        port, _ = self._restart_fixture(practice=True)
        self.assertFalse(self._wait_status(port)["enabled"])
        self.assertEqual(self._http(port, "/api/v3/updates/install", {"digest": self.meta["sha256"]})[0], 400)
        self.assertFalse(self._http(port, "/api/v3/updates/restart", {"tab": "a" * 32})[1]["restart"])

    def test_failed_start_reopens_previous_engine(self):
        port, _ = self._restart_fixture(broken=True)
        initial = self._wait_status(port)
        self._http(port, "/")
        tab = "a" * 32
        self._http(port, "/api/v3/updates/session", {"tab": tab})
        self.assertEqual(self._http(port, "/api/v3/updates/install", {"digest": self.meta["sha256"]})[0], 200)
        code, result = self._http(port, "/api/v3/updates/restart", {"tab": tab})
        self.assertTrue(result["restart"], result)
        latest = self._wait_status(port, "0.0.1")
        self.assertNotEqual(initial["instance"], latest["instance"])
        self.assertEqual(latest["failed"], self.meta["version"])


    def test_running_ai_backup_and_other_requests_defer(self):
        sys.path.insert(0, str(ROOT / "tools/studio_v3"))
        self.addCleanup(lambda: sys.path.remove(str(ROOT / "tools/studio_v3")))
        from studio_v3 import server
        root = self.folder / "practice"
        root.mkdir()
        srv = server.StudioV3Server(port=0, root=root, practice=True)
        self.addCleanup(srv.server_close)
        with patch.object(up, "_bytes", side_effect=self.supply):
            self.request("install", self.meta["sha256"])
        srv.updates = up.UpdateState(root=self.base, base=self.base)
        srv.restart_allowed = True
        srv.update_pages = 1
        srv.update_tabs = {"a" * 32}
        srv.update_requests = 1
        tab = "a" * 32
        import style_pack
        for phase in style_pack.ACTIVE_PHASES:
            with patch.object(style_pack, "status", return_value={"phase": phase}):
                self.assertIn("문체 예시", srv.prepare_update_restart(tab)["reason"])
        with patch.object(server.v3_ai.RUNS, "active_count", return_value=1):
            self.assertIn("AI", srv.prepare_update_restart(tab)["reason"])
        srv.update_requests = 2
        self.assertIn("다른 요청", srv.prepare_update_restart(tab)["reason"])
        srv.update_requests = 1
        srv.backup.lock.acquire()
        try:
            self.assertIn("백업", srv.prepare_update_restart(tab)["reason"])
        finally:
            srv.backup.lock.release()
        self.assertIsNone(srv.restart_target)

    def test_browser_guard_blocks_unsaved_states(self):
        web = ROOT / "tools/studio_v3/web"
        if not (web / "node_modules/typescript").is_dir():
            self.skipTest("화면 부품을 깔지 않은 폴더예요(tools/studio_v3/web 에서 npm ci)")
        code = r"""
const ts = require('./node_modules/typescript');
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync('src/components/StudioUpdate.tsx', 'utf8');
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.ReactJSX}}).outputText;
let active = '', dialog = false, draft = false, saving = false;
const module = {exports:{}};
const guard = Object.fromEntries(['anyConflicted','anyDirty','anyFailed','anyProposalEdit','anyStreaming'].map(key => [key, () => key === active]));
let place = '';
vm.runInNewContext(js, {
  exports:module.exports,
  require: name => name.endsWith('saveGuard') ? {...guard, unsentPlace: () => place} : {},
  document:{
    querySelector: selector => selector.includes('data-save-status') ? saving : dialog,
    querySelectorAll: () => [{value:draft ? 'synthetic draft' : ''}]
  }
});
const blocker = module.exports.restartBlocker;
assert.strictEqual(blocker(), '');
for (const key of Object.keys(guard)) {
  active = key;
  assert.ok(blocker(), key);
}
active = '';
saving = true;
assert.ok(blocker());
saving = false;
dialog = true;
assert.ok(blocker());
dialog = false;
draft = true;
assert.ok(blocker());
draft = false;
assert.strictEqual(blocker(), '');
active = 'anyDirty';
place = '새로 등록하는 칸';
assert.ok(blocker().includes(place));   // 보이지 않는 칸에 남은 글은 어디인지 알린다
"""
        result = subprocess.run(["node", "-e", code], cwd=web, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


    def test_rollback_to_engine_selected_through_legacy_base(self):
        # 0.2.3 실행기의 runpy 계약: 원본은 유지하고 next.json이 가리키는 판을 연다.
        data = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.payload)) as old, zipfile.ZipFile(data, "w") as out:
            for info in old.infolist():
                content = old.read(info.filename)
                if info.filename == up.CHANNEL:
                    content = json.dumps({"version": "0.0.2", "repo": up.REPO}).encode()
                out.writestr(info, content)
        first = data.getvalue()
        first_meta = dict(self.meta, version="0.0.2", size=len(first), sha256=hashlib.sha256(first).hexdigest())
        with patch.object(up, "_bytes", side_effect=lambda asset, limit: json.dumps(first_meta).encode() if asset.endswith(".json") else first):
            self.request("install", first_meta["sha256"])
        prior = up.active_engine(self.base)
        proc = subprocess.run([sys.executable, "-B", str(self.base / "tools/release/launch.py"), "--help"],
                              capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with patch.object(up, "_bytes", side_effect=self.supply):
            result = up.request("install", self.meta["sha256"], root=prior, base=self.base)
        self.assertEqual(result["pending"], self.meta["version"])
        new = up.active_engine(self.base)
        self.assertNotEqual(new, prior)
        (new / "tools/studio_v3/server.py").write_text("bad")
        self.assertEqual(up.active_engine(self.base), prior)
