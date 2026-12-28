// 이력서·포트폴리오 미리보기의 공용 모양. 가상 예시와 수집 레퍼런스를 같은 틀로 옮긴다.
// 글은 받은 그대로 두고 배치만 다시 그린다. 없는 칸, 이름, 숫자를 만들지 않는다.
import type { DocBlueprint, DocRefKind, DocReferenceItem, DocReferenceSection } from './docReferenceApi';

export type PreviewOrigin = 'sample' | 'reference';
/** sections: 자료가 나눈 칸 그대로 · lines: 줄바꿈으로 나눈 배치 · skeleton: 글 없이 순서만 */
export type PreviewLayout = 'sections' | 'lines' | 'skeleton';

/** 칸 안의 한 줄. 문단 · 불릿 · 번호 목록이 원래 놓인 차례 그대로 이어진다. */
export interface PreviewLine {
  kind: 'para' | 'bullet' | 'number';
  text: string;
  /** 번호 목록의 원래 번호 표시(1. · 2) · ①). */
  marker?: string;
  caption?: boolean;
}

export interface PreviewBlock {
  /** 원문에 적힌 제목만 넣는다. */
  heading: string;
  /** 자료가 붙인 분류(슬롯)나 설계도의 이름. 원문 제목이 아니므로 따로 보인다. */
  label: string;
  /** 자료에 적힌 원본 장 번호. 없으면 0. */
  no: number;
  lines: PreviewLine[];
}

export interface PreviewFact { label: string; value: string; note?: string }

export interface PreviewDoc {
  kind: DocRefKind;
  origin: PreviewOrigin;
  title: string;
  /** 제목 줄의 역할 이름(가상 예시에서 줄마다 순서 이름이 있을 때만). */
  titleLabel: string;
  /** 가상 예시의 소재 이름처럼 제목 위에 놓는 짧은 말. */
  kicker: string;
  summary: string;
  facts: PreviewFact[];
  /** 섹션 순서(이력서) · 전체 흐름(포트폴리오). */
  order: string[];
  /** 포트폴리오 프로젝트 한 건의 전개. */
  projectOrder: string[];
  /** 항목 하나를 펼치는 차례. */
  steps: string[];
  blocks: PreviewBlock[];
  layout: PreviewLayout;
  /** 자료가 장 번호를 준 칸이 있으면 장, 없으면 읽기 좋게 나눈 부분이다. */
  paged: boolean;
  /** 설계도가 추정한 원본 장 수. 모르면 0. */
  estimate: number;
}

/** 처음에 펼쳐 두는 양. 넘는 칸과 줄은 숨기지 않고 '더 보기'로 모두 펼친다. */
export const SHOW_BLOCKS = 80;
export const SHOW_LINES = 60;

export const cleanText = (value: unknown): string =>
  typeof value === 'string' ? value.replace(/\r\n?/g, '\n').replace(/[\u200b\ufeff]/g, '').trim() : '';

const oneLine = (value: unknown) => cleanText(value).replace(/\s+/g, ' ');

export const textList = (value: unknown, limit = Infinity): string[] =>
  Array.isArray(value) ? value.map(oneLine).filter(Boolean).slice(0, limit) : [];

const positive = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : 0);
const short = (value: number) => String(Math.round(value * 10) / 10);

const BULLET = /^\s*(?:[-–—•·∙◦▪▫■□●○*+]|\d{1,3}[.)]|[①-⑳])\s+/;
const GLYPH = /^\s*[-–—•·∙◦▪▫■□●○*+]\s+/;
const NUMBER = /^\s*(\d{1,3}[.)]|[①-⑳])\s+/;
const HEADING_MARK = /^\s*(?:#{1,4}\s+(.+?)\s*#*\s*$|\[([^\]]{1,40})\]\s*$|【([^】]{1,40})】\s*$|[■□◆◇▶▷]\s*(.{1,40})$)/;
const END_PUNCT = /[.!?。,;:…)\]다요음함됨임]$/;

