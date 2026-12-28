import React from 'react';
import { ArrowRight, Award, CircleCheck, Lightbulb, NotebookPen, Paperclip } from 'lucide-react';
import type { SourceItem, SourceKind } from '../types';
import { editedWhen, firstLine } from '../utils/experienceDesk';
import { Activity } from './motion/Activity';

const KIND_ICONS: Record<SourceKind, typeof Award> = {
  experience: NotebookPen,
  credential: Award,
  perspective: Lightbulb,
  artifact: Paperclip,
};

export const KindMark: React.FC<{ kind: SourceKind; size?: number }> = ({ kind, size = 20 }) => {
  const Icon = KIND_ICONS[kind] || NotebookPen;
  return (
    <span className={`xp-mark is-${kind}`} aria-hidden="true">
      <Icon size={size} strokeWidth={1.8} />
    </span>
  );
};

interface Props {
  source: SourceItem;
  onOpen: (id: string) => void;
  verifiedNumberStatus?: string;
  /** 지금 이 카드를 여는 중 */
  opening?: boolean;
  /** 이 카드에서 AI 요청이 뒤에서 진행 중 */
  running?: boolean;
  /** 맨 위에 크게 보이는 '이어 쓰기' */
  lead?: boolean;
}

export const SourceCardItem: React.FC<Props> = React.memo(({ source: s, onOpen, verifiedNumberStatus = '', opening = false, running = false, lead = false }) => {
  const line = firstLine(s);
  const place = [s.org, s.period].filter(Boolean).join(', ');
  const when = editedWhen(s.updated_at);
  const confirmed = s.status === 'confirmed';
  const tags = s.tags || [];
  const numbers = (s.numbers || []).filter(number => number.value?.trim());
  const verifiedCount = numbers.filter(number => number.checked === verifiedNumberStatus).length;
  const unverifiedCount = numbers.length - verifiedCount;

  return (
    <button
      type="button"
      data-source-card-id={s.id}
      data-confirmed={confirmed || undefined}
      aria-busy={opening || undefined}
      className={lead ? 'xp-lead' : 'xp-row'}
      onClick={() => onOpen(s.id)}
    >
      <KindMark kind={s.kind} size={lead ? 24 : 20} />
      <span className="xp-text">
        <span className="xp-title">{s.title || '제목 없는 기록'}</span>
        <span className={`xp-line${line ? '' : ' is-blank'}`}>{line || '아직 비어 있어요'}</span>
        {place && <span className="xp-place">{place}</span>}
      </span>
      <span className="xp-side">
        {opening ? (
          <Activity label="여는 중" live={false} />
        ) : running ? (
          <Activity label="AI 답하는 중" live={false} />
        ) : (
          <>
            {confirmed && (
              <span className="xp-done" title="확정됨">
                <CircleCheck size={17} aria-hidden="true" />
                <span>확정됨</span>
              </span>
            )}
            {lead ? (
              <span className="xp-go">이어 쓰기 <ArrowRight size={18} aria-hidden="true" /></span>
            ) : (
              when && <span className="xp-when">{when}</span>
            )}
          </>
        )}
      </span>
      {(tags.length > 0 || numbers.length > 0) && (
        <span className="xp-card-meta">
          {tags.length > 0 && (
            <span className="xp-tags" aria-label="꼬리표">
              {tags.slice(0, 2).map((tag, index) => <span key={`${tag}:${index}`} title={tag}>{tag}</span>)}
              {tags.length > 2 && <span aria-label={`꼬리표 ${tags.length - 2}개 더 있어요`}>+{tags.length - 2}</span>}
            </span>
          )}
          {numbers.length > 0 && (
            <span className="xp-number-counts">
              {verifiedNumberStatus ? (
                <>
                  <span className="xp-verified">확인됨 {verifiedCount}개</span>
                  <span className={unverifiedCount > 0 ? 'xp-unverified' : undefined}>확인 필요 {unverifiedCount}개</span>
                </>
              ) : <span>숫자 {numbers.length}개</span>}
            </span>
          )}
        </span>
      )}
    </button>
  );
});

SourceCardItem.displayName = 'SourceCardItem';
