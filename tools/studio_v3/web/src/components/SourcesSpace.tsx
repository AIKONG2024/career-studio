import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  PanelLeftOpen,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api, ConflictError, keepalivePut, streamAI, type StreamPayload } from '../api';
import { RequestMaterialsPreview, useShortcutReview } from './RequestMaterialsPreview';
import { proposalsApi } from '../api_proposals';
import { sourcesExtraApi } from '../api_sources';
import type { ChatMessage, SourceItem, SourceKind } from '../types';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { RichChatText, splitStreamingDraft } from '../utils/text';
import { confirmAndFlushBeforeLeave, enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import {
  extractCandidateNumbersFromText,
  hasSourceProposalChanges,
  titleFromFilename,
} from '../utils/sourceNumbersExtract';
import { LiveBlockEditor } from './LiveMorphText';
import { SourceNumbersSection } from './SourceNumbersSection';
import { NumberCheckBadge } from './NumberCheckBadge';
import { SaveStatusBadge } from './SaveStatusBadge';
import { ConflictBanner } from './ConflictBanner';
import { ProposalUndoBanner } from './ProposalUndoBanner';
import { useSourceLocationSync } from '../utils/locationMemory';
import { onBgRunFinished, subscribeNavigateToRun } from '../utils/bgRunsStore';
import { BrokenAiReply, extractAiReplyIssue, makeLocalIncompleteMessage } from './BrokenAiReply';
import { countOtherKindMatches, filterAndSortSources, type SourceSortKey } from '../utils/sourceSearch';
import { SourceSearchBar } from './SourceSearchBar';
import { SOURCE_KIND_OPTIONS, SourceKindCreateDialog } from './SourceKindCreateDialog';
import { MultiFileImportPanel, type BatchImportItem } from './MultiFileImportPanel';
import { SourceQuickRail } from './SourceQuickRail';
import { SourcePendingProposals } from './SourcePendingProposals';
import { SourceCardItem } from './SourceCardItem';
import { SourceMetaFields } from './SourceMetaFields';
import './Fix3bControls.css';
import './SourceFix4a.css';

interface Props {
  sources: SourceItem[];
  agentId: string;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const KIND_TABS: { id: SourceKind; label: string; emptyHint: string }[] = [
  { id: 'experience', label: '경험 · 프로젝트', emptyHint: '아직 등록된 경험이 없어요. 편하게 첫 경험을 적어 두거나 대화로 정리해 보세요.' },
  { id: 'credential', label: '이력 · 자격', emptyHint: '학력, 경력, 교육, 수상, 자격증을 한 줄씩 정리해 두세요.' },
  { id: 'perspective', label: '내 관점 · 생각', emptyHint: '일하는 원칙, 직무에 끌린 이유, 입사 후 방향을 정리해 두세요.' },
  { id: 'artifact', label: '증빙 · 자료', emptyHint: '포트폴리오나 면접에 꺼내 쓸 이미지, 보고서, 링크를 모아 두세요.' },
];

const BLOCK_SPECS: Record<SourceKind, { key: string; label: string; hint: string; multiline?: boolean }[]> = {
  experience: [
    { key: 'summary', label: '한 줄 핵심', hint: '이 경험을 한 문장으로 요약하면 어떤 일인가요?', multiline: false },
    { key: 'context', label: '배경 · 문제', hint: '원래 무엇이 막혀 있었고, 처음에 가장 막막하거나 헷갈렸던 장면은?' },
    { key: 'decision', label: '핵심 선택과 이유', hint: '처음 시도했다가 바꾼 계기나, 다른 대안 대신 이 방법을 고른 이유는?' },
    { key: 'action', label: '내가 직접 한 행동', hint: '팀 몫과 구분해 내가 직접 기획·설득·실행한 일은 무엇인가요?' },
    {
      key: 'result_qual',
      label: '바뀐 모습(글)',
      hint: '숫자는 아래 표에 따로 적고, 여기에는 달라진 장면·상대 반응·표준 채택 같은 바뀐 모습을 글로 적어 주세요.',
    },
    { key: 'insight', label: '배운 점 · 직무 연결', hint: '이 경험에서 남긴 나만의 기준이나 다른 일에도 써먹을 교훈은?' },
  ],
  credential: [
    { key: 'category', label: '분류', hint: '경력 / 학력 / 교육 / 수상 / 자격·어학', multiline: false },
    { key: 'role', label: '직책 · 전공 · 자격명', hint: '예: 생산실습 인턴 / 산업공학 전공 / ADsP', multiline: false },
    { key: 'detail', label: '세부 내용 · 성과', hint: '주요 활동, 성적, 등급, 특이사항' },
    { key: 'proof', label: '증빙 메모', hint: '성적증명서, 수료증, 자격번호 등', multiline: false },
  ],
  perspective: [
    { key: 'topic', label: '주제', hint: '예: 내가 일하는 기준 / 이 직무를 선택한 이유 / 강점과 약점', multiline: false },
    { key: 'stance', label: '핵심 관점 한 줄', hint: '내가 믿는 원칙이나 입장을 한 문장으로 정리해 보세요.' },
    { key: 'story', label: '그렇게 생각하게 된 근거 경험', hint: '이 관점이 만들어진 실제 계기나 사건' },
    { key: 'future', label: '현업 적용 방향', hint: '실제 팀에 들어가 이 관점을 어떻게 실천할지' },
  ],
  artifact: [
    { key: 'caption', label: '자료 설명', hint: '이 이미지·보고서·링크가 무엇을 보여 주는지 한 줄로 적어 주세요.' },
    { key: 'link_url', label: '링크 주소 (선택)', hint: 'GitHub, 노션, 블로그, 발표 자료 링크', multiline: false },
    { key: 'related_note', label: '어느 경험·역량의 증거인가요?', hint: '연결할 경험 이름이나 면접 때 강조할 포인트' },
  ],
};

const ALL_BLOCK_LABELS: Record<string, string> = (() => {
  const m: Record<string, string> = {
    result_metric: '바뀐 모습(글)',
    raw_text: '가져온 원문 · 내 말',
  };
  for (const list of Object.values(BLOCK_SPECS)) {
    for (const sp of list) m[sp.key] = sp.label;
  }
  return m;
})();

const DEFAULT_TITLES_SET = new Set(['', '새 경험', '새 이력', '새 관점', '새 자료', '새 소스']);
const GALLERY_PAGE_SIZE = 24;

function defaultTitleForKind(kind: SourceKind): string {
  return SOURCE_KIND_OPTIONS.find((o) => o.id === kind)?.defaultTitle || '새 경험';
}

const QUICK_STARTERS: Record<SourceKind, string[]> = {
  experience: [
    '막혀 있던 문제나 비효율을 직접 해결한 경험이 있어요',
    '정확한 숫자는 없지만 협업·설득으로 결과를 바꾼 일이에요',
    '내가 주도해서 처음 기획하거나 만들어 도입한 경험이에요',
  ],
  credential: ['학력이나 경력 한 줄을 정리해 주세요', '자격증이나 수상 내역을 추가하고 싶어요'],
  perspective: ['내가 일할 때 가장 중요하게 보는 기준을 정리해 보고 싶어요', '내 강점과 보완점을 대화로 정리해 주세요'],
  artifact: ['포트폴리오에 넣을 프로젝트 자료를 정리하고 싶어요'],
};

export const SourcesSpace: React.FC<Props> = ({ sources, agentId, onRefresh, onNotify }) => {
  const [filterKind, setFilterKind] = useState<SourceKind>('experience');
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'confirmed' | 'draft'>('all');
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
  const [mobilePane, setMobilePane] = useState<'chat' | 'card'>('chat');

  // 종류 선택 창 (L-142)
  const [showCreateKindDialog, setShowCreateKindDialog] = useState(false);
  const closeCreateKindDialog = useCallback(() => setShowCreateKindDialog(false), []);
  const [creatingSource, setCreatingSource] = useState(false);

  // 여러 파일 한 번에 가져오기 · 끌어 놓기 (L-141, L-050, L-009)
  const [batchImportItems, setBatchImportItems] = useState<BatchImportItem[]>([]);
  const [listDragActive, setListDragActive] = useState(false);
  const listDragDepthRef = useRef(0);
  const importFileInputRef = useRef<HTMLInputElement>(null);

  // 상세 화면 첨부 업로드 상태 · 끌어 놓기 · 추출 경고 (L-050, L-021)
  const [uploadingAttName, setUploadingAttName] = useState<string | null>(null);
  const [attDragActive, setAttDragActive] = useState(false);
  const attDragDepthRef = useRef(0);
  const [attExtractWarning, setAttExtractWarning] = useState('');
  const attFileInputRef = useRef<HTMLInputElement>(null);

  // 왼쪽 좁은 목록 레일 (L-052)
  const [showQuickRail, setShowQuickRail] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1360 : true
  );

  // 종류 변경 뒤 보존된 이전 칸 보기 (L-142) · 빈 카드 확정 경고 (L-143)
  const [showPreservedBlocks, setShowPreservedBlocks] = useState(false);
  const [confirmEmptyAlert, setConfirmEmptyAlert] = useState('');

  // 글자 하나하나 실시간 모핑 트리거 (블록별 morphKey & 하이라이트)
  const [morphKeys, setMorphKeys] = useState<Record<string, number>>({});
  const [flashKeys, setFlashKeys] = useState<Record<string, boolean>>({});

  const [chatInput, setChatInput] = useState('');
  const [requestExclusions, setRequestExclusions] = useState<string[]>([]);
  const shortcutReview = useShortcutReview(`source:${activeId || ''}`);
  useEffect(() => { setRequestExclusions([]); }, [activeId]);
  const [streaming, setStreaming] = useState(false);
  const [cancelReady, setCancelReady] = useState(false);
  const [streamDraft, setStreamDraft] = useState('');
  const [statusNote, setStatusNote] = useState('');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [runId, setRunId] = useState<string | null>(null);
  const [tagDraft, setTagDraft] = useState('');
  const [saveState, setSaveState] = useState<SaveStatus>('saved');
  const [saveErrorHint, setSaveErrorHint] = useState('');
  const [sourceConflict, setSourceConflict] = useState<{ sourceId: string; current: SourceItem } | null>(null);

  const saveStateRef = useRef<SaveStatus>('saved');
  saveStateRef.current = saveState;
  const sourceConflictRef = useRef<{ sourceId: string; current: SourceItem } | null>(null);
  sourceConflictRef.current = sourceConflict;
  const sourceUpdatedAtRef = useRef<Record<string, string>>({});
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
  const runIdRef = useRef<string | null>(runId);
  const streamGenRef = useRef(0);
  const sendingLockRef = useRef(false);
  const streamStartedAtRef = useRef(0);
  activeSourceIdRef.current = activeId;
  streamingRef.current = streaming;
  runIdRef.current = runId;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamGenRef.current += 1;
      if (streamingRef.current && activeSourceIdRef.current) {
        api.detachStream(`source:${activeSourceIdRef.current}`, runIdRef.current);
      }
      // 열기만 하고 아무것도 적지 않은 새 카드는 다른 공간으로 떠날 때도 정리(휴지통 사본 보관)
      if (activeSourceIdRef.current && activeSourceRef.current?.status !== 'confirmed') {
        sourcesExtraApi.cleanupIfEmptyKeepalive(activeSourceIdRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const curId = activeId;
    return () => {
      if (!curId) return;
      streamGenRef.current += 1;
      if (streamingRef.current) {
        api.detachStream(`source:${curId}`, runIdRef.current);
        setStreaming(false);
        setCancelReady(false);
        setRunId(null);
        setStreamDraft('');
        setStatusNote('');
      }
    };
  }, [activeId]);

  useEffect(() => {
    const offFinish = onBgRunFinished((run) => {
      const curId = activeSourceIdRef.current;
      if (!curId || run.scope_key !== `source:${curId}`) return;
      void openSource(curId);
    });
    const offNav = subscribeNavigateToRun((run) => {
      if (run.mode === 'source_chat' && run.source_id) {
        void openSource(run.source_id);
      }
    });
    return () => {
      offFinish();
      offNav();
    };
  }, []);

  useEffect(() => {
    if (!streaming) {
      setElapsedSec(0);
      setCancelReady(false);
      return;
    }
    const started = Date.now();
    streamStartedAtRef.current = started;
    setCancelReady(false);
    const readyTimer = window.setTimeout(() => setCancelReady(true), 650);
    const id = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => {
      window.clearTimeout(readyTimer);
      window.clearInterval(id);
    };
  }, [streaming]);

  useEffect(() => {
    setVisibleCount(GALLERY_PAGE_SIZE);
  }, [filterKind, searchQuery, statusFilter, sortBy]);

  const kindCounts = useMemo(() => {
    const counts: Record<SourceKind, number> = { experience: 0, credential: 0, perspective: 0, artifact: 0 };
    for (let i = 0; i < sources.length; i += 1) {
      const k = sources[i].kind;
      if (k in counts) counts[k] += 1;
    }
    return counts;
  }, [sources]);

  const kindSources = useMemo(() => sources.filter((s) => s.kind === filterKind), [sources, filterKind]);

  const kindSearched = useMemo(() => {
    if (!searchQuery.trim() && sortBy === 'updated') return kindSources;
    return filterAndSortSources(kindSources, searchQuery, sortBy);
  }, [kindSources, searchQuery, sortBy]);

  const { confirmedCount, draftCount } = useMemo(() => {
    let conf = 0;
    for (let i = 0; i < kindSearched.length; i += 1) {
      if (kindSearched[i].status === 'confirmed') conf += 1;
    }
    return { confirmedCount: conf, draftCount: kindSearched.length - conf };
  }, [kindSearched]);

  const filtered = useMemo(() => {
    if (statusFilter === 'all') return kindSearched;
    return kindSearched.filter((s) => (statusFilter === 'confirmed' ? s.status === 'confirmed' : s.status !== 'confirmed'));
  }, [kindSearched, statusFilter]);

  const visibleCards = useMemo(() => filtered.slice(0, visibleCount), [filtered, visibleCount]);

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
  }, [visibleCount, filtered.length]);

  const otherKindMatches = useMemo(
    () => countOtherKindMatches(sources, filterKind, searchQuery),
    [sources, filterKind, searchQuery]
  );

  const activeKind = activeSource?.kind;
  const activeSourceIdVal = activeSource?.id;
  const railSources = useMemo(() => {
    if (!activeKind || !activeSourceIdVal) return kindSources;
    const sameKind = sources.filter((s) => s.kind === activeKind);
    if (sameKind.some((s) => s.id === activeSourceIdVal)) return sameKind;
    return activeSourceRef.current ? [activeSourceRef.current, ...sameKind] : sameKind;
  }, [sources, activeKind, activeSourceIdVal, kindSources]);

  const cleanupLeavingSourceIfEmpty = async (leavingId: string | null) => {
    if (!leavingId) return;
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

  const openSource = async (id: string, focusDetail = false) => {
    try {
      const [r, pend] = await Promise.all([
        api.getSource(id),
        proposalsApi.listPending(`source:${id}`).catch(() => ({ items: [] as PendingProposalItem[] })),
      ]);
      const validPending = (pend.items || []).filter(
        (pp) => !(pp.kind === 'v3-source-card' && !hasSourceProposalChanges(pp.data, r.source))
      );
      if (focusDetail) focusDetailRef.current = 'open';
      setActiveId(id);
      activeSourceIdRef.current = id;
      setActiveSource(r.source);
      activeSourceRef.current = r.source;
      setFilterKind(r.source.kind);
      if (r.source?.updated_at) sourceUpdatedAtRef.current[r.source.id] = r.source.updated_at;
      setSourceConflict(null);
      sourceConflictRef.current = null;
      setMessages(r.chat.messages || []);
      setPendingProposals(validPending);
      setNextChips([]);
      setMorphKeys({});
      setFlashKeys({});
      setAttExtractWarning('');
      setShowPreservedBlocks(false);
      setConfirmEmptyAlert('');
      pendingPatchRef.current = null;
      dirtyMetaFieldsRef.current.clear();
      dirtyBlockDraftsRef.current = {};
      fieldSeqRef.current = {};
      focusedFieldRef.current = null;
      setSaveState('saved');
      setSaveErrorHint('');
      setMobilePane('card');
    } catch (e: any) {
      onNotify(e?.message || '경험 카드를 열지 못했어요.', true);
    }
  };

  const openSourceRef = useRef(openSource);
  openSourceRef.current = openSource;
  const handleOpenCard = useCallback((id: string) => {
    void openSourceRef.current(id, true);
  }, []);
  const handleCollapseRail = useCallback(() => {
    setShowQuickRail(false);
  }, []);

  const handleMetaFocus = useCallback((field: 'title' | 'org' | 'period') => {
    focusedFieldRef.current = field;
  }, []);

  const updateDraftSaveState = useCallback(() => {
    const hasDraft = Boolean(pendingPatchRef.current) || dirtyMetaFieldsRef.current.size > 0 ||
      Object.keys(dirtyBlockDraftsRef.current).length > 0;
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
  const handleMetaCommit = useCallback((field: 'title' | 'org' | 'period', val: string) => {
    if (focusedFieldRef.current === field) focusedFieldRef.current = null;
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
    setActiveId(null);
    activeSourceIdRef.current = null;
    setActiveSource(null);
    activeSourceRef.current = null;
    await cleanupLeavingSourceIfEmpty(leavingId);
  };

  const switchToSource = async (nextId: string) => {
    if (!nextId || nextId === activeSourceIdRef.current) return;
    (document.activeElement as HTMLElement | null)?.blur?.();
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return;
    const leavingId = activeSourceIdRef.current;
    await openSource(nextId);
    await cleanupLeavingSourceIfEmpty(leavingId);
  };

  const switchToSourceRef = useRef(switchToSource);
  switchToSourceRef.current = switchToSource;
  const handleRailSelect = useCallback((id: string) => {
    void switchToSourceRef.current(id);
  }, []);

  useSourceLocationSync({ sources, activeId, openSource });

  useEffect(() => {
    if (activeId && focusDetailRef.current) {
      const titleInput = document.querySelector<HTMLInputElement>('#fix4a-source-title');
      titleInput?.focus();
      if (focusDetailRef.current === 'create') titleInput?.select();
      focusDetailRef.current = null;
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
      setFilterKind(kind);
      await onRefresh();
      focusDetailRef.current = 'create';
      setActiveId(created.id);
      activeSourceIdRef.current = created.id;
      setActiveSource(created);
      activeSourceRef.current = created;
      if (created?.updated_at) sourceUpdatedAtRef.current[created.id] = created.updated_at;
      setSourceConflict(null);
      sourceConflictRef.current = null;
      setMessages([]);
      setChatInput('');
      setPendingProposals([]);
      setNextChips([]);
      setMorphKeys({});
      setFlashKeys({});
      setAttExtractWarning('');
      setShowPreservedBlocks(false);
      setConfirmEmptyAlert('');
      setMobilePane('card');
    } catch (e: any) {
      onNotify(e?.message || '새 경험 카드를 만들지 못했어요.', true);
    } finally {
      setCreatingSource(false);
    }
  };

  // L-141 · L-009 · L-050: 여러 파일을 한 번에 받아 파일마다 경험 카드 + 원본 첨부 + 원문 칸에 저장 (AI 자동 전송 안 함)
  const handleBatchFileImport = async (fileList: FileList | File[] | null | undefined) => {
    if (!fileList) return;
    const files = Array.from(fileList).filter(Boolean);
    if (files.length === 0) return;

    const batch: BatchImportItem[] = files.map((f, idx) => ({
      id: `imp-${Date.now()}-${idx}`,
      filename: f.name,
      status: 'queued',
      message: '차례를 기다리는 중이에요…',
    }));
    setBatchImportItems(batch);

    let okCount = 0;
    let errCount = 0;
    const updateRow = (rowId: string, patch: Partial<BatchImportItem>) => {
      setBatchImportItems((prev) => prev.map((it) => (it.id === rowId ? { ...it, ...patch } : it)));
    };

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const rowId = batch[i].id;
      updateRow(rowId, { status: 'working', message: '파일에서 글자를 읽고 경험 카드를 만드는 중이에요…' });
      try {
        const ext = await api.extractFileText(file);
        const created = await api.createSource({
          kind: filterKind,
          title: titleFromFilename(ext.filename || file.name),
          status: 'draft',
          blocks: { raw_text: ext.text },
        });
        let attNote = '원본 파일도 함께 붙였어요.';
        try {
          await sourcesExtraApi.uploadSourceFileWithInfo(created.id, file);
        } catch (attErr: any) {
          attNote = `원문은 넣었지만 원본 첨부에 실패했어요: ${attErr?.message || '오류'}`;
        }
        okCount += 1;
        updateRow(rowId, {
          status: 'done',
          sourceId: created.id,
          chars: ext.chars,
          message: `${ext.chars.toLocaleString()}자를 ‘가져온 원문 · 내 말’ 칸에 넣었어요. ${attNote}`,
        });
      } catch (e: any) {
        errCount += 1;
        updateRow(rowId, {
          status: 'error',
          message: e?.message || '파일에서 글자를 읽지 못했어요.',
        });
      }
    }

    await onRefresh();
    if (okCount > 0 && errCount === 0) {
      onNotify(`${okCount}개 파일을 경험 카드로 가져왔어요. 각 카드를 열어 ‘대화로 정리하기’를 눌러 보세요.`);
    } else if (okCount > 0 && errCount > 0) {
      onNotify(`${okCount}개 가져오고 ${errCount}개는 실패했어요. 위 목록에서 실패 이유를 확인해 주세요.`, true);
    } else if (errCount > 0) {
      onNotify(`${errCount}개 파일을 가져오지 못했어요. 위 목록에서 이유를 확인해 주세요.`, true);
    }
  };

  const handleDetailAttachmentsUpload = async (fileList: FileList | File[] | null | undefined) => {
    const cur = activeSourceRef.current;
    if (!cur || !fileList) return;
    const files = Array.from(fileList).filter(Boolean);
    if (files.length === 0) return;

    const warnings: string[] = [];
    for (const f of files) {
      setUploadingAttName(f.name);
      try {
        const saved = await sourcesExtraApi.uploadSourceFileWithInfo(cur.id, f);
        const { upload_extract: extractInfo, ...sourceOnly } = saved;
        if (sourceOnly.updated_at) sourceUpdatedAtRef.current[sourceOnly.id] = sourceOnly.updated_at;
        setActiveSource(sourceOnly);
        activeSourceRef.current = sourceOnly;
        setConfirmEmptyAlert('');
        await onRefresh();
        if (extractInfo?.warning) {
          warnings.push(`'${f.name}': ${extractInfo.warning}`);
        } else if (extractInfo?.attempted && extractInfo.chars > 0) {
          onNotify(`'${f.name}' 증빙을 첨부했어요. (${extractInfo.chars.toLocaleString()}자 읽음)`);
        } else {
          onNotify(`'${f.name}' 증빙을 첨부했어요.`);
        }
      } catch (err: any) {
        onNotify(`'${f.name}' 첨부 실패: ${err?.message || '파일을 올리지 못했어요.'}`, true);
      }
    }
    setUploadingAttName(null);
    if (warnings.length > 0) {
      const joined = warnings.join(' ');
      setAttExtractWarning(joined);
      onNotify(joined);
    }
  };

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

  const refreshPendingProposals = async (sid: string): Promise<{ added: number; skippedEmpty: number }> => {
    try {
      const pend = await proposalsApi.listPending(`source:${sid}`);
      const all = pend.items || [];
      const curSrc = activeSourceRef.current;
      const kept: PendingProposalItem[] = [];
      let skippedEmpty = 0;

      for (const pp of all) {
        if (pp.kind === 'v3-source-card' && !hasSourceProposalChanges(pp.data, curSrc)) {
          skippedEmpty += 1;
          proposalsApi
            .decide({
              scope_key: pp.scope_key,
              message_id: pp.message_id,
              proposal_id: pp.proposal_id,
              action: 'discard',
            })
            .catch(() => {});
          continue;
        }
        kept.push(pp);
      }

      if (mountedRef.current && activeSourceIdRef.current === sid) {
        setPendingProposals(kept);
      }
      return { added: kept.length, skippedEmpty };
    } catch {
      return { added: 0, skippedEmpty: 0 };
    }
  };

  const sendChatMessage = async (overrideMsg?: string, sourceOverride?: SourceItem) => {
    const src = sourceOverride || activeSourceRef.current;
    const msg = (overrideMsg !== undefined ? overrideMsg : chatInput).trim();
    if (!src || !msg || streamingRef.current || sendingLockRef.current) return;
    const reqSourceId = src.id;
    const payload: StreamPayload = {
      mode: 'source_chat', scope_key: `source:${reqSourceId}`, source_id: reqSourceId,
      message: msg, agent: agentId, exclude_items: requestExclusions,
    };
    if (overrideMsg !== undefined) {
      setMobilePane('chat');
      const reviewed = await shortcutReview.confirm(payload);
      if (!reviewed || !mountedRef.current || activeSourceIdRef.current !== reqSourceId || streamingRef.current || sendingLockRef.current) return;
      payload.exclude_items = reviewed;
    } else if (shortcutReview.pending) {
      return;
    }
    sendingLockRef.current = true;
    const reqGen = ++streamGenRef.current;
    const isStale = () => !mountedRef.current || activeSourceIdRef.current !== reqSourceId || streamGenRef.current !== reqGen;
    const tempUserMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setChatInput('');
    setRequestExclusions([]);
    setNextChips([]);
    setMessages((prev) => [...prev, { id: tempUserMsgId, role: 'user', text: msg }]);
    setStreaming(true);
    streamingRef.current = true;
    let accStreamDraft = '';
    setStreamDraft('');
    setStatusNote('');
    setRunId(null);

    try {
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
            sendingLockRef.current = false;
            if (isStale()) return;
            setStreaming(false);
            streamingRef.current = false;
            setRunId(null);
            setStreamDraft('');
            setStatusNote('');
            setMessages(res.chat.messages || []);
            const replyIssue = extractAiReplyIssue(res.patches);
            if (replyIssue) {
              onNotify(replyIssue.message, true);
              return;
            }
            const cardPatch = (res.patches || []).find((p) => p.kind === 'v3-source-card');
            if (cardPatch?.data) {
              if (Array.isArray(cardPatch.data.next_chips)) {
                setNextChips(cardPatch.data.next_chips.slice(0, 3));
              }
              const stat = await refreshPendingProposals(reqSourceId);
              if (!isStale()) {
                if (stat.skippedEmpty > 0 && stat.added === 0) {
                  onNotify('지금 카드와 달라진 내용이 없어 새 초안 카드를 만들지 않았어요.');
                } else if (stat.added > 0) {
                  setMobilePane('card');
                  onNotify('AI 초안이 도착했어요. 바뀐 내용을 보고 받기 · 고쳐서 받기 · 버리기를 골라 주세요.');
                }
              }
            }
          },
          onError: (err) => {
            sendingLockRef.current = false;
            if (isStale()) return;
            setStreaming(false);
            streamingRef.current = false;
            setRunId(null);
            setStreamDraft('');
            setStatusNote('');
            if (err.approvalDeclined) {
              setMessages((prev) => prev.filter((m) => m.id !== tempUserMsgId));
              setChatInput((cur) => (cur ? cur : msg));
              onNotify('보내지 않았어요.');
            } else if (err.cancelled) {
              setChatInput((cur) => (cur ? cur : msg));
              onNotify('AI 응답을 중단했어요.');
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
    } finally {
      sendingLockRef.current = false;
    }
  };

  const bumpFieldSeq = (key: string) => {
    fieldSeqRef.current[key] = (fieldSeqRef.current[key] || 0) + 1;
  };

  const mergePendingPatch = (prev: Partial<SourceItem> | null, next: Partial<SourceItem>): Partial<SourceItem> => {
    const merged: Partial<SourceItem> = { ...(prev || {}), ...next };
    if (prev?.blocks || next.blocks) {
      merged.blocks = { ...(prev?.blocks || {}), ...(next.blocks || {}) };
    }
    return merged;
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
      const focused = focusedFieldRef.current === f;
      const editedDuringSave = (fieldSeqRef.current[f] || 0) !== (sentSeqs[f] || 0);
      if (stillDirty || focused || editedDuringSave) {
        next[f] = dirtyMetaFieldsRef.current.get(f) ?? prev[f];
      }
    }
    const allBlockKeys = new Set([...Object.keys(prev.blocks || {}), ...Object.keys(saved.blocks || {})]);
    for (const bk of allBlockKeys) {
      const seqKey = `block:${bk}`;
      const inDraft = bk in dirtyBlockDraftsRef.current;
      const editedDuringSave = (fieldSeqRef.current[seqKey] || 0) !== (sentSeqs[seqKey] || 0);
      if ((inDraft || editedDuringSave) && prev.blocks && bk in prev.blocks) {
        next.blocks[bk] = prev.blocks[bk];
      }
    }
    if ((fieldSeqRef.current.tags || 0) !== (sentSeqs.tags || 0)) {
      next.tags = prev.tags;
    }
    if ((fieldSeqRef.current.numbers || 0) !== (sentSeqs.numbers || 0)) {
      next.numbers = prev.numbers;
    }
    if ((fieldSeqRef.current.status || 0) !== (sentSeqs.status || 0)) {
      next.status = prev.status;
    }
    if ((fieldSeqRef.current.kind || 0) !== (sentSeqs.kind || 0)) {
      next.kind = prev.kind;
    }
    return next;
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
        if (res?.updated_at) sourceUpdatedAtRef.current[cur.id] = res.updated_at;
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
      onRefresh().catch(() => {});
      return true;
    } catch (e: any) {
      if (e instanceof ConflictError && e.current) {
        const nextC = { sourceId: cur.id, current: e.current as SourceItem };
        sourceConflictRef.current = nextC;
        setSourceConflict(nextC);
        setSaveState('failed');
        setSaveErrorHint('다른 창에서 더 나중에 저장한 글이 있어요.');
        if (!opts?.silent) onNotify('다른 창에서 더 나중에 저장한 글이 있어요. 위 안내에서 어느 쪽을 남길지 골라 주세요.', true);
        return false;
      }
      const msg = formatSaveError(e, '경험 카드를 저장하지 못했어요.');
      setSaveState('failed');
      setSaveErrorHint(msg);
      if (!opts?.silent) onNotify(msg, true);
      return false;
    }
  };
  updateActiveFieldRef.current = updateActiveField;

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
        `종류를 '${nextLabel}'(으)로 바꾸면 지금 적어 둔 칸(${names})이 화면에서 잠시 숨겨져요.\n글은 버리지 않고 그대로 남겨 두어 아래에서 다시 보거나 원래 종류로 되돌릴 수 있어요. 바꿀까요?`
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
      setFilterKind(nextKind);
      setShowPreservedBlocks(hiddenFilled.length > 0);
      onNotify(`종류를 '${nextLabel}'(으)로 바꿨어요. 적어 둔 글은 그대로 남아 있어요.`);
    }
  };

  const formatSourceForCopy = (s: SourceItem | null): string => {
    if (!s) return '';
    const lines: string[] = [];
    if (s.title) lines.push(`제목: ${s.title}`);
    if (s.org) lines.push(`소속: ${s.org}`);
    if (s.period) lines.push(`기간: ${s.period}`);
    const specs = BLOCK_SPECS[s.kind] || [];
    for (const sp of specs) {
      const val = (dirtyBlockDraftsRef.current[sp.key] ?? s.blocks?.[sp.key] ?? '').trim();
      if (val) lines.push(`[${sp.label}]\n${val}`);
    }
    return lines.join('\n\n');
  };

  const handleLoadServerSource = () => {
    const c = sourceConflictRef.current;
    if (!c) return;
    const srv = c.current;
    sourceUpdatedAtRef.current[srv.id] = srv.updated_at;
    pendingPatchRef.current = null;
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    sourceConflictRef.current = null;
    setSourceConflict(null);
    setActiveSource(srv);
    activeSourceRef.current = srv;
    setSaveState('saved');
    setSaveErrorHint('');
    onRefresh().catch(() => {});
    onNotify('다른 창에 저장된 글을 불러왔어요.');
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
    Object.keys(dirtyBlockDraftsRef.current).length > 0;

  const retryPendingSourceSave = async (silent = false): Promise<boolean> => {
    const patch = collectUnsavedPatch();
    if (!patch) {
      setSaveState('saved');
      return true;
    }
    dirtyMetaFieldsRef.current.clear();
    dirtyBlockDraftsRef.current = {};
    return updateActiveField(patch, { silent });
  };

  useEffect(() => {
    if (!activeId) return;
    return registerSaveGuard(`source:${activeId}`, {
      isDirty: () => hasUnsavedSourceEdits(),
      isFailed: () => saveStateRef.current === 'failed' && !sourceConflictRef.current,
      isConflicted: () => Boolean(sourceConflictRef.current && sourceConflictRef.current.sourceId === activeId),
      isStreaming: () => streamingRef.current,
      onAbortStreamBeforeLeave: () => {
        if (streamingRef.current && activeSourceIdRef.current) {
          api.cancelStream(`source:${activeSourceIdRef.current}`, runIdRef.current);
        }
      },
      flushNow: () => retryPendingSourceSave(true),
      flushKeepalive: () => {
        if (sourceConflictRef.current && sourceConflictRef.current.sourceId === activeId) return;
        const cur = activeSourceRef.current;
        const patch = collectUnsavedPatch();
        if (cur && patch) {
          const exp = sourceUpdatedAtRef.current[cur.id] ?? cur.updated_at;
          keepalivePut(`/sources/${encodeURIComponent(cur.id)}`, exp ? { ...patch, expected_updated_at: exp } : patch);
        }
      },
      retryFailed: () => retryPendingSourceSave(true),
    });
  }, [activeId]);

  // ==================== VIEW B: 좁은 목록 레일 + 구조화 대화 ↔ 실시간 조립 소스 카드 ====================
  if (activeId && activeSource) {
    const specs = BLOCK_SPECS[activeSource.kind];
    const specKeySet = new Set(specs.map((sp) => sp.key));
    const currentKindLabel = KIND_TABS.find((k) => k.id === activeSource.kind)?.label || '경험';
    const rawTextValue = (activeSource.blocks?.raw_text || '').trim();

    // 경험의 '바뀐 모습(글)' 값 (혹시 메모리상 옛 result_metric이 남아 있어도 한 글자도 놓치지 않고 표시)
    const legacyMetricInMem = activeSource.kind === 'experience' ? (activeSource.blocks?.result_metric || '').trim() : '';
    const rawResultQual = (activeSource.blocks?.result_qual || '').trim();
    const combinedResultQual =
      legacyMetricInMem && !rawResultQual.includes(legacyMetricInMem)
        ? rawResultQual
          ? `${rawResultQual}\n${legacyMetricInMem}`
          : legacyMetricInMem
        : activeSource.blocks?.result_qual || '';

    const candidateNumbers =
      activeSource.kind === 'experience'
        ? extractCandidateNumbersFromText(combinedResultQual, activeSource.numbers || [])
        : [];

    // 종류를 바꾼 뒤 현재 화면 칸에 없는 기존 작성 글 (버리지 않고 보존 표시)
    const preservedEntries = Object.entries(activeSource.blocks || {}).filter(([k, v]) => {
      if (specKeySet.has(k) || k === 'result_metric' || k === 'raw_text') return false;
      const trimmed = String(v || '').trim();
      if (!trimmed) return false;
      if (k === 'category' && trimmed === '경력') return false;
      return true;
    });

    const filledCount = specs.filter((sp) => {
      const val = sp.key === 'result_qual' ? combinedResultQual : activeSource.blocks[sp.key] || '';
      if (activeSource.kind === 'credential' && sp.key === 'category' && val.trim() === '경력') return false;
      return val.trim().length > 0;
    }).length;
    const hasAnyContentForConfirm =
      filledCount > 0 ||
      rawTextValue.length > 0 ||
      preservedEntries.length > 0 ||
      (activeSource.numbers || []).length > 0 ||
      (activeSource.attachments || []).length > 0;

    const streamView = splitStreamingDraft(streamDraft);
    const curRailIdx = railSources.findIndex((s) => s.id === activeSource.id);
    const prevRailId = curRailIdx > 0 ? railSources[curRailIdx - 1].id : null;
    const nextRailId = curRailIdx >= 0 && curRailIdx < railSources.length - 1 ? railSources[curRailIdx + 1].id : null;

    const sourcePendingCards = pendingProposals.filter((pp) => pp.kind === 'v3-source-card');

    // 경험 카드: summary/context/decision/action -> [바뀐 모습(글) + 숫자와 근거] -> insight
    const experienceTopSpecs = activeSource.kind === 'experience' ? specs.filter((s) => s.key !== 'result_qual' && s.key !== 'insight') : specs;
    const experienceResultSpec = activeSource.kind === 'experience' ? specs.find((s) => s.key === 'result_qual') : null;
    const experienceBottomSpecs = activeSource.kind === 'experience' ? specs.filter((s) => s.key === 'insight') : [];

    const renderBlockEditor = (sp: { key: string; label: string; hint: string; multiline?: boolean }, overrideValue?: string) => (
      <LiveBlockEditor
        key={`${activeSource.id}:${sp.key}`}
        label={sp.label}
        hint={sp.hint}
        value={overrideValue !== undefined ? overrideValue : activeSource.blocks[sp.key] || ''}
        morphKey={morphKeys[sp.key] || 0}
        highlighted={Boolean(flashKeys[sp.key])}
        multiline={sp.multiline !== false}
        onDraftChange={(dirty, val) => {
          if (dirty) {
            dirtyBlockDraftsRef.current[sp.key] = val;
            if (confirmEmptyAlert) setConfirmEmptyAlert('');
          } else {
            delete dirtyBlockDraftsRef.current[sp.key];
          }
          updateDraftSaveState();
        }}
        onChange={(nextVal) => {
          bumpFieldSeq(`block:${sp.key}`);
          delete dirtyBlockDraftsRef.current[sp.key];
          setConfirmEmptyAlert('');
          setActiveSource((prev) => {
            if (!prev) return prev;
            const nextBlocks = { ...prev.blocks, [sp.key]: nextVal };
            if (sp.key === 'result_qual') nextBlocks.result_metric = '';
            const next = { ...prev, blocks: nextBlocks };
            activeSourceRef.current = next;
            return next;
          });
          const blockPatch: Record<string, string> = { [sp.key]: nextVal };
          if (sp.key === 'result_qual') blockPatch.result_metric = '';
          void updateActiveField({ blocks: blockPatch });
        }}
      />
    );

    const handleQuickAddCandidateNumber = async (tok: string) => {
      const cur = activeSourceRef.current;
      if (!cur) return;
      bumpFieldSeq('numbers');
      const nextNums = [
        ...(cur.numbers || []),
        {
          id: '',
          value: tok,
          meaning: '',
          basis: '',
          checked: '확인 필요',
          public: '그대로 써도 됨',
        },
      ];
      const ok = await updateActiveField({ numbers: nextNums });
      if (ok) {
        setConfirmEmptyAlert('');
        onNotify(`'${tok}'을 숫자 표에 '확인 필요'로 넣었어요. 어떻게 쟀는지 적어 확인해 주세요.`);
      }
    };

    return (
      <div className="fix4a-detail-shell">
        {showQuickRail && (
          <SourceQuickRail
            sources={railSources}
            activeId={activeSource.id}
            kindLabel={currentKindLabel}
            onSelect={handleRailSelect}
            onCollapse={handleCollapseRail}
          />
        )}

        <div className={`split-view mobile-show-${mobilePane}`}>
          {/* 좁은 화면 전용 전환 바 (<= 980px) */}
          <div className="mobile-pane-bar">
            <button type="button" className="btn ghost sm fix4a-focus-btn" onClick={() => void leaveToList()}>
              <ArrowLeft size={14} aria-hidden="true" /> 목록
            </button>
            <div className="seg">
              <button type="button" className={mobilePane === 'chat' ? 'active' : ''} onClick={() => setMobilePane('chat')}>
                구조화 대화
              </button>
              <button type="button" className={mobilePane === 'card' ? 'active' : ''} onClick={() => setMobilePane('card')}>
                경험 카드 ({filledCount}/{specs.length})
              </button>
            </div>
          </div>

          {/* LEFT: 구조화된 채팅 */}
          <section className="split-left">
            <div className="pane-head">
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="icon-btn fix4a-focus-btn"
                  style={{ minWidth: 28, minHeight: 28 }}
                  onClick={() => void leaveToList()}
                  aria-label="목록으로"
                  title="목록으로 돌아가기"
                >
                  <ArrowLeft size={16} aria-hidden="true" />
                </button>
                {!showQuickRail && (
                  <button
                    type="button"
                    className="fix4a-nav-btn"
                    onClick={() => setShowQuickRail(true)}
                    title="왼쪽에 경험 목록 펼치기"
                  >
                    <PanelLeftOpen size={13} aria-hidden="true" /> 목록 펼치기
                  </button>
                )}
                <strong style={{ fontSize: 13.5 }}>구조화 대화</strong>
                <span className="pill" style={{ fontSize: 12 }}>{filledCount}/{specs.length}칸 채워짐</span>
                {railSources.length > 1 && (
                  <div className="fix4a-nav-group" role="group" aria-label="이전·다음 경험 이동">
                    <button
                      type="button"
                      className="fix4a-nav-btn"
                      disabled={!prevRailId}
                      aria-label="이전 경험"
                      title="이전 경험으로 이동"
                      onClick={() => prevRailId && void switchToSource(prevRailId)}
                    >
                      <ChevronLeft size={13} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="fix4a-nav-btn"
                      disabled={!nextRailId}
                      aria-label="다음 경험"
                      title="다음 경험으로 이동"
                      onClick={() => nextRailId && void switchToSource(nextRailId)}
                    >
                      <ChevronRight size={13} aria-hidden="true" />
                    </button>
                  </div>
                )}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                {messages.length > 0 && !streaming && (
                  <button
                    type="button"
                    className="icon-btn fix4a-focus-btn"
                    style={{ minWidth: 28, minHeight: 28 }}
                    title="대화 기록 비우기 (오른쪽 카드는 그대로 유지돼요)"
                    aria-label="대화 초기화"
                    onClick={async () => {
                      if (!window.confirm('이 경험의 대화 기록만 새로 비울까요? 오른쪽 카드 내용은 그대로 유지돼요.')) return;
                      try {
                        await api.resetChat(`source:${activeSource.id}`);
                        setMessages([]);
                        setPendingProposals([]);
                        setNextChips([]);
                        onNotify('대화를 새로 시작해요.');
                      } catch (e: any) {
                        onNotify(formatSaveError(e, '대화를 비우지 못했어요.'), true);
                      }
                    }}
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                  </button>
                )}
                <button
                  type="button"
                  className="btn sm accent fix3b-focusable"
                  style={{ fontSize: 12, minHeight: 28 }}
                  disabled={streaming}
                  aria-describedby="preserve-polish-hint"
                  title="적어 둔 내 말투와 사실은 그대로 두고, 오탈자와 문장 흐름만 다듬은 AI 초안을 제안해요."
                  onClick={() =>
                    sendChatMessage(
                      '오른쪽 카드에 채워진 사실만 오탈자와 문맥만 가볍게 정리해 초안으로 제안해 주세요. 내가 쓴 생생한 말투·현장 묘사·시행착오 표현은 AI 문체로 바꾸지 말고 그대로 살려 두고, 없는 사실은 절대 넣지 마세요.'
                    )
                  }
                >
                  <Sparkles size={11} aria-hidden="true" /> 내 말 살려 다듬기
                </button>
              </div>
            </div>

            <div id="preserve-polish-hint" className="fix3b-preserve-hint">
              <strong>내 말 살려 다듬기</strong>: 지금 카드에 적은 내 말투와 사실은 그대로 두고, 오탈자와 문장 흐름만 가볍게 다듬은 AI 초안을 제안해요.
            </div>

            <div className="chat-scroll">
              <div className="bubble ai">
                <strong style={{ display: 'block', marginBottom: 4 }}>편하게 말하듯 들려주세요</strong>
                말해 주시면 정리한 초안을 오른쪽 위에 ‘AI 초안’ 카드로 보여 드려요. 내용을 확인하고 ‘받기’를 누르면 카드 칸에 들어가요. 직무나 형식에 맞추려 고민하지 않으셔도 돼요.
              </div>

              {messages.length === 0 && !streaming && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {(QUICK_STARTERS[activeSource.kind] || []).map((st, i) => (
                    <button key={i} type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput(st + ' — ')}>
                      {st}
                    </button>
                  ))}
                </div>
              )}

              {messages.map((m, mi) => {
                const replyIssue = m.role === 'assistant' ? extractAiReplyIssue(m.patches) : null;
                const trimmedText = (m.text || '').trim();
                const hasSourceCardPatch =
                  m.role === 'assistant' &&
                  Array.isArray(m.patches) &&
                  m.patches.some((p) => p.kind === 'v3-source-card');
                // L-051: 빈 AI 말풍선은 렌더링하지 않음 (패치만 왔을 때는 짧은 안내 1줄로 대체)
                if (m.role === 'assistant' && !trimmedText && !replyIssue) {
                  if (!hasSourceCardPatch) return null;
                  return (
                    <div key={m.id} className="bubble ai" style={{ fontSize: 12.5, color: 'var(--soft)' }}>
                      오른쪽 위에 경험 카드 AI 초안을 준비했어요.
                    </div>
                  );
                }
                const prevUser = mi > 0 && messages[mi - 1]?.role === 'user' ? messages[mi - 1].text : '';
                return (
                  <div key={m.id} className={`bubble ${m.role === 'user' ? 'user' : 'ai'}`}>
                    {m.role === 'assistant' ? (
                      <>
                        {trimmedText && <RichChatText text={m.text} hideBrokenFenceFallback={Boolean(replyIssue)} />}
                        {replyIssue && (
                          <BrokenAiReply
                            issue={replyIssue}
                            fallbackRetryMessage={prevUser}
                            disabled={streaming}
                            onRetry={(retryTxt) => {
                              if (retryTxt) void sendChatMessage(retryTxt);
                            }}
                          />
                        )}
                      </>
                    ) : (
                      m.text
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
                        <div style={{ marginTop: 8, display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12, color: 'var(--accent)', fontWeight: 700 }}>
                          <span className="stream-dot" /> 경험 카드 AI 초안을 정리하는 중…
                        </div>
                      )}
                    </>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, color: 'var(--mute)' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                        <span className="stream-dot" />
                        {statusNote || '경험 카드 초안을 정리하고 다음 질문을 준비 중이에요…'}
                        {elapsedSec >= 5 && <span style={{ fontSize: 12, color: 'var(--mute)' }}>({elapsedSec}초)</span>}
                      </span>
                      {elapsedSec >= 60 && (
                        <span style={{ fontSize: 12, color: 'var(--mute)' }}>
                          평소보다 시간이 오래 걸리고 있어요. 필요하면 [중단] 후 다시 보내 보세요.
                        </span>
                      )}
                    </div>
                  )}
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            {nextChips.length > 0 && !streaming && (
              <div className="chat-chips">
                {nextChips.map((c, i) => (
                  <button key={i} type="button" className="chip fix4a-focus-btn" onClick={() => setChatInput(c + ' ')}>
                    ↳ {c}
                  </button>
                ))}
              </div>
            )}

            <RequestMaterialsPreview key={activeSource.id} payload={{ ...(shortcutReview.pending || {
              mode: 'source_chat', scope_key: `source:${activeSource.id}`, source_id: activeSource.id,
              message: chatInput, agent: agentId }), exclude_items: requestExclusions }}
              revision={`${activeSource.updated_at}:${activeSource.attachments.map(a => a.id).join(',')}:${messages.map(m => m.id).join(',')}:${saveState}`}
              disabled={streaming} onExclude={setRequestExclusions}
              shortcut={!!shortcutReview.pending} onShortcut={ids => {
                if (ids === null) setRequestExclusions([]);
                shortcutReview.settle(ids);
              }} />
            <div className="chat-composer">
              <label htmlFor="fix4a-source-chat-input" className="fix3b-sr-only">
                구조화 대화 입력
              </label>
              <textarea
                id="fix4a-source-chat-input"
                className="textarea"
                rows={2}
                style={{ flex: 1, minHeight: 44, maxHeight: 120 }}
                placeholder="기억나는 대로 편하게 적어 보세요 (Enter 전송 · Shift+Enter 줄바꿈)"
                value={chatInput}
                disabled={streaming || !!shortcutReview.pending}
                onChange={(e) => setChatInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return;
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    void sendChatMessage();
                  }
                }}
              />
              {/* L-053: 전송 단추와 중단 단추의 자리를 분리해 더블클릭 취소 방지 */}
              {streaming && (
                <button
                  type="button"
                  className="btn fix4a-focus-btn"
                  disabled={!cancelReady}
                  title={cancelReady ? 'AI 응답을 중단해요' : '방금 보냈어요. 잠시 뒤 중단할 수 있어요'}
                  onClick={() => {
                    if (!cancelReady || Date.now() - streamStartedAtRef.current < 650) return;
                    void api.cancelStream(`source:${activeSource.id}`, runId);
                  }}
                >
                  <Square size={11} aria-hidden="true" /> 중단
                </button>
              )}
              <button
                type="button"
                className="btn solid fix4a-focus-btn"
                disabled={streaming || !!shortcutReview.pending || !chatInput.trim()}
                onClick={() => void sendChatMessage()}
              >
                <Send size={12} aria-hidden="true" /> {streaming ? '응답 중…' : '전송'}
              </button>
            </div>
          </section>

          {/* RIGHT: 잡지형 소스 카드 + AI 초안 받기 카드 */}
          <section className="split-right source-card-pane">
            <div className="source-save-bar">
              <SaveStatusBadge
                status={saveState}
                errorHint={saveErrorHint}
                onRetry={() => void retryPendingSourceSave(false)}
              />
            </div>
            <article className="magazine-sheet">
              <SourcePendingProposals
                proposals={sourcePendingCards}
                currentSource={activeSource}
                blockLabels={ALL_BLOCK_LABELS}
                onError={(msg) => onNotify(msg, true)}
                onDecided={async (proposalId, action, res) => {
                  if (res?.chat?.messages) setMessages(res.chat.messages);
                  setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== proposalId));
                  if (action === 'discard') {
                    onNotify('AI 초안을 버렸어요.');
                    return;
                  }
                  if (res?.result) {
                    const prevBlocks = activeSource.blocks || {};
                    const nextBlocks = res.result.blocks || {};
                    const changed = Object.keys(nextBlocks).filter((k) => (nextBlocks[k] || '') !== (prevBlocks[k] || ''));
                    if (res.result.updated_at) sourceUpdatedAtRef.current[res.result.id] = res.result.updated_at;
                    setActiveSource(res.result);
                    activeSourceRef.current = res.result;
                    setConfirmEmptyAlert('');
                    triggerBlockMorph(changed);
                  }
                  await onRefresh();
                  onNotify(action === 'edit' ? '고친 대로 경험 카드에 저장했어요.' : 'AI 초안을 경험 카드에 저장했어요.');
                }}
              />

              {sourceConflict && sourceConflict.sourceId === activeSource.id && (
                <ConflictBanner
                  serverUpdatedAt={sourceConflict.current.updated_at}
                  serverPreview={formatSourceForCopy(sourceConflict.current)}
                  getMyTextToCopy={() => formatSourceForCopy(activeSourceRef.current)}
                  onLoadServer={handleLoadServerSource}
                  onOverwriteMine={handleOverwriteSourceWithMine}
                  busy={saveState === 'saving'}
                />
              )}

              <ProposalUndoBanner
              scopeKey={`source:${activeSource.id}`}
              watchKey={activeSource.updated_at || ''}
              localDraftKey={JSON.stringify({
                t: activeSource.title,
                o: activeSource.org,
                p: activeSource.period,
                b: activeSource.blocks,
                n: activeSource.numbers,
                g: activeSource.tags,
              })}
              onUndone={async (res) => {
                if (res.result) {
                  if (res.result.updated_at) sourceUpdatedAtRef.current[res.result.id] = res.result.updated_at;
                  setActiveSource(res.result);
                }
                await onRefresh();
              }}
              onNotify={onNotify}
            />

            <NumberCheckBadge report={sourceNumberCheck} />

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10, paddingBottom: 12, borderBottom: '1.5px solid var(--line)' }}>
                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span className={`pill ${activeSource.status === 'confirmed' ? 'pill-ok' : 'pill-accent'}`} style={{ fontSize: 12 }}>
                      {activeSource.status === 'confirmed' ? '확정됨' : '정리 중'}
                    </span>
                    <div className="fix4a-kind-select-wrap">
                      <label htmlFor="fix4a-source-kind" className="fix3b-sort-label">
                        종류
                      </label>
                      <select
                        id="fix4a-source-kind"
                        className="fix4a-kind-select"
                        aria-label="경험 종류"
                        value={activeSource.kind}
                        onChange={(e) => void handleKindChange(e.target.value as SourceKind)}
                      >
                        {KIND_TABS.map((k) => (
                          <option key={k.id} value={k.id}>
                            {k.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <SourceMetaFields
                    sourceId={activeSource.id}
                    updatedAt={activeSource.updated_at || ''}
                    title={activeSource.title}
                    org={activeSource.org}
                    period={activeSource.period}
                    onFocusField={handleMetaFocus}
                    onDraftField={handleMetaDraft}
                    onCommitField={handleMetaCommit}
                  />
                </div>

                <button
                  type="button"
                  className="icon-btn fix4a-focus-btn"
                  style={{ minWidth: 30, minHeight: 30 }}
                  title="경험 삭제 (휴지통에 사본 보관)"
                  aria-label="경험 삭제"
                  onClick={async () => {
                    if (!window.confirm(`'${activeSource.title}' 경험을 삭제할까요? 삭제하기 전 사본은 휴지통 폴더에 보관돼요.`)) return;
                    try {
                      await api.deleteSource(activeSource.id);
                      pendingPatchRef.current = null;
                      setActiveId(null);
                      activeSourceIdRef.current = null;
                      setActiveSource(null);
                      activeSourceRef.current = null;
                      await onRefresh();
                      onNotify('경험을 삭제했어요. 사본은 휴지통 폴더에 남아 있어요.');
                    } catch (e: any) {
                      onNotify(formatSaveError(e, '경험을 삭제하지 못했어요.'), true);
                    }
                  }}
                >
                  <Trash2 size={15} aria-hidden="true" />
                </button>
              </div>

              {/* L-141 · L-009: 기존 파일에서 뽑아 둔 원문('내 말') 칸 + 필요할 때만 '대화로 정리하기' */}
              {rawTextValue && (
                <section className="fix4a-raw-card" aria-label="가져온 원문">
                  <div className="fix4a-raw-head">
                    <span className="fix4a-raw-title">가져온 원문 · 내 말</span>
                    <button
                      type="button"
                      className="btn sm solid fix4a-focus-btn"
                      disabled={streaming}
                      onClick={() => {
                        setMobilePane('chat');
                        void sendChatMessage(
                          '가져온 원문(내 말)에서 확인되는 사실만 뽑아 오른쪽 경험 카드 초안으로 정리해 주세요. 없는 숫자는 넣지 말고, 모자란 핵심 1가지만 물어봐 주세요.'
                        );
                      }}
                    >
                      <Sparkles size={12} aria-hidden="true" /> 대화로 정리하기
                    </button>
                  </div>
                  <p className="fix4a-raw-hint">
                    파일에서 뽑은 원문을 그대로 담아 뒀어요. ‘대화로 정리하기’를 누르면 승인 창을 거쳐 아래 카드 칸으로 나누는 AI 초안을 받을 수 있어요.
                  </p>
                  <LiveBlockEditor
                    key={`${activeSource.id}:raw_text`}
                    label="가져온 원문 · 내 말"
                    hint="파일에서 뽑은 원문이에요. 직접 다듬어도 돼요."
                    value={activeSource.blocks.raw_text || ''}
                    morphKey={morphKeys.raw_text || 0}
                    highlighted={Boolean(flashKeys.raw_text)}
                    multiline
                    collapseThreshold={320}
                    onDraftChange={(dirty, val) => {
                      if (dirty) dirtyBlockDraftsRef.current.raw_text = val;
                      else delete dirtyBlockDraftsRef.current.raw_text;
                      updateDraftSaveState();
                    }}
                    onChange={(nextVal) => {
                      bumpFieldSeq('block:raw_text');
                      delete dirtyBlockDraftsRef.current.raw_text;
                      setActiveSource((prev) => {
                        if (!prev) return prev;
                        const next = { ...prev, blocks: { ...prev.blocks, raw_text: nextVal } };
                        activeSourceRef.current = next;
                        return next;
                      });
                      void updateActiveField({ blocks: { raw_text: nextVal } });
                    }}
                  />
                </section>
              )}

              {/* 실시간 점선 → 실선 모핑 블록들 */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {experienceTopSpecs.map((sp) => renderBlockEditor(sp))}
              </div>

              {/* L-160: 경험 카드에서는 '바뀐 모습(글)' + '숫자와 근거' 표를 한 구역으로 통합 */}
              {activeSource.kind === 'experience' && experienceResultSpec ? (
                <section className="fix4a-result-group" aria-label="바뀐 모습과 숫자">
                  <div className="fix4a-result-group-head">
                    <span className="fix4a-result-group-title">바뀐 모습과 숫자</span>
                    <p className="fix4a-result-group-desc">
                      달라진 장면은 위 글 칸에, 숫자는 아래 표에만 적어 두세요.
                    </p>
                  </div>
                  {renderBlockEditor(experienceResultSpec, combinedResultQual)}
                  <SourceNumbersSection
                    numbers={activeSource.numbers || []}
                    candidateNumbers={candidateNumbers}
                    onQuickAddNumber={handleQuickAddCandidateNumber}
                    onChange={async (nextNumbers) => {
                      bumpFieldSeq('numbers');
                      setConfirmEmptyAlert('');
                      const ok = await updateActiveField({ numbers: nextNumbers });
                      if (!ok) throw new Error(saveErrorHint || '숫자를 저장하지 못했어요.');
                    }}
                  />
                </section>
              ) : null}

              {experienceBottomSpecs.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {experienceBottomSpecs.map((sp) => renderBlockEditor(sp))}
                </div>
              )}

              {/* 경험 외 종류에서는 기존 위치에 숫자와 근거 표 표시 */}
              {activeSource.kind !== 'experience' && (
                <SourceNumbersSection
                  numbers={activeSource.numbers || []}
                  onChange={async (nextNumbers) => {
                    bumpFieldSeq('numbers');
                    setConfirmEmptyAlert('');
                    const ok = await updateActiveField({ numbers: nextNumbers });
                    if (!ok) throw new Error(saveErrorHint || '숫자를 저장하지 못했어요.');
                  }}
                />
              )}

              {/* L-142: 종류를 바꿨을 때 이전 종류에서 적어 둔 글 보존 확인 영역 */}
              {preservedEntries.length > 0 && (
                <section className="fix4a-preserved-blocks" aria-label="다른 종류일 때 적어 둔 글">
                  <button
                    type="button"
                    className="fix4a-preserved-toggle"
                    aria-expanded={showPreservedBlocks}
                    onClick={() => setShowPreservedBlocks((v) => !v)}
                  >
                    {showPreservedBlocks ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                    다른 종류일 때 적어 둔 글 {preservedEntries.length}칸 (지워지지 않고 남아 있어요)
                  </button>
                  {showPreservedBlocks &&
                    preservedEntries.map(([bk, bv]) => (
                      <div key={bk} className="fix4a-preserved-item">
                        <div className="fix4a-preserved-item-label">{ALL_BLOCK_LABELS[bk] || bk}</div>
                        <div>{String(bv)}</div>
                      </div>
                    ))}
                </section>
              )}

              {/* 태그 + 증빙 파일 (끌어 놓기 · 진행 표시 · 추출 경고 · 자판 접근성) */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 6, borderTop: '1px solid var(--rule)' }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                  {activeSource.tags.map((tg) => (
                    <button
                      key={tg}
                      type="button"
                      className="fix4a-tag-btn"
                      title="누르면 태그를 지워요"
                      aria-label={`${tg} 태그 지우기`}
                      onClick={() => {
                        bumpFieldSeq('tags');
                        void updateActiveField({ tags: activeSource.tags.filter((x) => x !== tg) });
                      }}
                    >
                      #{tg} <X size={11} aria-hidden="true" />
                    </button>
                  ))}
                  <label htmlFor="fix4a-source-tag-input" className="fix3b-sr-only">
                    태그 입력
                  </label>
                  <input
                    id="fix4a-source-tag-input"
                    className="input"
                    style={{ width: 185, padding: '4px 9px', fontSize: 12, minHeight: 28 }}
                    placeholder="+ 태그 입력 후 Enter"
                    value={tagDraft}
                    onChange={(e) => setTagDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.nativeEvent.isComposing) return;
                      if (e.key === 'Enter' && tagDraft.trim()) {
                        e.preventDefault();
                        const trimmed = tagDraft.trim();
                        if (!activeSource.tags.includes(trimmed)) {
                          bumpFieldSeq('tags');
                          void updateActiveField({ tags: [...activeSource.tags, trimmed] });
                        }
                        setTagDraft('');
                      }
                    }}
                  />
                </div>

                <div
                  className={`fix4a-att-zone ${attDragActive ? 'fix4a-drop-active' : ''}`}
                  onDragEnter={(e) => {
                    e.preventDefault();
                    attDragDepthRef.current += 1;
                    setAttDragActive(true);
                  }}
                  onDragOver={(e) => {
                    e.preventDefault();
                  }}
                  onDragLeave={(e) => {
                    e.preventDefault();
                    attDragDepthRef.current = Math.max(0, attDragDepthRef.current - 1);
                    if (attDragDepthRef.current === 0) setAttDragActive(false);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    attDragDepthRef.current = 0;
                    setAttDragActive(false);
                    void handleDetailAttachmentsUpload(e.dataTransfer?.files);
                  }}
                >
                  <div className="fix4a-att-row">
                    {activeSource.attachments.map((att) => (
                      <div key={att.id} className="fix4a-att-chip">
                        {att.is_image ? (
                          <img
                            src={att.url}
                            alt=""
                            style={{ width: 22, height: 22, objectFit: 'cover', border: '1px solid var(--rule)', flexShrink: 0 }}
                          />
                        ) : (
                          <FileText size={13} style={{ color: 'var(--mute)', flexShrink: 0 }} aria-hidden="true" />
                        )}
                        <a
                          href={att.url}
                          target="_blank"
                          rel="noreferrer"
                          className="fix4a-att-link"
                          title={att.name}
                        >
                          {att.name}
                        </a>
                        <button
                          type="button"
                          className="fix4a-att-del"
                          title="첨부 삭제"
                          aria-label={`${att.name} 삭제`}
                          onClick={async () => {
                            if (!window.confirm(`'${att.name}' 첨부 파일을 삭제할까요?`)) return;
                            try {
                              const saved = await api.deleteSourceAttachment(activeSource.id, att.id);
                              setActiveSource(saved);
                              activeSourceRef.current = saved;
                              await onRefresh();
                              onNotify('첨부 파일을 삭제했어요.');
                            } catch (e: any) {
                              onNotify(formatSaveError(e, '첨부 파일을 삭제하지 못했어요.'), true);
                            }
                          }}
                        >
                          <X size={13} aria-hidden="true" />
                        </button>
                      </div>
                    ))}
                    <button
                      type="button"
                      className="btn sm fix4a-focus-btn"
                      style={{ minHeight: 28 }}
                      disabled={Boolean(uploadingAttName)}
                      onClick={() => attFileInputRef.current?.click()}
                    >
                      <Upload size={12} aria-hidden="true" />{' '}
                      {uploadingAttName ? `'${uploadingAttName}' 올리는 중…` : '증빙 이미지·파일 첨부'}
                    </button>
                    <input
                      ref={attFileInputRef}
                      type="file"
                      multiple
                      className="fix3b-sr-only"
                      tabIndex={-1}
                      aria-hidden="true"
                      onChange={(e) => {
                        const fl = e.target.files;
                        if (fl && fl.length > 0) {
                          void handleDetailAttachmentsUpload(Array.from(fl));
                        }
                        e.target.value = '';
                      }}
                    />
                    <span style={{ fontSize: 12, color: 'var(--mute)' }}>
                      {attDragActive ? '여기에 놓으면 바로 첨부돼요.' : '파일을 이곳에 끌어 놓아도 첨부할 수 있어요.'}
                    </span>
                  </div>

                  {attExtractWarning && (
                    <div className="fix4a-att-warning" role="status">
                      <span>{attExtractWarning}</span>
                      <button
                        type="button"
                        className="fix4a-att-del"
                        aria-label="안내 닫기"
                        onClick={() => setAttExtractWarning('')}
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {/* L-143: 자동 저장과 확정 표시를 분리 */}
              <div className="fix4a-confirm-bar">
                {confirmEmptyAlert && (
                  <div className="fix4a-confirm-alert" role="alert">
                    {confirmEmptyAlert}
                  </div>
                )}
                <div className="fix4a-confirm-row">
                  <p className="fix4a-confirm-explain">
                    {activeSource.status === 'confirmed'
                      ? '확정으로 표시된 카드예요. 지금도 언제든 고칠 수 있고(자동 저장), 다시 정리 중으로 되돌릴 수 있어요.'
                      : '글은 고칠 때마다 자동으로 저장돼요. 확정으로 표시해 두면 지원할 곳에서 골라 쓸 때 정리 끝난 카드로 먼저 구분할 수 있어요.'}
                  </p>
                  <button
                    type="button"
                    className={`btn fix4a-focus-btn ${activeSource.status === 'confirmed' ? '' : 'solid'}`}
                    style={{ minHeight: 34 }}
                    onClick={async () => {
                      (document.activeElement as HTMLElement | null)?.blur?.();
                      focusedFieldRef.current = null;
                      const cur = activeSourceRef.current || activeSource;
                      const nextSt = cur.status === 'confirmed' ? 'draft' : 'confirmed';
                      if (nextSt === 'confirmed' && !hasAnyContentForConfirm) {
                        const msg = '비어 있는 카드는 아직 확정으로 표시할 수 없어요. 한 칸 이상 내용을 채운 뒤에 다시 눌러 주세요.';
                        setConfirmEmptyAlert(msg);
                        onNotify(msg, true);
                        return;
                      }
                      setConfirmEmptyAlert('');
                      const unsaved = collectUnsavedPatch();
                      dirtyMetaFieldsRef.current.clear();
                      dirtyBlockDraftsRef.current = {};
                      bumpFieldSeq('status');
                      const combined: Partial<SourceItem> = mergePendingPatch(unsaved, { status: nextSt });
                      const ok = await updateActiveField(combined);
                      if (ok) {
                        onNotify(
                          nextSt === 'confirmed'
                            ? `'${activeSourceRef.current?.title || cur.title}' 카드를 확정으로 표시했어요.`
                            : '정리 중 상태로 되돌렸어요.'
                        );
                      }
                    }}
                  >
                    {activeSource.status === 'confirmed' ? (
                      <>
                        <RotateCcw size={13} aria-hidden="true" /> 정리 중으로 되돌리기
                      </>
                    ) : (
                      <>
                        <Check size={13} aria-hidden="true" /> 확정으로 표시
                      </>
                    )}
                  </button>
                </div>
              </div>
            </article>
          </section>
        </div>
      </div>
    );
  }

  // ==================== VIEW A: 초심플 소스 갤러리 ====================
  return (
    <div
      className={`container ${listDragActive ? 'fix4a-drop-active' : ''}`}
      onDragEnter={(e) => {
        e.preventDefault();
        listDragDepthRef.current += 1;
        setListDragActive(true);
      }}
      onDragOver={(e) => {
        e.preventDefault();
      }}
      onDragLeave={(e) => {
        e.preventDefault();
        listDragDepthRef.current = Math.max(0, listDragDepthRef.current - 1);
        if (listDragDepthRef.current === 0) setListDragActive(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        listDragDepthRef.current = 0;
        setListDragActive(false);
        void handleBatchFileImport(e.dataTransfer?.files);
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 14, paddingBottom: 16, borderBottom: '1.5px solid var(--line)' }}>
        <div>
          <h1 className="display-title" style={{ margin: 0, fontSize: 28 }}>내 경험</h1>
          <p style={{ margin: '5px 0 0', fontSize: 13.5, color: 'var(--mute)' }}>
            자소서와 포트폴리오에 들어갈 경험을 차곡차곡 쌓아 두고, 지원할 곳마다 꺼내 조립해요.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn fix4a-focus-btn"
            onClick={() => importFileInputRef.current?.click()}
          >
            <Upload size={13} aria-hidden="true" /> 기존 파일로 추가
          </button>
          <input
            ref={importFileInputRef}
            type="file"
            multiple
            accept=".pdf,.pptx,.docx,.txt,.md,.markdown"
            className="fix3b-sr-only"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(e) => {
              const fl = e.target.files;
              if (fl && fl.length > 0) {
                void handleBatchFileImport(Array.from(fl));
              }
              e.target.value = '';
            }}
          />
          <button
            ref={createButtonRef}
            type="button"
            className="btn solid fix4a-focus-btn"
            onClick={() => setShowCreateKindDialog(true)}
          >
            <Plus size={13} aria-hidden="true" /> 새 경험 만들기
          </button>
        </div>
      </div>

      {listDragActive && (
        <div className="fix4a-drop-banner" role="status">
          <Upload size={15} aria-hidden="true" />
          여기에 파일을 놓으면 파일마다 경험 카드로 추가해요 (AI로 바로 보내지 않아요).
        </div>
      )}

      <MultiFileImportPanel
        items={batchImportItems}
        onOpenSource={(sid) => void openSource(sid)}
        onDismiss={() => setBatchImportItems([])}
      />

      {/* 4종 필터 탭 + 가벼운 검색/상태 필터 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div className="seg" role="tablist" aria-label="경험 종류">
          {KIND_TABS.map((t) => {
            const cnt = kindCounts[t.id] || 0;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={filterKind === t.id}
                className={`fix3b-focusable ${filterKind === t.id ? 'active' : ''}`}
                onClick={() => {
                  setFilterKind(t.id);
                  setSearchQuery('');
                  setStatusFilter('all');
                }}
              >
                {t.label} ({cnt})
              </button>
            );
          })}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <SourceSearchBar
            id="sources-list-search"
            label="경험 찾기"
            value={searchQuery}
            onChange={setSearchQuery}
            placeholder="제목 · 소속 · 내용 · 태그로 찾기"
            style={{ width: 220 }}
          />
          <div className="fix3b-sort-wrap">
            <label htmlFor="sources-sort-select" className="fix3b-sort-label">
              차례
            </label>
            <select
              id="sources-sort-select"
              className="fix3b-sort-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SourceSortKey)}
            >
              <option value="updated">최근에 고친 것</option>
              <option value="title">이름순</option>
              <option value="period">기간순</option>
            </select>
          </div>
          <div className="seg" role="group" aria-label="상태 필터">
            <button type="button" className={`fix3b-focusable ${statusFilter === 'all' ? 'active' : ''}`} onClick={() => setStatusFilter('all')}>
              전체 ({kindSearched.length})
            </button>
            <button type="button" className={`fix3b-focusable ${statusFilter === 'confirmed' ? 'active' : ''}`} onClick={() => setStatusFilter('confirmed')}>
              확정됨 ({confirmedCount})
            </button>
            <button type="button" className={`fix3b-focusable ${statusFilter === 'draft' ? 'active' : ''}`} onClick={() => setStatusFilter('draft')}>
              정리 중 ({draftCount})
            </button>
          </div>
        </div>
      </div>

      {otherKindMatches.total > 0 && (
        <div className="fix3b-other-kind-banner" role="status" aria-live="polite">
          <span>
            다른 종류에서 <strong>{otherKindMatches.total}개</strong> 찾았어요. 누르면 그 갈래로 바로 이동해요.
          </span>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {otherKindMatches.byKind.map((m) => {
              const tab = KIND_TABS.find((t) => t.id === m.kind);
              return (
                <button
                  key={m.kind}
                  type="button"
                  className="fix3b-other-kind-btn"
                  onClick={() => {
                    setFilterKind(m.kind);
                    setStatusFilter('all');
                  }}
                >
                  {tab?.label || m.kind} ({m.count}) 보기 →
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 잡지형 경험 카드 갤러리 (L-048 + L-081 점진 렌더링) */}
      {filtered.length === 0 ? (
        <div className="fix4a-empty-dropzone">
          <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink)' }}>
            {searchQuery || statusFilter !== 'all'
              ? '조건에 맞는 경험이 없어요. 검색어나 상태 필터를 초기화해 보세요.'
              : KIND_TABS.find((t) => t.id === filterKind)?.emptyHint}
          </div>
          {searchQuery || statusFilter !== 'all' ? (
            <button type="button" className="btn fix4a-focus-btn" onClick={() => { setSearchQuery(''); setStatusFilter('all'); }}>
              필터 초기화
            </button>
          ) : (
            <p className="fix4a-empty-dropzone-sub">
              오른쪽 위 <strong>‘새 경험 만들기’</strong>를 눌러 종류를 골라 시작하거나, 예전 자소서·문서 파일 여러 개를 이 화면에 바로 끌어 놓아 한 번에 가져올 수 있어요.
            </p>
          )}
        </div>
      ) : (
        <>
          <div className="source-grid">
            {visibleCards.map((s) => (
              <SourceCardItem key={s.id} source={s} onOpen={handleOpenCard} />
            ))}
          </div>
          {visibleCount < filtered.length && (
            <div
              ref={loadMoreRef}
              style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 10, paddingTop: 6 }}
            >
              <button
                type="button"
                className="btn fix4a-focus-btn"
                onClick={() => setVisibleCount((n) => Math.min(filtered.length, n + GALLERY_PAGE_SIZE))}
              >
                경험 더 보기 ({visibleCards.length}/{filtered.length}개 표시 중)
              </button>
            </div>
          )}
        </>
      )}

      <SourceKindCreateDialog
        open={showCreateKindDialog}
        defaultKind={filterKind}
        busy={creatingSource}
        onSelect={(k) => void handleCreateNew(k)}
        onClose={closeCreateKindDialog}
      />
    </div>
  );
};
