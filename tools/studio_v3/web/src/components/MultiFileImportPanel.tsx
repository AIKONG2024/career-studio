import React from 'react';
import { AlertCircle, Check, Clock, ExternalLink, Sparkles, X } from 'lucide-react';
import { Activity } from './motion/Activity';
import './SourceFix4a.css';

export interface BatchImportItem {
  id: string;
  filename: string;
  status: 'queued' | 'working' | 'done' | 'error';
  message: string;
  sourceId?: string;
  /** 여럿으로 나눌 만큼 긴 글이에요 */
  canSplit?: boolean;
}

interface Props {
  items: BatchImportItem[];
  onOpenSource: (sourceId: string) => void;
  /** 그 카드를 열고 '전체 분리 · 정리하기'를 시작해요 */
  onSplitSource: (sourceId: string) => void;
  onDismiss: () => void;
}

export const MultiFileImportPanel: React.FC<Props> = ({ items, onOpenSource, onSplitSource, onDismiss }) => {
  if (items.length === 0) return null;

  const doneCount = items.filter((x) => x.status === 'done').length;
  const errCount = items.filter((x) => x.status === 'error').length;
  const running = items.some((x) => x.status === 'queued' || x.status === 'working');
  const progress = items.length > 0 ? Math.round(((doneCount + errCount) / items.length) * 100) : 0;

  return (
    <section className="fix4a-import-panel" role="region" aria-label="기존 파일 가져오기 진행 현황" aria-live="polite" aria-busy={running || undefined}>
      <div className="fix4a-import-head">
        <div className="fix4a-import-title">
          {running ? (
            <Activity
              label={`기존 파일 가져오는 중 (${doneCount + errCount}/${items.length})`}
              live={false}
              progress={progress}
            />
          ) : (
            `파일 가져오기 완료 · ${doneCount}개 성공${errCount > 0 ? ` · ${errCount}개 실패` : ''}`
          )}
        </div>
        {!running && (
          <button type="button" className="btn sm fix4a-focus-btn" onClick={onDismiss}>
            <X size={12} aria-hidden="true" /> 닫기
          </button>
        )}
      </div>

      {(running || doneCount > 0) && (
      <p className="fix4a-import-note">
        파일마다 경험 카드 1개를 만들고 원본 파일과 뽑은 원문을 넣어 뒀어요. 가져오기만으로는 AI에 보내지 않아요. <strong>‘전체 분리 · 정리하기’</strong>를 누르면 승인 창을 거쳐 경험, 이력, 관점, 증빙을 카드 초안으로 나눠 드려요.
      </p>
      )}

      <ul className="fix4a-import-list">
        {items.map((item) => (
          <li
            key={item.id}
            aria-busy={item.status === 'working' || undefined}
            className={`fix4a-import-item ${
              item.status === 'done' ? 'is-done' : item.status === 'error' ? 'is-error' : item.status === 'working' ? 'is-working' : ''
            }`}
          >
            <div className="fix4a-import-file-info">
              <span className="fix4a-import-file-name" title={item.filename}>
                {item.status === 'done' && <Check size={12} style={{ color: 'var(--ok)', flexShrink: 0 }} aria-hidden="true" />}
                {item.status === 'error' && <AlertCircle size={12} style={{ color: 'var(--bad)', flexShrink: 0 }} aria-hidden="true" />}
                {item.status === 'working' && <Activity variant="icon" label="" />}
                {item.status === 'queued' && <Clock size={12} style={{ color: 'var(--mute)', flexShrink: 0 }} aria-hidden="true" />}
                <span className="fix4a-import-file-label">{item.filename}</span>
              </span>
              <span className="fix4a-import-file-status">{item.message}</span>
            </div>
            {item.status === 'done' && item.sourceId && (
              <span className="split-raw-buttons">
                {item.canSplit && (
                  <button type="button" className="btn sm solid fix4a-focus-btn split-go" onClick={() => onSplitSource(item.sourceId!)}>
                    <Sparkles size={13} aria-hidden="true" /> 전체 분리 · 정리하기
                  </button>
                )}
                <button type="button" className="btn sm fix4a-focus-btn" onClick={() => onOpenSource(item.sourceId!)}>
                  <ExternalLink size={12} aria-hidden="true" /> 카드 열기
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
};
