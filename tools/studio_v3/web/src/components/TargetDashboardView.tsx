import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  Check,
  ChevronDown,
  ChevronRight,
  Compass,
  Edit3,
  ExternalLink,
  Info,
  Lightbulb,
  MessageSquare,
  Plus,
  RefreshCw,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react';
import { ConflictBanner } from './ConflictBanner';
import { api, ConflictError, keepalivePut, streamAI, type StreamPayload } from '../api';
import { RequestMaterialsPreview, useShortcutReview } from './RequestMaterialsPreview';
import { proposalsApi } from '../api_proposals';
import type { SourceItem, TargetItem, ThemeMode } from '../types';
import type { PendingProposalItem } from '../types_proposals';
import { extractCompanyPoints } from '../utils/companyPoints';
import { confirmAndFlushBeforeLeave, enqueueRecordSave, formatSaveError, registerSaveGuard, type SaveStatus } from '../utils/saveGuard';
import { onBgRunFinished } from '../utils/bgRunsStore';
import { CollectedSourcesSection } from './CollectedSourcesSection';
import { CashflowTrio, FinancialTrendChart, MatchDonutGauge, RevenueMixChart } from './IntelCharts';
import { ProposalCard } from './ProposalCard';
import { SaveStatusBadge } from './SaveStatusBadge';
import { TargetIntelCheckBanner } from './TargetIntelCheckBanner';
import { BrokenAiReply, extractAiReplyIssue, type AiReplyIssue } from './BrokenAiReply';
import { DashboardSourcePicker } from './DashboardSourcePicker';
import { browserName, type BrowserName, ResearchAvailability, ResearchPriorityNote } from './ResearchAvailability';
import './TargetsExtra.css';

