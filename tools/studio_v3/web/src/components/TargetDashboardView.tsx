import { notSent } from '../utils/materialPrivacy';
import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  Check,
  ChevronDown,
  ChevronRight,
  Edit3,
  ExternalLink,
  FileText,
  Info,
  NotebookPen,
  Plus,
  RefreshCw,
  Sparkles,
  TriangleAlert,
  X,
} from 'lucide-react';
import { ConflictBanner } from './ConflictBanner';
import { api, ConflictError, keepalivePut, streamAI, type StreamPayload } from '../api';
import { proposalsApi } from '../api_proposals';
import type { SourceItem, TargetIntel, TargetItem, ThemeMode } from '../types';
import { DEADLINE_UNREAD, deadlineUnreadable } from '../deadline';
import type { PendingProposalItem } from '../types_proposals';
import {
  enqueueRecordSave,
  formatSaveError,
  registerSaveGuard,
  type SaveStatus,
} from '../utils/saveGuard';
import { useSavedAgain } from '../utils/savedAgain';
import {
  getActiveRunForScope,
  onBgRunFinished,
  subscribeNavigateToRun,
  useBgRuns,
  useScopeRunning,
  useViewingScope,
} from '../utils/bgRunsStore';
import { useApprovalWaiting } from '../utils/approvalState';
import { requestPosting } from '../utils/postingSession';
import { Activity } from './motion/Activity';
import { WritingLight } from './motion/WritingLight';
import { setUrlRead, takeUrlLook, urlRead, useUrlRead } from '../utils/urlReads';
import { runsApi } from '../api_runs';
import { cancelCollect, CollectProgress } from './CollectProgress';
import { IntelEmptyNotice, usableSources } from './IntelEmptyNotice';
import { CollectedSourcesSection } from './CollectedSourcesSection';
import { CompanyBrief } from './intelligence/CompanyBrief';
import { CompanyDecisionBar, decisionOf } from './CompanyDecisionBar';
import { DartTable } from './DartTable';
import { currentRequirementEvidence } from './FitMappingStep';
import {
  CardDeck,
  CashflowTrio,
  cell,
  chartPoints,
  FinancialTrendChart,
  type ReqRow,
  RequirementBoard,
  RevenueMixChart,
  seriesFromDart,
  sparkValues,
  TermChips,
  TiltCard,
  WatchOuts,
  yearGrowth,
} from './IntelCharts';
import { EiBadge, EiCapsuleTabs, EiCountUp, EiRingGauge, EiSegBar, EiSparkline, type EiTone } from './intelligence/EiKit';
import {
  beginResearchJob, endResearchJob, hasResearchJob, setResearchSteps, stopResearchJob, useResearchSteps,
} from './intelligence/researchJobs';
import { ProposalCard } from './ProposalCard';
import { SaveStatusBadge } from './SaveStatusBadge';
import { TargetIntelCheckBanner } from './TargetIntelCheckBanner';
import { formatDuration } from './WaitNotice';
import { ScopedAiPicker } from './ScopedAiPicker';
import { BrokenAiReply, extractAiReplyIssue, type AiReplyIssue } from './BrokenAiReply';
import {
  browserName,
  type BrowserName,
  ResearchAvailability,
  ResearchPriorityNote,
} from './ResearchAvailability';
import { TargetResult } from './TargetResult';
import { PauseTimer } from '../utils/autosave';
import { characterCount } from '../utils/requestReview';
import './TargetsExtra.css';
import './CompanyDesk.css';

interface Props {
  target: TargetItem;
  sources: SourceItem[];
  jobGroups: { name: string; meaning: string }[];
  agentId: string;
  hasDartKey?: boolean;
  theme: ThemeMode;
  autoRun?: boolean;
  researchBrowser?: BrowserName;
  onResearchBrowser?: (available: BrowserName) => void;
  onConsumedAutoRun?: () => void;
  onReload: (saved?: TargetItem) => Promise<void>;
  onGoMatch?: () => void;
  onGoWrite: () => void;
  onGoSources?: (id?: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function ddayLabel(t: TargetItem): string {
  if (!t.deadline) return '마감 미입력';
  if (/상시|수시/.test(t.deadline)) return '상시채용';
  if (t.dday === null) return t.deadline;
  if (t.dday === 0) return 'D-Day';
  return t.dday > 0 ? `D-${t.dday}` : '마감 지남';
}

function ddayTone(t: TargetItem): EiTone {
  if (t.dday === null || t.dday < 0 || t.dday > 7) return 'idle';
  return t.dday <= 1 ? 'crit' : t.dday <= 3 ? 'watch' : 'info';
}

type IntelView = 'overview' | 'finance' | 'strategy' | 'sources';
const VIEWS: readonly { id: IntelView; label: string }[] = [
  { id: 'overview', label: '한눈에 결정' },
  { id: 'finance', label: '재무 · 사업' },
  { id: 'strategy', label: '직무 · 공략' },
  { id: 'sources', label: '공고 · 원문 출처' },
];
const AXES = [
  ['재무 · 실적 흐름', 'DART 공시에서 확인한 매출과 이익'],
  ['사업 구조 · IR', '무엇으로 돈을 벌고 어디에 투자하는지'],
  ['공고 요건 맞춰 보기', '요건마다 내 경험이 닿는지'],
  ['공략 · 피할 지원동기', '꺼낼 이야기와 빼야 할 뻔한 말'],
] as const;

const list = <T,>(value: T[] | null | undefined): T[] => (Array.isArray(value) ? value.filter((v) => v != null) : []);
/** AI의 글에 섞인 내부 번호는 화면에 내지 않는다. 자료를 찾는 데 쓰는 칸은 그대로 둔다 */
function shownIntel<T>(value: T, key = ''): T {
  if (typeof value === 'string') {
    return (/_ids?$|^url$/.test(key) ? value : value.replace(/[([]?\b(?:src|tgt|out)_[\w-]+[)\]]?/g, '').replace(/ {2,}/g, ' ').trim()) as T;
  }
  if (Array.isArray(value)) return value.map((v) => shownIntel(v, key)) as T;
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shownIntel(v, k)])) as T;
  }
  return value;
}

/** 지표 한 칸. 카드 어디를 눌러도 근거가 있는 자리로 간다 */
const Kpi: React.FC<{ title: string; i: number; to: string; onOpen: () => void; badge?: React.ReactNode; children: React.ReactNode }> = ({
  title, i, to, onOpen, badge, children,
}) => (
  <article className="ei-card ei-kpi cd-kpi" style={cell(3, 6, i)}>
    <div className="ei-head"><h3>{title}</h3>{badge}</div>
    {children}
    <button type="button" className="cd-kpi-open" onClick={onOpen}>{to} <ArrowRight size={13} aria-hidden="true" /></button>
  </article>
);

/** 서버(research_notes.py)의 한도와 같다. 넘친 글을 잘라 저장하지 않고 화면에 알린다. */
const NOTES_LIMIT = 20_000;
/** 서버가 끝의 빈 줄을 떼고 저장한다. 쓰는 중인 글과 견줄 때도 같은 모양으로 맞춘다. */
const savedShape = (text: string) => text.normalize('NFC').trimEnd();

interface ResearchNotesProps {
  target: TargetItem;
  /** 분석을 부탁하기 전에 남은 글을 먼저 저장한다 */
  flushRef: React.MutableRefObject<() => Promise<boolean>>;
  /** 다른 갈래를 보는 사이에 저장이 막히면 이 자리를 열어 보인다 */
  onTrouble: () => void;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

/** 내가 직접 조사한 글. 사용자만 고치고, AI의 답이나 다른 창의 글로 스스로 바꾸지 않는다. 지원할 곳마다 새로 만든다(key). */
const ResearchNotesCard: React.FC<ResearchNotesProps> = ({ target, flushRef, onTrouble, onReload, onNotify }) => {
  const id = useId();
  const [draft, setDraft] = useState(target.user_research_notes || '');
  const draftRef = useRef(draft);
  const [status, setStatus] = useState<SaveStatus>('saved');
  const statusRef = useRef<SaveStatus>('saved');
  const [hint, setHint] = useState('');
  useSavedAgain(status);
  const dirty = useRef(false);
  const seq = useRef(0);
  const base = useRef(target);
  const mounted = useRef(true);
  const [timer] = useState(() => new PauseTimer());
  const [conflict, setConflict] = useState<TargetItem | null>(null);
  const conflictRef = useRef<TargetItem | null>(null);
  const showConflict = (value: TargetItem | null) => {
    conflictRef.current = value;
    setConflict(value);
  };
  const mark = (next: SaveStatus, why = '') => {
    statusRef.current = next;
    setStatus(next);
    setHint(why);
  };
  const count = characterCount(draft);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      timer.stop();
    };
  }, [timer]);

  useEffect(() => {
    if (dirty.current || conflictRef.current) return;
    base.current = target;
    const saved = target.user_research_notes || '';
    // 끝에 친 빈칸이나 줄바꿈만 다르면 쓰던 자리를 지킨다
    if (savedShape(draftRef.current) === savedShape(saved)) return;
    draftRef.current = saved;
    setDraft(saved);
  }, [target.user_research_notes, target.updated_at]);

  const save = async (silent = true): Promise<boolean> => {
    timer.stop();
    if (conflictRef.current) return false;
    if (!dirty.current) return true;
    if (characterCount(savedShape(draftRef.current)) > NOTES_LIMIT) {
      const msg = `조사 메모는 ${NOTES_LIMIT.toLocaleString()}자까지 저장할 수 있어요. 조금 줄여 주세요.`;
      mark('failed', msg);
      onTrouble();
      if (!silent) onNotify(msg, true);
      return false;
    }
    mark('saving');
    try {
      const saved = await enqueueRecordSave('target:' + target.id, async () => {
        if (conflictRef.current) return false;
        if (!dirty.current) return true;
        // 앞선 저장을 기다리는 사이에 더 적은 글까지 담는다
        const mine = seq.current;
        base.current = await api.updateTarget(base.current, { user_research_notes: savedShape(draftRef.current) });
        if (seq.current === mine) dirty.current = false;
        return true;
      });
      if (!saved || !mounted.current) return saved;
      if (!dirty.current) mark('saved');
      await onReload();
      return true;
    } catch (e: any) {
      if (!mounted.current) return false;
      if (e instanceof ConflictError && e.current?.id === target.id) showConflict(e.current);
      onTrouble();
      const msg = formatSaveError(e, '조사 메모를 저장하지 못했어요.');
      mark('failed', msg);
      if (!silent) onNotify(msg, true);
      return false;
    }
  };
  const saveRef = useRef(save);
  saveRef.current = save;
  flushRef.current = () => saveRef.current(true);

  useEffect(
    () =>
      registerSaveGuard(`research-notes:${target.id}`, {
        isDirty: () => dirty.current,
        isFailed: () => statusRef.current === 'failed' && !conflictRef.current,
        isConflicted: () => Boolean(conflictRef.current),
        flushNow: () => saveRef.current(true),
        flushKeepalive: () => {
          keepalivePut(`/targets/${encodeURIComponent(target.id)}`, {
            user_research_notes: savedShape(draftRef.current),
            expected_updated_at: base.current.updated_at,
          });
        },
        retryFailed: () => saveRef.current(true),
        place: '내 기업조사 메모',
      }),
    [target.id],
  );

  const change = (value: string) => {
    draftRef.current = value;
    setDraft(value);
    dirty.current = true;
    seq.current += 1;
    if (conflictRef.current) return;
    mark('saving');
    timer.start(() => void saveRef.current(true), 800);
  };

  return (
    <section id="sec-my-research" className="cd-notes" aria-labelledby={`${id}-title`}>
      <div className="cd-notes-head">
        <h2 id={`${id}-title`}>
          <NotebookPen size={19} aria-hidden="true" /> 내가 직접 조사한 기업 메모 · 인사이트
        </h2>
        {(draft || status !== 'saved') && (
          <SaveStatusBadge status={status} errorHint={hint} onRetry={() => void save(false)} />
        )}
      </div>
      <p id={`${id}-help`} className="cd-notes-help">
        AI가 조사한 내용에 현직자 이야기나 따로 알아본 인사이트를 보태고 싶을 때만 적어 주세요. 안 적어도 AI가 공고와 공식 자료를 직접 조사해요.
      </p>
      {conflict && (
        <ConflictBanner
          serverPreview={conflict.user_research_notes}
          serverUpdatedAt={conflict.updated_at}
          getMyTextToCopy={() => draftRef.current}
          onLoadServer={async () => {
            const asked = conflictRef.current;
            const at = seq.current;
            const fresh = await api.getTarget(target.id).catch(() => null);
            if (!mounted.current || conflictRef.current !== asked) return;
            if (!fresh) {
              onNotify('저장된 메모를 읽지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
              return;
            }
            if (seq.current !== at) {
              onNotify('불러오는 사이에 더 적은 글이 있어 그대로 두었어요. 바꾸려면 다시 눌러 주세요.', true);
              return;
            }
            base.current = fresh;
            dirty.current = false;
            draftRef.current = fresh.user_research_notes || '';
            setDraft(draftRef.current);
            showConflict(null);
            mark('saved');
            await onReload();
          }}
          onOverwriteMine={async () => {
            base.current = conflict;
            showConflict(null);
            await save(false);
          }}
        />
      )}
      <textarea
        className="cd-notes-input"
        aria-labelledby={`${id}-title`}
        aria-describedby={`${id}-help ${id}-count`}
        aria-invalid={count > NOTES_LIMIT || undefined}
        rows={7}
        value={draft}
        placeholder={'증권사 리포트 핵심, 현직자 커피챗 메모, 최근 기사와 전략 요약, 이 회사의 진짜 숙제…\n알고 있는 것을 편하게 적거나 붙여 넣어 주세요.'}
        onChange={(e) => change(e.target.value)}
        onBlur={() => {
          if (dirty.current && !conflictRef.current) void save(false);
        }}
      />
      <p id={`${id}-count`} className="cd-notes-count" data-over={count > NOTES_LIMIT || undefined}>
        {count.toLocaleString()} / {NOTES_LIMIT.toLocaleString()}자
        {count > NOTES_LIMIT && ' · 넘친 만큼 줄이면 저장돼요'}
      </p>
    </section>
  );
};

