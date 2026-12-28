import type { SourceItem } from '../../types';

export interface PostingCheck {
  status: 'exact' | 'partial' | 'unverified' | 'no_posting';
  before: string;
  match: string;
  after: string;
  matchedTerms: string[];
}

export interface SafeQuote {
  label: '상황' | '행동' | '결과';
  text: string;
}

export interface SourceEvidence {
  source: SourceItem;
  quotes: SafeQuote[];
  verifiedNumbers: string[];
  hasHiddenNumbers: boolean;
  matchedTerms?: string[];
}

// 기업 분석이 옮긴 대목을 현재 저장된 경험과 대조한다. 예전 보고서에 인용 칸이 없으면 기존 판단을 유지한다.
export function hasCurrentEvidenceQuote(requirement: { evidence_quote?: unknown }, source: SourceItem): boolean {
  const quote = requirement.evidence_quote;
  if (typeof quote !== 'string' || !quote.trim()) return true;
  const normalize = (value: string) => value.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  const fields = [source.title, ...Object.values(source.blocks || {}), ...(source.tags || [])].map(normalize);
  return quote.split(/…|\.{3,}/).map(normalize).filter(Boolean).every(part => fields.some(field => field.includes(part)));
}

export const CHANGED_EVIDENCE_NOTE = '저장된 분석의 근거를 현재 경험에서 찾을 수 없어요. 근거를 다시 확인해 주세요.';

const STOPWORDS = new Set([
  '경험', '능력', '보유', '우대', '필수', '관련', '업무', '기반', '활용', '이상', '가능',
  '이해', '역량', '분야', '지식', '수행', '담당', '진행', '협업', '소통', '커뮤니케이션',
  '문제', '해결', '개선', '운영', '개발', '관리', '분석', '설계', '구축', '프로젝트',
  '서비스', '시스템', '프로세스', '데이터', '기술', '도구', '사용', '작성', '정리', '지원',
  '환경', '조직', '직무', '고객', '사용자', '결과', '성과', '기준', '방식', '수준', '필요',
  '선호', '경력', '신입', '학사', '전공', '또는', '대한', '통한', '위한', '있는', '하는',
  '되는', '실무', '전반', '효율', '최적화', '기초', '기본', '활용한', '기반의', '경험자',
  'and', 'the', 'for', 'with', 'from', 'that', 'this', 'using', 'experience', 'skill', 'skills',
]);

const KO_PARTICLE_RE = /(?:으로부터|에서|에게|으로|까지|부터|처럼|보다|하고|이며|이나|은|는|이|가|을|를|의|에|로|과|와|도|만)$/;
const TOKEN_RE = /[A-Za-z][A-Za-z0-9+#._/-]{1,}|[가-힣]{2,}/g;
const DATE_RE = /(?:19|20)\d{2}\s*[./-]\s*\d{1,2}(?:\s*[./-]\s*\d{1,2})?|(?:19|20)\d{2}\s*년(?:\s*\d{1,2}\s*월)?|\b(?:0?[1-9]|1[0-2])\s*월\s*(?:0?[1-9]|[12]\d|3[01])\s*일/g;
const METRIC_RE = /\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*(?:%|퍼센트|배수|배|건|명|개|회|시간|분|초|일|주간|주|개월|년|조원|억원|만원|천원|원|위|등|점|단계|등급|℃|°C|(?:ms|s|Hz|kHz|MHz|GHz|KB|MB|GB|TB|fps|ppm|mm|cm|m|km|kg|g|pt|pp)(?![A-Za-z0-9]))/gi;

const normKey = (s: string) => s.replace(/,/g, '').replace(/\s+/g, '').toLowerCase();
const escRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function normalizeWithMap(raw: string): { norm: string; map: number[] } {
  let norm = '';
  const map: number[] = [];
  let inSpace = false;
  for (let i = 0; i < raw.length; i += 1) {
    if (/\s/.test(raw[i])) {
      if (!inSpace && norm.length > 0) { norm += ' '; map.push(i); inSpace = true; }
    } else {
      norm += raw[i].toLowerCase();
      map.push(i);
      inSpace = false;
    }
  }
  return { norm: norm.trimEnd(), map };
}

export function extractDistinctiveTerms(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of text.match(TOKEN_RE) || []) {
    const cleaned = /^[A-Za-z]/.test(raw) ? raw.replace(/[./-]+$/, '') : raw.replace(KO_PARTICLE_RE, '');
    const key = cleaned.toLowerCase();
    if (cleaned.length < 2 || STOPWORDS.has(key) || seen.has(key)) continue;
    seen.add(key);
    out.push(cleaned);
  }
  return out;
}

function sliceLineAround(text: string, start: number, end: number) {
  const lineStart = Math.max(0, text.lastIndexOf('\n', start - 1) + 1);
  const nextNl = text.indexOf('\n', end);
  const lineEnd = nextNl === -1 ? text.length : nextNl;
  const s = Math.max(lineStart, start - 36);
  const e = Math.min(lineEnd, end + 36);
  return {
    before: (s > lineStart ? '…' : '') + text.slice(s, start).trimStart(),
    match: text.slice(start, end),
    after: text.slice(end, e).trimEnd() + (e < lineEnd ? '…' : ''),
  };
}

