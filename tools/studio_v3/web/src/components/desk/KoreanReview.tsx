import { useEffect, useState, type RefObject } from 'react';
import { ChevronDown, CornerDownRight, ScanText } from 'lucide-react';
import { Activity } from '../motion/Activity';
import { req } from '../../api';
import type { OutputItem } from '../../types';

interface Note { start: number; end: number; code: string; excerpt: string; label: string; advice: string }
type Props = { text: string; kind: OutputItem['kind']; editor?: RefObject<HTMLTextAreaElement | null> };

/** 개인정보가 담긴 글은 이 컴퓨터의 검사기로만. 원문과 일치할 때만 이동 단추를 보인다. */
export function KoreanReview({ text, kind, editor }: Props) {
  const [report, setReport] = useState<{ key: string; items: Note[]; error?: string }>();
  const [reading, setReading] = useState<string>();
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify([kind, text, attempt]);
  useEffect(() => {
    if (!text.trim()) return;
    let active = true;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setReading(key);
      req<{items: Note[]}>('POST', '/korean/review', { text, kind }, controller.signal).then(result => {
        if (active) setReport({ key, items: result.items });
      }).catch(error => {
        if (active) setReport({ key, items: [], error: error.message });
      }).finally(() => { if (active) setReading(undefined); });
    }, 680);
    return () => { active = false; window.clearTimeout(timer); controller.abort(); };
  }, [text, kind, key]);
  if (!text.trim()) return null;
  const now = report?.key === key ? report : undefined;
  const checking = open && reading === key && !now;
  const notes = now?.items || [];
  const focus = (note: Note) => {
    const area = editor?.current;
    if (!area || area.value !== text) return;
    const chars = Array.from(text);
    const start = chars.slice(0, note.start).join('').length;
    const end = chars.slice(0, note.end).join('').length;
    if (text.slice(start, end) !== note.excerpt) return;
    area.focus();
    area.setSelectionRange(start, end);
    area.scrollIntoView({ block: 'center' });
  };
  return <section className="korean-review">
    <button className="kr-summary" type="button" onClick={() => setOpen(v => !v)} aria-expanded={open} aria-busy={checking}>
      <ScanText size={16} aria-hidden="true" />문장 점검
      <span>{checking ? <Activity variant="button" label="문장 점검 중"/>
        : !now ? '확인 전' : now.error ? '다시 확인해 주세요' : notes.length ? '다시 읽을 곳 ' + notes.length + '개' : '눈에 띄는 표현이 없어요'}</span>
      <ChevronDown size={15} aria-hidden="true" />
    </button>
    {open && <div className="kr-body">
      {now?.error && <p role="alert">{now.error} <button className="btn sm" onClick={() => setAttempt(x => x + 1)}>다시 시도</button></p>}
      {notes.map(note => <article key={note.code + ':' + note.start}>
        <b>{note.label}</b>
        <blockquote>{note.excerpt}</blockquote>
        <p>{note.advice}</p>
        {editor && <button className="btn ghost sm" type="button" onClick={() => focus(note)}><CornerDownRight size={13} />본문에서 보기</button>}
      </article>)}
      <p className="kr-note">이 컴퓨터에서 반복과 모호한 표현을 살펴봐요. 앞뒤 맥락에 맞으면 그대로 두세요.</p>
    </div>}
  </section>;
}
