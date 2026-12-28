// 이 창에서 이미 읽을 수 있는 원문과 현재 문항만 쓴다. 대화와 저장 요청에는 합치지 않는다.
import type { ApplicationLevel } from '../../types';
import type { ReferenceCheck } from '../write/pendingDraft';

// 모범 답변을 점수로 삼지 않는다. 읽는 동안 확인할 한 가지 질문만 고른다.
// SK Careers Journal의 채용 인터뷰를 바탕으로 만든 자체 점검 문장이다.
export function readingQuestion(level:ApplicationLevel | undefined, opening:boolean, signals:readonly string[] = []) {
  const asks = new Set(signals);
  if (asks.has('지원동기') && asks.has('입사 후 계획')) {
    return opening ? '첫 두 문장에서 이 일을 고른 이유가 보이나요?' : '지원한 이유와 입사 후 해 볼 일을 모두 적었나요?';
  }
  if (!opening && asks.size > 1) return '문항에서 물은 내용에 하나씩 답했나요?';
  if (asks.has('실패·약점')) return opening ? '무엇이 뜻대로 되지 않았는지 보이나요?' : '그 뒤 직접 해 본 일과 아직 남은 일이 구분되나요?';
  if (asks.has('협업·갈등')) return opening ? '함께한 일에서 내 역할이 처음부터 보이나요?' : '내가 한 일과 팀이 결정한 일이 구분되나요?';
  if (asks.has('직무전환')) return opening ? '일을 바꾸려는 이유가 보이나요?' : '이전 경험을 새 직무에 어떻게 쓸지 알 수 있나요?';
  if (asks.has('지원동기')) return opening ? '이곳에 지원한 이유가 처음부터 보이나요?' : '내 경험이 이곳에 지원한 이유로 이어지나요?';
  if (asks.has('입사 후 계획')) return opening ? '입사 후 가장 먼저 해 보고 싶은 일이 보이나요?' : '이미 해 본 일과 앞으로 할 일이 구분되나요?';
  if (opening) {
    if (level === 'entry') return '첫 두 문장에서 내가 직접 한 일이 보이나요?';
    if (level === 'experienced') return '첫 두 문장에서 내가 맡은 범위가 보이나요?';
    return '두 글은 무엇부터 이야기하나요?';
  }
  if (level === 'entry') return '문항이 묻는 내용을 내 경험으로 답했나요?';
  if (level === 'experienced') return '내가 한 일과 팀의 성과가 구분되나요?';
  return '내 경험이 읽히는 순서와 문장 길이를 살펴보세요.';
}

export interface MyPage {
  name: string; text: string; notice?: string; paragraphEnds?: number[];
  comparison?: { choice: string; lines: ReferenceCheck['lines'] };
}

/** 합격 글 문단마다의 질문과 푸는 방법. index 는 원문 문단의 순번(1부터)이다. */
export interface ReferenceArgument { index: number; task: string; move: string; bridge: string; whole_question?: true }

export interface ParagraphGuide {
  /** 짝지은 두 문단에는 글자까지 같은 질문을 넣는다 */
  question?: string;
  questionLabel?: string;
  facts: { label: string; text: string }[];
  caution?: string;
  /** 예전 점검의 기록. 초안을 쓸 때 쓴 질문이라고 말하지 않는다 */
  history?: { summary: string; lines: string[] };
}

const words = (value: unknown) => typeof value === 'string' ? value.trim() : '';
const sameWords = (a: string, b: string) => {
  const plain = (v: string) => v.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  return plain(a) === plain(b);
};

/**
 * 서버가 문단마다 다 적어 준 말투 차이(reference_tone.differences)를 문장마다 한 줄로 모은다.
 * 받는 말은 "N번째 문장 <합격 글의 말투>" 또는 "<합격 글> 대신 <초안>"이다. 모르는 모양은 받은 글자 그대로 둔다.
 * 문장 순번은 서버가 읽은 그 문단 안의 순번이라 화면의 문장 칠하기와 잇지 않는다.
 */