export function findPostingExcerpt(postingText: string, reqText: string): PostingCheck {
  const posting = (postingText || '').trim();
  const req = (reqText || '').trim();
  if (!posting) return { status: 'no_posting', before: '', match: '', after: '', matchedTerms: [] };
  if (!req) return { status: 'unverified', before: '', match: '', after: '', matchedTerms: [] };

  const pNorm = normalizeWithMap(posting);
  const rNorm = normalizeWithMap(req).norm;
  const exactAt = rNorm.length >= 2 ? pNorm.norm.indexOf(rNorm) : -1;
  if (exactAt >= 0) {
    const origStart = pNorm.map[exactAt];
    const origEnd = (pNorm.map[exactAt + rNorm.length - 1] ?? origStart) + 1;
    return { status: 'exact', ...sliceLineAround(posting, origStart, origEnd), matchedTerms: [] };
  }

  const terms = extractDistinctiveTerms(req);
  if (terms.length === 0) return { status: 'unverified', before: '', match: '', after: '', matchedTerms: [] };

  let best: { line: string; matched: string[] } | null = null;
  for (const line of posting.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)) {
    const low = line.toLowerCase();
    const matched = terms.filter((t) => low.includes(t.toLowerCase()));
    const singleOk = terms.length === 1 && matched.length === 1 && (/^[A-Za-z]/.test(matched[0]) || matched[0].length >= 3);
    if (matched.length < 2 && !singleOk) continue;
    if (!best || matched.length > best.matched.length) best = { line, matched };
  }
  if (!best) return { status: 'unverified', before: '', match: '', after: '', matchedTerms: [] };
  const at = best.line.toLowerCase().indexOf(best.matched[0].toLowerCase());
  return {
    status: 'partial',
    ...(at >= 0 ? sliceLineAround(best.line, at, at + best.matched[0].length) : { before: '', match: best.line.slice(0, 120), after: best.line.length > 120 ? '…' : '' }),
    matchedTerms: best.matched,
  };
}

function sanitizeQuote(raw: string, verified: Set<string>, blocked: string[]) {
  let text = raw.trim().replace(/\s+/g, ' ');
  let masked = false;
  for (const b of blocked) {
    if (!b) continue;
    const rx = new RegExp(escRe(b), 'gi');
    if (rx.test(text)) { text = text.replace(rx, '[확인 전 숫자]'); masked = true; }
  }
  const dateSpans: [number, number][] = [];
  for (const m of text.matchAll(DATE_RE)) {
    if (typeof m.index === 'number') dateSpans.push([m.index, m.index + m[0].length]);
  }
  text = text.replace(METRIC_RE, (hit, offset: number) => {
    if (dateSpans.some(([s, e]) => offset >= s && offset < e) || verified.has(normKey(hit))) return hit;
    masked = true;
    return '[확인 전 숫자]';
  });
  if (text.length > 150) text = `${text.slice(0, 148).trimEnd()}…`;
  return { text, masked };
}

export function buildSourceEvidence(source: SourceItem, matchedTerms?: string[]): SourceEvidence {
  const verifiedNumbers: string[] = [];
  const verifiedTokens = new Set<string>();
  const blockedValues: string[] = [];
  let hasHiddenNumbers = false;

  for (const n of source.numbers || []) {
    const val = (n.value || '').trim();
    if (!val) continue;
    if (n.checked === '확인됨' && n.public === '그대로 써도 됨') {
      verifiedNumbers.push(n.meaning ? `${val} (${n.meaning})` : val);
      verifiedTokens.add(normKey(val));
      for (const sm of val.match(METRIC_RE) || []) verifiedTokens.add(normKey(sm));
    } else {
      blockedValues.push(val);
      hasHiddenNumbers = true;
    }
  }

  const b = source.blocks || {};
  const specs: { label: '상황' | '행동' | '결과'; raw: string }[] = [
    { label: '상황', raw: b.context || '' },
    { label: '행동', raw: b.action || '' },
    { label: '결과', raw: b.result_qual || b.result_metric || '' },
  ];
  const quotes: SafeQuote[] = [];
  for (const sp of specs) {
    if (!sp.raw.trim()) continue;
    const cleaned = sanitizeQuote(sp.raw, verifiedTokens, blockedValues);
    if (cleaned.masked) hasHiddenNumbers = true;
    quotes.push({ label: sp.label, text: cleaned.text });
  }
  return { source, quotes, verifiedNumbers, hasHiddenNumbers, matchedTerms };
}

export function findCandidateSources(reqText: string, sources: SourceItem[], linkedIds: Set<string>): SourceEvidence[] {
  const terms = extractDistinctiveTerms(reqText);
  if (terms.length === 0) return [];
  const scored: { source: SourceItem; matched: string[] }[] = [];

  for (const source of sources) {
    const b = source.blocks || {};
    const hay = [source.title, source.org, ...(source.tags || []), b.summary, b.context, b.decision, b.action, b.result_qual, b.detail]
      .filter(Boolean).join(' ').toLowerCase();
    if (!hay) continue;
    const matched = terms.filter((t) => {
      const low = t.toLowerCase();
      return /^[a-z]/.test(low) ? new RegExp(`(?<![a-z0-9])${escRe(low)}(?![a-z0-9])`, 'i').test(hay) : hay.includes(low);
    });
    const clear = matched.length >= 2 || (matched.length === 1 && (/^[A-Za-z]/.test(matched[0]) || matched[0].length >= 3));
    if (clear) scored.push({ source, matched });
  }

  scored.sort((a, b) => (
    (b.matched.length - a.matched.length)
    || ((linkedIds.has(b.source.id) ? 1 : 0) - (linkedIds.has(a.source.id) ? 1 : 0))
    || (a.source.title || '').localeCompare(b.source.title || '', 'ko')
  ));
  return scored.slice(0, 2).map((item) => buildSourceEvidence(item.source, item.matched));
}
