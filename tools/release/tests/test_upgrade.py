"""인터넷·실제 금고 없이 갱신과 다음 실행을 검사한다."""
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
