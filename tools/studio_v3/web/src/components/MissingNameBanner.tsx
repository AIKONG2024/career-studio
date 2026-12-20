import React from 'react';
import { AlertCircle } from 'lucide-react';

interface Props {
  name?: string;
}

export const MissingNameBanner: React.FC<Props> = ({ name }) => {
  if ((name || '').trim()) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: 6,
        padding: '8px 11px',
        border: '1px solid var(--warn)',
        background: 'var(--soft-bg)',
        fontSize: 'max(12px, 0.82rem)',
        color: 'var(--ink)',
      }}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        <AlertCircle size={14} aria-hidden="true" style={{ color: 'var(--warn)', flexShrink: 0 }} />
        <strong>이름이 비어 있어요.</strong>
        <span>설정에서 넣어 주세요.</span>
      </span>
      <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
        오른쪽 위 ⚙ 설정 › 프로필 (이름 없이 PDF를 만들면 이름 자리가 비어 나와요)
      </span>
    </div>
  );
};
