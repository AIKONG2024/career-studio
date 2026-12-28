// 서류 쓰는 방의 순수 함수. 선언 앞에 export 를 붙이지 않아요(시험이 선언 글을 뽑아 그대로 돌려요)
import { APPEAL_STOPS, type AppealStopValue } from './constants.ts';

function splitCoverSentences(text: string): string[] {
  const flat = (text || '')
    .replace(/\r\n/g, '\n')
    .split(/\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const out: string[] = [];
  for (const para of flat) {
    const parts = para.split(/(?<=[.?!])\s+/).map((x) => x.trim()).filter(Boolean);
    for (const p of parts) out.push(p);
  }
  return out;
}

export interface PickedSentence {
  text: string;
  at: number; // 글에서 몇 번째 문장인지(0부터)
}
export interface SentenceEdit {
  at: number;
  old: string;
  new: string;
}

/** 문장마다 글 속의 자리(시작, 끝) */
function sentenceSpans(text: string): [number, number][] {
  const spans: [number, number][] = [];
  let from = 0;
  for (const sentence of splitCoverSentences(text)) {
    const at = text.indexOf(sentence, from);
    if (at < 0) continue;
    from = at + sentence.length;
    spans.push([at, from]);
  }
  return spans;
}

/** 본문에서 고른 범위에 걸친 문장들. 고른 것이 없으면 빈 목록 */
export function sentencesInRange(text: string, start: number, end: number): PickedSentence[] {
  if (end <= start) return [];
  return sentenceSpans(text).flatMap(([a, b], at) => (a < end && b > start ? [{ text: text.slice(a, b), at }] : []));
}

/**
 * 지금 글의 고른 자리에만 새 문장을 끼운 글. 고른 문장이 그사이 바뀌었거나 어느 것인지 모르면 null.
 * 서버(sentence_rewrite.apply_edits)와 같은 규칙이고, 두 쪽이 tests/sentence_edits.json 의 같은 표로 시험해요.
 */
export function applySentenceEdits(text: string, edits: SentenceEdit[]): string | null {
  const spans = sentenceSpans(text);
  const present = spans.map(([a, b]) => text.slice(a, b));
  const places = new Map<number, string>();
  for (const e of edits) {
    let at = e.at;
    if (present[at] !== e.old) {
      const same = present.flatMap((s, i) => (s === e.old ? [i] : []));
      if (same.length !== 1) return null;
      at = same[0];
    }
    if (places.has(at)) return null;
    places.set(at, e.new);
  }
  let out = '';
  let from = 0;
  spans.forEach(([a, b], i) => {
    out += text.slice(from, a) + (places.get(i) ?? present[i]);
    from = b;
  });
  return out + text.slice(from);
}

/** PDF에 찍히는 슬라이드인지. 서버(placeholders.has_slide_body)와 같은 규칙이고 tests/slide_printed.json 의 같은 표로 시험해요 */
export function slidePrinted(sl: Record<string, any>): boolean {
  const filled = (key: string) => [sl[key]].flat().some((x) => String(x ?? '').trim());
  if ((sl.kind || 'project') !== 'project') return true;
  if (['subtitle', 'bullets', 'metric', 'decision', 'image_url', 'tags', 'ref_pdf_name'].some(filled)) return true;
  return filled('title') && !sl.auto_empty;
}

function normalizeAppealLevel(val: any): AppealStopValue {
  if (val === null || val === undefined || val === '') return 50;
  const n = Number(val);
  if (Number.isNaN(n)) return 50;
  return APPEAL_STOPS.reduce((best, s) => (Math.abs(s.value - n) < Math.abs(best.value - n) ? s : best), APPEAL_STOPS[2]).value;
}

// DB가 보내는 ISO 시각의 마이크로초까지 비교한다. Date.parse는 밀리초 아래를 버린다.
function olderOutputVersion(incoming: string, latest: string) {
  const delta = Date.parse(incoming) - Date.parse(latest);
  if (delta !== 0) return delta < 0;
  const fraction = (value: string) => (value.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0');
  return fraction(incoming) < fraction(latest);
}

// 창에서 고친 경험(override)과 목록의 것 가운데 더 새것. 목록이 뒤에 다시 받아져도 낡은 것을 붙들지 않아요
function newerSource<T extends { updated_at: string }>(listed: T, override: T | undefined): T {
  return override && olderOutputVersion(listed.updated_at, override.updated_at) ? override : listed;
}

export { newerSource, splitCoverSentences, normalizeAppealLevel, olderOutputVersion };