interface Props {
  target: TargetItem;
  sources: SourceItem[];
  jobGroups: { name: string; meaning: string }[];
  agentId: string;
  theme: ThemeMode;
  autoRun?: boolean;
  researchBrowser?: BrowserName;
  onResearchBrowser?: (available: BrowserName) => void;
  onConsumedAutoRun?: () => void;
  onReload: () => Promise<void>;
  onGoWrite: () => void;
  onGoSources?: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function ddayLabel(t: TargetItem): string {
  if (!t.deadline) return '마감 미입력';
  if (/상시|수시/.test(t.deadline)) return '상시채용';
  if (t.dday === null) return t.deadline;
  if (t.dday === 0) return 'D-Day';
  return t.dday > 0 ? `D-${t.dday}` : '마감 지남';
}

export const TargetDashboardView: React.FC<Props> = ({
  target,
  sources,
  jobGroups,
  agentId,
  theme,
  autoRun,
  researchBrowser,
  onResearchBrowser,
  onConsumedAutoRun,
  onReload,
  onGoWrite,
  onGoSources,
  onNotify,
}) => {
  const [running, setRunning] = useState(false);
  const [requestExclusions, setRequestExclusions] = useState<string[]>([]);
  const requestReview = useShortcutReview(`target:${target.id}:intel`);
  useEffect(() => { setRequestExclusions([]); }, [target.id]);
  const [steps, setSteps] = useState<string[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [pendingProposals, setPendingProposals] = useState<PendingProposalItem[]>([]);
  const [showPosting, setShowPosting] = useState(false);
  const [showRawSources, setShowRawSources] = useState(false);
  const [showUserAdder, setShowUserAdder] = useState(false);
  const [postingDraft, setPostingDraft] = useState(target.posting_text || '');
  const [postingSaveState, setPostingSaveState] = useState<SaveStatus>('saved');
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
  const postingTimerRef = useRef<number | null>(null);
  const postingSaveStateRef = useRef<SaveStatus>('saved');
  postingSaveStateRef.current = postingSaveState;

  // 공고 메타 정보(회사명·직무·직무군·마감일·URL) 인라인 수정
  const [editingMeta, setEditingMeta] = useState(false);
  const [metaCo, setMetaCo] = useState(target.company);
  const [metaRole, setMetaRole] = useState(target.role);
  const [metaJg, setMetaJg] = useState(target.job_group || '');
  const [metaDl, setMetaDl] = useState(target.deadline || '');
  const [metaUrl, setMetaUrl] = useState(target.url || '');

  const autoRanRef = useRef(false);
  const mountedRef = useRef(true);
  const targetIdRef = useRef(target.id);
  const runningRef = useRef(running);
  const runIdRef = useRef(runId);
  const streamGenRef = useRef(0);
  targetIdRef.current = target.id;
  runningRef.current = running;
  runIdRef.current = runId;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamGenRef.current += 1;
      if (runningRef.current) {
        api.detachStream(`target:${targetIdRef.current}:intel`, runIdRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const curId = target.id;
    return () => {
      streamGenRef.current += 1;
      if (runningRef.current) {
        api.detachStream(`target:${curId}:intel`, runIdRef.current);
        setRunning(false);
        setRunId(null);
      }
    };
  }, [target.id]);

  useEffect(() => {
    return onBgRunFinished((run) => {
      if (run.scope_key === `target:${target.id}:intel`) {
        void loadPendingIntel(target.id);
      }
    });
  }, [target.id]);

  const lastTargetIdRef = useRef<string | null>(null);
  useEffect(() => {
    const isNewTarget = lastTargetIdRef.current !== target.id;
    lastTargetIdRef.current = target.id;
    if (isNewTarget) {
      if (postingTimerRef.current !== null) window.clearTimeout(postingTimerRef.current);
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
      setMetaDl(target.deadline || '');
      setMetaUrl(target.url || '');
    }
  }, [target.id, target.updated_at, editingMeta]);

  // 다시 열어도 아직 정하지 않은 기업 분석 초안을 카드로 복원
  const loadPendingIntel = async (tid: string) => {
    try {
      const pend = await proposalsApi.listPending(`target:${tid}:intel`);
      if (mountedRef.current && targetIdRef.current === tid) {
        setPendingProposals((pend.items || []).filter((x) => x.kind === 'v3-target-intel'));
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadPendingIntel(target.id);
  }, [target.id]);

  const isDark = theme === 'tomoshibi';
  const intel = target.intel;
  const collected = target.collected;

  const saveMeta = async () => {
    if (!metaCo.trim()) {
      onNotify('회사명은 비워 둘 수 없어요.', true);
      return;
    }
    try {
      await api.updateTarget(metaBase.current, {
        company: metaCo.trim(),
        role: metaRole.trim(),
        job_group: metaJg,
        deadline: metaDl.trim(),
        url: metaUrl.trim(),
      });
      setEditingMeta(false);
      await onReload();
      onNotify('기업 · 공고 정보를 저장했어요.');
    } catch (e: any) {
      if (e instanceof ConflictError) {
        onNotify('다른 창에서 지원 정보를 고쳤어요. 지금 편집한 내용을 따로 복사한 뒤 정보를 다시 열어 주세요.', true);
        await onReload();
        return;
      }
      onNotify(formatSaveError(e, '정보를 저장하지 못했어요.'), true);
    }
  };

  const savePostingNow = async (silent = false): Promise<boolean> => {
    if (postingTimerRef.current !== null) {
      window.clearTimeout(postingTimerRef.current);
      postingTimerRef.current = null;
    }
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
        const updated = await api.updateTarget(postingBase.current, { posting_text: textToSave });
        if (targetIdRef.current !== updated.id) return false;
        postingBase.current = updated;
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
    if (postingTimerRef.current !== null) window.clearTimeout(postingTimerRef.current);
    postingTimerRef.current = window.setTimeout(() => {
      postingTimerRef.current = null;
      void savePostingNow(true);
    }, 800);
  };

  const editingMetaRef = useRef(editingMeta);
  editingMetaRef.current = editingMeta;
  const metaDirtyRef = useRef(false);
  metaDirtyRef.current =
    editingMeta &&
    (metaCo !== target.company ||
      metaRole !== target.role ||
      metaJg !== (target.job_group || '') ||
      metaDl !== (target.deadline || '') ||
      metaUrl !== (target.url || ''));

  useEffect(() => {
    return registerSaveGuard(`dashboard:${target.id}`, {
      isDirty: () => postingDirtyRef.current || metaDirtyRef.current,
      isFailed: () => postingSaveStateRef.current === 'failed' && !postingConflictRef.current,
      isConflicted: () => !!postingConflictRef.current,
      isStreaming: () => runningRef.current,
      onAbortStreamBeforeLeave: () => {
        requestReview.settle(null);
        streamGenRef.current += 1;
        runningRef.current = false;
        setRunning(false);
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
          keepalivePut(`/targets/${encodeURIComponent(target.id)}`, { posting_text: postingDraftRef.current, expected_updated_at: postingBase.current.updated_at });
        }
      },
      retryFailed: () => savePostingNow(true),
    });
  }, [target.id]);

  const [intelReplyIssue, setIntelReplyIssue] = useState<AiReplyIssue | null>(null);

  const runAnalysis = async (reuseCollected = false) => {
    if (running || runningRef.current) return;
    if (metaDirtyRef.current) {
      onNotify('바꾼 회사와 직무 정보를 먼저 저장해 주세요.', true);
      return;
    }
    if (postingConflictRef.current) {
      setShowPosting(true);
      onNotify('겹친 공고 원문을 먼저 확인해 주세요.', true);
      return;
    }
    const reqTargetId = target.id;
    const reqScope = `target:${reqTargetId}:intel`;
    const reqGen = ++streamGenRef.current;
    const isStale = () => !mountedRef.current || targetIdRef.current !== reqTargetId || streamGenRef.current !== reqGen;
    runningRef.current = true;
    setRunning(true);
    setRunId(null);
    setIntelReplyIssue(null);
    setRequestExclusions([]);
    const existingSources = (collected?.sources || []).filter((s: any) => !s?.other_company);
    const willReuse = Boolean(reuseCollected && collected);
    setSteps(
      willReuse
        ? [
            existingSources.length ? `모아 둔 기업 자료 ${existingSources.length}건을 그대로 써요` : '공고 본문과 현재 확보된 자료를 사용해요',
            'AI에게 보낼 자료를 확인해 주세요.',
          ]
        : ['DART · KIND 공시와 최근 실적 · 공식 IR 자료를 모으고 있어요…']
    );
    try {
      if (postingDirtyRef.current) {
        const saved = await savePostingNow(true);
        if (isStale()) return;
        if (!saved || postingDirtyRef.current) throw new Error('공고 원문이 저장되면 다시 분석해 주세요.');
      }
      const postingSeq = postingSeqRef.current;
      let col = collected;
      if (!willReuse) {
        const res = await api.collectTargetIntel(reqTargetId);
        if (isStale()) return;
        col = res.collected;
        if (col) onResearchBrowser?.(browserName(col));
        // 수집으로 DB의 재료가 바뀌었으므로 화면도 최신 자료로 갱신한 뒤 검토한다.
        await onReload();
        if (isStale()) return;
        const c = col?.counts || { dart: 0, kind: 0, fetched_pages: 0 };
        const firstStep =
          col && !browserName(col) && !c.fetched_pages
            ? (col.opendart_enabled ? 'OpenDART에서 받은 자료가 있으면 저장한 공고와 함께 사용해요' : '브라우저가 없어 웹 자료를 받지 못했어요. 저장된 공고와 직접 추가한 자료를 사용해요')
            : `DART ${c.dart}건 · KIND ${c.kind}건 · 실적·공식 원문 ${c.fetched_pages}건을 모았어요`;
        setSteps([
          firstStep,
          'AI에게 보낼 자료를 확인해 주세요.',
        ]);
      }

      const payload: StreamPayload = {
        mode: 'target_intel', scope_key: reqScope, target_id: reqTargetId, agent: agentId,
        message: `${target.company} ${target.role} 공고와 DART·KIND·실적·IR 수집 자료를 바탕으로 기업 분석과 직무 필수 핵심 지식을 정리해 줘.`,
        exclude_items: [],
      };
      const reviewed = await requestReview.confirm(payload);
      if (isStale()) return;
      setRequestExclusions([]);
      if (!reviewed) {
        runningRef.current = false;
        setRunning(false);
        setSteps([]);
        onNotify('AI에 보내지 않았어요. 모아 둔 자료는 다시 쓸 수 있어요.');
        return;
      }
      if (postingDirtyRef.current || postingSeqRef.current !== postingSeq || metaDirtyRef.current ||
          postingBase.current.company !== target.company || postingBase.current.role !== target.role) {
        throw new Error('검토 중 공고나 지원 정보가 바뀌어 보내지 않았어요. 저장한 뒤 다시 분석해 주세요.');
      }
      payload.exclude_items = reviewed;
      setSteps(prev => [...prev.slice(0, -1), `${target.job_group || '지원 직무'} 관점 핵심 포인트와 내 경험 연결 전략을 기업 분석으로 정리하고 있어요…`]);
      let accIntelDraft = '';
      await streamAI(
        payload,
        {
          onMeta: (m) => {
            if (isStale()) return;
            setRunId(m.run_id);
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
            if (isStale()) return;
            runningRef.current = false;
            setRunning(false);
            setRunId(null);
            await loadPendingIntel(reqTargetId);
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
            if (isStale()) return;
            runningRef.current = false;
            setRunning(false);
            setRunId(null);
            const declined =
              Boolean((err as any)?.approvalDeclined) ||
              (Boolean(err?.cancelled) && String(err?.message || '').includes('승인하지 않아 보내지 않았어요'));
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
              };
              setIntelReplyIssue(issue);
              onNotify(err.message || 'AI가 답을 끝내지 못했어요.', true);
            }
          },
        }
      );
    } catch (e: any) {
      if (isStale()) return;
      runningRef.current = false;
      setRunning(false);
      setRunId(null);
      const declined =
        Boolean((e as any)?.approvalDeclined) ||
        (e as any)?.code === 'approval_cancelled' ||
        String(e?.message || '').includes('승인하지 않아 보내지 않았어요');
      if (declined) {
        setIntelReplyIssue(null);
        onNotify('보내지 않았어요.');
        return;
      }
      onNotify(e?.message || '기업 자료를 수집하지 못했어요.', true);
    }
  };

