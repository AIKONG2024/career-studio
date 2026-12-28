import React, { useEffect, useId, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, RefreshCw, X } from 'lucide-react';
import './ErrorNoticeStack.css';
import { useToastSpace } from '../utils/toastSpace';

export interface NoticeToastItem {
  id: number;
  msg: string;
  isErr?: boolean;
  onRetry?: () => void | Promise<void>;
  canRetry?: boolean;
  leaveOnMove?: boolean;
  guide?: boolean; // 스스로 사라지는 할 일 안내
}

export function needsDismissal(items: NoticeToastItem[]): boolean {
  return items.some((item) => item.isErr && !item.guide);
}

interface Props {
  items: NoticeToastItem[];
  onDismiss: (id: number) => void;
  onDefaultRetry: () => void | Promise<void>;
}

// 잠깐 보이는 안내가 쌓이거나 사라질 때 본문의 누를 자리가 움직이지 않게 한다.
// 최신 한 건만 상단에 두고, 사용자가 펼치면 말줄임 없이 모두 읽을 수 있다.
function BriefNotices({ items, onDismiss }: Pick<Props, 'items' | 'onDismiss'>) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const latest = items[items.length - 1];
  useEffect(() => {
    if (!open) return;
    const closeOutside = (e: Event) => {
      if (e.target instanceof Node && !root.current?.contains(e.target)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      trigger.current?.focus({ preventScroll: true });
    };
    document.addEventListener('pointerdown', closeOutside, true);
    document.addEventListener('focusin', closeOutside, true);
    document.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('pointerdown', closeOutside, true);
      document.removeEventListener('focusin', closeOutside, true);
      document.removeEventListener('keydown', escape, true);
    };
  }, [open]);

  return (
    <div ref={root} className="notice-stack" data-brief="" data-reading={open || undefined}>
      <div className={`notice-card${latest.isErr ? ' is-err' : ''}`} role={latest.isErr ? 'alert' : 'status'} aria-live="polite">
        <button
          ref={trigger}
          type="button"
          className="notice-preview"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          title={open ? '알림 접기' : '알림 전체 보기'}
          onClick={() => setOpen(!open)}
        >
          {latest.isErr ? <AlertTriangle size={15} className="notice-ico is-err" aria-hidden="true" />
            : <CheckCircle2 size={15} className="notice-ico is-ok" aria-hidden="true" />}
          <span className="notice-msg">{latest.msg}</span>
          {items.length > 1 && <span className="notice-count">+{items.length - 1}</span>}
          <ChevronDown size={14} aria-hidden="true" />
        </button>
        <button type="button" className="notice-btn is-close" aria-label="알림 닫기" onClick={() => onDismiss(latest.id)}>
          <X size={14} aria-hidden="true" />
        </button>
      </div>
      {open && (
        <div id={listId} className="notice-brief-list" role="region" aria-label="최근 알림" tabIndex={0}>
          {items.slice().reverse().map(item => <div className="notice-brief-row" key={item.id}>
            <span className="notice-msg">{item.msg}</span>
            <button type="button" className="notice-btn is-close" aria-label="이 알림 닫기"
              onClick={() => { trigger.current?.focus({ preventScroll: true }); onDismiss(item.id); }}>
              <X size={14} aria-hidden="true" />
            </button>
          </div>)}
        </div>
      )}
    </div>
  );
}

export const ErrorNoticeStack: React.FC<Props> = ({ items, onDismiss, onDefaultRetry }) => {
  const [retryingId, setRetryingId] = useState<number | null>(null);

  const persistent = needsDismissal(items);
  const spaceRef = useToastSpace(persistent);

  if (items.length === 0) return null;
  if (!persistent) return <BriefNotices items={items} onDismiss={onDismiss} />;

  const handleRetry = async (item: NoticeToastItem) => {
    if (retryingId !== null) return;
    setRetryingId(item.id);
    try {
      const fn = item.onRetry || onDefaultRetry;
      await fn();
      onDismiss(item.id);
    } finally {
      setRetryingId(null);
    }
  };

  return (
    <div ref={spaceRef} className="notice-stack" aria-live="polite">
      {items.map((item) => {
        const isErr = Boolean(item.isErr);
        return (
          <div
            key={item.id}
            className={`notice-card ${isErr ? 'is-err' : ''}`}
            role={isErr ? 'alert' : 'status'}
          >
            <div className="notice-body">
              {isErr ? (
                <AlertTriangle size={16} className="notice-ico is-err" aria-hidden="true" />
              ) : (
                <CheckCircle2 size={15} className="notice-ico is-ok" aria-hidden="true" />
              )}
              <span className="notice-msg">{item.msg}</span>
            </div>
            <div className="notice-actions">
              {isErr && item.canRetry && (
                <button
                  type="button"
                  className="notice-btn is-retry"
                  disabled={retryingId === item.id}
                  onClick={() => void handleRetry(item)}
                >
                  <RefreshCw size={12} aria-hidden="true" />
                  <span>{retryingId === item.id ? '확인 중…' : '다시 해 보기'}</span>
                </button>
              )}
              <button
                type="button"
                className="notice-btn is-close"
                aria-label="알림 닫기"
                onClick={() => onDismiss(item.id)}
              >
                <X size={14} aria-hidden="true" />
                {isErr && <span>닫기</span>}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
};
