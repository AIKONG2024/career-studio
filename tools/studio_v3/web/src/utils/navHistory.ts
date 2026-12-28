// 브라우저의 뒤로 · 앞으로 가기가 앱 안의 화면을 옮기게 한다. 주소줄은 바꾸지 않고 방문 기록의 상태만 쌓는다.
// 지금 화면이 어디인지는 locationMemory 가 이미 알고 있다: 그 값이 바뀔 때 기록을 하나 쌓고, 뒤로 가면 그 값을 되돌린다.
// 창(설정 · 휴지통 · 승인 …)이 열려 있으면 뒤로 가기는 창을 닫는 것으로 끝낸다.
import { useEffect, useRef } from 'react';
import { loadWindowLocation, restoreHistoryLocation, type DeskTab, type StudioLocationState } from './locationMemory';
import { confirmAndFlushBeforeLeave } from './saveGuard';

export type NavView = Pick<StudioLocationState, 'space' | 'sourceId' | 'targetId' | 'targetStep'> & {
  docTab?: DeskTab;
  coverId?: string | null;
};
interface Entry {
  jaso: true;
  idx: number;
  view: NavView;
  modal?: boolean;
}
type Apply = (view: NavView) => void | Promise<void>;

const appliers = new Set<Apply>();
const moved = new Set<() => void>();
const listRequests = new Set<() => void>();
let current: Entry | null = null;
let applying = false;
let queuedPop: PopStateEvent | undefined;
/** 우리가 부른 history.go 로 오는 popstate 는 넘긴다 */
let skip = 0;
let timer: number | undefined;

function viewNow(): NavView {
  const l = loadWindowLocation();
  const targetId = l.space === 'targets' ? l.targetId : null;
  return {
    space: l.space,
    sourceId: l.space === 'sources' ? l.sourceId : null,
    targetId,
    targetStep: targetId ? l.targetStep : 'dashboard',
    ...(targetId && l.targetStep === 'write' ? {
      docTab: l.docTab,
      ...(l.docTab === 'cover' ? { coverId: l.coverIdByTarget[targetId] ?? null } : {}),
    } : {}),
  };
}

const same = (a: NavView, b: NavView) =>
  a.space === b.space && a.sourceId === b.sourceId && a.targetId === b.targetId && a.targetStep === b.targetStep
  && a.docTab === b.docTab && a.coverId === b.coverId;

function push(entry: Entry): void {
  current = entry;
  window.history.pushState(entry, '');
}

function replace(entry: Entry): void {
  current = entry;
  window.history.replaceState(entry, '');
}

// 화면 하나를 옮길 때 값이 두세 번에 나뉘어 바뀐다: 잠깐 모았다가 한 번만 쌓는다
function record(): void {
  window.clearTimeout(timer);
  timer = window.setTimeout(recordCurrentView, 120);
}

function recordCurrentView(): void {
  if (!current || current.modal || applying) return;
  const view = viewNow();
  if (same(view, current.view)) return;
  push({ jaso: true, idx: current.idx + 1, view });
  moved.forEach((fn) => fn());
}

function replaceMissingCover(): void {
  if (!current || current.modal || applying) return;
  const view = viewNow();
  if (!view.targetId || view.targetId !== current.view.targetId || view.docTab !== 'cover' || current.view.docTab !== 'cover') return;
  replace({ ...current, view });
}

const openModal = () => document.querySelector<HTMLElement>('[aria-modal="true"], dialog[open]');

/** 창이 열리면 기록을 하나 더 쌓고, 뒤로 가기가 아닌 길로 닫히면 그 기록을 거둔다 */
function watchModals(): void {
  const open = Boolean(openModal());
  if (!current) return;
  if (open && !current.modal) {
    recordCurrentView();
    push({ ...current, idx: current.idx + 1, modal: true });
  }
  else if (!open && current.modal) {
    current = { ...current, idx: current.idx - 1, modal: false };
    skip += 1;
    window.history.back();
  }
}

function closeModal(el: HTMLElement): void {
  if (el instanceof HTMLDialogElement) {
    el.dispatchEvent(new Event('cancel', { cancelable: true }));
    return;
  }
  // 창마다 있는 'Esc 로 닫기'를 그대로 쓴다: 승인 창의 Esc 는 '보내지 않기'와 같다
  const from = el.contains(document.activeElement) ? document.activeElement! : el;
  from.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
}

