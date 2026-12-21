export type OutboundScope = 'target' | 'new_target' | 'source';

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
  url?: string;
  collect_intel?: boolean;
}

export interface RequestMaterial {
  id: string;
  label: string;
  chars: number;
  can_exclude: boolean;
  excluded: boolean;
}

export interface RequestMaterialPreview {
  request_items: RequestMaterial[];
  request_total_chars: number;
}

export interface OutboundPreview {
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
}

export interface OutboundStatusResponse {
  approved: OutboundApprovedEntry[];
  paths: Record<string, any>[];
}
