import { useSyncExternalStore } from 'react';

// 다른 지원서의 승인 창 때문에 이미 처리 중인 조사의 진행 표시가 사라지지 않게 한다.
const waiting = new Map<string, number>();
const listeners = new Set<() => void>();

const emit = () => {
  listeners.forEach((fn) => fn());
};

export function enterApprovalWait(key = ''): void {
  waiting.set(key, (waiting.get(key) || 0) + 1);
  emit();
}

export function leaveApprovalWait(key = ''): void {
  const n = (waiting.get(key) || 0) - 1;
  if (n > 0) waiting.set(key, n);
  else waiting.delete(key);
  emit();
}

export function isApprovalWaiting(key?: string): boolean {
  return key === undefined ? waiting.size > 0 : waiting.has(key);
}

export function subscribeApprovalWaiting(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useApprovalWaiting(key?: string): boolean {
  return useSyncExternalStore(subscribeApprovalWaiting, () => isApprovalWaiting(key), () => false);
}
