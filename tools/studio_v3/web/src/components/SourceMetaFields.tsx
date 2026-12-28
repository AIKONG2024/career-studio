import React, { useEffect, useRef, useState } from 'react';
import { AUTOSAVE_PAUSE_MS } from '../utils/autosave';

interface Props {
  sourceId: string;
  updatedAt: string;
  title: string;
  org: string;
  period: string;
  onFocusField: (field: 'title' | 'org' | 'period') => void;
  onDraftField: (field: 'title' | 'org' | 'period', value: string) => void;
  /** keepFocus: 커서를 둔 채 스스로 저장하는 것이에요. */
  onCommitField: (field: 'title' | 'org' | 'period', value: string, keepFocus?: boolean) => void;
}

type Field = 'title' | 'org' | 'period';

/**
 * 경험 카드 상단 제목 · 소속 · 기간 입력을 자체 상태로 격리해
 * 카드가 수백 개일 때도 타이핑마다 상세 화면 전체가 재렌더되지 않게 한다(L-081).
 */
export const SourceMetaFields: React.FC<Props> = React.memo(
  ({ sourceId, updatedAt, title, org, period, onFocusField, onDraftField, onCommitField }) => {
    const [localTitle, setLocalTitle] = useState(title);
    const [localOrg, setLocalOrg] = useState(org);
    const [localPeriod, setLocalPeriod] = useState(period);

    const focusedRef = useRef<Field | null>(null);
    const timerRef = useRef<number | undefined>(undefined);
    const shownRef = useRef<Record<Field, string>>({ title: sourceId, org: sourceId, period: sourceId });

    // 커서가 있는 칸에는 저장 답이 와도 글을 다시 넣지 않는다(끝의 빈칸, 답을 기다리며 친 글자가 남게).
    // 카드가 바뀌면 언제나 새 값으로 바꾼다.
    const refill = (field: Field, next: string, set: (v: string) => void) => {
      if (shownRef.current[field] === sourceId && focusedRef.current === field) return;
      shownRef.current[field] = sourceId;
      set(next);
    };

    useEffect(() => {
      refill('title', title, setLocalTitle);
    }, [sourceId, updatedAt, title]);

    useEffect(() => {
      refill('org', org, setLocalOrg);
    }, [sourceId, updatedAt, org]);

    useEffect(() => {
      refill('period', period, setLocalPeriod);
    }, [sourceId, updatedAt, period]);

    useEffect(() => () => window.clearTimeout(timerRef.current), [sourceId]);

    const dirtyRef = useRef<Partial<Record<Field, boolean>>>({});

    const focus = (field: Field) => {
      focusedRef.current = field;
      onFocusField(field);
    };

    const draft = (field: Field, val: string) => {
      dirtyRef.current[field] = true;
      onDraftField(field, val);
      window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => {
        dirtyRef.current[field] = false;
        onCommitField(field, val, true);
      }, AUTOSAVE_PAUSE_MS);
    };

    const blur = (field: Field, val: string, saved: string, set: (v: string) => void) => {
      window.clearTimeout(timerRef.current);
      focusedRef.current = null;
      onCommitField(field, val);
      // 이미 저장한 칸을 떠날 때는 저장된 값을 보인다(서버가 다듬었거나 빈 제목을 받지 않은 경우).
      if (!dirtyRef.current[field]) set(saved);
      dirtyRef.current[field] = false;
    };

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
          onFocus={() => focus('title')}
          onChange={(e) => {
            const val = e.target.value;
            setLocalTitle(val);
            draft('title', val);
          }}
          onBlur={() => blur('title', localTitle, title, setLocalTitle)}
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
            onFocus={() => focus('org')}
            onChange={(e) => {
              const val = e.target.value;
              setLocalOrg(val);
              draft('org', val);
            }}
            onBlur={() => blur('org', localOrg, org, setLocalOrg)}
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
            onFocus={() => focus('period')}
            onChange={(e) => {
              const val = e.target.value;
              setLocalPeriod(val);
              draft('period', val);
            }}
            onBlur={() => blur('period', localPeriod, period, setLocalPeriod)}
          />
        </div>
      </>
    );
  }
);

SourceMetaFields.displayName = 'SourceMetaFields';
