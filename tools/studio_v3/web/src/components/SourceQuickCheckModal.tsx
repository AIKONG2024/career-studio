import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, X } from 'lucide-react';
import { api } from '../api';
import type { SourceItem } from '../types';
import type { SourceNumber } from '../types_numbers';
import { formatSaveError } from '../utils/saveGuard';
import './SourceQuickCheckModal.css';

interface Props {
  source: SourceItem | null;
  requestedTitle: string;
  highlightNumber?: string;
  onClose: () => void;
  onSourceUpdated: (updated: SourceItem) => void;
  onFocusInLeftList?: (sourceId: string) => void;
}

export const SourceQuickCheckModal: React.FC<Props> = ({
  source,
  requestedTitle,
  highlightNumber = '',
  onClose,
  onSourceUpdated,
  onFocusInLeftList,
}) => {
  const [localNumbers, setLocalNumbers] = useState<SourceNumber[]>([]);
  const [savingIdx, setSavingIdx] = useState<number | null>(null);
  const [errMsg, setErrMsg] = useState('');
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setLocalNumbers(source?.numbers ? source.numbers.map((n) => ({ ...n })) : []);
    setErrMsg('');
    setSavingIdx(null);
  }, [source?.id, source?.updated_at]);

  useEffect(() => {
    closeBtnRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleToggleChecked = async (idx: number) => {
    if (!source || savingIdx !== null) return;
    const prev = localNumbers;
    const cur = prev[idx];
    if (!cur) return;
    const nextChecked = cur.checked === '확인됨' ? '확인 필요' : '확인됨';
    const nextList = prev.map((row, i) => (i === idx ? { ...row, checked: nextChecked } : row));
    setLocalNumbers(nextList);
    setSavingIdx(idx);
    setErrMsg('');
    try {
      const updated = await api.updateSource(source.id, { numbers: nextList });
      setLocalNumbers(updated.numbers || nextList);
      onSourceUpdated(updated);
    } catch (e) {
      setLocalNumbers(prev);
      setErrMsg(formatSaveError(e, '숫자 확인 상태를 저장하지 못했어요.'));
    } finally {
      setSavingIdx(null);
    }
  };

  const snippet = source
    ? [source.blocks?.summary, source.blocks?.result_metric, source.blocks?.action]
        .filter((s) => Boolean((s || '').trim()))
        .join('\n')
    : '';

  return (
    <div
      className="src-quick-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="src-quick-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="src-quick-title"
      >
        <div className="src-quick-head">
          <div>
            <h2 id="src-quick-title" className="src-quick-title">
              {source ? source.title : requestedTitle || '출처 경험 확인'}
            </h2>
            {source && (source.org || source.period) && (
              <div className="src-quick-meta">
                {[source.org, source.period].filter(Boolean).join(' · ')}
              </div>
            )}
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="src-quick-close"
            onClick={onClose}
            aria-label="출처 경험 창 닫기"
          >
            <X size={14} aria-hidden="true" /> 닫기
          </button>
        </div>

        {!source ? (
          <div className="src-quick-summary">
            이 이름의 경험을 지금 목록에서 찾지 못했어요. 위쪽 ‘내 경험’에서 이름이 바뀌었거나 지워졌는지 확인해 주세요.
          </div>
        ) : (
          <>
            {snippet && <div className="src-quick-summary">{snippet}</div>}

            <h3 className="src-quick-sec-title">
              이 경험의 숫자 ({localNumbers.length}개)
            </h3>

            {errMsg && (
              <div className="src-quick-err" role="alert">
                {errMsg}
              </div>
            )}

            {localNumbers.length === 0 ? (
              <div className="src-quick-summary">
                이 경험에는 따로 적어 둔 숫자 표가 없어요. 위쪽 ‘내 경험’에서 숫자를 적고 확인해 주세요.
              </div>
            ) : (
              <div className="src-quick-list">
                {localNumbers.map((row, idx) => {
                  const isMatch =
                    Boolean(highlightNumber) &&
                    (row.value === highlightNumber ||
                      row.value.includes(highlightNumber) ||
                      highlightNumber.includes(row.value));
                  const isVerified = row.checked === '확인됨';
                  return (
                    <div
                      key={`${row.id || row.value}-${idx}`}
                      className={`src-quick-row ${isMatch ? 'is-focus' : ''}`}
                    >
                      <div className="src-quick-row-main">
                        <div className="src-quick-val-line">
                          <strong>{row.value}</strong>
                          <span className={`src-quick-status ${isVerified ? 'is-ok' : 'is-warn'}`}>
                            {isVerified ? (
                              <CheckCircle2 size={12} aria-hidden="true" />
                            ) : (
                              <AlertTriangle size={12} aria-hidden="true" />
                            )}
                            {isVerified ? '확인됨' : '확인 필요'}
                          </span>
                          {isMatch && <span className="pill pill-accent">방금 누른 숫자</span>}
                        </div>
                        {(row.meaning || row.basis) && (
                          <div className="src-quick-sub">
                            {[row.meaning, row.basis ? `근거: ${row.basis}` : ''].filter(Boolean).join(' · ')}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        className={`src-quick-btn ${isVerified ? '' : 'is-primary'}`}
                        disabled={savingIdx !== null}
                        onClick={() => void handleToggleChecked(idx)}
                      >
                        {savingIdx === idx
                          ? '저장 중…'
                          : isVerified
                          ? '확인 필요로 되돌리기'
                          : '확인됨으로 바꾸기'}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}

        <div className="src-quick-foot">
          <span>여기서 ‘확인됨’으로 바꾸면 자소서의 숫자 확인 표시가 바로 갱신돼요.</span>
          {source && onFocusInLeftList && (
            <button
              type="button"
              className="src-quick-btn"
              onClick={() => {
                onFocusInLeftList(source.id);
                onClose();
              }}
            >
              왼쪽 경험 목록에서 보기
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
