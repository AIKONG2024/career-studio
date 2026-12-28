import { Activity } from '../motion/Activity';
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { DocPreview } from './DocPreview';
import { sampleDoc } from './docPreviewModel';
import './DocumentExamples.css';

export interface FormatExample {
  id: string;
  kind: 'resume' | 'portfolio';
  name: string;
  hint: string;
  steps: string[];
  sample: string[];
  variants?: { label: string; lines: string[] }[];
  reading?: { year: number; source: string; note: string };
  attribution: string;
  url: string;
}

interface ShelfExample {
  items: FormatExample[];
  initial: FormatExample;
  sampleLabel: string;
  changeSample: (label: string) => void;
}

export interface DocumentExamplesProps {
  shelf?: ShelfExample;
  kind: 'resume' | 'portfolio';
  selected: string;
  load: (kind: 'resume' | 'portfolio') => Promise<FormatExample[]>;
  onSelect: (id: string) => Promise<void>;
  draftOnSelect?: boolean;
  disabled?: boolean;
}

type Kind = FormatExample['kind'];
type LoadStatus = 'idle' | 'loading' | 'ready' | 'error';

interface CatalogBucket {
  status: LoadStatus;
  items: FormatExample[];
  error: string;
}

const INITIAL_BUCKET: CatalogBucket = { status: 'idle', items: [], error: '' };
const QUIET_MS = 220;
const SLOW_MS = 6000;

const COPY: Record<
  Kind,
  {
    eyebrow: string;
    title: string;
    lede: string;
    sheetKind: string;
    sheetAria: string;
    syntheticBadge: string;
    sheetNote: string;
    triggerContext: string;
  }
> = {
  resume: {
    eyebrow: '이력서 구성 예시',
    title: '이력서 첫 줄 고르기',
    lede: '같은 경험이라도 첫 줄에 무엇을 놓느냐에 따라 다르게 읽혀요.',
    sheetKind: '이력서 축소판',
    sheetAria: '가상 이력서 축소판',
    syntheticBadge: '가상 예시 · 실제 합격 글 아님',
    sheetNote: '예시 문장은 본문에 넣지 않고, 내 기록의 순서만 참고해요.',
    triggerContext: '이력서 구성 예시',
  },
  portfolio: {
    eyebrow: '포트폴리오 구성 예시',
    title: '프로젝트를 보여 주는 순서',
    lede: '같은 작업을 다른 순서로 담았어요. 먼저 보여 주고 싶은 부분을 골라 보세요.',
    sheetKind: '포트폴리오 축소판',
    sheetAria: '가상 포트폴리오 축소판',
    syntheticBadge: '가상 예시 · 실제 제출본 아님',
    sheetNote: '예시 문장은 본문에 넣지 않고, 자료·과정·직접 기여의 순서만 참고해요.',
    triggerContext: '포트폴리오 구성 예시',
  },
};

/** 가장 최근 비동기 요청만 반영하도록 제어한다. */
export function latestGate() {
  let token = 0;
  return {
    next(): number {
      token += 1;
      return token;
    },
    isCurrent(t: number): boolean {
      return t === token;
    },
    cancel(): void {
      token += 1;
    },
  };
}

/** 저장·해제 요청 중 중복 클릭을 동기적으로 막는 잠금. */
export function createActionLock() {
  let locked = false;
  return {
    isLocked(): boolean {
      return locked;
    },
    async run<T>(task: () => Promise<T> | T): Promise<{ skipped: true } | { skipped: false; value: T }> {
      if (locked) return { skipped: true };
      locked = true;
      try {
        const value = await Promise.resolve(task());
        return { skipped: false, value };
      } finally {
        locked = false;
      }
    },
  };
}

function readingFrom(raw: unknown): FormatExample['reading'] {
  if (!raw || typeof raw !== 'object') return;
  const { year, source, note } = raw as Record<string, unknown>;
  if (typeof year !== 'number' || !Number.isInteger(year) || year < 1900 || year > 2023) return;
  if (typeof source !== 'string' || !source.trim() || typeof note !== 'string' || !note.trim()) return;
  return { year, source: source.trim(), note: note.trim() };
}

