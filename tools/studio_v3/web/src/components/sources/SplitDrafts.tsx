// '전체 분리 · 정리하기'가 낸 새 카드 초안들. 하나씩 정하고, 받으면 새 카드가 생긴다. 열어 둔 원래 카드는 바뀌지 않는다
import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Sparkles } from 'lucide-react';
import { proposalsApi } from '../../api_proposals';
import type { ChatMessage, SourceItem, SourceKind } from '../../types';
import type { PendingProposalItem, SourceSuggestionItem, SplitNoteData } from '../../types_proposals';
import { enqueueRecordSave, isEditingProposal } from '../../utils/saveGuard';
import { Activity } from '../motion/Activity';
import { ProposalCard } from '../ProposalCard';
import { KIND_TABS } from './constants';
import './SplitDrafts.css';

export const splitNoteOf = (m: ChatMessage): SplitNoteData | undefined =>
  (m.patches || []).find((p) => p.kind === 'v3-split-note')?.data;

/** AI가 낸 다음 일. 누르면 그 말을 대화로 부탁한다. 받을 것이 아니라 카드에 바로 쓰지 않는다 */
export const SuggestionCards: React.FC<{
  title: string;
  items: SourceSuggestionItem[];
  onRun: (prompt: string) => void;
  disabled?: boolean;
}> = ({ title, items, onRun, disabled }) =>
  items.length === 0 ? null : (
    <section className="next-steps" aria-label={title}>
      <h3>
        <Sparkles size={14} aria-hidden="true" /> {title}
      </h3>
      <ul>
        {items.map((s) => (
          <li key={s.prompt}>
            <button type="button" className="next-step" disabled={disabled} title={s.prompt} onClick={() => onRun(s.prompt)}>
              <span>
                <strong>{s.label}</strong>
                {s.reason && <small>{s.reason}</small>}
              </span>
              <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );

export const NEXT_TITLE = 'AI 추가 제안 · 이어서 해 볼까요?';

/** 원문 가운데 어디까지 읽었고 무엇이 카드에 들어가지 않았는지 */
export const SplitNote: React.FC<{
  note: SplitNoteData;
  onRunSuggestion?: (prompt: string) => void;
  suggestionsOff?: boolean;
}> = ({ note, onRunSuggestion, suggestionsOff }) => (
  <>
    {note.truncated && (
      <p className="split-note">원문이 길어 앞의 40,000자까지만 읽었어요. 그 뒤의 글은 나누지 않았어요.</p>
    )}
    {note.left_out_lines > 0 && (
      <details className="split-lines">
        <summary>어느 카드에도 넣지 않은 줄 {note.left_out_lines}개</summary>
        <div className="split-lines-text">{note.left_out}</div>
      </details>
    )}
    {onRunSuggestion && (
      <SuggestionCards title={NEXT_TITLE} items={note.suggestions || []} onRun={onRunSuggestion} disabled={suggestionsOff} />
    )}
  </>
);

/** 정한 초안이 접히며 물러난다. 받은 것은 테두리가 한 번 빛난다. 움직임을 줄인 화면과 가려진 창에서는 바로 치운다. */
async function foldAway(el: HTMLElement | null, taken: boolean) {
  if (!el?.animate || document.hidden || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  el.dataset.leaving = taken ? 'taken' : 'dropped';
  el.inert = true;
  const full = { height: `${el.offsetHeight}px`, marginBottom: '0px', opacity: 1 };
  const duration = taken ? 420 : 260;
  el.animate([full, { ...full, offset: taken ? 0.4 : 0.05 }, { height: '0px', marginBottom: '-10px', opacity: 0 }], {
    duration, easing: 'cubic-bezier(.2, 0, 0, 1)', fill: 'forwards',
  });
  await new Promise((done) => window.setTimeout(done, duration));
}

interface Props {
  drafts: PendingProposalItem[];
  notes: SplitNoteData[];
  /** 이어서 할 일. 초안을 다 정한 뒤에도 남는다 */
  suggestions?: SourceSuggestionItem[];
  onRunSuggestion?: (prompt: string) => void;
  /** AI가 답하는 중이라 지금 부탁할 수 없다 */
  suggestionsOff?: boolean;
  /** 방금 받은 것 되돌리기. 받은 자리에서 보이게 묶음 안에 둔다 */
  undoBanner: React.ReactNode;
  sourceId: string;
  sourceKind: SourceKind;
  blockLabels: Record<string, string>;
  dropPending: (proposalId: string) => void;
  /** 카드 목록과 기다리는 초안을 다시 읽는다 */
  reload: () => Promise<unknown>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const OTHER_KINDS: SourceKind[] = ['credential', 'perspective', 'artifact'];
/** 종류가 없거나 모르는 초안은 경험으로 본다 */
const kindOf = (d: PendingProposalItem): SourceKind => (OTHER_KINDS.includes(d.data?.kind) ? d.data.kind : 'experience');
const GROUPS: { kind: SourceKind; label: string; short: string }[] = [
  { kind: 'experience', label: '경험 · 프로젝트', short: '경험' },
  { kind: 'credential', label: '이력 · 자격', short: '이력' },
  { kind: 'perspective', label: '내 관점 · 생각', short: '관점' },
  { kind: 'artifact', label: '증빙 · 자료', short: '증빙' },
];

export const groupDrafts = (drafts: PendingProposalItem[]) =>
  GROUPS.map((g) => ({ ...g, items: drafts.filter((d) => kindOf(d) === g.kind) })).filter((g) => g.items.length > 0);

/** 처음 나눈 장수를 종류별로 센다. 종류를 적지 않은 예전 답이 섞여 있으면 남은 초안으로 센다. */
export const kindCounts = (notes: SplitNoteData[], drafts: PendingProposalItem[]) => {
  const noted = notes.length > 0 && notes.every((n) => n.by_kind);
  return GROUPS.map((g) => ({
    ...g,
    count: noted ? notes.reduce((sum, n) => sum + (n.by_kind?.[g.kind] || 0), 0) : drafts.filter((d) => kindOf(d) === g.kind).length,
  })).filter((g) => g.count > 0);
};

export const SplitDrafts: React.FC<Props> = ({ drafts, notes, suggestions = [], onRunSuggestion, suggestionsOff, undoBanner, sourceId, sourceKind, blockLabels, dropPending, reload, onNotify }) => {
  const groups = groupDrafts(drafts);
  const ids = groups.flatMap((g) => g.items.map((d) => d.proposal_id));
  const idsRef = useRef(ids);
  const seenRef = useRef(ids.length);
  const decidedRef = useRef<{ at: number; here: boolean } | null>(null);
  const decidingRef = useRef(new Set<string>()); // 받거나 버리는 답을 기다리는 초안
  const headRef = useRef<HTMLElement>(null);
  const [allDecided, setAllDecided] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearProgress, setClearProgress] = useState<{ done: number; total: number } | null>(null);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  idsRef.current = ids;
  const queueKey = `source:${sourceId}`;
  const itemOf = (id: string) => document.getElementById(`split-draft-${id}`);

  /** 정한 초안을 치운다. 초점이 그 초안에 있었거나 갈 곳을 잃었을 때만 다음 초안으로 옮긴다(다른 칸에 치던 글이 끊기지 않게). */
  const settle = async (id: string, fold?: 'taken' | 'dropped') => {
    const focusHere = () => {
      const el = document.activeElement;
      return !el || el === document.body || Boolean(itemOf(id)?.contains(el));
    };
    const here = focusHere();
    if (fold) await foldAway(itemOf(id), fold === 'taken');
    const at = idsRef.current.indexOf(id);
    if (at >= 0) decidedRef.current = { at, here: here && focusHere() }; // 접히는 사이에 다른 칸으로 갔으면 데려오지 않는다
    else if (!idsRef.current.length) setAllDecided(true); // 접히는 사이에 목록이 먼저 새로 읽혔다
    dropPending(id);
  };

  useEffect(() => {
    const decided = decidedRef.current;
    const added = ids.length > seenRef.current;
    decidedRef.current = null;
    seenRef.current = ids.length;
    if (decided) {
      setAllDecided(ids.length === 0);
      if (decided.here) (itemOf(ids[decided.at]) || headRef.current)?.focus();
    } else if (added) {
      // 새로 왔거나 되돌린 초안. 위에 끼어들어 보이지 않을 수 있어 데려오되, 글을 치는 중이면 두고 알림만 띄운다
      setAllDecided(false);
      const el = document.activeElement as HTMLElement | null;
      if (el?.matches('input, textarea, select')) {
        // 위에 끼어든 초안이 치던 칸을 화면 밖으로 밀지 않게. 제목 칸은 카드를 열 때 저절로 초점이 가므로 그대로 둔다
        if (el.id !== 'fix4a-source-title' && el.closest('.source-card-pane')) el.scrollIntoView({ block: 'center' });
        return;
      }
      headRef.current?.scrollIntoView({ block: 'start' });
      if (!el || el === document.body) headRef.current?.focus({ preventScroll: true });
    }
  }, [ids.join()]);

  // 마지막 초안을 정하면 묶음이 이 한 줄로 바뀐다. 그 자리에도 초점을 둘 수 있게 그린 뒤에 옮긴다
  useEffect(() => {
    if (allDecided && document.activeElement === document.body) headRef.current?.focus();
  }, [allDecided]);

  const nextSteps = onRunSuggestion && (
    <SuggestionCards title={NEXT_TITLE} items={suggestions} onRun={onRunSuggestion} disabled={suggestionsOff} />
  );

  if (ids.length === 0) {
    return allDecided ? (
      <div className="split-drafts">
        <p ref={headRef as React.RefObject<HTMLParagraphElement>} tabIndex={-1} className="split-done" role="status">
          나눈 초안을 모두 정했어요. 이 원래 카드는 그대로 남아 있어요. 더 필요 없으면 직접 지워도 돼요.
        </p>
        {nextSteps}
      </div>
    ) : null;
  }

  const discardAll = async () => {
    const left = drafts.filter((d) => !decidingRef.current.has(d.proposal_id)); // 방금 누른 받기는 그대로 둔다
    if (!left.length) return;
    const editing = left.some((d) => isEditingProposal(d.proposal_id)) ? ' 고치던 글도 함께 사라져요.' : '';
    if (!window.confirm(`남은 초안 ${left.length}장을 모두 버릴까요?${editing} 이 원래 카드는 그대로 남아요.`)) return;
    setClearing(true);
    setClearProgress({ done: 0, total: left.length });
    let failed = '';
    let done = 0;
    try {
      // 앞서 누른 받기가 끝난 뒤에 버린다
      await enqueueRecordSave(queueKey, async () => {
        for (const d of left) {
          try {
            await proposalsApi.decide({ scope_key: d.scope_key, message_id: d.message_id, proposal_id: d.proposal_id, action: 'discard' });
            void settle(d.proposal_id);
          } catch (e: any) {
            failed = e?.message || '초안을 버리지 못했어요.';
          } finally {
            done += 1;
            if (mountedRef.current) setClearProgress({ done, total: left.length });
          }
        }
      });
    } finally {
      if (mountedRef.current) {
        setClearing(false);
        setClearProgress(null);
      }
    }
    if (failed) await reload();
    onNotify(failed || '남은 초안을 모두 버렸어요.', Boolean(failed));
  };

  const card = (d: PendingProposalItem) => (
    <div key={d.proposal_id} id={`split-draft-${d.proposal_id}`} className="split-item" tabIndex={-1}>
      <ProposalCard
        proposal={d}
        blockLabels={blockLabels}
        onBusy={(on) => (on ? decidingRef.current.add(d.proposal_id) : decidingRef.current.delete(d.proposal_id))}
        // 새 카드라 덮을 글이 없다: 보던 글의 판은 보내지 않고, 원래 카드의 저장 · 되돌리기와 차례만 맞춘다
        guard={{ version: () => undefined, onConflict: () => undefined, queueKey }}
        onError={(msg) => {
          onNotify(msg, true);
          void reload(); // 다른 창에서 이미 정한 초안이면 여기서도 치운다
        }}
        onDecided={async (action, res) => {
          await settle(d.proposal_id, action === 'discard' ? 'dropped' : 'taken');
          if (action === 'discard') {
            onNotify('초안을 버렸어요.');
            return;
          }
          // 받은 결과는 새로 만든 카드다. 열어 둔 이 카드에 놓지 않는다
          const made: SourceItem | null = res?.result || null;
          const numbers = made?.numbers?.length || 0;
          await reload();
          // 열어 둔 카드와 종류가 다르면 지금 보이는 목록에는 뜨지 않는다
          const where = made && made.kind !== sourceKind ? `‘${KIND_TABS.find((k) => k.id === made.kind)?.label}’에 ` : '';
          onNotify(`${where}‘${made?.title || d.data?.title || '새 카드'}’ 카드를 새로 만들었어요.${numbers ? ` 숫자 ${numbers}개는 ‘확인 필요’로 넣어 뒀어요.` : ''}`);
        }}
      />
    </div>
  );

  return (
    <section className="split-drafts" aria-labelledby="split-drafts-title">
      <div className="split-head">
        <h2 ref={headRef as React.RefObject<HTMLHeadingElement>} id="split-drafts-title" tabIndex={-1}>
          나눈 카드 초안 {ids.length}장
        </h2>
        <button type="button" className="btn sm fix4a-focus-btn" disabled={clearing} aria-busy={clearing} onClick={() => void discardAll()}>
          {clearing ? (
            <Activity
              variant="button"
              label="초안 버리는 중"
              progress={clearProgress && clearProgress.total > 0 ? Math.round((clearProgress.done / clearProgress.total) * 100) : undefined}
            />
          ) : (
            '남은 초안 모두 버리기'
          )}
        </button>
      </div>
      <ul className="split-kinds" aria-label="나눈 종류">
        {kindCounts(notes, drafts).map((g) => (
          <li key={g.kind} data-kind={g.kind}>
            {g.short} <b>{g.count}</b>
          </li>
        ))}
      </ul>
      {undoBanner}
      <p className="split-note">
        하나씩 보고 골라 주세요. 받으면 새 카드로 저장되고 숫자는 ‘확인 필요’로 들어가요. 지금 연 이 카드는 바뀌지 않아요.
      </p>
      {notes.map((note, i) => (
        <SplitNote key={i} note={note} />
      ))}
      {groups.map((g) => (
        <div key={g.kind} className="split-group" data-kind={g.kind}>
          <h3>
            {g.label} {g.items.length}장
          </h3>
          {g.items.map(card)}
        </div>
      ))}
      {nextSteps}
    </section>
  );
};
