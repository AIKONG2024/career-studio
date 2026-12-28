/**
 * 서버(Python len())와 같은 유니코드 글자(코드포인트) 단위로 글자 수를 센다.
 * 이모지처럼 UTF-16 대리쌍(surrogate pair)을 쓰는 글자도 1자로 센다.
 */
export function countChars(text: string): number {
  return Array.from(text || '').length;
}

export function countCharsNoSpace(text: string): number {
  return Array.from((text || '').replace(/\s+/g, '')).length;
}

export type CoverCountRule = '공백 포함' | '공백 제외' | '바이트';

/** 저장된 값을 화면의 기준으로. 모르는 값은 '공백 포함'이다(서버 charcount.py 와 같다). */
export function toCountRule(rule: unknown): CoverCountRule {
  return rule === '공백 제외' || rule === '바이트' ? rule : '공백 포함';
}

/** 서버 charcount.count 와 같은 규칙. 바이트는 한글 2, 영문과 숫자 1, 줄바꿈 1(지원 사이트마다 달라 어림). */
export function countByRule(text: string, rule: string): number {
  const t = (text || '').replace(/\r\n/g, '\n');
  if (rule === '바이트') return Array.from(t).reduce((n, ch) => n + (ch.codePointAt(0)! < 128 ? 1 : 2), 0);
  if (rule === '공백 제외') return countCharsNoSpace(t);
  return countChars(t);
}

export function countUnit(rule: string): string {
  return rule === '바이트' ? '바이트' : '자';
}

// questions.py와 같은 숫자, 단위, 범위 규칙으로 공고 원문의 조건만 읽는다.
const amountNumber = String.raw`[+\-]?[0-9]+(?:[,.][0-9]+|[ \t]+[0-9]+)*`;
const amountUnit = String.raw`(?:bytes?(?![A-Za-z0-9_])|(?:바이트|글?자)(?:(?![가-힣])|(?=이내|이하|이상|초과|내외|내로|안팎|까지|제한|미만|정도|가량|전후|쯤|로|씩|내(?![가-힣]))))`;
const amount = new RegExp(
  String.raw`(?<![A-Za-z0-9.,+\-])(?:(${amountNumber})[ \t]*(${amountUnit})?[ \t]*[~〜∼–—-][ \t]*)?(${amountNumber})[ \t]*(${amountUnit})`,
  'gi',
);
const prefixBound = /(최소|최대)\s*(?:글자\s*수|분량)?\s*:?\s*$/;
const lengthLabel = /(?:글자\s*수|자수|분량)(?:\s*(?:제한|기준))?\s*[:=]\s*$/;
const contextLabel = /(?:글자\s*수|자수|분량|기준)\s*[:=]?\s*$/;
const suffixBound = /^\s*(이상|초과|미만|이하|이내|까지|내로|내외|안팎|정도|가량|전후|쯤|씩|내|(?:(?:으로|로)\s*)?제한)(?:으로|로|입니다|임)?(?![가-힣])/;
const advisoryBefore = /(?<![가-힣])(?:권장(?:합니다|함)?|추천|예시|참고|적정|대략|약|가급적|내외|안팎|정도)[\s:()\[\],]*$/;
const advisoryAfter = /^[\s()\[\],]*(?:으로|로|을|를)?\s*(?:작성을?\s*)?(?:권장|추천|참고용|적정)/;
const alternative = /또는|혹은|거나|[|/]/;
const alternativeAfter = /^[\s)\],;]*(?:또는|혹은|거나|[|/])[\s(\[]*(?:[0-9]|최소|최대|이상|이하|이내|미만|자유\s*분량)/;
const incompleteBound = /(?:[0-9]\s*(?:또는|혹은|[|/])|[~〜∼–—]\s*[~〜∼–—]?)\s*$/;
const spaceName = /(?:공백|띄어\s*쓰기)\s*(?:은|을|는)?\s*/;
const spaceRule = new RegExp(spaceName.source + /(미포함|제외(?:하고)?|빼고|없이|포함(?:하여|해서)?)(?![가-힣])/.source, 'g');
const spaceUnclear = new RegExp(
  spaceRule.source + /\s*(?:(?:또는|혹은|거나|[|/]|및)\s*(?:포함|제외|미포함)|여부|안\s*함)/.source
    + '|' + spaceName.source + /(?:포함\s*하지|기준\s*(?:미정|확인))/.source,
);
const limitWords = /글자\s*수|자수|분량|기준(?:으로)?|최대|최소|이내로?|이하|이상|초과|미만|내외|내로|안팎|정도|까지|제한|권장|추천|적정/g;
const limitPunctuation = /^[\s()\[\],.:;=※*→▶└·•]*$/;
const joinWord = /(?<![가-힣])(?:및|그리고)(?![가-힣])/g;
const scope = String.raw`(?:합(?:산(?:하여|한|해서?)?|계|쳐서?|해서?|하여|한)|총합|통틀어|전체(?:\s*(?:문항|항목|분량|글자\s*수))?|모든\s*문항|총|각(?:각|\s*(?:문항|항목))?|(?:문항|항목)(?:당|별))`;
const scopeBefore = new RegExp(String.raw`(?<![가-힣])${scope}[\s:()\[\],]*$`);
const scopeAfter = new RegExp(String.raw`^[\s()\[\],;]*${scope}(?![가-힣])`);
const otherAmount = new RegExp(
  String.raw`(?<![A-Za-z0-9])${amountNumber}[ \t]*(?:words?|tokens?|[KMG]i?B|B|단어|토큰|어절|문장|문단|페이지|줄|쪽|장|매)`
    + String.raw`(?:(?![A-Za-z가-힣])|(?=이내|이하|이상|내외|으로|로))`,
  'gi',
);
const unsupportedCount = /(?:줄\s*바꿈|문장\s*부호|탭)\s*(?:은|을|는)?\s*(?:포함|제외|미포함)/;
const unitless = new RegExp(
  String.raw`(?:최대|최소|글자\s*수|분량|자수)\s*[:=]?\s*${amountNumber}\s*(?:이내|이하|이상|미만|내외)?(?=\s*(?:[)\]]|$))`,
);
const byteCount = /\b(?:UTF[ ‐–-]?(?:8|16|32)|EUC[ ‐–-]?KR|CP949)\b|(?:한글|영문)\s*[0-9]+\s*(?:바이트|bytes?)/i;
const inlineMark = /(?:^|[ \t]|(?<=[)\]?]))(?:[0-9]{1,2}\s*[.)](?![0-9])|(?:Q\s*|문항\s*)[0-9]{1,2}(?=\s|[.:)])|\[[ \t]*[0-9]{1,2}[ \t]*\])/gi;
const note = /^(?:[※*→▶└]|\(.*\)$)/;
const promptEnd = /\?|(?:적어|써|설명해|작성해|기술해|서술해)\s*주세요[.!]|(?:기술|작성|서술)하시오[.!]/g;
const boundEnd = /^[ \t]*(?:$|[\n)\].!?;:]|(?:으로|로|를|을)?\s*(?:적어|써|작성해|기술해|서술해|입력해|제출해)\s*주세요|(?:작성|기술|서술|입력|제출)\s*(?:하세요|하시오|바랍니다|할\s*것|(?=[.)\]]|$)))/;

