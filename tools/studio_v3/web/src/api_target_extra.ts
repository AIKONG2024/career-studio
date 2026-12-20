import { ApprovalCancelledError, BASE, enc, req, requestOutboundApproval } from './api';
import type { CollectedBundle, TargetItem } from './types';
import type { OutboundPreview } from './types_outbound';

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
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const res = await fetch(`${BASE}/targets/from-url`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
      body: JSON.stringify(payload),
      signal,
    });
    const text = await res.text();
    let data: any = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = {};
    }
    if (res.status === 428 && data?.error?.code === 'approval_required' && data?.preview && attempt === 0) {
      const ok = await requestOutboundApproval(data.preview as OutboundPreview);
      if (!ok) throw new ApprovalCancelledError();
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      continue;
    }
    if (!res.ok) {
      const msg = data?.error?.message || `요청을 처리하지 못했어요 (${res.status}).`;
      const err: any = new Error(msg);
      err.status = res.status;
      err.code = data?.error?.code;
      throw err;
    }
    return data as FromUrlResult;
  }
  throw new ApprovalCancelledError();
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
