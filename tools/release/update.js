// 첫 확인은 바로 받는다. 일시 오류 뒤에는 새 탭에서 최신 태그를 확인하고 그 판의 고정 주소로 받는다.
const isLogin = url => url.hostname === 'github.com' && /^\/(?:login|session|sessions)(?:\/|$)/.test(url.pathname)

async function latestAsset() {
  const releases = new URL('../../', ARGS.url)
  const tab = await openTab(releases.href + "latest", { waitUntil: 'domcontentloaded' })
  try {
    const pageURL = new URL(await tab.url())
    if (isLogin(pageURL)) return { error: 'login' }
    const prefix = new URL('tag/', releases).href
    const version = pageURL.href.slice(prefix.length)
    if (!pageURL.href.startsWith(prefix) || !/^v\d+\.\d+\.\d+$/.test(version)) return { error: 'tag' }
    const asset = new URL('download/' + version + '/studio.json', releases)
    const link = tab.locator('a[href="' + asset.pathname + '"]')
    await link.waitFor({ state: 'attached', timeout: 10000 })
    return { url: asset.href }
  } finally {
    await closeTab(tab)
  }
}

async function download() {
  const source = ARGS.resolveTag ? await latestAsset() : { url: ARGS.url }
  if (source.error) return source
  const res = await fetch(source.url)
  const last = new URL(res.url || source.url)
  if (last.protocol !== 'https:' ||
      (last.hostname !== 'github.com' && !last.hostname.endsWith('.githubusercontent.com'))) {
    return { error: 'origin' }
  }
  if (isLogin(last)) return { error: 'login' }
  if (!res.ok) return { error: 'http', status: res.status }
  if (/text\/html/i.test(res.headers.get('content-type') || '')) return { error: 'corrupt' }
  if (Number(res.headers.get('content-length')) > ARGS.limit) return { error: 'size' }
  const body = Buffer.from(await res.arrayBuffer())
  if (!body.length || body.length > ARGS.limit) return { error: 'size' }
  return { ok: true, data: body.toString('base64') }
}

let result
try {
  result = await download()
} catch (err) {
  const timeout = /timeout|timed[ _-]?out|abort/i.test(String(err))
  result = { error: timeout ? 'timeout' : 'network' }
}
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(result) + '<<<ASIDE_JSON_END>>>')
