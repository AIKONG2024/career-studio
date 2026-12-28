import React, { useEffect, useId, useRef, useState, type CSSProperties } from 'react';
import { ArrowRight, Check, ChevronDown, Copy, TriangleAlert } from 'lucide-react';
import type { DartTableData, FinancialPoint, RevenueSegment } from '../types';
import { copyToClipboard } from '../utils/text';
import { DartTable } from './DartTable';
import { EiBadge, monotonicCurve, niceTicks, useCardTilt, type EiTone } from './intelligence/EiKit';

/* ---------- 그리기 전의 계산: 저장된 숫자만 쓰고, 견줄 수 없는 것은 견주지 않는다 ---------- */

/** 벤토 칸의 너비(c), 중간 화면의 너비(m), 나타나는 차례(i) */
export const cell = (c: number, m = 12, i = 0) => ({ '--c': c, '--m': m, '--i': i }) as CSSProperties;

const isNum = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const plainNumber = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 1 });

/** '2024 연간'과 '2025 3분기누적'처럼 길이가 다른 기간을 가려낸다 */
function periodOf(raw?: string): { year: number | null; span: string } {
  const text = String(raw || '').normalize('NFC');
  const year = text.match(/(?:19|20)\d{2}/);
  return {
    year: year ? Number(year[0]) : null,
    span: text.replace(/(?:19|20)\d{2}/, '').replace(/연간|년|\s/g, ''),
  };
}
const sameSpan = (a: FinancialPoint, b: FinancialPoint) => periodOf(a.period).span === periodOf(b.period).span;

/** 매출이 있고 마지막 시점과 단위가 같은 것만. 단위가 다른 값을 한 축에 올리지 않는다 */
export function chartPoints(series: FinancialPoint[]): { points: FinancialPoint[]; skipped: number } {
  const valid = series.filter((d) => d && isNum(d.revenue_num) && d.revenue_num > 0);
  const unit = valid[valid.length - 1]?.unit || '';
  const points = valid.filter((d) => (d.unit || '') === unit);
  return { points, skipped: valid.length - points.length };
}

/** 바로 앞 해의 같은 기간과 견준 매출 증감률. 기간이나 해가 맞지 않으면 말하지 않는다 */
export function yearGrowth(points: FinancialPoint[], at: number): number | null {
  const now = points[at];
  const year = now && periodOf(now.period).year;
  if (!now || !year || !isNum(now.revenue_num)) return null;
  const before = points.find(
    (p) => periodOf(p.period).year === year - 1 && sameSpan(p, now) && (p.unit || '') === (now.unit || ''),
  );
  if (!before || !isNum(before.revenue_num) || before.revenue_num <= 0) return null;
  return ((now.revenue_num - before.revenue_num) / before.revenue_num) * 100;
}

/** 작은 추세선에 쓸 값: 마지막 시점과 기간의 길이가 같은 것만 */
export function sparkValues(points: FinancialPoint[]): number[] {
  const last = points[points.length - 1];
  return last ? points.filter((p) => sameSpan(p, last)).map((p) => p.revenue_num as number) : [];
}

/** AI가 정리한 실적이 없을 때 OpenDART 표의 숫자를 그대로 옮긴다 */
export function seriesFromDart(table?: DartTableData): FinancialPoint[] {
  if (!table?.years?.length || table.unit !== 'KRW') return [];
  const read = (raw: string) => {
    const n = Number(String(raw || '').replace(/,/g, ''));
    return raw && Number.isFinite(n) ? n / 1e8 : undefined;
  };
  const label = (n?: number) => (n === undefined ? undefined : `${plainNumber(n)}억원`);
  return [...table.years]
    .sort((a, b) => a.year - b.year)
    .map((y) => {
      const revenue = read(y.revenue);
      const op = read(y.op);
      return {
        period: `${y.year} 연간`,
        unit: '억원',
        revenue_num: revenue,
        op_num: op,
        revenue_label: label(revenue),
        op_label: label(op),
        margin_pct: revenue && op !== undefined ? Math.round((op / revenue) * 1000) / 10 : undefined,
      };
    });
}

const revenueText = (d: FinancialPoint) => d.revenue_label || `${plainNumber(d.revenue_num || 0)}${d.unit || ''}`;
const opText = (d: FinancialPoint) => d.op_label || (isNum(d.op_num) ? `${plainNumber(d.op_num)}${d.unit || ''}` : '');
const growthText = (g: number) => `${g >= 0 ? '▲' : '▼'} ${Math.abs(g).toFixed(1)}%`;

