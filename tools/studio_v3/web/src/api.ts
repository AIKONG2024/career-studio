import type {
  AgentInfo,
  AgentInstallGuide,
  ChatSession,
  CorpusDetail,
  CorpusListItem,
  CorpusListResponse,
  DraftFeedbackItem,
  HealthData,
  OutputItem,
  RlhfHighlight,
  RlhfProfile,
  SourceItem,
  SourceKind,
  TargetBrief,
  TargetItem,
  V3Settings,
} from './types';
import type { CorpusReviewPatch } from './api_rlhf';
import type {
  OutboundApprovePayload,
  OutboundPreview,
  OutboundScope,
  OutboundStatusResponse,
  RequestMaterialPreview,
} from './types_outbound';
import { isViewing, notifyBgRunActivity, trackStream } from './utils/bgRunsStore';
import { suspectServerDown } from './utils/serverAlive';
import { messageProblem, reviewedPayload } from './utils/requestReview';
import { materialExplanation } from './utils/materialPrivacy';
import { createStreamClient, type StreamHandlers } from './utils/streamClient';
import {
  applyChoice, choiceFor, editApproval, editorFor, scopeFor, setChoice, STREAM, transferSelection, withSelection,
  type AiParameters,
} from './utils/aiChoice';
import { enterApprovalWait, leaveApprovalWait } from './utils/approvalState';

export type RlhfCorpusList = Omit<CorpusListResponse, 'items'> & {
  items: (CorpusListItem & { search_count?: number })[];
};

export const BASE = '/api/v3';
export const enc = (s: string) => encodeURIComponent(s);

export class ApprovalCancelledError extends Error {
  code = 'approval_cancelled';
  approvalDeclined = true;
  constructor(message = '승인하지 않아 보내지 않았어요.') {
    super(message);
    this.name = 'ApprovalCancelledError';
  }
}

export interface MissingAgentInfo {
  agent_id: string;
  agent_name: string;
  error?: string;
  install_guide?: AgentInstallGuide;
  installed_alternatives?: { id: string; name: string }[];
  platform?: 'mac' | 'windows' | 'other';
}

export class AgentNotInstalledError extends Error {
  code = 'agent_not_installed';
  approvalDeclined = true;
  info: MissingAgentInfo;
  constructor(info: MissingAgentInfo) {
    super(
      info.error ||
        `고른 AI(${info.agent_name})가 아직 깔려 있지 않아요. 설정의 ‘AI 연결’에서 설치하거나 AI 없이 손으로 계속 쓸 수 있어요.`
    );
    this.name = 'AgentNotInstalledError';
    this.info = info;
  }
}

export class ConflictError<T = any> extends Error {
  code = 'conflict';
  status = 409;
  current: T;
  constructor(message = '다른 창에서 더 나중에 저장한 글이 있어요.', current?: T) {
    super(message);
    this.name = 'ConflictError';
    this.current = current as T;
  }
}

type OutboundApprovalHandler = (preview: OutboundPreview, signal?: AbortSignal) => Promise<boolean>;
type MissingAgentHandler = (info: MissingAgentInfo) => Promise<boolean>;
let outboundApprovalHandler: OutboundApprovalHandler | null = null;
let missingAgentHandler: MissingAgentHandler | null = null;

export function setOutboundApprovalHandler(handler: OutboundApprovalHandler | null): void {
  outboundApprovalHandler = handler;
}

export function setMissingAgentHandler(handler: MissingAgentHandler | null): void {
  missingAgentHandler = handler;
}

export async function notifyMissingAgent(info: MissingAgentInfo): Promise<boolean> {
  if (!missingAgentHandler) return false;
  return missingAgentHandler(info);
}

// AI 없이도 되는 일(기업 자료 모으기 · 주소로 읽어 오기). AI 가 깔려 있지 않아도 승인 창으로 바로 가요
const WITHOUT_AI = /^\/(?:postings\/preview|targets\/[^/]+\/(?:collect-intel|intel-sources\/from-url))$/;

