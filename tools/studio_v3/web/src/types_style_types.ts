export interface StyleTypeRangeMetric {
  label: string;
  unit: string;
  digits: number;
  p25: number | null;
  p50: number | null;
  p75: number | null;
  text: string;
}

export interface StyleTypeItem {
  id: string;
  qtype: string;
  open_group: string;
  para_group: string;
  rule_label: string;
  criterion: string;
  name: string;
  summary: string;
  skeleton: string[];
  ranges: {
    paragraphs: StyleTypeRangeMetric;
    sentences: StyleTypeRangeMetric;
    sent_len_avg: StyleTypeRangeMetric;
    conn_per_sent: StyleTypeRangeMetric;
    num_sent_pct: StyleTypeRangeMetric;
  };
  subtitle_pct: number;
  essay_count: number;
  like_count: number;
  dislike_count: number;
  reason: string;
}

export interface StyleTypeRecommendation {
  qtype: string;
  detected_qtypes: string[];
  corpus_available: boolean;
  total_qtype_likes: number;
  total_qtype_essays: number;
  selected_style_type_id?: string;
  note: string;
  items: StyleTypeItem[];
}

export interface StyleCheckDeviation {
  key: string;
  label: string;
  value: number | null;
  p25: number | null;
  p75: number | null;
  unit: string;
  direction: 'below' | 'above';
  message: string;
}

export interface StyleCheckResult {
  style_type_id: string;
  style_type_name: string;
  qtype: string;
  in_range_count: number;
  total_metrics: number;
  deviations: StyleCheckDeviation[];
  note: string;
}
