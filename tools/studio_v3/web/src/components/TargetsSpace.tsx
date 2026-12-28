import { ScopedAiPicker } from './ScopedAiPicker';
import { startLocalJob } from '../utils/localActivity';
import type { ShelfDraft } from '../utils/newDraftRequest';
import React, { useEffect, useRef, useState } from 'react';
import {
  Archive, ArrowLeft, ArrowLeftRight, ArrowRight, Check, ChevronDown,
  FilePlus2, FileText, ImagePlus, Link2, PenLine, Plus, X,
} from 'lucide-react';
import { ConflictError, api } from '../api';
import type { FromUrlPayload } from '../api_target_extra';
import { requestPosting } from '../utils/postingSession';
import { confirmAndFlushBeforeLeave } from '../utils/saveGuard';
import { useGoList, useNavApply } from '../utils/navHistory';
import { validatePostingUrl } from '../utils/urlCheck';
import { DEADLINE_UNREAD, deadlineUnreadable } from '../deadline';
import {
  getInitialDocTab, getReferenceCoverOpening, hasReferenceOpeningCover, saveLocationPatch, setReferenceCoverOpening,
  useTargetLocationSync, type DeskTab, type ReferenceCoverOpening, type TargetStep,
} from '../utils/locationMemory';
import { useApprovalWaiting } from '../utils/approvalState';
import { runStep, subscribeNavigateToRun } from '../utils/bgRunsStore';
import type { DecisionStatus, GuidedStep, SourceItem, TargetBrief, TargetItem, ThemeMode, V3Settings } from '../types';
import { droppedQuestionsNote } from '../utils/droppedQuestions';
import { buildNewTargetPayload, clearRegistered, getNewTargetDraftSnapshot, useNewTargetField, type RegisterMode } from '../utils/newTargetDraft';
import { forgetUrlRead } from '../utils/urlReads';
import { TargetDashboardView } from './TargetDashboardView';
import { type BrowserName, checkResearchBrowser, ResearchAvailability } from './ResearchAvailability';
import { TargetListCard } from './TargetListCard';
import { ApplicationPipelineBoard } from './ApplicationPipelineBoard';
import { EiCapsuleTabs } from './intelligence/EiKit';
import { ProposalUndoBanner } from './ProposalUndoBanner';
import { CardBoundary } from './CardBoundary';
import { DocumentDesk } from './desk/DocumentDesk';
import { selection } from './desk/submission';
import { FitMappingStep } from './FitMappingStep';
import { Activity } from './motion/Activity';
import { LevelPicker } from './focus/LevelPicker';
import { partitionApplications, registrationMethod, type RegistrationMethod } from './applicationDesk';
import { NOTES_MAX, currentStep, decisionLabels, decisionOf, guidedStepOf, guidedSteps, stepPlace, stepsDone } from './workspace/homeDesk';
import './TargetsExtra.css';
import './ApplicationDesk.css';

