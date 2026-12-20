import React from 'react';
import { AlertCircle, Check, ExternalLink, Loader2, X } from 'lucide-react';
import './SourceFix4a.css';

export interface BatchImportItem {
  id: string;
  filename: string;
  status: 'queued' | 'working' | 'done' | 'error';
  message: string;
  sourceId?: string;
  chars?: number;
}

interface Props {
  items: BatchImportItem[];
  onOpenSource: (sourceId: string) => void;
  onDismiss: () => void;
}

export const MultiFileImportPanel: React.FC<Props> = ({ items, onOpenSource, onDismiss }) => {
  if (items.length === 0) return null;

  const doneCount = items.filter((x) => x.status === 'done').length;
  const errCount = items.filter((x) => x.status === 'error').length;
  const running = items.some((x) => x.status === 'queued' || x.status === 'working');

  return (
    <section className="fix4a-import-panel" role="region" aria-label="기존 파일 가져오기 진행 현황" aria-live="polite">
      <div className="fix4a-import-head">
        <div className="fix4a-import-title">
          {running
            ? `기존 파일 가져오는 중… (${doneCount + errCount}/${items.length})`
            : `파일 가져오기 완료 · ${doneCount}개 성공${errCount > 0 ? ` · ${errCount}개 실패` : ''}`}
        </div>
        {!running && (
          <button type="button" className="btn sm fix4a-focus-btn" onClick={onDismiss}>
            <X size={12} aria-hidden="true" /> 닫기
          </button>
        )}
      </div>

      <p className="fix4a-import-note">
        파일마다 경험 카드 1개를 만들고 원본 파일과 뽑은 원문을 넣어 뒀어요. AI로는 바로 보내지 않았어요. 카드를 열어{' '}
        <strong>‘대화로 정리하기’</strong>를 누르면 그때 승인 창을 거쳐 초안을 받을 수 있어요.
      </p>

      <ul className="fix4a-import-list">
        {items.map((item) => (
          <li
            key={item.id}
            className={`fix4a-import-item ${
              item.status === 'done' ? 'is-done' : item.status === 'error' ? 'is-error' : ''
            }`}
          >
            <div className="fix4a-import-file-info">
              <span className="fix4a-import-file-name" title={item.filename}>
                {item.status === 'done' && <Check size={12} style={{ marginRight: 5, verticalAlign: '-1px', color: 'var(--ok)' }} aria-hidden="true" />}
                {item.status === 'error' && <AlertCircle size={12} style={{ marginRight: 5, verticalAlign: '-1px', color: 'var(--bad)' }} aria-hidden="true" />}
                {(item.status === 'working' || item.status === 'queued') && (
                  <Loader2 size={12} style={{ marginRight: 5, verticalAlign: '-1px' }} aria-hidden="true" />
                )}
                {item.filename}
              </span>
              <span className="fix4a-import-file-status">{item.message}</span>
            </div>
            {item.status === 'done' && item.sourceId && (
              <button
                type="button"
                className="btn sm fix4a-focus-btn"
                onClick={() => onOpenSource(item.sourceId!)}
              >
                <ExternalLink size={12} aria-hidden="true" /> 카드 열기
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
};
