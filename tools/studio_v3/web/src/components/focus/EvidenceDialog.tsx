import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from 'react';
import { ChevronDown, ChevronUp, X } from 'lucide-react';
import './EvidenceDialog.css';

/* 승인 전 초안 문장과 경험에 적어 둔 일을 이 컴퓨터 안에서 나란히 보여 주는 읽기 전용 창.
   저장·AI 호출·판정은 하지 않는다. 내부 ID는 열쇠로만 쓰고 화면에 내지 않는다. */

type Item = { id: string; title: string; role: string; decision: string; action: string; result: string };
type Line = { label: string; text: string; sourceId?: string };
type Props = { items: Item[]; omitted: number; lines: Line[]; edited: boolean; onClose: () => void };

type Evidence =
  | { kind: 'linked'; item: Item }
  | { kind: 'missing' }
  | { kind: 'single'; item: Item }
  | { kind: 'pick'; item?: Item }
  | { kind: 'none' };

const WIDE = '(min-width: 880px)';

function wideNow(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(WIDE).matches;
}

function useWide(): boolean {
  const [wide, setWide] = useState(wideNow);
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia(WIDE);
    const on = () => setWide(mq.matches);
    on();
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return wide;
}

const clean = (v: string | undefined) => (v || '').normalize('NFC').trim();
const titleOf = (item: Item) => clean(item.title) || '제목 없는 기록';

