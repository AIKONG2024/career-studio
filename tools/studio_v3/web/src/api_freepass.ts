import { enc, req } from './api';

export type ReferenceFitStatus = 'good' | 'adapt' | 'mismatch' | 'none';
export type ReferenceSlotAction = 'fill' | 'merge' | 'replace' | 'drop';

export interface ParagraphFlow {
  purpose: string;
  tone?: string;
  intent?: { name: string; question: string; support?: number[]; basis?: string; transfer?: boolean };
  transition: string;
  steps: { role: string; side: string; label: string; link: string; strong: boolean; include?: string[]; also?: string; also_label?: string; basis?: string[] }[];
  changes?: string[];
}

export interface ReferenceFitSlot {
  shared_question?: string;
  move?: string;
  bridge?: string;
  paragraph_note?: string;
  sequence?: ParagraphFlow;
  flow?: ParagraphFlow | null;
  index: number;
  original_role: string;
  action: ReferenceSlotAction;
  target_role: string;
  source_title: string;
  reason: string;
  closing_style: string;
  heading_hint: string;
  share_pct?: number;
  sentence_count?: number;
  beats?: string;
  heading_template?: string;
  heading_len_band?: string;
  opening_cue?: string;
}

/** 고른 합격 글의 겉모양. 예전 서버의 답에는 없다. */
export interface ReferenceDna {
  paragraph_count?: number;
  heading_count?: number;
  heading_styles?: string[];
  heading_template?: string;
  heading_positions?: number[];
  has_quote_hook?: boolean;
  opening_kind?: string;
  opening_label?: string;
  closing_kind?: string;
  closing_label?: string;
  speech_level?: string;
  avg_sentence_chars?: number;
  rhythm_summary?: string;
}

export interface ReferenceFitPlan {
  reference_question?: string;
  correction?: string;
  guidance?: import('./components/write/cover/ReferenceEvidence').ReferenceGuidance;
  paragraph_evidence?: import('./types_decisions').ParagraphEvidence[];
  status: ReferenceFitStatus;
  summary: string;
  original_slot_count: number;
  adapted_slot_count: number;
  original_case_count: number;
  adapted_case_count: number;
  single_case_question: boolean;
  suggest_swap: boolean;
  swap_reason: string;
  slots: ReferenceFitSlot[];
  contract_text: string;
  dna?: ReferenceDna;
}

export type CrossCheckSeverity = 'blocker' | 'warning' | 'info';
export type CrossCheckKind =
  | 'role_escalation'
  | 'period_mismatch'
  | 'number_mismatch'
  | 'duplicate_scene'
  | 'unanchored_cover';

export interface CrossCheckDocRef {
  output_id: string;
  doc_kind: 'cover' | 'resume' | 'portfolio';
  doc_label: string;
  excerpt: string;
  claim: string;
}

export interface CrossCheckConflict {
  id: string;
  severity: CrossCheckSeverity;
  kind: CrossCheckKind;
  title: string;
  detail: string;
  source_id: string;
  source_title: string;
  docs: CrossCheckDocRef[];
  jump_tab: 'cover' | 'resume' | 'portfolio' | 'match';
  jump_output_id: string;
}

export interface CrossCheckReport {
  target_id: string;
  checked_at: string;
  summary: {
    blocker_count: number;
    warning_count: number;
    info_count: number;
    docs_checked: string[];
    passed: boolean;
  };
  conflicts: CrossCheckConflict[];
}

export interface TargetStrategySheet {
  persona_line: string;
  swot_strengths: string[];
  swot_doubt: string;
  swot_silence: string;
  updated_at: string;
}

export const freepassApi = {
  getReferenceFit: (targetId: string, outputId: string, signal?: AbortSignal) =>
    req<ReferenceFitPlan>(
      'GET',
      `/targets/${enc(targetId)}/outputs/${enc(outputId)}/reference-fit`,
      undefined,
      signal,
    ),
  saveReferenceNote: (targetId: string, outputId: string, note: {
    field: string; source_id: string; source_updated_at: string; title: string; text: string;
    reference_pick: string; expected_updated_at: string; target_updated_at: string;
  }) => req<{output: import('./types').OutputItem; source_id: string; pending_numbers: number}>(
    'POST', `/targets/${enc(targetId)}/outputs/${enc(outputId)}/reference-note`, note),
  getCrossCheck: (targetId: string, signal?: AbortSignal) =>
    req<CrossCheckReport>('GET', `/targets/${enc(targetId)}/cross-check`, undefined, signal),
  getTargetStrategy: (targetId: string, signal?: AbortSignal) =>
    req<TargetStrategySheet>('GET', `/targets/${enc(targetId)}/strategy`, undefined, signal),
  saveTargetStrategy: (targetId: string, patch: Partial<TargetStrategySheet>) =>
    req<TargetStrategySheet>('PUT', `/targets/${enc(targetId)}/strategy`, patch),
};
