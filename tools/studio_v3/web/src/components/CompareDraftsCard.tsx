import { Activity } from './motion/Activity';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, Edit3, Sparkles, X } from 'lucide-react';
import type { CompareRevealInfo, CompareSlotItem, CompareStats } from '../types_decisions';
import type { PendingProposalItem } from '../types_proposals';
import { countByRule, countUnit, formatCharLimitSummary } from '../utils/charCount';
import { useDraftComparison } from './useDraftComparison';
import { registerSaveGuard } from '../utils/saveGuard';
import type { CoverCountRule } from './CoverCharCounter';
import { DraftChecksPanel } from './DraftChecksPanel';
import { NumberCheckBadge } from './NumberCheckBadge';
import { ProposalModelTag } from './ProposalModelTag';
import './CompareDraftsCard.css';
import { CardBoundary } from './CardBoundary';
import { EvidenceReview } from './focus/EvidenceReview';
import { editedOption } from './focus/proposalEvidence';
import { MeaningNotes } from './MeaningNotes';
import { proposalNumberRequest, useProposalNumberCheck } from './write/state/useNumberCheck';

interface Props {
  proposal: PendingProposalItem | null;
  revealInfo: CompareRevealInfo | null;
  compareStats?: CompareStats | null;
  limit?: number;
  countRule?: CoverCountRule;
  onOpenSource?: (sourceTitle: string, shownNumber?: string, sourceId?: string) => void;
  onChoose: (slot: 'a' | 'b', editedText?: string) => Promise<boolean>;
  onDiscard: () => Promise<void>;
  onDismissReveal: () => void;
  onRequestVariants?: () => void;
}

