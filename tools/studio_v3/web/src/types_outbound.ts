import type { AiChoice } from './components/AiChoiceControl';

export type OutboundScope = 'target' | 'new_target' | 'source' | 'style_recommend' | 'posting_read';

export interface OutboundDestination {
  agent_id: string;
  agent_name: string;
  how: string;
  installed: boolean;
  command: string;
  uses_ai: boolean;
  model?: string;
  model_label?: string;
  effort?: string;
  effort_label?: string;
}

export interface OutboundSendItem {
  id: string;
  label: string;
  detail: string;
  count: number;
  unit: string;
  chars: number;
}

export interface OutboundExtraCalls {
  max_extra: number;
  summary: string;
  details: string[];
}

export interface OutboundSiteItem {
  name: string;
  host: string;
  what_sent: string;
}

export interface OutboundApprovePayload {
  scope: OutboundScope;
  scope_id: string;
  digest: string;
  agent?: string;
  ai_choice?: AiChoice;
  url?: string;
  collect_intel?: boolean;
}

export interface RequestMaterial {
  id: string;
  label: string;
  chars: number;
  can_exclude: boolean;
  excluded: boolean;
  original_chars?: number;
  included_chars?: number;
  excerpt?: string;
  message_id?: string;
  pinned?: boolean;
}

export interface RequestGuard {
  reference_chars?: number;
  reference_question_chars?: number;
  request_key?: string;
  request_notes?: string[];
  inactive_pins?: Array<{ id: string; label: string }>;
  request_parts?: number[];
  too_long?: boolean;
  answer_only?: boolean;
  prompt_limit?: number;
  request_bytes?: number;
  prompt_byte_limit?: number;
  transport_notice?: string;
}

export interface RequestMaterialPreview extends RequestGuard {
  request_items: RequestMaterial[];
  request_total_chars: number;
}

export interface OutboundPreview extends RequestGuard {
  scope: OutboundScope;
  scope_id: string;
  title: string;
  approved: boolean;
  digest: string;
  destination: OutboundDestination;
  sends: OutboundSendItem[];
  total_chars: number;
  request_items?: RequestMaterial[];
  request_total_chars?: number;
  not_sent: string[];
  extra_calls: OutboundExtraCalls;
  browser?: string;
  research_note?: string;
  external_sites: OutboundSiteItem[];
  can: string;
  once_note: string;
  approve_payload: OutboundApprovePayload;
}

export interface OutboundApprovedEntry {
  scope: OutboundScope;
  scope_id: string;
  title: string;
  agent_id: string;
  approved_at: string;
  model_label?: string;
  effort_label?: string;
}

export interface OutboundStatusResponse {
  approved: OutboundApprovedEntry[];
  paths: Record<string, any>[];
}
