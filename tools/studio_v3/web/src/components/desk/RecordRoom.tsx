import { getLocalJobs, startLocalJob, useLocalJobs, type LocalJob } from '../../utils/localActivity';
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  ArrowDown, ArrowRight, ArrowUp, BookOpen, ChevronDown, Download, ExternalLink, Eye, Link2, MessageCircle, Plus, Search, Trash2, X,
} from 'lucide-react';
import { api, enc, req } from '../../api';
import { makeSafeDocFilename } from '../../api_bundle';
import { proposalsApi } from '../../api_proposals';
import { startRecord } from '../../api_records';
import type { OutputItem, SourceItem } from '../../types';
import type { NumberCheckReport } from '../../types_proposals';
import { onBgRunFinished, subscribeNavigateToRun, useScopeRunning } from '../../utils/bgRunsStore';
import { Activity } from '../motion/Activity';
import { ConflictBanner } from '../ConflictBanner';
import { NumberCheckBadge } from '../NumberCheckBadge';
import { OverlapChecker } from '../OverlapChecker';
import { ProposalUndoBanner } from '../ProposalUndoBanner';
import { SaveStatusBadge } from '../SaveStatusBadge';
import {
  analyzeEntryGaps, buildGapAskMessage, buildLeadAskMessage, formatSeedOmissionMessage, getAvailableSources,
  getHighlightedEvidenceKeys, getRecordCopy, getSourceEvidenceBlocks, hasOmittedQuantity, moveRecordEntry,
  normalizeSeedOmissionNotice, pruneSeedOmissionField, removeRecordEntry, restoreRecordEntry, safeHttpUrl, sanitizeRecordContent,
  sourceHasEvidenceForField, unpackSeedEntryResponse, updateRecordEntryField, updateRecordHeadline, updateRecordSummary,
  type EditableEntryField, type NarrativeField, type RecordContent, type RecordEntry, type RecordKind,
  type RemovedRecordEntry, type SeedApiResponse, type SeedOmissionInfo,
} from '../records/recordPure';
import type { DeskProps } from './DocumentDesk';
import { KoreanReview } from './KoreanReview';
import { RecordConversation } from './RecordConversation';
import { useRecordDraft } from './useRecordDraft';
import './RecordPaper.css';

type Props = DeskProps & { kind: RecordKind; visible?: boolean };
type Notices = Record<string, SeedOmissionInfo>;
type Format = 'html' | 'pdf' | 'docx' | 'txt';

const seedRaw = (tid: string, sid: string) =>
  req<SeedApiResponse>('POST', '/targets/' + enc(tid) + '/record-entry', { source_id: sid, include_notice: true });
const message = (err: unknown) => err instanceof Error ? err.message : '서류를 불러오지 못했어요. 다시 시도해 주세요.';
const isExperience = (s: SourceItem) => s.kind !== 'credential';
const about = (s: SourceItem) => [s.org, s.period].filter(v => v?.trim()).join(' · ');
const gist = (s: SourceItem) => [s.blocks?.summary, s.blocks?.action, s.blocks?.context].find(v => v?.trim())?.trim() || '';

export function recordText(value: unknown) {
  const c = sanitizeRecordContent(value as any);
  return [c.headline, c.summary, ...c.entries.flatMap(e => [
    e.title, e.org, e.period, e.role, e.context, e.decision, e.action, e.result, e.tools, e.link,
  ])].filter(Boolean).join('\n');
}

export function RecordRoom(props: Props) {
  const { target, kind } = props;
  const [seedNotices, setSeedNotices] = useState<Notices>({});
  useEffect(() => { setSeedNotices({}); }, [target.id, kind]);
  const output = target.outputs?.find(o => o.kind === kind);
  return <div className="ledger-room" data-kind={kind}>
    {output
      ? <EditRecord key={output.id} {...props} output={output} seedNotices={seedNotices} setSeedNotices={setSeedNotices}/>
      : <ChooseExperience {...props} onSeedNotices={setSeedNotices}/>}
  </div>;
}

