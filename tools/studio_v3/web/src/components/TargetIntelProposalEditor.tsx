import React, { useEffect, useMemo, useRef } from 'react';
import { AlertTriangle, Trash2 } from 'lucide-react';
import type { IntelCheckReport, IntelEditSection } from '../api_intel_check';
import type { SourceItem } from '../types';
import './NumberCheckExtra.css';

interface Props {
  idPrefix: string;
  draft: Record<string, any>;
  onChange: (next: Record<string, any>) => void;
  sources?: SourceItem[];
  report?: IntelCheckReport | null;
  focusSection?: IntelEditSection | null;
  focusIndex?: number | null;
  mode?: 'proposal' | 'dashboard';
}

// 숫자로 읽을 수 있으면 숫자로, 비었거나 부호만 남았으면 없는 것으로, 나머지('약 8')는 적은 그대로
function toNumber(raw: string): number | string | undefined {
  const text = raw.trim().replace(/\s*%$/, '');
  if (/^[-+.]*$/.test(text)) return undefined;
  return /^[-+]?(\d+\.?\d*|\.\d+)$/.test(text) ? Number(text) : text;
}

/**
 * 치는 동안에는 친 그대로 두고, 저장하거나 받거나 맞춰 볼 때 이것으로 다듬는다.
 * 칠 때마다 다듬으면 '21.' 의 점과 낱말 끝의 빈칸, 새 줄이 바로 사라져 다음 글자가 엉뚱한 데 붙는다.
 */
export function tidyIntel(draft: Record<string, any>): Record<string, any> {
  const cs = draft?.company_summary;
  if (!cs || typeof cs !== 'object') return draft;
  const next = { ...cs };
  for (const [list, key] of [['financial_series', 'margin_pct'], ['revenue_mix', 'share_pct']]) {
    if (!Array.isArray(cs[list])) continue;
    next[list] = cs[list].map((row: any) => {
      if (typeof row?.[key] !== 'string') return row;
      const tidied = { ...row, [key]: toNumber(row[key]) };
      if (tidied[key] === undefined) delete tidied[key];
      return tidied;
    });
  }
  if (Array.isArray(cs.strategic_focus)) {
    next.strategic_focus = cs.strategic_focus.map((x: any) => String(x ?? '').trim()).filter(Boolean);
  }
  return { ...draft, company_summary: next };
}

