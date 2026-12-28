import React from 'react';

interface Props {
  elapsedSec: number;
  lastSeconds: number | null; // 이 도구가 이 일을 지난번에 끝낸 시간. 기록이 없으면 null
  agentId: string;
}

export function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return m === 0 ? `${s}초` : s === 0 ? `${m}분` : `${m}분 ${s}초`;
}

// 답을 기다리는 동안의 안내(C-06). 시간은 실제 기록이 있을 때만 말한다.
export const WaitNotice: React.FC<Props> = ({ elapsedSec, lastSeconds, agentId }) => {
  const lines: string[] = [];
  if (lastSeconds !== null && lastSeconds >= 1) lines.push(`지난번에는 ${formatDuration(lastSeconds)} 걸렸어요.`);
  if (agentId === 'codex' && elapsedSec >= 10) lines.push('Codex는 답을 다 쓴 뒤에 한꺼번에 보여 주기도 해요.');
  if (elapsedSec >= 60) lines.push('오래 걸릴 수 있어요. 다른 화면에 가도 계속돼요. 그만두려면 [중단]을 누르세요.');
  if (lines.length === 0) return null;
  return (
    <span data-testid="wait-notice" style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
      {lines.join(' ')}
    </span>
  );
};
