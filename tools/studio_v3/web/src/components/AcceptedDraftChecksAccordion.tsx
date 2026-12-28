import React, { useEffect, useState } from 'react';
import { AlertCircle, ChevronDown, ChevronRight, ClipboardCheck } from 'lucide-react';
import { acceptedDraftChecksAreStale } from '../utils/acceptedDraftChecks';
import type { AcceptedDraftChecksSnapshot } from '../utils/acceptedDraftChecks';
import { DraftChecksPanel } from './DraftChecksPanel';
import './AcceptedDraftChecksAccordion.css';

export { extractLastAcceptedDraftChecks } from '../utils/acceptedDraftChecks';
export type { AcceptedDraftChecksSnapshot } from '../utils/acceptedDraftChecks';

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
  const isModified = acceptedDraftChecksAreStale(snapshot, currentText);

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
              ? `받은 초안 점검 질문 (${itemCount}가지)`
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
          <DraftChecksPanel embedded checks={snapshot.checks} styleCheck={snapshot.styleCheck} />
        </div>
      )}
    </section>
  );
};