export async function requestOutboundApproval(preview: OutboundPreview, needsAi = true, signal?: AbortSignal): Promise<boolean> {
  if (signal?.aborted) return false;
  const approvalKey = preview.scope === 'new_target' ? 'new_target' : `${preview.scope}:${preview.scope_id}`;
  enterApprovalWait(approvalKey);
  try {
    if (needsAi && preview?.destination?.uses_ai && !preview.destination.installed && missingAgentHandler) {
      const recovered = await missingAgentHandler({
        agent_id: preview.destination.agent_id,
        agent_name: preview.destination.agent_name,
      });
      if (!recovered || signal?.aborted) return false;
      // 사용자가 모달에서 방금 설치해 다시 찾았거나 다른 깔린 AI로 바꿨으면 최신 미리보기로 승인을 이어간다
      try {
        const editor = editorFor(preview);
        const fresh = editor ? await editor.preview(null, signal) : await api.getOutboundPreview({
          scope: preview.scope,
          scope_id: preview.scope_id,
        });
        if (signal?.aborted || (fresh.destination?.uses_ai && !fresh.destination.installed)) return false;
        if (fresh.approved) {
          editor?.accepted(fresh);
          return true;
        }
        if (!outboundApprovalHandler) return false;
        return await outboundApprovalHandler(fresh, signal);
      } catch {
        return false;
      }
    }
    if (!outboundApprovalHandler || signal?.aborted) return false;
    return await outboundApprovalHandler(preview, signal);
  } finally {
    leaveApprovalWait(approvalKey);
  }
}

/** 미리 보기는 이 기기의 승인 API만 이용한다. 승인 뒤에도 그 창에 속한 요청만 이어 보낸다. */
async function approvedBody<T extends AiParameters>(
  path: string, body: T, preview: OutboundPreview, signal?: AbortSignal,
): Promise<T | false> {
  const needsAi = !WITHOUT_AI.test(path);
  const review = editApproval(path, body, preview, needsAi, (args, abort) =>
    req<OutboundPreview>('POST', '/outbound/preview', args, abort));
  const ok = await requestOutboundApproval(review.preview, needsAi, signal);
  return !ok || signal?.aborted ? false : review.result();
}

export const nativeBridge = {
  isMacApp(): boolean {
    return typeof window !== 'undefined' && Boolean((window as any).webkit?.messageHandlers?.careerStudio);
  },
  async download(url: string, filename: string): Promise<'saved' | 'cancelled' | 'handed-off'> {
    const handlers = (window as any).webkit?.messageHandlers;
    if (handlers?.careerStudioDownload) {
      const result = await handlers.careerStudioDownload.postMessage({ url, filename });
      if (result === 'saved' || result === 'cancelled') return result;
      throw new Error('Mac에서 파일 저장을 확인하지 못했어요.');
    }
    // 구형 앱은 응답이 없다. 저장 완료로 표시하지 않고 시스템 창으로 넘긴다.
    handlers.careerStudio.postMessage({ action: 'downloadUrl', url, filename });
    return 'handed-off';
  },
  post(payload: Record<string, any>): void {
    try {
      (window as any).webkit?.messageHandlers?.careerStudio?.postMessage(payload);
    } catch {
      // ignore outside macOS wrapper
    }
  },
};

// 새 기능의 요청은 이 파일에 더하지 않고 api_<기능>.ts 를 따로 만들어 이 req 를 가져다 쓴다(여럿이 같이 고칠 때 부딪히지 않게)
export function translateClientError(rawMsg: unknown, fallback = '요청을 처리하지 못했어요. 잠시 뒤 다시 해 보기를 눌러 주세요.'): string {
  const raw = String(rawMsg || '').trim();
  if (!raw) return fallback;
  const lower = raw.toLowerCase();
  if (
    lower.includes('failed to fetch') ||
    lower.includes('networkerror') ||
    lower.includes('network request failed') ||
    lower.includes('load failed') ||
    lower.includes('fetch failed') ||
    lower.includes('econnrefused') ||
    lower.includes('err_connection')
  ) {
    return '서버와 연결이 끊겼어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.';
  }
  if (lower.includes('timeout') || lower.includes('timed out')) {
    return '응답 시간이 오래 걸려 중단됐어요. 잠시 뒤 다시 해 보기를 눌러 주세요.';
  }
  if (lower.includes('unexpected token') || lower.includes('unexpected end of json') || lower.includes('invalid json')) {
    return '서버 응답을 읽지 못했어요. 잠시 뒤 다시 해 보기를 눌러 주세요.';
  }
  if (lower.includes('broken pipe') || lower.includes('connection reset') || lower.includes('socket hang up')) {
    return '응답을 받는 도중 연결이 끊겼어요. 잠시 뒤 다시 확인해 주세요.';
  }
  if (lower.includes('internal server error') || lower.includes('bad gateway') || lower.includes('service unavailable')) {
    return '서버가 잠시 응답하지 않아요. 잠시 뒤 다시 해 보기를 눌러 주세요.';
  }
  // 한글이 전혀 없는 영문 시스템 오류는 그대로 노출하지 않고 우리말 안내로 감싼다
  if (!/[가-힣]/.test(raw) && /^(typeerror|syntaxerror|error|abort|http|fetch|network|err_)/i.test(raw)) {
    return fallback;
  }
  return raw;
}

