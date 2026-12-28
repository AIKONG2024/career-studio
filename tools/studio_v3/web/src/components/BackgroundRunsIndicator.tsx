import React, { useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, Square, X } from 'lucide-react';
import { formatRunTitle, type BackgroundRunItem } from '../api_runs';
import { useBgRuns } from '../utils/bgRunsStore';
import { useLocalJobs, type LocalJob } from '../utils/localActivity';
import { Activity } from './motion/Activity';
import './BackgroundRunsIndicator.css';

interface Props {
  onNavigateRun: (run: BackgroundRunItem) => Promise<boolean>;
  jump: (where: NonNullable<LocalJob['where']>, coverId?: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function elapsed(seconds: number) {
  const value = Math.max(0, Math.floor(seconds));
  return value < 60 ? `${value}초` : `${Math.floor(value / 60)}분 ${value % 60}초`;
}

function RunTime({ started, seconds }: { started: number; seconds?: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (typeof seconds === 'number') return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [seconds]);
  if (!Number.isFinite(started) && seconds === undefined) return null;
  return <time>{elapsed(seconds ?? (now - started) / 1000)}</time>;
}

export const BackgroundRunsIndicator: React.FC<Props> = ({ onNavigateRun, jump, onNotify }) => {
  const { active, cancelRun } = useBgRuns();
  const local = useLocalJobs();
  const count = active.length + local.length;
  const [open, setOpen] = useState(false);
  const [stopping, setStopping] = useState<ReadonlySet<string>>(new Set());
  const pending = useRef(new Set<string>());
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!count) setOpen(false);
  }, [count]);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: Event) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || document.querySelector('dialog[open], [aria-modal="true"]')) return;
      e.preventDefault();
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener('pointerdown', onOutside);
    document.addEventListener('focusin', onOutside);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onOutside);
      document.removeEventListener('focusin', onOutside);
      window.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (!count) return null;

  const stop = async (run: BackgroundRunItem) => {
    if (!run.run_id || pending.current.has(run.run_id)) return;
    pending.current.add(run.run_id);
    setStopping(new Set(pending.current));
    try {
      const cancelled = await cancelRun(run.run_id);
      onNotify(cancelled ? `‘${formatRunTitle(run)}’ 작업을 중단했어요.` : '이미 끝났거나 중단할 수 없는 작업이에요.');
    } catch {
      onNotify('작업을 중단하지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
    } finally {
      pending.current.delete(run.run_id);
      setStopping(new Set(pending.current));
    }
  };

  return (
    <div ref={wrap} className="bg-runs-wrap">
      <button type="button" ref={trigger} className="bg-runs-pill"
        aria-expanded={open} aria-haspopup="dialog" aria-controls={open ? panelId : undefined}
        aria-label={`진행 중인 작업 ${count}건 보기`} onClick={() => setOpen(v => !v)}>
        <Activity variant="icon" label="" />
        <span className="bg-runs-caption">진행 중</span><strong>{count}</strong>
      </button>
      {open && (
        <div className="bg-runs-popover" id={panelId} role="dialog" aria-label="진행 중인 작업">
          <div className="bg-runs-pop-head">
            <strong>진행 중인 작업 {count}건</strong>
            <button type="button" className="bg-runs-close" aria-label="작업 목록 닫기"
              onClick={() => { setOpen(false); trigger.current?.focus(); }}><X size={16} /></button>
          </div>
          <ul className="bg-runs-list scroll-edge">
            {active.map(run => {
              const title = formatRunTitle(run);
              const busy = stopping.has(run.run_id);
              const status = run.stage || (run.mode === 'collect_intel' ? '자료를 모으는 중' : 'AI가 답하는 중');
              return (
                <li key={run.run_id || run.scope_key} className="bg-runs-item">
                  <div className="bg-runs-item-info">
                    <span className="bg-runs-item-title">{title}</span>
                    <RunTime started={Date.parse(run.started_at)} seconds={run.elapsed_sec} />
                  </div>
                  <Activity variant="inline" className="bg-runs-item-meta" live={false} label={busy ? '중단하는 중' : status} />
                  <div className="bg-runs-item-actions">
                    <button type="button" className="bg-runs-btn" aria-label={title + ' 보러 가기'}
                      onClick={async () => { if (await onNavigateRun(run)) setOpen(false); }}>
                      <ArrowRight size={13} aria-hidden="true" />보러 가기
                    </button>
                    <button type="button" className="bg-runs-btn is-stop" aria-label={title + ' 중단'}
                      disabled={busy || !run.run_id} onClick={() => void stop(run)}>
                      <Square size={11} aria-hidden="true" />{busy ? '중단 중' : '중단'}
                    </button>
                  </div>
                </li>
              );
            })}
            {local.map(job => (
              <li key={job.id} className="bg-runs-item">
                <div className="bg-runs-item-info">
                  <span className="bg-runs-item-title">{job.label}</span>
                  <RunTime started={job.started} />
                </div>
                <Activity label="처리 중" live={false} className="bg-runs-item-meta" />
                {job.where && <div className="bg-runs-item-actions">
                  <button type="button" className="bg-runs-btn" aria-label={job.label + ' 보러 가기'}
                    onClick={() => { if (job.where) jump(job.where, job.coverId); setOpen(false); }}>
                    <ArrowRight size={13} aria-hidden="true" />보러 가기
                  </button>
                </div>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
