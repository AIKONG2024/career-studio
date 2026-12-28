import { Activity } from './motion/Activity';
import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, MessagesSquare, X } from 'lucide-react';
import { useAiChoice } from './ScopedAiPicker';
import { applyChoice, scopeFor, STREAM } from '../utils/aiChoice';
import { getRequestMaterials, type StreamPayload } from '../api';
import type { RequestGuard, RequestMaterial, RequestMaterialPreview } from '../types_outbound';
import { characterCount, messageProblem, rememberReview } from '../utils/requestReview';
import { notSent, privateNote } from '../utils/materialPrivacy';
import './RequestMaterialsPreview.css';

type ReadMaterials = (payload: StreamPayload, signal?: AbortSignal) => Promise<RequestMaterialPreview>;
const isHistory = (item: RequestMaterial) => item.id.startsWith('history:');

/** 전송을 시작하기 전에 분량이 넘쳐 멈춘 요청인지 */
export const isOverflow = (code?: unknown) =>
  code === 'materials_too_long' || code === 'materials_too_large' || code === 'prompt_too_long';

/**
 * 묻지 않고 전송을 준비한다. 고른 합격 글이 있는 자소서 요청만 이 컴퓨터의 서버에서 분량을 재고 그 판의 확인표를 붙인다.
 * 바깥으로 보내는 승인은 streamAI 가 작업마다 한 번 받는다. 분량이 넘치면 false 를 돌려준다.
 */
export async function prepareSilentPayload(
  payload: StreamPayload, usesReference: boolean, read: ReadMaterials = getRequestMaterials,
): Promise<boolean> {
  if (payload.mode !== 'write' || !usesReference || payload.reader_review || payload.request_key) return true;
  const preview = await read(payload);
  if (preview.too_long) return false;
  payload.request_key = preview.request_key;
  return true;
}

/** 분량에 맞을 때까지 오래된 대화부터 절반씩 뺀다. 고정해 둔 말은 마지막에 뺀다. 대화를 모두 빼도 넘치면 ids 가 null 이다. */
export async function trimOldHistory(
  payload: StreamPayload, read: ReadMaterials = getRequestMaterials, signal?: AbortSignal,
): Promise<{ ids: string[] | null; preview: RequestMaterialPreview }> {
  let ids = [...new Set(payload.exclude_items || [])];
  for (;;) {
    const preview = await read({ ...payload, exclude_items: ids, request_key: undefined }, signal);
    if (!preview.too_long) return { ids, preview };
    const left = preview.request_items.filter((i) => isHistory(i) && !i.excluded && !ids.includes(i.id));
    if (!left.length) return { ids: null, preview };
    const order = [...left.filter((i) => !i.pinned), ...left.filter((i) => i.pinned)];
    ids = [...ids, ...order.slice(0, Math.ceil(order.length / 2)).map((i) => i.id)];
  }
}

export function RequestNotes({ preview }: { preview: RequestGuard }) {
  const notes = preview.request_notes || [];
  const parts = preview.request_parts;
  const size = preview.request_bytes;
  const limit = preview.prompt_byte_limit;
  if (!notes.length && !parts && !preview.too_long && !limit) return null;
  return <div className="request-material-notes">
    {preview.transport_notice
      ? <p role="alert">{preview.transport_notice}</p>
      : limit && size != null
        ? <p>Gemini 전송량{parts ? ' · 더 긴 요청 기준' : ''} {size.toLocaleString()} / {limit.toLocaleString()}바이트</p>
        : null}
    {preview.too_long && preview.prompt_limit && <p role="alert">한 번에 {preview.prompt_limit.toLocaleString()}자까지 보낼 수 있어요. 대화나 자료를 일부 빼 주세요.</p>}
    {parts && <p>두 글을 따로 요청해요. 각각 {parts.map(n => n.toLocaleString() + '자').join(', ')}예요.</p>}
    {notes.map(note => <p key={note}>{note}</p>)}
  </div>;
}

