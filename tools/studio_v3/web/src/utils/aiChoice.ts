import type { AiChoice } from '../components/AiChoiceControl';
import type { OutboundPreview } from '../types_outbound';

// 이 창에서 고른 연결만 둔다. 보내는 내용과 승인 여부는 저장하지 않는다.
const selections = new Map<string, AiChoice>();
const listeners = new Set<() => void>();
export const choiceFor = (scope: string) => selections.get(scope) ?? null;
export function subscribeChoice(notify: () => void) {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
}

export function setChoice(scope: string, value: AiChoice | null) {
  if (!scope) return;
  if (value) selections.set(scope, { ...value });
  else if (!selections.delete(scope)) return;
  for (const notify of listeners) notify();
}

/** Gemini의 세기가 모델명에 들어 있으면 서버가 빈 세기 대신 확정한 값을 돌려준다. */
export function matchesChoice(wanted?: AiChoice | null, effective?: AiChoice | null) {
  if (!wanted || !effective) return !wanted && !effective;
  return wanted.agent === effective.agent && wanted.model === effective.model &&
    (wanted.effort === effective.effort || (wanted.agent === 'gemini' && !wanted.effort &&
      Boolean(effective.effort) && wanted.model.toLowerCase().endsWith('-' + effective.effort)));
}

export function clearChoices() {
  selections.clear();
  for (const notify of listeners) notify();
}
if (typeof window !== 'undefined') window.addEventListener('jaso:data-restored', clearChoices);

export const styleScope = (company: string, target?: string) => target
  ? 'target:' + target
  : company?.trim() ? 'style:' + company.trim().normalize('NFC').toLowerCase() : '';

export interface AiParameters {
  agent?: string;
  ai_choice?: AiChoice;
  mode?: string;
  target_id?: string;
  source_id?: string;
  scope_key?: string;
  company?: string;
  request_key?: string;
}

export const STREAM = '/ai/stream';
const COVER = '/rlhf/references/recommend-ai';
const DOCUMENT = '/rlhf/doc-references/recommend-ai';

export function scopeFor(path: string, body: AiParameters): string {
  if (path === STREAM || path === '/ai/preview') {
    if (body.mode === 'source_chat' || body.source_id && !body.mode) {
      return body.source_id ? 'source:' + body.source_id : '';
    }
    const id = body.target_id || body.scope_key?.match(/^target:([^:]+):/)?.[1];
    return id ? 'target:' + id : '';
  }
  if (path === COVER || path === DOCUMENT) return styleScope(body.company || '', body.target_id);
  if (path === '/targets/from-url') return 'new_target';
  const match = path.match(/^\/targets\/([^/]+)\/(?:collect-intel|intel-sources\/from-url)$/);
  return match ? 'target:' + decodeURIComponent(match[1]) : '';
}

export function applyChoice<T extends AiParameters>(body: T, choice: AiChoice | null): T {
  const copy = { ...body };
  if (!choice) {
    delete copy.ai_choice;
    delete copy.agent;
  } else {
    copy.agent = choice.agent;
    copy.ai_choice = { ...choice };
  }
  return copy;
}

export function withSelection<T extends AiParameters>(path: string, body: T): T {
  if (!body || body.ai_choice) return body;
  const value = choiceFor(scopeFor(path, body));
  return value ? applyChoice(body, value) : body;
}

/** 공고 한 건에 쓴 연결은 새 지원서로만 이어진다. */
export function transferSelection(body: AiParameters, targetId?: string) {
  if (!targetId || !body?.ai_choice) return;
  const choice = body.ai_choice;
  if (!choiceFor('target:' + targetId)) setChoice('target:' + targetId, choice);
  const current = choiceFor('new_target');
  if (current && current.agent === choice.agent && current.model === choice.model && current.effort === choice.effort) {
    setChoice('new_target', null);
  }
}

export interface ApprovalEditor {
  scopeKey: string;
  required: boolean;
  preview: (choice: AiChoice | null, signal?: AbortSignal) => Promise<OutboundPreview>;
  accepted: (reviewed: OutboundPreview) => void;
}

// 서버에서 받은 미리 보기와 이 창의 콜백을 분리한다. 창이 닫히면 요청 본문도 함께 회수된다.
const editors = new WeakMap<OutboundPreview, ApprovalEditor>();
export function editorFor(preview?: OutboundPreview | null) {
  return preview ? editors.get(preview) : undefined;
}

export type RequestPreview = (args: object, signal?: AbortSignal) => Promise<OutboundPreview>;

/** 승인 창마다 처음 보낸 요청을 따로 보관한다. 미리 보기 요청에는 승인이나 실행 권한이 없다. */
export function editApproval<T extends AiParameters>(path: string, body: T, first: OutboundPreview,
                                                    required: boolean, read: RequestPreview) {
  const scopeKey = scopeFor(path, body);
  const initial = choiceFor(scopeKey);
  const context = { scope: first.scope, scope_id: first.scope_id };
  let sequence = 0;
  let reviewed = 0;
  const original = { ...first };
  let latest = original;
  let accepted: OutboundPreview | undefined;
  const editor: ApprovalEditor = {
    scopeKey, required,
    async preview(choice, signal) {
      const revision = ++sequence;
      accepted = undefined;
      const changed = applyChoice(body, choice);
      let request: object;
      if (path === STREAM) {
        request = { ...context, ...applyChoice({}, choice),
          request_body: { ...body, request_key: body.request_key || first.request_key } };
      } else if (path === COVER || path === DOCUMENT) {
        request = { ...context, recommendation: path === COVER ? 'cover' : 'document', materials: changed };
      } else {
        request = path === '/targets/from-url' ? { ...changed, ...context } : { ...context, ...applyChoice({}, choice) };
      }
      const next = await read(request, signal);
      if (signal?.aborted || revision !== sequence) throw new DOMException('Aborted', 'AbortError');
      const dest = next.destination;
      if (next.scope !== first.scope || next.scope_id !== first.scope_id || !next.digest ||
          next.approve_payload?.digest !== next.digest || (path === STREAM && !next.request_key) ||
          next.approve_payload.scope !== context.scope || next.approve_payload.scope_id !== context.scope_id ||
          !matchesChoice(choice, next.approve_payload.ai_choice) ||
          (choice && (dest?.agent_id !== choice.agent || dest.model !== choice.model ||
            dest.effort !== next.approve_payload.ai_choice?.effort))) {
        throw new Error('고른 AI와 보낼 자료를 확인할 수 없어요. 창을 닫고 다시 시도해 주세요.');
      }
      reviewed = revision;
      latest = next;
      editors.set(next, editor);
      return next;
    },
    accepted(value) {
      if (sequence === reviewed && value === latest) accepted = latest;
    },
  };
  const editable = scopeKey && first.destination?.uses_ai !== false && !path.endsWith('/intel-sources/from-url');
  if (editable) editors.set(original, editor);
  return {
    preview: original,
    result(): T {
      if (sequence !== reviewed || (!accepted && latest !== original)) throw new Error('마지막으로 확인한 모델과 승인한 모델이 달라요.');
      if (!accepted || accepted === original) return body;
      const choice = accepted.approve_payload.ai_choice ?? null;
      // 대기열 앞의 창을 처리하는 사이 다른 곳에서 바꾼 선택은 덮어쓰지 않는다.
      if (choiceFor(scopeKey) === initial) setChoice(scopeKey, choice);
      const next = applyChoice(body, choice);
      if (path === STREAM) {
        next.agent = accepted.destination.agent_id;
        next.request_key = accepted.request_key;
      }
      return next;
    },
  };
}
