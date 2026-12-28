import type { ChatPatch, ChatSession } from '../types';
import type { AiParameters } from './aiChoice';
import type { OutboundPreview } from '../types_outbound';
import { materialExplanation } from './materialPrivacy.ts';
import { SseParser, type SseFrame } from './sseParser.ts';

export interface StreamHandlers {
  onMeta?: (m: { run_id: string; agent: string; last_seconds?: number }) => void;
  onDelta?: (chunk: string) => void;
  onStatus?: (msg: string) => void;
  /** 보내기 승인 창이 떠 있는 동안 true */
  onApprovalWait?: (waiting: boolean) => void;
  onReset?: () => void;
  onDone?: (res: { run_id: string; text: string; patches: ChatPatch[]; chat: ChatSession; incomplete?: boolean }) => void;
  onError?: (err: {
    message: string;
    code?: string;
    cancelled?: boolean;
    approvalDeclined?: boolean;
    run_id?: string;
    chat?: ChatSession;
    patches?: ChatPatch[];
  }) => void;
}

export interface StreamIdentity {
  scope_key: string;
  agent?: string;
  mode?: string;
  target_id?: string;
  source_id?: string;
  output_id?: string;
}

export interface StreamPresence {
  meta: (id: string, agent: string) => void;
  status: (text: string) => void;
  append: (text: string) => void;
  reset: () => void;
  end: (terminal: boolean) => void;
}

export interface StreamClientDeps {
  trackStream?: (identity: StreamIdentity) => StreamPresence;
  base: string;
  fetchImpl?: typeof fetch;
  enc: (s: string) => string;
  notifyBgRunActivity: () => void;
  isForeground?: (scope: string) => boolean;
  translateClientError: (rawMsg: unknown, fallback?: string) => string;
  normalizeNetworkError: (e: any, fallback: string) => Error;
  cancelRemoteRun: (runId: string) => Promise<{ cancelled: boolean }>;
  hasMissingAgentHandler: () => boolean;
  onMissingAgent: (info: {
    agent_id: string;
    agent_name: string;
    error?: string;
    install_guide?: any;
    installed_alternatives?: { id: string; name: string }[];
    platform?: 'mac' | 'windows' | 'other';
  }) => Promise<boolean>;
  hasOutboundApprovalHandler: () => boolean;
  requestOutboundApproval: (preview: OutboundPreview, signal: AbortSignal, body: AiParameters) => Promise<boolean | AiParameters>;
  resetChoice?: (body: AiParameters) => void;
}

