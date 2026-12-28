import React, { useId, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { DraftChecksResult } from '../types_decisions';
import type { StyleCheckResult } from '../types_style_types';
import { StyleCheckNotice } from './StyleTypePicker';
import './DraftChecksPanel.css';

interface Props {
  checks?: DraftChecksResult | null;
  styleCheck?: StyleCheckResult | null;
  compact?: boolean;
  embedded?: boolean;
}

// 서버가 물음마다 붙이는 한 줄에는 센 값도 있고 '직접 읽어 보세요' 같은 안내도 있다.
// 숫자가 있고 되묻거나 권하는 말이 없는 줄만 센 값으로 본다. 애매하면 안내로 둔다.
const isCountedNote = (note: string) => /\d/.test(note) && !/[?？]|보세요/.test(note);

const FoldButton: React.FC<{
  open: boolean;
  controls: string;
  onToggle: () => void;
  className?: string;
  children: React.ReactNode;
}> = ({ open, controls, onToggle, className = '', children }) => (
  <button
    type="button"
    className={`dchk-toggle-btn ${className}`.trim()}
    aria-expanded={open}
    aria-controls={open ? controls : undefined}
    onClick={onToggle}
  >
    {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
    <span>{children}</span>
  </button>
);

const Detail: React.FC<{ label: string; text?: string }> = ({ label, text }) =>
  text?.trim() ? (
    <div className="dchk-detail">
      <dt>{label}</dt>
      <dd>{text}</dd>
    </div>
  ) : null;

export const DraftChecksPanel: React.FC<Props> = ({ checks, styleCheck, compact = false, embedded = false }) => {
  const [showQuestions, setShowQuestions] = useState(false);
  const [showGuides, setShowGuides] = useState(false);
  const [showAiAnswers, setShowAiAnswers] = useState(false);
  const [showSurface, setShowSurface] = useState(embedded && !checks?.items.length);
  const baseId = useId();

  const items = checks?.items || [];
  if (items.length === 0 && !styleCheck) return null;

  const hasAiAnswers = Boolean(
    checks?.has_ai_answers || items.some((it) => (it.ai_answer || '').trim() || (it.ai_where || '').trim())
  );
  const hasGuides = items.some((it) => it.look || it.why || it.basis);
  const countedItems = items.filter((it) => isCountedNote(it.server_note || ''));
  // AI 답이 없을 때 서버가 주는 안내는 물음까지 센 값이라고 말하므로 쓰지 않는다.
  const selfNotice = hasAiAnswers
    ? (checks as { self_check_notice?: string } | null)?.self_check_notice ||
      '면접에서 이렇게 물을 수 있어요. AI 판정이 아니라, 직접 읽어 보고 내 말로 답할 수 있는지 확인해 보세요.'
    : '글을 읽으며 직접 답해 보는 물음이에요. 프로그램은 답을 판단하지 않아요.';
  const aiFoldNotice = checks?.ai_notice?.includes('AI')
    ? checks.ai_notice
    : 'AI가 스스로 답한 것이에요. 맞는지 직접 보세요.';

  const questionsId = `${baseId}-questions`;
  const listId = `${baseId}-list`;
  const surfaceId = `${baseId}-surface`;

  return (
    <div
      className={`dchk-wrap ${compact ? 'is-compact' : ''}`}
      role="region"
      aria-label={items.length > 0 ? '초안을 읽고 스스로 점검하기' : '초안의 겉모양 참고'}
    >
      {(!embedded || (items.length > 0 && styleCheck)) && <div className="dchk-bar">
        {items.length > 0 && !embedded && (
          <FoldButton
            open={showQuestions}
            controls={questionsId}
            onToggle={() => setShowQuestions((v) => !v)}
            className="is-main"
          >
            스스로 점검할 물음 {items.length}가지
          </FoldButton>
        )}
        {styleCheck && (
          <FoldButton open={showSurface} controls={surfaceId} onToggle={() => setShowSurface((v) => !v)}>
            겉모양 참고
          </FoldButton>
        )}
      </div>}

      {items.length > 0 && (embedded || showQuestions) && (
        <div className="dchk-body" id={questionsId}>
          <p className="dchk-notice">{selfNotice}</p>

          {(hasGuides || hasAiAnswers) && (
            <div className="dchk-actions">
              {hasGuides && (
                <FoldButton open={showGuides} controls={listId} onToggle={() => setShowGuides((v) => !v)}>
                  {showGuides ? '볼 곳과 묻는 까닭 접기' : '볼 곳과 묻는 까닭 보기'}
                </FoldButton>
              )}
              {hasAiAnswers && (
                <FoldButton open={showAiAnswers} controls={listId} onToggle={() => setShowAiAnswers((v) => !v)}>
                  {showAiAnswers ? 'AI 참고 답 접기' : 'AI 참고 답 보기'}
                </FoldButton>
              )}
            </div>
          )}

          {hasAiAnswers && showAiAnswers && (
            <p className="dchk-notice is-ai">
              {aiFoldNotice} AI가 쓴 글에 스스로 붙인 답이라 ‘그렇다’로 치우칠 수 있어요.
            </p>
          )}

          <ol className="dchk-list" id={listId}>
            {items.map((item) => (
              <li className="dchk-row" key={item.key}>
                <div className="dchk-ask">{item.ask}</div>
                {item.server_note && !isCountedNote(item.server_note) && (
                  <div className="dchk-hint">{item.server_note}</div>
                )}
                {showGuides && (item.look || item.why || item.basis) && (
                  <dl className="dchk-details">
                    <Detail label="볼 곳" text={item.look} />
                    <Detail label="묻는 까닭" text={item.why} />
                    <Detail label="근거" text={item.basis} />
                  </dl>
                )}
                {showAiAnswers && (item.ai_answer || item.ai_where) && (
                  <dl className="dchk-details is-ai">
                    <Detail label="AI 참고 답" text={item.ai_answer} />
                    <Detail label="AI가 짚은 곳" text={item.ai_where} />
                  </dl>
                )}
              </li>
            ))}
          </ol>

          {countedItems.length > 0 && (
            <div className="dchk-counted">
              <p>프로그램이 글에서 바로 센 값이에요. 위 물음의 답이나 글의 좋고 나쁨을 뜻하지 않아요.</p>
              <ul>
                {countedItems.map((item) => (
                  <li key={item.key}>{item.server_note}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {styleCheck && showSurface && (
        <div className="dchk-body" id={surfaceId}>
          <p className="dchk-notice">
            문단 수와 문장 길이 같은 겉모양만 견준 참고예요. 내용이 좋은지는 알려 주지 않아요.
          </p>
          <StyleCheckNotice check={styleCheck} compact={compact} />
        </div>
      )}
    </div>
  );
};
