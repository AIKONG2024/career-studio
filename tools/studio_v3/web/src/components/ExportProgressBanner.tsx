import { Activity } from './motion/Activity';
import React from 'react';
import { AlertTriangle, CheckCircle2, FolderDown, X } from 'lucide-react';
import './ExportProgressBanner.css';

export interface ExportBannerState {
  phase: 'idle' | 'working' | 'done' | 'error';
  label: string;
  filename?: string;
  elapsedSec?: number;
  hint?: string;
  error?: string;
}

interface Props {
  state: ExportBannerState;
  onDismiss: () => void;
}

export const ExportProgressBanner: React.FC<Props> = ({ state, onDismiss }) => {
  if (state.phase === 'idle') return null;

  if (state.phase === 'working') {
    const sec = state.elapsedSec || 0;
    return (
      <div className="exp-banner is-working" role="status" aria-live="polite">
        <span className="exp-banner-icon" aria-hidden="true">
          <Activity variant="icon" label="" />
        </span>
        <div className="exp-banner-body">
          <div className="exp-banner-title">
            {state.label} 만들고 있어요… <span aria-hidden="true">({sec}초)</span>
          </div>
          <div className="exp-banner-sub">
            {state.hint || '보통 5~10초쯤 걸려요. 다 되면 브라우저 다운로드 폴더에 자동으로 저장돼요.'}
          </div>
        </div>
      </div>
    );
  }

  if (state.phase === 'done') {
    return (
      <div className="exp-banner is-done" role="status" aria-live="polite">
        <span className="exp-banner-icon" aria-hidden="true">
          <CheckCircle2 size={15} />
        </span>
        <div className="exp-banner-body">
          <div className="exp-banner-title">
            <FolderDown size={13} aria-hidden="true" style={{ verticalAlign: '-2px', marginRight: 4 }} />
            <strong>{state.filename || state.label}</strong> 파일을 내려받았어요.
          </div>
          <div className="exp-banner-sub">
            {state.hint || '브라우저의 기본 다운로드 폴더(예: 다운로드 / Downloads)에서 바로 열어 확인할 수 있어요.'}
          </div>
        </div>
        <button
          type="button"
          className="exp-banner-close"
          aria-label="내보내기 안내 닫기"
          onClick={onDismiss}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>
    );
  }

  return (
    <div className="exp-banner is-error" role="alert">
      <span className="exp-banner-icon" aria-hidden="true">
        <AlertTriangle size={15} />
      </span>
      <div className="exp-banner-body">
        <div className="exp-banner-title">{state.label} 만들기에 실패했어요.</div>
        <div className="exp-banner-sub">
          {state.error || '잠시 뒤 다시 시도하거나, 옆의 미리보기를 열어 인쇄(Mac은 ⌘P · 윈도우는 Ctrl+P)로 PDF를 저장해 주세요.'}
        </div>
      </div>
      <button
        type="button"
        className="exp-banner-close"
        aria-label="오류 안내 닫기"
        onClick={onDismiss}
      >
        <X size={14} aria-hidden="true" />
      </button>
    </div>
  );
};
