import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  BookOpen,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Link2,
  MessageSquarePlus,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from 'lucide-react';
import type { SourceItem } from '../../types';
import {
  analyzeEntryGaps,
  buildGapAskMessage,
  buildLeadAskMessage,
  formatSeedOmissionMessage,
  getAvailableSources,
  getFieldShortLabel,
  getHighlightedEvidenceKeys,
  getRecordCopy,
  getSourceEvidenceBlocks,
  moveRecordEntry,
  removeRecordEntry,
  restoreRecordEntry,
  safeHttpUrl,
  sanitizeRecordContent,
  hasOmittedQuantity,
  sourceHasEvidenceForField,
  splitToolsDisplay,
  updateRecordEntryField,
  updateRecordHeadline,
  updateRecordSummary,
  type EditableEntryField,
  type NarrativeField,
  type RecordContent,
  type RecordEntry,
  type RecordKind,
  type RemovedRecordEntry,
  type SeedOmissionInfo,
} from './recordPure';
import './RecordEditor.css';

export type { RecordContent, RecordEntry, RecordKind };

export interface RecordEditorProps {
  kind: RecordKind;
  value: RecordContent;
  sources: SourceItem[];
  onChange: (value: RecordContent) => void;
  onAdd: (sourceId: string) => void;
  onLinkSources: () => void;
  onAsk: (message: string) => void;
  disabled?: boolean;
  seedNotices?: Record<string, SeedOmissionInfo>;
  onClearSeedNoticeField?: (sourceId: string, field: EditableEntryField) => void;
  onDismissSeedNotice?: (sourceId: string) => void;
}

const NARRATIVE_FIELDS: readonly NarrativeField[] = ['context', 'decision', 'action', 'result'];

interface AutoTextareaProps extends Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, 'onChange'> {
  value: string;
  minRows?: number;
  maxHeight?: number;
  onValueChange: (next: string) => void;
  inputRef?: (el: HTMLTextAreaElement | null) => void;
}

const RecordAutoTextarea: React.FC<AutoTextareaProps> = ({
  value,
  minRows = 2,
  maxHeight = 320,
  onValueChange,
  inputRef,
  ...rest
}) => {
  const localRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = localRef.current;
    if (!el) return;
    let width = 0;
    const fit = () => {
      if (!el.clientWidth) return;
      width = el.clientWidth;
      const cs = window.getComputedStyle(el);
      const borders = parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth);
      const padding = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
      const minPx = Math.ceil((parseFloat(cs.lineHeight) || 22) * minRows + padding + borders);
      el.style.height = 'auto';
      const contentHeight = el.scrollHeight + borders;
      el.style.height = Math.min(maxHeight, Math.max(minPx, contentHeight)) + 'px';
      el.style.overflowY = contentHeight > maxHeight ? 'auto' : 'hidden';
    };
    fit();
    const observer = new ResizeObserver(() => { if (el.clientWidth !== width) fit(); });
    observer.observe(el);
    document.fonts?.addEventListener('loadingdone', fit);
    return () => {
      observer.disconnect();
      document.fonts?.removeEventListener('loadingdone', fit);
    };
  }, [value, minRows, maxHeight]);

  return (
    <textarea
      ref={(node) => {
        localRef.current = node;
        inputRef?.(node);
      }}
      rows={minRows}
      value={value}
      onChange={(e) => onValueChange(e.target.value)}
      {...rest}
    />
  );
};

function formatOrdinal(index: number): string {
  return String(index + 1).padStart(2, '0');
}

function sourcePreviewSnippet(source: SourceItem): string {
  const blocks = source.blocks || {};
  return (
    (blocks.summary || '').trim() ||
    (blocks.action || '').trim() ||
    (blocks.context || '').trim() ||
    (blocks.caption || '').trim() ||
    ''
  );
}

interface EvidenceLookupProps {
  source: SourceItem | undefined;
  activeField: EditableEntryField | null;
  disabled: boolean;
  onClose: () => void;
  onLinkSources: () => void;
}

