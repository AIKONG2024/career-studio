import React, { useEffect, useRef, useState } from 'react';
import { Square } from 'lucide-react';
import { runsApi } from '../api_runs';
import { Activity } from './motion/Activity';
import { notifyBgRunActivity, refreshBgRuns, useBgRuns } from '../utils/bgRunsStore';

/** 이 지원할 곳의 자료 모으기가 돌고 있으면 그만둬요. */
export async function cancelCollect(targetId: string): Promise<boolean> {
  const { active } = await runsApi.list();
  const run = active.find((r) => r.scope_key === `target:${targetId}:collect`);
  if (run) await runsApi.cancel(run.run_id);
  await refreshBgRuns();
  return !!run;   // 모으는 중이었는지. 알림의 말이 달라져요
}

/** 기업 자료를 모으는 동안 단계와 지금까지 온 것을 보이고, 그만둘 수 있게 해요. 모으는 중이 아니면 아무것도 안 그려요. */
export const CollectProgress: React.FC<{
  targetId: string;
  expecting?: boolean;
  onFinished?: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}> = ({ targetId, expecting, onFinished, onNotify }) => {
  const { active, cancelRun } = useBgRuns();
  const run = active.find((r) => r.scope_key === `target:${targetId}:collect`);
  const [stopping, setStopping] = useState(false);
  const seen = useRef(false);

  // 모으기를 막 시작했을 때는 다음 확인(5초)을 기다리지 않아요
  useEffect(() => {
    if (!expecting) return;
    const timer = window.setTimeout(notifyBgRunActivity, 500);
    return () => window.clearTimeout(timer);
  }, [expecting]);

  useEffect(() => {
    if (run) seen.current = true;
    else if (seen.current) {
      seen.current = false;
      setStopping(false);
      onFinished?.();
    }
  }, [run]);

  if (!run) return null;
  const found = run.found || [];

  const stop = async () => {
    setStopping(true);
    try {
      await cancelRun(run.run_id);
    } catch {
      setStopping(false);
      onNotify('자료 모으기를 그만두지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
    }
  };

  return (
    <div className="panel" style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <span role="status" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Activity variant="icon" label="" />
          자료를 모으는 중 · {run.stage || '시작하고 있어요'}
        </span>
        {!expecting && (
          <button type="button" className="bg-runs-btn is-stop" disabled={stopping} aria-busy={stopping} onClick={() => void stop()}>
            {stopping ? <Activity variant="button" label="그만두는 중" /> : <><Square size={12} aria-hidden="true" /><span>그만두기</span></>}
          </button>
        )}
      </div>
      {found.length > 0 && (
        <ul aria-label="지금까지 찾은 글" style={{ margin: 0, paddingLeft: 18, color: 'var(--soft)' }}>
          {found.map((title, i) => <li key={`${i}-${title}`}>{title}</li>)}
        </ul>
      )}
    </div>
  );
};