const SourceLine: React.FC<{ source?: string; asOf?: string }> = ({ source, asOf }) => (
  <p className="cd-source">출처 {source || '모아 둔 기업 자료'}{asOf ? ` · ${asOf}` : ''}</p>
);

/** 대표 카드 한 장만 기울인다 */
export const TiltCard: React.FC<{
  className?: string;
  style?: CSSProperties;
  label: string;
  children: React.ReactNode;
}> = ({ className = '', style, label, children }) => {
  const ref = useCardTilt(2.5);
  return (
    <div ref={ref} role="group" aria-label={label} className={`ei-tilt ${className}`.trim()} style={style}>
      {children}
    </div>
  );
};

/* ---------- 1. 매출 · 영업이익 흐름 ---------- */

const TIP_W = 188;

/** 위 칸은 매출, 아래 칸은 영업이익. 눈금을 둘로 나눠 크기가 다른 값을 한 축에 겹치지 않는다 */
const TrendPlot: React.FC<{ points: FinancialPoint[]; label: string }> = ({ points, label }) => {
  const gradId = useId().replace(/:/g, '');
  const host = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 640, h: 300 });
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const el = host.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const sync = () => {
      if (el.clientWidth && el.clientHeight) setSize({ w: el.clientWidth, h: el.clientHeight });
    };
    sync();
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const n = points.length;
  const at = Math.min(active ?? n - 1, n - 1);
  const { w: W, h: H } = size;
  const hasOp = points.some((d) => isNum(d.op_num));
  const L = 34;
  const right = W - 60;
  const top = 30;
  const xLabel = H - 8;
  const revBase = hasOp ? H * 0.6 : H - 30;
  const opTop = revBase + 38;
  const opBottom = H - 32;

  const X = (i: number) => (n === 1 ? (L + right - 22) / 2 : L + (i * (right - 22 - L)) / (n - 1));
  const revMax = Math.max(...points.map((d) => d.revenue_num || 0)) * 1.08;
  const Y = (v: number) => revBase - ((revBase - top) * v) / revMax;
  const ops = points.map((d) => (isNum(d.op_num) ? d.op_num : 0));
  const opHi = Math.max(0, ...ops);
  const opLo = Math.min(0, ...ops);
  const O = (v: number) => opTop + ((opBottom - opTop) * (opHi - v)) / (opHi - opLo || 1);
  const barW = Math.min(30, ((right - L) / n) * 0.32);

  // 기간의 길이가 같은 이웃끼리만 선으로 잇는다
  const runs: number[][] = [];
  points.forEach((d, i) => {
    const run = runs[runs.length - 1];
    if (run && sameSpan(points[run[0]], d)) run.push(i);
    else runs.push([i]);
  });

  const now = points[at];
  const growth = yearGrowth(points, at);
  const tipLeft = Math.max(0, Math.min(W - TIP_W, X(at) + 12 + TIP_W > W ? X(at) - 12 - TIP_W : X(at) + 12));
  const readout = [
    now.period,
    `매출 ${revenueText(now)}`,
    growth === null ? '' : `전년보다 ${Math.abs(growth).toFixed(1)}% ${growth >= 0 ? '증가' : '감소'}`,
    opText(now) && `영업이익 ${opText(now)}`,
    isNum(now.margin_pct) ? `이익률 ${now.margin_pct}%` : '',
  ].filter(Boolean).join(', ');

  const pick = (clientX: number) => {
    const box = host.current?.getBoundingClientRect();
    if (!box) return;
    const step = n > 1 ? X(1) - X(0) : 1;
    setActive(Math.max(0, Math.min(n - 1, Math.round((clientX - box.left - X(0)) / step))));
  };

  return (
    <div
      ref={host}
      className="ei-plot cd-trend"
      role="slider"
      tabIndex={0}
      aria-label={`${label}. 화살표 키로 시점을 옮겨요`}
      aria-valuemin={0}
      aria-valuemax={n - 1}
      aria-valuenow={at}
      aria-valuetext={readout}
      data-on={active !== null ? 'true' : undefined}
      data-op={hasOp || undefined}
      style={{ '--x': `${X(at).toFixed(1)}px`, '--y': `${Y(now.revenue_num || 0).toFixed(1)}px` } as CSSProperties}
      onPointerMove={(e) => pick(e.clientX)}
      onPointerDown={(e) => pick(e.clientX)}
      onPointerLeave={(e) => { if (e.pointerType !== 'touch') setActive(null); }}
      onFocus={() => setActive((v) => v ?? n - 1)}
      onBlur={() => setActive(null)}
      onKeyDown={(e) => {
        const moves: Record<string, number> = {
          ArrowRight: at + 1, ArrowUp: at + 1, ArrowLeft: at - 1, ArrowDown: at - 1, Home: 0, End: n - 1,
        };
        if (e.key in moves) {
          e.preventDefault();
          setActive(Math.max(0, Math.min(n - 1, moves[e.key])));
        } else if (e.key === 'Escape') setActive(null);
      }}
    >
      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0" x2="0" y1={top} y2={revBase} gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="var(--ei-info)" stopOpacity="0.3" />
            <stop offset="100%" stopColor="var(--ei-info)" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {niceTicks(0, revMax).map((t) => (
          <g key={t}>
            <path className="grid" d={`M0,${Y(t).toFixed(1)}H${right}`} />
            <text x={right + 8} y={Y(t) + 4}>{plainNumber(t)}</text>
          </g>
        ))}
        {runs.map((run) => {
          const line = monotonicCurve(run.map((i) => [X(i), Y(points[i].revenue_num || 0)] as const));
          return run.length > 1 ? (
            <g key={run[0]}>
              <path className="cd-trend-area" fill={`url(#${gradId})`} d={`${line}L${X(run[run.length - 1])},${revBase}L${X(run[0])},${revBase}Z`} />
              <path className="cd-trend-line" pathLength={1} d={line} />
            </g>
          ) : (
            <path key={run[0]} className="cd-trend-stem" d={`M${X(run[0])},${revBase}V${Y(points[run[0]].revenue_num || 0)}`} />
          );
        })}
        {points.map((d, i) => {
          const y = Y(d.revenue_num || 0);
          return (
            <g key={i} data-on={active === i || undefined}>
              <circle className="cd-trend-dot" cx={X(i)} cy={y} r={4.5} />
              {(n <= 5 || i === n - 1) && <text className="cd-trend-value" x={X(i)} y={y - 12} textAnchor="middle">{revenueText(d)}</text>}
            </g>
          );
        })}
        {hasOp && (
          <>
            <text className="cd-trend-name" x={0} y={opTop - 12}>영업이익</text>
            <path className="base" d={`M0,${O(0).toFixed(1)}H${right}`} />
            {points.map((d, i) =>
              isNum(d.op_num) ? (
                <rect
                  key={i}
                  className="cd-trend-op"
                  data-loss={d.op_num < 0 || undefined}
                  data-dim={(active !== null && active !== i) || undefined}
                  x={X(i) - barW / 2}
                  y={Math.min(O(0), O(d.op_num))}
                  width={barW}
                  height={Math.max(1.5, Math.abs(O(d.op_num) - O(0)))}
                  rx={3}
                />
              ) : null,
            )}
          </>
        )}
        {points.map((d, i) => (
          <text key={i} x={X(i)} y={xLabel} textAnchor="middle">{d.period}</text>
        ))}
      </svg>
      <i className="ei-cross" aria-hidden="true" />
      <i className="ei-dot" aria-hidden="true" />
      <div className="ei-tip ei-glass" aria-hidden="true" style={{ inlineSize: TIP_W, translate: `${tipLeft.toFixed(1)}px 6px` }}>
        <b className="ei-tip-head">{now.period}</b>
        <dl>
          <div><dt>매출</dt><dd>{revenueText(now)}</dd></div>
          {growth !== null && <div><dt>전년보다</dt><dd>{growthText(growth)}</dd></div>}
          {opText(now) && <div><dt>영업이익</dt><dd>{opText(now)}</dd></div>}
          {isNum(now.margin_pct) && <div><dt>이익률</dt><dd>{now.margin_pct}%</dd></div>}
        </dl>
      </div>
    </div>
  );
};