const EvidenceLookupPanel: React.FC<EvidenceLookupProps> = ({
  source,
  activeField,
  disabled,
  onClose,
  onLinkSources,
}) => {
  const highlightedKeys = useMemo(() => getHighlightedEvidenceKeys(activeField), [activeField]);
  const evidenceBlocks = useMemo(() => getSourceEvidenceBlocks(source), [source]);

  if (!source) {
    return (
      <aside className="record-evidence-panel" aria-label="연결된 원자료 대조">
        <div className="record-evidence-head">
          <div className="record-evidence-title-wrap">
            <span className="record-evidence-eyebrow">원자료 대조</span>
            <strong className="record-evidence-name">연결이 해제된 원자료예요</strong>
          </div>
          <button
            type="button"
            className="record-btn record-btn-ghost record-btn-icon"
            aria-label="원자료 대조 닫기"
            onClick={onClose}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
        <div className="record-evidence-missing">
          <span>이 항목의 원자료가 현재 연결 목록에 없어요. 원자료를 다시 연결하면 바로 대조할 수 있어요.</span>
          <div>
            <button
              type="button"
              className="record-btn record-btn-xs"
              disabled={disabled}
              onClick={onLinkSources}
            >
              <Link2 size={12} aria-hidden="true" /> 원자료 연결 열기
            </button>
          </div>
        </div>
      </aside>
    );
  }

  const metaLine = [source.org, source.period].filter((item) => Boolean(item && item.trim())).join(' · ');
  const normalBlocks = evidenceBlocks.filter((b) => !b.isLongRaw);
  const rawBlocks = evidenceBlocks.filter((b) => b.isLongRaw);
  const numbers = (source.numbers || []).filter((n) => Boolean((n.value || '').trim() || (n.meaning || '').trim()));
  const tags = (source.tags || []).filter((t) => Boolean(t.trim()));
  const attachments = source.attachments || [];

  return (
    <aside className="record-evidence-panel" aria-label={`${source.title || '원자료'} 대조 패널`}>
      <div className="record-evidence-head">
        <div className="record-evidence-title-wrap">
          <span className="record-evidence-eyebrow">
            원자료 대조 · {source.status === 'confirmed' ? '확정됨' : '초안'}
          </span>
          <strong className="record-evidence-name">{source.title || '제목 없는 원자료'}</strong>
          {metaLine && <span className="record-evidence-meta">{metaLine}</span>}
        </div>
        <button
          type="button"
          className="record-btn record-btn-ghost record-btn-icon"
          aria-label="원자료 대조 닫기"
          onClick={onClose}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>

      <p className="record-evidence-readonly">
        읽기 전용 참고 영역이에요. 원자료 사실을 확인하며 왼쪽 항목을 내 말로 다듬어 주세요.
      </p>

      <div className="record-evidence-blocks">
        {normalBlocks.length === 0 && numbers.length === 0 && tags.length === 0 && rawBlocks.length === 0 && (
          <p className="record-evidence-readonly">이 원자료에는 아직 상세 메모가 비어 있어요.</p>
        )}

        {normalBlocks.map((block) => (
          <div
            key={block.key}
            className={`record-evidence-block${highlightedKeys.has(block.key) ? ' is-matched' : ''}`}
          >
            <span className="record-evidence-block-label">{block.label}</span>
            <p className="record-evidence-block-text">{block.text}</p>
          </div>
        ))}

        {numbers.length > 0 && (
          <div
            className={`record-evidence-block${highlightedKeys.has('__numbers__') ? ' is-matched' : ''}`}
          >
            <span className="record-evidence-block-label">확인할 숫자 메모</span>
            <div className="record-evidence-numbers">
              {numbers.map((num, idx) => {
                const isConfirmed = num.checked === '확인됨';
                return (
                  <div key={num.id || idx} className="record-evidence-num-row">
                    <span className="record-evidence-num-val">{num.value || '—'}</span>
                    {num.meaning && <span>{num.meaning}</span>}
                    {num.checked && (
                      <span className={`record-evidence-num-badge${isConfirmed ? ' is-ok' : ''}`}>
                        {num.checked}
                      </span>
                    )}
                    {num.basis && <span className="record-evidence-meta">({num.basis})</span>}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {tags.length > 0 && (
          <div
            className={`record-evidence-block${highlightedKeys.has('__tags__') ? ' is-matched' : ''}`}
          >
            <span className="record-evidence-block-label">태그 · 도구 단서</span>
            <div className="record-evidence-tags">
              {tags.map((tag) => (
                <span key={tag} className="record-tool-tag">
                  {tag}
                </span>
              ))}
            </div>
          </div>
        )}

        {attachments.length > 0 && (
          <div
            className={`record-evidence-block${highlightedKeys.has('__attachments__') ? ' is-matched' : ''}`}
          >
            <span className="record-evidence-block-label">첨부 자료 ({attachments.length})</span>
            <div className="record-evidence-numbers">
              {attachments.map((att) => (
                <span key={att.id} className="record-evidence-meta">
                  {att.name}
                </span>
              ))}
            </div>
          </div>
        )}

        {rawBlocks.map((block) => (
          <details key={block.key} className="record-evidence-raw">
            <summary>{block.label} 펼쳐 보기</summary>
            <div className="record-evidence-block" style={{ marginTop: 6 }}>
              <p className="record-evidence-block-text">{block.text}</p>
            </div>
          </details>
        ))}
      </div>
    </aside>
  );
};

export const RecordEditor: React.FC<RecordEditorProps> = ({
  kind,
  value,
  sources,
  onChange,
  onAdd,
  onLinkSources,
  onAsk,
  disabled = false,
  seedNotices,
  onClearSeedNoticeField,
  onDismissSeedNotice,
}) => {
  const uid = useId();
  const copy = useMemo(() => getRecordCopy(kind), [kind]);
  const cleanValue = useMemo(() => sanitizeRecordContent(value), [value]);

  const sourceMap = useMemo(() => {
    const map = new Map<string, SourceItem>();
    for (const s of sources) {
      if (s.id) map.set(s.id, s);
    }
    return map;
  }, [sources]);

  const availableSources = useMemo(
    () => getAvailableSources(sources, cleanValue),
    [sources, cleanValue],
  );

  // Progressive disclosure: expand the sole entry on first render, keep lists clean & scannable when 2+
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => {
    if (cleanValue.entries.length === 1) {
      return new Set([cleanValue.entries[0].source_id]);
    }
    return new Set();
  });
  const [evidenceOpenIds, setEvidenceOpenIds] = useState<Set<string>>(() => new Set());
  const [detailsOpenIds, setDetailsOpenIds] = useState<Set<string>>(() => new Set());
  const [pickerOpen, setPickerOpen] = useState(false);
  const [lastRemoved, setLastRemoved] = useState<RemovedRecordEntry | null>(null);
  const [activeFocus, setActiveFocus] = useState<{ sourceId: string; field: EditableEntryField } | null>(null);
  const [liveStatus, setLiveStatus] = useState('');

  const pendingAddedSourceIdRef = useRef<string | null>(null);
  const pendingFocusRef = useRef<{ sourceId: string; field: EditableEntryField } | null>(null);
  const fieldRefs = useRef<Map<string, HTMLInputElement | HTMLTextAreaElement>>(new Map());
  const undoBtnRef = useRef<HTMLButtonElement | null>(null);
  const addTriggerRef = useRef<HTMLButtonElement | null>(null);
  const prevKindRef = useRef<RecordKind>(kind);

  // Reset transient UI state if parent switches kind without remounting
  useEffect(() => {
    if (prevKindRef.current === kind) return;
    prevKindRef.current = kind;
    pendingAddedSourceIdRef.current = null;
    pendingFocusRef.current = null;
    setLastRemoved(null);
    setPickerOpen(false);
    setActiveFocus(null);
    setLiveStatus('');
    setEvidenceOpenIds(new Set());
    setDetailsOpenIds(new Set());
    setExpandedIds(
      cleanValue.entries.length === 1 ? new Set([cleanValue.entries[0].source_id]) : new Set(),
    );
  }, [kind, cleanValue.entries]);

  // Auto-expand an entry after parent seeds it from onAdd(sourceId)
  useEffect(() => {
    const addedId = pendingAddedSourceIdRef.current;
    if (!addedId) return;
    if (cleanValue.entries.some((entry) => entry.source_id === addedId)) {
      pendingAddedSourceIdRef.current = null;
      setExpandedIds((prev) => {
        const next = new Set(prev);
        next.add(addedId);
        return next;
      });
      pendingFocusRef.current = { sourceId: addedId, field: 'title' };
      const addedEntry = cleanValue.entries.find((entry) => entry.source_id === addedId);
      const addedTitle = addedEntry?.title.trim() || sourceMap.get(addedId)?.title || copy.itemNoun;
      setLiveStatus(`「${addedTitle}」 항목을 추가했어요.`);
    }
  }, [cleanValue.entries, copy.itemNoun, sourceMap]);

  // Clear stale undo banner if the removed source_id was re-added
  useEffect(() => {
    if (!lastRemoved) return;
    if (cleanValue.entries.some((entry) => entry.source_id === lastRemoved.entry.source_id)) {
      setLastRemoved(null);
    }
  }, [cleanValue.entries, lastRemoved]);

  // Close picker when no available sources remain
  useEffect(() => {
    if (pickerOpen && availableSources.length === 0) {
      setPickerOpen(false);
    }
  }, [availableSources.length, pickerOpen]);

  // Focus specific field when jumping from a gap chip or newly added entry
  useEffect(() => {
    const target = pendingFocusRef.current;
    if (!target) return;
    const key = `${target.sourceId}:${target.field}`;
    const el = fieldRefs.current.get(key);
    if (el) {
      pendingFocusRef.current = null;
      el.focus();
    }
  }, [expandedIds, detailsOpenIds, cleanValue.entries]);

  // Escape closes source picker tray and returns focus
  useEffect(() => {
    if (!pickerOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setPickerOpen(false);
        addTriggerRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [pickerOpen]);

  const registerFieldRef = (sourceId: string, field: EditableEntryField) => (
    el: HTMLInputElement | HTMLTextAreaElement | null,
  ) => {
    const key = `${sourceId}:${field}`;
    if (el) {
      fieldRefs.current.set(key, el);
    } else {
      fieldRefs.current.delete(key);
    }
  };

  const toggleExpanded = (sourceId: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(sourceId)) next.delete(sourceId);
      else next.add(sourceId);
      return next;
    });
  };

  const toggleEvidence = (sourceId: string) => {
    const willOpen = !evidenceOpenIds.has(sourceId);
    setEvidenceOpenIds((prev) => {
      const next = new Set(prev);
      if (willOpen) next.add(sourceId);
      else next.delete(sourceId);
      return next;
    });
    if (willOpen) {
      setExpandedIds((prev) => {
        if (prev.has(sourceId)) return prev;
        const next = new Set(prev);
        next.add(sourceId);
        return next;
      });
    }
  };

  const openAndFocusField = (sourceId: string, field: EditableEntryField) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      next.add(sourceId);
      return next;
    });
    if (field === 'tools' || field === 'link') {
      setDetailsOpenIds((prev) => {
        const next = new Set(prev);
        next.add(sourceId);
        return next;
      });
    }
    pendingFocusRef.current = { sourceId, field };
    // Immediate focus if already mounted
    const existing = fieldRefs.current.get(`${sourceId}:${field}`);
    if (existing) {
      pendingFocusRef.current = null;
      existing.focus();
    }
  };

  const handleAddSource = (sourceId: string) => {
    if (disabled) return;
    pendingAddedSourceIdRef.current = sourceId;
    onAdd(sourceId);
    if (availableSources.length <= 1) {
      setPickerOpen(false);
    }
  };

  const handleMove = (sourceId: string, delta: -1 | 1) => {
    if (disabled) return;
    const currentIdx = cleanValue.entries.findIndex((e) => e.source_id === sourceId);
    const nextIdx = currentIdx + delta;
    if (currentIdx < 0 || nextIdx < 0 || nextIdx >= cleanValue.entries.length) return;
    const entry = cleanValue.entries[currentIdx];
    const label = entry.title.trim() || sourceMap.get(sourceId)?.title || copy.itemNoun;
    onChange(moveRecordEntry(cleanValue, sourceId, delta));
    setLiveStatus(`「${label}」 항목을 ${nextIdx + 1}번째로 옮겼어요.`);
  };

  const handleRemove = (sourceId: string) => {
    if (disabled) return;
    const { next, removed } = removeRecordEntry(cleanValue, sourceId);
    if (!removed) return;
    onChange(next);
    setLastRemoved(removed);
    setExpandedIds((prev) => {
      const s = new Set(prev);
      s.delete(sourceId);
      return s;
    });
    setEvidenceOpenIds((prev) => {
      const s = new Set(prev);
      s.delete(sourceId);
      return s;
    });
    const label = removed.entry.title.trim() || sourceMap.get(sourceId)?.title || copy.itemNoun;
    setLiveStatus(`「${label}」 항목을 문서에서 뺐어요. 되돌리기를 누르면 복원할 수 있어요.`);
    window.setTimeout(() => undoBtnRef.current?.focus(), 0);
  };

  const handleUndoRemove = () => {
    if (disabled || !lastRemoved) return;
    const restored = restoreRecordEntry(cleanValue, lastRemoved);
    const restoredId = lastRemoved.entry.source_id;
    const label = lastRemoved.entry.title.trim() || sourceMap.get(restoredId)?.title || copy.itemNoun;
    onChange(restored);
    setLastRemoved(null);
    setExpandedIds((prev) => {
      const next = new Set(prev);
      next.add(restoredId);
      return next;
    });
    setLiveStatus(`「${label}」 항목을 원래 자리에 되돌렸어요.`);
  };

  const handleFieldChange = (sourceId: string, field: EditableEntryField, nextVal: string) => {
    onClearSeedNoticeField?.(sourceId, field);
    onChange(updateRecordEntryField(cleanValue, sourceId, field, nextVal));
  };

  const openEvidenceForSeedNotice = (sourceId: string, firstField?: EditableEntryField) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      next.add(sourceId);
      return next;
    });
    setEvidenceOpenIds((prev) => {
      const next = new Set(prev);
      next.add(sourceId);
      return next;
    });
    if (firstField) {
      if (firstField === 'tools' || firstField === 'link') {
        setDetailsOpenIds((prev) => {
          const next = new Set(prev);
          next.add(sourceId);
          return next;
        });
      }
      setActiveFocus({ sourceId, field: firstField });
    }
  };

  const handleAskPrefill = (message: string, notice: string) => {
    if (disabled) return;
    onAsk(message);
    setLiveStatus(notice);
  };

  const entryCount = cleanValue.entries.length;
  const leadHasGap = !cleanValue.headline.trim() || !cleanValue.summary.trim();

  return (
    <div
      className={`record-workspace${disabled ? ' is-disabled' : ''}`}
      data-record-kind={kind}
    >
      <div className="record-sr-only" role="status" aria-live="polite">
        {liveStatus}
      </div>

      <article className="record-sheet" aria-label={`${copy.docName} 편집 문서`}>
        {/* Quiet Sheet Masthead */}
        <header className="record-masthead">
          <div className="record-masthead-meta">
            <span className="record-doc-tag">{copy.docName}</span>
            <span className="record-count-note">
              {entryCount > 0 ? `${copy.itemNoun} ${entryCount}개` : '아직 담긴 항목 없음'}
            </span>
          </div>

          <div className="record-masthead-actions">
            {availableSources.length > 0 && (
              <button
                ref={addTriggerRef}
                type="button"
                className={`record-btn ${entryCount === 0 ? 'record-btn-primary' : 'record-btn-soft'}`}
                disabled={disabled}
                aria-expanded={pickerOpen}
                aria-controls={`${uid}-picker`}
                onClick={() => setPickerOpen((prev) => !prev)}
              >
                <Plus size={14} aria-hidden="true" />
                {copy.addButtonLabel} ({availableSources.length})
              </button>
            )}
            <button
              type="button"
              className="record-btn record-btn-ghost"
              disabled={disabled}
              onClick={onLinkSources}
            >
              <Link2 size={14} aria-hidden="true" />
              원자료 연결
            </button>
          </div>
        </header>

        {/* Inline Source Picker Tray (for adding entries via server-side onAdd) */}
        {pickerOpen && availableSources.length > 0 && (
          <section
            id={`${uid}-picker`}
            className="record-picker-tray"
            aria-label={`연결된 원자료에서 ${copy.itemNoun} 고르기`}
          >
            <div className="record-picker-head">
              <span className="record-picker-title">연결된 원자료에서 항목 추가하기</span>
              <button
                type="button"
                className="record-btn record-btn-ghost record-btn-icon"
                aria-label="원자료 선택 닫기"
                onClick={() => {
                  setPickerOpen(false);
                  addTriggerRef.current?.focus();
                }}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
            <p className="record-picker-desc">
              원자료를 고르면 그 안에 적힌 사실을 바탕으로 항목 초안을 채워 드려요.
            </p>
            <ul className="record-picker-list">
              {availableSources.map((src) => {
                const meta = [src.org, src.period].filter((v) => Boolean(v && v.trim())).join(' · ');
                const snippet = sourcePreviewSnippet(src);
                return (
                  <li key={src.id} className="record-picker-item">
                    <div className="record-picker-item-info">
                      <span className="record-picker-item-title">{src.title || '제목 없는 원자료'}</span>
                      {meta && <span className="record-picker-item-meta">{meta}</span>}
                      {snippet && <span className="record-picker-item-snippet">{snippet}</span>}
                    </div>
                    <button
                      type="button"
                      className="record-btn record-btn-soft record-btn-xs"
                      disabled={disabled}
                      onClick={() => handleAddSource(src.id)}
                    >
                      <Plus size={13} aria-hidden="true" /> 추가
                    </button>
                  </li>
                );
              })}
            </ul>
            <div className="record-picker-footer">
              <span className="record-picker-desc">찾는 경험이 없나요?</span>
              <button
                type="button"
                className="record-btn record-btn-ghost record-btn-xs"
                disabled={disabled}
                onClick={onLinkSources}
              >
                <Link2 size={12} aria-hidden="true" /> 다른 원자료 연결하기
              </button>
            </div>
          </section>
        )}

        {/* Paper Lead: Headline + Summary */}
        <section className="record-lead" aria-label="문서 머릿말">
          <div className="record-lead-field">
            <label htmlFor={`${uid}-headline`} className="record-micro-label">
              {copy.headlineLabel}
            </label>
            <RecordAutoTextarea
              id={`${uid}-headline`}
              className="record-headline-input"
              minRows={1}
              maxHeight={140}
              value={cleanValue.headline}
              disabled={disabled}
              placeholder={copy.headlinePlaceholder}
              onValueChange={(next) => onChange(updateRecordHeadline(cleanValue, next))}
            />
          </div>

          <div className="record-lead-field">
            <label htmlFor={`${uid}-summary`} className="record-micro-label">
              {copy.summaryLabel}
            </label>
            <RecordAutoTextarea
              id={`${uid}-summary`}
              className="record-summary-input"
              minRows={2}
              maxHeight={220}
              value={cleanValue.summary}
              disabled={disabled}
              placeholder={copy.summaryPlaceholder}
              onValueChange={(next) => onChange(updateRecordSummary(cleanValue, next))}
            />
          </div>

          {entryCount > 0 && leadHasGap && (
            <div className="record-lead-assist">
              <span className="record-lead-hint">
                항목을 먼저 정리한 뒤 한 줄 제목과 요약을 묶어 쓰면 자연스러워요.
              </span>
              <button
                type="button"
                className="record-btn record-btn-ghost record-btn-xs"
                disabled={disabled}
                title="AI 대화창 입력칸에 질문 초안만 채워 드려요. 바로 보내지 않아요."
                onClick={() =>
                  handleAskPrefill(
                    buildLeadAskMessage(kind, cleanValue),
                    '대화창에 제목과 요약 정리 질문을 채워 두었어요.',
                  )
                }
              >
                <MessageSquarePlus size={13} aria-hidden="true" />
                대화창에 요약 질문 채우기
              </button>
            </div>
          )}
        </section>

        {/* Undo Banner after Entry Removal */}
        {lastRemoved && (
          <div className="record-undo-bar" role="region" aria-label="항목 제거 되돌리기">
            <span className="record-undo-text">
              「{lastRemoved.entry.title.trim() || sourceMap.get(lastRemoved.entry.source_id)?.title || copy.itemNoun}」
              항목을 문서에서 뺐어요. 원자료 자체는 그대로 남아 있어요.
            </span>
            <div className="record-undo-actions">
              <button
                ref={undoBtnRef}
                type="button"
                className="record-btn record-btn-soft record-btn-xs"
                disabled={disabled}
                onClick={handleUndoRemove}
              >
                <RotateCcw size={12} aria-hidden="true" /> 되돌리기
              </button>
              <button
                type="button"
                className="record-btn record-btn-ghost record-btn-icon"
                aria-label="알림 닫기"
                onClick={() => setLastRemoved(null)}
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}

        {/* Empty State 1: No linked sources at all */}
        {entryCount === 0 && sources.length === 0 && (
          <section className="record-empty" aria-label="원자료 연결 안내">
            <h2 className="record-empty-title">{copy.emptySourcesTitle}</h2>
            <p className="record-empty-body">{copy.emptySourcesBody}</p>
            <div className="record-empty-actions">
              <button
                type="button"
                className="record-btn record-btn-primary"
                disabled={disabled}
                onClick={onLinkSources}
              >
                <Link2 size={14} aria-hidden="true" /> 원자료 연결하기
              </button>
            </div>
          </section>
        )}

        {/* Empty State 2: Linked sources exist, none added yet */}
        {entryCount === 0 && sources.length > 0 && (
          <section className="record-empty" aria-label={`연결된 원자료에서 ${copy.itemNoun} 고르기`}>
            <h2 className="record-empty-title">{copy.emptyEntriesTitle}</h2>
            <p className="record-empty-body">{copy.emptyEntriesBody}</p>
            <ul className="record-picker-list">
              {availableSources.map((src) => {
                const meta = [src.org, src.period].filter((v) => Boolean(v && v.trim())).join(' · ');
                const snippet = sourcePreviewSnippet(src);
                return (
                  <li key={src.id} className="record-picker-item">
                    <div className="record-picker-item-info">
                      <span className="record-picker-item-title">{src.title || '제목 없는 원자료'}</span>
                      {meta && <span className="record-picker-item-meta">{meta}</span>}
                      {snippet && <span className="record-picker-item-snippet">{snippet}</span>}
                    </div>
                    <button
                      type="button"
                      className="record-btn record-btn-primary record-btn-xs"
                      disabled={disabled}
                      onClick={() => handleAddSource(src.id)}
                    >
                      <Plus size={13} aria-hidden="true" /> 추가
                    </button>
                  </li>
                );
              })}
            </ul>
            <div className="record-empty-actions">
              <button
                type="button"
                className="record-btn record-btn-ghost record-btn-xs"
                disabled={disabled}
                onClick={onLinkSources}
              >
                <Link2 size={13} aria-hidden="true" /> 다른 원자료 더 연결하기
              </button>
            </div>
          </section>
        )}

        {/* Ordered Record Entries */}
        {entryCount > 0 && (
          <section className="record-entries-section" aria-label={`${copy.itemNoun} 목록`}>
            <div className="record-entries-bar">
              <span className="record-entries-caption">
                적힌 순서대로 문서에 실려요 · 항목을 눌러 바로 고치거나 원자료를 대조하세요
              </span>
              {expandedIds.size > 1 && (
                <button
                  type="button"
                  className="record-btn record-btn-ghost record-btn-xs"
                  onClick={() => setExpandedIds(new Set())}
                >
                  모두 접기
                </button>
              )}
            </div>

            <div className="record-entries-list">
              {cleanValue.entries.map((entry, idx) => {
                const source = sourceMap.get(entry.source_id);
                const isExpanded = expandedIds.has(entry.source_id);
                const isEvidenceOpen = evidenceOpenIds.has(entry.source_id);
                const hasDetailsContent = Boolean(entry.tools.trim() || entry.link.trim());
                const showDetails = hasDetailsContent || detailsOpenIds.has(entry.source_id);
                const gaps = analyzeEntryGaps(entry);
                const displayTitle = entry.title.trim() || source?.title?.trim() || '';
                const metaParts = [entry.org, entry.period, entry.role]
                  .map((v) => v.trim())
                  .filter(Boolean);
                const validHref = safeHttpUrl(entry.link);
                const toolTokens = splitToolsDisplay(entry.tools);
                const panelId = `${uid}-entry-body-${idx}`;
                const focusedFieldForEntry =
                  activeFocus && activeFocus.sourceId === entry.source_id ? activeFocus.field : null;
                const seedNotice = seedNotices?.[entry.source_id];
                const seedNoticeBox = seedNotice && seedNotice.fields.length > 0 ? (
                  <div className="record-seed-notice" role="status">
                    <div className="record-seed-notice-text">
                      <AlertCircle size={14} aria-hidden="true" />
                      <span>{formatSeedOmissionMessage(seedNotice)}</span>
                    </div>
                    <div className="record-seed-notice-actions">
                      {!isEvidenceOpen && (
                        <button
                          type="button"
                          className="record-btn record-btn-soft record-btn-xs"
                          onClick={() => openEvidenceForSeedNotice(entry.source_id, seedNotice.fields[0]?.field)}
                        >
                          <BookOpen size={12} aria-hidden="true" /> 원자료 대조 열기
                        </button>
                      )}
                      {onDismissSeedNotice && (
                        <button
                          type="button"
                          className="record-btn record-btn-ghost record-btn-xs"
                          onClick={() => onDismissSeedNotice(entry.source_id)}
                        >
                          확인했어요
                        </button>
                      )}
                    </div>
                  </div>
                ) : null;

                return (
                  <section
                    key={entry.source_id}
                    className={`record-entry${isExpanded ? ' is-expanded' : ''}`}
                    aria-label={`${idx + 1}번째 ${copy.itemNoun}: ${displayTitle || '제목 미입력'}`}
                  >
                    <div className="record-entry-head">
                      <button
                        type="button"
                        className="record-entry-toggle"
                        aria-expanded={isExpanded}
                        aria-controls={panelId}
                        onClick={() => toggleExpanded(entry.source_id)}
                      >
                        <span className="record-entry-index" aria-hidden="true">
                          {formatOrdinal(idx)}
                        </span>
                        <span className="record-entry-heading">
                          <span className="record-entry-title-line">
                            <span
                              className={`record-entry-title${entry.title.trim() ? '' : ' is-placeholder'}`}
                            >
                              {entry.title.trim() || (source?.title ? `${source.title} (제목 확인 필요)` : '제목을 적어 주세요')}
                            </span>
                            {!source && (
                              <span
                                className="record-evidence-num-badge"
                                title="연결 목록에서 빠진 원자료예요"
                              >
                                원자료 미연결
                              </span>
                            )}
                          </span>
                          <span className="record-entry-meta">
                            {metaParts.length > 0
                              ? metaParts.join(' · ')
                              : '소속, 기간, 내 역할을 아직 적지 않았어요'}
                          </span>
                        </span>
                      </button>

                      <div className="record-entry-controls">
                        <div className="record-order-group" role="group" aria-label="항목 순서 바꾸기">
                          <button
                            type="button"
                            className="record-btn record-btn-ghost"
                            disabled={disabled || idx === 0}
                            aria-label={`${idx + 1}번째 항목 위로 옮기기`}
                            title="위로 옮기기"
                            onClick={() => handleMove(entry.source_id, -1)}
                          >
                            <ArrowUp size={13} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            className="record-btn record-btn-ghost"
                            disabled={disabled || idx === entryCount - 1}
                            aria-label={`${idx + 1}번째 항목 아래로 옮기기`}
                            title="아래로 옮기기"
                            onClick={() => handleMove(entry.source_id, 1)}
                          >
                            <ArrowDown size={13} aria-hidden="true" />
                          </button>
                        </div>

                        <button
                          type="button"
                          className={`record-btn record-btn-xs record-evidence-btn${isEvidenceOpen ? ' is-open' : ''}`}
                          aria-pressed={isEvidenceOpen}
                          aria-label={`${displayTitle || `${idx + 1}번째 항목`} 원자료 대조 ${isEvidenceOpen ? '닫기' : '열기'}`}
                          onClick={() => toggleEvidence(entry.source_id)}
                        >
                          <BookOpen size={13} aria-hidden="true" />
                          원자료
                        </button>

                        <button
                          type="button"
                          className="record-btn record-btn-ghost record-btn-xs"
                          aria-expanded={isExpanded}
                          aria-controls={panelId}
                          onClick={() => toggleExpanded(entry.source_id)}
                        >
                          {isExpanded ? (
                            <>
                              <ChevronUp size={13} aria-hidden="true" /> 접기
                            </>
                          ) : (
                            <>
                              <ChevronDown size={13} aria-hidden="true" /> 편집
                            </>
                          )}
                        </button>

                        <button
                          type="button"
                          className="record-btn record-btn-danger-ghost record-btn-icon"
                          disabled={disabled}
                          aria-label={`${displayTitle || `${idx + 1}번째 항목`} 문서에서 빼기`}
                          title="문서에서 빼기"
                          onClick={() => handleRemove(entry.source_id)}
                        >
                          <Trash2 size={13} aria-hidden="true" />
                        </button>
                      </div>
                    </div>

                    {/* Compact Read-First Preview (when collapsed) */}
                    {!isExpanded && (
                      <div className="record-entry-preview">
                        {seedNoticeBox}
                        {NARRATIVE_FIELDS.some((f) => Boolean(entry[f].trim())) ? (
                          <div className="record-preview-grid">
                            {NARRATIVE_FIELDS.map((field) => {
                              const text = entry[field].trim();
                              if (!text) return null;
                              return (
                                <div key={field} className="record-preview-row">
                                  <span className="record-preview-kicker">
                                    {copy.narrativeLabels[field].short}
                                  </span>
                                  <span className="record-preview-text">{text}</span>
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <p className="record-preview-empty">
                            아직 본문 칸이 비어 있어요. 항목을 펼쳐 원자료와 대조하며 내 말로 채워 주세요.
                          </p>
                        )}

                        {(toolTokens.length > 0 || entry.link.trim()) && (
                          <div className="record-preview-extras">
                            {toolTokens.map((tool) => (
                              <span key={tool} className="record-tool-tag">
                                {tool}
                              </span>
                            ))}
                            {validHref ? (
                              <a
                                href={validHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="record-link-inline"
                              >
                                <ExternalLink size={12} aria-hidden="true" />
                                {entry.link.trim()}
                              </a>
                            ) : (
                              entry.link.trim() && (
                                <span className="record-link-plain">{entry.link.trim()}</span>
                              )
                            )}
                          </div>
                        )}

                        {gaps.missingKeys.length > 0 && (
                          <div className="record-gap-strip" aria-label="비어 있는 칸 바로 채우기">
                            <span className="record-gap-label">내 말로 채울 칸</span>
                            {gaps.missingKeys.map((field) => (
                              <button
                                key={field}
                                type="button"
                                className="record-gap-chip"
                                disabled={disabled}
                                onClick={() => openAndFocusField(entry.source_id, field)}
                              >
                                + {getFieldShortLabel(field)}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Expanded Inline Editor + Optional Linked Evidence Lookup */}
                    {isExpanded && (
                      <div
                        id={panelId}
                        className={`record-entry-body${isEvidenceOpen ? ' has-evidence' : ''}`}
                      >
                        <div className="record-editor-pane">
                          {seedNoticeBox}
                          {/* Layer 1: Identity & Scope */}
                          <div className="record-identity-grid">
                            <div className="record-field record-identity-title-field">
                              <label
                                htmlFor={`${uid}-${idx}-title`}
                                className="record-field-label"
                              >
                                <span
                                  className={`record-field-dot${entry.title.trim() ? '' : ' is-empty'}`}
                                  aria-hidden="true"
                                />
                                {copy.titleLabel}
                              </label>
                              <input
                                ref={registerFieldRef(entry.source_id, 'title')}
                                id={`${uid}-${idx}-title`}
                                type="text"
                                className="record-input"
                                value={entry.title}
                                disabled={disabled}
                                placeholder={copy.titlePlaceholder}
                                onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'title' })}
                                onChange={(e) => handleFieldChange(entry.source_id, 'title', e.target.value)}
                              />
                            </div>

                            <div className="record-field">
                              <label htmlFor={`${uid}-${idx}-org`} className="record-field-label">
                                {copy.orgLabel}
                              </label>
                              <input
                                ref={registerFieldRef(entry.source_id, 'org')}
                                id={`${uid}-${idx}-org`}
                                type="text"
                                className="record-input"
                                value={entry.org}
                                disabled={disabled}
                                placeholder={copy.orgPlaceholder}
                                onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'org' })}
                                onChange={(e) => handleFieldChange(entry.source_id, 'org', e.target.value)}
                              />
                            </div>

                            <div className="record-field">
                              <label htmlFor={`${uid}-${idx}-period`} className="record-field-label">
                                {copy.periodLabel}
                              </label>
                              <input
                                ref={registerFieldRef(entry.source_id, 'period')}
                                id={`${uid}-${idx}-period`}
                                type="text"
                                className="record-input"
                                value={entry.period}
                                disabled={disabled}
                                placeholder={copy.periodPlaceholder}
                                onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'period' })}
                                onChange={(e) => handleFieldChange(entry.source_id, 'period', e.target.value)}
                              />
                            </div>

                            <div className="record-field record-identity-role-field">
                              <label htmlFor={`${uid}-${idx}-role`} className="record-field-label">
                                <span
                                  className={`record-field-dot${entry.role.trim() ? '' : ' is-empty'}`}
                                  aria-hidden="true"
                                />
                                {copy.roleLabel}
                              </label>
                              <input
                                ref={registerFieldRef(entry.source_id, 'role')}
                                id={`${uid}-${idx}-role`}
                                type="text"
                                className="record-input"
                                value={entry.role}
                                disabled={disabled}
                                placeholder={copy.rolePlaceholder}
                                onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'role' })}
                                onChange={(e) => handleFieldChange(entry.source_id, 'role', e.target.value)}
                              />
                            </div>
                          </div>

                          {/* Layer 2: Structured Narrative (context / decision / action / result) */}
                          <div className="record-narrative-stack">
                            {NARRATIVE_FIELDS.map((field) => {
                              const spec = copy.narrativeLabels[field];
                              const fieldVal = entry[field];
                              const isEmpty = !fieldVal.trim();
                              const seedFieldNotice = seedNotice?.fields.find((f) => f.field === field);
                              const checkNumbers = seedFieldNotice
                                ? seedFieldNotice.reasons.includes('number')
                                : hasOmittedQuantity(source, field, fieldVal);
                              const hasCue =
                                !isEvidenceOpen &&
                                (Boolean(seedFieldNotice) || checkNumbers || (isEmpty && sourceHasEvidenceForField(source, field)));
                              return (
                                <div key={field} className="record-field">
                                  <div className="record-field-head">
                                    <label htmlFor={`${uid}-${idx}-${field}`} className="record-field-label">
                                      <span
                                        className={`record-field-dot${isEmpty ? ' is-empty' : ''}`}
                                        aria-hidden="true"
                                      />
                                      {spec.label}
                                    </label>
                                    {hasCue && (
                                      <button
                                        type="button"
                                        className="record-field-cue"
                                        onClick={() => {
                                          setActiveFocus({ sourceId: entry.source_id, field });
                                          toggleEvidence(entry.source_id);
                                        }}
                                      >
                                        {checkNumbers ? '원자료와 수치 대조' : '원자료에 관련 메모 있음 · 보기'}
                                      </button>
                                    )}
                                  </div>
                                  <RecordAutoTextarea
                                    inputRef={registerFieldRef(entry.source_id, field)}
                                    id={`${uid}-${idx}-${field}`}
                                    className="record-textarea"
                                    minRows={2}
                                    maxHeight={260}
                                    value={fieldVal}
                                    disabled={disabled}
                                    placeholder={spec.placeholder}
                                    onFocus={() => setActiveFocus({ sourceId: entry.source_id, field })}
                                    onValueChange={(next) => handleFieldChange(entry.source_id, field, next)}
                                  />
                                  {isEmpty && <span className="record-field-helper">{spec.helper}</span>}
                                </div>
                              );
                            })}
                          </div>

                          {/* Layer 3: Progressive Disclosure for Tools & Plain Evidence Link */}
                          <div className="record-details-block">
                            {!showDetails ? (
                              <div>
                                <button
                                  type="button"
                                  className="record-btn record-btn-ghost record-btn-xs"
                                  disabled={disabled}
                                  onClick={() =>
                                    setDetailsOpenIds((prev) => {
                                      const next = new Set(prev);
                                      next.add(entry.source_id);
                                      return next;
                                    })
                                  }
                                >
                                  <Plus size={12} aria-hidden="true" />
                                  도구 · 기술과 증빙 링크 더 적기
                                </button>
                              </div>
                            ) : (
                              <div className="record-details-grid">
                                <div className="record-field">
                                  <label htmlFor={`${uid}-${idx}-tools`} className="record-field-label">
                                    {copy.toolsLabel}
                                  </label>
                                  <input
                                    ref={registerFieldRef(entry.source_id, 'tools')}
                                    id={`${uid}-${idx}-tools`}
                                    type="text"
                                    className="record-input"
                                    value={entry.tools}
                                    disabled={disabled}
                                    placeholder={copy.toolsPlaceholder}
                                    onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'tools' })}
                                    onChange={(e) => handleFieldChange(entry.source_id, 'tools', e.target.value)}
                                  />
                                </div>

                                <div className="record-field">
                                  <label htmlFor={`${uid}-${idx}-link`} className="record-field-label">
                                    {copy.linkLabel}
                                  </label>
                                  <input
                                    ref={registerFieldRef(entry.source_id, 'link')}
                                    id={`${uid}-${idx}-link`}
                                    type="url"
                                    className="record-input"
                                    value={entry.link}
                                    disabled={disabled}
                                    placeholder={copy.linkPlaceholder}
                                    onFocus={() => setActiveFocus({ sourceId: entry.source_id, field: 'link' })}
                                    onChange={(e) => handleFieldChange(entry.source_id, 'link', e.target.value)}
                                  />
                                  {entry.link.trim() && (
                                    <div className="record-link-preview-row">
                                      {validHref ? (
                                        <a
                                          href={validHref}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          className="record-link-inline"
                                        >
                                          <ExternalLink size={12} aria-hidden="true" />
                                          새 창에서 증빙 링크 확인
                                        </a>
                                      ) : (
                                        <span>
                                          <AlertCircle size={12} aria-hidden="true" style={{ verticalAlign: '-2px', marginRight: 4 }} />
                                          http:// 또는 https://로 시작하는 일반 웹 주소로 적어 주세요.
                                        </span>
                                      )}
                                    </div>
                                  )}
                                </div>
                              </div>
                            )}
                          </div>

                          {/* Quiet Gap Helper & Chat Prefill Action */}
                          <div className="record-entry-assist">
                            <span className="record-entry-assist-note">
                              {gaps.missingKeys.length > 0
                                ? `아직 비어 있는 칸: ${gaps.missingKeys.map(getFieldShortLabel).join(' · ')}`
                                : '핵심 칸을 모두 채웠어요. 원자료와 어긋난 사실이 없는지 한 번만 대조해 보세요.'}
                            </span>
                            <button
                              type="button"
                              className="record-btn record-btn-ghost record-btn-xs"
                              disabled={disabled}
                              title="AI 대화창 입력칸에 질문 초안만 채워 드려요. 바로 보내지 않아요."
                              onClick={() =>
                                handleAskPrefill(
                                  buildGapAskMessage(kind, entry, gaps.missingKeys, source?.title),
                                  '대화창에 질문 초안을 채워 두었어요. 확인한 뒤 직접 보내 주세요.',
                                )
                              }
                            >
                              <MessageSquarePlus size={13} aria-hidden="true" />
                              {gaps.missingKeys.length > 0 ? '빈 칸 정리 질문 채우기' : '다듬기 질문 채우기'}
                            </button>
                          </div>
                        </div>

                        {/* Linked Evidence Lookup Panel */}
                        {isEvidenceOpen && (
                          <EvidenceLookupPanel
                            source={source}
                            activeField={focusedFieldForEntry}
                            disabled={disabled}
                            onClose={() => toggleEvidence(entry.source_id)}
                            onLinkSources={onLinkSources}
                          />
                        )}
                      </div>
                    )}
                  </section>
                );
              })}
            </div>
          </section>
        )}

        {/* Quiet Sheet Footer */}
        {entryCount > 0 && (
          <footer className="record-footer">
            <span className="record-footer-note">
              {availableSources.length > 0
                ? `아직 담지 않은 연결 원자료가 ${availableSources.length}개 있어요.`
                : '연결된 원자료를 모두 문서에 담았어요.'}
            </span>
            <div className="record-masthead-actions">
              {availableSources.length > 0 ? (
                <button
                  type="button"
                  className="record-btn record-btn-soft record-btn-xs"
                  disabled={disabled}
                  onClick={() => setPickerOpen(true)}
                >
                  <Plus size={13} aria-hidden="true" /> {copy.addButtonLabel}
                </button>
              ) : (
                <button
                  type="button"
                  className="record-btn record-btn-ghost record-btn-xs"
                  disabled={disabled}
                  onClick={onLinkSources}
                >
                  <Link2 size={13} aria-hidden="true" /> 원자료 더 연결하기
                </button>
              )}
            </div>
          </footer>
        )}
      </article>
    </div>
  );
};
