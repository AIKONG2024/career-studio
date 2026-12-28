"""공개 페이지 한 개를 임시 Playwright 컨텍스트에서 읽는다.

사용자가 준 주소는 표준 입력으로만 받고 코드로 해석하지 않는다.
본문을 읽는 코드는 기존 Aside 스크립트를 두 환경에서 공유한다. 검색은 하지 않는다(Google 이 보안 확인으로 막았다).
"""
from pathlib import Path

ASIDE = Path(__file__).resolve().parents[1] / "aside"

_BOOT = r"""
const fs = require('node:fs');
const path = require('node:path');
const dns = require('node:dns').promises;
const net = require('node:net');
const {chromium} = require('./package');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const ARGS = input.args;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let browser, profile;
const blocked = new net.BlockList();
for (const [address, bits] of [['0.0.0.0',8],['10.0.0.0',8],['100.64.0.0',10],
    ['127.0.0.0',8],['169.254.0.0',16],['172.16.0.0',12],['192.168.0.0',16],
    ['192.0.0.0',24],['198.18.0.0',15],['224.0.0.0',3]]) blocked.addSubnet(address,bits);
for (const [address,bits] of [['::',96],['64:ff9b:1::',48],['fc00::',7],['fe80::',10],['ff00::',8]])
  blocked.addSubnet(address,bits,'ipv6');
// NAT64(64:ff9b::/96, RFC 6052)는 끝 32비트가 진짜 IPv4 다. 파이썬 쪽(exp_fetch._bad_ip)과 같이 풀어서 다시 본다.
function isBlocked(address, family) {
  if (family !== 6) return blocked.check(address, 'ipv4');
  const text = new URL(`http://[${address.split('%')[0]}]/`).hostname.slice(1,-1);
  const [head, tail] = text.split('::');
  const left = head ? head.split(':') : [], right = tail ? tail.split(':') : [];
  const g = (tail === undefined ? left : [...left, ...Array(8-left.length-right.length).fill('0'), ...right])
    .map(part => parseInt(part,16));
  if (g[0] === 0x64 && g[1] === 0xff9b && g.slice(2,6).every(part => part === 0))
    return blocked.check([g[6]>>8, g[6]&255, g[7]>>8, g[7]&255].join('.'), 'ipv4');
  return blocked.check(address, 'ipv6');
}
const hosts = new Map();
async function isPublic(raw) {
  const u = new URL(raw);
  if (!['https:', 'http:'].includes(u.protocol) || u.username || u.password) return false;
  const host = u.hostname.replace(/^\[|\]$/g,'').replace(/\.$/,'');
  if (!host || /(^|\.)(localhost|local)$/i.test(host)) return false;
  if (!hosts.has(host)) hosts.set(host, dns.lookup(host,{all:true}).then(ips =>
    ips.length > 0 && ips.every(ip => !isBlocked(ip.address, ip.family))
  ).catch(()=>false));
  return hosts.get(host);
}
async function guard(request, route) {
  try {
    if (!await isPublic(request.url()) ||
        request.isNavigationRequest() && !['GET','HEAD'].includes(request.method()))
      return await route.abort();
    if (request.isNavigationRequest()) {
      const response = await route.fetch({maxRedirects:0,timeout:18000});
      const location = response.headers().location;
      if (location && !await isPublic(new URL(location,request.url()).href)) return await route.abort();
      return await route.fulfill({response});
    }
    return await route.continue();
  } catch (_) { await route.abort().catch(()=>{}); }
}
async function preparePosting(page) {
  // 공고 본문을 펼치는 단추만, 폼 제출·지원하기·로그인·외부 이동은 누르지 않는다.
  await page.evaluate(() => {
    const bottom = Math.min(document.documentElement.scrollHeight, 6000);
    window.scrollTo(0,bottom);
    for(const el of document.querySelectorAll('button,details>summary')) {
      if (!el.getClientRects().length || el.closest('form,a,[role=link]') ||
          el.disabled || el.hasAttribute('form') || el.getAttribute('aria-expanded')==='true' ||
          el.closest('details[open]')) continue;
      if (/^(?:채용|공고|모집|직무|상세)\s*(?:공고|내용|정보|요강)?\s*(?:자세히\s*보기|상세\s*보기|더\s*보기|펼치기)$/.test(el.innerText.trim())) {
        el.click();
        break;
      }
    }
  });
}
async function openTab(url) {
  if (!await isPublic(url)) throw Error('blocked');
  // Windows 임시 경로의 짧은 이름을 풀고, 이번 페이지에서만 쓸 빈 폴더를 명시한다.
  profile = fs.mkdtempSync(path.join(fs.realpathSync.native(__dirname), 'profile-'));
  const context = browser = await chromium.launchPersistentContext(profile, {
    executablePath:input.executable,headless:true,chromiumSandbox:true,
    locale:'ko-KR',acceptDownloads:false,serviceWorkers:'block',
    timeout:22000, args:['--disable-background-networking','--disable-sync','--no-first-run']});
  await context.route('**/*', route => guard(route.request(),route));
  await context.routeWebSocket('**/*', ws => ws.close());
  const page = context.pages()[0] || await context.newPage();
  context.on('page', p => { if(p!==page) p.close().catch(()=>{}); });
  const response = await page.goto(url,{waitUntil:'domcontentloaded',timeout:23000});
  if (!response || [401,403,429].includes(response.status()) || !await isPublic(page.url()))
    throw Error('blocked');
  if (ARGS.posting) {
    await page.waitForFunction(() => document.body &&
      (document.querySelector('button,details,iframe') || document.body.innerText.length>=250),
      undefined,{timeout:2500}).catch(()=>{});
    await preparePosting(page);
  }
  return page;
}
const closeTab = page => page.close().catch(()=>{});
async function run() {
"""
_END = r"""
}
const timer = setTimeout(() => {process.exitCode=2; browser?.close().catch(()=>{});}, 54000);
run().catch(() => {process.exitCode=2;}).finally(async () => {
  clearTimeout(timer);
  // 읽은 글은 이미 내보냈다. 닫기가 몇 초씩 걸려 다음 읽기가 밀리므로 잠깐만 기다린다.
  // 덜 닫힌 브라우저는 node 가 끝날 때 Playwright 가 끄고, 남은 프로필은 부른 쪽이 임시 폴더째 지운다
  if(browser) await Promise.race([browser.close().catch(()=>{}), new Promise(r => setTimeout(r, 500))]);
  if(profile) { try { fs.rmSync(profile,{recursive:true,force:true,maxRetries:8,retryDelay:150}); } catch (_) {} }
  process.stdout.write('', () => process.exit(process.exitCode || 0));
});
"""


def script(action):
    if action != "fetch":
        raise ValueError("지원하지 않는 브라우저 동작이에요.")
    return _BOOT + (ASIDE / (action + ".js")).read_text(encoding="utf-8") + _END
