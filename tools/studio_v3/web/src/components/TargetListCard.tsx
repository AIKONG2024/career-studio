import React from 'react';
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  CheckCircle2,
  Circle,
  Clock,
  FileText,
  PenLine,
  RefreshCw,
  Trash2,
  AlertTriangle,
} from 'lucide-react';
import type { TargetItem } from '../types';
import './TargetsExtra.css';

export interface CoverProgressItem {
  title: string;
  chars: number;
  limit_chars: number | null;
  count_rule: string;
  status: 'empty' | 'writing' | 'done' | 'over';
  within_limit: boolean;
}

export interface CoverSummary {
  total: number;
  done: number;
  writing: number;
  empty: number;
  over: number;
}

interface Props {
  target: TargetItem;
  ddayBadge: { text: string; cls: string };
  opening: boolean;
  anyOpening: boolean;
  archiving: boolean;
  onOpen: (id: string) => void;
  onArchiveToggle: (t: TargetItem, archive: boolean) => void;
  onDelete: (t: TargetItem) => void;
}

function statusMeta(item: CoverProgressItem): { label: string; cls: string } {
  const lim = item.limit_chars ? `/${item.limit_chars}자` : '자';
  if (item.status === 'empty') {
    return { label: item.limit_chars ? `비어 있음 (0${lim})` : '비어 있음', cls: '' };
  }
  if (item.status === 'over') {
    return { label: `한도 넘음 (${item.chars}${lim})`, cls: 'over' };
  }
  if (item.status === 'done') {
    return { label: `다 씀 (${item.chars}${lim} · 한도 안)`, cls: 'done' };
  }
  return { label: `쓰는 중 (${item.chars}${lim})`, cls: '' };
}