/** 자료가 준 숫자만 보인다. 0이나 숫자가 아닌 값은 칸째 뺀다. */
export function blueprintFacts(kind: DocRefKind, bp?: Partial<DocBlueprint> | null): PreviewFact[] {
  if (!bp || typeof bp !== 'object') return [];
  const chars = positive(bp.avg_bullet_chars);
  const note = chars ? `항목당 평균 ${Math.round(chars)}자` : '';
  const perItem = positive(bp.avg_bullets_per_item);
  const perSlide = positive(bp.avg_bullets_per_slide);
  const slides = positive(bp.slide_count_est);
  const rows: PreviewFact[] = kind === 'resume' ? [
    { label: '분량', value: oneLine(bp.page_estimate).replace(/(\d)\s*p$/i, '$1쪽') },
    { label: '경험 하나에', value: perItem ? `평균 ${short(perItem)}개 항목` : '', note },
    { label: '성과 배치', value: oneLine(bp.impact_style_label) },
    { label: '기술 표기', value: oneLine(bp.skill_format_label) },
  ] : [
    { label: '추정 장수', value: slides ? `약 ${Math.round(slides)}장` : '' },
    { label: '텍스트 밀도', value: oneLine(bp.density_label) },
    { label: '한 장에', value: perSlide ? `평균 ${short(perSlide)}개 항목` : '', note },
  ];
  return rows.filter((row) => row.value).map((row) => (row.note ? row : { label: row.label, value: row.value }));
}

/** 한 줄을 문단 · 불릿 · 번호 목록으로 읽는다. 글자는 그대로 두고 앞의 표시만 뗀다. */
export function parseLine(raw: string, fallback: PreviewLine['kind'] = 'para'): PreviewLine | null {
  const line = raw.replace(/[ \t]+/g, ' ').trim();
  if (!line) return null;
  const num = line.match(NUMBER);
  if (num) return { kind: 'number', marker: num[1], text: line.slice(num[0].length).trim() || line };
  if (GLYPH.test(line)) return { kind: 'bullet', text: line.replace(GLYPH, '').trim() || line };
  return { kind: fallback, text: line };
}

/** 한 덩어리 글을 줄로 나눈다. 문단과 목록이 섞여 있어도 차례를 바꾸지 않는다. */
export function parseLines(text: unknown): PreviewLine[] {
  return cleanText(text).split('\n').map((raw) => parseLine(raw)).filter((x): x is PreviewLine => x !== null);
}

/** 끝 구분선이 없는 추출문도 있다. 경력·기간처럼 본문 중간에만 |가 있는 줄은 건드리지 않는다. */
export function tableCells(line: PreviewLine): string[] | null {
  if (line.kind !== 'para' || !line.text.startsWith('|') || line.text.includes('\\|')) return null;
  const cells = line.text.slice(1).replace(/\|$/, '').split('|').map((s) => s.trim());
  return cells.length >= 2 && cells.length <= 12 && cells.some(Boolean) ? cells : null;
}

const squash = (value: string) => value.replace(/\s+/g, '').toLowerCase();

/** 본문 글과 불릿 칸이 같은 글을 두 번 담은 곳을 한 번만 남긴다. 같은 글자일 때만 뺀다. */
export function mergeSectionLines(text: unknown, bullets: unknown): PreviewLine[] {
  const own = parseLines(text);
  const listed = textList(bullets).map((x) => parseLine(x, 'bullet')).filter((x): x is PreviewLine => x !== null);
  if (!listed.length) return own;
  const joined = squash(listed.map((x) => x.text).join(''));
  // 본문이 불릿을 이어 붙인 것이면 불릿만 둔다.
  if (own.length && squash(own.map((x) => x.text).join('')) === joined) return listed;
  const seen = new Set(own.map((x) => squash(x.text)));
  return [...own, ...listed.filter((x) => !seen.has(squash(x.text)))];
}

