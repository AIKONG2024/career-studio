import React, { useEffect, useState } from 'react';
import { Check, ChevronDown, ChevronRight } from 'lucide-react';
import type { DecisionTypesResponse } from '../types_decisions';
import './DecisionTypePicker.css';

interface Props {
  outputId: string;
  questionTitle: string;
  data: DecisionTypesResponse | null;
  loading?: boolean;
  selectedDecisionId: string;
  selectedStyleId?: string;
  disabled?: boolean;
  onSelectDecision: (decisionTypeId: string) => void;
  onSelectStyle?: (styleTypeId: string) => void;
}

/** 고른 글의 유형 이름. 고르지 않았으면 빈 글이에요 */
export function decisionTypeLabel(data: DecisionTypesResponse | null, selectedId: string): string {
  const picked = (data?.items || []).find((it) => it.key === selectedId);
  return picked ? picked.name : selectedId ? '고른 유형 적용 중' : '';
}

export const DecisionTypePicker: React.FC<Props> = ({
  outputId,
  data,
  loading = false,
  selectedDecisionId,
  disabled = false,
  onSelectDecision,
}) => {
  const [open, setOpen] = useState(false);
  const [expandedWhy, setExpandedWhy] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setOpen(false);
  }, [outputId]);

  const items = data?.items || [];
  const currentLabel = decisionTypeLabel(data, selectedDecisionId) || '아직 고르지 않았어요';

  const handlePickDecision = (nextId: string) => {
    onSelectDecision(nextId);
    setOpen(false);
  };

  const toggleWhy = (key: string) => {
    setExpandedWhy((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  return (
    <section className="dec-picker" aria-label="글의 유형 고르기">
      <div className="dec-picker-head">
        <div className="dec-picker-head-left">
          <span className="dec-picker-title">글의 유형</span>
          {data?.qtype && <span className="dec-badge">{data.qtype}</span>}
          <span aria-hidden="true" style={{ color: 'var(--mute)' }}>·</span>
          <span className={selectedDecisionId ? 'dec-badge is-picked' : 'dec-note'}>
            {currentLabel}
          </span>
        </div>
        <button
          type="button"
          className="dec-toggle-btn"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
          {open ? '접기' : selectedDecisionId ? '바꾸기' : '고르기'}
        </button>
      </div>

      {open && (
        <>
          {loading && !data ? (
            <div className="dec-note">맞는 글의 유형을 불러오고 있어요…</div>
          ) : items.length === 0 ? (
            <div className="dec-note">
              {data?.note || '문항을 먼저 적으면 맞는 글의 유형을 보여 드려요.'}
            </div>
          ) : (
            <>
              <div className="dec-top-row">
                <span className="dec-note">
                  쓴 사람이 한 결정의 차례와 까닭만 따르고, 합격 글의 문장은 쓰지 않아요.
                </span>
                <button
                  type="button"
                  disabled={disabled}
                  aria-pressed={selectedDecisionId === ''}
                  className={`dec-none-btn ${selectedDecisionId === '' ? 'is-selected' : ''}`}
                  onClick={() => handlePickDecision('')}
                >
                  {selectedDecisionId === '' && <Check size={13} aria-hidden="true" />}
                  고르지 않음 (지금 방식)
                </button>
              </div>

              <div className="dec-grid" role="group" aria-label="글의 결정 유형 선택">
                {items.map((item) => {
                  const isSelected = selectedDecisionId === item.key;
                  const showWhy = Boolean(expandedWhy[item.key]);
                  return (
                    <div
                      key={item.key}
                      className={`dec-card ${isSelected ? 'is-selected' : ''}`}
                    >
                      <button
                        type="button"
                        disabled={disabled}
                        aria-pressed={isSelected}
                        className="dec-card-select"
                        onClick={() => handlePickDecision(isSelected ? '' : item.key)}
                      >
                        <div className="dec-card-top">
                          <span className="dec-card-name">{item.name}</span>
                          {isSelected && (
                            <span className="dec-card-picked">
                              <Check size={13} aria-hidden="true" /> 고름
                            </span>
                          )}
                        </div>
                        <div className="dec-card-oneline">{item.one_line}</div>
                        {item.seen.text && (
                          <div className="dec-card-seen">{item.seen.text}</div>
                        )}
                      </button>

                      <ol className="dec-steps">
                        {item.decisions.map((d, idx) => (
                          <li key={idx}>
                            <div>{d.do}</div>
                            {showWhy && d.why && (
                              <div className="dec-step-why">
                                까닭: {d.why}
                                {d.basis && <span className="dec-step-basis">({d.basis})</span>}
                              </div>
                            )}
                          </li>
                        ))}
                      </ol>

                      <button
                        type="button"
                        className="dec-why-btn"
                        aria-expanded={showWhy}
                        onClick={() => toggleWhy(item.key)}
                      >
                        {showWhy ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                        {showWhy ? '까닭 접기' : '까닭 보기'}
                      </button>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
};
