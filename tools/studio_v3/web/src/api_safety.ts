import { enc, req } from './api';

export interface AppSheetCompanyCheck {
  company: string | null;
  same: string[];
  kin: string[];
  other: string[];
}

export interface AppSheetCitedSource {
  id: string;
  title: string;
  deleted: boolean;
  trash_bundle_id: string | null;
}

export interface AppSheetQuestionItem {
  interview_notes?: string[];
  id: string;
  index: number;
  title: string;
  title_blank: boolean;
  text: string;
  limit_chars: number | null;
  count_rule: string;
  chars_with_space: number;
  chars_no_space: number;
  over_chars: number;
  counted?: number;
  unit?: string;
  status: 'empty' | 'ok' | 'over';
  company_check: AppSheetCompanyCheck;
  has_other_company: boolean;
  has_kin_company: boolean;
  cited_sources: AppSheetCitedSource[];
  has_deleted_source: boolean;
  issues: string[];
}

export interface AppSheetRepeatedSource {
  id: string;
  title: string;
  question_indices: number[];
}

export interface AppSheetData {
  interview_questions?: { question: string; hint: string }[];
  uncovered_requirements?: { kind: string; text: string; match: string; source_title: string }[];
  ai_notice?: string[];
  target_id: string;
  company: string;
  role: string;
  deadline: string;
  dday: number | null;
  company_known: boolean;
  question_count: number;
  filled_count: number;
  empty_count: number;
  over_count: number;
  other_company_question_count: number;
  total_chars_with_space: number;
  repeated_sources: AppSheetRepeatedSource[];
  items: AppSheetQuestionItem[];
}

export interface TrashItem {
  bundle_id: string;
  kind: 'source' | 'target' | 'output';
  kind_label: string;
  original_id: string;
  title: string;
  subtitle: string;
  deleted_at: string;
  parent_target_id?: string | null;
  parent_missing?: boolean;
}

export interface TrashRestoreResult {
  restored: boolean;
  kind: 'source' | 'target' | 'output';
  id: string;
  original_id: string;
  reassigned: boolean;
  target_id?: string;
  item?: any;
}

export interface ProposalUndoInfo {
  undo_id: string;
  scope_key: string;
  kind: string;
  label: string;
  created_at: string;
}

export interface ProposalUndoStatus {
  available: boolean;
  undo: ProposalUndoInfo | null;
}

export interface ProposalUndoResult {
  undone: boolean;
  undo_id: string;
  scope_key: string;
  kind: string;
  label: string;
  result: any;
}

export const safetyApi = {
  getAppSheet: (targetId: string) =>
    req<AppSheetData>('GET', `/targets/${enc(targetId)}/app-sheet`),

  listTrash: () => req<{ items: TrashItem[] }>('GET', '/trash'),

  restoreTrash: (bundleId: string) =>
    req<TrashRestoreResult>('POST', '/trash/restore', { bundle_id: bundleId }),

  getProposalUndo: (scopeKey: string) =>
    req<ProposalUndoStatus>('GET', `/chat/proposals/undo?scope_key=${enc(scopeKey)}`),

  undoProposal: (scopeKey: string, undoId: string) =>
    req<ProposalUndoResult>('POST', '/chat/proposals/undo', {
      scope_key: scopeKey,
      undo_id: undoId,
    }),
};
