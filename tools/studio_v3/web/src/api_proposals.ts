import { enc, req } from './api';
import type {
  DecideProposalResponse,
  NumberCheckReport,
  PendingProposalItem,
  ProposalAction,
} from './types_proposals';

export const proposalsApi = {
  listPending: (scopeKey: string) =>
    req<{ items: PendingProposalItem[] }>('GET', `/chat/proposals/pending?key=${enc(scopeKey)}`),

  decide: (payload: {
    scope_key: string;
    message_id: string;
    proposal_id: string;
    action: ProposalAction;
    edited_data?: Record<string, any>;
    choice?: 'a' | 'b';
  }) => req<DecideProposalResponse>('POST', '/chat/proposals/decide', payload),

  checkNumbers: (payload: {
    kind: 'cover' | 'cover_ab' | 'cover_plan' | 'cover_compare' | 'resume' | 'portfolio' | 'source_card';
    source_id?: string;
    target_id?: string;
    output_id?: string;
    cited_source_ids?: string[];
    text?: string;
    data?: Record<string, any>;
  }) => req<NumberCheckReport>('POST', '/chat/numbers-check', payload),
};
