import type { SourceNumber } from './types_numbers';

export type ThemeMode = 'paper' | 'tomoshibi';
export type SourceKind = 'experience' | 'credential' | 'perspective' | 'artifact';
export type SourceStatus = 'draft' | 'confirmed';

export interface AgentInstallGuide {
  id: string;
  name: string;
  mac: string[];
  windows: string[];
  login_cmd: string;
  login_guide: string;
  docs_url: string;
}

export interface AgentInfo {
  id: string;
  name: string;
  how: string;
  installed: boolean;
  streaming?: boolean;
  install_guide?: AgentInstallGuide;
}

export interface AiAgentOptions {
  model: string;
  effort: string;
}

export interface V3Settings {
  agent: string;
  theme: ThemeMode | 'system';
  dart_api_key: string;
  ai_options?: {
    claude: AiAgentOptions;
    codex: AiAgentOptions;
    gemini?: AiAgentOptions;
  };
  last_used_models?: {
    claude: string;
    codex: string;
    gemini?: string;
  };
  profile: {
    name: string;
    role: string;
    contact: string;
    link: string;
  };
}

export interface HealthData {
  ok: boolean;
  version: number;
  db_dir: string;
  agents: AgentInfo[];
  platform?: 'mac' | 'windows' | 'other';
  settings: V3Settings;
  job_groups: { name: string; meaning: string }[];
  chrome_available: boolean;
}

export interface AttachmentItem {
  id: string;
  stored: string;
  name: string;
  size: number;
  is_image: boolean;
  url: string;
  added_at: string;
}

export interface SourceItem {
  id: string;
  kind: SourceKind;
  title: string;
  org: string;
  period: string;
  status: SourceStatus;
  blocks: Record<string, string>;
  numbers?: SourceNumber[];
  tags: string[];
  attachments: AttachmentItem[];
  origin_ref: string;
  created_at: string;
  updated_at: string;
}

export interface FinancialPoint {
  period: string;
  revenue_num?: number;
  op_num?: number;
  unit?: string;
  revenue_label?: string;
  op_label?: string;
  margin_pct?: number;
  note?: string;
}

export interface RevenueSegment {
  segment: string;
  share_pct: number;
  scale_label?: string;
  trend?: string;
}

export interface TargetIntel {
  research_items?: import('./components/intelligence/CompanyBrief').ResearchBrief['items'];
  company_summary?: {
    name?: string;
    industry?: string;
    one_liner?: string;
    official_terms?: string[];
    financial_series?: FinancialPoint[];
    revenue_mix?: RevenueSegment[];
    cashflow_health?: {
      operating?: string;
      investing?: string;
      financing?: string;
      verdict?: string;
      explain?: string;
    };
    competitor_and_market?: {
      competitors?: string[];
      edge?: string;
      risk?: string;
    };
    recent_disclosures?: {
      source: string;
      date?: string;
      title: string;
      impact?: string;
      url?: string;
    }[];
    strategic_focus?: string[];
  };
  role_must_knows?: {
    category?: string;
    title: string;
    fact?: string;
    how_to_use?: string;
  }[];
  posting_breakdown?: {
    mission?: string;
    deadline?: string;
    must_haves?: { text: string; match: string; source_id?: string; evidence?: string }[];
    nice_to_haves?: { text: string; match: string; source_id?: string; evidence?: string }[];
  };
  strategy?: {
    one_sentence?: string;
    recommended_source_ids?: string[];
    attack_points?: { title: string; why_company_cares?: string; source_title?: string; how_to_frame?: string }[];
    watch_outs?: string[];
    interview_questions?: { question: string; hint?: string }[];
  };
}

export interface DartTableData {
  company: string;
  basis: string;
  unit: string;
  rcept_no: string;
  years: { year: number; revenue: string; op: string; net: string }[];
}

