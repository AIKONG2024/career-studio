import React, { useEffect, useState } from 'react';

interface Props {
  sourceId: string;
  updatedAt: string;
  title: string;
  org: string;
  period: string;
  onFocusField: (field: 'title' | 'org' | 'period') => void;
  onDraftField: (field: 'title' | 'org' | 'period', value: string) => void;
  onCommitField: (field: 'title' | 'org' | 'period', value: string) => void;
}

/**
 * 경험 카드 상단 제목 · 소속 · 기간 입력을 자체 상태로 격리해
 * 카드가 수백 개일 때도 타이핑마다 상세 화면 전체가 재렌더되지 않게 한다(L-081).
 */
export const SourceMetaFields: React.FC<Props> = React.memo(
  ({ sourceId, updatedAt, title, org, period, onFocusField, onDraftField, onCommitField }) => {
    const [localTitle, setLocalTitle] = useState(title);
    const [localOrg, setLocalOrg] = useState(org);
    const [localPeriod, setLocalPeriod] = useState(period);

    useEffect(() => {
      setLocalTitle(title);
    }, [sourceId, updatedAt, title]);

    useEffect(() => {
      setLocalOrg(org);
    }, [sourceId, updatedAt, org]);

    useEffect(() => {
      setLocalPeriod(period);
    }, [sourceId, updatedAt, period]);

    return (
      <>
        <label htmlFor="fix4a-source-title" className="fix3b-sr-only">
          경험 제목
        </label>
        <input
          id="fix4a-source-title"
          className="display-title fix4a-focus-btn"
          style={{ border: 0, background: 'transparent', fontSize: 22, width: '100%', padding: '2px 0' }}
          value={localTitle}
          onFocus={() => onFocusField('title')}
          onChange={(e) => {
            const val = e.target.value;
            setLocalTitle(val);
            onDraftField('title', val);
          }}
          onBlur={() => onCommitField('title', localTitle)}
          placeholder="경험 제목"
        />
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <label htmlFor="fix4a-source-org" className="fix3b-sr-only">
            소속 · 회사 · 학교
          </label>
          <input
            id="fix4a-source-org"
            className="input"
            style={{ padding: '4px 8px', fontSize: 12.5, flex: '1 1 180px' }}
            placeholder="소속 · 회사 · 학교 (선택)"
            value={localOrg}
            onFocus={() => onFocusField('org')}
            onChange={(e) => {
              const val = e.target.value;
              setLocalOrg(val);
              onDraftField('org', val);
            }}
            onBlur={() => onCommitField('org', localOrg)}
          />
          <label htmlFor="fix4a-source-period" className="fix3b-sr-only">
            기간
          </label>
          <input
            id="fix4a-source-period"
            className="input"
            style={{ padding: '4px 8px', fontSize: 12.5, maxWidth: 200 }}
            placeholder="기간 (예: 2025.03~08)"
            value={localPeriod}
            onFocus={() => onFocusField('period')}
            onChange={(e) => {
              const val = e.target.value;
              setLocalPeriod(val);
              onDraftField('period', val);
            }}
            onBlur={() => onCommitField('period', localPeriod)}
          />
        </div>
      </>
    );
  }
);

SourceMetaFields.displayName = 'SourceMetaFields';
