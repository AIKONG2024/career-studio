import React, { useEffect, useRef, useState } from 'react';
import {
  Archive,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  Building2,
  ChevronDown,
  ChevronRight,
  Globe,
  Link2,
  PenLine,
  RefreshCw,
  Sparkles,
  X,
} from 'lucide-react';
import { ApprovalCancelledError, api } from '../api';
import { createTargetFromUrlAbortable } from '../api_target_extra';
import { confirmAndFlushBeforeLeave } from '../utils/saveGuard';
import { validatePostingUrl } from '../utils/urlCheck';
import { useTargetLocationSync } from '../utils/locationMemory';
import { subscribeNavigateToRun } from '../utils/bgRunsStore';
import type { SourceItem, TargetItem, ThemeMode, V3Settings } from '../types';
import { TargetDashboardView } from './TargetDashboardView';
import { browserName, type BrowserName, checkResearchBrowser, ResearchAvailability } from './ResearchAvailability';
import { TargetListCard } from './TargetListCard';
import { ProposalUndoBanner } from './ProposalUndoBanner';
import { TargetWriteView } from './TargetWriteView';
import './TargetsExtra.css';

interface Props {
  targets: TargetItem[];
  sources: SourceItem[];
  jobGroups: { name: string; meaning: string }[];
  profile: V3Settings['profile'];
  agentId: string;
  theme: ThemeMode;
  onRefreshTargets: () => Promise<void>;
  onGoSources?: () => void;
  onTitleChange?: (title: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function ddayBadge(t: TargetItem): { text: string; cls: string } {
  if (!t.deadline) return { text: '마감 미입력', cls: 'pill' };
  if (/상시|수시/.test(t.deadline)) return { text: '상시채용', cls: 'pill' };
  if (t.dday === null) return { text: t.deadline, cls: 'pill' };
  if (t.dday < 0) return { text: '마감 지남', cls: 'pill pill-bad' };
  if (t.dday === 0) return { text: 'D-Day', cls: 'pill pill-bad' };
  if (t.dday <= 7) return { text: `D-${t.dday}`, cls: 'pill pill-warn' };
  return { text: `D-${t.dday}`, cls: 'pill pill-ok' };
}

export const TargetsSpace: React.FC<Props> = ({
  targets,
  sources,
  jobGroups,
  profile,
  agentId,
  theme,
  onRefreshTargets,
  onGoSources,
  onTitleChange,
  onNotify,
}) => {
  const [activeId, setActiveId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TargetItem | null>(null);
  const currentTargetId = useRef(activeId);
  currentTargetId.current = activeId;
  const reloadSequence = useRef(0);
  const backButtonRef = useRef<HTMLButtonElement>(null);
  const manualToggleRef = useRef<HTMLButtonElement>(null);
  const focusDetailRef = useRef(false);
  const focusListIdRef = useRef<string | null>(null);
  const [step, setStep] = useState<'dashboard' | 'write'>('dashboard');
  const [autoRunId, setAutoRunId] = useState<string | null>(null);

  // URL 원라인 추가 상태
  const [urlInput, setUrlInput] = useState('');
  const [urlError, setUrlError] = useState('');
  const [fetchFailed, setFetchFailed] = useState(false);
  const [researchBrowser, setResearchBrowser] = useState<BrowserName>();
  const [showManual, setShowManual] = useState(false);
  const [confirmHint, setConfirmHint] = useState('');
  const [company, setCompany] = useState('');
  const [role, setRole] = useState('');
  const [deadline, setDeadline] = useState('');
  const [postingText, setPostingText] = useState('');
  const [questionsRaw, setQuestionsRaw] = useState('');
  const [creating, setCreating] = useState(false);
  const [createSteps, setCreateSteps] = useState<string[]>([]);
  const [createElapsed, setCreateElapsed] = useState(0);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [archivingId, setArchivingId] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const companyInputRef = useRef<HTMLInputElement>(null);
  const createAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    checkResearchBrowser(controller.signal).then(value => {
      if (!controller.signal.aborted) setResearchBrowser(prev => prev ?? value);
    }).catch(() => {});
    return () => {
      controller.abort();
      createAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!creating) {
      setCreateElapsed(0);
      return;
    }
    const t0 = Date.now();
    const timer = window.setInterval(() => {
      const sec = Math.floor((Date.now() - t0) / 1000);
      setCreateElapsed(sec);
    }, 500);
    return () => window.clearInterval(timer);
  }, [creating, createSteps.length]);

  const loadDetail = async (id: string, focusDetail = false) => {
    if (openingId) return;
    setOpeningId(id);
    try {
      const det = await api.getTarget(id);
      setDetail(det);
      if (focusDetail) focusDetailRef.current = true;
      setActiveId(id);
      onTitleChange?.(`${det.company}${det.role ? ` · ${det.role}` : ''} — 커리어 스튜디오`);
    } catch (e: any) {
      onNotify(e.message || '기업 정보를 불러오지 못했어요.', true);
    } finally {
      setOpeningId(null);
    }
  };

  const reloadActive = async () => {
    // 저장이 이어지면 앞서 요청한 상세가 더 늦게 도착할 수 있다.
    if (activeId !== currentTargetId.current) return;
    const sequence = ++reloadSequence.current;
    const isCurrent = () => sequence === reloadSequence.current && currentTargetId.current === activeId;
    await onRefreshTargets();
    if (activeId && isCurrent()) {
      const det = await api.getTarget(activeId);
      if (isCurrent()) setDetail(det);
    }
  };

  useTargetLocationSync({ targets, activeId, step, setStep, loadDetail, onReloadActive: reloadActive });

  useEffect(() => {
    if (activeId && focusDetailRef.current) {
      backButtonRef.current?.focus();
      focusDetailRef.current = false;
    } else if (!activeId && focusListIdRef.current) {
      const button = document.querySelector<HTMLButtonElement>(
        `[data-target-card-id="${CSS.escape(focusListIdRef.current)}"]`
      );
      (button || manualToggleRef.current)?.focus();
      focusListIdRef.current = null;
    }
  }, [activeId]);

  useEffect(() => {
    return subscribeNavigateToRun((run) => {
      if (!run.target_id) return;
      const nextStep = run.mode === 'target_intel' ? 'dashboard' : 'write';
      setStep(nextStep);
      if (activeId !== run.target_id) {
        void loadDetail(run.target_id);
      }
    });
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      onTitleChange?.('지원할 곳 — 커리어 스튜디오');
    }
  }, [activeId, onTitleChange]);