export interface CollectedBundle {
  review_needed?: boolean;
  previous_financials?: boolean;
  official_site?: { state: string; url: string; attempts: number; missed?: string[] };
  company: string;
  collected_at: string;
  aside_available: boolean;
  browser?: string;
  browser_available?: boolean;
  browser_notice?: string;
  research_engine?: 'aside' | 'ai_web_search' | 'opendart_only';
  research_agent?: string;
  research_followups?: string[];
  unsafe_skipped?: number;
  pdf_skipped?: { url: string; reason: string }[];
  /** 마지막 모으기에서 아무것도 못 얻은 까닭. 모였으면 없어요 */
  empty_reason?: string;
  /** 그때 그대로 둔, 전에 모은 자료 수 */
  kept_previous?: number;
  opendart_has_key?: boolean;
  opendart_candidates?: string[];
  dart_table?: DartTableData;
  /** OpenDART 가 준 종목코드와 회사 홈페이지 · IR 주소. 준 것만 있어요 */
  stock_code?: string;
  home_url?: string;
  ir_url?: string;
  opendart_enabled: boolean;
  opendart_note?: string;
  dart_url: string;
  kind_url: string;
  sminfo_url?: string;
  counts: { dart: number; kind: number; fetched_pages: number; total_sources: number; user_added?: number; ai_web_sources?: number;
    official_pages?: number; external_pages?: number; summaries?: number; previous?: number };
  sources: { kind: string; title: string; url: string; file?: string; snippet?: string; chars?: number; published_at?: string;
    fetched_at?: string; other_company?: boolean; via?: string; official_section?: string; previous?: boolean;
    outdated?: boolean; confirmed_home?: boolean; body_excerpt?: string; analysis_excerpt?: string;
    analysis_state?: 'sent' | 'cited' | 'excluded' }[];
}

export interface OutputItem {
  resume_linked_source_ids?: string[];
  legacy_bullets_by_source?: Record<string, string[]>;
  shape_notice?: string[];
  id: string;
  target_id: string;
  kind: 'cover' | 'resume' | 'portfolio' | 'career' | 'project';
  sort_order: number;
  title: string;
  limit_chars: number | null;
  count_rule: string;
  content: any;
  updated_at: string;
}

export interface RequirementCoverage {
  kind: string;
  text: string;
  match: string;
  source_id: string;
  source_title: string;
  questions: number[];
}

export type ApplicationLevel = '' | 'entry' | 'experienced';
export type GuidedStep = 'research' | 'match' | 'write' | 'submit';
export type DecisionStatus = '' | 'go' | 'focus' | 'hold';

export interface IntelMetrics {
  revenue_label: string;
  op_label: string;
  margin_pct: number | null;
  req_total: number;
  req_met: number;
  req_partial: number;
  req_gap: number;
  official_terms_count: number;
  watch_outs_count: number;
  has_financials: boolean;
  research_engine: string;
}

export interface TargetItem {
  research_brief?: import('./components/intelligence/CompanyBrief').ResearchBrief;
  application_level?: ApplicationLevel;
  user_research_notes?: string;
  has_user_notes?: boolean;
  research_ready?: boolean;
  guided_step?: GuidedStep;
  decision_status?: DecisionStatus;
  decision_memo?: string;
  intel_metrics?: IntelMetrics;
  cover_summary?: { total: number; done: number; writing: number; empty: number; over: number };
  result?: { result: string; interview_date: string };
  requirement_coverage?: RequirementCoverage[];
  ai_notice?: string[];
  /** 저장된 모양이 달라 비워 보인 칸의 이름(읽을 때만) */
  shape_notice?: string[];
  id: string;
  company: string;
  role: string;
  job_group: string;
  deadline: string;
  dday: number | null;
  url: string;
  posting_text: string;
  posting_focus?: { duties: string[]; required: string[]; preferred: string[]; role_count: number };
  stage: string;
  intel: TargetIntel | null;
  collected: CollectedBundle | null;
  has_intel: boolean;
  linked_source_ids: string[];
  /** 이력서에서만 고른 경험 ID(상세 응답만). 포트폴리오 화면·제안에서는 뺀다. 없으면 빈 목록으로 본다 */
  resume_only_source_ids?: string[];
  cover_count?: number;
  has_resume?: boolean;
  has_portfolio?: boolean;
  outputs?: OutputItem[];
  created_at: string;
  updated_at: string;
}

/** 목록(targets?brief=1)이 주는 모양. 공고 원문과 모은 자료는 하나를 열 때만 받고, intel 은 한 줄 요약만 들어 있다. */
export type TargetBrief = Omit<TargetItem, 'posting_text' | 'collected' | 'intel'> & {
  intel: { strategy?: { one_sentence?: string } } | null;
};

export interface ChatPatch {
  kind: string;
  data: any;
  proposal_id?: string;
  proposal_status?: 'pending' | 'accepted' | 'edited' | 'discarded';
  decided_at?: string;
}

export interface ChatMessage {
  id: string;
  reference_question?: string;
  role: 'user' | 'assistant';
  text: string;
  patches?: ChatPatch[];
  citations?: Array<{title: string; quote: string; url: string}>;
  agent?: string;
  model?: string;
  at?: string;
}

