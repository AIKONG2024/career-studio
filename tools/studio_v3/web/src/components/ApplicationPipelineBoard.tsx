import { useState, type CSSProperties, type ReactNode, type Ref } from 'react';
import { ArrowRight } from 'lucide-react';
import type { DecisionStatus, GuidedStep, TargetBrief } from '../types';
import { Activity } from './motion/Activity';
import { EiBadge, EiSegBar, type EiTone } from './intelligence/EiKit';
import {
  activeTargets, daysLeft, decisionLabels, decisionOf, decisionOrder, decisionTones, dueSignal, guidedStepOf, guidedSteps,
  requirementFit, researchReady, segments,
} from './workspace/homeDesk';

export const COMPARE_MAX = 4;
const COMPARE_FIRST = 3;

export const columnNames: Record<GuidedStep, string> = {
  research: '1단계 기업조사', match: '2단계 나 × 회사 매칭', write: '3단계 서류 작성', submit: '4단계 제출 점검',
};

// ───────── 셈 ─────────

/** 단계는 저장된 것에서 정해진다(조사 · 연결한 경험 · 써 둔 문항). 열 안에서는 마감이 가까운 차례다. */
export function pipelineColumns(targets: TargetBrief[]) {
  const due = (t: TargetBrief) => daysLeft(t) ?? Infinity;
  const sorted = activeTargets(targets).sort((a, b) => due(a) === due(b) ? 0 : due(a) - due(b));
  return guidedSteps.map(step => ({ step, items: sorted.filter(t => guidedStepOf(t) === step) }));
}

export function nextHint(target: TargetBrief): string {
  const step = guidedStepOf(target);
  if (step === 'research') return '기업조사를 하면 매칭으로 넘어가요.';
  if (step === 'match') return target.linked_source_ids?.length ? '연결한 경험을 확인해요.' : '보여 줄 경험을 골라요.';
  if (step === 'submit') return '내기 전에 회사 이름과 숫자를 점검해요.';
  const cover = target.cover_summary;
  if (cover?.over) return `글자 수를 넘긴 문항이 ${cover.over}개 있어요.`;
  return cover && cover.total > cover.done ? `자소서 문항이 ${cover.total - cover.done}개 남았어요.` : '서류를 이어서 써요.';
}

export type CompareCell = {
  /** 화면의 값. '차이만 보기'도 이 글로 견준다. */
  text: string;
  note?: string;
  tone?: EiTone;
  bar?: { filled: number; total: number };
  mark?: string;
  blocked?: boolean;
};
export type CompareRow = { key: string; name: string; cells: CompareCell[]; same: boolean };

/** 가장 큰 값이 하나뿐일 때만 그 자리. 견줄 곳이 하나이거나 비기면 -1 */
export function soleTop(values: (number | null)[]): number {
  const known = values.filter((v): v is number => v != null);
  if (known.length < 2) return -1;
  const top = Math.max(...known);
  return known.filter(v => v === top).length === 1 ? values.indexOf(top) : -1;
}

export function compareRows(targets: TargetBrief[]): CompareRow[] {
  const fits = targets.map(requirementFit);
  const linked = targets.map(t => t.linked_source_ids?.length ?? 0);
  const bestFit = soleTop(fits.map(fit => fit && fit.met / fit.total));
  const bestLinked = soleTop(linked);
  const soonest = soleTop(targets.map(t => { const left = daysLeft(t); return left == null ? null : -left; }));
  const row = (key: string, name: string, cell: (t: TargetBrief, index: number) => CompareCell): CompareRow => {
    const cells = targets.map(cell);
    return { key, name, cells, same: cells.length > 1 && new Set(cells.map(c => [c.text, c.note, c.blocked].join('\n'))).size === 1 };
  };
  return [
    row('decision', '내 지원 결정', t => ({ text: decisionLabels[decisionOf(t)] })),
    row('deadline', '마감 일정', (t, i) => {
      const { label, date, tone } = dueSignal(t);
      return { text: label, note: date || undefined, tone, mark: i === soonest ? '가장 임박' : undefined };
    }),
    row('step', '진행 단계', t => ({ text: columnNames[guidedStepOf(t)] })),
    row('fit', '공고 요건 충족', (t, i) => {
      const fit = fits[i];
      if (!fit) return { text: researchReady(t) ? '읽은 요건이 없어요' : '조사 전', tone: 'idle' };
      return {
        text: `${fit.met}/${fit.total}`, bar: fit.bar, tone: fit.met === fit.total ? 'ok' : 'info', mark: i === bestFit ? '최고' : undefined,
        blocked: fit.blocked, note: fit.blocked ? '충족한 요건이 아직 없어요' : undefined,
      };
    }),
    row('revenue', '최근 매출 · 이익률', t => {
      const m = t.intel_metrics;
      const parts = [m?.revenue_label, m?.margin_pct != null && `이익률 ${+m.margin_pct.toFixed(1)}%`].filter(Boolean);
      return parts.length ? { text: parts.join(' · ') } : { text: researchReady(t) ? '미공시' : '조사 전', tone: 'idle' };
    }),
    row('linked', '연결한 내 경험', (_, i) => ({
      text: `${linked[i]}건`, bar: segments(linked[i], Math.max(5, ...linked)), mark: i === bestLinked ? '최고' : undefined,
    })),
    row('cover', '자소서 작성 현황', t => t.cover_summary?.total
      ? { text: `${t.cover_summary.done}/${t.cover_summary.total}문항 완료` } : { text: '문항 없음', tone: 'idle' }),
    row('position', '한 줄 포지셔닝', t => {
      const line = t.intel?.strategy?.one_sentence?.trim();
      return line ? { text: line } : { text: researchReady(t) ? '적어 둔 한 줄이 없어요' : '1단계 기업조사 필요', tone: 'idle' };
    }),
  ];
}