function variantsFrom(raw: unknown): FormatExample['variants'] {
  if (!Array.isArray(raw)) return;
  const variants: NonNullable<FormatExample['variants']> = [];
  for (const row of raw) {
    if (!row || typeof row.label !== 'string' || !row.label.trim() || !Array.isArray(row.lines)) continue;
    if (variants.some(({label}) => label === row.label.trim())) continue;
    const lines = row.lines.map((s: unknown) => typeof s === 'string' ? s.trim() : '').filter(Boolean).slice(0, 8);
    if (lines.length) variants.push({ label: row.label.trim(), lines });
  }
  return variants.length > 1 ? variants : undefined;
}

/** 서버가 돌려준 예시 목록을 새 객체로 정규화한다. 원문 객체는 수정하지 않고, 외부 url은 렌더링에 쓰지 않는다. */
export function normalizeExamples(raw: unknown, kind: Kind): FormatExample[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: FormatExample[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== 'object') continue;
    const obj = entry as Record<string, unknown>;
    const id = typeof obj.id === 'string' ? obj.id.trim() : '';
    const name = typeof obj.name === 'string' ? obj.name.trim() : '';
    const itemKind = obj.kind === 'resume' || obj.kind === 'portfolio' ? obj.kind : null;
    if (!id || !name || itemKind !== kind || seen.has(id)) continue;
    seen.add(id);
    const steps = Array.isArray(obj.steps)
      ? obj.steps.map((x) => (typeof x === 'string' ? x.trim() : '')).filter(Boolean).slice(0, 8)
      : [];
    const sample = Array.isArray(obj.sample)
      ? obj.sample.map((x) => (typeof x === 'string' ? x.trim() : '')).filter(Boolean).slice(0, 8)
      : [];
    out.push({
      id,
      kind,
      name,
      hint: typeof obj.hint === 'string' ? obj.hint.trim() : '',
      steps,
      sample,
      reading: readingFrom(obj.reading),
      variants: variantsFrom(obj.variants),
      attribution: typeof obj.attribution === 'string' ? obj.attribution.trim() : '',
      // 타입 호환용으로 보존하되 화면·링크·네트워크에 절대 사용하지 않는다.
      url: typeof obj.url === 'string' ? obj.url.trim() : '',
    });
  }
  return out;
}

export function sampleFor(item: FormatExample, label: string): string[] {
  // 예시를 전환했을 때 선택 상자가 가리키는 첫 항목과 본문이 다르지 않게 한다.
  return (item.variants?.find(v => v.label === label) ?? item.variants?.[0])?.lines ?? item.sample;
}

// 읽는 동안에만 바뀐다. 고른 서류 구성이나 AI 요청에는 이 예시의 주제를 넣지 않는다.
export function SamplePicker({item, label, change}: {
  item: FormatExample; label: string; change: (value: string) => void;
}) {
  const options = item.variants;
  if (!options?.length) return null;
  const current = options.some(v => v.label === label) ? label : options[0].label;
  return <label className="de-sample-picker">가상 예시
    <select aria-label="가상 예시 바꾸기" value={current} onChange={e => change(e.target.value)}>
      {options.map(v => <option key={v.label}>{v.label}</option>)}
    </select>
  </label>;
}

export function ReadingSource({item}: {item: FormatExample}) {
  const {reading, attribution} = item;
  const credit = attribution && <span className="de-attribution">{`참고한 곳 · ${attribution}`}</span>;
  if (!reading) return credit || null;
  return <details className="de-reading">
    <summary>{reading.year}년 · {reading.source}</summary>
    <p>{reading.note}</p>
    {credit}
  </details>;
}

/** 작은 실물 축소판의 첫 줄(제목)과 나머지 근거/과정·캡션 줄을 나눈다. */
export function splitSpecimen(sample: readonly string[]): { title: string; lines: string[] } {
  const clean = sample.map((s) => s.trim()).filter(Boolean);
  if (clean.length === 0) return { title: '', lines: [] };
  return { title: clean[0], lines: clean.slice(1) };
}

