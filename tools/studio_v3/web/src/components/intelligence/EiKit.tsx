import React, { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { prefersReducedMotion } from '../../utils/appleGoogleMotion';
import './EiKit.css';

const useIsomorphicLayoutEffect = typeof window === 'undefined' ? useEffect : useLayoutEffect;

export type EiTone = 'ok' | 'info' | 'watch' | 'crit' | 'idle';

const Z = 0.82;
const Q = Math.sqrt(1 - Z * Z);
export const eiSpring = (p: number): number =>
  p >= 1 ? 1 : 1 - Math.exp(-6.9 * p) * (Math.cos((6.9 * p * Q) / Z) + (Z / Q) * Math.sin((6.9 * p * Q) / Z));

/** 실제 값보다 튀지 않는 단조 보간 곡선 */
export function monotonicCurve(points: readonly (readonly [number, number])[]): string {
  const n = points.length;
  if (n === 0) return '';
  if (n === 1) return `M${points[0][0].toFixed(2)},${points[0][1].toFixed(2)}`;
  const h = (i: number) => points[i + 1][0] - points[i][0] || 1;
  const d = (i: number) => (points[i + 1][1] - points[i][1]) / h(i);
  const m: number[] = new Array(n).fill(0);
  for (let i = 1; i < n - 1; i++) {
    const a = d(i - 1);
    const b = d(i);
    const q = (a * h(i) + b * h(i - 1)) / (h(i - 1) + h(i));
    m[i] = (Math.sign(a) + Math.sign(b)) * Math.min(Math.abs(a), Math.abs(b), Math.abs(q) / 2);
  }
  m[0] = n > 2 ? (3 * d(0) - m[1]) / 2 : d(0);
  m[n - 1] = n > 2 ? (3 * d(n - 2) - m[n - 2]) / 2 : d(0);
  const r = (v: number) => +v.toFixed(2);
  return points
    .map(([x, y], i) => {
      if (i === 0) return `M${r(x)},${r(y)}`;
      const k = h(i - 1) / 3;
      const [a, b] = points[i - 1];
      return `C${r(a + k)},${r(b + m[i - 1] * k)} ${r(x - k)},${r(y - m[i] * k)} ${r(x)},${r(y)}`;
    })
    .join('');
}

export function niceTicks(lo: number, hi: number): number[] {
  const span = Math.max(hi - lo, 1e-6);
  const step = span / 4;
  const pow = 10 ** Math.floor(Math.log10(step));
  const unit = ([1, 2, 2.5, 5, 10].find((k) => k * pow >= step) ?? 10) * pow;
  const out: number[] = [];
  for (let v = Math.ceil(lo / unit) * unit; v <= hi + unit * 0.001; v += unit) {
    out.push(+v.toFixed(6));
    if (out.length >= 6) break;
  }
  return out;
}

/** 5단 신호 배지: 색 + 모양 + 무게 */
export const EiBadge: React.FC<{ tone: EiTone; children: React.ReactNode; className?: string }> = ({
  tone,
  children,
  className = '',
}) => (
  <span className={`ei-badge ${className}`.trim()} data-ei-tone={tone}>
    {children}
  </span>
);

/** 직전 값(또는 90%)에서 목표까지 스프링으로 카운트업. 동작 줄이기 시 즉시 최종값 표시. */
export const EiCountUp: React.FC<{
  value: number;
  format?: (n: number) => string;
  className?: string;
}> = ({ value, format = (n) => Math.round(n).toLocaleString('ko-KR'), className = '' }) => {
  const prevRef = useRef<number>(Math.round(value * 0.88));
  const [shown, setShown] = useState<number>(value);

  useEffect(() => {
    const from = prevRef.current;
    prevRef.current = value;
    if (prefersReducedMotion() || typeof requestAnimationFrame !== 'function' || from === value) {
      setShown(value);
      return;
    }
    let raf = 0;
    const t0 = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / 720);
      const next = from + (value - from) * Math.min(1, eiSpring(p));
      setShown(p >= 1 ? value : next);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);

  return (
    <span className={`ei-num ${className}`.trim()}>
      <span aria-hidden="true">{format(shown)}</span>
      <span className="ei-sr">{format(value)}</span>
    </span>
  );
};

/** 대표 카드 1장 전용 2.5도 3D 스페큘러 틸트 훅 (차트 카드에는 쓰지 않는다) */
export function useCardTilt(maxDeg = 2.5) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const card = ref.current;
    if (!card || prefersReducedMotion()) return;
    if (typeof window === 'undefined' || !window.matchMedia?.('(hover: hover) and (pointer: fine)').matches) return;
    let box: DOMRect | null = null;
    let x = 0;
    let y = 0;
    let tx = 0;
    let ty = 0;
    let raf = 0;
    let last = 0;
    const step = (t: number) => {
      const k = 1 - Math.exp(-Math.min(50, Math.max(0, t - last)) / 90);
      last = t;
      x += (tx - x) * k;
      y += (ty - y) * k;
      card.style.setProperty('--ry', x.toFixed(3) + 'deg');
      card.style.setProperty('--rx', y.toFixed(3) + 'deg');
      raf = Math.hypot(tx - x, ty - y) > 0.005 ? requestAnimationFrame(step) : 0;
    };
    const aim = (a: number, b: number) => {
      tx = a;
      ty = b;
      if (!raf) {
        last = performance.now();
        raf = requestAnimationFrame(step);
      }
    };
    const onEnter = () => {
      box = card.getBoundingClientRect();
    };
    const onMove = (e: PointerEvent) => {
      if (!box || !box.width || !box.height) return;
      const u = ((e.clientX - box.left) / box.width) * 2 - 1;
      const v = ((e.clientY - box.top) / box.height) * 2 - 1;
      const k = maxDeg / Math.max(1, Math.hypot(u, v));
      card.style.setProperty('--mx', ((u + 1) * 50).toFixed(1) + '%');
      card.style.setProperty('--my', ((v + 1) * 50).toFixed(1) + '%');
      card.dataset.lit = 'true';
      aim(u * k, -v * k);
    };
    const onLeave = () => {
      delete card.dataset.lit;
      aim(0, 0);
    };
    card.addEventListener('pointerenter', onEnter);
    card.addEventListener('pointermove', onMove, { passive: true });
    card.addEventListener('pointerleave', onLeave);
    return () => {
      card.removeEventListener('pointerenter', onEnter);
      card.removeEventListener('pointermove', onMove);
      card.removeEventListener('pointerleave', onLeave);
      if (raf) cancelAnimationFrame(raf);
      delete card.dataset.lit;
    };
  }, [maxDeg]);
  return ref;
}