function normalizeNetworkError(e: any, fallback: string): Error {
  suspectServerDown();
  const msg = translateClientError(e?.message || e, fallback);
  return new Error(msg);
}

// 브라우저는 창을 닫으며 보내는(keepalive) 본문을 모두 합해 64KiB 까지만 받고, 넘으면 거절한다.
const KEEPALIVE_LIMIT = 60 * 1024;
let keepaliveBytes = 0;
let measuring: number | null = null;

/** flush 가 keepalivePut 으로 보낼 글이 한도에 담기는지 잰다. 아무것도 보내지 않는다. */
export function fitsKeepalive(flush: () => void): boolean {
  measuring = 0;
  try {
    flush();
    return keepaliveBytes + measuring <= KEEPALIVE_LIMIT;
  } finally {
    measuring = null;
  }
}

export function keepalivePut(path: string, body: any): void {
  try {
    const json = JSON.stringify(body);
    const size = new Blob([json]).size;
    if (measuring !== null) {
      measuring += size;
      return;
    }
    const keepalive = keepaliveBytes + size <= KEEPALIVE_LIMIT;
    // 넘는 글은 보통 요청으로 보낸다. 화면이 가려졌을 때는 보내지 않는다(화면이 살아 있으면 자동 저장이 이어지고,
    // 떠나는 중이면 beforeunload 에서 이미 보통 저장을 내보냈다).
    if (!keepalive && document.visibilityState === 'hidden') return;
    if (keepalive) keepaliveBytes += size;
    fetch(`${BASE}${path}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
      body: json,
      keepalive,
    })
      .catch(() => {})
      .finally(() => {
        if (keepalive) keepaliveBytes -= size;
      });
  } catch {
    // ignore during unload
  }
}

export async function req<T>(
  method: string,
  path: string,
  body?: any,
  signal?: AbortSignal,
  _retried = false,
  _recovered = false,
): Promise<T> {
  // 승인 창이 열린 동안 중단한 요청도 다시 보내지 않는다.
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
  const newApplication = method === 'POST' && path === '/targets' ? choiceFor('new_target') : null;
  if (method === 'POST' && !_retried && !_recovered && body) body = withSelection(path, body);
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      signal,
      headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e;
    throw normalizeNetworkError(e, '서버와 연결이 끊겼어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.');
  }
  const text = await res.text();
  let data: any = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {};
  }
  if (
    res.status === 400 &&
    data?.code === 'agent_not_installed' &&
    !_retried && !_recovered &&
    missingAgentHandler
  ) {
    const recovered = await missingAgentHandler({
      agent_id: data.agent_id || 'claude',
      agent_name: data.agent_name || 'AI',
      error: data.error,
      install_guide: data.install_guide,
      installed_alternatives: data.installed_alternatives,
      platform: data.platform,
    });
    if (recovered && !signal?.aborted) {
      if (body?.ai_choice) setChoice(scopeFor(path, body), null);
      return req<T>(method, path, body ? applyChoice(body, null) : body, signal, false, true);
    }
    throw new AgentNotInstalledError({
      agent_id: data.agent_id || 'claude',
      agent_name: data.agent_name || 'AI',
      error: data.error,
      install_guide: data.install_guide,
      installed_alternatives: data.installed_alternatives,
      platform: data.platform,
    });
  }
  if (
    res.status === 428 &&
    data?.code === 'need_approval' &&
    data?.preview &&
    !_retried &&
    outboundApprovalHandler
  ) {
    const consent = await approvedBody(path, body || {}, data.preview as OutboundPreview, signal);
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    if (consent) {
      return req<T>(method, path, consent, signal, true, _recovered);
    }
    throw new ApprovalCancelledError();
  }
  if (res.status === 409 && data?.code === 'conflict') {
    throw new ConflictError(data?.error || '다른 창에서 더 나중에 저장한 글이 있어요.', data?.current);
  }
  if (!res.ok) {
    const message = materialExplanation(data) || translateClientError(data?.error, `요청을 처리하지 못했어요 (${res.status}). 잠시 뒤 다시 해 보기를 눌러 주세요.`);
    throw Object.assign(new Error(message), { code: data?.code });
  }
  if (path === '/targets/from-url' && method === 'POST') transferSelection(body, data.target?.id);
  if (newApplication) transferSelection({ ai_choice: newApplication }, data.id);
  return data as T;
}

// 편집을 시작한 버전으로 저장한다. 바꾸려는 칸이 그대로인 경우에만 최신 버전으로 한 번 더 시도한다.
// carry 는 겹쳐서 다시 보낼 때 지금 저장된 것을 보고 함께 보낼 것(보내지 않으면 서버가 스스로 바꾸는 칸을 지킬 때)
async function updateTarget(
  base: TargetItem | TargetBrief, patch: Partial<TargetItem>, carry?: (latest: TargetItem) => Partial<TargetItem>,
): Promise<TargetItem> {
  const put = (version: string, more: Partial<TargetItem> = {}) =>
    req<TargetItem>('PUT', '/targets/' + enc(base.id), { ...patch, ...more, expected_updated_at: version });
  if (!base.updated_at) throw new Error('지원할 곳을 다시 열고 저장해 주세요.');
  try {
    return await put(base.updated_at);
  } catch (error) {
    if (!(error instanceof ConflictError)) throw error;
    const latest: TargetItem = error.current;
    if (latest?.id !== base.id || !latest.updated_at) throw error;
    const fields = Object.keys(patch) as (keyof TargetItem)[];
    const same = (obj: object, key: keyof TargetItem) =>
      JSON.stringify(latest[key]) === JSON.stringify((obj as Partial<TargetItem>)[key]);
    if (fields.every(key => same(patch, key))) return latest;
    if (!fields.every(key => same(base, key))) throw error;
    return put(latest.updated_at, carry?.(latest));
  }
}

// 한 칸 안의 하나만 바꿀 때 쓴다(고른 경험 하나, 확인 표시 하나). 그사이 그 칸이 바뀌었으면 지금 저장된 것에 다시 해서 나머지를 덮지 않는다.
async function changeTarget(base: TargetItem, change: (now: TargetItem) => Partial<TargetItem>): Promise<TargetItem> {
  try {
    return await updateTarget(base, change(base));
  } catch (error) {
    if (!(error instanceof ConflictError) || !error.current?.updated_at) throw error;
    return updateTarget(error.current, change(error.current));
  }
}

export const api = {
  health: () => req<HealthData>('GET', '/health'),
  listAgents: () => req<{ agents: AgentInfo[]; platform?: 'mac' | 'windows' | 'other' }>('GET', '/agents'),
  refreshAgents: () => req<{ agents: AgentInfo[]; platform?: 'mac' | 'windows' | 'other' }>('POST', '/agents/refresh', {}),
  saveSettings: (patch: Partial<V3Settings>) => req<V3Settings>('PUT', '/settings', patch),

  // Outbound approval
  getOutboundPreview: (params: {
    scope: OutboundScope;
    scope_id?: string;
    target_id?: string;
    source_id?: string;
    agent?: string;
    url?: string;
    company?: string;
    role?: string;
    posting_text?: string;
    collect_intel?: boolean;
  }) => {
    if (params.posting_text) {
      return req<OutboundPreview>('POST', '/outbound/preview', params);
    }
    const qs = Object.entries(params)
      .filter(([, v]) => v !== undefined && v !== '')
      .map(([k, v]) => `${enc(k)}=${enc(String(v))}`)
      .join('&');
    return req<OutboundPreview>('GET', `/outbound/preview${qs ? '?' + qs : ''}`);
  },
  approveOutbound: async (
    payload: OutboundApprovePayload,
    signal?: AbortSignal
  ): Promise<{ approved: boolean; changed?: boolean; preview?: OutboundPreview; error?: string }> => {
    let res: Response;
    try {
      res = await fetch(`${BASE}/outbound/approve`, {
        signal,
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: JSON.stringify(payload),
      });
    } catch (e: any) {
      return {
        approved: false,
        error: translateClientError(e?.message, '서버와 연결이 끊겨 승인을 저장하지 못했어요. 다시 해 보기를 눌러 주세요.'),
      };
    }
    const text = await res.text();
    let data: any = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { error: text };
    }
    if (res.status === 409 && data?.code === 'changed') {
      return { approved: false, changed: true, preview: data.preview, error: data.error };
    }
    if (!res.ok) {
      return { approved: false, error: translateClientError(data?.error, `승인을 저장하지 못했어요 (${res.status}).`) };
    }
    return { approved: Boolean(data?.approved) };
  },
  getOutboundStatus: () => req<OutboundStatusResponse>('GET', '/outbound/status'),

  // Sources
  listSources: (kind?: SourceKind) => req<{ items: SourceItem[] }>('GET', kind ? `/sources?kind=${enc(kind)}` : '/sources'),
  getSource: (id: string) => req<{ source: SourceItem; chat: ChatSession }>('GET', `/sources/${enc(id)}`),
  createSource: (payload: Partial<SourceItem>) => req<SourceItem>('POST', '/sources', payload),
  updateSource: (id: string, patch: Partial<SourceItem> & { expected_updated_at?: string }) =>
    req<SourceItem>('PUT', `/sources/${enc(id)}`, patch),
  deleteSource: (id: string) => req<{ deleted: string }>('DELETE', `/sources/${enc(id)}`),
  uploadSourceFile: async (id: string, file: File): Promise<SourceItem> => {
    let res: Response;
    try {
      res = await fetch(`${BASE}/sources/${enc(id)}/upload?name=${enc(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-Jaso-Studio': '1' },
        body: await file.arrayBuffer(),
      });
    } catch (e: any) {
      throw normalizeNetworkError(e, '서버와 연결이 끊겼어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.');
    }
    const text = await res.text();
    let j: any = {};
    try {
      j = text ? JSON.parse(text) : {};
    } catch {
      j = { error: text };
    }
    if (!res.ok) throw new Error(j?.error || `파일을 올리지 못했어요. (${res.status})`);
    return j as SourceItem;
  },
  deleteSourceAttachment: (sourceId: string, attId: string) =>
    req<SourceItem>('DELETE', `/sources/${enc(sourceId)}/attachments/${enc(attId)}`),
  extractFileText: async (file: File): Promise<{ filename: string; text: string; chars: number }> => {
    let res: Response;
    try {
      res = await fetch(`${BASE}/extract-file?name=${enc(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-Jaso-Studio': '1' },
        body: await file.arrayBuffer(),
      });
    } catch (e: any) {
      throw normalizeNetworkError(e, '서버와 연결이 끊겼어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.');
    }
    const text = await res.text();
    let j: any = {};
    try {
      j = text ? JSON.parse(text) : {};
    } catch {
      j = { error: text };
    }
    if (!res.ok) throw new Error(j?.error || `파일에서 글자를 읽지 못했어요. (${res.status})`);
    return j;
  },

  // Targets
  listTargets: () => req<{ items: TargetBrief[] }>('GET', '/targets?brief=1'),
  getTarget: (id: string) => req<TargetItem>('GET', `/targets/${enc(id)}`),
  createTarget: (payload: {
    application_level?: TargetItem['application_level'];
    company: string;
    role?: string;
    deadline?: string;
    url?: string;
    posting_text?: string;
    questions_raw?: string;
    user_research_notes?: string;
  }) => req<TargetItem>('POST', '/targets', payload),
  createTargetFromUrl: (payload: {
    application_level?: TargetItem['application_level'];
    url?: string;
    company?: string;
    role?: string;
    deadline?: string;
    posting_text?: string;
    questions_raw?: string;
    user_research_notes?: string;
    collect_intel?: boolean;
  }) =>
    req<{
      needs_confirm?: boolean;
      fetch_failed?: boolean;
      extracted?: {
        url: string;
        company: string;
        role: string;
        deadline: string;
        posting_text: string;
        questions_raw: string;
        user_research_notes?: string;
        hint: string;
      };
      target?: TargetItem;
      collected?: any;
      steps?: string[];
    }>('POST', '/targets/from-url', payload),
  updateTarget,
  changeTarget,
  deleteTarget: (id: string) => req<{ deleted: string }>('DELETE', `/targets/${enc(id)}`),
  collectTargetIntel: (id: string) => req<{ collected: any; target: TargetItem; run_id?: string }>('POST', `/targets/${enc(id)}/collect-intel`, {}),
  rebuildTargetDocs: (id: string, reset = false) =>
    req<TargetItem>('POST', `/targets/${enc(id)}/rebuild-docs`, { reset }),

  // Outputs
  /** 자소서 문항 전체의 차례. expectedIds 는 옮기기 전 화면의 차례 */
  reorderCovers: (targetId: string, ids: string[], expectedIds?: string[]) =>
    req<{ ids: string[] }>('PUT', `/targets/${enc(targetId)}/cover-order`, { ids, expected_ids: expectedIds }),
  createOutput: (targetId: string, payload: { kind: string; title: string; limit_chars?: number | null; content?: any }) =>
    req<OutputItem>('POST', `/targets/${enc(targetId)}/outputs`, payload),
  updateOutput: (id: string, patch: Partial<OutputItem> & { expected_updated_at?: string }) =>
    req<OutputItem>('PUT', `/outputs/${enc(id)}`, patch),
  deleteOutput: (id: string) => req<{ deleted: string }>('DELETE', `/outputs/${enc(id)}`),

  // Chat
  getChat: (key: string) => req<ChatSession>('GET', `/chat?key=${enc(key)}`),
  resetChat: (key: string) => req<ChatSession>('DELETE', `/chat?key=${enc(key)}`),
  cancelAI: (runId: string) => streamClient.cancelAI(runId),
  detachStream: (scopeKey: string, runId?: string | null) => streamClient.detachStream(scopeKey, runId),
  cancelStream: (scopeKey: string, runId?: string | null) => streamClient.cancelStream(scopeKey, runId),

  // RLHF (1단계 합격작 문체 선별 · 2단계 내 초안 피드백)
  listRlhfCorpus: (params: Record<string, string | number | undefined>, signal?: AbortSignal) => {
    const qs = Object.entries(params)
      .filter(([, v]) => v !== undefined && v !== '')
      .map(([k, v]) => `${enc(k)}=${enc(String(v))}`)
      .join('&');
    return req<RlhfCorpusList>('GET', `/rlhf/corpus${qs ? '?' + qs : ''}`, undefined, signal);
  },
  getRlhfCorpusItem: (itemKey: string) => req<CorpusDetail>('GET', `/rlhf/corpus/${enc(itemKey)}`),
  /** 바꾼 것만 보내요. 서버는 보내지 않은 것을 저장된 대로 두고, 이 주소를 모르는 예전 서버는 거절해요 */
  saveRlhfCorpusReview: (itemKey: string, patch: CorpusReviewPatch) =>
    req<{
      item_key: string;
      rating: '' | 'like' | 'dislike' | 'skip';
      highlights: RlhfHighlight[];
      note: string;
      updated_at: string;
    }>('PUT', `/rlhf/corpus/${enc(itemKey)}/part`, patch),
  getRlhfProfile: () => req<RlhfProfile>('GET', '/rlhf/profile'),
  listDraftFeedback: (outputId?: string) =>
    req<{ items: DraftFeedbackItem[] }>('GET', outputId ? `/rlhf/draft-feedback?output_id=${enc(outputId)}` : '/rlhf/draft-feedback'),
  addDraftFeedback: (payload: Partial<DraftFeedbackItem>) => req<DraftFeedbackItem>('POST', '/rlhf/draft-feedback', payload),
  deleteDraftFeedback: (id: string) => req<{ deleted: string }>('DELETE', `/rlhf/draft-feedback/${enc(id)}`),

  // Export
  getRecordText: async (outputId: string) => {
    const response = await fetch(`${BASE}/export/record-txt/${enc(outputId)}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' }, body: '{}',
    });
    if (!response.ok) throw new Error('저장된 본문을 읽지 못했어요. 서류를 다시 열어 주세요.');
    return response.text();
  },
  downloadExport: async (kind: 'resume-pdf' | 'resume-html' | 'portfolio-pdf' | 'portfolio-html' | 'record-pdf' | 'record-html' | 'record-docx' | 'record-txt' | 'resume-docx' | 'cover-docx' | 'cover-pdf' | 'cover-html' | 'cover-txt' | 'portfolio-pptx', outputId: string, filename: string,
                        options?: { omitProfile?: boolean; omitCredentials?: boolean }) => {
    const query = new URLSearchParams();
    if (options?.omitProfile) query.set('omit_profile','1');
    if (options?.omitCredentials) query.set('omit_credentials','1');
    const endpoint = `${BASE}/export/${kind}/${enc(outputId)}` + (query.toString() ? '?' + query : '');
    if (kind.endsWith('-html')) {
      window.open(endpoint, '_blank', 'noopener');
      return;
    }
    if (nativeBridge.isMacApp()) {
      return nativeBridge.download(endpoint, filename);
    }
    const fallbackHint = kind.endsWith('-pdf')
      ? 'PDF를 만들지 못했어요. 미리 보기에서 인쇄(Mac은 ⌘P · 윈도우는 Ctrl+P)로 PDF를 저장할 수 있어요.'
      : '파일을 만들지 못했어요. 저장 상태를 확인한 뒤 다시 시도해 주세요.';
    let res: Response;
    try {
      res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: '{}',
      });
    } catch (e: any) {
      throw normalizeNetworkError(e, `서버와 연결이 끊겼어요. ${fallbackHint}`);
    }
    if (!res.ok) {
      let msg = fallbackHint;
      const rawText = await res.text().catch(() => '');
      try {
        const j = rawText ? JSON.parse(rawText) : {};
        if (j?.error) msg = String(j.error);
      } catch {
        // ignore non-JSON error body
      }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const u = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = u;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  },
};

