import { Activity } from '../motion/Activity';
import React, { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  DEFAULT_SEARCH_COUNT_RULE,
  DEFAULT_YEAR,
  FIRST_GLANCE,
  MAX_SEARCH_COUNT,
  PERIODS,
  SEARCH_COUNT_RULES,
  buildQuery,
  charsLabel,
  referenceAmount,
  countSentence,
  errorText,
  flowOf,
  hasAnchor,
  isLiked,
  latestGate,
  mergeItems,
  metaLine,
  normalizeSearchTerm,
  normalizeShape,
  parseSearchCountRange,
  passYearLabel,
  periodLabel,
  queryKey,
  readingIndex,
  searchCountLabel,
  searchCountRangeLabel,
  searchCountUnit,
  sentenceOrder,
  yearChoices,
  type BuiltQuery,
  type SearchCountError,
  type SearchCountRange,
} from './referencePickerUtils';
import { comparisonParagraphs, sentenceBeats, termMarks } from './pairPages';
import { compareQuestions, realQuestion } from './compareQuestion';
import { ArrowLeft, Check, ChevronDown, ChevronLeft, ChevronRight, Heart, Search, SlidersHorizontal, X } from 'lucide-react';
import { StylePackDownload } from '../StylePackDownload';
import './ReferencePicker.css';

export interface ReferenceItem {
  item_key: string;
  company: string;
  role: string;
  role_group: string;
  pass_year: number;
  question: string;
  qtypes: string[];
  preview: string;
  choice?: string;
  glance?: { lead: string; lengths: number[]; paragraphs: number };
  chars: number;
  counted?: number;
  search_count?: number;
  source: string;
  rating: string;
  match_reasons?: string[];
  ai_reason?: string;
  ai_focus_tip?: string;
}

export interface ReferenceDetail extends ReferenceItem {
  paragraph_ends?: number[];
  sequence?: import('../../api_freepass').ParagraphFlow[];
  answer: string;
  choice: string;
  shape: { title: string; steps: string[]; rhythm: string };
  openings?: { value: string; label: string; step: string }[];
  /** 문단마다 문항의 어느 부분에 답했는지 · 어떻게 입증했는지 · 앞뒤를 어떻게 이었는지. index 는 1부터 */
  argument?: ReferenceArgument[];
}

import type { ReferenceArgument } from './pairPages';
export type { ReferenceArgument } from './pairPages';

export { compareQuestions, realQuestion, sameQuestion } from './compareQuestion';

/** 새 상세 응답의 argument 를 믿을 수 있는 줄만 남겨 문단 차례로 놓는다. */
export function argumentRows(raw: unknown): ReferenceArgument[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<number>();
  const rows: ReferenceArgument[] = [];
  for (const row of raw) {
    if (!row || typeof row !== 'object') continue;
    const r = row as Record<string, unknown>;
    const index = Number(r.index);
    const text = (v: unknown) => (typeof v === 'string' ? v.replace(/\s+/g, ' ').trim() : '');
    const task = text(r.task);
    const move = text(r.move);
    const bridge = text(r.bridge);
    const whole = r.whole_question === true && !task;
    if (!Number.isInteger(index) || index < 1 || seen.has(index) || !(task || move || bridge || whole)) continue;
    seen.add(index);
    rows.push({ index, task, move, bridge, ...(whole && { whole_question: true }) });
  }
  return rows.sort((a, b) => a.index - b.index);
}

export const DEFAULT_ACTION_TEXT = '이 문항으로 쓰기';

export type ReferenceQuery = BuiltQuery;

export interface ReferenceListResult {
  items: ReferenceItem[];
  total: number;
  page: number;
  size: number;
  has_more: boolean;
}

export interface ReferencePickerProps {
  question: string;
  role: string;
  /** 지원 회사. 있으면 같은 회사 · 업종의 글을 앞세운다 */
  company?: string;
  /** 값이 바뀌면 목록을 다시 읽는다 */
  reloadSignal?: number;
  selectedKey?: string;
  limit?: number;
  countRule?: string;
  inline?: boolean;
  rateReference?: (item:ReferenceDetail, liked:boolean) => Promise<{rating:string}>;
  initialDetail?: ReferenceDetail;
  initialYear?: string;
  actionText?: string;
  /** 지금 쓰고 있는 지원서의 문항. 주면 참고 글의 문항과 같은 물음인지 알린다. 검색 기준(question)과 따로 둔다 */
  compareQuestion?: string;
  saving?: boolean;
  saveError?: string;
  loadList: (query: ReferenceQuery, signal?: AbortSignal) => Promise<ReferenceListResult>;
  loadDetail: (key: string, choice?: string) => Promise<ReferenceDetail>;
  onSelect: (detail: ReferenceDetail) => void;
  onClose: () => void;
}

/** 미끄러지는 알약이 설 칸. 고른 것이 없으면(한 해만 보기) 알약을 감춘다 */
const segStyle = (index: number, count: number) =>
  ({ '--rp-seg-idx': Math.max(0, index), '--rp-seg-n': count }) as React.CSSProperties;

type Scope = 'same' | 'all';
type ListStatus = 'loading' | 'ready' | 'error';

interface ListState {
  status: ListStatus;
  /** 이 목록을 만든 질의. 조건이 막 바뀐 순간의 옛 목록과 구분한다. */
  key: string;
  items: ReferenceItem[];
  total: number;
  page: number;
  hasMore: boolean;
  moreLoading: boolean;
  moreError: string;
  error: string;
}

const EMPTY_LIST: ListState = {
  status: 'loading',
  key: '',
  items: [],
  total: 0,
  page: 0,
  hasMore: false,
  moreLoading: false,
  moreError: '',
  error: '',
};

interface DetailState {
  key: string;
  status: 'loading' | 'ready' | 'error';
  detail: ReferenceDetail | null;
  error: string;
}

const LAYOUT_CHIPS = [
  ['', '모든 모양'],
  ['short', '짧은 첫 문장'],
  ['title', '소제목 시작'],
  ['quote', '따옴표 시작'],
  ['sections', '세 문단 이상'],
] as const;

const SLOW_MS = 6000;
const QUIET_MS = 220;
const TERM_DEBOUNCE_MS = 320;

/** 서가와 펼친 글이 한 화면에 들어가는 너비. */
const WIDE_PX = 980;
const useBeforePaint = typeof window === 'undefined' ? useEffect : useLayoutEffect;

/** 같은 물음을 다룬 글은 같은 색 책등을 갖는다. */
function spineOf(item: ReferenceItem): number {
  let n = 0;
  for (const ch of item.qtypes?.[0] || item.role_group || item.company || '') n = (n * 31 + ch.charCodeAt(0)) % 9973;
  return n % 4;
}

/** 첫 문장들의 실제 길이로 한 쪽의 줄을 앉힌다. */
function pageLines(item: ReferenceItem): { width: number; sentence: number }[] {
  const PER_LINE = 26;
  const lengths = (item.glance?.lengths || []).filter((n) => Number.isInteger(n) && n > 0);
  const rows: { width: number; sentence: number }[] = [];
  (lengths.length ? lengths : [Math.min(item.chars || 0, 180)]).forEach((length, sentence) => {
    for (let left = length; left > 0 && rows.length < 9; left -= PER_LINE) {
      rows.push({ width: Math.max(14, Math.min(100, Math.round((left / PER_LINE) * 100))), sentence });
    }
  });
  return rows;
}

function MiniPage({ item }: { item: ReferenceItem }) {
  return <span className="rp-mini" aria-hidden="true">
    {pageLines(item).map((row, i) => <span key={i} data-odd={row.sentence % 2 || undefined} style={{ width: `${row.width}%` }} />)}
  </span>;
}