/** Vercel Observability 실측 기반 스프링 링 게이지 */
export const EiRingGauge: React.FC<{
  value: number;
  label: string;
  centerText?: string;
  sublabel?: string;
  size?: number;
  tone?: EiTone;
  prism?: boolean;
}> = ({ value, label, centerText, sublabel, size = 124, tone = 'info', prism = false }) => {
  const gradId = useId().replace(/:/g, '');
  const clamped = Math.max(0, Math.min(100, Math.round(value)));
  const gap = size <= 24 ? 9 : size <= 40 ? 6 : 5;
  const strokeWidth = size <= 24 ? 15 : 10;
  const r = size <= 24 ? 42.5 : 45;

  return (
    <div
      className="ei-gauge"
      data-ei-tone={tone}
      style={{ '--size': `${size}px` } as CSSProperties}
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={clamped}
    >
      <svg
        className={`ei-ring ${prism ? 'is-prism' : ''}`.trim()}
        style={
          {
            '--to': clamped,
            '--gap': gap,
            '--ei-ring-grad': `url(#${gradId})`,
          } as CSSProperties
        }
        viewBox="0 0 100 100"
        aria-hidden="true"
      >
        {prism && (
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--ei-prism-a)" />
              <stop offset="52%" stopColor="var(--ei-prism-b)" />
              <stop offset="100%" stopColor="var(--ei-prism-c)" />
            </linearGradient>
          </defs>
        )}
        <circle className="rest" cx="50" cy="50" r={r} strokeWidth={strokeWidth} pathLength={100} />
        <circle className="val" cx="50" cy="50" r={r} strokeWidth={strokeWidth} pathLength={100} />
      </svg>
      <div className="ei-gauge-center">
        <b className="ei-num">{centerText ?? `${clamped}%`}</b>
        {sublabel && <span>{sublabel}</span>}
      </div>
    </div>
  );
};

