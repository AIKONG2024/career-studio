"""인터넷·실제 금고 없이 갱신과 다음 실행을 검사한다."""
from email.message import Message
import hashlib
import io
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
