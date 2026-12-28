// 참고 서재 고르개의 순수 도우미. 화면·네트워크와 무관하게 시험할 수 있다.
import type { CoverCountRule } from '../../utils/charCount';

export const FIRST_GLANCE = 3;
export const DEFAULT_YEAR = 'before_2024';
export const DEFAULT_SEARCH_COUNT_RULE = '공백 포함';
export const MAX_SEARCH_COUNT = 1_000_000;
export const SEARCH_COUNT_RULES = [DEFAULT_SEARCH_COUNT_RULE, '공백 제외', '바이트'] as const;

export type SearchCountRange = { search_count_rule: CoverCountRule } &
  ({ min_chars: number; max_chars?: number } | { min_chars?: number; max_chars: number });

export interface SearchCountError {
  field: 'min' | 'max';
  message: string;
}

export function parseSearchCountRange(min: string | null, max: string | null, rule: CoverCountRule):
  { range?: SearchCountRange; error?: SearchCountError } {
  for (const [field, value] of [['min', min], ['max', max]] as const) {
    if (value !== '' && (value === null || !/^\d+$/.test(value) || Number(value) > MAX_SEARCH_COUNT)) {
      return { error: { field, message: '0부터 1,000,000까지의 정수를 입력해 주세요.' } };
    }
  }
  const lower = min === '' ? undefined : Number(min);
  const upper = max === '' ? undefined : Number(max);
  if (lower !== undefined && upper !== undefined && lower > upper) {
    return { error: { field: 'max', message: '최대는 최소보다 작을 수 없어요.' } };
  }
  if (lower !== undefined) {
    return { range: { min_chars: lower, ...(upper === undefined ? {} : { max_chars: upper }), search_count_rule: rule } };
  }
  if (upper !== undefined) return { range: { max_chars: upper, search_count_rule: rule } };
  return {};
}

export function searchCountUnit(rule: SearchCountRange['search_count_rule']): string {
  return rule === '바이트' ? '바이트' : '자';
}

export function searchCountLabel(value: number, rule: SearchCountRange['search_count_rule']): string {
  const prefix = rule === '공백 제외' ? '공백 제외 ' : '';
  return prefix + value.toLocaleString('ko-KR') + searchCountUnit(rule);
}

export function searchCountRangeLabel({min_chars: min, max_chars: max, search_count_rule: rule}: SearchCountRange): string {
  const suffix = rule === '바이트' ? '' : ` (${rule})`;
  const unit = searchCountUnit(rule);
  const lower = min?.toLocaleString('ko-KR');
  const upper = max?.toLocaleString('ko-KR');
  const amount = min === max ? `정확히 ${lower}${unit}`
    : min === undefined ? `${upper}${unit} 이하`
    : max === undefined ? `${lower}${unit} 이상`
    : `${lower}~${upper}${unit}`;
  return amount + suffix;
}

export interface PeriodChoice {
  value: string;
  label: string;
}

/** 시기 고르기. 연도는 합격 연도 기준이다. 작성 과정(AI 사용 여부)은 단정하지 않는다. */
export const PERIODS: PeriodChoice[] = [
  { value: 'before_2024', label: '2023년까지' },
  { value: 'before_ai', label: '2022년까지' },
  { value: 'all', label: '모든 시기' },
];

export function yearChoices(nowYear: number, from = 2015): number[] {
  const top = Number.isFinite(nowYear) && nowYear >= from ? Math.floor(nowYear) : from;
  const out: number[] = [];
  for (let y = top; y >= from; y -= 1) out.push(y);
  return out;
}

export function isYearValue(value: string): boolean {
  return /^\d{4}$/.test(value) || PERIODS.some((p) => p.value === value);
}

export function normalizeYear(value: string | undefined | null): string {
  const v = String(value ?? '').trim();
  return isYearValue(v) ? v : DEFAULT_YEAR;
}

export function periodLabel(value: string): string {
  const hit = PERIODS.find((p) => p.value === value);
  if (hit) return hit.label;
  if (/^\d{4}$/.test(value)) return `${value}년`;
  return PERIODS[0].label;
}

export function passYearLabel(year: number): string {
  return Number.isFinite(year) && year > 0 ? `${year}년 합격` : '합격 연도 모름';
}

export function referenceAmount(value: number, rule?: string): string {
  if (!Number.isFinite(value) || value <= 0) return '';
  if (rule === '바이트') return '약 ' + Math.round(value).toLocaleString('ko-KR') + '바이트';
  return (rule === '공백 제외' ? '공백 제외 ' : '') + charsLabel(value);
}

export function charsLabel(chars: number): string {
  if (!Number.isFinite(chars) || chars <= 0) return '';
  return `${Math.round(chars).toLocaleString('ko-KR')}자`;
}