/** 다중 호 검증 건강 링 (미검증은 얇은 선) */
export const EiHealthRing: React.FC<{
  segments: { tone: EiTone; pct: number; open?: boolean; label: string }[];
  centerText: string;
  sublabel?: string;
  size?: number;
  ariaLabel: string;
}> = ({ segments, centerText, sublabel, size = 108, ariaLabel }) => {
  let offset = 0;
  return (
    <div
      className="ei-gauge"
      style={{ '--size': `${size}px` } as CSSProperties}
      role="img"
      aria-label={ariaLabel}
    >
      <svg className="ei-health" viewBox="0 0 100 100" aria-hidden="true">
        {segments.every((s) => s.pct <= 0) ? (
          <circle cx="50" cy="50" r="45" pathLength={100} data-ei-tone="idle" data-open="true" style={{ '--s': 0, '--to': 100 } as CSSProperties} />
        ) : (
          segments
            .filter((s) => s.pct > 0)
            .map((seg, i) => {
              const start = offset;
              offset += seg.pct;
              return (
                <circle
                  key={`${seg.label}-${i}`}
                  cx="50"
                  cy="50"
                  r="45"
                  pathLength={100}
                  data-ei-tone={seg.tone}
                  data-open={seg.open ? 'true' : undefined}
                  style={{ '--s': start, '--to': seg.pct } as CSSProperties}
                />
              );
            })
        )}
      </svg>
      <div className="ei-gauge-center">
        <b className="ei-num">{centerText}</b>
        {sublabel && <span>{sublabel}</span>}
      </div>
    </div>
  );
};

/** Perplexity 실측 스타일 스파크라인 (기준 점선 포함) */
export const EiSparkline: React.FC<{
  values: number[];
  direction?: 'up' | 'down' | 'info';
}> = ({ values, direction = 'info' }) => {
  const gradId = useId().replace(/:/g, '');
  if (!values || values.length < 2) return null;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const y = (v: number) => 2 + (21 * (hi - v)) / (hi - lo || 1);
  const pts = values.map((v, i) => [(i * 150) / (values.length - 1), y(v)] as const);
  const path = monotonicCurve(pts);
  const baseY = y(values[0]);

  return (
    <div className="ei-spark" data-dir={direction} aria-hidden="true">
      <svg viewBox="0 0 150 25" preserveAspectRatio="none">
        <defs>
          <linearGradient id={gradId} x2="0" y2="1">
            <stop offset="0%" stopColor="currentColor" stopOpacity="0.28" />
            <stop offset="96%" stopColor="currentColor" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${path}L150,25L0,25Z`} fill={`url(#${gradId})`} />
        <path
          d={`M0,${baseY.toFixed(2)}H150`}
          stroke="var(--ei-text-3)"
          strokeWidth="0.6"
          strokeDasharray="2 2"
          vectorEffect="non-scaling-stroke"
        />
        <path d={path} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>
    </div>
  );
};

/** 5칸 분할 의견/충족 막대 */
export const EiSegBar: React.FC<{ filled: number; total?: number; tone?: EiTone }> = ({
  filled,
  total = 5,
  tone = 'info',
}) => (
  <i
    className="ei-seg"
    data-ei-tone={tone}
    aria-hidden="true"
    style={{ '--n': total, '--on': Math.max(0, Math.min(total, filled)) } as CSSProperties}
  />
);

/** 스프링 슬라이딩 캡슐 탭 */
export function EiCapsuleTabs<T extends string>({
  tabs,
  active,
  onChange,
  ariaLabel,
}: {
  tabs: readonly { id: T; label: string; count?: number }[];
  active: T;
  onChange: (id: T) => void;
  ariaLabel: string;
}) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);

  useIsomorphicLayoutEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const place = () => {
      const btn = el.querySelector<HTMLElement>('[aria-selected="true"]');
      if (!btn || !btn.offsetWidth) return;
      el.style.setProperty('--x', `${btn.offsetLeft}px`);
      el.style.setProperty('--w', `${btn.offsetWidth}px`);
      // 본문에서 '원문 목록'을 눌러도 선택 표시가 막대 밖에 남지 않게 한다.
      // scrollIntoView는 방금 펼친 원문까지 따라 움직일 수 있어 가로 위치만 바꾼다.
      if (el.scrollWidth > el.clientWidth) {
        const left = btn.offsetLeft - 3;
        const right = btn.offsetLeft + btn.offsetWidth + 3;
        if (left < el.scrollLeft) el.scrollLeft = Math.max(0, left);
        else if (right > el.scrollLeft + el.clientWidth) el.scrollLeft = right - el.clientWidth;
      }
    };
    place();
    const raf = typeof requestAnimationFrame === 'function' ? requestAnimationFrame(() => setReady(true)) : 0;
    if (typeof ResizeObserver === 'undefined') return () => { if (raf) cancelAnimationFrame(raf); };
    const ro = new ResizeObserver(place);
    ro.observe(el);
    return () => {
      ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
    };
  }, [active, tabs.length]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    const idx = tabs.findIndex((t) => t.id === active);
    if (idx < 0) return;
    const nextIdx =
      e.key === 'ArrowRight'
        ? (idx + 1) % tabs.length
        : e.key === 'ArrowLeft'
          ? (idx - 1 + tabs.length) % tabs.length
          : e.key === 'Home'
            ? 0
            : e.key === 'End'
              ? tabs.length - 1
              : -1;
    if (nextIdx >= 0) {
      e.preventDefault();
      onChange(tabs[nextIdx].id);
      const btns = boxRef.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]');
      btns?.[nextIdx]?.focus();
    }
  };

  return (
    <div
      ref={boxRef}
      className="ei-tabs"
      role="tablist"
      aria-label={ariaLabel}
      data-ready={ready ? 'true' : undefined}
      onKeyDown={onKeyDown}
    >
      <span className="ei-tabs-thumb" aria-hidden="true" />
      {tabs.map((tab) => {
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.id)}
          >
            {tab.label}
            {typeof tab.count === 'number' && <em>{tab.count}</em>}
          </button>
        );
      })}
    </div>
  );
}

