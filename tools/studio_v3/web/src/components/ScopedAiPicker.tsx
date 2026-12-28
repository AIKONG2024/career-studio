import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';
import { req } from '../api';
import type { AgentInfo, ChatMessage, V3Settings } from '../types';
import type { OutboundDestination } from '../types_outbound';
import { useBgRuns } from '../utils/bgRunsStore';
import { choiceFor, setChoice, subscribeChoice } from '../utils/aiChoice';
import { AiChoiceControl, SHORT_NAMES, type AiChoice, type AiChoiceControlProps } from './AiChoiceControl';
import { normalizeAiOptions, type AgentsModelsResponse, type AiAgentId, type CliModelsState } from './AiModelSettingsSection';

type Catalog = Pick<AiChoiceControlProps, 'agents' | 'defaults' | 'models' | 'onLoad'> & {
  status: Partial<Record<AiAgentId, 'loading' | 'failed' | 'ready'>>;
};
const Context = createContext<(Catalog & { agent: AiAgentId }) | null>(null);

function agentOf(agent: string): AiAgentId {
  return agent === 'codex' || agent === 'gemini' ? agent : 'claude';
}

/** 기본 연결은 설정 한 곳에서만 바뀐다. 모델 목록은 이 창에서 처음 선택기를 열 때만 읽는다. */
export function AiChoiceProvider({ settings, agents, children }: {
  settings: V3Settings; agents: AgentInfo[]; children: ReactNode;
}) {
  const [models, setModels] = useState<Partial<CliModelsState>>({});
  const [status, setStatus] = useState<Catalog['status']>({});
  const requests = useRef(new Map<AiAgentId, AbortController>());
  const expires = useRef(new Map<AiAgentId, number>());
  const defaults = useMemo(() => normalizeAiOptions(settings.ai_options), [settings.ai_options]);
  const onLoad = useCallback(async (refresh = false, id?: AiAgentId) => {
    if (!id) return;
    const active = requests.current;
    if (!refresh && (active.has(id) || Date.now() < (expires.current.get(id) || 0))) return;
    active.get(id)?.abort();
    const controller = new AbortController();
    active.set(id, controller);
    expires.current.delete(id);
    setStatus(prev => ({ ...prev, [id]: 'loading' }));
    try {
      const url = '/agents/models?agent=' + id + (refresh ? '&refresh=1' : '');
      const data = await req<Partial<AgentsModelsResponse>>('GET', url, undefined, controller.signal);
      const catalog = data?.models?.[id];
      if (!catalog || !Array.isArray(catalog.models)) throw new Error();
      if (controller.signal.aborted) return;
      setModels(prev => ({ ...prev, [id]: catalog }));
      setStatus(prev => ({ ...prev, [id]: 'ready' }));
      expires.current.set(id, Date.now() + (catalog.models.length ? 300_000 : 12_000));
    } catch {
      if (!controller.signal.aborted) setStatus(prev => ({ ...prev, [id]: 'failed' }));
    } finally {
      if (active.get(id) === controller) active.delete(id);
    }
  }, []);
  useEffect(() => {
    const active = requests.current;
    const cache = expires.current;
    setStatus({});
    setModels({});
    return () => {
      active.forEach(controller => controller.abort());
      active.clear();
      cache.clear();
    };
  }, [agents]);
  const context = useMemo(() => ({
    agent: agentOf(settings.agent), agents, defaults, models, status, onLoad,
  }), [settings.agent, agents, defaults, models, status, onLoad]);
  return <Context.Provider value={context}>{children}</Context.Provider>;
}

export function useAiChoice(scopeKey: string) {
  return useSyncExternalStore(subscribeChoice, () => choiceFor(scopeKey), () => null);
}

export function useScopedAgent(scopeKey: string, fallback: string) {
  return useAiChoice(scopeKey)?.agent ?? fallback;
}

function scopeLabel(key: string) {
  if (key.startsWith('source:')) return '이 경험에만';
  if (key.startsWith('style:')) return '이 회사의 추천에만';
  if (key === 'new_target') return '새로 만들 지원서에만';
  return '이 지원서 전체';
}

/** 받은 응답에는 제공자가 돌려준 이름만 붙인다. 이후의 선택이나 현재 기본값을 가져오지 않는다. */
export function ReplyModel({ message }: { message: ChatMessage }) {
  if (message.role !== 'assistant' || !message.agent) return null;
  const provider = SHORT_NAMES[message.agent as AiAgentId] || 'AI';
  const name = message.model?.trim();
  const label = name ? provider + ' · ' + name : provider + ' 응답';
  return <span className="aic-reply" title={name ? '답한 모델 · ' + label : provider + '에서 모델 이름을 보내지 않았어요.'}>
    {label}
  </span>;
}

type Props = { scopeKey: string; disabled?: boolean };

export function ScopedAiPicker({ scopeKey, disabled }: Props) {
  const config = useContext(Context);
  const local = useAiChoice(scopeKey);
  const { active } = useBgRuns();
  const running = active.some(run => !!run.run_id && (run.mode === 'source_chat'
    ? scopeKey === 'source:' + run.source_id : scopeKey === 'target:' + run.target_id));
  if (!scopeKey || !config) return null;
  const value = local ?? { agent: config.agent, ...config.defaults[config.agent] };
  return <AiChoiceControl key={scopeKey} {...config} value={value}
    loading={config.status[value.agent] === 'loading'} failed={config.status[value.agent] === 'failed'} custom={!!local} disabled={disabled || running}
    disabledReason={running ? '진행 중인 작업이 끝나면 바꿀 수 있어요' : undefined}
    scopeLabel={scopeLabel(scopeKey)} variant="chat" onChange={next => setChoice(scopeKey, next)} />;
}

/** 승인 전에는 선택을 창 안에서만 바꾼다. 보낼 곳은 서버가 다시 잰 값 그대로다. */
export function ApprovalAiPicker({ scopeKey, destination, disabled, custom, onChange, onEditing }: Props & {
  destination: OutboundDestination; custom: boolean; onEditing: (editing: boolean) => void; onChange: (choice: AiChoice | null) => void;
}) {
  const config = useContext(Context);
  if (!config || !scopeKey) return null;
  const value = { agent: agentOf(destination.agent_id), model: destination.model || '', effort: destination.effort || '' };
  return <AiChoiceControl {...config} value={value}
    loading={config.status[value.agent] === 'loading'} failed={config.status[value.agent] === 'failed'} custom={custom} disabled={disabled}
    scopeLabel={scopeLabel(scopeKey)} variant="approval" onChange={onChange} onEditing={onEditing} />;
}
