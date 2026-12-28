/** 보고 있는 자리(scope)에서 성공하고 아직 안 본 작업. 실패 알림은 사용자가 닫을 때까지 남겨요 */
export function seenRunIds(
  recent: { run_id: string; scope_key: string; status: string; unread: boolean }[],
  viewing: { has: (scope: string) => boolean },
): string[] {
  return recent.filter((r) => r.unread && r.status === 'done' && viewing.has(r.scope_key)).map((r) => r.run_id);
}