/** 고른 차례가 곧 문서에 실리는 차례다. */
function ChooseExperience({ target, kind, sources, onReload, onRefreshSources, onNotify, onLinkSources, onGoSources, onSeedNotices }: Props & {
  onSeedNotices: (next: Notices) => void;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const createsHere = (job: LocalJob) => job.creatingRecord && job.where?.targetId === target.id && job.where.docTab === kind;
  const busy = useLocalJobs().some(createsHere);
  const [filter, setFilter] = useState('');
  const title = getRecordCopy(kind).docName;
  const candidates = useMemo(() => sources.filter(isExperience)
    .sort((a, b) => Number(target.linked_source_ids.includes(b.id)) - Number(target.linked_source_ids.includes(a.id))), [target, sources]);
  useEffect(() => {
    const available = new Set(candidates.map(source => source.id));
    setPicked(old => old.every(id => available.has(id)) ? old : old.filter(id => available.has(id)));
  }, [candidates]);
  const shown = candidates.filter(s => [s.title, s.org, ...(s.tags || [])].join(' ').toLowerCase().includes(filter.trim().toLowerCase()));
  const create = async () => {
    if (getLocalJobs().some(createsHere)) return;
    const finish = startLocalJob({
      label: title + ' 만드는 중', creatingRecord: true,
      where: { space: 'targets', targetId: target.id, targetStep: 'write', docTab: kind },
    });
    try {
      const saved = await startRecord(target.id, kind, picked);
      const output = saved.target.outputs?.find(o => o.kind === kind);
      const entries = sanitizeRecordContent(output?.content).entries;
      const notices: Notices = {};
      for (const entry of entries) {
        const notice = normalizeSeedOmissionNotice(entry, saved.seed_notices[entry.source_id]);
        if (notice) notices[entry.source_id] = notice;
      }
      onSeedNotices(notices);
      if (!saved.created) onNotify('이미 만든 서류를 열었어요. 필요한 경험은 서류에서 더 담을 수 있어요.');
      await onReload(saved.target).catch(() => onNotify('저장된 서류를 열었어요. 지원서 목록은 새로 읽지 못했어요.', true));
    } catch (e) {
      onNotify(message(e), true);
      await Promise.allSettled([onReload(), onRefreshSources()]);
    } finally { finish(); }
  };
  return <div className="lg-scroll"><div className="lg-start">
    <header>
      <p className="lg-kind">{title}</p>
      <h2>{!candidates.length ? '소개할 경험부터 적어 볼까요?' : kind === 'career' ? '어떤 일을 맡았나요?' : '어떤 프로젝트를 소개할까요?'}</h2>
      <p>{candidates.length
        ? '고른 순서대로 문서에 담고 이 지원서에 연결해요. 경험 원문은 그대로 남아요.'
        : '경험을 적어 두면 여기서 바로 골라 담을 수 있어요.'}</p>
    </header>
    {candidates.length > 5 && <label className="lg-search"><Search size={18} aria-hidden="true"/>
      <input type="search" aria-label="경험 검색" value={filter} onChange={e => setFilter(e.target.value)} placeholder="경험, 소속, 키워드 검색"/></label>}
    {candidates.length > 0 && <div className="lg-pick" role="group" aria-label="문서에 담을 경험">
      {shown.map(s => {
        const order = picked.indexOf(s.id) + 1;
        const detail = about(s) || gist(s);
        return <label key={s.id} data-on={order > 0 || undefined}>
          <input type="checkbox" checked={order > 0} disabled={busy}
            onChange={() => setPicked(old => old.includes(s.id) ? old.filter(i => i !== s.id) : [...old, s.id])}/>
          <i aria-hidden="true">{order || ''}</i>
          <span><b>{s.title || '이름 없는 경험'}</b>{detail && <small>{detail}</small>}</span>
        </label>;
      })}
      {!shown.length && <p>찾는 말과 맞는 경험이 없어요.</p>}
    </div>}
    <footer>
      {candidates.length > 0
        ? <button type="button" className="lg-quiet" disabled={busy} onClick={onLinkSources}>연결한 경험 보기</button>
        : onGoSources && <button type="button" className="lg-main-button" disabled={busy} onClick={() => onGoSources()}>경험 적으러 가기 <ArrowRight size={17} aria-hidden="true"/></button>}
      <button type="button" className={picked.length ? 'lg-main-button' : 'lg-button'} disabled={busy} aria-busy={busy} onClick={() => void create()}>
        {busy ? <Activity variant="button" label={title + ' 만드는 중'}/> : picked.length ? '경험 ' + picked.length + '개로 시작' : '빈 문서로 시작'}
        {picked.length > 0 && !busy && <ArrowRight size={17} aria-hidden="true"/>}
      </button>
    </footer>
  </div></div>;
}

/** 글만큼 자라는 칸. 높이는 같은 글을 담은 뒤쪽 층이 잡아, 고치는 동안 화면이 튀지 않는다. */
function Grow({ id, value, hint, label, look, oneLine, disabled, hold, onText, onFocus }: {
  id?: string; value: string; hint: string; label?: string; look: string; oneLine?: boolean; disabled: boolean;
  hold?: (el: HTMLElement | null) => void; onText: (text: string) => void; onFocus?: () => void;
}) {
  return <span className={'lg-grow ' + look} data-value={value || hint}>
    <textarea id={id} ref={hold} rows={1} aria-label={label} value={value} placeholder={hint} disabled={disabled} onFocus={onFocus}
      onKeyDown={oneLine ? e => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) e.preventDefault(); } : undefined}
      onChange={e => onText(oneLine ? e.target.value.replace(/[\r\n]+/g, ' ') : e.target.value)}/>
  </span>;
}

