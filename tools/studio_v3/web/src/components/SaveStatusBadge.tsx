import React from 'react';
import { AlertTriangle, Check, RefreshCw } from 'lucide-react';
import type { SaveStatus } from '../utils/saveGuard';

interface Props {
  status: SaveStatus;
  onRetry?: () => void;
  errorHint?: string;
}

export const SaveStatusBadge: React.FC<Props> = ({ status, onRetry, errorHint }) => {
  if (status === 'failed') {
    return (
      <button
        type="button"
        data-save-status="failed"
        className="save-pill is-failed"
        onClick={onRetry}
        title={errorHint || '저장하지 못했어요. 누르면 다시 저장해 봐요.'}
        aria-live="assertive"
      >
        <AlertTriangle size={12} aria-hidden="true" />
        <span>저장 못 함 · 다시 시도</span>
      </button>
    );
  }
  if (status === 'saving') {
    return (
      <span data-save-status="saving" className="save-pill is-saving" aria-live="polite">
        <RefreshCw size={11} className="spin" aria-hidden="true" />
        <span>저장 중…</span>
      </span>
    );
  }
  return (
    <span data-save-status="saved" className="save-pill is-saved" aria-live="polite">
      <Check size={11} aria-hidden="true" />
      <span>저장됨</span>
    </span>
  );
};