export const RESEARCH_STEPS = [
  'DART · KIND 공시와 공식 자료 수집',
  '회사 · 직무 핵심 웹 자료 탐색',
  '핵심 원문 정독 및 팩트 대조',
  'AI 기업조사 리포트 초안 작성',
] as const;

export function researchStageIndex(stage: string, analyzing: boolean, _seconds: number): number {
  if (analyzing) return 3;
  if (/읽기|정독|대조|공식 사이트 확인/.test(stage)) return 2;
  if (/AI 웹검색|추가|사업구조|뉴스룸|IR|전략/.test(stage)) return 1;
  if (/OpenDART|공시|재무|검색/.test(stage)) return 0;
  // 경과 시간은 시계에만 쓴다. 단계가 오기 전에는 첫 단계로 표시한다.
  return 0;
}

export const TargetDashboardView: React.FC<Props> = ({
  target,
  sources,
  jobGroups,
  agentId,
  hasDartKey,
  theme,
  autoRun,
  researchBrowser,
  onResearchBrowser,
  onConsumedAutoRun,
  onReload,
  onGoMatch,
  onGoWrite,
  onNotify,
}) => {
  const deskId = useId();
  const deskRef = useRef<HTMLDivElement>(null);
  // 자료 모으기부터 AI 분석까지는 화면이 아니라 지원할 곳에 묶여 있어요. 다른 화면에 다녀와도 그대로 보여요
  const jobSteps = useResearchSteps(target.id);
  const running = jobSteps !== undefined;
  const steps = jobSteps ?? [];
  const intelScope = `target:${target.id}:intel`;
  const bgIntelRaw = useScopeRunning(intelScope);
  const settledIntelRunIdsRef = useRef<Set<string>>(new Set());
  const [, setSettledIntelTick] = useState(0);
  const markIntelRunSettled = (rid?: string | null) => {
    if (!rid) return;
    if (!settledIntelRunIdsRef.current.has(rid)) {
      settledIntelRunIdsRef.current.add(rid);
      setSettledIntelTick((n) => n + 1);
    }
  };
  const activeBgIntelRun = bgIntelRaw ? getActiveRunForScope(intelScope) : null;
  const bgIntelRunning = Boolean(
    activeBgIntelRun && !settledIntelRunIdsRef.current.has(activeBgIntelRun.run_id),
  );
  const { active: bgActiveRuns } = useBgRuns();
  const collectRun = bgActiveRuns.find((r) => r.scope_key === `target:${target.id}:collect`) || null;
  const intelBusy = running || bgIntelRunning;
  const researchActive = intelBusy || Boolean(collectRun);
  const approvalWaiting = useApprovalWaiting(`target:${target.id}`);
  const [elapsedSec, setElapsedSec] = useState(0);
  useEffect(() => {
    if (!researchActive || approvalWaiting) {
      if (!researchActive) setElapsedSec(0);
      return;
    }
    // 돌아온 화면은 0초부터 다시 세지 않고, 실행이 알려 준 시간부터 이어 세요
    const known = Math.floor((activeBgIntelRun || collectRun)?.elapsed_sec || 0);
    const timer = window.setTimeout(() => setElapsedSec((s) => Math.max(s + 1, known)), 1000);
    return () => window.clearTimeout(timer);
  }, [researchActive, approvalWaiting, elapsedSec]);
  useViewingScope(
    `target:${target.id}:intel`,
    `target:${target.id}:collect`,
    `target:${target.id}:read-url`,
  );
  const [lastRunSec, setLastRunSec] = useState<number | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [pendingProposals, setPendingProposals] = useState<PendingProposalItem[]>([]);
  const [openingDraft, setOpeningDraft] = useState(false);
  const [reviewedIntel, setReviewedIntel] = useState(false);
  const nextStepRef = useRef<HTMLButtonElement>(null);
  const focusNextAfterReview = useRef(false);
  const [view, setView] = useState<IntelView>('overview');
  const panelsRef = useRef<HTMLDivElement>(null);
  const [showPosting, setShowPosting] = useState(false);
  const [showRawSources, setShowRawSources] = useState(false);
  const flushNotesRef = useRef<() => Promise<boolean>>(async () => true);
  const [reanalyzeOpen, setReanalyzeOpen] = useState(false);
  // 자료 더하기를 열어 둔 지원할 곳. ask 가 바뀔 때마다 주소 칸으로 옮겨요
  const [adder, setAdder] = useState({ id: '', ask: 0 });
  const showUserAdder = adder.id === target.id;
  const urlNews = useUrlRead(target.id, (read) => read.fresh);
  const [postingDraft, setPostingDraft] = useState(target.posting_text || '');
  const [postingSaveState, setPostingSaveState] = useState<SaveStatus>('saved');
  useSavedAgain(postingSaveState);
  const [postingSaveErr, setPostingSaveErr] = useState('');
  const postingDraftRef = useRef(postingDraft);
  postingDraftRef.current = postingDraft;
  const postingDirtyRef = useRef(false);
  const postingSeqRef = useRef(0);
  const postingBase = useRef(target);
  const metaBase = useRef(target);
  const [postingConflict, setPostingConflict] = useState<TargetItem | null>(null);
  const postingConflictRef = useRef<TargetItem | null>(null);
  const showPostingConflict = (value: TargetItem | null) => {
    postingConflictRef.current = value;
    setPostingConflict(value);
  };
  const [postingTimer] = useState(() => new PauseTimer());
  const postingSaveStateRef = useRef<SaveStatus>('saved');
  postingSaveStateRef.current = postingSaveState;

  // 공고 원문과 주소를 바꿀 때는 상단의 공고 확인 창에서 함께 검토한다.
  const [editingMeta, setEditingMeta] = useState(false);
  const [metaCo, setMetaCo] = useState(target.company);
  const [metaRole, setMetaRole] = useState(target.role);
  const [metaJg, setMetaJg] = useState(target.job_group || '');
  const metaJgPicked = useRef(false);
  const [metaSaving, setMetaSaving] = useState(false);
  const metaSaveRef = useRef<HTMLButtonElement>(null);
  const metaTriggerRef = useRef<HTMLButtonElement | null>(null);
  const metaCompanyRef = useRef<HTMLInputElement>(null);
  const restoreMetaFocus = useRef(false);
  useEffect(() => {
    if (editingMeta) metaCompanyRef.current?.focus();
  }, [editingMeta]);
  useEffect(() => {
    if (!editingMeta && !metaSaving && restoreMetaFocus.current) {
      restoreMetaFocus.current = false;
      if (document.activeElement === document.body) metaTriggerRef.current?.focus({ preventScroll: true });
    }
  }, [editingMeta, metaSaving]);
  useEffect(() => {
    if (!metaSaving && document.activeElement === document.body) metaSaveRef.current?.focus();
  }, [metaSaving]);
  const [metaDl, setMetaDl] = useState(target.deadline || '');
  const [openingPosting, setOpeningPosting] = useState(false);
  const postingOpen = useRef(false);
  const [researchAfterSave, setResearchAfterSave] = useState<TargetItem | null>(null);
  const pendingRead = useRef(0);

  const autoRanRef = useRef(false);
  const mountedRef = useRef(true);
  const targetIdRef = useRef(target.id);
  /** 이 화면이 답을 직접 받고 있는 조사. 떠났다 돌아온 화면은 뒤에서 도는 것으로 보여요 */
  const ownsStream = useRef(false);
  const approvingRef = useRef(false);
  const runIdRef = useRef(runId);
  const streamGenRef = useRef(0);
  targetIdRef.current = target.id;
  runIdRef.current = runId;

  /** 서버가 이미 받은 실행은 서버가 이어 가요. 아직 보내기 전이면 끊지 않아야 다음 단계로 이어져요 */
  const leaveStream = (tid: string) => {
    if (ownsStream.current && (runIdRef.current || approvingRef.current)) {
      api.detachStream(`target:${tid}:intel`, runIdRef.current);
    }
    ownsStream.current = false;
    approvingRef.current = false;
  };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamGenRef.current += 1;
      leaveStream(targetIdRef.current);
    };
  }, []);

  useEffect(() => {
    const curId = target.id;
    autoRanRef.current = false;
    setIntelReplyIssue(null);
    setPendingProposals([]);
    setOpeningDraft(false);
    setReviewedIntel(false);
    focusNextAfterReview.current = false;
    setView('overview');
    setShowPosting(false);
    setShowRawSources(false);
    restoreMetaFocus.current = false;
    setEditingMeta(false);
    setReanalyzeOpen(false);
    return () => {
      streamGenRef.current += 1;
      leaveStream(curId);
      setRunId(null);
    };
  }, [target.id]);

  useEffect(() => {
    return onBgRunFinished((run) => {
      if (run.scope_key === `target:${target.id}:intel`) {
        void openDrafts(target.id);
        if (
          !ownsStream.current &&
          !settledIntelRunIdsRef.current.has(run.run_id) &&
          run.status === 'error'
        ) {
          void api
            .getChat(`target:${target.id}:intel`)
            .then((chat) => {
              if (!mountedRef.current || targetIdRef.current !== target.id) return;
              const last = [...(chat.messages || [])].reverse().find((m) => m.role === 'assistant');
              const issue = last ? extractAiReplyIssue(last.patches) : null;
              if (issue) setIntelReplyIssue(issue);
              else if (run.error_message) {
                setIntelReplyIssue({ kind: 'v3-incomplete-reply', message: run.error_message });
              }
            })
            .catch(() => {});
        }
      }
      const read = urlRead(target.id);
      if (
        run.scope_key === `target:${target.id}:read-url` &&
        run.results &&
        !read.busy &&
        run.run_id !== read.runId
      ) {
        setUrlRead(target.id, { runId: run.run_id, results: run.results, fresh: true });
        void onReload();
      }
    });
  }, [target.id]);

  // 읽는 중이거나 아직 못 본 결과가 있으면 자료 더하기를 열어 둬요
  useEffect(() => {
    if (urlNews || urlRead(target.id).busy) setAdder({ id: target.id, ask: 0 });
  }, [target.id, urlNews]);

  // 알림의 '보러 가기'로 왔으면 읽은 결과가 있는 자리로 내려가요
  useEffect(() => {
    const look = () => {
      if (takeUrlLook(target.id)) openUserAdder();
    };
    look();
    return subscribeNavigateToRun(look);
  }, [target.id]);

  const lastTargetIdRef = useRef<string | null>(null);
  useEffect(() => {
    const isNewTarget = lastTargetIdRef.current !== target.id;
    lastTargetIdRef.current = target.id;
    if (isNewTarget) {
      postingTimer.stop();
      postingSeqRef.current++;
      showPostingConflict(null);
      postingDirtyRef.current = false;
      setPostingSaveState('saved');
      setPostingSaveErr('');
    }
    if (isNewTarget || !postingDirtyRef.current) {
      postingBase.current = target;
      setPostingDraft(target.posting_text || '');
    }
    if (isNewTarget || !editingMetaRef.current) {
      metaBase.current = target;
      setMetaCo(target.company);
      setMetaRole(target.role);
      setMetaJg(target.job_group || '');
      metaJgPicked.current = false;
      setMetaDl(target.deadline || '');
    }
  }, [target.id, target.updated_at, editingMeta]);

  const loadPendingIntel = async (tid: string) => {
    const sequence = ++pendingRead.current;
    try {
      const pend = await proposalsApi.listPending(`target:${tid}:intel`);
      const drafts = (pend.items || []).filter((x) => x.kind === 'v3-target-intel' && !x.stale_reason);
      if (mountedRef.current && sequence === pendingRead.current && targetIdRef.current === tid) {
        setPendingProposals(drafts);
      }
      return drafts;
    } catch {
      return null;
    }
  };

  /** 도착한 초안을 불러오는 동안 '아직 조사 전' 화면으로 돌아가 보이지 않게 해요 */
  const openDrafts = async (tid: string) => {
    if (mountedRef.current && targetIdRef.current === tid) setOpeningDraft(true);
    const drafts = await loadPendingIntel(tid);
    if (mountedRef.current && targetIdRef.current === tid) setOpeningDraft(false);
    return drafts;
  };

  useEffect(() => {
    if (!autoRun) void loadPendingIntel(target.id);
  }, [target.id]);

  // 다른 화면에 다녀오는 사이에도 자료 더하기는 이어져요. 끝난 것을 이 화면에 다시 읽어 와요
  const addingSource = useUrlRead(target.id, (read) => read.busy || read.saving);
  const inheritedAdd = useRef(addingSource);
  useEffect(() => {
    if (addingSource || !inheritedAdd.current) return;
    inheritedAdd.current = false;
    void onReload().catch(() => {});
  }, [addingSource]);

  const isDark = theme === 'tomoshibi';
  const intel = useMemo(() => shownIntel<TargetIntel | null>(target.intel), [target.intel]);
  const collected = target.collected;
  const browser = researchBrowser ?? (collected ? browserName(collected) : undefined);
  const noSearch = browser !== undefined && browser !== 'Aside';
  const saveMeta = async () => {
    if (!metaCo.trim()) {
      onNotify('회사명은 비워 둘 수 없어요.', true);
      return;
    }
    const was = metaBase.current;
    const now = {
      company: metaCo.trim(),
      role: metaRole.trim(),
      job_group: metaJg,
      deadline: metaDl.trim(),
    };
    const patch = Object.fromEntries(
      Object.entries(now).filter(([k, v]) => v !== (was[k as keyof typeof now] || '')),
    );
    const groupOf = (t: { job_group?: string }) => t.job_group || '';
    if ('role' in patch && metaJgPicked.current && metaJg) patch.job_group = metaJg;
    const carry = (latest: TargetItem) =>
      'role' in patch && !('job_group' in patch) && groupOf(latest) !== groupOf(was)
        ? { job_group: latest.job_group }
        : {};
    setMetaSaving(true);
    try {
      const saved = Object.keys(patch).length ? await api.updateTarget(was, patch, carry) : was;
      closeMeta();
      await onReload();
      const regrouped = !('job_group' in patch) && groupOf(saved) !== groupOf(was);
      onNotify(
        `기업 · 공고 정보를 저장했어요.${regrouped ? ` 지금 직무군: ${saved.job_group || '자동 분류'}` : ''}`,
      );
    } catch (e: any) {
      if (e instanceof ConflictError) {
        onNotify(
          '다른 창에서 지원 정보를 고쳤어요. 지금 편집한 내용을 따로 복사한 뒤 정보를 다시 열어 주세요.',
          true,
        );
        await onReload();
        return;
      }
      onNotify(formatSaveError(e, '정보를 저장하지 못했어요.'), true);
    } finally {
      setMetaSaving(false);
    }
  };

  const savePostingNow = async (silent = false): Promise<boolean> => {
    postingTimer.stop();
    if (postingConflictRef.current) return false;
    const textToSave = postingDraftRef.current;
    if (!postingDirtyRef.current && textToSave === (target.posting_text || '')) {
      setPostingSaveState('saved');
      return true;
    }
    const mySeq = postingSeqRef.current;
    setPostingSaveState('saving');
    setPostingSaveErr('');
    try {
      const saved = await enqueueRecordSave('target:' + target.id, async () => {
        if (postingConflictRef.current || targetIdRef.current !== target.id) return false;
        let groupBefore = postingBase.current.job_group || '';
        const updated = await api.updateTarget(
          postingBase.current,
          { posting_text: textToSave },
          (latest) => {
            groupBefore = latest.job_group || '';
            return {};
          },
        );
        if (targetIdRef.current !== updated.id) return false;
        postingBase.current = updated;
        if (editingMetaRef.current && groupBefore === (metaBase.current.job_group || '')) {
          metaBase.current = { ...metaBase.current, job_group: updated.job_group };
          if (!metaJgPicked.current) setMetaJg(updated.job_group || '');
        }
        return true;
      });
      if (!saved || !mountedRef.current || targetIdRef.current !== target.id) return false;
      if (postingSeqRef.current === mySeq) {
        postingDirtyRef.current = false;
        setPostingSaveState('saved');
      }
      await onReload();
      if (!silent) onNotify('공고 원문을 저장했어요.');
      return true;
    } catch (e: any) {
      if (!mountedRef.current || targetIdRef.current !== target.id) return false;
      if (e instanceof ConflictError && e.current?.id === target.id) {
        showPostingConflict(e.current);
        setShowPosting(true);
        setView('sources');
      }
      const msg = formatSaveError(e, '공고 원문을 저장하지 못했어요.');
      postingDirtyRef.current = true;
      setPostingSaveState('failed');
      setPostingSaveErr(msg);
      if (!silent) onNotify(msg, true);
      return false;
    }
  };

  const handlePostingChange = (val: string) => {
    setPostingDraft(val);
    postingDraftRef.current = val;
    postingDirtyRef.current = true;
    postingSeqRef.current += 1;
    if (postingConflictRef.current) return;
    setPostingSaveState('saving');
    postingTimer.start(() => void savePostingNow(true), 800);
  };

  const editingMetaRef = useRef(editingMeta);
  editingMetaRef.current = editingMeta;
  const metaDirtyRef = useRef(false);
  metaDirtyRef.current =
    editingMeta &&
    (metaCo !== metaBase.current.company ||
      metaRole !== metaBase.current.role ||
      metaJg !== (metaBase.current.job_group || '') ||
      metaDl !== (metaBase.current.deadline || ''));

  useEffect(() => {
    return registerSaveGuard(`dashboard:${target.id}`, {
      isDirty: () => postingDirtyRef.current || metaDirtyRef.current,
      isFailed: () => postingSaveStateRef.current === 'failed' && !postingConflictRef.current,
      isConflicted: () => !!postingConflictRef.current,
      isStreaming: () => hasResearchJob(target.id),
      onAbortStreamBeforeLeave: () => {
        streamGenRef.current += 1;
        ownsStream.current = false;
        stopResearchJob(target.id);
        const rid = runIdRef.current;
        setRunId(null);
        api.cancelStream(`target:${target.id}:intel`, rid);
        onNotify('다른 화면으로 이동해 기업 분석을 중단했어요.');
      },
      flushNow: async () => {
        if (postingDirtyRef.current) return savePostingNow(true);
        return true;
      },
      flushKeepalive: () => {
        if (postingDirtyRef.current) {
          keepalivePut(`/targets/${encodeURIComponent(target.id)}`, {
            posting_text: postingDraftRef.current,
            expected_updated_at: postingBase.current.updated_at,
          });
        }
      },
      retryFailed: () => savePostingNow(true),
    });
  }, [target.id]);

  const [intelReplyIssue, setIntelReplyIssue] = useState<AiReplyIssue | null>(null);

  const runAnalysis = async (reuseCollected = false, initialExcluded?: string[]) => {
    if (hasResearchJob(target.id) || bgIntelRunning) return;
    setReanalyzeOpen(false);
    if (metaDirtyRef.current) {
      setView('sources');
      onNotify('바꾼 회사와 직무 정보를 먼저 저장해 주세요.', true);
      return;
    }
    if (postingConflictRef.current) {
      setShowPosting(true);
      setView('sources');
      onNotify('겹친 공고 원문을 먼저 확인해 주세요.', true);
      return;
    }
    const reqTargetId = target.id;
    const reqScope = `target:${reqTargetId}:intel`;
    const reqGen = ++streamGenRef.current;
    const leftNote = (why?: string) => `'${target.company}' 기업조사를 이어 가지 못했어요. ${why || '지원서를 열어 다시 시작해 주세요.'}`;
    const isStale = () =>
      !mountedRef.current || targetIdRef.current !== reqTargetId || streamGenRef.current !== reqGen;
    setLastRunSec(null);
    setRunId(null);
    setIntelReplyIssue(null);
    const existingSources = (collected?.sources || []).filter((s) => !s?.other_company && !s?.outdated);
    const willReuse = reuseCollected;
    const analyzingStep = `${target.job_group || '지원 직무'} 관점 핵심 포인트와 공고 요건을 정리하고 있어요…`;
    const job = beginResearchJob(
      reqTargetId,
      willReuse
        ? [
            existingSources.length
              ? `모아 둔 기업 자료 ${existingSources.length}건을 그대로 써요`
              : '공고 본문과 현재 확보된 자료를 사용해요',
            analyzingStep,
          ]
        : [
            noSearch
              ? '연결한 AI 웹검색과 OpenDART 공시로 공개 기업 자료를 찾고 있어요…'
              : '회사 홈페이지와 공시를 찾아 제품, 고객 사례, 채용 자료를 확인하고 있어요…',
          ],
    );
    if (!job) return;
    ownsStream.current = true;
    const release = () => {
      endResearchJob(job);
      if (!isStale()) ownsStream.current = false;
    };
    try {
      // 서버는 저장된 공고와 메모를 읽는다. 쓰던 글을 먼저 저장해야 이번 분석에 들어간다.
      const saveDrafts = async () => {
        if (postingDirtyRef.current && !(await savePostingNow(true))) {
          throw new Error('공고 원문이 저장되면 다시 분석해 주세요.');
        }
        if (!(await flushNotesRef.current())) {
          throw new Error('내 조사 메모가 저장되면 다시 분석해 주세요.');
        }
      };
      await saveDrafts();
      if (job.stopped) return;
      let col = collected;
      if (!willReuse) {
        const res = await api.collectTargetIntel(reqTargetId);
        if (job.stopped) return;
        if (res.run_id && !isStale()) void runsApi.ack(res.run_id);
        col = res.collected;
        if (col) onResearchBrowser?.(browserName(col));
        // 떠난 화면은 다시 읽을 것이 없어요. 돌아온 화면은 CollectProgress 가 읽어요
        if (!isStale()) await onReload();
        if (job.stopped) return;
        const c: NonNullable<typeof col>['counts'] = col?.counts || { dart: 0, kind: 0, fetched_pages: 0, total_sources: 0 };
        if (col?.empty_reason && !usableSources(col) && !postingDraftRef.current.trim() && !(target.user_research_notes || '').trim()) {
          if (isStale()) onNotify(`'${target.company}' 기업 자료를 찾지 못해 AI 분석은 시작하지 않았어요.`);
          return;
        }
        const firstStep = col?.empty_reason
          ? col.kept_previous
            ? `전에 모은 ${col.kept_previous}건을 써요`
            : usableSources(col) > 0
              ? `넣어 둔 자료 ${usableSources(col)}건을 써요`
              : '공고와 적어 둔 정보로 기업조사를 이어가요'
          : col?.research_engine === 'ai_web_search'
            ? `AI 웹검색(${col.research_agent || 'AI'}) ${c.ai_web_sources || 0}건 · DART ${c.dart}건 · 원문 ${c.fetched_pages}건을 모았어요`
            : col && browserName(col) !== 'Aside'
              ? `OpenDART 공시 ${c.dart}건을 받았어요`
              : `회사 공식 페이지 ${c.official_pages ?? 0}건 · 외부 본문 ${c.external_pages ?? c.fetched_pages}건 · 검색 요약 ${c.summaries ?? 0}건 · 이전 자료 ${c.previous ?? 0}건`;
        setResearchSteps(job, [firstStep, analyzingStep]);
      }

      const payload: StreamPayload = {
        mode: 'target_intel',
        scope_key: reqScope,
        target_id: reqTargetId,
        agent: agentId,
        message: `${target.company} ${target.role} 공고와 모아 둔 기업 자료를 바탕으로 기업 분석과 직무 필수 핵심 지식을 정리해 줘.`,
        exclude_items: initialExcluded || [],
      };
      // 자료를 모으는 사이에 더 적은 글도 저장해 함께 읽는다
      if (!willReuse && !isStale()) await saveDrafts();
      if (job.stopped) return;
      // 화면을 떠났으면 이 화면이 아는 것이 옛것일 수 있어, 저장된 회사와 직무를 다시 확인하고 보낸다
      const now = isStale() ? await api.getTarget(reqTargetId) : postingBase.current;
      if (job.stopped) return;
      if ((!isStale() && metaDirtyRef.current) || now.company !== target.company || now.role !== target.role) {
        throw new Error('자료를 모으는 사이 지원 정보가 바뀌어 보내지 않았어요. 저장한 뒤 다시 분석해 주세요.');
      }
      // 처음 보내는 지원할 곳이면 streamAI 가 승인 창을 한 번 띄우고, 승인한 뒤에는 바로 보낸다
      let accIntelDraft = '';
      await streamAI(payload, {
        onApprovalWait: (waiting) => {
          if (!isStale()) approvingRef.current = waiting;
        },
        onMeta: (m) => {
          if (isStale()) return;
          setRunId(m.run_id);
          setLastRunSec(m.last_seconds ?? null);
        },
        onDelta: (c) => {
          if (isStale()) return;
          accIntelDraft += c;
        },
        onReset: () => {
          if (isStale()) return;
          accIntelDraft = '';
        },
        onDone: async (res) => {
          if (res.run_id) markIntelRunSettled(res.run_id);
          const left = isStale();
          release();
          if (left) return;
          setRunId(null);
          await openDrafts(reqTargetId);
          if (isStale()) return;
          const replyIssue = extractAiReplyIssue(res.patches);
          if (replyIssue) {
            setIntelReplyIssue(replyIssue);
            onNotify(replyIssue.message, true);
            return;
          }
          const hasIntelPatch = (res.patches || []).some((p) => p.kind === 'v3-target-intel');
          if (hasIntelPatch) {
            setIntelReplyIssue(null);
            onNotify(`'${target.company}' 기업 분석 초안이 도착했어요. 확인하고 받기를 눌러 주세요.`);
          } else {
            setIntelReplyIssue({
              kind: 'v3-broken-patch',
              message: '초안의 모양이 깨져서 카드로 만들지 못했어요.',
              rawText: (res.text || accIntelDraft || '').trim(),
            });
            onNotify('초안의 모양이 깨져서 카드로 만들지 못했어요.', true);
          }
        },
        onError: (err) => {
          if (err.run_id) markIntelRunSettled(err.run_id);
          const left = isStale();
          release();
          if (left) {
            // 서버까지 간 실행의 실패는 뒤에서 끝난 작업 알림이 말해요. 보내지도 못한 것만 여기서 알려요
            if (!job.stopped && !err.run_id) onNotify(leftNote(err.message), !err.cancelled);
            return;
          }
          setRunId(null);
          const declined =
            Boolean((err as any)?.approvalDeclined) ||
            (Boolean(err?.cancelled) && String(err?.message || '').includes('승인하지 않아 보내지 않았어요'));
          if (notSent(err.code)) {
            setIntelReplyIssue(null);
            onNotify(err.message, true);
            return;
          }
          if (declined) {
            setIntelReplyIssue(null);
            onNotify('보내지 않았어요.');
            return;
          }
          if (!err.cancelled) {
            const issue = extractAiReplyIssue(err.patches) || {
              kind: 'v3-incomplete-reply' as const,
              message: 'AI가 답을 끝내지 못했어요.',
              detail: err.message || '',
              rawText: accIntelDraft.trim(),
              ...(payload.exclude_items?.length ? { asked: { exclude_items: payload.exclude_items } } : {}),
            };
            setIntelReplyIssue(issue);
            onNotify(err.message || 'AI가 답을 끝내지 못했어요.', true);
          }
        },
      });
    } catch (e: any) {
      if (job.stopped) return;
      const left = isStale();
      release();
      if (!left) setRunId(null);
      const declined =
        Boolean((e as any)?.approvalDeclined) ||
        (e as any)?.code === 'approval_cancelled' ||
        String(e?.message || '').includes('승인하지 않아 보내지 않았어요');
      if (declined) {
        setIntelReplyIssue(null);
        onNotify('보내지 않았어요.');
        return;
      }
      onNotify(left ? leftNote(e?.message) : e?.message || '기업 자료를 수집하지 못했어요.', true);
    } finally {
      release();
      if (!isStale()) approvingRef.current = false;
    }
  };

  const openPosting = async (fetchUrl = false) => {
    if (postingOpen.current || researchActive || hasResearchJob(target.id) || metaSaving) return;
    if (metaDirtyRef.current || postingConflictRef.current) {
      setView('sources');
      if (postingConflictRef.current) setShowPosting(true);
      onNotify('먼저 수정 중인 지원 정보와 공고 원문을 확인해 주세요.', true);
      return;
    }
    postingOpen.current = true;
    setOpeningPosting(true);
    const here = () => mountedRef.current && targetIdRef.current === target.id;
    try {
      if (postingDirtyRef.current && !(await savePostingNow(true))) return;
      if (!(await flushNotesRef.current()) || !here()) return;
      const base = await api.getTarget(target.id);
      if (!here()) return;
      const result = await requestPosting({ target: base, input: {}, fetchUrl: fetchUrl && !!base.url });
      if (!here()) return;
      if (!result) {
        await onReload();
        return;
      }
      const saved = result.target;
      pendingRead.current++;
      setPendingProposals([]);
      setIntelReplyIssue(null);
      setReviewedIntel(false);
      setShowPosting(false);
      setView('overview');
      setEditingMeta(false);
      if (result.research) setResearchAfterSave(saved);
      else onNotify('공고를 반영했어요. 작성한 서류와 연결한 경험은 그대로예요.');
      await onReload(saved).catch(() => onNotify('공고는 저장했어요. 목록은 다시 열어 확인해 주세요.', true));
      if (here()) void loadPendingIntel(saved.id);
    } catch (err) {
      if (here()) onNotify((err as Error).message || '공고를 열지 못했어요.', true);
    } finally {
      postingOpen.current = false;
      if (mountedRef.current) setOpeningPosting(false);
    }
  };

  // 저장 전의 직무를 담은 함수로 수집을 시작하지 않는다. 새 지원서가 화면에 반영되어야 한다.
  useEffect(() => {
    if (!researchAfterSave) return;
    const saved = researchAfterSave;
    if (target.id === saved.id && target.updated_at < saved.updated_at) return;
    setResearchAfterSave(null);
    if (target.id !== saved.id) return;
    if (target.role !== saved.role || target.company !== saved.company || target.url !== saved.url ||
        target.posting_text !== saved.posting_text) {
      onNotify('저장 후 공고가 또 바뀌었어요. 확인한 뒤 다시 조사해 주세요.', true);
      return;
    }
    void runAnalysis(false);
  }, [researchAfterSave, target.id, target.updated_at]);

  const companyUnnamed = new Set(['', '회사 미정', '회사미정', '새 기업']).has(String(target.company || '').normalize('NFC').trim());

  useEffect(() => {
    if (!autoRun) { autoRanRef.current = false; return; }
    if (!autoRanRef.current) {
      autoRanRef.current = true;
      if (running || bgIntelRunning) { onConsumedAutoRun?.(); return; }
      if (companyUnnamed) {
        onConsumedAutoRun?.();
        setEditingMeta(true);
        onNotify('먼저 지원할 회사 이름을 입력해 주세요.');
        return;
      }
      const tid = target.id;
      void openDrafts(tid).then((drafts) => {
        if (!mountedRef.current || targetIdRef.current !== tid) return;
        // 다른 탭으로 떠난 경우에는 다음에 이 지원서를 열 때 초안을 먼저 확인한다.
        onConsumedAutoRun?.();
        if (!drafts) {
          onNotify('앞선 분석 초안을 확인하지 못했어요. 기업조사 화면에서 다시 시도해 주세요.', true);
          return;
        }
        if (drafts.length) reveal(`${deskId}-drafts`, 'h2');
        else void runAnalysis(false);
      });
    }
  }, [autoRun, running, bgIntelRunning, companyUnnamed]);

  const reveal = (id: string, focus?: string | true) => {
    const tid = target.id;
    window.setTimeout(() => {
      if (!mountedRef.current || targetIdRef.current !== tid) return;
      const section = document.getElementById(id);
      if (!section || !deskRef.current?.contains(section)) return;
      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      section.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
      const focusTarget = focus === true ? section : focus ? section.querySelector<HTMLElement>(focus) : null;
      focusTarget?.focus({ preventScroll: true });
    }, 40);
  };

  /** 갈래를 바꾼다. 아래로 내려가 있었으면 새 갈래의 처음부터 보인다 */
  const openView = (next: IntelView) => {
    setView(next);
    const tid = target.id;
    window.setTimeout(() => {
      const panels = panelsRef.current;
      if (!mountedRef.current || targetIdRef.current !== tid || !panels) return;
      if (panels.getBoundingClientRect().top < (deskRef.current?.querySelector('.cd-cmd-bar')?.getBoundingClientRect().bottom ?? 0)) {
        panels.scrollIntoView({ block: 'start' });
      }
    }, 0);
  };

  const toggleMeta = (e: React.MouseEvent<HTMLButtonElement>) => {
    metaTriggerRef.current = e.currentTarget;
    if (editingMeta) closeMeta();
    else setEditingMeta(true);
  };

  const closeMeta = () => {
    restoreMetaFocus.current = true;
    setEditingMeta(false);
  };

  const openUserAdder = () => {
    setReanalyzeOpen(false);
    setView('sources');
    setShowRawSources(true);
    setAdder((prev) => ({ id: target.id, ask: prev.ask + 1 }));
    reveal('sec-collected-sources');
  };

  const handleAbortAnalysis = () => {
    if (stopping) return;
    setStopping(true);
    const stopped = () => {
      if (mountedRef.current) setStopping(false);
    };
    if (runIdRef.current || bgIntelRunning) {
      const activeId = runIdRef.current || getActiveRunForScope(intelScope)?.run_id;
      if (!activeId) stopped();
      else void api.cancelAI(activeId).finally(() => {
        markIntelRunSettled(activeId);
        stopped();
      });
    } else {
      streamGenRef.current += 1;
      ownsStream.current = false;
      stopResearchJob(target.id);
      setRunId(null);
      void cancelCollect(target.id)
        .catch(() => false)
        .then((collecting) => {
          stopped();
          onNotify(
            collecting
              ? '자료 모으기를 그만뒀어요. 전에 모아 둔 자료는 그대로예요.'
              : '기업 분석을 중단했어요.',
          );
        });
      api.cancelStream(`target:${target.id}:intel`, null);
    }
  };

  const collectedMatchedCount = usableSources(collected);
  const reqRows: ReqRow[] = (
    [['필수', intel?.posting_breakdown?.must_haves], ['우대', intel?.posting_breakdown?.nice_to_haves]] as const
  ).flatMap(([tier, items]) =>
    list(items).flatMap((item) => {
      const text = String((typeof item === 'string' ? item : item.text) || '').trim();
      if (!text) return [];
      const source = typeof item === 'string' ? undefined : sources.find(s => s.id === item.source_id);
      const { status, detail } = currentRequirementEvidence(item, source);
      return [{ tier, text, status, evidence: detail }];
    }),
  );
  const reqTotal = reqRows.length;
  const reqMet = reqRows.filter((r) => r.status === '충족').length;
  const reqPartial = reqRows.filter((r) => r.status === '보강 필요').length;
  const reqGap = reqTotal - reqMet - reqPartial;

  const summary = intel?.company_summary;
  const dartTable = collected?.dart_table;
  const written = list(summary?.financial_series);
  const finSeries = chartPoints(written).points.length ? written : seriesFromDart(dartTable);
  const { points: finPoints } = chartPoints(finSeries);
  const hasFinChart = finPoints.length > 0;
  const revMix = list(summary?.revenue_mix).filter((s) => s.segment);
  const lastFin = finPoints[finPoints.length - 1] || [...finSeries].reverse().find((d) => d.revenue_label);
  const lastOp = [...finSeries].reverse().find((d) => d.op_label || typeof d.op_num === 'number');
  const growth = yearGrowth(finPoints, finPoints.length - 1);
  const spark = sparkValues(finPoints);
  const cf = summary?.cashflow_health;
  const hasMeaningfulCf = Boolean(
    cf &&
      ([cf.operating, cf.investing, cf.financing].some((v) => v === '+' || v === '-') ||
        (cf.verdict && !/미기재|미확인/.test(cf.verdict))),
  );
  const hasUserIntel = (collected?.sources || []).some((s: any) =>
    Boolean(s?.user_added || s?.kind === '내가 넣은 자료'),
  );
  const vizSourceNote = collected?.opendart_enabled
    ? hasUserIntel
      ? 'OpenDART 공시 · 모은 자료 · 내가 넣은 자료'
      : 'OpenDART 공시 · 모은 기업 자료'
    : hasUserIntel
      ? '모은 기업 자료 · 내가 넣은 자료'
      : '모아 둔 기업 자료';
  const vizAsOfLabel = collected?.collected_at
    ? `${String(collected.collected_at).slice(0, 10)} 수집`
    : undefined;

  const dartUrl = collected?.dart_url || 'https://dart.fss.or.kr/dsab001/main.do';
  const kindUrl =
    collected?.kind_url || 'https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage';
  const sminfoUrl = collected?.sminfo_url || 'https://sminfo.mss.go.kr/';
  const stockCode = collected?.stock_code || '';
  const naverUrl = /^[0-9A-Z]{6}$/i.test(stockCode)
    ? `https://finance.naver.com/item/main.naver?code=${stockCode}`
    : 'https://finance.naver.com/';

  const plainName = (name?: string) => (name || '').replace(/\(주\)|㈜|주식회사|\s/g, '').toLowerCase();
  const gatheredFor =
    (collected?.sources || []).some((s: any) => !(s?.user_added || s?.kind === '내가 넣은 자료')) &&
    plainName(collected?.company) !== plainName(target.company)
      ? collected?.company
      : '';

  const disclosures = list(summary?.recent_disclosures);
  const competitorMarket = summary?.competitor_and_market;
  const strategicFocus = list(summary?.strategic_focus);
  const roleMustKnows = list(intel?.role_must_knows);
  const officialTerms = list(summary?.official_terms);
  const attackPoints = list(intel?.strategy?.attack_points);
  const watchOuts = list(intel?.strategy?.watch_outs);
  const interviewQuestions = list(intel?.strategy?.interview_questions);

  const researchEngineLabel =
    collected?.research_engine === 'aside'
      ? 'Aside 심층 수집'
      : collected?.research_engine === 'ai_web_search'
        ? `AI 웹검색 폴백${collected.research_agent ? ` (${collected.research_agent})` : ''}`
        : collected?.research_engine === 'opendart_only'
          ? 'OpenDART 공시'
          : '';

  const hasSavedResult = Boolean(target.result?.result || target.result?.interview_date);
  const resultSummary = [target.result?.result, target.result?.interview_date].filter(Boolean).join(' · ');

  const postingTrimmed = postingDraft.trim();
  const postingPreview = postingTrimmed.length > 520 ? `${postingTrimmed.slice(0, 520).trimEnd()}…` : postingTrimmed;
  const mission = intel?.posting_breakdown?.mission;
  const companySummary = summary?.one_liner;
  const analysisIsEmpty = Boolean(collected?.empty_reason && !collectedMatchedCount);
  const showCollectionNotice = Boolean(collected?.empty_reason && (!noSearch || analysisIsEmpty));
  const canReuse = Boolean(collectedMatchedCount || postingTrimmed);
  const unreadDeadline = target.dday === null && deadlineUnreadable(target.deadline || '');
  const deadlineBadge = ddayLabel(target);
  const postingEditorOpen = showPosting || Boolean(postingConflict) || postingSaveState !== 'saved';
  const postingLink = target.url && /^https?:\/\//i.test(target.url) ? target.url : '';
  const researchReady =
    target.research_ready ?? Boolean(target.has_intel || intel || target.user_research_notes?.trim());
  useEffect(() => {
    if (!researchReady || !reviewedIntel || !focusNextAfterReview.current || !nextStepRef.current) return;
    focusNextAfterReview.current = false;
    if (document.activeElement === document.body) nextStepRef.current.focus();
  }, [researchReady, reviewedIntel, researchActive, pendingProposals.length]);
  const startAnalysis = () => void runAnalysis(false);
  const analyzingPhase = bgIntelRunning || Boolean(runId) || steps.length >= 2;
  const researchStepIdx = researchStageIndex(collectRun?.stage || '', analyzingPhase, elapsedSec);
  const statusOnly = approvalWaiting ? '승인 창에서 보낼 내용을 확인해 주세요.' : stopping ? '조사를 멈추고 있어요' : '';
  const researchStatusText = collectRun?.stage
    ? `자료를 모으는 중 · ${collectRun.stage}`
    : steps.length > 0
      ? steps[steps.length - 1]
      : '공시와 공식 자료를 바탕으로 기업조사 리포트 초안을 정리하고 있어요.';
  const analysisLabel = researchActive
    ? approvalWaiting ? '승인 기다림' : '조사 중'
    : openingDraft
      ? '초안 확인 중'
    : pendingProposals.length > 0
      ? `검토할 초안 ${pendingProposals.length}건`
      : intel
        ? '저장된 분석 있음'
        : analysisIsEmpty
          ? '수집 결과 확인 필요'
          : '분석 전';
  const showHero = !intel && !researchActive && !openingDraft && pendingProposals.length === 0;
  const analysisModelPicker = !companyUnnamed && (
    <ScopedAiPicker scopeKey={`target:${target.id}`} disabled={researchActive || openingDraft || stopping || approvalWaiting} />
  );
  const panel: IntelView = intel ? view : 'sources';
  const decision = decisionOf(target.decision_status);
  // 요건이 없으면 비율을 지어내지 않고, 판단에 쓸 자료가 몇 가지 모였는지만 센다
  const ready = [
    ['공고 원문', Boolean(postingTrimmed)],
    ['기업 자료', collectedMatchedCount > 0],
    ['실적', Boolean(lastFin)],
    ['공식 용어', officialTerms.length > 0],
    ['직무 지식', roleMustKnows.length > 0],
  ] as const;
  const readyCount = ready.filter(([, on]) => on).length;
  const goMatch = () => (onGoMatch ?? onGoWrite)();
  const openSourceList = () => {
    setView('sources');
    setShowRawSources(true);
    reveal('sec-collected-sources');
  };
  const brief = pendingProposals[0]?.research_brief ?? target.research_brief;
  const briefPanel = brief && (
    <CompanyBrief brief={brief} onSources={openSourceList} onAdd={openUserAdder}
      disabled={researchActive || openingDraft || stopping} />
  );

  const metaEditor = (
    <section id={`${deskId}-meta`} hidden={!editingMeta} className="cd-panel cd-meta" aria-labelledby={`${deskId}-meta-heading`}>
      {editingMeta && (
        <>
          <h2 id={`${deskId}-meta-heading`}>지원 정보 수정</h2>
          <form onSubmit={(e) => { e.preventDefault(); void saveMeta(); }}>
            <fieldset disabled={metaSaving}>
              <div className="cd-meta-grid">
                <label>회사명
                  <input ref={metaCompanyRef} className="input" value={metaCo} onChange={(e) => setMetaCo(e.target.value)} />
                </label>
                <label>지원 직무
                  <input className="input" disabled={!!target.posting_focus} value={metaRole} onChange={(e) => setMetaRole(e.target.value)} />
                </label>
                <label>직무군
                  <select
                    className="select"
                    value={metaJg}
                    onChange={(e) => {
                      metaJgPicked.current = true;
                      setMetaJg(e.target.value);
                    }}
                  >
                    <option value="">자동 분류</option>
                    {metaJg && !jobGroups.some((jg) => jg.name === metaJg) && <option>{metaJg}</option>}
                    {jobGroups.map((jg) => <option key={jg.name} value={jg.name}>{jg.name}</option>)}
                  </select>
                </label>
                <label>마감일
                  <input
                    className="input"
                    value={metaDl}
                    onChange={(e) => setMetaDl(e.target.value)}
                    placeholder="YYYY-MM-DD 또는 상시채용"
                  />
                  {(metaDl === target.deadline ? unreadDeadline : deadlineUnreadable(metaDl)) && <small>{DEADLINE_UNREAD}</small>}
                </label>
              </div>
              <div className="cd-meta-foot">
                <span>공고 주소와 모집 직무는 위의 채용 공고에서 바꿀 수 있어요.</span>
                <div className="cd-actions">
                  <button type="button" className="cd-button cd-secondary" onClick={closeMeta}>취소</button>
                  <button type="submit" className="cd-button cd-primary" aria-busy={metaSaving} ref={metaSaveRef}>
                    {metaSaving ? <Activity variant="button" label="저장 중" /> : <><Check size={16} aria-hidden="true" /> 저장</>}
                  </button>
                </div>
              </div>
            </fieldset>
          </form>
        </>
      )}
    </section>
  );
  const externalLinks = (
    <nav className="cd-disclosures" aria-label="외부 공시 사이트">
      {[
        ['DART', dartUrl], ['KIND', kindUrl], ['SMINFO', sminfoUrl], ['네이버 증권', naverUrl],
      ].map(([label, href]) => (
        <a key={label} className="cd-button cd-secondary" href={href} target="_blank" rel="noreferrer">
          {label} <ExternalLink size={13} aria-hidden="true" />
        </a>
      ))}
    </nav>
  );
  const cashflowCard = (i: number) => hasMeaningfulCf && (
    <section className="ei-card" style={cell(5, 12, i)} aria-label="현금흐름">
      <div className="ei-head"><h3>현금흐름</h3></div>
      <CashflowTrio cashflow={cf} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />
    </section>
  );
  const hasMarket = Boolean(list(competitorMarket?.competitors).length || competitorMarket?.edge || competitorMarket?.risk || strategicFocus.length);
  const hasBusiness = hasMarket || revMix.length > 0;
  const businessCard = (c: number, i: number) => (
    <section className="ei-card" style={cell(c, 12, i)} aria-label="사업 구조와 시장">
      <div className="ei-head"><h3>사업 구조와 시장</h3></div>
      {revMix.length > 0 && <RevenueMixChart segments={revMix} isDark={isDark} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />}
      {strategicFocus.length > 0 && (
        <div className="cd-block">
          <h4>집중하는 방향</h4>
          <ul className="cd-chips">{strategicFocus.map((f, n) => <li key={n} className="cd-focus">{f}</li>)}</ul>
        </div>
      )}
      {(competitorMarket?.edge || competitorMarket?.risk) && (
        <ul className="cd-signals">
          {competitorMarket.edge && <li><EiBadge tone="ok">강점</EiBadge><span>{competitorMarket.edge}</span></li>}
          {competitorMarket.risk && <li><EiBadge tone="watch">과제</EiBadge><span>{competitorMarket.risk}</span></li>}
        </ul>
      )}
      {list(competitorMarket?.competitors).length > 0 && <p className="cd-source">주요 경쟁사 {list(competitorMarket?.competitors).join(' · ')}</p>}
      {!hasBusiness && <p className="cd-empty">모은 자료에서 사업 비중과 시장 이야기를 찾지 못했어요.</p>}
    </section>
  );
  const wordsCard = (c: number, i: number) => (
    <section className="ei-card" style={cell(c, 12, i)} aria-label="쓸 말과 피할 말">
      <div className="ei-head"><h3>쓸 말과 피할 말</h3></div>
      <TermChips terms={officialTerms} />
      <WatchOuts items={watchOuts} />
      {!officialTerms.length && !watchOuts.length && <p className="cd-empty">정리된 공식 용어와 피할 말이 아직 없어요.</p>}
    </section>
  );
  const attackDeck = (i: number) => (
    <CardDeck
      title="공략 포인트"
      style={cell(interviewQuestions.length ? 6 : 12, 12, i)}
      items={attackPoints.filter((a) => a.title).map((a) => ({
        title: a.title, lead: a.why_company_cares, tag: a.source_title ? `꺼낼 경험 · ${a.source_title}` : '', more: a.how_to_frame, moreLabel: '이렇게 풀어요',
      }))}
    />
  );
  const questionDeck = (i: number) => (
    <CardDeck
      title="예상 면접 질문"
      style={cell(attackPoints.length ? 6 : 12, 12, i)}
      items={interviewQuestions.filter((q) => q.question).map((q) => ({ title: q.question, more: q.hint, moreLabel: '답변 방향' }))}
    />
  );

  const nextByReport = reviewedIntel || Boolean(intel && panel === 'overview');
  const nextStep = !researchActive && (researchReady || pendingProposals.length > 0) && (
    <footer className="cd-next" data-still={nextByReport || undefined} aria-label="다음 할 일">
      <p role="status">
        {researchReady ? (
          <><Check size={16} aria-hidden="true" /> {intel ? 'AI 기업조사를 저장했어요.' : '추가 조사 메모를 저장했어요.'}</>
        ) : '도착한 AI 기업조사 초안을 먼저 검토해 주세요.'}
      </p>
      {researchReady ? (
        <button ref={nextStepRef} type="button" className="cd-button cd-primary" onClick={goMatch}>
          기업조사 완료 · 2단계 나 × 회사 매칭으로 <ArrowRight size={18} aria-hidden="true" />
        </button>
      ) : (
        <button type="button" className="cd-button cd-primary" onClick={() => reveal(`${deskId}-drafts`, 'h2')}>
          AI 조사 초안 확인하기 <ArrowRight size={18} aria-hidden="true" />
        </button>
      )}
    </footer>
  );

  return (
    <div className="company-desk ei-scope" ref={deskRef}>
      <header className="cd-cmd-bar ei-glass">
        <div className="cd-cmd-id">
          <h1><span className="ei-sr">AI 기업조사 · </span>{target.company || '회사 미입력'}{target.role && <small>{target.role}</small>}</h1>
          <div className="cd-cmd-tags">
            <EiBadge tone={ddayTone(target)}>{deadlineBadge}</EiBadge>
            {researchEngineLabel && <EiBadge tone="info" className="cd-cmd-engine">{researchEngineLabel}</EiBadge>}
          </div>
        </div>
        {intel && <EiCapsuleTabs tabs={VIEWS} active={view} onChange={openView} ariaLabel="기업조사 갈래" />}
        {!showHero && analysisModelPicker}
        {!researchActive && (
          <button
            type="button"
            className="cd-button cd-secondary cd-cmd-run"
            data-first={showHero || undefined}
            disabled={openingDraft}
            onClick={() => {
              if (companyUnnamed) {
                setEditingMeta(true);
                onNotify('먼저 지원할 회사 이름을 입력해 주세요.');
                return;
              }
              startAnalysis();
            }}
          >
            {companyUnnamed ? <><Edit3 size={15} aria-hidden="true" /> 회사 이름 입력</> : showHero ? <><Sparkles size={15} aria-hidden="true" /> AI 기업조사 시작</> : <><RefreshCw size={15} aria-hidden="true" /> 다시 조사</>}
          </button>
        )}
      </header>

      <section className="cd-posting-tools" aria-label="채용 공고 확인">
        <div>
          <strong><FileText size={16} aria-hidden="true" /> 채용 공고</strong>
          {target.posting_focus ? <span>
            {target.posting_focus.role_count > 1 && `모집 직무 ${target.posting_focus.role_count}개 중 `}
            {target.role} · 업무 {target.posting_focus.duties.length} · 필수 {target.posting_focus.required.length} · 우대 {target.posting_focus.preferred.length}
          </span> : <span>{target.posting_text ? '읽어 온 내용과 지원 직무를 확인하세요.' : '주소, 글, 이미지로 업무와 지원 조건을 확인하세요.'}</span>}
        </div>
        <div className="cd-actions">
          {target.url && <button className="cd-button cd-secondary" type="button"
            disabled={researchActive || openingPosting || metaSaving} onClick={() => void openPosting(true)}>
            <RefreshCw size={15} aria-hidden="true" /> 공고 다시 읽기
          </button>}
          <button type="button" className="cd-button cd-secondary" disabled={researchActive || openingPosting || metaSaving}
            onClick={() => void openPosting()}>
            {openingPosting ? <Activity variant="button" label="공고 확인 중" />
              : target.url || target.posting_text ? '직무 선택 · 글과 이미지 보완' : '공고 추가'}
          </button>
        </div>
      </section>
      <CompanyDecisionBar key={`decision:${target.id}`} target={target} onReload={onReload} onNotify={onNotify} />

      {showHero && (
        <TiltCard className="cd-ai-hero" label="AI 기업조사 시작">
          <div className="cd-ai-hero-copy">
            <span className="cd-ai-eyebrow"><Sparkles size={14} aria-hidden="true" /> 1단계 · AI 자동 기업조사</span>
            <h2>{companyUnnamed ? '지원할 회사 이름을 먼저 알려 주세요' : `AI가 ${target.company} 기업조사를 직접 정리해 드려요`}</h2>
            <p>
              {companyUnnamed
                ? '아직 회사 이름이 정해지지 않았어요. 회사 이름이나 공고 주소를 입력하면 AI가 공식 자료를 직접 조사해 정리해 드려요.'
                : 'AI가 공고와 공식 자료를 직접 조사해 정리해 드려요. 다 되면 한 화면에서 보고 지원할지 정할 수 있어요.'}
            </p>
            <div className="cd-actions">
              {companyUnnamed ? (
                <button
                  type="button"
                  className="cd-button cd-primary"
                  aria-expanded={editingMeta}
                  aria-controls={`${deskId}-meta`}
                  disabled={metaSaving}
                  onClick={toggleMeta}
                >
                  <Edit3 size={17} aria-hidden="true" />
                  회사 정보 입력하기
                </button>
              ) : (<>
                <button type="button" className="cd-button cd-primary" onClick={startAnalysis}>
                  <Sparkles size={17} aria-hidden="true" />
                  AI 기업조사 바로 시작하기
                </button>
                {analysisModelPicker}
              </>)}
              <button type="button" className="cd-button cd-secondary" onClick={openUserAdder}>
                <Plus size={15} aria-hidden="true" /> 참고 자료 추가
              </button>
              {!companyUnnamed && (
                <button
                  type="button"
                  className="cd-button cd-quiet"
                  aria-expanded={editingMeta}
                  aria-controls={`${deskId}-meta`}
                  disabled={metaSaving}
                  onClick={toggleMeta}
                >
                  <Edit3 size={14} aria-hidden="true" /> 회사 · 지원 정보 고치기
                </button>
              )}
            </div>
          </div>
          <ol className="cd-axes" aria-label="AI가 정리할 네 가지">
            {AXES.map(([name, what]) => <li key={name}><strong>{name}</strong><span>{what}</span></li>)}
          </ol>
        </TiltCard>
      )}
      {showHero && metaEditor}

      {gatheredFor && (
        <p className="cd-notice" role="status">
          자료를 모을 때 사용한 회사명은 ‘{gatheredFor}’예요. 다른 회사라면 자료를 다시 모아 주세요.
        </p>
      )}
      {collected?.browser_notice && !collected.empty_reason && <p className="cd-notice" role="status">{collected.browser_notice}</p>}

      <CollectProgress targetId={target.id} expecting={running} onFinished={onReload} onNotify={onNotify} />

      {(intelBusy || intelReplyIssue || showCollectionNotice) && (
        <section id={`${deskId}-analysis`} className="cd-stack" aria-label="기업 분석 진행 상황" tabIndex={-1}>
          {running && (
            <div className="cd-run" role="status" aria-live="polite">
              {steps.map((s, i) => (
                <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  {i === 0 && collected?.empty_reason && steps.length > 1 ? (
                    <TriangleAlert size={14} style={{ color: 'var(--warn)' }} aria-hidden="true" />
                  ) : i < steps.length - 1 ? (
                    <Check size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" />
                  ) : approvalWaiting ? (
                    <Info size={14} aria-hidden="true" />
                  ) : collectRun && !stopping ? (
                    // 자료를 모으는 표시는 바로 위 CollectProgress 가 맡아요
                    <ChevronRight size={14} aria-hidden="true" />
                  ) : (
                    <Activity variant="icon" label="" />
                  )}
                  <span>{(i === steps.length - 1 && statusOnly) || s}</span>
                </div>
              ))}
              {lastRunSec !== null && lastRunSec >= 1 && (
                <span style={{ fontSize: 12, color: 'var(--mute)' }}>
                  지난번 정리는 {formatDuration(lastRunSec)} 걸렸어요.
                </span>
              )}
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="button" className="cd-button cd-secondary" disabled={stopping} aria-busy={stopping} onClick={handleAbortAnalysis}>
                  {stopping ? <Activity variant="button" label="멈추는 중" /> : <><X size={12} aria-hidden="true" /> 중단하기</>}
                </button>
              </div>
            </div>
          )}

          {!running && bgIntelRunning && (
            <div className="cd-run" role="status" aria-live="polite">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                {approvalWaiting ? <Info size={14} aria-hidden="true" /> : <Activity variant="icon" label="" />}
                <span>{statusOnly || 'AI가 기업조사를 진행하고 있어요. 끝나면 리포트 초안이 바로 나타나요.'}</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="button" className="cd-button cd-secondary" disabled={stopping} aria-busy={stopping} onClick={handleAbortAnalysis}>
                  {stopping ? <Activity variant="button" label="멈추는 중" /> : <><X size={12} aria-hidden="true" /> 중단하기</>}
                </button>
              </div>
            </div>
          )}

          {!intelBusy && intelReplyIssue && (
            <BrokenAiReply
              issue={intelReplyIssue}
              disabled={intelBusy}
              onRetry={(_txt, asked) =>
                void runAnalysis(true, Array.isArray(asked?.exclude_items) ? asked.exclude_items : undefined)
              }
            />
          )}

          <IntelEmptyNotice
            collected={collected}
            analyzed={Boolean(intel)}
            busy={researchActive || openingDraft}
            browser={browser}
            hasDartKey={hasDartKey}
            onAddSource={openUserAdder}
            onRetry={() => void runAnalysis(false)}
            onAnalyze={() => void runAnalysis(true)}
          />
        </section>
      )}

      {collected?.review_needed && !researchActive && !pendingProposals.length && (
        <p className="cd-research-note" role="status">회사 자료나 공고가 달라져 이전 분석을 잠시 제외했어요. 지금 자료로 다시 조사해 주세요. 쓰던 서류는 그대로예요.</p>
      )}
      {!intel && !pendingProposals.length && collected && !researchActive && !openingDraft && briefPanel}
      {openingDraft && !researchActive && !pendingProposals.length && (
        <Activity variant="panel" label="조사 초안을 확인하고 있어요" />
      )}

      {pendingProposals.length > 0 && (
        <section id={`${deskId}-drafts`} className="cd-stack" aria-labelledby={`${deskId}-drafts-heading`}>
          <h2 id={`${deskId}-drafts-heading`} tabIndex={-1}>검토할 AI 기업조사 초안</h2>
          {pendingProposals[0]?.research_brief && briefPanel}
          {pendingProposals.map((pp) => (
            <ProposalCard
              key={pp.proposal_id}
              proposal={pp}
              currentTarget={target}
              sources={sources}
              onError={(msg) => onNotify(msg, true)}
              guard={{
                version: () => target.updated_at,
                onConflict: async () => {
                  await onReload();
                  onNotify(
                    '그사이 이 지원할 곳의 내용이나 자료가 바뀌었어요. 최신 내용을 불러왔으니, 바뀔 곳을 다시 보고 받아 주세요.',
                    true,
                  );
                },
              }}
              onDecided={async (action, response) => {
                if (!mountedRef.current || targetIdRef.current !== target.id) return;
                setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pp.proposal_id));
                if (action === 'discard') {
                  onNotify('기업 분석 초안을 버렸어요.');
                  return;
                }
                const drafts = document.getElementById(`${deskId}-drafts`);
                focusNextAfterReview.current = document.activeElement === document.body ||
                  Boolean(drafts?.contains(document.activeElement));
                setReviewedIntel(true);
                const saved = response?.result?.id === target.id ? response.result : undefined;
                await onReload(saved).catch((error) => {
                  if (!saved) throw error;
                  if (mountedRef.current) onNotify('기업 분석을 저장했어요. 지원서 목록은 새로 읽지 못했어요.', true);
                });
              }}
            />
          ))}
        </section>
      )}
      {nextByReport && nextStep}

      {/* 숫자 · 공시 검증 경고 배너 (유지 필수) */}
      <TargetIntelCheckBanner
        key={`check:${target.id}`}
        target={target}
        sources={sources}
        running={running}
        onReload={onReload}
        onNotify={onNotify}
      />

      <div className="cd-panels" ref={panelsRef}>
      {intel && panel === 'overview' && (
        <section id="sec-intel" className="cd-view" role="tabpanel" aria-labelledby={`${deskId}-intel`}>
          <div className="cd-view-head">
            <h2 id={`${deskId}-intel`}>AI 기업조사 요약</h2>
            <small>{[vizSourceNote, vizAsOfLabel].filter(Boolean).join(' · ')}</small>
          </div>
          {!pendingProposals[0]?.research_brief && briefPanel}
          <details className="cd-more-intel" key={target.id} open={briefPanel ? undefined : true}>
          <summary>회사 개요 · 재무와 공고 요건 자세히 보기</summary>
          <div className="ei-bento">
            <Kpi title="최근 매출" i={0} to="재무 보기" onOpen={() => openView('finance')}
              badge={growth !== null && <EiBadge tone={growth >= 0 ? 'ok' : 'crit'}>{`전년보다 ${growth >= 0 ? '+' : '−'}${Math.abs(growth).toFixed(1)}%`}</EiBadge>}>
              {lastFin ? (
                <>
                  <p className="ei-xl ei-num">{lastFin.revenue_label || `${lastFin.revenue_num?.toLocaleString('ko-KR')}${lastFin.unit || ''}`}</p>
                  <p className="cd-kpi-sub">{lastFin.period} 기준</p>
                  {spark.length > 1 && <EiSparkline values={spark} direction={spark[spark.length - 1] >= spark[0] ? 'up' : 'down'} />}
                </>
              ) : (
                <>
                  <p className="ei-xl cd-none">매출 미확인</p>
                  <p className="cd-kpi-sub">수집 {collectedMatchedCount}건에서 매출을 찾지 못했어요</p>
                </>
              )}
            </Kpi>
            {lastOp || lastFin ? (
              <Kpi title="영업이익" i={1} to="재무 보기" onOpen={() => openView('finance')}
                badge={typeof lastOp?.margin_pct === 'number' && <EiBadge tone={lastOp.margin_pct < 0 ? 'crit' : 'info'}>이익률 {lastOp.margin_pct}%</EiBadge>}>
                <p className={`ei-xl ei-num${lastOp ? '' : ' cd-none'}`}>
                  {lastOp ? lastOp.op_label || `${lastOp.op_num?.toLocaleString('ko-KR')}${lastOp.unit || ''}` : '영업이익 미확인'}
                </p>
                <p className="cd-kpi-sub">{lastOp ? `${lastOp.period} 기준` : '모은 자료에 영업이익이 없어요'}</p>
              </Kpi>
            ) : (
              <Kpi title="공식 용어" i={1} to="용어 보기" onOpen={() => openView('strategy')}>
                <p className="ei-xl"><EiCountUp value={officialTerms.length} />개</p>
                <p className="cd-kpi-sub">회사가 직접 쓰는 말이에요</p>
              </Kpi>
            )}
            <Kpi title="공고 요건 충족 현황" i={2} to="요건 보기" onOpen={() => openView('strategy')}>
              {reqTotal ? (
                <>
                  <p className="ei-xl"><EiCountUp value={reqMet} /><small> / {reqTotal}개 충족</small></p>
                  <p className="cd-kpi-sub">보강 {reqPartial} · 빈칸 {reqGap}</p>
                  <EiSegBar filled={reqTotal > 24 ? Math.floor((reqMet / reqTotal) * 24) : reqMet} total={Math.min(24, reqTotal)} tone="ok" />
                </>
              ) : (
                <>
                  <p className="ei-xl cd-none">요건 미확인</p>
                  <p className="cd-kpi-sub">공고 원문을 넣으면 요건을 정리해요</p>
                </>
              )}
            </Kpi>
            {hasMeaningfulCf ? (
              <Kpi title="현금흐름" i={3} to="재무 보기" onOpen={() => openView('finance')}>
                <CashflowTrio cashflow={cf} compact />
                {cf?.verdict && <p className="cd-kpi-sub">{cf.verdict}</p>}
              </Kpi>
            ) : (
              <Kpi title="내 지원 결정" i={3} to="공고 보기" onOpen={() => openView('sources')}>
                <p className="ei-xl">{decision.label}</p>
                <p className="cd-kpi-sub">{target.decision_memo || (decision.id ? '이유는 아직 적지 않았어요' : '위에서 언제든 정하고 바꿀 수 있어요')}</p>
              </Kpi>
            )}

            {hasFinChart ? (
              <FinancialTrendChart data={finSeries} dartTable={dartTable} style={cell(8, 12, 4)} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />
            ) : (
              <RequirementBoard rows={reqRows} style={cell(8, 12, 4)} onGoMatch={goMatch} />
            )}
            <TiltCard className="ei-card cd-verdict" style={cell(4, 12, 5)} label="이 회사를 한 줄로">
              <h3>{reqTotal ? '공고 요건 충족 비율' : '자료 준비도'}</h3>
              <EiRingGauge
                prism
                size={148}
                value={reqTotal ? (reqMet / reqTotal) * 100 : (readyCount / ready.length) * 100}
                label={reqTotal ? '공고 요건 충족 비율' : '자료 준비도'}
                sublabel={reqTotal ? `${reqTotal}개 중 ${reqMet}개` : `${ready.length}가지 중 ${readyCount}`}
              />
              <p className="cd-source">
                {reqTotal
                  ? '내 경험 기록이 닿는 요건의 비율이에요. 결과를 예측한 숫자가 아니에요.'
                  : `모인 자료: ${ready.filter(([, on]) => on).map(([name]) => name).join(' · ') || '아직 없어요'}`}
              </p>
              {intel.strategy?.one_sentence && <p className="cd-line">{intel.strategy.one_sentence}</p>}
              {companySummary && <p className="cd-copy">{companySummary}</p>}
            </TiltCard>

            {hasBusiness && businessCard(6, 6)}
            {wordsCard(hasBusiness ? 6 : 12, 7)}
            {attackDeck(8)}
            {questionDeck(8)}
          </div>
          </details>
        </section>
      )}

      {intel && panel === 'finance' && (
        <section id="sec-research" className="cd-view" role="tabpanel" aria-labelledby={`${deskId}-finance`}>
          <div className="cd-view-head"><h2 id={`${deskId}-finance`}>재무 · 사업</h2></div>
          {!collected?.opendart_enabled && (
            <div className="cd-research-note">
              <Info size={17} aria-hidden="true" />
              <p>
                {collected?.opendart_has_key
                  ? 'OpenDART에서 이 회사의 공시를 받지 못했어요.'
                  : hasDartKey
                    ? '자료를 다시 모으면 저장한 OpenDART 인증키로 3개년 실적을 가져와요.'
                    : '설정에서 OpenDART 인증키를 추가하면 공시와 3개년 실적을 가져올 수 있어요.'}
              </p>
              <button type="button" className="cd-button cd-quiet" onClick={openUserAdder}>
                <Plus size={15} aria-hidden="true" /> 자료 직접 추가
              </button>
            </div>
          )}
          <div className="ei-bento" id="sec-viz">
            {hasFinChart ? (
              <FinancialTrendChart data={finSeries} style={cell(12, 12, 0)} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />
            ) : (
              <section className="ei-card" style={cell(12)} aria-label="매출 · 영업이익 흐름">
                <div className="ei-head"><h3>매출 · 영업이익 흐름</h3></div>
                <p className="cd-empty">모은 자료 {collectedMatchedCount}건에서 그릴 수 있는 실적 숫자를 찾지 못했어요.</p>
              </section>
            )}
            {Boolean(dartTable?.years?.length) && (
              <section className="ei-card cd-dart" style={cell(hasMeaningfulCf ? 7 : 12, 12, 1)} aria-label="DART 3개년 표">
                {collected?.previous_financials && <p className="cd-source">이전에 받은 재무제표예요. 이번 공시와 기준 연도를 따로 확인해 주세요.</p>}
                <DartTable data={dartTable} />
              </section>
            )}
            {cashflowCard(2)}
            {businessCard(dartTable?.years?.length || !hasMeaningfulCf ? 12 : 7, 3)}
            <section className="ei-card" style={cell(12, 12, 4)} aria-label="최근 공시와 IR">
              <div className="ei-head"><h3>최근 공시와 IR</h3>{externalLinks}</div>
              {disclosures.length ? (
                <ul className="cd-entries">
                  {disclosures.map((d, i) => (
                    <li key={i}>
                      <div className="cd-entry-head">
                        <strong>{d.title}</strong>
                        {/^https?:\/\//i.test(d.url || '') && (
                          <a className="cd-button cd-quiet" href={d.url} target="_blank" rel="noreferrer">
                            원문 <ExternalLink size={13} aria-hidden="true" />
                          </a>
                        )}
                      </div>
                      <small>{[d.source, d.date].filter(Boolean).join(' · ')}</small>
                      {d.impact && <p>{d.impact}</p>}
                    </li>
                  ))}
                </ul>
              ) : <p className="cd-empty">정리된 공시가 아직 없어요. 위의 사이트에서 직접 확인할 수 있어요.</p>}
            </section>
          </div>
        </section>
      )}

      {intel && panel === 'strategy' && (
        <section id="sec-strategy" className="cd-view" role="tabpanel" aria-labelledby={`${deskId}-strategy`}>
          <div className="cd-view-head"><h2 id={`${deskId}-strategy`}>직무 · 공략</h2>{mission && <small>{mission}</small>}</div>
          <div className="ei-bento">
            <RequirementBoard rows={reqRows} style={cell(7, 12, 0)} limit={12} onGoMatch={goMatch} />
            {wordsCard(5, 1)}
            {roleMustKnows.length > 0 && (
              <section id="sec-role" className="ei-card" style={cell(12, 12, 2)} aria-label="직무 핵심 지식">
                <div className="ei-head"><h3>직무 핵심 지식</h3><small className="ei-num">{roleMustKnows.length}개</small></div>
                <ul className="cd-knows">
                  {roleMustKnows.map((item, i) => (
                    <li key={i}>
                      {item.category && <small>{item.category}</small>}
                      <strong>{item.title}</strong>
                      {item.fact && <p>{item.fact}</p>}
                      {item.how_to_use && <p className="cd-use"><b>이렇게 써요</b> {item.how_to_use}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {attackDeck(3)}
            {questionDeck(4)}
          </div>
        </section>
      )}

      {/* 쓰던 글이 사라지지 않게, 이 갈래는 숨길 뿐 걷어 내지 않는다 */}
      <div className="cd-view" hidden={panel !== 'sources'} role={intel ? 'tabpanel' : undefined} aria-label={intel ? '공고 · 원문 출처' : undefined}>
      <div className="cd-brief">
        <section id="sec-posting" className="cd-posting" aria-labelledby={`${deskId}-posting-heading`}>
          <h2 id={`${deskId}-posting-heading`} className="cd-label">
            <FileText size={17} aria-hidden="true" /> 채용 공고
          </h2>
          <p className="cd-posting-title">{mission || target.role || '지원 직무 미입력'}</p>
          {!showPosting && (
            <p className={postingPreview ? 'cd-posting-preview' : 'cd-copy'}>
              {postingPreview || (postingLink ? '원문은 채용 사이트에서 확인할 수 있어요.' : '등록한 공고 원문이 없어요.')}
            </p>
          )}
          <div className="cd-actions">
            <button
              type="button"
              className="cd-button cd-secondary"
              aria-expanded={target.posting_focus ? undefined : showPosting}
              aria-controls={target.posting_focus ? undefined : `${deskId}-posting-input`}
              disabled={!!target.posting_focus && (openingPosting || researchActive || metaSaving)}
              onClick={() => target.posting_focus ? void openPosting() : setShowPosting((v) => !v)}
            >
              {showPosting ? '원문 편집 접기' : postingTrimmed ? '공고 원문 보기 · 수정' : '공고 원문 넣기'}
            </button>
            {postingLink && (
              <a className="cd-button cd-quiet" href={postingLink} target="_blank" rel="noreferrer">
                공고 사이트 <ExternalLink size={14} aria-hidden="true" />
              </a>
            )}
          </div>
          <div hidden={!postingEditorOpen} className="cd-editor">
            <div className="cd-editor-head">
              {showPosting ? (
                <label htmlFor={`${deskId}-posting-text`}>공고 원문 ({postingDraft.length.toLocaleString()}자)</label>
              ) : <span>공고 원문</span>}
              <SaveStatusBadge
                status={postingSaveState}
                errorHint={postingSaveErr}
                onRetry={() => void savePostingNow(false)}
              />
            </div>

            {postingConflict && (
              <ConflictBanner
                serverPreview={postingConflict.posting_text}
                serverUpdatedAt={postingConflict.updated_at}
                getMyTextToCopy={() => postingDraftRef.current}
                onLoadServer={async () => {
                  const asked = postingConflictRef.current;
                  const seq = postingSeqRef.current;
                  const fresh = await api.getTarget(target.id).catch(() => null);
                  if (!mountedRef.current || targetIdRef.current !== target.id) return;
                  if (postingConflictRef.current !== asked) return;
                  if (!fresh) {
                    onNotify('저장된 글을 읽지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
                    return;
                  }
                  if (postingSeqRef.current !== seq) {
                    onNotify(
                      '불러오는 사이에 더 적은 글이 있어 그대로 두었어요. 다른 창의 글로 바꾸려면 다시 눌러 주세요.',
                      true,
                    );
                    return;
                  }
                  postingBase.current = fresh;
                  postingDirtyRef.current = false;
                  postingDraftRef.current = fresh.posting_text || '';
                  setPostingDraft(postingDraftRef.current);
                  setPostingSaveState('saved');
                  setPostingSaveErr('');
                  showPostingConflict(null);
                  await onReload();
                }}
                onOverwriteMine={async () => {
                  postingBase.current = postingConflict;
                  showPostingConflict(null);
                  await savePostingNow();
                }}
              />
            )}

            <div id={`${deskId}-posting-input`} hidden={!showPosting}>
              {showPosting && (
                <textarea
                  id={`${deskId}-posting-text`}
                  className="textarea"
                  rows={7}
                  placeholder="채용 공고 원문을 붙여 넣으세요."
                  value={postingDraft}
                  onChange={(e) => handlePostingChange(e.target.value)}
                  onBlur={() => {
                    if (postingDirtyRef.current && !postingConflictRef.current) {
                      void savePostingNow(false);
                    }
                  }}
                />
              )}
            </div>
          </div>
        </section>

        <aside className="cd-brief-side" aria-label="지원 정보와 분석">
          <div className="cd-side-head">
            <h2 className="cd-label">지원 정보</h2>
            {!showHero && (
              <button
                type="button"
                className="cd-button cd-quiet"
                aria-expanded={editingMeta}
                aria-controls={`${deskId}-meta`}
                disabled={metaSaving}
                onClick={toggleMeta}
              >
                <Edit3 size={14} aria-hidden="true" /> 정보 수정
              </button>
            )}
          </div>
          <dl className="cd-facts">
            <div>
              <dt>마감</dt>
              <dd>
                {target.deadline || '미입력'}
                {target.dday !== null && target.deadline && deadlineBadge !== target.deadline && (
                  <strong className="cd-deadline">{deadlineBadge}</strong>
                )}
                {unreadDeadline && <small>{DEADLINE_UNREAD}</small>}
              </dd>
            </div>
            {target.job_group && <div><dt>직무군</dt><dd>{target.job_group}</dd></div>}
          </dl>

          <div className="cd-analysis-action">
            <div className="cd-side-head">
              <h2 className="cd-label">기업 분석</h2>
              <span className="cd-analysis-state">
                {((researchActive && !approvalWaiting) || openingDraft) && <Activity variant="icon" label="" />} {analysisLabel}
              </span>
            </div>
            {pendingProposals.length > 0 && (
              <button type="button" className="cd-button cd-secondary" onClick={() => reveal(`${deskId}-drafts`, 'h2')}>
                분석 초안 검토 <ArrowRight size={15} aria-hidden="true" />
              </button>
            )}
            {researchActive ? intelBusy && (
              <button type="button" className="cd-button cd-quiet" onClick={() => reveal(`${deskId}-analysis`, true)}>
                진행 상황 보기 <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : !intel && !pendingProposals.length && analysisIsEmpty ? (
              <button type="button" className="cd-button cd-quiet" onClick={() => reveal(`${deskId}-analysis`, true)}>
                수집 결과 보기 <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : (
              <div className="cd-actions">
                <details
                  className="cd-menu"
                  open={reanalyzeOpen}
                  onToggle={(e) => setReanalyzeOpen(e.currentTarget.open)}
                  onKeyDown={(e) => {
                    if (e.key !== 'Escape' || !e.currentTarget.open) return;
                    e.preventDefault();
                    setReanalyzeOpen(false);
                    e.currentTarget.querySelector('summary')?.focus();
                  }}
                >
                  <summary className="cd-button cd-quiet">
                    {intel || pendingProposals.length > 0 ? '다시 분석' : '다른 방법'}
                    <ChevronDown size={15} aria-hidden="true" />
                  </summary>
                  <div className="cd-menu-panel">
                    <button type="button" className="cd-button cd-quiet" disabled={!canReuse} onClick={() => void runAnalysis(true)}>
                      <Sparkles size={15} aria-hidden="true" /> {intel || pendingProposals.length > 0 ? '있는 자료로 다시 분석' : '있는 자료로만 분석'}
                    </button>
                    <button type="button" className="cd-button cd-quiet" onClick={() => void runAnalysis(false)}>
                      <RefreshCw size={15} aria-hidden="true" /> 자료 새로 모아 분석
                    </button>
                    <button type="button" className="cd-button cd-quiet" onClick={openUserAdder}>
                      <Plus size={15} aria-hidden="true" /> 기업 자료 추가
                    </button>
                  </div>
                </details>
              </div>
            )}
          </div>
        </aside>
      </div>

      {!showHero && metaEditor}

      <section className="cd-tools" aria-labelledby={`${deskId}-tools`}>
        <h2 id={`${deskId}-tools`}>기업 자료와 후속 작업</h2>
        <div className="cd-library">
          <div id="sec-raw" className="cd-library-sources">
            <CollectedSourcesSection
              collected={collected}
              open={showRawSources}
              onToggle={() => setShowRawSources((v) => !v)}
              targetId={target.id}
              disabled={running}
              showAdder={showUserAdder}
              onToggleAdder={() => setAdder({ id: showUserAdder ? '' : target.id, ask: 0 })}
              urlAsk={adder.ask}
              company={target.company}
              browser={browser}
              dartHint={!intel && !hasDartKey}
              onReload={onReload}
              onNotify={onNotify}
            />
          </div>

          <div className="cd-library-links">
            {externalLinks}
            {noSearch && !running && !hasUserIntel && !collected?.empty_reason && (
              <ResearchAvailability browser={browser} hasDartKey={hasDartKey} onAddUrl={openUserAdder} />
            )}
            {Boolean(collected?.research_followups?.length) && (
              <p className="cd-copy">추가 조사 주제 · {collected?.research_followups?.join(' · ')}</p>
            )}
            {collected && 'research_priorities' in collected && <ResearchPriorityNote priorities={collected.research_priorities} />}
          </div>

          <details className="cd-fold cd-notes-fold" key={`notes-fold:${target.id}`} open={Boolean(target.user_research_notes?.trim()) || undefined}>
            <summary>
              <span>내가 따로 알고 있는 내용 보태기 (선택)</span>
              {target.user_research_notes?.trim() && <small>적어 둠</small>}
              <ChevronRight size={16} aria-hidden="true" />
            </summary>
            <div className="cd-fold-body">
              <ResearchNotesCard
                key={`notes:${target.id}`}
                target={target}
                flushRef={flushNotesRef}
                onTrouble={() => setView('sources')}
                onReload={onReload}
                onNotify={onNotify}
              />
            </div>
          </details>

          <details className="cd-fold" key={`result:${target.id}`} open={hasSavedResult || undefined}>
            <summary>
              <span>지원 결과 · 면접 날짜</span>
              {resultSummary && <small>{resultSummary}</small>}
              <ChevronRight size={16} aria-hidden="true" />
            </summary>
            <div className="cd-fold-body">
              <TargetResult target={target} onSaved={onReload} onNotify={onNotify} />
            </div>
          </details>
        </div>
      </section>

      </div>
      </div>

      {!nextByReport && nextStep}

      {researchActive && !approvalWaiting && (
        <WritingLight
          key={`research:${target.id}`}
          label={`${target.company || '이 회사'} 기업조사를 진행하고 있어요`}
          subject={[target.company, target.role].filter(Boolean).join(' · ') || 'AI 기업조사'}
          status={researchStatusText}
          seconds={elapsedSec}
          canStop
          compact={!ownsStream.current}
          stop={handleAbortAnalysis}
          steps={RESEARCH_STEPS}
          activeStep={researchStepIdx}
          stepsLabel="AI 기업조사 진행 단계"
          foundItems={collectRun?.found}
          foundLabel="지금까지 찾은 공개 자료"
          hint="작게 보기를 누르면 다른 화면을 보면서 기다릴 수 있어요. 끝나면 검토할 AI 초안으로 바로 열려요."
        />
      )}
    </div>
  );
};
