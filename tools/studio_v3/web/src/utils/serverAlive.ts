// 서버에 정말 닿지 않는지(연결이 거절되는지) 지켜본다.
// 늦는 것은 꺼진 것이 아니다: 대답이 늦어 우리가 끊은 요청은 세지 않는다.
import { useSyncExternalStore } from 'react';
import { retryAllFailed } from './saveGuard';

const PING = '/api/studio/health';
const REFUSALS_TO_DOWN = 3;
const IDLE_MS = 4000;
const RECHECK_MS = 1000;
const SLOW_MS = 8000;

let down = false;
let refused = 0;
let timer: number | undefined;
let checking = false;
const listeners = new Set<() => void>();

function set(next: boolean): void {
  if (next === down) return;
  down = next;
  listeners.forEach((fn) => fn());
  // 다시 켜지면 화면에 남아 있는 글을 바로 저장한다
  if (!next) void retryAllFailed();
}

function schedule(ms: number): void {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => void check(), ms);
}

async function check(): Promise<void> {
  if (checking) return;
  checking = true;
  const abort = new AbortController();
  const slow = window.setTimeout(() => abort.abort(), SLOW_MS);
  try {
    await fetch(PING, { cache: 'no-store', signal: abort.signal });
    refused = 0;
    set(false);
  } catch {
    if (abort.signal.aborted) refused = 0;
    else if (++refused >= REFUSALS_TO_DOWN) set(true);
  } finally {
    window.clearTimeout(slow);
    checking = false;
    schedule(down || refused > 0 ? RECHECK_MS : IDLE_MS);
  }
}

/** 요청이 연결에서 실패했을 때 다음 확인을 앞당긴다. */
export function suspectServerDown(): void {
  if (!down && refused === 0) schedule(0);
}

export function isServerDown(): boolean {
  return down;
}

export function useServerDown(): boolean {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      if (timer === undefined) schedule(IDLE_MS);
      return () => listeners.delete(fn);
    },
    () => down
  );
}
