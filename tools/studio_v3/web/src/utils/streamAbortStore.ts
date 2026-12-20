export interface AbortedStreamRecord {
  message: string;
  reason: 'left' | 'manual';
  abortedAt: string;
}

const STORAGE_KEY = 'jaso_v3_aborted_streams';
const memStore = new Map<string, AbortedStreamRecord>();

function readSession(): Record<string, AbortedStreamRecord> {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return {};
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function writeSession(mapObj: Record<string, AbortedStreamRecord>): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(mapObj));
  } catch {
    // ignore storage errors
  }
}

export function saveAbortedStream(scopeKey: string, message: string, reason: 'left' | 'manual'): void {
  const cleanMsg = String(message || '').trim();
  if (!scopeKey || !cleanMsg) return;
  const rec: AbortedStreamRecord = {
    message: cleanMsg,
    reason,
    abortedAt: new Date().toISOString(),
  };
  memStore.set(scopeKey, rec);
  const all = readSession();
  all[scopeKey] = rec;
  writeSession(all);
}

export function getAbortedStream(scopeKey: string): AbortedStreamRecord | null {
  if (!scopeKey) return null;
  if (memStore.has(scopeKey)) return memStore.get(scopeKey) || null;
  const all = readSession();
  const found = all[scopeKey] || null;
  if (found) memStore.set(scopeKey, found);
  return found;
}

export function clearAbortedStream(scopeKey: string): void {
  if (!scopeKey) return;
  memStore.delete(scopeKey);
  const all = readSession();
  if (scopeKey in all) {
    delete all[scopeKey];
    writeSession(all);
  }
}