const isHeading = (text: string) => /^(?:\[[^\]]{1,110}\]|【[^】]{1,110}】|〈[^〉]{1,110}〉|<[^>]{1,110}>)$/.test(text);

/** 검색 표시는 보이는 글자를 바꾸지 않는다. 본문의 이어 친 빈칸도 서버 검색처럼 한 칸으로 친 검색어와 맞춘다. */
function Marked({ text, term }: { text: string; term: string }) {
  const parts = termMarks(text, term);
  return (
    <>
      {parts.map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : <React.Fragment key={i}>{p.text}</React.Fragment>))}
    </>
  );
}

/** 읽기 표시는 즉시, 목록 자리 표시와 긴 대기 안내만 나중에 더한다. */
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

export interface ReferenceCountFilterHandle {
  reset: (focus?: boolean) => void;
}

export const ReferenceCountFilter = React.forwardRef<ReferenceCountFilterHandle, {
  value?: SearchCountRange;
  onChange: (value?: SearchCountRange) => void;
}>(function ReferenceCountFilter({ value, onChange }, ref) {
  const uid = useId();
  const filterFormRef = useRef<HTMLFormElement>(null);
  const countToggleRef = useRef<HTMLButtonElement>(null);
  const minCountRef = useRef<HTMLInputElement>(null);
  const maxCountRef = useRef<HTMLInputElement>(null);
  const [countOpen, setCountOpen] = useState(false);
  const [draftRule, setDraftRule] = useState<SearchCountRange['search_count_rule']>(DEFAULT_SEARCH_COUNT_RULE);
  const [countError, setCountError] = useState<SearchCountError>();
  const countErrorId = `${uid}-count-error`;
  const countHelpId = `${uid}-count-help`;
  const applySearchCount = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const read = (input: HTMLInputElement | null) => input?.validity.badInput ? null : input?.value ?? '';
    const { range, error } = parseSearchCountRange(read(minCountRef.current), read(maxCountRef.current), draftRule);
    setCountError(error);
    if (error) {
      (error.field === 'min' ? minCountRef : maxCountRef).current?.focus();
      return;
    }
    onChange(range);
    setCountOpen(false);
    countToggleRef.current?.focus({ preventScroll: true });
  };
  const reset = (focus = false) => {
    filterFormRef.current?.reset();
    setDraftRule(DEFAULT_SEARCH_COUNT_RULE);
    setCountError(undefined);
    if (focus) (countOpen ? minCountRef : countToggleRef).current?.focus({ preventScroll: true });
  };
  React.useImperativeHandle(ref, () => ({ reset }));

  return <>
    <button type="button" ref={countToggleRef}
      className={`rp-chip rp-cover-count-toggle${value ? ' is-on' : ''}`}
      aria-expanded={countOpen} aria-controls={`${uid}-count-filter`} onClick={() => setCountOpen(open => !open)}>
      {value ? `글자 수 · ${searchCountRangeLabel(value)}` : '글자 수'}
      <ChevronDown size={14} aria-hidden="true" />
    </button>
    <form id={`${uid}-count-filter`} ref={filterFormRef} className="rp-cover-count-filter" hidden={!countOpen}
      aria-label="글자 수 검색" noValidate onSubmit={applySearchCount} onInput={() => setCountError(undefined)}>
      <label className="rp-field">세는 기준
        <select value={draftRule} onChange={(e) => setDraftRule(e.target.value as typeof draftRule)}>
          {SEARCH_COUNT_RULES.map(rule => <option key={rule}>{rule}</option>)}
        </select>
      </label>
      <div className="rp-cover-count-bounds">
        {([{ name: '최소', field: 'min', ref: minCountRef }, { name: '최대', field: 'max', ref: maxCountRef }] as const)
          .map(({ name, field, ref }) => (
            <label key={field}>
              <span>{name}</span>
              <input ref={ref} type="number" inputMode="numeric" min={0} max={MAX_SEARCH_COUNT} step={1}
                autoComplete="off" enterKeyHint="search" aria-label={`${name} (${searchCountUnit(draftRule)})`}
                aria-invalid={countError?.field === field || undefined}
                aria-describedby={countError?.field === field ? `${countHelpId} ${countErrorId}` : countHelpId} />
              <span aria-hidden="true">{searchCountUnit(draftRule)}</span>
            </label>
          ))}
      </div>
      <p id={countHelpId} className="rp-cover-count-help">
        한 칸만 입력해도 돼요. 정확한 길이는 두 칸에 같은 수를 넣으세요.
        {draftRule === '바이트' && ' 한글은 2, 영문·숫자·줄바꿈은 1로 세어요.'}
      </p>
      {countError && <p id={countErrorId} className="rp-inline-error" role="alert">{countError.message}</p>}
      <div className="rp-cover-count-actions">
        <button type="submit" className="rp-quiet">적용</button>
        <button type="button" className="rp-textbtn" onClick={() => { reset(true); onChange(); }}>글자 수 지우기</button>
      </div>
    </form>
  </>;
});