  useEffect(() => {
    if (autoRun && !autoRanRef.current && !intel && !running) {
      autoRanRef.current = true;
      onConsumedAutoRun?.();
      runAnalysis(Boolean(collected));
    }
  }, [autoRun, intel, running]);

  const toggleSourceLink = async (sid: string) => {
    const cur = new Set(target.linked_source_ids || []);
    if (cur.has(sid)) cur.delete(sid);
    else cur.add(sid);
    try {
      await api.updateTarget(target, { linked_source_ids: Array.from(cur) });
      // 사용자가 고친 이력서/포트폴리오 내용은 유지하면서 바뀐 소스만 동기화
      await api.rebuildTargetDocs(target.id, false);
      await onReload();
    } catch (e: any) {
      onNotify(formatSaveError(e, '경험 연결을 저장하지 못했어요.'), true);
    }
  };

  const jumpTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const handleGoWrite = async () => {
    const ok = await confirmAndFlushBeforeLeave();
    if (ok) onGoWrite();
  };

  const openUserAdder = () => {
    setShowRawSources(true);
    setShowUserAdder(true);
    window.setTimeout(() => jumpTo('sec-collected-sources'), 40);
  };

  const handleAbortAnalysis = () => {
    if (requestReview.pending) {
      requestReview.settle(null);
      return;
    }
    if (runIdRef.current) {
      void api.cancelAI(runIdRef.current);
    } else {
      streamGenRef.current += 1;
      setRunning(false);
      setRunId(null);
      api.cancelStream(`target:${target.id}:intel`, null);
      onNotify('기업 분석을 중단했어요.');
    }
  };

  const companyPoints = useMemo(() => extractCompanyPoints(intel), [intel]);
  const companyPointSummary = useMemo(() => {
    const counts = new Map<string, number>();
    for (const pt of companyPoints) {
      counts.set(pt.category, (counts.get(pt.category) || 0) + 1);
    }
    return Array.from(counts.entries())
      .map(([cat, n]) => `${cat} ${n}개`)
      .join(' · ');
  }, [companyPoints]);

  const collectedMatchedCount = (collected?.sources || []).filter((s: any) => !s?.other_company).length;

