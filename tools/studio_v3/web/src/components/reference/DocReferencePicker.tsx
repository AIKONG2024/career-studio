import { ScopedAiPicker } from '../ScopedAiPicker';
import { styleScope } from '../../utils/aiChoice';
import { Activity } from '../motion/Activity';
// 이력서·포트폴리오 실제 레퍼런스 서재. 왼쪽(38)은 목록, 오른쪽(62)은 구조 설계도와 비식별 본문이다.
// 바깥 주소와 바깥 그림은 그리지 않는다. 출처는 이름과 연도만 글자로 보인다.
import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, Check, Heart, Search, ShieldCheck, Sparkles, X } from 'lucide-react';
import type { ApplicationLevel } from '../../types';
import {
  CAREER_LEVEL_LABELS,
  DOC_LAYOUT_LABELS,
  docLayoutLabel,
  loadDocReferences,
  rateDocReference,
  readDocReference,
  useDocCompanyStyles,
} from './docReferenceApi';
import type {
  CareerLevelFilter,
  DocBlueprint,
  DocRefKind,
  DocReferenceDetail,
  DocReferenceFacets,
  DocReferenceItem,
  DocReferenceQuery,
} from './docReferenceApi';
import { errorText, isLiked, mergeItems } from './referencePickerUtils';
import { DocPreview } from './DocPreview';
import { referenceDoc } from './docPreviewModel';
import './ReferencePicker.css';
import './DocReferencePicker.css';

export interface DocReferencePickerProps {
  kind: DocRefKind;
  /** 지원서의 신입/경력 구분. 있으면 기본 필터로 자동 연동한다. */
  applicationLevel?: ApplicationLevel;
  /** 지원 회사 · 직무 컨텍스트 (있으면 매칭 이유와 AI 회사 맞춤 추천을 활성화한다). */
  company?: string;
  role?: string;
  targetId?: string;
  /** 현재 선택된 choice (`docref:...` 토큰). */
  selectedChoice?: string;
  /** 참고 서재처럼 인라인 전체 화면인지, 작성실에서 띄우는 모달인지. */
  inline?: boolean;
  /** 값이 바뀌면 목록을 다시 불러온다 (자료팩 다운로드 완료 등). */
  reloadSignal?: number;
  /** 주 선택 버튼 문구. */
  actionText?: string;
  /** 가상 구성 예시 6종으로 전환하는 콜백 (참고 서재 탭에서 제공). */
  onSwitchExamples?: () => void;
  /** 화면에 이미 전환 단추가 있으면 목록 위의 같은 단추를 숨긴다. 빈 화면과 오류 화면에는 그대로 보인다. */
  hideExamplesAction?: boolean;
  onSelect: (detail: DocReferenceDetail) => void;
  onClose?: () => void;
}

const KIND_LABEL: Record<DocRefKind, string> = { resume: '이력서', portfolio: '포트폴리오' };
const LEVELS: CareerLevelFilter[] = ['all', 'entry', 'experienced'];
const YEARS = [['all', '전체'], ['before_2024', '2024년 이전']] as const;
const EXAMPLES_TEXT = '기본 구성 예시 6종 보기';
const PAGE_SIZE = 12;
const TERM_DEBOUNCE_MS = 320;
const AI_TOP = 3;
/** 목록과 설계도가 한 화면에 들어가는 너비. 자소서 서재와 같다. */
const WIDE_PX = 980;
const useBeforePaint = typeof window === 'undefined' ? useEffect : useLayoutEffect;

interface ListState {
  status: 'loading' | 'ready' | 'error';
  items: DocReferenceItem[];
  total: number;
  corpus: number;
  page: number;
  hasMore: boolean;
  facets?: DocReferenceFacets;
  error: string;
  moreBusy: boolean;
  moreError: string;
}
const NO_LIST: ListState = {
  status: 'loading', items: [], total: 0, corpus: -1, page: 0, hasMore: false, error: '', moreBusy: false, moreError: '',
};

