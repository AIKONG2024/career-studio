import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, Copy, RefreshCw, X } from 'lucide-react';
import { docsResetApi, type ResetDocScope } from '../api_docs';
import type { SourceItem } from '../types';
import {
  applicationLevelLabel,
  classifyImportError,
  detectDestinationDrift,
  normalizeApplicationLevel,
  reconcileSelectedCandidateId,
  type ClassifiedImportError,
  type ResumeImportCandidate,
  type ResumeImportCandidatesResponse,
} from '../utils/importPreview';
import { Activity } from './motion/Activity';
import { DocImportDiff } from './DocImportDiff';
import { PortfolioProposalDiff } from './PortfolioProposalDiff';
import './DocImportModal.css';

interface Props {
  open: boolean;
  targetId: string;
  currentCompany: string;
  expectedUpdatedAt: string;
  scope: ResetDocScope;
  currentContent: Record<string, any>;
  sources: SourceItem[];
  onClose: () => void;
  onImported: (res: {
    scope: ResetDocScope;
    backupId: string;
    fromCompany: string;
    importedVersion: string;
  }) => Promise<void>;
}

function renderResumePreviewDiff(
  currentContent: Record<string, any>,
  incomingContent: Record<string, any>,
  sourceTitleMap: Record<string, string>
) {
  const rows: { label: string; before: string; after: string }[] = [];
  const curHead = String(currentContent?.headline || '').trim();
  const nextHead = String(incomingContent?.headline || '').trim();
  if (curHead !== nextHead) {
    rows.push({ label: '이력서 제목', before: curHead || '(비어 있음)', after: nextHead || '(비어 있음)' });
  }
  const curSum = String(currentContent?.summary || '').trim();
  const nextSum = String(incomingContent?.summary || '').trim();
  if (curSum !== nextSum) {
    rows.push({ label: '핵심 요약', before: curSum || '(비어 있음)', after: nextSum || '(비어 있음)' });
  }
  const curSkills = Array.isArray(currentContent?.skills) ? currentContent.skills : [];
  const nextSkills = Array.isArray(incomingContent?.skills) ? incomingContent.skills : [];
  if (JSON.stringify(curSkills) !== JSON.stringify(nextSkills)) {
    rows.push({
      label: '핵심 역량 · 도구',
      before: curSkills.length > 0 ? curSkills.join(', ') : '(비어 있음)',
      after: nextSkills.length > 0 ? nextSkills.join(', ') : '(비어 있음)',
    });
  }

  const getExpSummary = (c: Record<string, any>) => {
    const bullets = (c?.bullets_by_source || {}) as Record<string, string[]>;
    const order = Array.isArray(c?.source_order) && c.source_order.length > 0 ? c.source_order : Object.keys(bullets);
    const excl = new Set<string>(Array.isArray(c?.excluded_source_ids) ? c.excluded_source_ids : []);
    const ids = Array.from(new Set([...order, ...Object.keys(bullets)])).filter(
      (id) => !excl.has(id) && Array.isArray(bullets[id])
    );
    const lead = typeof c?.lead_source_id === 'string' ? c.lead_source_id.trim() : '';
    if (lead && ids.includes(lead)) {
      ids.splice(ids.indexOf(lead), 1);
      ids.unshift(lead);
    }
    return ids.map((id) => ({
      id,
      lines: bullets[id].map((line) => String(line || '').trim()).filter(Boolean),
    }));
  };

  const curExp = getExpSummary(currentContent);
  const nextExp = getExpSummary(incomingContent);
  const describe = (exp: typeof curExp) =>
    exp.map(({ id, lines }, i) => [
      `${i + 1}. ${sourceTitleMap[id] || '연결된 경험'}`,
      ...(lines.length > 0 ? lines.map((line) => `• ${line}`) : ['(직접 비워 둔 칸)']),
    ].join('\n')).join('\n\n') || '(비어 있음)';
  if (JSON.stringify(curExp) !== JSON.stringify(nextExp)) {
    rows.push({ label: '핵심 경험 · 프로젝트', before: describe(curExp), after: describe(nextExp) });
  }

  if (rows.length === 0) {
    return (
      <div className="dim-diff-empty">
        두 이력서의 제목, 요약, 역량과 포함된 경험이 같아요.
      </div>
    );
  }

  return (
    <div className="dim-diff-list">
      {rows.map((r) => (
        <div key={r.label} className="dim-diff-row">
          <div className="dim-diff-label">{r.label}</div>
          <div className="dim-diff-grid">
            <div className="dim-diff-col">
              <span className="dim-diff-tag">지금 이력서</span>
              <div className="dim-diff-val">{r.before}</div>
            </div>
            <div className="dim-diff-col is-new">
              <span className="dim-diff-tag is-new">가져올 이력서</span>
              <div className="dim-diff-val">{r.after}</div>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export const DocImportModal: React.FC<Props> = ({
  open,
  targetId,
  currentCompany,
  expectedUpdatedAt,
  scope,
  currentContent,
  sources,
  onClose,
  onImported,
}) => {
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshOrigin, setRefreshOrigin] = useState<'drift' | 'error' | 'bar' | null>(null);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState<ClassifiedImportError | null>(null);
  const [candidates, setCandidates] = useState<ResumeImportCandidate[]>([]);
  const [currentSnapshot, setCurrentSnapshot] = useState<ResumeImportCandidate | null>(null);
  const [selectedId, setSelectedId] = useState<string>('');
  const [busy, setBusy] = useState(false);

  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const fetchSeqRef = useRef(0);
  const openRef = useRef(open);
  const busyRef = useRef(false);

  openRef.current = open;

  const docLabel = scope === 'resume' ? '맞춤 이력서' : '16:9 포트폴리오';

  const sourceTitleMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const s of sources || []) m[s.id] = s.title;
    return m;
  }, [sources]);

  const attachmentNameMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const s of sources || []) {
      for (const a of s.attachments || []) {
        if (a.url) m[a.url] = a.name;
      }
    }
    return m;
  }, [sources]);

  const fetchCandidates = async (isRefresh = false, origin: 'drift' | 'error' | 'bar' | null = null) => {
    const seq = ++fetchSeqRef.current;
    if (isRefresh && candidates.length > 0) {
      setRefreshing(true);
      setRefreshOrigin(origin || 'bar');
    } else {
      setLoading(true);
      setRefreshOrigin(null);
    }
    setLoadError('');
    setActionError(null);
    try {
      const res = (await docsResetApi.listImportCandidates(
        targetId,
        scope
      )) as ResumeImportCandidatesResponse;
      if (!openRef.current || seq !== fetchSeqRef.current) return;
      const list = Array.isArray(res?.items) ? res.items : [];
      setCandidates(list);
      setCurrentSnapshot(scope === 'resume' && res?.current ? res.current : null);
      setSelectedId((prev) => reconcileSelectedCandidateId(prev, list));
    } catch (e: any) {
      if (!openRef.current || seq !== fetchSeqRef.current) return;
      const msg = e?.message || '다른 지원할 곳의 서류 목록을 불러오지 못했어요.';
      if (isRefresh && candidates.length > 0) {
        setActionError({
          isConflict: false,
          conflictKind: 'none',
          title: '목록을 새로고침하지 못했어요',
          message: msg,
          canRefreshPreview: true,
          needsParentReload: false,
        });
      } else {
        setLoadError(msg);
      }
    } finally {
      if (openRef.current && seq === fetchSeqRef.current) {
        setLoading(false);
        setRefreshing(false);
        setRefreshOrigin(null);
      }
    }
  };

  useEffect(() => {
    if (!open) {
      fetchSeqRef.current += 1;
      setLoading(false);
      setRefreshing(false);
      setRefreshOrigin(null);
      setLoadError('');
      setActionError(null);
      setCandidates([]);
      setCurrentSnapshot(null);
      setSelectedId('');
      setBusy(false);
      busyRef.current = false;
      return;
    }
    void fetchCandidates(false);
    return () => {
      fetchSeqRef.current += 1;
    };
  }, [open, targetId, scope]);

  useEffect(() => {
    if (!open) return;
    const trigger = document.activeElement;
    closeBtnRef.current?.focus();
    return () => {
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) {
        e.preventDefault();
        onClose();
      }
      const dialog = dialogRef.current;
      if (e.key !== 'Tab' || !dialog) return;
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>('button:enabled, a[href], [tabindex="0"]')
      ).filter((el) => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length);
      const first = focusable[0] || dialog;
      const last = focusable[focusable.length - 1] || dialog;
      if (
        !dialog.contains(document.activeElement) ||
        document.activeElement === dialog ||
        document.activeElement === (e.shiftKey ? first : last)
      ) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const selected = candidates.find((c) => c.target_id === selectedId) || null;
  const destinationDrifted =
    scope === 'resume' && detectDestinationDrift(expectedUpdatedAt, currentSnapshot?.updated_at);
  const canConfirm = Boolean(selected && !busy && !loading && !refreshing && !destinationDrifted);

  const selectCandidate = (nextId: string) => {
    setSelectedId(nextId);
    setActionError(null);
  };

  const handleConfirmImport = async () => {
    if (!selected || busyRef.current || loading || refreshing || destinationDrifted) return;
    const destCompany = (currentSnapshot?.company || currentCompany || '지금 지원할 곳').trim();
    const destRole = (currentSnapshot?.role || '').trim();
    const srcRole = (selected.role || '').trim();
    const confirmText =
      scope === 'resume'
        ? `'${selected.company}'${srcRole ? ` (${srcRole})` : ''}의 ${docLabel} 내용으로 지금 '${destCompany}'${destRole ? ` (${destRole})` : ''}의 ${docLabel}를 덮어쓸까요?\n원래 내용은 '방금 가져오기 되돌리기'로 한 번 되돌릴 수 있게 백업되고, 연결된 원자료는 바뀌지 않아요.`
        : `'${selected.company}'의 ${docLabel}로 지금 '${currentCompany}'의 ${docLabel}를 덮어쓸까요?\n원래 내용은 '방금 가져오기 되돌리기'로 한 번 되돌릴 수 있게 백업해요.`;
    const ok = window.confirm(confirmText);
    if (!ok) return;

    busyRef.current = true;
    setBusy(true);
    setActionError(null);
    try {
      const res = await docsResetApi.importFromTarget(
        targetId,
        selected.target_id,
        scope,
        expectedUpdatedAt,
        selected.updated_at
      );
      await onImported({
        scope,
        backupId: res.backup?.backup_id || '',
        fromCompany: res.from_company || selected.company,
        importedVersion: res.target.outputs?.find((o) => o.kind === scope)?.updated_at || '',
      });
      onClose();
    } catch (e: any) {
      if (openRef.current) {
        setActionError(classifyImportError(e, docLabel));
      }
    } finally {
      busyRef.current = false;
      if (openRef.current) {
        setBusy(false);
      }
    }
  };

  return (
    <div
      className="dim-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div
        className="dim-modal"
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dim-modal-title"
        aria-describedby="dim-modal-sub"
      >
        <div className="dim-head">
          <div>
            <h2 id="dim-modal-title" className="dim-title">
              <Copy size={16} aria-hidden="true" /> 다른 지원할 곳에서 {docLabel} 가져오기
            </h2>
            <p id="dim-modal-sub" className="dim-sub">
              {scope === 'resume'
                ? '다른 지원할 곳의 이력서 본문과 경험 순서만 독립 복사해 와요. 원래 서류와 이 지원할 곳에 연결한 원자료는 그대로 남아요.'
                : '다른 곳에서 다듬어 둔 16:9 포트폴리오를 복사해 와요. 가져온 뒤에는 원래 지원할 곳과 따로 고쳐져요.'}
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="dim-close-btn"
            aria-label="가져오기 창 닫기"
            disabled={busy}
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="dim-body" aria-busy={loading || refreshing || busy}>
          {loading ? (
            <div className="dim-state">
              <Activity variant="panel" label={`다른 지원할 곳의 ${docLabel} 목록을 불러오는 중`} />
            </div>
          ) : loadError ? (
            <div className="dim-error" role="alert">
              <AlertTriangle size={16} aria-hidden="true" />
              <div style={{ flex: 1 }}>
                <strong>불러오지 못했어요</strong>
                <div>{loadError}</div>
              </div>
              <button type="button" className="btn sm" onClick={() => void fetchCandidates(false)}>
                <RefreshCw size={12} aria-hidden="true" /> 다시 시도
              </button>
            </div>
          ) : candidates.length === 0 ? (
            <div className="dim-empty" role="status">
              <strong>가져올 수 있는 다른 지원할 곳이 아직 없어요.</strong>
              <span>
                위쪽 <strong>지원할 곳</strong>에서 지원할 곳을 하나 더 등록해 두면, 그곳에서 다듬은 {docLabel}를 여기서 가져올 수 있어요.
              </span>
            </div>
          ) : (
            <>
              {destinationDrifted && (
                <div className="dim-inline-alert is-warn" role="alert">
                  <div className="dim-inline-alert-main">
                    <AlertTriangle size={16} aria-hidden="true" style={{ flex: 'none', marginTop: 2 }} />
                    <div>
                      <strong>지금 이력서가 다른 창에서 바뀌었어요</strong>
                      <div>
                        가져오기 창을 연 뒤 지금 이력서가 수정되어 덮어쓰기를 막아 두었어요. 창을 닫고 화면을 새로 고쳐 최신 글을 확인한 뒤 다시 가져와 주세요.
                      </div>
                    </div>
                  </div>
                  <div className="dim-inline-alert-actions">
                    <button
                      type="button"
                      className="btn sm"
                      disabled={busy || refreshing}
                      aria-busy={refreshing && refreshOrigin === 'drift'}
                      onClick={() => void fetchCandidates(true, 'drift')}
                    >
                      {refreshing && refreshOrigin === 'drift' ? (
                        <Activity variant="button" label="다시 확인 중" />
                      ) : (
                        <>
                          <RefreshCw size={12} aria-hidden="true" /> 상태 다시 확인
                        </>
                      )}
                    </button>
                    <button type="button" className="btn sm solid" disabled={busy} onClick={onClose}>
                      창 닫기
                    </button>
                  </div>
                </div>
              )}

              {actionError && (
                <div className={`dim-inline-alert ${actionError.isConflict ? 'is-warn' : ''}`} role="alert">
                  <div className="dim-inline-alert-main">
                    <AlertTriangle size={16} aria-hidden="true" style={{ flex: 'none', marginTop: 2 }} />
                    <div>
                      <strong>{actionError.title}</strong>
                      <div>{actionError.message}</div>
                    </div>
                  </div>
                  <div className="dim-inline-alert-actions">
                    {actionError.canRefreshPreview && (
                      <button
                        type="button"
                        className="btn sm"
                        disabled={busy || refreshing}
                        aria-busy={refreshing && refreshOrigin === 'error'}
                        onClick={() => void fetchCandidates(true, 'error')}
                      >
                        {refreshing && refreshOrigin === 'error' ? (
                          <Activity variant="button" label="불러오는 중" />
                        ) : (
                          <>
                            <RefreshCw size={12} aria-hidden="true" /> 최신 미리보기 불러오기
                          </>
                        )}
                      </button>
                    )}
                    {actionError.needsParentReload && (
                      <button type="button" className="btn sm solid" disabled={busy} onClick={onClose}>
                        창 닫기
                      </button>
                    )}
                  </div>
                </div>
              )}

              <div className="dim-section-row">
                <div className="dim-section-label">
                  1. 어느 지원할 곳에서 가져올까요? ({candidates.length}곳)
                </div>
                <button
                  type="button"
                  className="btn sm dim-refresh-btn"
                  disabled={busy || loading || refreshing}
                  aria-busy={refreshing && refreshOrigin === 'bar'}
                  aria-label="가져올 목록과 미리보기 새로고침"
                  onClick={() => void fetchCandidates(true, 'bar')}
                >
                  {refreshing && refreshOrigin === 'bar' ? (
                    <Activity variant="button" label="새로고침 중" />
                  ) : (
                    <>
                      <RefreshCw size={12} aria-hidden="true" /> 최신 상태로 새로고침
                    </>
                  )}
                </button>
              </div>

              <div className="dim-cand-list" role="radiogroup" aria-label="가져올 지원할 곳 선택">
                {candidates.map((cand, index) => {
                  const active = cand.target_id === selectedId;
                  const levelText =
                    scope === 'resume'
                      ? applicationLevelLabel(normalizeApplicationLevel(cand.application_level))
                      : '';
                  return (
                    <button
                      key={cand.target_id}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      tabIndex={active ? 0 : -1}
                      disabled={busy || refreshing}
                      onKeyDown={(event) => {
                        if (
                          !['ArrowDown', 'ArrowRight', 'ArrowUp', 'ArrowLeft', 'Home', 'End'].includes(
                            event.key
                          )
                        ) {
                          return;
                        }
                        event.preventDefault();
                        let next = index;
                        if (event.key === 'Home') next = 0;
                        else if (event.key === 'End') next = candidates.length - 1;
                        else {
                          const step = event.key === 'ArrowDown' || event.key === 'ArrowRight' ? 1 : -1;
                          next = (index + step + candidates.length) % candidates.length;
                        }
                        selectCandidate(candidates[next].target_id);
                        event.currentTarget.parentElement
                          ?.querySelectorAll<HTMLButtonElement>('[role="radio"]')
                          [next]?.focus();
                      }}
                      className={`dim-cand-item ${active ? 'is-selected' : ''}`}
                      onClick={() => selectCandidate(cand.target_id)}
                    >
                      <div className="dim-cand-top">
                        <strong className="dim-cand-company">{cand.company}</strong>
                        {levelText && <span className="dim-cand-level">{levelText}</span>}
                        {cand.role && <span className="dim-cand-role">{cand.role}</span>}
                        {cand.deadline && <span className="dim-cand-meta">마감 {cand.deadline}</span>}
                      </div>
                      <div className="dim-cand-summary">{cand.summary}</div>
                    </button>
                  );
                })}
              </div>

              {selected && (
                <>
                  <div className="dim-section-label">
                    2. &apos;{selected.company}&apos;에서 가져오면 바뀌는 내용 미리 보기
                  </div>
                  <div className="dim-preview-box">
                    {scope === 'portfolio' ? (
                      <PortfolioProposalDiff
                        currentContent={currentContent}
                        proposedData={selected.content}
                        sourceTitleMap={sourceTitleMap}
                        attachmentNameMap={attachmentNameMap}
                      />
                    ) : selected.content && typeof selected.content === 'object' ? (
                      <DocImportDiff
                        currentSnapshot={currentSnapshot}
                        candidate={selected}
                        currentContent={currentContent}
                        currentCompany={currentCompany}
                        sources={sources}
                      />
                    ) : (
                      renderResumePreviewDiff(currentContent, selected.content || {}, sourceTitleMap)
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>

        <div className="dim-foot">
          <div className="dim-foot-note">
            {scope === 'resume'
              ? '지금 이력서는 한 번 되돌릴 수 있게 백업되고, 가져온 뒤 고쳐도 원래 지원할 곳과 연결된 원자료는 바뀌지 않아요.'
              : '지금 내용은 한 번 되돌릴 수 있게 백업되고, 가져온 뒤 고쳐도 원래 지원할 곳의 서류는 바뀌지 않아요.'}
          </div>
          <div className="dim-foot-actions">
            <button type="button" className="btn sm" disabled={busy} onClick={onClose}>
              취소
            </button>
            <button
              type="button"
              className="btn sm solid"
              disabled={!canConfirm}
              aria-busy={busy}
              onClick={() => void handleConfirmImport()}
            >
              {busy ? (
                <Activity variant="button" label="가져오는 중" />
              ) : (
                <>
                  <Check size={12} aria-hidden="true" /> 지금 내용 덮고 가져오기
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
