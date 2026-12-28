import { enc, req } from './api';
import type { RecordKind, ServerSeedOmissionNotice } from './components/records/recordPure';
import type { TargetItem } from './types';

interface StartRecordResult {
  target: TargetItem;
  created: boolean;
  seed_notices: Record<string, ServerSeedOmissionNotice>;
}

export function startRecord(targetId: string, kind: RecordKind, sourceIds: string[]) {
  return req<StartRecordResult>('POST', `/targets/${enc(targetId)}/outputs`, { kind, source_ids: sourceIds });
}