export interface StreamPayload extends AiParameters {
  /** 보낼 글을 저장한 직후의 판. 옛 창에서 취소된 선택을 보낼 수 없게 한다. */
  output_version?: string;
  target_version?: string;
  reader_review?: boolean;
  mode: 'source_chat' | 'target_intel' | 'write';
  consult?: boolean;
  scope_key: string;
  message: string;
  agent?: string;
  source_id?: string;
  target_id?: string;
  output_id?: string;
  cited_source_ids?: string[];
  include_credentials?: boolean;
  selected_point_ids?: string[];
  appeal_level?: number;
  ab_mode?: boolean;
  plan_mode?: boolean;
  compare_mode?: boolean;
  write_new?: boolean;
  fast_track?: boolean;
  split_mode?: boolean; // 경험 카드의 가져온 원문을 카드 여러 장의 초안으로 나눠요
  rewrite_sentences?: string[];
  rewrite_at?: number[]; // rewrite_sentences 가 글에서 몇 번째 문장인지(0부터)
  style_type_id?: string;
  decision_type_id?: string;
  subtitle?: boolean;
  cover_plan?: import('./types_decisions').CoverPlanData | null;
  exclude_items?: string[];
  request_key?: string;
}

export function pinChatMessage(scope_key: string, message_id: string, pinned: boolean, signal: AbortSignal) {
  return req<{ pinned: boolean }>('POST', '/chat/pin', { scope_key, message_id, pinned }, signal);
}