function headingOf(line: string, next: string | undefined): string {
  const mark = line.match(HEADING_MARK);
  if (mark) return (mark[1] || mark[2] || mark[3] || mark[4] || '').trim();
  // 짧고 끝맺지 않은 줄 다음에 불릿이 오면 제목으로 읽는다.
  if (next && BULLET.test(next) && !BULLET.test(line) && [...line].length <= 24 && !END_PUNCT.test(line)) return line;
  return '';
}

const block = (over: Partial<PreviewBlock>, no = 0): PreviewBlock => ({
  heading: '', label: '', no, lines: [], ...over,
});

/** 칸이 없는 본문을 줄바꿈과 제목 표시로 나눈다. 제목 표시가 없으면 한 덩어리로 둔다. */
export function blocksFromBody(body: unknown): PreviewBlock[] {
  const lines = cleanText(body).split('\n').map((l) => l.replace(/[ \t]+/g, ' ').trim()).filter(Boolean);
  const out: PreviewBlock[] = [];
  let cur: PreviewBlock | null = null;
  lines.forEach((line, i) => {
    const heading = headingOf(line, lines[i + 1]);
    if (heading) {
      cur = block({ heading });
      out.push(cur);
      return;
    }
    if (!cur) { cur = block({}); out.push(cur); }
    const parsed = parseLine(line);
    if (parsed) cur.lines.push(parsed);
  });
  return out.filter((b) => b.heading || b.lines.length);
}

function blocksFromSections(sections: unknown): PreviewBlock[] {
  if (!Array.isArray(sections)) return [];
  const out: PreviewBlock[] = [];
  for (const raw of sections as DocReferenceSection[]) {
    if (!raw || typeof raw !== 'object') continue;
    const heading = oneLine(raw.heading);
    const slot = oneLine(raw.slot);
    const lines = mergeSectionLines(raw.text, raw.bullets);
    if (!heading && !slot && !lines.length) continue;
    const slideNo = typeof raw.slide_no === 'number' && Number.isInteger(raw.slide_no) && raw.slide_no > 0 ? raw.slide_no : 0;
    out.push(block({
      // 슬롯은 자료가 붙인 분류라 원문 제목처럼 보이지 않게 따로 둔다. 같은 말이면 한 번만 쓴다.
      heading,
      // 수집기가 분류 코드 자체를 슬롯으로 돌려줬을 때 제목 옆에 내부 이름을 반복하지 않는다.
      label: slot !== heading && !(heading && slot === raw.kind && /^[a-z][a-z0-9_]*$/.test(slot)) ? slot : '',
      lines,
    }, slideNo));
  }
  return out;
}

const orderOf = (kind: DocRefKind, bp?: Partial<DocBlueprint> | null) =>
  textList(kind === 'resume' ? bp?.section_order : bp?.flow_slots, 24);

/** 수집 레퍼런스(목록 항목이나 펼친 글). 본문이 오기 전에는 설계도로 뼈대만 그린다. */
export function referenceDoc(item: DocReferenceItem & { sections?: unknown; body?: unknown }): PreviewDoc {
  const kind: DocRefKind = item.kind === 'portfolio' ? 'portfolio' : 'resume';
  const bp = item.blueprint && typeof item.blueprint === 'object' ? item.blueprint : null;
  const order = orderOf(kind, bp);
  let blocks = blocksFromSections(item.sections);
  let layout: PreviewLayout = 'sections';
  if (!blocks.length) {
    blocks = blocksFromBody(item.body);
    layout = 'lines';
  }
  if (!blocks.length) {
    layout = 'skeleton';
    // 설계도의 이름은 원문 제목이 아니므로 분류 이름으로만 보인다.
    blocks = order.map((name) => block({ label: name }));
  }
  const estimate = kind === 'portfolio' ? Math.round(positive(bp?.slide_count_est)) : 0;
  return {
    kind,
    origin: 'reference',
    // 제목은 읽는 화면 머리에 이미 있어 미리보기 안에서 되풀이하지 않는다.
    title: '',
    titleLabel: '',
    kicker: '',
    summary: oneLine(bp?.summary_line),
    facts: blueprintFacts(kind, bp),
    order,
    projectOrder: kind === 'portfolio' ? textList(bp?.project_slots, 16) : [],
    steps: textList(bp?.steps, 12),
    blocks,
    layout,
    paged: layout === 'sections' && blocks.some((b) => b.no > 0),
    estimate,
  };
}