  const handleCreate = async (mode: 'url' | 'manual', ignoreUrl = false) => {
    if (creating) return;
    if (mode === 'url') {
      if (!urlInput.trim()) {
        onNotify('채용 공고 주소를 붙여 넣어 주세요.', true);
        return;
      }
      const checked = validatePostingUrl(urlInput);
      if (!checked.ok) {
        setUrlError(checked.error);
        onNotify(checked.error, true);
        return;
      }
      setUrlError('');
    }
    if (mode === 'manual' && !company.trim() && !postingText.trim()) {
      onNotify('회사명이나 공고 본문을 입력해 주세요.', true);
      return;
    }
    const effectiveUrl = mode === 'manual' && ignoreUrl ? '' : urlInput.trim();
    if (mode === 'manual' && effectiveUrl) {
      const checked = validatePostingUrl(effectiveUrl);
      if (!checked.ok) {
        setUrlError(checked.error);
        onNotify(checked.error, true);
        return;
      }
    }
    setCreating(true);
    const manualOnly = mode === 'manual' && !postingText.trim() && (!effectiveUrl || fetchFailed || researchBrowser === '');
    setCreateSteps(
      manualOnly
        ? ['지원할 곳을 저장하고 있어요…']
        : mode === 'url'
          ? [
              '공고 원문에서 회사·직무·마감일 확인 (필요 시 AI 판독과 조사 목적 선택)',
              'DART(전자공시) · KIND(거래소 공시)와 최근 실적·IR(투자자 정보) 수집',
              '기업 분석과 연결할 경험 준비',
            ]
          : [
              '붙여 넣은 공고 글에서 회사·직무·문항 확인',
              'DART(전자공시) · KIND(거래소 공시)와 최근 실적·IR(투자자 정보) 수집',
              '기업 분석 준비',
            ]
    );
    setCreateElapsed(0);
    const abortCtrl = new AbortController();
    createAbortRef.current = abortCtrl;
    try {
      if (mode === 'url') {
        // 설치 상태만 로컬 서버에 확인한다. 실패하면 정상 승인·수집 절차를 그대로 이용한다.
        const available = await checkResearchBrowser(abortCtrl.signal).catch(() => undefined);
        if (abortCtrl.signal.aborted) return;
        if (available !== undefined) setResearchBrowser(available);
        if (available === '') {
          setShowManual(true);
          setFetchFailed(true);
          setConfirmHint('공고 주소는 그대로 두었어요. 회사명과 공고 본문을 입력해 등록하거나 설치 후 링크로 다시 시작해 주세요.');
          window.setTimeout(() => companyInputRef.current?.focus(), 60);
          return;
        }
      }
      if (manualOnly) {
        const created = await api.createTarget({
          company: company.trim(),
          role: role.trim(),
          deadline: deadline.trim(),
          url: effectiveUrl || undefined,
          questions_raw: questionsRaw.trim(),
        });
        await onRefreshTargets();
        setDetail(created);
        focusDetailRef.current = true;
        setActiveId(created.id);
        setStep('dashboard');
        setUrlInput('');
        setUrlError('');
        setFetchFailed(false);
        setConfirmHint('');
        setCompany('');
        setRole('');
        setDeadline('');
        setPostingText('');
        setQuestionsRaw('');
        setShowManual(false);
        onNotify(`'${created.company}' 기록을 저장했어요. 기업 분석을 누르면 보내기 전 승인을 물어요.`);
        return;
      }
      const res = await createTargetFromUrlAbortable(
        {
          url: effectiveUrl || undefined,
          company: mode === 'manual' ? company.trim() : undefined,
          role: mode === 'manual' ? role.trim() : undefined,
          deadline: mode === 'manual' ? deadline.trim() : undefined,
          posting_text: mode === 'manual' ? postingText.trim() : undefined,
          questions_raw: mode === 'manual' ? questionsRaw.trim() : undefined,
          collect_intel: true,
        },
        abortCtrl.signal
      );
      if (abortCtrl.signal.aborted) return;
      if (res.needs_confirm && res.extracted) {
        setShowManual(true);
        setFetchFailed(Boolean(res.fetch_failed));
        if (res.browser !== undefined || res.aside_available !== undefined) setResearchBrowser(browserName(res));
        setConfirmHint(res.extracted.hint || '회사명을 확인해 입력해 주세요.');
        setCompany(prev => res.extracted?.company || prev);
        setRole(prev => res.extracted?.role || prev);
        setDeadline(prev => res.extracted?.deadline || prev);
        setPostingText(prev => res.extracted?.posting_text || prev);
        setQuestionsRaw(prev => res.extracted?.questions_raw || prev);
        window.setTimeout(() => companyInputRef.current?.focus(), 60);
        onNotify(
          res.extracted.posting_text
            ? '공고에서 회사명이 정확히 안 뽑혔어요. 아래에 회사명만 입력해 주세요.'
            : (res.extracted.hint || '이 주소에서 내용을 받아오지 못했어요. 아래에 회사 이름이나 공고 본문을 넣은 뒤 주소 없이 만들기를 눌러 주세요.'),
          !res.extracted.posting_text
        );
        return;
      }
      if (!res.target) throw new Error('기업 등록 응답이 비어 있어요.');
      await onRefreshTargets();
      setDetail(res.target);
      focusDetailRef.current = true;
      setActiveId(res.target.id);
      setStep('dashboard');
      setAutoRunId(res.collected ? res.target.id : null);
      if (res.collected) setResearchBrowser(browserName(res.collected));
      setUrlInput('');
      setUrlError('');
      setFetchFailed(false);
      setConfirmHint('');
      setCompany('');
      setRole('');
      setDeadline('');
      setPostingText('');
      setQuestionsRaw('');
      setShowManual(false);
      onNotify(res.collected ? `${res.target.company} 등록을 마쳤어요. 기업 분석을 시작해요.` : `${res.target.company} 등록을 마쳤어요. 기업 분석 화면에서 자료를 모을 수 있어요.`);
    } catch (e: any) {
      if (e?.name === 'AbortError' || abortCtrl.signal.aborted) {
        onNotify('공고 등록을 중단했어요. 입력한 내용은 그대로 남아 있어요.');
        void onRefreshTargets();
      } else if (e instanceof ApprovalCancelledError || e?.code === 'approval_cancelled') {
        onNotify('보내지 않고 취소했어요.');
      } else {
        onNotify(e.message || '공고를 등록하지 못했어요. 주소 대신 직접 입력해 보세요.', true);
      }
    } finally {
      if (createAbortRef.current === abortCtrl) {
        createAbortRef.current = null;
      }
      setCreating(false);
      setCreateSteps([]);
    }
  };

