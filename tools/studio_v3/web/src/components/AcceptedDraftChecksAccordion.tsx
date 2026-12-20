import React, { useEffect, useState } from 'react';
import { AlertCircle, ChevronDown, ChevronRight, ClipboardCheck } from 'lucide-react';
import type { ChatMessage } from '../types';
import type { DraftChecksResult } from '../types_decisions';
import type { StyleCheckResult } from '../types_style_types';
import { DraftChecksPanel } from './DraftChecksPanel';
import './AcceptedDraftChecksAccordion.css';

export interface AcceptedDraftChecksSnapshot {
  checks?: DraftChecksResult | null;
  styleCheck?: StyleCheckResult | null;
  acceptedText: string;
  wasEditedOnAccept?: boolean;
}

/**
 * 대화 기록(messages)에서 가장 최근에 '받기' 또는 '고쳐서 받기'한 자소서 초안의
 * 쓴 뒤의 물음(decision_checks)과 겉모양 참고(style_check)를 꺼낸다.
 */
export function extractLastAcceptedDraftChecks(
  messages: ChatMessage[]
): AcceptedDraftChecksSnapshot | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    const patches = Array.isArray(m?.patches) ? m.patches : [];
    for (let j = patches.length - 1; j >= 0; j--) {
      const p = patches[j];
      if (!p || (p.proposal_status !== 'accepted' && p.proposal_status !== 'edited')) continue;
      const wasEdited = p.proposal_status === 'edited';
      if (p.kind === 'v3-cover-draft' && p.data) {
        const dc = p.data.decision_checks || null;
        const sc = p.data.style_check || null;
        if (dc || sc) {
          return {
            checks: dc,
            styleCheck: sc,
            acceptedText: String(p.data.text || ''),
            wasEditedOnAccept: wasEdited,
          };
        }
      }
      if (p.kind === 'v3-cover-compare' && p.data?.slots) {
        const slotKey = (p as any).choice === 'b' ? 'b' : 'a';
        const slot = p.data.slots[slotKey];
        if (slot && (slot.decision_checks || slot.style_check)) {
          return {
            checks: slot.decision_checks || null,
            styleCheck: slot.style_check || null,
            acceptedText: String(slot.text || ''),
            wasEditedOnAccept: wasEdited,
          };
        }
      }
      if (p.kind === 'v3-cover-ab' && p.data) {
        const variant = (p as any).choice === 'b' ? p.data.variant_b : p.data.variant_a;
        if (variant && (variant.decision_checks || variant.style_check)) {
          return {
            checks: variant.decision_checks || null,
            styleCheck: variant.style_check || null,
            acceptedText: String(variant.text || ''),
            wasEditedOnAccept: wasEdited,
          };
        }
      }
    }
  }
  return null;
}

interface Props {
  outputId: string;
  currentText: string;
  snapshot: AcceptedDraftChecksSnapshot | null;
}

/**
 * 초안을 받은 뒤에도 마지막으로 받은 초안의 '쓴 뒤의 물음'을 본문 가까이에 접어 두고
 * 필요할 때 펼쳐 볼 수 있게 한다. 본문 칸을 밀어 내리지 않도록 기본 접힌 한 줄로 시작한다.
 */
export const AcceptedDraftChecksAccordion: React.FC<Props> = ({
  outputId,
  currentText,
  snapshot,
}) => {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setOpen(false);
  }, [outputId]);

  if (!snapshot || (!snapshot.checks && !snapshot.styleCheck)) return null;

  const itemCount = snapshot.checks?.items?.length || 0;
  const isModified = Boolean(
    snapshot.wasEditedOnAccept ||
      (snapshot.acceptedText && currentText.trim() !== snapshot.acceptedText.trim())
  );

  return (
    <section
      className="acc-chk-wrap"
      aria-label="마지막으로 받은 초안의 쓴 뒤의 물음"
    >
      <button
        type="button"
        className="acc-chk-bar"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="acc-chk-left">
          {open ? (
            <ChevronDown size={14} aria-hidden="true" />
          ) : (
            <ChevronRight size={14} aria-hidden="true" />
          )}
          <ClipboardCheck size={14} aria-hidden="true" />
          <span className="acc-chk-title">
            {itemCount > 0
              ? `마지막으로 받은 초안의 쓴 뒤의 물음 (${itemCount}가지)`
              : '마지막으로 받은 초안의 겉모양 참고'}
          </span>
          {isModified && (
            <span className="acc-chk-stale">
              <AlertCircle size={12} aria-hidden="true" />
              고친 글과 다를 수 있어요
            </span>
          )}
        </span>
        <span className="acc-chk-action">{open ? '접기' : '펼쳐 보기'}</span>
      </button>

      {open && (
        <div className="acc-chk-body">
          {isModified && (
            <div className="acc-chk-stale-banner" role="status">
              <AlertCircle size={14} aria-hidden="true" />
              <span>받았을 때의 답이에요. 고친 글과 다를 수 있어요.</span>
            </div>
          )}
          <DraftChecksPanel checks={snapshot.checks} styleCheck={snapshot.styleCheck} />
        </div>
      )}
    </section>
  );
};