/** 빈 칸을 빼고 가운뎃점으로 잇는다. */
export function metaLine(parts: Array<string | null | undefined>): string {
  return parts.map((p) => String(p ?? '').trim()).filter(Boolean).join(' · ');
}

export function isLiked(rating: string | null | undefined): boolean {
  return String(rating ?? '').trim().toLowerCase() === 'like';
}

export interface PickerQueryInput {
  company?: string;
  question: string;
  role: string;
  scope: 'same' | 'all';
  term: string;
  year: string;
  liked: boolean;
  layout?: string;
  char_limit?: number;
  count_rule?: string;
  searchCount?: SearchCountRange;
  page: number;
  size?: number;
}

export interface BuiltQuery {
  company?: string;
  question: string;
  role: string;
  term: string;
  year: string;
  liked: boolean;
  layout?: string;
  char_limit?: number;
  count_rule?: string;
  min_chars?: number;
  max_chars?: number;
  search_count_rule?: CoverCountRule;
  page: number;
  size: number;
}

export function hasAnchor(question: string, role: string, company = ''): boolean {
  return Boolean(question.trim() || role.trim() || company.trim());
}

export const normalizeSearchTerm = (term: string): string => term.replace(/\s+/g, ' ').trim().slice(0, 80);

export function buildQuery(input: PickerQueryInput): BuiltQuery {
  const same = input.scope === 'same';
  const company = same ? (input.company ?? '').trim().slice(0, 120) : '';
  const page = Number.isFinite(input.page) && input.page >= 1 ? Math.floor(input.page) : 1;
  const size = Number.isFinite(input.size) && (input.size as number) >= 1 ? Math.floor(input.size as number) : FIRST_GLANCE;
  return {
    ...(company ? { company } : {}),
    question: same ? input.question.trim() : '',
    role: same ? input.role.trim() : '',
    term: normalizeSearchTerm(input.term),
    year: normalizeYear(input.year),
    liked: Boolean(input.liked),
    ...(input.layout ? {layout: input.layout} : {}),
    ...(same && Number.isInteger(input.char_limit) && (input.char_limit ?? 0) > 0 && (input.char_limit ?? 0) <= 1000000
      ? {char_limit: input.char_limit, count_rule: input.count_rule || '공백 포함'} : {}),
    ...input.searchCount,
    page,
    size,
  };
}

/** 같은 질의인지 비교(쪽수 제외). 응답 경합에서 낡은 응답을 버릴 때 쓴다. */
export function queryKey(q: BuiltQuery): string {
  const bounds = q.min_chars === undefined && q.max_chars === undefined ? []
    : [q.min_chars, q.max_chars, q.search_count_rule ?? DEFAULT_SEARCH_COUNT_RULE];
  return JSON.stringify([q.company ?? '', q.question, q.role, q.term, q.year, q.liked, q.layout ?? '',
    q.char_limit || 0, q.count_rule || '', bounds, q.size]);
}

/** 가장 최근 요청만 살아남게 하는 표. */
export function latestGate() {
  let n = 0;
  return {
    next(): number {
      n += 1;
      return n;
    },
    isCurrent(token: number): boolean {
      return token === n;
    },
    cancel(): void {
      n += 1;
    },
  };
}

/** 더 불러온 쪽을 이어 붙이되 같은 글이 겹치면 한 번만 둔다. */
export function mergeItems<T extends { item_key: string }>(prev: T[], next: T[]): T[] {
  const seen = new Set(prev.map((it) => it.item_key));
  const out = prev.slice();
  for (const it of next) {
    if (!it || typeof it.item_key !== 'string' || seen.has(it.item_key)) continue;
    seen.add(it.item_key);
    out.push(it);
  }
  return out;
}

/** 목록이 다시 정렬되거나 원천이 교체된 경우 읽고 있는 같은 판부터 찾는다. */
export function readingIndex(
  rows: readonly { item_key: string; choice?: string }[],
  opened: { item_key: string; choice?: string } | null,
): number {
  if (!opened) return -1;
  return rows.findIndex(row => row.item_key === opened.item_key && (!row.choice || row.choice === opened.choice));
}

export function toParagraphs(text: string | null | undefined): string[] {
  return String(text ?? '')
    .replace(/\r\n?/g, '\n')
    .split(/\n\s*\n|\n/)
    .map((p) => p.replace(/[ \t]+/g, ' ').trim())
    .filter(Boolean);
}

export interface Segment {
  text: string;
  hit: boolean;
}

