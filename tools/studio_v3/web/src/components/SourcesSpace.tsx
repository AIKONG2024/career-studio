import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, Ellipsis, MessageCircle, Trash2, X } from 'lucide-react';
import { api, ConflictError, getRequestMaterials, keepalivePut, type StreamPayload } from '../api';
import { useShortcutReview, type ShortcutReview } from './RequestMaterialsPreview';
import { proposalsApi } from '../api_proposals';
import { sourcesExtraApi } from '../api_sources';
import type { ChatMessage, SourceItem, SourceKind } from '../types';
import type { SourceNumber } from '../types_numbers';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { splitStreamingDraft } from '../utils/text';
import { confirmAndFlushBeforeLeave, enqueueRecordSave, formatSaveError, isEditingProposal, isGuardDirty, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import { mayRedo, placeOf, type NumberEdit, type NumberJob, type NumberSaved } from '../utils/numberRows';
import { useSavedAgain } from '../utils/savedAgain';
import { hasSourceProposalChanges } from '../utils/sourceNumbersExtract';
import { useSourceLocationSync } from '../utils/locationMemory';
import { useGoList, useNavApply } from '../utils/navHistory';
import { getActiveRunForScope, isScopeRunningInBg, onBgRunFinished, refreshBgRuns, subscribeNavigateToRun, useBgRuns, useScopeRunning, useViewingScope } from '../utils/bgRunsStore';
import { getChatDraft, saveChatDraft } from '../utils/chatDraftStore';
import { followKind, kindForNew, type ListKind, type ListStatus } from '../utils/experienceDesk';
import { countOtherKindMatches, filterAndSortSources, type SourceSortKey } from '../utils/sourceSearch';
import { isSourceUploading, noteSourceAttachmentsSynced, reconcileOpenedSourceAttachments } from '../utils/sourceImportStore';
import { Activity } from './motion/Activity';
import { ExperienceDesk, useDismiss } from './ExperienceDesk';
import { SaveStatusBadge } from './SaveStatusBadge';
import { SourceQuickRail } from './SourceQuickRail';
import { BLOCK_SPECS, DEFAULT_TITLES_SET, GALLERY_PAGE_SIZE, KIND_TABS, SPLIT_ASK, SPLIT_MIN, INTERVIEW_START, defaultTitleForKind } from './sources/constants';
import { deriveCard, formatSourceText, mergePendingPatch } from './sources/pure';
import { SourceCardPane } from './sources/SourceCardPane';
import { SourceChatPane } from './sources/SourceChatPane';
import { splitNoteOf } from './sources/SplitDrafts';
import { asksToSplit, latestSuggestions, sourceChat, suggestionsIn } from './sources/state/sourceChat';
import { useSourceImport } from './sources/state/useSourceImport';
import { olderOutputVersion } from './write/pure';
import './Fix3bControls.css';
import './SourceFix4a.css';
import './ExperienceDesk.css';

interface Props {
  sources: SourceItem[];
  agentId: string;
  onRefresh: (saved?: SourceItem) => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  /** 첫 화면에서 고른 파일. 들어오자마자 가져온다. */
  interview?: string | null;
  onInterviewHandled?: () => void;
  pendingImport?: File[] | null;
  onImportStarted?: () => void;
}

export const SourcesSpace: React.FC<Props> = ({ sources, agentId, onRefresh, onNotify, pendingImport, onImportStarted, interview, onInterviewHandled }) => {
  const startedInterview = useRef('');
  const [listKind, setListKind] = useState<ListKind>('all');
  const filterKind = kindForNew(listKind); // 새로 만들거나 가져오는 기록의 종류
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<ListStatus>('all');
  const [sortBy, setSortBy] = useState<SourceSortKey>('updated');
  const [visibleCount, setVisibleCount] = useState(GALLERY_PAGE_SIZE);
  const loadMoreRef = useRef<HTMLDivElement>(null);

  const [activeId, setActiveId] = useState<string | null>(null);
  const [activeSource, setActiveSource] = useState<SourceItem | null>(null);
  const createButtonRef = useRef<HTMLButtonElement>(null);
  const focusDetailRef = useRef<'open' | 'create' | null>(null);
  const focusListIdRef = useRef<string | null>(null);
  const activeSourceRef = useRef<SourceItem | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pendingProposals, setPendingProposals] = useState<PendingProposalItem[]>([]);
  const [sourceNumberCheck, setSourceNumberCheck] = useState<NumberCheckReport | null>(null);
  const [nextChips, setNextChips] = useState<string[]>([]);
  const [mobilePane, setMobilePaneState] = useState<'chat' | 'card'>('card');
  // 넓은 화면에서 대화 옆칸을 폈는지. 보내기 확인도 그 안에 있으므로 대화를 부르면 언제나 펴진다
  const [chatOpen, setChatOpen] = useState(false);
  const setMobilePane: React.Dispatch<React.SetStateAction<'chat' | 'card'>> = useCallback((next) => {
    setMobilePaneState(next);
    if (next === 'chat') setChatOpen(true);
  }, []);

  // 종류 선택 창 (L-142)
  const [showCreateKindDialog, setShowCreateKindDialog] = useState(false);
  const [creatingSource, setCreatingSource] = useState(false);

  // 여러 파일 한 번에 가져오기 · 끌어 놓기 (L-141, L-050, L-009)
  const [listDragActive, setListDragActive] = useState(false);
  const listDragDepthRef = useRef(0);
  const importFileInputRef = useRef<HTMLInputElement>(null);

  // 상세 화면 열기 · 삭제 · 충돌 · 끌어 놓기 (첨부 업로드 및 추출 경고는 sourceImportStore 에 보관)
  const [openingSourceId, setOpeningSourceId] = useState<string | null>(null);
  const openingSourceIdRef = useRef<string | null>(null);
  const staleOpenScopesRef = useRef<Set<string>>(new Set());
  const [deletingSourceId, setDeletingSourceId] = useState<string | null>(null);
  const [resolvingConflict, setResolvingConflict] = useState(false);
  const [attDragActive, setAttDragActive] = useState(false);
  const attDragDepthRef = useRef(0);
  const attFileInputRef = useRef<HTMLInputElement>(null);

  // 다른 기록 목록 (L-052) · 더보기. 부를 때만 겹쳐 연다
  const [showQuickRail, setShowQuickRail] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const railWrapRef = useRef<HTMLDivElement>(null);
  const railButtonRef = useRef<HTMLButtonElement>(null);
  const moreWrapRef = useRef<HTMLDivElement>(null);
  const moreButtonRef = useRef<HTMLButtonElement>(null);
  useDismiss(showQuickRail, railWrapRef, (byKey) => {
    setShowQuickRail(false);
    if (byKey) railButtonRef.current?.focus();
  });
  useDismiss(showMore, moreWrapRef, (byKey) => {
    setShowMore(false);
    if (byKey) moreButtonRef.current?.focus();
  });
  useEffect(() => {
    setShowQuickRail(false);
    setShowMore(false);
  }, [activeId]);

  // 종류 변경 뒤 보존된 이전 칸 보기 (L-142) · 빈 카드 확정 경고 (L-143)
  const [showPreservedBlocks, setShowPreservedBlocks] = useState(false);
  const [confirmEmptyAlert, setConfirmEmptyAlert] = useState('');

  // 글자 하나하나 실시간 모핑 트리거 (블록별 morphKey & 하이라이트)
  const [morphKeys, setMorphKeys] = useState<Record<string, number>>({});
  const [flashKeys, setFlashKeys] = useState<Record<string, boolean>>({});

  const [chatInput, setChatInputState] = useState('');
  const chatInputRef = useRef(chatInput);
  chatInputRef.current = chatInput;
  const setChatInput: React.Dispatch<React.SetStateAction<string>> = useCallback((next) => {
    setChatInputState((prev) => {
      const val = typeof next === 'function' ? next(prev) : next;
      const cur = activeSourceIdRef.current;
      if (cur) saveChatDraft(`source:${cur}`, val);
      return val;
    });
  }, []);
  const [requestExclusions, setRequestExclusions] = useState<string[]>([]);
  const shortcutReview = useShortcutReview(`source:${activeId || ''}`);
  const activeScope = activeId ? `source:${activeId}` : '';
  useViewingScope(activeScope);
  const settledRunIdsRef = useRef<Set<string>>(new Set());
  const [, setSettledTick] = useState(0);
  const markRunSettled = useCallback((rid?: string | null) => {
    if (!rid) return;
    if (!settledRunIdsRef.current.has(rid)) {
      settledRunIdsRef.current.add(rid);
      setSettledTick((n) => n + 1);
    }
  }, []);
  const activeBgRun = activeScope ? getActiveRunForScope(activeScope) : null;
  const bgRunning = Boolean(activeBgRun && !settledRunIdsRef.current.has(activeBgRun.run_id));
  const bgRunningRef = useRef(bgRunning);
  bgRunningRef.current = bgRunning;
  useEffect(() => { setRequestExclusions([]); }, [activeId]);
  const [streaming, setStreaming] = useState(false);
  const [preparingChat, setPreparingChat] = useState(false);
  const [approvalWaiting, setApprovalWaiting] = useState(false);
  const [cancelReady, setCancelReady] = useState(false);
  const [streamDraft, setStreamDraft] = useState('');
  const [statusNote, setStatusNote] = useState('');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [lastRunSec, setLastRunSec] = useState<number | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [tagDraft, setTagDraft] = useState('');
  const [saveState, setSaveState] = useState<SaveStatus>('saved');
  useSavedAgain(saveState);
  const [saveErrorHint, setSaveErrorHint] = useState('');
  const [sourceConflict, setSourceConflict] = useState<{ sourceId: string; current: SourceItem } | null>(null);

  const saveStateRef = useRef<SaveStatus>('saved');
  saveStateRef.current = saveState;
  const sourceConflictRef = useRef<{ sourceId: string; current: SourceItem } | null>(null);
  sourceConflictRef.current = sourceConflict;
  const sourceUpdatedAtRef = useRef<Record<string, string>>({});
  const savedNumbersRef = useRef<Record<string, { at: string; list: SourceNumber[] }>>({}); // 저장돼 있는 숫자와 그 판. 글의 판은 겹친 글이 있으면 올리지 않으므로 따로 적는다
  const numberJobsRef = useRef<NumberJob[]>([]); // 아직 저장되지 않은 숫자 고침(나가 있거나, 저장하지 못해 다시 보낼 것)
  const filesSeenRef = useRef({ id: '', at: '' }); // 붙인 파일 목록을 마지막으로 받은 판. 먼저 나간 저장의 답이 늦게 와도 파일이 사라져 보이지 않게
  const pendingPatchRef = useRef<Partial<SourceItem> | null>(null);
  const dirtyMetaFieldsRef = useRef<Map<'title' | 'org' | 'period', string>>(new Map());
  activeSourceRef.current = activeSource && dirtyMetaFieldsRef.current.size > 0
    ? { ...activeSource, ...Object.fromEntries(dirtyMetaFieldsRef.current) }
    : activeSource;
  const dirtyBlockDraftsRef = useRef<Record<string, string>>({});
  const fieldSeqRef = useRef<Record<string, number>>({});
  const focusedFieldRef = useRef<'title' | 'org' | 'period' | null>(null);
  const saveSeqRef = useRef(0);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const mountedRef = useRef(true);
  const activeSourceIdRef = useRef<string | null>(activeId);
  const streamingRef = useRef(streaming);
  const streamingScopeRef = useRef<string | null>(null);
  const recentlyDetachedScopesRef = useRef<Set<string>>(new Set());
  const chatManuallyClosedRef = useRef(false);
  const refreshChatSeqRef = useRef(0);
  const wasBgRunningRef = useRef<{ scope: string; running: boolean }>({ scope: '', running: false });
  const runIdRef = useRef<string | null>(runId);
  const streamGenRef = useRef(0);
  const sendingLockRef = useRef(false);
  const preSendLockRef = useRef(false);
  const lockGenRef = useRef(0);
  const streamStartedAtRef = useRef(0);
  const pendingTurnRef = useRef(0); // 초안을 받거나 버리거나 되돌릴 때마다 올린다
  const splitOnOpenRef = useRef<string | null>(null); // 가져오기 목록에서 '전체 분리 · 정리하기'를 눌러 여는 카드
  activeSourceIdRef.current = activeId;
  streamingRef.current = streaming;
  runIdRef.current = runId;

  const detachActiveStream = useCallback((expectedScope?: string | null) => {
    const scope = streamingScopeRef.current;
    if (expectedScope && scope && scope !== expectedScope) return;
    streamGenRef.current += 1;
    lockGenRef.current += 1;
    sendingLockRef.current = false;
    preSendLockRef.current = false;
    if (scope) {
      streamingScopeRef.current = null;
      recentlyDetachedScopesRef.current.add(scope);
      api.detachStream(scope, runIdRef.current);
    }
    streamingRef.current = false;
    setStreaming(false);
    setPreparingChat(false);
    setApprovalWaiting(false);
    setCancelReady(false);
    setRunId(null);
    setStreamDraft('');
    setStatusNote('');
    setLastRunSec(null);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamGenRef.current += 1;
      lockGenRef.current += 1;
      sendingLockRef.current = false;
      preSendLockRef.current = false;
      const liveScope = streamingScopeRef.current;
      const curId = activeSourceIdRef.current;
      const curScope = curId ? `source:${curId}` : null;
      const hadActiveRun = Boolean(
        (liveScope && liveScope === curScope) ||
        (curScope && (bgRunningRef.current || isScopeRunningInBg(curScope))) ||
        (curId && isSourceUploading(curId))
      );
      if (liveScope) {
        streamingScopeRef.current = null;
        api.detachStream(liveScope, runIdRef.current);
      }
      streamingRef.current = false;
      // 열기만 하고 아무것도 적지 않은 새 카드는 다른 공간으로 떠날 때도 정리(휴지통 사본 보관)
      // AI 요청이 진행 중인 카드는 백그라운드 작업이 이어지므로 정리하지 않는다
      if (curId && activeSourceRef.current?.status !== 'confirmed' && !hadActiveRun) {
        sourcesExtraApi.cleanupIfEmptyKeepalive(curId);
      }
    };
  }, []);

  useEffect(() => {
    const curId = activeId;
    setChatInputState(curId ? getChatDraft(`source:${curId}`) : '');
    return () => {
      if (!curId) return;
      detachActiveStream(`source:${curId}`);
    };
  }, [activeId, detachActiveStream]);

  useEffect(() => {
    const offFinish = onBgRunFinished((run) => {
      recentlyDetachedScopesRef.current.delete(run.scope_key);
      const curId = activeSourceIdRef.current;
      if (curId && run.scope_key === `source:${curId}`) {
        if (streamingRef.current || settledRunIdsRef.current.has(run.run_id)) return;
        void refreshChat(curId);
        return;
      }
      const openingId = openingSourceIdRef.current;
      if (openingId && run.scope_key === `source:${openingId}`) {
        staleOpenScopesRef.current.add(run.scope_key);
      }
    });
    const offNav = subscribeNavigateToRun((run) => {
      if (run.mode !== 'source_chat' || !run.source_id) return;
      // 이미 열어 둔 카드면 다시 열지 않는다. 읽어 오는 사이에 친 글이 지워지지 않게
      if (run.source_id === activeSourceIdRef.current) void refreshChat(run.source_id);
      else void openSource(run.source_id);
    });
    return () => {
      offFinish();
      offNav();
    };
  }, []);

  // onBgRunFinished 뒤에 구독해 언마운트 시 finishedListeners 가 먼저 비워진 뒤 bgRunsStore 폴링 타이머가 즉시 정리되게 한다
  useScopeRunning(activeScope);
  const { active: bgActiveRuns } = useBgRuns();
  const runningSourceIds = useMemo(() => {
    const ids = new Set<string>();
    for (const run of bgActiveRuns) {
      if (run.scope_key.startsWith('source:') && !settledRunIdsRef.current.has(run.run_id)) {
        ids.add(run.scope_key.slice('source:'.length));
      }
    }
    return ids;
  }, [bgActiveRuns]);

  useEffect(() => {
    const prev = wasBgRunningRef.current;
    wasBgRunningRef.current = { scope: activeScope, running: bgRunning };
    if (!activeId || !activeScope) return;
    if (bgRunning && !chatManuallyClosedRef.current) {
      setChatOpen(true);
    }
    if (prev.scope === activeScope && prev.running && !bgRunning && !streamingRef.current) {
      void refreshChat(activeId);
    }
  }, [activeId, activeScope, bgRunning]);

  useEffect(() => {
    if (!streaming) {
      setElapsedSec(0);
      setCancelReady(false);
      return;
    }
    if (approvalWaiting) {
      setElapsedSec(0);
      setCancelReady(true);
      return;
    }
    const started = Date.now();
    streamStartedAtRef.current = started;
    setLastRunSec(null);
    setCancelReady(false);
    const readyTimer = window.setTimeout(() => setCancelReady(true), 650);
    const id = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => {
      window.clearTimeout(readyTimer);
      window.clearInterval(id);
    };
  }, [streaming, approvalWaiting]);

  useEffect(() => {
    setVisibleCount(GALLERY_PAGE_SIZE);
  }, [listKind, searchQuery, statusFilter, sortBy]);

  const kindSources = useMemo(() => (listKind === 'all' ? sources : sources.filter((s) => s.kind === listKind)), [sources, listKind]);

  const kindSearched = useMemo(() => {
    if (!searchQuery.trim() && sortBy === 'updated') return kindSources;
    return filterAndSortSources(kindSources, searchQuery, sortBy);
  }, [kindSources, searchQuery, sortBy]);

  const filtered = useMemo(() => {
    if (statusFilter === 'all') return kindSearched;
    return kindSearched.filter((s) => (statusFilter === 'confirmed' ? s.status === 'confirmed' : s.status !== 'confirmed'));
  }, [kindSearched, statusFilter]);

  useEffect(() => {
    const el = loadMoreRef.current;
    if (!el || visibleCount >= filtered.length || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisibleCount((n) => Math.min(filtered.length, n + GALLERY_PAGE_SIZE));
        }
      },
      { rootMargin: '240px' }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [visibleCount, filtered.length, activeId]);

  const otherKindMatches = useMemo(
    () => (listKind === 'all' ? { total: 0, byKind: [] } : countOtherKindMatches(sources, listKind, searchQuery)),
    [sources, listKind, searchQuery]
  );

  const activeKind = activeSource?.kind;
  const activeSourceIdVal = activeSource?.id;
  const railSources = useMemo(() => {
    if (!activeKind || !activeSourceIdVal) return kindSources;
    const near = listKind === 'all' ? sources : sources.filter((s) => s.kind === activeKind);
    if (near.some((s) => s.id === activeSourceIdVal)) return near;
    return activeSourceRef.current ? [activeSourceRef.current, ...near] : near;
  }, [sources, listKind, activeKind, activeSourceIdVal, kindSources]);

  const cleanupLeavingSourceIfEmpty = async (leavingId: string | null) => {
    if (!leavingId || activeSourceIdRef.current === leavingId) return; // 옮기지 않고 남은 카드는 지금 쓰는 카드다
    const leavingScope = `source:${leavingId}`;
    if (isScopeRunningInBg(leavingScope) || recentlyDetachedScopesRef.current.has(leavingScope) || isSourceUploading(leavingId)) return;
    try {
      const res = await sourcesExtraApi.cleanupIfEmpty(leavingId);
      if (res?.cleaned) {
        await onRefresh();
        onNotify('적은 내용이 없는 새 카드를 자동으로 정리했어요. 필요하면 휴지통 사본에서 찾을 수 있어요.');
        window.requestAnimationFrame(() => {
          if (!activeSourceIdRef.current && document.activeElement === document.body) {
            createButtonRef.current?.focus();
          }
        });
      }
    } catch {
      // ignore cleanup failure
    }
  };

  /** 기다리는 초안의 목록. 읽는 사이에 하나를 받거나 버렸으면 옛 목록이라 다시 읽는다(정한 초안이 또 보이지 않게). */
  const listPending = async (id: string): Promise<PendingProposalItem[]> => {
    for (;;) {
      const turn = pendingTurnRef.current;
      const { items } = await proposalsApi.listPending(`source:${id}`);
      if (turn === pendingTurnRef.current) return items;
    }
  };

  /** 정한 초안을 치운다. 이름 없이 부르면 목록이 바뀐 것만 알려, 그 전에 나간 읽기가 다시 읽게 한다. */
  const dropPending = (proposalId?: string) => {
    pendingTurnRef.current += 1;
    setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== proposalId));
  };

  const readSource = async (id: string) => {
    const [r, pend] = await Promise.all([api.getSource(id), listPending(id).catch(() => [] as PendingProposalItem[])]);
    const validPending = pend.filter(
      (pp) => !(pp.kind === 'v3-source-card' && !isEditingProposal(pp.proposal_id) && !hasSourceProposalChanges(pp.data, r.source))
    );
    return { ...r, validPending };
  };

  /** 열어 둔 카드의 AI 답이 뒤에서 끝났을 때. 대화와 초안만 새로 읽고, 카드에 치는 중인 글은 건드리지 않는다. */
  const refreshChat = async (id: string) => {
    const seq = ++refreshChatSeqRef.current;
    try {
      const r = await readSource(id);
      if (!mountedRef.current || activeSourceIdRef.current !== id || seq !== refreshChatSeqRef.current || streamingRef.current) return;
      setMessages(r.chat.messages || []);
      setPendingProposals(r.validPending);
      setNextChips([]);
      if (r.validPending.length > 0) setMobilePane('card');
    } catch (e: any) {
      if (mountedRef.current && activeSourceIdRef.current === id) {
        onNotify(e?.message || 'AI 답을 불러오지 못했어요.', true);
      }
    }
  };

  /** 이 기록이 새 판으로 저장됐다. 늦게 온 답으로 되돌리지 않는다. */
  const noteSaved = (record: { id: string; updated_at: string; numbers?: SourceNumber[] }) => {
    const known = sourceUpdatedAtRef.current[record.id];
    if (!known || !olderOutputVersion(record.updated_at, known)) noteOpened(record);
  };

  const noteOpened = (record: { id: string; updated_at: string; numbers?: SourceNumber[] }) => {
    sourceUpdatedAtRef.current[record.id] = record.updated_at;
    noteNumbers(record);
  };

  const noteNumbers = (record: { id: string; updated_at: string; numbers?: SourceNumber[] }) => {
    if (record.numbers) savedNumbersRef.current[record.id] = { at: record.updated_at, list: record.numbers };
  };

  /**
   * 받은 초안이나 되돌린 글을 화면에 놓는다. 그 사이 다른 카드를 열었으면 화면은 두고 false 를 준다.
   * 치는 중이거나 저장을 기다리는 내 글은 남긴다.
   */
  const acceptSaved = (saved: SourceItem): boolean => {
    const known = sourceUpdatedAtRef.current[saved.id];
    const late = Boolean(known && olderOutputVersion(saved.updated_at, known)); // 더 나중 저장의 답이 먼저 왔다
    if (activeSourceIdRef.current !== saved.id) {
      noteSaved(saved);
      return false;
    }
    const conflicted = sourceConflictRef.current?.sourceId === saved.id;
    if (conflicted && hasUnsavedSourceEdits()) return true; // 겹친 글을 어느 쪽으로 할지 아직 고르지 않았다
    if (late) return true;
    noteSaved(saved);
    if (conflicted) {
      sourceConflictRef.current = null;
      setSourceConflict(null);
      setSaveState('saved');
      setSaveErrorHint('');
    }
    showSaved(saved, { ...fieldSeqRef.current });
    return true;
  };

  /** 저장된 기록을 화면에 놓되, 보낸 뒤에 고친 칸과 저장을 기다리는 글은 남긴다. */
  const showSaved = (saved: SourceItem, sentSeqs: Record<string, number>) => {
    if (activeSourceIdRef.current !== saved.id) return;
    setActiveSource((prev) => {
      const merged = mergePendingPatch(mergeSourceFromServer(prev, saved, sentSeqs), pendingPatchRef.current || {}) as SourceItem;
      activeSourceRef.current = merged;
      return merged;
    });
  };

  /**
   * 파일을 붙이거나 뗀 답에서는 파일 목록만 받는다. 글까지 받으면 열어 둔 칸의 옛 글이 다른 창의 글을 덮을 수 있다.
   * 판은 글이 화면과 같을 때만 올린다: 서버는 파일만 바뀐 것을 겹침으로 보지 않고, 글이 다르면 다음 저장에서 묻는다.
   */
  const acceptFiles = (saved: SourceItem): boolean => {
    noteSourceAttachmentsSynced(saved);
    if (activeSourceIdRef.current !== saved.id) return false;
    const text = (s: SourceItem | null) =>
      s && JSON.stringify([s.kind, s.title, s.org, s.period, s.status, s.tags, s.numbers, Object.entries(s.blocks || {}).sort()]);
    if (text(activeSourceRef.current) === text(saved)) noteSaved(saved);
    // 올리는 답이 늦게 오는 사이 다른 파일을 지웠으면, 지운 파일이 든 옛 목록으로 되돌리지 않는다
    if (filesSeenRef.current.id === saved.id && olderOutputVersion(saved.updated_at, filesSeenRef.current.at)) return true;
    filesSeenRef.current = { id: saved.id, at: saved.updated_at };
    setActiveSource((prev) => {
      const next = prev && prev.id === saved.id ? { ...prev, attachments: saved.attachments } : prev;
      activeSourceRef.current =
        next && dirtyMetaFieldsRef.current.size > 0
          ? { ...next, ...Object.fromEntries(dirtyMetaFieldsRef.current) }
          : next;
      return next;
    });
    return true;
  };

  /** 앞 카드에서 남은 것(저장 못 한 글, 겹침 알림)을 비운다. 다음에 여는 카드로 들어가지 않게 카드를 바꿀 때마다 부른다. */
  const resetCardEdits = () => {
    pendingPatchRef.current = null;
    numberJobsRef.current = [];
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    fieldSeqRef.current = {};
    focusedFieldRef.current = null;
    sourceConflictRef.current = null;
    setSourceConflict(null);
    setResolvingConflict(false);
    setSaveState('saved');
    setSaveErrorHint('');
  };

  const openTurnRef = useRef(0); // 카드를 잇달아 누르면 마지막에 누른 것만 연다
  const closeCard = () => {
    openTurnRef.current += 1;
    openingSourceIdRef.current = null;
    setOpeningSourceId(null);
    detachActiveStream();
    resetCardEdits();
    setActiveId(null);
    activeSourceIdRef.current = null;
    setActiveSource(null);
    activeSourceRef.current = null;
  };

  const openSource = async (id: string, focusDetail = false) => {
    const turn = ++openTurnRef.current;
    openingSourceIdRef.current = id;
    staleOpenScopesRef.current.delete(`source:${id}`);
    setOpeningSourceId(id);
    try {
      const leaving = activeSourceIdRef.current && activeSourceIdRef.current !== id;
      const before = JSON.stringify(collectUnsavedPatch()); // 여기 남은 것은 저장하지 않고 옮기기로 한 글이다
      const [{ validPending, ...r }] = await Promise.all([
        readSource(id),
        refreshBgRuns().catch(() => {}),
      ]);
      if (!mountedRef.current || turn !== openTurnRef.current) return; // 읽어 오는 사이에 다른 카드나 목록을 눌렀다
      // 읽어 오는 사이에 앞 카드에 더 친 글은 저장하고 옮긴다. 저장하지 못하면 묻고, 싫다고 하면 옮기지 않는다
      if (leaving && hasUnsavedSourceEdits() && JSON.stringify(collectUnsavedPatch()) !== before && !(await confirmAndFlushBeforeLeave())) return;
      if (!mountedRef.current || turn !== openTurnRef.current) return;
      if (leaving) detachActiveStream();
      resetCardEdits();
      chatManuallyClosedRef.current = false;
      if (focusDetail) focusDetailRef.current = 'open';
      const openedSource = reconcileOpenedSourceAttachments(r.source);
      setActiveId(id);
      activeSourceIdRef.current = id;
      setChatInputState(getChatDraft(`source:${id}`));
      setActiveSource(openedSource);
      activeSourceRef.current = openedSource;
      setListKind((now) => followKind(now, openedSource.kind));
      if (openedSource?.updated_at) noteOpened(openedSource);
      filesSeenRef.current = { id, at: openedSource.updated_at || '' };
      setMessages(r.chat.messages || []);
      setPendingProposals(validPending);
      setNextChips([]);
      setMorphKeys({});
      setFlashKeys({});
      setShowPreservedBlocks(false);
      setConfirmEmptyAlert('');
      setMobilePane('card');
      // 나누던 이야기나 쓰다 만 말이 있으면 대화를 펴 둔다. 처음 쓰는 기록은 글만 보인다
      const runningInBg = isScopeRunningInBg(`source:${id}`);
      const activeRun = getActiveRunForScope(`source:${id}`);
      const hasUnsettledBgRun = Boolean(runningInBg && activeRun && !settledRunIdsRef.current.has(activeRun.run_id));
      setChatOpen((r.chat.messages || []).length > 0 || Boolean(getChatDraft(`source:${id}`).trim()) || hasUnsettledBgRun);
      if (staleOpenScopesRef.current.delete(`source:${id}`)) {
        void refreshChat(id);
      }
    } catch (e: any) {
      if (mountedRef.current && turn === openTurnRef.current) {
        onNotify(e?.message || '경험 카드를 열지 못했어요.', true);
      }
    } finally {
      if (turn === openTurnRef.current) {
        openingSourceIdRef.current = null;
        if (mountedRef.current) setOpeningSourceId(null);
      }
    }
  };

  const openSourceRef = useRef(openSource);
  openSourceRef.current = openSource;
  const handleOpenCard = useCallback((id: string) => {
    void openSourceRef.current(id, true);
  }, []);
  const handleCollapseRail = useCallback(() => {
    setShowQuickRail(false);
    railButtonRef.current?.focus();
  }, []);

  const handleMetaFocus = useCallback((field: 'title' | 'org' | 'period') => {
    focusedFieldRef.current = field;
  }, []);

  const updateDraftSaveState = useCallback(() => {
    const hasDraft = Boolean(pendingPatchRef.current) || dirtyMetaFieldsRef.current.size > 0 ||
      Object.keys(dirtyBlockDraftsRef.current).length > 0 || numberJobsRef.current.length > 0;
    setSaveState((previous) => previous === 'failed' ? previous : hasDraft ? 'saving' : 'saved');
  }, []);

  const handleMetaDraft = useCallback((field: 'title' | 'org' | 'period', val: string) => {
    fieldSeqRef.current[field] = (fieldSeqRef.current[field] || 0) + 1;
    dirtyMetaFieldsRef.current.set(field, val);
    if (activeSourceRef.current) {
      activeSourceRef.current = { ...activeSourceRef.current, [field]: val };
    }
    updateDraftSaveState();
  }, [updateDraftSaveState]);

  const updateActiveFieldRef = useRef<((patch: Partial<SourceItem>) => Promise<boolean>) | null>(null);
  const handleMetaCommit = useCallback((field: 'title' | 'org' | 'period', val: string, keepFocus?: boolean) => {
    if (!keepFocus && focusedFieldRef.current === field) focusedFieldRef.current = null;
    if (!dirtyMetaFieldsRef.current.has(field)) return;
    dirtyMetaFieldsRef.current.delete(field);
    setActiveSource((prev) => {
      if (!prev) return prev;
      const next = { ...prev, [field]: val };
      activeSourceRef.current = next;
      return next;
    });
    void updateActiveFieldRef.current?.({ [field]: val });
  }, []);

  const leaveToList = async () => {
    (document.activeElement as HTMLElement | null)?.blur?.();
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return;
    const leavingId = activeSourceIdRef.current;
    focusListIdRef.current = leavingId;
    closeCard();
    await cleanupLeavingSourceIfEmpty(leavingId);
  };

  useGoList(() => {
    if (activeSourceIdRef.current) void leaveToList();
  });
  useNavApply(async (view) => {
    if (view.space !== 'sources' || view.sourceId === activeSourceIdRef.current) return;
    const leavingId = activeSourceIdRef.current;
    if (view.sourceId && sources.some((s) => s.id === view.sourceId)) {
      await openSource(view.sourceId);
    } else {
      focusListIdRef.current = leavingId;
      closeCard();
    }
    await cleanupLeavingSourceIfEmpty(leavingId);
  });

  const switchToSource = async (nextId: string, focusDetail = false) => {
    if (!nextId) return;
    const turn = ++openTurnRef.current; // 다른 카드를 여는 사이에 지금 카드를 다시 눌렀으면 옮기지 않는다
    if (nextId === activeSourceIdRef.current) return;
    (document.activeElement as HTMLElement | null)?.blur?.();
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok || turn !== openTurnRef.current) return;
    const leavingId = activeSourceIdRef.current;
    await openSource(nextId, focusDetail);
    await cleanupLeavingSourceIfEmpty(leavingId);
  };

  const switchToSourceRef = useRef(switchToSource);
  switchToSourceRef.current = switchToSource;
  const handleRailSelect = useCallback((id: string) => {
    void switchToSourceRef.current(id, true);
  }, []);

  /** 이전·다음은 자판으로 잇달아 누를 수 있게, 옮긴 뒤 누른 단추로 초점을 돌려준다. */
  const stepTo = async (id: string, button: HTMLButtonElement) => {
    await switchToSourceRef.current(id);
    window.requestAnimationFrame(() => {
      if (button.isConnected && document.activeElement === document.body) (button.disabled ? railButtonRef.current : button)?.focus();
    });
  };

  useSourceLocationSync({ sources, activeId, openSource });

  useEffect(() => {
    if (activeId && focusDetailRef.current) {
      const why = focusDetailRef.current;
      focusDetailRef.current = null;
      if (why === 'open' && splitDrafts.length) {
        document.getElementById('split-drafts-title')?.focus(); // 정할 초안이 제목 칸보다 위에 있다
        return;
      }
      if (splitOnOpenRef.current === activeId && !isScopeRunningInBg(`source:${activeId}`)) return; // 보내기 확인이 초점을 가져간다
      const titleInput = document.querySelector<HTMLInputElement>('#fix4a-source-title');
      titleInput?.focus();
      if (why === 'create') titleInput?.select();
    } else if (!activeId && focusListIdRef.current) {
      const button = document.querySelector<HTMLButtonElement>(
        `[data-source-card-id="${CSS.escape(focusListIdRef.current)}"]`
      );
      (button || createButtonRef.current)?.focus();
      focusListIdRef.current = null;
    }
  }, [activeId]);

  const handleCreateNew = async (kind: SourceKind) => {
    if (creatingSource) return;
    setCreatingSource(true);
    try {
      const created = await api.createSource({
        kind,
        title: defaultTitleForKind(kind),
        status: 'draft',
      });
      setShowCreateKindDialog(false);
      setListKind((now) => followKind(now, kind));
      await onRefresh();
      focusDetailRef.current = 'create';
      openTurnRef.current += 1;
      openingSourceIdRef.current = null;
      setOpeningSourceId(null);
      detachActiveStream();
      resetCardEdits();
      chatManuallyClosedRef.current = false;
      setActiveId(created.id);
      activeSourceIdRef.current = created.id;
      setActiveSource(created);
      activeSourceRef.current = created;
      if (created?.updated_at) noteOpened(created);
      setMessages([]);
      setChatInputState('');
      setPendingProposals([]);
      setNextChips([]);
      setMorphKeys({});
      setFlashKeys({});
      setShowPreservedBlocks(false);
      setConfirmEmptyAlert('');
      setMobilePane('card');
      setChatOpen(false);
    } catch (e: any) {
      onNotify(e?.message || '새 경험 카드를 만들지 못했어요.', true);
    } finally {
      setCreatingSource(false);
    }
  };

  // L-141 · L-009 · L-050: 여러 파일을 한 번에 받아 파일마다 경험 카드 + 원본 첨부 + 원문 칸에 저장 (AI 자동 전송 안 함)
  const {
    batchImportItems,
    uploadingAttBySource,
    extractWarningBySource,
    dismissBatchImport,
    setSourceExtractWarning,
    handleBatchFileImport,
    handleDetailAttachmentsUpload,
  } = useSourceImport({
    filterKind,
    onRefresh,
    onNotify,
    pendingImport,
    onImportStarted,
    activeSourceRef,
    acceptFiles,
    setConfirmEmptyAlert,
  });
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, streamDraft]);

  const triggerBlockMorph = (changedKeys: string[]) => {
    if (!changedKeys.length) return;
    setMorphKeys((prev) => {
      const next = { ...prev };
      for (const k of changedKeys) next[k] = (next[k] || 0) + 1;
      return next;
    });
    const fl: Record<string, boolean> = {};
    for (const k of changedKeys) fl[k] = true;
    setFlashKeys(fl);
    window.setTimeout(() => setFlashKeys({}), 1800);
  };

  // 열린 소스 카드의 숫자 확인 표시(저장하지 않고 그때그때 다시 셈)
  useEffect(() => {
    if (!activeSource) {
      setSourceNumberCheck(null);
      return;
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi
        .checkNumbers({
          kind: 'source_card',
          source_id: activeSource.id,
          data: {
            title: activeSource.title,
            org: activeSource.org,
            period: activeSource.period,
            blocks: activeSource.blocks,
            tags: activeSource.tags,
          },
        })
        .then((rep) => {
          if (alive) setSourceNumberCheck(rep);
        })
        .catch(() => {});
    }, 350);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [activeSource]);

  // 고를 것을 묻지 않고 바로 보낸다. 작업마다 한 번인 승인은 streamAI 가 받는다.
  const sentRef = useRef<StreamPayload | null>(null);
  const sendDirectly: ShortcutReview = { pending: null, settle: shortcutReview.settle, confirm: async (payload) => payload.exclude_items || [] };
  /** 보내지 못했을 때만 이 컴퓨터에서 분량을 재어, 넘쳤으면 입력칸 위에 줄이는 길을 보인다. */
  const offerTrim = async () => {
    const last = sentRef.current;
    if (!last) return;
    sentRef.current = null;
    const over = await getRequestMaterials(last).then((p) => Boolean(p.too_long), () => false);
    if (!over || !mountedRef.current || activeSourceIdRef.current !== last.source_id) return;
    setMobilePane('chat');
    const ids = await shortcutReview.confirm(last);
    if (ids) void sendChatMessage(last.message, Boolean(last.split_mode), 'retry', ids);
  };
  const notifyChat = (msg: string, isErr?: boolean) => {
    onNotify(msg, isErr);
    if (isErr) void offerTrim();
  };
  const { sendChatMessage: sendSourceChat, refreshPendingProposals } = sourceChat({
    activeSourceRef, mountedRef, activeSourceIdRef, setPendingProposals, chatInputRef, streamingRef, streamingScopeRef, bgRunningRef, sendingLockRef, preSendLockRef, lockGenRef, markRunSettled, agentId, requestExclusions, setMobilePane, shortcutReview: sendDirectly, streamGenRef, setChatInput, setRequestExclusions, setNextChips, setMessages, setStreaming, setPreparingChat, setApprovalWaiting, setStreamDraft, setStatusNote, setRunId, setLastRunSec, onNotify: notifyChat, listPending,
    saveFirst: () => retryPendingSourceSave(true),
  });
  const sendChatMessage: typeof sendSourceChat = (override, split, origin, excludeItems) => {
    const id = activeSourceIdRef.current;
    const message = (override ?? chatInputRef.current).trim();
    if (id && message && !streamingRef.current && !bgRunningRef.current && !sendingLockRef.current) {
      shortcutReview.settle(null);
      sentRef.current = { mode: 'source_chat', scope_key: `source:${id}`, source_id: id, message, agent: agentId,
        exclude_items: excludeItems ?? requestExclusions, ...(split ? { split_mode: true } : {}) };
    }
    return sendSourceChat(override, split, origin, excludeItems);
  };
  useEffect(() => {
    if (!interview || interview === startedInterview.current || activeSource?.id !== interview) return;
    startedInterview.current = interview;
    onInterviewHandled?.();
    setMobilePane('chat');
    void sendChatMessage(INTERVIEW_START, false, 'home');
  }, [interview, activeSource?.id, onInterviewHandled, sendChatMessage]);

  const splitDrafts = pendingProposals.filter((pp) => pp.kind === 'v3-new-source');
  // 다음 일은 대화에 남아 있는 답에서 그때그때 읽는다. 카드를 다시 열거나 뒤에서 답이 끝나도 같은 것이 보이게
  const nextSteps = useMemo(() => latestSuggestions(messages), [messages]);
  const splitFollowUps = useMemo(() => {
    const at = messages.map((m) => Boolean(splitNoteOf(m))).lastIndexOf(true);
    if (at < 0) return [];
    const asked = new Set(messages.slice(at).filter((m) => m.role === 'user').map((m) => (m.text || '').trim()));
    return suggestionsIn(messages[at]).filter((s) => !asked.has(s.prompt));
  }, [messages]);

  /** 제안을 누르면 대화를 펴고 그 말을 부탁한다. 전체 분리를 권한 것이면 카드 나누기로 보낸다. */
  const runSuggestion = (prompt: string) => {
    const raw = (activeSourceRef.current?.blocks?.raw_text || '').trim();
    const split = asksToSplit(prompt) && !splitDrafts.length && Array.from(raw).length >= SPLIT_MIN;
    setMobilePane('chat');
    void sendChatMessage(split ? SPLIT_ASK : prompt, split);
  };

  /** 가져오기 목록의 '전체 분리 · 정리하기': 그 카드를 열고, 다 열린 뒤에 시작한다. */
  const openAndSplit = async (id: string) => {
    splitOnOpenRef.current = id;
    await openSource(id, true);
    if (activeSourceIdRef.current !== id && splitOnOpenRef.current === id) splitOnOpenRef.current = null;
  };
  useEffect(() => {
    if (!activeId || splitOnOpenRef.current !== activeId) return;
    splitOnOpenRef.current = null;
    if (splitDrafts.length) onNotify(`이 카드에서 나눈 초안 ${splitDrafts.length}장이 아직 남아 있어요. 먼저 정해 주세요.`);
    else if (isScopeRunningInBg(`source:${activeId}`)) onNotify('이 카드의 답을 AI가 아직 쓰고 있어요. 끝나면 여기에 보여요.');
    else void sendChatMessage(SPLIT_ASK, true);
  }, [activeId]);

  const bumpFieldSeq = (key: string) => {
    fieldSeqRef.current[key] = (fieldSeqRef.current[key] || 0) + 1;
  };

  const mergeSourceFromServer = (
    prev: SourceItem | null,
    saved: SourceItem,
    sentSeqs: Record<string, number>
  ): SourceItem => {
    if (!prev || prev.id !== saved.id) return saved;
    const next: SourceItem = { ...saved, blocks: { ...(saved.blocks || {}) } };
    for (const f of ['title', 'org', 'period'] as const) {
      const stillDirty = dirtyMetaFieldsRef.current.has(f);
      // 커서만 있는 칸은 서버 값을 받는다. 입력칸의 글은 SourceMetaFields 가 지킨다.
      const editedDuringSave = (fieldSeqRef.current[f] || 0) !== (sentSeqs[f] || 0);
      if (stillDirty || editedDuringSave) {
        next[f] = dirtyMetaFieldsRef.current.get(f) ?? prev[f];
      }
    }
    const allBlockKeys = new Set([...Object.keys(prev.blocks || {}), ...Object.keys(saved.blocks || {})]);
    for (const bk of allBlockKeys) {
      const seqKey = `block:${bk}`;
      // 치는 중인 글은 칸이 스스로 지킨다. 바탕 글은 서버 것으로 두어, Esc 로 돌아갈 때 저장된 글이 보이게 한다
      const editedDuringSave = (fieldSeqRef.current[seqKey] || 0) !== (sentSeqs[seqKey] || 0);
      if (editedDuringSave && prev.blocks && bk in prev.blocks) {
        next.blocks[bk] = prev.blocks[bk];
      }
    }
    if ((fieldSeqRef.current.tags || 0) !== (sentSeqs.tags || 0)) {
      next.tags = prev.tags;
    }
    if ((fieldSeqRef.current.status || 0) !== (sentSeqs.status || 0)) {
      next.status = prev.status;
    }
    if ((fieldSeqRef.current.kind || 0) !== (sentSeqs.kind || 0)) {
      next.kind = prev.kind;
    }
    const files = filesSeenRef.current;
    if (files.id === saved.id && olderOutputVersion(saved.updated_at, files.at)) next.attachments = prev.attachments;
    return next;
  };

  const showSourceConflict = (sourceId: string, current: SourceItem, silent = false) => {
    if (activeSourceIdRef.current !== sourceId) {
      if (!silent) onNotify('앞서 열었던 카드를 다른 창에서 고쳐 저장하지 못했어요. 그 카드를 다시 열어 확인해 주세요.', true);
      return;
    }
    const next = { sourceId, current };
    sourceConflictRef.current = next;
    setSourceConflict(next);
    setSaveState('failed');
    setSaveErrorHint('다른 창에서 더 나중에 저장한 글이 있어요.');
    if (!silent) onNotify('다른 창에서 더 나중에 저장한 글이 있어요. 위 안내에서 어느 쪽을 남길지 골라 주세요.', true);
  };

  const updateActiveField = async (
    patch: Partial<SourceItem>,
    opts?: { silent?: boolean; forceExpectedUpdatedAt?: string }
  ): Promise<boolean> => {
    const cur = activeSourceRef.current;
    if (!cur) return false;
    if (sourceConflictRef.current?.sourceId === cur.id && !opts?.forceExpectedUpdatedAt) {
      pendingPatchRef.current = mergePendingPatch(pendingPatchRef.current, patch);
      return false;
    }
    const toSend = mergePendingPatch(pendingPatchRef.current, patch);
    pendingPatchRef.current = toSend;
    const mySeq = ++saveSeqRef.current;
    const sentSeqs = { ...fieldSeqRef.current };
    setSaveState('saving');
    setSaveErrorHint('');
    try {
      const saved = await enqueueRecordSave(`source:${cur.id}`, async () => {
        const exp = opts?.forceExpectedUpdatedAt ?? sourceUpdatedAtRef.current[cur.id] ?? cur.updated_at;
        const payload = exp ? { ...toSend, expected_updated_at: exp } : toSend;
        const res = await api.updateSource(cur.id, payload);
        if (res?.updated_at) noteSaved(res);
        return res;
      });
      if (sourceConflictRef.current?.sourceId === cur.id) {
        setSourceConflict(null);
        sourceConflictRef.current = null;
      }
      if (saveSeqRef.current === mySeq) {
        pendingPatchRef.current = null;
        if (!hasUnsavedSourceEdits()) {
          setSaveState('saved');
        }
      }
      if (activeSourceIdRef.current === cur.id) {
        setActiveSource((prev) => {
          const merged = mergeSourceFromServer(prev, saved, sentSeqs);
          activeSourceRef.current = merged;
          return merged;
        });
      }
      void resendNumbers(); // 서버가 살아났거나 겹침을 정리했으니, 저장하지 못한 숫자도 이어서 보낸다
      onRefresh(saved).catch(() => {});
      return true;
    } catch (e: any) {
      if (e instanceof ConflictError && e.current) {
        showSourceConflict(cur.id, e.current as SourceItem, opts?.silent);
        return false;
      }
      const msg = formatSaveError(e, '경험 카드를 저장하지 못했어요.');
      if (activeSourceIdRef.current !== cur.id) {
        if (!opts?.silent) onNotify(msg, true);
        return false;
      }
      setSaveState('failed');
      setSaveErrorHint(msg);
      if (!opts?.silent) onNotify(msg, true);
      return false;
    }
  };
  updateActiveFieldRef.current = updateActiveField;

  const hasTypedDrafts = () => dirtyMetaFieldsRef.current.size > 0 || Object.keys(dirtyBlockDraftsRef.current).length > 0;

  const savedNumbers = (id: string): { at: string; list: SourceNumber[] } => {
    const cur = activeSourceRef.current?.id === id ? activeSourceRef.current : null;
    return savedNumbersRef.current[id] ?? { at: sourceUpdatedAtRef.current[id] ?? cur?.updated_at ?? '', list: cur?.numbers ?? [] };
  };

  /**
   * 숫자 고침 하나를 저장한다. 저장의 줄에서 차례가 왔을 때 부르며, 누를 때의 목록이 아니라 그때 저장돼 있는 목록에 그 일만 한다.
   * 앞서 누른 것, 받은 초안이 더한 숫자, 다른 창이 고친 숫자가 되돌아가지 않게.
   * 다른 창과 겹치면 줄을 비우지 않고 지금 저장된 목록에 다시 한다. 보고 있던 그 숫자가 바뀌었을 때만 묻는다.
   * 저장을 기다리는 다른 글이 있으면 그 글도 겹쳤을 수 있으니 하지 않는다(그때는 위 안내에서 고른다).
   */
  const sendNumbers = async ({ id, edit }: NumberJob): Promise<NumberSaved> => {
    let { at, list } = savedNumbers(id);
    let row = edit.row;
    let behind: ConflictError | null = null;
    for (let tries = 0; ; tries++) {
      const otherText = hasTypedDrafts() || Boolean(pendingPatchRef.current);
      if (behind && (otherText || sourceConflictRef.current || activeSourceIdRef.current !== id)) throw behind;
      if (!mayRedo({ ...edit, row }, list)) {
        if (!edit.form && row && placeOf(list, row) < 0) onNotify('이미 지운 숫자예요.');
        if (behind) {
          noteSaved(behind.current);
          showSaved(behind.current, { ...fieldSeqRef.current });
        }
        return 'kept';
      }
      row = row && list[placeOf(list, row)];
      const seqs = { ...fieldSeqRef.current };
      try {
        const res = await api.updateSource(id, { numbers: edit.apply(list), expected_updated_at: at });
        // 다른 창의 글이 끼어 있고 여기서도 글을 치고 있으면 글의 판은 올리지 않아, 그 글을 저장할 때 겹쳤는지 다시 본다
        if (sourceUpdatedAtRef.current[id] === at || !(hasTypedDrafts() || pendingPatchRef.current)) noteSaved(res);
        else noteNumbers(res);
        showSaved(res, seqs);
        onRefresh(res).catch(() => {});
        return 'saved';
      } catch (e) {
        if (!(e instanceof ConflictError) || !e.current) throw e;
        if (tries > 3) throw new Error('다른 창이 숫자를 계속 고치고 있어 저장하지 못했어요. 잠시 뒤에 다시 눌러 주세요.');
        behind = e;
        at = e.current.updated_at;
        list = e.current.numbers || [];
      }
    }
  };

  /**
   * 줄의 단추(확인 표시 · 지우기 · 표에 넣기)를 저장하지 못했으면 남겨 두었다가 다시 보낸다.
   * 적는 칸(form)은 칸이 글을 쥐고 있으니 남기지 않는다(다시 보내면 같은 숫자가 두 번 들어간다).
   */
  const runNumberJob = (job: NumberJob, silent = false): Promise<NumberSaved> => {
    const here = () => activeSourceIdRef.current === job.id;
    const drop = () => { numberJobsRef.current = numberJobsRef.current.filter((j) => j !== job); };
    const keep = () => { if (job.edit.form) drop(); else job.failed = true; };
    if (sourceConflictRef.current?.sourceId === job.id) { // 겹친 글을 어느 쪽으로 할지 고른 뒤에 보낸다
      keep();
      return Promise.resolve('failed');
    }
    job.failed = false;
    setSaveState((was) => (was === 'failed' ? was : 'saving'));
    job.done = enqueueRecordSave(`source:${job.id}`, () => sendNumbers(job)).then(
      (saved) => {
        drop();
        if (here() && !hasUnsavedSourceEdits()) {
          setSaveState('saved');
          setSaveErrorHint('');
        }
        if (saved === 'kept') onRefresh().catch(() => {});
        return saved;
      },
      (e): NumberSaved => {
        keep();
        if (e instanceof ConflictError && e.current) {
          showSourceConflict(job.id, e.current as SourceItem, silent);
          return 'failed';
        }
        const msg = formatSaveError(e, '숫자를 저장하지 못했어요.');
        if (here()) {
          setSaveState('failed');
          setSaveErrorHint(msg);
        }
        if (!silent) onNotify(msg, true);
        return 'failed';
      },
    );
    return job.done;
  };

  const saveNumbers = async (edit: NumberEdit): Promise<NumberSaved> => {
    const id = activeSourceIdRef.current;
    if (!id) return 'failed';
    setConfirmEmptyAlert('');
    const job: NumberJob = { id, edit };
    numberJobsRef.current = [...numberJobsRef.current, job];
    return runNumberJob(job);
  };

  /** 저장하지 못한 숫자 고침을 누른 차례대로 다시 보내고, 나가 있는 것까지 끝나기를 기다린다. 다 저장됐으면 true. */
  const resendNumbers = async (silent = true): Promise<boolean> => {
    await Promise.all(numberJobsRef.current.map((job) => (job.failed ? runNumberJob(job, silent) : job.done)));
    return !numberJobsRef.current.length;
  };

  /** 태그는 누르자마자 화면에 바꿔 둔다. 답을 기다리는 사이에 하나 더 넣어도 앞의 태그가 남게. */
  const changeTags = (change: (tags: string[]) => string[]) => {
    const cur = activeSourceRef.current;
    if (!cur) return;
    const tags = change(cur.tags || []);
    bumpFieldSeq('tags');
    activeSourceRef.current = { ...cur, tags };
    setActiveSource((prev) => (prev && prev.id === cur.id ? { ...prev, tags } : prev));
    void updateActiveField({ tags });
  };

  const handleKindChange = async (nextKind: SourceKind) => {
    const cur = activeSourceRef.current;
    if (!cur || cur.kind === nextKind) return;
    const curSpecs = BLOCK_SPECS[cur.kind] || [];
    const nextKeys = new Set((BLOCK_SPECS[nextKind] || []).map((sp) => sp.key));
    const hiddenFilled = curSpecs.filter((sp) => {
      if (nextKeys.has(sp.key)) return false;
      const val = (dirtyBlockDraftsRef.current[sp.key] ?? cur.blocks?.[sp.key] ?? '').trim();
      if (cur.kind === 'credential' && sp.key === 'category' && val === '경력') return false;
      return val.length > 0;
    });

    const nextLabel = KIND_TABS.find((k) => k.id === nextKind)?.label || nextKind;
    if (hiddenFilled.length > 0) {
      const names = hiddenFilled.map((sp) => sp.label).join(', ');
      const ok = window.confirm(
        `'${nextLabel}' 종류로 바꾸면 지금 적어 둔 칸(${names})이 화면에서 잠시 숨겨져요.\n글은 버리지 않고 그대로 남겨 두어 아래에서 다시 보거나 원래 종류로 되돌릴 수 있어요. 바꿀까요?`
      );
      if (!ok) return;
    }

    (document.activeElement as HTMLElement | null)?.blur?.();
    const unsaved = collectUnsavedPatch();
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    bumpFieldSeq('kind');
    const titlePatch = DEFAULT_TITLES_SET.has((cur.title || '').trim())
      ? { title: defaultTitleForKind(nextKind) }
      : {};
    const combined = mergePendingPatch(unsaved, { kind: nextKind, ...titlePatch });
    const ok = await updateActiveField(combined);
    if (ok) {
      setListKind((now) => followKind(now, nextKind));
      setShowPreservedBlocks(hiddenFilled.length > 0);
      onNotify(`'${nextLabel}' 종류로 바꿨어요. 적어 둔 글은 그대로 남아 있어요.`);
    }
  };

  const formatSourceForCopy = (s: SourceItem | null): string => formatSourceText(s, dirtyBlockDraftsRef.current);

  const handleLoadServerSource = async () => {
    const c = sourceConflictRef.current;
    if (!c || resolvingConflict) return;
    setResolvingConflict(true);
    try {
      // 겹침이 났을 때 받은 글이 아니라 지금 저장된 글을 읽는다(그 뒤에 더 고쳤거나 파일을 붙였을 수 있다)
      const srv = await api.getSource(c.sourceId).then((r) => r.source, () => c.current);
      if (!mountedRef.current || activeSourceIdRef.current !== c.sourceId || sourceConflictRef.current?.sourceId !== c.sourceId) return;
      resetCardEdits();
      noteOpened(srv);
      setActiveSource(srv);
      activeSourceRef.current = srv;
      onRefresh().catch(() => {});
      onNotify('다른 창에 저장된 글을 불러왔어요.');
    } finally {
      if (mountedRef.current) setResolvingConflict(false);
    }
  };

  const handleOverwriteSourceWithMine = async () => {
    const c = sourceConflictRef.current;
    const cur = activeSourceRef.current;
    if (!c || !cur) return;
    const patch = collectUnsavedPatch() || {
      kind: cur.kind,
      title: cur.title,
      org: cur.org,
      period: cur.period,
      status: cur.status,
      blocks: cur.blocks,
      tags: cur.tags,
      numbers: cur.numbers,
    };
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    const ok = await updateActiveField(patch, { forceExpectedUpdatedAt: c.current.updated_at });
    if (ok) onNotify('내 글로 저장했어요.');
  };

  const collectUnsavedPatch = (): Partial<SourceItem> | null => {
    const cur = activeSourceRef.current;
    if (!cur) return null;
    let out: Partial<SourceItem> | null = pendingPatchRef.current ? { ...pendingPatchRef.current } : null;
    if (out?.blocks) out.blocks = { ...out.blocks };
    for (const [k, value] of dirtyMetaFieldsRef.current) {
      out = mergePendingPatch(out, { [k]: value } as Partial<SourceItem>);
    }
    const blkKeys = Object.keys(dirtyBlockDraftsRef.current);
    if (blkKeys.length > 0) {
      out = mergePendingPatch(out, { blocks: { ...dirtyBlockDraftsRef.current } });
    }
    return out;
  };

  const hasUnsavedSourceEdits = (): boolean =>
    Boolean(pendingPatchRef.current) ||
    dirtyMetaFieldsRef.current.size > 0 ||
    Object.keys(dirtyBlockDraftsRef.current).length > 0 ||
    numberJobsRef.current.length > 0;

  const retryPendingSourceSave = async (silent = false): Promise<boolean> => {
    const patch = collectUnsavedPatch();
    if (!patch) {
      if (!(await resendNumbers(silent))) return false;
      // 저장하지 못한 숫자가 적는 칸에 남아 있으면 저장됐다고 하지 않는다. 다른 글은 다 저장됐으니 받기는 막지 않는다
      if (saveStateRef.current !== 'failed' || !isGuardDirty('numbers:')) setSaveState('saved');
      else if (!silent) setSaveErrorHint('숫자 칸에 적은 것이 아직 저장되지 않았어요. 그 칸에서 저장을 다시 눌러 주세요.');
      return true;
    }
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    return (await updateActiveField(patch, { silent })) && resendNumbers(silent);
  };

  useEffect(() => {
    if (!activeId) return;
    return registerSaveGuard(`chat-draft:source:${activeId}`, {
      keptOnMove: true,
      place: '경험 대화 입력칸',
      isDirty: () => Boolean(chatInputRef.current.trim()) && !streamingRef.current,
    });
  }, [activeId]);

  useEffect(() => {
    if (!activeId) return;
    return registerSaveGuard(`source:${activeId}`, {
      isDirty: () => hasUnsavedSourceEdits(),
      isFailed: () => saveStateRef.current === 'failed' && !sourceConflictRef.current,
      isConflicted: () => Boolean(sourceConflictRef.current && sourceConflictRef.current.sourceId === activeId),
      isStreaming: () => streamingRef.current,
      onAbortStreamBeforeLeave: () => {
        if (streamingScopeRef.current) {
          detachActiveStream();
        }
      },
      flushNow: () => retryPendingSourceSave(true),
      flushKeepalive: () => {
        if (sourceConflictRef.current && sourceConflictRef.current.sourceId === activeId) return;
        const cur = activeSourceRef.current;
        const jobs = numberJobsRef.current.filter((job) => !job.edit.form);
        const numbers = jobs.length && cur ? jobs.reduce((list, job) => job.edit.apply(list), savedNumbers(cur.id).list) : null;
        const patch = numbers ? { ...collectUnsavedPatch(), numbers } : collectUnsavedPatch();
        if (cur && patch) {
          const exp = sourceUpdatedAtRef.current[cur.id] ?? cur.updated_at;
          keepalivePut(`/sources/${encodeURIComponent(cur.id)}`, exp ? { ...patch, expected_updated_at: exp } : patch);
        }
      },
      retryFailed: () => retryPendingSourceSave(true),
    });
  }, [activeId]);

  const deleteActive = async () => {
    const cur = activeSourceRef.current;
    if (!cur || deletingSourceId) return;
    setShowMore(false);
    if (!window.confirm(`'${cur.title}' 경험을 삭제할까요? 삭제하기 전 사본은 휴지통 폴더에 보관돼요.${splitDrafts.length ? `\n아직 정하지 않은 나눈 카드 초안 ${splitDrafts.length}장도 함께 사라져요.` : ''}`)) return;
    setDeletingSourceId(cur.id);
    try {
      const scope = `source:${cur.id}`;
      const activeRun = runIdRef.current || getActiveRunForScope(scope)?.run_id;
      if (streamingScopeRef.current === scope || activeRun) {
        void api.cancelStream(scope, activeRun).finally(() => markRunSettled(activeRun));
      }
      await api.deleteSource(cur.id);
      if (activeSourceIdRef.current === cur.id) {
        // 지운 기록 대신 그 옆 기록으로 초점을 보낸다. 없으면 '새 경험'이 받는다
        const at = railSources.findIndex((s) => s.id === cur.id);
        focusListIdRef.current = (railSources[at + 1] || railSources[at - 1] || cur).id;
        closeCard();
      }
      await onRefresh();
      onNotify('경험을 삭제했어요. 사본은 휴지통 폴더에 남아 있어요.');
    } catch (e: any) {
      onNotify(formatSaveError(e, '경험을 삭제하지 못했어요.'), true);
    } finally {
      if (mountedRef.current) setDeletingSourceId((prev) => (prev === cur.id ? null : prev));
    }
  };

  const toggleChat = () => {
    if (chatOpen) {
      chatManuallyClosedRef.current = true;
      setChatOpen(false);
      return;
    }
    chatManuallyClosedRef.current = false;
    setMobilePane('chat');
    window.requestAnimationFrame(() => document.getElementById('fix4a-source-chat-input')?.focus());
  };

  const activeExtractWarning = activeSource ? extractWarningBySource[activeSource.id] || '' : '';
  const setAttExtractWarningForActive: React.Dispatch<React.SetStateAction<string>> = useCallback(
    (next) => {
      const id = activeSourceIdRef.current;
      if (!id) return;
      const cur = extractWarningBySource[id] || '';
      const resolved = typeof next === 'function' ? next(cur) : next;
      setSourceExtractWarning(id, resolved);
    },
    [extractWarningBySource, setSourceExtractWarning]
  );

  // ==================== 상세: 기록 편집이 가운데, 대화는 옆칸 ====================
  if (activeId && activeSource) {
    const { specs, rawTextValue, combinedResultQual, candidateNumbers, preservedEntries, hasAnyContentForConfirm } = deriveCard(activeSource);
    const currentKindLabel = KIND_TABS.find((k) => k.id === activeSource.kind)?.label || '경험';
    const streamView = splitStreamingDraft(streamDraft);
    const curRailIdx = railSources.findIndex((s) => s.id === activeSource.id);
    const prevRailId = curRailIdx > 0 ? railSources[curRailIdx - 1].id : null;
    const nextRailId = curRailIdx >= 0 && curRailIdx < railSources.length - 1 ? railSources[curRailIdx + 1].id : null;

    const sourcePendingCards = pendingProposals.filter((pp) => pp.kind === 'v3-source-card');
    const splitNotes = messages.filter((m) => splitDrafts.some((d) => d.message_id === m.id)).flatMap((m) => splitNoteOf(m) || []);

    // 경험 카드: summary/context/decision/action -> [바뀐 모습(글) + 숫자와 근거] -> insight
    const experienceTopSpecs = activeSource.kind === 'experience' ? specs.filter((s) => s.key !== 'result_qual' && s.key !== 'insight') : specs;
    const experienceResultSpec = activeSource.kind === 'experience' ? specs.find((s) => s.key === 'result_qual') : null;
    const experienceBottomSpecs = activeSource.kind === 'experience' ? specs.filter((s) => s.key === 'insight') : [];

    const handleQuickAddCandidateNumber = async (tok: string) => {
      const cur = activeSourceRef.current;
      if (!cur) return;
      // 저장을 기다리는 사이 한 번 더 눌러도 두 번 들어가지 않게
      const saved = await saveNumbers({
        apply: (list) => list.some((n) => n.value === tok && !n.meaning && !n.basis) ? list : [
          ...list,
          {
            id: '',
            value: tok,
            meaning: '',
            basis: '',
            checked: '확인 필요',
            public: '그대로 써도 됨',
          },
        ],
      });
      if (saved === 'saved') {
        setConfirmEmptyAlert('');
        onNotify(`'${tok}'을 숫자 표에 '확인 필요'로 넣었어요. 어떻게 쟀는지 적어 확인해 주세요.`);
      }
    };

    return (
      <div className="fix4a-detail-shell xp-detail">
        <div className="xp-bar">
          <button type="button" className="xp-back" onClick={() => void leaveToList()} aria-label="목록으로">
            <ArrowLeft size={19} aria-hidden="true" /> <span>내 경험</span>
          </button>

          {railSources.length > 1 && (
            <div className="xp-pop xp-pop-list" ref={railWrapRef}>
              <button
                ref={railButtonRef}
                type="button"
                className="xp-switch"
                aria-label="다른 기록 열기"
                aria-expanded={showQuickRail}
                aria-controls="xp-switcher"
                onClick={() => setShowQuickRail((v) => !v)}
              >
                <span>다른 기록</span> <ChevronDown size={17} aria-hidden="true" />
              </button>
              {showQuickRail && (
                <SourceQuickRail
                  sources={railSources}
                  activeId={activeSource.id}
                  kindLabel={listKind === 'all' ? '모든 기록' : currentKindLabel}
                  openingId={openingSourceId}
                  runningSourceIds={runningSourceIds}
                  onSelect={handleRailSelect}
                  onCollapse={handleCollapseRail}
                />
              )}
            </div>
          )}

          {openingSourceId && openingSourceId !== activeSource.id && (
            <Activity className="xp-bar-activity" label="기록 여는 중" />
          )}
          {deletingSourceId === activeSource.id && (
            <Activity className="xp-bar-activity" label="경험 삭제하는 중" />
          )}

          <span className="xp-save">
            <SaveStatusBadge status={saveState} errorHint={saveErrorHint} onRetry={() => void retryPendingSourceSave(false)} />
          </span>

          {railSources.length > 1 && (
            <div className="xp-step" role="group" aria-label="이전·다음 경험 이동">
              <button type="button" className="xp-icon" disabled={!prevRailId || Boolean(openingSourceId)} aria-busy={Boolean(openingSourceId && openingSourceId === prevRailId)} aria-label="이전 경험" title="이전 경험" onClick={(e) => prevRailId && void stepTo(prevRailId, e.currentTarget)}>
                <ChevronLeft size={20} aria-hidden="true" />
              </button>
              <button type="button" className="xp-icon" disabled={!nextRailId || Boolean(openingSourceId)} aria-busy={Boolean(openingSourceId && openingSourceId === nextRailId)} aria-label="다음 경험" title="다음 경험" onClick={(e) => nextRailId && void stepTo(nextRailId, e.currentTarget)}>
                <ChevronRight size={20} aria-hidden="true" />
              </button>
            </div>
          )}

          <div className="xp-pop" ref={moreWrapRef}>
            <button
              ref={moreButtonRef}
              type="button"
              className="xp-icon"
              aria-label="더보기"
              title="더보기"
              aria-expanded={showMore}
              aria-controls="xp-more-menu"
              onClick={() => setShowMore((v) => !v)}
            >
              <Ellipsis size={20} aria-hidden="true" />
            </button>
            {showMore && (
              <div id="xp-more-menu" className="xp-menu">
                <button type="button" className="is-danger" disabled={deletingSourceId === activeSource.id} aria-busy={deletingSourceId === activeSource.id} onClick={() => void deleteActive()}>
                  {deletingSourceId === activeSource.id ? (
                    <Activity variant="button" label="경험 삭제하는 중" />
                  ) : (
                    <>
                      <Trash2 size={17} aria-hidden="true" /> 경험 삭제
                    </>
                  )}
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            className="xp-chat-toggle"
            aria-expanded={chatOpen}
            aria-busy={!chatOpen && (streaming || bgRunning || preparingChat) && !approvalWaiting}
            onClick={toggleChat}
          >
            {chatOpen ? (
              <>
                <X size={18} aria-hidden="true" /> 대화 닫기
              </>
            ) : approvalWaiting ? (
              <>
                <MessageCircle size={18} aria-hidden="true" /> 승인 기다리는 중
              </>
            ) : streaming || bgRunning || preparingChat ? (
              <Activity variant="button" label="AI가 답하는 중" />
            ) : (
              <>
                <MessageCircle size={18} aria-hidden="true" /> AI와 대화
              </>
            )}
          </button>

          {/* 좁은 화면에서는 기록과 대화를 번갈아 본다 */}
          <div className="xp-panes" role="group" aria-label="볼 화면">
            <button type="button" aria-pressed={mobilePane === 'card'} onClick={() => setMobilePane('card')}>기록</button>
            <button type="button" aria-pressed={mobilePane === 'chat'} onClick={() => setMobilePane('chat')}>AI와 대화</button>
          </div>
        </div>

        <div className={`split-view mobile-show-${mobilePane}${chatOpen ? ' is-chat-open' : ''}`}>
          <SourceChatPane
            {...{ messages, streaming, bgRunning, preparingChat, approvalWaiting, activeSourceIdRef, markRunSettled, activeSource, setMessages, setPendingProposals, setNextChips, onNotify, splitDrafts, sendChatMessage, setChatInput, streamView, statusNote, elapsedSec, lastRunSec, agentId, chatEndRef, nextChips, suggestions: splitDrafts.length > 0 && nextSteps.items.every((s) => splitFollowUps.some((x) => x.prompt === s.prompt)) ? [] : nextSteps.items, suggestionsFrom: nextSteps.from, onRunSuggestion: runSuggestion, shortcutReview, chatInput, setRequestExclusions, cancelReady, streamStartedAtRef, runId }}
          />

          <SourceCardPane
            {...{ saveState, retryPendingSourceSave, showSourceConflict, sourcePendingCards, splitDrafts, splitNotes, splitFollowUps, onRunSuggestion: runSuggestion, firstMessageId: messages[0]?.id, activeSource, onNotify, setMessages, dropPending, refreshPendingProposals, sourceUpdatedAtRef, noteSaved, acceptSaved, acceptFiles, saveNumbers, changeTags, setActiveSource, activeSourceRef, setConfirmEmptyAlert, triggerBlockMorph, onRefresh, sourceConflict, resolvingConflict, formatSourceForCopy, handleLoadServerSource, handleOverwriteSourceWithMine, sourceNumberCheck, handleKindChange, handleMetaFocus, handleMetaDraft, handleMetaCommit, activeSourceIdRef, rawTextValue, streaming: streaming || bgRunning, preparingChat, approvalWaiting, splitting: (streaming || bgRunning) && messages[messages.length - 1]?.text === SPLIT_ASK, setMobilePane, sendChatMessage, morphKeys, flashKeys, dirtyBlockDraftsRef, updateDraftSaveState, bumpFieldSeq, updateActiveField, experienceTopSpecs, experienceResultSpec, combinedResultQual, candidateNumbers, handleQuickAddCandidateNumber, experienceBottomSpecs, preservedEntries, showPreservedBlocks, setShowPreservedBlocks, tagDraft, setTagDraft, attDragActive, attDragDepthRef, setAttDragActive, handleDetailAttachmentsUpload, uploadingAttName: uploadingAttBySource[activeSource.id] || null, attFileInputRef, attExtractWarning: activeExtractWarning, setAttExtractWarning: setAttExtractWarningForActive, confirmEmptyAlert, focusedFieldRef, hasAnyContentForConfirm, collectUnsavedPatch, dirtyMetaFieldsRef }}
          />
        </div>
      </div>
    );
  }

  // ==================== 첫 화면: 이어 쓰기와 모든 기록 ====================
  return (
    <ExperienceDesk
      total={sources.length}
      sources={sources}
      onMore={() => setVisibleCount((n) => Math.min(filtered.length, n + GALLERY_PAGE_SIZE))}
      onOpen={handleOpenCard}
      openingId={openingSourceId}
      runningSourceIds={runningSourceIds}
      creating={creatingSource}
      onCreate={(kind) => void handleCreateNew(kind)}
      showKinds={showCreateKindDialog}
      setShowKinds={setShowCreateKindDialog}
      importInputRef={importFileInputRef}
      onImport={handleBatchFileImport}
      importItems={batchImportItems}
      onDismissImport={dismissBatchImport}
      onOpenImported={(id) => void openSource(id)}
      onSplitImported={(id) => void openAndSplit(id)}
      dragActive={listDragActive}
      dragDepthRef={listDragDepthRef}
      setDragActive={setListDragActive}
      {...{ filtered, visibleCount, loadMoreRef, listKind, setListKind, statusFilter, setStatusFilter, sortBy, setSortBy, searchQuery, setSearchQuery, otherKindMatches, createButtonRef }}
    />
  );
};