interface OpenState {
  item: DocReferenceItem;
  status: 'loading' | 'ready' | 'error';
  detail?: DocReferenceDetail;
  error: string;
}

const texts = (value?: string[]) => (Array.isArray(value) ? value.filter((x) => typeof x === 'string' && x.trim()) : []);
const levelLabel = (item: DocReferenceItem) => CAREER_LEVEL_LABELS[item.career_level] || item.career_level_label;
const layoutLabel = (item: DocReferenceItem) => item.layout_label || docLayoutLabel(item.kind, item.layout_type);
const flowOf = (kind: DocRefKind, bp?: DocBlueprint) => texts(kind === 'resume' ? bp?.section_order : bp?.flow_slots);
const segStyle = (index: number, count: number) =>
  ({ '--rp-seg-idx': Math.max(0, index), '--rp-seg-n': count }) as React.CSSProperties;

function DnaStrip({ item }: { item: DocReferenceItem }) {
  const flow = flowOf(item.kind, item.blueprint);
  if (!item.blueprint?.summary_line && !flow.length) return null;
  return <span className="drp-dna">
    {item.blueprint?.summary_line && <span className="drp-dna-line">{item.blueprint.summary_line}</span>}
    {flow.length > 0 && <span className="drp-dna-bar" data-kind={item.kind} aria-hidden="true">
      {flow.slice(0, 5).map((slot, i) => <span key={i}>{slot}</span>)}
      {flow.length > 5 && <span className="is-rest">+{flow.length - 5}</span>}
    </span>}
  </span>;
}

/** 설계도 안내와 개인정보 안내. 구조와 본문은 미리보기 한 곳에서 보인다. */
function ReferenceNotes({ item }: { item: DocReferenceItem }) {
  const guidance = item.blueprint?.guidance?.trim();
  return <footer className="drp-notes">
    {guidance && <p className="drp-guidance"><b>설계도 안내</b>{guidance}</p>}
    <p className="drp-privacy"><ShieldCheck size={15} aria-hidden="true" />
      개인정보를 가린 비식별 원문 1편과 구조 설계도를 승인 후 AI에 참고용으로 전달해요(문장 복제 차단).</p>
  </footer>;
}

/** 이력서와 포트폴리오는 거르는 칸이 달라, 종류가 바뀌면 조건을 처음부터 다시 잡는다. */
export function DocReferencePicker(props: DocReferencePickerProps) {
  return <Picker key={props.kind} {...props} />;
}

