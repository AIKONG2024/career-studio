/** 지금 치고 있던 칸의 글. 한 줄 칸과 여러 줄 칸만 보고, 비밀번호 같은 칸은 보지 않는다. */
export function typedTextOf(el: { tagName?: string; type?: string; value?: string } | null): string {
  const tag = (el?.tagName || '').toUpperCase();
  if (tag !== 'TEXTAREA' && !(tag === 'INPUT' && (el?.type || 'text') === 'text')) return '';
  return (el?.value || '').trim() ? String(el?.value) : '';
}
