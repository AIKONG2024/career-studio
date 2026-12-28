// 오른쪽에 떠 있는 자소서 초안 카드 한 장. 대화에 남은 제안을 이 모양으로 바꿔 보여요
import type { PendingProposalItem } from '../../types_proposals';
import type { StyleCheckResult } from '../../types_style_types';
import type { DraftChecksResult, PlanChange } from '../../types_decisions';
import type { SimilarityReport } from './types';
import { applySentenceEdits, type SentenceEdit } from './pure.ts';

/** 구성 수락과 서버 재조회 사이에도 앞선 구성의 물음이 다시 입력칸으로 튀어나오지 않게 한다. */
export function afterPlanDecision(items: PendingProposalItem[], chosen: PendingProposalItem, accepted: boolean) {
  const index = items.findIndex(p => p.proposal_id === chosen.proposal_id && p.scope_key === chosen.scope_key);
  if (index < 0) return items;
  return items.map((item, pos) => accepted && pos < index && item.kind === 'v3-cover-plan'
      && item.scope_key === chosen.scope_key && !item.stale_reason
    ? { ...item, stale_reason: '지금 구성을 받기 전에 만든 제안이에요.' }
    : item).filter((_, pos) => pos !== index);
}

/** 서버가 오래된 순서로 준다. 단일·두 가지 초안이 섞여 있어도 마지막 유효한 카드를 연다. */
export function latestCoverDraft(items: readonly PendingProposalItem[]) {
  const usable = (value: unknown) => typeof value === 'string' && !!value.trim();
  for (let index = items.length - 1; index >= 0; index--) {
    const it = items[index];
    if (it.stale_reason) continue;
    if (it.kind === 'v3-cover-draft' && usable(it.data?.text)) return it;
    if (it.kind === 'v3-cover-ab' && usable(it.data?.variant_a?.text) && usable(it.data?.variant_b?.text)) return it;
  }
  return null;
}

export interface ReferenceCheck {
  paragraph_ends?: number[];
  reference_version?: string;
  opening?: string;
  planned: number;
  actual: number;
  revised: boolean;
  issues: string[];
  lines: {
    index: number; reference_index?: number | null;
    purpose?: string; intent?: string; observed_intent?: string;
    tone?: string; observed_tone?: string; tone_differences?: string[];
    basis?: string; observed_basis?: string; ai_aim?: string; ai_question?: string; transfer?: boolean;
    /** 합격 글과 초안의 짝지은 문단이 함께 답하는 질문 하나. 예전 기록에는 없다 */
    shared_question?: string; move?: string; bridge?: string;
    /** 초안이 그 질문에 답하는지 확인되지 않았다 */
    question_drift?: boolean;
    transition?: string; actual_transition?: string;
    expected: string; observed: string; changed_steps?: number[]; differences: string[];
  }[];
}

export interface PendingDraft {
  planChanges?: PlanChange[];
  referenceCheck?: ReferenceCheck;
  note: string;
  baseText: string;
  text: string;
  edits?: SentenceEdit[]; // 고른 문장만 바꾼 초안일 때 바꿀 곳
  noPlace?: boolean; // 고른 문장이 그사이 바뀌어 새 문장을 넣을 자리가 없음
  usedSources?: string[];
  usedPoints?: string[];
  interviewWatchouts?: string[];
  similarity?: SimilarityReport;
  messageId?: string;
  proposalId?: string;
  scopeKey?: string;
  agent?: string;
  model?: string;
  styleCheck?: StyleCheckResult;
  decisionChecks?: DraftChecksResult;
  animate?: boolean;
  key: number;
}

const list = (value: any) => (Array.isArray(value) ? value : undefined);

export function toPendingDraft(
  data: any,
  rest: Pick<PendingDraft, 'baseText' | 'messageId' | 'proposalId' | 'scopeKey' | 'animate' | 'agent' | 'model'>,
  fallbackNote: string
): PendingDraft {
  return {
    ...rest,
    // 새 본문으로 바꿀 때는 예전 본문을 지우며 한 글자씩 그리지 않는다.
    // 받기·버리기 단추가 문장 사이에서 계속 밀리지 않게 처음부터 전체를 보여 준다.
    animate: Boolean(rest.animate && list(data.edits)?.length && !data.reference_check),
    note: data.note || fallbackNote,
    // 받기 요청에는 서버가 보관한 목록의 순번만 보낸다. 잘못된 줄을 건너뛰어 순번을 바꾸지 않는다.
    ...(Array.isArray(data.plan_changes) && data.plan_changes.length && data.plan_changes.every((c: any) =>
      typeof c?.text === 'string' && c.text.trim() && ['claim', 'scene', 'link', 'leave_out', 'correction', 'paragraph'].includes(c.field)
      && (c.field !== 'paragraph' || (Number.isInteger(c.index) && c.index > 0)))
      ? { planChanges: data.plan_changes } : {}),
    text: data.text,
    edits: list(data.edits)?.length ? data.edits : undefined,
    usedSources: list(data.used_sources),
    usedPoints: list(data.used_points),
    interviewWatchouts: list(data.interview_watchouts)?.filter(Boolean),
    similarity: data.similarity,
    styleCheck: data.style_check,
    decisionChecks: data.decision_checks,
    referenceCheck: Array.isArray(data.reference_check?.lines) ? data.reference_check : undefined,
    key: Date.now(),
  };
}

/** 고른 문장만 바꾼 초안은 카드가 온 때의 글이 아니라 지금 글에 끼워 보여요(그사이 고친 다른 곳이 사라지지 않게) */
export function draftOnCurrentText(draft: PendingDraft | null, current: string): PendingDraft | null {
  if (!draft?.edits) return draft;
  const text = applySentenceEdits(current, draft.edits);
  return text === null ? { ...draft, noPlace: true } : { ...draft, text };
}

/** '고쳐서 받기'에서 고치는 칸들. 고른 문장만 바꾼 초안은 새 문장마다 한 칸, 아니면 글 전체가 한 칸이에요 */
export function editParts(draft: PendingDraft): string[] {
  return draft.edits ? draft.edits.map((e) => e.new) : [draft.text];
}

/** 칸을 고친 뒤의 초안. 고른 문장만 바꾸는 초안이면 본문의 나머지는 지금 글 그대로 남아요 */
export function withEditParts(draft: PendingDraft, parts: string[], current: string): PendingDraft {
  if (!draft.edits) return { ...draft, text: parts[0] };
  const edits = draft.edits.map((e, i) => ({ ...e, new: parts[i] }));
  return draftOnCurrentText({ ...draft, edits }, current)!;
}
