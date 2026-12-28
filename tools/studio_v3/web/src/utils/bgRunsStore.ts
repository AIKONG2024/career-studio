import { useEffect, useSyncExternalStore } from 'react';
import { createStreamPresence } from './streamPresence';
import type { StreamIdentity } from './streamClient';
import { runsApi, type BackgroundRunItem } from '../api_runs';
import { seenRunIds } from './seenRuns';
import { loadLocation, saveCoverIdForTarget, saveLocationPatch } from './locationMemory';
import { askUrlLook } from './urlReads';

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
let inFlight: Promise<void> | undefined;
let refreshPending = false;
let remoteActive: BackgroundRunItem[] = [];
let notifyTimer: number | undefined;
const acknowledging = new Set<string>();
const presence = createStreamPresence(() => {
  snapshot = { ...snapshot, active: presence.combine(remoteActive, snapshot.recent) };
  emitSnapshot();
});

export function trackStream(identity: StreamIdentity) {
  const kind = identity.mode === 'source_chat' ? 'source' : identity.mode === 'target_intel' ? 'intel' : loadLocation().docTab;
  return presence.begin(identity, kind);
}

/** 1글자씩 바뀌어도 대화 본문만 다시 그린다. */
export function useResumedText(scope: string, id: string) {
  return useSyncExternalStore(fn => presence.subscribeText(scope, fn), () => presence.readText(scope, id), () => '');
}
/** 지금 화면에 열려 있는 자리(scope_key)와 연 횟수 */
const viewing = new Map<string, number>();

function emitSnapshot() {
  for (const fn of listeners) {
    try {
      fn(snapshot);
    } catch {
      // ignore
    }
  }
}

async function ackRunById(runId: string): Promise<void> {
  if (acknowledging.has(runId)) return;
  acknowledging.add(runId);
  snapshot = {
    active: snapshot.active,
    recent: snapshot.recent.map((r) => (r.run_id === runId ? { ...r, unread: false } : r)),
  };
  emitSnapshot();
  try {
    await runsApi.ack(runId);
  } catch {
    // 다음 목록에서 다시 확인한다.
  } finally {
    acknowledging.delete(runId);
  }
}

function ackViewed(): void {
  if (document.visibilityState === 'hidden') return;
  for (const id of seenRunIds(snapshot.recent, viewing)) void ackRunById(id);
}

/** 이 화면이 열려 있는 동안 그 자리의 성공 알림은 본 것으로 둬요 */
export function useViewingScope(...scopeKeys: string[]): void {
  const joined = scopeKeys.join('\n');
  useEffect(() => {
    const keys = joined.split('\n').filter(Boolean);
    for (const k of keys) viewing.set(k, (viewing.get(k) || 0) + 1);
    ackViewed();
    return () => {
      for (const k of keys) {
        const left = (viewing.get(k) || 1) - 1;
        if (left > 0) viewing.set(k, left);
        else viewing.delete(k);
      }
    };
  }, [joined]);
}

/** 이 자리를 지금 보고 있는지. 보고 있으면 뒤에서 끝난 알림 대신 그 화면이 말해요 */
export const isViewing = (scopeKey: string): boolean => viewing.has(scopeKey);

async function fetchRuns() {
  try {
    const data = await runsApi.list();
    remoteActive = Array.isArray(data?.active) ? data.active : [];
    const recent = (Array.isArray(data?.recent) ? data.recent : []).map(run =>
      acknowledging.has(run.run_id) ? { ...run, unread: false } : run);
    const before = snapshot.active;
    presence.received(remoteActive);
    snapshot = { active: presence.combine(remoteActive, recent), recent };
    // 첫 응답 전에 시작해서 끝난 요청도 현재 대화에 전달한다.
    for (const r of recent) {
      if (knownFinishedIds.has(r.run_id)) continue;
      knownFinishedIds.add(r.run_id);
      if (!initialized && !r.unread && !before.some(item => item.run_id === r.run_id)) continue;
      if (r.status === 'done' || r.status === 'error') {
        for (const fn of finishedListeners) {
          try { fn(r); } catch { /* 다른 화면의 완료 통지는 계속한다 */ }
        }
      }
    }
    initialized = true;
    if (knownFinishedIds.size > 120) {
      const kept = new Set(recent.map(run => run.run_id));
      for (const id of knownFinishedIds) if (!kept.has(id)) knownFinishedIds.delete(id);
    }
    emitSnapshot();
    ackViewed();
  } catch {
    // 통신 실패로 진행 중인 작업을 지우지 않는다.
  }
}

