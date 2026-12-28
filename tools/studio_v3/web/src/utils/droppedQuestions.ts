/** 문항이 한도를 넘어 못 넣었을 때 등록 알림에 붙이는 말. */
export function droppedQuestionsNote(target: unknown): string {
  const n = Number((target as { questions_dropped?: number } | null)?.questions_dropped) || 0;
  return n > 0 ? ` 문항이 많아 뒤의 ${n}개는 넣지 못했어요. 자소서 화면에서 더해 주세요.` : '';
}
