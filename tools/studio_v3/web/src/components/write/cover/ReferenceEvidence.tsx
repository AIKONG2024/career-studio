// 고른 합격 글의 문단마다 내 경험으로 채울 근거. 여기서는 고르고 물을 뿐, 보내거나 저장하는 일은 부모가 한다.
import { useEffect, useId, useRef } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import type { SourceItem } from '../../../types';
import './ReferenceEvidence.css';

export interface EvidenceCandidate { source_id: string; reason: string; action: 'add' | 'lead' | 'move' }
export interface EvidenceRow {
  /** 원본 글에서의 문단 차례. 1부터 센다. */
  index: number;
  kind: 'experience' | 'company' | 'future';
  question: string;
  state: 'covered' | 'recommend' | 'ask' | 'skip';
  source_id: string;
  basis: string;
  missing: string[];
  ask: string;
  /** 답을 넣을 경험 카드의 칸. 화면에는 보이지 않고 부모가 쓴다. */
  field?: string;
  candidates: EvidenceCandidate[];
}
export interface ReferenceGuidance { rows: EvidenceRow[] }

const OPEN_LIMIT = 3;
const CANDIDATE_LIMIT = 2;
const KIND_NEED: Record<EvidenceRow['kind'], string> = {
  experience: '경험의 근거가 필요해요', company: '회사에 관한 내용이 필요해요', future: '앞으로의 계획이 필요해요',
};
const ANSWER_LABEL: Record<EvidenceRow['kind'], string> = { experience: '내 경험 적기', company: '회사 내용 적기', future: '계획 적기' };

/** 화면에 있는 카드만 남긴다. 지워진 카드로 채웠다는 문단은 새로 따질 때까지 보이지 않는다. */
function visibleRows(rows: EvidenceRow[], byId: Map<string, SourceItem>) {
  return rows
    .filter(row => row.state !== 'skip' && !(row.state === 'covered' && row.source_id && !byId.has(row.source_id)))
    .map(row => {
      const seen = new Set([row.source_id]);
      const candidates = (row.candidates || []).filter(c => byId.has(c.source_id) && !seen.has(c.source_id) && !!seen.add(c.source_id));
      return { row, candidates, missing: [...new Set((row.missing || []).map(x => x.trim()).filter(Boolean))] };
    })
    .sort((a, b) => a.row.index - b.row.index);
}
type VisibleRow = ReturnType<typeof visibleRows>[number];

export interface ReferenceEvidenceProps {
  guidance: ReferenceGuidance | null | undefined;
  sources: SourceItem[];
  busy: boolean;
  onChoose: (candidate: EvidenceCandidate, row: EvidenceRow) => void;
  onChooseAndWrite?: (candidate: EvidenceCandidate) => void;
  onAnswer: (row: EvidenceRow) => void;
  onInspect: (id: string) => void;
}

