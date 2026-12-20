import type { SourceItem } from '../types';
import type { SourceNumber } from '../types_numbers';

const DATE_PATTERNS: RegExp[] = [
  /(?:19|20)\d{2}\s*[./-]\s*\d{1,2}(?:\s*[./-]\s*\d{1,2})?(?:\s*[~～-]\s*(?:(?:19|20)?\d{2}\s*[./-]\s*)?\d{1,2}(?:\s*[./-]\s*\d{1,2})?)?/g,
  /\b\d{2}\s*[./]\s*(?:0?[1-9]|1[0-2])\s*[~～-]\s*\d{2}\s*[./]\s*(?:0?[1-9]|1[0-2])\b/g,
  /(?:19|20)\d{2}\s*년(?:\s*\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?)?/g,
  /\b(?:0?[1-9]|1[0-2])\s*월\s*(?:0?[1-9]|[12]\d|3[01])\s*일\b/g,
];

const METRIC_RE =
  /\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*(?:%|퍼센트|배|건|명|개|회|시간|분|초|일|주|주간|개월|년|원|만원|억원|조원|천원|위|등|점|단계|등급|ms|s|Hz|kHz|MHz|GHz|KB|MB|GB|TB|fps|ppm|mm|cm|m|km|kg|g|℃|°C|배수|p|pt|pp)(?![가-힣A-Za-z0-9])/gi;

function maskDates(text: string): string {
  let out = text || '';
  for (const rx of DATE_PATTERNS) {
    out = out.replace(rx, ' ');
  }
  return out;
}

function normToken(s: string): string {
  return String(s || '')
    .replace(/,/g, '')
    .replace(/\s+/g, '')
    .toLowerCase();
}

/**
 * '바뀐 모습(글)'(result_qual) 안에서 날짜·기간을 제외한 수치 후보를 뽑는다.
 * 이미 '숫자와 근거' 표에 들어 있는 숫자는 빼고, 사용자가 '표에 넣기'로 하나씩 옮길 후보만 돌려준다.
 */
export function extractCandidateNumbersFromText(text: string, existingNumbers: SourceNumber[] = []): string[] {
  const masked = maskDates(text);
  const existingJoined = existingNumbers.map((n) => normToken(n.value)).join(' ');
  const existingParts = new Set<string>();
  for (const n of existingNumbers) {
    const nv = normToken(n.value);
    if (nv) existingParts.add(nv);
    const subMatches = maskDates(n.value || '').match(METRIC_RE) || [];
    for (const sm of subMatches) {
      existingParts.add(normToken(sm));
    }
  }

  const seen = new Set<string>();
  const out: string[] = [];
  const matches = masked.match(METRIC_RE) || [];
  for (const raw of matches) {
    const cleaned = raw.trim().replace(/\s+/g, '');
    const key = normToken(cleaned);
    if (!key || seen.has(key)) continue;
    if (existingParts.has(key) || (existingJoined && existingJoined.includes(key))) continue;
    seen.add(key);
    out.push(cleaned);
    if (out.length >= 12) break;
  }
  return out;
}

/**
 * v3-source-card AI 초안이 현재 소스 카드와 실제로 달라지는 칸이 하나라도 있는지 판별한다(L-051).
 */
export function hasSourceProposalChanges(data: any, currentSource: SourceItem | null): boolean {
  if (!data || typeof data !== 'object') return false;
  if (!currentSource) return true;
  if (typeof data.title === 'string' && data.title.trim() && data.title.trim() !== (currentSource.title || '').trim()) {
    return true;
  }
  if (typeof data.org === 'string' && data.org.trim() && data.org.trim() !== (currentSource.org || '').trim()) {
    return true;
  }
  if (typeof data.period === 'string' && data.period.trim() && data.period.trim() !== (currentSource.period || '').trim()) {
    return true;
  }
  if (data.blocks && typeof data.blocks === 'object') {
    for (const [k, v] of Object.entries(data.blocks)) {
      const nextStr = String(v ?? '').trim();
      const prevStr = String(currentSource.blocks?.[k] ?? '').trim();
      if (nextStr && nextStr !== prevStr) return true;
    }
  }
  if (Array.isArray(data.tags) && data.tags.length > 0) {
    const curSet = new Set(currentSource.tags || []);
    for (const rawTag of data.tags) {
      const tg = String(rawTag ?? '').trim();
      if (tg && !curSet.has(tg)) return true;
    }
  }
  return false;
}

/**
 * ISO 시각을 'HH:MM' 또는 'M/D HH:MM'으로 읽기 쉽게 바꾼다.
 */
export function formatProposalTime(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function titleFromFilename(filename: string): string {
  const base = String(filename || '').replace(/^.*[\\/]/, '');
  const stripped = base.replace(/\.[^.]+$/, '').trim();
  return stripped || '가져온 문서';
}
