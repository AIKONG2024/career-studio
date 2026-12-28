import React from 'react';
import { AlertCircle, ArrowRight, CheckCircle2, X } from 'lucide-react';
import { formatRunTitle, type BackgroundRunItem } from '../api_runs';
import { useBgRuns } from '../utils/bgRunsStore';
import { urlReadSummary } from '../utils/urlReadSummary';
import './BackgroundRunsToast.css';
import { useToastSpace } from '../utils/toastSpace';

interface Props {
  onNavigateRun: (run: BackgroundRunItem) => Promise<boolean>;
}

export const BackgroundRunsToast: React.FC<Props> = ({ onNavigateRun }) => {
  const { unreadRecent, ackRun } = useBgRuns();

  const spaceRef = useToastSpace(true);

  if (unreadRecent.length === 0) return null;

  const visible = unreadRecent.slice(0, 3);

  return (
    <div ref={spaceRef} className="bg-toast-stack" role="region" aria-label="뒤에서 끝난 AI 작업 알림" aria-live="polite">
      {visible.map((run) => {
        const read = run.status === 'done' && run.results ? urlReadSummary(run.results) : null;
        const isErr = run.status === 'error' || Boolean(read?.failed);
        const title = formatRunTitle(run);
        const collecting = run.mode === 'collect_intel';
        const msg = read
          ? `${run.company} · ${read.text}`
          : isErr
          ? (collecting ? `${title}를 끝내지 못했어요` : `${title} AI가 답을 끝내지 못했어요`)
          : (collecting ? `${title}가 끝났어요` : `${title} ${run.has_proposals ? '초안이' : '답변이'} 왔어요`);
        return (
          <div key={run.run_id} className={`bg-toast-card ${isErr ? 'is-err' : ''}`} role={isErr ? 'alert' : 'status'}>
            <div className="bg-toast-main">
              {isErr ? (
                <AlertCircle size={16} className="bg-toast-ico is-err" aria-hidden="true" />
              ) : (
                <CheckCircle2 size={16} className="bg-toast-ico is-ok" aria-hidden="true" />
              )}
              <div className="bg-toast-text-wrap">
                <span className="bg-toast-msg">{msg}</span>
                {isErr && run.error_message && (
                  <span className="bg-toast-sub">{run.error_message}</span>
                )}
              </div>
            </div>
            <div className="bg-toast-actions">
              <button
                type="button"
                className="bg-toast-go"
                onClick={async () => {
                  if (await onNavigateRun(run)) void ackRun(run.run_id);
                }}
              >
                <span>보러 가기</span>
                <ArrowRight size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="bg-toast-close"
                aria-label={`${title} 알림 닫기`}
                onClick={() => void ackRun(run.run_id)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
};