export function ReferenceEvidence({ guidance, sources, busy, onChoose, onChooseAndWrite, onAnswer, onInspect }: ReferenceEvidenceProps) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const chosen = useRef(false);

  // 누른 단추가 새 결과와 함께 사라졌을 때만 제목으로 초점을 옮긴다. 화면은 움직이지 않는다.
  useEffect(() => {
    if (!chosen.current) return;
    chosen.current = false;
    const active = document.activeElement;
    if (!active || active === document.body) heading.current?.focus({ preventScroll: true });
  }, [guidance]);

  const byId = new Map(sources.map(source => [source.id, source]));
  const rows = visibleRows(guidance?.rows || [], byId);
  if (!rows.length) return null;

  const covered = rows.filter(x => x.row.state === 'covered');
  const actionable = (x: VisibleRow) => x.candidates.length > 0 || !!x.row.ask.trim();
  const incomplete = rows.filter(x => x.row.state !== 'covered');
  // 지금 할 수 있는 문단을 앞에 두고, 그 안에서는 글의 차례를 지킨다.
  const open = [...incomplete.filter(actionable), ...incomplete.filter(x => !actionable(x))];

  const card = (sourceId: string) => {
    const title = byId.get(sourceId)?.title.trim() || '제목 없는 경험';
    return { title, link: <button type="button" className="re-card" aria-label={`${title} 카드 보기`} onClick={() => onInspect(sourceId)}>{title}</button> };
  };

  const candidate = (item: EvidenceCandidate, row: EvidenceRow) => {
    const { title, link } = card(item.source_id);
    const action = item.action === 'move' ? '맨 앞에 쓰기' : item.action === 'lead' ? '중심 경험으로 쓰기' : '이 경험 더하기';
    const why = `${id}-${row.index}-${item.source_id}`;
    return (
      <li key={item.source_id} className="re-pick">
        <div>
          {link}
          <p id={why}>
            {item.reason}
            {item.action === 'move' && <small>고른 카드는 그대로 두고 대표 경험을 바꿔요.</small>}
            {item.action === 'lead' && <small>글의 중심이 이 경험으로 바뀌어요. 지금 카드는 지워지지 않아요.</small>}
          </p>
        </div>
        <button type="button" className="ci-btn re-add" disabled={busy} aria-label={`${action}: ${title}, ${row.index}번째 문단`} aria-describedby={why}
          onClick={() => { chosen.current = true; onChoose(item, row); }}>{action}</button>
        {onChooseAndWrite && incomplete.length === 1 && item.action === 'add' &&
          <button type="button" className="ci-link re-write" disabled={busy}
            aria-label={`추가하고 새 AI 초안 요청 · ${title}`} aria-describedby={why}
            onClick={() => { chosen.current = true; onChooseAndWrite(item); }}>추가하고 새 AI 초안 요청</button>}
      </li>
    );
  };

  const openRow = ({ row, candidates, missing }: VisibleRow) => {
    const ask = row.ask.trim();
    const explain = ask !== row.question.trim();
    const rest = candidates.slice(CANDIDATE_LIMIT);
    const current = row.source_id && byId.has(row.source_id) ? card(row.source_id).link : null;
    return (
      <li key={`${row.index}-${row.kind}`} className="re-row">
        <b className="re-num"><span className="fix3b-sr-only">문단 </span>{row.index}</b>
        <div className="re-body">
          <p className="re-question">{row.question.trim() || KIND_NEED[row.kind]}</p>
          {current && <p className="re-now">지금 쓰는 경험 {current}{row.basis && <> · {row.basis}</>}</p>}
          {missing.length > 0 && <p className="re-missing"><span>부족한 근거</span> {missing.join(' · ')}</p>}
          {candidates.length > 0 && <ul>{candidates.slice(0, CANDIDATE_LIMIT).map(item => candidate(item, row))}</ul>}
          {rest.length > 0 && (
            <details className="re-more">
              <summary>다른 경험 {rest.length}개<ChevronDown size={14} aria-hidden="true" /></summary>
              <ul>{rest.map(item => candidate(item, row))}</ul>
            </details>
          )}
          {ask && (
            <div className="re-ask">
              {explain && <p className={candidates.length ? 'fix3b-sr-only' : undefined} id={`${id}-${row.index}-ask`}>{ask}</p>}
              <button type="button" className={candidates.length ? 'ci-link' : 'ci-btn'} disabled={busy}
                aria-label={`${ANSWER_LABEL[row.kind]}: ${row.index}번째 문단`} aria-describedby={explain ? `${id}-${row.index}-ask` : undefined}
                onClick={() => onAnswer(row)}>{ANSWER_LABEL[row.kind]}</button>
            </div>
          )}
        </div>
      </li>
    );
  };

  return (
    <section className="re" aria-labelledby={`${id}-title`}>
      <header>
        <h5 id={`${id}-title`} ref={heading} tabIndex={-1}>문단별 근거</h5>
        <p role="status">{open.length
          ? <>{rows.length}문단 중 <strong>{open.length}문단</strong> 보강 필요</>
          : <>{rows.length}문단 모두 준비됐어요</>}</p>
        <ol className="re-strip" aria-hidden="true">
          {rows.map(({ row }) => <li key={`${row.index}-${row.kind}`} data-covered={row.state === 'covered'}>{row.index}</li>)}
        </ol>
      </header>
      {open.length > 0 && <ul className="re-rows">{open.slice(0, OPEN_LIMIT).map(openRow)}</ul>}
      {open.length > OPEN_LIMIT && (
        <details className="re-more re-fold">
          <summary>보강할 문단 {open.length - OPEN_LIMIT}개 더 보기<ChevronDown size={14} aria-hidden="true" /></summary>
          <ul className="re-rows">{open.slice(OPEN_LIMIT).map(openRow)}</ul>
        </details>
      )}
      {covered.length > 0 && (
        <details className="re-more re-fold">
          <summary><Check className="re-ok" size={14} aria-hidden="true" />근거가 있는 문단 {covered.length}개<ChevronDown size={14} aria-hidden="true" /></summary>
          <ul className="re-rows">
            {covered.map(({ row }) => (
              <li key={`${row.index}-${row.kind}`} className="re-row">
                <b className="re-num"><span className="fix3b-sr-only">문단 </span>{row.index}</b>
                <div className="re-body">
                  {row.question && <p>{row.question}</p>}
                  <p className="re-now">{row.source_id && card(row.source_id).link}{row.source_id && row.basis && ' · '}{row.basis}</p>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
