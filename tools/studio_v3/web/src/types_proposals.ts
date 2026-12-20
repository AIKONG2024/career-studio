import type { ChatSession } from './types';

export type ProposalStatus = 'pending' | 'accepted' | 'edited' | 'discarded';
export type ProposalAction = 'accept' | 'edit' | 'discard';

export interface NumberNeedsCheckItem {
  shown: string;
  source_title: string;
  meaning: string;
  basis: string;
}

export interface NumberCheckReport {
  found: string[];
  needs_check: NumberNeedsCheckItem[];
  unrecorded: string[];
  needs_check_count: number;
  unrecorded_count: number;
  total_flagged: number;
  variants?: {
    a: NumberCheckReport;
    b: NumberCheckReport;
  };
  // 기업 분석 초안을 모아 둔 기업 자료와 맞춰 본 결과일 때만 온다(intel_check.py)
  basis?: 'intel';
  matched_count?: number;
  disclosures_total?: number;
  disclosures_unfound?: { title: string; date: string; source: string }[];
  disclosures_mismatch?: { title: string; date: string; url_date: string }[];
  pool_count?: number;
  no_pool?: boolean;
}

export interface PendingProposalItem {
  scope_key: string;
  message_id: string;
  at: string;
  proposal_id: string;
  kind: string;
  status: ProposalStatus;
  data: any;
  agent?: string;
  model?: string;
  target_ref: {
    mode?: string;
    source_id?: string;
    target_id?: string;
    output_id?: string;
  };
  number_check?: NumberCheckReport | null;
}

export interface DecideProposalResponse {
  ok: boolean;
  proposal_id: string;
  kind: string;
  action: ProposalAction;
  status: ProposalStatus;
  decided_at: string;
  result: any;
  chat: ChatSession;
}
