import React from 'react';
import { AlertTriangle, Scissors } from 'lucide-react';
import { countByRule, countUnit, formatCharLimitSummary, postedMinimum, type CoverCountRule } from '../utils/charCount';
import './CoverCharCounter.css';

export type { CoverCountRule };

interface Props {
  text: string;
  limit: number;
  question?: string;
  countRule?: CoverCountRule;
  onChangeCountRule?: (next: CoverCountRule) => void;
  onRequestShrink?: (overBy: number, rule: CoverCountRule) => void;
  disabled?: boolean;
}

export const CoverCharCounter: React.FC<Props> = ({
  text,
  limit,
  question = '',
  countRule = '공백 포함',
  onChangeCountRule,
  onRequestShrink,
  disabled = false,
}) => {
  const activeCount = countByRule(text, countRule);
  const unit = countUnit(countRule);
  const summary = formatCharLimitSummary(activeCount, limit, unit);
  const minimum = postedMinimum(question, countRule);
  const belowMinimum = minimum > activeCount && (limit <= 0 || minimum <= limit);
  const filled = limit > 0 ? Math.min(1, activeCount / limit) : 0;
  const level = summary.isOver ? 'over' : filled >= 0.85 && !belowMinimum ? 'near' : 'writing';

  return (
    <div className="ccc-wrap">
      <div className="ccc-row">
        <div className="ccc-left">
          <span title={countRule === '바이트' ? '한글은 2바이트, 영문과 숫자는 1바이트로 세요. 줄바꿈은 지원 사이트마다 다를 수 있어요.' : undefined}>
            <strong style={{ color: 'var(--ink)' }}>현재 {activeCount}{unit}</strong>
            {countRule === '바이트' ? ' (어림)' : ` · ${countRule}`}
          </span>
          {limit > 0 && (
            <span role={summary.isOver ? 'status' : undefined}
              className={`ccc-limit ${summary.isOver ? 'is-over' : ''}`}>
              {summary.isOver && <AlertTriangle size={13} aria-hidden="true" />}
              {summary.isOver ? `최대 ${limit}${unit} · ${summary.overBy}${unit} 넘었어요` : summary.label}
            </span>
          )}
          {onChangeCountRule && (
            <div className="ccc-rule-group" role="group" aria-label="글자 수 세는 기준">
              {(['공백 포함', '공백 제외', '바이트'] as CoverCountRule[]).map((rule) => (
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

        {summary.isOver && onRequestShrink && (
          <button
            type="button"
            className="ccc-shrink-btn"
            disabled={disabled}
            onClick={() => onRequestShrink(summary.overBy, countRule)}
          >
            <Scissors size={13} aria-hidden="true" />
            상한 내로 줄이기 제안
          </button>
        )}
      </div>

      {/* 숫자는 위 글이 알려 줘요. 막대는 눈으로 빨리 보는 용도예요. */}
      {limit > 0 && (
        <div className="ccc-progress" data-level={level} aria-hidden="true">
          <i style={{ transform: `scaleX(${filled})` }} />
        </div>
      )}

      {belowMinimum && (
        <p style={{ margin: 0, fontSize: 'max(12px, 0.82rem)', color: 'var(--soft)' }}>
          공고상 최소 {minimum}{unit}예요. 직접 한 일에서 더 설명할 대목을 확인해 보세요.
        </p>
      )}
    </div>
  );
};