export const FinancialTrendChart: React.FC<{
  data: FinancialPoint[];
  dartTable?: DartTableData;
  style?: CSSProperties;
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ data, dartTable, style, sourceNote, asOfLabel }) => {
  const [showTable, setShowTable] = useState(false);
  const { points, skipped } = chartPoints(data);
  if (!points.length) return null;
  const unit = points[points.length - 1].unit;
  const mixed = points.some((p) => !sameSpan(p, points[0]));
  const title = points.length === 1 ? '최근 매출 · 영업이익' : '매출 · 영업이익 흐름';
  const hasTable = Boolean(dartTable?.years?.length);
  return (
    <section className="ei-card" style={style} aria-label={title}>
      <div className="ei-head">
        <h3>{title}</h3>
        <div className="cd-legend">
          <span data-series="revenue">매출</span>
          {points.some((d) => isNum(d.op_num)) && <span data-series="op">영업이익</span>}
          {unit && <small>단위 {unit}</small>}
          {hasTable && (
            <button type="button" className="cd-chip" aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
              DART 3개년 표
            </button>
          )}
        </div>
      </div>
      {showTable && hasTable ? <DartTable data={dartTable} /> : <TrendPlot points={points} label={title} />}
      {(mixed || skipped > 0) && (
        <p className="cd-source">
          {mixed && '기간의 길이가 다른 값은 선으로 잇거나 증감을 견주지 않았어요. '}
          {skipped > 0 && `단위가 다른 ${skipped}개 시점은 뺐어요.`}
        </p>
      )}
      <SourceLine source={sourceNote} asOf={asOfLabel} />
    </section>
  );
};