/** Perplexity 스타일 인터랙티브 영역 추이 차트 (크로스헤어 + 플로팅 유리 툴팁 + 키보드 탐색) */
export const EiInteractiveAreaChart: React.FC<{
  labels: string[];
  values: number[];
  primaryLabel: string;
  secondaryValues?: (number | undefined)[];
  secondaryLabel?: string;
  formatValue?: (v: number) => string;
  formatSecondary?: (v: number) => string;
  ariaLabel: string;
}> = ({
  labels,
  values,
  primaryLabel,
  secondaryValues,
  secondaryLabel,
  formatValue = (v) => v.toLocaleString('ko-KR'),
  formatSecondary = (v) => v.toLocaleString('ko-KR'),
  ariaLabel,
}) => {
  const gradId = useId().replace(/:/g, '');
  const hostRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 620, h: 224 });
  const [activeIdx, setActiveIdx] = useState<number | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const sync = () => {
      if (el.clientWidth > 0 && el.clientHeight > 0) {
        setSize({ w: el.clientWidth, h: el.clientHeight });
      }
    };
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  if (!values || values.length === 0) return null;

  const n = values.length;
  const L = 12;
  const R = 64;
  const T = 16;
  const B = 28;
  const W = size.w;
  const H = size.h;
  const base = values[0];
  const allVals = [base, ...values, ...(secondaryValues?.filter((x): x is number => typeof x === 'number') || [])];
  const lo = Math.min(...allVals);
  const hi = Math.max(...allVals);
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.14;
  const min = lo - pad;
  const max = hi + pad;
  const X = (k: number) => (n === 1 ? (W - R + L) / 2 : L + (k * (W - R - L)) / (n - 1));
  const Y = (v: number) => T + ((H - T - B) * (max - v)) / (max - min || 1);

  const pts = values.map((v, i) => [X(i), Y(v)] as const);
  const linePath = monotonicCurve(pts);
  const baseY = Y(base);
  const yTicks = niceTicks(min, max);
  const idx = activeIdx ?? n - 1;
  const activeX = X(idx);
  const activeY = Y(values[idx]);
  const deltaPct = base !== 0 ? ((values[idx] - base) / Math.abs(base)) * 100 : 0;
  const flipTip = activeX + 190 > W;

  const pickByClientX = (clientX: number) => {
    const rect = hostRef.current?.getBoundingClientRect();
    if (!rect || n <= 1) {
      setActiveIdx(0);
      return;
    }
    const rel = (clientX - rect.left - L) / Math.max(1, rect.width - R - L);
    setActiveIdx(Math.max(0, Math.min(n - 1, Math.round(rel * (n - 1)))));
  };

  const secPts = secondaryValues
    ? secondaryValues
        .map((v, i) => (typeof v === 'number' ? ([X(i), Y(v)] as const) : null))
        .filter((p): p is readonly [number, number] => p !== null)
    : [];

  return (
    <div
      ref={hostRef}
      className="ei-plot"
      role="slider"
      tabIndex={0}
      aria-label={ariaLabel}
      aria-valuemin={0}
      aria-valuemax={Math.max(0, n - 1)}
      aria-valuenow={idx}
      aria-valuetext={`${labels[idx] || ''}, ${primaryLabel} ${formatValue(values[idx])}`}
      data-on={activeIdx !== null ? 'true' : undefined}
      style={
        {
          '--x': `${activeX.toFixed(1)}px`,
          '--y': `${activeY.toFixed(1)}px`,
          '--ei-tone': values[idx] >= base ? 'var(--ei-up)' : 'var(--ei-down)',
        } as CSSProperties
      }
      onPointerMove={(e) => pickByClientX(e.clientX)}
      onPointerLeave={() => setActiveIdx(null)}
      onFocus={() => setActiveIdx(idx)}
      onBlur={() => setActiveIdx(null)}
      onKeyDown={(e) => {
        const next =
          e.key === 'ArrowRight' || e.key === 'ArrowUp'
            ? Math.min(n - 1, idx + 1)
            : e.key === 'ArrowLeft' || e.key === 'ArrowDown'
              ? Math.max(0, idx - 1)
              : e.key === 'Home'
                ? 0
                : e.key === 'End'
                  ? n - 1
                  : -1;
        if (next >= 0) {
          e.preventDefault();
          setActiveIdx(next);
        } else if (e.key === 'Escape') {
          setActiveIdx(null);
        }
      }}
    >
      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
        <defs>
          <linearGradient id={`${gradId}-fill`} x1="0" y1={T} x2="0" y2={H - B} gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="var(--ei-info)" stopOpacity="0.24" />
            <stop offset="100%" stopColor="var(--ei-info)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {yTicks.map((t) => (
          <g key={t}>
            <path className="grid" d={`M${L},${Y(t).toFixed(1)}H${W - R}`} />
            <text x={W - R + 8} y={Y(t) + 4}>
              {formatValue(t)}
            </text>
          </g>
        ))}
        <path className="base" d={`M${L},${baseY.toFixed(1)}H${W - R}`} />
        {n > 1 && (
          <path
            d={`${linePath}L${X(n - 1).toFixed(1)},${(H - B).toFixed(1)}L${X(0).toFixed(1)},${(H - B).toFixed(1)}Z`}
            fill={`url(#${gradId}-fill)`}
          />
        )}
        <path d={linePath} fill="none" stroke="var(--ei-info)" strokeWidth="2" strokeLinecap="round" />
        {secPts.length > 1 && (
          <path
            d={monotonicCurve(secPts)}
            fill="none"
            stroke="var(--ei-ok)"
            strokeWidth="1.75"
            strokeDasharray="5 3"
          />
        )}
        {pts.map(([px, py], i) => (
          <circle
            key={i}
            cx={px}
            cy={py}
            r={activeIdx === i ? 5 : 3.2}
            fill="var(--ei-info)"
            stroke="var(--ei-surface)"
            strokeWidth="1.5"
          />
        ))}
        {labels.map((lbl, i) => (
          <text key={i} x={X(i)} y={H - 6} textAnchor={i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}>
            {lbl}
          </text>
        ))}
      </svg>
      <i className="ei-cross" aria-hidden="true" />
      <i className="ei-dot" aria-hidden="true" />
      <div className="ei-tip ei-glass" data-flip={flipTip ? 'true' : undefined} aria-hidden="true">
        <b className="ei-tip-head">{labels[idx]}</b>
        <dl>
          <div>
            <dt>{primaryLabel}</dt>
            <dd>{formatValue(values[idx])}</dd>
          </div>
          {secondaryLabel && typeof secondaryValues?.[idx] === 'number' && (
            <div>
              <dt>{secondaryLabel}</dt>
              <dd>{formatSecondary(secondaryValues[idx]!)}</dd>
            </div>
          )}
          {n > 1 && idx > 0 && (
            <div>
              <dt>시작 대비</dt>
              <dd>{`${deltaPct >= 0 ? '▲' : '▼'} ${Math.abs(deltaPct).toFixed(1)}%`}</dd>
            </div>
          )}
        </dl>
      </div>
    </div>
  );
};

