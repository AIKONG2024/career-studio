import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Edit3, Sparkles, X } from 'lucide-react';
import type { CompareRevealInfo, CompareSlotItem, CompareStats } from '../types_decisions';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { countChars, countCharsNoSpace, formatCharLimitSummary } from '../utils/charCount';
import { registerSaveGuard } from '../utils/saveGuard';
import type { CoverCountRule } from './CoverCharCounter';
import { DraftChecksPanel } from './DraftChecksPanel';
import { NumberCheckBadge } from './NumberCheckBadge';
import { ProposalModelTag } from './ProposalModelTag';
import './CompareDraftsCard.css';

interface Props {
  proposal: PendingProposalItem | null;
  revealInfo: CompareRevealInfo | null;
  compareStats?: CompareStats | null;
  limit?: number;
  countRule?: CoverCountRule;
  onOpenSource?: (sourceTitle: string, shownNumber?: string) => void;
  onChoose: (slot: 'a' | 'b', editedText?: string) => Promise<void>;
  onDiscard: () => Promise<void>;
  onDismissReveal: () => void;
}

export const CompareDraftsCard: React.FC<Props> = ({
  proposal,
  revealInfo,
  compareStats,
  limit = 0,
  countRule = '공백 포함',
  onOpenSource,
  onChoose,
  onDiscard,
  onDismissReveal,
}) => {
  const [editingSlot, setEditingSlot] = useState<'a' | 'b' | null>(null);
  const [editText, setEditText] = useState('');
  const [busy, setBusy] = useState(false);
  const isModifiedRef = useRef(false);
  const origSlotText = editingSlot ? proposal?.data?.slots?.[editingSlot]?.text || '' : '';
  isModifiedRef.current = Boolean(editingSlot && editText !== origSlotText);

  const cancelEditing = () => {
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
    setEditingSlot(null);
    setEditText('');
  }, [proposal?.proposal_id]);

  useEffect(() => {
    if (!editingSlot) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editingSlot]);

  if (!proposal && !revealInfo) return null;

  const slots: { a?: CompareSlotItem; b?: CompareSlotItem } = proposal?.data?.slots || {};
  const variantNumbers: { a?: NumberCheckReport; b?: NumberCheckReport } =
    proposal?.number_check?.variants || {};

  const handleChoose = async (side: 'a' | 'b', edited?: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await onChoose(side, edited);
      setEditingSlot(null);
    } finally {
      setBusy(false);
    }
  };

  const handleDiscard = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await onDiscard();
    } finally {
      setBusy(false);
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
                <span>계획 방식과 지금 방식 견주기 (방식 가림)</span>
                <ProposalModelTag agent={proposal.agent} model={proposal.model} />
              </div>
              <div className="cmp-sub">
                {proposal.data?.note ||
                  '저장한 계획대로 쓴 글과 계획 없이 쓴 글을 이름 가리고 나란히 두었어요. 어느 쪽이 나은지 먼저 골라 받으시면 그때 방식을 알려 드려요.'}
              </div>
            </div>
            <button type="button" className="cmp-btn" disabled={busy} onClick={handleDiscard}>
              <X size={13} aria-hidden="true" /> 버리기
            </button>
          </div>

          {compareStats?.summary && (
            <div className="cmp-stats-line">{compareStats.summary}</div>
          )}

          <div className="cmp-grid">
            {(['a', 'b'] as const).map((side) => {
              const s = slots[side]!;
              const isEdit = editingSlot === side;
              const numRep = variantNumbers[side] || null;
              const slotText = isEdit ? editText : s.text;
              const activeLen = countRule === '공백 제외' ? countCharsNoSpace(slotText) : countChars(slotText);
              const limInfo = formatCharLimitSummary(activeLen, limit);
              return (
                <div className="cmp-slot" key={side}>
                  <div className="cmp-slot-head">
                    <span className="cmp-slot-title">{s.label || (side === 'a' ? '첫 번째 글' : '두 번째 글')}</span>
                    <span className={`pill ${limInfo.isOver ? 'pill-warn' : ''}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      {limInfo.isOver && <AlertTriangle size={12} aria-hidden="true" />}
                      {limit > 0
                        ? limInfo.isOver
                          ? `${activeLen}/${limit}자 · ${limInfo.overBy}자 넘음`
                          : `${activeLen}/${limit}자 (${countRule})`
                        : `${activeLen}자 (${countRule})`}
                    </span>
                  </div>

                  <NumberCheckBadge report={numRep} compact onOpenSource={onOpenSource} />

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
                    <div className="cmp-slot-text">{s.text}</div>
                  )}

                  <div className="cmp-slot-actions">
                    {isEdit ? (
                      <>
                        <button
                          type="button"
                          className="cmp-btn solid"
                          disabled={busy}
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
