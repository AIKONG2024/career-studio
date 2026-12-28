import { pendingRead } from '../../utils/pendingRead';
// 이력서·포트폴리오 실제 공개 레퍼런스 API 클라이언트 및 공용 타입.
// 원문은 로컬 독서 화면에만 머물고, 서류에는 `docref:<item_key>@<24hex>` 토큰만 저장한다.
import { createAdviceStore, useRecommendation } from './useRecommendation';
import { req } from '../../api';
import type { ApplicationLevel } from '../../types';

export type DocRefKind = 'resume' | 'portfolio';
export type CareerLevelFilter = '' | 'all' | 'entry' | 'experienced' | 'common';

export const CAREER_LEVEL_LABELS: Record<string, string> = {
  all: '전체',
  entry: '신입',
  experienced: '경력',
  common: '공통',
};

export const DOC_LAYOUT_LABELS: Record<DocRefKind, Record<string, string>> = {
  resume: {
    '1p_compact': '1페이지 압축형',
    career_impact: '경력 성과형',
    project_deep: '프로젝트 중심형',
    skill_matrix: '기술·문제해결형',
  },
  portfolio: {
    problem_case: '문제해결 케이스형',
    tech_arch: '아키텍처·시스템형',
    visual_deck: '작업물·시각 중심형',
    metrics_growth: '실험·지표 개선형',
  },
};

export const DOCREF_PREFIX = 'docref:';

export const isDocRefChoice = (choice?: string | null): boolean =>
  typeof choice === 'string' && choice.startsWith(DOCREF_PREFIX);

export interface DocBlueprint {
  kind: DocRefKind;
  page_estimate?: string;
  section_order?: string[];
  section_count?: number;
  avg_bullets_per_item?: number;
  avg_bullet_chars?: number;
  impact_style?: string;
  impact_style_label?: string;
  skill_format?: string;
  skill_format_label?: string;
  slide_count_est?: number;
  flow_slots?: string[];
  project_slots?: string[];
  avg_bullets_per_slide?: number;
  density?: string;
  density_label?: string;
  steps: string[];
  summary_line: string;
  guidance?: string;
}

export interface DocReferenceSection {
  heading: string;
  kind?: string;
  slot?: string;
  slide_no?: number;
  bullets?: string[];
  text?: string;
}

export interface DocReferenceItem {
  item_key: string;
  choice: string;
  kind: DocRefKind;
  title: string;
  company: string;
  role: string;
  role_group: string;
  career_level: 'entry' | 'experienced' | 'common';
  career_level_label: string;
  career_evidence?: string;
  year: number;
  source: string;
  source_name: string;
  layout_type: string;
  layout_label: string;
  pii_checked: boolean;
  preview: string;
  rating: '' | 'like' | 'dislike' | 'skip';
  match_reasons?: string[];
  blueprint: DocBlueprint;
  ai_reason?: string;
  ai_focus_tip?: string;
}

export interface DocReferenceDetail extends DocReferenceItem {
  sections: DocReferenceSection[];
  body: string;
  blueprint_text: string;
  source_note: string;
}

export interface DocReferenceQuery {
  kind: DocRefKind;
  career_level?: CareerLevelFilter;
  role_group?: string;
  role?: string;
  company?: string;
  layout?: string;
  year?: string;
  term?: string;
  liked?: boolean;
  page?: number;
  size?: number;
}

export interface DocReferenceFacets {
  levels: Record<string, number>;
  role_groups: { name: string; count: number }[];
  layouts: { id: string; label: string; count: number }[];
}

export interface DocReferenceListResult {
  kind: DocRefKind;
  total: number;
  corpus_total: number;
  page: number;
  size: number;
  has_more: boolean;
  facets: DocReferenceFacets;
  items: DocReferenceItem[];
}

export type DocAiRecommendedItem = DocReferenceItem & {
  ai_reason: string;
  ai_focus_tip: string;
};

export interface DocAiRecommendRequest {
  kind: DocRefKind;
  company: string;
  role?: string;
  career_level?: ApplicationLevel;
  year?: string;
  target_id?: string;
  agent?: string;
  force?: boolean;
}

export interface DocAiRecommendResponse {
  source: 'ai';
  kind: DocRefKind;
  company: string;
  company_style_brief: string;
  preferred_layout: string;
  agent: string;
  model: string;
  ai_choice?: import('../AiChoiceControl').AiChoice;
  items: DocAiRecommendedItem[];
}

export const loadDocReferences = (query: DocReferenceQuery, signal?: AbortSignal) =>
  req<DocReferenceListResult>('POST', '/rlhf/doc-references', query, signal);

const openDocument = pendingRead<DocReferenceDetail>();
export const readDocReference = (itemKey: string, choice?: string, signal?: AbortSignal) => {
  const body = choice ? { choice } : { item_key: itemKey };
  return openDocument(JSON.stringify(body), () => req<DocReferenceDetail>('POST', '/rlhf/doc-references/read', body), signal);
};

export const rateDocReference = (detail: Pick<DocReferenceDetail, 'choice' | 'rating'>, liked: boolean) =>
  req<{ rating: string }>('POST', '/rlhf/doc-references/like', {
    choice: detail.choice,
    expected_rating: detail.rating || '',
    liked,
  });

export const recommendDocReferencesAI = (body: DocAiRecommendRequest, signal?: AbortSignal) =>
  req<DocAiRecommendResponse>('POST', '/rlhf/doc-references/recommend-ai', body, signal);

export const docLayoutLabel = (kind: DocRefKind, layout: string) =>
  DOC_LAYOUT_LABELS[kind]?.[layout] || layout || '';

const advice = createAdviceStore<DocAiRecommendResponse>();
if (typeof window !== 'undefined') window.addEventListener('jaso:data-restored', advice.clear);

export function useDocCompanyStyles(ask: DocAiRecommendRequest) {
  const company = ask.company.trim();
  const scope = JSON.stringify([ask.kind, company, ask.year || '', ask.target_id || '']);
  const key = JSON.stringify([scope, ask.role || '', ask.career_level || '', ask.agent || '']);
  return useRecommendation(advice, company, scope, key, {
    label: company + (ask.kind === 'resume' ? ' 이력서 추천' : ' 포트폴리오 추천'),
    where: ask.target_id ? { space: 'targets', targetId: ask.target_id, targetStep: 'write', docTab: ask.kind }
      : { space: 'style' },
  }, (force, signal) => recommendDocReferencesAI({ ...ask, company, ...(force ? { force } : {}) }, signal));
}
