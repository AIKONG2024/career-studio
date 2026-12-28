// 검색 결과 수집. ARGS = { q, engine: 'google'|'naver', start, studio }
// 새 탭을 열어 결과만 읽고 닫는다(Aside에 googleSearch 전역이 없어 결과 화면을 직접 읽는다).
const urlS_ = ARGS.engine === 'naver'
  ? 'https://search.naver.com/search.naver?query=' + encodeURIComponent(ARGS.q) + (ARGS.start ? '&start=' + (ARGS.start + 1) : '')
  : 'https://www.google.com/search?q=' + encodeURIComponent(ARGS.q) + '&hl=ko' + (ARGS.start ? '&start=' + ARGS.start : '');
const tabS_ = await openTab(urlS_);
let resS_;
try {
  resS_ = await tabS_.evaluate(({engine, maxText, studio}) => {
    const out = [];
    const seen = new Set();
    const studioRows = new Map();
    const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
    const push = (title, href, snippet) => {
      if (!href || !/^https?:/.test(href) || seen.has(href)) return;
      seen.add(href);
      out.push({ title: clean(title), url: href, snippet: clean(snippet).slice(0, 500) });
    };
    const webUrl = (raw) => {
      if (!/^https?:\/\//i.test(raw || '') || /[\s\\]/.test(raw)) return null;
      try {
        const u = new URL(raw);
        return u.username || u.password ? null : u;
      } catch (_) { return null; }
    };
    const google = (u) => /^(?:www\.)?google\.(?:com|co\.kr)$/.test(u.hostname.replace(/\.$/, ''));
    const direct = (raw) => {
      let u = webUrl(raw);
      if (u && google(u) && u.pathname === '/url') {
        const targets = [...u.searchParams.getAll('q'), ...u.searchParams.getAll('url')];
        u = targets.length === 1 ? webUrl(targets[0]) : null;
      }
      return u && !google(u) ? u : null;
    };
    const host = (u) => u.hostname.replace(/^www\.|\.$/g, '');
    const citation = (a, block) => {
      const shown = (root) => [...root.querySelectorAll('cite')].filter(el => el.getClientRects().length)
        .map(el => clean(el.innerText).split(/\s*[›»>→]\s*/, 1)[0]).filter(Boolean);
      let cites = shown(a);
      if (!cites.length && block?.querySelectorAll('a h3').length === 1) cites = shown(block);
      return cites.every(cite => cite === cites[0]) ? cites[0] || '' : '';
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
        if (!studio) {
          push(h.innerText, a.href, block ? block.innerText : '');
          return;
        }
        const shown = citation(a, a.closest('div.MjjYud, div.g') || block);
        const source = webUrl(/^https?:\/\//i.test(shown) ? shown : 'https://' + shown);
        const shownHost = source && !source.port && !google(source) &&
          /^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*\.?$/.test(source.hostname) ? source : null;
        // 표시된 출처가 있으면 그 호스트와 맞는 구체적인 주소만 문서 링크로 삼는다.
        // 소스명이나 생략된 경로를 주소로 짐작하지 않는다.
        const visiblePage = /^https?:\/\//i.test(shown) && shownHost &&
          shownHost.pathname !== '/' && !/…|\.{2,}/.test(shown) ? shown : '';
        const target = [a.href, a.getAttribute('data-href'), a.getAttribute('data-url'), visiblePage]
          .map(direct).find(u => u && (!shownHost || host(u) === host(shownHost)));
        const url = target?.href || '';
        const site_url = shownHost ? shownHost.origin + '/' : '';
        const key = url || site_url;
        if (!key) return;
        const row = {title: clean(h.innerText), url, snippet: clean(block?.innerText).slice(0, 500), site_url};
        const index = studioRows.get(key);
        if (index === undefined) {
          studioRows.set(key, out.length);
          out.push(row);
        } else if (url && !out[index].url) {
          out[index] = row;
        }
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
  }, {engine: ARGS.engine, maxText: ARGS.maxText || 100000, studio: !!ARGS.studio});
} finally {
  await closeTab(tabS_);
}
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(resS_) + '<<<ASIDE_JSON_END>>>');
