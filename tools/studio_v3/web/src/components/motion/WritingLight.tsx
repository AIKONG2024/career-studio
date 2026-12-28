import { Activity } from '../motion/Activity';
import type React from 'react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Maximize2, Minimize2, Square } from 'lucide-react';
import { InkField } from './InkField';
import './WritingLight.css';

type Props = {
  label: string;
  subject: string;
  status: string;
  seconds: number;
  canStop: boolean;
  stop: () => void;
  compact?: boolean;
  steps?: readonly string[];
  activeStep?: number;
  stepsLabel?: string;
  foundItems?: readonly string[];
  foundLabel?: string;
  hint?: string;
};

// Flow 의 생성 중 테두리: 길이와 굵기가 다른 다섯 겹이 같은 중심으로 돈다. [길이, 두께, 불투명도]
const SNAKE = [[70, 1, .5], [67, 1.5, .3], [64, 2, .5], [60, 3, .75], [57, 4, 1]] as const;

function PrismSnake() {
  const id = useId().replace(/:/g, '');
  return <svg className="ink-snake" aria-hidden="true" focusable="false">
    <linearGradient id={id}>
      <stop stopColor="var(--prism-1)" offset="0%"/>
      <stop stopColor="var(--prism-2)" offset="52%"/>
      <stop stopColor="var(--prism-3)" offset="100%"/>
    </linearGradient>
    {SNAKE.map(([length, width, opacity]) => <rect key={length} width="100%" height="100%" pathLength={100}
      stroke={`url(#${id})`} strokeWidth={width} strokeDasharray={`${length} ${100 - length}`} opacity={opacity}
      style={{ '--base': (length - 70) / 2 } as React.CSSProperties}/>)}
  </svg>;
}

const pad = (n: number) => String(n).padStart(2, '0');

export function WritingLight({
  label,
  subject,
  status,
  seconds,
  canStop,
  stop,
  compact = false,
  steps,
  activeStep,
  stepsLabel = '초안 구성 단계',
  foundItems,
  foundLabel = '지금까지 찾은 자료',
  hint,
}: Props) {
  const [small, minimize] = useState(compact);
  const [stopping, setStopping] = useState(false);
  const panel = useRef<HTMLDialogElement>(null);
  const restore = useRef<HTMLButtonElement>(null);
  const afterCollapse = useRef(false);
  const uid = useId();
  const clock = pad(Math.floor(seconds / 60)) + ':' + pad(seconds % 60);
  const stageSteps = steps && steps.length > 0 ? steps : [label];
  const stepIdx = typeof activeStep === 'number'
    ? Math.max(0, Math.min(stageSteps.length - 1, activeStep))
    : 0;
  const recentFound = foundItems && foundItems.length > 0 ? foundItems.slice(-4).reverse() : [];

  useEffect(() => {
    if (small) {
      if (afterCollapse.current) restore.current?.focus({ preventScroll: true });
      return;
    }
    const d = panel.current!;
    d.showModal();
    return () => {
      if (d.open) d.close();
    };
  }, [small]);

  const hide = () => {
    afterCollapse.current = true;
    minimize(true);
  };
  const cancel = () => {
    if (!canStop || stopping) return;
    setStopping(true);
    stop();
  };

  if (typeof document === 'undefined' || !document.body) return null;

  if (small) {
    return createPortal(
      <div className="ink-island prism-halo" data-busy="true">
        <button type="button" className="ink-island-main" onClick={() => minimize(false)} ref={restore} aria-label="작성 화면 크게 보기">
          <Activity variant="icon" label="" />
          <span className={'ink-island-label' + (stopping ? '' : ' thinking-shimmer')}>{stopping ? '중단 중' : label}</span>
          <time aria-label={`${seconds}초 경과`}>{clock}</time>
          <Maximize2 size={14} aria-hidden="true" />
        </button>
        <button type="button" className="ink-island-stop" aria-label="AI 응답 중단" disabled={!canStop || stopping} onClick={cancel}>
          <Square size={11} fill="currentColor" aria-hidden="true" />
        </button>
      </div>,
      document.body,
    );
  }

  return createPortal(
    <dialog
      className="ink-stage"
      aria-labelledby={uid}
      ref={panel}
      onCancel={(e) => {
        e.preventDefault();
        hide();
      }}
    >
      <div className="ink-shimmer-track" aria-hidden="true">
        <span className="ink-shimmer-bar" />
      </div>
      <div className="ink-stage-scene" aria-hidden="true">
        <InkField className="ink-stage-field" />
      </div>

      {!stopping && <PrismSnake/>}

      <header className="ink-stage-head">
        <span className="ink-stage-subject">{subject || '초안 작성'}</span>
        <button type="button" className="ink-stage-ghost" onClick={hide} autoFocus>
          <Minimize2 size={14} aria-hidden="true" />
          <span>작게 보기</span>
        </button>
      </header>

      <div className="ink-stage-body">
        <h2 id={uid} className="ink-stage-title">{stopping ? '작성을 멈추고 있어요' : label}</h2>
        <p className="ink-stage-status" role="status" aria-live="polite">
          <span className={stopping ? undefined : 'thinking-shimmer'}>{status || '완성된 초안은 직접 받기 전까지 따로 보여요.'}</span>
        </p>

        <ol className="ink-steps" aria-label={stepsLabel}>
          {stageSteps.map((step, i) => {
            const state = stopping ? 'idle' : i < stepIdx ? 'done' : i === stepIdx ? 'active' : 'pending';
            return (
              <li key={step} className={`ink-step is-${state}`}>
                <span className="ink-step-mark" aria-hidden="true">
                  {state === 'done' ? <Check size={11} strokeWidth={2.8} /> : state === 'active' ? <Activity variant="icon" label="" /> : <i />}
                </span>
                <span className="ink-step-label">{step}</span>
              </li>
            );
          })}
        </ol>

        {recentFound.length > 0 && (
          <div className="ink-found" aria-label={foundLabel}>
            <div className="ink-found-head">
              <span>{foundLabel}</span>
              <em>{foundItems?.length}건</em>
            </div>
            <ul className="ink-found-list">
              {recentFound.map((title, i) => (
                <li key={`${i}-${title}`}>{title}</li>
              ))}
            </ul>
          </div>
        )}

        {hint && <p className="ink-stage-hint">{hint}</p>}
      </div>

      <footer className="ink-stage-foot">
        <div className="ink-stage-timer">
          <span className="ink-stage-pulse" aria-hidden="true" />
          <time aria-label={`${seconds}초 경과`}>{clock}</time>
        </div>
        <button type="button" className="ink-stage-stop" onClick={cancel} disabled={!canStop || stopping}>
          <Square size={10} fill="currentColor" aria-hidden="true" />
          <span>중단</span>
        </button>
      </footer>
    </dialog>,
    document.body,
  );
}