export interface ChatSession {
  scope_key: string;
  agent: string | null;
  cli_session_id: string | null;
  messages: ChatMessage[];
  updated_at: string;
}

// ==================== RLHF (1단계 합격작 문체 선별 · 2단계 내 초안 피드백) ====================

export interface RlhfHighlightTag {
  id: string;
  label: string;
  polarity: 'good' | 'bad';
}

export interface RlhfHighlight {
  sent_idx: number;
  tag: string;
  label?: string;
  polarity?: 'good' | 'bad';
  note?: string;
}

export interface CorpusListItem {
  item_key: string;
  company: string;
  role: string;
  role_group: string;
  pass_year: number;
  season: string;
  question: string;
  qtypes: string[];
  preview: string;
  chars: number;
  has_subtitle: boolean;
  sent_len_med: number;
  has_trial: boolean;
  has_reflect: boolean;
  rating: '' | 'like' | 'dislike' | 'skip';
  highlight_count: number;
  note: string;
}

export interface CorpusListResponse {
  total_corpus: number;
  filtered_total: number;
  page: number;
  page_size: number;
  total_pages: number;
  stats: {
    reviewed: number;
    liked: number;
    disliked: number;
    skipped: number;
    highlighted_docs: number;
    highlight_count: number;
  };
  facets: {
    role_groups: { name: string; count: number }[];
    qtypes: { name: string; count: number }[];
    years: { name: string; count: number }[];
  };
  highlight_tags: RlhfHighlightTag[];
  items: CorpusListItem[];
}

export interface CorpusSentence {
  idx: number;
  para_idx: number;
  text: string;
  chars: number;
}

export interface CorpusDetail {
  item_key: string;
  company: string;
  role: string;
  role_group: string;
  pass_year: number;
  season: string;
  spec: string;
  question: string;
  qtypes: string[];
  meta: {
    chars: number;
    has_subtitle: boolean;
    para_count: number;
    sent_count: number;
    sent_len_med: number;
    sent_len_avg: number;
    num_count: number;
    open_cat: string;
    end_cat: string;
    has_trial: boolean;
    has_reflect: boolean;
  };
  subtitle: string;
  has_subtitle: boolean;
  paragraphs: { para_idx: number; sentences: CorpusSentence[] }[];
  sentences: CorpusSentence[];
  rating: '' | 'like' | 'dislike' | 'skip';
  highlights: RlhfHighlight[];
  note: string;
  highlight_tags: RlhfHighlightTag[];
}

export interface DraftFeedbackItem {
  id: string;
  kind: 'sentence' | 'ab_choice';
  target_id: string;
  output_id: string;
  qtype: string;
  polarity: string;
  sentence_text: string;
  reason_tag: string;
  note: string;
  chosen_style: string;
  rejected_style: string;
  chosen_excerpt: string;
  rejected_excerpt: string;
  created_at: string;
}

export interface RlhfBlueprintOption {
  id: string;
  name: string;
  short: string;
  desc: string;
  target_paras?: string;
}

export interface RlhfProfile {
  active: boolean;
  blueprints?: RlhfBlueprintOption[];
  corpus: {
    liked_count: number;
    disliked_count: number;
    highlight_good_count: number;
    highlight_bad_count: number;
    subtitle_pct: number | null;
    sent_len_med: number | null;
    para_med: number | null;
    para_len_med?: number | null;
    one_sent_para_pct?: number | null;
    good_sent_len_med?: number | null;
    bad_sent_len_med?: number | null;
    trial_pct: number | null;
    reflect_pct: number | null;
    top_openings: { name: string; count: number }[];
    top_endings: { name: string; count: number }[];
    top_highlight_tags: { name: string; count: number }[];
    contrast_metrics?: { id: string; label: string; good_pct: number; bad_pct: number; diff: number }[];
    contrast_prefer?: string[];
    contrast_avoid?: string[];
    user_good_notes: string[];
    user_bad_notes: string[];
  };
  overrides?: {
    subtitle_pref: 'none' | 'yes' | 'optional';
    default_blueprint_id?: string;
    active_rules: string[];
  };
  draft: {
    total_count: number;
    good_sentence_count: number;
    bad_sentence_count: number;
    ab_choice_count: number;
    top_good_tags: { name: string; count: number }[];
    top_bad_tags: { name: string; count: number }[];
    ab_styles: { name: string; count: number }[];
    recent_items: DraftFeedbackItem[];
  };
  prompt_block: string;
}
