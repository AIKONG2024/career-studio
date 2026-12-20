import React, { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { DraftChecksResult } from '../types_decisions';
import type { StyleCheckResult } from '../types_style_types';
import { StyleCheckNotice } from './StyleTypePicker';
import './DraftChecksPanel.css';

interface Props {
  checks?: DraftChecksResult | null;
  styleCheck?: StyleCheckResult | null;
  compact?: boolean;
}

export const DraftChecksPanel: React.FC<Props> = ({ checks, styleCheck, compact = false }) => {
  const [showGuides, setShowGuides] = useState(false);
  const [showAiAnswers, setShowAiAnswers] = useState(false);
  const [showSurface, setShowSurface] = useState(false);

  if (!checks && !styleCheck) return null;

  const hasAiAnswers = Boolean(
    checks &&
      (checks.has_ai_answers ||
        (checks.items || []).some((it) => Boolean((it.ai_answer || '').trim() || (it.ai_where || '').trim())))
  );
  const selfNotice = hasAiAnswers
    ? ((checks as { self_check_notice?: string } | null)?.self_check_notice ||
        '면접에서 이렇게 물을 수 있어요. AI 판정이 아니라, 직접 읽어 보고 내 말로 답할 수 있는지 확인해 보세요.')
    : '프로그램이 글에서 바로 센 값이에요. 맞는지 직접 읽어 보세요.';
  const aiFoldNotice =
    checks?.ai_notice ||
    'AI가 스스로 답한 것이에요. 맞는지 직접 보세요.';

  return (
    <div
      className={`dchk-wrap ${compact ? 'is-compact' : ''}`}
      role="region"
      aria-label="쓴 뒤의 스스로 점검 물음"
    >
      {checks && checks.items && checks.items.length > 0 && (
        <>
          <div className="dchk-head">
            <span className="dchk-title">스스로 점검할 물음 ({checks.items.length}가지)</span>
            <div className="dchk-head-actions">
              {hasAiAnswers && (
                <button
                  type="button"
                  className="dchk-toggle-btn"
                  aria-expanded={showAiAnswers}
                  onClick={() => setShowAiAnswers((v) => !v)}
                >
                  {showAiAnswers ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                  {showAiAnswers ? 'AI 참고 답 접기' : 'AI 참고 답 보기'}
                </button>
              )}
              <button
                type="button"
                className="dchk-toggle-btn"
                aria-expanded={showGuides}
                onClick={() => setShowGuides((v) => !v)}
              >
                {showGuides ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                {showGuides ? '볼 곳 · 까닭 접기' : '볼 곳 · 까닭 보기'}
              </button>
            </div>
          </div>

          <div className="dchk-notice is-guide">{selfNotice}</div>

          {hasAiAnswers && showAiAnswers && (
            <div className="dchk-notice">
              {aiFoldNotice} AI가 쓴 글에 스스로 붙인 답이라 ‘그렇다’로 치우칠 수 있어요.
            </div>
          )}

          <div className="dchk-list">
            {checks.items.map((item) => (
              <div className="dchk-row" key={item.key}>
                <div className="dchk-row-top">
                  <span className="dchk-ask">{item.ask}</span>
                  {showAiAnswers && item.ai_answer && (
                    <span className="dchk-ans">
                      AI 참고: {item.ai_answer}
                    </span>
                  )}
                </div>
                {showAiAnswers && item.ai_where && (
                  <div className="dchk-where">AI가 짚은 곳: {item.ai_where}</div>
                )}
                {item.server_note && (
                  <div className="dchk-server">글에서 바로 센 값: {item.server_note}</div>
                )}
                {showGuides && (item.look || item.why) && (
                  <div className="dchk-meta">
                    {item.look && <div>볼 곳: {item.look}</div>}
                    {item.why && (
                      <div>
                        까닭: {item.why}
                        {item.basis ? ` (${item.basis})` : ''}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}

      {styleCheck && (
        <div className="dchk-surface-ref">
          <button
            type="button"
            className="dchk-toggle-btn"
            aria-expanded={showSurface}
            onClick={() => setShowSurface((v) => !v)}
          >
            {showSurface ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
            겉모양 참고 ({styleCheck.style_type_name} · {styleCheck.in_range_count}/{styleCheck.total_metrics} 범위 안)
          </button>
          {showSurface && <StyleCheckNotice check={styleCheck} compact={compact} />}
        </div>
      )}
    </div>
  );
};