export const TargetIntelProposalEditor: React.FC<Props> = ({
  idPrefix,
  draft,
  onChange,
  sources = [],
  report,
  focusSection = null,
  focusIndex = null,
  mode = 'proposal',
}) => {
  const secRefs = useRef<Record<string, HTMLElement | null>>({});

  const cs = draft?.company_summary && typeof draft.company_summary === 'object' ? draft.company_summary : {};
  const pb = draft?.posting_breakdown && typeof draft.posting_breakdown === 'object' ? draft.posting_breakdown : {};
  const st = draft?.strategy && typeof draft.strategy === 'object' ? draft.strategy : {};
  const cf = cs.cashflow_health && typeof cs.cashflow_health === 'object' ? cs.cashflow_health : {};
  const cm =
    cs.competitor_and_market && typeof cs.competitor_and_market === 'object' ? cs.competitor_and_market : {};
  const strategicFocus: string[] = Array.isArray(cs.strategic_focus) ? cs.strategic_focus : [];
  const finRows: any[] = Array.isArray(cs.financial_series) ? cs.financial_series : [];
  const mixRows: any[] = Array.isArray(cs.revenue_mix) ? cs.revenue_mix : [];
  const discRows: any[] = Array.isArray(cs.recent_disclosures) ? cs.recent_disclosures : [];
  const mustKnows: any[] = Array.isArray(draft?.role_must_knows) ? draft.role_must_knows : [];
  const recIds: string[] = Array.isArray(st.recommended_source_ids) ? st.recommended_source_ids : [];
  const expSources = useMemo(
    () => sources.filter((s) => s.kind === 'experience' || s.kind === 'perspective'),
    [sources]
  );

  // 각 구역에 못 찾은 숫자·공시가 있는지 표시(색만으로 알리지 않고 아이콘과 글로 함께 표시)
  const flaggedSections = useMemo(() => {
    const map: Record<IntelEditSection, number> = {
      company_summary: 0,
      financial: 0,
      revenue_mix: 0,
      disclosures: 0,
      role_must_knows: 0,
    };
    const details = Array.isArray(report?.unrecorded_details) ? report!.unrecorded_details! : [];
    for (const d of details) {
      if (d.edit_section && d.edit_section in map) {
        map[d.edit_section] += 1;
      }
    }
    const discIssues = (report?.disclosures_unfound?.length || 0) + (report?.disclosures_mismatch?.length || 0);
    map.disclosures += discIssues;
    return map;
  }, [report]);

  useEffect(() => {
    if (!focusSection) return;
    const key = focusIndex !== null && focusIndex !== undefined ? `${focusSection}:${focusIndex}` : focusSection;
    const el = secRefs.current[key] || secRefs.current[focusSection];
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    window.setTimeout(() => {
      const inp = el.querySelector<HTMLElement>('input, textarea');
      inp?.focus();
    }, 60);
  }, [focusSection, focusIndex]);

  const setCs = (patch: Record<string, any>) => {
    onChange({ ...draft, company_summary: { ...cs, ...patch } });
  };

  const updateFinRow = (idx: number, patch: Record<string, any>) => {
    const next = finRows.map((row, i) => {
      if (i !== idx) return row;
      const merged: Record<string, any> = { ...row, ...patch };
      if ('revenue_label' in patch && !String(patch.revenue_label || '').trim()) delete merged.revenue_num;
      if ('op_label' in patch && !String(patch.op_label || '').trim()) delete merged.op_num;
      return merged;
    });
    setCs({ financial_series: next });
  };

  const removeFinRow = (idx: number) => {
    const label = finRows[idx]?.period || `${idx + 1}번째 재무 줄`;
    if (!window.confirm(`'${label}' 재무 줄을 지울까요?`)) return;
    setCs({ financial_series: finRows.filter((_, i) => i !== idx) });
  };

  const updateMixRow = (idx: number, patch: Record<string, any>) => {
    const next = mixRows.map((row, i) => (i === idx ? { ...row, ...patch } : row));
    setCs({ revenue_mix: next });
  };

  const removeMixRow = (idx: number) => {
    const label = mixRows[idx]?.segment || `${idx + 1}번째 사업부 줄`;
    if (!window.confirm(`'${label}' 매출 비중 줄을 지울까요?`)) return;
    setCs({ revenue_mix: mixRows.filter((_, i) => i !== idx) });
  };

  const updateDiscRow = (idx: number, patch: Record<string, any>) => {
    const next = discRows.map((row, i) => (i === idx ? { ...row, ...patch } : row));
    setCs({ recent_disclosures: next });
  };

  const removeDiscRow = (idx: number) => {
    const label = discRows[idx]?.title || `${idx + 1}번째 공시 줄`;
    if (!window.confirm(`'${label}' 공시 줄을 지울까요?`)) return;
    setCs({ recent_disclosures: discRows.filter((_, i) => i !== idx) });
  };

  const updateMustKnow = (idx: number, patch: Record<string, any>) => {
    const next = mustKnows.map((item, i) => (i === idx ? { ...item, ...patch } : item));
    onChange({ ...draft, role_must_knows: next });
  };

  const removeMustKnow = (idx: number) => {
    const label = mustKnows[idx]?.title || `${idx + 1}번째 직무 핵심`;
    if (!window.confirm(`'${label}' 직무 핵심 항목을 지울까요?`)) return;
    onChange({ ...draft, role_must_knows: mustKnows.filter((_, i) => i !== idx) });
  };

  const renderFlagPill = (count: number) =>
    count > 0 ? (
      <span className="num-check-chip" aria-label={`확인할 항목 ${count}개`}>
        <AlertTriangle size={12} aria-hidden="true" style={{ marginRight: 4 }} />
        확인할 항목 {count}개
      </span>
    ) : null;

  return (
    <div className="prop-edit-stack">
      {/* 1. 회사 개요 */}
      <section
        className={`intel-editor-sec${flaggedSections.company_summary > 0 ? ' has-flag' : ''}`}
        ref={(el) => {
          secRefs.current.company_summary = el;
        }}
      >
        <div className="intel-editor-sec-head">
          <span className="intel-editor-sec-title">회사 개요</span>
          {renderFlagPill(flaggedSections.company_summary)}
        </div>
        <div className="intel-editor-grid">
          <div className="prop-edit-field">
            <label htmlFor={`${idPrefix}-co-name`}>회사 이름</label>
            <input
              id={`${idPrefix}-co-name`}
              className="input"
              value={cs.name || ''}
              onChange={(e) => setCs({ name: e.target.value })}
            />
          </div>
          <div className="prop-edit-field">
            <label htmlFor={`${idPrefix}-co-ind`}>업종</label>
            <input
              id={`${idPrefix}-co-ind`}
              className="input"
              value={cs.industry || ''}
              onChange={(e) => setCs({ industry: e.target.value })}
            />
          </div>
          {mode === 'proposal' && (
            <div className="prop-edit-field">
              <label htmlFor={`${idPrefix}-dl`}>마감일</label>
              <input
                id={`${idPrefix}-dl`}
                className="input"
                value={pb.deadline || ''}
                onChange={(e) => onChange({ ...draft, posting_breakdown: { ...pb, deadline: e.target.value } })}
              />
            </div>
          )}
        </div>
        <div className="prop-edit-field">
          <label htmlFor={`${idPrefix}-ol`}>기업 한 줄 요약</label>
          <textarea
            id={`${idPrefix}-ol`}
            className="textarea"
            rows={2}
            value={cs.one_liner || ''}
            onChange={(e) => setCs({ one_liner: e.target.value })}
          />
        </div>
        <div className="prop-edit-field">
          <label htmlFor={`${idPrefix}-vs`}>경쟁사 대비 강점</label>
          <textarea
            id={`${idPrefix}-vs`}
            className="textarea"
            rows={2}
            value={cm.edge ?? cs.vs_competitors ?? ''}
            onChange={(e) =>
              setCs({
                competitor_and_market: { ...cm, edge: e.target.value },
                ...(cs.vs_competitors !== undefined ? { vs_competitors: e.target.value } : {}),
              })
            }
          />
        </div>
        <div className="prop-edit-field">
          <label htmlFor={`${idPrefix}-hw`}>업황과 과제</label>
          <textarea
            id={`${idPrefix}-hw`}
            className="textarea"
            rows={2}
            value={cm.risk ?? cs.headwinds ?? ''}
            onChange={(e) =>
              setCs({
                competitor_and_market: { ...cm, risk: e.target.value },
                ...(cs.headwinds !== undefined ? { headwinds: e.target.value } : {}),
              })
            }
          />
        </div>
        {strategicFocus.length > 0 && (
          <div className="prop-edit-field">
            <label htmlFor={`${idPrefix}-sf`}>전략 집중 분야 (한 줄에 하나씩)</label>
            <textarea
              id={`${idPrefix}-sf`}
              className="textarea"
              rows={2}
              value={strategicFocus.join('\n')}
              onChange={(e) => setCs({ strategic_focus: e.target.value.split('\n') })}
            />
          </div>
        )}
        {(cf.verdict !== undefined || cf.explain !== undefined || cf.note !== undefined) && (
          <div className="intel-editor-grid">
            <div className="prop-edit-field">
              <label htmlFor={`${idPrefix}-cf-verdict`}>현금흐름 진단 요약</label>
              <input
                id={`${idPrefix}-cf-verdict`}
                className="input"
                value={cf.verdict || ''}
                onChange={(e) => setCs({ cashflow_health: { ...cf, verdict: e.target.value } })}
              />
            </div>
            <div className="prop-edit-field">
              <label htmlFor={`${idPrefix}-cf-note`}>현금흐름 진단 설명</label>
              <input
                id={`${idPrefix}-cf-note`}
                className="input"
                value={cf.explain ?? cf.note ?? ''}
                onChange={(e) =>
                  setCs({
                    cashflow_health: {
                      ...cf,
                      explain: e.target.value,
                      ...(cf.note !== undefined ? { note: e.target.value } : {}),
                    },
                  })
                }
              />
            </div>
          </div>
        )}
        {mode === 'proposal' && (
          <>
            <div className="prop-edit-field">
              <label htmlFor={`${idPrefix}-st`}>핵심 지원 방향</label>
              <textarea
                id={`${idPrefix}-st`}
                className="textarea"
                rows={2}
                value={st.one_sentence || ''}
                onChange={(e) => onChange({ ...draft, strategy: { ...st, one_sentence: e.target.value } })}
              />
            </div>
            {expSources.length > 0 && (
              <div className="prop-edit-field">
                <label>함께 연결할 추천 경험 (최대 4개)</label>
                <div className="prop-src-checks">
                  {expSources.map((s) => {
                    const on = recIds.includes(s.id);
                    return (
                      <button
                        key={s.id}
                        type="button"
                        className={`prop-src-chip ${on ? 'selected' : ''}`}
                        onClick={() => {
                          const next = on ? recIds.filter((x) => x !== s.id) : [...recIds, s.id].slice(0, 4);
                          onChange({ ...draft, strategy: { ...st, recommended_source_ids: next } });
                        }}
                      >
                        {on ? '✓ ' : '+ '}
                        {s.title}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )}
      </section>

      {/* 2. 재무 실적 */}
      {finRows.length > 0 && (
        <section
          className={`intel-editor-sec${flaggedSections.financial > 0 ? ' has-flag' : ''}`}
          ref={(el) => {
            secRefs.current.financial = el;
          }}
        >
          <div className="intel-editor-sec-head">
            <span className="intel-editor-sec-title">재무 실적 ({finRows.length}줄)</span>
            {renderFlagPill(flaggedSections.financial)}
          </div>
          {finRows.map((row, idx) => (
            <div
              className="intel-editor-row"
              key={`fin-${idx}`}
              ref={(el) => {
                secRefs.current[`financial:${idx}`] = el;
              }}
            >
              <div className="intel-editor-sec-head">
                <strong style={{ fontSize: 12.5 }}>{row.period || `${idx + 1}번째 줄`}</strong>
                <button
                  type="button"
                  className="intel-action-btn"
                  onClick={() => removeFinRow(idx)}
                  aria-label={`${row.period || `${idx + 1}번째`} 재무 줄 삭제`}
                >
                  <Trash2 size={12} aria-hidden="true" /> 줄 지우기
                </button>
              </div>
              <div className="intel-editor-grid">
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-fin-p-${idx}`}>기간</label>
                  <input
                    id={`${idPrefix}-fin-p-${idx}`}
                    className="input"
                    value={row.period || ''}
                    onChange={(e) => updateFinRow(idx, { period: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-fin-r-${idx}`}>매출</label>
                  <input
                    id={`${idPrefix}-fin-r-${idx}`}
                    className="input"
                    value={row.revenue_label || ''}
                    onChange={(e) => updateFinRow(idx, { revenue_label: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-fin-o-${idx}`}>영업이익</label>
                  <input
                    id={`${idPrefix}-fin-o-${idx}`}
                    className="input"
                    value={row.op_label || ''}
                    onChange={(e) => updateFinRow(idx, { op_label: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-fin-m-${idx}`}>영업이익률 (%)</label>
                  <input
                    id={`${idPrefix}-fin-m-${idx}`}
                    className="input"
                    value={row.margin_pct ?? ''}
                    onChange={(e) => updateFinRow(idx, { margin_pct: e.target.value })}
                    placeholder="비워 두면 표시하지 않아요"
                  />
                </div>
              </div>
              {row.note !== undefined && (
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-fin-n-${idx}`}>실적 메모</label>
                  <input
                    id={`${idPrefix}-fin-n-${idx}`}
                    className="input"
                    value={row.note || ''}
                    onChange={(e) => updateFinRow(idx, { note: e.target.value })}
                  />
                </div>
              )}
            </div>
          ))}
        </section>
      )}

      {/* 3. 사업부별 매출 비중 */}
      {mixRows.length > 0 && (
        <section
          className={`intel-editor-sec${flaggedSections.revenue_mix > 0 ? ' has-flag' : ''}`}
          ref={(el) => {
            secRefs.current.revenue_mix = el;
          }}
        >
          <div className="intel-editor-sec-head">
            <span className="intel-editor-sec-title">사업부별 매출 비중 ({mixRows.length}줄)</span>
            {renderFlagPill(flaggedSections.revenue_mix)}
          </div>
          {mixRows.map((row, idx) => (
            <div
              className="intel-editor-row"
              key={`mix-${idx}`}
              ref={(el) => {
                secRefs.current[`revenue_mix:${idx}`] = el;
              }}
            >
              <div className="intel-editor-sec-head">
                <strong style={{ fontSize: 12.5 }}>{row.segment || `${idx + 1}번째 사업부`}</strong>
                <button
                  type="button"
                  className="intel-action-btn"
                  onClick={() => removeMixRow(idx)}
                  aria-label={`${row.segment || `${idx + 1}번째`} 사업부 줄 삭제`}
                >
                  <Trash2 size={12} aria-hidden="true" /> 줄 지우기
                </button>
              </div>
              <div className="intel-editor-grid">
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-mix-s-${idx}`}>사업부 이름</label>
                  <input
                    id={`${idPrefix}-mix-s-${idx}`}
                    className="input"
                    value={row.segment || ''}
                    onChange={(e) => updateMixRow(idx, { segment: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-mix-p-${idx}`}>비중 (%)</label>
                  <input
                    id={`${idPrefix}-mix-p-${idx}`}
                    className="input"
                    value={row.share_pct ?? ''}
                    onChange={(e) => updateMixRow(idx, { share_pct: e.target.value })}
                    placeholder="비워 두면 빼요"
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-mix-a-${idx}`}>규모</label>
                  <input
                    id={`${idPrefix}-mix-a-${idx}`}
                    className="input"
                    value={row.scale_label ?? row.amount_label ?? ''}
                    onChange={(e) => updateMixRow(idx, { scale_label: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-mix-t-${idx}`}>흐름</label>
                  <input
                    id={`${idPrefix}-mix-t-${idx}`}
                    className="input"
                    value={row.trend || ''}
                    onChange={(e) => updateMixRow(idx, { trend: e.target.value })}
                  />
                </div>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* 4. 최근 공시 */}
      {discRows.length > 0 && (
        <section
          className={`intel-editor-sec${flaggedSections.disclosures > 0 ? ' has-flag' : ''}`}
          ref={(el) => {
            secRefs.current.disclosures = el;
          }}
        >
          <div className="intel-editor-sec-head">
            <span className="intel-editor-sec-title">최근 공시 ({discRows.length}줄)</span>
            {renderFlagPill(flaggedSections.disclosures)}
          </div>
          {discRows.map((row, idx) => (
            <div
              className="intel-editor-row"
              key={`disc-${idx}`}
              ref={(el) => {
                secRefs.current[`disclosures:${idx}`] = el;
              }}
            >
              <div className="intel-editor-sec-head">
                <strong style={{ fontSize: 12.5 }}>{row.title || `${idx + 1}번째 공시`}</strong>
                <button
                  type="button"
                  className="intel-action-btn"
                  onClick={() => removeDiscRow(idx)}
                  aria-label={`${row.title || `${idx + 1}번째`} 공시 줄 삭제`}
                >
                  <Trash2 size={12} aria-hidden="true" /> 줄 지우기
                </button>
              </div>
              <div className="intel-editor-grid">
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-disc-src-${idx}`}>출처</label>
                  <input
                    id={`${idPrefix}-disc-src-${idx}`}
                    className="input"
                    value={row.source || ''}
                    onChange={(e) => updateDiscRow(idx, { source: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-disc-dt-${idx}`}>날짜</label>
                  <input
                    id={`${idPrefix}-disc-dt-${idx}`}
                    className="input"
                    value={row.date || ''}
                    onChange={(e) => updateDiscRow(idx, { date: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-disc-ti-${idx}`}>공시 제목</label>
                  <input
                    id={`${idPrefix}-disc-ti-${idx}`}
                    className="input"
                    value={row.title || ''}
                    onChange={(e) => updateDiscRow(idx, { title: e.target.value })}
                  />
                </div>
              </div>
              <div className="intel-editor-grid">
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-disc-im-${idx}`}>핵심 영향</label>
                  <input
                    id={`${idPrefix}-disc-im-${idx}`}
                    className="input"
                    value={row.impact || ''}
                    onChange={(e) => updateDiscRow(idx, { impact: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-disc-url-${idx}`}>공시 주소</label>
                  <input
                    id={`${idPrefix}-disc-url-${idx}`}
                    className="input"
                    value={row.url || ''}
                    onChange={(e) => updateDiscRow(idx, { url: e.target.value })}
                  />
                </div>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* 5. 직무 필수 핵심 */}
      {mustKnows.length > 0 && (
        <section
          className={`intel-editor-sec${flaggedSections.role_must_knows > 0 ? ' has-flag' : ''}`}
          ref={(el) => {
            secRefs.current.role_must_knows = el;
          }}
        >
          <div className="intel-editor-sec-head">
            <span className="intel-editor-sec-title">직무 필수 핵심 ({mustKnows.length}건)</span>
            {renderFlagPill(flaggedSections.role_must_knows)}
          </div>
          {mustKnows.map((item, idx) => (
            <div
              className="intel-editor-row"
              key={`rmk-${idx}`}
              ref={(el) => {
                secRefs.current[`role_must_knows:${idx}`] = el;
              }}
            >
              <div className="intel-editor-sec-head">
                <strong style={{ fontSize: 12.5 }}>{item.title || `${idx + 1}번째 핵심`}</strong>
                <button
                  type="button"
                  className="intel-action-btn"
                  onClick={() => removeMustKnow(idx)}
                  aria-label={`${item.title || `${idx + 1}번째`} 직무 핵심 삭제`}
                >
                  <Trash2 size={12} aria-hidden="true" /> 항목 지우기
                </button>
              </div>
              <div className="intel-editor-grid">
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-rmk-cat-${idx}`}>분류</label>
                  <input
                    id={`${idPrefix}-rmk-cat-${idx}`}
                    className="input"
                    value={item.category || ''}
                    onChange={(e) => updateMustKnow(idx, { category: e.target.value })}
                  />
                </div>
                <div className="prop-edit-field">
                  <label htmlFor={`${idPrefix}-rmk-ti-${idx}`}>제목</label>
                  <input
                    id={`${idPrefix}-rmk-ti-${idx}`}
                    className="input"
                    value={item.title || ''}
                    onChange={(e) => updateMustKnow(idx, { title: e.target.value })}
                  />
                </div>
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`${idPrefix}-rmk-fact-${idx}`}>확인된 사실</label>
                <textarea
                  id={`${idPrefix}-rmk-fact-${idx}`}
                  className="textarea"
                  rows={2}
                  value={item.fact || ''}
                  onChange={(e) => updateMustKnow(idx, { fact: e.target.value })}
                />
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`${idPrefix}-rmk-use-${idx}`}>자소서 활용</label>
                <textarea
                  id={`${idPrefix}-rmk-use-${idx}`}
                  className="textarea"
                  rows={2}
                  value={item.how_to_use || ''}
                  onChange={(e) => updateMustKnow(idx, { how_to_use: e.target.value })}
                />
              </div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
};
