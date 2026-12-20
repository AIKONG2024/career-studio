import type { SourceItem } from '../types';

export interface ResolvedResumeSources {
  active: SourceItem[];
  excluded: SourceItem[];
}

/**
 * 이력서에 표시할 경험 목록을 사용자 지정 순서(source_order)와 제외 목록(excluded_source_ids)에
 * 맞춰 정렬·분리한다. 다른 지원할 곳에서 가져온 bullets_by_source 항목도 소스 DB에 있으면 함께 포함한다.
 */
export function resolveResumeSources(
  allSources: SourceItem[],
  linkedSourceIds: string[] = [],
  sourceOrder: string[] = [],
  excludedIds: string[] = [],
  bulletsBySource: Record<string, string[]> = {}
): ResolvedResumeSources {
  const byId = new Map<string, SourceItem>();
  for (const s of allSources || []) {
    byId.set(s.id, s);
  }

  const candidateIds: string[] = [];
  const seen = new Set<string>();
  const addIfPresent = (id: string) => {
    if (!id || seen.has(id)) return;
    const item = byId.get(id);
    if (!item || item.kind === 'credential') return;
    seen.add(id);
    candidateIds.push(id);
  };

  for (const id of sourceOrder || []) addIfPresent(id);
  for (const id of linkedSourceIds || []) addIfPresent(id);
  for (const id of Object.keys(bulletsBySource || {})) addIfPresent(id);

  const exclSet = new Set(excludedIds || []);
  const active: SourceItem[] = [];
  const excluded: SourceItem[] = [];
  for (const id of candidateIds) {
    const item = byId.get(id);
    if (!item) continue;
    if (exclSet.has(id)) {
      excluded.push(item);
    } else {
      active.push(item);
    }
  }
  return { active, excluded };
}

export function moveResumeSourceId(activeIds: string[], targetId: string, delta: -1 | 1): string[] {
  const idx = activeIds.indexOf(targetId);
  if (idx < 0) return activeIds;
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= activeIds.length) return activeIds;
  const copy = [...activeIds];
  const [moved] = copy.splice(idx, 1);
  copy.splice(nextIdx, 0, moved);
  return copy;
}

export function buildResumeOverlapText(
  headline: string,
  summary: string,
  activeSources: SourceItem[],
  bulletsBySource: Record<string, string[]> = {}
): string {
  const parts: string[] = [];
  if ((headline || '').trim()) parts.push(headline.trim());
  if ((summary || '').trim()) parts.push(summary.trim());
  for (const s of activeSources || []) {
    const blts =
      bulletsBySource[s.id] ||
      [s.blocks.action, s.blocks.result_metric || s.blocks.result_qual].filter(Boolean);
    for (const line of blts || []) {
      if (String(line || '').trim()) parts.push(String(line).trim());
    }
  }
  return parts.join('\n');
}

export function buildPortfolioOverlapText(slides: any[] = []): string {
  const parts: string[] = [];
  for (const sl of slides || []) {
    if (!sl || typeof sl !== 'object') continue;
    for (const k of ['title', 'subtitle', 'metric', 'decision']) {
      if (String(sl[k] || '').trim()) parts.push(String(sl[k]).trim());
    }
    for (const b of sl.bullets || []) {
      if (String(b || '').trim()) parts.push(String(b).trim());
    }
  }
  return parts.join('\n');
}
