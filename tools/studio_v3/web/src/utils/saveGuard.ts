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

/**
 * 공간·기업·문항·갈래를 떠나기 전에:
 * 1) '고쳐서 받기' 수정 중인 글·충돌 글이 있으면 한 번에 확인을 묻고
 *    (AI 응답은 뒤에서 계속 돌고 끝나면 알리므로 이동을 막지 않는다),
 * 2) 아직 저장되지 않은 글이 있으면 먼저 저장을 내보낸 뒤,
 * 3) 저장에 실패해 남은 글이 있으면 이동할지 한 번 묻는다.
 */
export async function confirmAndFlushBeforeLeave(): Promise<boolean> {
  const proposalEditNow = anyProposalEdit();
  const conflictNow = anyConflicted();

  if (proposalEditNow || conflictNow) {
    const reasons: string[] = [];
    if (proposalEditNow) reasons.push('고쳐서 받기로 수정 중인 내용이 있어요.');
    if (conflictNow) reasons.push('다른 창과 겹친 글이 아직 정리되지 않았어요.');
    const promptMsg =
      reasons.length === 1
        ? proposalEditNow
          ? '고쳐서 받기로 수정 중인 내용이 있어요. 저장하지 않고 이동할까요?'
          : '다른 창과 겹친 글이 아직 정리되지 않았어요. 저장하지 않고 이동할까요?'
        : `${reasons.join(' ')} 그래도 이동할까요?`;
    const ok = window.confirm(promptMsg);
    if (!ok) return false;
  }

  const list = Array.from(guards.values());
  let allSaved = true;
  for (const g of list) {
    if (!g.isConflicted?.() && g.flushNow && (g.isDirty() || g.isFailed?.())) {
      try {
        const ok = await g.flushNow();
        if (!ok) allSaved = false;
      } catch {
        allSaved = false;
      }
    }
  }
  if (!conflictNow && anyConflicted()) {
    return window.confirm('다른 창에서 더 나중에 저장한 글이 있어요. 위 안내에서 고르지 않고 이동할까요?');
  }
  if (!allSaved || anyDirty()) {
    return window.confirm('아직 저장하지 못한 글이 있어요. 저장되지 않은 채 이동할까요?');
  }
  return true;
}

/**
 * 앱 전역에서 beforeunload · pagehide · visibilitychange · focus · online · 주기적 재시도를 한 곳에 건다.
 */
export function installGlobalSaveListeners(options: { enableUnloadGuard?: boolean; enableAutoRetry?: boolean } = {}): () => void {
  const { enableUnloadGuard = true, enableAutoRetry = true } = options;

  const onBeforeUnload = (e: BeforeUnloadEvent) => {
    if (!enableUnloadGuard) return;
    if (anyDirty() || anyProposalEdit() || anyConflicted()) {
      e.preventDefault();
      e.returnValue = '';
    }
  };

  const onPageHide = () => {
    if (!enableUnloadGuard) return;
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
