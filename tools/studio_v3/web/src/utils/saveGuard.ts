import { fitsKeepalive } from '../api';

export type SaveStatus = 'saved' | 'saving' | 'failed';

export interface SaveGuardEntry {
  isDirty: () => boolean;
  isFailed?: () => boolean;
  isConflicted?: () => boolean;
  hasProposalEdit?: () => boolean;
  isStreaming?: () => boolean;
  onAbortStreamBeforeLeave?: () => void;
  flushNow?: () => Promise<boolean>;
  flushKeepalive?: () => void;
  retryFailed?: () => Promise<boolean>;
  /** 화면을 옮겨도 이 창에 남는 글. 창을 닫거나 새로 읽을 때만 묻는다 */
  keptOnMove?: boolean;
  /** 그 글이 있는 자리의 이름. 다른 화면에서 물을 때 어디인지 알린다 */
  place?: string;
}

const guards = new Map<string, SaveGuardEntry>();
const saveQueues = new Map<string, Promise<unknown>>();

/**
 * 같은 창 안에서 같은 기록(서류·소스)에 나가는 저장 요청을 차례대로 실행해
 * 앞선 응답의 updated_at이 다음 저장의 expected_updated_at으로 이어지게 한다.
 */
export function enqueueRecordSave<T>(key: string, task: () => Promise<T>): Promise<T> {
  const prev = saveQueues.get(key) || Promise.resolve();
  const next = prev.then(task, task);
  const tail = next.then(
    () => undefined,
    () => undefined
  );
  saveQueues.set(key, tail);
  tail.finally(() => {
    if (saveQueues.get(key) === tail) {
      saveQueues.delete(key);
    }
  });
  return next;
}

export function formatSaveError(err: unknown, fallback = '저장하지 못했어요.'): string {
  const raw = err instanceof Error ? err.message : typeof err === 'string' ? err : '';
  const lower = raw.toLowerCase();
  if (
    !raw ||
    lower.includes('failed to fetch') ||
    lower.includes('networkerror') ||
    lower.includes('load failed') ||
    lower.includes('fetch failed')
  ) {
    return '서버와 연결이 끊겨 저장하지 못했어요. 프로그램이 켜져 있는지 확인해 주세요.';
  }
  return raw || fallback;
}

export function registerSaveGuard(id: string, entry: SaveGuardEntry): () => void {
  guards.set(id, entry);
  return () => {
    if (guards.get(id) === entry) {
      guards.delete(id);
    }
  };
}

export function anyDirty(): boolean {
  for (const g of guards.values()) {
    try {
      if (g.isDirty()) return true;
    } catch {
      // ignore
    }
  }
  return false;
}

/** 이 이름으로 시작하는 자리에 아직 저장하지 않은 글이 있는가. */
export function isGuardDirty(prefix: string): boolean {
  return Array.from(guards).some(([id, g]) => id.startsWith(prefix) && g.isDirty());
}

/** 저장하지 않은 글이 옮겨도 남는 칸에만 있으면 그 자리의 이름. 화면에 보이지 않을 수 있어 어디인지 알려야 한다. */
export function unsentPlace(): string {
  const dirty = Array.from(guards.values()).filter((g) => g.isDirty());
  return dirty.length && dirty.every((g) => g.keptOnMove) ? dirty[0].place || '' : '';
}

export function anyFailed(): boolean {
  for (const g of guards.values()) {
    try {
      if (g.isConflicted?.()) continue;
      if (g.isFailed?.()) return true;
    } catch {
      // ignore
    }
  }
  return false;
}

export function anyConflicted(): boolean {
  for (const g of guards.values()) {
    try {
      if (g.isConflicted?.()) return true;
    } catch {
      // ignore
    }
  }
  return false;
}

export function anyProposalEdit(): boolean {
  for (const g of guards.values()) {
    try {
      if (g.hasProposalEdit?.()) return true;
    } catch {
      // ignore
    }
  }
  return false;
}

export function anyStreaming(): boolean {
  for (const g of guards.values()) {
    try {
      if (g.isStreaming?.()) return true;
    } catch {
      // ignore
    }
  }
  return false;
}

export async function retryAllFailed(): Promise<void> {
  const list = Array.from(guards.values());
  await Promise.all(
    list.map(async (g) => {
      if (!g.isConflicted?.() && g.isFailed?.() && g.retryFailed) {
        try {
          await g.retryFailed();
        } catch {
          // ignore
        }
      }
    })
  );
}

export function flushAllKeepalive(): void {
  for (const g of guards.values()) {
    try {
      if (g.isConflicted?.()) continue;
      if (g.isDirty()) {
        g.flushKeepalive?.();
      }
    } catch {
      // ignore
    }
  }
}

/** 닫으며 보내기에 담기지 않는 큰 글은, 떠나기 확인 창이 떠 있는 동안 보통 저장으로 내보낸다. */
function saveLargeBeforeUnload(): void {
  if (fitsKeepalive(flushAllKeepalive)) return;
  for (const g of guards.values()) {
    if (!g.isConflicted?.() && g.isDirty()) void g.flushNow?.();
  }
}

