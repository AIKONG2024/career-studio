import type { CoverPlanData, PlanAskAnswer } from '../types_decisions';

const INLINE_Q_SPLIT_RE = /\s+(?=(?:\d+[.)]|[①-⑩]|Q\d+[.:]?)\s*)/;
const LEADING_Q_MARKER_RE = /^\s*(?:[-·•*]\s+|\d+[.)]\s*|[①-⑩]\s*|Q\d+[.:]?\s*)/;

/**
 * '나에게 물어볼 것' 문자열을 줄바꿈이나 번호 기준으로 개별 물음 배열로 나눈다.
 * 나누지 못하면 원문 하나를 그대로 돌려준다. (tools/studio_v3/decisions.py 와 동일 규칙)
 */
export function splitAskMeQuestions(askMe: string | null | undefined): string[] {
  const raw = String(askMe || '').trim();
  if (!raw) return [];
  const parts: string[] = [];
  for (const line of raw.split(/\r?\n/)) {
    const ln = line.trim();
    if (!ln) continue;
    for (const sub of ln.split(INLINE_Q_SPLIT_RE)) {
      const cleaned = sub.trim().replace(LEADING_Q_MARKER_RE, '').trim();
      if (cleaned) parts.push(cleaned);
    }
  }
  return parts.length > 0 ? parts : [raw];
}

export function buildAnswerRows(
  askMe: string | null | undefined,
  existing: PlanAskAnswer[] | null | undefined
): PlanAskAnswer[] {
  const questions = splitAskMeQuestions(askMe);
  const rawList = Array.isArray(existing) ? existing : [];
  const byQuestion = new Map<string, string>();
  for (const item of rawList) {
    const q = String(item?.question || '').trim();
    if (q && !byQuestion.has(q)) {
      byQuestion.set(q, String(item?.answer || ''));
    }
  }

  const rows: PlanAskAnswer[] = [];
  const used = new Set<string>();
  questions.forEach((q, idx) => {
    let ans = byQuestion.get(q);
    if (ans === undefined && idx < rawList.length && !String(rawList[idx]?.question || '').trim()) {
      ans = String(rawList[idx]?.answer || '');
    }
    rows.push({ question: q, answer: ans ?? '' });
    used.add(q);
  });

  // 기존에 적어 둔 답이 ask_me 문구와 다를 때도 유실하지 않고 함께 보여 준다
  for (const item of rawList) {
    const q = String(item?.question || '').trim();
    const a = String(item?.answer || '').trim();
    if (a && !used.has(q)) {
      rows.push({ question: q || '추가로 적은 답', answer: String(item?.answer || '') });
      if (q) used.add(q);
    }
  }

  return rows;
}

export function countUnansweredQuestions(plan: CoverPlanData | null | undefined): number {
  if (!plan) return 0;
  const questions = splitAskMeQuestions(plan.ask_me);
  if (questions.length === 0) return 0;
  const rows = buildAnswerRows(plan.ask_me, plan.ask_answers);
  let unanswered = 0;
  for (let i = 0; i < questions.length; i++) {
    if (!String(rows[i]?.answer || '').trim()) {
      unanswered += 1;
    }
  }
  return unanswered;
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
    .filter((r) => Boolean(r.question || r.answer));
}