/* ---------- 2. 사업부별 매출 비중 ---------- */

// 색각 이상에서도 이웃한 조각이 갈리는지 계산으로 확인한 차례. 여섯째부터는 무채색으로 둔다
const SEG_LIGHT = ['#4f46e5', '#0d9488', '#c026d3', '#15803d', '#0284c7'];
const SEG_DARK = ['#6d74f2', '#1fa58f', '#d355e0', '#2f9e55', '#2d9fd9'];

export function mixShares(segments: RevenueSegment[]) {
  const rows = segments
    .filter((s) => s?.segment)
    .map((s) => ({ ...s, share: isNum(Number(s.share_pct)) ? Math.max(0, Number(s.share_pct)) : 0 }));
  const sum = rows.reduce((a, s) => a + s.share, 0);
  // 합이 100에 못 미치면 남는 몫을 다른 사업부에 나눠 주지 않고 빈자리로 보인다
  return { rows, scale: sum > 100 ? 100 / sum : 1, rest: sum > 0 && sum < 99 ? Math.round((100 - sum) * 10) / 10 : 0, sum };
}

export const RevenueMixChart: React.FC<{
  segments: RevenueSegment[];
  isDark: boolean;
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ segments, isDark, sourceNote, asOfLabel }) => {
  const [active, setActive] = useState<number | null>(null);
  const { rows, scale, rest, sum } = mixShares(segments || []);
  if (!rows.length) return null;
  const palette = isDark ? SEG_DARK : SEG_LIGHT;
  const color = (i: number) => palette[i] || 'var(--ei-idle)';
  return (
    <div className="cd-mix" onPointerLeave={() => setActive(null)}>
      <h4>사업부별 매출 비중</h4>
      {sum > 0 && (
        <div className="cd-mix-bar" aria-hidden="true">
          {rows.map((s, i) =>
            s.share > 0 ? (
              <i
                key={i}
                data-dim={(active !== null && active !== i) || undefined}
                style={{ inlineSize: `${s.share * scale}%`, background: color(i) }}
                onPointerEnter={() => setActive(i)}
              />
            ) : null,
          )}
          {rest > 0 && <i className="cd-mix-rest" data-dim={active !== null || undefined} style={{ flex: 1 }} />}
        </div>
      )}
      <ul className="cd-mix-list">
        {rows.map((s, i) => (
          <li
            key={i}
            data-on={active === i || undefined}
            data-dim={(active !== null && active !== i) || undefined}
            onPointerEnter={() => setActive(i)}
          >
            <i style={{ background: color(i) }} aria-hidden="true" />
            <strong>{s.segment}</strong>
            <b className="ei-num">{s.share > 0 ? `${s.share_pct}%` : '비중 미확인'}</b>
            {(s.scale_label || s.trend) && <small>{[s.scale_label, s.trend].filter(Boolean).join(' · ')}</small>}
          </li>
        ))}
        {rest > 0 && (
          <li data-dim={active !== null || undefined}>
            <i className="cd-mix-rest" aria-hidden="true" />
            <strong>자료에서 확인하지 못한 몫</strong>
            <b className="ei-num">{rest}%</b>
          </li>
        )}
      </ul>
      <SourceLine source={sourceNote} asOf={asOfLabel} />
    </div>
  );
};

