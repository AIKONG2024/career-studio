import type { SourceItem, OutputItem } from '../../../types';
import type { CoverPlanData, PlanAskAnswer } from '../../../types_decisions';
import type { EvidenceInput } from './EvidenceEditor';
import type { EvidenceCandidate } from './ReferenceEvidence';
import { chooseLead, toggleSource, type Choice } from '../../focus/choice';

/** 글자 하나를 고쳐 저장할 때 펼쳐 둔 문단과 입력을 잃지 않도록, 판단에 필요한 자료만 비교한다. */
export function evidenceKey(cover: OutputItem, sources: SourceItem[]) {
  const c = cover.content;
  return JSON.stringify([
    cover.title, c.reference_opening, c.cited_source_ids, c.lead_source_id, c.selected_point_ids,
    c.plan_reference, c.plan_needs_review, c.cover_plan, c.future_plan,
    sources.filter(s => s.kind === 'experience').map(s => [s.id, s.updated_at]),
  ]);
}

/** 저장이 끝나기 전에 다른 문항이나 자료로 바뀌면 이어서 보내지 않는다. */
export function evidenceTicket(outputId: string, choice: string, current: Choice, sources: SourceItem[]) {
  const versions = new Map(sources.map(s => [s.id, s.updated_at]));
  return JSON.stringify([outputId, choice, current.lead_source_id, current.focus_line,
    current.source_ids.map(id => [id, versions.get(id)])]);
}

export function addEvidence(current: Choice, candidate: EvidenceCandidate, sources: SourceItem[]): Choice | null {
  const id = candidate.source_id;
  if (!sources.some(s => s.id === id && s.kind === 'experience')) return null;
  if (candidate.action === 'move') {
    return current.source_ids.includes(id) && current.lead_source_id !== id ? chooseLead(current, id) : null;
  }
  if (current.source_ids.includes(id)) return null;
  const first = !sources.some(s => s.kind === 'experience' && current.source_ids.includes(s.id));
  return candidate.action === 'lead' || first ? chooseLead(current, id) : toggleSource(current, id, true);
}

/** 회사와 계획은 이 문항의 답으로만 쓴다. 기존 질문과 답을 새 기록으로 덮어쓰지 않는다. */
export function withEvidenceAnswer(plan: CoverPlanData, input: EvidenceInput, pending?: PlanAskAnswer[] | null): CoverPlanData {
  const prefix = input.kind === 'future' ? '입사 후 계획' : '회사를 고른 근거';
  const question = prefix + ' · ' + input.question.trim();
  const answer = input.text.trim();
  const rows = [...(pending ?? plan.ask_answers ?? [])];
  const previous = rows.findIndex(row => row.question === question);
  const old = rows[previous]?.answer?.trim();
  if (previous < 0) rows.push({ question, answer });
  else if (old !== answer) rows[previous] = { question, answer: old ? old + '\n' + answer : answer };
  return { ...plan, ask_answers: rows };
}
