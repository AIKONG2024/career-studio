import { Activity } from '../../motion/Activity';
// 자소서 작성실의 문항 줄과 원고 한 장(CoverPane). 상태와 처리 함수는 TargetWriteView 가 갖고 있어요.
// 스타일 · 구성 · 대화 · 점검은 오른쪽 패널(CoverInspector)에 두고, 원고 위에는 쌓지 않아요.
import React, { useLayoutEffect, useState } from 'react';
import { AlertTriangle, Check, ChevronDown, Edit3, Plus, Sparkles, Trash2, X } from 'lucide-react';
import { useDraftComparison } from '../../useDraftComparison';
import { ConflictBanner } from '../../ConflictBanner';
import { CoverOrderButtons } from '../../CoverOrderButtons';
import { confirmAndFlushBeforeLeave, formatSaveError, type SaveStatus } from '../../../utils/saveGuard';
import { api } from '../../../api';
import { AppSheetButton } from '../../AppSheetModal';
import { checkPostedLimits, countByRule, countUnit, formatCharLimitSummary, toCountRule } from '../../../utils/charCount';
import { ProposalUndoBanner } from '../../ProposalUndoBanner';
import { isBlankCoverTitle } from '../../../utils/companyPoints';
import { isImeComposing } from '../../../utils/chatInputGuard';
import { ProposalModelTag } from '../../ProposalModelTag';
import { AB_REASON_TAGS, type DocTab } from '../../write/constants';
import { NumberCheckBadge } from '../../NumberCheckBadge';
import { MeaningNotes } from '../../MeaningNotes';
import { DraftChecksPanel } from '../../DraftChecksPanel';
import { DraftDiffView } from '../../DraftDiffView';
import { LiveMorphText } from '../../LiveMorphText';
import { sentencesInRange, type PickedSentence } from '../../write/pure';
import type { SendAI } from '../sendOpts';
import { editParts, type PendingDraft } from '../pendingDraft';
import { draftNotice, toneGaps } from '../../reference/pairPages';
import type { OutputItem, SourceItem, TargetItem } from '../../../types';
import { CoverLimitNotice } from '../../CoverLimitNotice';
import { CoverCharCounter, type CoverCountRule } from '../../CoverCharCounter';
import { InterviewNotes } from '../../InterviewNotes';
import { ProseGaugeNote } from './ProseGaugeNote';
import { NewCardJumpButton } from '../../NewCardJumpButton';
import { SourceQuickCheckModal } from '../../SourceQuickCheckModal';
import { SelectionToolbar, type RewriteKind } from './SelectionToolbar';
import type { NumberCheckReport, PendingProposalItem } from '../../../types_proposals';
import type { StyleCheckResult } from '../../../types_style_types';
import type { CoverPlanData, DraftChecksResult, PlanChange } from '../../../types_decisions';
import type { SimilarityReport } from '../types';

const changeLabels = { claim: '핵심 메시지', scene: '강조할 장면', link: '회사·직무 연결', leave_out: '뺄 내용', correction: '사실 정정' };

export function PlanChanges({ rows, selected, plan, busy, toggle }: {
  rows: PlanChange[]; selected: number[]; plan: CoverPlanData | null; busy: boolean; toggle: (i: number) => void;
}) {
  return <fieldset className="ci-revision-review" disabled={busy}>
    <legend>이번 문항에 함께 반영할 내용</legend>
    {rows.map(({ field, text, index }, i) => {
      const old = field === 'paragraph' ? plan?.paragraph_notes?.find(n => n.index === index)?.text
        : field === 'correction' || field === 'leave_out' ? '' : plan?.[field];
      return <label key={i}>
        <input type="checkbox" checked={selected.includes(i)} onChange={() => toggle(i)} />
        <span><strong>{field === 'paragraph' ? index + '문단' : changeLabels[field]}</strong>
          {old && <del>{old}</del>}
          <span>{text}</span></span>
      </label>;
    })}
    <small>선택한 내용은 다음 초안에도 써요. 경험 카드 원본은 그대로예요.</small>
  </fieldset>;
}

function rolesWithChanges(line: string, changed?: number[]) {
  if (!line || !Array.isArray(changed) || !changed.length) return line || '없음';
  return line.split(' → ').map((role, i) => <span key={i}>
    {i > 0 && ' → '}{changed.includes(i + 1) ? <mark>{role}</mark> : role}
  </span>);
}

export function DraftStructure({ report }: { report: NonNullable<PendingDraft['referenceCheck']> }) {
  const changes = report.lines.reduce((count, row) => count + (row.changed_steps?.length || 0), 0);
  return <details className="cs-structure">
    <summary>참고 글과 전개 비교 · {report.actual}문단
      {report.issues.length ? ' · 확인할 곳 ' + report.issues.length + '개' : changes ? ' · 역할이 다른 문장 ' + changes + '개' : ''}
    </summary>
    <p>각 문단이 같은 질문에 내 근거로 답했는지 확인하세요. {changes > 0 && '다르게 읽힌 부분은 밑줄로 표시했어요. '}문장 역할과 말투는 이 기기에서 추정해요. 표현이 달라지면 놓칠 수 있어요.</p>
    {report.revised && <p>고른 구성과 대조해 다시 쓴 두 번째 초안이에요.</p>}
    {report.issues.map((issue, i) => <p key={i} className="cs-structure-note">{issue}</p>)}
    <ol>
      {report.lines.map(row => {
        const gaps = toneGaps(row.tone_differences);
        return <li key={row.index}>
          <b>{row.index}문단{row.shared_question || row.purpose ? ' · ' + (row.shared_question || row.purpose) : ''}</b>
          {row.move && <p>합격 글이 답한 방식 · {row.move}</p>}
          {row.bridge && <p>앞 문단과 연결 · {row.bridge}</p>}
          {row.transfer && <p>이 질문을 뒷받침할 근거가 내 기록에서 뚜렷하지 않아요.</p>}
          {row.question_drift && <p className="cs-structure-note">이 문단이 묻는 내용과 근거가 맞는지 살펴보세요.</p>}
          {!row.shared_question && (row.ai_aim || row.ai_question) && <details>
            <summary>예전 초안의 점검 기록</summary>
            {row.ai_aim && <p>합격 글 · {row.ai_aim}</p>}
            {row.ai_question && row.ai_question !== row.ai_aim && <p>초안 · {row.ai_question}</p>}
          </details>}
          {(row.intent || row.basis || row.observed_basis) && <dl>
            {row.intent && row.intent !== row.observed_intent && <><dt>문단 목적</dt><dd>{row.intent} → {row.observed_intent || '초안에서 판단하기 어려워요'}</dd></>}
            {row.basis && row.basis !== row.observed_basis && <><dt>고른 근거</dt><dd>{row.basis}</dd></>}
            {row.observed_basis && <><dt>{row.basis === row.observed_basis ? '경험 근거' : '초안과 겹친 곳'}</dt><dd>{row.observed_basis}</dd></>}
          </dl>}
          {row.index > 1 && row.transition && !row.bridge && <p>앞 문단과 연결 · {row.transition}
            {row.actual_transition && row.transition !== row.actual_transition && ' (초안은 ' + row.actual_transition + ')'}
          </p>}
          {gaps.length > 0 && <div className="cs-tone-gaps">
            <b>문장별 말투 차이</b>
            {gaps.map((gap, i) => <p key={i}>{gap}</p>)}
          </div>}
          {row.tone && <details>
            <summary>문단의 말투와 표현</summary>
            <p>합격 글 말투 · {row.tone}</p>
            {row.observed_tone && row.observed_tone !== row.tone && <p>초안 말투 · {row.observed_tone}</p>}
          </details>}
          {row.expected === row.observed && !row.changed_steps?.length
            ? <dl><dt>전개</dt><dd>{row.observed}</dd></dl>
            : <dl><dt>예정</dt><dd>{rolesWithChanges(row.expected, row.changed_steps)}</dd>
              <dt>초안</dt><dd>{rolesWithChanges(row.observed, row.changed_steps)}</dd></dl>}
        </li>;
      })}
    </ol>
  </details>;
}

