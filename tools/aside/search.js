// 검색 결과 수집. ARGS = { q, engine: 'google'|'naver', start }
// 새 탭을 열어 결과만 읽고 닫는다(Aside에 googleSearch 전역이 없어 결과 화면을 직접 읽는다).
const urlS_ = ARGS.engine === 'naver'
  ? 'https://search.naver.com/search.naver?query=' + encodeURIComponent(ARGS.q) + (ARGS.start ? '&start=' + (ARGS.start + 1) : '')
  : 'https://www.google.com/search?q=' + encodeURIComponent(ARGS.q) + '&hl=ko' + (ARGS.start ? '&start=' + ARGS.start : '');
const tabS_ = await openTab(urlS_);
let resS_;
try {
  resS_ = await tabS_.evaluate(({engine, maxText}) => {
    const out = [];
    const seen = new Set();
    const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
    const push = (title, href, snippet) => {
      if (!href || !/^https?:/.test(href) || seen.has(href)) return;
      seen.add(href);
      out.push({ title: clean(title), url: href, snippet: clean(snippet).slice(0, 500) });
    };
    if (engine === 'naver') {
      document.querySelectorAll('a[href]').forEach((a) => {
        const href = a.href;
        if (/^https?:\/\/(search|help|nid|ad|adcr|m\.search|mkt|keep|map|shopping|terms|policy)\.naver\.com/.test(href)) return;
        if (/naver\.com\/(search\.naver|nidlogin)/.test(href)) return;
        const t = clean(a.innerText);
        if (t.length < 10) return;
        const block = a.closest('li, div.total_wrap, div.api_subject_bx, section') || a.parentElement;
        push(t, href, block ? block.innerText : '');
      });
    } else {
      document.querySelectorAll('a h3').forEach((h) => {
        const a = h.closest('a');
        if (!a) return;
        const block = a.closest('div.MjjYud, div.g, div[data-hveid]') || a.parentElement;
        push(h.innerText, a.href, block ? block.innerText : '');
      });
    }
    // 네이버는 맨 위 줄에 로그인한 아이디가 보일 수 있어 결과 영역의 글자만 남긴다.
    const area = engine === 'naver' ? (document.querySelector('#main_pack') || document.querySelector('#container')) : null;
    const node = area || document.body || document.documentElement;
    const rawText = (node && typeof node.innerText === 'string') ? node.innerText : '';
    const limit = (typeof maxText === 'number' && maxText > 0) ? maxText : 100000;
    return {
      url: location.href,
      title: document.title,
      results: out,
      text: rawText.slice(0, limit),
      text_length: rawText.length,
      truncated: rawText.length > limit,
    };
  }, {engine: ARGS.engine, maxText: ARGS.maxText || 100000});
} finally {
  await closeTab(tabS_);
}
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(resS_) + '<<<ASIDE_JSON_END>>>');
