export interface DecisionStep {
  do: string;
  why: string;
  basis: string;
}

export interface DecisionTypeItem {
  key: string;
  id: string;
  group: string;
  name: string;
  one_line: string;
  seen: {
    like: number;
    note: string;
    text: string;
  };
  decisions: DecisionStep[];
}

export interface PlanFieldSpec {
  key: 'claim' | 'scene' | 'link' | 'leave_out' | 'ask_me' | string;
  label: string;
  ask: string;
  why: string;
  from: string;
}

export interface PlanSpec {
  intro: string;
  fields: PlanFieldSpec[];
  answer_field?: PlanFieldSpec;
}

export interface DecisionCheckSpec {
  key: string;
  ask: string;
  look: string;
  why: string;
  basis: string;
}

export interface DecisionAvoidItem {
  what: string;
  seen: string;
}

export interface PlanAskAnswer {
  question: string;
  answer: string;
}

export interface ParagraphEvidence {
  index: number;
  source_id: string;
  field: string;
  sentence: number;
  mark: string;
}

export interface PlanChange {
  field: 'claim' | 'scene' | 'link' | 'leave_out' | 'correction' | 'paragraph';
  index?: number;
  text: string;
}

export interface ParagraphNote {
  index: number;
  text: string;
}

export interface CoverPlanData {
  correction?: string;
  paragraph_notes?: ParagraphNote[];
  paragraph_evidence?: ParagraphEvidence[];
  claim: string;
  scene: string;
  scene_source_id?: string;
  scene_source_title?: string;
  scene_source_valid?: boolean;
  scene_warning?: string;
  link: string;
  leave_out: string;
  ask_me: string;
  ask_answers?: PlanAskAnswer[];
  updated_at?: string;
}

export interface CompareStats {
  total: number;
  decision_plan: number;
  baseline: number;
  summary: string;
}

export interface DecisionTypesResponse {
  available: boolean;
  qtype: string;
  detected_qtypes: string[];
  fallback_group: string;
  note: string;
  items: DecisionTypeItem[];
  plan: PlanSpec;
  checks: DecisionCheckSpec[];
  avoid: DecisionAvoidItem[];
  basis?: {
    caution?: string;
    sources?: string[];
  };
  selected_decision_type_id?: string;
  saved_plan?: CoverPlanData | null;
  compare_stats?: CompareStats;
}

export interface DraftCheckEvalItem {
  key: string;
  ask: string;
  look: string;
  why: string;
  basis: string;
  ai_answer: string;
  ai_where: string;
  server_note: string;
}

export interface DraftChecksResult {
  ai_notice: string;
  has_ai_answers: boolean;
  items: DraftCheckEvalItem[];
}

export interface CompareSlotItem {
  slot: 'a' | 'b';
  label: string;
  text: string;
  similarity?: any;
  style_check?: any;
  decision_checks?: DraftChecksResult;
}

export interface CompareRevealInfo {
  chosen_slot: 'a' | 'b';
  chosen_method: 'decision_plan' | 'baseline';
  chosen_label: string;
  other_label: string;
  slot_labels: { a: string; b: string };
  stats: CompareStats;
}
