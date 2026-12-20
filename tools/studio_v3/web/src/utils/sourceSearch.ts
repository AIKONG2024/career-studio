import type { SourceItem, SourceKind } from '../types';

export type SourceSortKey = 'updated' | 'title' | 'period';

const KIND_ORDER: SourceKind[] = ['experience', 'credential', 'perspective', 'artifact'];

export function normalizeSearchText(value: string | undefined | null): string {
  return (value || '').normalize('NFC').toLowerCase();
}

export function tokenizeSearchQuery(query: string): string[] {
  const norm = normalizeSearchText(query).trim();
  if (!norm) return [];
  return norm.split(/\s+/).filter(Boolean);
}

export function extractPeriodSortKey(period: string | undefined | null): number {
  const text = (period || '').normalize('NFC').trim();
  if (!text) return -1;

  // 예: "2025.03~08" 같이 끝부분에 연도 없이 월만 적힌 범위 지원
  const shortRange = text.match(/(19\d{2}|20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*(?:월)?\s*[~\-–—]\s*(\d{1,2})(?!\d)/);
  let best = -1;
  if (shortRange) {
    const y = Number(shortRange[1]);
    const m1 = Math.min(12, Math.max(0, Number(shortRange[2])));
    const m2 = Math.min(12, Math.max(0, Number(shortRange[3])));
    best = Math.max(best, y * 100 + Math.max(m1, m2));
  }

  const fullRe = /(19\d{2}|20\d{2})(?:\s*[.\-/년]\s*(\d{1,2}))?/g;
  let m: RegExpExecArray | null;
  while ((m = fullRe.exec(text)) !== null) {
    const y = Number(m[1]);
    const mo = m[2] ? Math.min(12, Math.max(0, Number(m[2]))) : 0;
    best = Math.max(best, y * 100 + mo);
  }
  return best;
}

const haystackCache = new WeakMap<SourceItem, { titleNorm: string; fullNorm: string }>();

function buildHaystack(s: SourceItem): { titleNorm: string; fullNorm: string } {
  const cached = haystackCache.get(s);
  if (cached) return cached;
  const titleNorm = normalizeSearchText(s.title);
  const blockValues = s.blocks ? Object.values(s.blocks) : [];
  const fullNorm = normalizeSearchText(
    [s.title, s.org, s.period, ...(s.tags || []), ...blockValues].filter(Boolean).join(' ')
  );
  const entry = { titleNorm, fullNorm };
  haystackCache.set(s, entry);
  return entry;
}

function matchTokens(s: SourceItem, tokens: string[]): { matched: boolean; titleTier: 0 | 1 | 2 } {
  if (tokens.length === 0) return { matched: true, titleTier: 2 };
  const { titleNorm, fullNorm } = buildHaystack(s);
  for (let i = 0; i < tokens.length; i += 1) {
    if (!fullNorm.includes(tokens[i])) {
      return { matched: false, titleTier: 2 };
    }
  }
  let inTitleCount = 0;
  for (let i = 0; i < tokens.length; i += 1) {
    if (titleNorm.includes(tokens[i])) inTitleCount += 1;
  }
  if (inTitleCount === tokens.length) return { matched: true, titleTier: 0 };
  if (inTitleCount > 0) return { matched: true, titleTier: 1 };
  return { matched: true, titleTier: 2 };
}

export function compareSources(a: SourceItem, b: SourceItem, sortBy: SourceSortKey): number {
  if (sortBy === 'title') {
    const cmp = (a.title || '').normalize('NFC').localeCompare((b.title || '').normalize('NFC'), 'ko');
    if (cmp !== 0) return cmp;
    return (b.updated_at || '').localeCompare(a.updated_at || '');
  }
  if (sortBy === 'period') {
    const pa = extractPeriodSortKey(a.period);
    const pb = extractPeriodSortKey(b.period);
    if (pa !== pb) return pb - pa;
    const u = (b.updated_at || '').localeCompare(a.updated_at || '');
    if (u !== 0) return u;
    return (a.title || '').normalize('NFC').localeCompare((b.title || '').normalize('NFC'), 'ko');
  }
  const upd = (b.updated_at || '').localeCompare(a.updated_at || '');
  if (upd !== 0) return upd;
  return (a.title || '').normalize('NFC').localeCompare((b.title || '').normalize('NFC'), 'ko');
}

export function filterAndSortSources(
  sources: SourceItem[],
  query: string,
  sortBy: SourceSortKey = 'updated'
): SourceItem[] {
  const tokens = tokenizeSearchQuery(query);
  const scored: { item: SourceItem; titleTier: 0 | 1 | 2 }[] = [];
  for (let i = 0; i < sources.length; i += 1) {
    const item = sources[i];
    const res = matchTokens(item, tokens);
    if (res.matched) {
      scored.push({ item, titleTier: res.titleTier });
    }
  }
  scored.sort((a, b) => {
    if (tokens.length > 0 && a.titleTier !== b.titleTier) {
      return a.titleTier - b.titleTier;
    }
    return compareSources(a.item, b.item, sortBy);
  });
  return scored.map((x) => x.item);
}

export function countOtherKindMatches(
  sources: SourceItem[],
  currentKind: SourceKind,
  query: string
): { total: number; byKind: { kind: SourceKind; count: number }[] } {
  const tokens = tokenizeSearchQuery(query);
  if (tokens.length === 0) return { total: 0, byKind: [] };
  const counts: Partial<Record<SourceKind, number>> = {};
  let total = 0;
  for (let i = 0; i < sources.length; i += 1) {
    const s = sources[i];
    if (s.kind === currentKind) continue;
    if (matchTokens(s, tokens).matched) {
      counts[s.kind] = (counts[s.kind] || 0) + 1;
      total += 1;
    }
  }
  const byKind: { kind: SourceKind; count: number }[] = [];
  for (const kind of KIND_ORDER) {
    const c = counts[kind] || 0;
    if (c > 0) byKind.push({ kind, count: c });
  }
  return { total, byKind };
}

export function orderSelectedFirst(sources: SourceItem[], selectedIds: string[] | Set<string>): SourceItem[] {
  const set = selectedIds instanceof Set ? selectedIds : new Set(selectedIds);
  if (set.size === 0) return sources.slice();
  const picked: SourceItem[] = [];
  const rest: SourceItem[] = [];
  for (let i = 0; i < sources.length; i += 1) {
    if (set.has(sources[i].id)) picked.push(sources[i]);
    else rest.push(sources[i]);
  }
  return [...picked, ...rest];
}