function SourceRows({ items, disabled, addingId, onAdd }: { items: SourceItem[]; disabled: boolean; addingId?: string; onAdd: (id: string) => void }) {
  return <ul className="lg-rows tab-enter">
    {items.map(s => {
      const detail = about(s) || gist(s);
      return <li key={s.id}><button type="button" disabled={disabled} aria-busy={addingId === s.id} onClick={() => onAdd(s.id)}>
        <span><b>{s.title || '이름 없는 경험'}</b>{detail && <small>{detail}</small>}</span>
        {addingId === s.id ? <Activity variant="button" label="경험 담는 중"/> : <Plus size={19} aria-label="담기"/>}
      </button></li>;
    })}
  </ul>;
}

/** 문서 옆에서 읽기만 하는 경험 원문. 쓰고 있는 칸과 관련된 글을 짚는다. */
function SourcePanel({ source, field, disabled, onClose, onLink }: {
  source?: SourceItem; field: EditableEntryField | null; disabled: boolean; onClose: () => void; onLink: () => void;
}) {
  const body = useRef<HTMLDivElement>(null);
  const near = getHighlightedEvidenceKeys(field);
  const blocks = getSourceEvidenceBlocks(source);
  const numbers = (source?.numbers || []).filter(n => n.value?.trim() || n.meaning?.trim());
  const tags = (source?.tags || []).filter(t => t.trim());
  const files = source?.attachments || [];
  useEffect(() => {
    const box = body.current;
    const hit = box?.querySelector<HTMLElement>('[data-near]');
    if (box && hit) box.scrollTop += hit.getBoundingClientRect().top - box.getBoundingClientRect().top - 16;
  }, [source?.id, field]);
  const part = (key: string, name: string, content: ReactNode) =>
    <section key={key} data-near={near.has(key) || undefined}><h4>{name}</h4>{content}</section>;
  return <aside className="lg-source" aria-label="내 경험 원문">
    <header><div><h3>{source ? source.title || '이름 없는 경험' : '연결이 끊긴 경험'}</h3>{source && about(source) && <p>{about(source)}</p>}</div>
      <button type="button" className="lg-icon" aria-label="내 경험 닫기" onClick={onClose}><X size={19} aria-hidden="true"/></button></header>
    <div ref={body} className="lg-source-body scroll-edge" tabIndex={0} role="region" aria-label="경험 원문 내용">
      {!source && <><p>이 항목의 경험이 지원서에 연결돼 있지 않아요.</p>
        <button type="button" className="lg-button" disabled={disabled} onClick={onLink}><Link2 size={16} aria-hidden="true"/>경험 연결하기</button></>}
      {blocks.filter(b => !b.isLongRaw).map(b => part(b.key, b.label === b.key ? '메모' : b.label, <p>{b.text}</p>))}
      {numbers.length > 0 && part('__numbers__', '숫자', <ul>{numbers.map((n, i) => <li key={n.id || i}>
        <b>{n.value || '값 없음'}</b> {n.meaning}{n.basis && ' (' + n.basis + ')'}{n.checked && <em data-ok={n.checked === '확인됨' || undefined}>{n.checked}</em>}
      </li>)}</ul>)}
      {tags.length > 0 && part('__tags__', '키워드', <p>{tags.join(', ')}</p>)}
      {files.length > 0 && part('__attachments__', '첨부', <ul>{files.map(f => <li key={f.id}>{f.name}</li>)}</ul>)}
      {blocks.filter(b => b.isLongRaw).map(b => <details key={b.key} data-near={near.has(b.key) || undefined}><summary>{b.label}</summary><p>{b.text}</p></details>)}
      {source && !blocks.length && !numbers.length && !tags.length && !files.length && <p>아직 적어 둔 내용이 없어요.</p>}
    </div>
  </aside>;
}

const ROWS: [EditableEntryField, string][] = [
  ['role', '역할'], ['context', '문제'], ['decision', '선택'], ['action', '한 일'], ['result', '결과'],
];