/** 이 초안을 '고쳐서 받기'로 고치는 중인가. 고치는 카드는 스스로 치우지 않는다. */
export function isEditingProposal(proposalId: string): boolean {
  return Boolean(guards.get(`proposal:${proposalId}`)?.hasProposalEdit?.());
}

/**
 * 공간·기업·문항·갈래를 떠나기 전에 먼저 저장을 내보내고, 그래도 남는 것
 * ('고쳐서 받기'로 고치던 글, 다른 창과 겹친 글, 저장하지 못한 글)이 있으면 한 번에 묻는다.
 * AI 응답은 뒤에서 계속 돌고 끝나면 알리므로 이동을 막지 않는다.
 * closing 은 이어서 화면을 새로 읽는 일(백업 되돌리기)에만 준다: 옮겨도 이 창에 남는 글(keptOnMove)까지 묻는다.
 */
export async function confirmAndFlushBeforeLeave(closing = false): Promise<boolean> {
  // 고른 경험 · 소제목처럼 누르자마자 저장하는 것이 아직 나가 있으면 끝난 뒤에 옮긴다. 돌아왔을 때 옛것이 보이지 않게
  if (saveQueues.size) await Promise.race([Promise.all(saveQueues.values()), new Promise((r) => setTimeout(r, 8000))]);
  const conflictBefore = anyConflicted();
  const list = Array.from(guards.values()).filter((g) => closing || !g.keptOnMove);
  let allSaved = true;
  for (const g of list) {
    if (!g.isConflicted?.() && g.flushNow && (g.isDirty() || g.isFailed?.())) {
      try {
        if (!(await g.flushNow())) allSaved = false;
      } catch {
        allSaved = false;
      }
    }
  }
  const conflict = anyConflicted();
  const unsaved = list.some((g) => !g.isConflicted?.() && g.isDirty()) || (!allSaved && !conflict);
  // [여럿일 때의 까닭, 하나일 때의 물음]
  const reasons: [string, string][] = [];
  if (anyProposalEdit()) {
    reasons.push(['고쳐서 받기로 수정 중인 내용이 있어요.', '고쳐서 받기로 수정 중인 내용이 있어요. 저장하지 않고 이동할까요?']);
  }
  if (conflict) {
    reasons.push(['다른 창과 겹친 글이 아직 정리되지 않았어요.', conflictBefore
      ? '다른 창과 겹친 글이 아직 정리되지 않았어요. 저장하지 않고 이동할까요?'
      : '다른 창에서 더 나중에 저장한 글이 있어요. 위 안내에서 고르지 않고 이동할까요?']);
  }
  if (unsaved) reasons.push(['아직 저장하지 못한 글이 있어요.', '아직 저장하지 못한 글이 있어요. 저장되지 않은 채 이동할까요?']);
  if (!reasons.length) return true;
  return window.confirm(reasons.length === 1 ? reasons[0][1] : `${reasons.map((r) => r[0]).join(' ')} 그래도 이동할까요?`);
}

/** 백업에서 자료를 되돌린 뒤 새로 읽을 때: 화면에 남은 글은 예전 자료라 저장하지도 묻지도 않는다. */
let abandoned = false;
export function abandonPendingSaves(): void {
  abandoned = true;
}

/**
 * 앱 전역에서 beforeunload · pagehide · visibilitychange · focus · online · 주기적 재시도를 한 곳에 건다.
 */
export function installGlobalSaveListeners(options: { enableUnloadGuard?: boolean; enableAutoRetry?: boolean } = {}): () => void {
  const { enableUnloadGuard = true, enableAutoRetry = true } = options;

  const onBeforeUnload = (e: BeforeUnloadEvent) => {
    if (!enableUnloadGuard || abandoned) return;
    if (anyDirty() || anyProposalEdit() || anyConflicted()) {
      e.preventDefault();
      e.returnValue = '';
      saveLargeBeforeUnload();
    }
  };

  const onPageHide = () => {
    if (!enableUnloadGuard || abandoned) return;
    flushAllKeepalive();
  };

  const onVisibilityChange = () => {
    if (!enableUnloadGuard) return;
    if (document.visibilityState === 'hidden') {
      flushAllKeepalive();
    } else if (enableAutoRetry && document.visibilityState === 'visible' && anyFailed()) {
      retryAllFailed();
    }
  };

  const onFocusOrOnline = () => {
    if (!enableAutoRetry) return;
    if (anyFailed()) {
      retryAllFailed();
    }
  };

  window.addEventListener('beforeunload', onBeforeUnload);
  window.addEventListener('pagehide', onPageHide);
  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('focus', onFocusOrOnline);
  window.addEventListener('online', onFocusOrOnline);

  const retryTimer = window.setInterval(() => {
    if (enableAutoRetry && anyFailed()) {
      retryAllFailed();
    }
  }, 4500);

  return () => {
    window.removeEventListener('beforeunload', onBeforeUnload);
    window.removeEventListener('pagehide', onPageHide);
    document.removeEventListener('visibilitychange', onVisibilityChange);
    window.removeEventListener('focus', onFocusOrOnline);
    window.removeEventListener('online', onFocusOrOnline);
    window.clearInterval(retryTimer);
  };
}
