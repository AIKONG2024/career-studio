export function validatePostingUrl(raw: string): { ok: true; url: string } | { ok: false; error: string } {
  const u = (raw || '').trim();
  if (!u || u.length > 2000 || /\s/.test(u)) {
    return { ok: false, error: '주소가 올바르지 않아요. 빈칸 없는 공고 주소를 넣어 주세요.' };
  }
  let parsed: URL;
  try {
    parsed = new URL(u);
  } catch {
    return { ok: false, error: '주소가 올바르지 않아요. http:// 또는 https://로 시작하는 공고 주소를 넣어 주세요.' };
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return { ok: false, error: '주소가 올바르지 않아요. http:// 또는 https://로 시작하는 공고 주소를 넣어 주세요.' };
  }
  const host = (parsed.hostname || '').toLowerCase().replace(/\.$/, '');
  if (
    !host ||
    host === 'localhost' ||
    host.endsWith('.localhost') ||
    host.endsWith('.local') ||
    !host.includes('.') ||
    /^127\.|^10\.|^192\.168\.|^169\.254\.|^0\.|^172\.(1[6-9]|2\d|3[01])\./.test(host) ||
    host === '::1' ||
    host === '[::1]'
  ) {
    return { ok: false, error: '주소가 올바르지 않아요. 바깥에서 열리는 채용 공고 주소를 넣어 주세요.' };
  }
  return { ok: true, url: u };
}
