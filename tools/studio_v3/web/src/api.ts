import type {
  AgentInfo,
  AgentInstallGuide,
  ChatPatch,
  ChatSession,
  CorpusDetail,
  CorpusListResponse,
  DraftFeedbackItem,
  HealthData,
  OutputItem,
  RlhfHighlight,
  RlhfProfile,
  SourceItem,
  SourceKind,
  TargetItem,
  V3Settings,
} from './types';
import type {
  OutboundApprovePayload,
  OutboundPreview,
  OutboundScope,
  OutboundStatusResponse,
  RequestMaterialPreview,
} from './types_outbound';
import { notifyBgRunActivity } from './utils/bgRunsStore';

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

type OutboundApprovalHandler = (preview: OutboundPreview) => Promise<boolean>;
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

export async function requestOutboundApproval(preview: OutboundPreview): Promise<boolean> {
  if (preview?.destination?.uses_ai && !preview.destination.installed && missingAgentHandler) {
    const recovered = await missingAgentHandler({
      agent_id: preview.destination.agent_id,
      agent_name: preview.destination.agent_name,
    });
    if (!recovered) return false;
    // 사용자가 모달에서 방금 설치해 다시 찾았거나 다른 깔린 AI로 바꿨으면 최신 미리보기로 승인을 이어간다
    try {
      const fresh = await api.getOutboundPreview({
        scope: preview.scope,
        scope_id: preview.scope_id,
      });
      if (fresh.approved) return true;
      if (fresh.destination?.uses_ai && !fresh.destination.installed) return false;
      if (!outboundApprovalHandler) return false;
      return outboundApprovalHandler(fresh);
    } catch {
      return false;
    }
  }
  if (!outboundApprovalHandler) return false;
  return outboundApprovalHandler(preview);
}

