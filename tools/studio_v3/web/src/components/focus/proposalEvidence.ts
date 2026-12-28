import { buildPortfolioSlideDiff, type PortfolioSlideLike } from '../../utils/portfolioDiff.ts';
import type { PendingProposalItem } from '../../types_proposals';

export interface EvidenceCard {
  id: string;
  title: string;
  role: string;
  decision: string;
  action: string;
  result: string;
}
export interface EvidenceReply { items: EvidenceCard[]; omitted: number }

const cover = new Set(['v3-cover-draft', 'v3-cover-compare', 'v3-cover-ab']);
const documents = new Set(['v3-resume-patch', 'v3-portfolio-patch', 'v3-record-patch']);

// 요청에 본문이나 편집 중인 글을 넣지 않는다. 목록은 서버의 재확인 전에는 열 수 없다.
export function evidenceRequest(p?: PendingProposalItem | null) {
  if (!p || p.status !== 'pending' || !p.proposal_id || !p.scope_key) return null;
  const ref = p.target_ref;
  if (!ref?.target_id || !ref.output_id || p.scope_key !== 'target:' + ref.target_id + ':' + ref.output_id) return null;
  if (cover.has(p.kind)) {
    if (!Array.isArray(ref.saved_choices) || !ref.saved_choices.length) return null;
  } else if (!documents.has(p.kind) || !Object.keys(ref.basis?.sources || {}).length) return null;
  return { scope_key: p.scope_key, proposal_id: p.proposal_id };
}

// 둘 중 한쪽을 편집할 때도 건드리지 않은 쪽의 본문과 순서는 그대로 둔다.
export function editedOption(data: any, side: 'a' | 'b' | null, text: string, compare = false) {
  if (!side) return data;
  if (compare) return { slots: { ...data?.slots, [side]: { text } } };
  return { ...data, ['variant_' + side]: { text } };
}

export function readEvidence(value: unknown): EvidenceReply {
  const reply = value as EvidenceReply;
  if (!Array.isArray(reply?.items) || !Number.isSafeInteger(reply.omitted) || reply.omitted < 0)
    throw new Error('기록을 확인할 수 없어요.');
  const ids = new Set<string>();
  const items = reply.items.map(row => {
    if (!row || !row.id || ids.has(row.id) ||
        [row.id, row.title, row.role, row.decision, row.action, row.result].some(s => typeof s !== 'string')) {
      throw new Error('기록을 확인할 수 없어요.');
    }
    ids.add(row.id);
    const {id, title, role, decision, action, result} = row;
    return {id, title, role, decision, action, result};
  });
  return {items, omitted:reply.omitted};
}

type Row = Record<string, unknown>;
function rows(value: unknown): Row[] {
  return Array.isArray(value) ? value.filter(row => row && typeof row === 'object') : [];
}
function ids(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string' && !!id) : [];
}

// 전체 사본으로 도착하는 제안도 바뀐 본문만 펼친다. 그대로 둔 칸은 AI가 쓴 문장이 아니다.
export function evidencePreview(kind: string, preview: unknown, current?: Row) {
  if (!current || !documents.has(kind) || !preview || typeof preview !== 'object') return preview;
  const draft = preview as Row;
  const next: Row = {
    excluded_source_ids: [...ids(current.excluded_source_ids), ...ids(draft.excluded_source_ids)],
  };
  if (draft.hidden || draft.deleted || draft.excluded) return {};
  for (const key of ['headline', 'summary', 'title', 'subtitle']) {
    if (draft[key] !== current[key]) next[key] = draft[key];
  }
  if (kind === 'v3-record-patch') {
    const previous = new Map(rows(current.entries).map(row => [row.source_id, row]));
    next.entries = rows(draft.entries).map(row => {
      const before = previous.get(row.source_id);
      const out: Row = {source_id: row.source_id, hidden: row.hidden, deleted: row.deleted, excluded: row.excluded};
      for (const key of ['title', 'role', 'context', 'decision', 'action', 'result', 'tools']) {
        if (row[key] !== before?.[key]) out[key] = row[key];
      }
      return out;
    });
  } else if (kind === 'v3-portfolio-patch') {
    const before: PortfolioSlideLike[] = rows(current.slides);
    const slides = rows(draft.slides);
    next.slides = buildPortfolioSlideDiff(before, slides).items.flatMap(change => {
      if (!change.afterIndex || change.status === 'moved') return [];
      const slide = slides[change.afterIndex - 1];
      if (!slide || slide.hidden || slide.deleted || slide.excluded) return [];
      if (change.status === 'added') return [slide];
      const out: Row = {kind: slide.kind, source_id: slide.source_id};
      for (const field of change.changedFields) out[field.key] = slide[field.key];
      return [out];
    });
  } else {
    const lead = current.lead_source_id;
    next.source_order = [...(typeof lead === 'string' ? [lead] : []), ...ids(current.source_order)];
    const bullets = draft.bullets_by_source;
    const old = current.bullets_by_source as Row | undefined;
    if (bullets && typeof bullets === 'object') {
      next.bullets_by_source = Object.fromEntries(Object.entries(bullets).filter(
        ([id, value]) => JSON.stringify(old?.[id]) !== JSON.stringify(value)));
    }
  }
  return next;
}
