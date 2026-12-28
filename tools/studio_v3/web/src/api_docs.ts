import { enc, req } from './api';
import type { TargetItem } from './types';

export type ResetDocScope = 'resume' | 'portfolio';

export interface ResetBackupRef {
  backup_id: string;
  output_id: string;
  doc_kind: ResetDocScope;
}

export interface RebuildTargetDocResponse extends TargetItem {
  reset_backups?: Partial<Record<ResetDocScope, ResetBackupRef>>;
}

export interface RestoreResetDocResponse {
  restored: boolean;
  backup?: ResetBackupRef;
  scope: ResetDocScope;
  output_id: string;
  backup_id: string;
  target: TargetItem;
}

export interface ImportDocCandidate {
  target_id: string;
  company: string;
  role: string;
  deadline: string;
  updated_at: string;
  output_id: string;
  summary: string;
  content: Record<string, any>;
  application_level?: string;
  preview_source_ids?: string[];
}

export interface ImportDocCandidatesResponse {
  scope: ResetDocScope;
  items: ImportDocCandidate[];
  current?: ImportDocCandidate;
}

export interface ImportDocResponse {
  imported: boolean;
  scope: ResetDocScope;
  from_target_id: string;
  from_company: string;
  from_role: string;
  backup: ResetBackupRef;
  target: TargetItem;
}

export const docsResetApi = {
  rebuildScoped: (targetId: string, scope: ResetDocScope, expectedUpdatedAt: string, reset = true) =>
    req<RebuildTargetDocResponse>('POST', `/targets/${enc(targetId)}/rebuild-docs`, { reset, scope, expected_updated_at: expectedUpdatedAt }),

  restoreReset: (targetId: string, backupId: string, scope: ResetDocScope, expectedUpdatedAt: string) =>
    req<RestoreResetDocResponse>('POST', `/targets/${enc(targetId)}/restore-reset-doc`, {
      backup_id: backupId,
      expected_updated_at: expectedUpdatedAt,
      scope,
    }),

  listImportCandidates: (targetId: string, scope: ResetDocScope) =>
    req<ImportDocCandidatesResponse>('GET', `/targets/${enc(targetId)}/import-doc-candidates?scope=${enc(scope)}`),

  importFromTarget: (targetId: string, sourceTargetId: string, scope: ResetDocScope, expectedUpdatedAt: string, sourceUpdatedAt: string) =>
    req<ImportDocResponse>('POST', `/targets/${enc(targetId)}/import-doc`, {
      source_target_id: sourceTargetId,
      expected_updated_at: expectedUpdatedAt,
      expected_source_updated_at: sourceUpdatedAt,
      scope,
    }),
};
