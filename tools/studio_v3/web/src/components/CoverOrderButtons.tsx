import { Activity } from './motion/Activity';
// 고른 문항을 앞 · 뒤로 옮기는 단추. 문항이 하나면 보이지 않아요
import React, { useRef } from 'react';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { api } from '../api';
import { confirmAndFlushBeforeLeave, formatSaveError } from '../utils/saveGuard';
import { moveResumeSourceId } from '../utils/resumeOrder';
import './ResumeExperienceSection.css';

interface Props {
  targetId: string;
  coverIds: string[];
  activeId?: string;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

export const CoverOrderButtons: React.FC<Props> = ({ targetId, coverIds, activeId, onReload, onNotify }) => {
  const busyRef = useRef(false);
  const [moving, setMoving] = React.useState<number>(0);
  const boxRef = useRef<HTMLSpanElement>(null);
  const idx = activeId ? coverIds.indexOf(activeId) : -1;
  if (coverIds.length < 2 || idx < 0) return null;

  const move = async (delta: -1 | 1) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setMoving(delta);
    const expectedIds = [...coverIds];
    try {
      // 적던 글을 먼저 저장해요. 다시 읽을 때 옛 글로 돌아가지 않게
      if (!(await confirmAndFlushBeforeLeave())) return;
      const ids = moveResumeSourceId(expectedIds, expectedIds[idx], delta);
      await api.reorderCovers(targetId, ids, expectedIds);
      await onReload();
      // 끝에 닿아 누른 단추가 잠기면 자판 초점이 사라져요. 남은 단추로 옮겨요
      window.setTimeout(() => {
        if (document.activeElement === document.body) boxRef.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus();
      }, 50);
    } catch (e) {
      onNotify(formatSaveError(e, '문항 차례를 바꾸지 못했어요.'), true);
      await onReload().catch(() => {});
    } finally {
      busyRef.current = false;
      setMoving(0);
    }
  };

  return (
    <span ref={boxRef} style={{ display: 'inline-flex', gap: 4 }}>
      <button type="button" className="res-exp-ctrl-btn" disabled={!!moving || idx === 0} aria-label={`문항 ${idx + 1}을 앞으로 옮기기`} onClick={() => void move(-1)}>
        {moving < 0 ? <Activity label="이동 중" variant="button" /> : <><ArrowLeft size={12} aria-hidden="true" /> 앞으로</>}
      </button>
      <button type="button" className="res-exp-ctrl-btn" disabled={!!moving || idx === coverIds.length - 1} aria-label={`문항 ${idx + 1}을 뒤로 옮기기`} onClick={() => void move(1)}>
        {moving > 0 ? <Activity label="이동 중" variant="button" /> : <><ArrowRight size={12} aria-hidden="true" /> 뒤로</>}
      </button>
    </span>
  );
};
