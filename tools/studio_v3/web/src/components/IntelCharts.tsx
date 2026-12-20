import React from 'react';
import type { FinancialPoint, RevenueSegment } from '../types';

const SEG_COLORS = ['#E6AA72', '#6CC792', '#7EA8E6', '#C98AD8', '#E58A7A'];
const SEG_COLORS_LIGHT = ['#5E1F4F', '#1E6B43', '#27599B', '#8A6A1C', '#A61D24'];

/** 1. 재무 실적 SVG 차트 (매출액 막대 + 영업이익 막대 + 영업이익률 라벨) */
export const FinancialTrendChart: React.FC<{
  data: FinancialPoint[];
  isDark: boolean;
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ data, isDark, sourceNote, asOfLabel }) => {
  const valid = data.filter((d) => typeof d.revenue_num === 'number' && (d.revenue_num || 0) > 0);
  if (valid.length === 0) return null;

  const maxRev = Math.max(...valid.map((d) => Math.max(d.revenue_num || 0, Math.abs(d.op_num || 0))), 1);
  const W = 440;
  const H = 192;
  const padL = 16;
  const padR = 16;
  const padT = 28;
  const padB = 38;
  const chartH = H - padT - padB;
  const groupW = (W - padL - padR) / valid.length;
  const barW = Math.min(34, groupW * 0.28);

  const revFill = 'var(--accent)';
  const opFill = 'var(--ok)';
  const opNeg = 'var(--bad)';
  const gridCol = isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.08)';
  const txtCol = 'var(--ink)';
  const muteCol = 'var(--soft)';

  const periods = valid.map((d) => (d.period || '').trim()).filter(Boolean);
  const periodRange =
    periods.length >= 2 ? `${periods[0]} ~ ${periods[periods.length - 1]}` : periods[0] || '';
  const unitHint = valid.find((d) => d.unit)?.unit || '';
  const chartTitle = valid.length === 1 ? '최근 매출 · 영업이익' : '매출 · 영업이익 흐름';

  return (
    <div className="viz-card">
      <div className="viz-head">
        <strong>{chartTitle}</strong>
        <div className="viz-legend">
          <span><i style={{ background: revFill }} />매출액</span>
          <span><i style={{ background: opFill }} />영업이익</span>
        </div>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="viz-svg"
        style={{ maxWidth: 520, maxHeight: 220, width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${chartTitle} 차트`}
      >
        {[0, 0.5, 1].map((t, idx) => {
          const y = padT + chartH * (1 - t);
          return <line key={idx} x1={padL} y1={y} x2={W - padR} y2={y} stroke={gridCol} strokeWidth="1" />;
        })}

        {valid.map((d, i) => {
          const cx = padL + groupW * i + groupW / 2;
          const revH = Math.max(4, ((d.revenue_num || 0) / maxRev) * chartH);
          const opVal = d.op_num ?? 0;
          const opH = Math.max(3, (Math.abs(opVal) / maxRev) * chartH);
          const revX = cx - barW - 3;
          const opX = cx + 3;
          const baseY = padT + chartH;

          return (
            <g key={i}>
              <rect x={revX} y={baseY - revH} width={barW} height={revH} fill={revFill} rx="2" />
              <text x={revX + barW / 2} y={baseY - revH - 6} textAnchor="middle" fill={txtCol} fontSize="12" fontWeight="700">
                {d.revenue_label || `${d.revenue_num}${d.unit || ''}`}
              </text>

              {typeof d.op_num === 'number' && (
                <>
                  <rect x={opX} y={baseY - opH} width={barW} height={opH} fill={opVal < 0 ? opNeg : opFill} rx="2" />
                  <text x={opX + barW / 2} y={baseY - opH - 6} textAnchor="middle" fill={opVal < 0 ? opNeg : opFill} fontSize="12" fontWeight="700">
                    {d.op_label || `${d.op_num}${d.unit || ''}`}
                  </text>
                </>
              )}

              <text x={cx} y={baseY + 17} textAnchor="middle" fill={txtCol} fontSize="12" fontWeight="700">
                {d.period}
              </text>
              {typeof d.margin_pct === 'number' && (
                <text x={cx} y={baseY + 32} textAnchor="middle" fill={muteCol} fontSize="12">
                  이익률 {d.margin_pct}%
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <div className="viz-foot-meta">
        <span>출처: {sourceNote || '모아 둔 기업 자료'}{unitHint ? ` · 단위 ${unitHint}` : ''}</span>
        <span>기준: {periodRange || asOfLabel || '모아 둔 자료 확인 시점'}{periodRange && asOfLabel ? ` (${asOfLabel})` : ''}</span>
      </div>
    </div>
  );
};

/** 2. 사업부별 매출 비중 스택 바 차트 */
export const RevenueMixChart: React.FC<{
  segments: RevenueSegment[];
  isDark: boolean;
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ segments, isDark, sourceNote, asOfLabel }) => {
  if (!segments || segments.length === 0) return null;
  const total = segments.reduce((a, s) => a + Math.max(0, Number(s.share_pct) || 0), 0) || 100;
  const palette = isDark ? SEG_COLORS : SEG_COLORS_LIGHT;

  return (
    <div className="viz-card">
      <div className="viz-head">
        <strong>사업부별 매출 비중 · 수익 구조</strong>
      </div>
      <div className="mix-bar" role="img" aria-label="사업부별 매출 비중">
        {segments.map((s, i) => {
          const pct = Math.max(4, Math.round(((Number(s.share_pct) || 0) / total) * 100));
          return (
            <div
              key={i}
              style={{ width: `${pct}%`, background: palette[i % palette.length] }}
              title={`${s.segment} (${s.share_pct}%)`}
            />
          );
        })}
      </div>
      <div className="mix-list">
        {segments.map((s, i) => (
          <div key={i} className="mix-row">
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
              <span className="mix-dot" style={{ background: palette[i % palette.length] }} />
              <strong style={{ fontSize: 12.5 }}>{s.segment}</strong>
              {s.share_pct > 0 && <span className="pill">{s.share_pct}%</span>}
              {s.scale_label && <span style={{ fontSize: 12, color: 'var(--soft)' }}>{s.scale_label}</span>}
            </div>
            {s.trend && <div style={{ fontSize: 12, color: 'var(--soft)', paddingLeft: 16 }}>{s.trend}</div>}
          </div>
        ))}
      </div>
      <div className="viz-foot-meta">
        <span>출처: {sourceNote || '모아 둔 기업 자료'}</span>
        <span>기준: {asOfLabel || '모아 둔 자료 확인 시점'}</span>
      </div>
    </div>
  );
};

/** 3. 공고 필수 요건 적합도 SVG 도넛 게이지 */
export const MatchDonutGauge: React.FC<{ met: number; partial: number; total: number }> = ({ met, partial, total }) => {
  const safeTotal = Math.max(1, total);
  const pct = total > 0 ? Math.round(((met + partial * 0.5) / safeTotal) * 100) : 0;
  const r = 20;
  const c = 2 * Math.PI * r;
  const dash = (pct / 100) * c;

  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
      <svg width={48} height={48} viewBox="0 0 48 48">
        <circle cx={24} cy={24} r={r} fill="none" stroke="var(--rule)" strokeWidth={4} />
        <circle
          cx={24}
          cy={24}
          r={r}
          fill="none"
          stroke={pct >= 70 ? 'var(--ok)' : 'var(--accent)'}
          strokeWidth={4}
          strokeDasharray={`${dash} ${c}`}
          strokeLinecap="round"
          transform="rotate(-90 24 24)"
          style={{ transition: 'stroke-dasharray 0.45s cubic-bezier(0.22,1,0.36,1)' }}
        />
        <text x={24} y={28} textAnchor="middle" fill="var(--ink)" fontSize="12" fontWeight="800">
          {pct}%
        </text>
      </svg>
      <div style={{ fontSize: 12, lineHeight: 1.4 }}>
        <div style={{ fontWeight: 700 }}>충족 {met} · 보강 {partial}</div>
        <div style={{ color: 'var(--soft)', fontSize: 12 }}>필수 요건 {total}개 기준</div>
      </div>
    </div>
  );
};

/** 4. DART 현금흐름 부호 진단 카드 (영업 / 투자 / 재무) */
export const CashflowTrio: React.FC<{
  cashflow?: { operating?: string; investing?: string; financing?: string; verdict?: string; explain?: string };
  sourceNote?: string;
  asOfLabel?: string;
}> = ({ cashflow, sourceNote, asOfLabel }) => {
  if (!cashflow || (!cashflow.verdict && !cashflow.explain)) return null;
  const signCls = (v?: string) => (v === '+' ? 'ok' : v === '-' ? 'warn' : '');
  return (
    <div className="viz-card">
      <div className="viz-head">
        <strong>현금흐름 체질 진단</strong>
        {cashflow.verdict && <span className="pill pill-accent">{cashflow.verdict}</span>}
      </div>
      <div className="cf-trio">
        <div className={`cf-box ${signCls(cashflow.operating)}`}>
          <span>영업활동</span>
          <strong>{cashflow.operating || '—'}</strong>
        </div>
        <div className={`cf-box ${signCls(cashflow.investing)}`}>
          <span>투자활동</span>
          <strong>{cashflow.investing || '—'}</strong>
        </div>
        <div className={`cf-box ${signCls(cashflow.financing)}`}>
          <span>재무활동</span>
          <strong>{cashflow.financing || '—'}</strong>
        </div>
      </div>
      {cashflow.explain && <div style={{ fontSize: 12.5, color: 'var(--soft)', lineHeight: 1.55 }}>{cashflow.explain}</div>}
      {(sourceNote || asOfLabel) && (
        <div className="viz-foot-meta">
          <span>출처: {sourceNote || '모아 둔 기업 자료'}</span>
          <span>기준: {asOfLabel || '모아 둔 자료 확인 시점'}</span>
        </div>
      )}
    </div>
  );
};