interface Props {
  openingDraft?: React.MutableRefObject<ShelfDraft | undefined>;
  job?: 'url' | 'manual' | 'paste' | null;
  onJobHandled?: () => void;
  /** 홈에서 자료까지 모아 만든 지원서. 열면 기업 분석을 이어서 시작해요 */
  autoResearch?: ReadonlySet<string>;
  onAutoResearchTaken?: (targetId: string) => void;
  onAutoResearchRequested?: (targetId: string) => void;
  targets: TargetBrief[];
  sources: SourceItem[];
  jobGroups: { name: string; meaning: string }[];
  profile: V3Settings['profile'];
  agentId: string;
  hasDartKey?: boolean;
  theme: ThemeMode;
  onRefreshTargets: () => Promise<void>;
  onRefreshSources: (saved?: SourceItem) => Promise<void>;
  onGoSources?: (id?: string) => void;
  onTitleChange?: (title: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

type ListView = 'list' | 'board' | 'compare';
const LIST_VIEWS: readonly { id: ListView; label: string }[] = [
  { id: 'list', label: '목록' }, { id: 'board', label: '파이프라인 보드' }, { id: 'compare', label: '지원처 비교' },
];
type DecisionFilter = 'all' | Exclude<DecisionStatus, ''>;
const DECISION_FILTERS: readonly DecisionFilter[] = ['all', 'go', 'focus', 'hold'];

/** 저장된 자료 가운데 모양이 달라 비워 보인 칸을 한 줄로 알린다. */
const ShapeNotice: React.FC<{ target: TargetItem; step: string }> = ({ target, step }) => {
  const names: Record<string, string> = { resume: '이력서', portfolio: '포트폴리오' };
  const parts =
    step !== 'write'
      ? target.shape_notice?.length
        ? [`기업 분석(${target.shape_notice.join(' · ')})`]
        : []
      : (target.outputs || [])
          .filter((o) => o.shape_notice?.length)
          .map((o) => `${names[o.kind] || o.title}(${o.shape_notice!.join(' · ')})`);
  if (!parts.length) return null;
  return (
    <div role="status" style={{ padding: '8px 16px', fontSize: 14, background: 'var(--warn-soft)', borderBottom: '1px solid var(--line)' }}>
      저장된 {parts.join(', ')}에서 모양이 달라 비워 둔 칸이 있어요. 여기서 고쳐 저장하면 지금 보이는 대로 남아요.
    </div>
  );
};

/** 등록을 기다리다 멈췄을 때 서버가 이미 만든 지원할 곳. 없던 것이고 보낸 글이 그대로 들어 있어야 그것으로 쳐요 */
export async function madeBeforeStop(sent: FromUrlPayload, before: TargetBrief[]): Promise<TargetBrief | undefined> {
  const same = (mine: string | undefined, saved: string) => !mine || mine.normalize('NFC') === saved;
  for (const t of (await api.listTargets()).items) {
    if (before.some((b) => b.id === t.id)) continue;
    if (!same(sent.company, t.company) || !same(sent.role, t.role) || !same(sent.url, t.url)) continue;
    if (!sent.posting_text || same(sent.posting_text, (await api.getTarget(t.id)).posting_text)) return t;
  }
  return undefined;
}

const STEP_NAMES: Record<GuidedStep, string> = {
  research: '기업·공고 조사', match: '나 × 회사 매칭', write: '서류 쓰기', submit: '제출 점검',
};

/** 지원서를 열면 언제나 위에 서는 4단계. 지금 자리와 마친 단계를 알리고, 누르면 그 단계로 간다. */
export function GuidedStepper({ current, done, moving, onStep }: {
  current: GuidedStep;
  /** 적던 글을 저장하고 옮겨 가는 단계 */
  moving?: GuidedStep | null;
  done: Record<GuidedStep, boolean>;
  onStep: (step: GuidedStep) => void;
}) {
  return (
    <nav className="guide-stepper glass" aria-label="지원 준비 단계">
      <ol style={{ '--step-idx': guidedSteps.indexOf(current) } as React.CSSProperties}>
        {guidedSteps.map((step, index) => (
          <li key={step}>
            <button
              type="button"
              data-guide-step={step}
              data-done={done[step]}
              aria-current={step === current ? 'step' : undefined}
              aria-busy={step === moving || undefined}
              onClick={() => onStep(step)}
            >
              <i aria-hidden="true">{step === moving ? <Activity variant="icon" label="" /> : done[step] && step !== current ? <Check size={13} strokeWidth={3} /> : index + 1}</i>
              <span className="app-sr-only">{index + 1}단계{done[step] ? ' 마침' : ''}{step === moving ? ' 저장하고 여는 중' : ''} </span>
              <span className="guide-step-name">{STEP_NAMES[step]}</span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}

export interface LevelUpdateDeps {
  detail: TargetItem;
  getLatestDetail?: () => TargetItem | null;
  next: NonNullable<TargetItem['application_level']>;
  currentTargetId: () => string | null;
  confirmAndFlushBeforeLeave: () => Promise<boolean>;
  updateTarget: (base: TargetItem, patch: Partial<TargetItem>) => Promise<TargetItem>;
  setDetail: React.Dispatch<React.SetStateAction<TargetItem | null>>;
  reloadActive: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

/** 열린 지원서 헤더의 신입·경력 구분 저장. 409 충돌 시 서버 최신 판으로 화면을 맞춰 반복 실패를 막는다. */
export async function runTargetLevelUpdate({
  detail,
  getLatestDetail,
  next,
  currentTargetId,
  confirmAndFlushBeforeLeave,
  updateTarget,
  setDetail,
  reloadActive,
  onNotify,
}: LevelUpdateDeps): Promise<'saved' | 'cancelled' | 'conflict' | 'error'> {
  if (!(await confirmAndFlushBeforeLeave()) || currentTargetId() !== detail.id) return 'cancelled';
  const latestBase = getLatestDetail?.();
  const base = latestBase?.id === detail.id && latestBase.updated_at >= detail.updated_at ? latestBase : detail;
  try {
    const updated = await updateTarget(base, { application_level: next });
    if (currentTargetId() !== detail.id) return 'cancelled';
    setDetail((d) =>
      d?.id === updated.id && d.updated_at <= updated.updated_at
        ? { ...d, ...updated, outputs: updated.outputs ?? d.outputs }
        : d
    );
    onNotify(
      next
        ? (next === 'entry' ? '신입' : '경력') + ' 기준을 골랐어요. 다음 자소서와 이력서 제안부터 적용해요.'
        : '지원 구분을 해제했어요.'
    );
    await reloadActive();
    return 'saved';
  } catch (err) {
    if (err instanceof ConflictError) {
      const latest = err.current as TargetItem | undefined;
      if (latest?.id === detail.id && currentTargetId() === detail.id) {
        setDetail((d) =>
          d?.id === latest.id && d.updated_at <= latest.updated_at
            ? { ...d, ...latest, outputs: latest.outputs ?? d.outputs }
            : d
        );
      }
      const latestLevel = latest?.application_level || '';
      const label = latestLevel === 'entry' ? '신입' : latestLevel === 'experienced' ? '경력' : '';
      onNotify(
        latest?.id === detail.id
          ? label
            ? `다른 창에서 지원 구분을 '${label}'으로 먼저 바꿨어요. 최신 상태로 맞췄으니 확인한 뒤 다시 골라 주세요.`
            : '다른 창에서 지원 구분을 해제했어요. 최신 상태로 맞췄으니 확인한 뒤 다시 골라 주세요.'
          : err.message || '다른 창에서 지원 정보를 먼저 바꿨어요. 최신 상태로 맞췄으니 확인한 뒤 다시 골라 주세요.',
        true
      );
      await reloadActive().catch(() => {});
      return 'conflict';
    }
    onNotify(err instanceof Error ? err.message : '지원 구분을 저장하지 못했어요.', true);
    return 'error';
  }
}

export const TargetsSpace: React.FC<Props> = ({
  job, onJobHandled,
  autoResearch, onAutoResearchTaken, onAutoResearchRequested, openingDraft,
  targets,
  sources,
  jobGroups,
  profile,
  agentId,
  hasDartKey,
  theme,
  onRefreshTargets: readTargets,
  onRefreshSources,
  onGoSources,
  onTitleChange,
  onNotify,
}) => {
  // 목록은 한 번에 하나씩 읽어요. 여러 지원서를 함께 저장할 때 먼저 부른 옛 목록이 늦게 와서 새 결정을 덮지 않게
  const lastRead = useRef<Promise<void>>(Promise.resolve());
  const onRefreshTargets = () => {
    const next = lastRead.current.then(readTargets, readTargets);
    lastRead.current = next;
    return next;
  };
  const [shelfDraft, setShelfDraft] = useState<ShelfDraft>();
  const [activeId, setActiveId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TargetItem | null>(null);
  const detailRef = useRef(detail);
  detailRef.current = detail;
  const currentTargetId = useRef(activeId);
  currentTargetId.current = activeId;
  const reloadSequence = useRef(0);
  const backButtonRef = useRef<HTMLButtonElement>(null);
  const addButtonRef = useRef<HTMLButtonElement>(null);
  const openButtons = useRef(new Map<string, HTMLButtonElement>());
  const archiveButtonRef = useRef<HTMLButtonElement>(null);
  const listChangeFocus = useRef<{ id: string; archived?: boolean }>();
  const focusDetailRef = useRef(false);
  const focusListIdRef = useRef<string | null>(null);
  const [step, setStep] = useState<TargetStep>('dashboard');
  const currentStepRef = useRef(step);
  currentStepRef.current = step;
  const pendingStepMove = useRef<{ id: string; from: TargetStep } | null>(null);
  const stepPanelRef = useRef<HTMLDivElement>(null);
  // 작성 화면의 탭은 DocumentDesk 가 정하고 여기에 알린다. 스테퍼는 이 값을 바꿔 옮겨 달라고 부탁한다.
  const [docTab, setDocTab] = useState<DeskTab>(getInitialDocTab);
  const actualDocTab = useRef(docTab);
  const guidedStep = currentStep(step, docTab);
  const lastDocument = useRef<DeskTab>('cover');
  if (docTab !== 'submit') lastDocument.current = docTab;
  const [autoRunId, setAutoRunId] = useState<string | null>(null);


  // 새로 등록하는 칸. 적은 글은 newTargetDraft 에 둬요: 다른 화면에 다녀와도 남아요
  const [urlInput, setUrlInput] = useNewTargetField('url');
  const [urlError, setUrlError] = useState('');
  const [researchBrowser, setResearchBrowser] = useState<BrowserName>();
  const [showManual, setShowManual] = useNewTargetField('showManual');
  const [confirmHint, setConfirmHint] = useNewTargetField('hint');
  const [company, setCompany] = useNewTargetField('company');
  const [role, setRole] = useNewTargetField('role');
  const [level, setLevel] = useNewTargetField('level');
  const [changingLevel, setChangingLevel] = useState(false);
  const [deadline, setDeadline] = useNewTargetField('deadline');
  const [postingText, setPostingText] = useNewTargetField('postingText');
  const [questionsRaw, setQuestionsRaw] = useNewTargetField('questionsRaw');
  const [notes, setNotes] = useNewTargetField('notes');
  const [pastedText, setPastedText] = useNewTargetField('pastedText');
  const [pasteLevel, setPasteLevel] = useNewTargetField('pasteLevel');
  const [sending, setSending] = useNewTargetField('sending');
  const [registerOpen, setRegisterOpen] = useState(() => Boolean(sending || (showManual && confirmHint)));
  const initialMethod = () => registrationMethod({ sending, showManual, pastedText, pasteConfirm: null, url: urlInput });
  const [registerMethod, setRegisterMethod] = useState<RegistrationMethod>(initialMethod);
  const method = sending?.mode === 'paste-confirm' ? 'paste' : sending?.mode ?? registerMethod;
  const creating = sending !== null;
  const manualLocked = sending?.mode === 'manual';   // 직접 적은 칸을 보냈으면 끝날 때까지 잠가요: 더 적어도 그 등록에 들어가지 않아요
  const [openingId, setOpeningId] = useState<string | null>(null);
  const detailRequestRef = useRef<{ id: string; opening?: ReferenceCoverOpening; step?: TargetStep | 'guided'; tab?: DeskTab }>();
  // 지원서마다 따로 기다려요. 하나를 저장하는 동안에도 다른 지원서는 고치고 열 수 있어요
  const [working, setWorking] = useState<Readonly<Record<string, 'archive' | 'delete' | 'decide'>>>({});
  const workingRef = useRef(new Set<string>());
  const startWork = (id: string, kind: 'archive' | 'delete' | 'decide') => {
    if (workingRef.current.has(id)) return false;
    workingRef.current.add(id);
    setWorking(now => ({ ...now, [id]: kind }));
    return true;
  };
  const endWork = (id: string) => {
    workingRef.current.delete(id);
    setWorking(({ [id]: _done, ...rest }) => rest);
  };
  const [movingStep, setMovingStep] = useState<{ id: string; step: GuidedStep } | null>(null);
  const [stoppedAt, setStoppedAt] = useState(0);
  const approving = useApprovalWaiting('new_target') && creating;
  /** 그만두기를 눌러도, 이미 만들어졌는지 확인하는 동안은 기다려야 해요 */
  const stoppingCreate = sending !== null && sending.since === stoppedAt;
  const [showArchived, setShowArchived] = useState(false);
  const [listView, setListView] = useState<ListView>('list');
  const [decisionFilter, setDecisionFilter] = useState<DecisionFilter>('all');
  const companyInputRef = useRef<HTMLInputElement>(null);
  const urlInputRef = useRef<HTMLInputElement>(null);
  const pastedInputRef = useRef<HTMLTextAreaElement>(null);
  const shownRef = useRef(false);

  useEffect(() => {
    shownRef.current = true;
    const controller = new AbortController();
    checkResearchBrowser(controller.signal).then(value => {
      if (!controller.signal.aborted) setResearchBrowser(prev => prev ?? value);
    }).catch(() => {});
    return () => {
      shownRef.current = false;   // 등록은 끊지 않아요: 서버는 이미 만들고 있어서, 끊으면 만든 것을 모른 채 칸에 글이 남아요
      detailRequestRef.current = undefined;
      controller.abort();
    };
  }, []);

  const openDocTab = (tab: DeskTab) => {
    actualDocTab.current = tab;
    saveLocationPatch({ docTab: tab });
    setDocTab(tab);
  };

  const focusStepPanel = () => {
    const panel = stepPanelRef.current;
    if (!panel) return;
    panel.scrollTop = 0;
    panel.focus({ preventScroll: true });
  };
  const onDeskTabChange = (tab: DeskTab) => {
    const prior = actualDocTab.current;
    actualDocTab.current = tab;
    setDocTab(tab);
    if (prior !== tab && (prior === 'submit' || tab === 'submit')) focusStepPanel();
  };

  const loadDetail = async (
    id: string, focusDetail = false, opening?: ReferenceCoverOpening, requestedStep?: TargetStep | 'guided',
    requestedTab?: DeskTab,
  ) => {
    const previous = detailRequestRef.current;
    if (previous?.id === id && previous.opening === opening && previous.step === requestedStep && previous.tab === requestedTab) return;
    pendingStepMove.current = null;
    const draft = openingDraft?.current;
    if (openingDraft) openingDraft.current = undefined;
    const request = { id, opening, step: requestedStep, tab: requestedTab };
    detailRequestRef.current = request;
    const isCurrent = () => detailRequestRef.current === request && (!opening || getReferenceCoverOpening() === opening);
    setOpeningId(id);
    try {
      const det = await api.getTarget(id);
      if (!isCurrent()) return;
      if (opening) {
        if (det.id !== opening.targetId) throw new Error('고른 지원서를 열지 못했어요.');
        if (hasReferenceOpeningCover(opening, det.id, det.outputs)) {
          setStep('write');
        } else {
          setReferenceCoverOpening();
          setStep('dashboard');
          onNotify('고른 문항을 열 수 없어요. 지원서에서 문항을 다시 확인해 주세요.', true);
        }
      } else if (requestedStep === 'guided') {
        const place = stepPlace(guidedStepOf(det));
        if (place.targetStep === 'write') openDocTab(place.docTab);
        setStep(place.targetStep);
      } else if (requestedStep) {
        if (requestedStep === 'write') openDocTab(requestedTab ?? lastDocument.current);
        setStep(requestedStep);
      }
      setShelfDraft(draft?.target === id ? draft : undefined);
      setDetail(det);
      if (focusDetail) focusDetailRef.current = true;
      if (currentTargetId.current !== id) reloadSequence.current++;
      currentTargetId.current = id;
      setActiveId(id);
    } catch (e: any) {
      if (!isCurrent()) return;
      if (opening) {
        setReferenceCoverOpening();
        onNotify('고른 지원서를 열지 못했어요. 지원서 목록에서 다시 확인해 주세요.', true);
      } else {
        const visibleId = currentTargetId.current;
        saveLocationPatch({ targetId: visibleId, targetStep: visibleId ? currentStepRef.current : 'dashboard', docTab: actualDocTab.current });
        onNotify(e.message || '기업 정보를 불러오지 못했어요.', true);
      }
    } finally {
      if (detailRequestRef.current === request) {
        detailRequestRef.current = undefined;
        setOpeningId(null);
      }
    }
  };

  const reloadActive = async (saved?: TargetItem) => {
    // 저장이 이어지면 앞서 요청한 상세가 더 늦게 도착할 수 있다.
    if (!shownRef.current || activeId !== currentTargetId.current) return;
    const sequence = ++reloadSequence.current;
    const isCurrent = () => shownRef.current && sequence === reloadSequence.current && currentTargetId.current === activeId;
    const showFresh = (fresh: TargetItem) => {
      setDetail(now => now?.id === fresh.id && now.updated_at <= fresh.updated_at ? fresh : now);
    };
    if (saved && saved.id === activeId) showFresh(saved);
    await onRefreshTargets();
    if (activeId && isCurrent()) {
      const det = await api.getTarget(activeId);
      if (isCurrent()) showFresh(det);
    }
  };

  useTargetLocationSync({
    targets, activeId, step, setStep, onReloadActive: reloadActive,
    loadDetail: (id, opening) => loadDetail(id, false, opening),
  });

  const showList = () => {
    pendingStepMove.current = null;
    detailRequestRef.current = undefined;
    setOpeningId(null);
    currentTargetId.current = null;
    setReferenceCoverOpening();
    focusListIdRef.current = activeId;
    setActiveId(null);
    setDetail(null);
    setStep('dashboard');
  };
  const leaveToList = async () => {
    if (await confirmAndFlushBeforeLeave() && shownRef.current && currentTargetId.current === activeId) {
      showList();
    }
  };
  useGoList(() => {
    if (activeId || getReferenceCoverOpening()) void leaveToList();
  });
  useNavApply(async (view) => {
    if (view.space !== 'targets') return;
    pendingStepMove.current = null;
    setReferenceCoverOpening();
    if (!view.targetId || !targets.some((t) => t.id === view.targetId)) {
      if (activeId || detailRequestRef.current) showList();
      else if (view.targetId) saveLocationPatch({ targetId: null, targetStep: 'dashboard' });
      return;
    }
    await showTargetPlace(view.targetId, view.targetStep, view.docTab);
  });

  const showTargetPlace = async (id: string, nextStep: TargetStep, requestedTab?: DeskTab) => {
    const tab = nextStep === 'write' ? requestedTab ?? getInitialDocTab() : undefined;
    if (currentTargetId.current !== id) {
      await loadDetail(id, false, undefined, nextStep, tab);
      return;
    }
    detailRequestRef.current = undefined;
    setOpeningId(null);
    if (tab) openDocTab(tab);
    currentStepRef.current = nextStep;
    setStep(nextStep);
  };

  useEffect(() => {
    if (activeId && focusDetailRef.current) {
      backButtonRef.current?.focus();
      focusDetailRef.current = false;
    } else if (!activeId && focusListIdRef.current) {
      (openButtons.current.get(focusListIdRef.current) || addButtonRef.current)?.focus();
      focusListIdRef.current = null;
    }
  }, [activeId]);

  const lastStepPanel = useRef({ id: activeId, step });
  useEffect(() => {
    const before = lastStepPanel.current;
    lastStepPanel.current = { id: activeId, step };
    if (activeId && before.id === activeId && before.step !== step) focusStepPanel();
  }, [activeId, step]);

  useEffect(() => {
    const change = listChangeFocus.current;
    if (!change || activeId) return;
    listChangeFocus.current = undefined;
    if (document.activeElement !== document.body) return;
    const fallback = change.archived ? archiveButtonRef.current : addButtonRef.current;
    (openButtons.current.get(change.id) || fallback)?.focus();
  }, [targets, activeId]);

  useEffect(() => {
    return subscribeNavigateToRun((run) => {
      if (!run.target_id) return;
      pendingStepMove.current = null;
      void showTargetPlace(run.target_id, runStep(run));
    });
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      onTitleChange?.('지원할 곳 — 커리어 스튜디오');
    } else if (detail?.id === activeId) {
      onTitleChange?.(`${detail.company}${detail.role ? ` · ${detail.role}` : ''} — 커리어 스튜디오`);
    }
  }, [activeId, detail?.id, detail?.company, detail?.role, onTitleChange]);

  // 등록이 끝나기를 기다리는 사이 다른 화면으로 갔는지
  const wentAway = () => !shownRef.current || Boolean(currentTargetId.current);

  // 다른 화면으로 갔으면 거기 둔다. 거기서 고치던 글이 사라지지 않게
  const openCreated = async (created: TargetItem): Promise<boolean> => {
    // 이미 저장됐다. 목록을 다시 읽지 못했다고 등록에 실패한 것으로 알리면 둘을 만들게 된다
    await onRefreshTargets().catch(() => {});
    // 목록에 먼저 보인 그 회사를 이미 열어 두었으면, 모은 자료까지 든 지금 것으로 바꿔 보인다
    if (shownRef.current && currentTargetId.current === created.id) {
      const fresh = await api.getTarget(created.id).catch(() => created);
      // 자료를 읽는 사이 다른 지원서를 열었다면 그 화면을 덮지 않는다.
      if (!shownRef.current || currentTargetId.current !== created.id) return false;
      setDetail(now => now?.id === fresh.id && now.updated_at > fresh.updated_at ? now : fresh);
      return true;
    }
    if (wentAway() || detailRequestRef.current) return false;
    setRegisterOpen(false);
    setDetail(created);
    focusDetailRef.current = true;
    setActiveId(created.id);
    setStep('dashboard');
    return true;
  };

  /** 공고 글이나 읽을 주소 없이 직접 적은 것만 있으면 확인할 공고가 없어 바로 저장한다 */
  const manualOnly = (ignoreUrl = false) => !postingText.trim() && (ignoreUrl || !urlInput.trim() || researchBrowser === '');

  // 저장을 누른 바로 뒤에 멈췄으면 지원서는 이미 있다. 칸에 남겨 두면 다시 눌러 둘이 된다.
  // 견줄 것이 없으면 다른 창에서 만든 지원서를 이번 것으로 잘못 알릴 수 있어 찾지 않는다.
  const tellStopped = async (mode: RegisterMode, sent: FromUrlPayload) => {
    const made = sent.company || sent.url || sent.posting_text ? await madeBeforeStop(sent, targets).catch(() => undefined) : undefined;
    if (made) {
      clearRegistered(mode);
      await onRefreshTargets().catch(() => {});
    }
    onNotify(made ? `'${made.company}' 지원할 곳은 중단하기 전에 이미 등록됐어요. 아래 목록에서 열 수 있어요.`
      : '공고 등록을 중단했어요. 입력한 내용은 그대로 남아 있어요.');
  };

  /** images 는 이미지로 바로 등록하는 길이다. 주소와 본문이 비어 있어도 되고, 적어 둔 주소는 읽지 않고 싣기만 한다. */
  const handleCreate = async (mode: RegisterMode, ignoreUrl = false, images = false) => {
    if (getNewTargetDraftSnapshot().sending) return;
    const url = mode === 'url' || (mode === 'manual' && !ignoreUrl) ? urlInput.trim() : '';
    if (!images) {
      const missing = mode === 'url' ? !url && '채용 공고 주소를 붙여 넣어 주세요.'
        : mode === 'paste' ? !pastedText.trim() && '공고 본문을 붙여 넣어 주세요.'
        : !company.trim() && !postingText.trim() && '회사명이나 공고 본문을 입력해 주세요.';
      if (missing) {
        onNotify(missing, true);
        return;
      }
    }
    if (url) {
      const checked = validatePostingUrl(url);
      if (!checked.ok) {
        setUrlError(checked.error);
        onNotify(checked.error, true);
        return;
      }
    }
    setUrlError('');

    // 고른 방법의 칸만 싣는다. 자료 모으기는 저장한 뒤 1단계에서 한다.
    const input: FromUrlPayload = {
      ...Object.fromEntries(Object.entries(buildNewTargetPayload(mode, ignoreUrl)).filter(([, value]) => value)),
      collect_intel: false,
    };
    const direct = mode === 'manual' && !images && manualOnly(ignoreUrl);
    const stop = new AbortController();
    const finish = startLocalJob({ label: direct ? '지원할 곳 등록 중' : '채용 공고 확인 중', where: { space: 'targets', targetId: null } });
    setSending({
      mode, since: Date.now(), stop,
      steps: [direct ? '지원할 곳을 저장하고 있어요.' : '공고 확인 창에서 직무와 내용을 확인해 주세요.'],
    });
    try {
      const { collect_intel: _collect, ...typed } = input;
      const saved = direct
        ? { target: await api.createTarget({ ...typed, company: company.trim() }), research: false }
        : await requestPosting({
            input, signal: stop.signal,
            // 붙여 넣은 글이 있으면 주소는 함께 저장만 한다
            ...(images ? { images } : { fetchUrl: Boolean(url && !input.posting_text) }),
          });
      if (saved) {
        const { target: created, research } = saved;
        const kept = clearRegistered(mode);
        const opened = await openCreated(created);
        if (research) {
          if (onAutoResearchRequested) onAutoResearchRequested(created.id);
          else setAutoRunId(created.id);
        }
        onNotify(`'${created.company}' 지원서를 저장했어요. `
          + (research ? (opened ? '1단계 AI 기업조사를 바로 시작해요.' : '‘지원할 곳 목록’에서 열면 이어서 조사해요.')
            : opened ? '기업조사는 원할 때 시작할 수 있어요.' : '‘지원할 곳 목록’에서 열 수 있어요.')
          + (kept ? ' 직접 입력 칸에 적던 글은 목록에 그대로 두었어요.' : '') + droppedQuestionsNote(created));
      } else if (stop.signal.aborted) {
        await tellStopped(mode, input);
      }
    } catch (e: any) {
      if (stop.signal.aborted) await tellStopped(mode, input);
      else onNotify(e?.message || '지원서를 등록하지 못했어요. 넣은 내용은 칸에 그대로 있어요.', true);
    } finally {
      finish();
      setSending(null);
    }
  };

  // 홈에서 누른 동작을 공고 확인 창으로 딱 한 번 이어 보낸다.
  const began = useRef<Props['job']>(null);
  useEffect(() => {
    if (!job) {
      began.current = null;
      return;
    }
    if (began.current === job) return;
    began.current = job;
    onJobHandled?.();
    setRegisterOpen(true);
    setRegisterMethod(job);
    if (sending) return;
    setShowManual(job === 'manual');
    if (job === 'manual') {
      requestAnimationFrame(() => companyInputRef.current?.focus());
    } else {
      void handleCreate(job === 'paste' ? 'paste' : 'url', job === 'paste');
    }
  }, [job]);

  // 등록 도중 목록을 떠났다가 돌아와도 하던 등록을 표시한다.
  useEffect(() => {
    if (sending) setRegisterOpen(true);
  }, [sending]);
  useEffect(() => {
    if (!job && showManual && confirmHint) {
      setRegisterMethod('manual');
      setRegisterOpen(true);
    }
  }, [showManual, confirmHint]);

  const openRegister = () => {
    const next = initialMethod();
    setRegisterOpen(true);
    setRegisterMethod(next);
    requestAnimationFrame(() => {
      const field = next === 'manual' ? companyInputRef : next === 'url' ? urlInputRef : pastedInputRef;
      field.current?.focus();
    });
  };
  const closeRegister = () => {
    setRegisterOpen(false);
    addButtonRef.current?.focus();
  };
  const changeRegisterMethod = (next: RegistrationMethod) => {
    setRegisterMethod(next);
    setShowManual(next === 'manual');
  };

  const copyPostingUrl = async (url: string) => {
    try {
      await navigator.clipboard.writeText(url);
      onNotify('공고 주소를 복사했어요.');
    } catch {
      onNotify('공고 주소를 복사하지 못했어요. 기업 분석 화면에서 공고를 열어 복사해 주세요.', true);
    }
  };
  const handleCreateWithoutUrl = () => {
    if (company.trim() || postingText.trim()) {
      void handleCreate('manual', true);
    } else {
      setUrlInput('');
      setUrlError('');
      setConfirmHint('주소 칸을 비웠어요. 회사 이름이나 공고 본문을 적은 뒤 아래 단추를 눌러 만들어 주세요.');
      window.setTimeout(() => companyInputRef.current?.focus(), 40);
    }
  };

  const handleArchiveToggle = async (t: TargetBrief, archive: boolean) => {
    if (!startWork(t.id, 'archive')) return;
    try {
      const nextStage = archive ? '지원완료' : t.has_intel ? '전략완료' : '분석중';
      await api.updateTarget(t, { stage: nextStage });
      listChangeFocus.current = { id: t.id, archived: archive };
      await onRefreshTargets();
      if (archive) {
        onNotify(`'${t.company}' 기록을 보관함으로 옮겼어요. 아래 보관함에서 언제든 다시 꺼낼 수 있어요.`);
      } else {
        onNotify(`'${t.company}' 기록을 지원 준비 목록으로 다시 꺼냈어요.`);
      }
    } catch (err: any) {
      listChangeFocus.current = undefined;
      if (err instanceof ConflictError) {
        await onRefreshTargets().catch(() => {});
        onNotify('다른 창에서 지원 정보를 먼저 바꿨어요. 최신 목록을 확인해 주세요.', true);
      } else {
        onNotify(err?.message || '보관 상태를 바꾸지 못했어요.', true);
      }
    } finally {
      endWork(t.id);
    }
  };

  const handleDecision = async (t: TargetBrief, status: DecisionStatus) => {
    if (!startWork(t.id, 'decide')) return;
    try {
      await api.updateTarget(t, { decision_status: status });
      await onRefreshTargets();
      onNotify(status ? `'${t.company}' 지원 결정을 '${decisionLabels[status]}'로 저장했어요.` : `'${t.company}' 지원 결정을 비웠어요.`);
    } catch (err: any) {
      if (err instanceof ConflictError) {
        await onRefreshTargets().catch(() => {});
        onNotify('다른 창에서 지원 결정을 먼저 바꿨어요. 최신 상태를 확인한 뒤 다시 골라 주세요.', true);
      } else {
        onNotify(err?.message || '지원 결정을 저장하지 못했어요.', true);
      }
    } finally {
      endWork(t.id);
    }
  };

  const handleDelete = async (t: TargetBrief) => {
    const oc = (t as any).output_counts as { cover?: number; resume?: number; portfolio?: number } | undefined;
    const coverCnt = oc?.cover ?? t.cover_count ?? 0;
    const hasResume = oc ? (oc.resume ?? 0) > 0 : Boolean(t.has_resume);
    const hasPortfolio = oc ? (oc.portfolio ?? 0) > 0 : Boolean(t.has_portfolio);
    const docParts: string[] = [];
    if (coverCnt > 0) docParts.push(`자소서 문항 ${coverCnt}개`);
    if (hasResume) docParts.push('이력서 1건');
    if (hasPortfolio) docParts.push('포트폴리오 1건');
    const docDesc = docParts.length > 0 ? `딸린 서류(${docParts.join(' · ')})` : '딸린 서류';
    const ok = window.confirm(
      `'${t.company}' 지원 기록과 ${docDesc}를 지울까요?\n\n내 경험은 그대로 남고, 지운 기록은 이 컴퓨터의 휴지통 폴더에 보관돼요.`
    );
    if (!ok || !startWork(t.id, 'delete')) return;
    try {
      await api.deleteTarget(t.id);
      forgetUrlRead(t.id);
      listChangeFocus.current = { id: t.id };
      if (activeId === t.id) {
        setActiveId(null);
        setDetail(null);
      }
      await onRefreshTargets();
      onNotify(`'${t.company}' 기록을 지웠어요. 지운 기록은 휴지통 폴더에 보관돼요.`);
    } catch (err: any) {
      listChangeFocus.current = undefined;
      onNotify(err.message || '지우지 못했어요.', true);
    } finally {
      endWork(t.id);
    }
  };

  // === 열린 지원서: 1 기업·공고 조사 → 2 나 × 회사 매칭 → 3 서류 쓰기 → 4 제출 점검 ===
  if (activeId && detail) {
    const updateLevel = async (next: NonNullable<TargetItem['application_level']>) => {
      if (changingLevel || next === (detail.application_level || '')) return;
      setChangingLevel(true);
      try {
        await runTargetLevelUpdate({
          detail,
          getLatestDetail: () => detailRef.current,
          next,
          currentTargetId: () => currentTargetId.current,
          confirmAndFlushBeforeLeave,
          updateTarget: api.updateTarget,
          setDetail,
          reloadActive,
          onNotify,
        });
      } finally {
        setChangingLevel(false);
      }
    };
    const identity = (
          <div className="app-detail-identity">
            <button
              type="button"
              ref={backButtonRef}
              aria-label="지원할 곳 목록"
              className="app-button app-detail-back"
              onClick={() => void leaveToList()}
            >
              <ArrowLeft size={16} aria-hidden="true" /><span>목록</span>
            </button>
            <div className="app-detail-name">
              <strong title={detail.company}>{detail.company}</strong>
              {detail.role && <span title={detail.role}>{detail.role}</span>}
            </div>
            <LevelPicker key={detail.id} value={detail.application_level || ''} onChange={updateLevel} disabled={changingLevel} compact />
            {changingLevel && <Activity label="저장 중" />}
            {openingId && openingId !== detail.id && <Activity label="다른 지원서 여는 중" />}
          </div>
    );
    const goStep = async (next: GuidedStep, startResearch = false, draft?: ShelfDraft) => {
      if (!shownRef.current || currentTargetId.current !== detail.id || currentStepRef.current !== step) return;
      if (detailRequestRef.current && detailRequestRef.current.id !== detail.id) return;
      if (pendingStepMove.current?.id === detail.id && pendingStepMove.current.from === step) return;
      const place = stepPlace(next);
      const tab = next === 'submit' ? 'submit' : next === 'write' ? (draft ? 'cover' : lastDocument.current) : undefined;
      if (step === place.targetStep) {
        // 3 · 4단계 사이는 같은 화면의 탭이다. 저장 확인과 새로 읽기는 DocumentDesk 가 한다.
        if (tab) setDocTab(tab);
        return;
      }
      const move = { id: detail.id, from: step };
      pendingStepMove.current = move;
      setMovingStep({ id: detail.id, step: next });
      try {
        if (!(await confirmAndFlushBeforeLeave()) || pendingStepMove.current !== move ||
            !shownRef.current || currentTargetId.current !== detail.id || currentStepRef.current !== step) return;
        if (startResearch && next === 'research') {
          if (onAutoResearchRequested) onAutoResearchRequested(detail.id);
          else setAutoRunId(detail.id);
        }
        if (step === 'write') setShelfDraft(undefined);
        if (draft && draft.target === detail.id && tab === 'cover') {
          setReferenceCoverOpening({ targetId: detail.id, coverId: draft.output });
          setShelfDraft(draft);
        }
        if (tab) openDocTab(tab);
        currentStepRef.current = place.targetStep;
        setStep(place.targetStep);
      } finally {
        // 그사이 다른 곳으로 옮겼으면 그쪽 표시를 지우지 않는다
        if (pendingStepMove.current === move) pendingStepMove.current = null;
        if (!pendingStepMove.current) setMovingStep(null);
      }
    };
    const moveStep = (next: TargetStep) => goStep(currentStep(next, 'cover'));
    const existingSourceIds = new Set(sources.map(source => source.id));
    const availableLinks = detail.linked_source_ids.filter(id => existingSourceIds.has(id));
    return (
      <div className="application-frame">
        <header className="app-detail-bar">
          {identity}
          <GuidedStepper
            current={guidedStep}
            moving={movingStep?.id === detail.id ? movingStep.step : null}
            done={stepsDone({ ...detail, linked_source_ids: availableLinks }, selection(detail, undefined, profile?.name, sources).some(row => row.ready))}
            onStep={next => void goStep(next)}
          />
        </header>

        <ShapeNotice target={detail} step={step} />

        <div
          id="application-step-panel"
          ref={stepPanelRef}
          role="region"
          tabIndex={-1}
          aria-label={STEP_NAMES[guidedStep]}
          className="app-detail-content"
          data-step={step}
          aria-busy={Boolean(openingId && openingId !== detail.id)}
          {...(openingId && openingId !== detail.id ? { inert: '' } : {})}
        >
          {step === 'dashboard' ? (
            <>
              <ProposalUndoBanner
                scopeKey={`target:${detail.id}:intel`}
                watchKey={`${detail.updated_at}:${detail.stage}:${detail.company}:${detail.deadline}:${detail.posting_text?.length || 0}:${detail.intel ? 1 : 0}:${detail.linked_source_ids?.length || 0}`}
                onUndone={async () => {
                  await reloadActive();
                }}
                onNotify={onNotify}
                style={{ maxWidth: 1120, margin: '12px auto 0' }}
              />
              <CardBoundary resetKey={`${detail.id}:${detail.updated_at}`} message="저장된 기업 분석의 모양이 달라 이 화면을 그릴 수 없어요. 방금 받은 것이면 위의 되돌리기를 눌러 주세요.">
              <TargetDashboardView
              key={detail.id}
              target={detail}
              sources={sources}
              jobGroups={jobGroups}
              agentId={agentId}
              hasDartKey={hasDartKey}
              theme={theme}
              autoRun={autoRunId === detail.id || Boolean(autoResearch?.has(detail.id))}
              researchBrowser={researchBrowser}
              onResearchBrowser={setResearchBrowser}
              onConsumedAutoRun={() => {
                setAutoRunId(null);
                onAutoResearchTaken?.(detail.id);
              }}
              onReload={reloadActive}
              onGoMatch={() => void moveStep('match')}
              onGoWrite={() => void moveStep('write')}
              onGoSources={onGoSources}
              onNotify={onNotify}
            />
              </CardBoundary>
            </>
          ) : step === 'match' ? (
            <CardBoundary resetKey={`${detail.id}:${detail.updated_at}`} message="저장된 기업조사의 모양이 달라 매칭 화면을 그릴 수 없어요. 1단계에서 기업조사를 확인해 주세요.">
              <FitMappingStep
                key={detail.id}
                target={detail}
                sources={sources}
                agentId={agentId}
                onReload={reloadActive}
                onRefreshSources={onRefreshSources}
                onGoResearch={(start) => void goStep('research', start)}
                onGoWrite={draft => goStep('write', false, draft)}
                onGoSources={onGoSources}
                onNotify={onNotify}
              />
            </CardBoundary>
          ) : (
            <CardBoundary resetKey={`${detail.id}:${detail.updated_at}`} message="저장된 초안 가운데 모양이 다른 것이 있어 서류 작성 화면을 그릴 수 없어요.">
              <DocumentDesk
                key={detail.id}
                shelfDraft={shelfDraft}
                externalTab={docTab}
                onTabChange={onDeskTabChange}
                onDashboard={() => moveStep('dashboard')}
                onMatch={() => moveStep('match')}
                onGoSources={onGoSources}
                target={detail}
                sources={sources}
                profile={profile}
                agentId={agentId}
                onReload={reloadActive}
                onRefreshSources={onRefreshSources}
                onNotify={onNotify}
              />
            </CardBoundary>
          )}
        </div>
      </div>
    );
  }

  const everything = partitionApplications(targets);
  const { archived } = everything;
  const current = everything.recent ? [everything.recent, ...everything.active] : [];
  const decided = current.some(target => decisionOf(target));
  const filter = decided ? decisionFilter : 'all';
  const filtered = current.filter(target => filter === 'all' || decisionOf(target) === filter);
  const { recent, active } = partitionApplications(filtered);
  const levelField = (id: string, value: typeof level, onChange: (next: typeof level) => void, disabled: boolean) => (
    <label className="app-register-level" htmlFor={id}>
      지원 구분
      <select id={id} className="app-input" value={value} onChange={event => {
        const next = event.target.value;
        onChange(next === 'entry' || next === 'experienced' ? next : '');
      }} disabled={disabled}>
        <option value="">선택 안 함</option>
        <option value="entry">신입</option>
        <option value="experienced">경력</option>
      </select>
    </label>
  );

  const updateUrl = (next: string) => {
    setUrlInput(next);
    if (urlError) setUrlError('');
  };

  const openButtonRef = (id: string) => (button: HTMLButtonElement | null) => {
    if (button) openButtons.current.set(id, button);
    else openButtons.current.delete(id);
  };
  const renderRow = (target: TargetBrief, featured = false) => (
    <TargetListCard
      key={target.id}
      target={target}
      featured={featured}
      opening={openingId === target.id}
      anyOpening={Boolean(openingId)}
      archiving={working[target.id] === 'archive'}
      deleting={working[target.id] === 'delete'}
      deciding={working[target.id] === 'decide'}
      openButtonRef={openButtonRef(target.id)}
      onOpen={(id, requestedStep) => void loadDetail(id, true, undefined, requestedStep ?? 'guided')}
      onArchiveToggle={handleArchiveToggle}
      onDelete={handleDelete}
      onCopyUrl={copyPostingUrl}
    />
  );

  return (
    <div className="application-desk">
      <div className="app-desk-inner">
        <header className="app-desk-heading">
          <h1>지원 문서함</h1>
          {current.length > 0 && <EiCapsuleTabs tabs={LIST_VIEWS} active={listView} onChange={setListView} ariaLabel="지원서 보는 방법" />}
          <button
            type="button"
            className="app-button app-primary app-register-toggle"
            ref={addButtonRef}
            aria-expanded={registerOpen}
            aria-controls={registerOpen ? 'application-register' : undefined}
            disabled={registerOpen && creating}
            onClick={registerOpen ? closeRegister : openRegister}
          >
            {registerOpen ? <X size={17} aria-hidden="true" /> : <Plus size={18} aria-hidden="true" />}
            {registerOpen ? '등록 닫기' : '새 지원서 추가'}
          </button>
        </header>

        {registerOpen && (
          <section
            className="app-register"
            id="application-register"
            aria-labelledby="application-register-title"
            onKeyDown={event => {
              if (event.key === 'Escape' && !creating && !event.defaultPrevented) {
                event.stopPropagation();
                closeRegister();
              }
            }}
          >
            <h2 id="application-register-title">새 지원서</h2>

            <div className="app-register-methods" role="group" aria-label="등록 방법">
              {([
                ['url', '공고 주소', Link2],
                ['manual', '직접 입력', PenLine],
                ['paste', '본문 붙여넣기', FileText],
              ] as const).map(([value, label, Icon]) => (
                <button
                  key={value}
                  type="button"
                  className="app-button"
                  aria-pressed={method === value}
                  disabled={creating}
                  onClick={() => changeRegisterMethod(value)}
                >
                  <Icon size={15} aria-hidden="true" /> {label}
                </button>
              ))}
            </div>

            {(method !== 'manual' || !!postingText.trim() || !!urlInput.trim()) &&
              <ScopedAiPicker scopeKey="new_target" disabled={creating} />}
            {sending && (
              <div className="app-register-progress">
                <div role="status">
                  {approving ? <strong>승인 창에서 보낼 내용을 확인해 주세요</strong> : <>
                    <Activity variant="icon" label="" />{' '}
                    <strong>{stoppingCreate ? '등록을 멈추는 중이에요.' : sending.steps[0]}</strong>
                  </>}
                </div>
                <button type="button" className="app-button" disabled={stoppingCreate} onClick={() => {
                  setStoppedAt(sending.since);
                  sending.stop.abort();
                }}>
                  <X size={16} aria-hidden="true" /> 중단하기
                </button>
              </div>
            )}

            <details className="app-register-notes">
              <summary><ChevronDown size={15} aria-hidden="true" /> 이미 조사한 기업 메모가 있다면 바로 넣기 (선택){notes.trim() && <em> 적어 둠</em>}</summary>
              <textarea
                id="target-research-notes"
                className="app-input"
                aria-label="이미 조사한 기업 메모"
                rows={4}
                maxLength={NOTES_MAX}
                value={notes}
                disabled={creating}
                placeholder="기사, 현직자 이야기, 회사의 고민처럼 직접 알아본 것을 적어 주세요."
                onChange={event => setNotes(event.target.value)}
              />
            </details>

            {method === 'url' && (
              <>
                <div className="app-register-link-fields">
                  <label htmlFor="target-url-input">
                    채용 공고 주소
                    <input
                      id="target-url-input"
                      ref={urlInputRef}
                      className="app-input"
                      inputMode="url"
                      placeholder="https://"
                      value={urlInput}
                      disabled={creating}
                      aria-invalid={Boolean(urlError)}
                      aria-describedby={urlError ? 'app-url-error' : undefined}
                      onChange={event => updateUrl(event.target.value)}
                      onKeyDown={event => {
                        if (event.key === 'Enter' && !event.nativeEvent.isComposing && urlInput.trim()) void handleCreate('url');
                      }}
                    />
                  </label>
                  {levelField('application-url-level', level, setLevel, creating)}
                  <button type="button" className="app-button app-primary" disabled={creating || !urlInput.trim()} onClick={() => void handleCreate('url')}>
                    {creating && !approving ? <Activity variant="button" label="공고 확인 중" />
                      : <>공고 확인하고 직무 고르기 <ArrowRight size={16} aria-hidden="true" /></>}
                  </button>
                </div>
                {researchBrowser === '' && <ResearchAvailability />}
                {(researchBrowser === 'Chrome' || researchBrowser === 'Edge') && (
                  <p className="app-register-note">
                    {researchBrowser} 임시 창에서 공고를 읽어요. 처음에는 승인 후 Playwright를 한 번 설치해요(약 40~51MB).
                  </p>
                )}
              </>
            )}

            {method === 'paste' && (
              <>
                <label htmlFor="target-posting-text">
                  채용 공고 본문
                  <textarea
                    id="target-posting-text"
                    ref={pastedInputRef}
                    className="app-input"
                    rows={5}
                    value={pastedText}
                    disabled={creating}
                    onChange={event => setPastedText(event.target.value)}
                  />
                </label>
                <div className="app-register-footer">
                  {levelField('application-pasted-level', pasteLevel, setPasteLevel, creating)}
                  <button
                    type="button" className="app-button app-primary"
                    disabled={creating || !pastedText.trim()}
                    onClick={() => void handleCreate('paste', true)}
                  >
                    {creating && !approving ? <Activity variant="button" label="공고 확인 중" />
                      : <>공고 확인하고 직무 고르기 <ArrowRight size={16} aria-hidden="true" /></>}
                  </button>
                </div>
              </>
            )}

            {method === 'manual' && (
              <>
                {urlInput.trim() && researchBrowser === '' && <ResearchAvailability />}
                {confirmHint && <p className="app-register-notice" role="status">{confirmHint}</p>}
                <div className="app-register-meta-fields">
                  <label htmlFor="target-manual-company">
                    회사 이름
                    <input
                      id="target-manual-company"
                      ref={companyInputRef}
                      className="app-input"
                      value={company}
                      disabled={manualLocked}
                      onChange={event => setCompany(event.target.value)}
                    />
                  </label>
                  <div>
                    <div className="app-register-role">
                      <label htmlFor="target-manual-role">지원 직무</label>
                      {(company.trim() || role.trim()) && (
                        <button
                          type="button" className="app-button app-subtle-button"
                          disabled={manualLocked}
                          onClick={() => {
                            setCompany(role);
                            setRole(company);
                          }}
                        >
                          <ArrowLeftRight size={14} aria-hidden="true" /> 회사·직무 바꾸기
                        </button>
                      )}
                    </div>
                    <input
                      id="target-manual-role"
                      className="app-input"
                      value={role}
                      disabled={manualLocked}
                      onChange={event => setRole(event.target.value)}
                    />
                  </div>
                  {levelField('target-manual-level', level, setLevel, manualLocked)}
                  <label htmlFor="target-manual-deadline">
                    마감일
                    <input
                      id="target-manual-deadline"
                      className="app-input"
                      value={deadline}
                      disabled={manualLocked}
                      onChange={event => setDeadline(event.target.value)}
                      placeholder="날짜 또는 상시채용"
                    />
                    {deadlineUnreadable(deadline) && <span className="app-register-note">{DEADLINE_UNREAD}</span>}
                  </label>
                </div>
                <div className="app-register-body-fields">
                  <label htmlFor="target-manual-posting">
                    공고 본문
                    <textarea
                      id="target-manual-posting"
                      className="app-input"
                      rows={4}
                      value={postingText}
                      disabled={manualLocked}
                      onChange={event => setPostingText(event.target.value)}
                    />
                  </label>
                  <label htmlFor="target-manual-questions">
                    자소서 문항 <span>(한 줄에 하나)</span>
                    <textarea
                      id="target-manual-questions"
                      className="app-input"
                      rows={4}
                      value={questionsRaw}
                      disabled={manualLocked}
                      onChange={event => setQuestionsRaw(event.target.value)}
                    />
                  </label>
                </div>
                {urlInput.trim() && (
                  <label htmlFor="target-manual-url">
                    함께 저장할 공고 주소
                    <input
                      id="target-manual-url"
                      className="app-input"
                      inputMode="url"
                      value={urlInput}
                      disabled={manualLocked}
                      aria-invalid={Boolean(urlError)}
                      aria-describedby={urlError ? 'app-url-error' : undefined}
                      onChange={event => updateUrl(event.target.value)}
                    />
                  </label>
                )}
                <div className="app-register-footer">
                  {urlInput.trim() && (
                    <button type="button" className="app-button" disabled={creating} onClick={handleCreateWithoutUrl}>주소 없이 등록</button>
                  )}
                  <button
                    type="button"
                    className="app-button app-primary"
                    disabled={creating || (!company.trim() && !postingText.trim())}
                    onClick={() => void handleCreate('manual')}
                  >
                    {creating && !approving ? <Activity variant="button" label={manualOnly() ? '등록 중' : '공고 확인 중'} />
                      : <>{manualOnly() ? '등록하고 기업 분석 열기' : '공고 확인하고 직무 고르기'} <ArrowRight size={16} aria-hidden="true" /></>}
                  </button>
                </div>
              </>
            )}

            <p className="app-register-note app-register-images">
              {method === 'url' ? '링크에 빠진 글이나 이미지는 읽은 뒤에 더할 수 있어요.' : '공고가 이미지로 되어 있나요?'}
              <button type="button" className="app-button app-subtle-button" disabled={creating}
                onClick={() => void handleCreate(method, false, true)}>
                <ImagePlus size={15} aria-hidden="true" /> 이미지로 바로 등록
              </button>
            </p>

            {urlError && method !== 'paste' && (
              <p className="app-register-error" id="app-url-error" role="alert">{urlError}</p>
            )}
          </section>
        )}

        {decided && (
          <div className="app-decision-filter" role="group" aria-label="지원 결정으로 고르기">
            {DECISION_FILTERS.map(key => (
              <button key={key} type="button" aria-pressed={filter === key} onClick={() => setDecisionFilter(key)}>
                {key === 'all' ? '전체' : decisionLabels[key]}
                <span>{key === 'all' ? current.length : current.filter(target => decisionOf(target) === key).length}</span>
              </button>
            ))}
          </div>
        )}

        {recent && listView !== 'list' && (
          <ApplicationPipelineBoard
            key={filter}
            view={listView}
            targets={filtered}
            openingId={openingId}
            savingIds={new Set(Object.keys(working))}
            onOpen={id => void loadDetail(id, true, undefined, 'guided')}
            onDecision={(target, status) => void handleDecision(target, status)}
            openButtonRef={openButtonRef}
          />
        )}

        {recent && listView === 'list' && (
          <ul role="list" className="app-feature-list" aria-label="최근 편집한 지원서">
            {renderRow(recent, true)}
          </ul>
        )}

        {listView === 'list' && active.length > 0 && (
          <section className="app-list-section" aria-labelledby="application-active-title">
            <h2 id="application-active-title">다른 지원서 <span>{active.length}</span></h2>
            <div className="app-list">
              <div className="app-list-labels" aria-hidden="true">
                <span>회사 · 직무</span><span>구분</span><span>마감</span><span>진행</span>
              </div>
              <ul role="list">{active.map(target => renderRow(target))}</ul>
            </div>
          </section>
        )}

        {!recent && current.length > 0 && (
          <div className="app-empty">
            <h2>'{decisionLabels[filter === 'all' ? '' : filter]}'로 정한 지원서가 없어요</h2>
            <button type="button" className="app-button" onClick={() => setDecisionFilter('all')}>전체 보기</button>
          </div>
        )}

        {!current.length && (
          <div className="app-empty">
            <FilePlus2 size={26} aria-hidden="true" />
            <h2>{archived.length ? '준비 중인 지원서가 없어요' : '아직 등록한 지원서가 없어요'}</h2>
            <p>{archived.length ? '새 지원서를 추가하거나 보관함에서 다시 꺼낼 수 있어요.' : '채용 공고 주소나 회사 이름으로 첫 지원서를 추가해 보세요.'}</p>
          </div>
        )}

        {archived.length > 0 && (
          <section className="app-archive" aria-label="지원서 보관함">
            <button
              type="button" className="app-button app-archive-toggle"
              ref={archiveButtonRef}
              aria-expanded={showArchived} aria-controls={showArchived ? 'application-archive' : undefined}
              onClick={() => setShowArchived(value => !value)}
            >
              <Archive size={18} aria-hidden="true" /> 보관함 <span>{archived.length}</span>
              <ChevronDown size={16} aria-hidden="true" />
            </button>
            {showArchived && <div id="application-archive" className="app-list"><ul role="list">{archived.map(target => renderRow(target))}</ul></div>}
          </section>
        )}
      </div>
    </div>
  );
};
