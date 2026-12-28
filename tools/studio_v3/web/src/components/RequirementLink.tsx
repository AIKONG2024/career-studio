import React from 'react';
import type { RequirementCoverage, SourceItem } from '../types';

interface Props {
  requirement: string;
  coverage?: RequirementCoverage[];
  sources: SourceItem[];
}

/** 요건의 근거 경험을 열어 보고, 그 경험을 고른 문항을 알려 준다. */
export const RequirementLink: React.FC<Props> = ({ requirement, coverage, sources }) => {
  const item = coverage?.find((c) => c.text === requirement.trim());
  if (!item) return null;
  const source = sources.find((s) => s.id === item.source_id);
  return (
    <div style={{ fontSize: 'max(12px, 0.8rem)', marginTop: 4 }}>
      {source ? (
        <details>
          <summary style={{ cursor: 'pointer', minHeight: 24 }}>근거 경험 열어 보기: {source.title}</summary>
          {Object.entries(source.blocks || {})
            .filter(([, v]) => String(v || '').trim())
            .map(([k, v]) => (
              <p key={k} style={{ margin: '4px 0', whiteSpace: 'pre-wrap' }}>{String(v)}</p>
            ))}
        </details>
      ) : (
        <div style={{ color: 'var(--mute)' }}>연결된 경험 카드가 없어요.</div>
      )}
      <div style={{ color: 'var(--mute)' }}>
        {item.questions.length > 0
          ? `이 경험을 고른 문항: ${item.questions.map((n) => `문항 ${n}`).join(', ')}`
          : '이 요건의 근거를 고른 문항이 아직 없어요.'}
      </div>
    </div>
  );
};
