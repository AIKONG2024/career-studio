// 이력서는 A4 한 장처럼, 포트폴리오는 개요와 차례대로 넘기는 장처럼 보인다.
// 가상 예시와 수집 레퍼런스가 같은 틀을 쓴다. 바깥 주소와 그림은 불러오지 않는다.
import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, ImageOff, Link2 } from 'lucide-react';
import {
  blockName, inlineParts, layoutNote, ORIGIN_LABEL, scopeNote, SHOW_BLOCKS, SHOW_LINES, tableCells, unitOf,
  type PreviewBlock, type PreviewDoc, type PreviewLine,
} from './docPreviewModel';
import './DocPreview.css';

export interface DocPreviewProps {
  doc: PreviewDoc;
  /** full: 읽는 화면 · card: 서재의 나란히 보기 */
  density?: 'full' | 'card';
  /** 본문을 받는 중이면 뼈대 위에 알림을 붙인다. */
  busy?: boolean;
  label?: string;
  /** 어떤 글인지 알리는 줄. 둘레에서 이미 알리면 끈다. */
  legend?: boolean;
}

function InlineText({ text }: { text: string }) {
  return <>{inlineParts(text).map((part, i) => {
    if (part.t === 'fact') return <b key={i} className="dpv-fact">{part.v}</b>;
    if (part.t === 'link') return <span key={i} className="dpv-link">
      <Link2 size={13} aria-hidden="true" /><span className="dpv-sr">링크 </span>{part.v}</span>;
    if (part.t === 'figure') return <span key={i} className="dpv-figure">
      <ImageOff size={13} aria-hidden="true" />{part.v ? `그림 · ${part.v}` : '그림 자리'}</span>;
    return <React.Fragment key={i}>{part.v}</React.Fragment>;
  })}</>;
}