export function refreshBgRuns(): Promise<void> {
  if (inFlight) {
    refreshPending = true;
    return inFlight;
  }
  inFlight = (async () => {
    do {
      refreshPending = false;
      await fetchRuns();
    } while (refreshPending);
  })().finally(() => {
    inFlight = undefined;
    scheduleNextPoll();
  });
  return inFlight;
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
  if (notifyTimer !== undefined) return;
  notifyTimer = window.setTimeout(() => {
    notifyTimer = undefined;
    void refreshBgRuns();
  }, 100);
}

export function isScopeRunningInBg(scopeKey: string): boolean {
  return snapshot.active.some((r) => r.scope_key === scopeKey);
}

/** 이 자리의 AI 가 지금 답하는 중인지. 카드를 떠났다 돌아왔거나 다른 창에서 부탁한 것도 알아요 */
export function useScopeRunning(scopeKey: string): boolean {
  // 같은 자리의 다음 요청과 진행 단계·경과 시간 변경도 구독한다.
  const read = () => getActiveRunForScope(scopeKey);
  return Boolean(useSyncExternalStore(subscribeRuns, read, () => null));
}

export function getActiveRunForScope(scopeKey: string): BackgroundRunItem | null {
  return snapshot.active.find((r) => r.scope_key === scopeKey) || null;
}

function stopPollingIfIdle() {
  if (listeners.size || finishedListeners.size) return;
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  pollTimer = null;
  if (notifyTimer !== undefined) window.clearTimeout(notifyTimer);
  notifyTimer = undefined;
}

export function onBgRunFinished(cb: FinishedListener): () => void {
  finishedListeners.add(cb);
  if (pollTimer === null && !inFlight) void refreshBgRuns();
  return () => {
    finishedListeners.delete(cb);
    stopPollingIfIdle();
  };
}

/** '보러 가기'가 여는 갈래. 기업 분석과 자료 모으기의 결과는 '1. 기업 분석'에 있어요 */
export const runStep = (run: BackgroundRunItem): 'dashboard' | 'write' =>
  run.mode === 'target_intel' || run.mode === 'collect_intel' ? 'dashboard' : 'write';

export function emitNavigateToRun(run: BackgroundRunItem): void {
  if (run.mode === 'source_chat' && run.source_id) {
    saveLocationPatch({ space: 'sources', sourceId: run.source_id });
  } else if (run.target_id) {
    if (run.scope_key === `target:${run.target_id}:read-url`) askUrlLook(run.target_id);
    const docTab =
      run.doc_kind === 'career' || run.doc_kind === 'project' ? run.doc_kind
        : run.doc_kind === 'resume'
        ? 'resume'
        : run.doc_kind === 'portfolio'
        ? 'portfolio'
        : 'cover';
    saveLocationPatch({
      space: 'targets',
      targetId: run.target_id,
      targetStep: runStep(run),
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

/** AI 가 뒤에서 쓰는 중인지만 알린다. 목록이 새로 올 때마다 다시 그리지 않게 참 · 거짓만 돌려준다 */
export function useAnyAiRunning(): boolean {
  const read = () => snapshot.active.some((r) => r.mode !== 'collect_intel');
  return useSyncExternalStore(subscribeRuns, read, () => false);
}

const onVisible = () => {
  if (document.visibilityState === 'hidden') return;
  void refreshBgRuns();
  ackViewed();
};
function subscribeRuns(listener: () => void) {
  if (!listeners.size) {
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);
    window.addEventListener('pageshow', onVisible);
  }
  listeners.add(listener);
  if (pollTimer === null && !inFlight) void refreshBgRuns();
  return () => {
    listeners.delete(listener);
    if (listeners.size) return;
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('focus', onVisible);
    window.removeEventListener('pageshow', onVisible);
    stopPollingIfIdle();
  };
}

const currentRuns = () => snapshot;
export function useBgRuns() {
  const state = useSyncExternalStore(subscribeRuns, currentRuns, currentRuns);
  const unreadRecent = state.recent.filter(
    (r) => r.unread && (r.status === 'done' || r.status === 'error')
  );

  const cancelRun = async (runId: string) => {
    try {
      return (await runsApi.cancel(runId)).cancelled;
    } finally {
      await refreshBgRuns();
    }
  };

  return {
    active: state.active,
    recent: state.recent,
    unreadRecent,
    ackRun: ackRunById,
    cancelRun,
    refreshNow: refreshBgRuns,
  };
}