interface Props {
  docConflict: { outputId: string; kind: OutputItem['kind']; current: OutputItem; } | null;
  docTab: DocTab;
  activeOutput: OutputItem | null;
  formatOutputForCopy: (o: OutputItem | null) => string;
  getMyTextForConflictCopy: () => string;
  handleLoadServerDoc: () => Promise<void>;
  handleOverwriteDocWithMine: () => Promise<void>;
  saveState: SaveStatus;
  covers: OutputItem[];
  activeCover: OutputItem | null;
  setActiveCoverId: React.Dispatch<React.SetStateAction<string | null>>;
  target: TargetItem;
  focusNewCoverIdRef: React.MutableRefObject<string | null>;
  onReload: () => Promise<void>;
  onRefreshSources?: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  coverTitleRef: React.RefObject<HTMLTextAreaElement>;
  coverTitle: string;
  setCoverTitle: React.Dispatch<React.SetStateAction<string>>;
  coverTitleValRef: React.MutableRefObject<string>;
  coverTitleDirtyRef: React.MutableRefObject<boolean>;
  saveCoverTitleNow: (silent?: boolean, idle?: boolean) => Promise<boolean>;
  coverLimit: string;
  setCoverLimit: React.Dispatch<React.SetStateAction<string>>;
  coverLimitValRef: React.MutableRefObject<string>;
  coverLimitDirtyRef: React.MutableRefObject<boolean>;
  saveCoverLimitNow: (silent?: boolean) => Promise<boolean>;
  coverCountRule: CoverCountRule;
  coverDirtyRef: React.MutableRefObject<boolean>;
  coverText: string;
  coverPlan: CoverPlanData | null;
  showAccepted: (oid: string, saved: any) => void;
  streaming: boolean;
  /** 1단계 기업조사를 마치기 전. 직접 쓰기는 되고 AI에게 고쳐 달라는 단추만 잠근다 */
  researchLocked: boolean;
  citedIds: string[];
  sendAI: SendAI;
  handleOpenNumberSource: (sourceTitle: string, shownNumber?: string | undefined, sourceId?: string) => void;
  compareCardWrapRef: React.RefObject<HTMLDivElement>;
  pendingCompareProposal: PendingProposalItem | null;
  limit: number;
  handleChooseCompare: (slot: "a" | "b", editedText?: string | undefined) => Promise<boolean>;
  handleDiscardCompare: () => Promise<void>;
  pendingAb: { note: string; usedSources?: string[] | undefined; usedPoints?: string[] | undefined; messageId?: string | undefined; proposalId?: string | undefined; scopeKey?: string | undefined; agent?: string | undefined; model?: string | undefined; variantA: { style_label: string; summary: string; text: string; similarity?: SimilarityReport | undefined; styleCheck?: StyleCheckResult | undefined; decisionChecks?: DraftChecksResult | undefined; interviewNotes?: unknown; }; variantB: { style_label: string; summary: string; text: string; similarity?: SimilarityReport | undefined; styleCheck?: StyleCheckResult | undefined; decisionChecks?: DraftChecksResult | undefined; interviewNotes?: unknown; }; } | null;
  discardAb: () => Promise<void>;
  abReason: string;
  setAbReason: React.Dispatch<React.SetStateAction<string>>;
  abEditingSide: "a" | "b" | null;
  abEditText: string;
  abNumbers: { a: NumberCheckReport | null; b: NumberCheckReport | null; };
  setAbEditText: React.Dispatch<React.SetStateAction<string>>;
  chooseAbVariant: (choice: "a" | "b", editedText?: string | undefined) => Promise<boolean>;
  cancelCoverOrAbEditing: () => void;
  setAbEditingSide: React.Dispatch<React.SetStateAction<"a" | "b" | null>>;
  pendingProposal: PendingDraft | null;
  coverEditParts: string[] | null;
  draftCardWrapRef: React.RefObject<HTMLDivElement>;
  acceptEditedProposal: (changes?: number[]) => Promise<boolean>;
  acceptProposal: (changes?: number[]) => Promise<boolean>;
  setCoverEditParts: React.Dispatch<React.SetStateAction<string[] | null>>;
  discardProposal: () => Promise<void>;
  coverProposalNumbers: NumberCheckReport | null;
  draftReview?: React.ReactNode;
  variantReview?: React.ReactNode;
  draftNotes?: string[];
  coverNumberMessage?: string;
  abNumberMessage?: string;
  variantNotes?: string[];
  docNumberCheck: NumberCheckReport | null;
  coverBodyRef: React.RefObject<HTMLTextAreaElement>;
  handleCoverTextChange: (nextVal: string) => void;
  flushCoverSave: (overrideText?: string | undefined, opts?: { silent?: boolean | undefined; } | undefined) => Promise<boolean>;
  serverDown: boolean;
  saveErrorHint: string;
  flushAllWriteSaves: (silent?: boolean) => Promise<boolean>;
  handleCoverCountRuleChange: (nextRule: CoverCountRule, nextLimit?: number, pastedTitle?: string) => Promise<void>;
  rightJumpTarget: { label: string; kind: "plan" | "draft" | "compare"; } | null;
  scrollTargetCardIntoView: (kind: "plan" | "draft" | "compare") => void;
  quickCheckSource: { title: string; shownNumber?: string | undefined; sourceId?: string | undefined; } | null;
  quickCheckMatchedSource: SourceItem | null;
  setQuickCheckSource: React.Dispatch<React.SetStateAction<{ title: string; shownNumber?: string | undefined; sourceId?: string | undefined; } | null>>;
  setLocalSourceOverrides: React.Dispatch<React.SetStateAction<Record<string, SourceItem>>>;
  setNumberRecheckTick: React.Dispatch<React.SetStateAction<number>>;
  /** 적용한 합격 스타일의 이름(회사 · 직무). 아직 읽지 못했으면 빈 글 */
  styleName: string;
  openStyle: () => void;
  openChecks: () => void;
  openSource: (sourceId: string) => void;
  askForSources: () => void;
  talkAbout: (sentences: string[]) => void;
  overlapFound: boolean;
}

