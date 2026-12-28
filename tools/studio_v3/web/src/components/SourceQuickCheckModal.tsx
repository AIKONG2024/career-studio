import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, X } from 'lucide-react';
import { api, ConflictError } from '../api';
import type { SourceItem } from '../types';
import type { SourceNumber } from '../types_numbers';
import { mayRedo, placeOf, type NumberEdit } from '../utils/numberRows';
import { enqueueRecordSave, formatSaveError } from '../utils/saveGuard';
import { olderOutputVersion } from './write/pure';
import { Activity } from './motion/Activity';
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
  const [saved, setSaved] = useState<SourceItem | null>(source); // 지금 저장돼 있는 이 경험
  const localNumbers: SourceNumber[] = saved?.numbers || [];
  const [refreshingLatest, setRefreshingLatest] = useState(false);
  const [savingIdx, setSavingIdx] = useState<number | null>(null);
  const [errMsg, setErrMsg] = useState('');
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setSaved(source);
    setErrMsg('');
    setSavingIdx(null);
    if (!source) {
      setRefreshingLatest(false);
      return;
    }
    let alive = true;
    setRefreshingLatest(true);
    // 자소서 화면의 목록은 다른 창이 고친 것을 모른다. 열 때 지금 저장된 숫자를 읽어 보인다
    api.getSource(source.id)
      .then(({ source: now }) => {
        if (alive) setSaved((shown) => (shown && olderOutputVersion(now.updated_at, shown.updated_at) ? shown : now));
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setRefreshingLatest(false);
      });
    return () => {
      alive = false;
    };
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
    if (!saved || savingIdx !== null) return;
    const row = localNumbers[idx];
    if (!row) return;
    const nextChecked = row.checked === '확인됨' ? '확인 필요' : '확인됨';
    const edit: NumberEdit = {
      row,
      ask: `그래도 '${nextChecked}'${nextChecked === '확인됨' ? '으로' : '로'} 표시할까요?`,
      apply: (list) => {
        const at = placeOf(list, row);
        return list.map((n, i) => (i === at ? { ...n, checked: nextChecked } : n));
      },
    };
    setSavingIdx(idx);
    setErrMsg('');
    try {
      // 목록을 통째로 보내지 않고, 지금 저장된 목록에 이 표시만 한다. 다른 창이 고치고 더하고 지운 숫자가 되돌아가지 않게
      const { now, done } = await enqueueRecordSave(`source:${saved.id}`, async () => {
        let latest = saved;
        for (let tries = 0; ; tries++) {
          if (!mayRedo(edit, latest.numbers || [])) return { now: latest, done: false };
          try {
            const numbers = edit.apply(latest.numbers || []);
            return { now: await api.updateSource(latest.id, { numbers, expected_updated_at: latest.updated_at }), done: true };
          } catch (e) {
            if (!(e instanceof ConflictError) || !e.current || tries > 3) throw e;
            latest = e.current;
          }
        }
      });
      setSaved(now);
      if (done) onSourceUpdated(now);
      else if (placeOf(now.numbers || [], row) < 0) setErrMsg('이미 지운 숫자예요.');
    } catch (e) {
      setErrMsg(formatSaveError(e, '숫자 확인 상태를 저장하지 못했어요.'));
    } finally {
      setSavingIdx(null);
    }
  };

  const fields = saved?.blocks;
  const snippet = [...new Set([fields?.summary, fields?.action, fields?.result_metric, fields?.result_qual]
    .filter((s) => Boolean(s?.trim())))].join('\n');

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
            경험 하나를 정확히 찾지 못했어요. ‘내 경험’에서 이름이 같거나 지워진 항목이 있는지 확인해 주세요.
          </div>
        ) : (
          <>
            {snippet && <div className="src-quick-summary">{snippet}</div>}

            <div className="src-quick-sec-head">
              <h3 className="src-quick-sec-title">
                이 경험의 숫자 ({localNumbers.length}개)
              </h3>
              {refreshingLatest && <Activity label="최신 숫자 확인 중" />}
            </div>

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
                        aria-busy={savingIdx === idx}
                        onClick={() => void handleToggleChecked(idx)}
                      >
                        {savingIdx === idx ? (
                          <Activity variant="button" label="저장 중" />
                        ) : isVerified ? (
                          '확인 필요로 되돌리기'
                        ) : (
                          '확인됨으로 바꾸기'
                        )}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}

        <div className="src-quick-foot">
          {localNumbers.length > 0 && <span>숫자를 확인하면 지금 본문에 반영돼요. 이전 초안은 부탁할 때의 자료를 기준으로 표시해요.</span>}
          {source && onFocusInLeftList && (
            <button
              type="button"
              className="src-quick-btn"
              onClick={() => {
                onFocusInLeftList(source.id);
                onClose();
              }}
            >
              참고 자료에서 이 경험 보기
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