function readAmount(raw: string): number {
  return /^(?:[1-9][0-9]{0,14}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,4})$/.test(raw) ? Number(raw.replace(/,/g, '')) : 0;
}

function isLimitOnly(text: string): boolean {
  const rest = text.replace(amount, '').replace(spaceRule, '').replace(limitWords, '');
  return rest !== text && limitPunctuation.test(rest);
}

function isBareLimit(text: string, start: number, end: number): boolean {
  const lineStart = (start > 0 ? text.lastIndexOf('\n', start - 1) : -1) + 1;
  const nextLine = text.indexOf('\n', end);
  const lineEnd = nextLine === -1 ? text.length : nextLine;
  if (isLimitOnly(text.slice(lineStart, lineEnd))) return true;
  for (const [left, right] of [['(', ')'], ['[', ']']]) {
    const opening = start > 0 ? text.lastIndexOf(left, start - 1) : -1;
    const closing = text.indexOf(right, end);
    if (opening >= lineStart && closing >= 0 && closing < lineEnd && isLimitOnly(text.slice(opening, closing + 1))) return true;
  }
  return false;
}

function readSpaceRules(text: string, amounts: RegExpMatchArray[]): string[] {
  return [...text.matchAll(spaceRule)].filter(space => !amounts.length || amounts.some(match => {
    const start = Math.min(space.index! + space[0].length, match.index! + match[0].length);
    const end = Math.max(space.index!, match.index!);
    return limitPunctuation.test(text.slice(start, end).replace(limitWords, ''));
  })).map(match => match[1]);
}

