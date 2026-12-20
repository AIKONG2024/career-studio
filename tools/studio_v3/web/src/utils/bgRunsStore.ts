import { useEffect, useState } from 'react';
import { runsApi, type BackgroundRunItem } from '../api_runs';
import { saveCoverIdForTarget, saveLocationPatch } from './locationMemory';

export interface BgRunsSnapshot {
  active: BackgroundRunItem[];
  recent: BackgroundRunItem[];
}

type Listener = (snap: BgRunsSnapshot) => void;
type FinishedListener = (run: BackgroundRunItem) => void;
type NavigateListener = (run: BackgroundRunItem) => void;

let snapshot: BgRunsSnapshot = { active: [], recent: [] };
const listeners = new Set<Listener>();
const finishedListeners = new Set<FinishedListener>();
const navigateListeners = new Set<NavigateListener>();
const knownFinishedIds = new Set<string>();
let initialized = false;
let pollTimer: number | null = null;
let inFlight = false;

function emitSnapshot() {
  for (const fn of listeners) {
    try {
      fn(snapshot);
    } catch {
      // ignore
    }
  }
}

export async function refreshBgRuns(): Promise<void> {
  if (inFlight) return;
  inFlight = true;
  try {
    const data = await runsApi.list();
    const active = Array.isArray(data?.active) ? data.active : [];
    const recent = Array.isArray(data?.recent) ? data.recent : [];

    if (!initialized) {
      initialized = true;
      for (const r of recent) {
        if (!r.unread) knownFinishedIds.add(r.run_id);
      }
    } else {
      for (const r of recent) {
        if (!knownFinishedIds.has(r.run_id)) {
          knownFinishedIds.add(r.run_id);
          if (r.status === 'done' || r.status === 'error') {
            for (const fn of finishedListeners) {
              try {
                fn(r);
              } catch {
                // ignore
              }
            }
          }
        }
      }
    }

    snapshot = { active, recent };
    emitSnapshot();
  } catch {
    // polling failure should stay quiet; foreground requests surface server errors
  } finally {
    inFlight = false;
    scheduleNextPoll();
  }
}

function scheduleNextPoll() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  if (listeners.size === 0 && finishedListeners.size === 0) return;
  const interval = snapshot.active.length > 0 ? 1200 : 5000;
  pollTimer = window.setTimeout(() => {
    void refreshBgRuns();
  }, interval);
}

export function notifyBgRunActivity(): void {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  window.setTimeout(() => {
    void refreshBgRuns();
  }, 180);
}

export function isScopeRunningInBg(scopeKey: string): boolean {
  return snapshot.active.some((r) => r.scope_key === scopeKey);
}

export function getActiveRunForScope(scopeKey: string): BackgroundRunItem | null {
  return snapshot.active.find((r) => r.scope_key === scopeKey) || null;
}

export function onBgRunFinished(cb: FinishedListener): () => void {
  finishedListeners.add(cb);
  if (pollTimer === null) void refreshBgRuns();
  return () => {
    finishedListeners.delete(cb);
  };
}

export function emitNavigateToRun(run: BackgroundRunItem): void {
  if (run.mode === 'source_chat' && run.source_id) {
    saveLocationPatch({ space: 'sources', sourceId: run.source_id });
  } else if (run.target_id) {
    const step = run.mode === 'target_intel' ? 'dashboard' : 'write';
    const docTab =
      run.doc_kind === 'resume'
        ? 'resume'
        : run.doc_kind === 'portfolio'
        ? 'portfolio'
        : 'cover';
    saveLocationPatch({
      space: 'targets',
      targetId: run.target_id,
      targetStep: step,
      docTab,
    });
    if (docTab === 'cover' && run.output_id) {
      saveCoverIdForTarget(run.target_id, run.output_id);
    }
  }
  for (const fn of navigateListeners) {
    try {
      fn(run);
    } catch {
      // ignore
    }
  }
}

export function subscribeNavigateToRun(cb: NavigateListener): () => void {
  navigateListeners.add(cb);
  return () => {
    navigateListeners.delete(cb);
  };
}

export function useBgRuns() {
  const [state, setState] = useState<BgRunsSnapshot>(snapshot);

  useEffect(() => {
    listeners.add(setState);
    void refreshBgRuns();
    return () => {
      listeners.delete(setState);
      if (listeners.size === 0 && finishedListeners.size === 0 && pollTimer !== null) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
    };
  }, []);

  const unreadRecent = state.recent.filter(
    (r) => r.unread && (r.status === 'done' || r.status === 'error')
  );

  const ackRun = async (runId: string) => {
    snapshot = {
      active: snapshot.active,
      recent: snapshot.recent.map((r) => (r.run_id === runId ? { ...r, unread: false } : r)),
    };
    emitSnapshot();
    try {
      await runsApi.ack(runId);
    } catch {
      // ignore
    }
  };

  const cancelRun = async (runId: string) => {
    try {
      await runsApi.cancel(runId);
    } finally {
      await refreshBgRuns();
    }
  };

  return {
    active: state.active,
    recent: state.recent,
    unreadRecent,
    ackRun,
    cancelRun,
    refreshNow: refreshBgRuns,
  };
}
