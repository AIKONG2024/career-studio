import { BASE, enc, req } from './api';
import type { SourceItem } from './types';

export interface UploadExtractInfo {
  chars: number;
  attempted: boolean;
  is_image: boolean;
  warning: string;
}

export type SourceUploadResponse = SourceItem & {
  upload_extract?: UploadExtractInfo;
};

export const sourcesExtraApi = {
  cleanupIfEmpty: (id: string) =>
    req<{ cleaned: boolean; id: string }>('POST', `/sources/${enc(id)}/cleanup-if-empty`, {}),

  cleanupIfEmptyKeepalive: (id: string) => {
    try {
      fetch(`${BASE}/sources/${enc(id)}/cleanup-if-empty`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: '{}',
        keepalive: true,
      }).catch(() => {});
    } catch {
      // ignore during unload
    }
  },

  uploadSourceFileWithInfo: async (id: string, file: File): Promise<SourceUploadResponse> => {
    let res: Response;
    try {
      res = await fetch(`${BASE}/sources/${enc(id)}/upload?name=${enc(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-Jaso-Studio': '1' },
        body: await file.arrayBuffer(),
      });
    } catch {
      throw new Error('서버와 연결이 끊겨 파일을 올리지 못했어요. 프로그램이 켜져 있는지 확인해 주세요.');
    }
    const text = await res.text();
    let j: any = {};
    try {
      j = text ? JSON.parse(text) : {};
    } catch {
      j = { error: text };
    }
    if (!res.ok) {
      throw new Error(j?.error || `파일을 올리지 못했어요. (${res.status})`);
    }
    return j as SourceUploadResponse;
  },
};