const CompareDraftsCardBody: React.FC<Props> = ({
  proposal,
  revealInfo,
  compareStats,
  limit = 0,
  countRule = '공백 포함',
  onOpenSource,
  onChoose,
  onDiscard,
  onDismissReveal,
  onRequestVariants,
}) => {
  const [editingSlot, setEditingSlot] = useState<'a' | 'b' | null>(null);
  const [editText, setEditText] = useState('');
  const [activity, setActivity] = useState('');
  const busy = Boolean(activity);
  const busyRef = useRef(false); // Esc 가 보는 것: 받는 답을 기다리는 사이에는 거두지 않는다
  busyRef.current = busy;
  const isModifiedRef = useRef(false);
  const origSlotText = editingSlot ? proposal?.data?.slots?.[editingSlot]?.text || '' : '';
  const changed = Boolean(proposal && editingSlot && editText !== origSlotText);
  isModifiedRef.current = changed;

  const cancelEditing = () => {
    if (busyRef.current) return;
    if (isModifiedRef.current) {
      if (!window.confirm('고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setEditingSlot(null);
  };

  useEffect(() => {
    if (!proposal?.proposal_id) return;
    return registerSaveGuard(`compare:${proposal.proposal_id}`, {
      isDirty: () => false,
      hasProposalEdit: () => isModifiedRef.current,
    });
  }, [proposal?.proposal_id]);

  useEffect(() => {
    if (!editingSlot) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) {
        e.preventDefault();
        cancelEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editingSlot]);

  const slots: { a?: CompareSlotItem; b?: CompareSlotItem } = proposal?.data?.slots || {};
  const variantNumbers = proposal?.number_check?.variants;
  const numberRequest = useMemo(
    () => changed ? proposalNumberRequest(proposal, { kind: 'cover', text: editText }) : null,
    [proposal, editingSlot, editText, changed]
  );
  const editNumbers = useProposalNumberCheck(
    numberRequest, changed, editingSlot ? variantNumbers?.[editingSlot] : null
  );

  const comparison = useDraftComparison(
    proposal?.proposal_id, slots.a?.text, slots.b?.text, !!editingSlot, onRequestVariants, busy,
  );

  if (!proposal && !revealInfo) return null;

  const handleChoose = async (side: 'a' | 'b', edited?: string) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setActivity('고른 초안 저장 중');
    try {
      if (await onChoose(side, edited)) setEditingSlot(null); // 받지 못했으면 고친 글을 칸에 둔다
    } finally {
      busyRef.current = false;
      setActivity('');
    }
  };

  const handleDiscard = async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setActivity('비교 초안 버리는 중');
    try {
      await onDiscard();
    } finally {
      busyRef.current = false;
      setActivity('');
    }
  };

  return (
    <>
      {revealInfo && (
        <div className="cmp-reveal" role="status" aria-label="견주기 방식 공개">
          <div>
            <strong>
              고르신 {revealInfo.chosen_slot === 'a' ? '첫 번째 글' : '두 번째 글'}은 ‘{revealInfo.chosen_label}’이었어요.
            </strong>{' '}
            (다른 쪽은 ‘{revealInfo.other_label}’이었어요.)
            {revealInfo.stats?.summary && (
              <div style={{ marginTop: 4 }}>{revealInfo.stats.summary}</div>
            )}
          </div>
          <button type="button" className="cmp-btn" onClick={onDismissReveal}>
            <X size={13} aria-hidden="true" /> 닫기
          </button>
        </div>
      )}

      {proposal && slots.a && slots.b && (
        <section className="cmp-card" role="region" aria-label="AI 초안 — 두 방식 견주기">
          <div className="cmp-head">
            <div className="cmp-head-left">
              <div className="cmp-title-row">
                <span className="cmp-badge">
                  <Sparkles size={12} aria-hidden="true" /> AI 초안
                </span>
                <span>두 초안 견주기</span>
                <ProposalModelTag agent={proposal.agent} model={proposal.model} />
              </div>
              <div className="cmp-sub">
                {proposal.data?.note ||
                  '한 글은 저장한 계획을 따랐고 다른 글은 계획 없이 썼어요. 마음에 드는 글을 고르면 어느 쪽인지 알려 드려요.'}
              </div>
            </div>
            {activity && <Activity label={activity} />}
            <button type="button" className="cmp-btn" disabled={busy} aria-busy={activity === '비교 초안 버리는 중'} onClick={handleDiscard}>
              <X size={13} aria-hidden="true" /> 버리기
            </button>
          </div>

          <MeaningNotes notes={proposal.meaning_notes} />
          <EvidenceReview proposal={proposal} edited={!!editingSlot} disabled={busy}
            preview={editedOption(proposal.data, editingSlot, editText, true)}/>
          {compareStats?.summary && (
            <div className="cmp-stats-line">{compareStats.summary}</div>
          )}

          {comparison.controls}
          <div className="cmp-grid">
            {(['a', 'b'] as const).map((side) => {
              const s = slots[side]!;
              const isEdit = editingSlot === side;
              const numRep = isEdit ? editNumbers.report : variantNumbers?.[side];
              const slotText = isEdit ? editText : s.text;
              const activeLen = countByRule(slotText, countRule);
              const unit = countUnit(countRule);
              const limInfo = formatCharLimitSummary(activeLen, limit);
              return (
                <div className="cmp-slot" key={side}>
                  <div className="cmp-slot-head">
                    <span className="cmp-slot-title">{s.label || (side === 'a' ? '첫 번째 글' : '두 번째 글')}</span>
                    <span className={`pill ${limInfo.isOver ? 'pill-warn' : ''}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      {limInfo.isOver && <AlertTriangle size={12} aria-hidden="true" />}
                      {limit > 0
                        ? limInfo.isOver
                          ? `${activeLen}/${limit}${unit} · ${limInfo.overBy}${unit} 넘음`
                          : `${activeLen}/${limit}${unit} (${countRule})`
                        : `${activeLen}${unit} (${countRule})`}
                    </span>
                  </div>

                  {isEdit && editNumbers.message && <div role="status">{editNumbers.message}</div>}
                  <NumberCheckBadge forDraft report={numRep} compact onOpenSource={onOpenSource} />

                  {isEdit ? (
                    <textarea
                      className="textarea"
                      rows={9}
                      style={{ fontFamily: 'var(--font-serif)', fontSize: '0.9375rem', lineHeight: 1.78, flex: 1 }}
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      aria-label={`${s.label} 고쳐서 받기`}
                    />
                  ) : (
                    <div className="cmp-slot-text">{comparison.body(side)}</div>
                  )}

                  <div className="cmp-slot-actions">
                    {isEdit ? (
                      <>
                        <button
                          type="button"
                          className="cmp-btn solid"
                          disabled={busy}
                          aria-busy={activity === '고른 초안 저장 중' || undefined}
                          onClick={() => handleChoose(side, editText)}
                        >
                          <Check size={13} aria-hidden="true" /> 고친 대로 받기
                        </button>
                        <button
                          type="button"
                          className="cmp-btn"
                          disabled={busy}
                          onClick={cancelEditing}
                        >
                          편집 취소
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="cmp-btn solid"
                          disabled={busy}
                          aria-busy={activity === '고른 초안 저장 중' || undefined}
                          onClick={() => handleChoose(side)}
                        >
                          <Check size={13} aria-hidden="true" /> 이 글 받기
                        </button>
                        <button
                          type="button"
                          className="cmp-btn"
                          disabled={busy}
                          onClick={() => {
                            setEditText(s.text);
                            setEditingSlot(side);
                          }}
                        >
                          <Edit3 size={13} aria-hidden="true" /> 고쳐서 받기
                        </button>
                      </>
                    )}
                  </div>

                  <DraftChecksPanel checks={s.decision_checks} styleCheck={s.style_check} compact />
                </div>
              );
            })}
          </div>
        </section>
      )}
    </>
  );
};

export const CompareDraftsCard: React.FC<Props> = (props) => (
  <CardBoundary
    resetKey={props.proposal?.proposal_id || ''}
    message="이 비교 초안은 모양이 달라 카드로 보여 드릴 수 없어요."
    onDiscard={props.proposal ? props.onDiscard : undefined}
  >
    <CompareDraftsCardBody key={props.proposal?.proposal_id || ''} {...props} />
  </CardBoundary>
);
