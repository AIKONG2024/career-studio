import { useEffect, useRef, useSyncExternalStore } from 'react';
import type { AiChoice } from '../AiChoiceControl';
import { choiceFor, matchesChoice, styleScope, subscribeChoice } from '../../utils/aiChoice';
import { startLocalJob, type LocalJob } from '../../utils/localActivity';

type Advice<T> = { busy: boolean; result?: T; on: boolean; message: string };
type Job = Omit<LocalJob, 'id' | 'started'>;

/** 문항과 추천 조건이 같은 요청만 함께 기다린다. 구독 해제는 작업 취소가 아니다. */
export function createAdviceStore<T>() {
  const empty: Advice<T> = { busy: false, on: false, message: '' };
  const states = new Map<string, Advice<T>>();
  const active = new Map<string, { controller: AbortController; end: () => void }>();
  const listeners = new Map<string, Set<() => void>>();
  const read = (key: string) => states.get(key) || empty;
  function trim() {
    if (states.size <= 24) return;
    for (const key of states.keys()) {
      if (!active.has(key) && !listeners.has(key)) states.delete(key);
      if (states.size <= 24) break;
    }
  }
  function update(key: string, value: Advice<T>) {
    states.delete(key);
    states.set(key, value);
    listeners.get(key)?.forEach(fn => fn());
    trim();
  }
  function subscribe(key: string, fn: () => void) {
    const group = listeners.get(key) || new Set();
    group.add(fn);
    listeners.set(key, group);
    return () => {
      group.delete(fn);
      if (!group.size) listeners.delete(key);
      trim();
    };
  }
  async function run(key: string, job: Job, request: (signal: AbortSignal) => Promise<T>) {
    if (active.has(key)) return;
    const controller = new AbortController();
    const end = startLocalJob(job);
    active.set(key, { controller, end });
    update(key, { ...read(key), busy: true, message: '' });
    try {
      const result = await request(controller.signal);
      if (!controller.signal.aborted) update(key, { result, busy: false, on: true, message: '' });
    } catch (error: any) {
      if (controller.signal.aborted) return;
      const message = error?.approvalDeclined ? '' : error?.message || 'AI 추천을 받지 못했어요. 잠시 뒤 다시 시도해 주세요.';
      update(key, { ...read(key), busy: false, message });
    } finally {
      if (active.get(key)?.controller === controller) {
        active.delete(key);
        end();
        trim();
      }
    }
  }
  function clear() {
    for (const { controller, end } of active.values()) {
      controller.abort();
      end();
    }
    active.clear();
    states.clear();
    listeners.forEach(group => group.forEach(fn => fn()));
  }
  function show(key: string, on: boolean) {
    const value = read(key);
    if (value.result) update(key, { ...value, on });
  }
  return { subscribe, read, show, run, clear };
}

export function useRecommendation<T extends { ai_choice?: AiChoice }>(
  store: ReturnType<typeof createAdviceStore<T>>, company: string, scope: string, key: string,
  job: Job, request: (force: boolean, signal: AbortSignal) => Promise<T>,
) {
  // 진행 중에 승인 창에서 AI를 바꾸더라도 같은 작업으로 둔다. 완료된 추천만 실제 승인과 견준다.
  const choiceKey = styleScope(company, job.where?.targetId || undefined);
  const selection = useSyncExternalStore(subscribeChoice, () => choiceFor(choiceKey), () => null);
  const current = useSyncExternalStore(fn => store.subscribe(key, fn), () => store.read(key), () => store.read(key));
  // 같은 화면에서 조건을 고치는 동안만 이전 추천을 표시하고, 다른 문항의 결과는 섞지 않는다.
  const prior = useRef<{ scope: string; key: string }>();
  useEffect(() => {
    if (current.result) prior.current = { scope, key };
    else if (prior.current?.scope !== scope) prior.current = undefined;
  }, [current.result, scope, key]);
  const priorKey = prior.current?.scope === scope && !current.result ? prior.current.key : key;
  const saved = useSyncExternalStore(fn => store.subscribe(priorKey, fn), () => store.read(priorKey), () => store.read(priorKey));
  return {
    company, busy: current.busy, message: current.message,
    result: saved.result, on: saved.on && Boolean(saved.result),
    stale: !!saved.result && (priorKey !== key || !matchesChoice(selection, saved.result.ai_choice)),
    show: (on: boolean) => store.show(priorKey, on),
    run: async (force = false) => {
      if (company) await store.run(key, job, signal => request(force, signal));
    },
  };
}
