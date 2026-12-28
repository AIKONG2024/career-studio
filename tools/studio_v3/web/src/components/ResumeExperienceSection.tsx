import React from 'react';
import { ArrowDown, ArrowUp, EyeOff, PlusCircle, RotateCcw } from 'lucide-react';
import type { ResumeExcludedRow, ResumeExperienceRow } from '../utils/resumeRows';
import './ResumeExperienceSection.css';

interface Props {
  activeRows: ResumeExperienceRow[];
  excludedRows: ResumeExcludedRow[];
  resetBusy: boolean;
  extraHeaderActions?: React.ReactNode;
  onMoveSource: (sourceId: string, delta: -1 | 1) => void;
  onExcludeSource: (sourceId: string) => void;
  onRestoreSource: (sourceId: string) => void;
  onBulletsFocus: () => void;
  onBulletsChange: (sourceId: string, lines: string[]) => void;
  onBulletsBlur: (sourceId: string) => void;
  onResetResume: () => void;
}

function rowNoticeText(row: ResumeExperienceRow): string {
  if (row.bulletOrigin === 'legacy_unavailable') {
    return '예전 방식으로 저장된 경험이에요. 공개할 수 있는 문장만 PDF·Word에 실리며, 여기에 직접 적으면 적은 내용이 저장돼요.';
  }
  if (!row.willPrint) {
    if (row.hasExportFilteredBullets) {
      return '비공개·확인 전 수치나 메모만 남아 있어 지금 상태로는 PDF·Word에 실리지 않아요.';
    }
    return '아직 비어 있어요. 적을 때까지 PDF에는 실리지 않아요.';
  }
  if (row.hasExportFilteredBullets) {
    return '비공개·확인 전 수치나 메모가 든 줄은 PDF·Word 출력에서 빠져요.';
  }
  return '';
}

export const ResumeExperienceSection: React.FC<Props> = ({
  activeRows,
  excludedRows,
  resetBusy,
  extraHeaderActions,
  onMoveSource,
  onExcludeSource,
  onRestoreSource,
  onBulletsFocus,
  onBulletsChange,
  onBulletsBlur,
  onResetResume,
}) => {
  return (
    <div className="res-exp-section">
      <div className="res-exp-head">
        <span className="res-exp-title">핵심 경험 · 프로젝트</span>
        <div className="res-exp-head-actions">
          {extraHeaderActions}
          <button
            type="button"
            className="btn ghost sm res-exp-action-btn"
            disabled={resetBusy}
            onClick={onResetResume}
          >
            <RotateCcw size={12} aria-hidden="true" /> 경험 기준으로 다시 채우기
          </button>
        </div>
      </div>

      {activeRows.length === 0 && excludedRows.length > 0 && (
        <div className="res-exp-empty" role="status">
          <strong>모든 경험을 이력서에서 뺐어요.</strong>
          <span>아래 &apos;이력서에서 뺀 경험&apos;에서 &apos;다시 넣기&apos;를 누르면 바로 다시 실려요.</span>
        </div>
      )}

      {activeRows.map((row, idx) => {
        const s = row.source;
        const blts = row.bullets;
        const textVal = blts.join('\n');
        const taId = `resume-bullets-${s.id}`;
        const notice = rowNoticeText(row);
        return (
          <div key={s.id} className="sub-card res-exp-card">
            <div className="res-exp-card-head">
              <div className="res-exp-card-meta">
                <strong className="res-exp-card-name">
                  {idx + 1}. {row.displayTitle}
                </strong>
                {row.displayMeta && (
                  <span className="res-exp-card-sub">{row.displayMeta}</span>
                )}
              </div>
              <div className="res-exp-card-controls">
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  disabled={idx === 0}
                  aria-label={`${row.displayTitle} 경험을 위로 옮기기`}
                  onClick={() => onMoveSource(s.id, -1)}
                >
                  <ArrowUp size={12} aria-hidden="true" /> 위로
                </button>
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  disabled={idx === activeRows.length - 1}
                  aria-label={`${row.displayTitle} 경험을 아래로 옮기기`}
                  onClick={() => onMoveSource(s.id, 1)}
                >
                  <ArrowDown size={12} aria-hidden="true" /> 아래로
                </button>
                <button
                  type="button"
                  className="res-exp-ctrl-btn is-exclude"
                  aria-label={`${row.displayTitle} 경험을 이력서에서 빼기`}
                  onClick={() => onExcludeSource(s.id)}
                >
                  <EyeOff size={12} aria-hidden="true" /> 빼기
                </button>
              </div>
            </div>

            {notice && (
              <p style={{ margin: 0, fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>{notice}</p>
            )}

            <label htmlFor={taId} className="res-exp-sr-label">
              {row.displayTitle} 핵심 성과 불릿 (한 줄에 하나씩)
            </label>
            <textarea
              id={taId}
              className="textarea"
              rows={Math.max(2, Math.min(6, blts.length + 1))}
              style={{ fontSize: '0.875rem', lineHeight: 1.6, padding: '7px 9px' }}
              value={textVal}
              onFocus={onBulletsFocus}
              onChange={(e) => onBulletsChange(s.id, e.target.value.split('\n'))}
              onBlur={() => onBulletsBlur(s.id)}
              placeholder="한 줄에 핵심 성과 불릿 하나씩 적어 주세요."
            />
          </div>
        );
      })}

      {excludedRows.length > 0 && (
        <div className="res-exp-excluded" aria-label="이력서에서 뺀 경험">
          <div className="res-exp-excluded-head">
            이력서에서 뺀 경험 ({excludedRows.length}개 · PDF에는 실리지 않아요)
          </div>
          <div className="res-exp-excluded-list">
            {excludedRows.map((row) => (
              <div key={row.source.id} className="res-exp-excluded-row">
                <span className="res-exp-excluded-name">
                  <strong>{row.displayTitle}</strong>
                  {row.displayMeta && (
                    <span className="res-exp-card-sub"> · {row.displayMeta}</span>
                  )}
                </span>
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  aria-label={`${row.displayTitle} 경험을 이력서에 다시 넣기`}
                  onClick={() => onRestoreSource(row.source.id)}
                >
                  <PlusCircle size={12} aria-hidden="true" /> 다시 넣기
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