/** 견줄 곳을 하나 켜거나 끈다. 네 곳이 찼으면 더하지 않는다. */
export const togglePick = (picked: string[], id: string) =>
  picked.includes(id) ? picked.filter(one => one !== id) : picked.length < COMPARE_MAX ? [...picked, id] : picked;

// ───────── 화면 ─────────

interface ViewProps {
  targets: TargetBrief[];
  openingId: string | null;
  /** 저장하는 중인 지원서. 그 지원서만 잠그고 다른 지원서는 이어서 고를 수 있다 */
  savingIds: ReadonlySet<string>;
  onOpen: (id: string) => void;
  onDecision: (target: TargetBrief, status: DecisionStatus) => void;
  openButtonRef?: (id: string) => Ref<HTMLButtonElement>;
}

export function DecisionSelect({ target, saving, disabled, onDecision }: {
  target: TargetBrief; saving: boolean; disabled: boolean; onDecision: ViewProps['onDecision'];
}) {
  const now = decisionOf(target);
  return <>
    <select
      className="pipe-decision" data-ei-tone={decisionTones[now]} aria-label={`${target.company || '회사 미정'} 지원 결정`}
      value={now} disabled={disabled} aria-busy={saving}
      onChange={event => {
        const next = decisionOrder.find(key => key === event.target.value);
        if (next !== undefined && next !== now) onDecision(target, next);
      }}
    >
      {decisionOrder.map(key => <option key={key} value={key}>{decisionLabels[key]}</option>)}
    </select>
    {saving && <Activity label="저장 중" />}
  </>;
}

function OpenButton({ target, openingId, savingIds, onOpen, openButtonRef }: Pick<ViewProps, 'openingId' | 'savingIds' | 'onOpen' | 'openButtonRef'> & { target: TargetBrief }) {
  return (
    <button type="button" className="app-button pipe-open" ref={openButtonRef?.(target.id)} disabled={Boolean(openingId) || savingIds.has(target.id)}
      aria-busy={openingId === target.id} onClick={() => onOpen(target.id)}>
      <span className="app-sr-only">{target.company || '회사 미정'} </span>{openingId === target.id ? <Activity variant="button" label="여는 중…" /> : <>열기<ArrowRight size={14} aria-hidden="true" /></>}
    </button>
  );
}

export function PipelineBoard({ targets, openingId, savingIds, onOpen, onDecision, openButtonRef }: ViewProps) {
  return (
    <div className="ei-board" role="group" aria-label="단계별 지원서">
      {pipelineColumns(targets).map(({ step, items }) => (
        <section key={step} className="ei-col" data-step={step} aria-label={`${columnNames[step]} ${items.length}곳`}>
          <h2>{columnNames[step]} <span className="ei-num">{items.length}</span></h2>
          {items.length ? <ul role="list">{items.map(target => {
            const due = dueSignal(target);
            const fit = requirementFit(target);
            return (
              <li key={target.id} className="ei-job">
                <div className="ei-job-head">
                  <strong>{target.company || '회사 미정'}</strong>
                  <EiBadge tone={due.tone}>{due.label}</EiBadge>
                </div>
                <span className="ei-job-role">{target.role || '직무 미정'}</span>
                <p>{nextHint(target)}</p>
                {fit && <span className="ei-job-fit">요건 {fit.met}/{fit.total}<EiSegBar {...fit.bar} tone={fit.met === fit.total ? 'ok' : 'info'} /></span>}
                <div className="ei-job-foot">
                  <DecisionSelect target={target} saving={savingIds.has(target.id)} disabled={savingIds.has(target.id)} onDecision={onDecision} />
                  <OpenButton target={target} openingId={openingId} savingIds={savingIds} onOpen={onOpen} openButtonRef={openButtonRef} />
                </div>
              </li>
            );
          })}</ul> : <p className="ei-col-empty">이 단계의 지원서가 없어요.</p>}
        </section>
      ))}
    </div>
  );
}