const CAPTION = /^(캡션|그림|도표|표\s*\d|\[그림|\[표)/;

/** 가상 예시 한 벌. 첫 줄은 제목, 나머지는 받은 차례대로 둔다. 순서 이름은 줄에 짝짓지 않고 따로 보인다. */
export function sampleDoc(input: {
  kind: DocRefKind; name: string; steps: readonly string[]; lines: readonly string[]; kicker?: string; hint?: string;
}): PreviewDoc {
  const kind: DocRefKind = input.kind === 'portfolio' ? 'portfolio' : 'resume';
  const lines = textList(input.lines as unknown[]);
  const steps = textList(input.steps as unknown[], 12);
  const [title = '', ...rest] = lines;
  const blocks = kind === 'resume'
    // 이력서는 경험 한 건: 제목 줄 아래에 나머지 줄을 불릿으로 둔다.
    ? (lines.length ? [block({ heading: title, lines: rest.map((text) => ({ kind: 'bullet' as const, text })) })] : [])
    : rest.map((text, i) => block({
      lines: [{ kind: 'para', text, caption: rest.length >= 2 && i === rest.length - 1 && CAPTION.test(text) }],
    }));
  return {
    kind,
    origin: 'sample',
    title: kind === 'portfolio' ? title : '',
    titleLabel: '',
    kicker: oneLine(input.kicker),
    summary: oneLine(input.hint),
    facts: [],
    order: [],
    projectOrder: [],
    steps,
    blocks,
    layout: lines.length ? 'sections' : 'skeleton',
    paged: false,
    estimate: 0,
  };
}

/* ---------- 줄 안의 조각: 숫자 · 날짜, 링크, 그림 표시 ---------- */

export type InlinePart =
  | { t: 'text'; v: string }
  | { t: 'fact'; v: string }
  | { t: 'link'; v: string }
  | { t: 'figure'; v: string };

const INLINE = /!\[([^\]\n]{0,80})\]\(([^)\s]{1,400})\)|\[([^\]\n]{1,80})\]\(((?:https?:\/\/|www\.)[^)\s]{1,400})\)|((?:https?:\/\/|www\.)[^\s<>()[\]{}"'`]{2,400})/gi;
const FACT = /\d{4}\s?[.\-/년]\s?\d{1,2}(?:\s?[.\-/월]\s?\d{1,2})?\s?[.일]?(?:\s?[~–-]\s?(?:\d{4}\s?[.\-/년]\s?)?\d{1,2}(?:\s?[.\-/월]\s?\d{1,2})?\s?[.일]?|\s?[~–-]\s?(?:현재|재직\s?중))?|\d[\d,]*(?:\.\d+)?\s?(?:%p?|퍼센트|배|건|명|개월|개|만\s?원|억\s?원|천\s?원|원|억|만|초|분|시간|일|주|년|회|위|점|장|쪽|줄|자)|\d[\d,]*(?:\.\d+)?\s?(?:ms|MB|GB|TB|KB|RPS|TPS|QPS|[KMx])(?![A-Za-z])/g;

/** 주소는 앞의 http(s):// 를 떼고 글자로만 보인다. 누를 수 없다. */
export function linkText(url: string): string {
  return url.replace(/^https?:\/\//i, '').replace(/^www\./i, 'www.').replace(/[.,;:!?]+$/, '');
}

function facts(text: string): InlinePart[] {
  const out: InlinePart[] = [];
  let at = 0;
  for (const m of text.matchAll(FACT)) {
    const start = m.index ?? 0;
    if (start > at) out.push({ t: 'text', v: text.slice(at, start) });
    // 날짜 뒤 공백은 강조 칸 바깥에 남겨 다음 단어에 붙지 않게 한다.
    const value = m[0].trimEnd();
    out.push({ t: 'fact', v: value });
    at = start + value.length;
  }
  if (at < text.length) out.push({ t: 'text', v: text.slice(at) });
  return out;
}

/** 한 줄을 조각으로 나눈다. 조각을 이어 붙이면 주소의 앞머리 말고는 원래 글과 같다. */
export function inlineParts(value: unknown): InlinePart[] {
  const text = typeof value === 'string' ? value : '';
  if (!text) return [];
  const out: InlinePart[] = [];
  let at = 0;
  for (const m of text.matchAll(INLINE)) {
    const start = m.index ?? 0;
    if (start > at) out.push(...facts(text.slice(at, start)));
    if (m[2] !== undefined) out.push({ t: 'figure', v: oneLine(m[1]) });
    else if (m[4] !== undefined) out.push({ t: 'text', v: m[3] }, { t: 'link', v: linkText(m[4]) });
    else {
      const raw = m[5];
      const trail = raw.match(/[.,;:!?]+$/)?.[0] || '';
      out.push({ t: 'link', v: linkText(raw) });
      if (trail) out.push({ t: 'text', v: trail });
    }
    at = start + m[0].length;
  }
  if (at < text.length) out.push(...facts(text.slice(at)));
  return out;
}

/** 차례에 쓰는 이름. 원문 제목이나 자료의 분류만 쓰고, 없으면 빈 말로 둔다(번호만 보인다). */
export function blockName(doc: PreviewDoc, b: PreviewBlock): string {
  return doc.kind === 'portfolio' ? b.label || b.heading : b.heading || b.label;
}

/** 장인지 부분인지. 자료가 장 번호를 준 때만 '장'이라 부른다. */
export const unitOf = (doc: PreviewDoc) => (doc.paged ? '장' : '부분');

/** 원본 추정 장 수와 여기서 읽는 칸 수가 다를 때 그 차이를 한 줄로 밝힌다. */
export function scopeNote(doc: PreviewDoc): string {
  const n = doc.blocks.length;
  if (doc.kind !== 'portfolio' || doc.origin !== 'reference' || doc.layout === 'skeleton' || !n) return '';
  if (doc.paged) {
    return doc.estimate && doc.estimate !== n
      ? `원본은 약 ${doc.estimate}장으로 추정돼요. 자료에 남은 ${n}장을 원본 장 번호와 함께 보여 줘요.` : '';
  }
  return doc.estimate
    ? `원본은 약 ${doc.estimate}장으로 추정되지만 장 구분이 없어, 글을 ${n}개 부분으로 나눠 보여 줘요.`
    : `원본의 장 구분이 없어 글을 ${n}개 부분으로 나눠 보여 줘요.`;
}

export const ORIGIN_LABEL: Record<PreviewOrigin, string> = {
  sample: '가상 예시',
  reference: '실제 레퍼런스',
};

/** 배치를 어떻게 그렸는지 한 줄로 알린다. */
export function layoutNote(doc: PreviewDoc): string {
  if (doc.origin === 'sample') return '같은 소재로 지은 연습 글이에요. 실제 제출본이 아니에요.';
  if (doc.layout === 'skeleton') return '본문이 없어 설계도의 순서만 그렸어요.';
  if (doc.layout === 'lines') return '개인정보를 가린 글을 줄바꿈에 따라 나눠 보여 줘요.';
  return '개인정보를 가린 글을 같은 서식에 맞춰 보여 줘요.';
}
