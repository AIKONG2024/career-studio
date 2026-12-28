import { useEffect, useRef, useState } from 'react';
import type { Ref } from 'react';
import {
  Archive, ArchiveRestore, ArrowRight, Building2, Copy, Ellipsis, PenLine, Trash2,
} from 'lucide-react';
import { enc, req } from '../api';
import type { TargetBrief, TargetItem } from '../types';
import {
  applicationDeadline, applicationLevelLabel, applicationProgress, companyMonogram, isArchivedTarget,
} from './applicationDesk';
import { selection, type Kind } from './desk/submission';
import { Activity } from './motion/Activity';
import { EiBadge } from './intelligence/EiKit';
import { decisionLabels, decisionOf, decisionTones, guidedStepOf, requirementFit, stageLabels } from './workspace/homeDesk';
import { bindLift } from '../utils/appleGoogleMotion';

const DOCUMENTS = [
  ['cover', '자소서'],
  ['resume', '이력서'],
  ['portfolio', '포트폴리오'],
  ['career', '경력기술서'],
  ['project', '프로젝트 정리'],
] as const satisfies (readonly [Kind, string])[];

interface Props {
  target: TargetBrief & {
    cover_progress?: { status: string }[];
  };
  featured?: boolean;
  opening: boolean;
  anyOpening: boolean;
  archiving: boolean;
  deleting?: boolean;
  deciding?: boolean;
  openButtonRef?: Ref<HTMLButtonElement>;
  /** 단계를 말하지 않으면 다음에 할 단계로 연다 */
  onOpen: (id: string, step?: 'dashboard' | 'write') => void;
  onArchiveToggle: (target: TargetBrief, archive: boolean) => void;
  onDelete: (target: TargetBrief) => void;
  onCopyUrl: (url: string) => void;
}

