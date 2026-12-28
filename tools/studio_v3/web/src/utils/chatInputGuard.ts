/**
 * 대화 입력창의 한글 IME 조합 · 키 반복 · 더블클릭 즉시 취소 방지 유틸.
 * macOS Safari / WKWebView 에서는 compositionend 직후 같은 Enter keydown 이
 * isComposing=false, keyCode=229 로 들어오거나 40ms 이내에 뒤따르는 경우가 있어 함께 막는다.
 */
export interface KeyLikeEvent {
  key: string;
  shiftKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  repeat?: boolean;
  isComposing?: boolean;
  keyCode?: number;
  nativeEvent?: {
    isComposing?: boolean;
    keyCode?: number;
  };
}

export const IME_POST_COMPOSITION_MS = 40;
export const CANCEL_READY_DELAY_MS = 650;

export function isImeComposing(
  e: KeyLikeEvent,
  lastCompositionEndAt = 0,
  now: number = Date.now()
): boolean {
  if (e.nativeEvent?.isComposing || e.isComposing) return true;
  if (e.key === 'Process') return true;
  if (e.keyCode === 229 || e.nativeEvent?.keyCode === 229) return true;
  if (
    e.key === 'Enter' &&
    lastCompositionEndAt > 0 &&
    now >= lastCompositionEndAt &&
    now - lastCompositionEndAt < IME_POST_COMPOSITION_MS
  ) {
    return true;
  }
  return false;
}

export function shouldSubmitChatKey(
  e: KeyLikeEvent,
  mode: 'enter' | 'mod-enter',
  lastCompositionEndAt = 0,
  now: number = Date.now()
): boolean {
  if (e.key !== 'Enter') return false;
  if (e.repeat) return false;
  if (isImeComposing(e, lastCompositionEndAt, now)) return false;
  if (mode === 'mod-enter') {
    return Boolean((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey);
  }
  return Boolean(!e.shiftKey && !e.altKey);
}

export function isCancelGuardElapsed(
  startedAt: number,
  now: number = Date.now(),
  delayMs: number = CANCEL_READY_DELAY_MS
): boolean {
  if (startedAt <= 0) return true;
  return now - startedAt >= delayMs;
}

/** 저장·전송 승인 대기 중 더 적은 말은 완료된 요청에 딸려 지워지지 않는다. */
export function draftAfterSend(current: string, sent: string) {
  return current.trim() === sent.trim() ? '' : current;
}
