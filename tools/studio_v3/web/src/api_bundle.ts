import { BASE, enc, nativeBridge } from './api';

export function todayDateStamp(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}${m}${d}`;
}

export function makeSafeDocFilename(company: string, docLabel: string, ext: string): string {
  const clean = (s: string, fb: string) =>
    (s || '')
      .trim()
      .replace(/[\\/:*?"<>|\r\n\t]+/g, '_')
      .replace(/\s+/g, ' ')
      .replace(/^[ ._]+|[ ._]+$/g, '')
      .slice(0, 60) || fb;
  return `${clean(company, '지원기업')}_${clean(docLabel, '서류')}_${todayDateStamp()}.${ext.replace(/^\./, '')}`;
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const u = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = u;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(u), 10000);
}

async function readErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const txt = await res.text();
    if (!txt) return fallback;
    try {
      const parsed = JSON.parse(txt);
      if (parsed?.error) return String(parsed.error);
    } catch {
      // plain text fallback
    }
    return txt.slice(0, 220);
  } catch {
    return fallback;
  }
}

export async function downloadApplicationBundle(
  targetId: string,
  filename: string,
  options?: { include: string[]; editable: boolean; omitProfile?: boolean; omitCredentials?: boolean }
): Promise<{ filename: string; fileCount: number; native?: 'saved' | 'cancelled' | 'handed-off' }> {
  const cover = options?.include.includes('cover') ?? false;
  const expectedCount = options ? options.include.length * (options.editable ? 2 : 1) + Number(cover) : 3;
  const query = options ? '?include=' + enc(options.include.join(',')) + '&editable=' + (options.editable ? '1' : '0')
    + (cover ? '&cover_pdf=1' : '') : '';
  const privacy = (options?.omitProfile ? '&omit_profile=1' : '') + (options?.omitCredentials ? '&omit_credentials=1' : '');
  const endpoint = `${BASE}/export/bundle/${enc(targetId)}${query}${privacy}`;
  if (nativeBridge.isMacApp()) {
    const native = await nativeBridge.download(endpoint, filename);
    return { filename, fileCount: expectedCount, native };
  }
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
    body: '{}',
  });
  if (!res.ok) {
    throw new Error(await readErrorMessage(res, '지원서 한 벌 묶음을 만들지 못했어요.'));
  }
  const blob = await res.blob();
  const countHeader = Number(res.headers.get('X-Bundle-File-Count') || '0');
  triggerBlobDownload(blob, filename);
  return { filename, fileCount: countHeader || expectedCount };
}
