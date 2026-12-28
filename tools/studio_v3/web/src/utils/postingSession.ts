import type { FromUrlPayload } from '../api_target_extra';
import type { TargetItem } from '../types';

export type PostingOptions = {
  input: FromUrlPayload;
  signal?: AbortSignal;
  target?: TargetItem;
  fetchUrl?: boolean;
  images?: boolean;
};
export type PostingResult = { target: TargetItem; research: boolean };
export type PostingSession = PostingOptions & {
  key: number;
  finish: (result: PostingResult | null) => void;
};

// 등록, 홈, 기존 지원서가 한 편집기를 공유한다. 실행 화면 밖의 저장소에 원문을 남기지 않는다.
let current: PostingSession | null = null;
let sequence = 0;
const listeners = new Set<() => void>();
const publish = () => listeners.forEach(fn => fn());
export function subscribePosting(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
export const getPosting = () => current;

export async function requestPosting(options: PostingOptions): Promise<PostingResult | null> {
  if (options.signal?.aborted) return null;
  if (current) throw new Error('먼저 열어 둔 공고를 확인해 주세요.');
  const key = ++sequence;
  return new Promise(resolve => {
    const finish = (result: PostingResult | null) => {
      if (current?.key !== key) return;
      options.signal?.removeEventListener('abort', stop);
      current = null;
      publish();
      resolve(result);
    };
    const stop = () => finish(null);
    current = { ...options, input: { ...options.input }, key, finish };
    options.signal?.addEventListener('abort', stop, { once: true });
    publish();
  });
}