  const handleAbortCreate = () => {
    createAbortRef.current?.abort();
  };

  const handleCreateWithoutUrl = () => {
    if (company.trim() || postingText.trim()) {
      void handleCreate('manual', true);
    } else {
      setUrlInput('');
      setUrlError('');
      setFetchFailed(false);
      setConfirmHint('주소 칸을 비웠어요. 회사 이름이나 공고 본문을 적은 뒤 아래 단추를 눌러 만들어 주세요.');
      window.setTimeout(() => companyInputRef.current?.focus(), 40);
    }
  };

  const handleArchiveToggle = async (t: TargetItem, archive: boolean) => {
    if (archivingId) return;
    setArchivingId(t.id);
    try {
      const nextStage = archive ? '지원완료' : t.has_intel ? '전략완료' : '분석중';
      await api.updateTarget(t, { stage: nextStage });
      await onRefreshTargets();
      if (archive) {
        onNotify(`'${t.company}' 기록을 보관함으로 옮겼어요. 아래 보관함에서 언제든 다시 꺼낼 수 있어요.`);
      } else {
        onNotify(`'${t.company}' 기록을 지원 준비 목록으로 다시 꺼냈어요.`);
      }
    } catch (err: any) {
      onNotify(err?.message || '보관 상태를 바꾸지 못했어요.', true);
    } finally {
      setArchivingId(null);
    }
  };

