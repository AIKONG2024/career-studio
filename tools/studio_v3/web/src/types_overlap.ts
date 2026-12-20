export interface OverlapSourceLabel {
  company: string;
  pass_year: number | null;
  role_group: string;
  q_type: string;
}

export interface OverlapSpan {
  start: number;
  end: number;
  norm_len: number;
  raw_len: number;
  level: 'overlap' | 'short';
  excerpt: string;
  is_common: boolean;
  common_reason: string;
  match_count: number;
  source: OverlapSourceLabel;
}

export interface OverlapCheckResult {
  output_id?: string;
  corpus_available: boolean;
  corpus_docs: number;
  corpus_entries: number;
  message: string;
  thresholds: {
    overlap: number;
    short: number;
    common_min_docs: number;
  };
  overlap_count: number;
  short_count: number;
  common_count: number;
  short_common_count: number;
  max_overlap_chars: number;
  elapsed_ms: number;
  overlaps: OverlapSpan[];
  shorts: OverlapSpan[];
}