/** 검색어가 든 곳을 표시하기 위한 조각. 대소문자 무시, 원문은 바꾸지 않는다. */
export function markTerm(text: string, term: string): Segment[] {
  const src = String(text ?? '');
  const needle = String(term ?? '').trim();
  if (!src) return [];
  if (!needle) return [{ text: src, hit: false }];
  const lower = src.toLowerCase();
  const n = needle.toLowerCase();
  const out: Segment[] = [];
  let i = 0;
  while (i < src.length) {
    const at = lower.indexOf(n, i);
    if (at < 0) {
      out.push({ text: src.slice(i), hit: false });
      break;
    }
    if (at > i) out.push({ text: src.slice(i, at), hit: false });
    out.push({ text: src.slice(at, at + n.length), hit: true });
    i = at + n.length;
  }
  return out;
}

export interface Shape {
  title: string;
  steps: string[];
  rhythm: string;
}

export function normalizeShape(raw: unknown): Shape {
  const s = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const steps = Array.isArray(s.steps)
    ? s.steps.map((x) => String(x ?? '').trim()).filter(Boolean).slice(0, 8)
    : [];
  return {
    title: typeof s.title === 'string' ? s.title.trim() : '',
    steps,
    rhythm: typeof s.rhythm === 'string' ? s.rhythm.trim() : '',
  };
}

export function countSentence(opts: {
  total: number;
  shown: number;
  scope: 'same' | 'all';
  anchored: boolean;
  year: string;
  liked: boolean;
  char_limit?: number;
  count_rule?: string;
  company?: string;
}): string {
  const amount = opts.char_limit ? referenceAmount(opts.char_limit, opts.count_rule) : '';
  const where = opts.scope === 'same' && opts.anchored
    ? `${opts.company?.trim() ? '회사·' : ''}문항·직무 우선${amount ? ` · 문항 분량 ${amount}도 정렬에 반영` : ''}`
    : '서재 전체';
  const when = periodLabel(opts.year);
  const like = opts.liked ? '좋아요한 글 ' : '';
  if (opts.total <= 0) return `${when} 조건에 맞는 ${opts.liked ? '좋아요한 ' : ''}글을 찾지 못했어요.`;
  return `${like}${opts.total.toLocaleString('ko-KR')}편 중 ${Math.min(opts.shown, opts.total)}편 · ${where}`;
}

export function emptyAdvice(opts: { year: string; liked: boolean; term: string }): string[] {
  const tips: string[] = [];
  if (opts.term) tips.push('검색어를 조금 줄이거나 다른 낱말로 바꿔 보세요.');
  if (opts.liked) tips.push('좋아요한 글만 보기를 끄면 더 많은 글이 보여요.');
  if (opts.year !== 'all') tips.push('시기를 모든 시기로 바꿔 볼 수도 있어요.');
  return tips;
}

export function errorText(err: unknown, fallback: string): string {
  const msg = err && typeof err === 'object' && 'message' in err ? String((err as { message: unknown }).message ?? '') : '';
  const clean = msg.replace(/\s+/g, ' ').trim();
  // 내부 경로나 긴 기술 메시지는 그대로 드러내지 않는다.
  if (!clean || clean.length > 120 || /[\\/]{2,}|\/(Users|home|private|var)\/|[A-Z]:\\|Traceback|Error:|at \w+ \(/.test(clean)) return fallback;
  return clean;
}

/** 서버가 읽은 문장 역할과 연결을 표시한다. 주어를 알기 힘든 곳은 추정임을 남긴다. */
export function sentenceOrder(steps: import('../../api_freepass').ParagraphFlow['steps']): string {
  return steps.map((step, i) => {
    const roles = [...new Set([step.label, step.also_label, ...(step.include || [])].filter(Boolean))].join('·');
    const link = i && step.link && step.link !== '앞 내용 구체화' ? step.link : '';
    const hints = [link, step.strong ? '' : '추정'].filter(Boolean);
    return hints.length ? roles + '(' + hints.join(' · ') + ')' : roles;
  }).join(' → ');
}

/** 첫 근거와 전환, 마지막 역할을 접어 보인다. 모든 문장은 원문 읽기에서 확인한다. */
export function flowOf(d: Pick<import('./ReferencePicker').ReferenceDetail, 'sequence' | 'shape'>) {
  const steps = d.sequence?.flatMap(row => row.steps).filter(s => s.strong) || [];
  if (!steps.length) return d.shape.steps.filter(s => s.trim() && !s.includes('뚜렷하지 않음'));
  const changes = steps.filter((s, i) => !i || s.side !== steps[i - 1].side);
  const last = steps[steps.length - 1];
  if (changes.length === 1 && steps.length > 2) {
    const middle = steps.slice(1, -1).find(s => s.role !== steps[0].role && s.role !== last.role);
    if (middle) changes.push(middle);
  }
  if (changes[changes.length - 1].role !== last.role) changes.push(last);
  const labels = changes.map(s => s.label);
  return labels.length <= 5 ? labels : [...labels.slice(0, 3), '…', labels[labels.length - 1]];
}
