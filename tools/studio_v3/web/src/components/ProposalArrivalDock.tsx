import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUp, Sparkles } from 'lucide-react';
import './ProposalArrivalDock.css';

interface Props {
  proposalIds: string[];
  containerRef: React.RefObject<HTMLElement>;
  anchorRef: React.RefObject<HTMLDivElement>;
}

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

export function scrollContainerToProposalAnchor(
  container: HTMLElement | null,
  anchor: HTMLElement | null,
  focusAnchor = true
): void {
  if (!container || !anchor) return;
  const cRect = container.getBoundingClientRect();
  const aRect = anchor.getBoundingClientRect();
  if (aRect.width === 0 && aRect.height === 0) return;
  const targetTop = Math.max(0, container.scrollTop + (aRect.top - cRect.top) - 16);
  const reduced = prefersReducedMotion();
  container.scrollTo({
    top: targetTop,
    behavior: reduced ? 'auto' : 'smooth',
  });
  if (focusAnchor) {
    window.setTimeout(() => {
      anchor.focus({ preventScroll: true });
    }, reduced ? 0 : 180);
  }
}

export const ProposalArrivalDock: React.FC<Props> = ({ proposalIds, containerRef, anchorRef }) => {
  const [outOfView, setOutOfView] = useState(false);
  const seenIdsRef = useRef<Set<string>>(new Set(proposalIds));
  const initializedRef = useRef(false);

  const checkVisibility = useCallback(() => {
    const container = containerRef.current;
    const anchor = anchorRef.current;
    if (!container || !anchor || proposalIds.length === 0) {
      setOutOfView(false);
      return;
    }
    const cRect = container.getBoundingClientRect();
    const aRect = anchor.getBoundingClientRect();
    // 카드 영역이 보이는 스크롤 영역 위로 완전히 벗어났거나 아래로 숨었을 때 띠 표시
    const visible = aRect.bottom > cRect.top + 32 && aRect.top < cRect.bottom - 24;
    setOutOfView(!visible);
  }, [containerRef, anchorRef, proposalIds.length]);

  // 새 초안이 막 도착했을 때는 사용자가 보고 있는 자리에서 카드까지 바로 이동
  useEffect(() => {
    if (!initializedRef.current) {
      initializedRef.current = true;
      seenIdsRef.current = new Set(proposalIds);
      checkVisibility();
      return;
    }
    const prev = seenIdsRef.current;
    const hasNew = proposalIds.some((id) => !prev.has(id));
    seenIdsRef.current = new Set(proposalIds);

    if (hasNew && proposalIds.length > 0) {
      let cancelled = false;
      let raf2 = 0;
      let timer1 = 0;
      let timer2 = 0;
      const container = containerRef.current;
      const onUserScrollIntent = () => {
        cancelled = true;
      };
      container?.addEventListener('wheel', onUserScrollIntent, { passive: true, once: true });
      container?.addEventListener('touchstart', onUserScrollIntent, { passive: true, once: true });

      // React 커밋·레이아웃·브라우저 스크롤 앵커링이 끝난 뒤 카드 상단으로 이동
      const raf1 = window.requestAnimationFrame(() => {
        raf2 = window.requestAnimationFrame(() => {
          if (cancelled) return;
          scrollContainerToProposalAnchor(containerRef.current, anchorRef.current, true);
          timer1 = window.setTimeout(() => {
            if (cancelled) return;
            const c = containerRef.current;
            const a = anchorRef.current;
            if (c && a) {
              const cr = c.getBoundingClientRect();
              const ar = a.getBoundingClientRect();
              if (ar.top < cr.top - 8 || ar.top > cr.bottom - 48) {
                const retryTop = Math.max(0, c.scrollTop + (ar.top - cr.top) - 16);
                c.scrollTo({ top: retryTop, behavior: 'auto' });
              }
            }
            checkVisibility();
          }, 420);
          timer2 = window.setTimeout(checkVisibility, 650);
        });
      });
      return () => {
        cancelled = true;
        window.cancelAnimationFrame(raf1);
        window.cancelAnimationFrame(raf2);
        window.clearTimeout(timer1);
        window.clearTimeout(timer2);
        container?.removeEventListener('wheel', onUserScrollIntent);
        container?.removeEventListener('touchstart', onUserScrollIntent);
      };
    }
    checkVisibility();
  }, [proposalIds.join(','), containerRef, anchorRef, checkVisibility]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || proposalIds.length === 0) {
      setOutOfView(false);
      return;
    }
    checkVisibility();
    const onScrollOrResize = () => checkVisibility();
    container.addEventListener('scroll', onScrollOrResize, { passive: true });
    window.addEventListener('resize', onScrollOrResize, { passive: true });

    let io: IntersectionObserver | null = null;
    if (typeof IntersectionObserver !== 'undefined' && anchorRef.current) {
      io = new IntersectionObserver(
        () => checkVisibility(),
        { root: container, threshold: [0, 0.1, 0.5] }
      );
      io.observe(anchorRef.current);
    }
    return () => {
      container.removeEventListener('scroll', onScrollOrResize);
      window.removeEventListener('resize', onScrollOrResize);
      io?.disconnect();
    };
  }, [containerRef, anchorRef, proposalIds.length, checkVisibility]);

  if (proposalIds.length === 0) return null;

  const headline =
    proposalIds.length > 1
      ? `AI 초안 ${proposalIds.length}개가 왔어요`
      : 'AI 초안이 왔어요';

  return (
    <div className="proposal-arrival-dock-shell" aria-live="polite">
      {outOfView && (
        <div className="proposal-arrival-dock" role="status">
          <div className="proposal-arrival-text">
            <span className="proposal-arrival-badge">
              <Sparkles size={12} aria-hidden="true" /> AI 초안
            </span>
            <span className="proposal-arrival-msg">{headline}</span>
            <span className="proposal-arrival-hint">받기 · 고쳐서 받기 · 버리기를 골라 주세요.</span>
          </div>
          <button
            type="button"
            className="proposal-arrival-btn"
            aria-label="도착한 AI 초안으로 이동해 보기"
            onClick={() => {
              scrollContainerToProposalAnchor(containerRef.current, anchorRef.current, true);
              window.setTimeout(checkVisibility, 420);
            }}
          >
            <ArrowUp size={13} aria-hidden="true" /> 보기
          </button>
        </div>
      )}
    </div>
  );
};