function hasMultipleQuestions(text: string, checkLines: boolean): boolean {
  const lines = text.split('\n').map(line => line.trim()).filter(Boolean);
  let start = 0;
  let prompts = 0;
  for (const prompt of text.matchAll(promptEnd)) {
    if (!isLimitOnly(text.slice(start, prompt.index)) && ++prompts > 1) return true;
    start = prompt.index! + prompt[0].length;
  }
  for (const line of lines) {
    const marks = [...line.matchAll(inlineMark)];
    if (marks.length > 1 || (marks.length && !line.slice(0, marks[0].index).matchAll(amount).next().done)) return true;
  }
  if (!checkLines) return false;
  const content = lines.filter(line => !note.test(line) && !isLimitOnly(line.replace(promptEnd, '')));
  const startsWithMark = (line: string) => line.matchAll(inlineMark).next().value?.index === 0;
  return content.length > 1 && (content.length !== 2 || !startsWithMark(content[0]) || startsWithMark(content[1]));
}

function hasOtherLength(text: string): boolean {
  for (const match of text.matchAll(otherAmount)) {
    const index = match.index!;
    const before = text.slice(0, index);
    const after = text.slice(index + match[0].length);
    if (prefixBound.test(before) || lengthLabel.test(before) || suffixBound.test(after)
        || alternativeAfter.test(after) || /^\s*(?:으로|로)\s*(?:작성|기술|제한)/.test(after)
        || isBareLimit(before + '1자' + after, index, index + 2)) return true;
  }
  return false;
}

function postedBounds(question: string, checkLines: boolean): {
  minimum: number; maximum: number; rule: CoverCountRule; hasUnit: boolean; needsReview: boolean;
} {
  const text = question.replace(/[①-⑳]/g, ch => (ch.charCodeAt(0) - '①'.charCodeAt(0) + 1) + '.')
    .normalize('NFKC').replace(/−/g, '-').replace(/\r\n?|[\u0085\u2028\u2029]/g, '\n').replace(/[\x1c-\x1f\ufeff]/g, ' ');
  const amounts = [...text.matchAll(amount)];
  const spaces = readSpaceRules(text, amounts);
  const withSpace = spaces.some(word => word.startsWith('포함'));
  const withoutSpace = spaces.some(word => !word.startsWith('포함'));
  const rule: CoverCountRule = withoutSpace && !withSpace ? '공백 제외' : '공백 포함';
  const empty = { minimum: 0, maximum: 0, rule, hasUnit: false, needsReview: false };
  const ambiguous = { ...empty, needsReview: true };
  if (hasMultipleQuestions(text, checkLines) || hasOtherLength(text) || unitless.test(text) || (withoutSpace && withSpace)) {
    return ambiguous;
  }
  if (amounts.length && (unsupportedCount.test(text) || spaceUnclear.test(text))) return ambiguous;
  const lows: number[] = [];
  const highs: number[] = [];
  const units = new Set<string>();
  let previousEnd: number | undefined;
  for (const match of amounts) {
    const [whole, startText, startUnit, endText, endUnit] = match;
    const index = match.index!;
    const before = text.slice(0, index);
    const after = text.slice(index + whole.length);
    const prefix = before.match(prefixBound)?.[1];
    const suffix = after.match(suffixBound);
    const tag = suffix?.[1] ?? '';
    const between = previousEnd === undefined ? '' : text.slice(previousEnd, index);
    const end = readAmount(endText);
    const unit = endUnit.endsWith('자') ? 'chars' : 'bytes';
    const joinsBounds = ['이하', '이내', '미만'].includes(tag) && /^\s*(?:이상|초과)\s*[~〜∼–—-]\s*$/.test(between);
    const contextBefore = before.replace(spaceRule, '').replace(prefixBound, '').replace(contextLabel, '');
    const contextAfter = after.slice(suffix?.[0].length ?? 0);
    const bridge = between.replace(suffixBound, '').replace(prefixBound, '').replace(spaceRule, '').replace(joinWord, '');
    if (!end || alternative.test(between) || alternativeAfter.test(contextAfter)
        || (incompleteBound.test(before) && !joinsBounds)
        || (previousEnd !== undefined && !limitPunctuation.test(bridge) && !joinsBounds)
        || advisoryBefore.test(contextBefore) || advisoryAfter.test(contextAfter)
        || scopeBefore.test(contextBefore) || scopeAfter.test(contextAfter)
        || /[<>≤≥≦≧±]\s*$/.test(before) || /^\s*[<>≤≥≦≧±]/.test(contextAfter)) {
      return ambiguous;
    }
    const bare = isBareLimit(text, index, index + whole.length);
    if (!(prefix || tag || lengthLabel.test(before)) && (amounts.length !== 1 || !bare)) return ambiguous;
    if (match === amounts[amounts.length - 1] && !bare) {
      const tail = contextAfter.replace(spaceRule, '');
      if (!(limitPunctuation.test(tail) || boundEnd.test(tail))) return ambiguous;
    }
    previousEnd = index + whole.length;
    units.add(unit);
    if (startText !== undefined) {
      const start = readAmount(startText);
      if (!start || prefix || !['', '이내', '이하', '까지'].includes(tag) || (startUnit && startUnit.endsWith('자') !== (unit === 'chars'))) {
        return ambiguous;
      }
      lows.push(start);
      highs.push(end);
    } else {
      if (['내외', '안팎', '정도', '가량', '전후', '쯤', '씩'].includes(tag)) return ambiguous;
      const lower = tag === '이상' || tag === '초과';
      if (prefix && tag && (prefix === '최소') !== lower) return ambiguous;
      if (lower || prefix === '최소') {
        lows.push(end + (tag === '초과' ? 1 : 0));
      } else {
        highs.push(end - (tag === '미만' ? 1 : 0));
      }
    }
  }
  if (!units.size) return empty;
  if (units.size > 1 || lows.length > 1 || highs.length > 1) return ambiguous;
  const low = lows[0] ?? 0;
  const high = highs[0] ?? 0;
  const bytes = units.has('bytes');
  if ((highs.length && (!high || low > high)) || (bytes && (withoutSpace || byteCount.test(text)))) return ambiguous;
  return { minimum: low, maximum: high, rule: bytes ? '바이트' : rule, hasUnit: true, needsReview: false };
}

