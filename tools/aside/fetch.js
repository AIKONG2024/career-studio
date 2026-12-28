// 한 페이지의 원문을 받아 온다. ARGS = { url, waitMs, links, selector, clean, deep, captureImages, researchLinks }
// 새 탭을 열어 본문 글자(innerText + 동일 출처 iframe)와 구조화 메타데이터를 읽고 닫는다.
function postingPageF_({ action, step = 0, requestedUrl, expectedUrl, image, offset = 0 }) {
  const nav = performance.getEntriesByType('navigation')[0];
  const status = (nav && nav.responseStatus) || 0;
  const page = { url: location.href, title: document.title || '', status };
  const approved = new URL(requestedUrl);
  const current = new URL(page.url);
  if (approved.hostname.replace(/^www\./i, '') !== current.hostname.replace(/^www\./i, '') ||
      approved.port !== current.port || (approved.protocol === 'https:' && current.protocol !== 'https:')) {
    return { ...page, text: '', note: 'posting_moved' };
  }
  const wall = (doc) => {
    const loc = doc.location;
    return !/^https?:$/.test(loc.protocol) || loc.username || loc.password ||
      /(?:^|\/)(?:sorry|login|log-in|sign-in|signin|captcha|challenge|my-page|mypage|account|dashboard)(?:\/|$)/i.test(loc.pathname) ||
      /^(?:로그인|sign in|log in|just a moment|checking your browser|attention required|access denied|보안 확인)/i.test(doc.title) ||
      /비정상적인 트래픽|unusual traffic|verify you are human|로봇이 아닙니다|로그인(?:이 필요| 후 (?:확인|열람|이용))|자동입력 방지/i
        .test((doc.body?.innerText || '').slice(0, 600)) ||
      !!doc.querySelector('#challenge-form, #cf-challenge-running, #captcha-form, form[action*="/sorry/"], form input[type="password"]:not([hidden])')?.getClientRects().length;
  };
  if ([401, 403, 429].includes(status) || wall(document)) return { ...page, text: '', note: 'posting_blocked' };
  if (status >= 400) return { ...page, text: '', note: 'posting_http_error' };
  if (expectedUrl && expectedUrl !== page.url) return { ...page, text: '', note: 'posting_moved' };

  const noise = [
    'script', 'style', 'noscript', 'template', 'nav', 'footer', 'aside', 'form', 'iframe', 'frame', 'svg', 'dialog',
    '[role="navigation"]', '[role="contentinfo"]', '[role="complementary"]', '[role="dialog"]',
    '[data-private]', '[data-authenticated]', '[data-requires-login]', '[data-login-required]', '[inert]',
    '[itemprop="relatedLink"]', '[class*="recommend" i]', '[class*="related-job" i]', '[id*="related-job" i]',
    '[class*="similar-job" i]', '[class*="cookie-banner" i]', '[id*="cookie-banner" i]',
    '[class*="user-menu" i]', '[class*="user-profile" i]', '[class*="account-menu" i]',
    '[class*="advertisement" i]', '[class~="ad"]', '[class~="ads"]',
  ].join(',');
  const jobScope = [
    '[itemtype$="JobPosting"]', '[itemprop="responsibilities"]',
    '[class*="job-detail" i]', '[id*="job-detail" i]', '[class*="job-description" i]', '[id*="job-description" i]',
    '[class*="posting-detail" i]', '[id*="posting-detail" i]', '[class*="recruit-detail" i]', '[id*="recruit-detail" i]',
    '[class*="vacancy-detail" i]', '[id*="vacancy-detail" i]',
  ].join(',');
  const jobWords = /담당\s*업무|주요\s*업무|업무\s*내용|직무\s*(?:소개|내용|상세|기술|설명)|지원\s*자격|자격\s*요건|필수\s*요건|우대\s*사항|모집\s*(?:분야|부문|요강|내용)|(?:채용|공고)\s*(?:내용|상세|요강|안내)|근무\s*(?:조건|지역|시간|형태)|전형\s*절차|responsibilities|qualifications|requirements|(?:job|role|position)\s*(?:description|details)|what you(?:'ll| will) do|employment\s*type/i;
  const otherTopic = /(?:다른|추천|비슷한|관련)\s*(?:채용\s*)?(?:공고|포지션)|회사\s*소개|개인정보|회원\s*정보|지원\s*현황|지원\s*양식|로그인|my\s*account|my\s*profile|(?:similar|other|related|recommended)\s*(?:jobs|positions)|privacy\s*policy|about\s+(?:us|the company)|application\s*form/i;
  const oneLine = (value) => String(value || '').replace(/\s+/g, ' ').trim();
  const hidden = (el) => {
    if (el.hidden || el.getAttribute('aria-hidden') === 'true') return true;
    const css = el.ownerDocument.defaultView?.getComputedStyle(el);
    return css && (css.display === 'none' || css.visibility === 'hidden' || css.visibility === 'collapse' || css.opacity === '0');
  };
  const visible = (el) => !!el && !el.closest(noise) && !hidden(el) && !!el.getClientRects().length;
  const scopeOf = (el) => el.closest('main,[role="main"],article');

  // 범위 안에서 내리기만 한다. 링크, 펼치기 단추, 폼에는 손대지 않는다.
  if (action === 'scroll') {
    const target = Math.min(6000, step * Math.max(400, Math.min(950, innerHeight - 90)),
      Math.max(0, document.documentElement.scrollHeight - innerHeight));
    if (target <= scrollY) return false;
    window.scrollTo({ top: target, behavior: 'instant' });
    return true;
  }
  if (action === 'place' || action === 'clip') {
    const el = document.images[image.index];
    if (!visible(el) || !el.complete || !el.naturalWidth) return null;
    const box = el.getBoundingClientRect();
    const top = box.top + scrollY;
    if (Math.abs(top - image.top) > 24 || Math.abs(box.width - image.width) > 8 ||
        offset >= box.height || top + offset > 7800) return null;
    if (action === 'place') {
      window.scrollTo({ top: Math.max(0, top + offset - 80), behavior: 'instant' });
      return true;
    }
    const x = Math.ceil(Math.max(0, box.left));
    const y = Math.ceil(Math.max(0, box.top + offset));
    const right = Math.floor(Math.min(innerWidth, box.right, x + 1250));
    const bottom = Math.floor(Math.min(innerHeight, box.bottom, y + 1050));
    if (right - x < 260 || bottom - y < 40) return null;
    // 스크롤 후 다른 UI가 그림에 겹치면 그 잘라낸 화면을 쓰지 않는다.
    for (let row = 0; row < 5; row++) {
      for (let col = 0; col < 5; col++) {
        const px = x + 1 + (right - x - 2) * col / 4;
        const py = y + 1 + (bottom - y - 2) * row / 4;
        if (document.elementFromPoint(px, py) !== el) return null;
      }
    }
    for (const widget of document.querySelectorAll(noise)) {
      if (widget.contains(el)) return null;
      const box = widget.getBoundingClientRect();
      if (box.left < right && box.right > x && box.top < bottom && box.bottom > y && !hidden(widget)) return null;
    }
    return { x, y, width: right - x, height: bottom - y, next: bottom - box.top,
      narrow: x - box.left > 1 || box.right - right > 1 };
  }

  const detached = (doc, markup) => {
    const template = doc.createElement('template');
    template.innerHTML = markup.slice(0, 16000); // 문서에 붙이지 않아 스크립트와 그림은 실행하거나 받아 오지 않는다.
    return template.content;
  };
  const render = (root, panels = new Map(), folded = new Set(), useCss = true) => {
    const lines = [];
    let line = '', size = 0, visited = 0;
    const append = (value) => {
      const text = value.slice(0, 30000 - size);
      size += text.length;
      line += text;
    };
    const flush = () => {
      const text = line.split('\t').map(oneLine).join('\t').replace(/^ +| +$/g, '');
      if (text.trim()) lines.push(text);
      line = '';
    };
    const visit = (node, depth) => {
      if (depth > 65 || ++visited > 16000 || size >= 30000) return;
      if (node.nodeType === 3) { append(node.textContent.replace(/\s+/g, ' ')); return; }
      if (node.nodeType !== 1 && node.nodeType !== 11) return;
      let tag, css;
      if (node.nodeType === 1) {
        tag = node.tagName;
        if (node.matches(noise) || (tag === 'SECTION' && otherTopic.test(oneLine(node.querySelector(':scope > h2,:scope > h3')?.textContent)))) return;
        if (useCss && !panels.has(node) && hidden(node)) return;
        if (!useCss && (node.hidden || node.getAttribute('aria-hidden') === 'true')) return;
        if (useCss) css = node.ownerDocument.defaultView?.getComputedStyle(node);
        if (panels.has(node)) {
          flush();
          const label = panels.get(node);
          if (label && oneLine(node.querySelector('h1,h2,h3,h4')?.textContent) !== label) { append(label); flush(); }
        }
        if (/^(?:BR|HR)$/.test(tag)) { flush(); return; }
        if (/^(?:BUTTON|INPUT|SELECT|TEXTAREA|IMG)$/.test(tag)) return;
      }
      const block = /^(?:P|DIV|SECTION|MAIN|ARTICLE|HEADER|ADDRESS|BLOCKQUOTE|UL|OL|LI|DL|DT|DD|FIGURE|FIGCAPTION|TABLE|TR|H[1-6]|PRE|DETAILS|SUMMARY)$/.test(tag) ||
        (css && /^(?:block|list-item|flex|grid)$/.test(css.display));
      if (block) flush();
      if (tag === 'TR') {
        const cells = Array.from(node.children).filter((child) => child.matches('td,th') && (!useCss || !hidden(child)));
        // 셀 안의 제목·줄바꿈은 한 칸 안에 둔다. 빈 칸도 탭으로 구분한다.
        append(cells.map((cell) => oneLine(render(cell, new Map(), new Set(), useCss))).join('\t'));
      } else {
        const closed = useCss && tag === 'DETAILS' && !node.open;
        for (const child of node.childNodes) {
          if (closed && !folded.has(node) && child.tagName !== 'SUMMARY') continue;
          visit(child, depth + 1);
          if (visited > 16000 || size >= 30000) break;
        }
      }
      if (block) flush();
    };
    visit(root, 0);
    flush();
    return lines.join('\n').replace(/^[ \n]+|[ \n]+$/g, '');
  };

  const readDocument = (doc, root) => {
    const panels = new Map(), folded = new Set();
    const controls = '[aria-controls][aria-expanded="false"],[role="tab"],[data-bs-toggle="tab"],[data-toggle="tab"],[data-bs-toggle="collapse"],[data-toggle="collapse"]';
    const labelled = new Map(Array.from(root.querySelectorAll('[role="tabpanel"][aria-labelledby]')).slice(0, 80)
      .map((panel) => [panel.getAttribute('aria-labelledby'), panel]));
    const jobDetails = (el, label, isTab = false) => {
      const heading = oneLine(el.querySelector('h1,h2,h3,h4')?.textContent);
      return !otherTopic.test(label) && !otherTopic.test(heading) && (
        jobWords.test(label) || jobWords.test(oneLine(el.textContent.slice(0, 1600))) ||
        (isTab && !!el.closest(jobScope)));
    };
    for (const control of Array.from(root.querySelectorAll(controls)).slice(0, 160)) {
      if (!visible(control) || control.closest('form') || control.hasAttribute('form')) continue;
      const isTab = control.matches('[role="tab"],[data-bs-toggle="tab"],[data-toggle="tab"]');
      const ref = control.getAttribute('aria-controls') ||
        (control.getAttribute('data-bs-target') || control.getAttribute('data-target') || control.getAttribute('href') || '').match(/^#([^#\s]+)$/)?.[1];
      const target = ref ? doc.getElementById(ref) : isTab && labelled.get(control.id);
      const label = oneLine(control.innerText || control.getAttribute('aria-label') || control.textContent).slice(0, 160);
      if (!target || !root.contains(target) || target === root || target.contains(control) || target.closest(noise) ||
          scopeOf(target) !== scopeOf(control) || (isTab && !target.matches('[role="tabpanel"],.tab-pane') && !control.hasAttribute('aria-controls'))) continue;
      if (jobDetails(target, label, isTab)) panels.set(target, isTab ? label : '');
    }
    for (const details of Array.from(root.querySelectorAll('details:not([open])')).slice(0, 80)) {
      const summary = details.querySelector(':scope > summary');
      if (visible(summary) && jobDetails(details, oneLine(summary.innerText))) folded.add(details);
    }
    const titleNodes = Array.from(root.querySelectorAll('h1,h2,h3'));
    const headings = [...new Set([...titleNodes.filter(visible).slice(0, 50).map((el) => oneLine(el.innerText)), ...panels.values()])]
      .filter((line) => line.length >= 2 && line.length <= 120 && !otherTopic.test(line));
    const text = render(root, panels, folded);
    const entries = [];
    let bytes = 0, visited = 0;
    const samePage = (raw) => {
      if (typeof raw !== 'string' || !raw) return false;
      try {
        const u = new URL(raw, doc.location.href);
        const here = new URL(doc.location.href);
        return u.origin === here.origin && u.pathname.replace(/\/$/, '') === here.pathname.replace(/\/$/, '') &&
          [...u.searchParams].every(([key, value]) => /^utm_/i.test(key) || here.searchParams.getAll(key).includes(value));
      } catch (_) { return false; }
    };
    const fields = {
      validThrough: '마감일', responsibilities: '담당 업무', qualifications: '자격 요건', skills: '필요 기술', experienceRequirements: '경력 요건',
      educationRequirements: '학력 요건', employmentType: '고용 형태', jobLocation: '근무지',
      jobLocationType: '근무 방식', jobBenefits: '복리후생', workHours: '근무 시간',
    };
    const values = (value, depth = 0) => {
      if (depth > 4 || !value) return [];
      if (typeof value === 'string') return [value];
      if (Array.isArray(value)) return value.slice(0, 10).flatMap((item) => values(item, depth + 1));
      return ['name', 'description', 'address', 'addressRegion', 'addressLocality', 'streetAddress', 'addressCountry', 'monthsOfExperience']
        .flatMap((key) => values(value[key], depth + 1));
    };
    const visit = (node, depth = 0) => {
      if (!node || typeof node !== 'object' || depth > 14 || ++visited > 10000 || entries.length >= 40) return;
      const types = [].concat(node['@type'] || []);
      if (types.some((item) => typeof item === 'string' && /^(?:https?:\/\/schema\.org\/|schema:)?JobPosting$/.test(item))) {
        const title = oneLine(node.title || node.name).slice(0, 160);
        const url = typeof node.url === 'string' ? node.url : /^(?:https?:\/\/|\/|#)/.test(node['@id']) && node['@id'];
        const pageRef = node.mainEntityOfPage?.['@id'] || node.mainEntityOfPage;
        if (!title || (url && !samePage(url) && !samePage(pageRef || '') && !headings.includes(title))) return;
        const format = (value) => values(value).map((part) => {
          if (/<[^>]+>/.test(part)) return render(detached(doc, part), new Map(), new Set(), false);
          if (/&[#a-z0-9]+;/i.test(part)) return detached(doc, part).textContent.trim();
          return part.trim();
        }).filter(Boolean).join('\n');
        const description = format(node.description).slice(0, 5500);
        const detail = Object.entries(fields).flatMap(([field, label]) => {
          const value = format(node[field]).slice(0, 2500);
          return value ? [label + '\n' + value] : [];
        });
        const company = oneLine(node.hiringOrganization?.name || (typeof node.hiringOrganization === 'string' ? node.hiringOrganization : '')).slice(0, 100);
        const validThrough = oneLine(node.validThrough).slice(0, 40);
        // 여러 직무를 이어 붙인 뒤에도 회사명이나 설명의 마지막 줄이 직무명으로 분리되지 않게 한다.
        const section = ['직무명: ' + title, company && '회사명: ' + company, ...detail,
          description && '직무 소개\n' + description].filter(Boolean).join('\n');
        entries.push({ title, company, validThrough, section });
        return;
      }
      for (const [key, value] of Object.entries(node)) {
        if (!/recommend|similar|related|suggest|breadcrumb/i.test(key)) visit(value, depth + 1);
        if (visited > 10000 || entries.length >= 40) break;
      }
    };
    for (const script of Array.from(doc.querySelectorAll('script[type="application/ld+json"]')).slice(0, 32)) {
      const raw = script.textContent;
      if (raw.length > 350000 || bytes + raw.length > 700000) continue;
      bytes += raw.length;
      try { visit(JSON.parse(raw)); } catch (_) {}
    }
    return { text, headings, entries };
  };

  const root = document.querySelector('main,[role="main"]') || document.body || document.documentElement;
  const main = readDocument(document, root);
  const { headings, entries } = main;
  const chunks = new Set(main.text ? [main.text] : []);
  for (const frame of Array.from(root.querySelectorAll('iframe,frame')).slice(0, 12)) {
    try {
      const doc = frame.contentDocument;
      if (!doc || doc.location.origin !== location.origin || !frame.getClientRects().length || hidden(frame) ||
          frame.parentElement.closest(noise) || wall(doc) ||
          !(frame.parentElement.closest(jobScope) || /job|posting|recruit|vacancy|opening|view[-_]?detail/i.test(doc.location.pathname))) continue;
      const found = readDocument(doc, doc.body || doc.documentElement);
      if (found.text && !main.text.includes(found.text)) chunks.add(found.text);
      entries.push(...found.entries);
    } catch (_) {} // 다른 출처 프레임은 읽지 않는다.
  }
  const jobs = [], structured = [], seen = new Set();
  for (const { section, ...job } of entries) {
    if (seen.has(section) || jobs.length >= 40) continue;
    seen.add(section);
    jobs.push(job);
    if (![...chunks].some((chunk) => chunk.includes(section))) structured.push(section);
  }
  const meta = (query) => oneLine(document.querySelector(query)?.getAttribute('content')).slice(0, 200);
  const images = [];
  const heavy = main.text.length < 1400;
  const jobPage = jobs.length || jobWords.test(main.text.slice(0, 1200)) || /recruit|jobs?|vacancy|posting|opening|career/i.test(location.pathname);
  for (const [index, img] of Array.from(document.images).slice(0, 320).entries()) {
    if (!root.contains(img) || !visible(img) || !img.complete || img.naturalWidth < 300 || img.naturalHeight < 200) continue;
    const rect = img.getBoundingClientRect();
    const top = rect.top + scrollY;
    if (rect.width < 300 || rect.height < 220 || top < 0 || top > 7400 || otherTopic.test(img.alt)) continue;
    const strong = jobWords.test(img.alt) || /(?:채용|모집)\s*(?:공고|포스터)|job\s*(?:posting|poster)/i.test(img.alt);
    const inJob = !!img.closest(jobScope);
    if (!strong && (!heavy || !(inJob || (jobPage && scopeOf(img) && rect.height >= 410)))) continue;
    images.push({ index, top, width: rect.width, height: rect.height, priority: strong ? 2 : (inJob ? 1 : 0) });
  }
  images.sort((a, b) => b.priority - a.priority || a.top - b.top);
  const text = [...chunks].join('\n\n');
  const structuredSize = structured.join('\n\n').length;
  const limit = structuredSize ? 16000 : 30000;
  const remaining = 30000 - Math.min(limit, text.length) - (text && structuredSize ? 2 : 0);
  const quota = Math.floor(remaining / Math.max(1, structured.length)) - 2;
  const deduced = structuredSize <= remaining ? structured : structured.map((section) => section.slice(0, quota));
  const warnings = [];
  if (text.length > limit || structuredSize > remaining) warnings.push('공고가 길어 일부만 담았어요. 원본 공고를 확인해 주세요.');
  return { ...page, links: [], note: '', text: text.slice(0, limit),
    meta: { headings: headings.slice(0, 8), job_posting: jobs[0] || null, job_postings: jobs,
      og_site_name: meta('meta[property="og:site_name"]') || meta('meta[name="application-name"]'),
      og_title: meta('meta[property="og:title"]') || meta('meta[name="twitter:title"]'),
      description: meta('meta[name="description"]') || meta('meta[property="og:description"]'),
      published: meta('meta[property="article:published_time"]') },
    deep: { structured_text: deduced.join('\n\n'), image_count: Math.min(images.length, 3), warnings },
    imageCandidates: images.slice(0, 3),
  };
}

async function readDeepF_(tab) {
  const read = (args) => tab.evaluate(postingPageF_, { requestedUrl: ARGS.url, ...args });
  for (let step = 1; step <= 6; step++) {
    if (await read({ action: 'scroll', step }) !== true) break;
    await sleep(330);
  }
  const result = await read({ action: 'read' });
  if (!result.deep) return result;
  const candidates = result.imageCandidates;
  delete result.imageCandidates;
  const detail = result.deep;
  detail.images = [];
  if (candidates.length && (!ARGS.captureImages || typeof tab.screenshot !== 'function')) {
    detail.warnings.push('공고 그림의 글을 가져오지 못했어요. 원본 그림을 확인해 주세요.');
    return result;
  }
  let attempts = 0, partial = false;
  for (const image of candidates) {
    let offset = 0;
    while (offset + 24 < image.height && attempts < 4) {
      attempts++;
      const opts = { expectedUrl: result.url, image, offset };
      try {
        if (await read({ ...opts, action: 'place' }) !== true) break;
        await sleep(130);
        const clip = await read({ ...opts, action: 'clip' });
        if (!clip?.width) break;
        const { next, narrow, ...rect } = clip;
        const shot = await tab.screenshot({ clip: rect, type: 'jpeg', quality: 75, scale: 'css', timeout: 3200 });
        const after = await read({ ...opts, action: 'clip' });
        if (!after?.width || JSON.stringify(after) !== JSON.stringify(clip)) break;
        const value = shot?.base64Image || (typeof shot === 'string' ? shot : Buffer.from(shot).toString('base64'));
        const data = value.replace(/^data:image\/(?:jpeg|png);base64,/, '');
        if (data.length > 560000 || !/^(?:\/9j\/|iVBORw0KGgo)[A-Za-z0-9+/=]+$/.test(data)) break;
        detail.images.push(data);
        partial = partial || narrow;
        offset = next >= image.height - 1 ? image.height : Math.max(next - 24, offset + 16);
      } catch (_) { break; }
    }
    if (offset + 24 < image.height) partial = true;
  }
  if (partial) detail.warnings.push('공고 그림의 일부를 가져오지 못했어요. 원본 그림을 확인해 주세요.');
  return result;
}

const tabF_ = await openTab(ARGS.url);
let resF_;
try {
  // 접속 확인 화면("잠시만 기다리십시오" 등)이면 넘어갈 때까지 조금 기다린다.
  for (let i_ = 0; !ARGS.deep && !ARGS.researchLinks && i_ < 6; i_++) {
    let t_ = '';
    try { t_ = await tabF_.title(); } catch (_) { await sleep(1200); continue; }
    if (!/잠시만 기다리|Just a moment|Checking your browser|Attention Required/i.test(t_)) break;
    await sleep(2500);
  }
  if (ARGS.waitMs && ARGS.settle) {
    // 기업 자료 읽기: 가장 짧게 2초를 기다리고, 본문 길이가 0.5초 간격으로 세 번 같으면 다 뜬 것으로 본다.
    // waitMs 는 가장 오래 기다리는 시간이다. 공개 31쪽을 빠른 망·느린 망에서 잰 규칙이다(2026-12-22, _보고/r-e.md).
    // 1초 만에 끝내는 규칙은 메뉴만 먼저 뜬 화면에서 본문을 놓쳤다
    let last_ = -1, same_ = 0;
    for (let waited_ = 500; waited_ <= ARGS.waitMs; waited_ += 500) {
      await sleep(500);
      let size_ = 0;
      try {
        size_ = await tabF_.evaluate((menus) => {
          if (menus && document.readyState === 'loading') return 0;
          return ((document.body && document.body.innerText) || '').length;
        }, !!ARGS.researchLinks);
      } catch (_) {}
      same_ = size_ === last_ ? same_ + 1 : 1;
      last_ = size_;
      if (waited_ >= 2000 && same_ >= 3 && size_ >= 200) break;
    }
  } else if (ARGS.waitMs) await sleep(ARGS.waitMs);

  if (ARGS.deep) resF_ = await readDeepF_(tabF_);
  // 클라이언트 리다이렉트·SPA 지연 렌더링·동일 출처 iframe에 대비해 최대 3회 안전 평가한다.
  for (let try_ = 0; !ARGS.deep && try_ < 3; try_++) {
    try {
      resF_ = await tabF_.evaluate((a) => {
        const nav = performance.getEntriesByType('navigation')[0];
        const status = (nav && nav.responseStatus) || 0;
        if (a.researchLinks) {
          const policy = a.researchLinks;
          const url = new URL(location.href);
          const host = url.hostname.replace(/\.$/, '');
          let path = url.pathname.toLowerCase();
          try { path = decodeURIComponent(path); } catch (_) {}
          const matches = (pattern, value) => new RegExp(pattern).test(value);
          const stop = (note) => ({url: url.href, title: document.title || '', status, text: '', links: [], note});
          if (!/^https?:$/.test(url.protocol) || url.username || url.password ||
              policy.noAutoHosts.some(pattern => matches(pattern, host)) ||
              matches(policy.relayHost, host) && matches(policy.relayPath, path)) return stop('research_refused');
          if (matches(policy.privateHost, host) || matches(policy.privatePath, path) ||
              [401, 403, 429].includes(status) ||
              /^(?:잠시만 기다리|just a moment|checking your browser|attention required|로그인|sign in|log in|access denied|보안 확인)/i.test(document.title) ||
              /비정상적인 트래픽|unusual traffic|verify you are human|로봇이 아닙니다|로그인(?:이 필요| 후 (?:확인|열람|이용))|자동입력 방지/i
                .test((document.body?.innerText || '').slice(0, 600)) ||
              document.querySelector('#challenge-form, #cf-challenge-running, #captcha-form, form input[type="password"]:not([hidden])')?.getClientRects().length) {
            return stop('research_blocked');
          }
          if (status >= 400) return stop('research_http_error');
        }
        const found = a.selector ? document.querySelector(a.selector) : null;
        // body가 없는 화면(프레임으로만 된 옛 화면)도 있어 html까지 내려간다.
        let root = found || document.body || document.documentElement;
        const readText = (el) => {
          if (!el) return '';
          const it = typeof el.innerText === 'string' ? el.innerText.trim() : '';
          if (it || a.researchLinks) return it;
          // 화면 글이 비면 textContent 로 읽되, script·style 안의 코드는 글이 아니므로 뺀 사본에서 읽는다
          const copy = el.cloneNode(true);
          copy.querySelectorAll('script,style,noscript,template').forEach((n) => n.remove());
          return String(copy.textContent || '').replace(/\s+/g, ' ').trim();
        };
        let text;
        if (a.clean) {
          const noise = [
            'script', 'style', 'noscript', 'template', 'nav', 'footer', 'aside', 'form', 'iframe', 'frame', 'svg', 'button',
            '[role="navigation"]', '[role="banner"]:not(header)', '[role="contentinfo"]', '[role="complementary"]',
            '[aria-hidden="true"]', '[hidden]', '.nav', '.navbar', '.sidebar', '.footer', '.header:not(header)',
            '.cookie', '.consent', '.banner:not(header)', '.ad', '.ads', '.advertisement', '.adsbygoogle',
            '.comments', '#comments', '.comment', '.related', '.share', '.social', '.toc', '.table-of-contents', '.breadcrumb',
            '#sidebar', '#footer', '#cookie-banner', '[style*="display:none"]', '[style*="display: none"]',
          ].join(',');
          const cleanCopy = (el) => {
            const copy = el.cloneNode(true);
            copy.querySelectorAll('header').forEach((header) => {
              const menuLinks = [...header.querySelectorAll('a[href]')].filter((link) => {
                const href = link.getAttribute('href').trim();
                return href && !/^(?:mailto|tel):|github\.com|linkedin\.com|velog\.io|instagram\.com|t\.me\//i.test(href);
              });
              if (header.querySelector('nav, [role="navigation"]') || menuLinks.length >= 4) {
                header.remove();
              }
            });
            copy.querySelectorAll(noise).forEach((node) => node.remove());
            return copy;
          };
          const selectors = ['.resume, #resume', '.notion-page-content, .markdown-body', 'article', 'main, [role="main"]', '#content'];
          let copy;
          if (!found) {
            for (const selector of selectors) {
              for (const candidate of document.querySelectorAll(selector)) {
                if (candidate.closest(noise) || readText(candidate).length < 350) continue;
                const candidateCopy = cleanCopy(candidate);
                if (candidateCopy.textContent.trim().length < 350) continue;
                root = candidate;
                copy = candidateCopy;
                break;
              }
              if (copy) break;
            }
          }
          copy = copy || cleanCopy(root);

          const lines = [];
          let inline = '';
          const emit = (value) => {
            const line = value.replace(/\s+/g, ' ').trim();
            if (line) lines.push(line);
          };
          const flush = () => { emit(inline); inline = ''; };
          const blocks = /^(?:P|DIV|SECTION|MAIN|ARTICLE|HEADER|ADDRESS|BLOCKQUOTE|UL|OL|DL|DT|DD|FIGURE|FIGCAPTION|TABLE|TR|HR)$/;
          const visit = (node) => {
            if (node.nodeType === 3) { inline += node.textContent; return; }
            if (node.nodeType !== 1) return;
            const tag = node.tagName;
            if (/^H[1-4]$/.test(tag)) {
              flush();
              const heading = node.textContent.replace(/\s+/g, ' ').trim();
              if (heading) lines.push('', '## ' + heading, '');
            } else if (tag === 'LI') {
              flush();
              const nested = [];
              const item = [];
              const readItem = (child) => {
                if (child.nodeType === 3) item.push(child.textContent);
                else if (/^(?:UL|OL)$/.test(child.tagName)) nested.push(child);
                else if (child.nodeType === 1) {
                  if (blocks.test(child.tagName) || child.tagName === 'BR') item.push(' ');
                  child.childNodes.forEach(readItem);
                  if (blocks.test(child.tagName)) item.push(' ');
                }
              };
              node.childNodes.forEach(readItem);
              if (item.join('').trim()) emit('- ' + item.join(''));
              nested.forEach(visit);
            } else if (tag === 'PRE') {
              flush();
              lines.push(node.textContent.trim());
            } else if (tag === 'BR') {
              flush();
            } else {
              if (blocks.test(tag)) flush();
              if (tag === 'TD' || tag === 'TH') inline += ' ';
              node.childNodes.forEach(visit);
              if (blocks.test(tag)) flush();
            }
          };
          visit(copy);
          flush();
          text = lines.join('\n').replace(/\n{3,}/g, '\n\n').trim();
        } else {
          text = readText(root);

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
        }

        // 메뉴만 렌더링된 페이지는 회사나 고객 사례의 근거가 될 수 없다.
        // 링크를 모으는 경우에도 해당 메뉴 밖에 본문이 생길 때까지 같은 탭에서 기다린다.
        if (a.researchLinks) {
          const tidy = s => String(s || '').replace(/\s+/g, ' ').trim();
          let content = tidy(text);
          for (const el of document.querySelectorAll('header, nav, footer, [role="navigation"], [role="banner"], [role="contentinfo"]')) {
            const part = tidy(el.innerText);
            if (part) content = content.replace(part, '').trim();
          }
          if (!content || content === tidy(document.title) || (content.length < 60 && tidy(text).length - content.length > 100)) {
            text = '';
          }
        }
        const links = [];
        if (a.links && root) {
          try {
            const seen = new Set();
            for (const el of root.querySelectorAll('a[href]')) {
              const href = el.href;
              if (!/^https?:/.test(href) || seen.has(href)) continue;
              if (a.researchLinks && el.closest('[data-private],[data-authenticated],[data-login-required],[data-requires-login]')) continue;
              seen.add(href);
              const text = el.innerText || (a.researchLinks && (el.getAttribute('aria-label') || el.title || el.querySelector('img[alt]')?.alt));
              links.push({ text: String(text || '').replace(/\s+/g, ' ').trim().slice(0, 160), url: href });
            }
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
          // 글을 낸 날: article:published_time, 없으면 JSON-LD 의 datePublished
          let published = getMeta('meta[property="article:published_time"]');
          if (!published) {
            const findDay = (node) => {
              if (published || !node || typeof node !== 'object') return;
              if (typeof node.datePublished === 'string') { published = node.datePublished.slice(0, 40); return; }
              Object.values(node).forEach(findDay);
            };
            document.querySelectorAll('script[type="application/ld+json"]').forEach((s) => {
              try { findDay(JSON.parse(s.textContent || '')); } catch (_) {}
            });
          }
          let footerOrg = '';
          const fEl = document.querySelector('footer, .footer, #footer');
          if (fEl) {
            const ft = String(fEl.innerText || fEl.textContent || '').replace(/\s+/g, ' ').trim();
            if (ft) footerOrg = ft.slice(0, 260);
          }
          // 화면이 담은 상태 자료(Next.js). 주소의 공고 번호와 같은 객체에서만 읽는다(추천 공고의 회사가 섞이지 않게)
          let state = null;
          try {
            const id = (String(location.pathname || '').match(/(\d{4,})(?!.*\d{4,})/) || [])[1];
            const take = (o) => {
              if (state || !o || typeof o !== 'object') return;
              if (id && (String(o.id) === id || String(o.openingId) === id)) {
                const day = (v) => {
                  const t = String(v || '');
                  const d = new Date(t);
                  // 'Z' 로 끝나는 시각은 한국 날짜로 바꾼다
                  if (/Z$/.test(t) && !isNaN(d)) return new Date(d.getTime() + 9 * 3600000).toISOString().slice(0, 10);
                  return /^\d{4}-\d{2}-\d{2}/.test(t) ? t.slice(0, 10) : '';
                };
                const got = {
                  company: typeof o.companyName === 'string' ? o.companyName.trim().slice(0, 100) : '',
                  title: typeof o.title === 'string' ? o.title.trim().slice(0, 160) : '',
                  deadline: day(o.closedAt || o.dueDate),
                };
                if (got.title && (got.company || got.deadline)) { state = got; return; }
              }
              Object.values(o).forEach(take);
            };
            const next = document.querySelector('#__NEXT_DATA__');
            if (next) take(JSON.parse(next.textContent || ''));
            let flight = '';
            document.querySelectorAll('script').forEach((s) => {
              const m = String(s.textContent || '').match(/^\s*self\.__next_f\.push\((\[[\s\S]*\])\)\s*;?\s*$/);
              if (m) { try { const v = JSON.parse(m[1])[1]; if (typeof v === 'string') flight += v; } catch (_) {} }
            });
            // 흘려 보낸 조각은 '번호:JSON' 줄들이다
            flight.split('\n').forEach((line) => {
              const at = line.indexOf(':');
              if (at > 0 && /^[\[{]/.test(line.slice(at + 1))) { try { take(JSON.parse(line.slice(at + 1))); } catch (_) {} }
            });
          } catch (_) {}
          meta = {
            og_site_name: getMeta('meta[property="og:site_name"]') || getMeta('meta[name="application-name"]'),
            og_title: getMeta('meta[property="og:title"]') || getMeta('meta[name="twitter:title"]'),
            headings,
            job_posting: jobPosting,
            footer_org: footerOrg,
            state,
            published,
            // 채용 사이트는 메타 설명에 '마감일 : 날짜'를 적어 둔다
            description: (getMeta('meta[name="description"]') || getMeta('meta[property="og:description"]')),
          };
        } catch (_) {}

        // 없는 페이지(404)나 오류 화면인지는 부른 쪽이 이 번호로 가린다
        return {
          url: location.href,
          title: document.title || '',
          status,
          text,
          links,
          meta,
          note: a.selector && !found ? 'selector_not_found' : '',
        };
      }, { selector: ARGS.selector || '', links: !!ARGS.links, clean: !!ARGS.clean, researchLinks: ARGS.researchLinks || null });
      // 동적 홈페이지가 제목 한 줄만 내놓는 동안에는 같은 탭에서 본문 렌더링을 더 기다린다.
      // 접근이 거절되었거나 확인 화면이면 재시도하지 않는다.
      if (resF_ && (resF_.note.startsWith('research_') ||
          String(resF_.text || '').trim().length >= (ARGS.researchLinks?.bodyMin || 40))) break;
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
// 글자 수로 자르다 반쪽만 남은 이모지는 파일에 쓸 수 없어 뺀다
const whole_ = (key, value) => typeof value === 'string' ? value.replace(/\p{Surrogate}/gu, '') : value;
console.log('<<<ASIDE_JSON_BEGIN>>>' + JSON.stringify(resF_, whole_) + '<<<ASIDE_JSON_END>>>');
