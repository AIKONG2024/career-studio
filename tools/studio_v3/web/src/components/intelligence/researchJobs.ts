import { useSyncExternalStore } from 'react';
import { registerSaveGuard } from '../../utils/saveGuard';

/**
 * 지원할 곳마다 이어지는 기업조사(자료 모으기 → AI 분석). 화면을 떠나도 다음 단계로 이어지게, 화면이 아니라 여기에 둬요.
 * 이 창의 메모리에만 있어서 새로 고치거나 창을 닫으면 사라져요. 서버에서 이미 도는 실행은 bgRunsStore 가 알려요.
 */
export interface ResearchJob {
  readonly targetId: string;
  /** 사람이 그만두었는지. 화면을 떠난 것과 달라요 */
  stopped: boolean;
}

const jobs = new Map<string, { job: ResearchJob; steps: readonly string[] }>();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((fn) => fn());
// 옮겨 다니는 것은 막지 않아요. 도는 동안 프로그램을 새 판으로 바꾸지만 않게 해요
const guard = { keptOnMove: true, isDirty: () => false, isStreaming: () => jobs.size > 0 };

export const hasResearchJob = (targetId: string): boolean => jobs.has(targetId);

/** 같은 지원할 곳에 이미 도는 것이 있으면 새로 만들지 않아요. 다른 지원할 곳은 함께 돌 수 있어요 */
export function beginResearchJob(targetId: string, steps: readonly string[]): ResearchJob | undefined {
  if (jobs.has(targetId)) return undefined;
  registerSaveGuard('research-jobs', guard);
  const job: ResearchJob = { targetId, stopped: false };
  jobs.set(targetId, { job, steps });
  emit();
  return job;
}

export function setResearchSteps(job: ResearchJob, steps: readonly string[]): void {
  if (jobs.get(job.targetId)?.job !== job) return;
  jobs.set(job.targetId, { job, steps });
  emit();
}

/** 끝났거나 그만둔 것을 치워요. 그사이 새로 시작한 것은 건드리지 않아요 */
export function endResearchJob(job: ResearchJob): void {
  if (jobs.get(job.targetId)?.job !== job) return;
  jobs.delete(job.targetId);
  emit();
}

export function stopResearchJob(targetId: string): void {
  const job = jobs.get(targetId)?.job;
  if (!job) return;
  job.stopped = true;
  endResearchJob(job);
}

/** 이 지원할 곳에서 도는 조사의 단계. 없으면 undefined */
export function useResearchSteps(targetId: string): readonly string[] | undefined {
  const read = () => jobs.get(targetId)?.steps;
  return useSyncExternalStore((fn) => {
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  }, read, read);
}