/** 한 문항에 명시된 상한과 세는 기준. 상한이 없거나 해석이 모호하면 0이다. */
export function postedLimitInfo(question: string): { maximum: number; rule: CoverCountRule; needsReview: boolean } {
  const { maximum, rule, needsReview } = postedBounds(question, true);
  return { maximum, rule, needsReview };
}

/** 편집기와 제출 전 점검에서 같은 문항을 같은 조건으로 읽는다. */
export function checkPostedLimits(question: string, limit: number, rule: string) {
  const bounds = postedBounds(question, true);
  const { minimum, maximum } = bounds;
  const applicable = bounds.hasUnit && !bounds.needsReview;
  const wrongRule = applicable && bounds.rule !== rule;
  const differs = applicable && (wrongRule || (maximum > 0 && maximum !== limit));
  const conflict = minimum > 0 && limit > 0 && minimum > limit && !maximum;
  return {
    minimum, maximum, rule: bounds.rule,
    // 하한만 있는 공고에서 이미 저장된 상한을 없애거나 단위를 바꿔 버리지 않는다.
    suggest: differs && (!!maximum || !limit),
    review: bounds.needsReview || conflict || (wrongRule && !maximum && limit > 0),
    auto: applicable && !limit && rule === '공백 포함' && (maximum > 0 || wrongRule),
  };
}

/** 공고 조건이 모호하거나 선택한 글자 수 기준과 다르면 원문 확인을 안내한다. */
export function postedMinimumInfo(question: string, rule: string): { minimum: number; needsReview: boolean } {
  const bounds = postedBounds(question, false);
  if (bounds.needsReview || (bounds.hasUnit && bounds.rule !== rule)) return { minimum: 0, needsReview: true };
  return { minimum: bounds.minimum, needsReview: false };
}

/** 공고에 명시된 최소만 돌려준다. 모호하거나 현재 기준과 다르면 0이다. */
export function postedMinimum(question: string, rule: string): number {
  return postedMinimumInfo(question, rule).minimum;
}

export interface CharLimitSummary {
  isOver: boolean;
  overBy: number;
  rawPct: number;
  barPct: number;
  label: string;
}

export function formatCharLimitSummary(charCount: number, limit: number, unit = '자'): CharLimitSummary {
  if (!limit || limit <= 0) {
    return { isOver: false, overBy: 0, rawPct: 0, barPct: 0, label: '' };
  }
  const rawPct = Math.round((charCount / limit) * 100);
  const barPct = Math.min(100, rawPct);
  if (charCount > limit) {
    const overBy = charCount - limit;
    return {
      isOver: true,
      overBy,
      rawPct,
      barPct: 100,
      label: `${charCount} / ${limit}${unit} · ${overBy}${unit} 넘었어요`,
    };
  }
  return {
    isOver: false,
    overBy: 0,
    rawPct,
    barPct,
    label: `최대 ${limit}${unit}`,
  };
}