/** 보내는 자료의 요약. 승인 창의 '자세히'에서는 읽기만 하고, 덜어 낼 때만 onToggle 을 받는다. */
export function RequestMaterialList({ items, onToggle, onHistory, disabled }: {
  items: RequestMaterial[];
  onToggle?: (id: string) => void;
  onHistory?: (ids: string[], exclude: boolean) => void;
  disabled?: boolean;
}) {
  const history = items.filter(isHistory);
  const selected = history.filter((i) => !i.excluded);
  const sentChars = (item: RequestMaterial) => item.included_chars ?? (item.excerpt ? characterCount(item.excerpt) : item.chars);
  const row = (item: RequestMaterial) => (
    <li key={item.id} className={'request-material-row' + (item.excluded ? ' is-excluded' : '')}>
      <div className="request-material-label">
        <span>{item.label}</span>
        <span className="request-material-chars">
          {item.excluded ? '이번에 제외' : item.original_chars != null
            ? `원문 ${item.original_chars.toLocaleString()}자 중 ${sentChars(item).toLocaleString()}자`
            : `${item.chars.toLocaleString()}자`}
        </span>
      </div>
      {onToggle && item.can_exclude && <button className="btn request-material-toggle" type="button"
        disabled={disabled} aria-label={`${item.label} ${item.excluded ? '다시 넣기' : '이번엔 빼기'}`}
        onClick={() => onToggle(item.id)}>{item.excluded ? '다시 넣기' : '이번엔 빼기'}</button>}
    </li>
  );
  return <ul className="request-material-list">
    {items.filter((i) => !isHistory(i) && i.id !== 'program_instructions').map(row)}
    {history.length > 0 && <li className={'request-material-row' + (selected.length ? '' : ' is-excluded')}>
      <div className="request-material-label">
        <span className="request-material-history"><MessagesSquare size={14} aria-hidden="true" /> 이전 대화 {selected.length}/{history.length}개</span>
        <span className="request-material-chars">
          {selected.length ? `${selected.reduce((n, i) => n + sentChars(i), 0).toLocaleString()}자` : '이번에 제외'}
        </span>
      </div>
      {onHistory && <button type="button" className="btn request-material-toggle" disabled={disabled}
        onClick={() => onHistory(history.map((i) => i.id), selected.length > 0)}>
        {selected.length ? '대화 모두 빼기' : '대화 모두 넣기'}
      </button>}
    </li>}
    {items.filter((i) => i.id === 'program_instructions').map(row)}
  </ul>;
}

type Resolve = (ids: string[] | null, requestKey?: string) => void;
export type ShortcutReview = {
  pending: StreamPayload | null;
  confirm: (payload: StreamPayload) => Promise<string[] | null>;
  settle: Resolve;
};

/** 보내기를 잠시 멈추고 답을 기다린다. 쓰기와 경험 대화에서는 분량이 넘쳤을 때만 부른다. */
export function useShortcutReview(scopeKey: string): ShortcutReview {
  const [pending, setPending] = useState<StreamPayload | null>(null);
  const resolver = useRef<Resolve | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const settle: Resolve = (ids, requestKey) => {
    const resolve = resolver.current;
    resolver.current = null;
    const origin = trigger.current;
    trigger.current = null;
    setPending(null);
    resolve?.(ids, requestKey);
    if (ids === null && resolve && origin) requestAnimationFrame(() => {
      if (!resolver.current && origin.isConnected && document.activeElement === document.body) {
        origin.focus({ preventScroll: true });
      }
    });
  };
  useEffect(() => {
    setPending(null);
    return () => {
      resolver.current?.(null);
      trigger.current = null;
      resolver.current = null;
    };
  }, [scopeKey]);
  return {
    pending,
    confirm: (payload: StreamPayload) => new Promise<string[] | null>(resolve => {
      resolver.current?.(null);
      const active = globalThis.document?.activeElement;
      trigger.current = typeof HTMLButtonElement !== 'undefined' && active instanceof HTMLButtonElement ? active : null;
      resolver.current = (ids, key) => {
        if (ids && key) payload.request_key = key;
        resolve(ids);
      };
      setPending(payload);
    }),
    settle,
  };
}

const amount = (p: RequestMaterialPreview) => p.transport_notice && p.request_bytes && p.prompt_byte_limit
  ? ` ${p.request_bytes.toLocaleString()} / ${p.prompt_byte_limit.toLocaleString()}바이트예요.`
  : p.prompt_limit ? ` ${p.request_total_chars.toLocaleString()} / ${p.prompt_limit.toLocaleString()}자예요.` : '';

/** 입력칸 위의 한 줄 안내. 말이 너무 길거나 보낼 분량이 실제로 넘쳤을 때만 보인다. */
export function RequestOverflow({ message, review }: { message: string; review: ShortcutReview }) {
  const problem = messageProblem(message);
  if (review.pending) return <OverflowPanel key={review.pending.scope_key + review.pending.message} payload={review.pending} settle={review.settle} />;
  return problem ? <p className="request-material-error request-overflow" role="status">{problem}</p> : null;
}

