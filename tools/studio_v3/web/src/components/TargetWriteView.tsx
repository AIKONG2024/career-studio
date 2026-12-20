import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Edit3,
  ExternalLink,
  FileText,
  Loader2,
  Package,
  PenLine,
  Plus,
  Presentation,
  RotateCcw,
  Send,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from 'lucide-react';
import { api, ConflictError, keepalivePut, streamAI, type StreamPayload } from '../api';
import { RequestMaterialsPreview, useShortcutReview } from './RequestMaterialsPreview';
import { onBgRunFinished, subscribeNavigateToRun } from '../utils/bgRunsStore';
import { proposalsApi } from '../api_proposals';
import type { ChatMessage, DraftFeedbackItem, OutputItem, RlhfProfile, SourceItem, TargetItem, V3Settings } from '../types';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { extractCompanyPoints, isBlankCoverTitle, recommendDefaultPointIds } from '../utils/companyPoints';
import { copyToClipboard, RichChatText, splitStreamingDraft } from '../utils/text';
import { LiveMorphText } from './LiveMorphText';
import { NumberCheckBadge } from './NumberCheckBadge';
import { MissingNameBanner } from './MissingNameBanner';
import { DocResetUndoBanner } from './DocResetUndoBanner';
import { CoverCharCounter, type CoverCountRule } from './CoverCharCounter';
import { countChars, countCharsNoSpace, formatCharLimitSummary } from '../utils/charCount';
import { ProposalArrivalDock, scrollContainerToProposalAnchor } from './ProposalArrivalDock';
import { docsResetApi, type ResetDocScope } from '../api_docs';
import { downloadApplicationBundle, makeSafeDocFilename } from '../api_bundle';
import { ExportProgressBanner, type ExportBannerState } from './ExportProgressBanner';
import { AutoGrowTextarea } from './AutoGrowTextarea';
import { ResumeExperienceSection } from './ResumeExperienceSection';
import { PortfolioSlideExtras, type PdfAttachmentItem } from './PortfolioSlideExtras';
import { DocImportModal } from './DocImportModal';
import {
  buildPortfolioOverlapText,
  buildResumeOverlapText,
  moveResumeSourceId,
  resolveResumeSources,
} from '../utils/resumeOrder';
import { ProposalCard } from './ProposalCard';
import { ProposalModelTag } from './ProposalModelTag';
import { OverlapChecker } from './OverlapChecker';
import type { StyleCheckResult } from '../types_style_types';
import { decisionsApi } from '../api_decisions';
import type { CompareRevealInfo, CompareStats, CoverPlanData, DecisionTypesResponse, DraftChecksResult } from '../types_decisions';
import { DecisionTypePicker } from './DecisionTypePicker';
import { CoverPlanPanel } from './CoverPlanPanel';
import { DraftChecksPanel } from './DraftChecksPanel';
import { AcceptedDraftChecksAccordion, extractLastAcceptedDraftChecks } from './AcceptedDraftChecksAccordion';
import { CompareDraftsCard } from './CompareDraftsCard';
import { SaveStatusBadge } from './SaveStatusBadge';
import { ConflictBanner } from './ConflictBanner';
import { AppSheetButton } from './AppSheetModal';
import { BrokenSourceRefsBanner } from './BrokenSourceRefsBanner';
import { ProposalUndoBanner } from './ProposalUndoBanner';
import { getInitialDocTab, resolveSavedCoverId, useWriteLocationSync } from '../utils/locationMemory';
import { BrokenAiReply, extractAiReplyIssue, makeLocalIncompleteMessage } from './BrokenAiReply';
import { TargetOtherSourcesPicker } from './TargetOtherSourcesPicker';
import { confirmAndFlushBeforeLeave, enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import { countUnansweredQuestions } from '../utils/planQuestions';
import { buildProposalRoundLabels, formatChatTime } from '../utils/coverChatMeta';
import { clearAbortedStream, getAbortedStream, saveAbortedStream, type AbortedStreamRecord } from '../utils/streamAbortStore';
import { StreamInterruptedBanner } from './StreamInterruptedBanner';
import { NewCardJumpButton } from './NewCardJumpButton';
import { SourceQuickCheckModal } from './SourceQuickCheckModal';
import { CoverMoreToolsPanel } from './CoverMoreToolsPanel';
import './WriteRoomPolish.css';

interface Props {
  target: TargetItem;
  sources: SourceItem[];
  profile: V3Settings['profile'];
  agentId: string;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

type DocTab = 'cover' | 'resume' | 'portfolio';
type AppealStopValue = 0 | 25 | 50 | 75 | 100;

const APPEAL_STOPS: { value: AppealStopValue; short: string; label: string; hint: string }[] = [
  { value: 0, short: '건조', label: '건조·사실', hint: '꾸밈없이 사실·행동·결과만 간결하게 정리' },
  { value: 25, short: '담백', label: '담백', hint: '소제목 없이 차분한 1인칭 한국인 지원자 말투' },
  { value: 50, short: '표준', label: '표준·합격자 문체', hint: '2023~2026 실제 합격자 문체 · 숨구멍과 평범한 한국어' },
  { value: 75, short: '근거', label: '근거 강조', hint: '사람 말투는 유지하되 판단 이유(Why)·현장 변화 비중 강화' },
  { value: 100, short: '임팩트', label: '임팩트 선택', hint: '사람 말투 임팩트 도입 + 본문 진솔 유지 + 면접 방어 2개' },
];

const DRAFT_GOOD_TAGS = ['내 말투 맞음', '자연스러운 호흡', '현장감 살아남', '담백한 마무리'];
const DRAFT_BAD_TAGS = ['AI 카피 느낌', '과장·억지 연결', '너무 압축됨', '내 말투 아님', '공고 용어 억지'];
const AB_REASON_TAGS = ['더 사람 같음', '호흡이 자연스러움', '내 경험이 잘 살아남', '도입이 자연스러움'];

function splitCoverSentences(text: string): string[] {
  const flat = (text || '')
    .replace(/\r\n/g, '\n')
    .split(/\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const out: string[] = [];
  for (const para of flat) {
    const parts = para.split(/(?<=[.?!])\s+/).map((x) => x.trim()).filter(Boolean);
    for (const p of parts) out.push(p);
  }
  return out;
}

function normalizeAppealLevel(val: any): AppealStopValue {
  if (val === null || val === undefined || val === '') return 50;
  const n = Number(val);
  if (Number.isNaN(n)) return 50;
  return APPEAL_STOPS.reduce((best, s) => (Math.abs(s.value - n) < Math.abs(best.value - n) ? s : best), APPEAL_STOPS[2]).value;
}

// DB가 보내는 ISO 시각의 마이크로초까지 비교한다. Date.parse는 밀리초 아래를 버린다.
function olderOutputVersion(incoming: string, latest: string) {
  const delta = Date.parse(incoming) - Date.parse(latest);
  if (delta !== 0) return delta < 0;
  const fraction = (value: string) => (value.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0');
  return fraction(incoming) < fraction(latest);
}

export const TargetWriteView: React.FC<Props> = ({ target, sources, profile, agentId, onReload, onNotify }) => {
  const [docTab, setDocTab] = useState<DocTab>(() => getInitialDocTab());
  const [mobilePane, setMobilePane] = useState<'chat' | 'card'>('card');
  const [showBrief, setShowBrief] = useState(true);

  const outputs = target.outputs || [];
  const covers = useMemo(() => outputs.filter((o) => o.kind === 'cover'), [outputs]);
  const resumeOut = useMemo(() => outputs.find((o) => o.kind === 'resume') || null, [outputs]);
  const portOut = useMemo(() => outputs.find((o) => o.kind === 'portfolio') || null, [outputs]);

  const [activeCoverId, setActiveCoverId] = useState<string | null>(() => resolveSavedCoverId(target.id, covers));
  const activeCover: OutputItem | null = covers.find((c) => c.id === activeCoverId) || covers[0] || null;
  const activeOutput: OutputItem | null = docTab === 'cover' ? activeCover : docTab === 'resume' ? resumeOut : portOut;

  // === Tab 1: 자소서 controlled 상태 + 문항별 인용 소스 · 기업 포인트 선택 + 디바운스 자동저장 ===
  const [coverTitle, setCoverTitle] = useState('');
  const [coverLimit, setCoverLimit] = useState<string>('700');
  const [coverCountRule, setCoverCountRule] = useState<CoverCountRule>('공백 포함');
  const [coverText, setCoverText] = useState('');
  const [briefTab, setBriefTab] = useState<'sources' | 'company'>('sources');
  const [citedIds, setCitedIds] = useState<string[]>([]);
  const [loadedCoverId, setLoadedCoverId] = useState<string | null>(null);
  const [selectedPointIds, setSelectedPointIds] = useState<string[]>([]);
  const [includeCreds, setIncludeCreds] = useState(false);
  const [appealLevel, setAppealLevel] = useState<AppealStopValue>(50);
  const [styleTypeId, setStyleTypeId] = useState<string>('');
  const [decisionTypeId, setDecisionTypeId] = useState<string>('');
  const [coverPlan, setCoverPlan] = useState<CoverPlanData | null>(null);
  const [clearedPlanUndo, setClearedPlanUndo] = useState<{ outputId: string; plan: CoverPlanData } | null>(null);
  const [decisionData, setDecisionData] = useState<DecisionTypesResponse | null>(null);
  const [decisionLoading, setDecisionLoading] = useState(false);
  const [compareReveal, setCompareReveal] = useState<CompareRevealInfo | null>(null);
  const [compareStats, setCompareStats] = useState<CompareStats | null>(null);
  const [showMoreSources, setShowMoreSources] = useState(false);
  const [linkedVisibleLimit, setLinkedVisibleLimit] = useState(30);
  const citedIdsRef = useRef<string[]>([]);
  citedIdsRef.current = citedIds;
  const selectedPointIdsRef = useRef<string[]>([]);
  selectedPointIdsRef.current = selectedPointIds;
  const includeCredsRef = useRef<boolean>(false);
  includeCredsRef.current = includeCreds;
  const appealLevelRef = useRef<AppealStopValue>(50);
  appealLevelRef.current = appealLevel;
  const styleTypeIdRef = useRef<string>('');
  styleTypeIdRef.current = styleTypeId;
  const decisionTypeIdRef = useRef<string>('');
  decisionTypeIdRef.current = decisionTypeId;
  const coverPlanRef = useRef<CoverPlanData | null>(null);
  coverPlanRef.current = coverPlan;
  const [saveState, setSaveState] = useState<SaveStatus>('saved');
  const [saveErrorHint, setSaveErrorHint] = useState('');
  const [docConflict, setDocConflict] = useState<{ outputId: string; kind: OutputItem['kind']; current: OutputItem } | null>(null);
  const saveStateRef = useRef<SaveStatus>('saved');
  saveStateRef.current = saveState;
  const docConflictRef = useRef<{ outputId: string; kind: OutputItem['kind']; current: OutputItem } | null>(null);
  docConflictRef.current = docConflict;
  const outputUpdatedAtRef = useRef<Record<string, string>>({});
  type SimilarityReport = {
    score: number;
    passed: boolean;
    display_label?: string;
    status_label?: string;
    disclaimer?: string;
    axes: { id: string; label: string; score: number; max: number; note: string }[];
    gaps?: string[];
  };
  const [pendingProposal, setPendingProposal] = useState<{
    note: string;
    baseText: string;
    text: string;
    usedSources?: string[];
    usedPoints?: string[];
    polishPoints?: string[];
    interviewWatchouts?: string[];
    similarity?: SimilarityReport;
    messageId?: string;
    proposalId?: string;
    scopeKey?: string;
    agent?: string;
    model?: string;
    styleCheck?: StyleCheckResult;
    decisionChecks?: DraftChecksResult;
    animate?: boolean;
    key: number;
  } | null>(null);
  const [coverEditingProposal, setCoverEditingProposal] = useState(false);
  const [coverEditText, setCoverEditText] = useState('');
  const [coverProposalNumbers, setCoverProposalNumbers] = useState<NumberCheckReport | null>(null);
  const [pendingAb, setPendingAb] = useState<{
    note: string;
    usedSources?: string[];
    usedPoints?: string[];
    messageId?: string;
    proposalId?: string;
    scopeKey?: string;
    agent?: string;
    model?: string;
    variantA: { style_label: string; summary: string; text: string; similarity?: SimilarityReport; styleCheck?: StyleCheckResult; decisionChecks?: DraftChecksResult };
    variantB: { style_label: string; summary: string; text: string; similarity?: SimilarityReport; styleCheck?: StyleCheckResult; decisionChecks?: DraftChecksResult };
  } | null>(null);
  const [abEditingSide, setAbEditingSide] = useState<'a' | 'b' | null>(null);
  const [abEditText, setAbEditText] = useState('');
  const proposalEditDirtyRef = useRef(false);
  proposalEditDirtyRef.current =
    Boolean(coverEditingProposal && pendingProposal && coverEditText !== pendingProposal.text) ||
    Boolean(
      abEditingSide &&
        pendingAb &&
        abEditText !== (abEditingSide === 'a' ? pendingAb.variantA.text : pendingAb.variantB.text)
    );
  const [abNumbers, setAbNumbers] = useState<{ a: NumberCheckReport | null; b: NumberCheckReport | null }>({ a: null, b: null });
  const [pendingProposals, setPendingProposals] = useState<PendingProposalItem[]>([]);
  const [docNumberResult, setDocNumberResult] = useState<{
    request: Parameters<typeof proposalsApi.checkNumbers>[0];
    report: NumberCheckReport;
  } | null>(null);
  const [numberRecheckTick, setNumberRecheckTick] = useState(0);
  const [quickCheckSource, setQuickCheckSource] = useState<{ title: string; shownNumber?: string } | null>(null);
  const [localSourceOverrides, setLocalSourceOverrides] = useState<Record<string, SourceItem>>({});
  const [abReason, setAbReason] = useState('더 사람 같음');
  const [rlhfProfile, setRlhfProfile] = useState<RlhfProfile | null>(null);
  const [draftFeedbacks, setDraftFeedbacks] = useState<DraftFeedbackItem[]>([]);
  const [sentenceMode, setSentenceMode] = useState(false);
  const [activeSentRate, setActiveSentRate] = useState<{ idx: number; polarity: 'good' | 'bad' } | null>(null);
  const [sentNoteDraft, setSentNoteDraft] = useState('');
  const coverDirtyRef = useRef(false);
  const coverTitleDirtyRef = useRef(false);
  const coverLimitDirtyRef = useRef(false);
  const coverSaveSeqRef = useRef(0);
  const coverTimerRef = useRef<number | null>(null);
  const coverTitleRef = useRef<HTMLTextAreaElement>(null);
  const focusNewCoverIdRef = useRef<string | null>(null);
  const coverBodyRef = useRef<HTMLTextAreaElement>(null);
  const coverTitleValRef = useRef(coverTitle);
  coverTitleValRef.current = coverTitle;
  const coverLimitValRef = useRef(coverLimit);
  coverLimitValRef.current = coverLimit;
  const autoInitPointCoversRef = useRef<Set<string>>(new Set());

  // === Tab 2: 이력서 controlled 상태 ===
  const [resHeadline, setResHeadline] = useState('');
  const [resSummary, setResSummary] = useState('');
  const [resSkills, setResSkills] = useState<string[]>([]);
  const [resBullets, setResBullets] = useState<Record<string, string[]>>({});
  const [resSourceOrder, setResSourceOrder] = useState<string[]>([]);
  const [resExcludedIds, setResExcludedIds] = useState<string[]>([]);
  const [newSkillDraft, setNewSkillDraft] = useState('');
  const [showCreds, setShowCreds] = useState(false);
  const resHeadlineRef = useRef(resHeadline);
  resHeadlineRef.current = resHeadline;
  const resSummaryRef = useRef(resSummary);
  resSummaryRef.current = resSummary;
  const resSkillsRef = useRef(resSkills);
  resSkillsRef.current = resSkills;
  const resBulletsRef = useRef(resBullets);
  resBulletsRef.current = resBullets;
  const resSourceOrderRef = useRef(resSourceOrder);
  resSourceOrderRef.current = resSourceOrder;
  const resExcludedIdsRef = useRef(resExcludedIds);
  resExcludedIdsRef.current = resExcludedIds;
  const resumeOutRef = useRef<OutputItem | null>(resumeOut);
  resumeOutRef.current = resumeOut;
  const resumeDirtyRef = useRef(false);
  const resumeDirtyFieldsRef = useRef<Set<'headline' | 'summary' | 'skills' | 'bullets'>>(new Set());
  const resumeFocusedFieldRef = useRef<'headline' | 'summary' | 'bullets' | null>(null);
  const resumeLastIdRef = useRef<string | null>(null);
  const resumeSaveSeqRef = useRef(0);
  const pendingResumeSave = useRef<{ id: string; seq: number; promise: Promise<boolean> } | null>(null);
  const resumeTimerRef = useRef<number | null>(null);

  // === Tab 3: 16:9 포트폴리오 controlled 상태 ===
  const [slidesDraft, setSlidesDraft] = useState<any[]>([]);
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [portPreviewMode, setPortPreviewMode] = useState<'compact' | 'full' | 'hidden'>(() =>
    typeof window !== 'undefined' && (window.innerWidth <= 1366 || window.innerHeight <= 780) ? 'compact' : 'full'
  );
  const slideTimerRef = useRef<number | null>(null);
  const slidesLastIdRef = useRef<string | null>(null);
  const slidesSaveSeqRef = useRef(0);
  const splitRightRef = useRef<HTMLElement>(null);
  const resumeProposalAnchorRef = useRef<HTMLDivElement>(null);
  const portfolioProposalAnchorRef = useRef<HTMLDivElement>(null);
  type UndoInfo = { backupId: string; reason: 'reset' | 'import' | 'redo'; fromCompany?: string; version: string };
  const [resetUndo, setResetUndo] = useState<Record<ResetDocScope, UndoInfo | null>>({
    resume: null,
    portfolio: null,
  });
  const [resetBusy, setResetBusy] = useState(false);
  const [importModalScope, setImportModalScope] = useState<ResetDocScope | null>(null);
  const importVersionRef = useRef('');
  const documentVersion = (scope: ResetDocScope) => {
    const doc = scope === 'resume' ? resumeOut : portOut;
    return doc ? outputUpdatedAtRef.current[doc.id] || doc.updated_at : '';
  };

  useEffect(() => {
    setResetUndo({ resume: null, portfolio: null });
    setImportModalScope(null);
  }, [target.id]);

  // === 좌측 AI 대화 ===
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [streamDraft, setStreamDraft] = useState('');
  const [statusNote, setStatusNote] = useState('');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [runId, setRunId] = useState<string | null>(null);
  const [cancelReady, setCancelReady] = useState(false);
  const [abortedStream, setAbortedStream] = useState<AbortedStreamRecord | null>(null);
  const lastSentMsgRef = useRef<string>('');
  const streamStartedAtRef = useRef<number>(0);
  const cancelReadyTimerRef = useRef<number | null>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const chatScrollRef = useRef<HTMLDivElement>(null);
  const chatNearBottomRef = useRef<boolean>(true);
  const prevMsgCountRef = useRef<number>(0);
  const [chatJumpLabel, setChatJumpLabel] = useState<string | null>(null);
  // 오른쪽 칸(split-right)은 하나라서, 초안이 왔을 때 내려가는 일(이력서 · 포트폴리오)과 새 카드 단추(자소서)가 같은 ref 를 쓴다
  const rightPaneRef = splitRightRef;
  const planCardWrapRef = useRef<HTMLDivElement>(null);
  const draftCardWrapRef = useRef<HTMLDivElement>(null);
  const compareCardWrapRef = useRef<HTMLDivElement>(null);
  const rightUserScrolledRef = useRef<boolean>(false);
  const [rightJumpTarget, setRightJumpTarget] = useState<{ label: string; kind: 'plan' | 'draft' | 'compare' } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportBanner, setExportBanner] = useState<ExportBannerState>({ phase: 'idle', label: '' });
  const exportTimerRef = useRef<number | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setExportBanner({ phase: 'idle', label: '' });
  }, [target.id]);

  useEffect(() => {
    return () => {
      if (exportTimerRef.current !== null) {
        window.clearInterval(exportTimerRef.current);
        exportTimerRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (!streaming) {
      setElapsedSec(0);
      return;
    }
    const started = Date.now();
    const id = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => window.clearInterval(id);
  }, [streaming]);

  const linkedSources = useMemo(() => {
    const idSet = new Set(target.linked_source_ids || []);
    return sources.filter((s) => idSet.has(s.id));
  }, [sources, target.linked_source_ids]);

  const coverLinkedSources = useMemo(
    () => linkedSources.filter((s) => s.kind !== 'credential'),
    [linkedSources]
  );

  const credentials = useMemo(() => sources.filter((s) => s.kind === 'credential'), [sources]);
  const extraCoverSources = useMemo(() => {
    const linkedSet = new Set(target.linked_source_ids || []);
    return sources.filter((s) => (s.kind === 'experience' || s.kind === 'perspective') && !linkedSet.has(s.id));
  }, [sources, target.linked_source_ids]);
  const citedIdSet = useMemo(() => new Set(citedIds), [citedIds]);
  const selectedCitedSources = useMemo(
    () => sources.filter((s) => citedIdSet.has(s.id)),
    [sources, citedIdSet]
  );
  const selectedExtraCoverSources = useMemo(
    () => extraCoverSources.filter((s) => citedIdSet.has(s.id)),
    [extraCoverSources, citedIdSet]
  );
  const companyPoints = useMemo(() => extractCompanyPoints(target.intel), [target.intel]);
  const selectedCompanyPoints = useMemo(() => {
    const set = new Set(selectedPointIds);
    return companyPoints.filter((p) => set.has(p.id));
  }, [companyPoints, selectedPointIds]);
  const allImages = useMemo(() => linkedSources.flatMap((s) => s.attachments.filter((a) => a.is_image)), [linkedSources]);
  const allPdfAttachments = useMemo<PdfAttachmentItem[]>(
    () =>
      linkedSources.flatMap((s) =>
        (s.attachments || [])
          .filter((a) => !a.is_image && /\.pdf$/i.test(a.name || ''))
          .map((a) => ({ id: a.id, name: a.name, url: a.url, sourceTitle: s.title }))
      ),
    [linkedSources]
  );
  const resolvedResumeSources = useMemo(
    () => resolveResumeSources(sources, target.linked_source_ids || [], resSourceOrder, resExcludedIds, resBullets),
    [sources, target.linked_source_ids, resSourceOrder, resExcludedIds, resBullets]
  );
  const resumeOverlapText = useMemo(
    () => buildResumeOverlapText(resHeadline, resSummary, resolvedResumeSources.active, resBullets),
    [resHeadline, resSummary, resolvedResumeSources.active, resBullets]
  );
  const resumeSavedOverlapText = useMemo(() => {
    const rc = resumeOut?.content || {};
    const savedResolved = resolveResumeSources(
      sources,
      target.linked_source_ids || [],
      Array.isArray(rc.source_order) ? rc.source_order : [],
      Array.isArray(rc.excluded_source_ids) ? rc.excluded_source_ids : [],
      rc.bullets_by_source || {}
    );
    return buildResumeOverlapText(rc.headline || '', rc.summary || '', savedResolved.active, rc.bullets_by_source || {});
  }, [resumeOut?.id, resumeOut?.updated_at, sources, target.linked_source_ids]);
  const portfolioOverlapText = useMemo(() => buildPortfolioOverlapText(slidesDraft), [slidesDraft]);
  const portfolioSavedOverlapText = useMemo(
    () => buildPortfolioOverlapText(Array.isArray(portOut?.content?.slides) ? portOut.content.slides : []),
    [portOut?.id, portOut?.updated_at]
  );

  // 타깃이 바뀌면 선택 인덱스 초기화 (저장된 문항 기억 우선)
  useEffect(() => {
    setActiveCoverId(resolveSavedCoverId(target.id, covers));
    setActiveSlideIdx(0);
    setPendingProposal(null);
  }, [target.id]);

  useWriteLocationSync({ targetId: target.id, covers, docTab, setDocTab, activeCoverId, setActiveCoverId });

  // 문항 전환 시 controlled 상태 완전 동기화 (목표 글자 수·제목·본문)
  useEffect(() => {
    if (coverTimerRef.current !== null) {
      window.clearTimeout(coverTimerRef.current);
      coverTimerRef.current = null;
    }
    coverDirtyRef.current = false;
    coverTitleDirtyRef.current = false;
    coverLimitDirtyRef.current = false;
    setSaveState('saved');
    setSaveErrorHint('');
    if (activeCover) {
      const rawTitle = activeCover.title || '';
      setCoverTitle(isBlankCoverTitle(rawTitle) ? '' : rawTitle);
      setCoverLimit(activeCover.limit_chars ? String(activeCover.limit_chars) : '');
      setCoverCountRule(activeCover.count_rule === '공백 제외' ? '공백 제외' : '공백 포함');
      setCoverText(activeCover.content?.text || '');
      const savedCited = Array.isArray(activeCover.content?.cited_source_ids)
        ? activeCover.content.cited_source_ids.filter((id: string) =>
            sources.some((s) => s.id === id && s.kind !== 'credential')
          )
        : [];
      const validPtIds = new Set(companyPoints.map((p) => p.id));
      const savedPts = Array.isArray(activeCover.content?.selected_point_ids)
        ? activeCover.content.selected_point_ids.filter((id: string) => validPtIds.has(id))
        : [];
      setCitedIds(savedCited);
      setSelectedPointIds(savedPts);
      setIncludeCreds(Boolean(activeCover.content?.include_credentials));
      setAppealLevel(normalizeAppealLevel(activeCover.content?.appeal_level));
      setStyleTypeId(String(activeCover.content?.style_type_id || ''));
      setDecisionTypeId(String(activeCover.content?.decision_type_id || ''));
      setCoverPlan(activeCover.content?.cover_plan && typeof activeCover.content.cover_plan === 'object' ? activeCover.content.cover_plan : null);
    } else {
      setCoverTitle('');
      setCoverLimit('700');
      setCoverCountRule('공백 포함');
      setCoverText('');
      setCitedIds([]);
      setSelectedPointIds([]);
      setIncludeCreds(false);
      setAppealLevel(50);
      setStyleTypeId('');
      setDecisionTypeId('');
      setCoverPlan(null);
    }
    setLoadedCoverId(activeCover?.id ?? null);
    if (activeCover && focusNewCoverIdRef.current === activeCover.id) {
      focusNewCoverIdRef.current = null;
      coverTitleRef.current?.focus();
    }
    setShowMoreSources(false);
    setPendingProposal(null);
    setCoverEditingProposal(false);
    setCoverProposalNumbers(null);
    setPendingAb(null);
    setAbEditingSide(null);
    setAbNumbers({ a: null, b: null });
    setCompareReveal(null);
    setClearedPlanUndo(null);
    setSentenceMode(false);
    setActiveSentRate(null);
    const outgoingCover = activeCover;
    return () => {
      if (coverTimerRef.current !== null) {
        window.clearTimeout(coverTimerRef.current);
        coverTimerRef.current = null;
      }
      if (coverDirtyRef.current && outgoingCover && docConflictRef.current?.outputId !== outgoingCover.id) {
        coverDirtyRef.current = false;
        const exp = outputUpdatedAtRef.current[outgoingCover.id] || outgoingCover.updated_at;
        api.updateOutput(outgoingCover.id, {
          ...(exp ? { expected_updated_at: exp } : {}),
          content: {
            ...(outgoingCover.content || {}),
            text: coverTextRef.current,
            cited_source_ids: citedIdsRef.current,
            include_credentials: includeCredsRef.current,
            selected_point_ids: selectedPointIdsRef.current,
            appeal_level: appealLevelRef.current,
            style_type_id: styleTypeIdRef.current,
            decision_type_id: decisionTypeIdRef.current,
            cover_plan: coverPlanRef.current,
          },
        }).then((saved) => {
          if (saved?.updated_at) outputUpdatedAtRef.current[outgoingCover.id] = saved.updated_at;
        }).catch(() => {});
      }
    };
  }, [activeCover?.id]);

  // 기업분석 포인트가 뒤늦게 로드됐을 때 미저장 본문을 건드리지 않고 추천 포인트만 1회 초기화
  useEffect(() => {
    if (!activeCover || companyPoints.length === 0) return;
    const rawTitle = activeCover.title || '';
    const validPtIds = new Set(companyPoints.map((p) => p.id));
    const savedPts = Array.isArray(activeCover.content?.selected_point_ids)
      ? activeCover.content.selected_point_ids.filter((id: string) => validPtIds.has(id))
      : [];
    const alreadyInit = Boolean(activeCover.content?.points_initialized);
    if (
      !isBlankCoverTitle(rawTitle) &&
      !alreadyInit &&
      savedPts.length === 0 &&
      !autoInitPointCoversRef.current.has(activeCover.id)
    ) {
      autoInitPointCoversRef.current.add(activeCover.id);
      const effectivePts = recommendDefaultPointIds(target.intel, rawTitle);
      setSelectedPointIds(effectivePts);
      saveOutputWithLock(activeCover.id, {
        content: {
          ...(activeCover.content || {}),
          text: coverDirtyRef.current ? coverTextRef.current : (activeCover.content?.text || ''),
          selected_point_ids: effectivePts,
          points_initialized: true,
        },
      }).catch(() => {});
    }
  }, [activeCover?.id, companyPoints.length]);

  // 글의 결정 양식 및 문항별 유형 불러오기
  useEffect(() => {
    if (docTab !== 'cover' || !activeCover?.id) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      setDecisionLoading(true);
      decisionsApi
        .getTypes({ outputId: activeCover.id, title: coverTitle })
        .then((res) => {
          if (alive) {
            setDecisionData(res);
            if (res.compare_stats) setCompareStats(res.compare_stats);
          }
        })
        .catch(() => {
          if (alive) setDecisionData(null);
        })
        .finally(() => {
          if (alive) setDecisionLoading(false);
        });
    }, 160);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [docTab, activeCover?.id, coverTitle]);

  // RLHF 프로필 및 현재 문항 초안 피드백 동기화
  const refreshRlhf = async (oid?: string) => {
    try {
      const [prof, fb] = await Promise.all([
        api.getRlhfProfile(),
        oid ? api.listDraftFeedback(oid) : Promise.resolve({ items: [] as DraftFeedbackItem[] }),
      ]);
      setRlhfProfile(prof);
      if (oid) setDraftFeedbacks(fb.items || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (docTab === 'cover') {
      refreshRlhf(activeCover?.id);
    }
  }, [docTab, activeCover?.id]);

  // 이력서 서버 갱신 시(AI 맞춤 재구성 포함) 지금 수정·초점 중인 칸은 덮지 않고 안전 동기화
  useEffect(() => {
    if (!resumeOut) return;
    const isNewResume = resumeLastIdRef.current !== resumeOut.id;
    const latest = outputUpdatedAtRef.current[resumeOut.id];
    if (!isNewResume && latest && olderOutputVersion(resumeOut.updated_at, latest)) return;
    resumeLastIdRef.current = resumeOut.id;
    if (isNewResume) {
      resumeDirtyRef.current = false;
      resumeDirtyFieldsRef.current.clear();
      resumeFocusedFieldRef.current = null;
    }
    if (isNewResume || (!resumeDirtyFieldsRef.current.has('headline') && resumeFocusedFieldRef.current !== 'headline')) {
      setResHeadline(resumeOut.content?.headline || '');
    }
    if (isNewResume || (!resumeDirtyFieldsRef.current.has('summary') && resumeFocusedFieldRef.current !== 'summary')) {
      setResSummary(resumeOut.content?.summary || '');
    }
    if (isNewResume || !resumeDirtyFieldsRef.current.has('skills')) {
      setResSkills(Array.isArray(resumeOut.content?.skills) ? resumeOut.content.skills : []);
    }
    if (isNewResume || (!resumeDirtyFieldsRef.current.has('bullets') && resumeFocusedFieldRef.current !== 'bullets')) {
      setResBullets(resumeOut.content?.bullets_by_source || {});
    }
    if (isNewResume || !resumeDirtyRef.current) {
      setResSourceOrder(Array.isArray(resumeOut.content?.source_order) ? resumeOut.content.source_order : []);
      setResExcludedIds(Array.isArray(resumeOut.content?.excluded_source_ids) ? resumeOut.content.excluded_source_ids : []);
    }
  }, [resumeOut?.id, resumeOut?.updated_at]);

  // 포트폴리오 서버 갱신 시 지금 편집 중(미저장)이면 덮지 않고 안전 동기화
  useEffect(() => {
    if (!portOut) return;
    const isNewPort = slidesLastIdRef.current !== portOut.id;
    const latest = outputUpdatedAtRef.current[portOut.id];
    if (!isNewPort && latest && olderOutputVersion(portOut.updated_at, latest)) return;
    slidesLastIdRef.current = portOut.id;
    if (isNewPort) {
      slidesDirtyRef.current = false;
    } else if (slidesDirtyRef.current) {
      return;
    }
    const nextSlides = Array.isArray(portOut.content?.slides) ? portOut.content.slides : [];
    setSlidesDraft(nextSlides);
    setActiveSlideIdx((idx) => (idx >= nextSlides.length ? Math.max(0, nextSlides.length - 1) : idx));
  }, [portOut?.id, portOut?.updated_at]);

  const scopeKey = activeOutput ? `target:${target.id}:${activeOutput.id}` : `target:${target.id}:${docTab}`;
  const [requestExclusions, setRequestExclusions] = useState<string[]>([]);
  const shortcutReview = useShortcutReview(scopeKey);
  useEffect(() => { setRequestExclusions([]); }, [scopeKey]);
  const mountedRef = useRef(true);
  const activeScopeRef = useRef(scopeKey);
  const streamingRef = useRef(streaming);
  const runIdRef = useRef<string | null>(runId);
  const streamGenRef = useRef(0);
  const activeCoverRef = useRef<OutputItem | null>(activeCover);
  const coverTextRef = useRef(coverText);
  const slidesDirtyRef = useRef(false);
  const slidesDraftRef = useRef<any[]>(slidesDraft);
  const portOutRef = useRef<OutputItem | null>(portOut);
  activeScopeRef.current = scopeKey;
  streamingRef.current = streaming;
  runIdRef.current = runId;
  activeCoverRef.current = activeCover;
  coverTextRef.current = coverText;
  slidesDraftRef.current = slidesDraft;
  portOutRef.current = portOut;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamGenRef.current += 1;
      if (streamingRef.current) {
        api.detachStream(activeScopeRef.current, runIdRef.current);
      }
      if (coverTimerRef.current !== null) {
        window.clearTimeout(coverTimerRef.current);
        coverTimerRef.current = null;
      }
      if (coverDirtyRef.current && activeCoverRef.current && docConflictRef.current?.outputId !== activeCoverRef.current.id) {
        coverDirtyRef.current = false;
        const cov = activeCoverRef.current;
        const exp = outputUpdatedAtRef.current[cov.id] || cov.updated_at;
        api.updateOutput(cov.id, {
          ...(exp ? { expected_updated_at: exp } : {}),
          content: {
            ...(cov.content || {}),
            text: coverTextRef.current,
            cited_source_ids: citedIdsRef.current,
            include_credentials: includeCredsRef.current,
            selected_point_ids: selectedPointIdsRef.current,
            appeal_level: appealLevelRef.current,
            style_type_id: styleTypeIdRef.current,
            decision_type_id: decisionTypeIdRef.current,
            cover_plan: coverPlanRef.current,
          },
        }).catch(() => {});
      }
      if (resumeTimerRef.current !== null) {
        window.clearTimeout(resumeTimerRef.current);
        resumeTimerRef.current = null;
      }
      if (resumeDirtyRef.current && resumeOutRef.current) {
        resumeDirtyRef.current = false;
        const ro = resumeOutRef.current;
        keepalivePut(`/outputs/${encodeURIComponent(ro.id)}`, {
          content: {
            ...(ro.content || {}),
            headline: resHeadlineRef.current,
            summary: resSummaryRef.current,
            skills: resSkillsRef.current,
            bullets_by_source: resBulletsRef.current,
            source_order: resSourceOrderRef.current,
            excluded_source_ids: resExcludedIdsRef.current,
          },
        });
      }
      if (slideTimerRef.current !== null) {
        window.clearTimeout(slideTimerRef.current);
        slideTimerRef.current = null;
      }
      if (slidesDirtyRef.current && portOutRef.current) {
        slidesDirtyRef.current = false;
        const po = portOutRef.current;
        keepalivePut(`/outputs/${encodeURIComponent(po.id)}`, {
          content: { ...(po.content || {}), slides: slidesDraftRef.current },
        });
      }
    };
  }, []);

  const applyPendingItemsForScope = (
    curScope: string,
    items: PendingProposalItem[],
    baseSnap?: string,
    isFreshArrival = false
  ) => {
    setPendingProposals(items);
    const latestCover = [...items].reverse().find((x) => x.kind === 'v3-cover-draft' && x.data?.text);
    const latestAb = [...items].reverse().find((x) => x.kind === 'v3-cover-ab' && x.data?.variant_a?.text && x.data?.variant_b?.text);
    if (latestAb) {
      setPendingProposal(null);
      setCoverEditingProposal(false);
      setAbEditingSide(null);
      setPendingAb({
        note: latestAb.data.note || 'A/B 두 가지 사람 문체 비교 제안',
        usedSources: Array.isArray(latestAb.data.used_sources) ? latestAb.data.used_sources : undefined,
        usedPoints: Array.isArray(latestAb.data.used_points) ? latestAb.data.used_points : undefined,
        messageId: latestAb.message_id,
        proposalId: latestAb.proposal_id,
        scopeKey: curScope,
        agent: latestAb.agent,
        model: latestAb.model,
        variantA: {
          style_label: latestAb.data.variant_a.style_label || 'A안 · 담백·경험 직서형',
          summary: latestAb.data.variant_a.summary || '',
          text: latestAb.data.variant_a.text,
          similarity: latestAb.data.variant_a.similarity,
          styleCheck: latestAb.data.variant_a.style_check,
          decisionChecks: latestAb.data.variant_a.decision_checks,
        },
        variantB: {
          style_label: latestAb.data.variant_b.style_label || 'B안 · 기준·판단 강조형',
          summary: latestAb.data.variant_b.summary || '',
          text: latestAb.data.variant_b.text,
          similarity: latestAb.data.variant_b.similarity,
          styleCheck: latestAb.data.variant_b.style_check,
          decisionChecks: latestAb.data.variant_b.decision_checks,
        },
      });
      setAbNumbers({
        a: latestAb.number_check?.variants?.a ?? null,
        b: latestAb.number_check?.variants?.b ?? null,
      });
    } else if (latestCover) {
      setPendingAb(null);
      setAbEditingSide(null);
      setCoverEditingProposal(false);
      setPendingProposal({
        note: latestCover.data.note || '합격 스타일 윤문 제안',
        baseText: isFreshArrival && baseSnap !== undefined ? baseSnap : latestCover.data.text,
        text: latestCover.data.text,
        usedSources: Array.isArray(latestCover.data.used_sources) ? latestCover.data.used_sources : undefined,
        usedPoints: Array.isArray(latestCover.data.used_points) ? latestCover.data.used_points : undefined,
        polishPoints: Array.isArray(latestCover.data.polish_points) ? latestCover.data.polish_points : undefined,
        interviewWatchouts: Array.isArray(latestCover.data.interview_watchouts)
          ? latestCover.data.interview_watchouts.filter(Boolean)
          : undefined,
        similarity: latestCover.data.similarity,
        styleCheck: latestCover.data.style_check,
        decisionChecks: latestCover.data.decision_checks,
        messageId: latestCover.message_id,
        proposalId: latestCover.proposal_id,
        scopeKey: curScope,
        animate: isFreshArrival,
        agent: latestCover.agent,
        model: latestCover.model,
        key: Date.now(),
      });
      setCoverProposalNumbers(latestCover.number_check ?? null);
    }
  };

  useEffect(() => {
    let alive = true;
    const curScope = scopeKey;
    const savedAbort = getAbortedStream(curScope);
    setAbortedStream(savedAbort);
    setChatJumpLabel(null);
    setRightJumpTarget(null);
    chatNearBottomRef.current = true;
    rightUserScrolledRef.current = false;
    prevMsgCountRef.current = 0;
    if (savedAbort?.message) {
      setChatInput((prev) => (prev.trim() ? prev : savedAbort.message));
    }
    Promise.all([
      api.getChat(curScope),
      proposalsApi.listPending(curScope).catch(() => ({ items: [] as PendingProposalItem[] })),
    ])
      .then(([c, pend]) => {
        if (alive && activeScopeRef.current === curScope) {
          setMessages(c.messages || []);
          prevMsgCountRef.current = (c.messages || []).length;
          applyPendingItemsForScope(curScope, pend.items || [], undefined, false);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
      streamGenRef.current += 1;
      if (cancelReadyTimerRef.current !== null) {
        window.clearTimeout(cancelReadyTimerRef.current);
        cancelReadyTimerRef.current = null;
      }
      if (streamingRef.current) {
        api.detachStream(curScope, runIdRef.current);
        setStreaming(false);
        setCancelReady(false);
        setRunId(null);
        setStreamDraft('');
        setStatusNote('');
      }
    };
  }, [scopeKey]);

  useEffect(() => {
    const offFinish = onBgRunFinished((run) => {
      const curScope = activeScopeRef.current;
      if (run.scope_key !== curScope) return;
      Promise.all([
        api.getChat(curScope),
        proposalsApi.listPending(curScope).catch(() => ({ items: [] as PendingProposalItem[] })),
      ])
        .then(([c, pend]) => {
          if (activeScopeRef.current === curScope) {
            setMessages(c.messages || []);
            prevMsgCountRef.current = (c.messages || []).length;
            applyPendingItemsForScope(curScope, pend.items || [], undefined, false);
          }
        })
        .catch(() => {});
    });
    const offNav = subscribeNavigateToRun((run) => {
      if (run.target_id !== target.id || run.mode !== 'write') return;
      if (run.doc_kind === 'resume') {
        setDocTab('resume');
      } else if (run.doc_kind === 'portfolio') {
        setDocTab('portfolio');
      } else {
        setDocTab('cover');
        if (run.output_id) setActiveCoverId(run.output_id);
      }
    });
    return () => {
      offFinish();
      offNav();
    };
  }, [target.id]);

  // 문항·본문·고른 경험이 모두 같은 요청의 결과만 보여 준다.
  // 문항을 바꾸는 첫 렌더에서는 앞 문항의 편집 상태를 재사용하지 않는다.
  const docNumberRequest = useMemo<Parameters<typeof proposalsApi.checkNumbers>[0] | null>(() => {
    if (docTab === 'cover' && activeCover && loadedCoverId === activeCover.id && coverText.trim()) {
      return {
        kind: 'cover',
        target_id: target.id,
        output_id: activeCover.id,
        cited_source_ids: citedIds,
        text: coverText,
      };
    }
    if (docTab === 'resume' && resumeOut) {
      return {
        kind: 'resume',
        target_id: target.id,
        output_id: resumeOut.id,
        data: { headline: resHeadline, summary: resSummary, skills: resSkills, bullets_by_source: resBullets },
      };
    }
    if (docTab === 'portfolio' && portOut) {
      return {
        kind: 'portfolio',
        target_id: target.id,
        output_id: portOut.id,
        data: {
          title: portOut.content?.title || '',
          subtitle: portOut.content?.subtitle || '',
          slides: slidesDraft,
        },
      };
    }
    return null;
  }, [docTab, activeCover?.id, loadedCoverId, coverText, citedIds, resumeOut?.id,
    resHeadline, resSummary, resSkills, resBullets, portOut?.id, slidesDraft,
    target.id, target.linked_source_ids, numberRecheckTick]);
  const docNumberCheck = docNumberResult && docNumberResult.request === docNumberRequest
    ? docNumberResult.report : null;

  useEffect(() => {
    if (!docNumberRequest) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi.checkNumbers(docNumberRequest).then((report) => {
        if (alive) setDocNumberResult({ request: docNumberRequest, report });
      }).catch(() => {});
    }, 400);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [docNumberRequest]);

  // 자소서 AI 초안 카드의 숫자 확인(고쳐서 받기 편집 중에도 실시간 재계산)
  useEffect(() => {
    if (!pendingProposal || !activeCover) return;
    const txt = coverEditingProposal ? coverEditText : pendingProposal.text;
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi
        .checkNumbers({
          kind: 'cover',
          target_id: target.id,
          output_id: activeCover.id,
          cited_source_ids: citedIds,
          text: txt,
        })
        .then((rep) => {
          if (alive) setCoverProposalNumbers(rep);
        })
        .catch(() => {});
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [pendingProposal?.key, coverEditingProposal, coverEditText, activeCover?.id, citedIds, target.id, numberRecheckTick]);

  // A/B 초안 카드 고쳐서 받기 편집 중 숫자 확인 실시간 재계산
  useEffect(() => {
    if (!pendingAb || !abEditingSide || !activeCover) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi
        .checkNumbers({
          kind: 'cover',
          target_id: target.id,
          output_id: activeCover.id,
          cited_source_ids: citedIds,
          text: abEditText,
        })
        .then((rep) => {
          if (alive) {
            setAbNumbers((prev) => ({ ...prev, [abEditingSide]: rep }));
          }
        })
        .catch(() => {});
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [pendingAb?.proposalId, abEditingSide, abEditText, activeCover?.id, citedIds, target.id]);

  const scrollTargetCardIntoView = (kind: 'plan' | 'draft' | 'compare') => {
    const reduced =
      typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const el =
      kind === 'plan'
        ? planCardWrapRef.current
        : kind === 'compare'
        ? compareCardWrapRef.current
        : draftCardWrapRef.current;
    if (el) {
      el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'nearest' });
    }
    setRightJumpTarget(null);
  };

  useEffect(() => {
    const reduced =
      typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const grew = messages.length > prevMsgCountRef.current;
    prevMsgCountRef.current = messages.length;
    if (chatNearBottomRef.current) {
      chatEndRef.current?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'end' });
      setChatJumpLabel(null);
    } else if (grew) {
      const lastMsg = messages[messages.length - 1];
      if (lastMsg?.role === 'assistant') {
        const patches = lastMsg.patches || [];
        const hasPlan = patches.some((p) => p.kind === 'v3-cover-plan');
        const hasDraft = patches.some((p) =>
          ['v3-cover-draft', 'v3-cover-ab', 'v3-cover-compare', 'v3-resume-patch', 'v3-portfolio-patch'].includes(p.kind)
        );
        setChatJumpLabel(hasPlan ? '새 계획이 왔어요' : hasDraft ? '새 초안이 왔어요' : '새 답이 왔어요');
      }
    }
  }, [messages.length, streamDraft, abortedStream]);

  const buildCoverContentPayload = (textVal: string, extra?: Record<string, any>) => ({
    ...(activeCoverRef.current?.content || {}),
    text: textVal,
    cited_source_ids: citedIdsRef.current,
    include_credentials: includeCredsRef.current,
    selected_point_ids: selectedPointIdsRef.current,
    appeal_level: appealLevelRef.current,
    style_type_id: styleTypeIdRef.current,
    decision_type_id: decisionTypeIdRef.current,
    cover_plan: coverPlanRef.current,
    ...(extra || {}),
  });

  // 서버에서 내려온 각 서류의 updated_at을 기록(미저장·충돌 중인 서류는 덮지 않음)
  useEffect(() => {
    for (const o of target.outputs || []) {
      const isConflicted = docConflictRef.current?.outputId === o.id;
      const isDirtyDoc =
        (activeCoverRef.current?.id === o.id && (coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current)) ||
        (resumeOutRef.current?.id === o.id && resumeDirtyRef.current) ||
        (portOutRef.current?.id === o.id && slidesDirtyRef.current);
      if (!outputUpdatedAtRef.current[o.id] || (!isConflicted && !isDirtyDoc)) {
        const latest = outputUpdatedAtRef.current[o.id];
        if (o.updated_at && (!latest || !olderOutputVersion(o.updated_at, latest))) {
          outputUpdatedAtRef.current[o.id] = o.updated_at;
        }
      }
    }
  }, [target.outputs]);

  const saveOutputWithLock = async (
    oid: string,
    patch: Record<string, any>,
    opts?: { forceExpectedUpdatedAt?: string }
  ): Promise<OutputItem> => {
    return enqueueRecordSave(`output:${oid}`, async () => {
      const fallback = (target.outputs || []).find((o) => o.id === oid)?.updated_at;
      const exp = opts?.forceExpectedUpdatedAt ?? outputUpdatedAtRef.current[oid] ?? fallback;
      const body = exp ? { ...patch, expected_updated_at: exp } : patch;
      const saved = await api.updateOutput(oid, body);
      if (saved?.updated_at) {
        outputUpdatedAtRef.current[oid] = saved.updated_at;
      }
      if (docConflictRef.current?.outputId === oid) {
        docConflictRef.current = null;
        setDocConflict(null);
      }
      return saved;
    });
  };

  const markSaveFailed = (e: unknown, fallback: string, silent = false, oid?: string) => {
    if (e instanceof ConflictError) {
      const curDoc = e.current as OutputItem | undefined;
      const targetOid = oid || curDoc?.id || activeOutput?.id || '';
      if (curDoc && targetOid) {
        const next = { outputId: targetOid, kind: curDoc.kind, current: curDoc };
        docConflictRef.current = next;
        setDocConflict(next);
      }
      setSaveState('failed');
      setSaveErrorHint('다른 창에서 더 나중에 저장한 글이 있어요.');
      if (!silent) onNotify('다른 창에서 더 나중에 저장한 글이 있어요. 화면 안내에서 어느 쪽을 남길지 골라 주세요.', true);
      return;
    }
    const msg = formatSaveError(e, fallback);
    setSaveState('failed');
    setSaveErrorHint(msg);
    if (!silent) onNotify(msg, true);
  };

  const formatOutputForCopy = (o: OutputItem | null): string => {
    if (!o) return '';
    if (o.kind === 'cover') {
      return String(o.content?.text || '');
    }
    if (o.kind === 'resume') {
      const c = o.content || {};
      return [c.headline, c.summary, Array.isArray(c.skills) ? `역량: ${c.skills.join(', ')}` : ''].filter(Boolean).join('\n\n');
    }
    return JSON.stringify(o.content?.slides || [], null, 2);
  };

  const getMyTextForConflictCopy = (): string => {
    const c = docConflictRef.current;
    if (!c) return coverTextRef.current || '';
    if (c.kind === 'cover') return coverTextRef.current || '';
    if (c.kind === 'resume') {
      return [resHeadlineRef.current, resSummaryRef.current, resSkillsRef.current.length ? `역량: ${resSkillsRef.current.join(', ')}` : '']
        .filter(Boolean)
        .join('\n\n');
    }
    return JSON.stringify(slidesDraftRef.current || [], null, 2);
  };

  const handleLoadServerDoc = async () => {
    const c = docConflictRef.current;
    if (!c) return;
    const srv = c.current;
    outputUpdatedAtRef.current[srv.id] = srv.updated_at;
    docConflictRef.current = null;
    setDocConflict(null);
    if (srv.kind === 'cover') {
      coverDirtyRef.current = false;
      coverTitleDirtyRef.current = false;
      coverLimitDirtyRef.current = false;
      const txt = String(srv.content?.text || '');
      setCoverText(txt);
      coverTextRef.current = txt;
      setCoverTitle(srv.title || '');
      coverTitleValRef.current = srv.title || '';
      const limStr = String(srv.limit_chars || '');
      setCoverLimit(limStr);
      coverLimitValRef.current = limStr;
    } else if (srv.kind === 'resume') {
      resumeDirtyRef.current = false;
      resumeDirtyFieldsRef.current.clear();
      const rc = srv.content || {};
      setResHeadline(rc.headline || '');
      resHeadlineRef.current = rc.headline || '';
      setResSummary(rc.summary || '');
      resSummaryRef.current = rc.summary || '';
      const sk = Array.isArray(rc.skills) ? rc.skills : [];
      setResSkills(sk);
      resSkillsRef.current = sk;
      const bl = rc.bullets_by_source || {};
      setResBullets(bl);
      resBulletsRef.current = bl;
      const ord = Array.isArray(rc.source_order) ? rc.source_order : [];
      setResSourceOrder(ord);
      resSourceOrderRef.current = ord;
      const excl = Array.isArray(rc.excluded_source_ids) ? rc.excluded_source_ids : [];
      setResExcludedIds(excl);
      resExcludedIdsRef.current = excl;
    } else if (srv.kind === 'portfolio') {
      slidesDirtyRef.current = false;
      const sl = Array.isArray(srv.content?.slides) ? srv.content.slides : [];
      setSlidesDraft(sl);
      slidesDraftRef.current = sl;
    }
    setSaveState('saved');
    setSaveErrorHint('');
    await onReload().catch(() => {});
    onNotify('다른 창에 저장된 글을 불러왔어요.');
  };

  const handleOverwriteDocWithMine = async () => {
    const c = docConflictRef.current;
    if (!c) return;
    const serverTs = c.current.updated_at;
    outputUpdatedAtRef.current[c.outputId] = serverTs;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      if (c.kind === 'cover') {
        const patch: Record<string, any> = {
          content: buildCoverContentPayload(coverTextRef.current),
        };
        if (coverTitleDirtyRef.current) patch.title = coverTitleValRef.current.trim();
        if (coverLimitDirtyRef.current) patch.limit_chars = Number(coverLimitValRef.current) || null;
        await saveOutputWithLock(c.outputId, patch, { forceExpectedUpdatedAt: serverTs });
        coverDirtyRef.current = false;
        coverTitleDirtyRef.current = false;
        coverLimitDirtyRef.current = false;
      } else if (c.kind === 'resume') {
        const ro = resumeOutRef.current;
        await saveOutputWithLock(
          c.outputId,
          {
            content: {
              ...(ro?.content || {}),
              headline: resHeadlineRef.current,
              summary: resSummaryRef.current,
              skills: resSkillsRef.current,
              bullets_by_source: resBulletsRef.current,
              source_order: resSourceOrderRef.current,
              excluded_source_ids: resExcludedIdsRef.current,
            },
          },
          { forceExpectedUpdatedAt: serverTs }
        );
        resumeDirtyRef.current = false;
        resumeDirtyFieldsRef.current.clear();
      } else if (c.kind === 'portfolio') {
        const po = portOutRef.current;
        await saveOutputWithLock(
          c.outputId,
          { content: { ...(po?.content || {}), slides: slidesDraftRef.current } },
          { forceExpectedUpdatedAt: serverTs }
        );
        slidesDirtyRef.current = false;
      }
      setSaveState('saved');
      await onReload().catch(() => {});
      onNotify('내 글로 저장했어요.');
    } catch (e) {
      markSaveFailed(e, '내 글로 저장하지 못했어요.', false, c.outputId);
    }
  };

  // === 자소서 자동저장 & 즉시 플러시 (문항별 인용 소스 · 기업 포인트 · 어필 강도 보존!) ===
  const saveCoverCitation = async (
    nextIds: string[],
    nextIncCreds: boolean,
    nextPointIds: string[],
    nextAppeal: AppealStopValue = appealLevelRef.current
  ) => {
    setCitedIds(nextIds);
    setIncludeCreds(nextIncCreds);
    setSelectedPointIds(nextPointIds);
    setAppealLevel(nextAppeal);
    citedIdsRef.current = nextIds;
    includeCredsRef.current = nextIncCreds;
    selectedPointIdsRef.current = nextPointIds;
    appealLevelRef.current = nextAppeal;
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, {
        content: buildCoverContentPayload(coverTextRef.current, {
          cited_source_ids: nextIds,
          include_credentials: nextIncCreds,
          selected_point_ids: nextPointIds,
          points_initialized: true,
          appeal_level: nextAppeal,
        }),
      });
      coverDirtyRef.current = false;
      setSaveState('saved');
      await onReload();
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '자소서 설정을 저장하지 못했어요.', false, activeCover.id);
    }
  };

  const handleStyleTypeSelect = async (nextStyleId: string) => {
    setStyleTypeId(nextStyleId);
    styleTypeIdRef.current = nextStyleId;
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, {
        content: buildCoverContentPayload(coverTextRef.current, { style_type_id: nextStyleId }),
      });
      setSaveState('saved');
      await onReload();
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '글의 모양 선택을 저장하지 못했어요.', false, activeCover.id);
    }
  };

  const handleDecisionTypeSelect = async (nextDecId: string) => {
    setDecisionTypeId(nextDecId);
    decisionTypeIdRef.current = nextDecId;
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, {
        content: buildCoverContentPayload(coverTextRef.current, { decision_type_id: nextDecId }),
      });
      setSaveState('saved');
      await onReload();
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '글의 유형 선택을 저장하지 못했어요.', false, activeCover.id);
    }
  };

  const handleOpenNumberSource = (sourceTitle: string, shownNumber?: string) => {
    setQuickCheckSource({ title: sourceTitle, shownNumber });
  };

  const quickCheckMatchedSource = useMemo(() => {
    if (!quickCheckSource) return null;
    const raw = sources.find((s) => s.title === quickCheckSource.title) || null;
    if (!raw) return null;
    return localSourceOverrides[raw.id] || raw;
  }, [quickCheckSource, sources, localSourceOverrides]);

  const handleSaveManualPlan = async (nextPlan: CoverPlanData) => {
    const withTs: CoverPlanData = { ...nextPlan, updated_at: new Date().toISOString() };
    setCoverPlan(withTs);
    coverPlanRef.current = withTs;
    setClearedPlanUndo(null);
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, {
        content: buildCoverContentPayload(coverTextRef.current, { cover_plan: withTs }),
      });
      setSaveState('saved');
      await onReload();
      onNotify('쓰기 전 계획을 저장했어요.');
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '쓰기 전 계획을 저장하지 못했어요.', false, activeCover.id);
      throw e;
    }
  };

  const handleClearPlan = async () => {
    if (!activeCover) return;
    const prevPlan = coverPlanRef.current;
    setCoverPlan(null);
    coverPlanRef.current = null;
    const nextContent: Record<string, any> = buildCoverContentPayload(coverTextRef.current);
    delete nextContent.cover_plan;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, { content: nextContent });
      setSaveState('saved');
      if (prevPlan) {
        setClearedPlanUndo({ outputId: activeCover.id, plan: prevPlan });
      }
      await onReload();
      onNotify('저장된 계획을 지웠어요.');
    } catch (e) {
      setCoverPlan(prevPlan);
      coverPlanRef.current = prevPlan;
      markSaveFailed(e, '계획을 지우지 못했어요.', false, activeCover.id);
    }
  };

  const handleUndoClearPlan = async () => {
    if (!activeCover || !clearedPlanUndo || clearedPlanUndo.outputId !== activeCover.id) return;
    const restored = clearedPlanUndo.plan;
    await handleSaveManualPlan(restored);
    setClearedPlanUndo(null);
    onNotify('방금 지운 계획을 되돌렸어요.');
  };

  const pendingPlanProposal = useMemo(
    () => [...pendingProposals].reverse().find((x) => x.kind === 'v3-cover-plan') || null,
    [pendingProposals]
  );

  const pendingCompareProposal = useMemo(
    () => [...pendingProposals].reverse().find((x) => x.kind === 'v3-cover-compare') || null,
    [pendingProposals]
  );

  const lastAcceptedDraftChecks = useMemo(
    () => (docTab === 'cover' ? extractLastAcceptedDraftChecks(messages) : null),
    [docTab, messages]
  );

  const proposalRoundByMsg = useMemo(
    () => (docTab === 'cover' ? buildProposalRoundLabels(messages) : {}),
    [docTab, messages]
  );

  const syncOutputUpdatedAtFromResult = (oid: string, result: any) => {
    const ts = result?.updated_at || result?.output?.updated_at;
    if (ts) {
      outputUpdatedAtRef.current[oid] = ts;
      if (docConflictRef.current?.outputId === oid) {
        docConflictRef.current = null;
        setDocConflict(null);
      }
    }
  };

  const handleChooseCompare = async (slot: 'a' | 'b', editedText?: string) => {
    if (!pendingCompareProposal || !activeCover) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: pendingCompareProposal.scope_key || scopeKey,
        message_id: pendingCompareProposal.message_id,
        proposal_id: pendingCompareProposal.proposal_id,
        action: editedText !== undefined ? 'edit' : 'accept',
        choice: slot,
        ...(editedText !== undefined ? { edited_data: { text: editedText } } : {}),
      });
      syncOutputUpdatedAtFromResult(activeCover.id, res.result);
      if (res.chat?.messages) setMessages(res.chat.messages);
      setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingCompareProposal.proposal_id));
      const savedTxt =
        res.result?.output?.content?.text ||
        editedText ||
        pendingCompareProposal.data?.slots?.[slot]?.text ||
        '';
      if (savedTxt) setCoverText(savedTxt);
      if (res.result?.revealed) {
        setCompareReveal(res.result.revealed);
        if (res.result.revealed.stats) setCompareStats(res.result.revealed.stats);
      }
      await onReload();
      await refreshRlhf(activeCover.id);
      onNotify('고르신 글을 본문에 저장하고 어떤 방식이었는지 공개했어요.');
    } catch (e: any) {
      onNotify(e?.message || '견주기 초안을 저장하지 못했어요.', true);
    }
  };

  const handleDiscardCompare = async () => {
    if (!pendingCompareProposal) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: pendingCompareProposal.scope_key || scopeKey,
        message_id: pendingCompareProposal.message_id,
        proposal_id: pendingCompareProposal.proposal_id,
        action: 'discard',
      });
      if (res.chat?.messages) setMessages(res.chat.messages);
      setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingCompareProposal.proposal_id));
      onNotify('견주기 초안을 버렸어요.');
    } catch (e: any) {
      onNotify(e?.message || '견주기 초안을 버리지 못했어요.', true);
    }
  };

  const handleDecidePlanProposal = async (action: 'accept' | 'edit' | 'discard', edited?: CoverPlanData) => {
    if (!pendingPlanProposal || !activeCover) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: pendingPlanProposal.scope_key || scopeKey,
        message_id: pendingPlanProposal.message_id,
        proposal_id: pendingPlanProposal.proposal_id,
        action,
        ...(action === 'edit' && edited ? { edited_data: edited } : {}),
      });
      if (res.chat?.messages) setMessages(res.chat.messages);
      if (action !== 'discard') {
        syncOutputUpdatedAtFromResult(activeCover.id, res.result);
      }
      setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingPlanProposal.proposal_id));
      setChatJumpLabel(null);
      setRightJumpTarget(null);
      if (action !== 'discard') {
        const saved = res.result?.content?.cover_plan || edited || pendingPlanProposal.data;
        setCoverPlan(saved);
        coverPlanRef.current = saved;
        await onReload();
        onNotify(action === 'edit' ? '고친 계획을 저장했어요.' : '계획을 저장했어요. 이제 이 계획대로 초안을 써 보세요.');
      } else {
        onNotify('계획 제안을 버렸어요.');
      }
    } catch (e: any) {
      onNotify(e?.message || '계획 제안을 처리하지 못했어요.', true);
    }
  };

  const handleAppealChange = (rawVal: number) => {
    const snapped = normalizeAppealLevel(rawVal);
    if (snapped === appealLevelRef.current) return;
    saveCoverCitation(citedIdsRef.current, includeCredsRef.current, selectedPointIdsRef.current, snapped);
  };

  const toggleCitedSource = (sid: string) => {
    const cur = citedIdsRef.current;
    const next = cur.includes(sid) ? cur.filter((x) => x !== sid) : [...cur, sid];
    saveCoverCitation(next, includeCredsRef.current, selectedPointIdsRef.current);
  };
  const toggleCitedSourceRef = useRef(toggleCitedSource);
  toggleCitedSourceRef.current = toggleCitedSource;
  const toggleCitedSourceStable = useCallback((sid: string) => {
    toggleCitedSourceRef.current(sid);
  }, []);

  const toggleCompanyPoint = (pid: string) => {
    const cur = selectedPointIdsRef.current;
    const next = cur.includes(pid) ? cur.filter((x) => x !== pid) : [...cur, pid];
    saveCoverCitation(citedIdsRef.current, includeCredsRef.current, next);
  };

  const saveCoverTitleNow = async (silent = false): Promise<boolean> => {
    const cov = activeCoverRef.current;
    if (!cov) return true;
    const trimmed = coverTitleValRef.current.trim();
    const prevTitle = cov.title || '';
    if (!coverTitleDirtyRef.current && trimmed === prevTitle) return true;
    const patch: Record<string, any> = { title: trimmed };
    if (
      !isBlankCoverTitle(trimmed) &&
      isBlankCoverTitle(prevTitle) &&
      selectedPointIdsRef.current.length === 0 &&
      companyPoints.length > 0
    ) {
      const rec = recommendDefaultPointIds(target.intel, trimmed);
      patch.content = buildCoverContentPayload(coverTextRef.current, {
        selected_point_ids: rec,
        points_initialized: true,
      });
      setSelectedPointIds(rec);
      if (!silent && rec.length > 0) {
        onNotify(`입력한 문항 유형에 맞는 핵심 기업 포인트 ${rec.length}개를 자동으로 골랐어요.`);
      }
    }
    if (docConflictRef.current?.outputId === cov.id) return false;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, patch);
      coverTitleDirtyRef.current = false;
      if (!coverDirtyRef.current && !coverLimitDirtyRef.current) setSaveState('saved');
      await onReload();
      return true;
    } catch (e) {
      coverTitleDirtyRef.current = true;
      markSaveFailed(e, '문항 제목을 저장하지 못했어요.', silent, cov.id);
      return false;
    }
  };

  const handleCoverCountRuleChange = async (nextRule: CoverCountRule) => {
    setCoverCountRule(nextRule);
    const cov = activeCoverRef.current;
    if (!cov) return;
    if (docConflictRef.current?.outputId === cov.id) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, { count_rule: nextRule });
      if (!coverDirtyRef.current && !coverTitleDirtyRef.current && !coverLimitDirtyRef.current) setSaveState('saved');
      await onReload();
    } catch (e) {
      markSaveFailed(e, '글자 수 기준을 저장하지 못했어요.', false, cov.id);
    }
  };

  const saveCoverLimitNow = async (silent = false): Promise<boolean> => {
    const cov = activeCoverRef.current;
    if (!cov) return true;
    if (docConflictRef.current?.outputId === cov.id) return false;
    const num = Number(coverLimitValRef.current) || null;
    if (!coverLimitDirtyRef.current && num === cov.limit_chars) return true;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, { limit_chars: num });
      coverLimitDirtyRef.current = false;
      if (!coverDirtyRef.current && !coverTitleDirtyRef.current) setSaveState('saved');
      await onReload();
      return true;
    } catch (e) {
      coverLimitDirtyRef.current = true;
      markSaveFailed(e, '목표 글자 수를 저장하지 못했어요.', silent, cov.id);
      return false;
    }
  };

  const flushCoverSave = async (overrideText?: string, opts?: { silent?: boolean }): Promise<boolean> => {
    const cov = activeCoverRef.current;
    if (!cov) return true;
    if (coverTimerRef.current !== null) {
      window.clearTimeout(coverTimerRef.current);
      coverTimerRef.current = null;
    }
    if (docConflictRef.current?.outputId === cov.id) return false;
    const textToSave = overrideText !== undefined ? overrideText : coverTextRef.current;
    if (!coverDirtyRef.current && overrideText === undefined) {
      let ok = true;
      if (coverTitleDirtyRef.current) ok = (await saveCoverTitleNow(Boolean(opts?.silent))) && ok;
      if (coverLimitDirtyRef.current) ok = (await saveCoverLimitNow(Boolean(opts?.silent))) && ok;
      return ok;
    }
    const mySeq = ++coverSaveSeqRef.current;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, {
        content: buildCoverContentPayload(textToSave),
      });
      if (coverSaveSeqRef.current === mySeq) {
        coverDirtyRef.current = false;
      }
      if (coverTitleDirtyRef.current) await saveCoverTitleNow(Boolean(opts?.silent));
      if (coverLimitDirtyRef.current) await saveCoverLimitNow(Boolean(opts?.silent));
      if (!coverDirtyRef.current && !coverTitleDirtyRef.current && !coverLimitDirtyRef.current) {
        setSaveState('saved');
      }
      await onReload();
      return true;
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '자소서를 저장하지 못했어요.', Boolean(opts?.silent), cov.id);
      return false;
    }
  };

  const handleCoverTextChange = (nextVal: string) => {
    setCoverText(nextVal);
    coverTextRef.current = nextVal;
    coverDirtyRef.current = true;
    const editSeq = ++coverSaveSeqRef.current;
    if (coverTimerRef.current !== null) window.clearTimeout(coverTimerRef.current);
    const cid = activeCover?.id;
    if (cid && docConflictRef.current?.outputId === cid) {
      return;
    }
    setSaveState('saving');
    setSaveErrorHint('');
    coverTimerRef.current = window.setTimeout(async () => {
      coverTimerRef.current = null;
      if (!cid || !coverDirtyRef.current) return;
      if (docConflictRef.current?.outputId === cid) return;
      try {
        await saveOutputWithLock(cid, {
          content: buildCoverContentPayload(coverTextRef.current),
        });
        if (coverSaveSeqRef.current === editSeq) {
          coverDirtyRef.current = false;
          if (!coverTitleDirtyRef.current && !coverLimitDirtyRef.current) {
            setSaveState('saved');
          }
        }
        onReload().catch(() => {});
      } catch (e) {
        coverDirtyRef.current = true;
        markSaveFailed(e, '자소서를 저장하지 못했어요.', false, cid);
      }
    }, 700);
  };

  const cancelCoverOrAbEditing = () => {
    if (proposalEditDirtyRef.current) {
      if (!window.confirm('고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setCoverEditingProposal(false);
    setAbEditingSide(null);
  };

  // Esc로 고쳐서 받기 편집 취소 (고친 내용이 있을 때만 확인)
  useEffect(() => {
    if (!coverEditingProposal && !abEditingSide) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelCoverOrAbEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [coverEditingProposal, abEditingSide]);

  const acceptProposal = async () => {
    if (!pendingProposal || !activeCover) return;
    const nextText = pendingProposal.text;
    try {
      if (pendingProposal.proposalId && pendingProposal.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingProposal.scopeKey || scopeKey,
          message_id: pendingProposal.messageId,
          proposal_id: pendingProposal.proposalId,
          action: 'accept',
        });
        syncOutputUpdatedAtFromResult(activeCover.id, res.result);
        if (res.chat?.messages) setMessages(res.chat.messages);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
        setCoverText(nextText);
        setPendingProposal(null);
        setCoverEditingProposal(false);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await onReload();
      } else {
        setCoverText(nextText);
        setPendingProposal(null);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await flushCoverSave(nextText);
      }
      onNotify('AI 초안을 본문에 저장했어요.');
    } catch (e: any) {
      onNotify(e?.message || '초안을 저장하지 못했어요.', true);
    }
  };

  const acceptEditedProposal = async () => {
    if (!pendingProposal || !activeCover) return;
    const nextText = coverEditText;
    try {
      if (pendingProposal.proposalId && pendingProposal.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingProposal.scopeKey || scopeKey,
          message_id: pendingProposal.messageId,
          proposal_id: pendingProposal.proposalId,
          action: 'edit',
          edited_data: { text: nextText },
        });
        syncOutputUpdatedAtFromResult(activeCover.id, res.result);
        if (res.chat?.messages) setMessages(res.chat.messages);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
        setCoverText(nextText);
        setPendingProposal(null);
        setCoverEditingProposal(false);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await onReload();
      } else {
        setCoverText(nextText);
        setPendingProposal(null);
        setCoverEditingProposal(false);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await flushCoverSave(nextText);
      }
      onNotify('고친 대로 본문에 저장했어요.');
    } catch (e: any) {
      onNotify(e?.message || '고친 초안을 저장하지 못했어요.', true);
    }
  };

  const discardProposal = async () => {
    if (!pendingProposal) return;
    try {
      if (pendingProposal.proposalId && pendingProposal.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingProposal.scopeKey || scopeKey,
          message_id: pendingProposal.messageId,
          proposal_id: pendingProposal.proposalId,
          action: 'discard',
        });
        if (res.chat?.messages) setMessages(res.chat.messages);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
      }
      setPendingProposal(null);
      setCoverEditingProposal(false);
      setChatJumpLabel(null);
      setRightJumpTarget(null);
      onNotify('AI 초안을 버렸어요.');
    } catch (e: any) {
      onNotify(e?.message || '초안을 버리지 못했어요.', true);
    }
  };

  // === 이력서 저장 ===
  // 입력칸을 떠나면서 이미 보낸 저장을 바로 뒤의 내보내기에서 한 번 더 보내지 않는다.
  const saveResumeContent = (patch: Record<string, any> = {}, opts?: { silent?: boolean }): Promise<boolean> => {
    const id = resumeOutRef.current?.id;
    const pending = pendingResumeSave.current;
    if (pending && pending.id === id && pending.seq === resumeSaveSeqRef.current && !Object.keys(patch).length) {
      return pending.promise;
    }
    const promise = persistResumeContent(patch, opts);
    if (id) {
      pendingResumeSave.current = { id, seq: resumeSaveSeqRef.current, promise };
      const clear = () => {
        if (pendingResumeSave.current?.promise === promise) pendingResumeSave.current = null;
      };
      promise.then(clear, clear);
    }
    return promise;
  };

  const persistResumeContent = async (patch: Record<string, any> = {}, opts?: { silent?: boolean }): Promise<boolean> => {
    const ro = resumeOutRef.current;
    if (!ro) return true;
    setResetUndo((prev) => (prev.resume ? { ...prev, resume: null } : prev));
    if (resumeTimerRef.current !== null) {
      window.clearTimeout(resumeTimerRef.current);
      resumeTimerRef.current = null;
    }
    if (docConflictRef.current?.outputId === ro.id) return false;
    const mySeq = ++resumeSaveSeqRef.current;
    const nextContent = {
      ...(ro.content || {}),
      headline: resHeadlineRef.current,
      summary: resSummaryRef.current,
      skills: resSkillsRef.current,
      bullets_by_source: resBulletsRef.current,
      source_order: resSourceOrderRef.current,
      excluded_source_ids: resExcludedIdsRef.current,
      ...patch,
    };
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(ro.id, { content: nextContent });
      if (resumeSaveSeqRef.current === mySeq) {
        resumeDirtyRef.current = false;
        resumeDirtyFieldsRef.current.clear();
        setSaveState('saved');
        onReload().catch(() => {});
      }
      return true;
    } catch (e) {
      resumeDirtyRef.current = true;
      markSaveFailed(e, '이력서를 저장하지 못했어요.', Boolean(opts?.silent), ro.id);
      return false;
    }
  };

  const scheduleResumeSave = () => {
    setResetUndo((prev) => (prev.resume ? { ...prev, resume: null } : prev));
    resumeDirtyRef.current = true;
    resumeSaveSeqRef.current += 1;
    if (resumeTimerRef.current !== null) window.clearTimeout(resumeTimerRef.current);
    if (resumeOutRef.current && docConflictRef.current?.outputId === resumeOutRef.current.id) return;
    setSaveState('saving');
    setSaveErrorHint('');
    resumeTimerRef.current = window.setTimeout(() => {
      resumeTimerRef.current = null;
      if (resumeDirtyRef.current) {
        void saveResumeContent({}, { silent: false });
      }
    }, 700);
  };

  // === 포트폴리오 슬라이드 디바운스 저장 (한글 IME 안전!) ===
  const flushSlidesSave = async (opts?: { silent?: boolean }): Promise<boolean> => {
    const po = portOutRef.current;
    if (!po || !slidesDirtyRef.current) return true;
    if (slideTimerRef.current !== null) {
      window.clearTimeout(slideTimerRef.current);
      slideTimerRef.current = null;
    }
    if (docConflictRef.current?.outputId === po.id) return false;
    const mySeq = ++slidesSaveSeqRef.current;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(po.id, { content: { ...(po.content || {}), slides: slidesDraftRef.current } });
      if (slidesSaveSeqRef.current === mySeq) {
        slidesDirtyRef.current = false;
        setSaveState('saved');
      }
      onReload().catch(() => {});
      return true;
    } catch (e) {
      slidesDirtyRef.current = true;
      markSaveFailed(e, '포트폴리오를 저장하지 못했어요.', Boolean(opts?.silent), po.id);
      return false;
    }
  };

  const persistSlides = (nextSlides: any[], immediate = false) => {
    setResetUndo((prev) => (prev.portfolio ? { ...prev, portfolio: null } : prev));
    setSlidesDraft(nextSlides);
    slidesDraftRef.current = nextSlides;
    if (!portOutRef.current) return;
    if (slideTimerRef.current !== null) window.clearTimeout(slideTimerRef.current);
    slidesDirtyRef.current = true;
    slidesSaveSeqRef.current += 1;
    if (docConflictRef.current?.outputId === portOutRef.current.id) return;
    setSaveState('saving');
    setSaveErrorHint('');
    if (immediate) {
      void flushSlidesSave();
    } else {
      slideTimerRef.current = window.setTimeout(() => {
        slideTimerRef.current = null;
        void flushSlidesSave();
      }, 650);
    }
  };

  const hasPendingWrite = () =>
    coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current ||
    resumeDirtyRef.current || slidesDirtyRef.current;

  const flushAllWriteSaves = async (silent = false): Promise<boolean> => {
    let ok = true;
    if (coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current) {
      ok = (await flushCoverSave(undefined, { silent })) && ok;
    }
    if (resumeDirtyRef.current) {
      ok = (await saveResumeContent({}, { silent })) && ok;
    }
    if (slidesDirtyRef.current) {
      ok = (await flushSlidesSave({ silent })) && ok;
    }
    return ok && !hasPendingWrite() && !docConflictRef.current;
  };

  // 내보내기와 교체는 서버에 저장된 글을 쓴다. 저장을 기다리는 중 새 입력이 생겨도 멈춘다.
  const prepareDocumentAction = async (): Promise<boolean> => {
    const scope = activeScopeRef.current;
    const saved = !docConflictRef.current && await flushAllWriteSaves(true);
    if (!mountedRef.current || scope !== activeScopeRef.current) return false;
    if (docConflictRef.current) {
      onNotify('다른 창과 겹친 글이 있어요. 어느 글을 남길지 먼저 골라 주세요.', true);
      return false;
    }
    if (!saved || hasPendingWrite()) {
      onNotify('저장되지 않은 글이 있어요. 저장 상태를 확인한 뒤 다시 시도해 주세요.', true);
      return false;
    }
    return true;
  };

  const openDocumentImport = async (scope: ResetDocScope) => {
    if (resetBusy || !(await prepareDocumentAction())) return;
    importVersionRef.current = documentVersion(scope);
    setImportModalScope(scope);
  };

  useEffect(() => {
    return registerSaveGuard(`target-write:${target.id}`, {
      isDirty: hasPendingWrite,
      isFailed: () => saveStateRef.current === 'failed' && !docConflictRef.current,
      isConflicted: () => Boolean(docConflictRef.current),
      hasProposalEdit: () => proposalEditDirtyRef.current,
      isStreaming: () => streamingRef.current,
      onAbortStreamBeforeLeave: () => {
        if (streamingRef.current) {
          const curScope = activeScopeRef.current;
          if (lastSentMsgRef.current) {
            saveAbortedStream(curScope, lastSentMsgRef.current, 'left');
          }
          api.cancelStream(curScope, runIdRef.current);
          streamingRef.current = false;
          setStreaming(false);
          setCancelReady(false);
          setRunId(null);
          setStreamDraft('');
          setStatusNote('');
        }
      },
      flushNow: () => flushAllWriteSaves(true),
      flushKeepalive: () => {
        const cov = activeCoverRef.current;
        if (
          cov &&
          docConflictRef.current?.outputId !== cov.id &&
          (coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current)
        ) {
          const patch: Record<string, any> = {};
          const exp = outputUpdatedAtRef.current[cov.id] || cov.updated_at;
          if (exp) patch.expected_updated_at = exp;
          if (coverDirtyRef.current) {
            patch.content = buildCoverContentPayload(coverTextRef.current);
          }
          if (coverTitleDirtyRef.current) {
            patch.title = coverTitleValRef.current.trim();
          }
          if (coverLimitDirtyRef.current) {
            patch.limit_chars = Number(coverLimitValRef.current) || null;
          }
          keepalivePut(`/outputs/${encodeURIComponent(cov.id)}`, patch);
        }
        const ro = resumeOutRef.current;
        if (ro && docConflictRef.current?.outputId !== ro.id && resumeDirtyRef.current) {
          const exp = outputUpdatedAtRef.current[ro.id] || ro.updated_at;
          keepalivePut(`/outputs/${encodeURIComponent(ro.id)}`, {
            ...(exp ? { expected_updated_at: exp } : {}),
            content: {
              ...(ro.content || {}),
              headline: resHeadlineRef.current,
              summary: resSummaryRef.current,
              skills: resSkillsRef.current,
              bullets_by_source: resBulletsRef.current,
              source_order: resSourceOrderRef.current,
              excluded_source_ids: resExcludedIdsRef.current,
            },
          });
        }
        const po = portOutRef.current;
        if (po && docConflictRef.current?.outputId !== po.id && slidesDirtyRef.current) {
          const exp = outputUpdatedAtRef.current[po.id] || po.updated_at;
          keepalivePut(`/outputs/${encodeURIComponent(po.id)}`, {
            ...(exp ? { expected_updated_at: exp } : {}),
            content: { ...(po.content || {}), slides: slidesDraftRef.current },
          });
        }
      },
      retryFailed: () => flushAllWriteSaves(true),
    });
  }, [target.id]);

  const updateCurrentSlide = (patch: Record<string, any>, immediate = false) => {
    const nextSlides = slidesDraft.map((s, idx) => (idx === activeSlideIdx ? { ...s, ...patch } : s));
    persistSlides(nextSlides, immediate);
  };

  const moveCurrentSlide = (delta: -1 | 1) => {
    const targetIdx = activeSlideIdx + delta;
    if (targetIdx < 0 || targetIdx >= slidesDraft.length) return;
    const next = [...slidesDraft];
    const [moved] = next.splice(activeSlideIdx, 1);
    next.splice(targetIdx, 0, moved);
    setActiveSlideIdx(targetIdx);
    persistSlides(next, true);
  };

  const addSlide = () => {
    const newSlide = {
      id: `s-custom-${Date.now()}`,
      kind: 'project',
      source_id: '',
      title: '새 프로젝트 슬라이드',
      subtitle: '핵심 맥락 한 줄',
      tags: [],
      bullets: ['문제와 배경을 한 줄로 적어 주세요.', '내가 직접 실행한 핵심 행동을 적어 주세요.'],
      metric: '',
      decision: '',
      image_url: '',
      image_caption: '',
    };
    const insertAt = Math.max(1, slidesDraft.length - 1);
    const next = [...slidesDraft.slice(0, insertAt), newSlide, ...slidesDraft.slice(insertAt)];
    setActiveSlideIdx(insertAt);
    persistSlides(next, true);
    onNotify('새 슬라이드를 추가했어요.');
  };

  const deleteCurrentSlide = () => {
    if (slidesDraft.length <= 1) return;
    if (!window.confirm('이 슬라이드를 삭제할까요?')) return;
    const next = slidesDraft.filter((_, i) => i !== activeSlideIdx);
    setActiveSlideIdx(Math.max(0, activeSlideIdx - 1));
    persistSlides(next, true);
    onNotify('슬라이드를 삭제했어요.');
  };

  const handleScopedDocReset = async (scope: ResetDocScope) => {
    if (resetBusy) return;
    const docLabel = scope === 'resume' ? '맞춤 이력서' : '16:9 포트폴리오';
    const otherLabel = scope === 'resume' ? '포트폴리오' : '이력서';
    if (
      !window.confirm(
        `${docLabel}를 연결한 내 경험 원문 기준으로 다시 채울까요?\n${otherLabel}는 바뀌지 않고, 지금 내용은 되돌릴 수 있게 백업해요.`
      )
    ) {
      return;
    }
    setResetBusy(true);
    try {
      if (!(await prepareDocumentAction())) return;
      if (scope === 'resume') resumeFocusedFieldRef.current = null;
      const res = await docsResetApi.rebuildScoped(target.id, scope, documentVersion(scope));
      const version = res.outputs?.find(o => o.kind === scope)?.updated_at || '';
      const backupId = res?.reset_backups?.[scope]?.backup_id || null;
      setResetUndo((prev) => ({ ...prev, [scope]: backupId ? { backupId, reason: 'reset', version } : null }));
      setSaveState('saved');
      await onReload();
      onNotify(`경험 기준으로 ${docLabel}를 다시 채웠어요.`);
    } catch (e) {
      onNotify(formatSaveError(e, `${docLabel}를 다시 채우지 못했어요.`), true);
    } finally {
      setResetBusy(false);
    }
  };

  const handleUndoDocReset = async (scope: ResetDocScope) => {
    const undoInfo = resetUndo[scope];
    if (!undoInfo?.backupId || resetBusy) return;
    const docLabel = scope === 'resume' ? '맞춤 이력서' : '16:9 포트폴리오';
    setResetBusy(true);
    try {
      if (!(await prepareDocumentAction())) return;
      if (scope === 'resume') resumeFocusedFieldRef.current = null;
      const restored = await docsResetApi.restoreReset(target.id, undoInfo.backupId, scope, undoInfo.version);
      const version = restored.target.outputs?.find(o => o.kind === scope)?.updated_at || '';
      const redoId = undoInfo.reason !== 'redo' && restored.backup?.backup_id;
      setResetUndo((prev) => ({ ...prev, [scope]: redoId ? { backupId: redoId, reason: 'redo', version } : null }));
      setSaveState('saved');
      await onReload();
      onNotify(
        undoInfo.reason === 'redo'
          ? '되돌리기 직전의 서류를 다시 불러왔어요.'
          : undoInfo.reason === 'import'
          ? `가져오기 전 ${docLabel}로 되돌렸어요.`
          : `다시 채우기 전 ${docLabel}로 되돌렸어요.`
      );
    } catch (e) {
      onNotify(formatSaveError(e, `${docLabel} 되돌리기에 실패했어요.`), true);
    } finally {
      setResetBusy(false);
    }
  };

  const chooseAbVariant = async (choice: 'a' | 'b', editedText?: string) => {
    if (!pendingAb || !activeCover) return;
    const chosen = choice === 'a' ? pendingAb.variantA : pendingAb.variantB;
    const rejected = choice === 'a' ? pendingAb.variantB : pendingAb.variantA;
    const finalText = editedText !== undefined ? editedText : chosen.text;
    try {
      if (pendingAb.proposalId && pendingAb.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingAb.scopeKey || scopeKey,
          message_id: pendingAb.messageId,
          proposal_id: pendingAb.proposalId,
          action: editedText !== undefined ? 'edit' : 'accept',
          choice,
          ...(editedText !== undefined ? { edited_data: { text: finalText } } : {}),
        });
        syncOutputUpdatedAtFromResult(activeCover.id, res.result);
        if (res.chat?.messages) setMessages(res.chat.messages);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingAb.proposalId));
        setCoverText(finalText);
        setPendingAb(null);
        setAbEditingSide(null);
        await onReload();
      } else {
        setCoverText(finalText);
        setPendingAb(null);
        setAbEditingSide(null);
        await flushCoverSave(finalText);
      }
    } catch (e: any) {
      onNotify(e?.message || 'A/B 초안을 저장하지 못했어요.', true);
      return;
    }
    try {
      await api.addDraftFeedback({
        kind: 'ab_choice',
        target_id: target.id,
        output_id: activeCover.id,
        qtype: coverTitle.slice(0, 35),
        polarity: choice,
        reason_tag: abReason,
        chosen_style: chosen.style_label || (choice === 'a' ? '담백·경험 직서형' : '기준·판단 강조형'),
        rejected_style: rejected.style_label || (choice === 'a' ? '기준·판단 강조형' : '담백·경험 직서형'),
        chosen_excerpt: finalText.slice(0, 140),
        rejected_excerpt: rejected.text.slice(0, 140),
      });
      await refreshRlhf(activeCover.id);
    } catch {
      // ignore
    }
    onNotify(
      editedText !== undefined
        ? `${choice.toUpperCase()}안을 고친 대로 저장했어요.`
        : `${choice.toUpperCase()}안(${chosen.style_label})을 저장하고 내 문체 선호에 기록했어요.`
    );
  };

  const discardAb = async () => {
    if (!pendingAb) return;
    try {
      if (pendingAb.proposalId && pendingAb.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingAb.scopeKey || scopeKey,
          message_id: pendingAb.messageId,
          proposal_id: pendingAb.proposalId,
          action: 'discard',
        });
        if (res.chat?.messages) setMessages(res.chat.messages);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingAb.proposalId));
      }
      setPendingAb(null);
      setAbEditingSide(null);
      onNotify('A/B 초안을 버렸어요.');
    } catch (e: any) {
      onNotify(e?.message || 'A/B 초안을 버리지 못했어요.', true);
    }
  };

  const saveSentenceFeedback = async (sentText: string, polarity: 'good' | 'bad', reasonTag: string, note = '') => {
    if (!activeCover) return;
    try {
      await api.addDraftFeedback({
        kind: 'sentence',
        target_id: target.id,
        output_id: activeCover.id,
        qtype: coverTitle.slice(0, 35),
        polarity,
        sentence_text: sentText,
        reason_tag: reasonTag,
        note: note.trim(),
      });
      setActiveSentRate(null);
      setSentNoteDraft('');
      await refreshRlhf(activeCover.id);
      onNotify(polarity === 'good' ? '👍 좋은 말투로 기록했어요. 다음 작성에 반영해요.' : '👎 어색한 문장으로 기록했어요. 다음 작성에서 피해요.');
    } catch (e: any) {
      onNotify(e?.message || '피드백 저장에 실패했어요.', true);
    }
  };

  const sendAI = async (
    overrideMsg?: string,
    opts?: { abMode?: boolean; planMode?: boolean; compareMode?: boolean; coverPlanOverride?: CoverPlanData }
  ) => {
    const msg = (overrideMsg !== undefined ? overrideMsg : chatInput).trim();
    if (!msg || !activeOutput || streaming) return;
    if (!(await prepareDocumentAction()) || streamingRef.current) return;
    const reqScope = scopeKey;
    const reqOutputId = activeOutput.id;
    const payload: StreamPayload = {
      mode: 'write',
      scope_key: reqScope,
      target_id: target.id,
      output_id: reqOutputId,
      message: msg,
      agent: agentId,
      exclude_items: requestExclusions,
      ...(docTab === 'cover'
        ? {
            cited_source_ids: citedIdsRef.current,
            include_credentials: includeCredsRef.current,
            selected_point_ids: selectedPointIdsRef.current,
            appeal_level: appealLevelRef.current,
            // 고른 유형은 저장(PUT)이 끝나기를 기다리지 않고 지금 화면의 값을 함께 보낸다(막 고른 직후에 누르면 앞의 유형으로 쓰이던 틈을 막는다)
            style_type_id: styleTypeIdRef.current,
            decision_type_id: decisionTypeIdRef.current,
            ab_mode: Boolean(opts?.abMode),
            plan_mode: Boolean(opts?.planMode),
            compare_mode: Boolean(opts?.compareMode),
            cover_plan: opts?.coverPlanOverride ?? coverPlanRef.current,
          }
        : {}),
    };
    if (overrideMsg !== undefined) {
      setMobilePane('chat');
      const reviewed = await shortcutReview.confirm(payload);
      if (!reviewed || activeScopeRef.current !== reqScope || !mountedRef.current) return;
      if (hasPendingWrite() || docConflictRef.current) {
        onNotify('검토 중에 글이 바뀌었어요. 저장한 뒤 보낼 내용을 다시 확인해 주세요.', true);
        return;
      }
      payload.exclude_items = reviewed;
    } else if (shortcutReview.pending) {
      shortcutReview.settle(null);
    }
    const reqGen = ++streamGenRef.current;
    const isStale = () => !mountedRef.current || activeScopeRef.current !== reqScope || streamGenRef.current !== reqGen;
    const baseSnapshot = coverText;
    const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    lastSentMsgRef.current = msg;
    streamStartedAtRef.current = Date.now();
    rightUserScrolledRef.current = false;
    setRightJumpTarget(null);
    clearAbortedStream(reqScope);
    setAbortedStream(null);
    setChatInput('');
    setRequestExclusions([]);
    setMessages((prev) => [...prev, { id: tempUserMsgId, role: 'user', text: msg }]);
    setStreaming(true);
    setCancelReady(false);
    if (cancelReadyTimerRef.current !== null) {
      window.clearTimeout(cancelReadyTimerRef.current);
    }
    cancelReadyTimerRef.current = window.setTimeout(() => {
      cancelReadyTimerRef.current = null;
      if (mountedRef.current && streamingRef.current) {
        setCancelReady(true);
      }
    }, 650);
    let accStreamDraft = '';
    setStreamDraft('');
    setStatusNote('');
    setRunId(null);

    await streamAI(
      payload,
      {
        onMeta: (m) => {
          if (isStale()) return;
          setRunId(m.run_id);
        },
        onDelta: (c) => {
          if (isStale()) return;
          setStatusNote('');
          accStreamDraft += c;
          setStreamDraft((p) => p + c);
        },
        onStatus: (m) => {
          if (isStale()) return;
          setStatusNote(m);
        },
        onReset: () => {
          if (isStale()) return;
          accStreamDraft = '';
          setStreamDraft('');
        },
        onDone: async (res) => {
          if (isStale()) return;
          if (cancelReadyTimerRef.current !== null) {
            window.clearTimeout(cancelReadyTimerRef.current);
            cancelReadyTimerRef.current = null;
          }
          setStreaming(false);
          setCancelReady(false);
          setRunId(null);
          setStreamDraft('');
          setStatusNote('');
          lastSentMsgRef.current = '';
          setMessages(res.chat.messages || []);

          const replyIssue = extractAiReplyIssue(res.patches);
          if (replyIssue) {
            onNotify(replyIssue.message, true);
            return;
          }

          const hasAnyProposal = (res.patches || []).some((p) =>
            ['v3-cover-ab', 'v3-cover-draft', 'v3-cover-plan', 'v3-cover-compare', 'v3-resume-patch', 'v3-portfolio-patch'].includes(p.kind)
          );
          if (hasAnyProposal) {
            try {
              const pend = await proposalsApi.listPending(reqScope);
              if (!isStale()) {
                applyPendingItemsForScope(reqScope, pend.items || [], baseSnapshot, true);
                setMobilePane('card');
                const hasPlan = (res.patches || []).some((p) => p.kind === 'v3-cover-plan');
                const hasCompare = (res.patches || []).some((p) => p.kind === 'v3-cover-compare');
                const hasCoverDraft = (res.patches || []).some((p) => p.kind === 'v3-cover-draft' || p.kind === 'v3-cover-ab');
                const cardKind: 'plan' | 'draft' | 'compare' | null = hasPlan
                  ? 'plan'
                  : hasCompare
                  ? 'compare'
                  : hasCoverDraft
                  ? 'draft'
                  : null;
                if (cardKind) {
                  const jumpText = cardKind === 'plan' ? '새 계획이 왔어요' : '새 초안이 왔어요';
                  window.requestAnimationFrame(() => {
                    const pane = rightPaneRef.current;
                    const cardEl =
                      cardKind === 'plan'
                        ? planCardWrapRef.current
                        : cardKind === 'compare'
                        ? compareCardWrapRef.current
                        : draftCardWrapRef.current;
                    if (!pane || !cardEl) return;
                    const pr = pane.getBoundingClientRect();
                    const cr = cardEl.getBoundingClientRect();
                    const isVisible = cr.top >= pr.top - 10 && cr.top <= pr.bottom - 60;
                    if (isVisible) {
                      setRightJumpTarget(null);
                    } else if (rightUserScrolledRef.current) {
                      setRightJumpTarget({ label: jumpText, kind: cardKind });
                    } else {
                      const reduced =
                        typeof window !== 'undefined' &&
                        window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
                      cardEl.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'nearest' });
                      setRightJumpTarget(null);
                    }
                  });
                }
                const hasResumeOrPort = (res.patches || []).some(
                  (p) => p.kind === 'v3-resume-patch' || p.kind === 'v3-portfolio-patch'
                );
                if (hasResumeOrPort) {
                  onNotify('AI 초안이 도착했어요. 바뀐 내용을 보고 받기 · 고쳐서 받기 · 버리기를 골라 주세요.');
                }
              }
            } catch {
              // ignore
            }
          }
        },
        onError: (err) => {
          if (isStale()) return;
          if (cancelReadyTimerRef.current !== null) {
            window.clearTimeout(cancelReadyTimerRef.current);
            cancelReadyTimerRef.current = null;
          }
          setStreaming(false);
          setCancelReady(false);
          setRunId(null);
          setStreamDraft('');
          setStatusNote('');
          if (err.approvalDeclined) {
            setRequestExclusions(payload.exclude_items || []);
            setMessages((prev) => prev.filter((m) => m.id !== tempUserMsgId));
            setChatInput((cur) => (cur ? cur : msg));
            onNotify('보내지 않았어요.');
          } else if (err.cancelled) {
            saveAbortedStream(reqScope, msg, 'manual');
            const rec = getAbortedStream(reqScope);
            setAbortedStream(rec);
            setChatInput((cur) => (cur ? cur : msg));
            onNotify('요청을 중단했어요.');
          } else {
            if (err.chat?.messages) {
              setMessages(err.chat.messages);
            } else {
              setMessages((prev) => [...prev, makeLocalIncompleteMessage(msg, accStreamDraft, err.message)]);
            }
            onNotify(err.message || 'AI가 답을 끝내지 못했어요.', true);
          }
        },
      }
    );
  };

  const startExportProgress = (label: string, hint: string) => {
    if (exportTimerRef.current !== null) {
      window.clearInterval(exportTimerRef.current);
      exportTimerRef.current = null;
    }
    const started = Date.now();
    setExportBanner({ phase: 'working', label, elapsedSec: 0, hint });
    exportTimerRef.current = window.setInterval(() => {
      const sec = Math.floor((Date.now() - started) / 1000);
      setExportBanner((prev) => (prev.phase === 'working' ? { ...prev, elapsedSec: sec } : prev));
    }, 500);
  };

  const stopExportTimer = () => {
    if (exportTimerRef.current !== null) {
      window.clearInterval(exportTimerRef.current);
      exportTimerRef.current = null;
    }
  };

  const handleExportPdf = async (kind: 'resume-pdf' | 'resume-html' | 'portfolio-pdf' | 'portfolio-html', oid: string, fname: string) => {
    if (kind.endsWith('-pdf') && !(profile?.name || '').trim()) {
      if (!window.confirm('이름이 비어 있어요. 이름 자리가 빈 채로 PDF를 만들까요?')) return;
    }
    if (exporting || !(await prepareDocumentAction())) return;
    const isPdf = kind.endsWith('-pdf');
    const docLabel = kind.startsWith('resume') ? '맞춤 이력서 A4 PDF' : '16:9 포트폴리오 PDF';
    setExporting(true);
    if (isPdf) {
      startExportProgress(docLabel, '보통 5~10초쯤 걸려요. 다 되면 브라우저 다운로드 폴더에 자동으로 저장돼요.');
    }
    try {
      await api.downloadExport(kind, oid, fname);
      stopExportTimer();
      if (isPdf) {
        setExportBanner({
          phase: 'done',
          label: docLabel,
          filename: fname,
          hint: '브라우저의 기본 다운로드 폴더(예: 다운로드 / Downloads)에서 방금 저장된 PDF 파일을 열어 확인해 주세요.',
        });
        onNotify(`'${fname}' 파일을 브라우저 다운로드 폴더에 저장했어요.`);
      }
    } catch (e: any) {
      stopExportTimer();
      const errMsg = e?.message || 'PDF를 만들지 못했어요.';
      if (isPdf) {
        setExportBanner({
          phase: 'error',
          label: docLabel,
          error: `${errMsg} 옆의 '미리보기'를 열어 인쇄(Mac은 ⌘P · 윈도우는 Ctrl+P)로 PDF를 저장할 수도 있어요.`,
        });
      }
      onNotify(errMsg, true);
    } finally {
      setExporting(false);
    }
  };

  const handleExportBundle = async () => {
    if (exporting) return;
    if (!(profile?.name || '').trim()) {
      if (!window.confirm('이름이 비어 있어요. 이름 자리가 빈 채로 지원서 한 벌을 만들까요?')) return;
    }
    if (!(await prepareDocumentAction())) return;
    const zipName = makeSafeDocFilename(target.company, '지원서한벌', 'zip');
    setExporting(true);
    startExportProgress(
      '지원서 한 벌(자소서 · 이력서 PDF · 포트폴리오 PDF)',
      '이력서와 포트폴리오 PDF를 함께 만드는 중이라 보통 10~20초쯤 걸려요. 다 되면 브라우저 다운로드 폴더에 ZIP 파일 하나로 저장돼요.'
    );
    try {
      const res = await downloadApplicationBundle(target.id, zipName);
      stopExportTimer();
      setExportBanner({
        phase: 'done',
        label: '지원서 한 벌 묶음',
        filename: res.filename,
        hint: `자소서 글 파일(.txt)과 이력서·포트폴리오 PDF(총 ${res.fileCount}개 파일)를 묶었어요. 브라우저의 기본 다운로드 폴더(다운로드 / Downloads)에서 압축을 풀어 사용해 주세요.`,
      });
      onNotify(`'${res.filename}' 한 벌 묶음을 다운로드 폴더에 저장했어요.`);
    } catch (e: any) {
      stopExportTimer();
      const errMsg = e?.message || '지원서 한 벌 묶음을 만들지 못했어요.';
      setExportBanner({
        phase: 'error',
        label: '지원서 한 벌 묶음',
        error: errMsg,
      });
      onNotify(errMsg, true);
    } finally {
      setExporting(false);
    }
  };

  const activeAppeal = APPEAL_STOPS.find((s) => s.value === appealLevel) || APPEAL_STOPS[2];
  const limit = Number(coverLimit) || 0;
  const curSlide = slidesDraft[activeSlideIdx] || slidesDraft[0] || null;
  const streamView = splitStreamingDraft(streamDraft);

  return (
    <div className={`split-view write-room mobile-show-${mobilePane}`}>
      {/* 좁은 화면 전용 전환 바 (<= 980px) */}
      <div className="mobile-pane-bar">
        <div className="seg" style={{ width: '100%' }}>
          <button type="button" style={{ flex: 1, justifyContent: 'center' }} className={mobilePane === 'chat' ? 'active' : ''} onClick={() => setMobilePane('chat')}>
            전략 · AI 파트너
          </button>
          <button type="button" style={{ flex: 1, justifyContent: 'center' }} className={mobilePane === 'card' ? 'active' : ''} onClick={() => setMobilePane('card')}>
            {docTab === 'cover' ? '자소서 작성' : docTab === 'resume' ? '맞춤 이력서' : '16:9 포트폴리오'}
          </button>
        </div>
      </div>

      {/* LEFT (41%): 기업 방향성 요약 + 연결한 내 경험 + AI 작성 파트너 */}
      <section className="split-left" aria-labelledby="write-left-heading">
        <div className="pane-head">
          <h2 id="write-left-heading" className="fix3b-sr-only">
            {target.company} 전략과 내 경험, AI 대화
          </h2>
          <button
            type="button"
            onClick={() => setShowBrief((v) => !v)}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, border: 0, background: 'transparent', cursor: 'pointer', padding: '4px 2px', minHeight: 28, fontWeight: 800, fontSize: '0.9rem' }}
          >
            {showBrief ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            {target.company} · 전략과 내 경험
          </button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            {docTab === 'cover' ? (
              <span className={`pill ${citedIds.length > 0 || selectedPointIds.length > 0 ? 'pill-accent' : ''}`}>
                경험 {citedIds.length} · 기업 {selectedPointIds.length}
              </span>
            ) : (
              <span className="pill pill-accent">{linkedSources.length}개 연결</span>
            )}
            {messages.length > 0 && !streaming && (
              <button
                type="button"
                className="icon-btn"
                title="이 서류의 대화 기록 비우기"
                aria-label="대화 비우기"
                onClick={async () => {
                  if (!window.confirm('이 서류의 AI 대화 기록만 새로 비울까요? 작성한 본문은 그대로 남아요.')) return;
                  try {
                    await api.resetChat(scopeKey);
                    setMessages([]);
                    setPendingProposals([]);
                    setPendingProposal(null);
                    setPendingAb(null);
                    onNotify('대화를 새로 시작해요.');
                  } catch (e: any) {
                    onNotify(formatSaveError(e, '대화를 비우지 못했어요.'), true);
                  }
                }}
              >
                <RotateCcw size={13} />
              </button>
            )}
          </div>
        </div>

        {showBrief && (
          <div
            className={docTab === 'cover' ? `cover-brief-drawer${showMoreSources && briefTab === 'sources' ? ' is-expanded' : ''}` : undefined}
            role="region"
            aria-label="내 경험과 기업 포인트 목록"
            tabIndex={0}
            style={
              docTab === 'cover'
                ? undefined
                : { padding: '10px 14px', borderBottom: '1px solid var(--rule)', background: 'var(--soft-bg)', display: 'flex', flexDirection: 'column', gap: 8, maxHeight: '46%', overflowY: 'auto' }
            }
          >
            {target.intel?.strategy?.one_sentence && (
              <div style={{ fontSize: 'max(12px, 0.82rem)', lineHeight: 1.5, color: 'var(--ink)', borderLeft: '3px solid var(--accent)', paddingLeft: 9 }}>
                {target.intel.strategy.one_sentence}
              </div>
            )}

            {(target.intel?.company_summary?.official_terms || []).length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {target.intel!.company_summary!.official_terms!.slice(0, 5).map((t, i) => (
                  <button
                    key={i}
                    type="button"
                    className="chip"
                    style={{ fontSize: 'max(12px, 0.8rem)' }}
                    onClick={() => setChatInput((p) => (p ? `${p} '${t}'` : `'${t}' 용어를 자연스럽게 녹여서 `))}
                  >
                    + {t}
                  </button>
                ))}
              </div>
            )}

            {docTab === 'cover' ? (
              <>
                {/* 자소서 전용 2탭 선택기: [이 문항에 쓸 경험] | [녹일 기업 포인트] */}
                <div className="seg" style={{ width: '100%' }} role="tablist" aria-label="문항 반영 재료 선택">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={briefTab === 'sources'}
                    style={{ flex: 1, justifyContent: 'center' }}
                    className={briefTab === 'sources' ? 'active' : ''}
                    onClick={() => setBriefTab('sources')}
                  >
                    이 문항에 쓸 경험 ({citedIds.length})
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={briefTab === 'company'}
                    style={{ flex: 1, justifyContent: 'center' }}
                    className={briefTab === 'company' ? 'active' : ''}
                    onClick={() => setBriefTab('company')}
                  >
                    기업 포인트 ({selectedPointIds.length}/{companyPoints.length})
                  </button>
                </div>

                {briefTab === 'sources' ? (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                      <span>
                        {citedIds.length > 0
                          ? `고른 경험 ${citedIds.length}개만 이 문항에 반영돼요.`
                          : '이 문항에 쓸 경험을 눌러 골라 주세요. 고르지 않은 경험은 반영되지 않아요.'}
                      </span>
                      {citedIds.length > 0 && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          style={{ minHeight: 28, padding: '0 8px', fontSize: 'max(12px, 0.8rem)' }}
                          onClick={() => saveCoverCitation([], includeCreds, selectedPointIds)}
                        >
                          전체 해제
                        </button>
                      )}
                    </div>

                    {extraCoverSources.length > 0 && (
                      <button
                        type="button"
                        className="btn sm cover-other-toggle"
                        aria-expanded={showMoreSources}
                        aria-controls="cover-other-sources"
                        onClick={() => setShowMoreSources((v) => !v)}
                      >
                        {showMoreSources ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                        다른 내 경험 ({extraCoverSources.length})
                      </button>
                    )}
                    {showMoreSources && (
                      <TargetOtherSourcesPicker
                        sources={extraCoverSources}
                        citedIds={citedIds}
                        onToggle={toggleCitedSourceStable}
                      />
                    )}

                    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                      {coverLinkedSources.slice(0, linkedVisibleLimit).map((s) => {
                        const selected = citedIdSet.has(s.id);
                        return (
                          <button
                            key={s.id}
                            type="button"
                            data-cover-source-id={s.id}
                            onClick={() => toggleCitedSource(s.id)}
                            style={{
                              padding: '7px 9px',
                              border: selected ? '1.5px solid var(--accent)' : '1px solid var(--rule)',
                              background: selected ? 'var(--accent-soft)' : 'var(--bg)',
                              fontSize: 'max(12px, 0.82rem)',
                              textAlign: 'left',
                              cursor: 'pointer',
                              width: '100%',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                {selected ? (
                                  <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden="true" />
                                ) : (
                                  <Square size={14} style={{ color: 'var(--faint)', flexShrink: 0 }} aria-hidden="true" />
                                )}
                                <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{s.title}</strong>
                              </span>
                              <span className={`pill ${selected ? 'pill-accent' : ''}`} style={{ flexShrink: 0 }}>
                                {selected ? '인용 중' : '선택'}
                              </span>
                            </div>
                            {(s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary) && (
                              <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 3, paddingLeft: 20 }} className="clamp-2">
                                {s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary}
                              </div>
                            )}
                          </button>
                        );
                      })}
                      {coverLinkedSources.length > linkedVisibleLimit && (
                        <button
                          type="button"
                          className="btn sm"
                          onClick={() => setLinkedVisibleLimit((n) => n + 30)}
                        >
                          연결한 경험 더 보기 ({coverLinkedSources.length - linkedVisibleLimit}개 남음)
                        </button>
                      )}

                      {selectedExtraCoverSources.map((s) => (
                          <button
                            key={s.id}
                            type="button"
                            data-cover-source-id={s.id}
                            onClick={() => toggleCitedSource(s.id)}
                            style={{
                              padding: '7px 9px',
                              border: '1.5px solid var(--accent)',
                              background: 'var(--accent-soft)',
                              fontSize: 'max(12px, 0.8rem)',
                              textAlign: 'left',
                              cursor: 'pointer',
                              width: '100%',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden="true" />
                                <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{s.title}</strong>
                              </span>
                              <span className="pill pill-accent" style={{ flexShrink: 0 }}>인용 중</span>
                            </div>
                          </button>
                        ))}
                    </div>

                    <BrokenSourceRefsBanner
                      rawCitedIds={activeCover?.content?.cited_source_ids}
                      sources={sources}
                      onChangeCitedIds={async (nextIds) => {
                        await saveCoverCitation(nextIds, includeCredsRef.current, selectedPointIdsRef.current);
                      }}
                      onReload={onReload}
                      onNotify={onNotify}
                    />

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6, paddingTop: 2 }}>
                      {credentials.length > 0 && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          style={{ minHeight: 28, padding: '0 6px', fontSize: 'max(12px, 0.8rem)', color: includeCreds ? 'var(--accent)' : 'var(--mute)' }}
                          onClick={() => saveCoverCitation(citedIds, !includeCreds, selectedPointIds)}
                        >
                          {includeCreds ? <CheckSquare size={13} aria-hidden="true" /> : <Square size={13} aria-hidden="true" />}
                          이력·자격도 함께 참고
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                      <span>
                        {isBlankCoverTitle(coverTitle)
                          ? '먼저 오른쪽 위에 자소서 문항을 적으면 문항에 맞는 기업 포인트를 추천해 드려요.'
                          : selectedPointIds.length > 0
                          ? `고른 ${selectedPointIds.length}개 기업 분석 포인트만 이 문항에 반영해요.`
                          : '고른 기업 포인트가 없어 기본 공고 맥락과 내 경험 중심으로 써요.'}
                      </span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                        {companyPoints.length > 0 && !isBlankCoverTitle(coverTitle) && (
                          <button
                            type="button"
                            className="btn ghost sm"
                            style={{ minHeight: 28, padding: '0 7px', fontSize: 'max(12px, 0.8rem)', color: 'var(--accent)' }}
                            onClick={() => {
                              const rec = recommendDefaultPointIds(target.intel, coverTitle || activeCover?.title || '');
                              saveCoverCitation(citedIds, includeCreds, rec);
                              onNotify(rec.length > 0 ? `이 문항에 맞는 핵심 기업 포인트 ${rec.length}개를 골랐어요.` : '경험 중심 문항이라 기업 포인트를 비워 두었어요.');
                            }}
                          >
                            추천 선택
                          </button>
                        )}
                        {selectedPointIds.length > 0 && (
                          <button
                            type="button"
                            className="btn ghost sm"
                            style={{ minHeight: 28, padding: '0 7px', fontSize: 'max(12px, 0.8rem)' }}
                            onClick={() => saveCoverCitation(citedIds, includeCreds, [])}
                          >
                            전체 해제
                          </button>
                        )}
                      </div>
                    </div>

                    {companyPoints.length === 0 ? (
                      <div style={{ padding: '12px 10px', border: '1px dashed var(--rule-strong)', background: 'var(--bg)', fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)', lineHeight: 1.55 }}>
                        아직 기업 분석에서 뽑힌 포인트가 없어요. 위쪽 <strong>1. 기업 분석</strong>에서 기업 분석을 실행하면 공고 요건·재무·공시·직무 핵심 포인트가 여기에 자동으로 모여요.
                      </div>
                    ) : (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                        {companyPoints.map((pt) => {
                          const selected = selectedPointIds.includes(pt.id);
                          return (
                            <button
                              key={pt.id}
                              type="button"
                              onClick={() => toggleCompanyPoint(pt.id)}
                              style={{
                                padding: '7px 9px',
                                border: selected ? '1.5px solid var(--accent)' : '1px solid var(--rule)',
                                background: selected ? 'var(--accent-soft)' : 'var(--bg)',
                                fontSize: 'max(12px, 0.8rem)',
                                textAlign: 'left',
                                cursor: 'pointer',
                                width: '100%',
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                  {selected ? (
                                    <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                                  ) : (
                                    <Square size={14} style={{ color: 'var(--faint)', flexShrink: 0 }} />
                                  )}
                                  <span className="pill" style={{ fontSize: 'max(12px, 0.8rem)', padding: '1px 5px', flexShrink: 0 }}>{pt.category}</span>
                                  <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{pt.title}</strong>
                                </span>
                                <span className={`pill ${selected ? 'pill-accent' : ''}`} style={{ flexShrink: 0 }}>
                                  {selected ? '반영 중' : '선택'}
                                </span>
                              </div>
                              {pt.detail && (
                                <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 3, paddingLeft: 20 }} className="clamp-2">
                                  {pt.detail}
                                </div>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </>
                )}
              </>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                {linkedSources.length === 0 ? (
                  <div style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', padding: '6px 2px', lineHeight: 1.5 }}>
                    연결한 경험이 아직 없어요. 위쪽 <strong>1. 기업 분석</strong>에서 경험을 연결해 보세요.
                  </div>
                ) : (
                  <div className="left-highlight-hint">
                    &apos;AI에게 강조 요청&apos;을 누르면 아래 대화 입력칸에 이 경험을 중심으로 다듬어 달라는 문장이 들어가요.
                  </div>
                )}
                {linkedSources.slice(0, linkedVisibleLimit).map((s) => (
                  <div key={s.id} style={{ padding: '7px 9px', border: '1px solid var(--rule)', background: 'var(--bg)', fontSize: 'max(12px, 0.8rem)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                      <strong style={{ overflowWrap: 'anywhere' }}>{s.title}</strong>
                      <button
                        type="button"
                        className="left-highlight-btn"
                        aria-label={`${s.title} 경험을 중심으로 AI에게 다듬기 요청 문장 넣기`}
                        title="누르면 아래 AI 대화 입력칸에 이 경험을 중심으로 다듬어 달라는 요청이 들어가요"
                        onClick={() => {
                          setChatInput((p) => `${p ? p + ' ' : ''}'${s.title}' 경험을 중심으로 `);
                          window.setTimeout(() => chatInputRef.current?.focus(), 0);
                          onNotify(`'${s.title}' 강조 요청을 아래 대화 입력칸에 넣었어요. 필요한 말을 덧붙여 전송해 주세요.`);
                        }}
                      >
                        AI에게 강조 요청
                      </button>
                    </div>
                    {(s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary) && (
                      <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 2 }} className="clamp-2">
                        {s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary}
                      </div>
                    )}
                  </div>
                ))}
                {linkedSources.length > linkedVisibleLimit && (
                  <button
                    type="button"
                    className="btn sm"
                    onClick={() => setLinkedVisibleLimit((n) => n + 30)}
                  >
                    연결한 경험 더 보기 ({linkedSources.length - linkedVisibleLimit}개 남음)
                  </button>
                )}
              </div>
            )}
          </div>
        )}

        {/* AI 대화 영역 */}
        <div
          ref={chatScrollRef}
          className="chat-scroll"
          onScroll={(e) => {
            const el = e.currentTarget;
            const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 72;
            chatNearBottomRef.current = nearBottom;
            if (nearBottom) {
              setChatJumpLabel(null);
            }
          }}
        >
          {messages.length === 0 && !streaming && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="bubble ai" style={{ fontSize: 'max(12px, 0.82rem)', color: 'var(--soft)' }}>
                {docTab === 'cover'
                  ? '이 문항에 쓸 경험을 고르고 ‘먼저 짜기’로 계획을 세워 보세요. 계획을 확인한 뒤 대화에서 AI 초안을 요청할 수 있어요.'
                  : docTab === 'resume'
                  ? '이력서 제목과 요약, 경험별 내용을 지원 직무에 맞게 다듬어 드려요. 직접 고칠 수도 있어요.'
                  : '연결한 경험과 증빙 이미지를 바탕으로 16:9 슬라이드 문구를 깔끔하게 다듬어 드려요.'}
              </div>
              {docTab !== 'cover' && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {docTab === 'resume' ? (
                    <button type="button" className="chip" onClick={() => sendAI('이 회사 공고와 직무군 관점에 맞춰 헤드라인, 요약, 경험 불릿을 재정렬해 줘.')}>
                      공고 맞춤 이력서 재구성
                    </button>
                  ) : (
                    <button type="button" className="chip" onClick={() => sendAI('연결한 내 경험 카드와 증빙 이미지를 바탕으로 핵심 16:9 슬라이드를 깔끔하게 다듬어 줘.')}>
                      16:9 슬라이드 자동 다듬기
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {messages.map((m, mi) => {
            const propPatches = (m.patches || []).filter((p) => p.proposal_status);
            const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
            const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
            const pendingCoverPatch = docTab === 'cover'
              ? propPatches.find((p) => p.kind === 'v3-cover-draft' && p.proposal_status === 'pending' && p.data?.text)
              : null;
            const pendingDocPatch = docTab === 'resume'
              ? propPatches.find((p) => p.kind === 'v3-resume-patch' && p.proposal_status === 'pending')
              : docTab === 'portfolio'
              ? propPatches.find((p) => p.kind === 'v3-portfolio-patch' && p.proposal_status === 'pending')
              : null;
            const statusLabels: Record<string, string> = {
              pending: '결정 대기 중',
              accepted: '초안 받음',
              edited: '고쳐서 받음',
              discarded: '초안 버림',
            };
            const timeLabel = formatChatTime(m.at);
            const roundLabel = proposalRoundByMsg[m.id] || '';
            const isViewingThisCoverDraft = Boolean(
              pendingCoverPatch &&
                pendingProposal?.proposalId &&
                pendingProposal.proposalId === pendingCoverPatch.proposal_id
            );
            return (
              <div key={m.id} className={`bubble ${m.role === 'user' ? 'user' : 'ai'}`}>
                {(docTab === 'cover' && (timeLabel || roundLabel)) && (
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 6,
                      marginBottom: 5,
                      fontSize: 'max(12px, 0.8rem)',
                      color: m.role === 'user' ? 'inherit' : 'var(--soft)',
                    }}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 700 }}>
                      {roundLabel && <span className="pill">{roundLabel}</span>}
                    </span>
                    {timeLabel && <time dateTime={m.at}>{timeLabel}</time>}
                  </div>
                )}
                {m.role === 'assistant' ? (
                  <>
                    {(m.text || '').trim() && <RichChatText text={m.text} hideBrokenFenceFallback={Boolean(replyIssue)} />}
                    {replyIssue && (
                      <BrokenAiReply
                        issue={replyIssue}
                        fallbackRetryMessage={prevUser}
                        disabled={streaming}
                        onRetry={(retryTxt) => {
                          if (retryTxt) void sendAI(retryTxt);
                        }}
                      />
                    )}
                  </>
                ) : (
                  m.text
                )}
                {propPatches.length > 0 && (
                  <div style={{ marginTop: 8, paddingTop: 7, borderTop: '1px solid var(--rule)', display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    {propPatches.map((pp, idx) => (
                      <span
                        key={pp.proposal_id || idx}
                        className={`pill ${pp.proposal_status === 'accepted' || pp.proposal_status === 'edited' ? 'pill-ok' : pp.proposal_status === 'pending' ? 'pill-accent' : ''}`}
                      >
                        {statusLabels[pp.proposal_status || ''] || '처리됨'}
                      </span>
                    ))}
                    {isViewingThisCoverDraft && (
                      <span className="pill pill-ok" aria-current="true">
                        <Check size={11} aria-hidden="true" /> 지금 보는 중
                      </span>
                    )}
                    {pendingCoverPatch && (
                      <button
                        type="button"
                        className={`btn sm ${isViewingThisCoverDraft ? '' : 'accent'}`}
                        onClick={() => {
                          setPendingProposal({
                            note: pendingCoverPatch.data.note || 'AI 초안',
                            baseText: coverText,
                            text: pendingCoverPatch.data.text,
                            usedSources: Array.isArray(pendingCoverPatch.data.used_sources) ? pendingCoverPatch.data.used_sources : undefined,
                            usedPoints: Array.isArray(pendingCoverPatch.data.used_points) ? pendingCoverPatch.data.used_points : undefined,
                            polishPoints: Array.isArray(pendingCoverPatch.data.polish_points) ? pendingCoverPatch.data.polish_points : undefined,
                            interviewWatchouts: Array.isArray(pendingCoverPatch.data.interview_watchouts)
                              ? pendingCoverPatch.data.interview_watchouts.filter(Boolean)
                              : undefined,
                            similarity: pendingCoverPatch.data.similarity,
                            styleCheck: pendingCoverPatch.data.style_check,
                            decisionChecks: pendingCoverPatch.data.decision_checks,
                            messageId: m.id,
                            proposalId: pendingCoverPatch.proposal_id,
                            scopeKey,
                            animate: false,
                            agent: m.agent,
                            model: m.model,
                            key: Date.now(),
                          });
                          setMobilePane('card');
                          window.requestAnimationFrame(() => scrollTargetCardIntoView('draft'));
                        }}
                      >
                        <Sparkles size={11} aria-hidden="true" /> {isViewingThisCoverDraft ? '초안 카드로 이동' : '오른쪽에서 초안 보기'}
                      </button>
                    )}
                    {pendingDocPatch && (
                      <button
                        type="button"
                        className="btn sm accent"
                        onClick={() => {
                          setMobilePane('card');
                          const targetAnchor = docTab === 'resume' ? resumeProposalAnchorRef.current : portfolioProposalAnchorRef.current;
                          scrollContainerToProposalAnchor(splitRightRef.current, targetAnchor, true);
                        }}
                      >
                        <Sparkles size={11} aria-hidden="true" /> 오른쪽에서 초안 보기
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {streaming && (
            <div className="bubble ai">
              {streamView.visible ? (
                <>
                  <RichChatText text={streamView.visible} />
                  {streamView.buildingPatch && (
                    <div style={{ marginTop: 8, display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 'max(12px, 0.8rem)', color: 'var(--accent)', fontWeight: 700 }}>
                      <span className="stream-dot" /> 서류 제안을 조립하는 중…
                    </div>
                  )}
                </>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, color: 'var(--mute)' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <span className="stream-dot" />
                    {statusNote || '서류를 다듬고 있어요…'}
                    {elapsedSec >= 5 && <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--faint)' }}>({elapsedSec}초)</span>}
                  </span>
                  {elapsedSec >= 60 && (
                    <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--faint)' }}>
                      평소보다 시간이 오래 걸리고 있어요. 필요하면 [중단] 후 다시 요청해 보세요.
                    </span>
                  )}
                </div>
              )}
            </div>
          )}
          {!streaming && abortedStream && (
            <StreamInterruptedBanner
              record={abortedStream}
              disabled={streaming}
              onRestoreToInput={(msg) => {
                setChatInput(msg);
                window.setTimeout(() => chatInputRef.current?.focus(), 30);
              }}
              onRetryNow={(msg) => {
                clearAbortedStream(scopeKey);
                setAbortedStream(null);
                void sendAI(msg);
              }}
              onDismiss={() => {
                clearAbortedStream(scopeKey);
                setAbortedStream(null);
              }}
            />
          )}
          {chatJumpLabel && (
            <NewCardJumpButton
              label={chatJumpLabel}
              onClick={() => {
                const reduced =
                  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
                chatNearBottomRef.current = true;
                setChatJumpLabel(null);
                chatEndRef.current?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'end' });
              }}
            />
          )}
          <div ref={chatEndRef} />
        </div>

        {docTab === 'cover' && (
          <div
            style={{
              padding: '5px 14px',
              borderTop: '1px solid var(--rule)',
              background: selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 ? 'var(--accent-soft)' : 'var(--soft-bg)',
              fontSize: 'max(12px, 0.8rem)',
              color: selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 ? 'var(--accent)' : 'var(--mute)',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              flex: 'none',
            }}
            title={[
              selectedCitedSources.length > 0 ? `내 경험: ${selectedCitedSources.map((s) => s.title).join(', ')}` : '',
              selectedCompanyPoints.length > 0 ? `기업 포인트: ${selectedCompanyPoints.map((p) => p.title).join(', ')}` : '',
            ]
              .filter(Boolean)
              .join(' | ')}
          >
            {selectedCitedSources.length > 0 || selectedCompanyPoints.length > 0 || includeCreds
              ? [
                  selectedCitedSources.length > 0
                    ? `내 경험 ${selectedCitedSources.length}개 (${selectedCitedSources.map((s) => s.title).join(', ')})`
                    : '',
                  selectedCompanyPoints.length > 0
                    ? `기업 포인트 ${selectedCompanyPoints.length}개 (${selectedCompanyPoints.map((p) => p.title).join(', ')})`
                    : '',
                  includeCreds ? '이력·자격' : '',
                ]
                  .filter(Boolean)
                  .join(' · ')
              : '경험과 기업 포인트를 고르지 않았어요.'}
          </div>
        )}

        {activeOutput && <RequestMaterialsPreview key={scopeKey} payload={{ ...(shortcutReview.pending || { mode: 'write', scope_key: scopeKey,
          target_id: target.id, output_id: activeOutput.id, message: chatInput, agent: agentId,
          ...(docTab === 'cover' ? { cited_source_ids: citedIds, include_credentials: includeCreds,
            selected_point_ids: selectedPointIds, appeal_level: appealLevel, style_type_id: styleTypeId,
            decision_type_id: decisionTypeId, cover_plan: coverPlan } : {}) }), exclude_items: requestExclusions }}
          revision={`${activeOutput.updated_at}:${messages.length}:${saveState}`} disabled={streaming}
          onExclude={setRequestExclusions} shortcut={!!shortcutReview.pending} onShortcut={shortcutReview.settle} />}
        <div className="chat-composer">
          <textarea
            ref={chatInputRef}
            className="textarea"
            rows={2}
            style={{ flex: 1, minHeight: 42, maxHeight: 110 }}
            placeholder="AI에게 부탁해 보세요 (Enter 전송 · Shift+Enter 줄바꿈)"
            aria-label="AI에게 부탁할 내용 입력"
            value={chatInput}
            disabled={streaming}
            onChange={(e) => setChatInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendAI();
              }
            }}
          />
          {streaming && (
            <button
              type="button"
              className="btn"
              disabled={!cancelReady}
              title={cancelReady ? 'AI 응답을 중단해요' : '방금 보냈어요. 잠시 뒤 중단할 수 있어요'}
              onClick={() => {
                if (!cancelReady || Date.now() - streamStartedAtRef.current < 650) return;
                void api.cancelStream(scopeKey, runId);
              }}
            >
              <Square size={11} aria-hidden="true" /> 중단
            </button>
          )}
          <button
            type="button"
            className="btn solid"
            disabled={streaming || !chatInput.trim()}
            onClick={() => sendAI()}
          >
            <Send size={12} aria-hidden="true" /> {streaming ? '응답 중…' : '전송'}
          </button>
        </div>
      </section>

      {/* RIGHT (59%): 자소서 | 맞춤 이력서 | 16:9 포트폴리오 */}
      <section
        ref={rightPaneRef}
        className="split-right"
        aria-labelledby="write-right-heading"
        tabIndex={0}
        onScroll={() => {
          if (streamingRef.current) {
            rightUserScrolledRef.current = true;
          }
          if (rightJumpTarget) {
            const pane = rightPaneRef.current;
            const cardEl =
              rightJumpTarget.kind === 'plan'
                ? planCardWrapRef.current
                : rightJumpTarget.kind === 'compare'
                ? compareCardWrapRef.current
                : draftCardWrapRef.current;
            if (pane && cardEl) {
              const pr = pane.getBoundingClientRect();
              const cr = cardEl.getBoundingClientRect();
              if (cr.top >= pr.top - 10 && cr.top <= pr.bottom - 60) {
                setRightJumpTarget(null);
              }
            }
          }
        }}
      >
        <div style={{ maxWidth: 740, margin: '0 auto 14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 id="write-right-heading" className="fix3b-sr-only">
            {target.company} 서류 작성
          </h2>
          <div className="seg" role="tablist" aria-label="서류 종류 선택">
            <button
              type="button"
              role="tab"
              aria-selected={docTab === 'cover'}
              className={docTab === 'cover' ? 'active' : ''}
              onClick={async () => {
                if (docTab === 'cover') return;
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                setDocTab('cover');
              }}
            >
              <PenLine size={12} /> 자소서 ({covers.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={docTab === 'resume'}
              className={docTab === 'resume' ? 'active' : ''}
              onClick={async () => {
                if (docTab === 'resume') return;
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                setDocTab('resume');
              }}
            >
              <FileText size={12} /> 맞춤 이력서
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={docTab === 'portfolio'}
              className={docTab === 'portfolio' ? 'active' : ''}
              onClick={async () => {
                if (docTab === 'portfolio') return;
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                setDocTab('portfolio');
              }}
            >
              <Presentation size={12} /> 16:9 포트폴리오
            </button>
          </div>

          {docTab === 'cover' && activeCover && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <SaveStatusBadge
                status={saveState}
                errorHint={saveErrorHint}
                onRetry={() => void flushAllWriteSaves(false)}
              />
              {sentenceMode && (
                <button
                  type="button"
                  className="btn sm solid"
                  onClick={() => {
                    setSentenceMode(false);
                    setActiveSentRate(null);
                  }}
                >
                  편집으로 돌아가기
                </button>
              )}
              <button
                type="button"
                className="btn sm"
                onClick={async () => {
                  const ok = await copyToClipboard(coverText);
                  onNotify(ok ? '문항 내용을 복사했어요.' : '복사에 실패했어요. 직접 선택해 복사해 주세요.', !ok);
                }}
              >
                <Copy size={12} aria-hidden="true" /> 복사
              </button>
            </div>
          )}
          {docTab === 'resume' && resumeOut && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <SaveStatusBadge
                status={saveState}
                errorHint={saveErrorHint}
                onRetry={() => void flushAllWriteSaves(false)}
              />
              <button
                type="button"
                className="btn sm"
                disabled={exporting}
                onClick={() => handleExportPdf('resume-html', resumeOut.id, makeSafeDocFilename(target.company, '이력서', 'html'))}
              >
                <ExternalLink size={11} aria-hidden="true" /> 미리보기
              </button>
              <button
                type="button"
                className="btn sm solid"
                disabled={exporting}
                aria-busy={exporting}
                onClick={() => handleExportPdf('resume-pdf', resumeOut.id, makeSafeDocFilename(target.company, '이력서', 'pdf'))}
              >
                {exporting ? <Loader2 size={11} className="exp-spin" aria-hidden="true" /> : <Download size={11} aria-hidden="true" />}
                {exporting ? '만드는 중…' : 'A4 PDF 저장'}
              </button>
              <button
                type="button"
                className="btn sm"
                disabled={exporting}
                aria-busy={exporting}
                title="이 지원할 곳의 자소서 문항(.txt)·이력서 PDF·포트폴리오 PDF를 한 번에 ZIP으로 내려받아요"
                onClick={() => void handleExportBundle()}
              >
                {exporting ? <Loader2 size={11} className="exp-spin" aria-hidden="true" /> : <Package size={11} aria-hidden="true" />}
                한 벌 내보내기
              </button>
            </div>
          )}
          {docTab === 'portfolio' && portOut && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <SaveStatusBadge
                status={saveState}
                errorHint={saveErrorHint}
                onRetry={() => void flushAllWriteSaves(false)}
              />
              <button
                type="button"
                className="btn sm"
                disabled={exporting}
                onClick={() => handleExportPdf('portfolio-html', portOut.id, makeSafeDocFilename(target.company, '포트폴리오', 'html'))}
              >
                <ExternalLink size={11} aria-hidden="true" /> 미리보기
              </button>
              <button
                type="button"
                className="btn sm solid"
                disabled={exporting}
                aria-busy={exporting}
                onClick={() => handleExportPdf('portfolio-pdf', portOut.id, makeSafeDocFilename(target.company, '포트폴리오', 'pdf'))}
              >
                {exporting ? <Loader2 size={11} className="exp-spin" aria-hidden="true" /> : <Download size={11} aria-hidden="true" />}
                {exporting ? '만드는 중…' : '16:9 PDF 저장'}
              </button>
              <button
                type="button"
                className="btn sm"
                disabled={exporting}
                aria-busy={exporting}
                title="이 지원할 곳의 자소서 문항(.txt)·이력서 PDF·포트폴리오 PDF를 한 번에 ZIP으로 내려받아요"
                onClick={() => void handleExportBundle()}
              >
                {exporting ? <Loader2 size={11} className="exp-spin" aria-hidden="true" /> : <Package size={11} aria-hidden="true" />}
                한 벌 내보내기
              </button>
            </div>
          )}
        </div>

        {/* ==================== TAB 1: 자소서 ==================== */}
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
          <div className="write-paper">
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
              {covers.map((c, idx) => (
                <button
                  key={c.id}
                  type="button"
                  className={`btn sm ${activeCover?.id === c.id ? 'solid' : ''}`}
                  onClick={async () => {
                    if (activeCover?.id === c.id) return;
                    const ok = await confirmAndFlushBeforeLeave();
                    if (!ok) return;
                    setActiveCoverId(c.id);
                  }}
                >
                  문항 {idx + 1}
                </button>
              ))}
              <button
                type="button"
                className="btn sm ghost"
                onClick={async () => {
                  const ok = await confirmAndFlushBeforeLeave();
                  if (!ok) return;
                  try {
                    const created = await api.createOutput(target.id, { kind: 'cover', title: '', limit_chars: 700, content: { text: '' } });
                    focusNewCoverIdRef.current = created.id;
                    await onReload();
                    setActiveCoverId(created.id);
                  } catch (e) {
                    focusNewCoverIdRef.current = null;
                    onNotify(formatSaveError(e, '새 문항을 추가하지 못했어요.'), true);
                  }
                }}
              >
                <Plus size={12} /> 문항 추가
              </button>
              <AppSheetButton
                targetId={target.id}
                watchKey={covers.map((c) => `${c.id}:${c.updated_at}`).join('|')}
                onBeforeOpen={() => confirmAndFlushBeforeLeave()}
                onSelectQuestion={async (oid) => {
                  if (activeCover?.id === oid) return;
                  const ok = await confirmAndFlushBeforeLeave();
                  if (!ok) return;
                  setActiveCoverId(oid);
                }}
                onNotify={onNotify}
              />
            </div>

            {activeCover && (
              <>
                <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                  <div className="cover-title-field">
                    <label htmlFor="cover-question-title" className="cover-field-label">
                      <PenLine size={14} aria-hidden="true" /> 문항 제목
                    </label>
                    <textarea
                      id="cover-question-title"
                      ref={coverTitleRef}
                      className="display-title cover-question-title"
                      rows={2}
                      placeholder="실제 자소서 문항을 적어 주세요."
                      value={coverTitle}
                      onChange={(e) => {
                        setCoverTitle(e.target.value);
                        coverTitleValRef.current = e.target.value;
                        coverTitleDirtyRef.current = true;
                      }}
                      onBlur={() => {
                        void saveCoverTitleNow(false);
                      }}
                      aria-label="자소서 문항 제목"
                    />
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 5, paddingTop: 24, flexShrink: 0 }}>
                    <input
                      className="input"
                      type="number"
                      style={{ width: 80, padding: '4px 7px', fontSize: 'max(12px, 0.8rem)' }}
                      value={coverLimit}
                      onChange={(e) => {
                        setCoverLimit(e.target.value);
                        coverLimitValRef.current = e.target.value;
                        coverLimitDirtyRef.current = true;
                      }}
                      onBlur={() => {
                        void saveCoverLimitNow(false);
                      }}
                      aria-label="목표 글자 수"
                    />
                    <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>자</span>
                    {covers.length > 1 && (
                      <button
                        type="button"
                        className="icon-btn"
                        title="문항 삭제"
                        onClick={async () => {
                          if (!window.confirm('이 문항을 삭제할까요?')) return;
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
                        }}
                      >
                        <Trash2 size={14} />
                      </button>
                    )}
                  </div>
                </div>

                <ProposalUndoBanner
                  scopeKey={`target:${target.id}:${activeCover.id}`}
                  watchKey={activeCover.updated_at || ''}
                  localDraftKey={`${coverText}\n__PLAN__\n${JSON.stringify(coverPlan || null)}`}
                  onUndone={async (res) => {
                    coverDirtyRef.current = false;
                    const c = res.result?.content || {};
                    setCoverText(typeof c.text === 'string' ? c.text : '');
                    const nextPlan = c.cover_plan && typeof c.cover_plan === 'object' ? c.cover_plan : null;
                    setCoverPlan(nextPlan);
                    coverPlanRef.current = nextPlan;
                    if (res.result?.updated_at) outputUpdatedAtRef.current[activeCover.id] = res.result.updated_at;
                    await onReload();
                  }}
                  onNotify={onNotify}
                />

                {/* 글의 유형 고르기 (결정 유형 우선 + 겉모양 참고 접이) */}
                <DecisionTypePicker
                  outputId={activeCover.id}
                  questionTitle={coverTitle}
                  data={decisionData}
                  loading={decisionLoading}
                  selectedDecisionId={decisionTypeId}
                  selectedStyleId={styleTypeId}
                  disabled={streaming}
                  onSelectDecision={handleDecisionTypeSelect}
                  onSelectStyle={handleStyleTypeSelect}
                />

                {/* 쓰기 전 계획 (먼저 짜기 · 직접 적기 · AI 초안 카드) */}
                <div ref={planCardWrapRef}>
                <CoverPlanPanel
                  outputId={activeCover.id}
                  planSpec={decisionData?.plan}
                  savedPlan={coverPlan}
                  pendingPlanProposal={pendingPlanProposal}
                  selectedSources={selectedCitedSources}
                  compareStats={compareStats}
                  streaming={streaming}
                  onRequestPlan={() => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    sendAI('이 문항을 어떻게 풀지 내 기록과 고른 기업 포인트로 쓰기 전 계획을 먼저 짜 줘.', { planMode: true });
                  }}
                  onReplanWithAnswers={(planWithAnswers) => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    sendAI('적어 둔 답을 넣어 쓰기 전 계획을 다시 짜 주세요.', {
                      planMode: true,
                      coverPlanOverride: planWithAnswers,
                    });
                  }}
                  onRequestDraftFromPlan={() => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    if (countUnansweredQuestions(coverPlanRef.current) > 0) {
                      onNotify('아직 답하지 않은 물음이 있어요. 그 부분은 빼고 써요.');
                    }
                    sendAI('이 계획대로 초안을 써 주세요');
                  }}
                  onRequestCompare={() => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    setCompareReveal(null);
                    sendAI('같은 문항을 두 가지 방식으로 써서 나란히 견줘 줘.', { compareMode: true });
                  }}
                  onSaveManualPlan={handleSaveManualPlan}
                  onClearPlan={handleClearPlan}
                  canUndoClear={Boolean(clearedPlanUndo && clearedPlanUndo.outputId === activeCover.id)}
                  onUndoClearPlan={handleUndoClearPlan}
                  onOpenSource={handleOpenNumberSource}
                  onDecidePlanProposal={handleDecidePlanProposal}
                />
                </div>

                {/* 두 방식으로 써서 견주기 (방식 가림 비교 카드 + 공개 배너) */}
                <div ref={compareCardWrapRef}>
                <CompareDraftsCard
                  proposal={pendingCompareProposal}
                  revealInfo={compareReveal}
                  compareStats={compareStats}
                  limit={limit}
                  countRule={coverCountRule}
                  onOpenSource={handleOpenNumberSource}
                  onChoose={handleChooseCompare}
                  onDiscard={handleDiscardCompare}
                  onDismissReveal={() => setCompareReveal(null)}
                />
                </div>

                {/* A/B 비교 선택 카드 */}
                {pendingAb && (
                  <div className="diff-preview">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 'max(12px, 0.82rem)', fontWeight: 700, color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span className="pill pill-accent">AI 초안</span>
                        <Sparkles size={13} aria-hidden="true" /> {pendingAb.note || '같은 재료로 두 초안 (A/B 비교)'} — 받기 전에는 저장되지 않아요
                        <ProposalModelTag agent={pendingAb.agent} model={pendingAb.model} />
                      </span>
                      <button type="button" className="btn sm" onClick={discardAb}>
                        <X size={11} /> 버리기
                      </button>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, alignItems: 'center', fontSize: 'max(12px, 0.8rem)' }}>
                      <span style={{ color: 'var(--mute)', fontWeight: 700 }}>선택 이유(선택):</span>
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
                    <div className="ab-grid">
                      {(['a', 'b'] as const).map((side) => {
                        const v = side === 'a' ? pendingAb.variantA : pendingAb.variantB;
                        const isEditingThis = abEditingSide === side;
                        const sideText = isEditingThis ? abEditText : v.text;
                        const sideLen = coverCountRule === '공백 제외' ? countCharsNoSpace(sideText) : countChars(sideText);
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
                                      ? `${sideLen}/${limit}자 · ${sideLim.overBy}자 넘음`
                                      : `${sideLen}/${limit}자 (${coverCountRule})`
                                    : `${sideLen}자 (${coverCountRule})`}
                                </span>
                              </div>
                            </div>
                            {v.summary && <div style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>{v.summary}</div>}
                            <NumberCheckBadge report={abNumbers[side]} compact onOpenSource={handleOpenNumberSource} />
                            {isEditingThis ? (
                              <textarea
                                className="textarea"
                                rows={8}
                                style={{ fontFamily: 'var(--font-serif)', fontSize: '0.94rem', lineHeight: 1.78, flex: 1 }}
                                value={abEditText}
                                onChange={(e) => setAbEditText(e.target.value)}
                                aria-label={`${side === 'a' ? 'A안' : 'B안'} 초안 고치기`}
                              />
                            ) : (
                              <div style={{ fontFamily: 'var(--font-serif)', fontSize: '0.94rem', lineHeight: 1.78, whiteSpace: 'pre-wrap', flex: 1 }}>
                                {v.text}
                              </div>
                            )}
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                              {isEditingThis ? (
                                <>
                                  <button type="button" className="btn sm solid" onClick={() => chooseAbVariant(side, abEditText)}>
                                    <Check size={12} /> 고친 대로 받기
                                  </button>
                                  <button type="button" className="btn sm" onClick={cancelCoverOrAbEditing}>
                                    편집 취소
                                  </button>
                                </>
                              ) : (
                                <>
                                  <button type="button" className="btn sm solid" onClick={() => chooseAbVariant(side)}>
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
                            <DraftChecksPanel checks={v.decisionChecks} styleCheck={v.styleCheck} compact />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* AI 초안 카드 (받기 · 고쳐서 받기 · 버리기) */}
                {pendingProposal && (() => {
                  const propShownText = coverEditingProposal ? coverEditText : pendingProposal.text;
                  const propCharCount = coverCountRule === '공백 제외' ? countCharsNoSpace(propShownText) : countChars(propShownText);
                  const propLim = formatCharLimitSummary(propCharCount, limit);
                  return (
                  <div ref={draftCardWrapRef} className="diff-preview">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 'max(12px, 0.82rem)', fontWeight: 700, color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span className="pill pill-accent">AI 초안</span>
                        <Sparkles size={13} aria-hidden="true" /> {pendingProposal.note}
                        <ProposalModelTag agent={pendingProposal.agent} model={pendingProposal.model} />
                        <span
                          className={`pill ${propLim.isOver ? 'pill-warn' : ''}`}
                          style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                        >
                          {propLim.isOver && <AlertTriangle size={12} aria-hidden="true" />}
                          {limit > 0
                            ? propLim.isOver
                              ? `${propCharCount} / ${limit}자 · ${propLim.overBy}자 넘었어요`
                              : `${propCharCount} / ${limit}자 (${coverCountRule})`
                            : `${propCharCount}자 (${coverCountRule})`}
                        </span>
                      </span>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {coverEditingProposal ? (
                          <>
                            <button type="button" className="btn sm solid" onClick={acceptEditedProposal}>
                              <Check size={12} /> 고친 대로 받기
                            </button>
                            <button type="button" className="btn sm" onClick={cancelCoverOrAbEditing}>
                              편집 취소
                            </button>
                          </>
                        ) : (
                          <>
                            <button type="button" className="btn sm solid" onClick={acceptProposal}>
                              <Check size={12} /> 받기
                            </button>
                            <button
                              type="button"
                              className="btn sm"
                              onClick={() => {
                                setCoverEditText(pendingProposal.text);
                                setCoverEditingProposal(true);
                              }}
                            >
                              <Edit3 size={12} /> 고쳐서 받기
                            </button>
                            <button type="button" className="btn sm" onClick={discardProposal}>
                              <X size={12} /> 버리기
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    <NumberCheckBadge report={coverProposalNumbers} onOpenSource={handleOpenNumberSource} />
                    {((pendingProposal.usedSources && pendingProposal.usedSources.length > 0) ||
                      (pendingProposal.usedPoints && pendingProposal.usedPoints.length > 0) ||
                      (pendingProposal.polishPoints && pendingProposal.polishPoints.length > 0)) && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, paddingBottom: 6, borderBottom: '1px solid var(--rule)' }}>
                        {(pendingProposal.usedSources || []).map((st, i) => (
                          <span key={`s-${i}`} className="pill pill-ok">내 경험: {st}</span>
                        ))}
                        {(pendingProposal.usedPoints || []).map((pt, i) => (
                          <span key={`p-${i}`} className="pill pill-accent">기업 포인트: {pt}</span>
                        ))}
                        {(pendingProposal.polishPoints || []).map((pl, i) => (
                          <span key={`pl-${i}`} className="pill">윤문: {pl}</span>
                        ))}
                      </div>
                    )}
                    {coverEditingProposal ? (
                      <textarea
                        className="textarea"
                        rows={10}
                        style={{ fontFamily: 'var(--font-serif)', fontSize: '1rem', lineHeight: 1.82 }}
                        value={coverEditText}
                        onChange={(e) => setCoverEditText(e.target.value)}
                        aria-label="AI 초안 고쳐서 받기 편집"
                      />
                    ) : (
                      <div style={{ fontFamily: 'var(--font-serif)', fontSize: '1rem', lineHeight: 1.82, whiteSpace: 'pre-wrap' }}>
                        <LiveMorphText
                          initialText={pendingProposal.baseText}
                          text={pendingProposal.text}
                          animateKey={pendingProposal.key}
                          animate={pendingProposal.animate === true}
                          speedMs={11}
                        />
                      </div>
                    )}
                    {pendingProposal.interviewWatchouts && pendingProposal.interviewWatchouts.length > 0 && (
                      <div className="watchout-box">
                        <div className="watchout-title">
                          <ShieldAlert size={13} /> 면접 방어 체크 (강조 표현 꼬리질문 대비)
                        </div>
                        <ul>
                          {pendingProposal.interviewWatchouts.map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <DraftChecksPanel checks={pendingProposal.decisionChecks} styleCheck={pendingProposal.styleCheck} />
                  </div>
                  );
                })()}

                <NumberCheckBadge report={docNumberCheck} onOpenSource={handleOpenNumberSource} />

                {sentenceMode ? (
                  <div className="sent-fb-list">
                    {(() => {
                      const sents = splitCoverSentences(coverText);
                      const fbBySent = new Map<string, DraftFeedbackItem>();
                      for (const fb of draftFeedbacks) {
                        if (fb.kind === 'sentence' && fb.sentence_text && !fbBySent.has(fb.sentence_text)) {
                          fbBySent.set(fb.sentence_text, fb);
                        }
                      }
                      const badInDraft = sents
                        .map((st) => ({ st, fb: fbBySent.get(st) }))
                        .filter((x) => x.fb && x.fb.polarity === 'bad');
                      return (
                        <>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', padding: '8px 10px', background: 'var(--soft-bg)', border: '1px solid var(--rule)', fontSize: 'max(12px, 0.8rem)' }}>
                            <span style={{ color: 'var(--soft)' }}>
                              각 문장에 <strong>👍 좋음</strong> 또는 <strong>👎 어색해요</strong>를 찍으면 내 문체 취향에 자동으로 반영돼요.
                            </span>
                            {badInDraft.length > 0 && !streaming && (
                              <button
                                type="button"
                                className="btn sm accent"
                                onClick={() => {
                                  const lines = badInDraft
                                    .map((x, i) => `${i + 1}) "${x.st}" (이유: ${x.fb?.note || x.fb?.reason_tag || '어색함'})`)
                                    .join('\n');
                                  setSentenceMode(false);
                                  sendAI(
                                    `없는 사실은 지어내지 말고, 나머지 문장(특히 내가 👍 표시한 문장)은 최대한 그대로 유지한 채 아래 👎 표시한 문장 ${badInDraft.length}개만 실제 한국인 합격자 말투로 자연스럽게 고쳐 줘:\n${lines}`
                                  );
                                }}
                              >
                                <Sparkles size={11} aria-hidden="true" /> 👎 표시 문장({badInDraft.length}개)만 사람 말투로 다시 고치기
                              </button>
                            )}
                          </div>
                          {sents.map((st, idx) => {
                            const existing = fbBySent.get(st);
                            const isRating = activeSentRate?.idx === idx;
                            return (
                              <div key={idx} className={`sent-fb-row ${existing?.polarity === 'good' ? 'good' : existing?.polarity === 'bad' ? 'bad' : ''}`}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                                  <span style={{ fontFamily: 'var(--font-serif)', fontSize: '0.98rem', lineHeight: 1.72, flex: 1 }}>
                                    {st}
                                  </span>
                                  <div style={{ display: 'inline-flex', gap: 4, flexShrink: 0 }}>
                                    <button
                                      type="button"
                                      className={`btn sm ${existing?.polarity === 'good' ? 'solid' : ''}`}
                                      style={existing?.polarity === 'good' ? { background: 'var(--ok)', borderColor: 'var(--ok)', color: 'var(--accent-ink)' } : undefined}
                                      onClick={() => setActiveSentRate(isRating && activeSentRate?.polarity === 'good' ? null : { idx, polarity: 'good' })}
                                      aria-label={`${idx + 1}번째 문장 말투 좋음으로 표시`}
                                      title="이 말투가 좋아요"
                                    >
                                      <ThumbsUp size={12} aria-hidden="true" />
                                    </button>
                                    <button
                                      type="button"
                                      className={`btn sm ${existing?.polarity === 'bad' ? 'solid' : ''}`}
                                      style={existing?.polarity === 'bad' ? { background: 'var(--bad)', borderColor: 'var(--bad)', color: 'var(--accent-ink)' } : undefined}
                                      onClick={() => setActiveSentRate(isRating && activeSentRate?.polarity === 'bad' ? null : { idx, polarity: 'bad' })}
                                      aria-label={`${idx + 1}번째 문장 어색함으로 표시`}
                                      title="AI 티가 나거나 어색해요"
                                    >
                                      <ThumbsDown size={12} aria-hidden="true" />
                                    </button>
                                  </div>
                                </div>
                                {existing && !isRating && (
                                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                                    <span>
                                      {existing.polarity === 'good' ? '👍 ' : '👎 '}
                                      <strong>{existing.reason_tag}</strong>
                                      {existing.note ? ` · ${existing.note}` : ''}
                                    </span>
                                    <button
                                      type="button"
                                      className="btn ghost sm"
                                      style={{ minHeight: 28, padding: '0 7px', fontSize: 'max(12px, 0.8rem)' }}
                                      onClick={async () => {
                                        await api.deleteDraftFeedback(existing.id);
                                        await refreshRlhf(activeCover.id);
                                      }}
                                    >
                                      취소
                                    </button>
                                  </div>
                                )}
                                {isRating && activeSentRate && (
                                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingTop: 4, borderTop: '1px dashed var(--rule)' }}>
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                      {(activeSentRate.polarity === 'good' ? DRAFT_GOOD_TAGS : DRAFT_BAD_TAGS).map((tg) => (
                                        <button
                                          key={tg}
                                          type="button"
                                          className="chip"
                                          style={{ fontSize: 'max(12px, 0.8rem)' }}
                                          onClick={() => saveSentenceFeedback(st, activeSentRate.polarity, tg, sentNoteDraft)}
                                        >
                                          {activeSentRate.polarity === 'good' ? '👍 ' : '👎 '}
                                          {tg}
                                        </button>
                                      ))}
                                    </div>
                                    <div style={{ display: 'flex', gap: 5 }}>
                                      <input
                                        className="input"
                                        aria-label="추가 이유 한 줄"
                                        style={{ flex: 1, fontSize: 'max(12px, 0.8rem)', padding: '5px 8px' }}
                                        placeholder="추가 이유 한 줄 (적고 위 태그를 누르거나 Enter)"
                                        value={sentNoteDraft}
                                        onChange={(e) => setSentNoteDraft(e.target.value)}
                                        onKeyDown={(e) => {
                                          if (e.nativeEvent.isComposing) return;
                                          if (e.key === 'Enter' && sentNoteDraft.trim()) {
                                            e.preventDefault();
                                            saveSentenceFeedback(
                                              st,
                                              activeSentRate.polarity,
                                              activeSentRate.polarity === 'good' ? '내 말투 맞음' : 'AI 카피 느낌',
                                              sentNoteDraft
                                            );
                                          }
                                        }}
                                      />
                                      <button type="button" className="btn sm ghost" onClick={() => setActiveSentRate(null)}>
                                        닫기
                                      </button>
                                    </div>
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </>
                      );
                    })()}
                  </div>
                ) : (
                  <div className="cover-body-field">
                    <label className="cover-field-label" htmlFor="cover-question-body">자소서 본문</label>
                    <textarea
                      id="cover-question-body"
                      ref={coverBodyRef}
                      className="prose-area cover-question-body"
                      aria-label="자소서 본문"
                      value={coverText}
                      placeholder="여기에 직접 쓰거나, 왼쪽 AI 대화로 고른 경험을 바탕으로 초안을 제안받아 보세요."
                      onChange={(e) => handleCoverTextChange(e.target.value)}
                      onBlur={() => flushCoverSave()}
                    />
                  </div>
                )}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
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
                  {saveState === 'failed' && !(docConflict && docConflict.outputId === activeCover.id) && (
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
                  <CoverCharCounter
                    text={coverText}
                    limit={limit}
                    countRule={coverCountRule}
                    onChangeCountRule={(next) => void handleCoverCountRuleChange(next)}
                    disabled={streaming}
                    onRequestShrink={(overBy, rule) => {
                      sendAI(
                        `지금 본문이 목표 ${limit}자(${rule})를 ${overBy}자 넘었어요. 확인된 사실과 핵심 근거는 살리고 목표 분량 안에 들어오게 군더더기만 줄여 주세요.`
                      );
                    }}
                  />
                </div>

                <AcceptedDraftChecksAccordion
                  outputId={activeCover.id}
                  currentText={coverText}
                  snapshot={lastAcceptedDraftChecks}
                />

                <OverlapChecker
                  outputId={activeCover.id}
                  text={coverText}
                  savedText={activeCover.content?.text || ''}
                  docKind="cover"
                  editorRef={coverBodyRef}
                />

                <CoverMoreToolsPanel
                  outputId={activeCover.id}
                  questionTitle={coverTitle}
                  streaming={streaming}
                  hasCoverText={Boolean(coverText.trim())}
                  planSaved={Boolean(
                    coverPlan &&
                      ((coverPlan.claim || '').trim() ||
                        (coverPlan.scene || '').trim() ||
                        (coverPlan.link || '').trim() ||
                        (coverPlan.leave_out || '').trim() ||
                        (coverPlan.ask_me || '').trim())
                  )}
                  appealLevel={appealLevel}
                  appealStops={APPEAL_STOPS}
                  onAppealChange={(next) => handleAppealChange(next)}
                  selectedStyleId={styleTypeId}
                  onSelectStyle={handleStyleTypeSelect}
                  compareStats={compareStats}
                  onRequestAbDrafts={() => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0 && !coverText.trim()) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    sendAI(
                      '같은 경험과 계획으로 A안(경험·현장 직서형)과 B안(관점·판단 강조형) 두 초안을 나란히 써 주세요.',
                      { abMode: true }
                    );
                  }}
                  onRequestPlanVsBaseline={() => {
                    if (isBlankCoverTitle(coverTitle)) {
                      setMobilePane('card');
                      window.setTimeout(() => coverTitleRef.current?.focus(), 60);
                      onNotify('먼저 자소서 문항을 적어 주세요.', true);
                      return;
                    }
                    if (citedIds.length === 0) {
                      setShowBrief(true);
                      setBriefTab('sources');
                      onNotify('왼쪽에서 이 문항에 쓸 경험을 먼저 1개 이상 골라 주세요.', true);
                      return;
                    }
                    setCompareReveal(null);
                    sendAI('저장한 계획 방식과 지금 방식을 이름 가리고 나란히 견줘 주세요.', { compareMode: true });
                  }}
                  onRequestPolishText={() => {
                    if (!coverText.trim()) {
                      onNotify('본문에 먼저 글이 있어야 다듬을 수 있어요.', true);
                      return;
                    }
                    sendAI('없는 사실과 숫자는 지어내지 말고, 지금 본문에서 어색한 말투와 군더더기만 자연스럽게 다듬어 주세요.');
                  }}
                  pendingSimilarity={pendingProposal?.similarity || null}
                  onRequestRefineGaps={
                    pendingProposal?.similarity
                      ? () => {
                          const gapTxt = (pendingProposal.similarity?.gaps || [])
                            .slice(0, 3)
                            .map((g, i) => `${i + 1}) ${g}`)
                            .join('\n');
                          sendAI(
                            `확인된 사실과 기업 맥락은 그대로 살리면서 아래 다듬어 볼 점만 보완해 다시 써 주세요.\n\n${gapTxt}\n\n[현재 제안 초안]\n${pendingProposal.text}`
                          );
                        }
                      : undefined
                  }
                  sentenceMode={sentenceMode}
                  onToggleSentenceMode={() => {
                    setSentenceMode((v) => !v);
                    setActiveSentRate(null);
                  }}
                  rlhfProfile={rlhfProfile}
                />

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
                      onNotify('경험 숫자 확인 상태를 저장하고 자소서 숫자 검사를 다시 돌렸어요.');
                    }}
                    onFocusInLeftList={(sid) => {
                      setShowBrief(true);
                      setBriefTab('sources');
                      setMobilePane('chat');
                      if (extraCoverSources.some((s) => s.id === sid)) {
                        setShowMoreSources(true);
                      }
                      window.setTimeout(() => {
                        const btn = document.querySelector(`[data-cover-source-id="${sid}"]`) as HTMLElement | null;
                        btn?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                        btn?.focus();
                      }, 80);
                    }}
                  />
                )}
              </>
            )}
          </div>
        )}

        {/* ==================== TAB 2: 맞춤 A4 이력서 (전체 인라인 편집 가능!) ==================== */}
        {docTab === 'resume' && resumeOut && (
          <div className="write-paper">
            <ProposalArrivalDock
              proposalIds={pendingProposals.filter((pp) => pp.kind === 'v3-resume-patch').map((pp) => pp.proposal_id)}
              containerRef={splitRightRef}
              anchorRef={resumeProposalAnchorRef}
            />
            <div
              ref={resumeProposalAnchorRef}
              tabIndex={-1}
              className="proposal-anchor-wrap"
              style={{
                display: pendingProposals.some((pp) => pp.kind === 'v3-resume-patch') ? 'flex' : 'none',
                flexDirection: 'column',
                gap: 12,
              }}
            >
            {pendingProposals
              .filter((pp) => pp.kind === 'v3-resume-patch')
              .map((pp) => (
                <ProposalCard
                  key={pp.proposal_id}
                  proposal={pp}
                  currentTarget={target}
                  currentOutput={resumeOut}
                  sources={sources}
                  onError={(msg) => onNotify(msg, true)}
                  onDecided={async (action, res) => {
                    if (res?.chat?.messages) setMessages(res.chat.messages);
                    setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pp.proposal_id));
                    if (action === 'discard') {
                      onNotify('이력서 AI 초안을 버렸어요.');
                      return;
                    }
                    setResetUndo((prev) => (prev.resume ? { ...prev, resume: null } : prev));
                    await onReload();
                    onNotify(action === 'edit' ? '고친 대로 맞춤 이력서에 저장했어요.' : 'AI 초안을 맞춤 이력서에 저장했어요.');
                  }}
                />
              ))}
            </div>

            <NumberCheckBadge report={docNumberCheck} />

            <MissingNameBanner name={profile.name} />

            <ExportProgressBanner
              state={exportBanner}
              onDismiss={() => setExportBanner({ phase: 'idle', label: '' })}
            />

            <DocResetUndoBanner
              docLabel="맞춤 이력서"
              backupId={resetUndo.resume?.backupId || null}
              reason={resetUndo.resume?.reason}
              fromCompany={resetUndo.resume?.fromCompany}
              busy={resetBusy}
              onUndo={() => void handleUndoDocReset('resume')}
            />
            <ProposalUndoBanner
              scopeKey={`target:${target.id}:${resumeOut.id}`}
              watchKey={resumeOut.updated_at || ''}
              localDraftKey={JSON.stringify({ h: resHeadline, s: resSummary, sk: resSkills, b: resBullets })}
              onUndone={async (res) => {
                resumeDirtyRef.current = false;
                resumeDirtyFieldsRef.current.clear();
                if (res.result?.updated_at) outputUpdatedAtRef.current[resumeOut.id] = res.result.updated_at;
                await onReload();
              }}
              onNotify={onNotify}
            />

            {/* 프로필 머리말 미리보기 */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6, padding: '8px 10px', background: 'var(--soft-bg)', border: '1px solid var(--rule)', fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
              <span>
                <strong style={{ color: 'var(--ink)' }}>{profile.name || '이름 미입력'}</strong>
                {profile.contact && <> · {profile.contact}</>}
                {profile.link && <> · {profile.link}</>}
              </span>
              <span style={{ fontSize: 'max(12px, 0.8rem)' }}>위쪽 ⚙ 설정에서 프로필을 고칠 수 있어요</span>
            </div>

            <div>
              <label htmlFor="resume-headline-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', fontWeight: 700, color: 'var(--soft)', marginBottom: 4 }}>
                지원 직무 맞춤 헤드라인
              </label>
              <AutoGrowTextarea
                id="resume-headline-input"
                minRows={1}
                maxHeight={140}
                className="display-title"
                style={{
                  width: '100%',
                  border: 0,
                  borderBottom: '1.5px solid var(--line)',
                  background: 'transparent',
                  fontSize: '1.15rem',
                  lineHeight: 1.45,
                  paddingBottom: 6,
                  outline: 'none',
                  resize: 'none',
                  overflowWrap: 'anywhere',
                }}
                value={resHeadline}
                onFocus={() => { resumeFocusedFieldRef.current = 'headline'; }}
                onChange={(e) => {
                  setResHeadline(e.target.value);
                  resHeadlineRef.current = e.target.value;
                  resumeDirtyFieldsRef.current.add('headline');
                  scheduleResumeSave();
                }}
                onBlur={() => {
                  if (resumeFocusedFieldRef.current === 'headline') resumeFocusedFieldRef.current = null;
                  if (resumeDirtyRef.current) void saveResumeContent({ headline: resHeadlineRef.current });
                }}
                placeholder="지원 직무 맞춤 헤드라인을 적어 주세요 (길어도 여러 줄로 펼쳐져요)"
              />
            </div>

            <div>
              <label htmlFor="resume-summary-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', fontWeight: 700, color: 'var(--soft)', marginBottom: 4 }}>
                핵심 요약 (3~4줄)
              </label>
              <textarea
                id="resume-summary-input"
                className="textarea"
                rows={3}
                value={resSummary}
                onFocus={() => { resumeFocusedFieldRef.current = 'summary'; }}
                onChange={(e) => {
                  setResSummary(e.target.value);
                  resSummaryRef.current = e.target.value;
                  resumeDirtyFieldsRef.current.add('summary');
                  scheduleResumeSave();
                }}
                onBlur={() => {
                  if (resumeFocusedFieldRef.current === 'summary') resumeFocusedFieldRef.current = null;
                  if (resumeDirtyRef.current) void saveResumeContent({ summary: resSummaryRef.current });
                }}
                placeholder="3~4줄 핵심 요약을 적어 주세요."
              />
            </div>

            {/* 편집 가능한 핵심 역량 · 도구 칩 (키보드 접근 가능) */}
            <div>
              <label htmlFor="resume-new-skill-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', fontWeight: 700, color: 'var(--soft)', marginBottom: 6 }}>
                핵심 역량 · 도구 (누르거나 Enter · Space로 지울 수 있어요)
              </label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                {resSkills.map((sk) => (
                  <button
                    key={sk}
                    type="button"
                    className="resume-skill-chip"
                    aria-label={`${sk} 역량 지우기`}
                    title="누르거나 Enter·Space로 이 역량을 지워요"
                    onClick={() => {
                      const next = resSkills.filter((x) => x !== sk);
                      setResSkills(next);
                      resSkillsRef.current = next;
                      void saveResumeContent({ skills: next });
                    }}
                  >
                    <span>{sk}</span>
                    <span aria-hidden="true">×</span>
                  </button>
                ))}
                <input
                  id="resume-new-skill-input"
                  className="input"
                  style={{ width: 170, minHeight: 28, padding: '3px 8px', fontSize: 'max(12px, 0.8rem)' }}
                  placeholder="+ 역량 입력 후 Enter"
                  value={newSkillDraft}
                  onChange={(e) => setNewSkillDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.nativeEvent.isComposing) return;
                    if (e.key === 'Enter' && newSkillDraft.trim()) {
                      e.preventDefault();
                      const next = Array.from(new Set([...resSkills, newSkillDraft.trim()]));
                      setResSkills(next);
                      resSkillsRef.current = next;
                      setNewSkillDraft('');
                      void saveResumeContent({ skills: next });
                    }
                  }}
                />
              </div>
            </div>

            {/* 편집 가능한 핵심 경험 · 프로젝트 불릿 (순서 변경 · 항목 빼기 · 빈 안내) */}
            <ResumeExperienceSection
              activeSources={resolvedResumeSources.active}
              excludedSources={resolvedResumeSources.excluded}
              resBullets={resBullets}
              resetBusy={resetBusy}
              extraHeaderActions={
                <button
                  type="button"
                  className="btn sm res-exp-action-btn"
                  disabled={resetBusy}
                  onClick={() => void openDocumentImport('resume')}
                >
                  <Copy size={12} aria-hidden="true" /> 다른 지원할 곳에서 가져오기
                </button>
              }
              onMoveSource={(sid, delta) => {
                const activeIds = resolvedResumeSources.active.map((x) => x.id);
                const movedActive = moveResumeSourceId(activeIds, sid, delta);
                const exclIds = resolvedResumeSources.excluded.map((x) => x.id);
                const nextOrder = [...movedActive, ...exclIds];
                setResSourceOrder(nextOrder);
                resSourceOrderRef.current = nextOrder;
                void saveResumeContent({ source_order: nextOrder });
              }}
              onExcludeSource={(sid) => {
                const nextExcl = Array.from(new Set([...resExcludedIdsRef.current, sid]));
                setResExcludedIds(nextExcl);
                resExcludedIdsRef.current = nextExcl;
                void saveResumeContent({ excluded_source_ids: nextExcl });
                onNotify('이 경험을 이력서에서 뺐어요. 아래에서 언제든 다시 넣을 수 있어요.');
              }}
              onRestoreSource={(sid) => {
                const nextExcl = resExcludedIdsRef.current.filter((x) => x !== sid);
                setResExcludedIds(nextExcl);
                resExcludedIdsRef.current = nextExcl;
                void saveResumeContent({ excluded_source_ids: nextExcl });
                onNotify('이 경험을 이력서에 다시 넣었어요.');
              }}
              onBulletsFocus={() => { resumeFocusedFieldRef.current = 'bullets'; }}
              onBulletsChange={(sid, lines) => {
                const nextMap = { ...resBulletsRef.current, [sid]: lines };
                setResBullets(nextMap);
                resBulletsRef.current = nextMap;
                resumeDirtyFieldsRef.current.add('bullets');
                scheduleResumeSave();
              }}
              onBulletsBlur={(sid) => {
                if (resumeFocusedFieldRef.current === 'bullets') resumeFocusedFieldRef.current = null;
                if (!resumeDirtyRef.current) return;
                const clean = (resBulletsRef.current[sid] || []).map((x) => x.trim()).filter(Boolean);
                const nextMap = { ...resBulletsRef.current, [sid]: clean };
                setResBullets(nextMap);
                resBulletsRef.current = nextMap;
                void saveResumeContent({ bullets_by_source: nextMap });
              }}
              onResetResume={() => void handleScopedDocReset('resume')}
            />

            {/* PDF에 자동 포함되는 이력 · 학력 · 자격 미리보기 */}
            {credentials.length > 0 && (
              <div style={{ border: '1px solid var(--rule)' }}>
                <button
                  type="button"
                  className="pane-head"
                  style={{ width: '100%', border: 0, background: 'var(--soft-bg)', cursor: 'pointer', padding: '8px 12px' }}
                  onClick={() => setShowCreds((v) => !v)}
                >
                  <span style={{ fontSize: 'max(12px, 0.8rem)', fontWeight: 700 }}>
                    이력 · 학력 · 자격 ({credentials.length}건 · A4 PDF 하단에 자동 포함)
                  </span>
                  {showCreds ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                </button>
                {showCreds && (
                  <div style={{ padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: 5, fontSize: 'max(12px, 0.8rem)' }}>
                    {credentials.map((c) => {
                      const orgTxt = (c.org || c.title || '').trim();
                      const roleTxt = (c.blocks.role || '').trim();
                      const detailTxt = (c.blocks.detail || '').trim();
                      const subTxt = roleTxt && roleTxt !== orgTxt ? roleTxt : detailTxt;
                      return (
                        <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, paddingBottom: 4, borderBottom: '1px solid var(--rule)' }}>
                          <span>
                            <strong style={{ color: 'var(--accent)', marginRight: 6 }}>{c.blocks.category || '이력'}</strong>
                            <strong>{orgTxt}</strong>
                            {subTxt && <> · {subTxt}</>}
                          </span>
                          <span style={{ color: 'var(--mute)', whiteSpace: 'nowrap' }}>{c.period}</span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            <OverlapChecker
              outputId={resumeOut.id}
              text={resumeOverlapText}
              savedText={resumeSavedOverlapText}
              docKind="resume"
            />
          </div>
        )}

        {/* ==================== TAB 3: 자동 조립 16:9 포트폴리오 (엄격 16:9 + 풀 편집) ==================== */}
        {docTab === 'portfolio' && portOut && (
          <div style={{ maxWidth: 740, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 14 }}>
            <ProposalArrivalDock
              proposalIds={pendingProposals.filter((pp) => pp.kind === 'v3-portfolio-patch').map((pp) => pp.proposal_id)}
              containerRef={splitRightRef}
              anchorRef={portfolioProposalAnchorRef}
            />
            <div
              ref={portfolioProposalAnchorRef}
              tabIndex={-1}
              className="proposal-anchor-wrap"
              style={{
                display: pendingProposals.some((pp) => pp.kind === 'v3-portfolio-patch') ? 'flex' : 'none',
                flexDirection: 'column',
                gap: 12,
              }}
            >
            {pendingProposals
              .filter((pp) => pp.kind === 'v3-portfolio-patch')
              .map((pp) => (
                <ProposalCard
                  key={pp.proposal_id}
                  proposal={pp}
                  currentTarget={target}
                  currentOutput={portOut}
                  sources={sources}
                  onError={(msg) => onNotify(msg, true)}
                  onDecided={async (action, res) => {
                    if (res?.chat?.messages) setMessages(res.chat.messages);
                    setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pp.proposal_id));
                    if (action === 'discard') {
                      onNotify('포트폴리오 AI 초안을 버렸어요.');
                      return;
                    }
                    setResetUndo((prev) => (prev.portfolio ? { ...prev, portfolio: null } : prev));
                    await onReload();
                    onNotify(action === 'edit' ? '고친 대로 포트폴리오에 저장했어요.' : 'AI 초안을 포트폴리오에 저장했어요.');
                  }}
                />
              ))}
            </div>

            <NumberCheckBadge report={docNumberCheck} />

            <MissingNameBanner name={profile.name} />

            <ExportProgressBanner
              state={exportBanner}
              onDismiss={() => setExportBanner({ phase: 'idle', label: '' })}
            />

            <DocResetUndoBanner
              docLabel="16:9 포트폴리오"
              backupId={resetUndo.portfolio?.backupId || null}
              reason={resetUndo.portfolio?.reason}
              fromCompany={resetUndo.portfolio?.fromCompany}
              busy={resetBusy}
              onUndo={() => void handleUndoDocReset('portfolio')}
            />
            <ProposalUndoBanner
              scopeKey={`target:${target.id}:${portOut.id}`}
              watchKey={portOut.updated_at || ''}
              localDraftKey={JSON.stringify(slidesDraft)}
              onUndone={async (res) => {
                slidesDirtyRef.current = false;
                if (res.result?.updated_at) outputUpdatedAtRef.current[portOut.id] = res.result.updated_at;
                await onReload();
              }}
              onNotify={onNotify}
            />

            {/* 제목은 화면 너비에 따라 줄여 보이고 보조 기술에는 전부 전달한다. */}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                {slidesDraft.map((sl, i) => (
                  <button
                    key={sl.id || i}
                    type="button"
                    className={`btn sm ${i === activeSlideIdx ? 'solid' : ''}`}
                    aria-current={i === activeSlideIdx ? 'step' : undefined}
                    title={sl.title || '슬라이드'}
                    onClick={() => setActiveSlideIdx(i)}
                  >
                    {i + 1}. <span className="port-nav-title">{sl.title || '슬라이드'}</span>
                  </button>
                ))}
                <button type="button" className="btn sm ghost" onClick={addSlide}>
                  <Plus size={12} /> 슬라이드 추가
                </button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                <button
                  type="button"
                  className="btn sm"
                  disabled={resetBusy}
                  onClick={() => void openDocumentImport('portfolio')}
                >
                  <Copy size={12} aria-hidden="true" /> 다른 지원할 곳에서 가져오기
                </button>
                <button
                  type="button"
                  className="btn ghost sm"
                  disabled={resetBusy}
                  onClick={() => void handleScopedDocReset('portfolio')}
                >
                  <RotateCcw size={12} aria-hidden="true" /> 경험 기준으로 다시 채우기
                </button>
              </div>
            </div>

            {curSlide && (
              <>
                <div className="port-preview-bar">
                  <span>16:9 미리보기 크기 (작은 화면에서는 &apos;작게 보기&apos;로 편집 칸과 한 화면에 같이 볼 수 있어요)</span>
                  <div className="port-preview-modes" role="group" aria-label="포트폴리오 미리보기 크기">
                    <button
                      type="button"
                      className={`port-preview-mode-btn ${portPreviewMode === 'compact' ? 'is-active' : ''}`}
                      aria-pressed={portPreviewMode === 'compact'}
                      onClick={() => setPortPreviewMode('compact')}
                    >
                      작게 보기
                    </button>
                    <button
                      type="button"
                      className={`port-preview-mode-btn ${portPreviewMode === 'full' ? 'is-active' : ''}`}
                      aria-pressed={portPreviewMode === 'full'}
                      onClick={() => setPortPreviewMode('full')}
                    >
                      크게 보기
                    </button>
                    <button
                      type="button"
                      className={`port-preview-mode-btn ${portPreviewMode === 'hidden' ? 'is-active' : ''}`}
                      aria-pressed={portPreviewMode === 'hidden'}
                      onClick={() => setPortPreviewMode('hidden')}
                    >
                      접기
                    </button>
                  </div>
                </div>

                {/* 엄격한 16:9 미리보기 캔버스 */}
                {portPreviewMode !== 'hidden' && (
                  <div className={`port-preview-frame ${portPreviewMode === 'compact' ? 'is-compact' : ''}`}>
                    <div className={`slide-16x9 ${curSlide.kind === 'cover' || curSlide.kind === 'closing' ? 'is-cover' : ''}`}>
                      <div className="slide-16x9-inner">
                        <div style={{ flex: 'none' }}>
                          <div style={{ fontSize: 'max(12px, 0.8rem)', fontWeight: 700, color: curSlide.kind === 'cover' || curSlide.kind === 'closing' ? 'var(--cover-accent, #E6AA72)' : 'var(--accent)', letterSpacing: '0.06em' }}>
                            {target.company} · {target.role}
                          </div>
                          <div className="display-title clamp-2" style={{ fontSize: curSlide.kind === 'project' ? (portPreviewMode === 'compact' ? '1rem' : '1.2rem') : (portPreviewMode === 'compact' ? '1.2rem' : '1.55rem'), lineHeight: 1.3, marginTop: 3 }}>
                            {curSlide.title || '슬라이드 제목'}
                          </div>
                          {curSlide.subtitle && (
                            <div
                              className="clamp-2"
                              style={{
                                fontSize: 'max(12px, 0.8rem)',
                                color: curSlide.kind === 'cover' || curSlide.kind === 'closing' ? '#DBD3C5' : 'var(--soft)',
                                marginTop: 3,
                              }}
                            >
                              {curSlide.subtitle}
                            </div>
                          )}
                        </div>

                        {curSlide.kind === 'project' && (
                          <div style={{ display: 'grid', gridTemplateColumns: curSlide.image_url ? '1.15fr 0.85fr' : '1fr', gap: 12, flex: 1, minHeight: 0, marginTop: 8, overflow: 'hidden' }}>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minHeight: 0, overflow: 'hidden' }}>
                              {curSlide.metric && (
                                <div style={{ background: 'var(--accent-soft)', borderLeft: '3px solid var(--accent)', padding: '5px 9px', fontSize: 'max(12px, 0.8rem)', fontWeight: 700, flex: 'none' }}>
                                  <span className="clamp-2">{curSlide.metric}</span>
                                </div>
                              )}
                              {curSlide.decision && (
                                <div className="clamp-2" style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)', flex: 'none' }}>
                                  핵심 결정: {curSlide.decision}
                                </div>
                              )}
                              <ul style={{ margin: 0, paddingLeft: 16, fontSize: 'max(12px, 0.8rem)', lineHeight: 1.48, overflow: 'hidden' }}>
                                {(curSlide.bullets || []).filter(Boolean).map((b: string, i: number) => (
                                  <li key={i} className="clamp-2" style={{ marginBottom: 3 }}>{b}</li>
                                ))}
                              </ul>
                            </div>
                            {curSlide.image_url && (
                              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 0, overflow: 'hidden' }}>
                                <img src={curSlide.image_url} alt="" style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain', border: '1px solid var(--rule)' }} />
                                {curSlide.image_caption && (
                                  <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)', marginTop: 3, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '100%' }}>
                                    {curSlide.image_caption}
                                  </span>
                                )}
                              </div>
                            )}
                          </div>
                        )}

                        <div
                          style={{
                            flex: 'none',
                            display: 'flex',
                            justifyContent: 'space-between',
                            gap: 8,
                            fontSize: 'max(12px, 0.8rem)',
                            color: curSlide.kind === 'cover' || curSlide.kind === 'closing' ? '#CFC6B8' : 'var(--mute)',
                            borderTop: '1px solid currentColor',
                            paddingTop: 5,
                            marginTop: 6,
                          }}
                        >
                          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {[
                              (curSlide.tags || []).filter(Boolean).join(' · '),
                              curSlide.ref_pdf_name ? `참고 자료: ${curSlide.ref_pdf_name}` : '',
                            ]
                              .filter(Boolean)
                              .join('  |  ')}
                          </span>
                          <span style={{ flexShrink: 0 }}>{activeSlideIdx + 1} / {slidesDraft.length}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {/* 디바운스 슬라이드 풀 편집 패널 (한글 IME 끊김 0%) */}
                <div className="panel" style={{ gap: 10 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: 'max(12px, 0.86rem)' }}>슬라이드 {activeSlideIdx + 1} 편집</strong>
                    <div style={{ display: 'flex', gap: 5 }}>
                      <button type="button" className="btn sm" disabled={activeSlideIdx === 0} onClick={() => moveCurrentSlide(-1)} title="앞으로 이동">
                        <ArrowLeft size={11} /> 앞
                      </button>
                      <button type="button" className="btn sm" disabled={activeSlideIdx >= slidesDraft.length - 1} onClick={() => moveCurrentSlide(1)} title="뒤로 이동">
                        뒤 <ArrowRight size={11} />
                      </button>
                      {slidesDraft.length > 1 && (
                        <button type="button" className="btn sm ghost" onClick={deleteCurrentSlide} title="슬라이드 삭제">
                          <Trash2 size={12} /> 삭제
                        </button>
                      )}
                    </div>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    <div>
                      <label htmlFor="port-slide-title-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', marginBottom: 3 }}>헤드라인</label>
                      <input
                        id="port-slide-title-input"
                        className="input"
                        value={curSlide.title || ''}
                        placeholder="슬라이드 헤드라인"
                        onChange={(e) => updateCurrentSlide({ title: e.target.value })}
                      />
                    </div>
                    <div>
                      <label htmlFor="port-slide-subtitle-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', marginBottom: 3 }}>부제 (선택)</label>
                      <input
                        id="port-slide-subtitle-input"
                        className="input"
                        value={curSlide.subtitle || ''}
                        placeholder="보조 한 줄 설명"
                        onChange={(e) => updateCurrentSlide({ subtitle: e.target.value })}
                      />
                    </div>
                  </div>

                  {curSlide.kind === 'project' && (
                    <>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                        <div>
                          <label htmlFor="port-slide-metric-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', marginBottom: 3 }}>대표 성과 (상단 강조 박스)</label>
                          <input
                            id="port-slide-metric-input"
                            className="input"
                            value={curSlide.metric || ''}
                            placeholder="예: 처리 시간 20초 → 8초 단축"
                            onChange={(e) => updateCurrentSlide({ metric: e.target.value })}
                          />
                        </div>
                        <div>
                          <label htmlFor="port-slide-decision-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', marginBottom: 3 }}>핵심 선택과 이유</label>
                          <input
                            id="port-slide-decision-input"
                            className="input"
                            value={curSlide.decision || ''}
                            placeholder="다른 대안 대신 이 방식을 고른 이유"
                            onChange={(e) => updateCurrentSlide({ decision: e.target.value })}
                          />
                        </div>
                      </div>

                      <div>
                        <label htmlFor="port-slide-bullets-input" style={{ display: 'block', fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', marginBottom: 3 }}>핵심 불릿 (한 줄에 하나씩)</label>
                        <textarea
                          id="port-slide-bullets-input"
                          className="textarea"
                          rows={3}
                          value={(curSlide.bullets || []).join('\n')}
                          onChange={(e) => updateCurrentSlide({ bullets: e.target.value.split('\n') })}
                          placeholder="문제 · 실행 · 인사이트 순으로 간결하게 적어 주세요."
                        />
                      </div>

                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                        <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)' }}>증빙 이미지:</span>
                        {allImages.length === 0 ? (
                          <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)' }}>
                            ‘내 경험’의 경험 카드에 이미지를 첨부하면 여기서 한 번 눌러 넣을 수 있어요.
                          </span>
                        ) : (
                          <>
                            <button
                              type="button"
                              className={`chip ${!curSlide.image_url ? 'active' : ''}`}
                              onClick={() => updateCurrentSlide({ image_url: '', image_caption: '' }, true)}
                            >
                              이미지 없음
                            </button>
                            {allImages.map((img) => (
                              <button
                                key={img.id}
                                type="button"
                                className={`chip ${curSlide.image_url === img.url ? 'active' : ''}`}
                                onClick={() =>
                                  updateCurrentSlide(
                                    {
                                      image_url: img.url,
                                      image_caption: curSlide.image_caption || img.name,
                                    },
                                    true
                                  )
                                }
                              >
                                {img.name.slice(0, 18)}
                              </button>
                            ))}
                          </>
                        )}
                      </div>
                    </>
                  )}

                  <PortfolioSlideExtras
                    slideKind={curSlide.kind || 'project'}
                    imageUrl={curSlide.image_url || ''}
                    imageCaption={curSlide.image_caption || ''}
                    tags={Array.isArray(curSlide.tags) ? curSlide.tags : []}
                    refPdfName={curSlide.ref_pdf_name || ''}
                    refPdfUrl={curSlide.ref_pdf_url || ''}
                    pdfAttachments={allPdfAttachments}
                    onChangeCaption={(cap) => updateCurrentSlide({ image_caption: cap })}
                    onChangeTags={(nextTags) => updateCurrentSlide({ tags: nextTags }, true)}
                    onSelectRefPdf={(name, url) => updateCurrentSlide({ ref_pdf_name: name, ref_pdf_url: url }, true)}
                  />
                </div>
              </>
            )}

            <OverlapChecker
              outputId={portOut.id}
              text={portfolioOverlapText}
              savedText={portfolioSavedOverlapText}
              docKind="portfolio"
            />
          </div>
        )}
      </section>

      {importModalScope && (
        <DocImportModal
          open={Boolean(importModalScope)}
          targetId={target.id}
          currentCompany={target.company}
          scope={importModalScope}
          expectedUpdatedAt={importVersionRef.current}
          currentContent={
            importModalScope === 'resume'
              ? {
                  ...(resumeOut?.content || {}),
                  headline: resHeadline,
                  summary: resSummary,
                  skills: resSkills,
                  bullets_by_source: resBullets,
                  source_order: resSourceOrder,
                  excluded_source_ids: resExcludedIds,
                }
              : {
                  ...(portOut?.content || {}),
                  slides: slidesDraft,
                }
          }
          sources={sources}
          onClose={() => setImportModalScope(null)}
          onImported={async ({ scope, backupId, fromCompany, importedVersion }) => {
            if (scope === 'resume') {
              if (resumeTimerRef.current !== null) {
                window.clearTimeout(resumeTimerRef.current);
                resumeTimerRef.current = null;
              }
              resumeDirtyRef.current = false;
              resumeDirtyFieldsRef.current.clear();
              resumeFocusedFieldRef.current = null;
            } else {
              if (slideTimerRef.current !== null) {
                window.clearTimeout(slideTimerRef.current);
                slideTimerRef.current = null;
              }
              slidesDirtyRef.current = false;
              setActiveSlideIdx(0);
            }
            setResetUndo((prev) => ({
              ...prev,
              [scope]: backupId ? { backupId, reason: 'import', fromCompany, version: importedVersion } : null,
            }));
            setSaveState('saved');
            await onReload();
            const docLabel = scope === 'resume' ? '맞춤 이력서' : '16:9 포트폴리오';
            onNotify(`'${fromCompany}'에서 ${docLabel}를 가져왔어요. 이제 이 지원할 곳에서 따로 고칠 수 있어요.`);
          }}
        />
      )}
    </div>
  );
};