/* ---------- 3. 현금흐름 ---------- */

export interface Cashflow { operating?: string; investing?: string; financing?: string; verdict?: string; explain?: string }

const FLOWS = [['operating', '영업'], ['investing', '투자'], ['financing', '재무']] as const;

/** '+', '+512억원', '유입' / '-', '-280억원', '유출'처럼 부호나 방향이 뚜렷한 값만 유입·유출로 읽는다 */
export function cashflowSign(raw?: string): '+' | '-' | '' {
  const s = String(raw || '').normalize('NFC').trim();
  if (!s) return '';
  if (s === '+' || s.startsWith('+') || /유입|플러스|양\s*\(\+\)|흑자/.test(s)) return '+';
  if (s === '-' || s.startsWith('-') || s.startsWith('−') || /유출|마이너스|음\s*\(-\)|적자/.test(s)) return '-';
  return '';
}

/** 부호는 돈이 들어왔는지 나갔는지일 뿐이다. 투자 유출을 나쁨으로 칠하지 않고, 영업활동만 좋고 나쁨을 가린다 */
export const CashflowTrio: React.FC<{
  cashflow?: Cashflow;
  compact?: boolean;
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ cashflow, compact, sourceNote, asOfLabel }) => {
  if (!cashflow) return null;
  const known = FLOWS.some(([key]) => Boolean(cashflowSign(cashflow[key])));
  if (!known && !cashflow.verdict && !cashflow.explain) return null;
  const flow = (key: (typeof FLOWS)[number][0]): { tone: EiTone; text: string } => {
    const sign = cashflowSign(cashflow[key]);
    if (!sign) return { tone: 'idle', text: '미확인' };
    const text = sign === '+' ? '유입' : '유출';
    return { tone: key === 'operating' ? (sign === '+' ? 'ok' : 'watch') : 'info', text };
  };
  return (
    <div className="cd-flow" data-compact={compact || undefined}>
      <dl>
        {FLOWS.map(([key, name]) => (
          <div key={key}>
            <dt>{name}</dt>
            <dd><EiBadge tone={flow(key).tone}>{flow(key).text}</EiBadge></dd>
          </div>
        ))}
      </dl>
      {!compact && cashflow.verdict && <p><b>{cashflow.verdict}</b></p>}
      {!compact && cashflow.explain && <p>{cashflow.explain}</p>}
      {!compact && <SourceLine source={sourceNote} asOf={asOfLabel} />}
    </div>
  );
};

/* ---------- 4. 공고 요건과 내 경험 ---------- */

export type ReqStatus = '충족' | '보강 필요' | '빈칸';
export interface ReqRow { tier: '필수' | '우대'; text: string; status: ReqStatus; evidence: string }

const REQ_TONE: Record<ReqStatus, EiTone> = { 충족: 'ok', '보강 필요': 'watch', 빈칸: 'idle' };
const REQ_FILTERS = ['전체', '충족', '보강 필요', '빈칸'] as const;