export function toneGaps(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const rows: { where: string; swaps: string[]; cues: string[] }[] = [];
  for (const value of raw) {
    const item = words(value);
    if (!item) continue;
    const at = /^(\d+번째 문장)\s+(\S.*)$/.exec(item);
    const said = at ? at[2] : item;
    const swap = said.split(' 대신 ').map(part => part.trim());
    const swapped = swap.length === 2 && !!swap[0] && !!swap[1];
    if (!at && !swapped) {
      rows.push({ where: '', swaps: [], cues: [item] });
      continue;
    }
    const where = at ? at[1] : '문단 전체';
    let row = rows.find(r => r.where === where);
    if (!row) rows.push(row = { where, swaps: [], cues: [] });
    if (swapped) row.swaps.push(`합격 글은 ${swap[0]}, 초안은 ${swap[1]}`);
    else row.cues.push(said);
  }
  return rows.map(row => !row.where ? row.cues[0]
    : row.where + ' · ' + [...row.swaps, ...(row.cues.length ? ['합격 글은 ' + row.cues.join(', ')] : [])].join(' · '));
}

/**
 * 두 글의 문단을 짝짓고, 짝마다 읽는 기준이 될 질문을 하나만 정한다.
 * lines 는 지금 고른 합격 글과 견준 기록이 맞을 때만 받는다(myPages). 순번이 어긋나면 짝도 질문도 만들지 않는다.
 */
export function pairGuides({ refCount, mineCount, lines, sequence, argument, mainQuestion }: {
  refCount: number; mineCount: number;
  mainQuestion?: string;
  lines?: ReferenceCheck['lines'];
  sequence?: readonly { intent?: { question?: string }; tone?: string }[];
  argument?: readonly ReferenceArgument[];
}) {
  // 분석한 문단 수와 화면의 문단 수가 다르면 몇 번째 문단의 질문인지 알 수 없다.
  const aligned = !sequence?.length || sequence.length === refCount;
  const rows = Array.from({ length: mineCount }, (_, i) => lines?.find(row => row.index === i + 1));
  const matched = aligned && !!lines && mineCount > 0 && lines.length === mineCount && rows.every(Boolean)
    && rows.some(row => row!.reference_index != null);
  const toRef = rows.map((row, i) => {
    const at = matched ? row!.reference_index : i + 1;
    return Number.isInteger(at) && at! >= 1 && at! <= refCount ? at! - 1 : -1;
  });
  const ref: (ParagraphGuide | undefined)[] = Array.from({ length: refCount }, () => undefined);
  const mine: (ParagraphGuide | undefined)[] = rows.map(() => undefined);

  for (let r = 0; r < refCount; r += 1) {
    const at = matched ? toRef.flatMap((to, i) => to === r ? [i] : []) : [];
    const own = aligned ? argument?.find(item => item.index === r + 1) : undefined;
    const asked = at.map(i => words(rows[i]!.shared_question));
    // 같은 합격 글 문단에 서로 다른 질문이 오면 어느 쪽도 함께 답한 질문이라고 하지 않는다.
    const shared = asked[0] && asked.every(q => q === asked[0]) ? asked[0] : '';
    const whole = !shared && own?.whole_question === true && !!words(mainQuestion);
    const question = whole ? words(mainQuestion)
      : shared || words(own?.task) || (aligned ? words(sequence?.[r]?.intent?.question) : '');
    const drift = at.some(i => rows[i]!.question_drift === true);
    const rowMove = at.map(i => words(rows[i]!.move)).find(Boolean) || '';
    const move = words(own?.move) || rowMove;
    const bridge = words(own?.bridge) || at.map(i => words(rows[i]!.bridge)).find(Boolean) || '';
    const tone = (aligned && words(sequence?.[r]?.tone)) || at.map(i => words(rows[i]!.tone)).find(Boolean);
    const facts = [
      ...(move ? [{ label: '푸는 방법', text: move }] : []),
      ...(bridge ? [{ label: '문단 연결', text: bridge }] : []),
      ...(tone ? [{ label: '말투', text: tone }] : []),
    ];
    if (question || facts.length) ref[r] = {
      ...(question && { question, questionLabel: whole ? '전체 문항으로 읽기' : shared && !drift ? '함께 답할 질문' : '이 문단의 질문' }), facts,
    };

    for (const i of at) {
      const row = rows[i]!;
      const unsure = row.question_drift === true;
      const basis = words(row.observed_basis), intent = words(row.observed_intent), used = words(row.move);
      // 짝을 확인한 문단에만 붙인다. 차이가 비어 있어도 말투가 같다고 적지 않는다(견주지 못한 문단도 비어서 온다).
      const tones = toneGaps(row.tone_differences);
      // '다른 점'에 오는 말투 요약은 문단마다 앞의 세 곳에서 끊긴다. 다 받았으면 아래 줄에 모두 보이고 요약은 되풀이하지 않는다.
      const gaps = (Array.isArray(row.differences) ? row.differences.map(words).filter(Boolean) : [])
        .filter(gap => !(tones.length && gap.startsWith('말투(합격 글의 ')));
      const guide: ParagraphGuide = {
        ...(question && { question, questionLabel: whole ? '전체 문항으로 읽기' : unsure ? '답을 확인할 질문' : shared ? '함께 답할 질문' : '같은 질문으로 읽어 보기' }),
        facts: [
          ...(basis ? [{ label: unsure || row.transfer ? '초안과 겹친 곳' : '내 근거', text: basis }] : []),
          ...(used ? [{ label: '쓰려던 방법', text: used }] : []),
          ...(intent && (unsure || !shared) ? [{ label: '초안에서 읽힌 내용', text: intent }] : []),
          ...(words(row.observed_tone) ? [{ label: '말투', text: words(row.observed_tone) }] : []),
          ...(tones.length ? [{ label: '말투 차이', text: tones.join('\n') }] : []),
          ...(gaps.length ? [{ label: '다른 점', text: gaps.join(', ') }] : []),
        ],
      };
      if (unsure) guide.caution = '이 질문에 실제로 답하는 근거가 초안에 있는지 확인해 주세요.';
      else if (shared && row.transfer) guide.caution = '내 경험이 이 질문에 답하는 근거가 되는지 확인해 주세요.';
      else if (shared && !basis && words(row.basis)) guide.caution = '이 질문을 뒷받침하는 내 경험의 자리를 찾지 못했어요. 직접 확인해 주세요.';
      const aim = words(row.ai_aim), aiQuestion = words(row.ai_question);
      if (!shared && (aim || aiQuestion)) {
        const kept = [aim, aiQuestion].filter(Boolean);
        const conflict = kept.some(q => !sameWords(q, question || kept[0]));
        guide.history = {
          summary: conflict ? '예전 점검 기록 · 질문이 서로 달라요' : '예전 점검 기록',
          lines: [
            ...(aim ? ['합격 글에서 읽은 질문 · ' + aim] : []),
            ...(aiQuestion ? ['초안 쪽에 남은 질문 · ' + aiQuestion] : []),
            '초안이 이 질문으로 쓰였는지는 확인할 수 없어요.',
          ],
        };
      }
      if (guide.question || guide.facts.length || guide.caution || guide.history) mine[i] = guide;
    }
  }
  if (matched) toRef.forEach((to, i) => {
    if (to < 0) mine[i] = { facts: [], caution: '합격 글에 짝이 되는 문단이 없어요.' };
  });
  return { matched, toRef, ref, mine };
}