export const CoverPane: React.FC<Props> = ({
  docConflict, docTab, activeOutput, formatOutputForCopy, getMyTextForConflictCopy, handleLoadServerDoc,
  handleOverwriteDocWithMine, saveState, covers, activeCover, setActiveCoverId, target, focusNewCoverIdRef, onReload, onRefreshSources,
  onNotify, coverTitleRef, coverTitle, setCoverTitle, coverTitleValRef, coverTitleDirtyRef, saveCoverTitleNow, coverLimit,
  setCoverLimit, coverLimitValRef, coverLimitDirtyRef, saveCoverLimitNow, coverCountRule, coverDirtyRef, coverText, coverPlan,
  showAccepted, streaming, researchLocked, citedIds, sendAI, handleOpenNumberSource, compareCardWrapRef,
  pendingCompareProposal, limit, handleChooseCompare, handleDiscardCompare, pendingAb, discardAb, abReason, setAbReason,
  abEditingSide, abEditText, abNumbers, setAbEditText, chooseAbVariant, cancelCoverOrAbEditing, setAbEditingSide,
  pendingProposal, coverEditParts, draftCardWrapRef, acceptEditedProposal, acceptProposal, setCoverEditParts, discardProposal,
  coverProposalNumbers, draftReview, variantReview, draftNotes, coverNumberMessage, abNumberMessage, variantNotes,
  docNumberCheck, coverBodyRef, handleCoverTextChange, flushCoverSave, serverDown, saveErrorHint, flushAllWriteSaves,
  handleCoverCountRuleChange, rightJumpTarget, scrollTargetCardIntoView, quickCheckSource, quickCheckMatchedSource,
  setQuickCheckSource, setLocalSourceOverrides, setNumberRecheckTick, styleName, openStyle, openChecks, openSource,
  askForSources, talkAbout, overlapFound,
}) => {
  const rail = React.useRef<HTMLDivElement>(null);
  const [appliedLimit, setAppliedLimit] = useState<{
    id: string; title: string; before: number; beforeRule: CoverCountRule; after: number; afterRule: CoverCountRule;
  } | null>(null);
  const usePosted = (rule: CoverCountRule, max: number, pastedTitle?: string) => {
    if (!activeCover || streaming || serverDown || docConflict) return;
    setAppliedLimit({ id: activeCover.id, title: pastedTitle ?? coverTitle, before: limit, beforeRule: coverCountRule, after: max, afterRule: rule });
    void handleCoverCountRuleChange(rule, max, pastedTitle);
  };
  const undoLimit = appliedLimit && appliedLimit.id === activeCover?.id && appliedLimit.title === coverTitle
    && appliedLimit.after === limit && appliedLimit.afterRule === coverCountRule ? () => {
      void handleCoverCountRuleChange(appliedLimit.beforeRule, appliedLimit.before);
      setAppliedLimit(null);
    } : undefined;
  React.useEffect(() => { setAppliedLimit(null); }, [activeCover?.id]);
  useLayoutEffect(() => {
    // 좁은 화면에서는 문항 줄이 옆으로 밀린다. 지금 문항이 잘리지 않게 줄만 옮긴다.
    const row = rail.current, active = row?.querySelector('button[aria-current=true]');
    if (!row || !active) return;
    const r = row.getBoundingClientRect(), q = active.getBoundingClientRect();
    if (q.right > r.right) row.scrollLeft += q.right - r.right;
    if (q.left < r.left) row.scrollLeft -= r.left - q.left;
  }, [activeCover?.id, covers.length, docTab]);
  useLayoutEffect(() => {
    // 고른 문항의 바탕이 단추 사이를 미끄러지게 자리를 잰다. 줄이 다시 나뉘거나 글자 수가 바뀌어도 따라간다.
    const row = rail.current, active = row?.querySelector<HTMLElement>('button[aria-current=true]');
    if (!row || !active || typeof ResizeObserver !== 'function') return;
    const place = () => {
      if (!active.offsetWidth) return;
      const put = (name: string, px: number) => row.style.setProperty(name, `${px}px`);
      put('--pill-x', active.offsetLeft); put('--pill-y', active.offsetTop);
      put('--pill-w', active.offsetWidth); put('--pill-h', active.offsetHeight);
      row.dataset.pill = '';
    };
    place();
    const watch = new ResizeObserver(place);
    for (const el of [row, ...row.querySelectorAll('button')]) watch.observe(el);
    return () => watch.disconnect();
  }, [activeCover?.id, covers, docTab]);
  useLayoutEffect(() => {
    if (window.CSS?.supports?.('field-sizing', 'content')) return;
    for (const el of [coverTitleRef.current, coverBodyRef.current]) {
      if (!el) continue;
      el.style.height = 'auto';
      el.style.height = `${el.scrollHeight + 2}px`;
    }
  }, [coverTitle, coverText, activeCover?.id]);

  // 본문에서 고른 문장: 있으면 그 위에 고치기 도구가 떠요
  const [picked, setPicked] = useState<{ key: string; at: string; sentences: PickedSentence[] }>({ key: '', at: '', sentences: [] });
  const [composing, setComposing] = useState(false);
  const [editing, setEditing] = useState(false);
  const pickKey = `${activeCover?.id || ''}\n${coverText}`;
  const pickedSentences = picked.key === pickKey ? picked.sentences : [];
  const dropPick = () => setPicked((prev) => (prev.sentences.length ? { key: '', at: '', sentences: [] } : prev));
  const rewritePicked = async (kind: RewriteKind) => {
    if (researchLocked) { onNotify('1단계 기업조사를 마치면 고른 문장을 AI와 다듬을 수 있어요.', true); return; }
    if (kind === 'concrete' && citedIds.length === 0) { askForSources(); return; }
    const chosen = picked;
    const n = pickedSentences.length;
    const ask = kind === 'natural'
      ? `없는 사실은 지어내지 말고, 아래 고른 문장 ${n}개만 사람이 직접 쓴 자소서처럼 자연스럽게 고쳐 줘:`
      : kind === 'concrete'
      ? `아래 고른 문장 ${n}개만 더 구체적으로 고쳐 줘. 고른 내 경험에 적혀 있는 확인된 사실만 쓰고, 기록에 없는 사실과 숫자는 넣지 마. 더할 내용이 없으면 문장을 그대로 둬:`
      : `아래 고른 문장 ${n}개만 더 짧고 간결하게 고쳐 줘. 숫자와 사실은 하나도 빼거나 바꾸지 마:`;
    const lines = pickedSentences.map((st, i) => `${i + 1}) "${st.text}"`).join('\n');
    dropPick();
    const sent = await sendAI(`${ask}\n${lines}`, {
      rewriteSentences: pickedSentences.map((st) => st.text), rewriteAt: pickedSentences.map((st) => st.at),
    });
    if (!sent) setPicked(chosen); // 보내지 않았으면 고른 것을 그대로 둬요
  };
  const varied = useDraftComparison(
    pendingAb?.proposalId, pendingAb?.variantA.text, pendingAb?.variantB.text, !!abEditingSide,
  );

  const [unchecked, setUnchecked] = useState<{ id?: string; rows: number[] }>({ rows: [] });
  const excluded = unchecked.id === pendingProposal?.proposalId ? unchecked.rows : [];
  const rows = pendingProposal?.planChanges || [];
  const include = rows.map((_, i) => i).filter(i => !excluded.includes(i));
  const changes = include.length ? include : undefined;
  const textCount = countByRule(coverText, coverCountRule);
  const flagged = docNumberCheck?.total_flagged || 0;
  const styled = Boolean(activeCover?.content.reference_pick);
  const oldPair = pendingCompareProposal?.data?.slots;
  const coverScope = activeCover?.id || target.id;
  const actionLocks = React.useRef(new Map<string, { group: 'question' | 'draft'; label: string }>());
  const [, showActions] = useState(0);
  const activeAction = actionLocks.current.get(coverScope);
  const runCoverAction = async (group: 'question' | 'draft', label: string, work: () => Promise<unknown>) => {
    if (actionLocks.current.has(coverScope)) return;
    actionLocks.current.set(coverScope, { group, label });
    showActions(n => n + 1);
    try { await work(); }
    finally {
      actionLocks.current.delete(coverScope);
      showActions(n => n + 1);
    }
  };
  const draftActivity = activeAction?.group === 'draft' ? activeAction.label : '';
  const goTo = async (id: string) => {
    if (activeCover?.id === id || !(await confirmAndFlushBeforeLeave())) return;
    setActiveCoverId(id);
  };
  const addQuestion = async () => {
    if (!(await confirmAndFlushBeforeLeave())) return;
    try {
      const created = await api.createOutput(target.id, { kind: 'cover', title: '', limit_chars: null, content: { text: '' } });
      focusNewCoverIdRef.current = created.id;
      await onReload();
      setActiveCoverId(created.id);
    } catch (e) {
      focusNewCoverIdRef.current = null;
      onNotify(formatSaveError(e, '새 문항을 추가하지 못했어요.'), true);
    }
  };
  const removeQuestion = async () => {
    if (!activeCover || !(await confirmAndFlushBeforeLeave()) || !window.confirm('이 문항을 휴지통으로 보낼까요?')) return;
    try {
      await api.deleteOutput(activeCover.id);
      coverDirtyRef.current = false;
      coverTitleDirtyRef.current = false;
      coverLimitDirtyRef.current = false;
      await onReload();
      setActiveCoverId(null);
    } catch (e) {
      onNotify(formatSaveError(e, '문항을 삭제하지 못했어요.'), true);
    }
  };

  return (
  <>
        {docConflict && docTab !== 'cover' && docConflict.outputId === activeOutput?.id && (
          <div style={{ padding: '0 20px' }}>
            <ConflictBanner
              serverUpdatedAt={docConflict.current.updated_at}
              serverPreview={formatOutputForCopy(docConflict.current)}
              getMyTextToCopy={getMyTextForConflictCopy}
              onLoadServer={handleLoadServerDoc}
              onOverwriteMine={handleOverwriteDocWithMine}
              busy={saveState === 'saving'}
            />
          </div>
        )}
        {docTab === 'cover' && (
          <div className="cover-bench">
            <nav className="cover-rail" aria-label="작성할 문항">
              <div className="cover-rail-list scroll-edge" ref={rail}>
                {covers.map((c, idx) => {
                  const here = activeCover?.id === c.id;
                  const title = (here ? coverTitle : c.title || '').trim();
                  const rule = here ? coverCountRule : toCountRule(c.count_rule);
                  const count = here ? textCount : countByRule(String(c.content?.text || ''), rule);
                  const max = here ? limit : Number(c.limit_chars) || 0;
                  return (
                    <button key={c.id} type="button" className="cover-rail-item" aria-current={here} title={title || undefined} onClick={() => void goTo(c.id)}>
                      <b>문항 {idx + 1}</b>
                      <span>{isBlankCoverTitle(title) ? '제목 없음' : title}</span>
                      <small data-over={max > 0 && count > max}>{count ? (max ? `${count} / ${max}` : `${count}${countUnit(rule)}`) : '비어 있음'}</small>
                      <i aria-hidden="true"><i style={{ transform: `scaleX(${max > 0 ? Math.min(1, count / max) : 0})` }} /></i>
                    </button>
                  );
                })}
              </div>
              <div className="cover-rail-tools">
                <button type="button" className="cover-rail-tool" aria-busy={activeAction?.group === 'question'} disabled={!!activeAction}
                  onClick={() => void runCoverAction('question', '문항 추가 중', addQuestion)}>
                  {activeAction?.group === 'question' && activeAction?.label === '문항 추가 중'
                    ? <Activity variant="button" label="문항 추가 중" /> : <><Plus size={14} aria-hidden="true" /> 문항 추가</>}
                </button>
                <span className="cover-rail-sheet" title="전체 한눈에 보기">
                  <AppSheetButton
                    targetId={target.id}
                    watchKey={covers.map((c) => `${c.id}:${c.updated_at}`).join('|')}
                    onBeforeOpen={() => confirmAndFlushBeforeLeave()}
                    onSelectQuestion={(oid) => void goTo(oid)}
                    onNotify={onNotify}
                  />
                </span>
                {covers.length > 1 && activeCover && <details key={activeCover.id} className="cover-rail-order"
                  onBlur={e => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget as Node)) e.currentTarget.open = false; }}
                  onKeyDown={e => { if (e.key === 'Escape') { e.currentTarget.open = false; e.currentTarget.querySelector('summary')?.focus(); } }}>
                  <summary className="cover-rail-tool" aria-label="문항 순서와 삭제">순서·삭제 <ChevronDown size={14} aria-hidden="true" /></summary>
                  <div>
                    <CoverOrderButtons targetId={target.id} coverIds={covers.map((c) => c.id)} activeId={activeCover.id} onReload={onReload} onNotify={onNotify} />
                    <button type="button" className="cover-rail-tool is-delete" aria-busy={activeAction?.group === 'question'} disabled={!!activeAction || streaming}
                      onClick={() => void runCoverAction('question', '문항 삭제 중', removeQuestion)}>
                      {activeAction?.group === 'question' && activeAction?.label === '문항 삭제 중'
                        ? <Activity variant="button" label="문항 삭제 중" /> : <><Trash2 size={14} aria-hidden="true" /> 문항 삭제</>}
                    </button>
                  </div>
                </details>}
              </div>
            </nav>

            {activeCover && (
              <article className="write-paper cover-leaf">
                <header className="cs-head">
                  <label htmlFor="cover-question-title" className="fix3b-sr-only">문항 제목</label>
                  <textarea
                    id="cover-question-title"
                    ref={coverTitleRef}
                    className="display-title cover-question-title"
                    rows={1}
                    placeholder="공고에 나온 질문을 붙여 넣으세요."
                    value={coverTitle}
                    onChange={(e) => {
                      setCoverTitle(e.target.value);
                      coverTitleValRef.current = e.target.value;
                      coverTitleDirtyRef.current = true;
                      setAppliedLimit(null);
                      if (isBlankCoverTitle(coverTitle) && (e.nativeEvent as InputEvent).inputType === 'insertFromPaste') {
                        const fresh = checkPostedLimits(e.target.value, limit, coverCountRule);
                        if (fresh.auto) usePosted(fresh.rule, fresh.maximum, e.target.value);
                      }
                    }}
                    onBlur={() => {
                      void saveCoverTitleNow(false);
                    }}
                    aria-label="자소서 문항 제목"
                  />
                  <div className="cs-meta">
                    <span className="cs-limit">
                      <label htmlFor="cover-max">최대</label>
                      <input id="cover-max" min={1} placeholder="미정" type="number" value={coverLimit}
                        onChange={(e) => {
                          setAppliedLimit(null);
                          setCoverLimit(e.target.value);
                          coverLimitValRef.current = e.target.value;
                          coverLimitDirtyRef.current = true;
                        }}
                        onBlur={() => {
                          void saveCoverLimitNow(false);
                        }}
                        aria-label="문항 글자 수 상한"
                      />
                      {countUnit(coverCountRule)}
                    </span>
                    <span className="cs-rule" role="group" aria-label="글자 수 세는 기준">
                      {(['공백 포함', '공백 제외', '바이트'] as CoverCountRule[]).map((rule) => (
                        <button key={rule} type="button" aria-pressed={coverCountRule === rule} disabled={streaming}
                          onClick={() => {
                            if (coverCountRule === rule) return;
                            setAppliedLimit(null);
                            void handleCoverCountRuleChange(rule);
                          }}>{rule}</button>
                      ))}
                    </span>
                    {(target.ai_notice?.length || 0) > 0 && (
                      <button type="button" className="cs-chip is-alert" onClick={openChecks}><AlertTriangle size={13} aria-hidden="true" /> 공고의 AI 사용 안내</button>
                    )}
                    <button type="button" className={`cs-style${styled ? ' is-on' : ''}`} onClick={openStyle}>
                      {styled ? <><i aria-hidden="true" /><span>{styleName ? `${styleName} · 참고 글 바꾸기` : '합격 글 바꾸기'}</span></> : '추천 합격 스타일 선택하기'}
                    </button>
                  </div>
                  <CoverLimitNotice content={activeCover.content} limit={limit} countRule={coverCountRule}
                    question={coverTitle} onApply={usePosted} onUndo={undoLimit}
                    disabled={streaming || serverDown || !!docConflict} />
                </header>

                <ProposalUndoBanner
                  scopeKey={`target:${target.id}:${activeCover.id}`}
                  queueKey={`output:${activeCover.id}`}
                  watchKey={activeCover.updated_at || ''}
                  localDraftKey={JSON.stringify([
                    coverTitle,
                    coverLimit,
                    coverCountRule,
                    coverText,
                    citedIds,
                    activeCover.content?.lead_source_id || '',
                    activeCover.content?.reference_pick || '',
                    coverPlan || null,
                  ])}
                  onUndone={async (res) => {
                    showAccepted(activeCover.id, res.result);
                    await onReload();
                  }}
                  onNotify={onNotify}
                />

                {draftActivity && <Activity label={draftActivity} />}

                {/* 예전 화면에서 부탁한 견주기 초안. 새로 만들지는 않지만 와 있는 글은 읽고 받거나 버릴 수 있게 둔다 */}
                {pendingCompareProposal && (
                  <div ref={compareCardWrapRef} className="diff-preview cs-old-pair">
                    <div className="compose-draft-head">
                      <span><strong><Sparkles size={15} aria-hidden="true" /> AI 초안</strong> 전에 부탁한 초안 두 개가 남아 있어요.</span>
                      <button type="button" className="btn sm compose-quiet" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '비교 초안 버리는 중', handleDiscardCompare)}><X size={12} /> 버리기</button>
                    </div>
                    {(['a', 'b'] as const).map((slot) => typeof oldPair?.[slot]?.text === 'string' && (
                      <details key={slot} className="cs-draft-more">
                        <summary>초안 {slot === 'a' ? '1' : '2'} 읽기</summary>
                        <div className="compose-prose">{oldPair[slot].text}</div>
                        <div className="compose-draft-decisions">
                          <button type="button" className="btn sm solid" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '고른 초안 저장 중', () => handleChooseCompare(slot))}><Check size={12} /> 이 초안 받기</button>
                        </div>
                      </details>
                    ))}
                  </div>
                )}

                {/* A/B 비교 선택 카드 */}
                {pendingAb && (
                  <div className="diff-preview">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 'max(12px, 0.82rem)', fontWeight: 700, color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span className="pill pill-accent">AI 초안</span>
                        <Sparkles size={13} aria-hidden="true" /> {pendingAb.note || '같은 재료로 두 초안 (A/B 비교)'} — 받기 전에는 저장되지 않아요
                        <ProposalModelTag agent={pendingAb.agent} model={pendingAb.model} />
                      </span>
                      <button type="button" className="btn sm" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '비교 초안 버리는 중', discardAb)}>
                        <X size={11} /> 버리기
                      </button>
                    </div>
                    <MeaningNotes notes={variantNotes} />
                    {variantReview}
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, alignItems: 'center', fontSize: 'max(12px, 0.8rem)' }}>
                      <span style={{ color: 'var(--mute)', fontWeight: 700 }}>이 글을 고른 이유 (선택)</span>
                      {AB_REASON_TAGS.map((rt) => (
                        <button
                          key={rt}
                          type="button"
                          className="chip"
                          style={{
                            fontSize: 'max(12px, 0.8rem)',
                            padding: '2px 7px',
                            borderColor: abReason === rt ? 'var(--accent)' : undefined,
                            background: abReason === rt ? 'var(--accent-soft)' : undefined,
                            color: abReason === rt ? 'var(--accent)' : undefined,
                            fontWeight: abReason === rt ? 700 : undefined,
                          }}
                          onClick={() => setAbReason(rt)}
                        >
                          {rt}
                        </button>
                      ))}
                    </div>
                    {varied.controls}
                    <div className="ab-grid">
                      {(['a', 'b'] as const).map((side) => {
                        const v = side === 'a' ? pendingAb.variantA : pendingAb.variantB;
                        const isEditingThis = abEditingSide === side;
                        const sideText = isEditingThis ? abEditText : v.text;
                        const sideLen = countByRule(sideText, coverCountRule);
                        const sideLim = formatCharLimitSummary(sideLen, limit);
                        return (
                          <div key={side} className="ab-card">
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                              <strong style={{ fontSize: 'max(12px, 0.86rem)' }}>{side === 'a' ? 'A안' : 'B안'} · {v.style_label}</strong>
                              <div style={{ display: 'flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                                <span
                                  className={`pill ${sideLim.isOver ? 'pill-warn' : ''}`}
                                  style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                                >
                                  {sideLim.isOver && <AlertTriangle size={12} aria-hidden="true" />}
                                  {limit > 0
                                    ? sideLim.isOver
                                      ? `${sideLen}/${limit}${countUnit(coverCountRule)} · ${sideLim.overBy}${countUnit(coverCountRule)} 넘음`
                                      : `${sideLen}/${limit}${countUnit(coverCountRule)} (${coverCountRule})`
                                    : `${sideLen}${countUnit(coverCountRule)} (${coverCountRule})`}
                                </span>
                              </div>
                            </div>
                            {v.summary && <div style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>{v.summary}</div>}
                            {isEditingThis && abNumberMessage && <div role="status">{abNumberMessage}</div>}
                            <NumberCheckBadge forDraft report={abNumbers[side]} compact onOpenSource={handleOpenNumberSource} />
                            {isEditingThis ? (
                              <textarea
                                className="textarea"
                                rows={8}
                                style={{ fontFamily: 'var(--font-ui)', fontSize: 'max(15px, 1rem)', lineHeight: 1.7, flex: 1 }}
                                value={abEditText}
                                onChange={(e) => setAbEditText(e.target.value)}
                                aria-label={`${side === 'a' ? 'A안' : 'B안'} 초안 고치기`}
                              />
                            ) : (
                              <div style={{ fontFamily: 'var(--font-ui)', fontSize: 'max(15px, 1rem)', lineHeight: 1.7, whiteSpace: 'pre-wrap', flex: 1 }}>
                                {varied.body(side)}
                              </div>
                            )}
                            <InterviewNotes notes={v.interviewNotes} />
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                              {isEditingThis ? (
                                <>
                                  <button type="button" className="btn sm solid" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '고친 초안 저장 중', () => chooseAbVariant(side, abEditText))}>
                                    <Check size={12} /> 고친 대로 받기
                                  </button>
                                  <button type="button" className="btn sm" onClick={cancelCoverOrAbEditing}>
                                    편집 취소
                                  </button>
                                </>
                              ) : (
                                <>
                                  <button type="button" className="btn sm solid" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '고른 초안 저장 중', () => chooseAbVariant(side))}>
                                    <Check size={12} /> {side === 'a' ? 'A안' : 'B안'} 받기
                                  </button>
                                  <button
                                    type="button"
                                    className="btn sm"
                                    onClick={() => {
                                      setAbEditText(v.text);
                                      setAbEditingSide(side);
                                    }}
                                  >
                                    <Edit3 size={12} /> 고쳐서 받기
                                  </button>
                                </>
                              )}
                            </div>
                            <ProseGaugeNote report={v.similarity} />
                            <DraftChecksPanel checks={v.decisionChecks} styleCheck={v.styleCheck} compact />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* AI 초안 카드 (받기 · 고쳐서 받기 · 버리기) */}
                {pendingProposal && (() => {
                  const propCharCount = countByRule(pendingProposal.text, coverCountRule);
                  const propLim = formatCharLimitSummary(propCharCount, limit);
                  const notice = !coverEditParts && !pendingProposal.edits && draftNotice(
                    activeCover?.content.reference_pick, activeCover?.content.reference_opening, pendingProposal.referenceCheck);
                  const { edits, noPlace } = pendingProposal; // 넣을 자리가 없으면 새 문장만 보여요
                  const delta = propCharCount - textCount;
                  const moreToRead = Boolean(pendingProposal.similarity || pendingProposal.decisionChecks || pendingProposal.styleCheck
                    || (Array.isArray(pendingProposal.interviewWatchouts) && pendingProposal.interviewWatchouts.length));
                  return (
                  <div ref={draftCardWrapRef} className="diff-preview compose-draft" key={pendingProposal.key}>
                    <div className="compose-draft-head">
                      <span>
                        <strong><Sparkles size={15} aria-hidden="true" /> AI 초안</strong>
                        {pendingProposal.note && pendingProposal.note !== '자기소개서 답변' && <span>{pendingProposal.note}</span>}
                        <ProposalModelTag agent={pendingProposal.agent} model={pendingProposal.model} />
                        {!noPlace && (
                          <span
                            className={`pill ${propLim.isOver ? 'pill-warn' : ''}`}
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                          >
                            {propLim.isOver && <AlertTriangle size={12} aria-hidden="true" />}
                            {limit > 0
                              ? propLim.isOver
                                ? `${propCharCount} / ${limit}${countUnit(coverCountRule)} · ${propLim.overBy}${countUnit(coverCountRule)} 넘었어요`
                                : `${propCharCount} / ${limit}${countUnit(coverCountRule)} (${coverCountRule})`
                              : `${propCharCount}${countUnit(coverCountRule)} (${coverCountRule})`}
                          </span>
                        )}
                        {!noPlace && textCount > 0 && delta !== 0 && (
                          <span className="cs-delta" aria-label={`지금 글보다 ${Math.abs(delta)}${countUnit(coverCountRule)} ${delta < 0 ? '짧아요' : '길어요'}`}>
                            {delta < 0 ? '−' : '+'}{Math.abs(delta)}{countUnit(coverCountRule)}</span>
                        )}
                      </span>
                      {draftReview}
                    </div>
                    {notice && <div role="status" className="cs-structure">{notice}</div>}
                    <MeaningNotes notes={draftNotes} />
                    {!noPlace && !coverEditParts && pendingProposal.referenceCheck &&
                      <DraftStructure report={pendingProposal.referenceCheck} />}
                    {!noPlace && coverNumberMessage && <div role="status">{coverNumberMessage}</div>}
                    {!noPlace && <NumberCheckBadge forDraft report={coverProposalNumbers} onOpenSource={handleOpenNumberSource} />}
                    {((pendingProposal.usedSources && pendingProposal.usedSources.length > 0) ||
                      (pendingProposal.usedPoints && pendingProposal.usedPoints.length > 0)) && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, paddingBottom: 6, borderBottom: '1px solid var(--rule)' }}>
                        {(pendingProposal.usedSources || []).map((st, i) => (
                          <span key={`s-${i}`} className="pill pill-ok">내 경험: {st}</span>
                        ))}
                        {(pendingProposal.usedPoints || []).map((pt, i) => (
                          <span key={`p-${i}`} className="pill pill-accent">기업 포인트: {pt}</span>
                        ))}
                      </div>
                    )}
                    {noPlace ? (
                      <div role="status" style={{ fontSize: 'max(12px, 0.88rem)', lineHeight: 1.6 }}>
                        고른 문장이 그사이 바뀌어서 새 문장을 넣을 자리를 찾지 못했어요. 지금 글은 그대로예요. 쓰려면 아래 문장을 복사해 붙여 넣어 주세요.
                        <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontFamily: 'var(--font-serif)' }}>
                          {(edits || []).map((e, i) => (
                            <li key={i}>{e.new}</li>
                          ))}
                        </ul>
                      </div>
                    ) : coverEditParts ? (
                      coverEditParts.map((part, i) => (
                        <React.Fragment key={i}>
                          {edits && (
                            <p style={{ margin: 0, fontSize: 'max(12px, 0.82rem)', color: 'var(--soft)' }}>
                              지금 문장: {edits[i].old}
                            </p>
                          )}
                          <textarea
                            className="textarea"
                            rows={edits ? 3 : 10}
                            autoFocus={i === 0}
                            value={part}
                            onChange={(e) => setCoverEditParts(coverEditParts.map((p, j) => (j === i ? e.target.value : p)))}
                            aria-label={edits ? `고른 문장 ${i + 1} 고쳐서 받기 편집` : 'AI 초안 고쳐서 받기 편집'}
                          />
                        </React.Fragment>
                      ))
                    ) : (
                      <DraftDiffView key={pendingProposal.key} current={coverText} proposed={pendingProposal.text}>
                      <div className="compose-prose">
                        <LiveMorphText
                          initialText={pendingProposal.baseText}
                          text={pendingProposal.text}
                          animateKey={pendingProposal.key}
                          animate={pendingProposal.animate === true}
                          speedMs={11}
                        />
                      </div>
                      </DraftDiffView>
                    )}
                    {!!rows.length && !noPlace && <PlanChanges rows={rows} selected={include} plan={coverPlan}
                      busy={!!activeAction} toggle={i => setUnchecked({ id: pendingProposal.proposalId,
                        rows: excluded.includes(i) ? excluded.filter(n => n !== i) : [...excluded, i] })} />}
                    <div className="compose-draft-decisions">
                        {noPlace ? (
                          <button type="button" className="btn sm compose-quiet" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '초안 버리는 중', discardProposal)}>
                            <X size={12} /> 버리기
                          </button>
                        ) : coverEditParts ? (
                          <>
                            <button type="button" className="btn sm solid" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '고친 초안 저장 중', () => acceptEditedProposal(changes))}>
                              <Check size={12} /> {changes ? '고친 본문과 구성 받기' : '고친 대로 받기'}
                            </button>
                            <button type="button" className="btn sm compose-quiet" onClick={cancelCoverOrAbEditing}>
                              편집 취소
                            </button>
                          </>
                        ) : (
                          <>
                            <button type="button" className="btn sm solid" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '초안 저장 중', () => acceptProposal(changes))}>
                              <Check size={12} /> {changes ? '본문과 구성 받기' : rows.length ? '본문만 받기' : '받기'}
                            </button>
                            <button
                              type="button"
                              className="btn sm"
                              onClick={() => setCoverEditParts(editParts(pendingProposal))}
                            >
                              <Edit3 size={12} /> 고쳐서 받기
                            </button>
                            <button type="button" className="btn sm compose-quiet" disabled={!!activeAction} onClick={() => void runCoverAction('draft', '초안 버리는 중', discardProposal)}>
                              <X size={12} /> 버리기
                            </button>
                          </>
                        )}
                    </div>
                    {moreToRead && <details className="cs-draft-more">
                      <summary>초안 더 살펴보기</summary>
                      <InterviewNotes notes={pendingProposal.interviewWatchouts} />
                    {!noPlace && !coverEditParts && (
                      <ProseGaugeNote
                        report={pendingProposal.similarity}
                        busy={streaming || researchLocked}
                        onRefine={() => {
                          const gaps = (pendingProposal.similarity?.gaps || []).slice(0, 3).map((g, i) => `${i + 1}) ${g}`);
                          sendAI(
                            `방금 받은 초안에서 아래의 반복이나 군더더기만 살펴주세요. ‘함께’, ‘직접’처럼 역할을 가르는 말과 부정, 계획, 사실은 그대로 두세요. 뜻이 달라진다면 고치지 마세요.\n\n${gaps.join('\n')}`
                          );
                        }}
                      />
                    )}
                      {!noPlace && <DraftChecksPanel checks={pendingProposal.decisionChecks} styleCheck={pendingProposal.styleCheck} />}
                    </details>}
                  </div>
                  );
                })()}

                <div className="cover-body-field" data-empty={!coverText.trim()}>
                  <label className="cover-field-label" htmlFor="cover-question-body" data-quiet={!pendingProposal && !pendingAb}>
                    {pendingProposal || pendingAb ? '내가 쓴 글' : '본문'}</label>
                  <textarea
                    id="cover-question-body"
                    ref={coverBodyRef}
                    className="prose-area cover-question-body"
                    aria-label="자소서 본문"
                    value={coverText}
                    placeholder={target.application_level === 'experienced' ? '어떤 문제를 맡아 무슨 판단을 내렸나요? 그 뒤 실제로 달라진 점까지 써 보세요.' : target.application_level === 'entry' ? '직접 해 본 일부터 편하게 적어 보세요. 왜 그 방법을 택했나요?' : '이 질문에 대한 내 답을 먼저 적어 보세요. 경험을 고르면 AI와 함께 다듬을 수 있어요.'}
                    onChange={(e) => handleCoverTextChange(e.target.value)}
                    onCompositionStart={() => setComposing(true)}
                    onCompositionEnd={() => setComposing(false)}
                    onFocus={() => setEditing(true)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape' && !isImeComposing(e) && pickedSentences.length) { e.stopPropagation(); dropPick(); }
                    }}
                    onSelect={(e) => {
                      const el = e.currentTarget;
                      const sentences = sentencesInRange(el.value, el.selectionStart, el.selectionEnd);
                      // 고른 것이 없을 때는 상태를 그대로 둬요(글자를 칠 때마다 화면을 한 번 더 그리지 않게)
                      setPicked((prev) =>
                        sentences.length || prev.sentences.length
                          ? { key: `${activeCover.id}\n${el.value}`, at: `${el.selectionStart}:${el.selectionEnd}`, sentences }
                          : prev
                      );
                    }}
                    onBlur={(e) => {
                      void flushCoverSave();
                      // 떠 있는 도구로 옮겨 간 때에는 고른 자리를 남겨 둬요
                      if (!(e.relatedTarget instanceof Element && e.relatedTarget.closest('.sel-bar'))) setEditing(false);
                    }}
                  />
                  <SelectionToolbar
                    editor={coverBodyRef}
                    count={pickedSentences.length}
                    selection={picked.at}
                    hidden={!editing || composing || streaming}
                    onRewrite={(kind) => void rewritePicked(kind)}
                    onTalk={() => { const lines = pickedSentences.map((st) => st.text); dropPick(); talkAbout(lines); }}
                    onDismiss={dropPick}
                  />
                </div>

                <footer className="cs-foot">
                  {docConflict && docConflict.outputId === activeCover.id && (
                    <ConflictBanner
                      serverUpdatedAt={docConflict.current.updated_at}
                      serverPreview={formatOutputForCopy(docConflict.current)}
                      getMyTextToCopy={getMyTextForConflictCopy}
                      onLoadServer={handleLoadServerDoc}
                      onOverwriteMine={handleOverwriteDocWithMine}
                      busy={saveState === 'saving'}
                    />
                  )}
                  {!serverDown && saveState === 'failed' && !(docConflict && docConflict.outputId === activeCover.id) && (
                    <div
                      role="alert"
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: 8,
                        padding: '7px 10px',
                        border: '1.5px solid var(--bad)',
                        background: 'var(--bad-soft)',
                        color: 'var(--bad)',
                        fontSize: 'max(12px, 0.82rem)',
                        fontWeight: 700,
                      }}
                    >
                      <span>{saveErrorHint || '저장하지 못했어요. 서버가 켜지면 자동으로 다시 저장해요.'}</span>
                      <button
                        type="button"
                        className="btn sm"
                        style={{ borderColor: 'var(--bad)', color: 'var(--bad)' }}
                        onClick={() => void flushAllWriteSaves(false)}
                      >
                        지금 다시 저장
                      </button>
                    </div>
                  )}
                  <CoverCharCounter question={coverTitle}
                    text={coverText}
                    limit={limit}
                    countRule={coverCountRule}
                    disabled={streaming || researchLocked}
                    onRequestShrink={(overBy, rule) => {
                      sendAI(
                        `지금 본문이 공고 상한 ${limit}${countUnit(rule)}(${rule})를 ${overBy}${countUnit(rule)} 넘었어요. 확인된 사실과 핵심 근거는 살리고 판단의 이유와 실제 변화가 가려지지 않게 반복한 부분부터 줄여 주세요.`
                      );
                    }}
                  />
                  <div className="cs-status" role="group" aria-label="본문 점검">
                    <button type="button" className={`cs-chip${flagged ? ' is-alert' : ''}`} onClick={openChecks}>
                      {flagged > 0 && <AlertTriangle size={13} aria-hidden="true" />}{flagged ? `확인할 숫자 ${flagged}개` : '숫자'}</button>
                    <button type="button" className={`cs-chip${overlapFound ? ' is-alert' : ''}`} onClick={openChecks}>
                      {overlapFound && <AlertTriangle size={13} aria-hidden="true" />}{overlapFound ? '합격 글과 겹친 곳 있음' : '베낌 검사'}</button>
                    <button type="button" className="cs-chip" onClick={openChecks}>점검·기록</button>
                  </div>
                </footer>

                {rightJumpTarget && (
                  <NewCardJumpButton
                    label={rightJumpTarget.label}
                    onClick={() => scrollTargetCardIntoView(rightJumpTarget.kind)}
                  />
                )}
                {quickCheckSource && (
                  <SourceQuickCheckModal
                    source={quickCheckMatchedSource}
                    requestedTitle={quickCheckSource.title}
                    highlightNumber={quickCheckSource.shownNumber}
                    onClose={() => setQuickCheckSource(null)}
                    onSourceUpdated={(updated) => {
                      setLocalSourceOverrides((prev) => ({ ...prev, [updated.id]: updated }));
                      setNumberRecheckTick((n) => n + 1);
                      void onRefreshSources?.().catch(() => {});
                      onNotify('경험 숫자 확인 상태를 저장하고 자소서 숫자 검사를 다시 돌렸어요.');
                    }}
                    onFocusInLeftList={openSource}
                  />
                )}
              </article>
            )}
          </div>
        )}
  </>
);
};
