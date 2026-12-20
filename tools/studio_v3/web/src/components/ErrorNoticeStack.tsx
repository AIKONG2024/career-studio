import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, RefreshCw, X } from 'lucide-react';
import './ErrorNoticeStack.css';

export interface NoticeToastItem {
  id: number;
  msg: string;
  isErr?: boolean;
  onRetry?: () => void | Promise<void>;
}

interface Props {
  items: NoticeToastItem[];
  onDismiss: (id: number) => void;
  onDefaultRetry: () => void | Promise<void>;
}

export const ErrorNoticeStack: React.FC<Props> = ({ items, onDismiss, onDefaultRetry }) => {
  const [retryingId, setRetryingId] = useState<number | null>(null);

  if (items.length === 0) return null;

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
    <div className="notice-stack" aria-live="polite">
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
              {isErr && (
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