function OverflowPanel({ payload, settle }: { payload: StreamPayload; settle: Resolve }) {
  const [ids, setIds] = useState<string[]>(payload.exclude_items || []);
  const [preview, setPreview] = useState<RequestMaterialPreview | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const work = useRef<AbortController>();
  const panelId = useId();
  const run = async (task: (signal: AbortSignal) => Promise<void>) => {
    work.current?.abort();
    const ctrl = new AbortController();
    work.current = ctrl;
    setBusy(true);
    setError('');
    try { await task(ctrl.signal); }
    catch (e) { if (!ctrl.signal.aborted) setError(e instanceof Error && e.message ? e.message : '보낼 분량을 확인하지 못했어요.'); }
    finally { if (!ctrl.signal.aborted) setBusy(false); }
  };
  useEffect(() => {
    void run(async (signal) => {
      const next = await getRequestMaterials({ ...payload, exclude_items: ids, request_key: undefined }, signal);
      if (!signal.aborted) setPreview(next);
    });
    return () => work.current?.abort();
  }, [ids, retry]);
  const trim = () => run(async (signal) => {
    const cut = await trimOldHistory({ ...payload, exclude_items: ids }, getRequestMaterials, signal);
    if (signal.aborted) return;
    if (cut.ids) { settle(cut.ids, cut.preview.request_key); return; }
    setPreview(cut.preview);
    setOpen(true);
    setError('대화를 모두 빼도 분량이 넘어요. 아래에서 자료를 덜어 주세요.');
  });
  const fits = Boolean(preview && !preview.too_long);
  const canTrim = !preview || preview.request_items.some((i) => isHistory(i) && !i.excluded);
  return <div className="request-overflow" role="group" aria-label="보낼 분량 줄이기">
    <div className="request-overflow-line">
      {busy && <Activity label="보낼 분량 확인 중" />}
      <p role="status">{fits ? '이제 보낼 수 있는 분량이에요.' : `한 번에 보낼 수 있는 분량을 넘었어요.${preview ? amount(preview) : ''}`}</p>
      {fits
        ? <button type="button" className="btn sm accent" disabled={busy} onClick={() => settle(ids, preview?.request_key)}>이대로 보내기</button>
        : canTrim && <button type="button" className="btn sm accent" disabled={busy} onClick={() => void trim()}>오래된 대화 자동 정리하고 보내기</button>}
      <button type="button" className="icon-btn" aria-label="보내지 않고 닫기" onClick={() => settle(null)}><X size={14} aria-hidden="true" /></button>
    </div>
    {error && <p className="request-material-error" role="alert">{error}
      {!preview && <button type="button" disabled={busy} onClick={() => setRetry((n) => n + 1)}>다시 확인</button>}</p>}
    {preview && <button type="button" className="request-overflow-more" aria-expanded={open || !canTrim} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
      {open || !canTrim ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />} 무엇이 긴지 보기</button>}
    <div id={panelId} className="request-material-panel" hidden={!preview || !(open || !canTrim)}>
      {preview && <RequestMaterialList items={preview.request_items} disabled={busy}
        onToggle={(id) => setIds((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]))} />}
    </div>
  </div>;
}