export interface RadarAxis {
  name: string;
  value: number | null;
  blocker?: boolean;
}

export interface GateVerdict {
  tone: EiTone;
  label: string;
  reasons: string[];
}

export const RADAR_PASS = 70;

/** 평균보다 막힘이 먼저: 막힘(crit) -> 미평가(idle) -> 기준 미만(watch) -> 통과(ok) */
export function evaluateGate(axes: readonly RadarAxis[]): GateVerdict {
  const blockers = axes.filter((a) => a.blocker);
  const unassessed = axes.filter((a) => a.value === null);
  const weak = axes
    .filter((a): a is RadarAxis & { value: number } => a.value !== null && a.value < RADAR_PASS)
    .sort((a, b) => a.value - b.value);

  if (blockers.length > 0) {
    return { tone: 'crit', label: '제출 보류', reasons: blockers.map((a) => `${a.name} 확인 필요`) };
  }
  if (unassessed.length > 0 && weak.length === 0) {
    return { tone: 'idle', label: '확인 전', reasons: unassessed.map((a) => `${a.name} 미평가`) };
  }
  if (weak.length > 0) {
    return {
      tone: 'watch',
      label: '보완 후 제출',
      reasons: [...weak.map((a) => `${a.name} ${Math.round(a.value)}점`), ...unassessed.map((a) => `${a.name} 미평가`)],
    };
  }
  return { tone: 'ok', label: '제출 가능', reasons: [] };
}

