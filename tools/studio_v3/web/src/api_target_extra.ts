import { BASE, enc, req } from './api';
import type { CollectedBundle, TargetItem } from './types';

export interface FromUrlPayload {
  application_level?: TargetItem['application_level'];
  url?: string;
  company?: string;
  role?: string;
  deadline?: string;
  posting_text?: string;
  questions_raw?: string;
  user_research_notes?: string;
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
    user_research_notes?: string;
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

export interface IntelUrlResult {
  url: string;
  ok: boolean;
  title: string;
  chars: number;
  /** 읽지 못한 까닭 */
  reason: string;
}

/** confirmHome 은 사용자가 '공식 홈페이지로 확인'을 직접 고르고 주소가 하나일 때만 보내요 */
export function readUserIntelUrls(
  targetId: string,
  urls: string[],
  confirmHome?: boolean
): Promise<{ results: IntelUrlResult[]; run_id: string }> {
  const body = confirmHome === true && urls.length === 1 ? { urls, confirm_home: true } : { urls };
  return req<{ collected: CollectedBundle | null; target: TargetItem; results: IntelUrlResult[]; run_id: string }>(
    'POST', `/targets/${enc(targetId)}/intel-sources/from-url`, body);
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
