import React from 'react';
import { AlertCircle, RotateCcw, Send, X } from 'lucide-react';
import type { AbortedStreamRecord } from '../utils/streamAbortStore';
import './StreamInterruptedBanner.css';

interface Props {
  record: AbortedStreamRecord | null;
  disabled?: boolean;
  onRestoreToInput: (msg: string) => void;
  onRetryNow: (msg: string, opts?: Record<string, any>) => void;
  onDismiss: () => void;
}

export const StreamInterruptedBanner: React.FC<Props> = ({
  record,
  disabled = false,
  onRestoreToInput,
  onRetryNow,
  onDismiss,
}) => {
  if (!record) return null;

  const isLeft = record.reason === 'left';

  return (
    <div className="str-abort-box" role="status" aria-live="polite">
      <div className="str-abort-head">
        <span className="str-abort-title">
          <AlertCircle size={14} aria-hidden="true" />
          <span>
            {isLeft
              ? '다른 곳으로 이동해 앞선 AI 요청이 중단됐어요.'
              : 'AI 요청을 중단했어요.'}
          </span>
        </span>
        <button
          type="button"
          className="str-abort-close"
          aria-label="중단 안내 닫기"
          onClick={onDismiss}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>
      <div className="str-abort-desc">
        {record.opts
          ? '단추로 부탁한 것이라 말만 고쳐 보내면 다른 답이 올 수 있어요. 바로 다시 보내면 같은 부탁이 그대로 가요.'
          : '보내려던 말을 아래 입력칸에 다시 담아 두었어요. 고쳐서 보내거나 바로 다시 요청할 수 있어요.'}
      </div>
      <div className="str-abort-preview" title={record.message}>
        {record.message}
      </div>
      <div className="str-abort-actions">
        <button
          type="button"
          className="str-abort-btn primary"
          disabled={disabled}
          onClick={() => onRetryNow(record.message, record.opts)}
        >
          <Send size={12} aria-hidden="true" /> 바로 다시 보내기
        </button>
        {!record.opts && (
          <button
            type="button"
            className="str-abort-btn"
            disabled={disabled}
            onClick={() => onRestoreToInput(record.message)}
          >
            <RotateCcw size={12} aria-hidden="true" /> 입력칸에 다시 넣기
          </button>
        )}
      </div>
    </div>
  );
};