/** 기업 분석과 기업 대화에서 쓰는 보낼 자료 확인. */
export function RequestMaterialsPreview({ payload, revision, disabled, onExclude, shortcut, onShortcut, onLimitChange }: {
  payload: StreamPayload;
  revision: string;
  disabled: boolean;
  onExclude: (ids: string[]) => void;
  shortcut?: boolean;
  onShortcut?: Resolve;
  onLimitChange?: (blocked: boolean) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [preview, setPreview] = useState<RequestMaterialPreview | null>(null);
  const [loadedKey, setLoadedKey] = useState('');
  const [loadedScope, setLoadedScope] = useState('');
  const scope = payload.scope_key;
  const [error, setError] = useState('');
  const [stoppedKey, setStoppedKey] = useState('');
  const [retry, setRetry] = useState(0);
  const panelId = useId();
  const boxRef = useRef<HTMLDivElement>(null);
  const choice = useAiChoice(scopeFor(STREAM, payload));
  const serialized = JSON.stringify(choice ? applyChoice(payload, choice) : payload);
  const previewKey = `${serialized}:${revision}:${retry}`;
  const problem = messageProblem(payload.message);
  const sameScope = loadedScope === scope;
  const fresh = !problem && sameScope && loadedKey === previewKey && preview !== null;
  const blocked = !!problem || stoppedKey === previewKey || (fresh && !!preview.too_long);
  useEffect(() => {
    if (!blocked || !onLimitChange) return;
    onLimitChange(true);
    return () => onLimitChange(false);
  }, [blocked, onLimitChange]);
  useEffect(() => {
    setExpanded(Boolean(shortcut));
    if (shortcut && !document.activeElement?.matches('input, textarea, select')) boxRef.current?.focus();
  }, [shortcut]);
  useEffect(() => {
    if (disabled || problem) return;
    const ctrl = new AbortController();
    setError('');
    setStoppedKey('');
    const timeout = window.setTimeout(() => {
      getRequestMaterials(JSON.parse(serialized), ctrl.signal).then(result => {
        if (!ctrl.signal.aborted) { setPreview(result); setLoadedKey(previewKey); setLoadedScope(scope); }
      }).catch((e) => {
        if (!ctrl.signal.aborted) {
          setPreview(null);
          setError(e?.message || '보낼 자료를 확인하지 못했어요.');
          if (notSent(e?.code)) setStoppedKey(previewKey);
        }
      });
    }, shortcut ? 80 : 350);
    return () => { ctrl.abort(); window.clearTimeout(timeout); };
  }, [serialized, previewKey, disabled, problem, shortcut, scope]);
  useEffect(() => {
    if (fresh && preview?.request_key) return rememberReview(JSON.parse(serialized), preview.request_key);
  }, [fresh, preview, serialized]);
  const excluded = payload.exclude_items || [];
  const omitted = fresh ? preview.request_items.filter(i => i.excluded).length : 0;
  const warned = fresh ? privateNote(preview.request_notes) : '';
  const long = payload.message.length >= 1000;
  const warning = fresh && (preview.too_long || Boolean(preview.request_notes?.length));
  return <div ref={boxRef} onKeyDown={e => {
    if (shortcut && e.key === 'Escape' && !e.nativeEvent.isComposing && !e.defaultPrevented) {
      e.preventDefault();
      e.stopPropagation();
      onShortcut?.(null);
    }
  }} className={'request-material-review' + (warning ? ' has-notes' : '')}
    {...(shortcut ? { tabIndex: -1, role: 'group', 'aria-label': '보내기 전 확인' } : {})}>
    <div className="request-material-bar">
      <button className="request-material-summary" type="button" aria-expanded={expanded} aria-controls={panelId}
        onClick={() => setExpanded(value => !value)}>
        {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
        <span>이번에 보내는 것{fresh ? ` · ${preview.request_total_chars.toLocaleString()}자` : error || problem ? ' · 확인 필요' : disabled ? '' : <> · <Activity label="확인 중" variant="button" /></>}
          {omitted > 0 && ` · ${omitted}개 제외`}
          {warning && <strong>{preview.too_long ? '분량 초과' : '일부만 전송'}</strong>}
        </span>
      </button>
    </div>
    {long && !problem && <p className="request-material-count">내 질문 {characterCount(payload.message).toLocaleString()}자
      {fresh && preview.prompt_byte_limit && preview.request_bytes != null && !expanded
        ? ` · Gemini ${preview.request_bytes.toLocaleString()} / ${preview.prompt_byte_limit.toLocaleString()}바이트`
        : ' · 한 번에 최대 10만 자'}</p>}
    {fresh && !expanded && preview.too_long && <p className="request-material-error" role="status">
      {long && preview.transport_notice && preview.request_bytes && preview.prompt_byte_limit
        ? `Gemini가 뒷부분을 놓칠 수 있어요. 자료를 ${(preview.request_bytes - preview.prompt_byte_limit).toLocaleString()}바이트 이상 줄이거나 질문을 나눠 주세요.`
        : preview.transport_notice || `대화와 자료를 합쳐 ${preview.prompt_limit?.toLocaleString()}자까지 보낼 수 있어요. ‘이번에 보내는 것’에서 자료를 일부 빼 주세요.`}
    </p>}
    {warned && !expanded && <p className="request-material-error" role="status">{warned} 원문은 그대로예요.</p>}
    {(problem || error) && <p className="request-material-error" role="status">{problem || error}
      {!problem && <button type="button" disabled={disabled} onClick={() => setRetry(n => n + 1)}>다시 확인</button>}
    </p>}
    <div id={panelId} className="request-material-panel" hidden={!expanded}>
      {expanded && <>
        {shortcut && <p className="request-material-shortcut">이번 부탁 · {payload.message}</p>}
        {sameScope && preview && <RequestNotes preview={preview} />}
        <p>‘이번엔 빼기’를 누른 항목은 이번 요청에서만 빠져요. 같은 글을 여러 항목에 적었다면 각각 빼 주세요.</p>
        {sameScope && preview && <RequestMaterialList key={scope} items={preview.request_items} disabled={!fresh || disabled}
          onToggle={id => onExclude(excluded.includes(id) ? excluded.filter(x => x !== id) : [...excluded, id])}
          onHistory={(ids, skip) => onExclude(skip ? [...new Set([...excluded, ...ids])] : excluded.filter(i => !ids.includes(i)))} />}
      </>}
    </div>
    {shortcut && <div className="request-material-actions">
      <button type="button" className="btn" onClick={() => onShortcut?.(null)}>취소</button>
      <button type="button" className="btn accent" disabled={!fresh || disabled || preview?.too_long}
        onClick={() => onShortcut?.(excluded, preview?.request_key)}>지금 보내기</button>
    </div>}
  </div>;
}
