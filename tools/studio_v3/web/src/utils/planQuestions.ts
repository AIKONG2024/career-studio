import type { CoverPlanData, PlanAskAnswer } from '../types_decisions';

// decisions.py와 동일하게 날짜·소수점은 물음 번호로 읽지 않는다.
const MARKER = String.raw`(?:[0-9]{1,2}(?:\)|\.(?![0-9]))|[①-⑩]|Q[0-9]{1,2}(?:[.:)]|(?=\s))|\([0-9]{1,2}\)(?![가-힣0-9])|[0-9]{1,2}\s*번\s*질문\s*[:：])`;
const INLINE_Q_SPLIT_RE = new RegExp(String.raw`\s+(?=${MARKER})`);
const LEADING_Q_MARKER_RE = new RegExp(String.raw`^(?:(?:[-·•*]\s+|${MARKER})\s*)+`);

export function questionLabel(value: string): string {
  return value.trim().replace(LEADING_Q_MARKER_RE, '').trim();
}

function questionKey(value: string): string {
  return questionLabel(value).normalize('NFC')
    .replace(/\s+/g, ' ').replace(/[?？]+$/, '').trim();
}

export function splitAskMeQuestions(askMe: string | null | undefined): string[] {
  const parts = new Map<string, string>();
  for (const line of String(askMe || '').split(/[\r\n]+/)) {
    for (const sub of line.trim().split(INLINE_Q_SPLIT_RE)) {
      const cleaned = questionLabel(sub);
      const key = questionKey(cleaned);
      if (key && !parts.has(key)) parts.set(key, cleaned);
    }
  }
  return [...parts.values()];
}

/** 기존 답은 적은 순서대로, 아직 답하지 않은 물음은 그 뒤에 한 번씩만 둔다. */
export function buildAnswerRows(
  askMe: string | null | undefined,
  existing: PlanAskAnswer[] | null | undefined
): PlanAskAnswer[] {
  const questions = splitAskMeQuestions(askMe);
  const rows: PlanAskAnswer[] = [];
  const seen = new Set<string>();
  const filled = new Set<string>();
  (Array.isArray(existing) ? existing : []).forEach((item, idx) => {
    const answer = String(item?.answer || '');
    if (!answer.trim()) return;
    const question = String(item?.question || '').trim() || questions[idx] || '';
    const key = questionKey(question);
    const pair = JSON.stringify([key, answer.trim()]);
    if (!seen.has(pair)) {
      rows.push({ question, answer });
      filled.add(key);
      seen.add(pair);
    }
  });
  for (const question of questions) {
    if (!filled.has(questionKey(question))) rows.push({ question, answer: '' });
  }
  return rows;
}

/** 직접 더한 회사 근거와 계획은 AI 확인 질문에 답한 것으로 세지 않는다. */
export function activeQuestion(rows: PlanAskAnswer[]): number {
  if (rows.some(row => row.answer.trim() && !/^(?:회사를 고른 근거|입사 후 계획) · /.test(row.question))) return -1;
  return rows.findIndex(row => !row.answer.trim());
}

export function countUnansweredQuestions(plan: CoverPlanData | null | undefined): number {
  return activeQuestion(buildAnswerRows(plan?.ask_me, plan?.ask_answers)) === -1 ? 0 : 1;
}

export function hasAnyAnswerText(rows: PlanAskAnswer[]): boolean {
  return rows.some((r) => Boolean(String(r.answer || '').trim()));
}

export function serializeAnswers(rows: PlanAskAnswer[]): PlanAskAnswer[] {
  return rows
    .map((r) => ({
      question: String(r.question || '').trim(),
      answer: String(r.answer || '').trim(),
    }))
    // 묻기만 한 항목은 ask_me에 이미 있다. 이전 답을 편집할 때 빈 답을 덧붙이지 않는다.
    .filter((r) => Boolean(r.answer));
}