export const nativeBridge = {
  isMacApp(): boolean {
    return typeof window !== 'undefined' && Boolean((window as any).webkit?.messageHandlers?.careerStudio);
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
    return '서버와 연결이 끊겼어요. 커리어 스튜디오가 켜져 있는지 확인한 뒤 다시 해 보기를 눌러 주세요.';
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
  const msg = translateClientError(e?.message || e, fallback);
  return new Error(msg);
}

export function keepalivePut(path: string, body: any): void {
  try {
    fetch(`${BASE}${path}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
      body: JSON.stringify(body),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // ignore during unload
  }
}

export async function req<T>(
  method: string,
  path: string,
  body?: any,
  signal?: AbortSignal,
  _retried = false
): Promise<T> {
  // 승인 창이 열린 동안 중단한 요청도 다시 보내지 않는다.
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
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
    data = { error: text };
  }
  if (
    res.status === 400 &&
    data?.code === 'agent_not_installed' &&
    !_retried &&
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
    if (recovered) {
      return req<T>(method, path, body, signal, true);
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
    const ok = await requestOutboundApproval(data.preview as OutboundPreview);
    if (ok) {
      return req<T>(method, path, body, signal, true);
    }
    throw new ApprovalCancelledError();
  }
  if (res.status === 409 && data?.code === 'conflict') {
    throw new ConflictError(data?.error || '다른 창에서 더 나중에 저장한 글이 있어요.', data?.current);
  }
  if (!res.ok) throw new Error(translateClientError(data?.error, `요청을 처리하지 못했어요 (${res.status}). 잠시 뒤 다시 해 보기를 눌러 주세요.`));
  return data as T;
}

// 편집을 시작한 버전으로 저장한다. 바꾸려는 칸이 그대로인 경우에만 최신 버전으로 한 번 더 시도한다.
async function updateTarget(base: TargetItem, patch: Partial<TargetItem>): Promise<TargetItem> {
  const put = (version: string) =>
    req<TargetItem>('PUT', '/targets/' + enc(base.id), { ...patch, expected_updated_at: version });
  if (!base.updated_at) throw new Error('지원할 곳을 다시 열고 저장해 주세요.');
  try {
    return await put(base.updated_at);
  } catch (error) {
    if (!(error instanceof ConflictError)) throw error;
    const latest: TargetItem = error.current;
    if (latest?.id !== base.id || !latest.updated_at) throw error;
    const fields = Object.keys(patch) as (keyof TargetItem)[];
    const same = (obj: Partial<TargetItem>, key: keyof TargetItem) =>
      JSON.stringify(latest[key]) === JSON.stringify(obj[key]);
    if (fields.every(key => same(patch, key))) return latest;
    if (!fields.every(key => same(base, key))) throw error;
    return put(latest.updated_at);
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
    payload: OutboundApprovePayload
  ): Promise<{ approved: boolean; changed?: boolean; preview?: OutboundPreview; error?: string }> => {
    let res: Response;
    try {
      res = await fetch(`${BASE}/outbound/approve`, {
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
  listTargets: () => req<{ items: TargetItem[] }>('GET', '/targets'),
  getTarget: (id: string) => req<TargetItem>('GET', `/targets/${enc(id)}`),
  createTarget: (payload: {
    company: string;
    role?: string;
    deadline?: string;
    url?: string;
    posting_text?: string;
    questions_raw?: string;
  }) => req<TargetItem>('POST', '/targets', payload),
  createTargetFromUrl: (payload: {
    url?: string;
    company?: string;
    role?: string;
    deadline?: string;
    posting_text?: string;
    questions_raw?: string;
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
        hint: string;
      };
      target?: TargetItem;
      collected?: any;
      steps?: string[];
    }>('POST', '/targets/from-url', payload),
  updateTarget,
  deleteTarget: (id: string) => req<{ deleted: string }>('DELETE', `/targets/${enc(id)}`),
  collectTargetIntel: (id: string) => req<{ collected: any; target: TargetItem }>('POST', `/targets/${enc(id)}/collect-intel`, {}),
  rebuildTargetDocs: (id: string, reset = false) =>
    req<TargetItem>('POST', `/targets/${enc(id)}/rebuild-docs`, { reset }),

  // Outputs
  createOutput: (targetId: string, payload: { kind: string; title: string; limit_chars?: number | null; content?: any }) =>
    req<OutputItem>('POST', `/targets/${enc(targetId)}/outputs`, payload),
  updateOutput: (id: string, patch: Partial<OutputItem> & { expected_updated_at?: string }) =>
    req<OutputItem>('PUT', `/outputs/${enc(id)}`, patch),
  deleteOutput: (id: string) => req<{ deleted: string }>('DELETE', `/outputs/${enc(id)}`),

  // Chat
  getChat: (key: string) => req<ChatSession>('GET', `/chat?key=${enc(key)}`),
  resetChat: (key: string) => req<ChatSession>('DELETE', `/chat?key=${enc(key)}`),
  cancelAI: (runId: string) => {
    const ctrl = activeStreamControllers.get(runId);
    return req<{ cancelled: boolean }>('POST', `/ai/cancel/${enc(runId)}`, {})
      .catch(() => ({ cancelled: false }))
      .finally(() => {
        if (ctrl) {
          try {
            ctrl.abort();
          } catch {
            // ignore
          }
        }
      });
  },
  detachStream: (scopeKey: string, runId?: string | null) => {
    const scopeCtrl = activeScopeControllers.get(scopeKey);
    const runCtrl = runId ? activeStreamControllers.get(runId) : undefined;
    for (const c of [runCtrl, scopeCtrl]) {
      if (c) {
        detachedControllers.add(c);
        try {
          c.abort();
        } catch {
          // ignore
        }
      }
    }
    notifyBgRunActivity();
  },
  cancelStream: (scopeKey: string, runId?: string | null) => {
    const scopeCtrl = activeScopeControllers.get(scopeKey);
    const runCtrl = runId ? activeStreamControllers.get(runId) : undefined;
    const reqP = runId
      ? req<{ cancelled: boolean }>('POST', `/ai/cancel/${enc(runId)}`, {}).catch(() => ({ cancelled: false }))
      : Promise.resolve({ cancelled: true });
    return reqP.finally(() => {
      for (const c of [runCtrl, scopeCtrl]) {
        if (c) {
          try {
            c.abort();
          } catch {
            // ignore
          }
        }
      }
    });
  },

  // RLHF (1단계 합격작 문체 선별 · 2단계 내 초안 피드백)
  listRlhfCorpus: (params: Record<string, string | number | undefined>) => {
    const qs = Object.entries(params)
      .filter(([, v]) => v !== undefined && v !== '')
      .map(([k, v]) => `${enc(k)}=${enc(String(v))}`)
      .join('&');
    return req<CorpusListResponse>('GET', `/rlhf/corpus${qs ? '?' + qs : ''}`);
  },
  getRlhfCorpusItem: (itemKey: string) => req<CorpusDetail>('GET', `/rlhf/corpus/${enc(itemKey)}`),
  saveRlhfCorpusReview: (
    itemKey: string,
    payload: { rating: '' | 'like' | 'dislike' | 'skip'; highlights: RlhfHighlight[]; note: string }
  ) =>
    req<{
      item_key: string;
      rating: '' | 'like' | 'dislike' | 'skip';
      highlights: RlhfHighlight[];
      note: string;
      updated_at: string;
    }>('PUT', `/rlhf/corpus/${enc(itemKey)}`, payload),
  getRlhfProfile: () => req<RlhfProfile>('GET', '/rlhf/profile'),
  listDraftFeedback: (outputId?: string) =>
    req<{ items: DraftFeedbackItem[] }>('GET', outputId ? `/rlhf/draft-feedback?output_id=${enc(outputId)}` : '/rlhf/draft-feedback'),
  addDraftFeedback: (payload: Partial<DraftFeedbackItem>) => req<DraftFeedbackItem>('POST', '/rlhf/draft-feedback', payload),
  deleteDraftFeedback: (id: string) => req<{ deleted: string }>('DELETE', `/rlhf/draft-feedback/${enc(id)}`),

  // Export
  downloadExport: async (kind: 'resume-pdf' | 'resume-html' | 'portfolio-pdf' | 'portfolio-html', outputId: string, filename: string) => {
    const endpoint = `${BASE}/export/${kind}/${enc(outputId)}`;
    if (kind.endsWith('-html')) {
      window.open(endpoint, '_blank', 'noopener');
      return;
    }
    if (nativeBridge.isMacApp()) {
      nativeBridge.post({ action: 'downloadUrl', url: endpoint, filename });
      return;
    }
    const fallbackHint = 'PDF를 만들지 못했어요. 대신 미리 보기에서 브라우저의 인쇄(Mac은 ⌘P · 윈도우는 Ctrl+P)로 PDF로 저장할 수 있어요.';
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

export interface StreamPayload {
  mode: 'source_chat' | 'target_intel' | 'write';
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
  style_type_id?: string;
  decision_type_id?: string;
  cover_plan?: import('./types_decisions').CoverPlanData | null;
  exclude_items?: string[];
}

export function getRequestMaterials(payload: StreamPayload): Promise<RequestMaterialPreview> {
  return req<RequestMaterialPreview>('POST', '/ai/preview', payload);
}

const activeStreamControllers = new Map<string, AbortController>();
const activeScopeControllers = new Map<string, AbortController>();
const detachedControllers = new WeakSet<AbortController>();

export async function streamAI(
  payload: StreamPayload,
  handlers: {
    onMeta?: (m: { run_id: string; agent: string }) => void;
    onDelta?: (chunk: string) => void;
    onStatus?: (msg: string) => void;
    onReset?: () => void;
    onDone?: (res: { run_id: string; text: string; patches: ChatPatch[]; chat: ChatSession; incomplete?: boolean }) => void;
    onError?: (err: { message: string; cancelled?: boolean; approvalDeclined?: boolean; chat?: ChatSession; patches?: ChatPatch[] }) => void;
  },
  _retried = false
): Promise<void> {
  let settled = false;
  const ctrl = new AbortController();
  const scopeKey = payload.scope_key;
  activeScopeControllers.set(scopeKey, ctrl);
  let boundRunId: string | null = null;
  const cleanup = () => {
    if (boundRunId) {
      activeStreamControllers.delete(boundRunId);
      boundRunId = null;
    }
    if (activeScopeControllers.get(scopeKey) === ctrl) {
      activeScopeControllers.delete(scopeKey);
    }
  };
  const finishDone = (parsed: any) => {
    if (settled) return;
    settled = true;
    cleanup();
    if (parsed?.run_id) {
      fetch(`${BASE}/ai/runs/${enc(String(parsed.run_id))}/ack`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: '{}',
      }).catch(() => {});
    }
    notifyBgRunActivity();
    handlers.onDone?.(parsed);
  };
  const finishErr = (err: { message: string; cancelled?: boolean; approvalDeclined?: boolean; chat?: ChatSession; patches?: ChatPatch[] }) => {
    if (settled) return;
    settled = true;
    cleanup();
    notifyBgRunActivity();
    handlers.onError?.(err);
  };

  let res: Response;
  try {
    res = await fetch(`${BASE}/ai/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
      body: JSON.stringify(payload),
      signal: ctrl.signal,
    });
  } catch (e: any) {
    if (ctrl.signal.aborted) {
      if (detachedControllers.has(ctrl)) {
        settled = true;
        cleanup();
        return;
      }
      finishErr({ message: '응답을 중단했어요.', cancelled: true });
      return;
    }
    finishErr({
      message: normalizeNetworkError(
        e,
        '커리어 스튜디오 서버에 연결하지 못했어요. 프로그램이 켜져 있는지 확인해 주세요.'
      ).message,
    });
    return;
  }

  if (!res.ok || !res.body) {
    let msg = `AI 요청을 처리하지 못했어요 (${res.status}).`;
    let j: any = null;
    try {
      j = await res.json();
      if (j?.error) msg = j.error;
    } catch {
      // ignore
    }
    if (
      res.status === 400 &&
      j?.code === 'agent_not_installed' &&
      !_retried &&
      missingAgentHandler
    ) {
      cleanup();
      const recovered = await missingAgentHandler({
        agent_id: j.agent_id || 'claude',
        agent_name: j.agent_name || 'AI',
        error: j.error,
        install_guide: j.install_guide,
        installed_alternatives: j.installed_alternatives,
        platform: j.platform,
      });
      if (recovered) {
        const nextPayload = { ...payload };
        delete nextPayload.agent;
        return streamAI(nextPayload, handlers, true);
      }
      finishErr({
        message: j.error || '고른 AI가 아직 깔려 있지 않아요. AI 없이 손으로 직접 쓸 수 있어요.',
        cancelled: true,
        approvalDeclined: true,
      });
      return;
    }
    if (
      res.status === 428 &&
      j?.code === 'need_approval' &&
      j?.preview &&
      !_retried &&
      outboundApprovalHandler
    ) {
      cleanup();
      const ok = await requestOutboundApproval(j.preview as OutboundPreview);
      if (ok) {
        return streamAI(payload, handlers, true);
      }
      finishErr({ message: '승인하지 않아 보내지 않았어요.', cancelled: true, approvalDeclined: true });
      return;
    }
    finishErr({ message: msg });
    return;
  }

  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx: number;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const frame = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        let evName = 'message';
        let dataStr = '';
        for (const ln of frame.split('\n')) {
          if (ln.startsWith('event:')) evName = ln.slice(6).trim();
          else if (ln.startsWith('data:')) dataStr += ln.slice(5).trim();
        }
        if (!dataStr) continue;
        try {
          const parsed = JSON.parse(dataStr);
          if (evName === 'meta') {
            if (parsed.run_id) {
              boundRunId = parsed.run_id;
              activeStreamControllers.set(parsed.run_id, ctrl);
            }
            notifyBgRunActivity();
            handlers.onMeta?.(parsed);
          } else if (evName === 'delta') handlers.onDelta?.(parsed.text || '');
          else if (evName === 'status') handlers.onStatus?.(parsed.message || '');
          else if (evName === 'reset') handlers.onReset?.();
          else if (evName === 'done') finishDone(parsed);
          else if (evName === 'error') finishErr(parsed);
        } catch {
          // ignore malformed frame
        }
      }
    }
  } catch (e: any) {
    if (ctrl.signal.aborted) {
      if (detachedControllers.has(ctrl)) {
        settled = true;
        cleanup();
        return;
      }
      finishErr({ message: '응답을 중단했어요.', cancelled: true });
      return;
    }
    finishErr({ message: translateClientError(e?.message, '응답을 받는 도중 연결이 끊겼어요. 잠시 뒤 다시 확인해 주세요.') });
    return;
  }

  if (!settled) {
    finishErr({ message: '응답이 끝나기 전에 연결이 끊겼어요. 잠시 뒤 다시 해 보기를 눌러 주세요.' });
  }
}