async function onPop(e: PopStateEvent): Promise<void> {
  const next = e.state as Entry | null;
  if (skip > 0) {
    skip -= 1;
    return;
  }
  if (!next?.jaso || !current) return;
  if (applying) {
    queuedPop = e;
    return;
  }
  const from = current;
  const goBackTo = (destination = next) => {
    if (destination.idx === from.idx) return;
    skip += 1;
    window.history.go(from.idx - destination.idx);
  };
  const modal = openModal();
  if (modal) {
    closeModal(modal);
    if (next.idx < from.idx && from.modal) {
      current = next;
      // 닫히지 않는 창(저장 중 · 다시 여는 중)이면 감시가 기록을 다시 쌓는다
      window.setTimeout(watchModals, 100);
    } else {
      goBackTo();
    }
    return;
  }
  if (next.modal) {
    // 이미 닫힌 창의 기록은 지나간다
    current = next;
    window.history.go(next.idx < from.idx ? -1 : 1);
    return;
  }
  // 같은 방문 기록이어도 지금 화면이 그 자리에 있을 때만 저장 확인을 생략한다.
  if (same(next.view, from.view) && same(next.view, viewNow())) {
    current = next;
    return;
  }
  (document.activeElement as HTMLElement | null)?.blur?.();
  applying = true;
  try {
    const leave = await confirmAndFlushBeforeLeave();
    const newest = queuedPop?.state as Entry | undefined;
    if (!leave) {
      queuedPop = undefined;
      goBackTo(newest ?? next);
      return;
    }
    if (newest?.modal) return;
    queuedPop = undefined;
    const destination = newest ?? next;
    current = destination;
    if (same(destination.view, viewNow())) return;
    const v = destination.view;
    restoreHistoryLocation({
      space: v.space,
      ...(v.space === 'sources' ? { sourceId: v.sourceId } : {}),
      ...(v.space === 'targets' ? { targetId: v.targetId, targetStep: v.targetStep } : {}),
      ...(v.space === 'targets' && v.targetId && v.targetStep === 'write' && v.docTab ? { docTab: v.docTab } : {}),
    }, v.coverId);
    await Promise.all(Array.from(appliers, (fn) => fn(v)));
    await new Promise((resolve) => window.setTimeout(resolve, 300));
    // 지운 카드처럼 갈 수 없는 곳이면 지금 보이는 곳을 그 기록에 적는다
    if (!queuedPop) {
      replace({ ...destination, view: viewNow() });
      moved.forEach((fn) => fn());
    }
  } finally {
    applying = false;
    const pending = queuedPop;
    queuedPop = undefined;
    if (pending) void onPop(pending);
  }
}

/** 앱에서 한 번. ready 는 첫 화면이 정해진 뒤 true. */
export function useNavHistory(ready: boolean): void {
  useEffect(() => {
    if (!ready) return;
    const kept = window.history.state as Entry | null;
    if (kept?.jaso && !kept.modal) current = kept;
    else replace({ jaso: true, idx: 0, view: viewNow() });
    const pop = (e: PopStateEvent) => void onPop(e);
    const observer = new MutationObserver(watchModals);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open', 'aria-modal'] });
    window.addEventListener('popstate', pop);
    window.addEventListener('jaso:location', record);
    window.addEventListener('jaso:history-cover-resolved', replaceMissingCover);
    return () => {
      observer.disconnect();
      window.removeEventListener('popstate', pop);
      window.removeEventListener('jaso:location', record);
      window.removeEventListener('jaso:history-cover-resolved', replaceMissingCover);
    };
  }, [ready]);
}

function useSubscription<T>(set: Set<T>, fn: T): void {
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    const call = ((...args: unknown[]) => (latest.current as unknown as (...a: unknown[]) => unknown)(...args)) as unknown as T;
    set.add(call);
    return () => {
      set.delete(call);
    };
  }, [set]);
}

/** 뒤로 · 앞으로 가기로 이 화면에 온 곳을 맞춘다 */
export const useNavApply = (fn: Apply) => useSubscription(appliers, fn);
/** 화면을 옮겼을 때 */
export const useNavMoved = (fn: () => void) => useSubscription(moved, fn);
/** 위쪽의 '내 경험' · '지원할 곳'을 그 안에서 다시 눌렀을 때 목록으로 */
export const useGoList = (fn: () => void) => useSubscription(listRequests, fn);
export const requestList = () => listRequests.forEach((fn) => fn());

/** 왼쪽 최근 항목과 검색은 입력 중인 작업을 그대로 둔 채 상세 화면만 연다. */
export async function applyCurrentView() {
  const view = viewNow();
  await Promise.all(Array.from(appliers, (fn) => fn(view)));
}
