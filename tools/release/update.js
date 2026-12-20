// Aside의 GitHub 로그인으로 고정된 비공개 배포 파일만 읽는다. 쿠키를 밖으로 내보내지 않는다.
let result
try {
  const res = await fetch(ARGS.url)
  const last = new URL(res.url || ARGS.url)
  const trusted = last.protocol === 'https:' &&
    (last.hostname === 'github.com' || last.hostname.endsWith('.githubusercontent.com'))
  if (!trusted || !res.ok || Number(res.headers.get('content-length')) > ARGS.limit) {
    result = {ok: false}
  } else {
    const body = Buffer.from(await res.arrayBuffer())
    result = body.length <= ARGS.limit ? {ok: true, data: body.toString('base64')} : {ok: false}
  }
} catch { result = {ok: false} }
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(result) + '<<<ASIDE_JSON_END>>>')
