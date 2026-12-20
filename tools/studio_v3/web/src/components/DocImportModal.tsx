import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, Copy, Loader2, RefreshCw, X } from 'lucide-react';
import { docsResetApi, type ImportDocCandidate, type ResetDocScope } from '../api_docs';
import type { SourceItem } from '../types';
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
    rows.push({ label: '지원 직무 맞춤 헤드라인', before: curHead || '(비어 있음)', after: nextHead || '(비어 있음)' });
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
    const ids = Array.from(new Set([...order, ...Object.keys(bullets)])).filter((id) => !excl.has(id));
    return ids.map((id) => ({
      id,
      lines: Array.isArray(bullets[id]) ? bullets[id].filter(Boolean) : [],
    }));
  };

  const curExp = getExpSummary(currentContent);
  const nextExp = getExpSummary(incomingContent);
  const describe = (exp: typeof curExp) =>
    exp.map(({ id, lines }, i) => [
      `${i + 1}. ${sourceTitleMap[id] || '연결된 경험'}`,
      ...lines.map(line => `• ${line}`),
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
  const [error, setError] = useState('');
  const [candidates, setCandidates] = useState<ImportDocCandidate[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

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

  const fetchCandidates = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await docsResetApi.listImportCandidates(targetId, scope);
      const list = res.items || [];
      setCandidates(list);
      setSelectedId((prev) => (list.some((x) => x.target_id === prev) ? prev : list[0]?.target_id || ''));
    } catch (e: any) {
      setError(e?.message || '다른 지원할 곳의 서류 목록을 불러오지 못했어요.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    void fetchCandidates();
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
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(
        'button:enabled, a[href], [tabindex="0"]'
      )).filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length);
      const first = focusable[0] || dialog;
      const last = focusable[focusable.length - 1] || dialog;
      if (!dialog.contains(document.activeElement) || document.activeElement === dialog ||
          document.activeElement === (e.shiftKey ? first : last)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const selected = candidates.find((c) => c.target_id === selectedId) || null;

  const handleConfirmImport = async () => {
    if (!selected || busy) return;
    const ok = window.confirm(
      `'${selected.company}'의 ${docLabel}로 지금 '${currentCompany}'의 ${docLabel}를 덮어쓸까요?\n원래 내용은 '방금 가져오기 되돌리기'로 한 번 되돌릴 수 있게 백업해요.`
    );
    if (!ok) return;
    setBusy(true);
    setError('');
    try {
      const res = await docsResetApi.importFromTarget(targetId, selected.target_id, scope, expectedUpdatedAt, selected.updated_at);
      await onImported({
        scope,
        backupId: res.backup?.backup_id || '',
        fromCompany: res.from_company || selected.company,
        importedVersion: res.target.outputs?.find(o => o.kind === scope)?.updated_at || '',
      });
      onClose();
    } catch (e: any) {
      setError(e?.message || `${docLabel}를 가져오지 못했어요.`);
    } finally {
      setBusy(false);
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
      >
        <div className="dim-head">
          <div>
            <h2 id="dim-modal-title" className="dim-title">
              <Copy size={16} aria-hidden="true" /> 다른 지원할 곳에서 {docLabel} 가져오기
            </h2>
            <p className="dim-sub">
              다른 곳에서 다듬어 둔 {docLabel}를 복사해 와요. 가져온 뒤에는 원래 지원할 곳과 따로 고쳐져요.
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

        <div className="dim-body">
          {loading ? (
            <div className="dim-state" role="status">
              <Loader2 size={16} className="exp-spin" aria-hidden="true" />
              <span>다른 지원할 곳의 {docLabel} 목록을 불러오고 있어요…</span>
            </div>
          ) : error ? (
            <div className="dim-error" role="alert">
              <AlertTriangle size={16} aria-hidden="true" />
              <div style={{ flex: 1 }}>
                <strong>불러오지 못했어요</strong>
                <div>{error}</div>
              </div>
              <button type="button" className="btn sm" onClick={() => void fetchCandidates()}>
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
              <div className="dim-section-label">1. 어느 지원할 곳에서 가져올까요? ({candidates.length}곳)</div>
              <div className="dim-cand-list" role="radiogroup" aria-label="가져올 지원할 곳 선택">
                {candidates.map((cand, index) => {
                  const active = cand.target_id === selectedId;
                  return (
                    <button
                      key={cand.target_id}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      tabIndex={active ? 0 : -1}
                      disabled={busy}
                      onKeyDown={event => {
                        if (!['ArrowDown', 'ArrowRight', 'ArrowUp', 'ArrowLeft'].includes(event.key)) return;
                        event.preventDefault();
                        const step = event.key === 'ArrowDown' || event.key === 'ArrowRight' ? 1 : -1;
                        const next = (index + step + candidates.length) % candidates.length;
                        setSelectedId(candidates[next].target_id);
                        event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[next]?.focus();
                      }}
                      className={`dim-cand-item ${active ? 'is-selected' : ''}`}
                      onClick={() => setSelectedId(cand.target_id)}
                    >
                      <div className="dim-cand-top">
                        <strong className="dim-cand-company">{cand.company}</strong>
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
                    ) : (
                      renderResumePreviewDiff(currentContent, selected.content, sourceTitleMap)
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>

        <div className="dim-foot">
          <div className="dim-foot-note">
            지금 내용은 한 번 되돌릴 수 있게 백업되고, 가져온 뒤 고쳐도 원래 지원할 곳의 서류는 바뀌지 않아요.
          </div>
          <div className="dim-foot-actions">
            <button type="button" className="btn sm" disabled={busy} onClick={onClose}>
              취소
            </button>
            <button
              type="button"
              className="btn sm solid"
              disabled={busy || loading || !selected}
              onClick={() => void handleConfirmImport()}
            >
              {busy ? <Loader2 size={12} className="exp-spin" aria-hidden="true" /> : <Check size={12} aria-hidden="true" />}
              {busy ? '가져오는 중…' : '지금 내용 덮고 가져오기'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
