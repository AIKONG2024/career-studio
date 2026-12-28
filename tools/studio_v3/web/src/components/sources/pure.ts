// 내 경험 화면의 순수 함수
import type { SourceItem } from '../../types';
import { extractCandidateNumbersFromText } from '../../utils/sourceNumbersExtract';
import { BLOCK_SPECS } from './constants';

export const mergePendingPatch = (prev: Partial<SourceItem> | null, next: Partial<SourceItem>): Partial<SourceItem> => {
  const merged: Partial<SourceItem> = { ...(prev || {}), ...next };
  if (prev?.blocks || next.blocks) {
    merged.blocks = { ...(prev?.blocks || {}), ...(next.blocks || {}) };
  }
  return merged;
};

export const formatSourceText = (s: SourceItem | null, drafts: Record<string, string>): string => {
  if (!s) return '';
  const lines: string[] = [];
  if (s.title) lines.push(`제목: ${s.title}`);
  if (s.org) lines.push(`소속: ${s.org}`);
  if (s.period) lines.push(`기간: ${s.period}`);
  const specs = BLOCK_SPECS[s.kind] || [];
  for (const sp of specs) {
    const val = (drafts[sp.key] ?? s.blocks?.[sp.key] ?? '').trim();
    if (val) lines.push(`[${sp.label}]\n${val}`);
  }
  return lines.join('\n\n');
};

/** 열린 카드 하나에서 화면이 쓰는 값 */
export const deriveCard = (activeSource: SourceItem) => {
  const specs = BLOCK_SPECS[activeSource.kind];
  const specKeySet = new Set(specs.map((sp) => sp.key));
  const rawTextValue = (activeSource.blocks?.raw_text || '').trim();

  // 경험의 '바뀐 모습(글)' 값 (혹시 메모리상 옛 result_metric이 남아 있어도 한 글자도 놓치지 않고 표시)
  const legacyMetricInMem = activeSource.kind === 'experience' ? (activeSource.blocks?.result_metric || '').trim() : '';
  const rawResultQual = (activeSource.blocks?.result_qual || '').trim();
  const combinedResultQual =
    legacyMetricInMem && !rawResultQual.includes(legacyMetricInMem)
      ? rawResultQual
        ? `${rawResultQual}\n${legacyMetricInMem}`
        : legacyMetricInMem
      : activeSource.blocks?.result_qual || '';

  const candidateNumbers =
    activeSource.kind === 'experience'
      ? extractCandidateNumbersFromText(combinedResultQual, activeSource.numbers || [])
      : [];

  // 종류를 바꾼 뒤 현재 화면 칸에 없는 기존 작성 글 (버리지 않고 보존 표시)
  const preservedEntries = Object.entries(activeSource.blocks || {}).filter(([k, v]) => {
    if (specKeySet.has(k) || k === 'result_metric' || k === 'raw_text') return false;
    const trimmed = String(v || '').trim();
    if (!trimmed) return false;
    if (k === 'category' && trimmed === '경력') return false;
    return true;
  });

  const filledCount = specs.filter((sp) => {
    const val = sp.key === 'result_qual' ? combinedResultQual : activeSource.blocks[sp.key] || '';
    if (activeSource.kind === 'credential' && sp.key === 'category' && val.trim() === '경력') return false;
    return val.trim().length > 0;
  }).length;
  const hasAnyContentForConfirm =
    filledCount > 0 ||
    rawTextValue.length > 0 ||
    preservedEntries.length > 0 ||
    (activeSource.numbers || []).length > 0 ||
    (activeSource.attachments || []).length > 0;

  return { specs, rawTextValue, combinedResultQual, candidateNumbers, preservedEntries, filledCount, hasAnyContentForConfirm };
};