/** 포트폴리오 축소판에서 마지막 캡션 줄을 시각적으로 구분하기 위한 판별. */
export function isCaptionLine(line: string, index: number, total: number): boolean {
  return total >= 2 && index === total - 1 && /^(캡션|그림|도표|표\s*\d|\[그림|\[표)/.test(line.trim());
}

/** 마운트 한 줄 표시 문구. 선택된 ID 원문은 절대 노출하지 않는다. */
export function resolveTriggerLabel(
  selected: string,
  items: readonly FormatExample[],
): { text: string; matched: boolean } {
  const sel = String(selected ?? '').trim();
  if (!sel) return { text: '구성 예시 보기', matched: false };
  const hit = items.find((it) => it.id === sel);
  if (hit) return { text: hit.name, matched: true };
  return { text: '선택한 구성 예시', matched: false };
}

/** 책갈피 탭 키보드 이동 대상 색인을 계산한다. */
export function nextTabIndex(current: number, length: number, key: string): number | null {
  if (length <= 0) return null;
  if (key === 'ArrowRight' || key === 'ArrowDown') return (current + 1) % length;
  if (key === 'ArrowLeft' || key === 'ArrowUp') return (current - 1 + length) % length;
  if (key === 'Home') return 0;
  if (key === 'End') return length - 1;
  return null;
}

/** 내부 경로·스택·URL이 섞인 기술 오류는 숨기고 안전한 한국어 안내만 보여 준다. */
export function safeErrorText(err: unknown, fallback: string): string {
  const raw = err && typeof err === 'object' && 'message' in err ? String((err as { message: unknown }).message ?? '') : '';
  const clean = raw.replace(/\s+/g, ' ').trim();
  if (
    !clean ||
    clean.length > 120 ||
    /https?:\/\/|[\\/]{2,}|\/(Users|home|private|var)\/|[A-Z]:\\|Traceback|Error:|at \w+ \(/.test(clean)
  ) {
    return fallback;
  }
  return clean;
}

function useWaitStage(active: boolean): 'none' | 'quiet' | 'slow' {
  const [stage, setStage] = useState<'none' | 'quiet' | 'slow'>('none');
  useEffect(() => {
    if (!active) {
      setStage('none');
      return undefined;
    }
    const a = window.setTimeout(() => setStage('quiet'), QUIET_MS);
    const b = window.setTimeout(() => setStage('slow'), SLOW_MS);
    return () => {
      window.clearTimeout(a);
      window.clearTimeout(b);
    };
  }, [active]);
  return stage;
}

function formatIndex(i: number): string {
  return String(i + 1).padStart(2, '0');
}

function resetLoadingBuckets(prev: Record<Kind, CatalogBucket>): Record<Kind, CatalogBucket> {
  const resume = prev.resume.status === 'loading' ? { ...prev.resume, status: 'idle' as LoadStatus, error: '' } : prev.resume;
  const portfolio =
    prev.portfolio.status === 'loading' ? { ...prev.portfolio, status: 'idle' as LoadStatus, error: '' } : prev.portfolio;
  if (resume === prev.resume && portfolio === prev.portfolio) return prev;
  return { resume, portfolio };
}

export interface DocumentExamplesSheetProps {
  shelf?: ShelfExample;
  uid: string;
  titleId: string;
  descId: string;
  titleRef?: React.RefObject<HTMLHeadingElement>;
  tabRefs?: React.MutableRefObject<Array<HTMLButtonElement | null>>;
  kind: Kind;
  status: LoadStatus;
  waitStage: 'none' | 'quiet' | 'slow';
  items: FormatExample[];
  loadError: string;
  activeIndex: number;
  selectedId: string;
  turn: { seq: number; dir: 'none' | 'next' | 'prev' };
  savingAction: 'select' | 'clear' | null;
  draftOnSelect?: boolean;
  saveError: string;
  disabled: boolean;
  onClose: () => void;
  onRetry: () => void;
  onTabSelect: (idx: number, moveFocus: boolean) => void;
  onTabKeyDown: (e: React.KeyboardEvent<HTMLButtonElement>, idx: number) => void;
  onCommitSelect: (nextId: string, action: 'select' | 'clear') => void;
}

export const DocumentExamplesSheet: React.FC<DocumentExamplesSheetProps> = ({
  shelf,
  uid,
  titleId,
  descId,
  titleRef,
  tabRefs,
  kind,
  status,
  waitStage,
  items,
  loadError,
  activeIndex,
  selectedId,
  turn,
  savingAction,
  draftOnSelect,
  saveError,
  disabled,
  onClose,
  onRetry,
  onTabSelect,
  onTabKeyDown,
  onCommitSelect,
}) => {
  const copy = COPY[kind];
  const active = activeIndex >= 0 && activeIndex < items.length ? items[activeIndex] : null;
  const [localLabel,setLocalLabel] = useState('');
  const sampleLabel = shelf?.sampleLabel ?? localLabel;
  const setSampleLabel = shelf?.changeSample ?? setLocalLabel;
  const preview = useMemo(() => active ? sampleDoc({
    kind, name: active.name, steps: active.steps, lines: sampleFor(active, sampleLabel),
  }) : null, [active, kind, sampleLabel]);
  const hasSelection = Boolean(selectedId);
  const isViewingSelected = Boolean(active && hasSelection && active.id === selectedId);
  const busy = savingAction !== null;

  return (
    <div className="de-sheet-shell">
      <header className="de-top">
        <div>
          <p className="de-eyebrow">{copy.eyebrow}</p>
          <h2 id={titleId} ref={titleRef} tabIndex={-1}>
            {copy.title}
          </h2>
        </div>
        <button type="button" className="de-textbtn de-close" disabled={busy} onClick={onClose}>
          닫기
        </button>
      </header>

      <div className="de-body">
        <p className="de-lede" id={descId}>
          {copy.lede}
        </p>

        {status === 'loading' && items.length === 0 && (
          <p className="de-status" aria-live="polite">
            <Activity variant="panel" live={false} label={waitStage === 'slow'
              ? '예시를 여는 데 평소보다 오래 걸리고 있어요' : '구성 예시를 여는 중'} />
          </p>
        )}

        {status === 'error' && items.length === 0 && (
          <div className="de-note de-note--error" role="alert">
            <p>{loadError}</p>
            <button type="button" className="de-textbtn" onClick={onRetry}>
              다시 불러오기
            </button>
          </div>
        )}

        {status === 'ready' && items.length === 0 && (
          <div className="de-note">
            <p className="de-note-lead">표시할 구성 예시가 아직 없어요.</p>
            <p>목록이 준비되면 이 자리에서 흐름을 비교할 수 있어요.</p>
            <button type="button" className="de-textbtn" onClick={onRetry}>
              다시 불러오기
            </button>
          </div>
        )}

        {items.length > 0 && active && (
          <>
            <select className="de-mobile-picker select" aria-label={copy.eyebrow + ' 고르기'}
              value={activeIndex} onChange={e => onTabSelect(Number(e.target.value), false)}>
              {items.map((item, idx)=><option key={item.id} value={idx}>
                {item.name + (selectedId === item.id ? ' · 선택됨' : '')}</option>)}
            </select>
            <div className="de-bookmarks" role="tablist" aria-label={`${copy.eyebrow} 흐름 전환`}>
              {items.map((item, idx) => {
                const isActive = idx === activeIndex;
                const isSaved = selectedId === item.id;
                const tabId = `${uid}-tab-${idx}`;
                const panelId = `${uid}-panel-${idx}`;
                return (
                  <button
                    key={item.id}
                    ref={(node) => {
                      if (tabRefs) tabRefs.current[idx] = node;
                    }}
                    id={tabId}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    aria-controls={panelId}
                    tabIndex={isActive ? 0 : -1}
                    className={`de-bookmark ${isActive ? 'is-active' : ''} ${isSaved ? 'is-saved' : ''}`}
                    onClick={() => onTabSelect(idx, false)}
                    onKeyDown={(e) => onTabKeyDown(e, idx)}
                  >
                    <span className="de-bookmark-head">
                      <span className="de-bookmark-num">{formatIndex(idx)}</span>
                      {isSaved && <span className="de-bookmark-saved">선택됨</span>}
                    </span>
                    <span className="de-bookmark-name">{item.name}</span>
                  </button>
                );
              })}
            </div>

            <div
              id={`${uid}-panel-${activeIndex}`}
              role="tabpanel"
              aria-labelledby={`${uid}-tab-${activeIndex}`}
              className="de-panel"
              tabIndex={0}
            >
              <div className="de-diff">
                <div className="de-diff-meta">
                  <span className="de-diff-label">
                    {`${formatIndex(activeIndex)} · ${active.name}`}
                  </span>
                  <span className={`de-state-tag ${isViewingSelected ? 'is-saved' : ''}`}>
                    {isViewingSelected ? '저장된 흐름' : '미리 보는 중'}
                  </span>
                </div>
                {active.hint && <p className="de-hint">{active.hint}</p>}
              </div>

              <div className="de-paper-stack" key={`${active.id}-${turn.seq}`} data-turn={turn.dir}>
                <div className={`de-specimen de-specimen--${kind}`}>
                  <header className="de-specimen-head">
                    {active.variants?.length
                      ? <SamplePicker item={active} label={sampleLabel} change={setSampleLabel} />
                      : <span className="de-badge-synthetic">{copy.syntheticBadge}</span>}
                    <span className="de-specimen-kind">
                      {`${copy.sheetKind} · ${activeIndex + 1}/${items.length}`}
                    </span>
                  </header>
                  {preview && <DocPreview doc={preview} legend={false} label={copy.sheetAria} />}

                  <footer className="de-specimen-foot">
                    <span className="de-specimen-note">{copy.sheetNote}</span>
                    <ReadingSource item={active} />
                  </footer>
                </div>
              </div>

            </div>
          </>
        )}
      </div>

      <footer className="de-actionbar">
        {saveError ? (
          <p className="de-action-error" role="alert">
            {saveError}
          </p>
        ) : (
          <p className="de-action-copy">
            {shelf ? '이 구성을 쓸 지원서를 다음 화면에서 골라요.' : draftOnSelect && !isViewingSelected ? '선택하면 AI 초안을 요청해요. 받기 전까지 내 글은 그대로예요.' : <>
            <span className="de-action-wide">{isViewingSelected
              ? '지금 저장된 흐름이에요. 다음 AI 초안을 쓸 때 참고해요.'
              : '지금 쓴 본문은 바꾸지 않아요. 저장한 흐름은 다음 AI 대화에서만 참고해요.'}</span>
            <span className="de-action-small">내 글은 그대로 두고 다음 초안에만 참고해요.</span></>}
          </p>
        )}
        <div className="de-actions">
          {hasSelection && (
            <button
              type="button"
              className="de-quiet"
              disabled={disabled || busy}
              aria-busy={savingAction === 'clear'}
              onClick={() => onCommitSelect('', 'clear')}
            >
              {savingAction === 'clear' ? <Activity variant="button" label="해제 중" /> : '선택 해제'}
            </button>
          )}
          {active && (
            <button
              type="button"
              className="de-primary"
              disabled={disabled || busy || isViewingSelected}
              aria-busy={savingAction === 'select'}
              onClick={() => onCommitSelect(active.id, 'select')}
            >
              {savingAction === 'select'
                ? <Activity variant="button" label="저장 중" />
                : isViewingSelected
                  ? '지금 선택한 흐름'
                  : shelf ? '이 구성으로 쓰기' : draftOnSelect ? '이 흐름으로 초안 쓰기' : hasSelection
                    ? '이 흐름으로 바꾸기'
                    : '이 흐름 선택'}
            </button>
          )}
        </div>
      </footer>
    </div>
  );
};

export const DocumentExamples: React.FC<DocumentExamplesProps> = ({
  kind,
  selected,
  shelf,
  load,
  onSelect,
  draftOnSelect,
  disabled = false,
}) => {
  const uid = useId();
  const titleId = `${uid}-title`;
  const descId = `${uid}-desc`;

  const triggerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const downOnBackdrop = useRef(false);
  const mountedRef = useRef(true);
  const loadRef = useRef(load);
  const onSelectRef = useRef(onSelect);
  loadRef.current = load;
  onSelectRef.current = onSelect;

  const loadGate = useMemo(() => latestGate(), []);
  const actionLock = useMemo(() => createActionLock(), []);

  const [open, setOpen] = useState(false);
  const [buckets, setBuckets] = useState<Record<Kind, CatalogBucket>>({
    resume: INITIAL_BUCKET,
    portfolio: INITIAL_BUCKET,
  });
  const [activeId, setActiveId] = useState('');
  const [turn, setTurn] = useState<{ seq: number; dir: 'none' | 'next' | 'prev' }>({ seq: 0, dir: 'none' });
  const [savingAction, setSavingAction] = useState<'select' | 'clear' | null>(null);
  const [saveError, setSaveError] = useState('');

  const selectedTrimmed = String(selected ?? '').trim();
  // 서재는 이미 읽어 온 같은 예시와 소재를 그대로 비교한다.
  const bucket: CatalogBucket = shelf ? {status: 'ready', items: shelf.items, error: ''} : buckets[kind];
  const copy = COPY[kind];

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      loadGate.cancel();
    };
  }, [loadGate]);

  const fetchCatalog = useCallback(
    (targetKind: Kind, silent: boolean) => {
      const token = loadGate.next();
      setBuckets((prev) => {
        const cleaned = resetLoadingBuckets(prev);
        if (silent) return cleaned;
        return {
          ...cleaned,
          [targetKind]: { ...cleaned[targetKind], status: 'loading', error: '' },
        };
      });
      let call: Promise<FormatExample[]>;
      try {
        call = Promise.resolve(loadRef.current(targetKind));
      } catch (e) {
        call = Promise.reject(e);
      }
      call.then(
        (res) => {
          if (!mountedRef.current || !loadGate.isCurrent(token)) return;
          const items = normalizeExamples(res, targetKind);
          setBuckets((prev) => ({
            ...prev,
            [targetKind]: { status: 'ready', items, error: '' },
          }));
        },
        (err) => {
          if (!mountedRef.current || !loadGate.isCurrent(token)) return;
          if (silent) return;
          setBuckets((prev) => ({
            ...prev,
            [targetKind]: {
              status: 'error',
              items: prev[targetKind].items,
              error: safeErrorText(err, '구성 예시를 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.'),
            },
          }));
        },
      );
    },
    [loadGate],
  );

  // 선택된 값이 이미 있을 때 한 줄 표시에서 ID 대신 명칭을 보여 주기 위해 조용히 목록을 받아 둔다.
  useEffect(() => {
    if (!selectedTrimmed) return;
    if (bucket.status === 'ready' || bucket.status === 'loading') return;
    fetchCatalog(kind, true);
  }, [kind, selectedTrimmed, bucket.status, fetchCatalog]);

  // 대화상자를 열었거나 열린 상태에서 문서 종류가 바뀌면 목록을 준비한다.
  useEffect(() => {
    if (!open) return;
    setSaveError('');
    if (bucket.status === 'idle' || bucket.status === 'error') {
      fetchCatalog(kind, false);
    }
  }, [open, kind, bucket.status, fetchCatalog]);

  // 목록이 준비되면 저장된 흐름 또는 첫 번째 흐름을 펼친다.
  useEffect(() => {
    if (!open) return;
    if (bucket.items.length === 0) {
      setActiveId('');
      return;
    }
    setActiveId((prev) => {
      if (prev && bucket.items.some((it) => it.id === prev)) return prev;
      if (selectedTrimmed && bucket.items.some((it) => it.id === selectedTrimmed)) return selectedTrimmed;
      return bucket.items[0].id;
    });
  }, [open, kind, bucket.items, selectedTrimmed]);

  const closeDialog = useCallback(() => {
    if (actionLock.isLocked()) return;
    loadGate.cancel();
    setBuckets(resetLoadingBuckets);
    setSaveError('');
    setOpen(false);
  }, [actionLock, loadGate]);

  // 네이티브 dialog 열기·닫기, Esc 처리, 포커스 복귀.
  useEffect(() => {
    if (!open) return undefined;
    const el = dialogRef.current;
    if (!el) return undefined;
    if (!el.open) {
      if (typeof el.showModal === 'function') {
        try {
          el.showModal();
        } catch {
          el.setAttribute('open', '');
        }
      } else {
        el.setAttribute('open', '');
      }
    }
    titleRef.current?.focus({ preventScroll: true });

    const onCancel = (e: Event) => {
      e.preventDefault();
      closeDialog();
    };
    el.addEventListener('cancel', onCancel);

    return () => {
      el.removeEventListener('cancel', onCancel);
      if (el.open && typeof el.close === 'function') {
        try {
          el.close();
        } catch {
          /* 이미 닫힘 */
        }
      }
      const back = returnFocusRef.current ?? triggerRef.current;
      if (back && typeof back.focus === 'function' && back.isConnected && !back.hasAttribute('disabled')) {
        window.setTimeout(() => {
          if (back.isConnected && !back.hasAttribute('disabled')) {
            back.focus({ preventScroll: true });
          }
        }, 0);
      }
    };
  }, [open, closeDialog]);

  const openDialog = () => {
    if (disabled || open) return;
    const focused = typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;
    returnFocusRef.current = focused && focused !== document.body ? focused : triggerRef.current;
    setSaveError('');
    setTurn({ seq: 0, dir: 'none' });
    if (bucket.items.length > 0) {
      const initial = shelf ? shelf.initial.id :
        selectedTrimmed && bucket.items.some((it) => it.id === selectedTrimmed)
          ? selectedTrimmed
          : bucket.items[0].id;
      setActiveId(initial);
    } else {
      setActiveId('');
    }
    setOpen(true);
  };

  const activeIndex = useMemo(() => {
    if (bucket.items.length === 0) return -1;
    const idx = bucket.items.findIndex((it) => it.id === activeId);
    return idx >= 0 ? idx : 0;
  }, [bucket.items, activeId]);

  const active = activeIndex >= 0 ? bucket.items[activeIndex] : null;
  const waitStage = useWaitStage(open && bucket.status === 'loading');

  const selectTab = (nextIdx: number, moveFocus: boolean) => {
    if (nextIdx < 0 || nextIdx >= bucket.items.length) return;
    const target = bucket.items[nextIdx];
    if (!target) return;
    if (target.id !== active?.id) {
      const dir: 'next' | 'prev' = nextIdx > activeIndex ? 'next' : 'prev';
      setActiveId(target.id);
      setTurn((t) => ({ seq: t.seq + 1, dir }));
      setSaveError('');
    }
    if (moveFocus) {
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const onTabKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
    const nextIdx = nextTabIndex(idx, bucket.items.length, e.key);
    if (nextIdx === null) return;
    e.preventDefault();
    selectTab(nextIdx, true);
  };

  const commitSelect = useCallback(
    async (nextId: string, action: 'select' | 'clear') => {
      if (disabled || actionLock.isLocked()) return;
      if (action === 'select' && (!nextId || nextId === selectedTrimmed)) return;
      if (action === 'clear' && !selectedTrimmed) return;

      setSavingAction(action);
      setSaveError('');
      try {
        const res = await actionLock.run(() => onSelectRef.current(nextId));
        if (res.skipped || !mountedRef.current) return;
        setSavingAction(null);
        loadGate.cancel();
        setBuckets(resetLoadingBuckets);
        setOpen(false);
      } catch (err) {
        if (!mountedRef.current) return;
        setSavingAction(null);
        setSaveError(
          safeErrorText(
            err,
            action === 'clear'
              ? '선택을 해제하지 못했어요. 잠시 뒤 다시 시도해 주세요.'
              : '흐름을 저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.',
          ),
        );
      }
    },
    [disabled, selectedTrimmed, actionLock, loadGate],
  );

  const onBackdropDown = (e: React.MouseEvent<HTMLDialogElement>) => {
    downOnBackdrop.current = e.target === dialogRef.current;
  };
  const onBackdropClick = (e: React.MouseEvent<HTMLDialogElement>) => {
    const ok = downOnBackdrop.current && e.target === dialogRef.current;
    downOnBackdrop.current = false;
    if (ok) closeDialog();
  };

  const trigger = resolveTriggerLabel(selectedTrimmed, bucket.items);
  const hasSelection = Boolean(selectedTrimmed);

  return (
    <div className="de-inline">
      <button
        ref={triggerRef}
        type="button"
        className={shelf ? 'ref-expand' : `de-trigger ${hasSelection ? 'is-selected' : ''}`}
        disabled={disabled}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={shelf ? `${shelf.initial.name} 크게 보기` :
          hasSelection
            ? `${copy.triggerContext}: ${trigger.text}. 눌러서 비교하거나 해제`
            : `${copy.triggerContext}: 구성 예시 보기`
        }
        onClick={openDialog}
      >
        {shelf ? '크게 보기' : <>
        <span className="de-trigger-mark" aria-hidden="true" />
        {hasSelection && trigger.matched && <span className="de-trigger-prefix">구성 예시</span>}
        <span className="de-trigger-text">{trigger.text}</span>
        </>}
      </button>

      {open && (
        <dialog
          ref={dialogRef}
          className="de-dialog"
          aria-labelledby={titleId}
          aria-describedby={descId}
          onMouseDown={onBackdropDown}
          onClick={onBackdropClick}
        >
          <DocumentExamplesSheet
            shelf={shelf}
            uid={uid}
            titleId={titleId}
            descId={descId}
            titleRef={titleRef}
            tabRefs={tabRefs}
            kind={kind}
            status={bucket.status}
            waitStage={waitStage}
            items={bucket.items}
            loadError={bucket.error}
            activeIndex={activeIndex}
            selectedId={selectedTrimmed}
            turn={turn}
            savingAction={savingAction}
            draftOnSelect={draftOnSelect}
            saveError={saveError}
            disabled={disabled}
            onClose={closeDialog}
            onRetry={() => fetchCatalog(kind, false)}
            onTabSelect={selectTab}
            onTabKeyDown={onTabKeyDown}
            onCommitSelect={commitSelect}
          />
        </dialog>
      )}
    </div>
  );
};

export default DocumentExamples;
