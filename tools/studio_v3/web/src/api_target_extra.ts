import { BASE, enc, req } from './api';
import type { CollectedBundle, TargetItem } from './types';

export interface FromUrlPayload {
  url?: string;
  company?: string;
  role?: string;
  deadline?: string;
  posting_text?: string;
  questions_raw?: string;
  collect_intel?: boolean;
}

export interface FromUrlResult {
  needs_confirm?: boolean;
  fetch_failed?: boolean;
  browser?: string;
  aside_available?: boolean;
  extracted?: {
    url?: string;
    company?: string;
    role?: string;
    deadline?: string;
    posting_text?: string;
    questions_raw?: string;
    hint?: string;
  };
  target?: TargetItem;
  collected?: CollectedBundle | null;
  steps?: string[];
}

export async function createTargetFromUrlAbortable(
  payload: FromUrlPayload,
  signal?: AbortSignal
): Promise<FromUrlResult> {
  return req<FromUrlResult>('POST', '/targets/from-url', payload, signal);
}

export function addUserIntelText(
  targetId: string,
  payload: { title: string; text: string; url?: string }
): Promise<{ collected: CollectedBundle; target: TargetItem }> {
  return req('POST', `/targets/${enc(targetId)}/intel-sources`, payload);
}

export async function addUserIntelFile(
  targetId: string,
  file: File,
  title?: string
): Promise<{ collected: CollectedBundle; target: TargetItem }> {
  const fd = new FormData();
  if (title && title.trim()) fd.append('title', title.trim());
  fd.append('file', file);
  const res = await fetch(`${BASE}/targets/${enc(targetId)}/intel-sources`, {
    method: 'POST',
    headers: { 'X-Jaso-Studio': '1' },
    body: fd,
  });
  const text = await res.text();
  let data: any = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {};
  }
  if (!res.ok) {
    throw new Error(data?.error?.message || `파일을 올리지 못했어요 (${res.status}).`);
  }
  return data;
}

export function deleteUserIntelSource(
  targetId: string,
  sourceId: string
): Promise<{ collected: CollectedBundle; target: TargetItem }> {
  return req('DELETE', `/targets/${enc(targetId)}/intel-sources/${enc(sourceId)}`);
}
