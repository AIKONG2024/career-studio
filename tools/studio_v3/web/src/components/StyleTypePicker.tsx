import { Activity } from './motion/Activity';
import React, { useEffect, useState } from 'react';
import { Check, ChevronDown, ChevronRight } from 'lucide-react';
import { styleTypesApi } from '../api_style_types';
import type { StyleCheckResult, StyleTypeRecommendation } from '../types_style_types';
import './StyleTypePicker.css';

interface PickerProps {
  outputId: string;
  questionTitle: string;
  selectedId: string;
  disabled?: boolean;
  embedded?: boolean;
  onSelect: (styleTypeId: string) => void;
}

export const StyleTypePicker: React.FC<PickerProps> = ({
  outputId,
  questionTitle,
  selectedId,
  disabled = false,
  embedded = false,
  onSelect,
}) => {
  const [data, setData] = useState<StyleTypeRecommendation | null>(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(true);

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      styleTypesApi
        .recommend({ outputId, title: questionTitle })
        .then((res) => {
          if (alive) setData(res);
        })
        .catch(() => {
          if (alive) setData(null);
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    }, 180);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [outputId, questionTitle]);

  const items = data?.items || [];
  const picked = items.find((it) => it.id === selectedId) || null;
  const currentLabel = picked
    ? picked.name
    : selectedId
    ? '고른 유형 적용 중'
    : '고르지 않음 (지금 방식)';

  const isExpanded = embedded ? true : open;

  return (
    <section
      className={embedded ? 'style-type-embedded' : 'style-type-box'}
      aria-label="문단 · 문장 호흡 참고"
    >
      {!embedded && (
        <div className="style-type-head">
          <div className="style-type-head-left">
            <span className="style-type-title">문단 · 문장 호흡 참고</span>
            {data?.qtype && <span className="style-type-badge">{data.qtype}</span>}
            <span className={`style-type-badge ${selectedId ? 'is-picked' : ''}`}>
              {currentLabel}
            </span>
          </div>
          <button
            type="button"
            className="style-type-toggle"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            {open ? '접기' : '펼치기'}
          </button>
        </div>
      )}

      {isExpanded && (
        <>
          {loading && !data ? (
            <div className="style-type-note"><Activity label="문항에 맞는 합격 글을 찾는 중" /></div>
          ) : items.length === 0 ? (
            <div className="style-type-note">
              {data?.note || '문항을 먼저 적으면 합격 글에서 찾은 문단·문장 호흡 참고를 보여 드려요.'}
            </div>
          ) : (
            <>
              <div className="style-type-default-row">
                <span className="style-type-note">
                  문단 수와 문장 길이 호흡만 추가로 맞출 때 써요. 합격 글의 문장은 쓰지 않아요.
                </span>
                <button
                  type="button"
                  disabled={disabled}
                  aria-pressed={selectedId === ''}
                  className={`style-type-none-btn ${selectedId === '' ? 'is-selected' : ''}`}
                  onClick={() => onSelect('')}
                >
                  {selectedId === '' && <Check size={13} aria-hidden="true" />}
                  고르지 않음 (지금 방식)
                </button>
              </div>

              <div className="style-type-grid" role="group" aria-label="문단·문장 호흡 참고 선택">
                {items.map((item) => {
                  const isSelected = selectedId === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      disabled={disabled}
                      aria-pressed={isSelected}
                      className={`style-type-card ${isSelected ? 'is-selected' : ''}`}
                      onClick={() => onSelect(isSelected ? '' : item.id)}
                    >
                      <div className="style-type-card-top">
                        <span className="style-type-card-name">{item.name}</span>
                        {isSelected && (
                          <span className="style-type-card-check">
                            <Check size={13} style={{ verticalAlign: 'middle' }} /> 고름
                          </span>
                        )}
                      </div>
                      <div className="style-type-card-summary">{item.summary}</div>
                      <div className="style-type-card-counts">
                        합격 글 {item.essay_count}편 · 내 좋아요 {item.like_count}편
                        {item.dislike_count > 0 ? ` · 싫어요 ${item.dislike_count}편` : ''}
                      </div>
                      {item.reason && <div className="style-type-card-reason">{item.reason}</div>}
                      <ul className="style-type-skeleton">
                        {item.skeleton.map((step, idx) => (
                          <li key={idx}>{step}</li>
                        ))}
                      </ul>
                      <div className="style-type-ranges">
                        문단 {item.ranges.paragraphs.text} · 문장 {item.ranges.sentences.text} · 평균 {item.ranges.sent_len_avg.text}
                      </div>
                    </button>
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

interface CheckProps {
  check?: StyleCheckResult | null;
  compact?: boolean;
}

export const StyleCheckNotice: React.FC<CheckProps> = ({ check, compact = false }) => {
  if (!check) return null;
  const devs = check.deviations || [];
  return (
    <div
      className={`style-check-box ${compact ? 'is-compact' : ''}`}
      role="status"
      aria-label="고른 유형과 견준 값"
    >
      <div className="style-check-head">
        <span>고른 유형과 견준 값 · {check.style_type_name}</span>
        <span className="style-type-badge">
          {check.in_range_count}/{check.total_metrics} 범위 안
        </span>
      </div>
      {devs.length === 0 ? (
        <div className="style-check-ok">
          문단 수와 문장 호흡이 고른 유형의 가운데 절반 범위 안에 들어와 있어요.
        </div>
      ) : (
        <ul className="style-check-list">
          {devs.map((d) => (
            <li key={d.key}>{d.message}</li>
          ))}
        </ul>
      )}
      {!compact && check.note && <div className="style-check-foot">{check.note}</div>}
    </div>
  );
};