function EditRecord(props: Props & {
  output: OutputItem;
  seedNotices: Notices;
  setSeedNotices: React.Dispatch<React.SetStateAction<Notices>>;
}) {
  const { output, target, sources, kind, onNotify, onLinkSources, onReload, seedNotices, setSeedNotices } = props;
  const uid = useId();
  const copy = getRecordCopy(kind);
  const title = copy.docName;
  const draft = useRecordDraft(output);
  const value = draft.value;
  const entries = value.entries;
  const [side, setSide] = useState<'' | 'chat' | 'source'>('');
  const [reading, setReading] = useState('');
  const [active, setActive] = useState<{ sid: string; field: EditableEntryField } | null>(null);
  const [prompt, setPrompt] = useState<{text: string} | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [addingId, setAddingId] = useState<string>();
  const sameExport = (job: LocalJob) => job.recordFormat && job.where?.targetId === target.id && job.where.docTab === kind;
  const making = useLocalJobs().find(sameExport)?.recordFormat;
  const operating = useRef(false);
  const visible = props.visible !== false;
  const [menu, setMenu] = useState(false);
  const [adding, setAdding] = useState(false);
  const [extras, setExtras] = useState<string[]>([]);
  const [removed, setRemoved] = useState<RemovedRecordEntry | null>(null);
  const [spoken, setSpoken] = useState('');
  const [report, setReport] = useState<NumberCheckReport | null>(null);
  const [checkError, setCheckError] = useState(false);
  const [waiting, setWaiting] = useState(0);
  const [answered, setAnswered] = useState(false);
  const spots = useRef(new Map<string, HTMLElement>());
  const focusNext = useRef('');
  const menuBox = useRef<HTMLDivElement>(null);
  const chatBox = useRef<HTMLDivElement>(null);
  const checks = useRef<HTMLElement>(null);
  const paper = useRef<HTMLElement>(null);
  const writing = useRef(0);

  const linked = sources.filter(s => isExperience(s) && target.linked_source_ids.includes(s.id));
  const free = getAvailableSources(linked, value);
  const scope = 'target:' + target.id + ':' + output.id;
  const running = useScopeRunning(scope);
  const text = recordText(value);
  const locked = deciding || Boolean(addingId || making);
  const chatOpen = side === 'chat';
  const hold = (key: string) => (el: HTMLElement | null) => { if (el) spots.current.set(key, el); else spots.current.delete(key); };
  const nameOf = (e: RecordEntry) => e.title.trim() || sources.find(s => s.id === e.source_id)?.title?.trim() || copy.itemNoun;

  // 새 항목은 잠깐 잠긴 채로 그려진다. 쓸 수 있게 된 뒤에 초점을 옮긴다.
  useEffect(() => {
    const el = spots.current.get(focusNext.current);
    if (!visible || locked || el?.matches(':disabled')) return;
    focusNext.current = '';
    el?.focus();
  });
  useEffect(() => {
    let live = true;
    setCheckError(false);
    if (!text) { setReport(null); return; }
    const timer = window.setTimeout(() => {
      proposalsApi.checkNumbers({kind, target_id: target.id, output_id: output.id, data: value})
        .then(r => { if (live) setReport(r); }).catch(() => { if (live) { setReport(null); setCheckError(true); } });
    }, 650);
    return () => { live = false; window.clearTimeout(timer); };
  }, [target.id, kind, output.id, value, sources, text]);
  // 대화를 닫아 둔 동안 온 초안과 답변은 단추에서 알린다.
  useEffect(() => {
    if (chatOpen) { setAnswered(false); return; }
    let live = true;
    proposalsApi.listPending(scope)
      .then(r => { if (live) setWaiting(r.items.filter(p => p.kind === 'v3-record-patch').length); }).catch(() => {});
    return () => { live = false; };
  }, [scope, chatOpen, running, draft.saved.updated_at]);
  useEffect(() => onBgRunFinished(run => { if (run.scope_key === scope && !chatOpen) setAnswered(true); }), [scope, chatOpen]);
  useEffect(() => subscribeNavigateToRun(run => { if (run.scope_key === scope) setSide('chat'); }), [scope]);
  useEffect(() => {
    if (!chatOpen || !visible) return;
    const log = chatBox.current?.querySelector('.desk-dialogue');
    if (log) log.scrollTop = log.scrollHeight;
    chatBox.current?.querySelector<HTMLElement>('.desk-entry textarea')?.focus();
  }, [chatOpen, visible]);
  useEffect(() => {
    if (!menu) return;
    const close = (e: PointerEvent) => { if (!menuBox.current?.contains(e.target as Node)) setMenu(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [menu]);
  useEffect(() => () => window.clearTimeout(writing.current), []);

  const dropNotice = (sid: string, field?: EditableEntryField) => setSeedNotices(prev => {
    if (!prev[sid]) return prev;
    const { [sid]: old, ...rest } = prev;
    const next = field && pruneSeedOmissionField(old, field);
    return next ? { ...rest, [sid]: next } : rest;
  });
  const add = async (sid: string) => {
    if (locked || operating.current) return;
    operating.current = true;
    setAddingId(sid);
    try {
      const { entry, notice } = unpackSeedEntryResponse(await seedRaw(target.id, sid));
      const old = draft.current();
      if (!old.entries.some(e => e.source_id === entry.source_id)) {
        draft.change({ ...old, entries: [...old.entries, entry] });
        dropNotice(entry.source_id);
        if (notice) setSeedNotices(prev => ({ ...prev, [entry.source_id]: notice }));
        setRemoved(r => r?.entry.source_id === entry.source_id ? null : r);
        setSpoken(nameOf(entry) + ' 항목을 담았어요.');
      }
      setAdding(false);
      focusNext.current = 'title:' + entry.source_id;
    } catch (e) { onNotify(message(e), true); }
    finally { operating.current = false; setAddingId(undefined); }
  };
  const write = (sid: string, field: EditableEntryField, next: string) => {
    dropNotice(sid, field);
    draft.change(updateRecordEntryField(draft.current(), sid, field, next));
  };
  const move = (entry: RecordEntry, step: -1 | 1) => {
    if (locked) return;
    const next = moveRecordEntry(draft.current(), entry.source_id, step);
    const at = next.entries.findIndex(e => e.source_id === entry.source_id);
    draft.change(next);
    const edge = step < 0 ? at === 0 : at === next.entries.length - 1;
    focusNext.current = ((step < 0) !== edge ? 'up:' : 'down:') + entry.source_id;
    setSpoken(nameOf(entry) + ' 항목을 ' + (at + 1) + '번째로 옮겼어요.');
  };
  const remove = (entry: RecordEntry) => {
    if (locked) return;
    const result = removeRecordEntry(draft.current(), entry.source_id);
    if (!result.removed) return;
    draft.change(result.next);
    setRemoved(result.removed);
    if (side === 'source' && reading === entry.source_id) setSide('');
    focusNext.current = 'undo';
  };
  const restore = () => {
    if (locked || !removed) return;
    draft.change(restoreRecordEntry(draft.current(), removed));
    focusNext.current = 'title:' + removed.entry.source_id;
    setRemoved(null);
  };
  const onDraftApplied = (applied: RecordContent) => setSeedNotices(prev => {
    const next: Notices = {};
    for (const [sid, info] of Object.entries(prev)) {
      const row = applied.entries.find(e => e.source_id === sid);
      const kept = row ? info.fields.filter(f => !row[f.field].trim()) : [];
      if (kept.length) next[sid] = { fields: kept };
    }
    return next;
  });
  const download = async (format: Format) => {
    if (locked || operating.current || getLocalJobs().some(sameExport)) return;
    operating.current = true;
    setMenu(false);
    const finish = startLocalJob({
      label: title + (format === 'html' ? ' 미리보기 여는 중' : ' 파일 만드는 중'),
      where: { space: 'targets', targetId: target.id, targetStep: 'write', docTab: kind }, recordFormat: format,
    });
    try {
      if (await draft.flush()) await api.downloadExport(('record-' + format) as 'record-pdf' | 'record-html' | 'record-docx' | 'record-txt',
        output.id, makeSafeDocFilename(target.company, title, format));
      else onNotify('글을 아직 저장하지 못해 파일을 만들지 않았어요. 저장 상태를 확인해 주세요.', true);
    } catch (e) { onNotify(message(e), true); }
    finally { operating.current = false; finish(); }
  };
  const openSource = (sid: string, field: EditableEntryField | null = null) => {
    setReading(sid); setSide('source');
    setActive(field ? { sid, field } : null);
  };
  const closeSource = () => { setSide(''); focusNext.current = 'source:' + reading; };
  const closeChat = () => { setSide(''); focusNext.current = 'chat'; };
  const ask = (question: string) => { setPrompt({text: question}); setSide('chat'); };
  const touch = (sid: string, field: EditableEntryField) => { setActive({ sid, field }); if (side === 'source') setReading(sid); };
  const glow = () => {
    const sheet = paper.current;
    if (!sheet) return;
    sheet.dataset.writing = '';
    window.clearTimeout(writing.current);
    writing.current = window.setTimeout(() => { delete sheet.dataset.writing; }, 1500);
  };
  const jump = (sid: string) => {
    const el = spots.current.get('title:' + sid);
    el?.focus({ preventScroll: true });
    el?.closest('.lg-entry')?.scrollIntoView({ block: 'start',
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  };
  const chatWord = running ? 'AI가 답하고 있어요' : waiting ? 'AI 초안 ' + waiting + '개' : answered ? '새 답변' : 'AI와 다듬기';
  const flagged = report?.total_flagged || 0;

  return <div className="lg-desk" data-side={side || undefined}>
    <div className="lg-scroll">
      <p className="lg-unseen" role="status">{spoken}</p>
      <div className="lg-bar">
        <SaveStatusBadge status={draft.status} errorHint={draft.error} onRetry={() => void draft.flush()}/>
        {flagged > 0 && <button type="button" className="lg-flag" onClick={() => checks.current?.scrollIntoView({ block: 'center' })}>확인할 숫자 {flagged}개</button>}
        <div className="lg-tools">
          <button type="button" className="lg-quiet" aria-label="미리보기" aria-busy={making === 'html'}
            disabled={locked || !text} onClick={() => void download('html')}>
            {making === 'html' ? <Activity variant="button" label="미리보기 여는 중"/>
              : <><Eye size={17} aria-hidden="true"/><span>미리보기</span></>}</button>
          <div ref={menuBox} className="lg-save" onKeyDown={e => {
            if (e.key === 'Escape' && menu) { e.preventDefault(); setMenu(false); focusNext.current = 'menu'; }
          }} onBlur={e => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setMenu(false); }}>
            <button type="button" className="lg-button" disabled={locked || !text} aria-busy={making === 'pdf'} onClick={() => void download('pdf')}>
              {making === 'pdf' ? <Activity variant="button" label="PDF 만드는 중"/> : <><Download size={16} aria-hidden="true"/>PDF 받기</>}</button>
            <button ref={hold('menu')} type="button" className="lg-button" aria-label="다른 형식으로 받기" aria-expanded={menu}
              disabled={locked || !text} aria-busy={making === 'docx' || making === 'txt'} onClick={() => setMenu(v => !v)}>
              {making === 'docx' || making === 'txt' ? <Activity variant="button" label={making === 'docx' ? 'Word 파일 만드는 중' : '텍스트 파일 만드는 중'}/>
                : <ChevronDown size={16} aria-hidden="true"/>}</button>
            {menu && <div className="lg-menu">
              <button type="button" onClick={() => void download('docx')}>Word 파일</button>
              <button type="button" onClick={() => void download('txt')}>텍스트 파일</button>
            </div>}
          </div>
          <button ref={hold('chat')} type="button" className="lg-talk" aria-expanded={chatOpen} aria-controls={uid + 'chat'}
            data-new={(!chatOpen && (waiting > 0 || answered)) || undefined} onClick={() => chatOpen ? closeChat() : setSide('chat')}>
            {running && !chatOpen ? <Activity variant="button" label={chatWord}/>
              : <><MessageCircle size={17} aria-hidden="true"/><span>{chatWord}</span></>}</button>
        </div>
      </div>

      <div className="lg-page">
        {entries.length > 1 && <nav className="lg-outline scroll-edge" aria-label={copy.itemNoun + ' 바로 가기'}>
          {entries.map((e, i) => <button key={e.source_id} type="button" aria-current={active?.sid === e.source_id || undefined}
            onClick={() => jump(e.source_id)}><i>{i + 1}</i><span>{nameOf(e)}</span></button>)}
        </nav>}
        <div className="lg-column">
          {draft.conflict && <ConflictBanner serverPreview={recordText(draft.conflict.content)}
            serverUpdatedAt={draft.conflict.updated_at} getMyTextToCopy={() => text} busy={locked}
            onLoadServer={() => { if (draft.conflict) draft.apply(draft.conflict); }} onOverwriteMine={draft.overwrite}/>}
          <ProposalUndoBanner scopeKey={scope} watchKey={draft.saved.updated_at} localDraftKey={JSON.stringify(value)}
            queueKey={draft.key} onSaved={draft.apply} onUndone={() => onReload()} onNotify={onNotify}/>
          {entries.length > 0 && !linked.length && <div className="lg-note" role="status">
            <p>지원서에 연결된 경험이 없어요. 연결하면 원문을 보며 AI와 다듬을 수 있어요.</p>
            <button type="button" className="lg-button" disabled={locked} onClick={onLinkSources}>경험 연결하기</button>
          </div>}

          <article ref={paper} className="lg-paper" aria-label={title + ' 편집'} onInput={glow}>
            <header className="lg-lead">
              <h2 className="lg-kind">{title}</h2>
              <Grow look="lg-title" value={value.headline} label={copy.headlineLabel} disabled={locked}
                hint={kind === 'career' ? '나를 소개하는 한 줄' : '프로젝트를 묶는 한 줄'}
                onText={next => draft.change(updateRecordHeadline(draft.current(), next))}/>
              <Grow look="lg-summary" value={value.summary} label={copy.summaryLabel} hint={copy.summaryPlaceholder} disabled={locked}
                onText={next => draft.change(updateRecordSummary(draft.current(), next))}/>
              {entries.length > 0 && (!value.headline.trim() || !value.summary.trim()) && <button type="button" className="lg-quiet"
                disabled={locked} onClick={() => ask(buildLeadAskMessage(kind, value))}><MessageCircle size={16} aria-hidden="true"/>소개를 AI와 정리하기</button>}
            </header>

            {entries.map((entry, i) => {
              const sid = entry.source_id;
              const source = linked.find(s => s.id === sid);
              const notice = seedNotices[sid];
              const name = nameOf(entry);
              const opened = side === 'source' && reading === sid;
              const key = uid + i;
              const more = !!entry.tools.trim() || !!entry.link.trim() || extras.includes(sid)
                || !!notice?.fields.some(f => f.field === 'tools' || f.field === 'link');
              const href = safeHttpUrl(entry.link);
              const hints: Partial<Record<EditableEntryField, string>> = { role: copy.rolePlaceholder };
              return <section key={sid} className="lg-entry" aria-label={(i + 1) + '번째 ' + copy.itemNoun + ' ' + name}>
                <div className="lg-entry-bar">
                  <i aria-hidden="true">{i + 1}</i>
                  <button ref={hold('source:' + sid)} type="button" className="lg-quiet" aria-pressed={opened}
                    onClick={() => opened ? closeSource() : openSource(sid)}><BookOpen size={16} aria-hidden="true"/>내 경험</button>
                  <button type="button" className="lg-quiet" disabled={locked}
                    onClick={() => ask(buildGapAskMessage(kind, entry, analyzeEntryGaps(entry).missingKeys, source?.title))}>
                    <MessageCircle size={16} aria-hidden="true"/>AI에게 묻기</button>
                  <span>
                    {entries.length > 1 && <>
                      <button ref={hold('up:' + sid)} type="button" className="lg-icon" title="위로" aria-label={name + ' 위로 옮기기'}
                        disabled={locked || i === 0} onClick={() => move(entry, -1)}><ArrowUp size={17} aria-hidden="true"/></button>
                      <button ref={hold('down:' + sid)} type="button" className="lg-icon" title="아래로" aria-label={name + ' 아래로 옮기기'}
                        disabled={locked || i === entries.length - 1} onClick={() => move(entry, 1)}><ArrowDown size={17} aria-hidden="true"/></button>
                    </>}
                    <button type="button" className="lg-icon" title="문서에서 빼기" aria-label={name + ' 문서에서 빼기'}
                      disabled={locked} onClick={() => remove(entry)}><Trash2 size={17} aria-hidden="true"/></button>
                  </span>
                </div>
                <Grow look="lg-name" oneLine value={entry.title} label={copy.titleLabel} hint={copy.titlePlaceholder} disabled={locked}
                  hold={hold('title:' + sid)} onFocus={() => touch(sid, 'title')} onText={next => write(sid, 'title', next)}/>
                <div className="lg-facts">
                  <input aria-label={copy.orgLabel} value={entry.org} placeholder={copy.orgLabel} disabled={locked}
                    onFocus={() => touch(sid, 'org')} onChange={e => write(sid, 'org', e.target.value)}/>
                  <input aria-label={copy.periodLabel} value={entry.period} placeholder={copy.periodLabel} disabled={locked}
                    onFocus={() => touch(sid, 'period')} onChange={e => write(sid, 'period', e.target.value)}/>
                </div>
                {!!notice?.fields.length && <div className="lg-note" role="status"><p>{formatSeedOmissionMessage(notice)}</p>
                  <button type="button" className="lg-button" onClick={() => openSource(sid, notice.fields[0].field)}>내 경험과 비교</button>
                  <button type="button" className="lg-quiet" onClick={() => dropNotice(sid)}>확인했어요</button></div>}
                <div className="lg-lines">
                  {ROWS.map(([field, label]) => {
                    const story = field === 'role' ? null : field as NarrativeField;
                    const omitted = notice?.fields.find(f => f.field === field);
                    const numbers = !!story && (omitted ? omitted.reasons.includes('number') : hasOmittedQuantity(source, story, entry[field]));
                    const cue = !opened && !!story && (!!omitted || numbers || (!entry[field].trim() && sourceHasEvidenceForField(source, field)));
                    return <div key={field} className="lg-line">
                      <label htmlFor={key + field}>{label}</label>
                      <Grow id={key + field} look="lg-body" value={entry[field]} hint={hints[field] || (story ? copy.narrativeLabels[story].placeholder : '')}
                        disabled={locked} onFocus={() => touch(sid, field)} onText={next => write(sid, field, next)}/>
                      {cue && <button type="button" className="lg-cue" data-check={numbers || undefined} onClick={() => openSource(sid, field)}>
                        {numbers ? '원문 숫자 확인' : '적어 둔 글 보기'}<span className="lg-unseen"> {label}</span></button>}
                    </div>;
                  })}
                  {more ? <>
                    <div className="lg-line"><label htmlFor={key + 'tools'}>도구</label>
                      <Grow id={key + 'tools'} look="lg-body" oneLine value={entry.tools} hint={copy.toolsPlaceholder} disabled={locked}
                        hold={hold('tools:' + sid)} onFocus={() => touch(sid, 'tools')} onText={next => write(sid, 'tools', next)}/></div>
                    <div className="lg-line"><label htmlFor={key + 'link'}>링크</label>
                      <Grow id={key + 'link'} look="lg-body" oneLine value={entry.link} hint="https://" disabled={locked}
                        onFocus={() => touch(sid, 'link')} onText={next => write(sid, 'link', next)}/>
                      {entry.link.trim() && (href
                        ? <a className="lg-cue" href={href} target="_blank" rel="noopener noreferrer">링크 열기 <ExternalLink size={14} aria-hidden="true"/></a>
                        : <p className="lg-cue" data-check="" role="status">https://로 시작하는 주소를 적어 주세요.</p>)}</div>
                  </> : <button type="button" className="lg-quiet lg-more" disabled={locked}
                    onClick={() => { setExtras(old => [...old, sid]); focusNext.current = 'tools:' + sid; }}>
                    <Plus size={16} aria-hidden="true"/>도구·링크</button>}
                </div>
              </section>;
            })}

            {!entries.length && <section className="lg-empty">
              <h3>{free.length ? (kind === 'career' ? '어떤 일부터 담을까요?' : '어떤 프로젝트부터 담을까요?') : '담을 경험을 연결해 주세요'}</h3>
              {free.length > 0 && <SourceRows items={free} addingId={addingId} disabled={locked} onAdd={sid => void add(sid)}/>}
              <button type="button" className={free.length ? 'lg-quiet' : 'lg-main-button'} disabled={locked} onClick={onLinkSources}>
                <Link2 size={17} aria-hidden="true"/>{free.length ? '다른 경험 연결하기' : '경험 연결하기'}</button>
            </section>}
            {entries.length > 0 && <footer className="lg-add">
              <button ref={hold('add')} type="button" className="lg-add-button" aria-expanded={free.length ? adding : undefined} disabled={locked}
                onClick={() => free.length ? setAdding(v => !v) : onLinkSources()}>
                <Plus size={18} aria-hidden="true"/>{free.length ? copy.addButtonLabel : '다른 경험 연결하기'}</button>
              {adding && free.length > 0 && <div onKeyDown={e => {
                if (e.key === 'Escape') { e.preventDefault(); setAdding(false); focusNext.current = 'add'; }
              }}><SourceRows items={free} addingId={addingId} disabled={locked} onAdd={sid => void add(sid)}/>
                <button type="button" className="lg-quiet" disabled={locked} onClick={onLinkSources}><Link2 size={16} aria-hidden="true"/>다른 경험 연결하기</button></div>}
            </footer>}
          </article>

          {text && <section ref={checks} className="lg-checks" aria-label="제출 전 확인">
            {checkError && <p role="alert">숫자를 대조하지 못했어요. 제출 전에 원문과 비교해 주세요.</p>}
            <NumberCheckBadge report={report}/>
            <KoreanReview text={text} kind={kind}/>
            <OverlapChecker outputId={output.id} text={text} savedText={recordText(draft.saved.content)} docKind={kind}/>
          </section>}
        </div>
      </div>
      {removed && <div className="lg-undo" role="status"><p>{nameOf(removed.entry)} 항목을 문서에서 뺐어요.</p>
        <button ref={hold('undo')} type="button" disabled={locked} onClick={restore}>되돌리기</button>
        <button type="button" aria-label="알림 닫기" onClick={() => { setRemoved(null); focusNext.current = 'add'; }}><X size={17} aria-hidden="true"/></button></div>}
    </div>

    {side === 'source' && <SourcePanel source={linked.find(s => s.id === reading)} field={active?.sid === reading ? active.field : null}
      disabled={locked} onClose={closeSource} onLink={onLinkSources}/>}
    {/* 닫아도 쓰던 질문과 받는 중인 답변이 끊기지 않게 그대로 둔다. */}
    <div ref={chatBox} id={uid + 'chat'} className="lg-chat" hidden={!chatOpen}>
      <button type="button" className="lg-icon" aria-label="AI 대화 닫기" onClick={closeChat}><X size={19} aria-hidden="true"/></button>
      <RecordConversation {...props} viewing={visible && chatOpen} title={title} prompt={prompt} draft={draft} deciding={deciding} setDeciding={setDeciding} onDraftApplied={onDraftApplied}/>
    </div>
  </div>;
}
