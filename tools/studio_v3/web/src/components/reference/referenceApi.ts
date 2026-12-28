import { pendingRead } from '../../utils/pendingRead';
// 참고 글 자체는 로컬 독서 화면에만 머물고 문항에는 choice만 저장한다.
import { createAdviceStore, useRecommendation } from './useRecommendation';
import { req } from '../../api';
import type { FormatExample } from './DocumentExamples';
import type { ApplicationLevel, OutputItem } from '../../types';

export const loadFormats = (kind: FormatExample['kind']) =>
  req<FormatExample[]>('GET', '/rlhf/examples/' + kind);

export const startWithExample = (kind:'cover' | FormatExample['kind'], choice:string, company:string,
                                 role:string, level:ApplicationLevel) =>
  req<{target_id:string; output_id:string}>('POST', '/rlhf/references/start',
    {kind, choice, company:company.trim(), role:role.trim(), application_level:level});

export const saveExample = (id: string, targetId: string, choice: string, expected: string) =>
  req<OutputItem>('POST', '/outputs/' + encodeURIComponent(id) + '/example',
    {target_id:targetId, choice, expected_updated_at:expected});
import type { ReferenceDetail, ReferenceItem, ReferenceListResult, ReferenceQuery } from './ReferencePicker';

/** 회사 · 직무 · 문항과 어디가 맞는지(같은 회사, 동일 업종 …)가 함께 온다. */
export type MatchedReferenceItem = ReferenceItem & { match_reasons?: string[] };
export type MatchedReferenceList = Omit<ReferenceListResult, 'items'> & { items: MatchedReferenceItem[] };

export const rateReference = (detail: ReferenceDetail, liked: boolean) =>
  req<{rating:string}>('POST', '/rlhf/references/like',
    {choice:detail.choice, expected_rating:detail.rating || '', liked});

export const loadReferences = (query: ReferenceQuery, signal?: AbortSignal) =>
  req<MatchedReferenceList>('POST', '/rlhf/references', query, signal);

/** 이 컴퓨터에 합격 글이 한 편도 없는지. 시기에 맞는 글만 없는 것과 가른다. */
export const libraryIsEmpty = async () =>
  (await loadReferences({ question: '', role: '', term: '', year: 'all', liked: false, page: 1, size: 1 })).total === 0;

const openReference = pendingRead<ReferenceDetail>();
export const readReference = (itemKey: string, choice?: string, signal?: AbortSignal) => {
  const body = choice ? { choice } : { item_key: itemKey };
  return openReference(JSON.stringify(body), () => req<ReferenceDetail>('POST', '/rlhf/references/read', body), signal);
};

export const rereadReference = (choice: string, signal?: AbortSignal) =>
  readReference('', choice, signal);

/* ---------- 회사에 맞춘 AI 추천 ---------- */

export type AiRecommendedReferenceItem = MatchedReferenceItem & { ai_reason: string; ai_focus_tip: string };

export interface AiStyleRecommendRequest {
  company: string;
  role?: string;
  question?: string;
  year?: string;
  char_limit?: number;
  count_rule?: string;
  target_id?: string;
  agent?: string;
  force?: boolean;
}

export interface AiStyleRecommendResponse {
  source: 'ai';
  company: string;
  company_style_brief: string;
  preferred_layout: '' | 'short' | 'title' | 'quote' | 'sections';
  agent: string;
  model: string;
  ai_choice?: import('../AiChoiceControl').AiChoice;
  items: AiRecommendedReferenceItem[];
}

/** 승인 창은 req 가 띄운다. 합격 글의 문장은 서버가 보내지 않는다. */
export const recommendReferencesAI = (body: AiStyleRecommendRequest, signal?: AbortSignal) =>
  req<AiStyleRecommendResponse>('POST', '/rlhf/references/recommend-ai', body, signal);

const LAYOUT_NAMES: Record<string, string> = {
  short: '짧은 첫 문장', title: '소제목으로 시작', quote: '따옴표로 시작', sections: '세 문단 이상',
};
export const layoutName = (layout: string) => LAYOUT_NAMES[layout] || '';

/** AI 가 까닭을 적어 고른 글에만 순위를 붙인다. 모자란 자리를 채운 글은 0 이다. */
export const aiRank = (items: AiRecommendedReferenceItem[], index: number) =>
  items[index]?.ai_reason ? items.slice(0, index + 1).filter((x) => x.ai_reason).length : 0;

const advice = createAdviceStore<AiStyleRecommendResponse>();
if (typeof window !== 'undefined') window.addEventListener('jaso:data-restored', advice.clear);

export function useCompanyStyles(ask: AiStyleRecommendRequest, viewId?: string) {
  const company = ask.company.trim();
  const scope = JSON.stringify([company, ask.year || '', ask.target_id || '', viewId || '']);
  const key = JSON.stringify([scope, ask.role || '', ask.question || '', ask.char_limit || 0, ask.count_rule || '', ask.agent || '']);
  return useRecommendation(advice, company, scope, key, {
    label: company + ' 합격 글 추천',
    where: ask.target_id ? { space: 'targets', targetId: ask.target_id,
      ...(viewId ? { targetStep: 'write', docTab: 'cover' } : { targetStep: 'match' }) } : { space: 'home' },
    coverId: viewId,
  }, (force, signal) => recommendReferencesAI({ ...ask, company, ...(force ? { force } : {}) }, signal));
}
