import React from 'react';
import { ArrowDown, ArrowUp, EyeOff, PlusCircle, RotateCcw } from 'lucide-react';
import type { SourceItem } from '../types';
import './ResumeExperienceSection.css';

interface Props {
  activeSources: SourceItem[];
  excludedSources: SourceItem[];
  resBullets: Record<string, string[]>;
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

export const ResumeExperienceSection: React.FC<Props> = ({
  activeSources,
  excludedSources,
  resBullets,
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
        <span className="res-exp-title">핵심 경험 · 프로젝트 (한 줄에 불릿 1개씩 바로 수정 · PDF에 이 차례대로 실려요)</span>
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

      {activeSources.length === 0 && excludedSources.length === 0 && (
        <div className="res-exp-empty" role="status">
          <strong>연결한 경험이 아직 없어요.</strong>
          <span>
            위쪽 <strong>1. 기업 분석</strong>에서 이 지원할 곳에 쓸 경험을 연결하면 이력서에 자동으로 채워져요.
          </span>
        </div>
      )}

      {activeSources.length === 0 && excludedSources.length > 0 && (
        <div className="res-exp-empty" role="status">
          <strong>모든 경험을 이력서에서 뺐어요.</strong>
          <span>아래 &apos;이력서에서 뺀 경험&apos;에서 &apos;다시 넣기&apos;를 누르면 바로 다시 실려요.</span>
        </div>
      )}

      {activeSources.map((s, idx) => {
        const blts: string[] =
          resBullets[s.id] || [s.blocks.action, s.blocks.result_metric || s.blocks.result_qual].filter(Boolean);
        const textVal = blts.join('\n');
        const taId = `resume-bullets-${s.id}`;
        return (
          <div key={s.id} className="sub-card res-exp-card">
            <div className="res-exp-card-head">
              <div className="res-exp-card-meta">
                <strong className="res-exp-card-name">
                  {idx + 1}. {s.title}
                </strong>
                {[s.org, s.period].filter(Boolean).length > 0 && (
                  <span className="res-exp-card-sub">{[s.org, s.period].filter(Boolean).join(' · ')}</span>
                )}
              </div>
              <div className="res-exp-card-controls">
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  disabled={idx === 0}
                  aria-label={`${s.title} 경험을 위로 옮기기`}
                  onClick={() => onMoveSource(s.id, -1)}
                >
                  <ArrowUp size={12} aria-hidden="true" /> 위로
                </button>
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  disabled={idx === activeSources.length - 1}
                  aria-label={`${s.title} 경험을 아래로 옮기기`}
                  onClick={() => onMoveSource(s.id, 1)}
                >
                  <ArrowDown size={12} aria-hidden="true" /> 아래로
                </button>
                <button
                  type="button"
                  className="res-exp-ctrl-btn is-exclude"
                  aria-label={`${s.title} 경험을 이력서에서 빼기`}
                  onClick={() => onExcludeSource(s.id)}
                >
                  <EyeOff size={12} aria-hidden="true" /> 빼기
                </button>
              </div>
            </div>

            <label htmlFor={taId} className="res-exp-sr-label">
              {s.title} 핵심 성과 불릿 (한 줄에 하나씩)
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

      {excludedSources.length > 0 && (
        <div className="res-exp-excluded" aria-label="이력서에서 뺀 경험">
          <div className="res-exp-excluded-head">
            이력서에서 뺀 경험 ({excludedSources.length}개 · PDF에는 실리지 않아요)
          </div>
          <div className="res-exp-excluded-list">
            {excludedSources.map((s) => (
              <div key={s.id} className="res-exp-excluded-row">
                <span className="res-exp-excluded-name">
                  <strong>{s.title}</strong>
                  {[s.org, s.period].filter(Boolean).length > 0 && (
                    <span className="res-exp-card-sub"> · {[s.org, s.period].filter(Boolean).join(' · ')}</span>
                  )}
                </span>
                <button
                  type="button"
                  className="res-exp-ctrl-btn"
                  aria-label={`${s.title} 경험을 이력서에 다시 넣기`}
                  onClick={() => onRestoreSource(s.id)}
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
