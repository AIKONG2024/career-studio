import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, RefreshCw, RotateCcw, Trash2, X } from 'lucide-react';
import { safetyApi, type TrashItem, type TrashRestoreResult } from '../api_safety';
import './TrashModal.css';

interface Props {
  watchCount: number;
  onRestored: (res?: TrashRestoreResult) => Promise<void> | void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

type FilterKind = 'all' | 'source' | 'target' | 'output';

function eulReul(word: string): string {
  const s = (word || '').trim();
  if (!s) return '을';
  const code = s.charCodeAt(s.length - 1);
  if (code >= 0xac00 && code <= 0xd7a3) {
    return (code - 0xac00) % 28 !== 0 ? '을' : '를';
  }
  return '을';
}

function formatDeletedAt(iso: string): string {
  if (!iso) return '';
  const m = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return m ? `${m[1]} ${m[2]}` : iso.slice(0, 16);
}

export const TrashDrawerButton: React.FC<Props> = ({ watchCount, onRestored, onNotify }) => {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<TrashItem[]>([]);
  const [loading, setLoading] = useState(false);
  const foreground = useRef(false);
  const revision = useRef(0);
  const restoreLock = useRef(false);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState<FilterKind>('all');
  const [busyId, setBusyId] = useState<string | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  const loadTrash = useCallback(async (silent = false) => {
    if (!silent) {
      if (foreground.current) return;
      foreground.current = true;
      setLoading(true);
      setError('');
    }
    const request = ++revision.current;
    try {
      const res = await safetyApi.listTrash();
      if (request !== revision.current) return;
      setItems(res.items || []);
      setError('');
    } catch (e: any) {
      if (!silent && request === revision.current) {
        setError(e?.message || '휴지통을 불러오지 못했어요.');
      }
    } finally {
      if (!silent) { foreground.current = false; setLoading(false); }
    }
  }, []);

  useEffect(() => {
    void loadTrash(true);
  }, [loadTrash, watchCount]);

  useEffect(() => {
    const onChanged = () => {
      void loadTrash(true);
      void onRestored();
    };
    window.addEventListener('jaso:trash-changed', onChanged);
    return () => window.removeEventListener('jaso:trash-changed', onChanged);
  }, [loadTrash, onRestored]);

  useEffect(() => {
    if (!open) return;
    const prevFocus = document.activeElement as HTMLElement | null;
    window.setTimeout(() => {
      const first = dialogRef.current?.querySelector<HTMLElement>(
        'button:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      first?.focus();
    }, 0);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const focusables = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      (prevFocus || triggerRef.current)?.focus?.();
    };
  }, [open]);

  const counts = useMemo(() => {
    const c = { all: items.length, source: 0, target: 0, output: 0 };
    for (const it of items) {
      if (it.kind === 'source') c.source += 1;
      else if (it.kind === 'target') c.target += 1;
      else if (it.kind === 'output') c.output += 1;
    }
    return c;
  }, [items]);

  const filtered = useMemo(() => {
    if (filter === 'all') return items;
    return items.filter((it) => it.kind === filter);
  }, [items, filter]);

  const handleOpen = () => {
    setOpen(true);
    void loadTrash(false);
  };

  const handleRestore = async (it: TrashItem) => {
    if (restoreLock.current) return;
    restoreLock.current = true;
    setBusyId(it.bundle_id);
    try {
      const res = await safetyApi.restoreTrash(it.bundle_id);
      await loadTrash(true);
      await onRestored(res);
      window.dispatchEvent(new CustomEvent('jaso:data-restored', { detail: res }));
      onNotify(
        res.reassigned
          ? `'${it.title}'${eulReul(it.title)} 새 번호로 되살렸어요.`
          : `'${it.title}'${eulReul(it.title)} 원래 자리로 되살렸어요.`
      );
    } catch (e: any) {
      onNotify(e?.message || '되살리지 못했어요.', true);
    } finally {
      restoreLock.current = false;
      setBusyId(null);
    }
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className="trash-trigger-btn"
        onClick={handleOpen}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={items.length > 0 ? `휴지통 열기 (${items.length}개)` : '휴지통 열기'}
        title="지운 경험 · 지원할 곳 · 서류 되살리기"
      >
        <Trash2 size={14} aria-hidden="true" />
        <span>휴지통</span>
        {items.length > 0 && <span className="trash-count-badge">{items.length}</span>}
      </button>

      {open && (
        <div
          className="trash-backdrop"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setOpen(false);
          }}
        >
          <div
            ref={dialogRef}
            className="trash-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="trash-dialog-title"
          >
            <header className="trash-head">
              <div className="trash-head-top">
                <div>
                  <h2 id="trash-dialog-title" className="trash-title display-title">
                    휴지통 ({items.length})
                  </h2>
                  <p className="trash-desc">
                    지우기 전에 남겨 둔 사본이 들어 있어요. 되살리기를 누르면 경험 · 지원할 곳 · 서류가 다시 돌아오고, 같은 번호가 이미 있으면 새 번호로 안전하게 되살려요.
                  </p>
                </div>
                <div className="trash-head-actions">
                  <button
                    type="button"
                    className="trash-btn"
                    disabled={loading}
                    onClick={() => void loadTrash(false)}
                    aria-label="휴지통 새로고침"
                    aria-busy={loading}
                  >
                    <RefreshCw size={13} aria-hidden="true" /> 새로고침
                  </button>
                  <button
                    type="button"
                    className="trash-btn"
                    onClick={() => setOpen(false)}
                    aria-label="휴지통 닫기"
                  >
                    <X size={14} aria-hidden="true" /> 닫기
                  </button>
                </div>
              </div>

              <div className="trash-tabs" role="tablist" aria-label="휴지통 항목 종류">
                {(
                  [
                    ['all', `전체 (${counts.all})`],
                    ['source', `경험 (${counts.source})`],
                    ['target', `지원할 곳 (${counts.target})`],
                    ['output', `서류 (${counts.output})`],
                  ] as [FilterKind, string][]
                ).map(([k, label]) => (
                  <button
                    key={k}
                    type="button"
                    role="tab"
                    aria-selected={filter === k}
                    className={`trash-tab ${filter === k ? 'active' : ''}`}
                    onClick={() => setFilter(k)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </header>

            <div className="trash-body">
              {busyId && (loading || error || !filtered.some(item => item.bundle_id === busyId)) &&
                <Activity label="자료 되살리는 중"/>}
              {loading && (
                <div className="trash-state" role="status">
                  <Activity variant="panel" label="휴지통 읽는 중" live={false}/>
                </div>
              )}

              {!loading && error && (
                <div className="trash-error" role="alert">
                  <span>{error}</span>
                  <div>
                    <button type="button" className="trash-btn" onClick={() => void loadTrash(false)}>
                      다시 불러오기
                    </button>
                  </div>
                </div>
              )}

              {!loading && !error && filtered.length === 0 && (
                <div className="trash-state">
                  <span>
                    {items.length === 0
                      ? '휴지통이 비어 있어요. 자료를 지우면 여기에서 다시 되살릴 수 있어요.'
                      : '고른 종류에 해당하는 지운 자료가 없어요.'}
                  </span>
                </div>
              )}

              {!loading && !error && filtered.length > 0 && (
                <ul className="trash-list">
                  {filtered.map((it) => {
                    const isBusy = busyId === it.bundle_id;
                    return (
                      <li key={it.bundle_id} className="trash-item">
                        <div className="trash-item-info">
                          <div className="trash-item-top">
                            <span className="trash-kind-pill">{it.kind_label}</span>
                            <span className="trash-item-title">{it.title}</span>
                          </div>
                          <div className="trash-item-meta">
                            {it.subtitle ? `${it.subtitle} · ` : ''}
                            지운 때 {formatDeletedAt(it.deleted_at)}
                          </div>
                          {it.parent_missing && (
                            <span className="trash-item-warn">
                              <AlertTriangle size={12} aria-hidden="true" /> 이 서류가 속한 지원할 곳이 휴지통에 있어요. 지원할 곳을 먼저 되살려 주세요.
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          className="trash-btn primary"
                          disabled={Boolean(busyId) || Boolean(it.parent_missing)}
                          aria-busy={isBusy}
                          onClick={() => void handleRestore(it)}
                        >
                          {isBusy ? <Activity variant="button" label="자료 되살리는 중"/>
                            : <><RotateCcw size={13} aria-hidden="true" /> 되살리기</>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
};