export const TargetListCard: React.FC<Props> = ({
  target,
  ddayBadge,
  opening,
  anyOpening,
  archiving,
  onOpen,
  onArchiveToggle,
  onDelete,
}) => {
  const archived = Boolean((target as any).archived || target.stage === '지원완료');
  const progress: CoverProgressItem[] = Array.isArray((target as any).cover_progress)
    ? ((target as any).cover_progress as CoverProgressItem[])
    : [];
  const summary: CoverSummary | undefined = (target as any).cover_summary;
  const isOverdue = !archived && target.dday !== null && target.dday < 0;

  const summaryParts: string[] = [];
  if (summary && summary.total > 0) {
    if (summary.done > 0) summaryParts.push(`다 씀 ${summary.done}`);
    if (summary.writing > 0) summaryParts.push(`쓰는 중 ${summary.writing}`);
    if (summary.over > 0) summaryParts.push(`한도 넘음 ${summary.over}`);
    if (summary.empty > 0) summaryParts.push(`비어 있음 ${summary.empty}`);
  }

  return (
    <article
      className={`source-card target-card-shell${target.has_intel ? ' confirmed' : ''}${archived ? ' is-archived' : ''}`}
      aria-label={`${target.company} 지원 카드`}
    >
      {/* 카드 상단: 배지 + 독립된 동작 단추 (중첩 버튼 없음) */}
      <div className="target-card-head">
        <div className="target-card-badges">
          <span className={ddayBadge.cls}>{ddayBadge.text}</span>
          {target.job_group && <span className="pill">{target.job_group}</span>}
          {archived ? (
            <span className="pill pill-ok">지원 끝남</span>
          ) : target.has_intel ? (
            <span className="pill pill-accent">기업 분석 완료</span>
          ) : (
            <span className="pill">분석 대기</span>
          )}
        </div>
        <div className="target-card-actions">
          {archived ? (
            <button
              type="button"
              className="target-card-action-btn"
              disabled={archiving || anyOpening}
              onClick={() => onArchiveToggle(target, false)}
              title="지원 준비 목록으로 다시 꺼내요"
            >
              <ArchiveRestore size={13} aria-hidden="true" /> 다시 꺼내기
            </button>
          ) : (
            <button
              type="button"
              className="target-card-action-btn"
              disabled={archiving || anyOpening}
              onClick={() => onArchiveToggle(target, true)}
              title="지원을 마쳤다면 보관함으로 옮겨요"
            >
              <Archive size={13} aria-hidden="true" /> 지원 끝남
            </button>
          )}
          <button
            type="button"
            className="target-card-action-btn"
            disabled={archiving || anyOpening}
            title="기업 삭제"
            aria-label={`${target.company} 삭제`}
            onClick={() => onDelete(target)}
          >
            <Trash2 size={13} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* 카드 본문 전체가 단일 네이티브 버튼(Enter · Space 스크롤 충돌 없음, IME 안전) */}
      <button
        type="button"
        className="target-card-main"
        data-target-card-id={target.id}
        disabled={anyOpening}
        aria-busy={opening}
        onClick={() => onOpen(target.id)}
      >
        <div>
          <div className="display-title" style={{ fontSize: 17 }}>
            {target.company}
          </div>
          <div style={{ fontSize: 13, color: 'var(--soft)', marginTop: 2 }}>
            {target.role || '직무 미입력'}
          </div>
        </div>

        {target.intel?.strategy?.one_sentence && (
          <p
            className="clamp-2"
            style={{
              margin: 0,
              fontSize: 12.5,
              color: 'var(--soft)',
              borderLeft: '2px solid var(--accent)',
              paddingLeft: 8,
            }}
          >
            {target.intel.strategy.one_sentence}
          </p>
        )}

        {/* 문항마다의 진척 (다 씀 · 쓰는 중 · 비어 있음 · 글자 수 한도) */}
        {progress.length > 0 && (
          <div className="target-progress-box">
            <div className="target-progress-summary">
              <FileText size={12} aria-hidden="true" />
              <span>문항 {progress.length}개</span>
              {summaryParts.length > 0 && (
                <span style={{ fontWeight: 600, color: 'var(--soft)' }}>· {summaryParts.join(' · ')}</span>
              )}
            </div>
            <ul className="target-progress-rows">
              {progress.slice(0, 3).map((p, idx) => {
                const sm = statusMeta(p);
                return (
                  <li key={`${idx}-${p.title}`} className="target-progress-row">
                    <span className="target-progress-title" title={p.title}>
                      {p.status === 'done' ? (
                        <CheckCircle2 size={11} aria-hidden="true" style={{ color: 'var(--ok)', marginRight: 4, verticalAlign: '-1px' }} />
                      ) : p.status === 'over' ? (
                        <AlertTriangle size={11} aria-hidden="true" style={{ color: 'var(--bad)', marginRight: 4, verticalAlign: '-1px' }} />
                      ) : p.status === 'writing' ? (
                        <PenLine size={11} aria-hidden="true" style={{ color: 'var(--accent)', marginRight: 4, verticalAlign: '-1px' }} />
                      ) : (
                        <Circle size={11} aria-hidden="true" style={{ color: 'var(--soft)', marginRight: 4, verticalAlign: '-1px' }} />
                      )}
                      {p.title}
                    </span>
                    <span className={`target-progress-meta${sm.cls ? ` ${sm.cls}` : ''}`}>{sm.label}</span>
                  </li>
                );
              })}
              {progress.length > 3 && (
                <li className="target-progress-row" style={{ color: 'var(--soft)' }}>
                  <span>그 외 문항 {progress.length - 3}개 더 있어요</span>
                </li>
              )}
            </ul>
          </div>
        )}

        <div className="target-card-foot">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <span>연결한 경험 {(target.linked_source_ids || []).length}개</span>
            <span>·</span>
            <span>문항 {target.cover_count ?? progress.length}개</span>
          </span>
          <span style={{ color: 'var(--accent)', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            {opening ? (
              <>
                <RefreshCw size={12} className="spin" aria-hidden="true" /> 여는 중…
              </>
            ) : (
              <>
                열기 <ArrowRight size={12} aria-hidden="true" />
              </>
            )}
          </span>
        </div>
      </button>

      {/* 마감이 지난 활성 카드에 '보관할까요?' 한 줄 안내 */}
      {isOverdue && (
        <div className="target-overdue-bar">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <Clock size={12} aria-hidden="true" />
            <span>마감이 지났어요. 보관함으로 옮길까요?</span>
          </span>
          <button
            type="button"
            className="fix4b-btn"
            disabled={archiving || anyOpening}
            onClick={() => onArchiveToggle(target, true)}
          >
            <Archive size={12} aria-hidden="true" /> 보관할게요
          </button>
        </div>
      )}
    </article>
  );
};
