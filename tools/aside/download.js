// 공개된 파일(PDF 등)을 그대로 받는다. ARGS = { url }
// 20MB까지만 받는다. 로그인이나 결제가 필요한 파일에는 쓰지 않는다.
let resD_;
try {
  const rD_ = await fetch(ARGS.url, { credentials: 'omit' });
  const bufD_ = Buffer.from(await rD_.arrayBuffer());
  const okD_ = rD_.ok && bufD_.length <= 20 * 1024 * 1024;
  resD_ = {
    status: rD_.status,
    finalUrl: rD_.url || ARGS.url,
    contentType: rD_.headers.get('content-type') || '',
    size: bufD_.length,
    b64: okD_ ? bufD_.toString('base64') : '',
    note: okD_ ? '' : (rD_.ok ? 'too_large' : 'http_error'),
  };
} catch (eD_) {
  resD_ = { status: 0, size: 0, b64: '', note: 'fetch_error: ' + eD_.message };
}
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(resD_) + '<<<ASIDE_JSON_END>>>');