/**
 * 원고를 고친 상태이거나 예전 판이면 서버에서 판독하지 않은 경계임을 감안해 줄 단위로 읽는다.
 * 줄 안의 띄어쓰기(들여쓰기, 이어 친 빈칸, 줄표 뒤의 띄움)는 글자 그대로 둔다. 보이지 않는 줄 끝 공백과 앞뒤의 빈 줄만 떼고,
 * 줄 번호는 서버(reference_style.reading_ends)처럼 글이 시작하는 줄부터 센다. 글자나 숫자가 없는 줄(구분선)은 문단으로 세지 않는다.
 */
export function comparisonParagraphs(text: string, ends?: readonly number[]): string[] {
  const all = text.replace(/\u2029/g, '\n\n').split(/\r\n|[\r\n\v\f\u001c-\u001e\u0085\u2028]/u).map(line => line.trimEnd());
  const first = all.findIndex(Boolean);
  let last = all.length;
  while (last > 0 && !all[last - 1]) last -= 1;
  const lines = first < 0 ? [] : all.slice(first, last);
  const hasWords = (line: string) => /[\p{L}\p{N}]/u.test(line);
  if (!ends?.length || ends.some((end, i) =>
    !Number.isInteger(end) || end <= (ends[i - 1] || 0) || end > lines.length
  ) || lines.slice(ends[ends.length - 1]).some(hasWords)) return lines.filter(hasWords);
  return ends.map((end, i) => lines.slice(ends[i - 1] || 0, end).filter(hasWords).join('\n')).filter(Boolean);
}

export function draftNotice(choice?: string, opening?: string, report?: ReferenceCheck): string {
  if (!choice) return '';
  if (!report) return '이 초안에는 합격 글과 전개를 비교한 기록이 없어요.';
  if (!report.reference_version) return '어떤 합격 글과 비교한 초안인지 확인할 수 없어요.';
  if (report.reference_version !== choice.split('@')[1]) return '이 초안은 다른 합격 글을 기준으로 썼어요.';
  if ((opening || '') !== (report.opening || '')) return '초안을 쓴 뒤 첫머리 설정이 바뀌었어요.';
  return '';
}

