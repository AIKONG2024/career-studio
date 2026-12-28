import { Activity } from '../motion/Activity';
import { useEffect, useRef, useState } from 'react';
import { Columns2 } from 'lucide-react';
import type { PendingProposalItem } from '../../types_proposals';
import { proposalsApi } from '../../api_proposals';
import { evidencePreview, evidenceRequest, readEvidence, type EvidenceReply } from './proposalEvidence';
import { evidenceLines } from './evidenceLines';
import { EvidenceDialog } from './EvidenceDialog';
import './EvidenceReview.css';

type Props = {
  proposal?: PendingProposalItem | null;
  preview?: unknown;
  before?: object;
  edited?: boolean;
  disabled?: boolean;
};

// 다른 문항으로 이동하거나 새 제안이 오면 창과 이전 응답을 동시에 거둔다.
export function EvidenceReview(props: Props) {
  const request = evidenceRequest(props.proposal);
  if (!request || !props.proposal) return null;
  return <ReviewButton key={request.scope_key + '/' + request.proposal_id} {...props}
    proposal={props.proposal} request={request} />;
}

function ReviewButton({proposal, request, preview, before, edited = false, disabled}: Props & {
  proposal: PendingProposalItem;
  request: {scope_key: string; proposal_id: string};
}) {
  const [evidence, setEvidence] = useState<EvidenceReply | null>(null);
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState(false);
  const current = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => () => {
    current.current?.abort();
    current.current = null;
  }, []);

  const open = async () => {
    if (current.current || disabled) return;
    const task = new AbortController();
    current.current = task;
    setChecking(true);
    setFailed(false);
    const timer = window.setTimeout(() => task.abort(), 10000);
    try {
      const reply = readEvidence(await proposalsApi.evidence(request, task.signal));
      if (current.current === task && !task.signal.aborted) setEvidence(reply);
    } catch {
      if (current.current === task) setFailed(true);
    } finally {
      window.clearTimeout(timer);
      if (current.current === task) {
        if (task.signal.aborted) setFailed(true);
        current.current = null;
        setChecking(false);
      }
    }
  };
  const close = () => {
    setEvidence(null);
    trigger.current?.focus({preventScroll: true});
  };

  return (
    <div className="ev-review">
      <button type="button" ref={trigger} onClick={open} className="ev-review-open"
        aria-haspopup="dialog" aria-busy={checking} aria-disabled={checking || undefined} disabled={disabled}>
        {checking ? <Activity variant="button" label="기록 확인 중" />
          : <><Columns2 size={14} aria-hidden="true" /> {failed ? '기록 다시 확인' : '내 기록과 대조'}</>}
      </button>
      {failed && <p role="status">기록을 불러오지 못했어요. 초안이 아직 대기 중인지 확인해 주세요.</p>}
      {evidence && <EvidenceDialog items={evidence.items} omitted={evidence.omitted} edited={edited}
        lines={evidenceLines(proposal.kind, evidencePreview(proposal.kind, preview ?? proposal.data, before as Record<string, unknown>))} onClose={close}/>}
    </div>
  );
}