export function createStreamClient(deps: StreamClientDeps) {
  const activeStreamControllers = new Map<string, AbortController>();
  const activeScopeControllers = new Map<string, Set<AbortController>>();
  const activeScopeRunIds = new Map<string, string>();
  const controllerRunIds = new WeakMap<AbortController, string>();
  const detachedControllers = new WeakSet<AbortController>();
  const waitingForUser = new WeakSet<AbortController>();
  // 화면에서 분리한 스트림은 일부만 이어서 읽는다. 서버의 실행 자체는 끊지 않는다.
  const readers = new Set<AbortController>();
  const getFetch = () => deps.fetchImpl || globalThis.fetch;

  const abortController = (ctrl?: AbortController) => {
    if (!ctrl) return;
    try {
      ctrl.abort();
    } catch {
      // ignore
    }
  };

  const registerScopeCtrl = (scopeKey: string, ctrl: AbortController) => {
    let set = activeScopeControllers.get(scopeKey);
    if (!set) {
      set = new Set();
      activeScopeControllers.set(scopeKey, set);
    }
    set.add(ctrl);
  };

  const unregisterScopeCtrl = (scopeKey: string, ctrl: AbortController) => {
    const set = activeScopeControllers.get(scopeKey);
    if (!set) return;
    set.delete(ctrl);
    if (set.size === 0) {
      activeScopeControllers.delete(scopeKey);
      activeScopeRunIds.delete(scopeKey);
    }
  };

  const cancelAI = (runId: string) => {
    const ctrl = activeStreamControllers.get(runId);
    return deps
      .cancelRemoteRun(runId)
      .catch(() => ({ cancelled: false }))
      .finally(() => abortController(ctrl));
  };

  const detachStream = (scopeKey: string, runId?: string | null) => {
    const scopeCtrls = activeScopeControllers.get(scopeKey);
    const effectiveRunId = runId || activeScopeRunIds.get(scopeKey) || null;
    const runCtrl = effectiveRunId ? activeStreamControllers.get(effectiveRunId) : undefined;
    const targets = new Set<AbortController>();
    if (runCtrl) targets.add(runCtrl);
    if (scopeCtrls) {
      for (const c of scopeCtrls) {
        if (!runId || controllerRunIds.get(c) === runId) {
          targets.add(c);
        }
      }
    }
    for (const c of targets) {
      detachedControllers.add(c);
      if (!deps.trackStream || waitingForUser.has(c)) {
        abortController(c);
      } else {
        readers.add(c);
        if (readers.size > 2) {
          const oldest = readers.values().next().value;
          if (oldest) {
            readers.delete(oldest);
            abortController(oldest);
          }
        }
      }
    }
    deps.notifyBgRunActivity();
  };

  const cancelStream = (scopeKey: string, runId?: string | null) => {
    const scopeCtrls = activeScopeControllers.get(scopeKey);
    const explicitRunId = runId || null;
    const effectiveRunId = explicitRunId || activeScopeRunIds.get(scopeKey) || null;
    const runCtrl = effectiveRunId ? activeStreamControllers.get(effectiveRunId) : undefined;
    const targets = new Set<AbortController>();
    if (runCtrl) targets.add(runCtrl);
    if (scopeCtrls) {
      for (const c of scopeCtrls) {
        // 명시된 옛 runId 를 취소할 때는 다른 runId 로 이미 시작된 새 스트림을 함께 끊지 않는다
        if (!explicitRunId || controllerRunIds.get(c) === explicitRunId) {
          targets.add(c);
        }
      }
    }
    const reqP = effectiveRunId
      ? deps.cancelRemoteRun(effectiveRunId).catch(() => ({ cancelled: false }))
      : Promise.resolve({ cancelled: true });
    return reqP.finally(() => {
      for (const c of targets) {
        abortController(c);
      }
    });
  };

  async function streamAI<TPayload extends { scope_key: string; agent?: string; request_key?: string }>(
    payload: TPayload,
    handlers: StreamHandlers,
    _retried = false,
    approvedOnce = _retried
  ): Promise<void> {
    let settled = false;
    const ctrl = new AbortController();
    const scopeKey = payload.scope_key;
    registerScopeCtrl(scopeKey, ctrl);
    let boundRunId: string | null = null;
    const detached = () => detachedControllers.has(ctrl);
    const presence = deps.trackStream?.(payload);

    const cleanup = (terminal = false) => {
      readers.delete(ctrl);
      presence?.end(terminal);
      if (boundRunId) {
        if (activeStreamControllers.get(boundRunId) === ctrl) {
          activeStreamControllers.delete(boundRunId);
        }
        if (activeScopeRunIds.get(scopeKey) === boundRunId) {
          activeScopeRunIds.delete(scopeKey);
        }
        boundRunId = null;
      }
      unregisterScopeCtrl(scopeKey, ctrl);
    };

    const handleAborted = (): boolean => {
      if (!ctrl.signal.aborted) return false;
      if (detachedControllers.has(ctrl)) {
        settled = true;
        cleanup();
        return true;
      }
      const rid = boundRunId || undefined;
      finishErr({ message: '응답을 중단했어요.', cancelled: true, ...(rid ? { run_id: rid } : {}) });
      return true;
    };

    // 실제로 열린 대화에 최종 응답을 전달했을 때만 알림을 읽은 것으로 처리한다.
    // 끊김, 이전 요청의 취소, 로컬 오류는 뒤에서 완료될 수 있다.
    const acknowledge = (rid?: string) => {
      if (!rid || ctrl.signal.aborted || (deps.isForeground && !deps.isForeground(scopeKey))) return;
      getFetch()(`${deps.base}/ai/runs/${deps.enc(rid)}/ack`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: '{}',
      }).catch(() => {});
    };

    const finishDone = (parsed: any) => {
      if (settled) return;
      settled = true;
      const rid = boundRunId || parsed?.run_id;
      cleanup(true);
      deps.notifyBgRunActivity();
      if (detached()) return;
      handlers.onDone?.(parsed);
      if (handlers.onDone) acknowledge(rid);
    };

    const finishErr = (err: {
      message: string;
      code?: string;
      cancelled?: boolean;
      approvalDeclined?: boolean;
      run_id?: string;
      chat?: ChatSession;
      patches?: ChatPatch[];
    }, terminal = false) => {
      if (settled) return;
      settled = true;
      const rid = err.run_id || boundRunId || undefined;
      cleanup(terminal);
      deps.notifyBgRunActivity();
      if (detached()) return;
      handlers.onError?.(rid ? { ...err, run_id: rid } : err);
      if (terminal && handlers.onError && !err.cancelled) acknowledge(rid);
    };

    let res: Response;
    try {
      res = await getFetch()(`${deps.base}/ai/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' },
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
    } catch (e: any) {
      if (handleAborted()) return;
      finishErr({
        message: deps.normalizeNetworkError(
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
        msg = materialExplanation(j) || (j?.error ? deps.translateClientError(j.error, msg) : msg);
      } catch {
        // ignore non-JSON body
      }
      if (handleAborted()) return;
      // 화면을 떠난 요청으로 승인 창을 새로 열거나 자동으로 다시 보내지 않는다.
      if (detached()) {
        cleanup();
        deps.notifyBgRunActivity();
        return;
      }

      if (
        res.status === 400 &&
        j?.code === 'agent_not_installed' &&
        !_retried &&
        deps.hasMissingAgentHandler()
      ) {
        // 설치 안내 창이 열려 있는 동안에도 detachStream/cancelStream 이 ctrl 을 찾을 수 있게 유지한다
        waitingForUser.add(ctrl);
        let recovered = false;
        let stopWaiting: (() => void) | undefined;
        try {
          const abortP = new Promise<boolean>(resolve => {
            stopWaiting = () => resolve(false);
            if (ctrl.signal.aborted) stopWaiting();
            else ctrl.signal.addEventListener('abort', stopWaiting, { once: true });
          });
          recovered = await Promise.race([
            deps.onMissingAgent({
              agent_id: j.agent_id || 'claude',
              agent_name: j.agent_name || 'AI',
              error: j.error,
              install_guide: j.install_guide,
              installed_alternatives: j.installed_alternatives,
              platform: j.platform,
            }),
            abortP,
          ]);
        } catch {
          if (!handleAborted()) finishErr({ message: 'AI 연결 상태를 확인하지 못했어요.', approvalDeclined: true });
          return;
        } finally {
          if (stopWaiting) ctrl.signal.removeEventListener('abort', stopWaiting);
        }
        if (handleAborted()) return;
        if (recovered) {
          cleanup();
          const nextPayload = { ...payload };
          delete nextPayload.agent;
          if ('ai_choice' in nextPayload) {
            deps.resetChoice?.(payload);
            delete nextPayload.ai_choice;
          }
          return streamAI(nextPayload, handlers, true, approvedOnce);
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
        !approvedOnce &&
        deps.hasOutboundApprovalHandler()
      ) {
        // 승인 창이 열려 있는 동안 화면 이동(detach) 또는 중단(cancel) 시 모달을 닫고 즉시 빠져나온다
        waitingForUser.add(ctrl);
        handlers.onApprovalWait?.(true);
        let ok: boolean | AiParameters = false;
        let onAbort: (() => void) | null = null;
        try {
          const abortP = new Promise<boolean>((resolve) => {
            if (ctrl.signal.aborted) {
              resolve(false);
              return;
            }
            onAbort = () => resolve(false);
            ctrl.signal.addEventListener('abort', onAbort, { once: true });
          });
          ok = await Promise.race([
            deps.requestOutboundApproval(j.preview as OutboundPreview, ctrl.signal, payload),
            abortP,
          ]);
        } catch {
          if (!handleAborted()) finishErr({ message: '승인 결과를 확인하지 못해 보내지 않았어요.', approvalDeclined: true });
          return;
        } finally {
          if (onAbort) ctrl.signal.removeEventListener('abort', onAbort);
          handlers.onApprovalWait?.(false);
        }
        if (handleAborted()) return;
        if (ok) {
          cleanup();
          if (typeof ok === 'object') {
            const confirmed = ok as TPayload;
            const expected = confirmed.request_key || j.preview.request_key;
            return streamAI(expected ? { ...confirmed, request_key: expected } : confirmed, handlers, _retried, true);
          }
          const expected = payload.request_key || j.preview.request_key;
          return streamAI(expected ? { ...payload, request_key: expected } : payload, handlers, _retried, true);
        }
        finishErr({ message: '승인하지 않아 보내지 않았어요.', cancelled: true, approvalDeclined: true });
        return;
      }

      finishErr({ message: msg, code: j?.code });
      return;
    }

    if (handleAborted()) return;

    const reader = res.body.getReader();
    const dec = new TextDecoder();
    const parser = new SseParser();

    const dispatchFrame = (frame: SseFrame) => {
      if (settled) return;
      try {
        const parsed = JSON.parse(frame.data);
        if (frame.event === 'meta') {
          if (parsed?.run_id) {
            boundRunId = String(parsed.run_id);
            presence?.meta(boundRunId, parsed.agent || payload.agent || '');
            controllerRunIds.set(ctrl, boundRunId);
            activeStreamControllers.set(boundRunId, ctrl);
            if (activeScopeControllers.get(scopeKey)?.has(ctrl)) {
              activeScopeRunIds.set(scopeKey, boundRunId);
            }
          }
          deps.notifyBgRunActivity();
          if (!detached()) handlers.onMeta?.(parsed);
        } else if (frame.event === 'delta') {
          presence?.append(parsed?.text || '');
          if (!detached()) handlers.onDelta?.(parsed?.text || '');
        } else if (frame.event === 'status') {
          presence?.status(parsed?.message || '');
          if (!detached()) handlers.onStatus?.(parsed?.message || '');
        } else if (frame.event === 'reset') {
          presence?.reset();
          if (!detached()) handlers.onReset?.();
        } else if (frame.event === 'done') {
          finishDone(parsed);
        } else if (frame.event === 'error') {
          finishErr({
            ...parsed,
            message: deps.translateClientError(
              parsed?.message,
              parsed?.cancelled ? '응답을 중단했어요.' : 'AI가 답을 끝내지 못했어요.'
            ),
          }, true);
        }
      } catch {
        // ignore malformed/truncated frame; if no terminal event arrives, EOF below reports incomplete error
      }
    };

    try {
      while (!settled) {
        const { value, done } = await reader.read();
        if (handleAborted()) return;
        if (done) {
          const tail = dec.decode();
          if (tail) {
            for (const frame of parser.push(tail)) {
              dispatchFrame(frame);
              if (settled) break;
            }
          }
          if (!settled) {
            for (const frame of parser.flush()) {
              dispatchFrame(frame);
              if (settled) break;
            }
          }
          break;
        }
        const chunk = dec.decode(value, { stream: true });
        for (const frame of parser.push(chunk)) {
          dispatchFrame(frame);
          if (settled) break;
        }
      }
    } catch (e: any) {
      if (handleAborted()) return;
      finishErr({
        message: deps.translateClientError(
          e?.message,
          '응답을 받는 도중 연결이 끊겼어요. 잠시 뒤 다시 확인해 주세요.'
        ),
      });
      return;
    } finally {
      if (settled) {
        reader.cancel().catch(() => {});
      }
    }

    if (!settled) {
      if (handleAborted()) return;
      finishErr({ message: '응답이 끝나기 전에 연결이 끊겼어요. 잠시 뒤 다시 해 보기를 눌러 주세요.' });
    }
  }

  return { streamAI, cancelAI, detachStream, cancelStream };
}