/** 5~6축 제출 전 점검 SVG 레이더 (기준선 70점 점선 · 미평가는 빈 원) */
export const EiRadarChart: React.FC<{ axes: readonly RadarAxis[]; ariaLabel?: string }> = ({
  axes,
  ariaLabel,
}) => {
  if (!axes.length) return null;
  const cx = 160;
  const cy = 130;
  const r = 82;
  const at = (v: number, i: number): [number, number] => {
    const theta = (i / axes.length - 0.25) * 2 * Math.PI;
    return [+(cx + ((r * v) / 100) * Math.cos(theta)).toFixed(1), +(cy + ((r * v) / 100) * Math.sin(theta)).toFixed(1)];
  };
  const poly = (fn: (a: RadarAxis) => number | null) =>
    axes
      .flatMap((a, i) => {
        const val = fn(a);
        if (val === null) return [];
        const [px, py] = at(Math.max(0, Math.min(100, val)), i);
        return [`${px},${py}`];
      })
      .join(' ');

  return (
    <div className="ei-radar">
      <svg
        viewBox="0 0 320 260"
        role="img"
        aria-label={ariaLabel || axes.map((a) => `${a.name} ${a.value === null ? '미평가' : `${Math.round(a.value)}점`}`).join(', ')}
      >
        {[25, 50, 75, 100].map((level) => (
          <polygon key={level} className="grid" points={poly(() => level)} />
        ))}
        <polygon className="pass" points={poly(() => RADAR_PASS)} />
        <g className="shape">
          {axes.filter((a) => a.value !== null).length >= 3 && (
            <polygon className="area" points={poly((a) => a.value)} />
          )}
          {axes.map((a, i) => {
            const [x, y] = at(a.value ?? 100, i);
            if (a.value === null) return <circle key={a.name} className="none" cx={x} cy={y} r={4} />;
            if (a.blocker) {
              return <polygon key={a.name} className="crit-mark" points={`${x},${y - 6} ${x + 6},${y + 5} ${x - 6},${y + 5}`} />;
            }
            if (a.value < RADAR_PASS) {
              return <path key={a.name} className="low-mark" d={`M${x},${y - 6}l6,6l-6,6l-6,-6z`} />;
            }
            return <circle key={a.name} className="dot" cx={x} cy={y} r={3.5} />;
          })}
        </g>
        {axes.map((a, i) => {
          const [x, y] = at(118, i);
          const dx = x - cx;
          const anchor = dx > 4 ? 'start' : dx < -4 ? 'end' : 'middle';
          const cls = a.blocker ? 'is-crit' : a.value !== null && a.value < RADAR_PASS ? 'is-low' : undefined;
          return (
            <text key={a.name} x={x} y={y} textAnchor={anchor} className={cls}>
              {`${a.name} ${a.value === null ? '미평가' : Math.round(a.value)}`}
            </text>
          );
        })}
      </svg>
    </div>
  );
};