/** 짝이 맞는 강조와 코드 표시만 꾸민다. 링크나 원본 HTML은 실행하지 않는다. */
export function Inline({ text }: { text: string }) {
  const parts: React.ReactNode[] = [];
  let at = 0;
  for (const match of text.matchAll(/\*{3,}|`{2,}|\*\*([^*\n]+)\*\*(?!\*)|`([^`\n]+)`(?!`)/g)) {
    const start = match.index!;
    // 이름 일부를 가린 별표 두 개나 세 개, 코드 블록은 원문 그대로 남긴다.
    if (!(match[1] || match[2])?.trim()) continue;
    if (match[1] && (match[1].trim() !== match[1] || (start && !/[\s(“‘"'·:]/.test(text[start - 1])))) continue;
    if (start > at) parts.push(<InlineText key={at} text={text.slice(at, start)} />);
    const Tag = match[1] ? 'strong' : 'code';
    parts.push(<Tag key={start}><InlineText text={match[1] || match[2]} /></Tag>);
    at = start + match[0].length;
  }
  if (!at) return <InlineText text={text} />;
  if (at < text.length) parts.push(<InlineText key={at} text={text.slice(at)} />);
  return <>{parts}</>;
}

function Flow({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <p className="dpv-flow"><span className="dpv-flow-title">{title}</span>
    <span className="dpv-flow-items">{items.map((x, i) => <React.Fragment key={i}>
      {i > 0 && <span className="dpv-arrow" aria-hidden="true">→</span>}<span className="dpv-flow-item">{x}</span>
    </React.Fragment>)}</span></p>;
}

function Facts({ doc }: { doc: PreviewDoc }) {
  if (!doc.facts.length) return null;
  return <dl className="dpv-facts">
    {doc.facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}{f.note && <small>{f.note}</small>}</dd></div>)}
  </dl>;
}

function Legend({ doc, busy, note }: { doc: PreviewDoc; busy?: boolean; note: boolean }) {
  return <p className="dpv-legend">
    <span className="dpv-origin" data-origin={doc.origin}>{ORIGIN_LABEL[doc.origin]}</span>
    {doc.kicker && <span className="dpv-kicker">{doc.kicker}</span>}
    {(note || busy || doc.origin === 'reference') && <span className="dpv-note">
      {busy ? '본문을 읽는 중이에요. 먼저 설계도의 순서를 그렸어요.' : layoutNote(doc)}</span>}
  </p>;
}

function Skeleton() {
  return <span className="dpv-ghost" aria-hidden="true"><i /><i /></span>;
}

type Run = { kind: PreviewLine['kind']; items: PreviewLine[] } | { kind: 'table'; rows: string[][] };
/** 이웃한 같은 종류의 줄을 묶는다. 묶음의 차례는 원래 줄 차례 그대로다. */
export function runsOf(lines: PreviewLine[]): Run[] {
  const out: Run[] = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const cells = tableCells(line);
    if (cells) {
      const rows = [cells];
      while (i + 1 < lines.length) {
        const next = tableCells(lines[i + 1]);
        if (!next || next.length !== cells.length) break;
        rows.push(next);
        i++;
      }
      if (rows.length >= 2) {
        out.push({ kind: 'table', rows });
        continue;
      }
    }
    const last = out[out.length - 1];
    if (last && last.kind === line.kind && line.kind !== 'para') last.items.push(line);
    else out.push({ kind: line.kind, items: [line] });
  }
  return out;
}

function PreviewTable({ rows }: { rows: string[][] }) {
  const titled = rows.length > 2 && rows[1].every(cell => /^:?-{2,}:?$/.test(cell));
  return <div className="dpv-table-wrap">
    <table className="dpv-table">
      {titled && <thead><tr>{rows[0].map((cell, i) => <th scope="col" key={i}><Inline text={cell} /></th>)}</tr></thead>}
      <tbody>{rows.slice(titled ? 2 : 0).map((row, r) => <tr key={r}>
        {row.map((cell, c) => <td key={c}><Inline text={cell} /></td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

function Lines({ lines }: { lines: PreviewLine[] }) {
  return <>{runsOf(lines).map((run, n) => run.kind === 'table'
    ? <PreviewTable key={n} rows={run.rows} />
    : run.kind === 'para'
    ? run.items.map((l, k) => <p key={`${n}-${k}`} className={l.caption ? 'dpv-caption' : undefined}><Inline text={l.text} /></p>)
    : run.kind === 'bullet'
      ? <ul key={n} className="dpv-bullets">{run.items.map((l, k) => <li key={k}><Inline text={l.text} /></li>)}</ul>
      : <ol key={n} className="dpv-numbers">{run.items.map((l, k) => <li key={k}>
        <span className="dpv-marker" aria-hidden="true">{l.marker}</span>
        <span className="dpv-item-text"><Inline text={l.text} /></span></li>)}</ol>)}</>;
}

/** 줄이 많아도 숨기지 않는다. 처음에는 앞부분을 펼치고 나머지는 단추로 모두 펼친다. */
function Body({ b }: { b: PreviewBlock }) {
  const [all, setAll] = useState(false);
  const rest = b.lines.length - SHOW_LINES;
  const lines = all || rest <= 0 ? b.lines : b.lines.slice(0, SHOW_LINES);
  return <>
    <Lines lines={lines} />
    {rest > 0 && <button type="button" className="dpv-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
      {all ? '줄 접기' : `나머지 ${rest}줄 모두 보기`}</button>}
    {!b.lines.length && <Skeleton />}
  </>;
}

/** 목차 단추를 누르면 그 칸으로 옮긴다. 아직 펼치지 않은 칸이면 먼저 모두 펼친다. */
function useJump(count: number) {
  const nodes = useRef<Array<HTMLElement | null>>([]);
  const [active, setActive] = useState(0);
  // 상세 글이 오기 전에는 짧은 목차만 보인다. 사용자가 펼쳤을 때만 긴 본문을 모두 그린다.
  const [allBlocks, setAllBlocks] = useState(false);
  const pending = useRef(-1);
  useEffect(() => { if (active >= count) setActive(0); }, [count, active]);
  const go = (to: number) => {
    const el = nodes.current[to];
    if (!el) return;
    const still = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (typeof el.scrollIntoView === 'function') el.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'nearest' });
    if (typeof el.focus === 'function') el.focus({ preventScroll: true });
  };
  useEffect(() => {
    if (pending.current < 0) return;
    const to = pending.current;
    pending.current = -1;
    go(to);
  });
  const jump = (i: number) => {
    const to = Math.max(0, Math.min(count - 1, i));
    setActive(to);
    if (to >= SHOW_BLOCKS && !allBlocks) {
      pending.current = to;
      setAllBlocks(true);
      return;
    }
    go(to);
  };
  const shown = allBlocks ? count : Math.min(count, SHOW_BLOCKS);
  const toggleBlocks = () => {
    if (allBlocks && active >= SHOW_BLOCKS) setActive(SHOW_BLOCKS - 1);
    setAllBlocks(!allBlocks);
  };
  return { nodes, active, jump, shown, allBlocks, toggleBlocks };
}

// 긴 차례가 화면에 고정되어 본문을 가리지 않게 한다. 접힌 곳까지 모든 항목을 고를 수 있다.
function longOutline(doc: PreviewDoc) {
  return doc.blocks.length > 6 || doc.blocks.some(b => blockName(doc, b).length > 22);
}

function OutlineSelect({ doc, jump, active }: {doc: PreviewDoc; jump: (index: number) => void; active?: number}) {
  const unit = doc.kind === 'resume' ? '항목' : unitOf(doc);
  return <select className="dpv-jump" aria-label={unit + ' 바로가기'} value={active ?? ''}
      onChange={(evt) => { if (evt.target.value) jump(Number(evt.target.value)); }}>
    {active === undefined && <option value="">{doc.blocks.length}개 항목에서 바로가기</option>}
    {doc.blocks.map((b, i) => <option key={i} value={i} data-slide={i}>
      {i + 1}{blockName(doc, b) ? ' · ' + blockName(doc, b) : ' ' + unit}
    </option>)}
  </select>;
}

function MoreBlocks({ doc, shown, all, toggle }: { doc: PreviewDoc; shown: number; all: boolean; toggle: () => void }) {
  const rest = doc.blocks.length - SHOW_BLOCKS;
  if (rest <= 0) return null;
  return <button type="button" className="dpv-more dpv-more--blocks" aria-expanded={all} onClick={toggle}>
    {all ? `${SHOW_BLOCKS}개까지만 보기` : `나머지 ${rest}개 ${unitOf(doc)} 모두 보기 (${shown} / ${doc.blocks.length})`}</button>;
}

function ResumePage({ doc, density, busy }: { doc: PreviewDoc; density: 'full' | 'card'; busy?: boolean }) {
  const uid = useId();
  const { nodes, jump, shown, allBlocks, toggleBlocks } = useJump(doc.blocks.length);
  const full = density === 'full';
  // 원문 제목이 둘 이상일 때만 목차를 둔다. 제목 없는 칸에는 이름을 지어 붙이지 않는다.
  const titled = doc.blocks.map((b, i) => ({ b, i })).filter(({ b }) => b.heading);
  const outline = full && titled.length > 1;
  return <>
    {full && (doc.facts.length > 0 || doc.steps.length > 0 || outline) && <div className="dpv-overview">
      <Facts doc={doc} />
      {outline && <nav className="dpv-outline" aria-label="이 이력서의 섹션">
        {longOutline(doc) ? <OutlineSelect doc={doc} jump={jump}/> : <ol>{titled.map(({ b, i }, n) => <li key={i}>
          <button type="button" onClick={() => jump(i)}><span aria-hidden="true">{n + 1}</span>{b.heading}</button>
        </li>)}</ol>}
      </nav>}
      <Flow title={doc.origin === 'reference' ? '항목 전개' : '읽는 순서'} items={doc.steps} />
    </div>}
    {!full && <Flow title="읽는 순서" items={doc.steps} />}
    <article className="dpv-page" aria-label={doc.origin === 'sample' ? '가상 이력서 미리보기' : '이력서 미리보기'} aria-busy={busy || undefined}>
      {doc.title && <p className="dpv-page-title">{doc.title}</p>}
      {doc.blocks.length === 0 && <p className="dpv-empty">표시할 글이 아직 없어요.</p>}
      {doc.blocks.slice(0, shown).map((b, i) => <section key={i} className="dpv-sec" tabIndex={-1}
        ref={(el: HTMLElement | null) => { nodes.current[i] = el; }} aria-labelledby={b.heading ? `${uid}-s${i}` : undefined}>
        {(b.heading || b.label) && <h4 id={`${uid}-s${i}`} className="dpv-sec-title">
          {b.heading && <span><Inline text={b.heading} /></span>}
          {b.label && <span className="dpv-tag" title="자료가 붙인 분류예요">{b.label}</span>}
        </h4>}
        <Body b={b} />
      </section>)}
      <MoreBlocks doc={doc} shown={shown} all={allBlocks} toggle={toggleBlocks} />
    </article>
  </>;
}

function PortfolioDeck({ doc, density, busy }: { doc: PreviewDoc; density: 'full' | 'card'; busy?: boolean }) {
  const uid = useId();
  const total = doc.blocks.length;
  const unit = unitOf(doc);
  const { nodes, active, jump, shown, allBlocks, toggleBlocks } = useJump(total);
  const full = density === 'full';
  const named = doc.blocks.some((b) => blockName(doc, b));
  // 이름 있는 칸이 있거나 칸이 많을 때만 차례를 둔다. 이름 없는 칸은 번호만 보인다.
  const nav = full && total > 1 && (named || total >= 4);
  const scope = full ? scopeNote(doc) : '';
  const onNavKey = (e: React.KeyboardEvent) => {
    const to = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? active + 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? active - 1
      : e.key === 'Home' ? 0 : e.key === 'End' ? total - 1 : null;
    if (to === null || to < 0 || to >= total) return;
    e.preventDefault();
    jump(to);
    const btn = (e.currentTarget as HTMLElement).querySelectorAll?.('button[data-slide]')?.[to] as HTMLElement | undefined;
    btn?.focus?.({ preventScroll: true });
  };
  const hasCover = Boolean(doc.title || doc.summary || (full && (doc.facts.length || doc.order.length || doc.steps.length)));
  return <>
    {hasCover && <header className="dpv-cover">
      {doc.title && <p className="dpv-cover-title"><Inline text={doc.title} /></p>}
      {doc.summary && <p className="dpv-cover-summary">{doc.summary}</p>}
      {full && <Facts doc={doc} />}
      {full && doc.origin === 'reference' && <Flow title="전체 흐름" items={doc.order} />}
      {full && <Flow title="프로젝트마다" items={doc.projectOrder} />}
      {(doc.origin === 'reference' ? full : true) && <Flow title={doc.origin === 'reference' ? '항목 전개' : '읽는 순서'} items={doc.steps} />}
    </header>}
    {!hasCover && <Flow title="읽는 순서" items={doc.steps} />}
    {scope && <p className="dpv-scope">{scope}</p>}
    {nav && <nav className="dpv-nav" aria-label={`${unit} 차례`}>
      <button type="button" className="dpv-step" aria-label={`이전 ${unit}`} disabled={active === 0} onClick={() => jump(active - 1)}>
        <ChevronLeft size={16} aria-hidden="true" /></button>
      {longOutline(doc) ? <OutlineSelect doc={doc} jump={jump} active={active}/> : <ol onKeyDown={onNavKey}>{doc.blocks.map((b, i) => {
        const name = blockName(doc, b);
        return <li key={i}>
          <button type="button" data-slide={i} aria-current={i === active ? 'step' : undefined} onClick={() => jump(i)}
            aria-label={name ? undefined : `${unit} ${i + 1}`}>
            <span className="dpv-nav-no" aria-hidden="true">{i + 1}</span>{name && <span className="dpv-nav-name">{name}</span>}
          </button>
        </li>;
      })}</ol>}
      <button type="button" className="dpv-step" aria-label={`다음 ${unit}`} disabled={active >= total - 1} onClick={() => jump(active + 1)}>
        <ChevronRight size={16} aria-hidden="true" /></button>
      <span className="dpv-count" aria-live="polite">{doc.paged ? `${active + 1} / ${total}` : `${unit} ${active + 1} / ${total}`}</span>
    </nav>}
    {total === 0 && <p className="dpv-empty">표시할 {unit}이 아직 없어요.</p>}
    {total > 0 && <ol className="dpv-slides" aria-label={`${doc.origin === 'sample' ? '가상 포트폴리오' : '포트폴리오'} ${unit}`} aria-busy={busy || undefined}>
      {doc.blocks.slice(0, shown).map((b, i) => <li key={i}>
        <article className="dpv-slide" tabIndex={-1} data-active={nav && i === active ? '' : undefined}
          ref={(el: HTMLElement | null) => { nodes.current[i] = el; }} aria-labelledby={`${uid}-n${i}`}
          onClick={nav ? () => { if (i !== active) jump(i); } : undefined}>
          <p className="dpv-slide-head" id={`${uid}-n${i}`}>
            <span className="dpv-slide-no">{doc.paged
              ? (full ? `${i + 1} / ${total}` : i + 1)
              : (full ? `${unit} ${i + 1} / ${total}` : `${unit} ${i + 1}`)}</span>
            {b.label && <span className="dpv-slide-slot">{b.label}</span>}
            {doc.paged && b.no > 0 && b.no !== i + 1 && <span className="dpv-slide-orig">원본 {b.no}장</span>}
          </p>
          {b.heading && <h4 className="dpv-slide-title"><Inline text={b.heading} /></h4>}
          <Body b={b} />
        </article>
      </li>)}
    </ol>}
    {total > 0 && <MoreBlocks doc={doc} shown={shown} all={allBlocks} toggle={toggleBlocks} />}
  </>;
}

export function DocPreview({ doc, density = 'full', busy, label, legend = true }: DocPreviewProps) {
  return <figure className={`dpv dpv--${doc.kind} dpv--${density}`} data-origin={doc.origin} data-layout={doc.layout}
    aria-label={label} aria-busy={busy || undefined}>
    {legend && <Legend doc={doc} busy={busy} note={density === 'full'} />}
    {doc.kind === 'resume'
      ? <ResumePage doc={doc} density={density} busy={busy} />
      : <PortfolioDeck doc={doc} density={density} busy={busy} />}
  </figure>;
}

export default DocPreview;
