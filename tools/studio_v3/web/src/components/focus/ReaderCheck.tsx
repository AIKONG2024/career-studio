import { useDeferredValue, useMemo, useState } from 'react';
import { BookOpen, X } from 'lucide-react';
import type { ApplicationLevel } from '../../types';
import { readerHint } from './reader';
import { asksMultiple } from './rank';

type Props = {
  kind: 'cover' | 'resume';
  text: string;
  level?: ApplicationLevel;
  heading?: string;
  question?: string;
  focus?: string;
};

/** 본문을 고치지 않고, 앞뒤 문장을 비교해 볼 만한 한 곳만 짚는다. */
export function ReaderCheck({ kind, text, level, heading = '', question = '', focus }: Props) {
  const [closed, setClosed] = useState('');
  const source = useDeferredValue(text);
  const tip = useMemo(() => readerHint({ kind, text: source, heading, question, level, focus,
    multiple: kind === 'cover' && asksMultiple(question) }), [kind, source, heading, question, level, focus]);
  if (!tip || source !== text) return null;
  const field = kind === 'cover' ? 'cover-question-body' : 'resume-summary-input';
  const key = tip.code + source.slice(tip.start, tip.end);
  if (key === closed) return null;

  function locate() {
    const el = document.getElementById(field);
    if (!tip || !(el instanceof HTMLTextAreaElement) || el.value !== text) return;
    el.focus({ preventScroll: true });
    el.setSelectionRange(tip.start, tip.end);
    el.scrollIntoView({ block: 'center', inline: 'nearest' });
  }

  return <aside className="fc-reader" aria-label="독자 관점에서 살필 곳">
    <BookOpen size={16} aria-hidden />
    <div><strong>{tip.title}</strong><p>{tip.advice}</p>
      <button type="button" className="fc-link" onClick={locate}>해당 문장 보기</button>
    </div>
    <button type="button" className="icon-btn" onClick={() => setClosed(key)} aria-label="이 조언 닫기"><X size={14}/></button>
  </aside>;
}