export const RequirementBoard: React.FC<{
  rows: ReqRow[];
  style?: CSSProperties;
  limit?: number;
  onGoMatch?: () => void;
}> = ({ rows, style, limit = 6, onGoMatch }) => {
  const [filter, setFilter] = useState<(typeof REQ_FILTERS)[number]>('전체');
  const [all, setAll] = useState(false);
  const found = filter === '전체' ? rows : rows.filter((r) => r.status === filter);
  const shown = all ? found : found.slice(0, limit);
  const open = rows.filter((r) => r.status !== '충족').length;
  return (
    <section className="ei-card" style={style} aria-label="공고 요건과 내 경험">
      <div className="ei-head">
        <h3>공고 핵심 요건 × 내 경험</h3>
        {rows.length > 0 && (
          <div className="cd-chips" role="group" aria-label="요건 거르기">
            {REQ_FILTERS.map((name) => (
              <button key={name} type="button" className="cd-chip" aria-pressed={filter === name} onClick={() => setFilter(name)}>
                {name} <b className="ei-num">{name === '전체' ? rows.length : rows.filter((r) => r.status === name).length}</b>
              </button>
            ))}
          </div>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="cd-empty">정리된 공고 요건이 아직 없어요. 공고 원문을 넣고 다시 조사하면 요건마다 내 경험을 견줘 드려요.</p>
      ) : shown.length === 0 ? (
        <p className="cd-empty">이 상태인 요건은 없어요.</p>
      ) : (
        <ul className="cd-reqs">
          {shown.map((row, i) => (
            <li key={`${row.tier}-${row.text}-${i}`}>
              <span data-must={row.tier === '필수' || undefined}>{row.tier}</span>
              <div><strong>{row.text}</strong>{row.evidence && <small>{row.evidence}</small>}</div>
              <EiBadge tone={REQ_TONE[row.status]}>{row.status}</EiBadge>
            </li>
          ))}
        </ul>
      )}
      <div className="cd-actions cd-card-foot">
        {found.length > limit && (
          <button type="button" className="cd-button cd-quiet" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? '접기' : `나머지 ${found.length - limit}개 보기`}
          </button>
        )}
        {onGoMatch && open > 0 && (
          <button type="button" className="cd-button cd-quiet" onClick={onGoMatch}>
            비거나 약한 요건 {open}개, 2단계에서 채우기 <ArrowRight size={15} aria-hidden="true" />
          </button>
        )}
      </div>
    </section>
  );
};

/* ---------- 5. 바로 꺼내 쓰는 말과 질문 ---------- */

export const TermChips: React.FC<{ terms: string[] }> = ({ terms }) => {
  const [copied, setCopied] = useState<{ at: number; ok: boolean } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(timer.current), []);
  if (!terms.length) return null;
  const copy = async (at: number) => {
    const ok = await copyToClipboard(terms[at]);
    clearTimeout(timer.current);
    setCopied({ at, ok });
    timer.current = setTimeout(() => setCopied(null), 1600);
  };
  return (
    <div className="cd-block">
      <h4>회사가 쓰는 공식 용어 <small>누르면 복사돼요</small></h4>
      <ul className="cd-chips">
        {terms.map((term, i) => {
          const done = copied?.at === i && copied.ok;
          return (
            <li key={i}>
              <button type="button" className="cd-chip cd-term" data-done={done || undefined} aria-label={`${term} 복사`} onClick={() => void copy(i)}>
                {term} {done ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
              </button>
            </li>
          );
        })}
      </ul>
      <p className="cd-copied" role="status">
        {copied ? (copied.ok ? `‘${terms[copied.at]}’ 복사했어요` : '복사하지 못했어요. 직접 골라 복사해 주세요.') : ''}
      </p>
    </div>
  );
};

export const WatchOuts: React.FC<{ items: string[] }> = ({ items }) =>
  items.length ? (
    <div className="cd-block">
      <h4>피해야 할 뻔한 지원동기</h4>
      <ul className="cd-watch">
        {items.map((w, i) => <li key={i}><TriangleAlert size={15} aria-hidden="true" /><span>{w}</span></li>)}
      </ul>
    </div>
  ) : null;

export interface DeckItem { title: string; lead?: string; tag?: string; more?: string; moreLabel?: string }

/** 누르면 펼쳐지는 카드. 펼칠 것이 없으면 누르는 자리를 만들지 않는다 */
export const CardDeck: React.FC<{ title: string; items: DeckItem[]; style?: CSSProperties }> = ({ title, items, style }) =>
  items.length ? (
    <section className="ei-card" style={style} aria-label={title}>
      <div className="ei-head"><h3>{title}</h3><small className="ei-num">{items.length}개</small></div>
      <ul className="cd-deck">
        {items.map((it, i) => {
          const face = (
            <>
              <b className="cd-deck-no ei-num" aria-hidden="true">{i + 1}</b>
              <span className="cd-deck-face">
                <strong>{it.title}</strong>
                {it.lead && <span>{it.lead}</span>}
                {it.tag && <small>{it.tag}</small>}
              </span>
            </>
          );
          return (
            <li key={i}>
              {it.more ? (
                <details>
                  <summary>{face}<ChevronDown size={16} aria-hidden="true" /></summary>
                  <p>{it.moreLabel && <b>{it.moreLabel}</b>}{it.more}</p>
                </details>
              ) : <div className="cd-deck-flat">{face}</div>}
            </li>
          );
        })}
      </ul>
    </section>
  ) : null;