function CellBody({ cell }: { cell: CompareCell }): ReactNode {
  return <>
    {cell.bar && <EiSegBar {...cell.bar} tone={cell.tone ?? 'info'} />}
    <span className="ei-cell-text">{cell.text}</span>
    {cell.mark && <em className="ei-best">{cell.mark}</em>}
    {cell.note && <small data-block={cell.blocked}>{cell.note}</small>}
  </>;
}

export function CompareMatrix({ targets, openingId, savingIds, onOpen, onDecision, openButtonRef }: ViewProps) {
  const active = activeTargets(targets);
  // 처음 열 때 고른 것을 들고 있는다. 결정을 바꿔 최근 차례가 달라져도 견주던 곳은 그대로다.
  const [picked, setPicked] = useState(() => active.slice(0, COMPARE_FIRST).map(t => t.id));
  const [order] = useState(() => active.map(t => t.id));
  const [onlyDiff, setOnlyDiff] = useState(false);
  const place = (id: string) => { const at = order.indexOf(id); return at < 0 ? order.length : at; };
  const chips = active.sort((a, b) => place(a.id) - place(b.id));
  const shown = picked.flatMap(id => chips.find(t => t.id === id) ?? []).slice(0, COMPARE_MAX);
  const ids = shown.map(t => t.id);
  const rows = compareRows(shown);
  const visible = onlyDiff ? rows.filter(row => !row.same) : rows;
  const hidden = rows.length - visible.length;
  return (
    <section className="ei-compare" aria-label="지원처 비교">
      <div className="ei-compare-bar">
        <div role="group" aria-label={`견줄 지원처 고르기, 최대 ${COMPARE_MAX}곳`} className="ei-picks">
          {chips.map(target => {
            const on = ids.includes(target.id);
            return (
              <button type="button" key={target.id} aria-pressed={on} disabled={!on && ids.length >= COMPARE_MAX}
                title={target.role || undefined} onClick={() => setPicked(togglePick(ids, target.id))}>
                {target.company || '회사 미정'}{target.role && <small>{target.role}</small>}
              </button>
            );
          })}
        </div>
        <span className="ei-compare-count" role="status">{ids.length}/{COMPARE_MAX}곳 고름</span>
        <label className="ei-diff"><input type="checkbox" checked={onlyDiff} disabled={shown.length < 2} onChange={event => setOnlyDiff(event.target.checked)} />차이만 보기</label>
      </div>
      {shown.length === 0 ? <p className="ei-compare-empty">견줄 지원처를 위에서 골라 주세요.</p> : (
        <div className="ei-scroll" tabIndex={0} role="region" aria-label="지원처 비교표">
          <table className="ei-matrix" style={{ '--cols': shown.length } as CSSProperties}>
            <thead><tr>
              <th scope="col">기준</th>
              {shown.map(target => <th scope="col" key={target.id}><strong>{target.company || '회사 미정'}</strong><small>{target.role || '직무 미정'}</small></th>)}
            </tr></thead>
            <tbody>
              {visible.map(row => (
                <tr key={row.key} data-row={row.key}>
                  <th scope="row">{row.name}</th>
                  {row.cells.map((cell, i) => (
                    <td key={shown[i].id} data-best={cell.mark ? true : undefined} data-idle={cell.tone === 'idle' ? true : undefined}>
                      {row.key === 'decision'
                        ? <DecisionSelect target={shown[i]} saving={savingIds.has(shown[i].id)} disabled={savingIds.has(shown[i].id)} onDecision={onDecision} />
                        : row.key === 'deadline'
                          ? <><EiBadge tone={cell.tone ?? 'idle'}>{cell.text}</EiBadge>{cell.mark && <em className="ei-best">{cell.mark}</em>}{cell.note && <small>{cell.note}</small>}</>
                          : <CellBody cell={cell} />}
                    </td>
                  ))}
                </tr>
              ))}
              {hidden > 0 && <tr className="ei-hidden-note"><th scope="row">숨긴 기준</th><td colSpan={shown.length}>값이 같은 기준 {hidden}개를 숨겼어요.</td></tr>}
            </tbody>
            <tfoot><tr>
              <th scope="row">지원서</th>
              {shown.map(target => <td key={target.id}><OpenButton target={target} openingId={openingId} savingIds={savingIds} onOpen={onOpen} openButtonRef={openButtonRef} /></td>)}
            </tr></tfoot>
          </table>
        </div>
      )}
      {shown.length === 1 && <p className="ei-compare-empty">한 곳을 더 고르면 차이를 견줄 수 있어요.</p>}
    </section>
  );
}

export function ApplicationPipelineBoard({ view, ...props }: ViewProps & { view: 'board' | 'compare' }) {
  return view === 'board' ? <PipelineBoard {...props} /> : <CompareMatrix {...props} />;
}