  const musts = intel?.posting_breakdown?.must_haves || [];
  const nices = intel?.posting_breakdown?.nice_to_haves || [];
  const metCnt = musts.filter((m) => m.match === '충족').length;
  const partCnt = musts.filter((m) => m.match === '보강필요').length;
  const finSeries = intel?.company_summary?.financial_series || [];
  const revMix = intel?.company_summary?.revenue_mix || [];
  const lastFin = finSeries[finSeries.length - 1];
  const cf = intel?.company_summary?.cashflow_health;
  const hasMeaningfulCf = Boolean(
    cf &&
      ([cf.operating, cf.investing, cf.financing].some((v) => v === '+' || v === '-') ||
        (cf.verdict && !/미기재|미확인/.test(cf.verdict)))
  );
  const hasFinChart = finSeries.some((d) => typeof d.revenue_num === 'number' && (d.revenue_num || 0) > 0);
  const hasRevChart = revMix.length > 0;
  const visibleChartCount = (hasFinChart ? 1 : 0) + (hasRevChart ? 1 : 0) + (hasMeaningfulCf ? 1 : 0);
  const hasUserIntel = (collected?.sources || []).some((s: any) => Boolean(s?.user_added || s?.kind === '내가 넣은 자료'));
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
  const kindUrl = collected?.kind_url || 'https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage';
  const sminfoUrl = collected?.sminfo_url || 'https://sminfo.mss.go.kr/';