export function TargetListCard({
  target, featured = false, opening, anyOpening, archiving, deleting = false, deciding = false, openButtonRef, onOpen, onArchiveToggle, onDelete,
  onCopyUrl,
}: Props) {
  const actions = useRef<HTMLDetailsElement>(null);
  const card = useRef<HTMLLIElement>(null);
  const summaryButton = useRef<HTMLElement>(null);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [documentState, setDocumentState] = useState<{ key: string; filled: Set<Kind> } | null>(null);
  const detailKey = JSON.stringify([target.id, target.updated_at]);

  useEffect(() => card.current ? bindLift(card.current) : undefined, []);

  // 목록 응답에는 빈 기본 서류도 들어 있어요. 화면에 들어온 카드만 본문 상태를 읽어요.
  useEffect(() => {
    const element = card.current;
    if (!element) return;
    const controller = new AbortController();
    const load = async () => {
      try {
        const detail = await req<TargetItem>('GET', `/targets/${enc(target.id)}`, undefined, controller.signal);
        if (!controller.signal.aborted) {
          setDocumentState({ key: detailKey, filled: new Set(selection(detail).filter(row => row.ready).map(row => row.kind)) });
        }
      } catch {
        // 마감과 자소서 진행은 목록 응답으로 계속 볼 수 있어요.
      }
    };
    if (typeof IntersectionObserver === 'undefined') {
      void load();
      return () => controller.abort();
    }
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      void load();
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      controller.abort();
    };
  }, [target.id, detailKey]);

  useEffect(() => {
    if (!actionsOpen) return;
    const closeOnOutside = (event: PointerEvent) => {
      const disclosure = actions.current;
      if (disclosure?.open && !disclosure.contains(event.target as Node)) disclosure.open = false;
    };
    document.addEventListener('pointerdown', closeOnOutside);
    return () => document.removeEventListener('pointerdown', closeOnOutside);
  }, [actionsOpen]);

  const closeActions = () => {
    if (actions.current) actions.current.open = false;
    summaryButton.current?.focus();
  };
  const archived = isArchivedTarget(target);
  const monogram = companyMonogram(target.company);
  const deadline = applicationDeadline(target);
  const progress = applicationProgress(target);
  const coverSummary = target.cover_summary;
  const hasCoverText = coverSummary
    ? coverSummary.done + coverSummary.writing + coverSummary.over > 0
    : Boolean(target.cover_progress?.some(({ status }) => ['done', 'writing', 'over'].includes(status)));
  const filled = documentState?.key === detailKey ? documentState.filled : undefined;
  const result = target.result;
  const stage = guidedStepOf(target);
  const decision = decisionOf(target);
  const fit = requirementFit(target);
  const revenue = target.intel_metrics?.revenue_label;
  const working = deleting ? '삭제 중' : archiving ? '옮기는 중' : deciding ? '결정 저장 중' : '';
  const busy = anyOpening || Boolean(working);
  const cellClass = featured ? 'app-feature-value' : 'app-row-value';
  const level = (
    <span className={cellClass} data-field="level">
      <span className="app-field-name">구분</span>
      {applicationLevelLabel(target.application_level)}
    </span>
  );
  const due = (
    <span className={cellClass} data-field="deadline">
      <span className="app-field-name">마감</span>
      <span className="app-deadline-pill" data-tone={archived ? undefined : deadline.tone}>{deadline.label}</span>
      {deadline.date && <span className="app-deadline-date">{deadline.date}</span>}
    </span>
  );
  const status = (
    <span className={cellClass} data-field="progress">
      <span className="app-field-name">진행</span>
      {working && <Activity live={false} label={working} />}
      <span className="app-stage-line">
        {!archived && <span className="app-stage" data-step={stage}>{stageLabels[stage]}</span>}
        <span className="app-progress" data-tone={progress.tone}>{progress.label}</span>
      </span>
      {(decision || fit || revenue) && (
        <span className="app-signals">
          {decision && <EiBadge tone={decisionTones[decision]}>{decisionLabels[decision]}</EiBadge>}
          {fit ? <span className="app-metric">요건 {fit.met}/{fit.total}</span> : revenue && <span className="app-metric">매출 {revenue}</span>}
        </span>
      )}
      <span className="app-doc-progress">
        {DOCUMENTS.map(([kind, title]) => {
          const present = filled ? filled.has(kind) : kind === 'cover' ? hasCoverText : undefined;
          const label = present === true ? '작성한 본문이 있어요' : present === false ? '비어 있어요' : '내용 확인 전';
          return (
            <span key={kind} className="app-doc-pill" data-present={present} title={label}>
              {title}
              <span className="app-sr-only"> · {label}</span>
            </span>
          );
        })}
      </span>
    </span>
  );
  const identity = (
    <span className="app-identity">
      <span className="app-monogram" aria-hidden="true">
        {monogram || <Building2 size={featured ? 30 : 19} />}
      </span>
      <span className="app-identity-text">
        <strong>{target.company || '회사명 미입력'}</strong>
        <span>{target.role || '직무 미입력'}</span>
      </span>
    </span>
  );

  return (
    <li ref={card} className={featured ? 'app-feature lift' : 'app-row lift'}>
      {featured ? (
        <>
          <p className="app-feature-caption">최근 편집한 지원서</p>
          {identity}
          <div className="app-feature-meta">{level}{due}{status}</div>
          <button
            type="button"
            className="app-button app-primary app-feature-action press"
            ref={openButtonRef}
            disabled={busy}
            aria-busy={opening}
            onClick={() => onOpen(target.id)}
          >
            {opening ? <Activity variant="button" label="여는 중" /> : '이어서 하기'}
            <span className="app-sr-only"> · {target.company}</span>
            {!opening && <ArrowRight size={16} aria-hidden="true" />}
          </button>
        </>
      ) : (
        <button
          type="button"
          className="app-row-main press"
          ref={openButtonRef}
          disabled={busy}
          aria-busy={opening}
          onClick={() => onOpen(target.id)}
        >
          {identity}{level}{due}{status}
          {opening ? <span className="app-row-arrow"><Activity variant="icon" label="" /><span className="app-sr-only">여는 중</span></span> : <ArrowRight className="app-row-arrow" size={16} aria-hidden="true" />}
        </button>
      )}

      <details
        className="app-actions"
        ref={actions}
        onToggle={event => setActionsOpen(event.currentTarget.open)}
        onBlur={event => {
          if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
        }}
        onKeyDown={event => {
          if (event.key !== 'Escape' || !event.currentTarget.open) return;
          event.preventDefault();
          event.stopPropagation();
          closeActions();
        }}
      >
        <summary ref={summaryButton} aria-label={`${target.company} ${working || '더보기'}`} aria-busy={Boolean(working)} title={working || '더보기'}>
          {working ? <Activity variant="icon" label="" /> : <Ellipsis size={19} aria-hidden="true" />}
        </summary>
        <div className="app-actions-panel">
          {(result?.result || result?.interview_date) && (
            <p className="app-actions-result">
              {result.result && <span>지원 결과 · {result.result}</span>}
              {result.interview_date && <span>면접 · {result.interview_date}</span>}
            </p>
          )}
          <button type="button" disabled={busy} onClick={() => { closeActions(); onOpen(target.id, 'dashboard'); }}>
            <Building2 size={16} aria-hidden="true" /> 기업조사 열기
          </button>
          <button type="button" disabled={busy} onClick={() => { closeActions(); onOpen(target.id, 'write'); }}>
            <PenLine size={16} aria-hidden="true" /> 서류 쓰기 열기
          </button>
          {/^(https?):\/\//i.test(target.url) && (
            <button type="button" onClick={() => { closeActions(); onCopyUrl(target.url); }}>
              <Copy size={16} aria-hidden="true" /> 공고 주소 복사
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => { closeActions(); onArchiveToggle(target, !archived); }}>
            {archived ? <ArchiveRestore size={16} aria-hidden="true" /> : <Archive size={16} aria-hidden="true" />}
            {archived ? '보관함에서 꺼내기' : '지원 완료로 보관'}
          </button>
          <button type="button" className="app-danger" disabled={busy} onClick={() => { closeActions(); onDelete(target); }}>
            <Trash2 size={16} aria-hidden="true" /> 지원서 삭제
          </button>
        </div>
      </details>
    </li>
  );
}
