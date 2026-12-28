export interface AbortedStreamRecord {
  message: string;
  reason: 'left' | 'manual';
  abortedAt: string;
  opts?: Record<string, any>; // 단추로 부탁한 것의 약속(계획만 · 고른 문장만 …). 다시 보낼 때 함께 보내요
}

const STORAGE_KEY = 'jaso_v3_aborted_streams';
const MAX_STORED_RECORDS = 24;
const memStore = new Map<string, AbortedStreamRecord>();

const MODE_FLAG_OPT_KEYS = [
  'abMode',
  'planMode',
  'compareMode',
  'writeNew',
  'reader_review',
  'readerReview',
  'write_new',
  'coverPlanOverride',
  'ab_mode',
  'plan_mode',
  'compare_mode',
  'split_mode',
] as const;

const MODE_ARRAY_OPT_KEYS = ['rewriteSentences', 'rewriteAt', 'rewrite_sentences', 'rewrite_at'] as const;
const EXCLUDE_OPT_KEYS = ['excludeItems', 'exclude_items'] as const;

/** 단추 전용 모드 약속(계획만·A/B·견주기·고른 문장·나누기)이 실제로 켜져 있는지 판별한다. */
export function hasShortcutModeOpts(opts?: Record<string, any> | null): boolean {
  if (!opts || typeof opts !== 'object') return false;
  for (const key of MODE_FLAG_OPT_KEYS) {
    if (opts[key]) return true;
  }
  for (const key of MODE_ARRAY_OPT_KEYS) {
    if (Array.isArray(opts[key]) && opts[key].length > 0) return true;
  }
  return false;
}

/** 재시도 시 함께 전달해야 할 약속(모드 옵션 또는 제외 항목)이 실제로 켜져 있는지 판별한다. */
export function hasActiveSendOpts(opts?: Record<string, any> | null): boolean {
  if (hasShortcutModeOpts(opts)) return true;
  if (!opts || typeof opts !== 'object') return false;
  for (const key of EXCLUDE_OPT_KEYS) {
    if (Array.isArray(opts[key]) && opts[key].length > 0) return true;
  }
  return false;
}

function normalizeOpts(opts?: Record<string, any> | null): Record<string, any> | undefined {
  return hasActiveSendOpts(opts) ? { ...(opts as Record<string, any>) } : undefined;
}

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

function writeSession(mapObj: Record<string, AbortedStreamRecord>, keepKey?: string): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    const entries = Object.entries(mapObj).sort((a, b) =>
      String(b[1]?.abortedAt || '').localeCompare(String(a[1]?.abortedAt || ''))
    );
    const trimmed = entries.slice(0, MAX_STORED_RECORDS);
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(Object.fromEntries(trimmed)));
      return;
    } catch {
      while (trimmed.length > 1) {
        const dropIdx = trimmed.findIndex(([k]) => k !== keepKey);
        if (dropIdx < 0) break;
        trimmed.splice(dropIdx, 1);
        try {
          window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(Object.fromEntries(trimmed)));
          return;
        } catch {
          // continue pruning
        }
      }
      if (keepKey) {
        const withoutOversized = readSession();
        if (keepKey in withoutOversized) {
          delete withoutOversized[keepKey];
          if (Object.keys(withoutOversized).length === 0) {
            window.sessionStorage.removeItem(STORAGE_KEY);
          } else {
            window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(withoutOversized));
          }
        }
      }
    }
  } catch {
    // ignore storage errors
  }
}

export function saveAbortedStream(scopeKey: string, message: string, reason: 'left' | 'manual', opts?: Record<string, any>): void {
  const cleanMsg = String(message || '').trim();
  if (!scopeKey || !cleanMsg) return;
  const activeOpts = normalizeOpts(opts);
  const rec: AbortedStreamRecord = {
    message: cleanMsg,
    reason,
    abortedAt: new Date().toISOString(),
    ...(activeOpts ? { opts: activeOpts } : {}),
  };
  memStore.set(scopeKey, rec);
  const all = readSession();
  all[scopeKey] = rec;
  writeSession(all, scopeKey);
}

export function getAbortedStream(scopeKey: string): AbortedStreamRecord | null {
  if (!scopeKey) return null;
  let found: AbortedStreamRecord | null = null;
  if (memStore.has(scopeKey)) found = memStore.get(scopeKey) || null;
  else {
    const all = readSession();
    found = all[scopeKey] || null;
    if (found) memStore.set(scopeKey, found);
  }
  if (!found) return null;
  const activeOpts = normalizeOpts(found.opts);
  if (activeOpts) return found;
  if ('opts' in found) {
    const { opts: _ignored, ...rest } = found;
    return rest;
  }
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
