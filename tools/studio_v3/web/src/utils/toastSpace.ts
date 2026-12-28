// 떠 있는 알림이 누르는 자리를 가리지 않게, 알림 높이만큼 본문 아래를 비운다(styles.css 의 --toast-space).
import { useCallback, useRef } from 'react';

const stacks = new Map<HTMLElement, number>();

function apply(): void {
  const tallest = Math.max(0, ...stacks.values());
  document.documentElement.style.setProperty('--toast-space', tallest ? `${tallest}px` : '0px');
}

/**
 * 알림 묶음의 바깥 요소에 ref 로 붙인다.
 * active 는 '눌러야 사라지는 알림이 있다': 잠깐 떴다 사라지는 알림에 자리를 비우면 글 쓰는 화면이 흔들린다.
 */
export function useToastSpace(active: boolean): (el: HTMLElement | null) => void {
  const cleanup = useRef<() => void>();
  return useCallback((el: HTMLElement | null) => {
    cleanup.current?.();
    cleanup.current = undefined;
    if (!el || !active) return;
    const observer = new ResizeObserver(() => {
      // 화면 아래에서 떨어진 간격까지 더한다
      stacks.set(el, Math.ceil(window.innerHeight - el.getBoundingClientRect().top));
      apply();
    });
    observer.observe(el);
    cleanup.current = () => {
      observer.disconnect();
      stacks.delete(el);
      apply();
    };
  }, [active]);
}
