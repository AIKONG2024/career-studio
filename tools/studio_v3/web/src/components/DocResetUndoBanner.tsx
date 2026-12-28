import { Activity } from './motion/Activity';
import React from 'react';
import { RotateCcw } from 'lucide-react';

interface Props {
  docLabel: string;
  backupId: string | null;
  reason?: 'reset' | 'import' | 'redo';
  fromCompany?: string;
  busy?: boolean;
  onUndo: () => void;
}

export const DocResetUndoBanner: React.FC<Props> = ({
  docLabel,
  backupId,
  reason = 'reset',
  fromCompany,
  busy = false,
  onUndo,
}) => {
  if (!backupId) return null;
  const isImport = reason === 'import';
  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: 8,
        padding: '8px 11px',
        border: '1px solid var(--accent)',
        background: 'var(--accent-soft)',
        fontSize: 'max(12px, 0.82rem)',
        color: 'var(--ink)',
      }}
    >
      <span>
        {reason === 'redo' ? (
          <>되돌리기 직전의 <strong>{docLabel}</strong>를 다시 불러올 수 있어요.</>
        ) : isImport ? (
          <>
            방금 <strong>{fromCompany || '다른 지원할 곳'}</strong>에서 <strong>{docLabel}</strong>를 가져왔어요. 이전 내용으로 한 번 되돌릴 수 있어요.
          </>
        ) : (
          <>
            방금 경험 기준으로 <strong>{docLabel}</strong>를 다시 채웠어요. 이전 내용으로 한 번 되돌릴 수 있어요.
          </>
        )}
      </span>
      <button
        type="button"
        className="btn sm solid"
        disabled={busy}
        onClick={onUndo}
      >
        {busy ? <Activity variant="button" label="불러오는 중" /> : <><RotateCcw size={12} aria-hidden="true" /> {reason === 'redo' ? '되돌리기 취소' : isImport ? '방금 가져오기 되돌리기' : '방금 되돌리기'}</>}
      </button>
    </div>
  );
};
