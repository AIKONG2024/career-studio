import type { ChatSession } from './types';

export type ProposalStatus = 'pending' | 'accepted' | 'edited' | 'discarded';
export type ProposalAction = 'accept' | 'edit' | 'discard';

export interface NumberNeedsCheckItem {
  shown: string;
  source_title: string;
  source_id?: string;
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
  research_brief?: import('./components/intelligence/CompanyBrief').ResearchBrief;
  /** 최신 원고나 근거에 맞지 않아 대화에서만 읽을 수 있다. */
  stale_reason?: string;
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
    saved_choices?: string[];
    basis?: { sources?: Record<string, string> };
  };
  number_check?: NumberCheckReport | null;
  meaning_notes?: string[];
  /** 나눈 카드 초안(v3-new-source)에만. 제목이 같은 카드가 이미 있으면 그 제목 */
  same_title?: string;
}

/** AI가 이어서 해 보자고 내는 다음 일(v3-source-suggestions, v3-split-note). 받을 것이 아니라 누르면 대화로 부탁한다 */
export type SourceSuggestionItem = { label: string; prompt: string; reason?: string };

/** 원문을 나눈 답에 함께 오는 안내(v3-split-note). 받을 것이 아니에요 */
export interface SplitNoteData {
  cards: number;
  left_out: string;
  left_out_lines: number;
  truncated: boolean;
  /** 처음 나눈 카드의 종류별 장수. 예전 답에는 없다 */
  by_kind?: { experience: number; credential: number; perspective: number; artifact: number };
  suggestions?: SourceSuggestionItem[];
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
