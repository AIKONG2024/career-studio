import { useSyncExternalStore } from 'react';
import type { StudioLocationState, StudioSpace } from './locationMemory';

export interface LocalJob {
  id: number;
  label: string;
  started: number;
  where?: Partial<StudioLocationState> & { space: StudioSpace };
  coverId?: string;
  creatingRecord?: boolean;
  recordFormat?: 'html' | 'pdf' | 'docx' | 'txt';
}

// 서버의 AI 실행 목록에 없는 작업만 담는다. 문서 내용과 요청 본문은 남기지 않는다.
let jobs: LocalJob[] = [];
let sequence = 0;
const subscribers = new Set<() => void>();
export function subscribeLocalJobs(listener: () => void) {
  subscribers.add(listener);
  return () => { subscribers.delete(listener); };
}
export const getLocalJobs = () => jobs;
export const useLocalJobs = () => useSyncExternalStore(subscribeLocalJobs, getLocalJobs, getLocalJobs);

export function startLocalJob(details: Omit<LocalJob, 'id' | 'started'>) {
  const id = ++sequence;
  jobs = [...jobs, { ...details, id, started: Date.now() }];
  subscribers.forEach(fn => fn());
  return () => {
    jobs = jobs.filter(job => job.id !== id);
    subscribers.forEach(fn => fn());
  };
}