  const handleDelete = async (t: TargetItem) => {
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
    if (!ok) return;
    try {
      await api.deleteTarget(t.id);
      if (activeId === t.id) {
        setActiveId(null);
        setDetail(null);
      }
      await onRefreshTargets();
      onNotify(`'${t.company}' 기록을 지웠어요. 지운 기록은 휴지통 폴더에 보관돼요.`);
    } catch (err: any) {
      onNotify(err.message || '지우지 못했어요.', true);
    }
  };

  // === 기업 공략 워크스페이스 (1. 대시보드 | 2. 서류 작성) ===
  if (activeId && detail) {
    const badge = ddayBadge(detail);
    return (
      <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
        <div
          style={{
            height: 44,
            padding: '0 16px',
            borderBottom: '1px solid var(--rule)',
            background: 'var(--soft-bg)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            flex: 'none',
          }}
        >
          <div className="target-detail-meta" style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
            <button
              ref={backButtonRef}
              className="btn ghost sm"
              onClick={async () => {
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                focusListIdRef.current = activeId;
                setActiveId(null);
                setDetail(null);
                setStep('dashboard');
              }}
            >
              <ArrowLeft size={14} aria-hidden="true" /> 지원할 곳 목록
            </button>
            <span className="v3-vsep" />
            <strong className="display-title target-detail-company" title={detail.company} style={{ fontSize: 15 }}>
              {detail.company}
            </strong>
            {detail.role && (
              <span
                className="subbar-role"
                title={detail.role}
                style={{
                  fontSize: 12.5,
                  color: 'var(--mute)',
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  maxWidth: 260,
                }}
              >
                {detail.role}
              </span>
            )}
            {detail.job_group && <span className="pill">{detail.job_group}</span>}
            <span className={badge.cls}>{badge.text}</span>
          </div>

          <div className="seg" role="tablist" aria-label="지원할 곳 작업 단계">
            <button
              type="button"
              role="tab"
              aria-selected={step === 'dashboard'}
              className={step === 'dashboard' ? 'active' : ''}
              onClick={async () => {
                if (step === 'dashboard') return;
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                setStep('dashboard');
              }}
            >
              <Building2 size={13} aria-hidden="true" /> 1. 기업 분석
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={step === 'write'}
              className={step === 'write' ? 'active' : ''}
              onClick={async () => {
                if (step === 'write') return;
                const ok = await confirmAndFlushBeforeLeave();
                if (!ok) return;
                setStep('write');
              }}
            >
              <PenLine size={13} aria-hidden="true" /> 2. 서류 작성
            </button>
          </div>
        </div>

        <div style={{ flex: 1, minHeight: 0, overflowY: step === 'dashboard' ? 'auto' : 'hidden' }}>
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
              <TargetDashboardView
              target={detail}
              sources={sources}
              jobGroups={jobGroups}
              agentId={agentId}
              theme={theme}
              autoRun={autoRunId === detail.id}
              researchBrowser={researchBrowser}
              onResearchBrowser={setResearchBrowser}
              onConsumedAutoRun={() => setAutoRunId(null)}
              onReload={reloadActive}
              onGoWrite={() => setStep('write')}
              onGoSources={onGoSources}
              onNotify={onNotify}
            />
            </>
          ) : (
            <TargetWriteView
              target={detail}
              sources={sources}
              profile={profile}
              agentId={agentId}
              onReload={reloadActive}
              onNotify={onNotify}
            />
          )}
        </div>
      </div>
    );
  }

  // === 기업 공략 허브 (1줄 공고 링크 입력 + 진행 중 기업 카드) ===
  return (
    <div className="container">
      {/* 1줄 채용 공고 링크 히어로 */}
      <div
        className="panel"
        style={{
          padding: '22px 24px',
          gap: 14,
          borderWidth: '1.5px',
          borderColor: 'var(--line)',
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="pill pill-accent">
              <Globe size={11} aria-hidden="true" /> {researchBrowser === '' ? '공고 직접 입력' : (researchBrowser ? researchBrowser + '로 공고 읽기' : '공고와 기업 자료 조사')}
            </span>
            <span style={{ fontSize: 12, color: 'var(--mute)' }}>
              내 경험 {sources.length}개 가운데 맞는 경험을 자동으로 골라 연결해요
            </span>
          </div>
          <h1 className="display-title" style={{ margin: '4px 0 0', fontSize: 22 }}>
            {researchBrowser === '' ? '지원할 회사와 공고를 입력하세요' : '지원할 공고 링크만 붙여 넣으세요'}
          </h1>
          <p style={{ margin: 0, fontSize: 13.5, color: 'var(--soft)' }}>
            {researchBrowser === '' ? '회사 이름만 먼저 저장하고, 공고와 기업 자료는 나중에 추가해도 돼요.' : '회사 이름·직무·마감일 정리부터 공시·실적 기반 기업 분석, 맞춤 이력서·포트폴리오 초안까지 한 번에 준비해요.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 360px', position: 'relative', display: 'flex', alignItems: 'center' }}>
            <label htmlFor="target-url-input" className="fix3b-sr-only">
              채용 공고 주소
            </label>
            <Link2
              size={15}
              aria-hidden="true"
              style={{ position: 'absolute', left: 12, color: 'var(--faint)', pointerEvents: 'none' }}
            />
            <input
              id="target-url-input"
              className="input"
              style={{ paddingLeft: 34, height: 38, fontSize: 14 }}
              value={urlInput}
              disabled={creating}
              onChange={(e) => {
                setUrlInput(e.target.value);
                if (urlError) setUrlError('');
                if (fetchFailed) setFetchFailed(false);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing && urlInput.trim()) {
                  handleCreate('url');
                }
              }}
              placeholder="채용 공고 주소 붙여넣기 (예: https://...)"
            />
          </div>
          <button
            className="btn accent"
            style={{ height: 38, padding: '0 18px', fontSize: 13 }}
            disabled={creating || !urlInput.trim()}
            onClick={() => handleCreate('url')}
          >
            {creating ? <RefreshCw size={14} className="spin" /> : <Sparkles size={14} />}
            {creating ? '자료 수집 중…' : '링크로 기업 분석 시작'}
          </button>
        </div>

        {researchBrowser === '' && <ResearchAvailability manualEntry />}
        {(researchBrowser === 'Chrome' || researchBrowser === 'Edge') && (
          <span style={{ fontSize: 12.5, color: 'var(--soft)' }}>
            {researchBrowser}의 임시 창에서 공개 자료를 읽어요. 처음에는 승인 후 Playwright를 한 번 받아요(약 40~51MB).
          </span>
        )}

        {urlError && (
          <div
            role="alert"
            style={{
              padding: '9px 12px',
              border: '1px solid var(--bad)',
              background: 'var(--bad-soft)',
              fontSize: 12.5,
              fontWeight: 600,
              color: 'var(--ink)',
            }}
          >
            {urlError}
          </div>
        )}

        {creating && createSteps.length > 0 && (
          <div className="live-steps" role="status" aria-live="polite">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <strong style={{ fontSize: 12.5, color: 'var(--ink)' }}>
                공고 등록 요청 중 ({createElapsed}초 지남)
              </strong>
              <button
                type="button"
                className="fix4b-btn"
                onClick={handleAbortCreate}
              >
                <X size={12} aria-hidden="true" /> 중단하기
              </button>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="stream-dot" aria-hidden="true" /> 승인과 자료 수집이 끝날 때까지 기다려 주세요.
            </div>
            {createSteps.map(stepText => (
              <div key={stepText} style={{ fontSize: 12.5, paddingLeft: 16, color: 'var(--soft)' }}>{stepText}</div>
            ))}
          </div>
        )}

        <div>
          <button
            ref={manualToggleRef}
            aria-expanded={showManual}
            className="btn ghost sm"
            style={{ paddingLeft: 0 }}
            onClick={() => setShowManual((v) => !v)}
          >
            {showManual ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            회사 이름과 공고 직접 입력하기
          </button>

          {showManual && (
            <div
              style={{
                marginTop: 12,
                paddingTop: 14,
                borderTop: '1px solid var(--rule)',
                display: 'flex',
                flexDirection: 'column',
                gap: 10,
              }}
            >
              {confirmHint && (
                <div
                  style={{
                    padding: '9px 12px',
                    border: '1px solid var(--accent)',
                    background: 'var(--accent-soft)',
                    fontSize: 12.5,
                    fontWeight: 600,
                    color: 'var(--ink)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <span>{confirmHint}</span>
                  {(fetchFailed || urlInput.trim()) && (
                    <button
                      type="button"
                      className="btn sm solid"
                      disabled={creating}
                      onClick={handleCreateWithoutUrl}
                    >
                      주소 없이 만들기
                    </button>
                  )}
                </div>
              )}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
                <div>
                  <label htmlFor="target-manual-company" style={{ display: 'block', fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 4 }}>
                    회사 이름 *
                  </label>
                  <input
                    id="target-manual-company"
                    ref={companyInputRef}
                    className="input"
                    value={company}
                    onChange={(e) => setCompany(e.target.value)}
                    placeholder="예: 가나다전자, 한빛유통, 별빛은행"
                  />
                </div>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, gap: 6 }}>
                    <label htmlFor="target-manual-role" style={{ fontSize: 12, fontWeight: 700, color: 'var(--mute)' }}>
                      지원 직무
                    </label>
                    {(company.trim() || role.trim()) && (
                      <button
                        type="button"
                        className="btn ghost sm"
                        style={{ minHeight: 28, padding: '2px 8px', fontSize: 12 }}
                        title="회사 이름과 지원 직무가 반대로 들어갔을 때 한 번에 맞바꿔요"
                        onClick={() => {
                          const prevCo = company;
                          setCompany(role);
                          setRole(prevCo);
                        }}
                      >
                        <ArrowLeftRight size={12} aria-hidden="true" /> 회사·직무 바꾸기
                      </button>
                    )}
                  </div>
                  <input
                    id="target-manual-role"
                    className="input"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    placeholder="예: 마케팅, 경영지원, 백엔드 개발"
                  />
                </div>
                <div>
                  <label htmlFor="target-manual-deadline" style={{ display: 'block', fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 4 }}>
                    마감일 (선택)
                  </label>
                  <input
                    id="target-manual-deadline"
                    className="input"
                    value={deadline}
                    onChange={(e) => setDeadline(e.target.value)}
                    placeholder="예: 2026-12-31 또는 상시채용"
                  />
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>
                <div>
                  <label htmlFor="target-manual-posting" style={{ display: 'block', fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 4 }}>
                    공고 본문 붙여넣기 (선택)
                  </label>
                  <textarea
                    id="target-manual-posting"
                    className="textarea"
                    rows={4}
                    value={postingText}
                    onChange={(e) => setPostingText(e.target.value)}
                    placeholder="주요업무, 자격요건, 우대사항을 그대로 붙여 넣으면 요건 판단표가 더 정확해져요."
                  />
                </div>
                <div>
                  <label htmlFor="target-manual-questions" style={{ display: 'block', fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 4 }}>
                    자소서 문항 (선택 · 한 줄에 하나)
                  </label>
                  <textarea
                    id="target-manual-questions"
                    className="textarea"
                    rows={4}
                    value={questionsRaw}
                    onChange={(e) => setQuestionsRaw(e.target.value)}
                    placeholder={'예:\n1. 지원 동기 및 입사 후 포부 (700자)\n2. 직무와 관련해 문제를 해결한 경험 (1000자)'}
                  />
                </div>
              </div>

              {fetchFailed && urlInput.trim() && (
                <p style={{ margin: 0, fontSize: 12.5, color: 'var(--soft)' }}>
                  아래 등록 단추를 누르면 입력한 공고 주소도 함께 저장해요.
                </p>
              )}
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button
                  type="button"
                  className="btn solid"
                  disabled={creating || (!company.trim() && !postingText.trim())}
                  onClick={() => handleCreate('manual')}
                >
                  {creating ? <RefreshCw size={13} className="spin" aria-hidden="true" /> : <ArrowRight size={13} aria-hidden="true" />}
                  등록하고 기업 분석 열기
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 진행 중인 지원할 곳 목록과 보관함 */}
      {(() => {
        const activeTargets = targets.filter((t) => !((t as any).archived || t.stage === '지원완료'));
        const archivedTargets = targets.filter((t) => Boolean((t as any).archived || t.stage === '지원완료'));
        return (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 800 }}>준비 중인 지원할 곳 ({activeTargets.length})</h2>
              <span style={{ fontSize: 12, color: 'var(--soft)' }}>마감이 가까운 순으로 놓이고, 마감 지난 곳은 맨 뒤로 가요</span>
            </div>

            {activeTargets.length === 0 ? (
              <div
                style={{
                  border: '1.5px dashed var(--rule-strong)',
                  background: 'var(--soft-bg)',
                  padding: '44px 24px',
                  textAlign: 'center',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 8,
                }}
              >
                <Building2 size={24} style={{ color: 'var(--faint)' }} aria-hidden="true" />
                <strong style={{ fontSize: 15 }}>
                  {archivedTargets.length > 0
                    ? '준비 중인 지원할 곳이 비어 있어요'
                    : '아직 등록한 지원할 곳이 없어요'}
                </strong>
                <p style={{ margin: 0, fontSize: 13, color: 'var(--soft)', maxWidth: 460 }}>
                  {archivedTargets.length > 0
                    ? '지원 끝난 곳은 아래 보관함에 있어요. 새 공고 주소를 붙여 넣거나 보관함에서 다시 꺼내 쓸 수 있어요.'
                    : '위 입력칸에 채용 공고 주소를 붙여 넣거나, 회사 이름만 직접 입력해 첫 기업 분석을 만들어 보세요.'}
                </p>
              </div>
            ) : (
              <div className="source-grid">
                {activeTargets.map((t) => (
                  <TargetListCard
                    key={t.id}
                    target={t}
                    ddayBadge={ddayBadge(t)}
                    opening={openingId === t.id}
                    anyOpening={Boolean(openingId)}
                    archiving={archivingId === t.id}
                    onOpen={(id) => void loadDetail(id, true)}
                    onArchiveToggle={handleArchiveToggle}
                    onDelete={handleDelete}
                  />
                ))}
              </div>
            )}

            {archivedTargets.length > 0 && (
              <section style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }} aria-label="지원 끝난 기업 보관함">
                <button
                  type="button"
                  className="target-archive-toggle"
                  aria-expanded={showArchived}
                  onClick={() => setShowArchived((v) => !v)}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <Archive size={14} aria-hidden="true" />
                    <span>보관함 ({archivedTargets.length}) · 지원이 끝났거나 마감이 지난 곳</span>
                  </span>
                  {showArchived ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
                </button>
                {showArchived && (
                  <div className="source-grid">
                    {archivedTargets.map((t) => (
                      <TargetListCard
                        key={t.id}
                        target={t}
                        ddayBadge={ddayBadge(t)}
                        opening={openingId === t.id}
                        anyOpening={Boolean(openingId)}
                        archiving={archivingId === t.id}
                        onOpen={(id) => void loadDetail(id, true)}
                        onArchiveToggle={handleArchiveToggle}
                        onDelete={handleDelete}
                      />
                    ))}
                  </div>
                )}
              </section>
            )}
          </>
        );
      })()}
    </div>
  );
};
