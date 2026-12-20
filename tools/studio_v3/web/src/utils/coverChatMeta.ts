import type { ChatMessage } from '../types';

/**
 * 대화 메시지 ISO 시각 문자열을 보기 쉬운 HH:MM 형식으로 바꾼다.
 */
export function formatChatTime(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

/**
 * 자소서 대화의 제안 메시지마다 종류별 차수(1차 계획, 1차 초안, 2차 초안 등)를 매긴다.
 */
export function buildProposalRoundLabels(messages: ChatMessage[]): Record<string, string> {
  const counts: Record<string, number> = {
    plan: 0,
    draft: 0,
    ab: 0,
    compare: 0,
  };
  const out: Record<string, string> = {};
  for (const m of messages) {
    if (m.role !== 'assistant') continue;
    const patches = (m.patches || []).filter((p) => p.proposal_status);
    if (patches.length === 0) continue;
    const kind = patches[0]?.kind || '';
    if (kind === 'v3-cover-plan') {
      counts.plan += 1;
      out[m.id] = `${counts.plan}차 계획`;
    } else if (kind === 'v3-cover-draft') {
      counts.draft += 1;
      out[m.id] = `${counts.draft}차 초안`;
    } else if (kind === 'v3-cover-ab') {
      counts.ab += 1;
      out[m.id] = `${counts.ab}차 A/B 초안`;
    } else if (kind === 'v3-cover-compare') {
      counts.compare += 1;
      out[m.id] = `${counts.compare}차 방식 견주기`;
    }
  }
  return out;
}
