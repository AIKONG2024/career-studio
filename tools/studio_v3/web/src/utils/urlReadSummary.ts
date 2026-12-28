/** 주소를 읽은 결과를 한 줄로 말해요. 하나도 못 읽었으면 failed 예요 */
export function urlReadSummary(results: { ok: boolean }[]): { text: string; failed: boolean } {
  const ok = results.filter((r) => r.ok).length;
  const rest = results.length - ok;
  if (!ok) return { text: '넣은 주소에서 글을 읽지 못했어요.', failed: true };
  return { text: `주소 ${ok}곳의 글을 모아 둔 자료에 더했어요.${rest ? ` ${rest}곳은 읽지 못했어요.` : ''}`, failed: false };
}
