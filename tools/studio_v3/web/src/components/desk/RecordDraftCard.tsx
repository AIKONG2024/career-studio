import { EvidenceReview } from '../focus/EvidenceReview';
import { MeaningNotes } from '../MeaningNotes';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Pencil, X } from 'lucide-react';
import type { PendingProposalItem, ProposalAction } from '../../types_proposals';
import { registerSaveGuard } from '../../utils/saveGuard';
import { Activity } from '../motion/Activity';
import { NumberCheckBadge } from '../NumberCheckBadge';
import { sanitizeRecordContent, type RecordContent, type EditableEntryField, type RecordKind } from '../records/recordPure';
import { proposalNumberRequest, useProposalNumberCheck } from '../write/state/useNumberCheck';

const labels = { headline: '한 줄 소개', summary: '요약', title: '제목', role: '내 역할', context: '배경',
  decision: '선택과 근거', action: '한 일', result: '결과', tools: '사용 기술' };
const fields = ['title', 'role', 'context', 'decision', 'action', 'result', 'tools'] as const;
type Change = { key: keyof typeof labels; i: number; before: string; after: string; title: string };
function difference(current: RecordContent, next: RecordContent) {
  const changes: Change[] = [];
  for (const key of ['headline', 'summary'] as const) {
    if (next[key] !== current[key]) changes.push({ key, i: -1, before: current[key], after: next[key], title: '' });
  }
  next.entries.forEach((row, i) => {
    const previous = current.entries.find(x => x.source_id === row.source_id);
    for (const key of fields) {
      if (row[key] !== previous?.[key]) changes.push({ key, i, before: previous?.[key] || '', after: row[key], title: row.title });
    }
  });
  return changes;
}

interface Props {
  item: PendingProposalItem;
  kind: RecordKind;
  current: RecordContent;
  busy: boolean;
  decide: (action: ProposalAction, data?: RecordContent) => Promise<void>;
}
export function RecordDraftCard({ item, kind, current, busy, decide }: Props) {
  const [pendingAction, setPendingAction] = useState<ProposalAction>();
  const applying = useRef(false);
  const run = async (action: ProposalAction, data?: RecordContent) => {
    if (applying.current || busy) return;
    applying.current = true;
    setPendingAction(action);
    try { await decide(action, data); }
    finally { applying.current = false; setPendingAction(undefined); }
  };
  const [editing, setEditing] = useState(false);
  const value = useMemo(() => sanitizeRecordContent(item.data), [item.data]);
  const [draft, setDraft] = useState(value);
  const changes = useMemo(() => difference(current, value), [current, value]);
  const changed = editing && JSON.stringify(draft) !== JSON.stringify(value);
  const numberRequest = useMemo(
    () => changed ? proposalNumberRequest(item, { kind, data: draft }) : null,
    [item, kind, draft, changed]
  );
  const editNumbers = useProposalNumberCheck(numberRequest, changed, item.number_check);
  useEffect(() => {
    if (editing) return registerSaveGuard('proposal:' + item.proposal_id, {
      isDirty: () => false, hasProposalEdit: () => true,
    });
  }, [item.proposal_id, editing]);
  const change = (row: Change, text: string) => {
    if (row.i < 0) setDraft(d => ({ ...d, [row.key]: text }));
    else setDraft(d => ({ ...d, entries: d.entries.map((e, i) => i === row.i ? { ...e, [row.key]: text } : e) }));
  };
  return <article className="record-draft">
    <header><b>AI 초안</b><span>달라진 곳 {changes.length}개</span>{item.model && <small>{item.model}</small>}</header>
    <MeaningNotes notes={item.meaning_notes} />
    <EvidenceReview proposal={item} before={current} edited={changed} preview={editing ? draft : value} disabled={busy}/>
    {editNumbers.message && <div role="status">{editNumbers.message}</div>}
    <NumberCheckBadge forDraft report={editNumbers.report} />
    {changes.map(c => <div className="record-change" key={c.i + c.key}>
      <b>{[c.title, labels[c.key]].filter(Boolean).join(' · ')}</b>
      {c.before && <del>{c.before}</del>}
      {editing
        ? <textarea aria-label={labels[c.key] + ' 초안 수정'} disabled={busy} rows={3} onChange={e => change(c, e.target.value)}
            value={c.i < 0 ? draft[c.key as 'headline' | 'summary'] : draft.entries[c.i]?.[c.key as EditableEntryField] || ''}/>
        : <ins>{c.after}</ins>}
    </div>)}
    <footer>
      {editing ? <>
        <button className="btn accent sm" disabled={busy} aria-busy={pendingAction === 'edit'} onClick={() => void run('edit', draft)}>
          {pendingAction === 'edit' ? <Activity variant="button" label="수정한 글 반영 중"/> : '수정한 글 받기'}</button>
        <button className="btn sm" disabled={busy} onClick={() => { setDraft(value); setEditing(false); }}>수정 취소</button>
      </> : <>
        <button className="btn accent sm" disabled={busy || !changes.length} aria-busy={pendingAction === 'accept'} onClick={() => void run('accept')}>
          {pendingAction === 'accept' ? <Activity variant="button" label="초안 반영 중"/> : <><Check size={15}/>받기</>}</button>
        <button className="btn sm" disabled={busy || !changes.length} onClick={() => { setDraft(value); setEditing(true); }}><Pencil size={14}/>고쳐서 받기</button>
        <button className="btn ghost sm" disabled={busy} aria-busy={pendingAction === 'discard'} onClick={() => void run('discard')}>
          {pendingAction === 'discard' ? <Activity variant="button" label="초안 버리는 중"/> : <><X size={15}/>버리기</>}</button>
      </>}
    </footer>
  </article>;
}
