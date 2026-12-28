import { enc, req } from './api';
import { notifyBgRunActivity } from './utils/bgRunsStore';
import type {
  DecideProposalResponse,
  NumberCheckReport,
  PendingProposalItem,
  ProposalAction,
} from './types_proposals';

// 옛 판이 저장한 자소서 초안 카드에는 글 자리에 사전이 든 것이 있다. 그대로 그리면 서류 작성 화면이
// 통째로 막히므로, 보여 줄 때만 그 칸을 뺀다(저장된 것은 그대로다)
function readable(item: PendingProposalItem): PendingProposalItem {
  if (item.kind !== 'v3-cover-draft' && item.kind !== 'v3-cover-ab') return item;
  const isText = (v: unknown) => v == null || typeof v === 'string';
  const clean = (d: any) => {
    if (!d || typeof d !== 'object') return d;
    const out = { ...d };
    for (const key of ['note', 'summary', 'style_label']) if (!isText(out[key])) delete out[key];
    if (Array.isArray(out.interview_watchouts)) out.interview_watchouts = out.interview_watchouts.filter((x: unknown) => typeof x === 'string');
    for (const key of ['variant_a', 'variant_b']) if (out[key]) out[key] = clean(out[key]);
    return out;
  };
  return { ...item, data: clean(item.data) };
}

export const proposalsApi = {
  listPending: async (scopeKey: string) => {
    const res = await req<{ items: PendingProposalItem[] }>('GET', `/chat/proposals/pending?key=${enc(scopeKey)}`);
    return { ...res, items: (res.items || []).map(readable) };
  },

  evidence: (payload: {scope_key: string; proposal_id: string}, signal: AbortSignal) =>
    req<unknown>('POST', '/chat/proposals/evidence', {
      scope_key: payload.scope_key, proposal_id: payload.proposal_id,
    }, signal),

  decide: (payload: {
    scope_key: string;
    message_id: string;
    proposal_id: string;
    action: ProposalAction;
    plan_changes?: number[];
    edited_data?: Record<string, any>;
    choice?: 'a' | 'b';
    expected_updated_at?: string; // 이 창이 보고 있던 글의 판. 그사이 다른 창이 바꿨으면 받지 않고 ConflictError 가 와요
  }) => req<DecideProposalResponse>('POST', '/chat/proposals/decide', payload).then((res) => {
    // 받거나 버린 초안의 '초안이 왔어요'를 바로 거둔다
    notifyBgRunActivity();
    return res;
  }),

  checkNumbers: (payload: {
    proposal_id?: string;
    kind: 'cover' | 'cover_ab' | 'cover_plan' | 'cover_compare' | 'resume' | 'portfolio' | 'career' | 'project' | 'source_card' | 'new_source';
    source_id?: string;
    target_id?: string;
    output_id?: string;
    cited_source_ids?: string[];
    text?: string;
    data?: Record<string, any>;
  }) => req<NumberCheckReport>('POST', '/chat/numbers-check', payload),
};
