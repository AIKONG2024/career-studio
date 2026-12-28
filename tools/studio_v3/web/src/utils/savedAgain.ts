import { useEffect, useRef } from 'react';
import type { SaveStatus } from './saveGuard';

const SAVED_AGAIN = 'jaso:saved-again';

/** 저장하지 못했던 글이 다시 저장되면 알린다(서류 · 경험 · 공고 화면이 자기 저장 상태를 넘겨요) */
export function useSavedAgain(state: SaveStatus): void {
  const failed = useRef(false);
  useEffect(() => {
    if (state === 'failed') failed.current = true;
    else if (state === 'saved' && failed.current) {
      failed.current = false;
      window.dispatchEvent(new Event(SAVED_AGAIN));
    }
  }, [state]);
}

export function useOnSavedAgain(run: () => void): void {
  const latest = useRef(run);
  latest.current = run;
  useEffect(() => {
    const handle = () => latest.current();
    window.addEventListener(SAVED_AGAIN, handle);
    return () => window.removeEventListener(SAVED_AGAIN, handle);
  }, []);
}
