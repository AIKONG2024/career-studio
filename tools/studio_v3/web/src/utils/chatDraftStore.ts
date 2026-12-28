/**
 * 대화창 미전송 입력을 작업 범위(scopeKey)별로 분리해 보관한다.
 * - 경험 카드 · 기업 · 5종 서류 사이를 옮길 때 입력 원문이 사라지거나 다른 문서에 섞이지 않는다.
 * - 긴 글로 sessionStorage 용량 한도(QuotaExceededError)에 걸려도 메모리 보관분은 유지되고 예외를 던지지 않는다.
 */
const STORAGE_KEY = 'jaso_v3_chat_drafts';
const MAX_STORED_SCOPES = 32;

interface StoredDraft {
  text: string;
  updatedAt: number;
  readerReview?: boolean;
}

const memDrafts = new Map<string, StoredDraft>();

function readSession(): Record<string, StoredDraft> {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return {};
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return {};
    const out: Record<string, StoredDraft> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (typeof v === 'string') {
        out[k] = { text: v, updatedAt: 0 };
      } else if (v && typeof v === 'object' && typeof (v as any).text === 'string') {
        out[k] = { text: (v as any).text, updatedAt: Number((v as any).updatedAt) || 0,
          readerReview: (v as Partial<StoredDraft>).readerReview === true };
      }
    }
    return out;
  } catch {
    return {};
  }
}

function writeSession(mapObj: Record<string, StoredDraft>, keepKey?: string): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    const entries = Object.entries(mapObj).sort((a, b) => b[1].updatedAt - a[1].updatedAt);
    const trimmed = entries.slice(0, MAX_STORED_SCOPES);
    const payload: Record<string, StoredDraft> = Object.fromEntries(trimmed);
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
      return;
    } catch {
      // 용량이 모자라면 오래된 범위부터 비우고 현재 입력만이라도 남긴다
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
      // 현재 입력 단건조차 sessionStorage 한도를 넘기면 예전 구 초안이 새로고침 시 되살아나지 않게 해당 키만 저장소에서 지운다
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
    // ignore storage errors; memDrafts still keeps the draft
  }
}

export function saveChatDraft(scopeKey: string, text: string, readerReview = false): void {
  if (!scopeKey) return;
  if (!text) {
    clearChatDraft(scopeKey);
    return;
  }
  const entry: StoredDraft = { text, updatedAt: Date.now(), ...(readerReview ? { readerReview } : {}) };
  memDrafts.set(scopeKey, entry);
  const all = readSession();
  all[scopeKey] = entry;
  writeSession(all, scopeKey);
}

export function getChatDraft(scopeKey: string): string {
  if (!scopeKey) return '';
  const inMem = memDrafts.get(scopeKey);
  if (inMem !== undefined) return inMem.text;
  const all = readSession();
  const found = all[scopeKey];
  if (found) {
    memDrafts.set(scopeKey, found);
    return found.text;
  }
  return '';
}

/** 질문 문구를 고치거나 새로고침해도 함께 보낼 자료의 범위를 바꾸지 않는다. */
export function isReadingDraft(scopeKey: string): boolean {
  const text = getChatDraft(scopeKey);
  return !!text && (memDrafts.get(scopeKey)?.readerReview === true || /^첫인상 확인\s*\n/u.test(text.trimStart()));
}

export function clearChatDraft(scopeKey: string): void {
  if (!scopeKey) return;
  memDrafts.delete(scopeKey);
  const all = readSession();
  if (scopeKey in all) {
    delete all[scopeKey];
    writeSession(all);
  }
}

export function clearAllChatDrafts(): void {
  memDrafts.clear();
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // ignore
  }
}
