// 백업에서 되돌리면 서버의 자료 번호(X-Jaso-Data)가 바뀐다.
// 모든 /api 요청에 이 화면이 읽어 온 번호를 실어 서버가 예전 화면의 저장을 거절하게 하고, 번호가 바뀐 것을 보면 새로 읽는다.
import { abandonPendingSaves } from './saveGuard';
import { typedTextOf } from './typedText';

const HEADER = 'X-Jaso-Data';
const CHECK_PATH = '/api/v3/backup/epoch';
const NOTICE_KEY = 'jaso:restored-elsewhere';
let seen: string | null = null;
let held = false;

/** 다른 창이 백업을 되돌려 새로 읽었으면 그때 치던 글('' 이면 치던 글이 없었음), 아니면 null. */
export function restoredElsewhere(): { text: string } | null {
  try {
    const raw = window.sessionStorage.getItem(NOTICE_KEY);
    return raw === null ? null : { text: raw };
  } catch {
    return null;
  }
}

export function closeRestoredElsewhere(): void {
  try {
    window.sessionStorage.removeItem(NOTICE_KEY);
  } catch {
    /* 못 지워도 창을 닫으면 사라진다 */
  }
}

/** 되돌리기를 시킨 화면은 결과를 다 읽기 전까지 스스로 새로 읽지 않는다. */
export function holdDataReload(on: boolean): void {
  held = on;
}

export function reloadForNewData(): void {
  abandonPendingSaves();
  window.location.reload();
}

export function installDataEpoch(): void {
  const original = window.fetch.bind(window);
  const observe = (value: string | null) => {
    if (!value) return;
    if (seen === null) seen = value;
    else if (value !== seen && !held) {
      // 옛 화면의 글을 저장하면 되돌린 자료를 덮는다. 저장하지 않되, 까닭을 알리고 치던 글은 복사할 수 있게 남긴다
      try {
        window.sessionStorage.setItem(NOTICE_KEY, typedTextOf(document.activeElement as HTMLTextAreaElement | null));
      } catch {
        /* 알림을 못 남겨도 새로 읽는다 */
      }
      reloadForNewData();
    }
  };
  const check = () => original(CHECK_PATH).then((r) => observe(r.headers.get(HEADER)));

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    if (!url.startsWith('/api/')) return original(input, init);
    const method = (init?.method || 'GET').toUpperCase();
    if (seen === null && method !== 'GET') await check().catch(() => {});
    const headers = new Headers(init?.headers);
    if (seen !== null) headers.set(HEADER, seen);
    const res = await original(input, { ...init, headers });
    observe(res.headers.get(HEADER));
    return res;
  };

  // 가만히 둔 다른 창도 알아차리게 가끔 묻는다
  const poll = () => {
    if (document.visibilityState === 'visible') void check().catch(() => {});
  };
  window.addEventListener('focus', poll);
  document.addEventListener('visibilitychange', poll);
  window.setInterval(poll, 4000);
}
