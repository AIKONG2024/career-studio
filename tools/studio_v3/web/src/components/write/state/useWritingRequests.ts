import { useEffect, useRef, useState } from 'react';
import type { ChatMessage } from '../../../types';

export type WritingRequest = {
  scope: string;
  phase: 'preparing' | 'streaming' | 'loading-result';
  label: string;
  compact: boolean;
  reference: boolean;
  approvalWaiting: boolean;
  startedAt: number;
  runId: string | null;
  statusNote: string;
  draft: string;
  lastRunSec: number | null;
  optimistic?: ChatMessage;
};

export function writingRequests() {
  const requests = new Map<string, WritingRequest>();
  const read = (scope: string) => requests.get(scope);
  const owns = (request: WritingRequest) => read(request.scope) === request;
  return {
    read,
    owns,
    begin(scope: string, label: string) {
      if (read(scope)) return;
      const request: WritingRequest = {
        scope, label, phase: 'preparing', compact: false, reference: false, approvalWaiting: false,
        startedAt: 0, runId: null, statusNote: '', draft: '', lastRunSec: null,
      };
      requests.set(scope, request);
      return request;
    },
    finish(request: WritingRequest) {
      return owns(request) && requests.delete(request.scope);
    },
    clear() {
      const pending = [...requests.values()];
      requests.clear();
      return pending;
    },
  };
}

export function useWritingRequests(detach: (scope: string, runId: string | null) => void) {
  const [requests] = useState(writingRequests);
  const [, render] = useState(0);
  const changed = () => render(n => n + 1);
  const detachRef = useRef(detach);
  detachRef.current = detach;
  useEffect(() => () => {
    for (const request of requests.clear()) {
      if (request.phase === 'streaming') detachRef.current(request.scope, request.runId);
    }
  }, [requests]);
  return {
    read: requests.read,
    owns: requests.owns,
    begin(scope: string, label: string) {
      const request = requests.begin(scope, label);
      if (request) changed();
      return request;
    },
    update(request: WritingRequest, next: Partial<Omit<WritingRequest, 'scope'>>) {
      if (!requests.owns(request)) return;
      Object.assign(request, next);
      changed();
    },
    finish(request: WritingRequest) {
      if (requests.finish(request)) changed();
    },
  };
}

export function requestStartTime(run?: { started_at: string; elapsed_sec?: number } | null, now = Date.now()) {
  if (!run) return 0;
  const started = Date.parse(run.started_at);
  if (Number.isFinite(started)) return started;
  return now - 1000 * (run.elapsed_sec || 0);
}