export function getRequestMaterials(payload: StreamPayload, signal?: AbortSignal): Promise<RequestMaterialPreview> {
  return req<RequestMaterialPreview>('POST', '/ai/preview', payload, signal);
}

const streamClient = createStreamClient({
  base: BASE,
  enc,
  notifyBgRunActivity,
  trackStream,
  isForeground: scope => document.visibilityState !== 'hidden' && isViewing(scope),
  translateClientError,
  normalizeNetworkError,
  cancelRemoteRun: (runId) => req<{ cancelled: boolean }>('POST', `/ai/cancel/${enc(runId)}`, {}),
  hasMissingAgentHandler: () => Boolean(missingAgentHandler),
  onMissingAgent: (info) => (missingAgentHandler ? missingAgentHandler(info) : Promise.resolve(false)),
  hasOutboundApprovalHandler: () => Boolean(outboundApprovalHandler),
  requestOutboundApproval: (preview, signal, payload) => approvedBody(STREAM, payload, preview, signal),
  resetChoice: payload => setChoice(scopeFor(STREAM, payload), null),
});

export async function streamAI(
  payload: StreamPayload,
  handlers: StreamHandlers,
  _retried = false
): Promise<void> {
  const invalid = messageProblem(payload.message);
  if (invalid) {
    handlers.onError?.({ message: invalid, code: 'message_too_long' });
    return;
  }
  return streamClient.streamAI(reviewedPayload(withSelection(STREAM, payload)), handlers, _retried);
}
