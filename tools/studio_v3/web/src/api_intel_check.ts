import { req } from './api';
import type { NumberCheckReport } from './types_proposals';

export type IntelEditSection =
  | 'company_summary'
  | 'financial'
  | 'revenue_mix'
  | 'disclosures'
  | 'role_must_knows';

export interface IntelUnrecordedDetail {
  shown: string;
  where: string;
  sentence: string;
  edit_section: IntelEditSection;
  item_index: number | null;
}

export interface IntelUnfoundQuote {
  kind: 'must' | 'nice';
  item_index: number;
  field: 'quote' | 'evidence_quote';
  text: string;
  quote: string;
}

export interface IntelCheckReport extends NumberCheckReport {
  unrecorded_details?: IntelUnrecordedDetail[];
  acknowledged_count?: number;
  acknowledged_numbers?: string[];
  acknowledged_disclosures?: string[];
  quotes_total?: number;
  quotes_unfound?: IntelUnfoundQuote[];
}

export function checkTargetIntel(targetId: string, data?: Record<string, any>): Promise<IntelCheckReport> {
  return req<IntelCheckReport>('POST', '/chat/numbers-check', {
    kind: 'target_intel',
    target_id: targetId,
    ...(data ? { data } : {}),
  });
}

export function disclosureAckKey(title: string, date?: string): string {
  const t = String(title || '').trim();
  const d = String(date || '').trim();
  return d ? `${t}|${d}` : t;
}