function Picker({
  kind, applicationLevel, company, role, targetId, selectedChoice, inline = false, reloadSignal, actionText,
  onSwitchExamples, hideExamplesAction, onSelect, onClose,
}: DocReferencePickerProps) {
  const uid = useId();
  const pageRef = useRef<HTMLElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const headRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const [level, setLevel] = useState<CareerLevelFilter>(applicationLevel || 'all');
  const [roleGroup, setRoleGroup] = useState('');
  const [layout, setLayout] = useState('');
  const [year, setYear] = useState('all');
  const [termDraft, setTermDraft] = useState('');
  const [term, setTerm] = useState('');
  const [liked, setLiked] = useState(false);
  const [list, setList] = useState<ListState>(NO_LIST);
  const [tick, setTick] = useState(0);
  const [open, setOpen] = useState<OpenState | null>(null);
  const [focusKey, setFocusKey] = useState('');
  const [wide, setWide] = useState(false);
  // 목록 · 추천 · 펼친 글이 같은 좋아요를 보이도록 이 화면에서 확인한 값을 한 곳에 둔다.
  const [ratings, setRatings] = useState<Record<string, string>>({});
  const [ratingBusy, setRatingBusy] = useState(false);
  const [ratingError, setRatingError] = useState('');
  const ratingLock = useRef(false);
  const autoOpened = useRef(false);
  const reading = useRef<AbortController | null>(null);
  const loadingMore = useRef<AbortController | null>(null);

  const companyName = company?.trim() === '회사 미정' ? '' : company?.trim() || '';
  const roleName = role?.trim() || '';
  const advice = useDocCompanyStyles({
    kind, company: companyName, role: roleName, career_level: applicationLevel, target_id: targetId,
  });
  const aiOn = advice.on;

  // 지원서의 신입·경력을 바꾸면 목록도 따라간다.
  const levelSeen = useRef(applicationLevel);
  useEffect(() => {
    if (levelSeen.current === applicationLevel) return;
    levelSeen.current = applicationLevel;
    setLevel(applicationLevel || 'all');
  }, [applicationLevel]);

  useEffect(() => {
    const next = termDraft.replace(/\s+/g, ' ').trim();
    if (next === term) return undefined;
    const timer = setTimeout(() => setTerm(next), TERM_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [termDraft, term]);

  const query = useMemo<DocReferenceQuery>(() => ({
    kind, career_level: level, role_group: roleGroup, layout, year, term, liked,
    company: companyName, role: roleName, page: 1, size: PAGE_SIZE,
  }), [kind, level, roleGroup, layout, year, term, liked, companyName, roleName]);

  useEffect(() => {
    const ctl = new AbortController();
    loadingMore.current?.abort();
    setList((prev) => ({ ...prev, status: 'loading', moreBusy: false, moreError: '' }));
    loadDocReferences(query, ctl.signal).then((res) => {
      if (ctl.signal.aborted) return;
      const items = mergeItems([], Array.isArray(res?.items) ? res.items : []);
      const total = Math.max(Number(res?.total) || 0, items.length);
      setList({
        ...NO_LIST, status: 'ready', items, total, corpus: Math.max(Number(res?.corpus_total) || 0, total),
        page: 1, hasMore: Boolean(res?.has_more), facets: res?.facets,
      });
    }, (err) => {
      if (ctl.signal.aborted) return;
      setList({ ...NO_LIST, status: 'error', error: errorText(err, '잠시 뒤 다시 시도해 주세요.') });
    });
    return () => ctl.abort();
  }, [query, tick, reloadSignal]);

  useEffect(() => () => { reading.current?.abort(); loadingMore.current?.abort(); }, []);

  const loadMore = async () => {
    if (list.status !== 'ready' || !list.hasMore || list.moreBusy) return;
    const ctl = new AbortController();
    loadingMore.current = ctl;
    const page = list.page + 1;
    setList((prev) => ({ ...prev, moreBusy: true, moreError: '' }));
    try {
      const res = await loadDocReferences({ ...query, page }, ctl.signal);
      if (ctl.signal.aborted) return;
      setList((prev) => ({
        ...prev, items: mergeItems(prev.items, Array.isArray(res?.items) ? res.items : []),
        page, hasMore: Boolean(res?.has_more), moreBusy: false,
      }));
    } catch (err) {
      if (!ctl.signal.aborted) {
        setList((prev) => ({ ...prev, moreBusy: false, moreError: errorText(err, '다음 레퍼런스를 불러오지 못했어요.') }));
      }
    }
  };

  const rows = useMemo(
    () => (aiOn ? (advice.result?.items || []).slice(0, AI_TOP) : list.items),
    [aiOn, advice.result, list.items],
  );

  const openItem = (item: DocReferenceItem, auto = false) => {
    reading.current?.abort();
    const ctl = new AbortController();
    reading.current = ctl;
    autoOpened.current = auto;
    setFocusKey(item.item_key);
    setRatingError('');
    setOpen({ item, status: 'loading', error: '' });
    readDocReference(item.item_key, item.choice, ctl.signal).then((res) => {
      if (ctl.signal.aborted) return;
      if (res?.choice !== item.choice) {
        setOpen({ item, status: 'error', error: '레퍼런스가 바뀌었어요. 목록에서 다시 골라 주세요.' });
        setTick((n) => n + 1);
        return;
      }
      setRatings((prev) => ({ ...prev, [item.choice]: res.rating || '' }));
      setOpen({ item, status: 'ready', detail: { ...item, ...res }, error: '' });
    }, (err) => {
      if (ctl.signal.aborted) return;
      setOpen({ item, status: 'error', error: errorText(err, '잠시 뒤 다시 시도해 주세요.') });
    });
  };
  const closeReader = () => {
    reading.current?.abort();
    autoOpened.current = false;
    setRatingError('');
    setOpen(null);
  };

  useBeforePaint(() => {
    const el = pageRef.current ?? dialogRef.current;
    if (!el) return undefined;
    const measure = () => { if (el.clientWidth) setWide(el.clientWidth >= WIDE_PX); };
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const watcher = new ResizeObserver(measure);
    watcher.observe(el);
    return () => watcher.disconnect();
  }, []);

  // 넓은 화면은 고른 것이나 첫 레퍼런스를 바로 펼치고, 좁아지면 고른 적 없는 글은 접는다.
  useEffect(() => {
    if (!wide) {
      if (autoOpened.current) closeReader();
      return;
    }
    if (!aiOn && list.status !== 'ready') return;
    if (open && rows.some((x) => x.item_key === open.item.item_key)) return;
    const first = rows.find((x) => x.choice === selectedChoice) ?? rows[0];
    if (first) openItem(first, true);
    else if (open) closeReader();
  }, [wide, aiOn, list.status, rows]);

  const covered = open !== null && !wide;
  const cardOf = (key: string) =>
    listRef.current?.querySelector<HTMLElement>(`[data-item-key="${CSS.escape(key)}"]`) ?? null;

  // 좁은 화면에서 글과 목록이 서로를 가릴 때만 초점을 옮긴다.
  const coveredBefore = useRef(false);
  useEffect(() => {
    const before = coveredBefore.current;
    coveredBefore.current = covered;
    if (wide || before === covered) return;
    if (covered) headRef.current?.focus({ preventScroll: true });
    else cardOf(focusKey)?.focus();
  }, [covered, wide]);

  useEffect(() => {
    if (inline) return undefined;
    const el = dialogRef.current;
    const back = document.activeElement;
    if (el && !el.open) el.showModal();
    titleRef.current?.focus({ preventScroll: true });
    return () => {
      if (el?.open) el.close();
      if (back instanceof HTMLElement && back.isConnected) back.focus({ preventScroll: true });
    };
  }, [inline]);

  const reset = () => {
    setLevel('all'); setRoleGroup(''); setLayout(''); setYear('all'); setTermDraft(''); setTerm(''); setLiked(false);
  };

  const activeKey = rows.some((x) => x.item_key === focusKey) ? focusKey : rows[0]?.item_key;
  const onListKey = (e: React.KeyboardEvent) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const at = rows.findIndex((x) => x.item_key === activeKey);
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (rows[at]) openItem(rows[at]);
      return;
    }
    const to = e.key === 'ArrowDown' ? at + 1 : e.key === 'ArrowUp' ? at - 1
      : e.key === 'Home' ? 0 : e.key === 'End' ? rows.length - 1 : -1;
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    const next = rows[to];
    if (!next || to === at) return;
    setFocusKey(next.item_key);
    cardOf(next.item_key)?.focus();
    if (wide) openItem(next);
  };

  const ratingOf = (item: DocReferenceItem) => ratings[item.choice] ?? item.rating;
  const toggleLike = async (item: DocReferenceItem) => {
    if (ratingLock.current) return;
    ratingLock.current = true;
    const before = ratingOf(item) || '';
    const next = !isLiked(before);
    const put = (rating: string) => setRatings((prev) => ({ ...prev, [item.choice]: rating }));
    setRatingBusy(true);
    setRatingError('');
    put(next ? 'like' : '');
    try {
      const saved = await rateDocReference({ choice: item.choice, rating: before as DocReferenceItem['rating'] }, next);
      put(saved.rating);
      if (liked) setTick((n) => n + 1);
    } catch (err) {
      put(before);
      setRatingError(errorText(err, '좋아요를 저장하지 못했어요. 레퍼런스를 다시 열어 확인해 주세요.'));
    } finally {
      ratingLock.current = false;
      setRatingBusy(false);
    }
  };

  const label = KIND_LABEL[kind];
  const corpusEmpty = !aiOn && list.status === 'ready' && list.corpus === 0;
  const noMatch = !aiOn && list.status === 'ready' && list.corpus > 0 && rows.length === 0;
  const failed = !aiOn && list.status === 'error';
  const roleGroups = list.facets?.role_groups || [];
  const roleNames = roleGroup && !roleGroups.some((g) => g.name === roleGroup)
    ? [{ name: roleGroup, count: 0 }, ...roleGroups] : roleGroups;
  const layoutCount = (id: string) => list.facets?.layouts?.find((x) => x.id === id)?.count;

  const chip = (on: boolean, text: string, pick: () => void, count?: number) =>
    <button type="button" key={text} className={`rp-chip${on ? ' is-on' : ''}`} aria-pressed={on} onClick={pick}>
      {text}{count !== undefined && <span className="drp-count">{count}</span>}
    </button>;

  const examplesButton = onSwitchExamples
    && <button type="button" className="rp-quiet" onClick={onSwitchExamples}>{EXAMPLES_TEXT}</button>;

  const aiStrip = companyName && !corpusEmpty && <section className="drp-ai" aria-label="AI 회사 맞춤 추천" aria-busy={advice.busy}>
    <div className="drp-ai-head">
      <Sparkles size={16} aria-hidden="true" />
      <strong>{companyName}에 맞는 {label} 구성</strong>
      {(!advice.result || advice.stale || advice.busy) && <button type="button" className="rp-textbtn" disabled={advice.busy}
        onClick={() => void advice.run(advice.stale)}>
        {advice.busy ? <Activity variant="button" label="고르는 중" /> : advice.result ? '다시 추천받기' : 'AI 추천받기'}</button>}
    </div>
    <ScopedAiPicker scopeKey={styleScope(companyName, targetId)} disabled={advice.busy} />
    {!advice.result && <p>AI가 회사와 직무에 어울리는 구성을 세 개까지 골라 줘요.</p>}
    {advice.message && <p className="rp-inline-error" role="alert">{advice.message}</p>}
    {advice.result && <>
      {advice.stale && <p>추천 조건이나 AI 설정이 바뀌었어요. 다시 추천받아 보세요.</p>}
      <p className="drp-ai-brief">{advice.result.company_style_brief}</p>
      {advice.result.preferred_layout && <p><span className="drp-badge is-accent">
        추천 레이아웃 · {docLayoutLabel(kind, advice.result.preferred_layout)}</span></p>}
      <div className="rp-seg" role="radiogroup" aria-label="보는 목록" style={segStyle(aiOn ? 0 : 1, 2)}>
        {([[true, `AI 추천 TOP ${AI_TOP}`], [false, '전체 목록']] as const).map(([on, text]) =>
          <label key={text} className={aiOn === on ? 'is-on' : ''}>
            <input type="radio" name={`${uid}-view`} checked={aiOn === on} onChange={() => advice.show(on)} />{text}
          </label>)}
      </div>
    </>}
  </section>;

  const filters = !aiOn && !corpusEmpty && <form className="rp-controls" role="search"
    onSubmit={(e) => { e.preventDefault(); setTerm(termDraft.replace(/\s+/g, ' ').trim()); }}>
    <div className="drp-row">
      <div className="rp-search">
        <Search size={18} aria-hidden="true" />
        <input type="search" aria-label="레퍼런스 찾기" value={termDraft} onChange={(e) => setTermDraft(e.target.value)}
          placeholder="제목, 직무, 기술, 본문" enterKeyHint="search" autoComplete="off" spellCheck={false} maxLength={80} />
        {termDraft && <button type="button" className="rp-icon rp-icon--sm" aria-label="검색어 지우기"
          onClick={() => { setTermDraft(''); setTerm(''); }}><X size={16} aria-hidden="true" /></button>}
      </div>
      <button type="button" className={`rp-chip drp-liked${liked ? ' is-on' : ''}`} aria-pressed={liked}
        onClick={() => setLiked((v) => !v)}>
        <Heart size={14} aria-hidden="true" fill={liked ? 'currentColor' : 'none'} />좋아요만
      </button>
    </div>
    <div className="drp-row">
      <div className="rp-seg" role="radiogroup" aria-label="신입·경력" style={segStyle(LEVELS.indexOf(level), LEVELS.length)}>
        {LEVELS.map((id) => <label key={id} className={level === id ? 'is-on' : ''}>
          <input type="radio" name={`${uid}-level`} value={id} checked={level === id} onChange={() => setLevel(id)} />
          {CAREER_LEVEL_LABELS[id]}
        </label>)}
      </div>
      {applicationLevel && level === applicationLevel && <span className="drp-badge is-accent">
        <Check size={13} aria-hidden="true" />지원서와 맞춤</span>}
      <div className="rp-seg" role="radiogroup" aria-label="시기" style={segStyle(YEARS.findIndex(([id]) => id === year), YEARS.length)}>
        {YEARS.map(([id, text]) => <label key={id} className={year === id ? 'is-on' : ''}>
          <input type="radio" name={`${uid}-year`} value={id} checked={year === id} onChange={() => setYear(id)} />{text}
        </label>)}
      </div>
    </div>
    {roleNames.length > 0 && <div className="drp-filter" role="group" aria-label="직무군">
      <span aria-hidden="true">직무군</span>
      <div className="rp-shapes">
        {chip(!roleGroup, '전체', () => setRoleGroup(''))}
        {roleNames.map((g) => chip(roleGroup === g.name, g.name, () => setRoleGroup(roleGroup === g.name ? '' : g.name), g.count))}
      </div>
    </div>}
    <div className="drp-filter" role="group" aria-label="레이아웃 유형">
      <span aria-hidden="true">레이아웃</span>
      <div className="rp-shapes">
        {chip(!layout, '전체', () => setLayout(''))}
        {Object.entries(DOC_LAYOUT_LABELS[kind]).map(([id, text]) =>
          chip(layout === id, text, () => setLayout(layout === id ? '' : id), layoutCount(id)))}
      </div>
    </div>
  </form>;

  const listView = <div className="rp-page rp-page--list" hidden={covered}>
    {examplesButton && !hideExamplesAction && !corpusEmpty && !failed && <div className="drp-switch">{examplesButton}</div>}
    {aiStrip}
    {filters}
    <p className="rp-count" role="status">
      {aiOn ? (rows.length ? `AI가 고른 레퍼런스 ${rows.length}개예요.` : 'AI가 고른 레퍼런스가 없어요. 전체 목록에서 골라 주세요.')
        : list.status === 'loading' ? <Activity label={label + ' 참고 자료를 찾는 중'} live={false} />
          : list.status === 'ready' && rows.length ? `레퍼런스 ${list.total}개 가운데 ${rows.length}개를 보고 있어요.` : ''}
    </p>

    {!aiOn && list.status === 'loading' && !rows.length
      && <div className="rp-ghosts" aria-hidden="true">{[0, 1, 2].map((n) => <span key={n}><i /><i /><i /></span>)}</div>}

    {failed && <div className="rp-empty" role="alert">
      <span className="rp-empty-book" aria-hidden="true" />
      <p className="rp-empty-title">레퍼런스를 불러오지 못했어요</p>
      <p>{list.error}</p>
      <div>
        <button type="button" className="rp-quiet" onClick={() => setTick((n) => n + 1)}>다시 불러오기</button>
        {examplesButton}
      </div>
    </div>}

    {corpusEmpty && <div className="rp-empty">
      <span className="rp-empty-book" aria-hidden="true" />
      <p className="rp-empty-title">모아 둔 {label} 레퍼런스가 아직 없어요</p>
      <p>현재 비밀번호로 받는 자료는 합격 자소서예요. {label} 자료는 별도로 준비된 경우에만 보여요.
        {onSwitchExamples ? ' 기본 구성 예시로 시작할 수 있어요.' : ''}</p>
      <div>
        {examplesButton}
        <button type="button" className="rp-quiet" onClick={() => setTick((n) => n + 1)}>다시 불러오기</button>
      </div>
    </div>}

    {noMatch && <div className="rp-empty">
      <span className="rp-empty-book" aria-hidden="true" />
      <p className="rp-empty-title" role="status">조건에 맞는 레퍼런스가 없어요</p>
      <p>{liked ? '마음에 드는 레퍼런스에 좋아요를 누르면 여기에 모여요.' : '조건을 넓히면 더 많은 구성을 볼 수 있어요.'}</p>
      <div><button type="button" className="rp-quiet" onClick={reset}>필터 초기화</button></div>
    </div>}

    {rows.length > 0 && <ul ref={listRef} className={`rp-list${!aiOn && list.status === 'loading' ? ' is-stale' : ''}`}
      role="listbox" aria-label={`${label} 레퍼런스`} aria-busy={!aiOn && list.status === 'loading'} onKeyDown={onListKey}>
      {rows.map((item) => {
        const chosen = Boolean(selectedChoice) && item.choice === selectedChoice;
        return <li key={item.item_key} className="drp-card" role="option" data-item-key={item.item_key}
          aria-selected={open ? open.item.item_key === item.item_key : chosen}
          tabIndex={item.item_key === activeKey ? 0 : -1} onClick={() => openItem(item)}>
          <span className="drp-card-top">
            <span className="drp-badge is-level" data-level={item.career_level}>{levelLabel(item)}</span>
            {[item.role_group, layoutLabel(item)].filter(Boolean).map((t) => <span className="drp-badge" key={t}>{t}</span>)}
            {isLiked(ratingOf(item)) && <Heart size={14} fill="currentColor" role="img" aria-label="좋아요한 레퍼런스" />}
            {chosen && <span className="rp-chosen"><Check size={14} aria-hidden="true" />선택됨</span>}
          </span>
          <strong className="drp-card-title">{item.title}</strong>
          <DnaStrip item={item} />
          {aiOn && item.ai_reason && <span className="drp-ai-note"><b>추천 이유</b>{item.ai_reason}</span>}
          {aiOn && item.ai_focus_tip && <span className="drp-ai-note"><b>살릴 점</b>{item.ai_focus_tip}</span>}
          {item.match_reasons?.length ? <span className="rp-reasons">
            {item.match_reasons.map((reason) => <span className="rp-reason" key={reason}>{reason}</span>)}
          </span> : null}
          <span className="rp-meta">{[item.year > 0 ? `${item.year}년` : '', item.source_name].filter(Boolean).join(' · ')}</span>
        </li>;
      })}
    </ul>}

    {!aiOn && list.status === 'ready' && list.hasMore && <div className="rp-more">
      <button type="button" className="rp-quiet" disabled={list.moreBusy} onClick={() => void loadMore()}>
        {list.moreBusy ? <Activity variant="button" label="불러오는 중" /> : '더 보기'}</button>
      {list.moreError && <p className="rp-inline-error" role="alert">{list.moreError}</p>}
    </div>}
  </div>;

  const shown = open && (open.detail ?? open.item);
  const likedNow = shown ? isLiked(ratingOf(shown)) : false;
  const reader = open && shown && <div className="rp-leaf drp-leaf" key={open.item.item_key}>
    <header className="drp-reader-head">
      {!wide && <button type="button" className="rp-textbtn drp-back" onClick={closeReader}>
        <ArrowLeft size={18} aria-hidden="true" />목록으로</button>}
      <div className="drp-reader-title">
        <h3 ref={headRef} tabIndex={-1}>{shown.title}</h3>
        <p className="drp-badges">
          <span className="drp-badge is-level" data-level={shown.career_level}>{levelLabel(shown)}</span>
          {[shown.role_group, layoutLabel(shown), shown.year > 0 ? `${shown.year}년` : '', shown.source_name].filter(Boolean)
            .map((t) => <span className="drp-badge" key={t}>{t}</span>)}
          {shown.pii_checked && <span className="drp-badge is-safe"><ShieldCheck size={13} aria-hidden="true" />개인정보 비식별 확인</span>}
        </p>
      </div>
      <div className="drp-reader-actions">
        <button type="button" className="rp-like-btn rp-like" aria-pressed={likedNow} disabled={!open.detail || ratingBusy}
          onClick={() => void toggleLike(shown)}>
          {ratingBusy ? <Activity variant="button" label="저장 중" /> : <><Heart size={16} aria-hidden="true" fill={likedNow ? 'currentColor' : 'none'} />좋아요</>}</button>
        <button type="button" className="rp-primary" disabled={!open.detail}
          onClick={() => { if (open.detail) onSelect({ ...open.detail, rating: ratingOf(open.detail) as DocReferenceDetail['rating'] }); }}>
          {actionText || `이 구성으로 ${label} 쓰기`}</button>
      </div>
      {ratingError && <p className="rp-inline-error" role="alert">{ratingError}</p>}
    </header>
    <div className="drp-scroll" tabIndex={0} role="region" aria-label="레퍼런스 미리보기">
      {open.status === 'error' ? <div className="rp-empty" role="alert">
        <span className="rp-empty-book" aria-hidden="true" />
        <p className="rp-empty-title">레퍼런스를 펼치지 못했어요</p>
        <p>{open.error}</p>
        <div><button type="button" className="rp-quiet"
          onClick={() => openItem(rows.find((x) => x.item_key === open.item.item_key) ?? open.item)}>다시 펼치기</button></div>
      </div> : <article aria-busy={open.status === 'loading'}>
        <DocPreview doc={referenceDoc(open.detail ?? shown)} busy={!open.detail} label={`${label} 미리보기`} />
        <ReferenceNotes item={shown} />
      </article>}
    </div>
  </div>;

  const solo = wide && !open && (failed || corpusEmpty || noMatch);
  const panes = <div className={`rp-panes${solo ? ' is-solo' : ''}`}>
    {listView}
    {reader || (wide && !solo && <div className="rp-leaf is-blank" aria-hidden="true" />)}
  </div>;

  if (inline) return <section ref={pageRef} className="rp rp-inline drp" data-wide={wide || undefined}
    aria-label={`${label} 레퍼런스 서재`} onKeyDown={(e) => {
      if (e.key === 'Escape' && covered) { e.preventDefault(); closeReader(); }
    }}>{panes}</section>;

  // 안쪽 창(자료 받기)의 취소 · 닫힘이 이 창까지 올라오므로 자기 것만 받는다.
  return <dialog ref={dialogRef} className="rp drp" data-wide={wide || undefined} aria-labelledby={`${uid}-title`}
    onCancel={(e) => {
      if (e.target !== e.currentTarget) return;
      e.preventDefault();
      if (covered) closeReader();
      else onCloseRef.current?.();
    }}
    onClose={(e) => { if (e.target === e.currentTarget && !e.currentTarget.open) onCloseRef.current?.(); }}>
    <header className="rp-top">
      <h2 id={`${uid}-title`} ref={titleRef} tabIndex={-1}>{label} 레퍼런스</h2>
      <p>마음에 드는 구성을 고르면 이 서류에 적용돼요.</p>
      <button type="button" className="rp-icon rp-close" aria-label="레퍼런스 서재 닫기" onClick={() => onCloseRef.current?.()}>
        <X size={20} aria-hidden="true" /></button>
    </header>
    {panes}
  </dialog>;
}

export default DocReferencePicker;
