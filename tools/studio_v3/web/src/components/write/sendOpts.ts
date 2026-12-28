// 단추로 부탁할 때 말과 함께 가는 약속(계획만 · 고른 문장만 …).
// 말만 다시 보내면 약속이 빠져 글 전체의 초안이 오므로, 다시 보내는 길은 모두 이 약속을 함께 넘겨요.
import type { CoverPlanData } from '../../types_decisions';

export interface SendOpts {
  readerReview?: boolean;
  replyOnly?: boolean; // 이번에 직접 입력한 상담만. 재시도는 실제 전송한 제외 목록을 따른다.
  abMode?: boolean;
  planMode?: boolean;
  compareMode?: boolean;
  writeNew?: boolean;
  fastTrack?: boolean;
  coverPlanOverride?: CoverPlanData;
  rewriteSentences?: string[];
  rewriteAt?: number[]; // 그 문장이 글에서 몇 번째인지(0부터). 같은 문장이 또 있어도 고른 자리만 바꿔요
  excludeItems?: string[]; // 실패·중단 재시도 시 사용자가 제외했던 자료 경계를 그대로 복원해요
}

/** 경험을 고르거나 보강하는 상담이면 채팅 칸에서 ‘답변만’을 미리 켠다.
 * 다른 경험을 언급했다는 이유만으로 새 글을 요청하지 않는다. 보내기 전 사용자가 바꿀 수 있다. */
export function asksForExperienceAdvice(text: string): boolean {
  const msg = text.trim();
  if (!/(경험|사례|소재|장면|근거|이력|재료|자료|무엇을\s*(?:더|써)|뭘\s*(?:더|써)|빠진|부족한)/.test(msg)) return false;
  const edit = /(?:써|적어|작성해|고쳐|바꿔|만들어|다듬어|줄여|늘려|붙여)\s*(?:봐|줘|주|줄|볼래|[.!。]*$)/;
  const draft = /(?:초안|수정안|새\s*글|자소서)(?:을|를|도|만)?\s*(?:써|만들|보여|부탁|주세요)|계획대로|다시\s*(?:쓰|작성)|재작성해/;
  if (edit.test(msg) || draft.test(msg)) return false;
  const discuss = /(?:추천|논의|상담|의논|설명|질문|조언|비교|검토)\s*(?:해|하|좀|부탁)|알려\s*(?:줘|주|줄)/;
  const question = /[?？]$|(?:고르|골라|필요|모자라|부족|좋|맞|있|없|쓰|넣|적|보강|채우|추가).{0,18}(?:궁금|고민|까요|나요|을지|는지)/;
  return discuss.test(msg) || question.test(msg);
}

/** ‘답변만’은 전송 한 번에만 적용한다. 다른 제외 항목은 그대로 둔다. */
export function requestItemsForSend(stored: string[], opts?: SendOpts): string[] {
  if (opts?.excludeItems !== undefined) return opts.excludeItems;
  const items = stored.filter(id => id !== 'draft_instructions');
  return opts?.replyOnly ? [...items, 'draft_instructions'] : items;
}

/** 보냈으면 true. 보내지 않기로 했거나 보낼 수 없었으면 false */
export type SendAI = (overrideMsg?: string, opts?: SendOpts, retry?: boolean) => Promise<boolean>;

/** 요청에서 부탁한 방식만 뽑은 것. 서버가 못 쓴 답에 남기는 것(ai_reply_guard.remember_ask)과 같은 이름이에요 */
export type AskedWay = Partial<Record<'reader_review' | 'plan_mode' | 'ab_mode' | 'compare_mode' | 'write_new' | 'fast_track' | 'rewrite_sentences' | 'rewrite_at' | 'exclude_items', any>>;
const ASK_KEYS = ['reader_review', 'plan_mode', 'ab_mode', 'compare_mode', 'write_new', 'fast_track', 'rewrite_sentences', 'rewrite_at', 'exclude_items'] as const;

export function askedWay(payload: Record<string, any>): AskedWay | undefined {
  const asked = ASK_KEYS
    .filter((k) => {
      const v = payload[k];
      return Array.isArray(v) ? v.length > 0 : Boolean(v);
    })
    .map((k) => [k, payload[k]]);
  return asked.length ? Object.fromEntries(asked) : undefined;
}

export function optsFromAsk(asked?: AskedWay | null): SendOpts | undefined {
  if (!asked) return undefined;
  return {
    ...(asked.reader_review ? { readerReview: true } : {}),
    planMode: Boolean(asked.plan_mode),
    abMode: Boolean(asked.ab_mode),
    compareMode: Boolean(asked.compare_mode),
    ...(asked.write_new ? { writeNew: true } : {}),
    ...(asked.fast_track ? { fastTrack: true } : {}),
    ...(Array.isArray(asked.rewrite_sentences) && asked.rewrite_sentences.length ? { rewriteSentences: asked.rewrite_sentences } : {}),
    ...(Array.isArray(asked.rewrite_at) && asked.rewrite_at.length ? { rewriteAt: asked.rewrite_at } : {}),
    ...(Array.isArray(asked.exclude_items) && asked.exclude_items.length ? { excludeItems: asked.exclude_items } : {}),
  };
}
