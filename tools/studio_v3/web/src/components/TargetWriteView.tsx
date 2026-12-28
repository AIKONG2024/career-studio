import { freepassApi } from '../api_freepass';
import type { EvidenceInput } from './write/cover/EvidenceEditor';
import { notSent } from '../utils/materialPrivacy';
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Copy,
  Columns2,
  ExternalLink,
  Focus,
  MessagesSquare,
  PanelRight,
  X,
  RotateCcw,
} from 'lucide-react';
import { useServerDown } from '../utils/serverAlive';
import { AUTOSAVE_PAUSE_MS, PauseTimer } from '../utils/autosave';
import { coverContent, resumeContent } from '../utils/coverContent';
import { saveExample } from './reference/referenceApi';
import { exampleAsk } from './focus/readerAsk';
import { WritingLight } from './motion/WritingLight';
import { Activity } from './motion/Activity';
import { clearSlide, slidePanel } from '../utils/appleGoogleMotion';
import './write/ComposeRoom.css';
import { isCancelGuardElapsed } from '../utils/chatInputGuard';
import { matchesSavedChoice, type ShelfDraft } from '../utils/newDraftRequest';
import { DocFormatBar } from './reference/DocFormatBar';
import { FocusPanel } from './focus/FocusPanel';
import type { Choice } from './focus/choice';
import { api, enc, req, ConflictError, keepalivePut, streamAI, type StreamPayload } from '../api';
import { isOverflow, prepareSilentPayload, useShortcutReview } from './RequestMaterialsPreview';
import { getActiveRunForScope, useResumedText, onBgRunFinished, subscribeNavigateToRun, useScopeRunning, useViewingScope } from '../utils/bgRunsStore';
import { getChatDraft, saveChatDraft } from '../utils/chatDraftStore';
import { draftAfterSend } from '../utils/chatInputGuard';
import { proposalsApi } from '../api_proposals';
import { EvidenceReview } from './focus/EvidenceReview';
import { editedOption } from './focus/proposalEvidence';
import type { ChatMessage, OutputItem, SourceItem, TargetItem, V3Settings } from '../types';
import type { PendingProposalItem } from '../types_proposals';
import { extractCompanyPoints, isBlankCoverTitle } from '../utils/companyPoints';
import { sameQuestion } from './reference/compareQuestion';
import { copyToClipboard, splitStreamingDraft } from '../utils/text';
import type { CoverCountRule } from './CoverCharCounter';
import { toCountRule } from '../utils/charCount';
import { docsResetApi, type ResetDocScope } from '../api_docs';
import type { PdfAttachmentItem } from './PortfolioSlideExtras';
import { DocImportModal } from './DocImportModal';
import { buildResumePreviewText, resumeReading, resolveResumeRows, readServerLegacyBullets } from '../utils/resumeRows';
import { buildPortfolioOverlapText } from '../utils/resumeOrder';
import type { AcceptGuard } from './ProposalCard';
import type { StyleCheckResult } from '../types_style_types';
import type { CoverPlanData, DraftChecksResult } from '../types_decisions';
import { extractLastAcceptedDraftChecks } from './AcceptedDraftChecksAccordion';
import { SaveStatusBadge } from './SaveStatusBadge';
import { WideEditor } from './write/cover/WideEditor';
import { resolveSavedCoverId, useWriteLocationSync } from '../utils/locationMemory';
import { extractAiReplyIssue, makeLocalIncompleteMessage } from './BrokenAiReply';
import { enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import { useSavedAgain } from '../utils/savedAgain';
import { buildProposalRoundLabels } from '../utils/coverChatMeta';
import { clearAbortedStream, getAbortedStream, hasActiveSendOpts, hasShortcutModeOpts, saveAbortedStream, type AbortedStreamRecord } from '../utils/streamAbortStore';
import { askedWay, requestItemsForSend, type SendAI, type SendOpts } from './write/sendOpts';
import { afterPlanDecision, draftOnCurrentText, editParts, latestCoverDraft, toPendingDraft, withEditParts, type PendingDraft } from './write/pendingDraft';
import './WriteRoomPolish.css';
import type { SimilarityReport, UndoInfo } from './write/types';
import { BriefDrawer } from './write/left/BriefDrawer';
import { ChatPane } from './write/left/ChatPane';
import { CoverPane } from './write/cover/CoverPane';
import { CoverChecks, CoverInspector, CoverWorkbench, ResearchGate, coverDraftAsk, coverDraftRequest, isResearchReady, planForSelection, startingMaterials, type ChatView, type InspectorTab, type PlanFromChat, type WriteStyleOpts } from './write/cover/CoverInspector';
import { myPages } from './reference/pairPages';
import { ResumePane, getResumeSkillDraft, saveResumeSkillDraft } from './write/resume/ResumePane';
import { PortfolioPane } from './write/portfolio/PortfolioPane';
import type { AppealStopValue, DocTab } from './write/constants';
import { useExport } from './write/state/useExport';
import { requestStartTime, useWritingRequests } from './write/state/useWritingRequests';
import { makeSafeDocFilename } from '../api_bundle';
import { useDocNumberCheck, proposalNumberRequest, useProposalNumberCheck } from './write/state/useNumberCheck';
import { newerSource, normalizeAppealLevel, olderOutputVersion, slidePrinted } from './write/pure';
import { portfolioSources as scopePortfolioSources } from '../utils/portfolioImageScope';

declare module './write/sendOpts' {
  interface SendOpts {
    /** 마감 바로 쓰기. 빠진 알맹이를 묻지 않고 지금 확인된 사실만으로 바로 초안을 쓴다 */
    fastTrack?: boolean;
  }
}

interface Props {
  shelfDraft?: ShelfDraft;
  onGoSources?: (id?:string) => void;
  onLinkSources?: () => void;
  onGoResearch?: () => void;
  docTab: DocTab;
  setDocTab: (tab: DocTab) => void;
  target: TargetItem;
  sources: SourceItem[];
  profile: V3Settings['profile'];
  agentId: string;
  onReload: () => Promise<void>;
  onRefreshSources: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

/** 패널이 원고 옆에 설 자리가 없는 너비(ComposeRoom.css 의 950px 과 같다) */
const isNarrowDesk = () => typeof window !== 'undefined' && window.innerWidth <= 950;

export const TargetWriteView: React.FC<Props> = ({ shelfDraft, onGoSources, onLinkSources, onGoResearch, docTab, setDocTab, target, sources, profile, agentId, onReload, onRefreshSources, onNotify }) => {
  // 서버가 꺼진 동안에는 '다시 저장' 상자가 소용없어요(위 안내 줄이 말해요)
  const serverDown = useServerDown();
  const [mobilePane, setDocPane] = useState<'chat' | 'card'>('card');
  // 자소서의 오른쪽 패널. 넓은 화면에서는 합격 스타일을 펴 둔 채로 시작하고, 좁은 화면에서는 부를 때만 덮는다
  const [inspectorOpen, setInspectorOpen] = useState(() => !isNarrowDesk());
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('style');
  const [chatView, setChatView] = useState<ChatView>('talk');
  const [styleName, setStyleName] = useState('');
  const [overlapFound, setOverlapFound] = useState(false);
  const [showBrief, setShowBrief] = useState(false);
  const [revealSource, setRevealSource] = useState<{ coverId: string; area: 'materials' | 'plan'; id?: string }>();
  const [focusMode, setFocusMode] = useState(false); // 보기만 바꿔요. 글과 저장은 그대로예요
  const chatButton = useRef<HTMLButtonElement>(null);
  const chatClose = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const isCover = docTab === 'cover';
  // 회사를 알기 전에는 AI 초안을 부탁하지 않는다. 직접 쓰고 저장하는 것은 그대로 된다
  const researchLocked = !isResearchReady(target);
  const isChatOpen = isCover ? inspectorOpen && !focusMode : mobilePane === 'chat';
  const docTabRef = useRef(docTab);
  docTabRef.current = docTab;
  const openInspector = (tab: InspectorTab, view?: ChatView) => {
    setFocusMode(false);
    setInspectorOpen(true);
    setInspectorTab(tab);
    if (view) setChatView(view);
  };
  // 답은 대화에서, 초안은 서류에서 본다. 자소서는 같은 자리에 스타일과 구성도 있어 탭까지 맞춘다
  const setMobilePane: React.Dispatch<React.SetStateAction<'chat' | 'card'>> = (next) => {
    setDocPane(next);
    if (docTabRef.current !== 'cover') return;
    if (next === 'chat') openInspector('chat', 'talk');
    else if (isNarrowDesk()) setInspectorOpen(false);
  };
  // 창을 좁히면 옆에 있던 패널이 원고를 덮는다. 그때 한 번 접고, 다시 부르는 것은 사용자가 한다
  useEffect(() => {
    const narrow = window.matchMedia?.('(max-width: 950px)');
    if (!narrow) return;
    const fold = () => { if (narrow.matches) setInspectorOpen(false); };
    narrow.addEventListener('change', fold);
    return () => narrow.removeEventListener('change', fold);
  }, []);
  const inkTimer = useRef<number>();
  useEffect(() => () => window.clearTimeout(inkTimer.current), []);
  const onPaperInput = (e: React.FormEvent<HTMLElement>) => {
    if (!(e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement)) return;
    const paper = e.currentTarget;
    paper.dataset.writing = 'true';
    window.clearTimeout(inkTimer.current);
    inkTimer.current = window.setTimeout(() => { delete paper.dataset.writing; }, 900);
  };
  // 작업 패널은 처음 열 때와 서류를 옮길 때는 그대로 서고, 여닫을 때만 미끄러진다
  const panelWas = useRef<{ cover: boolean; open: boolean }>();
  useLayoutEffect(() => {
    const was = panelWas.current;
    panelWas.current = { cover: isCover, open: isChatOpen };
    const panel = drawerRef.current, inner = panel?.querySelector<HTMLElement>(':scope > .ci');
    if (!panel || !inner || !was?.cover || was.open === isChatOpen) return;
    // 좁은 화면에서는 유리판이 통째로 밀리므로(ComposeRoom.css) 안쪽은 움직이지 않는다
    if (getComputedStyle(panel).position === 'absolute') clearSlide(inner);
    else slidePanel(inner, isChatOpen);
  }, [isCover, isChatOpen]);
  const closeChat = () => {
    setDocPane('card');
    if (isCover) setInspectorOpen(false);
    window.requestAnimationFrame(() => chatButton.current?.focus({ preventScroll:true }));
  };
  useEffect(() => {
    if (!isChatOpen) return;
    const dismiss = (e:KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.key !== 'Escape' || document.querySelector('dialog[open],[aria-modal=true]')) return;
      if (drawerRef.current?.contains(document.activeElement) || document.activeElement === chatButton.current) {
        e.preventDefault();
        closeChat();
      }
    };
    window.addEventListener('keydown', dismiss);
    return () => window.removeEventListener('keydown', dismiss);
  }, [isChatOpen]);
  useEffect(() => {
    const toggle = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key !== '.' || e.isComposing || e.repeat || document.querySelector('dialog[open],[aria-modal=true]')) return;
      e.preventDefault();
      setFocusMode((on) => !on);
    };
    window.addEventListener('keydown', toggle);
    return () => window.removeEventListener('keydown', toggle);
  }, []);

  const outputs = target.outputs || [];
  const covers = useMemo(() => outputs.filter((o) => o.kind === 'cover'), [outputs]);
  const resumeOut = useMemo(() => outputs.find((o) => o.kind === 'resume') || null, [outputs]);
  const portOut = useMemo(() => outputs.find((o) => o.kind === 'portfolio') || null, [outputs]);

  const [activeCoverId, setActiveCoverId] = useState<string | null>(() => resolveSavedCoverId(target.id, covers));
  const activeCover: OutputItem | null = covers.find((c) => c.id === activeCoverId) || covers[0] || null;
  const activeOutput: OutputItem | null = docTab === 'cover' ? activeCover : docTab === 'resume' ? resumeOut : portOut;

  // === Tab 1: 자소서 controlled 상태 + 문항별 인용 소스 · 기업 포인트 선택 + 디바운스 자동저장 ===
  const [coverTitle, setCoverTitle] = useState('');
  const [coverLimit, setCoverLimit] = useState<string>('');
  const [coverCountRule, setCoverCountRule] = useState<CoverCountRule>('공백 포함');
  const [coverText, setCoverText] = useState('');
  const [briefTab, setBriefTab] = useState<'sources' | 'company'>('sources');
  // 저장된 그대로의 번호예요. 이 창의 경험 목록에 아직 없는 것(다른 창에서 막 만든 경험, 휴지통의 경험)도 지우지 않고, 화면에는 citedIds 만 보여요
  const [savedCitedIds, setCitedIds] = useState<string[]>([]);
  const citedIds = useMemo(() => {
    const known = savedCitedIds.filter((id) => sources.some((s) => s.id === id));
    return known.length === savedCitedIds.length ? savedCitedIds : known;
  }, [savedCitedIds, sources]);
  const [loadedCoverId, setLoadedCoverId] = useState<string | null>(null);
  const [selectedPointIds, setSelectedPointIds] = useState<string[]>([]);
  const [includeCreds, setIncludeCreds] = useState(false);
  const [appealLevel, setAppealLevel] = useState<AppealStopValue>(50);
  const [styleTypeId, setStyleTypeId] = useState<string>('');
  const [decisionTypeId, setDecisionTypeId] = useState<string>('');
  const [subtitle, setSubtitle] = useState(false);
  const [coverPlan, setCoverPlan] = useState<CoverPlanData | null>(null);
  const [clearedPlanUndo, setClearedPlanUndo] = useState<{ outputId: string; plan: CoverPlanData } | null>(null);
  const [showMoreSources, setShowMoreSources] = useState(false);
  const [linkedVisibleLimit, setLinkedVisibleLimit] = useState(30);
  const citedIdsRef = useRef<string[]>([]);
  citedIdsRef.current = savedCitedIds;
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
  const subtitleRef = useRef(false);
  subtitleRef.current = subtitle;
  const coverPlanRef = useRef<CoverPlanData | null>(null);
  coverPlanRef.current = coverPlan;
  const [saveState, setSaveState] = useState<SaveStatus>('saved');
  useSavedAgain(saveState);
  const [saveErrorHint, setSaveErrorHint] = useState('');
  const [docConflict, setDocConflict] = useState<{ outputId: string; kind: OutputItem['kind']; current: OutputItem } | null>(null);
  const saveStateRef = useRef<SaveStatus>('saved');
  saveStateRef.current = saveState;
  const docConflictRef = useRef<{ outputId: string; kind: OutputItem['kind']; current: OutputItem } | null>(null);
  docConflictRef.current = docConflict;
  const outputUpdatedAtRef = useRef<Record<string, string>>({});
  const latestOutputContentRef = useRef<Record<string, { updatedAt: string; content: Record<string, any> }>>({});
  const rememberSavedOutput = (saved?: OutputItem | null) => {
    if (!saved?.id || !saved.updated_at || !saved.content || typeof saved.content !== 'object') return;
    const prev = latestOutputContentRef.current[saved.id];
    if (!prev || !olderOutputVersion(saved.updated_at, prev.updatedAt)) {
      latestOutputContentRef.current[saved.id] = { updatedAt: saved.updated_at, content: saved.content };
    }
  };
  const latestCoverBaseContent = (cov: OutputItem | null | undefined) => {
    if (!cov) return undefined;
    const cached = latestOutputContentRef.current[cov.id];
    if (cached && (!cov.updated_at || !olderOutputVersion(cached.updatedAt, cov.updated_at))) {
      return cached.content;
    }
    return cov.content;
  };
  const [pendingProposal, setPendingProposal] = useState<PendingDraft | null>(null);
  const [coverEditParts, setCoverEditParts] = useState<string[] | null>(null); // 고쳐서 받기에서 고치는 칸들. 고치는 중이 아니면 null
  const [pendingAb, setPendingAb] = useState<{
    note: string;
    usedSources?: string[];
    usedPoints?: string[];
    messageId?: string;
    proposalId?: string;
    scopeKey?: string;
    agent?: string;
    model?: string;
    variantA: { style_label: string; summary: string; text: string; similarity?: SimilarityReport; styleCheck?: StyleCheckResult; decisionChecks?: DraftChecksResult; referenceCheck?: PendingDraft['referenceCheck']; interviewNotes?: unknown };
    variantB: { style_label: string; summary: string; text: string; similarity?: SimilarityReport; styleCheck?: StyleCheckResult; decisionChecks?: DraftChecksResult; referenceCheck?: PendingDraft['referenceCheck']; interviewNotes?: unknown };
  } | null>(null);
  const [abEditingSide, setAbEditingSide] = useState<'a' | 'b' | null>(null);
  const [abEditText, setAbEditText] = useState('');
  const shownProposal = useMemo(
    () => (pendingProposal && coverEditParts ? withEditParts(pendingProposal, coverEditParts, coverText) : draftOnCurrentText(pendingProposal, coverText)),
    [pendingProposal, coverEditParts, coverText]
  );
  const proposalEditDirtyRef = useRef(false);
  proposalEditDirtyRef.current =
    Boolean(coverEditParts && pendingProposal && editParts(pendingProposal).some((part, i) => part !== coverEditParts[i])) ||
    Boolean(
      abEditingSide &&
        pendingAb &&
        abEditText !== (abEditingSide === 'a' ? pendingAb.variantA.text : pendingAb.variantB.text)
    );
  const [loadedProposals, setLoadedProposals] = useState<{ scope: string; ok: boolean }>();
  const [allProposals, setPendingProposals] = useState<PendingProposalItem[]>([]);
  const pendingProposals = useMemo(() => allProposals.filter(p => !p.stale_reason), [allProposals]);
  const previousProposals = useMemo(() => allProposals.filter(p => p.stale_reason), [allProposals]);
  const [numberRecheckTick, setNumberRecheckTick] = useState(0);
  const onRefreshSourcesRef = useRef(onRefreshSources);
  onRefreshSourcesRef.current = onRefreshSources;
  useEffect(() => {
    if (numberRecheckTick > 0) void onRefreshSourcesRef.current().catch(() => {});
  }, [numberRecheckTick]);
  const [quickCheckSource, setQuickCheckSource] = useState<{ title: string; shownNumber?: string; sourceId?: string } | null>(null);
  const [localSourceOverrides, setLocalSourceOverrides] = useState<Record<string, SourceItem>>({});
  const [abReason, setAbReason] = useState('더 사람 같음');
  const coverDirtyRef = useRef(false);
  const coverTitleDirtyRef = useRef(false);
  const coverLimitDirtyRef = useRef(false);
  const coverSaveSeqRef = useRef(0);
  const [coverTimer] = useState(() => new PauseTimer());
  const coverTitleRef = useRef<HTMLTextAreaElement>(null);
  const focusNewCoverIdRef = useRef<string | null>(null);
  const coverBodyRef = useRef<HTMLTextAreaElement>(null);
  const coverTitleValRef = useRef(coverTitle);
  coverTitleValRef.current = coverTitle;
  const coverLimitValRef = useRef(coverLimit);
  coverLimitValRef.current = coverLimit;

  // === Tab 2: 이력서 controlled 상태 ===
  const [resHeadline, setResHeadline] = useState('');
  const [resSummary, setResSummary] = useState('');
  const [resSkills, setResSkills] = useState<string[]>([]);
  const [resBullets, setResBullets] = useState<Record<string, string[]>>({});
  const [resSourceOrder, setResSourceOrder] = useState<string[]>([]);
  const [resExcludedIds, setResExcludedIds] = useState<string[]>([]);
  const resumeSkillScope = resumeOut?.id ? `target:${target.id}:${resumeOut.id}` : '';
  const resumeSkillScopeRef = useRef(resumeSkillScope);
  resumeSkillScopeRef.current = resumeSkillScope;
  const [newSkillDraft, setNewSkillDraftState] = useState(() => getResumeSkillDraft(resumeSkillScope));
  const newSkillDraftRef = useRef(newSkillDraft);
  newSkillDraftRef.current = newSkillDraft;
  const setNewSkillDraft: React.Dispatch<React.SetStateAction<string>> = useCallback((next) => {
    const val = typeof next === 'function' ? next(newSkillDraftRef.current) : next;
    newSkillDraftRef.current = val;
    const scope = resumeSkillScopeRef.current;
    if (scope) saveResumeSkillDraft(scope, val);
    setNewSkillDraftState(val);
  }, []);
  useEffect(() => {
    const saved = getResumeSkillDraft(resumeSkillScope);
    newSkillDraftRef.current = saved;
    setNewSkillDraftState(saved);
  }, [resumeSkillScope]);
  useEffect(() => {
    if (!resumeSkillScope) return;
    return registerSaveGuard(`resume-skill-draft:${resumeSkillScope}`, {
      keptOnMove: true,
      place: '이력서 핵심 역량 입력칸',
      isDirty: () => Boolean(newSkillDraftRef.current.trim()),
    });
  }, [resumeSkillScope]);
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
  const [resumeTimer] = useState(() => new PauseTimer());

  // === Tab 3: 16:9 포트폴리오 controlled 상태 ===
  const [slidesDraft, setSlidesDraft] = useState<any[]>([]);
  const [deckTheme, setDeckTheme] = useState<string>(portOut?.content?.theme || 'editorial-paper');
  const deckThemeRef = useRef(deckTheme);
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [portPreviewMode, setPortPreviewMode] = useState<'compact' | 'full' | 'hidden'>(() =>
    typeof window !== 'undefined' && (window.innerWidth <= 1366 || window.innerHeight <= 780) ? 'compact' : 'full'
  );
  const [slideTimer] = useState(() => new PauseTimer());
  const slidesLastIdRef = useRef<string | null>(null);
  const slidesSaveSeqRef = useRef(0);
  const splitRightRef = useRef<HTMLElement>(null);
  const resumeProposalAnchorRef = useRef<HTMLDivElement>(null);
  const portfolioProposalAnchorRef = useRef<HTMLDivElement>(null);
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
  const [chatInput, setChatInputState] = useState('');
  const chatInputRefVal = useRef(chatInput);
  chatInputRefVal.current = chatInput;
  const setChatInput: React.Dispatch<React.SetStateAction<string>> = useCallback((next) => {
    const cur = activeScopeRef.current;
    setChatInputState((prev) => {
      const val = typeof next === 'function' ? next(prev) : next;
      if (cur) saveChatDraft(cur, val);
      return val;
    });
  }, []);
  const requests = useWritingRequests(api.detachStream);
  const returnedChatInput = useRef(new Map<string, string>());
  const cancelingScopes = useRef(new Set<string>());
  const [, showCancelState] = useState(0);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [abortedStream, setAbortedStream] = useState<AbortedStreamRecord | null>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const chatScrollRef = useRef<HTMLDivElement>(null);
  const chatNearBottomRef = useRef<boolean>(true);
  const prevMsgCountRef = useRef<number>(0);
  const [chatJumpLabel, setChatJumpLabel] = useState<string | null>(null);
  // 오른쪽 칸(split-right)은 하나라서, 초안이 왔을 때 내려가는 일(이력서 · 포트폴리오)과 새 카드 단추(자소서)가 같은 ref 를 쓴다
  const rightPaneRef = splitRightRef;
  const planCardWrapRef = useRef<HTMLDivElement>(null);
  const draftCardWrapRef = useRef<HTMLDivElement>(null);
  const openDraftPair = useRef<(() => void) | null>(null);
  const planFromChat = useRef<PlanFromChat | null>(null);
  const [editingPlanId, setEditingPlanId] = useState('');
  const compareCardWrapRef = useRef<HTMLDivElement>(null);
  const rightUserScrolledRef = useRef<boolean>(false);
  const [rightJumpTarget, setRightJumpTarget] = useState<{ label: string; kind: 'plan' | 'draft' | 'compare' } | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  const linkedSources = useMemo(() => {
    const idSet = new Set(target.linked_source_ids || []);
    return sources.filter((s) => idSet.has(s.id));
  }, [sources, target.linked_source_ids]);

  // 포트폴리오는 이력서에서만 고른 경험을 빼고 센다(서버 visible_ids 와 같은 범위)
  const portfolioSources = useMemo(
    () => scopePortfolioSources(sources, {...target, excluded_source_ids: portOut?.content?.excluded_source_ids}),
    [sources, target.linked_source_ids, target.resume_only_source_ids, portOut?.content?.excluded_source_ids]
  );
  const shownLinkedSources = docTab === 'portfolio' ? portfolioSources : linkedSources;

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
  const companyPoints = useMemo(
    () => extractCompanyPoints(target.intel, target.user_research_notes || ''),
    [target.intel, target.user_research_notes]
  );
  const selectedCompanyPoints = useMemo(() => {
    const set = new Set(selectedPointIds);
    return companyPoints.filter((p) => set.has(p.id));
  }, [companyPoints, selectedPointIds]);
  const allImages = useMemo(() => portfolioSources.flatMap((s) => (s.attachments || []).filter((a) => a.is_image)), [portfolioSources]);
  const allPdfAttachments = useMemo<PdfAttachmentItem[]>(
    () =>
      portfolioSources.flatMap((s) =>
        (s.attachments || [])
          .filter((a) => !a.is_image && /\.pdf$/i.test(a.name || ''))
          .map((a) => ({ id: a.id, name: a.name, url: a.url, sourceTitle: s.title }))
      ),
    [portfolioSources]
  );
  const resumeLinks = resumeOut?.resume_linked_source_ids ?? target.linked_source_ids;
  const clearedResumeLead = useRef('');
  const resumeStamp = resumeOut ? resumeOut.id + ':' + resumeOut.updated_at : '';
  const clearLead = Boolean(resumeStamp && clearedResumeLead.current === resumeStamp);
  const resumeInputs = useMemo(() => ({
    sources,
    linkedSourceIds: resumeLinks,
    content: resumeOut?.content,
    legacyBulletsBySource: readServerLegacyBullets(resumeOut),
  }), [sources, resumeLinks, resumeOut]);
  const resolvedResumeSources = useMemo(
    () => resolveResumeRows({ ...resumeInputs, sourceOrder: resSourceOrder, excludedIds: resExcludedIds,
      bulletsBySource: resBullets, leadSourceId: clearLead ? '' : undefined }),
    [resumeInputs, resSourceOrder, resExcludedIds, resBullets, clearLead]
  );
  const reading = useMemo(
    () => resumeReading(resHeadline, resSummary, resolvedResumeSources.active),
    [resHeadline, resSummary, resolvedResumeSources.active]
  );
  const resumeOverlapText = useMemo(
    () => buildResumePreviewText(resHeadline, resSummary, resolvedResumeSources.active),
    [resHeadline, resSummary, resolvedResumeSources.active]
  );
  const resumeSavedOverlapText = useMemo(() => {
    const rc = resumeOut?.content || {};
    return buildResumePreviewText(rc.headline || '', rc.summary || '', resolveResumeRows(resumeInputs).active);
  }, [resumeOut, resumeInputs]);
  const portfolioOverlapText = useMemo(() => buildPortfolioOverlapText(slidesDraft), [slidesDraft]);
  const portfolioSavedOverlapText = useMemo(
    () => buildPortfolioOverlapText(Array.isArray(portOut?.content?.slides) ? portOut.content.slides : []),
    [portOut?.id, portOut?.updated_at]
  );

  // 문항은 지원서마다 새로 만드는 편집기의 초기 상태에서 한 번 고른다.
  useEffect(() => {
    setActiveSlideIdx(0);
    setPendingProposal(null);
  }, [target.id]);

  useWriteLocationSync({ targetId: target.id, covers, docTab, setDocTab, activeCoverId, setActiveCoverId });

  // 저장된 문항에서 고른 것(경험 · 포인트 · 어필 · 유형 · 소제목 · 계획)을 화면에 옮겨요. 문항을 열 때와 다른 창의 글을 불러올 때 함께 써요
  const loadCoverChoices = (content: any, points = companyPoints) => {
    const cited = Array.isArray(content?.cited_source_ids)
      ? content.cited_source_ids.filter((id: string) => !sources.some((s) => s.id === id && s.kind === 'credential'))
      : [];
    const validPtIds = new Set(points.map((p) => p.id));
    const nextPoints = Array.isArray(content?.selected_point_ids)
      ? content.selected_point_ids.filter((id: string) => validPtIds.has(id))
      : [];
    const nextIncCreds = Boolean(content?.include_credentials);
    const nextAppeal = normalizeAppealLevel(content?.appeal_level);
    const nextStyleTypeId = String(content?.style_type_id || '');
    const nextDecisionTypeId = String(content?.decision_type_id || '');
    const nextSubtitle = Boolean(content?.subtitle);
    const nextCoverPlan = content?.cover_plan && typeof content.cover_plan === 'object' ? content.cover_plan : null;
    citedIdsRef.current = cited;
    selectedPointIdsRef.current = nextPoints;
    includeCredsRef.current = nextIncCreds;
    appealLevelRef.current = nextAppeal;
    styleTypeIdRef.current = nextStyleTypeId;
    decisionTypeIdRef.current = nextDecisionTypeId;
    subtitleRef.current = nextSubtitle;
    coverPlanRef.current = nextCoverPlan;
    setCitedIds(cited);
    setSelectedPointIds(nextPoints);
    setIncludeCreds(nextIncCreds);
    setAppealLevel(nextAppeal);
    setStyleTypeId(nextStyleTypeId);
    setDecisionTypeId(nextDecisionTypeId);
    setSubtitle(nextSubtitle);
    setCoverPlan(nextCoverPlan);
  };

  // 저장된 문항 하나를 통째로 화면에 옮겨요
  const showCover = (cover: OutputItem, points = companyPoints) => {
    const rawTitle = cover.title || '';
    const nextTitle = isBlankCoverTitle(rawTitle) ? '' : rawTitle;
    const nextLimit = cover.limit_chars ? String(cover.limit_chars) : '';
    const nextText = cover.content?.text || '';
    coverTitleValRef.current = nextTitle;
    coverLimitValRef.current = nextLimit;
    coverTextRef.current = nextText;
    setCoverTitle(nextTitle);
    setCoverLimit(nextLimit);
    setCoverCountRule(toCountRule(cover.count_rule));
    setCoverText(nextText);
    loadCoverChoices(cover.content, points);
  };

  // 목록에 없는 경험을 고른 문항이면(다른 창에서 막 만든 경험) 경험 목록을 한 번 새로 읽어요
  const refreshedSourcesForRef = useRef('');
  useEffect(() => {
    const unknown = savedCitedIds.filter((id) => !sources.some((s) => s.id === id)).join();
    if (!unknown || refreshedSourcesForRef.current === unknown) return;
    refreshedSourcesForRef.current = unknown;
    onRefreshSources().catch(() => {});
  }, [savedCitedIds, sources]);

  // 다른 창이 고친 문항을 다시 읽었으면 글과 고른 것을 함께 옮겨요. 판만 새것으로 적고 옛 글을 두면, 다음 저장이 겹침 검사를 지나 다른 창의 글을 덮어요
  useEffect(() => {
    if (!activeCover || loadedCoverId !== activeCover.id) return;
    const known = outputUpdatedAtRef.current[activeCover.id];
    if (!known || known === activeCover.updated_at || olderOutputVersion(activeCover.updated_at, known) || isUnsaved(activeCover.id)) return;
    const prevText = (coverTextRef.current || '').trim();
    const nextText = String(activeCover.content?.text || '').trim();
    rememberSavedOutput(activeCover);
    showCover(activeCover);
    if (prevText !== nextText && !proposalEditDirtyRef.current) {
      setPendingProposal(null);
      setCoverEditParts(null);
      setPendingAb(null);
      setAbEditingSide(null);
      setRightJumpTarget(null);
    }
  }, [activeCover?.id, activeCover?.updated_at]);

  // 문항 전환 시 controlled 상태 완전 동기화 (글자 수 상한·제목·본문)
  useEffect(() => {
    coverTimer.stop();
    coverDirtyRef.current = false;
    coverTitleDirtyRef.current = false;
    coverLimitDirtyRef.current = false;
    setSaveState('saved');
    setSaveErrorHint('');
    if (activeCover) {
      showCover(activeCover);
      // 화면에 보인 글의 판을 적어요. 더 새 판이 있으면(저장한 뒤 목록을 아직 못 읽음) 읽어 왔을 때 위에서 글까지 옮겨요
      if (activeCover.updated_at) outputUpdatedAtRef.current[activeCover.id] = activeCover.updated_at;
    } else {
      setCoverTitle('');
      setCoverLimit('');
      setCoverCountRule('공백 포함');
      setCoverText('');
      setCitedIds([]);
      setSelectedPointIds([]);
      setIncludeCreds(false);
      setAppealLevel(50);
      setStyleTypeId('');
      setDecisionTypeId('');
      setSubtitle(false);
      setCoverPlan(null);
    }
    setLoadedCoverId(activeCover?.id ?? null);
    if (activeCover && focusNewCoverIdRef.current === activeCover.id) {
      focusNewCoverIdRef.current = null;
      coverTitleRef.current?.focus();
    }
    setShowMoreSources(false);
    setPendingProposal(null);
    setCoverEditParts(null);

    setPendingAb(null);
    setAbEditingSide(null);

    setClearedPlanUndo(null);
    const outgoingCover = activeCover;
    return () => {
      coverTimer.stop();
      if (outgoingCover && docConflictRef.current?.outputId === outgoingCover.id) {
        // 저장하지 않고 옮기겠다고 한 글이에요. 돌아오면 저장된 글을 보여야 하니 겹침 안내를 거두고 새로 읽어요
        docConflictRef.current = null;
        setDocConflict(null);
        if (mountedRef.current) onReload().catch(() => {});
      } else if (outgoingCover && (coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current)) {
        const exp = outputUpdatedAtRef.current[outgoingCover.id] || outgoingCover.updated_at;
        api.updateOutput(outgoingCover.id, {
          ...(exp ? { expected_updated_at: exp } : {}),
          ...(coverDirtyRef.current ? { content: coverContent(latestCoverBaseContent(outgoingCover), coverFields(coverTextRef.current)) } : {}),
          ...coverHeadPatch(),
        }).then((saved) => {
          rememberSavedOutput(saved);
          // 그사이 이 문항으로 돌아왔으면 화면은 앞 글이라, 판만 올리지 않고 새로 읽어 글까지 옮겨요
          if (saved?.updated_at && activeCoverRef.current?.id !== outgoingCover.id) outputUpdatedAtRef.current[outgoingCover.id] = saved.updated_at;
          if (mountedRef.current) onReload().catch(() => {});
        }).catch(() => {});
      }
      coverDirtyRef.current = false;
      coverTitleDirtyRef.current = false;
      coverLimitDirtyRef.current = false;
    };
  }, [activeCover?.id]);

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
    setDeckTheme(deckThemeRef.current = portOut.content?.theme || 'editorial-paper');
    setActiveSlideIdx((idx) => (idx >= nextSlides.length ? Math.max(0, nextSlides.length - 1) : idx));
  }, [portOut?.id, portOut?.updated_at]);

  const scopeKey = activeOutput ? `target:${target.id}:${activeOutput.id}` : `target:${target.id}:${docTab}`;
  useViewingScope(scopeKey);
  const bgRunningRaw = useScopeRunning(scopeKey);
  const settledRunIdsRef = useRef<Set<string>>(new Set());
  const [, setSettledTick] = useState(0);
  const markRunSettled = useCallback((rid?: string | null) => {
    if (!rid) return;
    if (!settledRunIdsRef.current.has(rid)) {
      settledRunIdsRef.current.add(rid);
      setSettledTick((n) => n + 1);
    }
  }, []);
  const activeBgRun = bgRunningRaw ? getActiveRunForScope(scopeKey) : null;
  const bgRunning = Boolean(activeBgRun && !settledRunIdsRef.current.has(activeBgRun.run_id));
  const request = requests.read(scopeKey);
  const streaming = request?.phase === 'streaming';
  const approvalWaiting = streaming && request.approvalWaiting;
  const requestActivity = request?.phase === 'preparing' ? request.label
    : request?.phase === 'loading-result' ? '새 제안 불러오는 중'
    : streaming && !approvalWaiting && !request.runId ? 'AI에 요청 연결 중'
    : '';
  const backgroundStartedAt = useMemo(() => requestStartTime(activeBgRun),
    [activeBgRun?.run_id, activeBgRun?.started_at, activeBgRun?.elapsed_sec]);
  const streamStartedAt = streaming ? request.startedAt : bgRunning ? backgroundStartedAt : 0;
  const statusNote = streaming ? request.statusNote : activeBgRun?.stage || '';
  const lastRunSec = streaming ? request.lastRunSec : null;
  const resumedText = useResumedText(!streaming && bgRunning ? scopeKey : '', activeBgRun?.run_id || '');
  const streamDraft = streaming ? request.draft : resumedText;
  const writingBusy = Boolean(request) || bgRunning;
  const scopeHasRun = (scope: string) => {
    const run = getActiveRunForScope(scope);
    return !!(run && !settledRunIdsRef.current.has(run.run_id));
  };
  useEffect(() => {
    const tick = () => setElapsedSec(streamStartedAt && !approvalWaiting
      ? Math.max(0, Math.floor((Date.now() - streamStartedAt) / 1000)) : 0);
    tick();
    if (!streamStartedAt || approvalWaiting) return;
    const id = window.setInterval(tick, 500);
    return () => window.clearInterval(id);
  }, [streamStartedAt, approvalWaiting]);
  const canceling = cancelingScopes.current.has(scopeKey);
  const cancelReady = streaming && !approvalWaiting && !canceling && elapsedSec >= 1;
  const stopRequest = async () => {
    if (cancelingScopes.current.has(scopeKey)) return;
    const current = requests.read(scopeKey);
    if (current?.phase === 'streaming' && !isCancelGuardElapsed(current.startedAt)) return;
    const id = current?.runId || getActiveRunForScope(scopeKey)?.run_id;
    if (current?.phase !== 'streaming' && !id) return;
    cancelingScopes.current.add(scopeKey);
    showCancelState(n => n + 1);
    try {
      const result = await api.cancelStream(scopeKey, id);
      if (mountedRef.current && result.cancelled) markRunSettled(id);
    } finally {
      cancelingScopes.current.delete(scopeKey);
      if (mountedRef.current) showCancelState(n => n + 1);
    }
  };
  const [requestExclusions, setRequestExclusions] = useState<string[]>([]);
  const shortcutReview = useShortcutReview(scopeKey);
  // 분량을 줄이는 사이에 고른 자료가 달라지면 앞 요청을 거둔다. 낡은 판으로 보내지 않는다.
  useEffect(() => {
    const request = shortcutReview.pending;
    if (!request || request.scope_key !== scopeKey || request.reader_review || docTab !== 'cover') return;
    const version = activeCover && (outputUpdatedAtRef.current[activeCover.id] || activeCover.updated_at);
    if (request.output_id === activeCover?.id && request.output_version === version &&
        request.target_version === target.updated_at &&
        !coverTitleDirtyRef.current && !coverDirtyRef.current && !coverLimitDirtyRef.current &&
        request.subtitle === subtitle && request.appeal_level === appealLevel &&
        request.include_credentials === includeCreds && request.style_type_id === styleTypeId &&
        request.decision_type_id === decisionTypeId &&
        JSON.stringify(request.cited_source_ids) === JSON.stringify(savedCitedIds) &&
        JSON.stringify(request.selected_point_ids) === JSON.stringify(selectedPointIds)) return;
    shortcutReview.settle(null);
    onNotify('그사이 고른 것이 바뀌어 보내지 않았어요. 한 번 더 부탁해 주세요.', true);
  }, [shortcutReview.pending, scopeKey, docTab, activeCover, target.updated_at, coverTitle, coverText, coverLimit,
    coverCountRule, coverPlan, subtitle, appealLevel, includeCreds, styleTypeId, decisionTypeId, savedCitedIds, selectedPointIds]);
  useEffect(() => { setRequestExclusions([]); }, [scopeKey]);
  const [, updateChoiceState] = useState(0);
  const choicesInFlight = useRef(new Set<string>());
  const choosing = choicesInFlight.current.has(scopeKey);
  const savingChoice = {
    get current() { return choicesInFlight.current.has(scopeKey) || !!requests.read(scopeKey) || scopeHasRun(scopeKey); },
  };
  const setChoosing = (value: boolean, targetScope = scopeKey) => {
    if (value) choicesInFlight.current.add(targetScope);
    else choicesInFlight.current.delete(targetScope);
    if (mountedRef.current) updateChoiceState(n => n + 1);
  };
  const mountedRef = useRef(true);
  const activeScopeRef = useRef(scopeKey);
  // 늦게 온 목록이 방금 받은 초안을 덮지 않게 한다.
  const pendingReadRef = useRef(0);
  const [readingDraft, setReadingDraft] = useState<string>();
  const draftReadToken = useRef<object>();
  const activeCoverRef = useRef<OutputItem | null>(activeCover);
  const coverTextRef = useRef(coverText);
  const slidesDirtyRef = useRef(false);
  const slidesDraftRef = useRef<any[]>(slidesDraft);
  const portOutRef = useRef<OutputItem | null>(portOut);
  activeScopeRef.current = scopeKey;
  activeCoverRef.current = activeCover;
  coverTextRef.current = coverText;
  slidesDraftRef.current = slidesDraft;
  portOutRef.current = portOut;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      coverTimer.stop();
      resumeTimer.stop();
      slideTimer.stop();
      for (const [oid, patch] of unsavedPatches()) void api.updateOutput(oid, patch).catch(() => {});
    };
  }, []);

  const applyPendingItemsForScope = (
    curScope: string,
    items: PendingProposalItem[],
    baseSnap?: string,
    isFreshArrival = false
  ) => {
    setPendingProposals(items);
    if (proposalEditDirtyRef.current) {
      if (isFreshArrival) onNotify('고치던 초안을 그대로 두었어요. 새 초안은 대화에서 열 수 있어요.');
      return;
    }
    displayCoverDraft(curScope, latestCoverDraft(items), baseSnap, isFreshArrival);
  };

  const displayCoverDraft = (curScope: string, draft: PendingProposalItem | null, baseSnap?: string, isFreshArrival = false) => {
    if (draft?.kind === 'v3-cover-ab') {
      const latestAb = draft;
      setPendingProposal(null);
      setCoverEditParts(null);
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
          referenceCheck: Array.isArray(latestAb.data.variant_a.reference_check?.lines) ? latestAb.data.variant_a.reference_check : undefined,
          interviewNotes: latestAb.data.variant_a.interview_watchouts,
        },
        variantB: {
          style_label: latestAb.data.variant_b.style_label || 'B안 · 기준·판단 강조형',
          summary: latestAb.data.variant_b.summary || '',
          text: latestAb.data.variant_b.text,
          similarity: latestAb.data.variant_b.similarity,
          styleCheck: latestAb.data.variant_b.style_check,
          decisionChecks: latestAb.data.variant_b.decision_checks,
          referenceCheck: Array.isArray(latestAb.data.variant_b.reference_check?.lines) ? latestAb.data.variant_b.reference_check : undefined,
          interviewNotes: latestAb.data.variant_b.interview_watchouts,
        },
      });
    } else if (draft) {
      const latestCover = draft;
      setPendingAb(null);
      setAbEditingSide(null);
      setCoverEditParts(null);
      setPendingProposal(
        toPendingDraft(
          latestCover.data,
          {
            baseText: isFreshArrival && baseSnap !== undefined ? baseSnap : latestCover.data.text,
            messageId: latestCover.message_id,
            proposalId: latestCover.proposal_id,
            scopeKey: curScope,
            animate: isFreshArrival,
            agent: latestCover.agent,
            model: latestCover.model,
          },
          '자기소개서 답변'
        )
      );
    } else {
      setPendingProposal(null);
      setPendingAb(null);
      setCoverEditParts(null);
      setAbEditingSide(null);
    }
  };

  const showCoverDraft = async (proposalId: string) => {
    const findDraft = (items: PendingProposalItem[]) =>
      latestCoverDraft(items.filter(p => p.proposal_id === proposalId && p.scope_key === scopeKey));
    let item = findDraft(pendingProposals);
    if (!item) {
      // 대화는 도착했지만 목록을 읽지 못한 경우, 문항을 닫지 않고 서버에서 다시 확인한다.
      if (draftReadToken.current) return;
      const token = {};
      draftReadToken.current = token;
      const read = ++pendingReadRef.current;
      setReadingDraft(scopeKey);
      const pend = await proposalsApi.listPending(scopeKey).catch(() => null).finally(() => {
        if (draftReadToken.current === token) {
          draftReadToken.current = undefined;
          if (mountedRef.current) setReadingDraft(undefined);
        }
      });
      if (!mountedRef.current || activeScopeRef.current !== scopeKey || read !== pendingReadRef.current) return;
      if (!pend) { onNotify('초안 목록을 불러오지 못했어요. 잠시 뒤 다시 눌러 주세요.', true); return; }
      setPendingProposals(pend.items);
      setLoadedProposals({ scope: scopeKey, ok: true });
      item = findDraft(pend.items);
    }
    if (!item) { onNotify('이 초안은 더 이상 대기 중이 아니에요. 문항을 다시 열어 확인해 주세요.', true); return; }
    if (proposalId !== (pendingProposal?.proposalId || pendingAb?.proposalId)) {
      if (proposalEditDirtyRef.current) { onNotify('고치던 초안을 먼저 받거나 편집을 취소해 주세요.', true); return; }
      displayCoverDraft(scopeKey, item, coverTextRef.current);
    }
    setMobilePane('card');
    window.requestAnimationFrame(() => scrollTargetCardIntoView('draft'));
  };

  useLayoutEffect(() => {
    let alive = true;
    const curScope = scopeKey;
    const read = ++pendingReadRef.current;
    const savedAbort = getAbortedStream(curScope);
    setAbortedStream(savedAbort);
    setMessages([]);
    setPendingProposals([]);
    setLoadedProposals(undefined);
    setReadingDraft(undefined);
    draftReadToken.current = undefined;
    setPendingProposal(null);
    setCoverEditParts(null);
    setPendingAb(null);
    setAbEditingSide(null);
    setChatJumpLabel(null);
    setRightJumpTarget(null);
    chatNearBottomRef.current = true;
    rightUserScrolledRef.current = false;
    prevMsgCountRef.current = 0;
    const savedDraft = getChatDraft(curScope) || returnedChatInput.current.get(curScope);
    returnedChatInput.current.delete(curScope);
    if (savedDraft) {
      setChatInputState(savedDraft);
    } else if (savedAbort?.message && !hasShortcutModeOpts(savedAbort.opts)) {
      setChatInputState(savedAbort.message);
    } else {
      setChatInputState('');
    }
    if (Array.isArray(savedAbort?.opts?.excludeItems) && savedAbort.opts.excludeItems.length > 0) {
      setRequestExclusions(savedAbort.opts.excludeItems);
    }
    Promise.all([
      api.getChat(curScope),
      proposalsApi.listPending(curScope).catch(() => null),
    ])
      .then(([c, pend]) => {
        if (alive && activeScopeRef.current === curScope && read === pendingReadRef.current) {
          setMessages(c.messages || []);
          prevMsgCountRef.current = (c.messages || []).length;
          setLoadedProposals({ scope: curScope, ok: !!pend });
          applyPendingItemsForScope(curScope, pend?.items || [], undefined, false);
        }
      })
      .catch(() => {
        if (alive && activeScopeRef.current === curScope && read === pendingReadRef.current) {
          setLoadedProposals({ scope: curScope, ok: false });
          onNotify('대화 기록을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.', true);
        }
      });
    return () => {
      alive = false;
      const leaving = requests.read(curScope);
      if (leaving?.phase === 'streaming') leaving.compact = true;
    };
  }, [scopeKey]);

  useEffect(() => {
    const offFinish = onBgRunFinished((run) => {
      const curScope = activeScopeRef.current;
      if (run.scope_key !== curScope) return;
      if (requests.read(curScope) || settledRunIdsRef.current.has(run.run_id)) return;
      const read = ++pendingReadRef.current;
      Promise.all([
        api.getChat(curScope),
        proposalsApi.listPending(curScope).catch(() => null),
      ])
        .then(([c, pend]) => {
          if (mountedRef.current && activeScopeRef.current === curScope && !requests.read(curScope) && read === pendingReadRef.current) {
            setMessages(c.messages || []);
            prevMsgCountRef.current = (c.messages || []).length;
            setLoadedProposals({ scope: curScope, ok: !!pend });
            if (pend) applyPendingItemsForScope(curScope, pend.items || [], undefined, false);
            else onNotify('새 초안 목록을 불러오지 못했어요. 대화에서 다시 열 수 있어요.', true);
          }
        })
        .catch(() => {});
    });
    const offNav = subscribeNavigateToRun((run) => {
      if (run.target_id !== target.id || run.mode !== 'write') return;
      if (run.doc_kind === 'project' || run.doc_kind === 'career') return;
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

  // 자료나 본문을 실제로 저장한 뒤에만 미결 제안의 근거를 다시 확인한다.
  // 옛 답은 대화에 남기고, 다른 문항의 결과나 편집 중인 카드를 덮지 않는다.
  const basisKey = docTab === 'cover' && activeCover ? JSON.stringify([
    activeCover.updated_at, target.updated_at,
    sources.filter(s => (s.kind === 'credential' && includeCreds) || savedCitedIds.includes(s.id)).map(s => [s.id, s.updated_at]),
  ]) : '';
  const lastBasis = useRef({ key: basisKey, scope: scopeKey });
  useEffect(() => {
    const prev = lastBasis.current;
    if (prev.scope !== scopeKey || !basisKey || !allProposals.length) {
      lastBasis.current = { key: basisKey, scope: scopeKey };
      return;
    }
    if (prev.key === basisKey || request || proposalEditDirtyRef.current) return;
    const read = pendingReadRef.current;
    let live = true;
    void proposalsApi.listPending(scopeKey).then(({items}) => {
      if (!live || read !== pendingReadRef.current || activeScopeRef.current !== scopeKey
          || requests.read(scopeKey) || proposalEditDirtyRef.current || takingRef.current.size) return;
      lastBasis.current = { key: basisKey, scope: scopeKey };
      setPendingProposals(items);
      const activeId = pendingProposal?.proposalId || pendingAb?.proposalId;
      if (activeId && !items.some(p => p.proposal_id === activeId && !p.stale_reason)) {
        displayCoverDraft(scopeKey, null);
        onNotify('자료나 글이 바뀌어 이전 초안은 AI 대화에 남겨 뒀어요.');
      }
    }).catch(() => { /* 다시 열거나 받는 시점에도 서버가 확인한다. */ });
    return () => { live = false; };
  }, [basisKey, scopeKey, allProposals.length, !!request, coverEditParts, abEditingSide]);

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
        data: { headline: resHeadline, summary: resSummary, skills: resSkills, bullets_by_source: resBullets, excluded_source_ids: resExcludedIds },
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
    resHeadline, resSummary, resSkills, resBullets, resExcludedIds, portOut?.id, slidesDraft,
    target.id, target.linked_source_ids, numberRecheckTick]);
  const docNumberCheck = useDocNumberCheck(docNumberRequest);

  // 편집할 때만 다시 검사한다. 취소하거나 안을 바꾸는 렌더에서 옛 응답을 즉시 분리한다.
  const coverItem = pendingProposals.find(p => p.proposal_id === pendingProposal?.proposalId);
  const abItem = pendingProposals.find(p => p.proposal_id === pendingAb?.proposalId);
  const liveCover = useMemo(() => {
    if (!shownProposal || shownProposal.noPlace || shownProposal.text === coverItem?.data?.text) return null;
    return proposalNumberRequest(coverItem, { kind: 'cover', text: shownProposal.text });
  }, [coverItem, shownProposal?.noPlace, shownProposal?.text]);
  const coverCheck = useProposalNumberCheck(liveCover, !!liveCover, coverItem?.number_check);
  const coverProposalNumbers = coverCheck.report ?? null;

  const liveAb = useMemo(() => {
    if (!abEditingSide || abEditText === abItem?.data?.['variant_' + abEditingSide]?.text) return null;
    return proposalNumberRequest(abItem, { kind: 'cover', text: abEditText });
  }, [abItem, abEditingSide, abEditText]);
  const variants = abItem?.number_check?.variants;
  const abCheck = useProposalNumberCheck(liveAb, !!liveAb, abEditingSide ? variants?.[abEditingSide] : null);
  const abNumbers = {
    a: (abEditingSide === 'a' ? abCheck.report : variants?.a) ?? null,
    b: (abEditingSide === 'b' ? abCheck.report : variants?.b) ?? null,
  };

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

  // 지금 화면의 값(거울 ref)을 읽어요. 저장할 모양은 utils/coverContent.ts 한 곳이 정해요
  const coverFields = (text: string) => ({
    text,
    citedIds: citedIdsRef.current,
    includeCreds: includeCredsRef.current,
    selectedPointIds: selectedPointIdsRef.current,
    appealLevel: appealLevelRef.current,
    styleTypeId: styleTypeIdRef.current,
    decisionTypeId: decisionTypeIdRef.current,
    subtitle: subtitleRef.current,
    coverPlan: coverPlanRef.current,
  });
  const resumeFields = () => ({
    headline: resHeadlineRef.current,
    summary: resSummaryRef.current,
    skills: resSkillsRef.current,
    bullets: resBulletsRef.current,
    sourceOrder: resSourceOrderRef.current,
    excludedIds: resExcludedIdsRef.current,
    clearLead: Boolean(resumeStamp && clearedResumeLead.current === resumeStamp),
  });
  const buildCoverContentPayload = (textVal: string, extra?: Record<string, any>) =>
    coverContent(latestCoverBaseContent(activeCoverRef.current), coverFields(textVal), extra);

  const coverHeadPatch = () => ({
    ...(coverTitleDirtyRef.current ? { title: coverTitleValRef.current.trim() } : {}),
    ...(coverLimitDirtyRef.current ? { limit_chars: Number(coverLimitValRef.current) || null } : {}),
  });

  // 떠나면서 마저 내보낼 것. 다른 창과 겹친 서류는 빼고, 나머지도 판을 함께 보내 다른 창의 글을 덮지 않아요
  const unsavedPatches = (): [string, Record<string, any>][] => {
    const out: [string, Record<string, any>][] = [];
    const add = (o: OutputItem | null, patch: Record<string, any>) => {
      if (!o || docConflictRef.current?.outputId === o.id || !Object.keys(patch).length) return;
      const exp = outputUpdatedAtRef.current[o.id] || o.updated_at;
      out.push([o.id, exp ? { ...patch, expected_updated_at: exp } : patch]);
    };
    add(activeCoverRef.current, {
      ...(coverDirtyRef.current ? { content: buildCoverContentPayload(coverTextRef.current) } : {}),
      ...coverHeadPatch(),
    });
    const ro = resumeOutRef.current;
    if (resumeDirtyRef.current) add(ro, { content: resumeContent(ro?.content, resumeFields()) });
    const po = portOutRef.current;
    if (slidesDirtyRef.current) add(po, { content: { ...(po?.content || {}), theme: deckThemeRef.current, slides: slidesDraftRef.current } });
    return out;
  };

  // 화면의 글이 아직 서버에 없거나(적는 중 · 저장하는 중) 다른 창과 겹쳐 있는 서류인지
  const savingOutputsRef = useRef<Record<string, number>>({});
  const isUnsaved = (oid: string) =>
    docConflictRef.current?.outputId === oid ||
    Boolean(savingOutputsRef.current[oid]) ||
    (activeCoverRef.current?.id === oid && (coverDirtyRef.current || coverTitleDirtyRef.current || coverLimitDirtyRef.current)) ||
    // 커서가 든 칸은 새 글로 바꾸지 않으므로(위의 이력서 동기화) 그때도 판을 올리지 않아요
    (resumeOutRef.current?.id === oid && (resumeDirtyRef.current || resumeFocusedFieldRef.current !== null)) ||
    (portOutRef.current?.id === oid && slidesDirtyRef.current);

  // 서버에서 내려온 각 서류의 updated_at을 기록(미저장·충돌 중인 서류는 덮지 않음)
  useEffect(() => {
    for (const o of target.outputs || []) {
      if (!outputUpdatedAtRef.current[o.id] || !isUnsaved(o.id)) {
        const latest = outputUpdatedAtRef.current[o.id];
        if (o.updated_at && (!latest || !olderOutputVersion(o.updated_at, latest))) {
          outputUpdatedAtRef.current[o.id] = o.updated_at;
          rememberSavedOutput(o);
        }
      }
    }
  }, [target.outputs]);

  const saveOutputWithLock = async (
    oid: string,
    patch: Record<string, any> | (() => Record<string, any>),
    opts?: { forceExpectedUpdatedAt?: string; syncPlan?: boolean }
  ): Promise<OutputItem> => {
    savingOutputsRef.current[oid] = (savingOutputsRef.current[oid] || 0) + 1;
    return enqueueRecordSave(`output:${oid}`, async () => {
      const resolved = typeof patch === 'function' ? patch() : patch;
      const fallback = (target.outputs || []).find((o) => o.id === oid)?.updated_at;
      const exp = opts?.forceExpectedUpdatedAt ?? outputUpdatedAtRef.current[oid] ?? fallback;
      const body = exp ? { ...resolved, expected_updated_at: exp } : resolved;
      const saved = await api.updateOutput(oid, body);
      rememberSavedOutput(saved);
      // 다음 자동 저장이 시작되기 전에 저장된 구성만 현재 문항에 반영한다.
      if (opts?.syncPlan && activeCoverRef.current?.id === oid) {
        coverPlanRef.current = saved.content.cover_plan ?? null;
        setCoverPlan(coverPlanRef.current);
      }
      if (saved?.updated_at) {
        outputUpdatedAtRef.current[oid] = saved.updated_at;
      }
      if (docConflictRef.current?.outputId === oid) {
        docConflictRef.current = null;
        setDocConflict(null);
      }
      return saved;
    }).finally(() => {
      savingOutputsRef.current[oid] -= 1;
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
    const mine = getMyTextForConflictCopy();
    // 겹침을 알린 뒤에도 다른 창이 더 썼을 수 있어요. 그때 받아 둔 글이 아니라 지금 저장된 글을 불러와요
    const fresh = await api.getTarget(target.id).catch(() => null);
    const srv = fresh?.outputs?.find((o) => o.id === c.outputId);
    if (!mountedRef.current || docConflictRef.current?.outputId !== c.outputId) return;
    if (!fresh || !srv) {
      onNotify('저장된 글을 읽지 못했어요. 잠시 뒤 다시 눌러 주세요.', true);
      return;
    }
    if (srv.kind === 'cover' && activeCoverRef.current?.id !== srv.id) {   // 읽는 사이 다른 문항으로 옮겼어요
      docConflictRef.current = null;
      setDocConflict(null);
      await onReload().catch(() => {});
      return;
    }
    if (getMyTextForConflictCopy() !== mine) {
      onNotify('불러오는 사이에 더 적은 글이 있어 그대로 두었어요. 다른 창의 글로 바꾸려면 다시 눌러 주세요.', true);
      return;
    }
    outputUpdatedAtRef.current[srv.id] = srv.updated_at;
    docConflictRef.current = null;
    setDocConflict(null);
    if (srv.kind === 'cover') {
      const prevText = (coverTextRef.current || '').trim();
      const nextText = String(srv.content?.text || '').trim();
      rememberSavedOutput(srv);
      coverDirtyRef.current = false;
      coverTitleDirtyRef.current = false;
      coverLimitDirtyRef.current = false;
      showCover(srv, extractCompanyPoints(fresh.intel, fresh.user_research_notes || ''));
      if (prevText !== nextText && !proposalEditDirtyRef.current) {
        setPendingProposal(null);
        setCoverEditParts(null);
        setPendingAb(null);
        setAbEditingSide(null);
        setRightJumpTarget(null);
      }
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
      setDeckTheme(deckThemeRef.current = srv.content?.theme || 'editorial-paper');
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
        const seq = coverSaveSeqRef.current;
        const saved = await saveOutputWithLock(c.outputId, () => {
          const patch: Record<string, any> = {
            content: buildCoverContentPayload(coverTextRef.current),
          };
          if (coverTitleDirtyRef.current) patch.title = coverTitleValRef.current.trim();
          if (coverLimitDirtyRef.current) patch.limit_chars = Number(coverLimitValRef.current) || null;
          return patch;
        }, { forceExpectedUpdatedAt: serverTs });
        if (coverSaveSeqRef.current === seq && activeCoverRef.current?.id === c.outputId) {
          coverDirtyRef.current = false;
          coverTitleDirtyRef.current = false;
          coverLimitDirtyRef.current = false;
          showCover(saved);
        }
      } else if (c.kind === 'resume') {
        const ro = resumeOutRef.current;
        await saveOutputWithLock(
          c.outputId,
          {
            content: resumeContent(ro?.content, resumeFields()),
          },
          { forceExpectedUpdatedAt: serverTs }
        );
        resumeDirtyRef.current = false;
        resumeDirtyFieldsRef.current.clear();
      } else if (c.kind === 'portfolio') {
        const po = portOutRef.current;
        await saveOutputWithLock(
          c.outputId,
          { content: { ...(po?.content || {}), theme: deckThemeRef.current, slides: slidesDraftRef.current } },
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
    if (choicesInFlight.current.has(scopeKey)) {
      onNotify('방금 고른 내용을 저장하고 있어요. 잠시 뒤 다시 눌러 주세요.');
      return;
    }
    setCitedIds(nextIds);
    setIncludeCreds(nextIncCreds);
    setSelectedPointIds(nextPointIds);
    setAppealLevel(nextAppeal);
    citedIdsRef.current = nextIds;
    includeCredsRef.current = nextIncCreds;
    selectedPointIdsRef.current = nextPointIds;
    appealLevelRef.current = nextAppeal;
    if (!activeCover) return;
    const seq = coverSaveSeqRef.current;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, () => ({
        content: buildCoverContentPayload(coverTextRef.current, {
          cited_source_ids: nextIds,
          include_credentials: nextIncCreds,
          selected_point_ids: nextPointIds,
          points_initialized: true,
          appeal_level: nextAppeal,
        }),
      }));
      if (coverSaveSeqRef.current === seq) {
        coverDirtyRef.current = false;
        setSaveState('saved');
      }
      await onReload();
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, '자소서 설정을 저장하지 못했어요.', false, activeCover.id);
    }
  };

  // 1 · 2단계에서 맞춘 경험과 회사 포인트를 처음 한 번 담아 둔다. 글을 쓰기 시작했거나 한 번이라도 고른 문항은 건드리지 않는다.
  const autoFilled = useRef(new Set<string>());
  useEffect(() => {
    if (!isCover || !activeCover || loadedCoverId !== activeCover.id || researchLocked || writingBusy || choosing || Boolean(savingOutputsRef.current[activeCover.id]) || docConflict || serverDown) return;
    if (autoFilled.current.has(activeCover.id) || coverText.trim() || activeCover.title !== coverTitle) return;
    const start = startingMaterials(target, activeCover, coverLinkedSources);
    if (!start) return;
    autoFilled.current.add(activeCover.id);
    void saveCoverCitation(start.sourceIds, includeCredsRef.current, start.pointIds);
  }, [isCover, activeCover, loadedCoverId, researchLocked, writingBusy, choosing, docConflict, serverDown, coverText, coverTitle, coverLinkedSources, target]);

  // 문항마다 고르는 것(글의 유형 · 겉모양 · 소제목)은 고르는 즉시 저장해요
  const saveCoverChoice = async (extra: Record<string, any>, failed: string) => {
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, () => ({ content: buildCoverContentPayload(coverTextRef.current, extra) }));
      setSaveState('saved');
      await onReload();
    } catch (e) {
      coverDirtyRef.current = true;
      markSaveFailed(e, failed, false, activeCover.id);
    }
  };

  // 유형과 강도를 고르는 화면은 없앴다. 예전에 고른 값이 보이지 않는 채로 초안을 바꾸지 않게 한 번에 푼다
  const clearOldSettings = async () => {
    if (choicesInFlight.current.has(scopeKey)) {
      onNotify('방금 고른 내용을 저장하고 있어요. 잠시 뒤 다시 눌러 주세요.');
      return;
    }
    setStyleTypeId(styleTypeIdRef.current = '');
    setDecisionTypeId(decisionTypeIdRef.current = '');
    setAppealLevel(appealLevelRef.current = 50);
    await saveCoverChoice({ style_type_id: '', decision_type_id: '', appeal_level: 50 }, '예전 설정을 풀지 못했어요.');
  };

  const handleSubtitleToggle = async () => {
    if (choicesInFlight.current.has(scopeKey)) {
      onNotify('방금 고른 내용을 저장하고 있어요. 잠시 뒤 다시 눌러 주세요.');
      return;
    }
    const next = !subtitleRef.current;
    setSubtitle(next);
    subtitleRef.current = next;
    await saveCoverChoice({ subtitle: next }, '소제목 설정을 저장하지 못했어요.');
  };

  const handleOpenNumberSource = (sourceTitle: string, shownNumber?: string, sourceId?: string) => {
    const title = (sourceId && sources.find((s) => s.id === sourceId)?.title) || sourceTitle || '당시 사용한 경험';
    setQuickCheckSource({ title, shownNumber, sourceId });
  };

  const quickCheckMatchedSource = useMemo(() => {
    if (!quickCheckSource) return null;
    const matches = sources.filter((s) => quickCheckSource.sourceId
      ? s.id === quickCheckSource.sourceId : s.title === quickCheckSource.title);
    const raw = matches.length === 1 ? matches[0] : null;
    if (!raw) return null;
    return newerSource(raw, localSourceOverrides[raw.id]);
  }, [quickCheckSource, sources, localSourceOverrides]);

  const handleSaveManualPlan = async (nextPlan: CoverPlanData, opening?: string, keepReview = false) => {
    const withTs: CoverPlanData = { ...nextPlan, updated_at: new Date().toISOString() };
    if (!activeCover) return;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, () => {
        if (activeCoverRef.current?.id !== activeCover.id) throw new Error('문항이 바뀌어 구성을 저장하지 않았어요.');
        return {
          content: buildCoverContentPayload(coverTextRef.current, { cover_plan: withTs,
            ...(opening === undefined ? {} : {reference_opening: opening}) }),
          // 답만 저장해도 바뀐 문항과 참고 글을 함께 확인한 것으로 처리하지 않는다.
          ...(keepReview ? {} : {reviewed_reference: latestCoverBaseContent(activeCoverRef.current)?.reference_pick || ''}),
        };
      }, { syncPlan: true });
      if (activeScopeRef.current !== scopeKey) return;
      setClearedPlanUndo(null);
      setSaveState('saved');
      await onReload();
      onNotify('이 문항의 구성을 저장했어요.');
    } catch (e) {
      if (activeScopeRef.current === scopeKey) markSaveFailed(e, '구성을 저장하지 못했어요.', false, activeCover.id);
      throw e;
    }
  };

  const handleClearPlan = async () => {
    if (!activeCover) return;
    const prevPlan = coverPlanRef.current;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(activeCover.id, () => {
        if (activeCoverRef.current?.id !== activeCover.id) throw new Error('문항이 바뀌어 구성을 유지했어요.');
        const nextContent: Record<string, any> = buildCoverContentPayload(coverTextRef.current);
        delete nextContent.cover_plan;
        return { content: nextContent };
      }, { syncPlan: true });
      if (activeScopeRef.current !== scopeKey) return;
      setSaveState('saved');
      if (prevPlan) {
        setClearedPlanUndo({ outputId: activeCover.id, plan: prevPlan });
      }
      await onReload();
      onNotify('이 문항의 구성을 지웠어요.');
    } catch (e) {
      if (activeScopeRef.current === scopeKey) markSaveFailed(e, '구성을 지우지 못했어요.', false, activeCover.id);
      throw e;
    }
  };

  const handleUndoClearPlan = async () => {
    if (!activeCover || !clearedPlanUndo || clearedPlanUndo.outputId !== activeCover.id) return;
    const restored = clearedPlanUndo.plan;
    await handleSaveManualPlan(restored);
    setClearedPlanUndo(null);
    onNotify('방금 지운 구성을 되돌렸어요.');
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

  // 초안을 받지 못했을 때. 다른 창이 먼저 바꾼 글이면 어느 쪽을 남길지 고르게 하고, 초안 카드는 남겨 둬요
  const draftNotTaken = (e: any, fallback: string, oid: string) => {
    if (e instanceof ConflictError) markSaveFailed(e, fallback, false, oid);
    else onNotify(e?.message || fallback, true);
  };

  const cardGuard = (out: OutputItem | null): AcceptGuard | undefined =>
    out
      ? {
          prepare: prepareDocumentAction,
          version: () => outputUpdatedAtRef.current[out.id],
          onConflict: (e) => draftNotTaken(e, '', out.id),
        }
      : undefined;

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

  // 받은 뒤 저장된 문항을 통째로 보여요. 계획이나 고른 문장은 서버가 지금 글에 끼우므로 다른 창이 고친 것도 함께 와요.
  // 그사이 새로 적은 글이 있으면 판을 올리지 않아, 다음 저장이 덮지 않고 어느 글을 남길지 물어요
  const showAccepted = (oid: string, saved: any) => {
    if (!saved?.updated_at || activeCoverRef.current?.id !== oid || hasPendingWrite()) return;
    const prevText = (coverTextRef.current || '').trim();
    const nextText = String(saved.content?.text || '').trim();
    rememberSavedOutput(saved as OutputItem);
    syncOutputUpdatedAtFromResult(oid, saved);
    showCover(saved as OutputItem);
    if (prevText !== nextText) {
      setPendingProposal(null);
      setCoverEditParts(null);
      setPendingAb(null);
      setAbEditingSide(null);
      setRightJumpTarget(null);
    }
  };

  // 답이 늦게 와 그사이 다른 문항으로 옮겼으면, 그 문항의 대화를 앞 문항의 것으로 바꾸지 않아요
  const showChat = (chat?: { messages?: ChatMessage[] } | null) => {
    if (chat?.messages && mountedRef.current && activeScopeRef.current === scopeKey) setMessages(chat.messages);
  };

  const handleChooseCompare = (slot: 'a' | 'b', editedText?: string) => takeOnce(pendingCompareProposal?.proposal_id, async () => {
    if (!pendingCompareProposal || !activeCover || !(await prepareDocumentAction())) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: pendingCompareProposal.scope_key || scopeKey,
        message_id: pendingCompareProposal.message_id,
        proposal_id: pendingCompareProposal.proposal_id,
        action: editedText !== undefined ? 'edit' : 'accept',
        choice: slot,
        ...(editedText !== undefined ? { edited_data: { text: editedText } } : {}),
        expected_updated_at: outputUpdatedAtRef.current[activeCover.id],
      });
      showAccepted(activeCover.id, res.result?.output);
      showChat(res.chat);
      setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingCompareProposal.proposal_id));
      return async () => {
        await onReload().catch(() => {});
        onNotify('고른 초안을 본문에 저장했어요.');
      };
    } catch (e: any) {
      draftNotTaken(e, '견주기 초안을 저장하지 못했어요.', activeCover.id);
    }
  });

  const handleDiscardCompare = async () => {
    if (!pendingCompareProposal) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: pendingCompareProposal.scope_key || scopeKey,
        message_id: pendingCompareProposal.message_id,
        proposal_id: pendingCompareProposal.proposal_id,
        action: 'discard',
      });
      showChat(res.chat);
      setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingCompareProposal.proposal_id));
      onNotify('견주기 초안을 버렸어요.');
    } catch (e: any) {
      onNotify(e?.message || '견주기 초안을 버리지 못했어요.', true);
    }
  };

  // 받지 못했으면 false 를 돌려줘 고치던 계획과 적은 답이 카드에 남게 해요
  const handleDecidePlanProposal = async (action: 'accept' | 'edit' | 'discard', edited?: CoverPlanData, writeNext = false) => {
    const followUp = writeNext && action !== 'discard' ? requests.begin(scopeKey, '구성 저장 중') : undefined;
    if (writeNext && !followUp) return false;
    try {
      return await takeOnce(pendingPlanProposal?.proposal_id, async () => {
        if (!pendingPlanProposal || !activeCover) return;
        if (action !== 'discard' && !(await prepareDocumentAction())) return;
        try {
          const res = await proposalsApi.decide({
            scope_key: pendingPlanProposal.scope_key || scopeKey,
            message_id: pendingPlanProposal.message_id,
            proposal_id: pendingPlanProposal.proposal_id,
            action,
            ...(action === 'edit' && edited ? { edited_data: edited } : {}),
          });
          showChat(res.chat);
          if (activeScopeRef.current === scopeKey) {
            setPendingProposals(prev => afterPlanDecision(prev, pendingPlanProposal, action !== 'discard'));
            setChatJumpLabel(null);
            setRightJumpTarget(null);
          }
          if (action !== 'discard') showAccepted(activeCover.id, res.result);
          return async () => {
            if (action !== 'discard') await onReload().catch(() => {});
            if (writeNext && action !== 'discard' && mountedRef.current && activeScopeRef.current === scopeKey) {
              const saved = res.result as OutputItem;
              if (saved?.id !== activeCover.id || !saved.content?.cover_plan ||
                  saved.updated_at !== outputUpdatedAtRef.current[activeCover.id] || saved.content.plan_needs_review ||
                  (saved.content.reference_pick || '') !== (activeCover.content?.reference_pick || '')) {
                onNotify('구성은 받았어요. 문항이 달라져 새 초안 요청은 멈췄어요.', true);
                return;
              }
              const [msg, opts] = coverDraftRequest({ hasReference: Boolean(saved.content.reference_pick) });
              if (followUp) requests.finish(followUp);
              await requestLatest.current(msg, { ...opts, writeNew: true, coverPlanOverride: saved.content.cover_plan });
              return;
            }
            onNotify(action === 'discard' ? '제안받은 구성을 버렸어요.'
              : action === 'edit' ? '고친 구성을 저장했어요.' : '구성을 저장했어요. 이제 이대로 초안을 써 보세요.');
          };
        } catch (e: any) {
          onNotify(e?.message || '제안받은 구성을 처리하지 못했어요.', true);
        }
      });
    } finally {
      if (followUp) requests.finish(followUp);
    }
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

  // 제목을 고쳐도 경험과 회사 자료를 임의로 고르지 않는다.
  const saveCoverTitleNow = async (silent = false): Promise<boolean> => {
    const cov = activeCoverRef.current;
    if (!cov) return true;
    const trimmed = coverTitleValRef.current.trim();
    if (!coverTitleDirtyRef.current && trimmed === (cov.title || '')) return true;
    const patch: Record<string, any> = { title: trimmed };
    if (docConflictRef.current?.outputId === cov.id) return false;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, patch, { syncPlan: true });
      if (activeCoverRef.current?.id !== cov.id) return false;
      // 저장하는 동안 더 친 글이 있으면 '고침'을 남겨 다음 차례에 저장해요
      if (coverTitleValRef.current.trim() === trimmed) coverTitleDirtyRef.current = false;
      if (!coverDirtyRef.current && !coverLimitDirtyRef.current) setSaveState('saved');
      await onReload();
      return true;
    } catch (e) {
      coverTitleDirtyRef.current = true;
      markSaveFailed(e, '문항 제목을 저장하지 못했어요.', silent, cov.id);
      return false;
    }
  };

  // 문항을 붙여 넣을 때만 제목과 공고의 상한·기준을 한 판으로 저장한다.
  // 다른 문항으로 이동하거나 그사이 직접 고친 값은 오래된 응답으로 돌리지 않는다.
  const limitSaveSeq = useRef(0);
  const handleCoverCountRuleChange = async (nextRule: CoverCountRule, nextLimit?: number, pastedTitle?: string) => {
    const cov = activeCoverRef.current;
    if (!cov || docConflictRef.current?.outputId === cov.id) return;
    const seq = ++limitSaveSeq.current;
    const same = () => seq === limitSaveSeq.current && activeCoverRef.current?.id === cov.id;
    const patch: Record<string, unknown> = { count_rule: nextRule };
    const next = nextLimit ? String(nextLimit) : '';
    const previous = coverLimitValRef.current;
    const previousDirty = coverLimitDirtyRef.current;
    if (nextLimit !== undefined) {
      patch.limit_chars = nextLimit || null;
      setCoverLimit(next);
      coverLimitValRef.current = next;
      coverLimitDirtyRef.current = true;
    }
    if (pastedTitle !== undefined) patch.title = pastedTitle.trim();
    setCoverCountRule(nextRule);
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(cov.id, patch);
    } catch (e) {
      if (!same()) return;
      if (nextLimit !== undefined && coverLimitValRef.current === next) {
        setCoverLimit(previous);
        coverLimitValRef.current = previous;
        coverLimitDirtyRef.current = previousDirty;
      }
      setCoverCountRule(coverCountRule);
      markSaveFailed(e, '분량 기준을 저장하지 못했어요.', false, cov.id);
      return;
    }
    if (!same()) return;
    if (pastedTitle === coverTitleValRef.current) coverTitleDirtyRef.current = false;
    if (nextLimit !== undefined && coverLimitValRef.current === next) coverLimitDirtyRef.current = false;
    if (!coverDirtyRef.current && !coverTitleDirtyRef.current && !coverLimitDirtyRef.current) setSaveState('saved');
    await onReload().catch(() => onNotify('분량 조건을 저장했어요. 문항 목록은 다시 열어 확인해 주세요.', true));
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
      if ((Number(coverLimitValRef.current) || null) === num) coverLimitDirtyRef.current = false;
      if (!coverDirtyRef.current && !coverTitleDirtyRef.current) setSaveState('saved');
      await onReload();
      return true;
    } catch (e) {
      coverLimitDirtyRef.current = true;
      markSaveFailed(e, '글자 수 상한를 저장하지 못했어요.', silent, cov.id);
      return false;
    }
  };

  // 칸을 떠나지 않아도 치다 멈추면 저장해요(커서를 둔 채 프로그램을 끄면 글이 사라지던 것). 칸의 글은 다시 넣지 않아요
  useEffect(() => {
    if (!coverTitleDirtyRef.current) return;
    const timer = window.setTimeout(() => void saveCoverTitleNow(true), AUTOSAVE_PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [coverTitle]);
  useEffect(() => {
    if (!coverLimitDirtyRef.current) return;
    const timer = window.setTimeout(() => void saveCoverLimitNow(true), AUTOSAVE_PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [coverLimit]);

  const flushCoverSave = async (overrideText?: string, opts?: { silent?: boolean }): Promise<boolean> => {
    const cov = activeCoverRef.current;
    if (!cov) return true;
    coverTimer.stop();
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
      await saveOutputWithLock(cov.id, () => ({
        content: buildCoverContentPayload(textToSave),
      }));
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
    const cid = activeCover?.id;
    if (cid && docConflictRef.current?.outputId === cid) {
      coverTimer.stop();
      return;
    }
    setSaveState('saving');
    setSaveErrorHint('');
    coverTimer.start(async () => {
      if (!cid || !coverDirtyRef.current) return;
      if (docConflictRef.current?.outputId === cid) return;
      try {
        await saveOutputWithLock(cid, () => ({
          content: buildCoverContentPayload(coverTextRef.current),
        }));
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

  // 받는 답을 기다리는 사이: 같은 초안을 두 번 받지 않고(다른 초안은 차례를 기다린다), Esc 로 거두지 않고,
  // 떠나면 답이 온 뒤에 옮긴다. 저장되는 글을 버릴지 묻지 않게.
  // take 는 받은 것을 화면에 놓은 뒤 남은 일(다시 읽기 · 알리기)을 돌려준다. 그 일까지 기다리게 하지 않는다. 받지 못했으면 false.
  const takingRef = useRef(new Set<string>());
  const takeOnce = async (id: string | undefined, take: () => Promise<(() => Promise<void>) | void>): Promise<boolean> => {
    const key = id || scopeKey;
    if (takingRef.current.has(key)) return false;
    takingRef.current.add(key);
    let after: (() => Promise<void>) | void;
    try {
      after = await enqueueRecordSave(`take:${scopeKey}`, async () => {
        const rest = await take();
        await new Promise((r) => setTimeout(r, 0)); // 받은 카드가 화면에서 치워진 뒤에 떠나게
        return rest;
      });
    } finally {
      takingRef.current.delete(key);
    }
    await after?.();
    return Boolean(after);
  };

  const cancelCoverOrAbEditing = () => {
    if (takingRef.current.has(pendingProposal?.proposalId || pendingAb?.proposalId || scopeKey)) return;
    if (proposalEditDirtyRef.current) {
      if (!window.confirm('고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setCoverEditParts(null);
    setAbEditingSide(null);
  };

  // Esc로 고쳐서 받기 편집 취소 (고친 내용이 있을 때만 확인)
  useEffect(() => {
    if (!coverEditParts && !abEditingSide) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) {
        e.preventDefault();
        cancelCoverOrAbEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [coverEditParts, abEditingSide]);

  const discardPrevious = (item: PendingProposalItem) => void takeOnce(item.proposal_id, async () => {
    if (!item.stale_reason || item.scope_key !== scopeKey || activeScopeRef.current !== scopeKey) return;
    try {
      const res = await proposalsApi.decide({
        scope_key: scopeKey, message_id: item.message_id, proposal_id: item.proposal_id, action: 'discard',
      });
      showChat(res.chat);
      if (activeScopeRef.current === scopeKey) {
        setPendingProposals(rows => rows.filter(row => row.proposal_id !== item.proposal_id));
      }
    } catch (e) { onNotify(e instanceof Error ? e.message : '지난 제안을 버리지 못했어요.', true); }
  });

  const cannotMergePlan = (changes?: number[]) => {
    if (!changes?.length || !planFromChat.current?.hasEdits()) return false;
    openInspector('brief');
    onNotify('작성 중인 구성이 남아 있어요. 먼저 확인하거나, 초안에서 함께 받을 항목을 끄고 본문만 받아 주세요.', true);
    return true;
  };

  const acceptProposal = (changes?: number[]) => takeOnce(pendingProposal?.proposalId, async () => {
    if (!pendingProposal || !activeCover) return;
    // 방금 친 글까지 저장한 뒤에 받아요: 고른 문장만 바꾼 초안은 서버가 저장된 글에 끼우고, 되돌리기도 저장된 글로 해요
    if (!(await prepareDocumentAction()) || cannotMergePlan(changes)) return;
    const nextText = shownProposal?.text ?? pendingProposal.text;
    try {
      if (pendingProposal.proposalId && pendingProposal.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingProposal.scopeKey || scopeKey,
          message_id: pendingProposal.messageId,
          proposal_id: pendingProposal.proposalId,
          action: 'accept',
          ...(changes?.length ? { plan_changes: changes } : {}),
          expected_updated_at: outputUpdatedAtRef.current[activeCover.id],
        });
        showAccepted(activeCover.id, res.result);
        showChat(res.chat);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
        if (activeScopeRef.current === scopeKey) {
          setPendingProposal(null);
          setCoverEditParts(null);
          setChatJumpLabel(null);
          setRightJumpTarget(null);
        }
      } else {
        setCoverText(nextText);
        setPendingProposal(null);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await flushCoverSave(nextText);
      }
      return async () => {
        await onReload().catch(() => {});
        onNotify(changes?.length ? '본문과 이번 문항 구성을 함께 저장했어요.' : 'AI 초안을 본문에 저장했어요.');
      };
    } catch (e: any) {
      draftNotTaken(e, '초안을 저장하지 못했어요.', activeCover.id);
    }
  });

  const acceptEditedProposal = (changes?: number[]) => takeOnce(pendingProposal?.proposalId, async () => {
    if (!pendingProposal || !shownProposal || !coverEditParts || !activeCover || !(await prepareDocumentAction()) || cannotMergePlan(changes)) return;
    const nextText = shownProposal.text;
    try {
      if (pendingProposal.proposalId && pendingProposal.messageId) {
        const res = await proposalsApi.decide({
          scope_key: pendingProposal.scopeKey || scopeKey,
          message_id: pendingProposal.messageId,
          proposal_id: pendingProposal.proposalId,
          action: 'edit',
          ...(changes?.length ? { plan_changes: changes } : {}),
          edited_data: pendingProposal.edits ? { sentences: coverEditParts } : { text: nextText },
          expected_updated_at: outputUpdatedAtRef.current[activeCover.id],
        });
        showAccepted(activeCover.id, res.result);
        showChat(res.chat);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
        if (activeScopeRef.current === scopeKey) {
          setPendingProposal(null);
          setCoverEditParts(null);
          setChatJumpLabel(null);
          setRightJumpTarget(null);
        }
      } else {
        setCoverText(nextText);
        setPendingProposal(null);
        setCoverEditParts(null);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
        await flushCoverSave(nextText);
      }
      return async () => {
        await onReload().catch(() => {});
        onNotify(changes?.length ? '고친 본문과 이번 문항 구성을 함께 저장했어요.' : '고친 대로 본문에 저장했어요.');
      };
    } catch (e: any) {
      draftNotTaken(e, '고친 초안을 저장하지 못했어요.', activeCover.id);
    }
  });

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
        showChat(res.chat);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingProposal.proposalId));
      }
      if (activeScopeRef.current === scopeKey) {
        setPendingProposal(null);
        setCoverEditParts(null);
        setChatJumpLabel(null);
        setRightJumpTarget(null);
      }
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
    resumeTimer.stop();
    if (docConflictRef.current?.outputId === ro.id) return false;
    const mySeq = ++resumeSaveSeqRef.current;
    if (patch.lead_source_id === '') clearedResumeLead.current = ro.id + ':' + ro.updated_at;
    const nextContent = resumeContent(ro.content, resumeFields(), patch);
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
    if (resumeOutRef.current && docConflictRef.current?.outputId === resumeOutRef.current.id) {
      resumeTimer.stop();
      return;
    }
    setSaveState('saving');
    setSaveErrorHint('');
    resumeTimer.start(() => {
      if (resumeDirtyRef.current) {
        void saveResumeContent({}, { silent: false });
      }
    }, 700);
  };

  // === 포트폴리오 슬라이드 디바운스 저장 (한글 IME 안전!) ===
  const flushSlidesSave = async (opts?: { silent?: boolean }): Promise<boolean> => {
    const po = portOutRef.current;
    if (!po || !slidesDirtyRef.current) return true;
    slideTimer.stop();
    if (docConflictRef.current?.outputId === po.id) return false;
    const mySeq = ++slidesSaveSeqRef.current;
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      await saveOutputWithLock(po.id, { content: { ...(po.content || {}), theme: deckThemeRef.current, slides: slidesDraftRef.current } });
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
    slidesDirtyRef.current = true;
    slidesSaveSeqRef.current += 1;
    if (docConflictRef.current?.outputId === portOutRef.current.id) {
      slideTimer.stop();
      return;
    }
    setSaveState('saving');
    setSaveErrorHint('');
    if (immediate) {
      void flushSlidesSave();
    } else {
      slideTimer.start(() => void flushSlidesSave(), 650);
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
    if (!mountedRef.current || scopeKey !== activeScopeRef.current) return false;
    const saved = !docConflictRef.current && await flushAllWriteSaves(true);
    if (!mountedRef.current || scopeKey !== activeScopeRef.current) return false;
    if (docConflictRef.current) {
      const where = docConflictRef.current.outputId === activeOutput?.id ? '' : `${{ cover: '자소서', resume: '맞춤 이력서', portfolio: '포트폴리오', career: '경력기술서', project: '프로젝트 정리' }[docConflictRef.current.kind]}에 `;
      onNotify(`${where}다른 창과 겹친 글이 있어요. ${where ? '그 서류를 열어 ' : ''}어느 글을 남길지 먼저 골라 주세요.`, true);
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
    return registerSaveGuard(`chat-draft:${scopeKey}`, {
      keptOnMove: true,
      place: '서류 대화 입력칸',
      isDirty: () => Boolean(chatInputRefVal.current.trim()) && requests.read(scopeKey)?.phase !== 'streaming',
    });
  }, [scopeKey]);

  useEffect(() => {
    return registerSaveGuard(`target-write:${target.id}`, {
      isDirty: hasPendingWrite,
      isFailed: () => saveStateRef.current === 'failed' && !docConflictRef.current,
      isConflicted: () => Boolean(docConflictRef.current),
      hasProposalEdit: () => proposalEditDirtyRef.current,
      isStreaming: () => requests.read(activeScopeRef.current)?.phase === 'streaming',
      flushNow: () => flushAllWriteSaves(true),
      flushKeepalive: () => {
        for (const [oid, patch] of unsavedPatches()) keepalivePut(`/outputs/${encodeURIComponent(oid)}`, patch);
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
      title: '',
      subtitle: '',
      tags: [],
      bullets: [],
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
        (scope === 'resume'
          ? '이력서의 경험 설명과 역량을 연결한 경험에서 다시 채울까요? 직접 쓴 제목과 요약, 대표 경험과 제외한 항목은 유지돼요.'
          : '포트폴리오를 연결한 경험으로 다시 만들까요? 직접 편집하거나 가져온 슬라이드도 교체돼요.') +
        `\n${otherLabel}는 바뀌지 않아요. 지금 내용은 한 번 되돌릴 수 있어요.`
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

  const chooseAbVariant = (choice: 'a' | 'b', editedText?: string) => takeOnce(pendingAb?.proposalId, async () => {
    if (!pendingAb || !activeCover || !(await prepareDocumentAction())) return;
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
          expected_updated_at: outputUpdatedAtRef.current[activeCover.id],
        });
        showAccepted(activeCover.id, res.result);
        showChat(res.chat);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingAb.proposalId));
        if (activeScopeRef.current === scopeKey) {
          setPendingAb(null);
          setAbEditingSide(null);
        }
      } else {
        setCoverText(finalText);
        setPendingAb(null);
        setAbEditingSide(null);
        await flushCoverSave(finalText);
      }
    } catch (e: any) {
      draftNotTaken(e, 'A/B 초안을 저장하지 못했어요.', activeCover.id);
      return;
    }
    return async () => {
      await onReload().catch(() => {});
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
      } catch {
        // ignore
      }
      onNotify(
        editedText !== undefined
          ? `${choice.toUpperCase()}안을 고친 대로 저장했어요.`
          : `${choice.toUpperCase()}안(${chosen.style_label})을 저장하고 내 문체 선호에 기록했어요.`
      );
    };
  });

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
        showChat(res.chat);
        setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pendingAb.proposalId));
      }
      if (activeScopeRef.current === scopeKey) {
        setPendingAb(null);
        setAbEditingSide(null);
      }
      onNotify('A/B 초안을 버렸어요.');
    } catch (e: any) {
      onNotify(e?.message || 'A/B 초안을 버리지 못했어요.', true);
    }
  };

  const sendAI: SendAI = async (overrideMsg, opts, retry) => {
    const msg = (overrideMsg !== undefined ? overrideMsg : chatInputRefVal.current).trim();
    if (!msg || !activeOutput || savingChoice.current) return false;
    const reqScope = scopeKey;
    const work = requests.begin(reqScope, opts?.readerReview ? '첫인상 확인 준비 중'
      : opts?.planMode ? '구성 요청 준비 중'
      : opts?.compareMode || opts?.abMode ? '비교 요청 준비 중'
      : '보낼 자료 준비 중');
    if (!work) return false;
    const isStale = () => !mountedRef.current || !requests.owns(work);
    const isCurrent = () => !isStale() && activeScopeRef.current === reqScope;
    let readingResult = false;
    const reqOutputId = activeOutput.id;
    const initialExclusions = requestItemsForSend(requestExclusions, opts);
    if (opts?.excludeItems !== undefined) setRequestExclusions(opts.excludeItems);
    const activeOpts = hasActiveSendOpts(opts) ? opts : undefined;
    const hasModeOpts = hasShortcutModeOpts(opts);
    try {
      if (!(await prepareDocumentAction()) || !isCurrent() || scopeHasRun(reqScope)) {
        return false;
      }
      if (researchLocked && !opts?.readerReview) {
        onNotify('1단계 기업조사가 먼저 끝나야 회사에 꼭 맞는 초안을 쓸 수 있어요.', true);
        return false;
      }
      if (docTab === 'cover' && overrideMsg === undefined && !retry && planFromChat.current) {
        if (!(await planFromChat.current.saveForChat()) || !isCurrent()) return false;
      }
      shortcutReview.settle(null);
      // 저장을 마친 뒤 그 판과 선택을 함께 보낸다. 다른 창에서 뺀 경험은 다시 보낼 수 없다.
      const coverChoices = () => ({
        cited_source_ids: citedIdsRef.current,
        include_credentials: includeCredsRef.current,
        selected_point_ids: selectedPointIdsRef.current,
        appeal_level: appealLevelRef.current,
        style_type_id: styleTypeIdRef.current,
        decision_type_id: decisionTypeIdRef.current,
        subtitle: subtitleRef.current,
        cover_plan: opts?.coverPlanOverride ?? coverPlanRef.current,
      });
      const chosen = docTab === 'cover' ? coverChoices() : null;
      const payload: StreamPayload = {
        mode: 'write',
        scope_key: reqScope,
        target_id: target.id,
        output_id: reqOutputId,
        output_version: outputUpdatedAtRef.current[reqOutputId] || activeOutput.updated_at,
        target_version: target.updated_at,
        message: msg,
        agent: agentId,
        exclude_items: initialExclusions,
        ...(opts?.readerReview ? { reader_review: true } : {}),
        ...(opts?.fastTrack ? { fast_track: true } : {}),
        ...(!opts?.readerReview && chosen
          ? {
              ...chosen,
              ab_mode: Boolean(opts?.abMode),
              plan_mode: Boolean(opts?.planMode),
              compare_mode: Boolean(opts?.compareMode),
              ...(opts?.writeNew ? { write_new: true } : {}),
              ...(opts?.rewriteSentences ? { rewrite_sentences: opts.rewriteSentences } : {}),
              ...(opts?.rewriteAt ? { rewrite_at: opts.rewriteAt } : {}),
            }
          : {}),
      };
      // 자료를 고르는 창은 띄우지 않는다. 바깥으로 보내는 승인은 작업마다 한 번 streamAI 가 받는다.
      const usesDocRef =
        (docTab === 'resume' || docTab === 'portfolio') &&
        typeof activeOutput.content.document_format === 'string' &&
        activeOutput.content.document_format.startsWith('docref:');
      const usesCoverReference = docTab === 'cover' && Boolean(latestCoverBaseContent(activeOutput)?.reference_pick);
      const usesReference = usesCoverReference || usesDocRef;
      let fits: boolean;
      try {
        fits = await prepareSilentPayload(payload, usesReference);
      } catch (e) {
        if (isCurrent()) onNotify(e instanceof Error && e.message ? e.message : '보낼 자료를 확인하지 못했어요. 다시 부탁해 주세요.', true);
        return false;
      }
      if (!isCurrent() || scopeHasRun(reqScope)) return false;
      if (!fits) {
        requests.finish(work);
        offerTrim(payload, msg, opts, retry);
        return false;
      }
      const effectiveAbortOpts: SendOpts | undefined = hasActiveSendOpts({
        ...(activeOpts || {}),
        ...(payload.exclude_items?.length ? { excludeItems: payload.exclude_items } : {}),
      })
        ? { ...(activeOpts || {}), ...(payload.exclude_items?.length ? { excludeItems: payload.exclude_items } : {}) }
        : undefined;
      let sent = true;
      const baseSnapshot = coverText;
      const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      rightUserScrolledRef.current = false;
      setRightJumpTarget(null);
      clearAbortedStream(reqScope);
      setAbortedStream(null);
      setRequestExclusions([]);
      const label=payload.plan_mode?'구성 정리 중':payload.reader_review?'첫인상 확인 중':
        payload.ab_mode?'두 초안 작성 중':payload.compare_mode?'초안 비교 중':payload.rewrite_sentences?.length?'문장 다듬는 중':
        overrideMsg===undefined?'답변 준비 중':docTab==='cover'?'자기소개서 작성 중':docTab==='resume'?'이력서 작성 중':'포트폴리오 작성 중';
      if (overrideMsg !== undefined && !payload.reader_review) setMobilePane('card');
      requests.update(work, {
        phase: 'streaming', label, compact: overrideMsg === undefined,
        reference: usesDocRef
          ? !payload.reader_review && !payload.exclude_items?.includes('example_form')
          : Boolean(usesCoverReference &&
            !payload.plan_mode && !payload.reader_review && !payload.rewrite_sentences?.length &&
            !payload.exclude_items?.includes('draft_instructions') && !payload.exclude_items?.includes('reference_flow')),
        startedAt: Date.now(),
        optimistic: { id: tempUserMsgId, role: 'user', text: msg },
      });

      await streamAI(
        payload,
        {
          onApprovalWait: (waiting) => {
            requests.update(work, { approvalWaiting: waiting, ...(!waiting ? { startedAt: Date.now() } : {}) });
          },
          onMeta: (meta) => {
            requests.update(work, { runId: meta.run_id, lastRunSec: meta.last_seconds ?? null });
            // 승인 전에 방을 떠나도 입력은 남는다. 버튼으로 부탁했을 때도 입력은 그대로 둔다.
            if (meta.run_id && isCurrent() && overrideMsg === undefined) setChatInput(cur => draftAfterSend(cur, msg));
          },
          onDelta: (chunk) => {
            requests.update(work, { statusNote: '', draft: work.draft + chunk });
          },
          onStatus: (statusNote) => requests.update(work, { statusNote }),
          onReset: () => requests.update(work, { draft: '' }),
          onDone: async (res) => {
            if (!isCurrent()) {
              requests.finish(work);
              return;
            }
            if (res.run_id) markRunSettled(res.run_id);
            const read = ++pendingReadRef.current;
            setMessages(res.chat.messages || []);

            const replyIssue = extractAiReplyIssue(res.patches);
            if (replyIssue || res.incomplete) {
              setMobilePane('chat');
              if (payload.exclude_items?.length) setRequestExclusions(payload.exclude_items);
              if (!hasModeOpts && overrideMsg === undefined) {
                setChatInput((cur) => (cur ? cur : msg));
              }
              if (replyIssue) return; // 같은 안내와 다시 부탁하기를 답이 온 자리에 보인다.
            }
            if ((overrideMsg === undefined || (retry && !hasModeOpts)) && !res.incomplete) setChatInput(cur => draftAfterSend(cur, msg));

            const hasAnyProposal = (res.patches || []).some((p) =>
              ['v3-cover-ab', 'v3-cover-draft', 'v3-cover-plan', 'v3-cover-compare', 'v3-resume-patch', 'v3-portfolio-patch'].includes(p.kind)
            );
            if (!hasAnyProposal) setMobilePane('chat');
            if (hasAnyProposal) {
              readingResult = true;
              requests.update(work, { phase: 'loading-result', optimistic: undefined, draft: '' });
              try {
                const pend = await proposalsApi.listPending(reqScope);
                if (isCurrent() && read === pendingReadRef.current) {
                  setLoadedProposals({ scope: reqScope, ok: true });
                  if (pend.items.some(item => item.stale_reason && res.patches?.some(p => p.proposal_id === item.proposal_id))) {
                    setPendingProposals(pend.items);
                    setMobilePane('chat');
                    onNotify('요청 중에 자료가 바뀌어 도착한 초안은 대화에서 확인할 수 있어요.');
                    return;
                  }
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
                  if (cardKind === 'plan') {
                    // 구성은 오른쪽 패널 한 곳에만 있다. 원고를 움직이지 않고 그 칸을 편다
                    openInspector('brief');
                    window.requestAnimationFrame(() => planCardWrapRef.current?.scrollIntoView({ block: 'nearest' }));
                  } else if (cardKind) {
                    const jumpText = '새 초안이 왔어요';
                    window.requestAnimationFrame(() => {
                      const pane = rightPaneRef.current;
                      const cardEl = cardKind === 'compare' ? compareCardWrapRef.current : draftCardWrapRef.current;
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
                if (!isCurrent() || read !== pendingReadRef.current) return;
                setLoadedProposals({ scope: reqScope, ok: false });
                setMobilePane('chat');
                onNotify('초안을 다시 불러오지 못했어요. 대화에서 다시 열어 주세요.', true);
              } finally {
                requests.finish(work);
              }
            }
          },
          onError: (err) => {
            if (isStale()) return;
            if (!isCurrent()) {
              if (!hasModeOpts && overrideMsg === undefined) returnedChatInput.current.set(reqScope, msg);
              requests.finish(work);
              return;
            }
            // 연결이 끊겨도 서버의 작업은 끝나지 않았을 수 있다.
            if (err.run_id && (err.chat || err.patches)) markRunSettled(err.run_id);
            if (payload.exclude_items?.length) setRequestExclusions(payload.exclude_items);
            // 단추로 부탁한 말은 입력칸에 넣지 않아요: 거기서 보내면 '고른 문장만' 같은 약속이 빠져 글 전체의 초안이 와요
            if (isOverflow(err.code)) {
              sent = false;
              if (!hasModeOpts && overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              offerTrim(payload, msg, opts, retry);
            } else if (err.approvalDeclined) {
              sent = false;
              if (!hasModeOpts && overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify('보내지 않았어요.');
            } else if (err.cancelled) {
              setMobilePane('chat');
              saveAbortedStream(reqScope, msg, 'manual', effectiveAbortOpts);
              const rec = getAbortedStream(reqScope);
              setAbortedStream(rec);
              if (!hasModeOpts && overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify('요청을 중단했어요.');
            } else if (notSent(err.code)) {
              sent = false;
              if (!hasModeOpts && overrideMsg === undefined) setChatInput((cur) => (cur ? cur : msg));
              onNotify(err.message || '앞선 AI 요청이 아직 진행 중이에요.', true);
            } else {
              if (!hasModeOpts && overrideMsg === undefined) {
                setChatInput((cur) => (cur ? cur : msg));
              }
              setMobilePane('chat');
              if (err.chat?.messages) {
                setMessages(err.chat.messages);
              } else {
                setMessages((prev) => [...prev, makeLocalIncompleteMessage(msg, work.draft, err.message, askedWay(payload))]);
              }
              onNotify(err.message || 'AI가 답을 끝내지 못했어요.', true);
            }
          },
        }
      );
      return sent;
    } finally {
      if (!readingResult) requests.finish(work);
    }
  };

  // 분량이 넘쳤을 때만 입력칸 위에 줄이는 길을 보이고, 줄이면 같은 부탁을 다시 보낸다.
  const offerTrim = (payload: StreamPayload, msg: string, opts?: SendOpts, retry?: boolean) => {
    setMobilePane('chat');
    onNotify('한 번에 보낼 수 있는 분량을 넘어 보내지 않았어요. 대화에서 바로 줄일 수 있어요.', true);
    void shortcutReview.confirm(payload).then((ids) => {
      if (ids && mountedRef.current && activeScopeRef.current === payload.scope_key) {
        void requestLatest.current(msg, { ...opts, excludeItems: ids }, retry ?? true);
      }
    });
  };

  const { exporting, exportBanner, dismissExportBanner, handleExportPdf } =
    useExport({ target, profile, onNotify, prepareDocumentAction });

  const limit = Number(coverLimit) || 0;
  const curSlide = slidesDraft[activeSlideIdx] || slidesDraft[0] || null;
  const streamView = splitStreamingDraft(streamDraft);
  const changeChoice = async (choice:Choice, version:string, targetVersion:string, onSaved?: (revision: string) => void) => {
    if (savingChoice.current || !activeOutput) {
      throw new Error('진행 중인 작업이 끝난 뒤 다시 골라 주세요.');
    }
    const lockedScope = scopeKey;
    setChoosing(true, lockedScope);
    try {
      const id = activeOutput.id;
      if (version !== activeOutput.updated_at || targetVersion !== target.updated_at) {
        throw new Error('문서나 지원서가 달라졌어요. 창을 닫고 최신 자료를 다시 확인해 주세요.');
      }
      if (!await prepareDocumentAction()) throw new Error('문서를 먼저 저장해 주세요.');
      savingOutputsRef.current[id] = (savingOutputsRef.current[id] || 0) + 1;
      const saved = await enqueueRecordSave('output:'+id, async () => {
        const res = await req<OutputItem>('POST', '/outputs/'+enc(id)+'/focus', {
          ...choice, ...(activeOutput.kind === 'resume' ? { show_selected_rows: true } : {}),
          target_id:target.id, expected_updated_at:outputUpdatedAtRef.current[id] || version, target_updated_at:targetVersion,
        });
        rememberSavedOutput(res);
        outputUpdatedAtRef.current[id] = res.updated_at;
        if (mountedRef.current && activeScopeRef.current === lockedScope && res.kind === 'cover') {
          loadCoverChoices(res.content);
        }
        return res;
      }).finally(() => {
        savingOutputsRef.current[id] -= 1;
      });
      if (saved.kind === 'cover') autoFilled.current.add(saved.id);
      if (mountedRef.current && activeScopeRef.current === lockedScope) {
        // 문항에 쓸 경험이 달라져도 사용자가 제외한 자료와 대화는 그대로 둔다.
        setSaveState('saved');
      }
      await onReload();
      if (mountedRef.current && activeScopeRef.current === lockedScope) onSaved?.(saved.updated_at);
    } catch (e) {
      if (e instanceof ConflictError) await onReload();
      throw e;
    } finally {
      setChoosing(false, lockedScope);
    }
  };
  const exampleLocked = choosing || writingBusy || !!docConflict || serverDown;
  const chooseExample = async (choice:string) => {
    if (savingChoice.current || !activeOutput) {
      throw new Error('진행 중인 작업을 마치고 다시 골라 주세요.');
    }
    const lockedScope = scopeKey;
    setChoosing(true, lockedScope);
    try {
      if (!await prepareDocumentAction()) throw new Error('문서를 먼저 저장해 주세요.');
      const {id, updated_at} = activeOutput;
      savingOutputsRef.current[id] = (savingOutputsRef.current[id] || 0) + 1;
      const saved = await enqueueRecordSave('output:'+id, async () => {
        const res = await saveExample(id, target.id, choice, outputUpdatedAtRef.current[id] || updated_at);
        rememberSavedOutput(res);
        if (res.kind === 'cover' && activeCoverRef.current?.id === id) {
          // 원래 합격 글로 돌아왔을 때 복원된 문단 요청을 이어지는 자동 저장이 지우지 않게 한다.
          coverPlanRef.current = res.content.cover_plan ?? null;
          setCoverPlan(coverPlanRef.current);
        }
        outputUpdatedAtRef.current[id] = res.updated_at;
        return res;
      }).finally(() => {
        savingOutputsRef.current[id] -= 1;
      });
      if (mountedRef.current && activeScopeRef.current === lockedScope) {
        // 사용자가 뺀 경험·대화는 계속 제외한다. 구성 설정만 다음 요청에 다시 포함한다.
        const key = saved.kind === 'cover' ? 'reference_flow' : 'example_form';
        if (choice) setRequestExclusions(list => list.filter(x=>x !== key));
        setSaveState('saved');
      }
      await onReload();
      return saved.updated_at;
    } catch (e) {
      if (e instanceof ConflictError) await onReload();
      throw e;
    } finally {
      setChoosing(false, lockedScope);
    }
  };
  const emptySiblings = covers.filter(c => c.id !== activeCover?.id && !c.content?.reference_pick &&
    !c.content?.text?.trim() && !c.content?.cover_plan && !c.content?.style_type_id && !c.content?.decision_type_id);
  const applyStyleToEmptySiblings = async (choice: string, question: string) => {
    const targets = emptySiblings.filter(c => sameQuestion(c.title, question));
    const siblingScopes = targets.map((c) => `target:${target.id}:${c.id}`);
    const busySibling = siblingScopes.some((s) => choicesInFlight.current.has(s) || !!requests.read(s) || scopeHasRun(s));
    if (savingChoice.current || busySibling || !activeCover || !choice || activeCover.content?.reference_pick !== choice) {
      throw new Error('진행 중인 작업을 마치고 다시 시도해 주세요.');
    }
    if (!targets.length) return;
    const lockedScopes = [scopeKey, ...siblingScopes];
    for (const s of lockedScopes) choicesInFlight.current.add(s);
    if (mountedRef.current) updateChoiceState(n => n + 1);
    try {
      if (!await prepareDocumentAction()) throw new Error('문서를 먼저 저장해 주세요.');
      for (const c of targets) {
        savingOutputsRef.current[c.id] = (savingOutputsRef.current[c.id] || 0) + 1;
        await enqueueRecordSave('output:' + c.id, async () => {
          // 다른 창에서 제목이나 본문이 바뀌었으면 바로 전 판의 시간으로 저장해 충돌을 확인한다.
          const saved = await saveExample(c.id, target.id, choice, c.updated_at);
          rememberSavedOutput(saved);
          outputUpdatedAtRef.current[c.id] = saved.updated_at;
          return saved;
        }).finally(() => {
          savingOutputsRef.current[c.id] -= 1;
        });
      }
      onNotify(`질문이 같은 빈 문항 ${targets.length}개에도 이 스타일을 적용했어요.`);
      await onReload();
    } catch (e) {
      if (e instanceof ConflictError) await onReload();
      throw e;
    } finally {
      for (const s of lockedScopes) choicesInFlight.current.delete(s);
      if (mountedRef.current) updateChoiceState(n => n + 1);
    }
  };
  const siblingStyleChoice = activeCover && !activeCover.content?.reference_pick
    ? (covers.find((c) => c.id !== activeCover.id && c.content?.reference_pick)?.content?.reference_pick || '')
    : '';
  const writeFromPlan = async (plan:CoverPlanData, opening:string, fastTrack = false, style:WriteStyleOpts = {}) => {
    if (savingChoice.current || !activeCover) {
      throw new Error('진행 중인 작업을 마치고 다시 시도해 주세요.');
    }
    setChoosing(true);
    try {
      if (!await prepareDocumentAction()) {
        throw new Error(docConflictRef.current
          ? '다른 창에서 바뀐 글이 있어요. 적은 내용을 복사한 뒤 창을 닫고 어느 글을 남길지 골라 주세요.'
          : '문서를 먼저 저장하지 못했어요. 여기 적은 내용은 그대로예요. 다시 시도해 주세요.');
      }
      await handleSaveManualPlan(plan, opening);
    } finally {
      setChoosing(false);
    }
    if (mountedRef.current && activeScopeRef.current === scopeKey) {
      // 스타일을 막 바꾸고 눌렀을 때 옛 렌더의 문항만 보고 구성 우선 부탁을 빠뜨리지 않는다.
      const hasReference = Boolean(style.useReferenceStyle || activeCover.content?.reference_pick);
      void requestLatest.current(...coverDraftRequest({ hasReference, fastTrack, switchingStyle:style.switchingStyle }));
    }
  };
  const fastTrackDraft = (style:WriteStyleOpts = {}) => sendAI(coverDraftAsk({
    hasReference: Boolean(style.useReferenceStyle || activeCover?.content?.reference_pick), switchingStyle: style.switchingStyle, fastTrack: true,
  }), { writeNew: true, fastTrack: true });
  const requestLatest=useRef(sendAI);
  requestLatest.current=sendAI;
  // 참고 서재에서 누른 한 번의 요청만 넘긴다. 저장한 판, 자료와 미처리 제안을 모두 읽을 때까지 기다린다.
  const fromShelf = activeOutput && loadedProposals?.scope === scopeKey &&
    (docTab !== 'cover' || loadedCoverId === activeOutput.id) ? shelfDraft : undefined;
  const saveEvidence = async (input: EvidenceInput) => {
    if (!activeCover || savingChoice.current || input.kind !== 'experience') {
      throw new Error('진행 중인 작업이 끝나면 이 문항에서 다시 적어 주세요.');
    }
    setChoosing(true);
    try {
      const { id, content, updated_at } = activeCover;
      if (!await prepareDocumentAction() || activeScopeRef.current !== scopeKey) {
        throw new Error('문항을 먼저 저장하고 다시 확인해 주세요.');
      }
      const { field, source_id, source_updated_at, title, text } = input;
      savingOutputsRef.current[id] = (savingOutputsRef.current[id] || 0) + 1;
      const result = await enqueueRecordSave('output:' + id, async () => {
        const note = await freepassApi.saveReferenceNote(target.id, id, {
          field, source_id, source_updated_at, title, text,
          expected_updated_at: outputUpdatedAtRef.current[id] || updated_at,
          target_updated_at: target.updated_at, reference_pick: content.reference_pick,
        });
        const saved = note.output;
        rememberSavedOutput(saved);
        outputUpdatedAtRef.current[id] = saved.updated_at;
        if (!source_id && mountedRef.current && activeScopeRef.current === scopeKey) {
          loadCoverChoices(saved.content);
        }
        return note;
      }).finally(() => { savingOutputsRef.current[id] -= 1; });
      autoFilled.current.add(id);
      try {
        await Promise.all([onRefreshSources(), onReload()]);
        onNotify((source_id ? '경험 카드 끝에 덧붙였어요.' : '새 경험을 저장하고 이 문항에 골랐어요.')
          + (result.pending_numbers ? ' 새 숫자는 확인한 뒤에 써요.' : ''));
      } catch {
        onNotify('경험은 저장됐어요. 목록을 다시 열면 새 기록을 볼 수 있어요.', true);
      }
    } catch (error) {
      if (error instanceof ConflictError) await Promise.allSettled([onRefreshSources(), onReload()]);
      throw error;
    } finally {
      setChoosing(false);
    }
  };
  const docHasSources = (docTab === 'resume' ? resolvedResumeSources.active : portfolioSources).length > 0;
  const shelfReady = !!fromShelf && !!activeOutput && !!loadedProposals?.ok && !exampleLocked &&
    !pendingProposals.length && matchesSavedChoice(fromShelf, target, activeOutput) &&
    (docTab === 'cover' ? citedIds.length > 0 && !coverDirtyRef.current : docHasSources);
  useEffect(() => {
    if (!fromShelf || !fromShelf.take()) return;
    if (!fromShelf.request) {
      if (activeCover && matchesSavedChoice(fromShelf, target, activeCover) && docTab === 'cover') {
        if (!activeCover.content.reference_pick && isBlankCoverTitle(activeCover.title)) focusCoverTitle();
        else if (!researchLocked) {
          openInspector('style');
        }
        const next = !activeCover.content.reference_pick && isBlankCoverTitle(activeCover.title) ? '문항을 적어 주세요.' : !citedIds.length
          ? '이 문항에 쓸 경험을 골라 주세요.' : '문단별 근거를 확인하고 초안을 부탁하세요.';
        onNotify('고른 글을 저장했어요. ' + next);
      }
      return;
    }
    if (!shelfReady) {
      onNotify('고른 구성은 저장했어요. 서류나 자료가 바뀌었거나 받지 않은 제안이 있어 자동 요청은 멈췄어요.', true);
      return;
    }
    if (docTab === 'cover') {
      if (!activeCover) return;
      const saved = activeCover.content.cover_plan as CoverPlanData | undefined;
      const plan = planForSelection(activeCover, selectedCitedSources, saved);
      if (!plan) {
        openInspector('brief');
        setRevealSource({ coverId: activeCover.id, area: 'materials' });
        onNotify('문항에 고른 경험이 바뀌었어요. 쓸 경험을 확인해 주세요.', true);
        return;
      }
      if (!saved?.scene_source_id || activeCover.content.plan_reference !== fromShelf.choice) {
        const switchingStyle = Boolean(activeCover.content.text || saved);
        void writeFromPlan(plan, '', false, { useReferenceStyle: true, switchingStyle })
          .catch(() => onNotify('구성을 확인해 주세요. AI에게는 보내지 않았어요.', true));
      } else {
        void requestLatest.current(...coverDraftRequest({ hasReference: true, switchingStyle: Boolean(activeCover?.content.text) }));
      }
    } else {
      void requestLatest.current(exampleAsk(docTab));
    }
  }, [fromShelf, shelfReady, docTab]);

  const examplePanel = activeOutput && (docTab === 'resume' || docTab === 'portfolio') &&
    <DocFormatBar key={activeOutput.id} kind={docTab} version={activeOutput.updated_at} selected={activeOutput.content.document_format || ''}
      applicationLevel={target.application_level || ''} company={target.company || ''} role={target.role || ''} targetId={target.id}
      disabled={exampleLocked} researchLocked={researchLocked} showAiPicker={!isChatOpen}
      hasSources={docHasSources}
      hasPendingProposals={pendingProposals.length > 0}
      onSelect={chooseExample} onRequestDraft={()=>void sendAI(exampleAsk(docTab))}/>;
  const resumeExperiencePicker = useRef<() => void>(null);
  const focusPanel = activeOutput && (docTab === 'cover' || docTab === 'resume') &&
    <FocusPanel key={activeOutput.id} inlineSelection={docTab==='cover'} openEditor={docTab==='resume' ? resumeExperiencePicker : undefined} mode={docTab} output={activeOutput} target={target} sources={sources}
      question={docTab==='cover' ? coverTitle : ''} openSource={onGoSources}
      ids={docTab==='cover'?citedIds:resolvedResumeSources.active.map(row=>row.source.id)}
      locked={choosing || writingBusy || !!docConflict} save={changeChoice} />;

  const compareDraftButton = activeCover?.content.reference_pick && (
    <button type="button" className="btn sm" aria-haspopup="dialog" onClick={() => openDraftPair.current?.()}>
      <Columns2 size={14} aria-hidden="true" /> 합격 글과 나란히 보기
    </button>
  );
  const coverDrafts = pendingAb ? {
    a: abEditingSide === 'a' ? abEditText : pendingAb.variantA.text,
    b: abEditingSide === 'b' ? abEditText : pendingAb.variantB.text,
    editingSide: abEditingSide, aCheck: pendingAb.variantA.referenceCheck, bCheck: pendingAb.variantB.referenceCheck,
  } : pendingCompareProposal ? {
    a: pendingCompareProposal.data?.slots?.a?.text, b: pendingCompareProposal.data?.slots?.b?.text,
  } : null;
  const focusCoverTitle = () => {
    if (isNarrowDesk()) setInspectorOpen(false);
    window.setTimeout(() => coverTitleRef.current?.focus(), 60);
  };
  const askForSources = () => {
    openInspector('brief');
    if (activeCover) setRevealSource({ coverId: activeCover.id, area: 'materials' });
    onNotify('이 문항에 쓸 경험을 하나 이상 골라 주세요.', true);
  };
  const requestPair = () => {
    if (!activeCover?.content.reference_pick && isBlankCoverTitle(coverTitle)) {
      focusCoverTitle();
      onNotify('먼저 자소서 문항을 적어 주세요.', true);
      return;
    }
    if (citedIds.length === 0 && !coverText.trim()) { askForSources(); return; }
    void sendAI(
      activeCover?.content.reference_pick
        ? '고른 합격 글의 실제 문항과 문단별 질문, 답을 입증한 방식은 두 안에 똑같이 적용해 주세요. 내 기록 중 강조할 장면을 달리해 두 글을 써 주세요.'
        : '같은 경험으로 두 글을 써 주세요. 한 글은 겪은 일부터, 다른 글은 제가 판단한 이유부터 시작해 주세요. 이유를 말한 적이 없다면 제가 한 일부터 보여 주세요.',
      { abMode: true }
    );
  };
  // 고른 문장을 대화 입력칸에 옮겨 둔다. 보내는 것은 사용자가 한다
  const talkAbout = (lines: string[]) => {
    openInspector('chat', 'talk');
    setChatInput((prev) => `${prev ? `${prev}\n` : ''}${lines.map((line) => `“${line}”`).join('\n')}\n이 문장을 `);
    window.setTimeout(() => {
      const input = chatInputRef.current;
      if (!input) return;
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }, 60);
  };
  const showSource = (sid: string) => {
    openInspector('brief');
    if (activeCover) setRevealSource({ coverId: activeCover.id, area: 'materials', id: sid });
  };

  const [, showResettingChat] = useState(0);
  const resetChatLock = useRef(new Set<string>());
  const resettingChat = resetChatLock.current.has(scopeKey);
  const resetChatButton = messages.length > 0 && !writingBusy && (

    <button
      type="button"
      className="icon-btn"
      title="이 서류의 대화 기록 비우기"
      aria-label={resettingChat ? '대화 비우는 중' : '대화 비우기'}
      aria-busy={resettingChat}
      disabled={resettingChat}
      onClick={async () => {
        if (resetChatLock.current.has(scopeKey) || requests.read(scopeKey) || scopeHasRun(scopeKey)) return;
        if (!window.confirm('이 서류의 AI 대화 기록만 새로 비울까요? 작성한 본문은 그대로 남아요.')) return;
        resetChatLock.current.add(scopeKey);
        showResettingChat(n => n + 1);
        try {
          await api.resetChat(scopeKey);
          if (!mountedRef.current || activeScopeRef.current !== scopeKey) return;
          setMessages([]);
          setPendingProposals([]);
          setPendingProposal(null);
          setPendingAb(null);
          onNotify('대화를 새로 시작해요.');
        } catch (e: any) {
          if (mountedRef.current && activeScopeRef.current === scopeKey) onNotify(formatSaveError(e, '대화를 비우지 못했어요.'), true);
        } finally {
          resetChatLock.current.delete(scopeKey);
          if (mountedRef.current) showResettingChat(n => n + 1);
        }
      }}
    >
      {resettingChat ? <Activity variant="icon" label="" /> : <RotateCcw size={13} />}
    </button>
  );
  const chatVisible = isChatOpen && (!isCover || (inspectorTab === 'chat' && chatView === 'talk'));
  const openingChat = Boolean(activeOutput && loadedProposals?.scope !== scopeKey);
  const workspaceActivity = requestActivity || (readingDraft === scopeKey ? '초안 불러오는 중' : '');
  const paneMessages = request?.optimistic ? [...messages, request.optimistic] : messages;
  // 입력칸과 분량 안내를 품고 있어 한 화면에 언제나 하나만 그린다
  const chatPane = (
    <ChatPane previousProposals={previousProposals} onDiscardPrevious={discardPrevious} planEdited={docTab === 'cover' && editingPlanId === activeCover?.id} onUseInPlan={docTab === 'cover' && activeCover ? (text, field) => planFromChat.current?.use(text, field) : undefined}
      messages={paneMessages} opening={openingChat} pendingActivity={chatVisible ? workspaceActivity : ''}
      requestBusy={writingBusy || resettingChat} stopRequest={stopRequest} canceling={canceling} showLiveActivity={chatVisible}
      question={docTab === 'cover' ? coverTitle : undefined}
      readingHint={docTab === 'resume' ? reading.hint : undefined}
      hasText={docTab === 'cover' ? Boolean(coverText.trim()) : docTab === 'resume' ?
        reading.ready :
        slidesDraft.some(s => (s.kind || 'project') === 'project' && slidePrinted(s) &&
          [s.title, s.subtitle, s.decision, s.metric, s.image_caption, ...(s.tags || []), ...(s.bullets || [])].some(t => t?.trim()))}
      hasMaterial={docTab === 'cover' ? citedIds.length > 0 : docTab === 'resume' ?
        resolvedResumeSources.active.length > 0 : portfolioSources.length > 0}
      {...{ chatScrollRef, chatNearBottomRef, setChatJumpLabel, streaming, bgRunning, docTab, sendAI, proposalRoundByMsg, activeDraftId: shownProposal?.proposalId || pendingAb?.proposalId, showCoverDraft, scopeKey, setMobilePane, scrollTargetCardIntoView, resumeProposalAnchorRef, portfolioProposalAnchorRef, splitRightRef, streamView, statusNote, approvalWaiting, elapsedSec, lastRunSec, agentId, abortedStream, setChatInput, chatInputRef, setAbortedStream, chatJumpLabel, chatEndRef, selectedCitedSources, selectedCompanyPoints, includeCreds, activeOutput, shortcutReview, researchLocked, target, chatInput, coverPlan, setRequestExclusions, cancelReady }}
    />
  );

  return (
    <div className="write-room compose-room" data-chat={isChatOpen} data-doc={docTab} data-focus={focusMode}>
      <section
        ref={rightPaneRef}
        className="split-right compose-canvas"
        onInput={onPaperInput}
        aria-labelledby="write-right-heading"
        tabIndex={0}
        onScroll={() => {
          if (requests.read(scopeKey)?.phase === 'streaming') {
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
        <div className="compose-tools">
          <h2 id="write-right-heading" className="fix3b-sr-only">{target.company} 서류 작성</h2>
          {activeOutput && <SaveStatusBadge status={saveState} errorHint={saveErrorHint}
            onRetry={() => void flushAllWriteSaves(false)} />}
          {!chatVisible && (workspaceActivity
            ? <Activity label={workspaceActivity} />
            : approvalWaiting
              ? <span role="status">보내려면 승인이 필요해요.</span>
              : bgRunning && !streaming
                ? <><Activity label="AI 응답 받는 중" />
                  {elapsedSec >= 1 && <time className="chat-composer-hint" aria-label={`${elapsedSec}초 경과`}>{elapsedSec}초</time>}</>
                : null)}
          <div className="compose-actions">
            {docTab === 'cover' && activeCover && <>
              {!!coverText && <button type="button" className="btn sm" onClick={async () => {
                const ok = await copyToClipboard(coverText);
                onNotify(ok ? '문항 내용을 복사했어요.' : '복사에 실패했어요. 직접 선택해 복사해 주세요.', !ok);
              }}><Copy size={14} aria-hidden="true" /> 복사</button>}
              <WideEditor key={activeCover.id} editor={coverBodyRef}
                company={target.company} number={covers.indexOf(activeCover) + 1}
                question={coverTitle} focus={activeCover.content?.focus_line} text={coverText}
                countRule={coverCountRule} limit={limit} onEdit={handleCoverTextChange}
                onFlush={() => flushCoverSave()} status={saveState} error={saveErrorHint}
                conflict={docConflict?.outputId === activeCover.id} />
            </>}
            {docTab !== 'cover' && activeOutput && (
              <button type="button" className="btn sm" disabled={exporting}
                onClick={() => handleExportPdf(docTab === 'resume' ? 'resume-html' : 'portfolio-html',
                  activeOutput.id, makeSafeDocFilename(target.company, docTab === 'resume' ? '이력서' : '포트폴리오', 'html'))}>
                <ExternalLink size={14} aria-hidden="true" /> 미리보기
              </button>
            )}
            {activeOutput && <button type="button" className="btn sm compose-focus" aria-label="집중 모드" aria-pressed={focusMode}
              title={focusMode ? '도구를 다시 보여요. (⌘. 또는 Ctrl+.)' : '도구를 치우고 원고만 남겨요. (⌘. 또는 Ctrl+.)'}
              onClick={() => setFocusMode((on) => !on)}>
              <Focus size={14} aria-hidden="true" /> <span>집중 모드</span>
            </button>}
            <button ref={chatButton} type="button" className="compose-talk" aria-controls="writing-chat" aria-expanded={isChatOpen}
              onClick={() => {
                if (isChatOpen) { closeChat(); return; }
                if (isCover) { openInspector(inspectorTab); return; }
                setMobilePane('chat');
                window.requestAnimationFrame(() => {
                  if (showBrief || !chatInputRef.current || chatInputRef.current.disabled) chatClose.current?.focus();
                  else chatInputRef.current.focus({preventScroll:true});
                });
              }}>{isCover ? <><PanelRight size={16} aria-hidden="true" /> 작업 패널</> : <><MessagesSquare size={16} aria-hidden="true" /> AI 대화</>}</button>
          </div>
        </div>

        {researchLocked && <ResearchGate onGoResearch={onGoResearch} />}

        <CoverPane
          researchLocked={researchLocked}
          draftReview={shownProposal && !shownProposal.noPlace && (
            <div className="compose-review-actions">
              {compareDraftButton}
              <EvidenceReview proposal={coverItem} preview={shownProposal} edited={!!coverEditParts}/>
            </div>
          )}
          variantReview={<div className="compose-review-actions">
            {compareDraftButton}
            <EvidenceReview proposal={abItem} edited={!!abEditingSide} preview={editedOption(abItem?.data, abEditingSide, abEditText)}/>
          </div>}
          draftNotes={coverItem?.meaning_notes}
          coverNumberMessage={coverCheck.message}
          abNumberMessage={abCheck.message}
          variantNotes={abItem?.meaning_notes}
          streaming={writingBusy}
          pendingProposal={shownProposal}
          openStyle={() => openInspector('style')}
          openChecks={() => openInspector('chat', 'checks')}
          openSource={showSource}
          {...{ docConflict, docTab, activeOutput, formatOutputForCopy, getMyTextForConflictCopy, handleLoadServerDoc, handleOverwriteDocWithMine, saveState, covers, activeCover, setActiveCoverId, target, focusNewCoverIdRef, onReload, onNotify, coverTitleRef, coverTitle, setCoverTitle, coverTitleValRef, coverTitleDirtyRef, saveCoverTitleNow, coverLimit, setCoverLimit, coverLimitValRef, coverLimitDirtyRef, saveCoverLimitNow, coverCountRule, coverDirtyRef, coverText, coverPlan, showAccepted, citedIds, sendAI, handleOpenNumberSource, compareCardWrapRef, pendingCompareProposal, limit, handleChooseCompare, handleDiscardCompare, pendingAb, discardAb, abReason, setAbReason, abEditingSide, abEditText, abNumbers, setAbEditText, chooseAbVariant, cancelCoverOrAbEditing, setAbEditingSide, coverEditParts, draftCardWrapRef, acceptEditedProposal, acceptProposal, setCoverEditParts, discardProposal, coverProposalNumbers, docNumberCheck, coverBodyRef, handleCoverTextChange, flushCoverSave, serverDown, saveErrorHint, flushAllWriteSaves, handleCoverCountRuleChange, rightJumpTarget, scrollTargetCardIntoView, quickCheckSource, quickCheckMatchedSource, setQuickCheckSource, setLocalSourceOverrides, setNumberRecheckTick, styleName, askForSources, talkAbout, overlapFound }}
        />

        <ResumePane focusPanel={<>{focusPanel}{examplePanel}</>} onPickExperience={() => resumeExperiencePicker.current?.()}
          {...{ docTab, resumeOut, pendingProposals, splitRightRef, resumeProposalAnchorRef, target, sources, onNotify, setMessages, setPendingProposals, setResetUndo, onReload, docNumberCheck, profile, exportBanner, dismissExportBanner, resetUndo, resetBusy, handleUndoDocReset, resHeadline, resSummary, resSkills, resBullets, resumeDirtyRef, resumeDirtyFieldsRef, outputUpdatedAtRef, resumeFocusedFieldRef, setResHeadline, resHeadlineRef, scheduleResumeSave, saveResumeContent, setResSummary, resSummaryRef, setResSkills, resSkillsRef, newSkillDraft, setNewSkillDraft, resolvedResumeSources, openDocumentImport, setResSourceOrder, resSourceOrderRef, resExcludedIdsRef, setResExcludedIds, resBulletsRef, setResBullets, handleScopedDocReset, credentials, setShowCreds, showCreds, resumeOverlapText, resumeSavedOverlapText, cardGuard }}
        />

        {docTab === 'portfolio' && !portfolioSources.length && <div className="write-paper attach-empty">
          <h3>포트폴리오에 담을 경험을 골라 주세요.</h3>
          <p>경험에 적은 내용으로 편집할 수 있는 첫 장을 구성해요.</p>
          <button className="btn accent" type="button" onClick={()=>sources.length ? onLinkSources?.() : onGoSources?.()}>
            {sources.length?'경험 연결하기':'내 경험 기록하기'}
          </button>
        </div>}
        <PortfolioPane examplePanel={examplePanel}
          deckTheme={deckTheme}
          onThemeChange={(next) => {
            setDeckTheme(deckThemeRef.current = next);
            persistSlides(slidesDraftRef.current);
          }}
          {...{ docTab, portOut, pendingProposals, splitRightRef, portfolioProposalAnchorRef, target, sources, onNotify, setMessages, setPendingProposals, setResetUndo, onReload, docNumberCheck, profile, exportBanner, dismissExportBanner, resetUndo, resetBusy, handleUndoDocReset, slidesDraft, slidesDirtyRef, outputUpdatedAtRef, activeSlideIdx, setActiveSlideIdx, addSlide, openDocumentImport, handleScopedDocReset, curSlide, portPreviewMode, setPortPreviewMode, moveCurrentSlide, deleteCurrentSlide, updateCurrentSlide, allImages, allPdfAttachments, portfolioOverlapText, portfolioSavedOverlapText, cardGuard }}
        />
      </section>

      {/* 기업 방향성 요약 + 연결한 내 경험 + AI 작성 파트너 */}
      <section ref={drawerRef} id="writing-chat" className="split-left compose-chat" aria-labelledby="write-left-heading"
        hidden={!isCover && !isChatOpen}>
        {isCover ? <>
          <h2 id="write-left-heading" className="fix3b-sr-only">{target.company} 합격 스타일, 재료와 계획, AI 대화</h2>
          <CoverInspector targetId={target.id} tab={inspectorTab} setTab={setInspectorTab} view={chatView} setView={setChatView}
            alerts={(docNumberCheck?.total_flagged || 0) + (overlapFound ? 1 : 0)} working={writingBusy && !approvalWaiting}
            planArrived={!!pendingPlanProposal} chat={chatPane} chatActions={resetChatButton}
            close={<button ref={chatClose} type="button" className="icon-btn" aria-label="작업 패널 닫기" onClick={closeChat}><X size={18} /></button>}
            workbench={activeCover && <CoverWorkbench key={activeCover.id} openPairRef={openDraftPair} planFromChat={planFromChat} onPlanEdit={setEditingPlanId} tab={inspectorTab} setTab={openInspector} cover={activeCover}
              question={coverTitle} countRule={coverCountRule} locked={exampleLocked} researchLocked={researchLocked} onGoResearch={onGoResearch} revealSource={revealSource} streaming={streaming || bgRunning}
              pages={myPages(coverText, shownProposal, coverDrafts, !!coverEditParts,
                activeCover.content.reference_pick, activeCover.content.reference_opening)}
              hasDraft={Boolean(shownProposal || pendingAb || pendingCompareProposal)} focusTitle={focusCoverTitle}
              linkedSources={coverLinkedSources} toggleSourceId={toggleCitedSourceStable}
              pointIds={selectedPointIds} togglePoint={toggleCompanyPoint} saveCitation={saveCoverCitation}
              plan={coverPlan} proposal={pendingPlanProposal} planRef={planCardWrapRef} decideProposal={handleDecidePlanProposal}
              savePlan={handleSaveManualPlan} writePlan={writeFromPlan} onFastTrackDraft={fastTrackDraft} clearPlan={handleClearPlan}
              canUndoClear={clearedPlanUndo?.outputId === activeCover.id} undoClear={handleUndoClearPlan} toggleSubtitle={handleSubtitleToggle}
              oldSettings={appealLevel !== 50 || (!activeCover.content.reference_pick && Boolean(decisionTypeId || styleTypeId))}
              saveEvidence={saveEvidence} chooseStyle={chooseExample} emptySiblings={emptySiblings} onApplyStyleToEmptySiblings={applyStyleToEmptySiblings} siblingStyleChoice={siblingStyleChoice} onStyleName={setStyleName} openSource={handleOpenNumberSource}
              {...{ target, limit, sources, citedIds, changeChoice, focusPanel, credentials, includeCreds, companyPoints, onReload, onNotify, subtitle, clearOldSettings, sendAI }} />}
            checks={activeCover && <CoverChecks cover={activeCover} target={target} text={coverText} question={coverTitle} countRule={coverCountRule}
              numbers={docNumberCheck} editor={coverBodyRef} accepted={lastAcceptedDraftChecks} streaming={writingBusy} researchLocked={researchLocked}
              knownVersion={() => outputUpdatedAtRef.current[activeCover.id] ?? activeCover.updated_at}
              onRestored={async (saved) => { showAccepted(saved.id, saved); await onReload(); }}
              onNotify={onNotify} openSource={handleOpenNumberSource} requestPair={requestPair} onOverlap={setOverlapFound} />} />
        </> : <>
        <div className="pane-head">
          <h2 id="write-left-heading" className="fix3b-sr-only">
            {target.company} 전략과 내 경험, AI 대화
          </h2>
          <button
            type="button"
            aria-expanded={showBrief}
            onClick={() => setShowBrief((v) => !v)}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, border: 0, background: 'transparent', cursor: 'pointer', padding: '4px 2px', minHeight: 28, fontWeight: 800, fontSize: '0.9rem' }}
          >
            {showBrief ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            참고 자료
          </button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span className="pill pill-accent">{shownLinkedSources.length}개 연결</span>
            {resetChatButton}
            <button ref={chatClose} type="button" className="icon-btn" aria-label="AI 대화 닫기" onClick={closeChat}>
              <X size={18} />
            </button>
          </div>
        </div>

        <BriefDrawer
          {...{ showBrief, docTab, showMoreSources, briefTab, target, setChatInput, setBriefTab, citedIds, selectedPointIds, companyPoints, saveCoverCitation, includeCreds, extraCoverSources, setShowMoreSources, toggleCitedSourceStable, coverLinkedSources, linkedVisibleLimit, citedIdSet, toggleCitedSource, setLinkedVisibleLimit, selectedExtraCoverSources, activeCover, sources, citedIdsRef, includeCredsRef, selectedPointIdsRef, onReload, onNotify, credentials, coverTitle, toggleCompanyPoint, linkedSources: shownLinkedSources, chatInputRef }}
        />

        {chatPane}
        </>}
      </section>

      {streaming && request.runId && !approvalWaiting && !(request.compact && chatVisible) && <WritingLight
        key={scopeKey}
        label={request.label} subject={[target.company,target.role].filter(Boolean).join(' · ')}
        status={statusNote || (request.reference?(isCover?'합격 글의 문항과 답변 방식에 내 근거를 맞추고 있어요.':'고른 참고 문서 한 편을 함께 보내 구성을 맞추고 있어요.'):
          request.compact?'답변은 AI 대화에서 볼 수 있어요.':'완성된 초안은 먼저 검토할 수 있어요.')}
        seconds={elapsedSec} canStop={cancelReady} compact={request.compact}
        steps={['AI 응답']} activeStep={0}
        stop={() => void stopRequest()}
      />}
      {importModalScope && (
        <DocImportModal
          open={Boolean(importModalScope)}
          targetId={target.id}
          currentCompany={target.company}
          scope={importModalScope}
          expectedUpdatedAt={importVersionRef.current}
          currentContent={
            importModalScope === 'resume'
              ? resumeContent(resumeOut?.content, {
                  headline: resHeadline, summary: resSummary, skills: resSkills, bullets: resBullets,
                  sourceOrder: resSourceOrder, excludedIds: resExcludedIds,
                })
              : {
                  ...(portOut?.content || {}),
                  theme: deckTheme, slides: slidesDraft,
                }
          }
          sources={sources}
          onClose={() => setImportModalScope(null)}
          onImported={async ({ scope, backupId, fromCompany, importedVersion }) => {
            if (scope === 'resume') {
              resumeTimer.stop();
              resumeDirtyRef.current = false;
              resumeDirtyFieldsRef.current.clear();
              resumeFocusedFieldRef.current = null;
            } else {
              slideTimer.stop();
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
