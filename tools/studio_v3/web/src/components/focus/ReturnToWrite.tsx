import { Activity } from '../motion/Activity';
import React from 'react';
import { ArrowLeft, X } from 'lucide-react';
import { formatWriteReturnLabel, type WriteReturnState } from '../../utils/writeReturn';
import './ReturnToWrite.css';

interface Props {
  target: WriteReturnState;
  busy?: boolean;
  onReturn: () => void;
  onDismiss: () => void;
}

export const ReturnToWrite: React.FC<Props> = ({ target, busy = false, onReturn, onDismiss }) => {
  const label = formatWriteReturnLabel(target);
  return (
    <div className="rtw-wrap" role="group" aria-label="작성 중인 서류 복귀">
      <button
        type="button"
        className="rtw-btn"
        disabled={busy}
        aria-busy={busy || undefined}
        aria-label={label.ariaLabel}
        title={label.title}
        onClick={onReturn}
      >
        <ArrowLeft size={14} className="rtw-ico" aria-hidden="true" />
        <span className="rtw-ctx">{label.context}</span>
        <span className="rtw-act">{busy ? <Activity variant="button" label="이동 중" /> : label.action}</span>
      </button>
      <button
        type="button"
        className="rtw-close"
        disabled={busy}
        aria-label="서류 복귀 버튼 닫기"
        title="복귀 버튼 닫기"
        onClick={onDismiss}
      >
        <X size={13} aria-hidden="true" />
      </button>
    </div>
  );
};
