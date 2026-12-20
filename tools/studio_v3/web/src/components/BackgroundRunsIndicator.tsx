import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, Loader2, Square } from 'lucide-react';
import { formatRunTitle, type BackgroundRunItem } from '../api_runs';
import { useBgRuns } from '../utils/bgRunsStore';
import './BackgroundRunsIndicator.css';

interface Props {
  onNavigateRun: (run: BackgroundRunItem) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

export const BackgroundRunsIndicator: React.FC<Props> = ({ onNavigateRun, onNotify }) => {
  const { active, cancelRun } = useBgRuns();
  const [open, setOpen] = useState(false);
  const [stoppingId, setStoppingId] = useState<string | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (active.length === 0 && open) {
      setOpen(false);
    }
  }, [active.length, open]);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (active.length === 0) return null;

  const handleStop = async (run: BackgroundRunItem) => {
    if (stoppingId) return;
    setStoppingId(run.run_id);
    try {
      await cancelRun(run.run_id);
      onNotify(`'${formatRunTitle(run)}' AI 응답을 중단했어요.`);
    } catch {
      onNotify('응답을 중단하지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
    } finally {
      setStoppingId(null);
    }
  };

  return (
    <div ref={wrapRef} className="bg-runs-wrap">
      <button
        type="button"
        className="bg-runs-pill"
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={`AI가 뒤에서 답하는 중 ${active.length}건, 눌러서 보거나 중단하기`}
        onClick={() => setOpen((v) => !v)}
      >
        <Loader2 size={13} className="bg-runs-spin" aria-hidden="true" />
        <span>답하는 중 {active.length}</span>
      </button>

      {open && (
        <div className="bg-runs-popover" role="dialog" aria-label="뒤에서 답하는 중인 AI 작업">
          <div className="bg-runs-pop-head">
            <strong>뒤에서 답하는 중 ({active.length}건)</strong>
            <span className="bg-runs-pop-sub">다른 화면을 봐도 끝까지 받아 초안 카드로 남겨요.</span>
          </div>
          <ul className="bg-runs-list">
            {active.map((run) => (
              <li key={run.run_id} className="bg-runs-item">
                <div className="bg-runs-item-info">
                  <span className="bg-runs-item-title">{formatRunTitle(run)}</span>
                  <span className="bg-runs-item-meta">
                    {typeof run.elapsed_sec === 'number' ? `${run.elapsed_sec}초째 답하는 중` : '답하는 중'}
                  </span>
                </div>
                <div className="bg-runs-item-actions">
                  <button
                    type="button"
                    className="bg-runs-btn"
                    onClick={() => {
                      setOpen(false);
                      onNavigateRun(run);
                    }}
                  >
                    <ArrowRight size={13} aria-hidden="true" />
                    <span>보러 가기</span>
                  </button>
                  <button
                    type="button"
                    className="bg-runs-btn is-stop"
                    disabled={stoppingId === run.run_id}
                    onClick={() => void handleStop(run)}
                  >
                    <Square size={12} aria-hidden="true" />
                    <span>{stoppingId === run.run_id ? '중단 중…' : '중단'}</span>
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
