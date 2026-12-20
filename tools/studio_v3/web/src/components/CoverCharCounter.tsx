import React from 'react';
import { AlertTriangle, Scissors } from 'lucide-react';
import { countChars, countCharsNoSpace, formatCharLimitSummary } from '../utils/charCount';
import './CoverCharCounter.css';

export type CoverCountRule = '공백 포함' | '공백 제외';

interface Props {
  text: string;
  limit: number;
  countRule?: CoverCountRule;
  onChangeCountRule?: (next: CoverCountRule) => void;
  onRequestShrink?: (overBy: number, rule: CoverCountRule) => void;
  disabled?: boolean;
}

export const CoverCharCounter: React.FC<Props> = ({
  text,
  limit,
  countRule = '공백 포함',
  onChangeCountRule,
  onRequestShrink,
  disabled = false,
}) => {
  const charCount = countChars(text);
  const noSpaceCount = countCharsNoSpace(text);
  const activeCount = countRule === '공백 제외' ? noSpaceCount : charCount;
  const summary = formatCharLimitSummary(activeCount, limit);

  return (
    <div className="ccc-wrap">
      <div className="ccc-row">
        <div className="ccc-left">
          <span>
            {countRule === '공백 제외' ? (
              <>
                공백 제외 <strong style={{ color: 'var(--ink)' }}>{noSpaceCount}자</strong> (공백 포함 {charCount}자)
              </>
            ) : (
              <>
                공백 포함 <strong style={{ color: 'var(--ink)' }}>{charCount}자</strong> (공백 제외 {noSpaceCount}자)
              </>
            )}
          </span>
          {onChangeCountRule && (
            <div className="ccc-rule-group" role="group" aria-label="글자 수 세는 기준">
              {(['공백 포함', '공백 제외'] as CoverCountRule[]).map((rule) => (
                <button
                  key={rule}
                  type="button"
                  disabled={disabled}
                  aria-pressed={countRule === rule}
                  className={`ccc-rule-btn ${countRule === rule ? 'is-active' : ''}`}
                  onClick={() => {
                    if (countRule !== rule) onChangeCountRule(rule);
                  }}
                >
                  {rule}
                </button>
              ))}
            </div>
          )}
        </div>

        {limit > 0 && (
          <div className="ccc-right">
            <span
              role={summary.isOver ? 'status' : undefined}
              aria-live={summary.isOver ? 'polite' : undefined}
              className={`ccc-limit ${summary.isOver ? 'is-over' : ''}`}
            >
              {summary.isOver && <AlertTriangle size={13} aria-hidden="true" />}
              <span>{summary.label}</span>
            </span>
            {summary.isOver && onRequestShrink && (
              <button
                type="button"
                className="ccc-shrink-btn"
                disabled={disabled}
                onClick={() => onRequestShrink(summary.overBy, countRule)}
              >
                <Scissors size={13} aria-hidden="true" />
                목표 분량으로 줄이기
              </button>
            )}
          </div>
        )}
      </div>

      {limit > 0 && (
        <div className="goal-track">
          <div
            className={`goal-fill ${summary.isOver ? 'over' : summary.rawPct >= 90 ? 'sweet' : ''}`}
            style={{ width: `${summary.barPct}%` }}
          />
        </div>
      )}
    </div>
  );
};
