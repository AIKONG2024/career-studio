import type { OutputItem, TargetItem } from '../types';
import { isLegacyResumeContent } from './resumeRows';
import { isBlankCoverTitle } from './companyPoints';

/** 서재에서 지원서와 문항을 확인한 경우에만 초안 쓰기를 제시한다. */
export function canDraftFromShelf(target: TargetItem | undefined, row: OutputItem | undefined, nextStyle?: string): boolean {
  if (!target || !row || row.target_id !== target.id || !row.updated_at) return false;
  if (!(target.research_ready ?? Boolean(target.has_intel || (target.user_research_notes || '').trim()))) return false;
  if (row.kind === 'resume' || row.kind === 'portfolio') {
    const included = (row.kind === 'resume' ? row.resume_linked_source_ids : undefined) ?? target.linked_source_ids ?? [];
    const excluded = new Set([...(row.content?.excluded_source_ids ?? []),
      ...(row.kind === 'portfolio' ? target.resume_only_source_ids ?? [] : [])]);
    const needsRow = row.kind === 'resume' && !isLegacyResumeContent(row.content);
    return included.some(id => !excluded.has(id) && (!needsRow || Array.isArray(row.content?.bullets_by_source?.[id])));
  }
  const c = row.content;
  if (row.kind !== 'cover' || isBlankCoverTitle(row.title) || c?.plan_needs_review ||
      !Array.isArray(c?.cited_source_ids) || !c.cited_source_ids.length) return false;
  if (nextStyle && c.plan_reference !== nextStyle && requiresEvidenceReview(c.cover_plan)) return false;
  if (c.lead_source_id && !c.cited_source_ids.includes(c.lead_source_id)) return false;
  const scene = c.cover_plan?.scene_source_id;
  return !scene || (c.cited_source_ids.includes(scene) && (!c.lead_source_id || c.lead_source_id === scene));
}

/** 제목으로만 채운 장면은 첫 부탁을 위해 만든 값이다. 실제로 적은 주장은 다른 글로 옮기기 전에 확인한다. */
export function requiresEvidenceReview(plan?: OutputItem['content']['cover_plan']) {
  return Boolean(plan?.correction?.trim() || plan?.paragraph_notes?.length || plan?.paragraph_evidence?.length || plan?.claim || plan?.link || plan?.leave_out ||
    (plan?.scene && plan.scene !== plan.scene_source_title) || plan?.ask_answers?.some((a: { answer?: string }) => a.answer?.trim()));
}

export interface ShelfDraft {
  target: string;
  output: string;
  version: string;
  choice: string;
  request: boolean;
  kind: OutputItem['kind'];
  take: () => boolean;
}

/** 이 창의 한 번의 이동에만 붙인다. 뒤로 가기, 저장 위치, 새로고침으로 되살아나지 않는다. */
export function prepareNewDraft(row: OutputItem, choice: string, request = true): ShelfDraft {
  if (row.kind === 'cover' && row.content?.plan_reference !== choice && requiresEvidenceReview(row.content?.cover_plan)) request = false;
  const until = Date.now() + 30000;
  let live = true;
  return { target: row.target_id, output: row.id, version: row.updated_at, choice, request, kind: row.kind,
    take() {
      const ready = live && Date.now() < until;
      live = false;
      return ready;
    },
  };
}

export function matchesSavedChoice(intent: ShelfDraft, target: TargetItem, row: OutputItem) {
  const selected = row.kind === 'cover' ? row.content?.reference_pick : row.content?.document_format;
  return intent.target === target.id && intent.output === row.id && intent.version === row.updated_at &&
    intent.kind === row.kind && !!intent.choice && intent.choice === selected && (!intent.request || canDraftFromShelf(target, row));
}
