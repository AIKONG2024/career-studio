"""인터넷·실제 금고 없이 갱신과 다음 실행을 검사한다."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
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

    def test_transient_failure_retries_and_uses_the_release_tag(self):
        from aside import run
        for first in ({"ok":False,"error":"timeout"}, {"ok":False,"error":"network"},
                      {"ok":False,"error":"http","status":503}, subprocess.TimeoutExpired("aside", 90)):
            with self.subTest(first=first), patch.object(run, "find_aside", return_value="aside"), \
                    patch.object(run,"run_js",side_effect=[first, {"ok":True,"data":base64.b64encode(self.supply("studio.json",4096)).decode()}]) as read, \
                    patch("time.sleep"):
                self.assertTrue(self.request("check")["available"])
                self.assertEqual(read.call_count,2)
                self.assertFalse(read.call_args_list[0].args[1].get("resolveTag"))
                self.assertTrue(read.call_args_list[1].args[1]["resolveTag"])
                self.assertFalse(up.store(self.base).exists())

    def test_download_retries_only_transient_failures_and_keeps_digest(self):
        from aside import run
        def ok(blob):
            return {"ok":True,"data":base64.b64encode(blob).decode()}
        with patch.object(run,"find_aside",return_value="aside"), patch("time.sleep"), \
                patch.object(run,"run_js",side_effect=[ok(self.supply("x.json",4096)),
                    {"ok":False,"error":"http","status":502},ok(self.payload)]) as read:
            self.assertEqual(self.request("install",self.meta["sha256"])["pending"],self.meta["version"])
            self.assertEqual(read.call_count,3)
            self.assertEqual(read.call_args_list[-1].args[1]["url"],read.call_args_list[-2].args[1]["url"])
            self.assertFalse(read.call_args.args[1].get("resolveTag"))

    def test_permanent_failures_do_not_retry_or_disclose_details(self):
        from aside import run
        for first,reason in [({"error":"http","status":403},"403"),({"error":"http","status":404},"404"),
                             ({"error":"http","status":429},"429"),({"error":"login"},"로그인"),
                             ({"error":"size"},"크기"),({"error":"origin"},"주소"),
                             ({"ok":True,"data":"%%%"},"손상"),
                             (RuntimeError("private-detail"),"Aside")]:
            with self.subTest(first=first), patch.object(run,"find_aside",return_value="aside"), \
                    patch.object(run,"run_js",side_effect=[first]) as read:
                with self.assertRaisesRegex(up.UpdateError,reason) as exc:
                    self.request("check")
                self.assertNotIn("private-detail",str(exc.exception))
                self.assertEqual(read.call_count,1)
                self.assertFalse(up.store(self.base).exists())

    def test_retry_is_bounded_and_reports_the_stage(self):
        from aside import run
        with patch.object(run,"find_aside",return_value="aside"), patch("time.sleep"), \
                patch.object(run,"run_js",return_value={"error":"timeout"}) as read:
            with self.assertRaisesRegex(up.UpdateError, "버전 정보.*시간"):
                self.request("check")
            self.assertEqual(read.call_count,2)
            self.assertFalse(up.store(self.base).exists())

    @unittest.skipUnless(shutil.which("node"), "JS 응답 분류 시험에 Node가 필요하다")
    def test_aside_response_classification(self):
        # Aside의 GET과 탭을 흉내 내 실제 update.js를 실행한다. 바깥 연결은 없다.
        script = (ROOT / "tools/release/update.js").read_text()
        program = r"""
const assert = require('node:assert/strict')
const run = new (Object.getPrototypeOf(async () => {}).constructor)(
  'ARGS', 'fetch', 'openTab', 'closeTab', 'console', require('fs').readFileSync(0, 'utf8'))
const base = 'https://github.com/AIKONG2024/career-studio/releases/'
async function probe(response, resolveTag=false, pageURL=base+'tag/v1.2.3') {
  let result, closed = 0
  await run({url:base+'latest/download/studio.json', limit:80, resolveTag},
    async url => {
      assert.equal(url,base+(resolveTag?'download/v1.2.3':'latest/download')+'/studio.json')
      if (response instanceof Error) throw response
      return {url,ok:true,headers:new Map(),arrayBuffer:async()=>Buffer.from('ok'),...response}
    },
    async url => {
      assert.equal(url,base+'latest')
      return {url:async()=>pageURL,locator:()=>({waitFor:async()=>{}})}
    }, async()=>{closed++}, {log:value=>{result=JSON.parse(value.split('>>>')[1].split('<<<')[0])}})
  assert.equal(closed,resolveTag?1:0)
  return result
}
;(async()=>{
  assert.deepEqual(await probe({ok:false,status:503}),{error:'http',status:503})
  assert.equal((await probe(new Error('net::ERR_TIMED_OUT'))).error,'timeout')
  assert.equal((await probe(new Error('connection reset'))).error,'network')
  assert.equal((await probe({url:'https://github.com/login'})).error,'login')
  assert.equal((await probe({url:'https://untrusted.invalid'})).error,'origin')
  assert.equal((await probe({headers:new Map([['content-length','81']])})).error,'size')
  assert.equal((await probe({},true,'https://github.com/other/tag/v1.2.3')).error,'tag')
  assert.deepEqual(await probe({},true),{ok:true,data:'b2s='})
})().catch(err=>{console.error(err);process.exitCode=1})
"""
        subprocess.run(["node", "-e", program], input=script, text=True, check=True, timeout=10)