export function EvidenceDialog({ items, omitted, lines, edited, onClose }: Props) {
  const scope = useId().replace(/:/g, '');
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const alive = useRef(true);
  const pressedOnBackdrop = useRef(false);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const wide = useWide();
  const [index, setIndex] = useState(0);
  const [picks, setPicks] = useState<Record<number, string>>({});

  const byId = useMemo(() => new Map(items.map(item => [item.id, item])), [items]);
  const evidenceFor = (line: Line, at: number): Evidence => {
    const sid = clean(line.sourceId);
    if (sid) {
      const item = byId.get(sid);
      return item ? { kind: 'linked', item } : { kind: 'missing' };
    }
    if (!items.length) return { kind: 'none' };
    if (items.length === 1 && !omitted) return { kind: 'single', item: items[0] };
    const picked = picks[at];
    return { kind: 'pick', item: picked ? byId.get(picked) : undefined };
  };

  const count = lines.length;
  const current = count ? Math.min(index, count - 1) : -1;
  const line = current >= 0 ? lines[current] : undefined;
  const evidence = line ? evidenceFor(line, current) : undefined;

  useEffect(() => {
    const el = dialog.current!;
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    alive.current = true;
    if (!el.open) el.showModal();
    const first = el.querySelector<HTMLElement>('.evd-line[aria-current="true"]');
    first?.focus({ preventScroll: true });
    return () => {
      alive.current = false;
      if (el.open) el.close();
      if (before && before.isConnected) before.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    const el = list.current?.querySelector<HTMLElement>('.evd-line[aria-current="true"]');
    if (!el) return;
    const scroller = el.closest<HTMLElement>(wide ? '.evd-draft' : '.evd-body');
    if (!scroller) return;
    if (current === 0) scroller.scrollTop = 0;
    else if (!wide) el.scrollIntoView({block: 'start'});
    else el.scrollIntoView({block: 'nearest'});
    const side = dialog.current?.querySelector<HTMLElement>('.evd-side');
    if (side) side.scrollTop = 0;
  }, [current, wide]);

  const close = () => { if (alive.current) closeRef.current(); };

  const go = (to: number, focus = false) => {
    if (!count) return;
    const next = Math.max(0, Math.min(count - 1, to));
    setIndex(next);
    if (focus) {
      requestAnimationFrame(() => {
        list.current?.querySelectorAll<HTMLElement>('.evd-line')[next]?.focus({ preventScroll: false });
      });
    }
  };

  const onListKey = (e: ReactKeyboardEvent<HTMLOListElement>) => {
    if (!(e.target instanceof HTMLElement) || !e.target.classList.contains('evd-line')) return;
    const keys: Record<string, number> = { ArrowDown: current + 1, ArrowUp: current - 1, Home: 0, End: count - 1 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    go(keys[e.key], true);
  };

  const edgeLabel = (at: number) => clean(lines[at]?.label);
  const lineHint = (l: Line, at: number) => {
    const ev = evidenceFor(l, at);
    if (ev.kind === 'linked') return titleOf(ev.item);
    if (ev.kind === 'missing') return '가리킨 기록이 빠짐';
    if (ev.kind === 'pick' && ev.item) return `직접 고른 기록 · ${titleOf(ev.item)}`;
    return ev.kind === 'single' ? '' : ev.kind === 'none' ? '대조할 기록 없음' : '비교할 기록 선택';
  };

  const panel = line && evidence
    ? <EvidencePanel scope={scope} at={current} total={count} line={line} evidence={evidence} items={items}
        showSentence={wide} onPick={id => setPicks(p => ({ ...p, [current]: id }))}
        onMove={step => go(current + step, true)} />
    : null;

  return <dialog ref={dialog} className={'evd-dialog' + (wide ? ' is-wide' : '')} aria-labelledby={scope + '-title'}
    aria-describedby={scope + '-desc'}
    onCancel={e => { e.preventDefault(); close(); }}
    onKeyDown={e => { if (e.key === 'Escape') e.stopPropagation(); }}
    onClose={e => { if (!e.currentTarget.open) close(); }}
    onMouseDown={e => { pressedOnBackdrop.current = e.target === e.currentTarget; }}
    onClick={e => {
      const outside = pressedOnBackdrop.current && e.target === e.currentTarget;
      pressedOnBackdrop.current = false;
      if (outside) close();
    }}>
    <header className="evd-head">
      <div>
        <h2 id={scope + '-title'}>내 기록과 대조</h2>
        <p id={scope + '-desc'}>이 컴퓨터에서만 비교해요. AI에 다시 보내지 않아요.</p>
      </div>
      <button type="button" className="evd-icon" aria-label="기록 대조 닫기" onClick={close}><X size={19} aria-hidden="true" /></button>
    </header>

    {(edited || omitted > 0) && <div className="evd-notes">
      {edited && <p className="evd-note">지금 고친 글을 보고 있어요.</p>}
      {omitted > 0 && <p className="evd-note">당시 내용과 대조할 수 없는 기록 {omitted}개는 뺐어요.</p>}
    </div>}

    <div className="evd-body">
      {!count
        ? <p className="evd-empty">맞춰 볼 초안 문장이 없어요.</p>
        : <>
          <section className="evd-draft" aria-labelledby={scope + '-draft'}>
            <h3 id={scope + '-draft'} className="evd-sub">초안 <span>{current + 1} / {count}</span></h3>
            <ol ref={list} className="evd-lines" onKeyDown={onListKey}>
              {lines.map((l, at) => {
                const label = edgeLabel(at);
                const showLabel = !!label && (at === 0 || label !== edgeLabel(at - 1));
                const on = at === current;
                return <li key={at} className={on ? 'is-on' : undefined}>
                  {showLabel && <p className="evd-label">{label}</p>}
                  <button type="button" className="evd-line" aria-current={on ? 'true' : undefined}
                    tabIndex={on ? 0 : -1}
                    onClick={() => go(at)}>
                    <span className="evd-text">{clean(l.text) || '빈 문장'}</span>
                    {!!lineHint(l, at) && <small className="evd-hint">{lineHint(l, at)}</small>}
                  </button>
                  {on && !wide && panel}
                </li>;
              })}
            </ol>
            {count > 1 && <p className="evd-keys">위아래 화살표로 비교할 부분을 선택하세요.</p>}
          </section>
          {wide && <section className="evd-side" aria-label="고른 문장의 근거">{panel}</section>}
        </>}
    </div>

    <footer className="evd-foot">
      <p>비교한 내용은 따로 저장되지 않아요.</p>
      <button type="button" className="evd-close" onClick={close}>닫기</button>
    </footer>
  </dialog>;
}

function EvidencePanel({ scope, at, total, line, evidence, items, showSentence, onPick, onMove }: {
  scope: string; at: number; total: number; line: Line; evidence: Evidence; items: Item[];
  showSentence: boolean; onPick: (id: string) => void; onMove: (step: number) => void;
}) {
  const label = clean(line.label);
  const counts = new Map<string, number>();
  for (const item of items) counts.set(titleOf(item), (counts.get(titleOf(item)) ?? 0) + 1);
  const detail = (item: Item) => {
    const duplicate = (counts.get(titleOf(item)) ?? 0) > 1;
    const sample = duplicate ? clean(item.action) || clean(item.result) || clean(item.decision) : '';
    const chars = Array.from(sample);
    return [clean(item.role), chars.slice(0, 48).join('') + (chars.length > 48 ? '…' : '')].filter(Boolean).join(' · ');
  };
  let body: ReactNode;
  if (evidence.kind === 'linked') {
    body = <RecordCard item={evidence.item} caption="이 부분에 연결된 기록" />;
  } else if (evidence.kind === 'missing') {
    body = <p className="evd-gap">이 부분에 연결된 기록은 내용이나 공개 범위가 바뀌었거나 지금 확인할 수 없어요.</p>;
  } else if (evidence.kind === 'none') {
    body = <p className="evd-gap">출처 표시가 없고, 함께 볼 기록도 없어요. 경험에 적어 둔 일과 직접 견주어 보세요.</p>;
  } else if (evidence.kind === 'single') {
    body = <RecordCard item={evidence.item} caption="초안에 참고한 기록" />;
  } else {
    body = <>
      <fieldset className="evd-pick">
        <legend>이 부분과 비교할 기록을 골라 보세요.</legend>
        {items.map(item => <label key={item.id} className={evidence.item?.id === item.id ? 'is-on' : undefined}>
          <input type="radio" name={`${scope}-pick-${at}`} checked={evidence.item?.id === item.id}
            onChange={() => onPick(item.id)} />
          <span>{titleOf(item)}{detail(item) && <small> · {detail(item)}</small>}</span>
        </label>)}
      </fieldset>
      {evidence.item && <RecordCard item={evidence.item} caption="직접 고른 기록" />}
    </>;
  }
  const showAsk = evidence.kind === 'linked' || evidence.kind === 'single' || (evidence.kind === 'pick' && !!evidence.item);
  return <div className="evd-panel">
    {showSentence && <h3 className="evd-sub" aria-live="polite">내 경험 <span>{label && `· ${label}`}</span></h3>}
    {body}
    {showAsk && <ul className="evd-ask" aria-label="견줄 때 볼 점">
      <li><b>역할</b>직접 한 일인가요?</li>
      <li><b>결과</b>어디까지 확인했나요?</li>
      <li><b>원인</b>근거가 있나요?</li>
    </ul>}
    {total > 1 && <div className="evd-move">
      <button type="button" disabled={at === 0} onClick={() => onMove(-1)}><ChevronUp size={16} aria-hidden="true" />이전 부분</button>
      <button type="button" disabled={at >= total - 1} onClick={() => onMove(1)}>다음 부분<ChevronDown size={16} aria-hidden="true" /></button>
    </div>}
  </div>;
}

function RecordCard({ item, caption }: { item: Item; caption: string }) {
  const role = clean(item.role);
  const fields: Array<[string, string]> = [['행동', item.action], ['결과', item.result], ['내 결정', item.decision]];
  return <article className="evd-record">
    <header>
      <small>{caption}</small>
      <h4>{titleOf(item)}</h4>
      {role && <p className="evd-role">{role}</p>}
    </header>
    <dl>
      {fields.map(([name, value]) => <div key={name}>
        <dt>{name}</dt>
        <dd className={clean(value) ? undefined : 'is-blank'}>{clean(value) || '표시할 내용이 없어요'}</dd>
      </div>)}
    </dl>
  </article>;
}
