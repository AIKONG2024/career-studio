import React, { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { SourceItem } from '../types';
import type { PendingProposalItem } from '../types_proposals';
import { formatProposalTime } from '../utils/sourceNumbersExtract';
import { ProposalCard, type AcceptGuard } from './ProposalCard';
import './SourceFix4a.css';

interface Props {
  proposals: PendingProposalItem[];
  currentSource: SourceItem;
  blockLabels: Record<string, string>;
  onError: (msg: string) => void;
  onDecided: (proposalId: string, action: 'accept' | 'edit' | 'discard', res: any) => Promise<void> | void;
  guard: AcceptGuard;
}

export const SourcePendingProposals: React.FC<Props> = ({
  proposals,
  currentSource,
  blockLabels,
  onError,
  onDecided,
  guard,
}) => {
  const [showOlder, setShowOlder] = useState(false);
  const [editingIds, setEditingIds] = useState<string[]>([]);

  if (proposals.length === 0) return null;

  // 시간순(오래된 것 -> 최신)으로 넘어오므로 최신 제안이 맨 위에 오도록 뒤집어 번호와 시각을 붙인다
  const ordered = proposals.map((pp, idx) => ({
    pp,
    seq: idx + 1,
    timeLabel: formatProposalTime(pp.at),
  })).reverse();

  const [newest, ...older] = ordered;

  const markEditing = (id: string, on: boolean) =>
    setEditingIds((prev) => (on ? [...prev.filter((x) => x !== id), id] : prev.filter((x) => x !== id)));

  const card = (item: (typeof ordered)[number]) => (
    <ProposalCard
      proposal={item.pp}
      currentSource={currentSource}
      blockLabels={blockLabels}
      onError={onError}
      onDecided={(action, res) => onDecided(item.pp.proposal_id, action, res)}
      guard={guard}
      onEditing={(on) => markEditing(item.pp.proposal_id, on)}
    />
  );

  // 모든 카드를 한 줄에 같은 열쇠로 그린다: 새 초안이 와서 뒤로 밀려도 '고쳐서 받기'로 고치던 글이 남는다
  return (
    <div className="fix4a-prop-wrap" role="region" aria-label="도착한 AI 초안 목록">
      {[
        <div key={newest.pp.proposal_id}>
          <div className="fix4a-prop-meta-bar">
            <span>
              {proposals.length > 1
                ? `최신 제안 · ${newest.seq}번째 초안${newest.timeLabel ? ` (${newest.timeLabel})` : ''}`
                : `도착한 AI 초안${newest.timeLabel ? ` (${newest.timeLabel})` : ''}`}
            </span>
            {proposals.length > 1 && <span>대기 중인 초안 총 {proposals.length}개</span>}
          </div>
          {card(newest)}
        </div>,
        ...(older.length > 0
          ? [
              <div key="older" className="fix4a-prop-older-drawer">
                <button
                  type="button"
                  className="fix4a-prop-older-toggle"
                  aria-expanded={showOlder}
                  onClick={() => setShowOlder((v) => !v)}
                >
                  {showOlder ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                  이전 대기 초안 {older.length}개 {showOlder ? '접기' : '펼쳐 보기'}
                </button>
              </div>,
            ]
          : []),
        ...older.map((item) => (
          <div key={item.pp.proposal_id} hidden={!showOlder && !editingIds.includes(item.pp.proposal_id)}>
            <div className="fix4a-prop-meta-bar" style={{ borderColor: 'var(--rule-strong)', background: 'var(--bg)' }}>
              <span>
                이전 제안 · {item.seq}번째 초안{item.timeLabel ? ` (${item.timeLabel})` : ''}
              </span>
            </div>
            {card(item)}
          </div>
        )),
      ]}
    </div>
  );
};