export const ReferencePicker: React.FC<ReferencePickerProps> = ({
  question,
  role,
  company,
  reloadSignal,
  selectedKey,
  limit,
  countRule,
  inline = false,
  rateReference,
  initialDetail,
  initialYear,
  actionText,
  compareQuestion,
  saving,
  saveError,
  loadList,
  loadDetail,
  onSelect,
  onClose,
}) => {
  const uid = useId();
  const titleId = `${uid}-title`;
  const descId = `${uid}-desc`;
  const dialogRef = useRef<HTMLDialogElement>(null);
  const pageRef = useRef<HTMLElement>(null);
  const leafRef = useRef<HTMLDivElement>(null);
  const [ratingError, setRatingError] = useState('');
  const [ratingBusy, setRatingBusy] = useState(false);
  const ratingLock = useRef(false);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const detailHeadRef = useRef<HTMLHeadingElement>(null);
  const listScrollRef = useRef<HTMLDivElement>(null);
  const countFilterRef = useRef<ReferenceCountFilterHandle>(null);
  const filtersToggleRef = useRef<HTMLButtonElement>(null);
  const returnFocusRef = useRef<Element | null>(null);
  const lastOpenedKeyRef = useRef<string>('');
  const listScrollTopRef = useRef(0);

  const anchored = hasAnchor(question, role, company);
  const [scope, setScope] = useState<Scope>(anchored ? 'same' : 'all');
  const [termDraft, setTermDraft] = useState('');
  const [composing, setComposing] = useState(false);
  const [term, setTerm] = useState('');
  const [year, setYear] = useState<string>(initialYear || DEFAULT_YEAR);
  const [liked, setLiked] = useState(false);
  const [layout, setLayout] = useState('');
  const [searchCount, setSearchCount] = useState<SearchCountRange>();
  const [storedList, setList] = useState<ListState>(EMPTY_LIST);
  const [reloadTick, setReloadTick] = useState(0);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [detail, setDetail] = useState<DetailState | null>(() => initialDetail
    ? { key: initialDetail.item_key, status: 'ready', detail: initialDetail, error: '' } : null);

  const [wide, setWide] = useState(false);
  const [turn, setTurn] = useState<'next' | 'prev'>('next');
  const [triedKey, setTriedKey] = useState('');
  const [hoveredSent, setHoveredSent] = useState(-1);
  // 넓은 화면이 스스로 펼친 글인지. 화면이 좁아지면 고른 적 없는 글 대신 목록을 보여 준다.
  const autoOpenedRef = useRef(false);
  const focusAfterTurnRef = useRef<'list' | 'page' | ''>('');

  const listGate = useMemo(() => latestGate(), []);
  const detailGate = useMemo(() => latestGate(), []);
  const listAbortRef = useRef<AbortController | null>(null);
  const loadListRef = useRef(loadList);
  const loadDetailRef = useRef(loadDetail);
  const onCloseRef = useRef(onClose);
  loadListRef.current = loadList;
  loadDetailRef.current = loadDetail;
  onCloseRef.current = onClose;

  const years = useMemo(() => yearChoices(new Date().getFullYear()), []);
  const effectiveScope: Scope = anchored ? scope : 'all';
  const baseQuery = useMemo(
    () => buildQuery({ company, question, role, scope: effectiveScope, term, year, liked, layout, searchCount,
      char_limit: limit, count_rule: countRule, page: 1, size: inline ? 12 : FIRST_GLANCE }),
    [company, question, role, effectiveScope, term, year, liked, layout, searchCount, inline, limit, countRule],
  );
  const baseKey = queryKey(baseQuery);
  const list = storedList.key === baseKey ? storedList : EMPTY_LIST;
  const syncedKeyRef = useRef(baseKey);
  const currentKeyRef = useRef(baseKey);
  currentKeyRef.current = baseKey;

  useBeforePaint(() => {
    const el = pageRef.current || dialogRef.current;
    if (!el) return undefined;
    const measure = () => { if (el.clientWidth) setWide(el.clientWidth >= WIDE_PX); };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const watcher = new ResizeObserver(measure);
    watcher.observe(el);
    return () => watcher.disconnect();
  }, [inline]);

  // 마운트: 네이티브 dialog로 열고, 닫힐 때 원래 자리로 포커스를 돌려준다.
  useEffect(() => {
    if (inline) return () => {listGate.cancel(); detailGate.cancel();};
    const el = dialogRef.current;
    const active = typeof document !== 'undefined' ? document.activeElement : null;
    // 개발 모드의 재마운트에서도 처음 열었던 자리를 잃지 않는다.
    if (active && active !== document.body && !(el && el.contains(active))) returnFocusRef.current = active;
    if (el && !el.open) {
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
    (detailHeadRef.current ?? titleRef.current)?.focus({ preventScroll: true });
    return () => {
      listGate.cancel();
      detailGate.cancel();
      if (el?.open && typeof el.close === 'function') {
        try {
          el.close();
        } catch {
          /* 이미 닫힘 */
        }
      }
      const back = returnFocusRef.current as HTMLElement | null;
      if (back && typeof back.focus === 'function' && back.isConnected) {
        window.setTimeout(() => back.focus({ preventScroll: true }), 0);
      }
    };
  }, [listGate, detailGate, inline]);

  // 검색어는 잠깐 멈췄을 때 반영한다.
  useEffect(() => {
    const next = normalizeSearchTerm(termDraft);
    if (composing || next === term) return undefined;
    const t = window.setTimeout(() => setTerm(next), TERM_DEBOUNCE_MS);
    return () => window.clearTimeout(t);
  }, [composing, termDraft, term]);

  // 질의가 바뀌면 첫 세 편부터 다시. 낡은 응답은 버린다.
  useEffect(() => {
    const token = listGate.next();
    const key = baseKey;
    const controller = new AbortController();
    listAbortRef.current = controller;
    setList({ ...EMPTY_LIST, key });
    let call: Promise<ReferenceListResult>;
    try {
      call = Promise.resolve(loadListRef.current({ ...baseQuery }, controller.signal));
    } catch (e) {
      call = Promise.reject(e);
    }
    call.then(
      (res) => {
        if (!listGate.isCurrent(token) || currentKeyRef.current !== key) return;
        const items = mergeItems([], Array.isArray(res?.items) ? res.items : []);
        setList({
          status: 'ready',
          key,
          items,
          total: Math.max(Number(res?.total) || 0, items.length),
          page: Number(res?.page) || 1,
          hasMore: Boolean(res?.has_more),
          moreLoading: false,
          moreError: '',
          error: '',
        });
      },
      (err) => {
        if (!listGate.isCurrent(token) || currentKeyRef.current !== key) return;
        setList({ ...EMPTY_LIST, key, status: 'error', error: errorText(err, '서재를 여는 데 실패했어요. 잠시 뒤 다시 시도해 주세요.') });
      },
    );
    return () => {
      listGate.cancel();
      listAbortRef.current?.abort();
    };
  }, [baseKey, reloadTick, reloadSignal]);

  const loadMore = useCallback(() => {
    if (list.status !== 'ready' || list.key !== currentKeyRef.current || !list.hasMore || list.moreLoading) return;
    const token = listGate.next();
    const key = list.key;
    const nextPage = list.page + 1;
    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;
    setList((prev) => ({ ...prev, moreLoading: true, moreError: '' }));
    let call: Promise<ReferenceListResult>;
    try {
      call = Promise.resolve(loadListRef.current({ ...baseQuery, page: nextPage }, controller.signal));
    } catch (e) {
      call = Promise.reject(e);
    }
    call.then(
      (res) => {
        if (!listGate.isCurrent(token) || currentKeyRef.current !== key) return;
        setList((prev) => {
          const items = mergeItems(prev.items, Array.isArray(res?.items) ? res.items : []);
          return {
            ...prev,
            items,
            total: Math.max(Number(res?.total) || 0, items.length),
            page: Number(res?.page) || nextPage,
            hasMore: Boolean(res?.has_more),
            moreLoading: false,
          };
        });
      },
      (err) => {
        if (!listGate.isCurrent(token) || currentKeyRef.current !== key) return;
        setList((prev) => ({ ...prev, moreLoading: false, moreError: errorText(err, '다음 글을 불러오지 못했어요.') }));
      },
    );
  }, [list, listGate, baseQuery]);

  const openDetail = useCallback(
    (item: ReferenceItem, auto = false) => {
      autoOpenedRef.current = auto;
      lastOpenedKeyRef.current = item.item_key;
      const listPane = listScrollRef.current;
      if (listPane && !listPane.hidden) listScrollTopRef.current = listPane.scrollTop;
      const token = detailGate.next();
      // 같은 위치의 글이 바뀌었을 수 있다. 목록에서 본 판을 다시 확인한다.
      setRatingError('');
      setDetail({ key: item.item_key, status: 'loading', detail: null, error: '' });
      let call: Promise<ReferenceDetail>;
      try {
        call = Promise.resolve(loadDetailRef.current(item.item_key, item.choice));
      } catch (e) {
        call = Promise.reject(e);
      }
      call.then(
        (res) => {
          if (!detailGate.isCurrent(token)) return;
          const full: ReferenceDetail = { ...item, ...res, item_key: item.item_key, shape: normalizeShape(res?.shape) };
          if (item.choice && res.choice !== item.choice) {
            setDetail({ key: item.item_key, status: 'error', detail: null, error: '서재의 글이 바뀌었어요. 목록에서 다시 골라 주세요.' });
            setReloadTick(n=>n+1);
            return;
          }
          setDetail({ key: item.item_key, status: 'ready', detail: full, error: '' });
        },
        (err) => {
          if (!detailGate.isCurrent(token)) return;
          if (err?.code === 'reference_changed' || err?.code === 'reference_unavailable') setReloadTick(n=>n+1);
          setDetail({ key: item.item_key, status: 'error', detail: null, error: errorText(err, '이 글을 펼치지 못했어요.') });
        },
      );
    },
    [detailGate],
  );

  const backToList = useCallback(() => {
    autoOpenedRef.current = false;
    detailGate.cancel();
    setRatingError('');
    setDetail(null);
  }, [detailGate]);

  const inDetail = detail !== null;
  // 넓은 화면에는 목록과 글이 함께 있어 서로를 가리지 않는다.
  const covered = inDetail && !wide;
  const pageKey = detail?.key;
  const readingPos = list.status !== 'ready' || !detail ? -1
    : detail.detail ? readingIndex(list.items, detail.detail)
      : detail.status === 'loading' ? list.items.findIndex((x) => x.item_key === detail.key) : -1;
  const previous = readingPos > 0 ? list.items[readingPos - 1] : undefined;
  const next = readingPos >= 0 ? list.items[readingPos + 1] : undefined;

  const step = useCallback((item: ReferenceItem, way: 'next' | 'prev') => {
    const active = document.activeElement;
    focusAfterTurnRef.current = active && listScrollRef.current?.contains(active) ? 'list' : 'page';
    setTurn(way);
    openDetail(item);
  }, [openDetail]);

  // 넓은 화면: 목록이 오면 고른 글이나 첫 글을 바로 펼친다. 조건을 바꿔 사라진 글만 갈아 끼운다.
  useEffect(() => {
    if (!wide || saving || list.status !== 'ready' || list.key !== baseKey) return;
    const changed = syncedKeyRef.current !== baseKey;
    syncedKeyRef.current = baseKey;
    if (detail && (!changed || list.items.some((x) => x.item_key === detail.key))) return;
    const first = list.items.find((x) => selectedKey && (x.choice || x.item_key) === selectedKey) ?? list.items[0];
    if (first) openDetail(first, true);
    else if (detail) backToList();
  }, [wide, saving, list, baseKey, detail, selectedKey, openDetail, backToList]);

  useEffect(() => {
    if (!wide && autoOpenedRef.current) backToList();
  }, [wide, backToList]);

  useEffect(() => {
    leafRef.current?.style.setProperty('--rp-read', '0');
    setHoveredSent(-1);
  }, [pageKey]);

  // 화면이 바뀌면 포커스를 알맞은 자리로 옮긴다. 너비만 바뀐 경우에는 건드리지 않는다.
  const lastViewRef = useRef<string | null>(null);
  useEffect(() => {
    const view = wide ? null : pageKey ?? '';
    const before = lastViewRef.current;
    lastViewRef.current = view;
    const scroller = listScrollRef.current;
    const entry = (key: string) => key
      ? scroller?.querySelector<HTMLElement>(`[data-item-key="${CSS.escape(key)}"]`) ?? null : null;
    if (wide) {
      const target = entry(pageKey ?? '');
      if (focusAfterTurnRef.current === 'list') target?.focus({ preventScroll: true });
      if (focusAfterTurnRef.current === 'page') detailHeadRef.current?.focus({ preventScroll: true });
      focusAfterTurnRef.current = '';
      if (!autoOpenedRef.current) target?.scrollIntoView({ block: 'nearest' });
      return;
    }
    if (before === null || before === view) return;
    if (view) {
      detailHeadRef.current?.focus({ preventScroll: true });
      return;
    }
    if (scroller) scroller.scrollTop = listScrollTopRef.current;
    const target = entry(lastOpenedKeyRef.current);
    const fallback = pageRef.current?.querySelector<HTMLInputElement>('input[type="search"]') ?? titleRef.current;
    (target ?? fallback)?.focus({ preventScroll: true });
    // 여러 편 넘긴 뒤 돌아와도 키보드 초점이 목록 밖으로 사라지지 않게 한다.
    if (target && scroller) {
      const row = target.getBoundingClientRect();
      const pane = scroller.getBoundingClientRect();
      if (row.bottom > pane.bottom || row.top < pane.top) target.scrollIntoView({ block: 'nearest' });
    }
  }, [wide, pageKey]);

  // Esc: 목록을 가린 상세에서는 목록으로, 그 밖에는 닫기. 뒤로 키(Alt+←, 브라우저 뒤로)도 상세에서 목록으로.
  useEffect(() => {
    const el = pageRef.current || dialogRef.current;
    if (!el) return undefined;
    const onCancel = (e: Event) => {
      e.preventDefault();
      if (saving) return;
      if (covered) backToList();
      else onCloseRef.current();
    };
    const onKey = (e: KeyboardEvent) => {
      if (!detail || saving) return;
      if (covered && ((inline && e.key === 'Escape') || e.key === 'BrowserBack' || (e.altKey && e.key === 'ArrowLeft'))) {
        e.preventDefault();
        backToList();
        return;
      }
      if (e.defaultPrevented || e.isComposing || e.repeat || e.metaKey || e.altKey || e.ctrlKey || e.shiftKey
          || ratingLock.current || document.getSelection()?.isCollapsed === false
          || (e.target instanceof HTMLElement && e.target.closest('input, textarea, select, [contenteditable]'))) return;
      const item = e.key === 'ArrowLeft' ? previous : e.key === 'ArrowRight' ? next : undefined;
      if (item) {
        e.preventDefault();
        step(item, item === previous ? 'prev' : 'next');
      }
    };
    el.addEventListener('cancel', onCancel);
    el.addEventListener('keydown', onKey);
    return () => {
      el.removeEventListener('cancel', onCancel);
      el.removeEventListener('keydown', onKey);
    };
  }, [detail, covered, backToList, inline, saving, previous, next, step]);

  // 바깥(배경)을 눌렀다 뗀 경우에만 닫는다. 본문을 끌어 고르다 밖에서 떼면 닫지 않는다.
  const downOnBackdrop = useRef(false);
  const onBackdropDown = (e: React.MouseEvent<HTMLDialogElement>) => {
    downOnBackdrop.current = e.target === dialogRef.current;
  };
  const onBackdrop = (e: React.MouseEvent<HTMLDialogElement>) => {
    const ok = downOnBackdrop.current && e.target === dialogRef.current;
    downOnBackdrop.current = false;
    if (ok && !saving) onCloseRef.current();
  };

  const listWait = useWaitStage(list.status === 'loading');
  const detailWait = useWaitStage(detail?.status === 'loading');
  const isPreset = PERIODS.some((p) => p.value === year);

  const resetTerm = () => {
    setTermDraft('');
    setTerm('');
  };
  const applySearchCount = (range?: SearchCountRange) => {
    setSearchCount(range);
    if (!composing) setTerm(normalizeSearchTerm(termDraft));
  };
  const clearSearchCount = () => {
    countFilterRef.current?.reset(true);
    applySearchCount();
  };

  const narrowed = [
    anchored && effectiveScope === 'all' ? '서재 기본 순서' : '',
    isPreset ? '' : periodLabel(year),
  ].filter(Boolean).join(' · ');
  const clearNarrowed = () => {
    setScope(anchored ? 'same' : 'all');
    if (!isPreset) setYear(DEFAULT_YEAR);
    filtersToggleRef.current?.focus({ preventScroll: true });
  };
  const nothing = list.status === 'ready' && list.items.length === 0;
  const noLikes = liked && year === 'all' && !term && !layout && !searchCount;
  const itemAmount = (it: ReferenceItem) => searchCount && it.search_count !== undefined
    ? searchCountLabel(it.search_count, searchCount.search_count_rule)
    : it.counted !== undefined ? referenceAmount(it.counted, baseQuery.count_rule) : charsLabel(it.chars);

  const listView = (
    <div className="rp-page rp-page--list" ref={listScrollRef} hidden={covered}>
      <div className="rp-controls">
        <form className="rp-search" role="search" onSubmit={(e) => {
          e.preventDefault();
          if (!composing) setTerm(normalizeSearchTerm(termDraft));
        }}>
          <Search size={18} aria-hidden="true" />
          <input
            type="search"
            aria-label="참고 글 찾기"
            value={termDraft}
            onChange={(e) => setTermDraft(e.target.value)}
            onCompositionStart={() => setComposing(true)}
            onCompositionEnd={(e) => {
              setTermDraft(e.currentTarget.value);
              setComposing(false);
            }}
            placeholder="문항, 회사, 직무, 본문"
            enterKeyHint="search"
            autoComplete="off"
            spellCheck={false}
            maxLength={80}
          />
          {termDraft && (
            <button type="button" className="rp-icon" aria-label="검색어 지우기" onClick={(e) => {
              resetTerm();
              e.currentTarget.parentElement?.querySelector('input')?.focus();
            }}><X size={17} aria-hidden="true" /></button>
          )}
        </form>

        <div className="rp-quick">
          <div className={`rp-seg${isPreset ? '' : ' is-none'}`} role="radiogroup" aria-label="합격 시기"
            style={segStyle(PERIODS.findIndex((p) => p.value === year), PERIODS.length)}>
            {PERIODS.map((p) => (
              <label key={p.value} className={year === p.value ? 'is-on' : ''}>
                <input type="radio" name={`${uid}-period`} checked={year === p.value} onChange={() => setYear(p.value)} />
                {p.label}
              </label>
            ))}
          </div>
          <span className="rp-quick-end">
            <label className={`rp-icon rp-only-liked ${liked ? 'is-on' : ''}`} title="좋아요한 글만">
              <input type="checkbox" checked={liked} onChange={(e) => setLiked(e.target.checked)} />
              <Heart size={18} aria-hidden="true" fill={liked ? 'currentColor' : 'none'} />
              <span className="rp-sr">좋아요한 글만</span>
            </label>
            <button className={`rp-icon ${narrowed ? 'is-on' : ''}`} type="button" title="조건 변경" aria-label="조건 변경"
              ref={filtersToggleRef} aria-expanded={filtersOpen} aria-controls={`${uid}-filters`}
              onClick={() => setFiltersOpen((v) => !v)}>
              <SlidersHorizontal size={18} aria-hidden="true" />
            </button>
          </span>
        </div>

        <div className="rp-cover-quick-filters">
          <div className="rp-shapes" role="group" aria-label="글 모양 필터">
            {LAYOUT_CHIPS.map(([key, label]) => {
              const on = layout === key;
              const description = key === 'short' ? `${label} (공백 제외 25자 이내)` : undefined;
              return (
                <button key={key || 'all'} type="button" className={`rp-chip${on ? ' is-on' : ''}`}
                  title={description} aria-label={description} aria-pressed={on}
                  onClick={() => setLayout(on ? '' : key)}>
                  {label}
                </button>
              );
            })}
          </div>
          <ReferenceCountFilter ref={countFilterRef} value={searchCount} onChange={applySearchCount} />
        </div>

        <div className="rp-filters" id={`${uid}-filters`} hidden={!filtersOpen}>
          {anchored && (
            <div className="rp-seg" role="radiogroup" aria-label="정렬 기준" style={segStyle(effectiveScope === 'same' ? 0 : 1, 2)}>
              <label className={effectiveScope === 'same' ? 'is-on' : ''}>
                <input type="radio" name={`${uid}-scope`} checked={effectiveScope === 'same'} onChange={() => setScope('same')} />
                {company?.trim() ? '회사·문항·직무 우선' : '문항·직무 우선'}
              </label>
              <label className={effectiveScope === 'all' ? 'is-on' : ''}>
                <input type="radio" name={`${uid}-scope`} checked={effectiveScope === 'all'} onChange={() => setScope('all')} />
                서재 전체 기본 순서
              </label>
            </div>
          )}
          <label className="rp-field">합격 연도
            <select value={isPreset ? '' : year} onChange={(e) => setYear(e.target.value || DEFAULT_YEAR)}>
              <option value="">한 해만 보기</option>
              {years.map((y) => <option key={y} value={String(y)}>{y}년</option>)}
            </select>
          </label>
        </div>
        {narrowed && <p className="rp-narrowed"><span>{narrowed}</span>
          <button type="button" className="rp-textbtn" onClick={clearNarrowed}>정렬·연도 되돌리기</button></p>}
      </div>

      <p className="rp-count" aria-live="polite">
        {list.status === 'ready' && !nothing
          ? countSentence({ total: list.total, shown: list.items.length, scope: effectiveScope, anchored, year, liked,
            char_limit: baseQuery.char_limit, count_rule: baseQuery.count_rule, company })
          : list.status === 'loading'
            ? <Activity live={false} label={listWait === 'slow' ? '조건에 맞는 합격 글을 계속 찾고 있어요' : '합격 글을 찾는 중'} />
            : ''}
      </p>

      {list.status === 'loading' && listWait !== 'none' && list.items.length === 0 && (
        <div className="rp-ghosts" aria-hidden="true">{[0, 1, 2].map((n) => <span key={n}><i /><i /><i /></span>)}</div>
      )}

      {list.status === 'error' && (
        <div className="rp-empty" role="alert">
          <span className="rp-empty-book" aria-hidden="true" />
          <p className="rp-empty-title">서재를 열지 못했어요</p>
          <p>{list.error}</p>
          <div><button type="button" className="rp-quiet" onClick={() => setReloadTick((n) => n + 1)}>다시 불러오기</button></div>
        </div>
      )}

      {nothing && (
        <div className="rp-empty">
          <span className="rp-empty-book" aria-hidden="true" />
          <p className="rp-empty-title" role="status">{noLikes ? '아직 좋아요한 글이 없어요' : '맞는 글을 찾지 못했어요'}</p>
          <p>{searchCount ? '글자 수 범위를 넓히거나 지워 보세요.'
            : term ? `‘${term}’ 대신 짧은 낱말로 찾아보세요.`
            : noLikes ? '읽다가 마음에 들면 하트를 눌러 주세요.' : '조건을 넓히면 더 많은 글을 볼 수 있어요.'}</p>
          <div>
            {searchCount && <button type="button" className="rp-quiet" onClick={clearSearchCount}>글자 수 조건 끄기</button>}
            {term && <button type="button" className="rp-quiet" onClick={resetTerm}>검색어 지우기</button>}
            {liked && <button type="button" className="rp-quiet" onClick={() => setLiked(false)}>좋아요 조건 끄기</button>}
            {layout && <button type="button" className="rp-quiet" onClick={() => setLayout('')}>글 모양 조건 끄기</button>}
            {year !== 'all' && <button type="button" className="rp-quiet" onClick={() => setYear('all')}>모든 시기 보기</button>}
          </div>
          {!term && !liked && !layout && !searchCount && (
            <StylePackDownload empty variant="card" onInstalled={() => setReloadTick((n) => n + 1)} />
          )}
        </div>
      )}

      {list.items.length > 0 && (
        <ol className="rp-list">
          {list.items.map((it) => {
            const chosen = Boolean(selectedKey) && selectedKey === (it.choice || it.item_key);
            const long = it.chars > it.preview.length && it.preview.length >= 90;
            const itemQuestion = realQuestion(it.question);
            const itemSame = compareQuestions(compareQuestion, it.question) === 'same';
            return (
              <li key={it.item_key} data-spine={spineOf(it)}>
                <button type="button" className="rp-entry" data-item-key={it.item_key} disabled={saving}
                  aria-current={wide && pageKey === it.item_key ? 'true' : undefined}
                  onClick={() => {
                    setTurn(list.items.findIndex((x) => x.item_key === pageKey) > list.items.indexOf(it) ? 'prev' : 'next');
                    openDetail(it);
                  }}>
                  <MiniPage item={it} />
                  <span className="rp-entry-text">
                    {itemQuestion
                      ? <span className="rp-q"><Marked text={itemQuestion} term={term} /></span>
                      : <span className="rp-q is-missing">문항이 적혀 있지 않은 글</span>}
                    {it.preview && <span className="rp-preview"><Marked text={it.preview} term={term} />{long ? '…' : ''}</span>}
                    <span className="rp-meta">
                      <strong><Marked text={it.company || '회사 이름 없음'} term={term} /></strong>
                      <span>{metaLine([it.role, passYearLabel(it.pass_year), itemAmount(it)])}</span>
                      {isLiked(it.rating) && <Heart size={14} fill="currentColor" role="img" aria-label="좋아요한 글" />}
                      {itemSame && <span className="rp-same-q">지금 문항과 같은 질문</span>}
                      {chosen && <span className="rp-chosen"><Check size={14} aria-hidden="true" />고른 글</span>}
                    </span>
                    {it.match_reasons?.length ? (
                      <span className="rp-reasons">
                        <span className="rp-sr">추천 이유</span>
                        {it.match_reasons.map((reason) => <span className="rp-reason" key={reason}>{reason}</span>)}
                      </span>
                    ) : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}

      {list.status === 'ready' && list.hasMore && (
        <div className="rp-more">
          <button type="button" className="rp-quiet" onClick={loadMore} disabled={list.moreLoading} aria-busy={list.moreLoading}>
            {list.moreLoading ? <Activity variant="button" label="다음 글을 찾는 중" /> : inline ? '글 더 읽기' : '세 편 더 읽기'}
          </button>
          {list.moreError && <p className="rp-inline-error" role="alert">{list.moreError}</p>}
        </div>
      )}

      {list.items.length > 0 && <p className="rp-colophon">합격 연도는 자료에 적힌 기준이에요. AI 사용 여부를 뜻하지 않아요.</p>}
    </div>
  );

  const d = detail?.detail ?? null;
  const shell = detail ? list.items.find((x) => x.item_key === detail.key && (!d || !x.choice || x.choice === d.choice)) ?? null : null;
  const head = d ?? shell;
  const readAmount = shell ? itemAmount(shell) : charsLabel(d?.chars ?? 0);
  const paragraphs = useMemo(() => comparisonParagraphs(d?.answer || '', d?.paragraph_ends), [d?.answer, d?.paragraph_ends]);
  const analyzed = useMemo(() => {
    const blocks: Array<{
      text: string;
      heading: boolean;
      sentences: Array<{ idx: number; from: number; end: number; length: number }>;
    }> = [];
    const beats: Array<{ idx: number; length: number; paraIdx: number }> = [];
    let nextIdx = 0;
    let bodyParaCount = 0;
    for (let pIdx = 0; pIdx < paragraphs.length; pIdx += 1) {
      let p = paragraphs[pIdx];
      // 표제와 이어지는 본문은 작성·비교 때처럼 한 문단으로 세고, 표제만 따로 꾸민다.
      // 표제인지는 들여쓰기를 빼고 보되 글자는 그대로 두고, 다음 줄의 들여쓰기도 줄바꿈 하나만 떼어 남긴다.
      const lead = p.split('\n', 1)[0];
      if (isHeading(lead.trim())) {
        blocks.push({ text: lead, heading: true, sentences: [] });
        p = p.slice(lead.length + 1);
        if (!p) continue;
      }
      bodyParaCount += 1;
      const raw = sentenceBeats(p, 24);
      const sentences = raw.map((b) => {
        const idx = nextIdx++;
        beats.push({ idx, length: b.length, paraIdx: pIdx });
        return { idx, from: b.from, end: b.end, length: b.length };
      });
      blocks.push({ text: p, heading: false, sentences });
    }
    const maxLen = beats.reduce((m, b) => Math.max(m, b.length), 1);
    const avgLen = beats.length ? Math.round(beats.reduce((s, b) => s + b.length, 0) / beats.length) : 0;
    return { blocks, beats, bodyParaCount, maxLen, avgLen };
  }, [paragraphs]);
  const sparkBeats = useMemo(() => analyzed.beats.slice(0, 18), [analyzed.beats]);
  const activeBeat = hoveredSent >= 0 ? analyzed.beats.find((b) => b.idx === hoveredSent) ?? null : null;
  const jumpToSentence = useCallback((idx: number) => {
    setHoveredSent(idx);
    const target = leafRef.current?.querySelector<HTMLElement>(`[data-sent-idx="${idx}"]`);
    if (target && typeof target.scrollIntoView === 'function') {
      const reduce = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
        && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      target.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
    }
  }, []);
  const flow = (d?.shape.steps || []).filter((x) => !x.includes('뚜렷하지 않음'));
  const argument = useMemo(() => argumentRows(d?.argument), [d?.argument]);
  const shownQuestion = realQuestion(head?.question);
  // 상세를 아직 받는 중이면 목록의 문항을 믿되, 비었다고 단정하지 않는다.
  const questionMissing = Boolean(d) && !realQuestion(d?.question);
  const comparing = Boolean(realQuestion(compareQuestion));
  const sameness = compareQuestions(compareQuestion, head?.question);
  const chosenHere = Boolean(d && selectedKey && selectedKey === (d.choice || d.item_key));

  const toggleLike = async (item:ReferenceDetail) => {
    if (ratingLock.current || !rateReference) return;
    ratingLock.current = true;
    setRatingError('');
    setRatingBusy(true);
    try {
      const {rating} = await rateReference(item, !isLiked(item.rating));
      const next = {...item,rating};
      setDetail(prev => prev?.detail?.choice===item.choice ? {...prev, detail:next} : prev);
      setList(current=>({...current, items:current.items.map(x => x.item_key===item.item_key && (!x.choice || x.choice===item.choice) ? {...x,rating} : x)}));
      if (liked) setReloadTick(n=>n+1);
    } catch (err) {
      setReloadTick(n=>n+1);
      setRatingError(errorText(err, '좋아요를 저장하지 못했어요. 글을 다시 열어 확인해 주세요.'));
    } finally {
      ratingLock.current = false;
      setRatingBusy(false);
    }
  };

  // 종이 위로 마우스를 따라 옅은 빛이 흐른다. 손가락에는 켜지 않는다
  const trackLight = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'touch') return;
    const box = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--rp-mx', `${Math.round(e.clientX - box.left)}px`);
    e.currentTarget.style.setProperty('--rp-my', `${Math.round(e.clientY - box.top)}px`);
  };

  const changingList = syncedKeyRef.current !== baseKey;
  const detailView = detail && (!wide || !changingList || readingPos >= 0) && (
    <div className="rp-leaf" ref={leafRef} data-spine={head ? spineOf(head) : 0} onPointerMove={trackLight}>
      {chosenHere && <span className="rp-ribbon" aria-hidden="true" />}
      <div className="rp-page-tools">
        {!wide && <button type="button" className="rp-textbtn rp-back" disabled={saving} onClick={backToList}>
          <ArrowLeft size={18} aria-hidden="true" />목록으로
        </button>}
        <p className="rp-byline">
          <strong>{head?.company}</strong>
          <span>{head && metaLine([head.role, passYearLabel(head.pass_year), d ? readAmount : ''])}</span>
        </p>
        <div className="rp-tools-end">
          {(previous || next) && (
            <div className="rp-step-nav" role="group" aria-label="이전·다음 글 빠르게 넘기기">
              <button type="button" className="rp-icon rp-icon--sm" aria-label="이전 글" title="이전 글 (←)"
                disabled={!previous || saving || ratingBusy} onClick={() => previous && step(previous, 'prev')}>
                <ChevronLeft size={16} aria-hidden="true" />
              </button>
              <button type="button" className="rp-icon rp-icon--sm" aria-label="다음 글" title="다음 글 (→)"
                disabled={!next || saving || ratingBusy} onClick={() => next && step(next, 'next')}>
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
        <span className="rp-progress" aria-hidden="true" />
      </div>
      {ratingError && <p className="rp-inline-error" role="alert">{ratingError}</p>}
      <div className="rp-scroll" key={detail.key} data-turn={turn} tabIndex={0} role="region" aria-label="참고 글 본문"
        onScroll={(e) => {
          const el = e.currentTarget;
          const room = el.scrollHeight - el.clientHeight;
          leafRef.current?.style.setProperty('--rp-read', room > 0 ? String(Math.min(1, el.scrollTop / room)) : '0');
        }}>
        <article className="rp-reading" aria-busy={detail.status === 'loading'}>
          {shownQuestion && <p className="rp-reading-eyebrow" aria-hidden="true">이 글이 답한 질문</p>}
          <h3 className={`rp-reading-q${shownQuestion ? '' : ' is-missing'}`} data-long={shownQuestion.length > 64 || undefined}
            ref={detailHeadRef} tabIndex={-1}>
            {shownQuestion
              ? <><span className="rp-sr">이 글이 답한 질문: </span><Marked text={shownQuestion} term={term} /></>
              : detail.status === 'loading' ? <span className="rp-sr">글을 여는 중</span> : '문항이 적혀 있지 않은 글'}
          </h3>

          {questionMissing && (
            <p className="rp-q-note is-missing" role="status">
              이 글에는 어떤 질문에 답했는지 적혀 있지 않아 고를 수 없어요. 문항이 적힌 다른 글을 골라 주세요. 읽어 보는 것은 괜찮아요.
            </p>
          )}

          {d && !questionMissing && comparing && sameness && (
            <div className={`rp-q-compare is-${sameness}`} role="note" aria-label="지금 쓰는 문항과 비교">
              <p className="rp-q-compare-head">
                {sameness === 'same' ? '지금 쓰는 문항과 같은 질문이에요.' : '지금 쓰는 문항과 다른 질문이에요.'}
              </p>
              {sameness === 'different' && (
                <p className="rp-q-compare-mine"><span>내가 쓰는 문항</span>{realQuestion(compareQuestion)}</p>
              )}
              <p className="rp-q-compare-note">
                {sameness === 'same'
                  ? '이 글이 질문에 답한 방식을 그대로 따라 구성과 초안을 제안해요.'
                  : '이 글의 문항에 맞춘 구성과 초안을 제안해요. 내가 쓰는 문항에 그대로 맞는지는 받기 전에 확인해 주세요.'}
                {' '}지원서에 있던 문항과 원고는 저절로 바뀌지 않아요.
              </p>
            </div>
          )}

          {detail.status === 'loading' && (
            <p className="rp-count" aria-live="polite">
              <Activity variant="panel" live={false} label={detailWait === 'slow' ? '합격 글을 여는 데 평소보다 오래 걸리고 있어요' : '합격 자소서를 읽는 중'} />
            </p>
          )}

          {detail.status === 'error' && (
            <div className="rp-empty" role="alert">
              <span className="rp-empty-book" aria-hidden="true" />
              <p className="rp-empty-title">글을 펼치지 못했어요</p>
              <p>{detail.error}</p>
              <div>
                {shell && <button type="button" className="rp-quiet" onClick={() => openDetail(shell)}>다시 펼치기</button>}
                {!wide && <button type="button" className="rp-quiet" onClick={backToList}>목록으로</button>}
              </div>
            </div>
          )}

          {d && (
            <>
              {(argument.length > 0 || !!d.sequence?.length || flow.length > 0) && (
                <section className="rp-approach" aria-labelledby={`${uid}-approach`}>
                  <h4 id={`${uid}-approach`} className="rp-approach-title">답하는 방식</h4>
                  {argument.length > 0 ? (
                    <ol className="rp-argument" aria-label="문단마다 답한 부분과 입증 방식">
                      {argument.map((row) => {
                        const seq = d.sequence?.[row.index - 1];
                        return (
                          <li key={row.index}>
                            <b className="rp-argument-n">{row.index}문단</b>
                            <dl>
                              {row.task && <><dt>답한 부분</dt><dd>{row.task}</dd></>}
                              {row.whole_question && <><dt>읽는 기준</dt><dd>이 대목만의 질문은 뚜렷하지 않아요. 위 문항을 기준으로 앞뒤 문단과 함께 읽어 보세요.</dd></>}
                              {row.move && <><dt>입증 방식</dt><dd>{row.move}</dd></>}
                              {row.bridge && <><dt>앞뒤 연결</dt><dd>{row.bridge}</dd></>}
                            </dl>
                            {seq && !!seq.steps?.length && <span className="rp-argument-order">{`문장 순서 · ${sentenceOrder(seq.steps)}`}</span>}
                            {seq?.tone && <span className="rp-argument-order">말투 · {seq.tone}</span>}
                          </li>
                        );
                      })}
                    </ol>
                  ) : d.sequence?.length ? (<>
                    <p className="rp-dna-order">{flowOf(d).join(' → ')}</p>
                    <details className="rp-approach-more">
                      <summary>문단마다 문장 순서 보기</summary>
                    <ol className="rp-sentence-map" aria-label="문단별 목적과 문장 순서 추정">
                      {d.sequence.map((row, index) => (
                        <li key={index}>
                          <b>{index + 1}문단 · {index ? row.transition : '시작'}</b>
                          <p>{row.purpose}</p>
                          {!!row.intent?.support?.length && <span>근거가 보이는 문장 · {row.intent.support.map(n => n + '번째').join(', ')}</span>}
                          <span>{sentenceOrder(row.steps)}</span>
                          {row.tone && <span>말투 · {row.tone}</span>}
                        </li>
                      ))}
                    </ol>
                    </details>
                  </>) : (
                    <div className="rp-dna-flow-row" aria-label={`글의 전개: ${flow.join(' → ')}`}>
                      <ol className="rp-dna-pills">
                        {flow.map((stepLabel, idx) => (
                          <li key={idx}>
                            {idx > 0 && <span className="rp-dna-arrow" aria-hidden="true">→</span>}
                            <span className="rp-dna-pill">{stepLabel}</span>
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}
                  {comparing && !questionMissing && (argument.length > 0) && (
                    <p className="rp-approach-note">고르면 AI가 이 차례를 따라 내 경험으로 구성을 짜요.</p>
                  )}
                </section>
              )}
              {(d.shape.rhythm || d.glance?.lead || sparkBeats.length > 0 || analyzed.bodyParaCount > 0 || readAmount) && (
                <details className="rp-dna">
                  <summary className="rp-dna-summary">
                    <span className="rp-dna-eyebrow">분량과 문장 호흡</span>
                    <span className="rp-dna-telemetry">
                      {metaLine([
                        readAmount,
                        analyzed.bodyParaCount > 0 ? `${analyzed.bodyParaCount}문단` : '',
                        passYearLabel(d.pass_year),
                      ])}
                    </span>
                    <ChevronDown size={14} className="rp-dna-chevron" aria-hidden="true" />
                  </summary>
                  <div className="rp-dna-body">
                    {sparkBeats.length > 0 && (
                      <div className="rp-sparkline" onPointerLeave={() => setHoveredSent(-1)}>
                        <div className="rp-sparkline-head">
                          <span className="rp-dna-k">문장 리듬</span>
                          <span className={`rp-sparkline-readout${activeBeat ? ' is-live' : ''}`} aria-live="polite">
                            {activeBeat
                              ? `${activeBeat.idx + 1}번째 문장 · ${activeBeat.length}자`
                              : `평균 ${analyzed.avgLen}자 · ${analyzed.beats.length}문장`}
                          </span>
                        </div>
                        <div className="rp-sparkline-bars" role="group" aria-label="문장 길이 리듬 막대">
                          {sparkBeats.map((b, i) => {
                            const pct = Math.max(18, Math.min(100, Math.round((b.length / Math.max(analyzed.maxLen, 60)) * 100)));
                            const lit = hoveredSent === b.idx;
                            return (
                              <button
                                key={b.idx}
                                type="button"
                                className={`rp-spark-bar${lit ? ' is-lit' : ''}`}
                                aria-label={`${b.idx + 1}번째 문장, 공백 제외 ${b.length}자`}
                                aria-pressed={lit}
                                title={`${b.idx + 1}번째 문장 · ${b.length}자`}
                                onPointerEnter={() => setHoveredSent(b.idx)}
                                onFocus={() => setHoveredSent(b.idx)}
                                onBlur={() => setHoveredSent(-1)}
                                onClick={() => jumpToSentence(b.idx)}
                              >
                                <span className="rp-spark-fill" style={{ height: `${pct}%`, '--i': i } as React.CSSProperties} aria-hidden="true" />
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}
                    {(d.shape.rhythm || d.glance?.lead) && (
                      <div className="rp-dna-strip">
                        {d.shape.rhythm && (
                          <span className="rp-dna-chip">
                            <span className="rp-dna-k">리듬</span>
                            <span className="rp-dna-v">{d.shape.rhythm}</span>
                          </span>
                        )}
                        {d.glance?.lead && (
                          <span className="rp-dna-chip">
                            <span className="rp-dna-k">첫머리</span>
                            <span className="rp-dna-v">{d.glance.lead}</span>
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                </details>
              )}
              <div className="rp-body" onPointerLeave={() => setHoveredSent(-1)}>
                {analyzed.blocks.length > 0
                  ? analyzed.blocks.map((block, i) => (
                    block.heading || block.sentences.length === 0
                      ? <p key={i} className={block.heading ? 'is-heading' : undefined}><Marked text={block.text} term={term} /></p>
                      : <p key={i}>
                        {/* 문장으로 칠하지 않는 자리(문단 안의 표제 줄, 세는 한도를 넘긴 뒷부분)에도 검색 표시를 붙인다 */}
                        {block.sentences.map((s, sIdx) => (
                          <React.Fragment key={s.idx}>
                            <Marked text={block.text.slice(sIdx ? block.sentences[sIdx - 1].end : 0, s.from)} term={term} />
                            <span
                              className={`rp-sent${hoveredSent === s.idx ? ' is-lit' : ''}`}
                              data-sent-idx={s.idx}
                              onPointerEnter={() => setHoveredSent(s.idx)}
                            >
                              <Marked text={block.text.slice(s.from, s.end)} term={term} />
                            </span>
                          </React.Fragment>
                        ))}
                        <Marked text={block.text.slice(block.sentences[block.sentences.length - 1].end)} term={term} />
                      </p>
                  ))
                  : <p className="rp-muted">본문이 비어 있어요.</p>}
              </div>
              <p className="rp-folio">{metaLine([readAmount, d.source])}</p>
            </>
          )}
        </article>
      </div>

      {detail.status !== 'error' && (
        <div className="rp-actionbar">
          <div className="rp-actionbar-left">
            {!inline && <kbd className="rp-kbd rp-action-kbd" aria-hidden="true">Esc</kbd>}
            {(previous || next) && (
              <div className="rp-paging" role="group" aria-label="목록에 펼친 글 넘기기">
                <button type="button" className="rp-icon rp-icon--sm" aria-label="이전 글" title="이전 글 (←)" aria-keyshortcuts="ArrowLeft"
                  disabled={!previous || saving || ratingBusy} onClick={() => previous && step(previous, 'prev')}>
                  <ChevronLeft size={18} aria-hidden="true" />
                </button>
                <span aria-live="polite">{readingPos + 1}<span aria-hidden="true"> / </span><span className="rp-sr">번째 글, 목록에 </span>{list.items.length}<span className="rp-sr">편</span></span>
                <button type="button" className="rp-icon rp-icon--sm" aria-label="다음 글" title="다음 글 (→)" aria-keyshortcuts="ArrowRight"
                  disabled={!next || saving || ratingBusy} onClick={() => next && step(next, 'next')}>
                  <ChevronRight size={18} aria-hidden="true" />
                </button>
              </div>
            )}
            {saveError && (!triedKey || triedKey === detail.key)
              ? <p className="rp-inline-error" role="alert">{saveError}</p>
              : questionMissing
                ? <p className="rp-action-note" id={`${uid}-blocked`}>문항이 적힌 글만 고를 수 있어요.</p>
                : <p className="rp-action-note">초안을 부탁하면 AI가 이 글 원문을 참고해요. 사실은 내 경험만 쓰고, 보내기 전에 작성실에서 확인해요.</p>}
          </div>
          <div className="rp-actionbar-right">
            {d && rateReference && (
              <button
                type="button"
                className="rp-like-btn rp-like"
                aria-pressed={isLiked(d.rating)}
                aria-busy={ratingBusy || undefined} aria-label={ratingBusy ? '좋아요 저장 중' : d.rating && !isLiked(d.rating) ? '좋아요로 변경' : '좋아요'}
                title="좋아요"
                disabled={ratingBusy || saving}
                onClick={() => void toggleLike(d)}
              >
                {ratingBusy ? <Activity variant="icon" label="" /> : <Heart size={16} aria-hidden="true" fill={isLiked(d.rating) ? 'currentColor' : 'none'} />}
                <span>좋아요</span>
              </button>
            )}
            <button type="button" className="rp-primary" disabled={!d || saving || questionMissing}
              aria-describedby={questionMissing ? `${uid}-blocked` : undefined} onClick={() => {
              if (!d || !realQuestion(d.question)) return;
              setTriedKey(d.item_key);
              onSelect(d);
            }}>
              {saving ? <Activity variant="button" label="저장 중" /> : actionText || DEFAULT_ACTION_TEXT}
            </button>
          </div>
        </div>
      )}
    </div>
  );

  // 보여 줄 글이 없으면 빈 책상 대신 안내만 가운데 둔다.
  const solo = wide && !detailView && (list.status === 'error' || nothing);
  const panes = <div className={`rp-panes${solo ? ' is-solo' : ''}`}>
    {listView}
    {detailView || (wide && !solo && <div className="rp-leaf is-blank" aria-hidden="true" />)}
  </div>;

  if (inline) return <section ref={pageRef} className="rp rp-inline" data-wide={wide || undefined} aria-label="합격 글 서재">
    <h2 className="rp-sr">합격 글</h2>
    {panes}
  </section>;

  return (
    <dialog
      ref={dialogRef}
      className="rp"
      data-wide={wide || undefined}
      aria-labelledby={titleId}
      aria-describedby={descId}
      onMouseDown={onBackdropDown}
      onClick={onBackdrop}
    >
      <header className="rp-top">
        <h2 id={titleId} ref={titleRef} tabIndex={-1}>참고 서재</h2>
        <p id={descId}>마음에 드는 글 한 편을 고르면 이 문항에 저장돼요.</p>
        <kbd className="rp-kbd" aria-hidden="true">ESC</kbd>
        <button type="button" className="rp-icon rp-close" aria-label="참고 서재 닫기" disabled={saving} onClick={() => onCloseRef.current()}>
          <X size={20} aria-hidden="true" />
        </button>
      </header>
      {panes}
    </dialog>
  );
};

export default ReferencePicker;
