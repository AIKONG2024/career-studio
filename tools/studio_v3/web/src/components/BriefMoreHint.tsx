// 스크롤되는 목록의 마지막 자식으로 둬요: 줄이 반만 보이지 않게 높이를 맞추고, 더 있으면 알려 줘요
import React, { useLayoutEffect, useRef } from 'react';
import { ChevronDown } from 'lucide-react';
import { fitRowHeight } from '../utils/rowFit';
import './BriefMoreHint.css';

function rowsOf(node: HTMLElement): HTMLElement[] {
  const style = getComputedStyle(node);
  if (style.display === 'none') return [];
  return style.display === 'flex' && style.flexDirection === 'column'
    ? (Array.from(node.children) as HTMLElement[]).flatMap(rowsOf)
    : [node];
}

export const BriefMoreHint: React.FC = () => {
  const ref = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    const hint = ref.current;
    const box = hint?.parentElement;
    if (!hint || !box) return;
    const own = box.style.maxHeight; // 화면이 정해 둔 높이(이력서 · 포트폴리오)
    const atEnd = () => box.scrollTop + box.clientHeight >= box.scrollHeight - 2;
    const fit = () => {
      const scrolled = box.scrollTop;
      hint.hidden = true;
      box.style.maxHeight = own;
      const cap = box.offsetHeight;
      const total = box.scrollHeight;
      if (total <= box.clientHeight + 1) return;
      hint.hidden = false;
      const origin = box.getBoundingClientRect().top - box.scrollTop;
      const rows = (Array.from(box.children) as HTMLElement[])
        .filter((el) => el !== hint)
        .flatMap(rowsOf)
        .map((el) => {
          const r = el.getBoundingClientRect();
          return { top: r.top - origin, bottom: r.bottom - origin };
        });
      const height = fitRowHeight(rows, total, cap, hint.offsetHeight);
      if (height !== null) box.style.maxHeight = `${height}px`;
      box.scrollTop = scrolled;
      hint.hidden = atEnd();
    };
    const onScroll = () => { hint.hidden = box.scrollHeight <= box.clientHeight + 1 || atEnd(); };
    fit();
    const resize = new ResizeObserver(fit);
    if (box.parentElement) resize.observe(box.parentElement);
    const changes = new MutationObserver(fit);
    changes.observe(box, { childList: true, subtree: true, characterData: true });
    box.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      resize.disconnect();
      changes.disconnect();
      box.removeEventListener('scroll', onScroll);
      box.style.maxHeight = own;
    };
  }, []);

  return (
    <button
      ref={ref}
      type="button"
      hidden
      className="brief-more-hint"
      onClick={() => ref.current?.parentElement?.scrollBy({ top: (ref.current.parentElement.clientHeight || 0) - 48, behavior: 'smooth' })}
    >
      <ChevronDown size={14} aria-hidden="true" /> 아래에 더 있어요
    </button>
  );
};