  return (
    <div className="container">
      {collected?.browser_notice && <p className="panel" role="status">{collected.browser_notice} 직접 추가한 자료와 수집된 자료는 계속 쓸 수 있어요.</p>}
      {/* 상단 기업 헤더 + 공고 정보 수정 + 분석 & 공시 바로가기 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 14, paddingBottom: 16, borderBottom: '1.5px solid var(--line)' }}>
        <div style={{ minWidth: 0, flex: '1 1 360px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <h1 className="display-title" style={{ margin: 0, fontSize: 28 }}>{target.company}</h1>
            <span style={{ fontSize: 15, color: 'var(--soft)', fontWeight: 600 }}>{target.role}</span>
            <button
              type="button"
              className="fix4b-btn"
              onClick={() => setEditingMeta((v) => !v)}
              title="회사명 · 직무 · 직무군 · 마감일 수정"
            >
              <Edit3 size={12} aria-hidden="true" /> 정보 수정
            </button>
          </div>
          <p style={{ margin: '6px 0 0', fontSize: 13.5, color: 'var(--soft)' }}>
            {intel?.company_summary?.one_liner || 'DART(금융감독원 전자공시) · KIND(거래소 공시)와 최근 실적·공식 IR(투자자 정보) 자료를 바탕으로 직무 핵심과 지원 방향을 정리해 드려요.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', alignItems: 'center' }}>
          {intel && (
            <>
              <button
                type="button"
                className="fix4b-btn primary"
                disabled={running || collectedMatchedCount === 0}
                title={collectedMatchedCount === 0 ? '모아 둔 자료가 없어 자료부터 모아야 해요' : '자료를 다시 모으지 않고 모아 둔 자료로 AI 분석만 다시 돌려요'}
                onClick={() => runAnalysis(true)}
              >
                <Sparkles size={13} aria-hidden="true" />
                {running ? '분석 중…' : '모아 둔 자료로 AI만 다시 분석'}
              </button>
              <button
                type="button"
                className="fix4b-btn"
                disabled={running}
                title="DART · KIND와 공식 자료를 새로 모은 뒤 기업 분석을 다시 돌려요 (내가 넣은 자료는 그대로 남아요)"
                onClick={() => runAnalysis(false)}
              >
                <RefreshCw size={12} className={running ? 'spin' : undefined} aria-hidden="true" />
                자료부터 다시 모으기
              </button>
            </>
          )}
          <a href={dartUrl} target="_blank" rel="noreferrer" className="btn sm" style={{ minHeight: 28 }} title="금융감독원 전자공시시스템(DART)">DART <ExternalLink size={10} aria-hidden="true" /></a>
          <a href={kindUrl} target="_blank" rel="noreferrer" className="btn sm" style={{ minHeight: 28 }} title="한국거래소 기업공시채널(KIND)">KIND <ExternalLink size={10} aria-hidden="true" /></a>
          <a href={sminfoUrl} target="_blank" rel="noreferrer" className="btn sm" style={{ minHeight: 28 }} title="비상장·중소기업 현황정보시스템(SMINFO)">SMINFO <ExternalLink size={10} aria-hidden="true" /></a>
        </div>
      </div>

      {(researchBrowser === '' || (researchBrowser === undefined && collected && !browserName(collected))) && <ResearchAvailability />}

      {Boolean(collected?.research_followups?.length) && (
        <p style={{ margin: 0, fontSize: 12.5, color: 'var(--soft)' }}>AI가 추가로 고른 조사 주제 · {collected?.research_followups?.join(' · ')}</p>
      )}
      {collected && 'research_priorities' in collected && <ResearchPriorityNote priorities={collected.research_priorities} />}

      {/* 공고 기본 정보 수정 서랍 (URL 오추출·직무군 변경 대응) */}
      {editingMeta && (
        <section className="panel" style={{ background: 'var(--soft-bg)', gap: 10 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong style={{ fontSize: 13 }}>기업 · 공고 기본 정보 수정</strong>
            <button type="button" className="icon-btn" onClick={() => setEditingMeta(false)} aria-label="닫기">
              <X size={14} aria-hidden="true" />
            </button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 8 }}>
            <div>
              <label htmlFor={`meta-co-${target.id}`} style={{ display: 'block', fontSize: 12, color: 'var(--soft)', marginBottom: 3 }}>회사명</label>
              <input id={`meta-co-${target.id}`} className="input" value={metaCo} onChange={(e) => setMetaCo(e.target.value)} />
            </div>
            <div>
              <label htmlFor={`meta-role-${target.id}`} style={{ display: 'block', fontSize: 12, color: 'var(--soft)', marginBottom: 3 }}>지원 직무</label>
              <input id={`meta-role-${target.id}`} className="input" value={metaRole} onChange={(e) => setMetaRole(e.target.value)} />
            </div>
            <div>
              <label htmlFor={`meta-jg-${target.id}`} style={{ display: 'block', fontSize: 12, color: 'var(--soft)', marginBottom: 3 }}>직무군 (공시 점검 기준)</label>
              <select id={`meta-jg-${target.id}`} className="select" value={metaJg} onChange={(e) => setMetaJg(e.target.value)}>
                <option value="">자동 분류</option>
                {jobGroups.map((jg) => (
                  <option key={jg.name} value={jg.name}>{jg.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`meta-dl-${target.id}`} style={{ display: 'block', fontSize: 12, color: 'var(--soft)', marginBottom: 3 }}>마감일</label>
              <input id={`meta-dl-${target.id}`} className="input" value={metaDl} onChange={(e) => setMetaDl(e.target.value)} placeholder="YYYY-MM-DD 또는 상시채용" />
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 280px' }}>
              <label htmlFor={`meta-url-${target.id}`} style={{ display: 'block', fontSize: 12, color: 'var(--soft)', marginBottom: 3 }}>공고 URL</label>
              <input id={`meta-url-${target.id}`} className="input" value={metaUrl} onChange={(e) => setMetaUrl(e.target.value)} placeholder="https://..." />
            </div>
            <button type="button" className="btn" onClick={() => setEditingMeta(false)}>취소</button>
            <button type="button" className="btn solid" onClick={saveMeta}><Check size={13} aria-hidden="true" /> 저장</button>
          </div>
        </section>
      )}

      {/* 빠른 섹션 이동 칩 (기업 분석 생성 완료 시) */}
      {intel && !running && (
        <div className="jump-bar" aria-label="기업 분석 빠른 이동">
          {(finSeries.length > 0 || revMix.length > 0 || hasMeaningfulCf) && (
            <button type="button" className="chip" onClick={() => jumpTo('sec-viz')}>재무 · 사업 차트</button>
          )}
          <button type="button" className="chip" onClick={() => jumpTo('sec-role')}>직무 필수 핵심</button>
          <button type="button" className="chip" onClick={() => jumpTo('sec-strategy')}>지원 전략 · 요건표</button>
          <button type="button" className="chip" onClick={() => jumpTo('sec-sources')}>연결한 경험 선택 ({target.linked_source_ids.length})</button>
          <button type="button" className="chip" onClick={() => jumpTo('sec-raw')}>공고 원문 · 출처</button>
        </div>
      )}

      {/* 실시간 수집·분석 진행 바 */}
      {running && (
        <div className="live-steps" role="status" aria-live="polite">
          {steps.map((s, i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {i < steps.length - 1 ? <Check size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" /> : <span className="stream-dot" aria-hidden="true" />}
              <span>{s}</span>
            </div>
          ))}
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="button" className="fix4b-btn" onClick={handleAbortAnalysis}>
              <X size={12} aria-hidden="true" /> 중단하기
            </button>
          </div>
        </div>
      )}

      {requestReview.pending && <RequestMaterialsPreview key={target.id}
        payload={{ ...requestReview.pending, exclude_items: requestExclusions }}
        revision={`${target.updated_at}:${collected?.collected_at || ''}`}
        disabled={false} onExclude={setRequestExclusions} shortcut onShortcut={requestReview.settle} />}

      {!running && intelReplyIssue && (
        <BrokenAiReply
          issue={intelReplyIssue}
          disabled={running}
          onRetry={() => void runAnalysis(true)}
        />
      )}

      {/* 아직 정하지 않은 기업 분석 AI 초안 카드 */}
      {pendingProposals.map((pp) => (
        <ProposalCard
          key={pp.proposal_id}
          proposal={pp}
          currentTarget={target}
          sources={sources}
          onError={(msg) => onNotify(msg, true)}
          onDecided={async (action) => {
            setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pp.proposal_id));
            if (action === 'discard') {
              onNotify('기업 분석 초안을 버렸어요.');
              return;
            }
            await onReload();
            onNotify(
              action === 'edit'
                ? '고친 대로 기업 분석과 지원 전략을 저장했어요.'
                : `'${target.company}' 기업 분석과 지원 전략을 저장했어요.`
            );
          }}
        />
      ))}

      {/* 받은 기업 분석의 숫자와 공시 맞춰 보기 결과 (수정 · 확인했어요) */}
      <TargetIntelCheckBanner
        target={target}
        sources={sources}
        running={running}
        onReload={onReload}
        onNotify={onNotify}
      />

      {/* Row 1: 핵심 KPI 4카드 + 적합도 도넛 */}
      <section className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">기업 · 업종</span>
          <span className="kpi-val">{intel?.company_summary?.name || target.company}</span>
          <span className="kpi-sub">{intel?.company_summary?.industry || (target.job_group || '직무 분석 대기')}</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">지원 마감</span>
          <span className="kpi-val" style={{ color: 'var(--accent)' }}>{ddayLabel(target)}</span>
          <span className="kpi-sub">
            {target.deadline || '마감일 확인 필요'}
            {target.url && <> · <a className="inline-action-link" href={target.url} target="_blank" rel="noreferrer">공고 원문 ↗</a></>}
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label" title="DART(금융감독원 전자공시) · IR(투자자 정보)">최근 실적 (DART · IR)</span>
          <span className="kpi-val">
            {lastFin?.revenue_label ? lastFin.revenue_label : intel ? '공시 직접 확인' : '분석 대기'}
          </span>
          <span className="kpi-sub">
            {lastFin
              ? `${lastFin.period}${lastFin.op_label ? ` · 영업이익 ${lastFin.op_label}` : ''}`
              : intel
              ? <>수집 원문 미기재 · <a className="inline-action-link" href={dartUrl} target="_blank" rel="noreferrer">DART ↗</a> · <a className="inline-action-link" href={sminfoUrl} target="_blank" rel="noreferrer">SMINFO ↗</a></>
              : collected
              ? `DART ${collected.counts.dart} · KIND ${collected.counts.kind} · 원문 ${collected.counts.fetched_pages}건`
              : 'DART(전자공시) · KIND(거래소 공시) 자동 수집'}
          </span>
        </div>
        <div className="kpi-card" style={{ justifyContent: 'center' }}>
          <span className="kpi-label">내 경험 요건 적합도</span>
          {musts.length > 0 ? (
            <MatchDonutGauge met={metCnt} partial={partCnt} total={musts.length} />
          ) : (
            <>
              <span className="kpi-val">경험 {target.linked_source_ids.length}개 연결</span>
              <span className="kpi-sub">분석 실행 시 필수 요건별 대조</span>
            </>
          )}
        </div>
      </section>

      {/* 분석 전 안내 (중복 없이 단일 주 동작 단추) */}
      {!intel && !running && (
        <section className="panel" style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, background: 'var(--soft-bg)' }}>
          <div style={{ flex: '1 1 320px' }}>
            <strong style={{ fontSize: 15 }}>기업 분석을 만들어 볼까요?</strong>
            <div style={{ fontSize: 13, color: 'var(--soft)', marginTop: 4 }}>
              DART(금융감독원 전자공시) · KIND(거래소 공시)와 공식 자료를 바탕으로 사업 구조, 매출·영업이익, {target.job_group || '지원 직무'} 핵심 지식과 내 경험 연결 전략을 한 번에 정리해요.
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <button type="button" className="fix4b-btn" onClick={openUserAdder}>
              <Plus size={13} aria-hidden="true" /> 내가 찾은 자료 먼저 더하기
            </button>
            {collected ? (
              <>
                <button type="button" className="fix4b-btn" onClick={() => runAnalysis(false)}>
                  <RefreshCw size={12} aria-hidden="true" /> 자료부터 새로 모으기
                </button>
                <button type="button" className="btn solid" onClick={() => runAnalysis(true)}>
                  <Sparkles size={13} aria-hidden="true" /> {collectedMatchedCount > 0 ? '모아 둔 자료로 기업 분석 시작' : '현재 자료로 기업 분석 시작'}
                </button>
              </>
            ) : (
              <button type="button" className="btn solid" onClick={() => runAnalysis(false)}>
                <Sparkles size={13} aria-hidden="true" /> 기업 분석 시작하기
              </button>
            )}
          </div>
        </section>
      )}

      {/* OpenDART 미연동 안내 (재무 차트·공시 누락 이유를 첫 화면에서 바로 안내, L-011) */}
      {intel && !collected?.opendart_enabled && (
        <section
          className={`dash-info-banner${!hasFinChart ? ' warn' : ''}`}
          role="region"
          aria-label="OpenDART 인증키 안내"
        >
          <div className="dash-info-banner-body">
            <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
              <Info size={14} aria-hidden="true" style={{ color: !hasFinChart ? 'var(--warn)' : 'var(--accent)', flexShrink: 0 }} />
              <span>
                {!hasFinChart
                  ? '재무 차트가 비어 있어요 · OpenDART 인증키가 아직 없어요'
                  : 'OpenDART 인증키를 넣으면 3개년 재무 차트와 최근 공시 12건이 자동으로 들어와요'}
              </span>
            </strong>
            <span className="dash-info-banner-sub">
              OpenDART는 금융감독원이 무료로 열어 둔 기업 공시 데이터예요. 오른쪽 위 ‘⚙ 설정’에서 키를 넣거나, 직접 찾은 사업보고서·실적 자료를 아래에 붙여 넣어 분석에 바로 쓸 수 있어요.
            </span>
          </div>
          <button type="button" className="fix4b-btn" onClick={openUserAdder}>
            <Plus size={13} aria-hidden="true" /> 내가 찾은 자료 더하기
          </button>
        </section>
      )}

      {/* Row 2: 데이터 시각화 차트 (의미 있는 수치/진단이 있을 때만 노출 — 빈 미확인 박스 낭비 차단) */}
      {intel && visibleChartCount > 0 && (
        <section id="sec-viz" className={`viz-grid${visibleChartCount === 1 ? ' single-viz' : ''}`}>
          <FinancialTrendChart data={finSeries} isDark={isDark} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />
          <RevenueMixChart segments={revMix} isDark={isDark} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />
          {hasMeaningfulCf && <CashflowTrio cashflow={cf} sourceNote={vizSourceNote} asOfLabel={vizAsOfLabel} />}
        </section>
      )}

      {/* 대시보드 기업 포인트 → 자소서 쓰기 연결 안내 (L-012) */}
      {intel && companyPoints.length > 0 && (
        <section className="dash-info-banner" role="region" aria-label="기업 포인트와 자소서 연결 안내">
          <div className="dash-info-banner-body">
            <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
              <Compass size={14} aria-hidden="true" style={{ color: 'var(--accent)', flexShrink: 0 }} />
              <span>이 기업 분석에서 뽑은 기업 포인트 {companyPoints.length}개가 ‘2. 서류 작성’ 자소서 화면으로 이어져요</span>
            </strong>
            <span className="dash-info-banner-sub">
              ‘기업 포인트’는 자소서 문항에 녹여 쓸 회사 핵심 사실({companyPointSummary})이에요. ‘2. 서류 작성’ 자소서 화면 왼쪽에서 문항마다 체크해 켜고 끌 수 있어요.
            </span>
          </div>
          <button type="button" className="fix4b-btn primary" onClick={() => void handleGoWrite()}>
            자소서에서 골라 쓰기 <ArrowRight size={13} aria-hidden="true" />
          </button>
        </section>
      )}

      {/* Row 3: 이 직무 지원자가 반드시 알고 면접 들어가야 할 핵심 (Role Must-Knows) */}
      {intel && (intel.role_must_knows || []).length > 0 && (
        <section id="sec-role" className="panel">
          <div className="panel-title" style={{ flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Lightbulb size={15} style={{ color: 'var(--accent)' }} />
              {target.job_group || target.role} 지원자가 반드시 알고 갈 핵심
            </span>
            {(intel.company_summary?.official_terms || []).length > 0 && (
              <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', alignItems: 'center' }}>
                <span style={{ fontSize: 12, color: 'var(--mute)', fontWeight: 600 }}>사업보고서 공식 용어:</span>
                {intel.company_summary!.official_terms!.slice(0, 5).map((term, i) => (
                  <span key={i} className="pill pill-accent">{term}</span>
                ))}
              </div>
            )}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
            {intel.role_must_knows!.map((item, i) => (
              <div key={i} className="sub-card">
                {item.category && <span className="pill" style={{ alignSelf: 'flex-start' }}>{item.category}</span>}
                <strong style={{ fontSize: 13.5, marginTop: 2 }}>{item.title}</strong>
                {item.fact && <div style={{ fontSize: 12.5, color: 'var(--soft)', lineHeight: 1.55 }}>{item.fact}</div>}
                {item.how_to_use && (
                  <div style={{ fontSize: 12, color: 'var(--accent)', fontWeight: 600, marginTop: 'auto', paddingTop: 4 }}>
                    ↳ 활용: {item.how_to_use}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Row 4: 2열 — [좌] DART·KIND 공시 & 경쟁/시장 / [우] 핵심 전략 & 요건 대조표 */}
      {intel && (
        <section id="sec-strategy" className="dash-two-col">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {/* 경쟁사 & 시장 구도 */}
            {intel.company_summary?.competitor_and_market && (
              <div className="panel">
                <div className="panel-title">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <Building2 size={15} style={{ color: 'var(--accent)' }} /> 경쟁 구도 · 집중 투자 축
                  </span>
                </div>
                {(intel.company_summary.competitor_and_market.competitors || []).length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                    <span style={{ fontSize: 12, color: 'var(--mute)', fontWeight: 700 }}>주요 경쟁사:</span>
                    {intel.company_summary.competitor_and_market.competitors!.map((c, i) => <span key={i} className="pill">{c}</span>)}
                  </div>
                )}
                {intel.company_summary.competitor_and_market.edge && (
                  <div className="sub-card">
                    <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--ok)' }}>경쟁사 대비 강점</span>
                    <div style={{ fontSize: 12.5 }}>{intel.company_summary.competitor_and_market.edge}</div>
                  </div>
                )}
                {intel.company_summary.competitor_and_market.risk && (
                  <div className="sub-card">
                    <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--warn)' }}>현재 업황 · 풀어야 할 과제</span>
                    <div style={{ fontSize: 12.5 }}>{intel.company_summary.competitor_and_market.risk}</div>
                  </div>
                )}
                {(intel.company_summary.strategic_focus || []).length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                    {intel.company_summary.strategic_focus!.map((k, i) => <span key={i} className="pill pill-accent">#{k}</span>)}
                  </div>
                )}
              </div>
            )}

            {/* DART · KIND 최근 공시 타임라인 */}
            <div className="panel">
              <div className="panel-title">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <TrendingUp size={15} style={{ color: 'var(--accent)' }} aria-hidden="true" /> 최근 DART · KIND 공시 & IR 이슈
                </span>
                <span style={{ fontSize: 12, color: 'var(--mute)' }}>{(intel.company_summary?.recent_disclosures || []).length}건</span>
              </div>
              {(intel.company_summary?.recent_disclosures || []).length === 0 ? (
                <div style={{ fontSize: 12.5, color: 'var(--mute)' }}>
                  위쪽 DART · KIND · SMINFO 바로가기로 직접 확인하거나, 설정에 무료 OpenDART 키를 넣으면 최근 공시 12건이 자동으로 들어와요.
                </div>
              ) : (
                intel.company_summary!.recent_disclosures!.map((d, i) => (
                  <div key={i} className="sub-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        <span className="pill pill-accent">{d.source}</span>
                        {d.date && <span style={{ fontSize: 12, color: 'var(--faint)' }}>{d.date}</span>}
                      </div>
                      {d.url && <a className="inline-action-link" href={d.url} target="_blank" rel="noreferrer">원문 ↗</a>}
                    </div>
                    <strong style={{ fontSize: 13 }}>{d.title}</strong>
                    {d.impact && <div style={{ fontSize: 12, color: 'var(--soft)' }}>{d.impact}</div>}
                  </div>
                ))
              )}
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {/* 핵심 지원 방향성 */}
            <div className="panel">
              <div className="panel-title">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <Compass size={15} style={{ color: 'var(--accent)' }} /> 지원 방향성 · 공략 포인트
                </span>
              </div>
              {intel.strategy?.one_sentence && (
                <div style={{ padding: '12px 14px', background: 'var(--accent-soft)', border: '1px solid var(--accent)', fontSize: 13.5, fontWeight: 700, lineHeight: 1.6 }}>
                  {intel.strategy.one_sentence}
                </div>
              )}
              {(intel.strategy?.attack_points || []).map((ap, i) => (
                <div key={i} className="attack-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
                    <strong style={{ fontSize: 13.5 }}>{i + 1}. {ap.title}</strong>
                    {ap.source_title && <span className="pill pill-ok">내 경험: {ap.source_title}</span>}
                  </div>
                  {ap.why_company_cares && <div style={{ fontSize: 12, color: 'var(--mute)' }}>회사 니즈: {ap.why_company_cares}</div>}
                  {ap.how_to_frame && <div style={{ fontSize: 12.5 }}>{ap.how_to_frame}</div>}
                </div>
              ))}
              {(intel.strategy?.watch_outs || []).length > 0 && (
                <div className="sub-card">
                  <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--warn)', display: 'flex', alignItems: 'center', gap: 5 }}>
                    <AlertTriangle size={13} /> 피해야 할 함정
                  </div>
                  <ul style={{ margin: '4px 0 0', paddingLeft: 16, fontSize: 12.5, color: 'var(--soft)' }}>
                    {intel.strategy!.watch_outs!.map((w, i) => <li key={i}>{w}</li>)}
                  </ul>
                </div>
              )}
            </div>

            {/* 공고 요건 판단표 */}
            {(musts.length > 0 || nices.length > 0) && (
              <div className="panel">
                <div className="panel-title">
                  <span>공고 요건 vs 내 경험 판단표</span>
                  <span style={{ fontSize: 12, color: 'var(--mute)' }}>필수 {metCnt}/{musts.length} 충족</span>
                </div>
                {intel.posting_breakdown?.mission && (
                  <div className="sub-card" style={{ fontSize: 12.5 }}>
                    <strong>채용 의도:</strong> {intel.posting_breakdown.mission}
                  </div>
                )}
                {[...musts.map((x) => ({ ...x, k: '필수' })), ...nices.map((x) => ({ ...x, k: '우대' }))].map((r, i) => (
                  <div key={i} className="sub-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                      <strong style={{ fontSize: 12.5 }}>[{r.k}] {r.text}</strong>
                      <span className={`pill ${r.match === '충족' ? 'pill-ok' : r.match === '보강필요' ? 'pill-warn' : ''}`}>{r.match}</span>
                    </div>
                    {r.evidence && <div style={{ fontSize: 12, color: 'var(--mute)' }}>↳ 근거: {r.evidence}</div>}
                  </div>
                ))}
              </div>
            )}

            {/* 예상 면접 질문 */}
            {(intel.strategy?.interview_questions || []).length > 0 && (
              <div className="panel">
                <div className="panel-title">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <MessageSquare size={14} style={{ color: 'var(--accent)' }} /> DART · 공고 기반 예상 면접 질문
                  </span>
                </div>
                {intel.strategy!.interview_questions!.map((iq, i) => (
                  <div key={i} className="sub-card">
                    <strong style={{ fontSize: 12.5 }}>Q{i + 1}. {iq.question}</strong>
                    {iq.hint && <div style={{ fontSize: 12, color: 'var(--mute)' }}>답변 방향: {iq.hint}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* Row 5: 이 회사에 묶을 내 소스 DB 선택 (경험 · 프로젝트 / 내 관점 그룹 구분) */}
      <DashboardSourcePicker
        sources={sources}
        linkedIds={target.linked_source_ids || []}
        onToggle={toggleSourceLink}
        onGoWrite={() => void handleGoWrite()}
        onGoSources={onGoSources}
      />

      {/* 접을 수 있는 공고 원문 & 수집 출처 */}
      <div id="sec-raw" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div style={{ border: '1px solid var(--rule-strong)' }}>
          <div className="pane-head" style={{ gap: 8 }}>
            <button
              type="button"
              style={{
                flex: 1,
                border: 0,
                background: 'transparent',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
                padding: 0,
                textAlign: 'left',
                minHeight: 28,
              }}
              aria-expanded={showPosting}
              onClick={() => setShowPosting((v) => !v)}
            >
              <strong style={{ fontSize: 13 }}>공고 원문 확인 · 수정 ({postingDraft.length.toLocaleString()}자)</strong>
              {showPosting ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
            </button>
            {(showPosting || postingSaveState !== 'saved') && (
              <SaveStatusBadge status={postingSaveState} errorHint={postingSaveErr} onRetry={() => void savePostingNow(false)} />
            )}
          </div>
          {postingConflict && (
            <ConflictBanner
              serverPreview={postingConflict.posting_text}
              serverUpdatedAt={postingConflict.updated_at}
              getMyTextToCopy={() => postingDraftRef.current}
              onLoadServer={async () => {
                postingBase.current = postingConflict;
                postingDirtyRef.current = false;
                postingDraftRef.current = postingConflict.posting_text || '';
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
          {showPosting && (
            <div style={{ padding: '12px 16px', borderTop: '1px solid var(--rule)', display: 'flex', flexDirection: 'column', gap: 8 }}>
              <label htmlFor={`posting-text-${target.id}`} className="fix3b-sr-only">
                공고 원문 내용
              </label>
              <textarea
                id={`posting-text-${target.id}`}
                className="textarea"
                rows={7}
                value={postingDraft}
                onChange={(e) => handlePostingChange(e.target.value)}
                onBlur={() => {
                  if (postingDirtyRef.current && !postingConflictRef.current) {
                    void savePostingNow(false);
                  }
                }}
              />
            </div>
          )}
        </div>

        <CollectedSourcesSection
          collected={collected}
          open={showRawSources}
          onToggle={() => setShowRawSources((v) => !v)}
          targetId={target.id}
          disabled={running}
          showAdder={showUserAdder}
          onToggleAdder={() => setShowUserAdder((v) => !v)}
          onReload={onReload}
          onNotify={onNotify}
        />
      </div>
    </div>
  );
};
