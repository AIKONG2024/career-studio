// 본문에서 고른 문장 위에 뜨는 도구. 고친 글은 언제나 AI 초안 카드로 오고 본문을 바로 바꾸지 않는다.
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { MessagesSquare, PenLine, Scissors, Sparkles } from 'lucide-react';
import './SelectionToolbar.css';

export type RewriteKind = 'natural' | 'concrete' | 'short';

interface Props {
  editor: React.RefObject<HTMLTextAreaElement>;
  /** 고른 문장 수. 0이면 뜨지 않는다. */
  count: number;
  /** 고른 자리가 바뀌었는지 알아보는 표 */
  selection: string;
  hidden: boolean;
  onRewrite: (kind: RewriteKind) => void;
  onTalk: () => void;
  onDismiss: () => void;
}

const COPIED = ['boxSizing', 'width', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'borderTopWidth', 'borderRightWidth',
  'borderBottomWidth', 'borderLeftWidth', 'fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'lineHeight', 'letterSpacing',
  'wordBreak', 'overflowWrap', 'textAlign', 'textIndent', 'tabSize'] as const;

/** 입력칸은 글자의 자리를 알려 주지 않는다. 같은 모양의 보이지 않는 글에서 재고 바로 치운다. */
function placeOf(area: HTMLTextAreaElement, from: number, to: number) {
  const style = getComputedStyle(area);
  const copy = document.createElement('div');
  for (const key of COPIED) copy.style[key] = style[key];
  Object.assign(copy.style, { position: 'absolute', top: '0', left: '-9999px', visibility: 'hidden', whiteSpace: 'pre-wrap', borderStyle: 'solid' });
  copy.append(area.value.slice(0, from));
  const mark = document.createElement('span');
  mark.textContent = area.value.slice(from, to) || '\u200b';
  copy.append(mark, area.value.slice(to) || '\u200b');
  document.body.append(copy);
  const box = copy.getBoundingClientRect();
  const rects = mark.getClientRects();
  const first = rects[0] || mark.getBoundingClientRect();
  const last = rects[rects.length - 1] || first;
  const place = { top: first.top - box.top - area.scrollTop, bottom: last.bottom - box.top - area.scrollTop, left: first.left - box.left };
  copy.remove();
  return place;
}

export function SelectionToolbar({ editor, count, selection, hidden, onRewrite, onTalk, onDismiss }: Props) {
  const bar = useRef<HTMLDivElement>(null);
  const [settled, setSettled] = useState('');
  const [spot, setSpot] = useState<{ top: number; left: number } | null>(null);
  const wanted = count > 0 && !hidden;
  useEffect(() => {
    // 고르는 손이 멈춘 뒤에만 띄운다.
    if (!wanted) { setSettled(''); return; }
    const timer = window.setTimeout(() => setSettled(selection), 150);
    return () => window.clearTimeout(timer);
  }, [wanted, selection]);
  const shown = wanted && settled === selection;

  useLayoutEffect(() => {
    if (!shown) { setSpot(null); return; }
    const place = () => {
      const area = editor.current, el = bar.current;
      if (!area || !el || area.selectionEnd <= area.selectionStart) return;
      const at = placeOf(area, area.selectionStart, area.selectionEnd);
      const areaTop = area.getBoundingClientRect().top;
      const pane = area.closest('.split-right')?.getBoundingClientRect();
      const above = at.top - el.offsetHeight - 8;
      // 위가 화면 밖이면 고른 글 아래에 둔다. 좌우로는 원고 밖으로 나가지 않는다.
      const top = pane && areaTop + above < pane.top + 6 ? at.bottom + 8 : above;
      setSpot({ top: area.offsetTop + top, left: area.offsetLeft + Math.max(0, Math.min(at.left, area.clientWidth - el.offsetWidth)) });
    };
    place();
    // 패널을 여닫으면 창 크기는 그대로여도 줄이 다시 나뉜다
    const watch = new ResizeObserver(place);
    if (editor.current) watch.observe(editor.current);
    return () => watch.disconnect();
  }, [shown, selection, editor]);

  const dismiss = useRef(onDismiss);
  dismiss.current = onDismiss;
  useEffect(() => {
    if (!shown) return;
    const collapsed = () => {
      const area = editor.current;
      if (area && area.selectionEnd <= area.selectionStart) dismiss.current();
    };
    const elsewhere = (e: PointerEvent) => {
      const hit = e.target as Node;
      if (!bar.current?.contains(hit) && !editor.current?.contains(hit)) dismiss.current();
    };
    document.addEventListener('selectionchange', collapsed);
    document.addEventListener('pointerdown', elsewhere);
    return () => {
      document.removeEventListener('selectionchange', collapsed);
      document.removeEventListener('pointerdown', elsewhere);
    };
  }, [shown, editor]);

  if (!shown) return null;
  return (
    <div ref={bar} className="sel-bar" role="toolbar" aria-label={`고른 문장 ${count}개 고치기`}
      style={spot ? { top: spot.top, left: spot.left } : { visibility: 'hidden' }}
      onMouseDown={(e) => e.preventDefault() /* 고른 자리를 풀지 않는다 */}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); editor.current?.focus(); onDismiss(); } }}>
      <button type="button" className="is-ai" onClick={() => onRewrite('natural')}><Sparkles size={14} aria-hidden="true" /> 자연스럽게</button>
      <button type="button" title="고른 경험에 적힌 확인된 사실만 써요" onClick={() => onRewrite('concrete')}><PenLine size={14} aria-hidden="true" /> 구체화</button>
      <button type="button" title="숫자와 사실은 그대로 둬요" onClick={() => onRewrite('short')}><Scissors size={14} aria-hidden="true" /> 간결하게</button>
      <i aria-hidden="true" />
      <button type="button" onClick={onTalk}><MessagesSquare size={14} aria-hidden="true" /> AI와 고치기</button>
    </div>
  );
}
