// 한 페이지의 원문을 받아 온다. ARGS = { url, waitMs, links, selector }
// 새 탭을 열어 본문 글자(innerText + 동일 출처 iframe)와 구조화 메타데이터를 읽고 닫는다.
const tabF_ = await openTab(ARGS.url);
let resF_;
try {
  // 접속 확인 화면("잠시만 기다리십시오" 등)이면 넘어갈 때까지 조금 기다린다.
  for (let i_ = 0; i_ < 6; i_++) {
    let t_ = '';
    try { t_ = await tabF_.title(); } catch (_) { await sleep(1200); continue; }
    if (!/잠시만 기다리|Just a moment|Checking your browser|Attention Required/i.test(t_)) break;
    await sleep(2500);
  }
  if (ARGS.waitMs) await sleep(ARGS.waitMs);

  // 클라이언트 리다이렉트·SPA 지연 렌더링·동일 출처 iframe에 대비해 최대 3회 안전 평가한다.
  for (let try_ = 0; try_ < 3; try_++) {
    try {
      resF_ = await tabF_.evaluate((a) => {
        const found = a.selector ? document.querySelector(a.selector) : null;
        // body가 없는 화면(프레임으로만 된 옛 화면)도 있어 html까지 내려간다.
        const root = found || document.body || document.documentElement;
        const readText = (el) => {
          if (!el) return '';
          const it = typeof el.innerText === 'string' ? el.innerText.trim() : '';
          if (it) return it;
          const tc = typeof el.textContent === 'string' ? el.textContent.replace(/\s+/g, ' ').trim() : '';
          return tc;
        };
        let text = readText(root);

        // 동일 출처 iframe/frame 안의 공고 본문도 함께 수집 (교차 출처는 무시)
        try {
          const frameChunks = [];
          document.querySelectorAll('iframe, frame').forEach((fr) => {
            try {
              const fd = fr.contentDocument || (fr.contentWindow && fr.contentWindow.document);
              if (!fd) return;
              const ft = readText(fd.body || fd.documentElement);
              if (ft && ft.length >= 60 && !text.includes(ft.slice(0, 60))) {
                frameChunks.push(ft);
              }
            } catch (_) {}
          });
          if (frameChunks.length > 0) {
            text = text ? (text + '\n\n' + frameChunks.join('\n\n')) : frameChunks.join('\n\n');
          }
        } catch (_) {}

        const links = [];
        if (a.links && root) {
          try {
            const seen = new Set();
            root.querySelectorAll('a[href]').forEach((el) => {
              const href = el.href;
              if (!/^https?:/.test(href) || seen.has(href)) return;
              seen.add(href);
              links.push({ text: String(el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 160), url: href });
            });
          } catch (_) {}
        }

        // 채용 공고 등 페이지의 구조화 메타데이터(JSON-LD JobPosting, OG 태그, 주요 제목, 푸터 법인명) — 오류 시 무시
        let meta = {};
        try {
          const getMeta = (sel) => {
            const el = document.querySelector(sel);
            return el ? String(el.getAttribute('content') || '').replace(/\s+/g, ' ').trim().slice(0, 200) : '';
          };
          const headings = [];
          const seenH = new Set();
          document.querySelectorAll('h1, h2, h3').forEach((el) => {
            if (headings.length >= 8) return;
            const t = String(el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            if (t.length >= 2 && t.length <= 120 && !seenH.has(t)) {
              seenH.add(t);
              headings.push(t);
            }
          });
          let jobPosting = null;
          const findJP = (node) => {
            if (!node || jobPosting) return;
            if (Array.isArray(node)) { node.forEach(findJP); return; }
            if (typeof node !== 'object') return;
            const tp = node['@type'];
            const isJP = tp === 'JobPosting' || (Array.isArray(tp) && tp.includes('JobPosting'));
            if (isJP) {
              const org = node.hiringOrganization;
              const orgName = typeof org === 'string' ? org : (org && typeof org === 'object' ? (org.name || '') : '');
              jobPosting = {
                company: String(orgName || '').trim().slice(0, 100),
                title: String(node.title || '').trim().slice(0, 160),
                validThrough: String(node.validThrough || '').trim().slice(0, 40),
              };
              return;
            }
            if (node['@graph']) findJP(node['@graph']);
          };
          document.querySelectorAll('script[type="application/ld+json"]').forEach((s) => {
            if (jobPosting) return;
            try { findJP(JSON.parse(s.textContent || '')); } catch (_) {}
          });
          let footerOrg = '';
          const fEl = document.querySelector('footer, .footer, #footer');
          if (fEl) {
            const ft = String(fEl.innerText || fEl.textContent || '').replace(/\s+/g, ' ').trim();
            if (ft) footerOrg = ft.slice(0, 260);
          }
          meta = {
            og_site_name: getMeta('meta[property="og:site_name"]') || getMeta('meta[name="application-name"]'),
            og_title: getMeta('meta[property="og:title"]') || getMeta('meta[name="twitter:title"]'),
            headings,
            job_posting: jobPosting,
            footer_org: footerOrg,
          };
        } catch (_) {}

        return {
          url: location.href,
          title: document.title || '',
          text,
          links,
          meta,
          note: a.selector && !found ? 'selector_not_found' : '',
        };
      }, { selector: ARGS.selector || '', links: !!ARGS.links });
      if (resF_ && String(resF_.text || '').trim().length >= 40) break;
    } catch (_) {
      // 리다이렉트 중 컨텍스트 파괴 시 잠시 대기 후 재시도
    }
    if (try_ < 2) await sleep(2000);
  }
  if (!resF_) {
    resF_ = { url: ARGS.url, title: '', text: '', links: [], meta: {}, note: 'eval_failed' };
  }
} finally {
  await closeTab(tabF_);
}
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(resF_) + '<<<ASIDE_JSON_END>>>');
