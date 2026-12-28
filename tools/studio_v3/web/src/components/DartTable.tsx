import React from 'react';
import type { DartTableData } from '../types';

/** OpenDART 사업보고서의 3개년 숫자를 그대로 그린다(AI 를 거치지 않는다). */
function amount(raw: string, unit: string): string {
  const n = Number((raw || '').replace(/,/g, ''));
  if (!raw || !Number.isFinite(n)) return '없음';
  if (unit !== 'KRW') return `${n.toLocaleString()} ${unit}`;
  return `${(n / 1e8).toLocaleString(undefined, { maximumFractionDigits: 1 })}억원`;
}

const cell: React.CSSProperties = { padding: '4px 10px', borderBottom: '1px solid var(--rule)', textAlign: 'right' };

export const DartTable: React.FC<{ data?: DartTableData }> = ({ data }) => {
  if (!data?.years?.length) return null;
  return (
    <div style={{ padding: '10px 16px', borderTop: '1px solid var(--rule)', overflowX: 'auto' }}>
      <table style={{ borderCollapse: 'collapse', fontSize: 13, color: 'var(--ink)' }}>
        <caption style={{ textAlign: 'left', paddingBottom: 6, fontWeight: 700 }}>
          {data.company} 3개년 실적 · DART {data.basis} 사업보고서
        </caption>
        <thead>
          <tr>
            <th scope="col" style={{ ...cell, textAlign: 'left' }}>항목</th>
            {data.years.map((y) => <th key={y.year} scope="col" style={cell}>{y.year}년</th>)}
          </tr>
        </thead>
        <tbody>
          {([['매출액', 'revenue'], ['영업이익', 'op'], ['당기순이익', 'net']] as const).map(([label, key]) => (
            <tr key={key}>
              <th scope="row" style={{ ...cell, textAlign: 'left', fontWeight: 500 }}>{label}</th>
              {data.years.map((y) => <td key={y.year} style={cell}>{amount(y[key], data.unit)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {data.rcept_no && (
        <a href={`https://dart.fss.or.kr/dsaf001/main.do?rcpNo=${data.rcept_no}`} target="_blank" rel="noreferrer"
          style={{ display: 'inline-block', fontSize: 13, padding: '6px 0', minHeight: 24 }}>
          원문 보고서 열기 ↗
        </a>
      )}
    </div>
  );
};