export function myPages(
  current: string,
  draft?: { text: string; noPlace?: boolean; referenceCheck?: ReferenceCheck } | null,
  alternative?: { a?: string; b?: string; aCheck?: ReferenceCheck; bCheck?: ReferenceCheck; editingSide?: 'a' | 'b' | null } | null,
  editing = false,
  choice?: string,
  opening?: string,
): MyPage[] {
  const pages: MyPage[] = [];
  const add = (name: string, text?: string, report?: ReferenceCheck, changed = false) => {
    if (typeof text !== 'string' || !text.trim()) return;
    const page: MyPage = { name, text };
    pages.push(page);
    if (changed) return;
    const notice = draftNotice(choice, opening, report);
    if (notice) page.notice = notice;
    if (!notice && choice && report?.lines?.length && report.actual === report.planned && report.lines.length === report.actual) {
      page.comparison = { choice, lines: report.lines };
    }
    if (report?.paragraph_ends) page.paragraphEnds = report.paragraph_ends;
  };
  if (draft && !draft.noPlace) {
    add(editing ? '고치는 중인 AI 초안' : 'AI 초안', draft.text, draft.referenceCheck, editing);
  } else if (alternative) {
    add('AI 초안 A', alternative.a, alternative.aCheck, alternative.editingSide === 'a');
    add('AI 초안 B', alternative.b, alternative.bCheck, alternative.editingSide === 'b');
  }
  if (pages.length === 0) add('내 글', current, undefined, true);
  return pages;
}

// 본문과 문장 길이 표시가 같은 곳에서 끊기게 한다. 별도 소제목과 빈 줄은 세지 않는다.
// 마침표 뒤를 먼저 소비하고 경계를 검사해 긴 기호열도 한 번만 훑는다.
export type Beat = { from: number; end: number; length: number };

export function sentenceBeats(text: string, limit = 12): Beat[] {
  const found: Beat[] = [];
  const title = text.match(/^\s*(?:\[[^\]\r\n]{1,110}\]|【[^\r\n】]{1,110}】|〈[^〉\r\n]{1,110}〉|#{1,3}[ \t]+[^\r\n]+)[ \t]*\r?\n/);
  const parts = /[.!?…。！？]+[”’」』"')\]]*|[\r\n]+/gu;
  let start = title?.[0].length ?? 0;
  parts.lastIndex = start;
  const collect = (end:number) => {
    const raw = text.slice(start,end);
    const clean = raw.trim();
    if (/[\p{L}\p{N}]/u.test(clean)) {
      const from = start + raw.length - raw.trimStart().length;
      found.push({from, end:from + clean.length, length:Array.from(clean.replace(/\s/gu,'')).length});
    }
    start = end;
  };
  for (let m; found.length < limit && (m = parts.exec(text)); ) {
    const end = parts.lastIndex;
    if (m[0][0] !== '\r' && m[0][0] !== '\n' && end < text.length && !/\s/u.test(text[end])) continue;
    collect(end);
  }
  if (start < text.length && found.length < limit) collect(text.length);
  return found;
}

export function firstLines(text: string) {
  const opening = sentenceBeats(text, 2);
  return opening.length === 2 ? text.slice(0, opening[1].end) : text;
}

/**
 * 검색어가 든 곳을 원문에서 잘라 글자 그대로 돌려준다. 이어 붙이면 원문과 같다.
 * 검색어 낱말 사이의 띄어쓰기는 서버 검색(reference_catalog 의 spaced_phrase)처럼 이어 친 빈칸 · 탭 · 전각 빈칸과도 맞춘다.
 * 본문의 빈칸을 줄이지 않고 보이므로, 한 칸으로만 찾으면 서버가 찾은 대목에 표시가 붙지 않는다. 대소문자는 가리지 않는다.
 */
export function termMarks(text: string, term: string): { text: string; hit: boolean }[] {
  if (!text) return [];
  const parts = term.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return [{ text, hit: false }];
  const find = new RegExp(parts.map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('[ \\t\\u00a0\\u3000]+'), 'giu');
  const out: { text: string; hit: boolean }[] = [];
  let at = 0;
  for (let hit = find.exec(text); hit; hit = find.exec(text)) {
    if (hit.index > at) out.push({ text: text.slice(at, hit.index), hit: false });
    out.push({ text: hit[0], hit: true });
    at = find.lastIndex;
  }
  if (at < text.length) out.push({ text: text.slice(at), hit: false });
  return out;
}
