import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown, Lock, RefreshCw, X } from 'lucide-react';
import type { AgentInfo } from '../types';
import {
  AGENT_LABELS,
  DEFAULT_EFFORT,
  EFFORTS,
  SECTION_LABELS,
  cliModelText,
  cliSourceText,
  effortsForModel,
  patchForModel,
  selectableModels,
  validateAiModelName,
} from './AiModelSettingsSection';
import type { AiAgentId, CliModelItem, CliModelsState } from './AiModelSettingsSection';
import { Activity } from './motion/Activity';
import './AiChoiceControl.css';

export type AiChoice = { agent: AiAgentId; model: string; effort: string };

export interface AiChoiceControlProps {
  /** 지금 적용된 값 */
  value: AiChoice;
  /** 설정에 저장해 둔 AI마다의 값 */
  defaults: Record<AiAgentId, { model: string; effort: string }>;
  agents: AgentInfo[];
  models: Partial<CliModelsState> | null;
  loading: boolean;
  failed: boolean;
  /** 설정과 따로 정한 값이 적용돼 있는지 */
  custom: boolean;
  disabled?: boolean;
  disabledReason?: string;
  variant: 'chat' | 'approval';
  scopeLabel: string;
  /** null 은 설정 값으로 되돌리기 */
  onChange: (v: AiChoice | null) => void;
  onLoad: (refresh?: boolean, agent?: AiAgentId) => void;
  onEditing?: (editing: boolean) => void;
}

const AGENT_IDS: AiAgentId[] = ['claude', 'codex', 'gemini'];
export const SHORT_NAMES: Record<AiAgentId, string> = { claude: 'Claude', codex: 'Codex', gemini: 'Gemini' };
const CUSTOM = '__custom__';

/** 목록에서 이름이 안전한 모델만, 한 번씩 */
function safeModels(aid: AiAgentId, models: Partial<CliModelsState> | null): CliModelItem[] {
  const seen = new Set<string>();
  return selectableModels(aid, models?.[aid]).filter((m) => {
    if (!m.id || validateAiModelName(m.id) || seen.has(m.id)) return false;
    seen.add(m.id);
    return true;
  });
}

/** 손잡이에 보일 말. 모델을 비워 두면 무엇이 답할지 모르므로 이름을 짐작하지 않는다 */
function choiceText(value: AiChoice, models: CliModelItem[]) {
  const item = models.find((m) => m.id === value.model);
  const effort = effortsForModel(value.agent, value.model, models).fixed || value.effort;
  return {
    agent: SHORT_NAMES[value.agent],
    model: value.model ? item?.label || value.model : '기본 모델',
    effort: effort ? `세기 ${EFFORTS[effort]?.label || effort}` : '기본 세기',
  };
}

/** 방향키는 초점만 옮긴다. 값은 누를 때만 바뀐다 */
function moveFocus(event: React.KeyboardEvent<HTMLElement>) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
  if (!step) return;
  const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not([disabled])'));
  const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
  if (at < 0) return;
  event.preventDefault();
  buttons[(at + step + buttons.length) % buttons.length].focus();
}

export function AiChoiceControl({
  value, defaults, agents, models, loading, failed, custom, disabled = false, disabledReason = '지금은 바꿀 수 없어요', variant, scopeLabel, onChange, onLoad, onEditing,
}: AiChoiceControlProps) {
  const id = useId();
  const chat = variant === 'chat';
  const [open, setOpen] = useState(false);
  const [typing, setTyping] = useState(false);
  useEffect(() => { onEditing?.(open && typing); }, [onEditing, open, typing]);
  const [draft, setDraft] = useState('');
  const [draftError, setDraftError] = useState('');
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const modelRef = useRef<HTMLSelectElement | null>(null);
  const usedRef = useRef<HTMLElement | null>(null);

  const aid = value.agent;
  const list = safeModels(aid, models);
  const { efforts, fixed } = effortsForModel(aid, value.model, list);
  const effortNow = fixed || value.effort;
  const stray = Boolean(effortNow) && !efforts.includes(effortNow);
  const text = choiceText(value, list);
  const summary = `${text.agent} · ${text.model} · ${text.effort}`;
  const isInstalled = (a: AiAgentId) => agents.find((x) => x.id === a)?.installed ?? models?.[a]?.installed ?? true;
  const ready = isInstalled(aid);
  const locked = disabled || !ready;

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }, []);

  const toggle = () => {
    if (disabled) return;
    if (open) {
      close(false);
      return;
    }
    setTyping(false);
    setDraftError('');
    setOpen(true);
  };

  useEffect(() => {
    if (open) onLoad(undefined, aid);
  }, [open, aid, onLoad]);

  const commit = (next: AiChoice) => {
    if (disabled) return;
    if (next.agent === value.agent && next.model === value.model && next.effort === value.effort) return;
    usedRef.current = document.activeElement as HTMLElement | null;
    onChange(next);
  };

  const pickAgent = (next: AiAgentId) => {
    if (next === aid || !isInstalled(next)) return;
    const saved = defaults[next] || { model: '', effort: '' };
    const model = validateAiModelName(saved.model) ? '' : saved.model.trim();
    setTyping(false);
    setDraftError('');
    commit({ agent: next, ...patchForModel(next, saved, model, safeModels(next, models)) });
  };

  const pickModel = (model: string) => {
    if (model === CUSTOM) {
      setDraft(value.model);
      setDraftError('');
      setTyping(true);
      return;
    }
    setTyping(false);
    commit({ agent: aid, ...patchForModel(aid, value, model, list) });
  };

  const applyDraft = () => {
    const model = draft.trim();
    const error = model ? validateAiModelName(model) : '모델 이름을 적어 주세요.';
    setDraftError(error || '');
    if (error) return;
    modelRef.current?.focus();
    pickModel(model);
  };

  // 채팅에서는 작업이 시작되면 닫는다. 승인 창에서는 미리보기를 다시 받는 동안 펼친 채 잠근다
  useEffect(() => {
    if (disabled && chat) setOpen(false);
    // 잠긴 사이 초점을 잃었으면 방금 쓰던 자리로 돌려준다
    if (!disabled && open && usedRef.current) {
      const active = document.activeElement;
      if ((!active || active === document.body) && document.contains(usedRef.current)) usedRef.current.focus();
      usedRef.current = null;
    }
  }, [disabled, chat, open]);

  const place = useCallback(() => {
    const trigger = triggerRef.current;
    const panel = panelRef.current;
    if (!trigger || !panel) return;
    const rect = trigger.getBoundingClientRect();
    if (!rect.width && !rect.height) {
      setOpen(false);
      return;
    }
    const margin = 10;
    const gap = 8;
    const view = window.visualViewport;
    const topEdge = (view?.offsetTop ?? 0) + margin;
    const bottomEdge = (view?.offsetTop ?? 0) + (view?.height ?? window.innerHeight) - margin;
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const width = Math.min(348, vw - margin * 2);
    panel.style.width = `${width}px`;
    const above = rect.top - gap - topEdge;
    const below = bottomEdge - rect.bottom - gap;
    const natural = panel.scrollHeight + 2;
    const up = below < natural && above > below;
    const whole = bottomEdge - topEdge;
    const max = Math.min(whole, Math.max(up ? above : below, 240));
    const height = Math.min(natural, max);
    const top = up ? rect.top - gap - height : rect.bottom + gap;
    panel.style.maxHeight = `${Math.floor(max)}px`;
    panel.style.top = `${Math.round(Math.max(topEdge, Math.min(top, bottomEdge - height)))}px`;
    panel.style.left = `${Math.round(Math.max(margin, Math.min(rect.left, vw - width - margin)))}px`;
  }, []);

  // 최상위 층에 띄워 조상의 overflow 나 유리 효과에 잘리지 않게 한다. 지원하지 않으면 fixed 로만 뜬다
  useLayoutEffect(() => {
    if (!chat || !open) return;
    try {
      (panelRef.current as (HTMLElement & { showPopover?: () => void }) | null)?.showPopover?.();
    } catch {
      /* 이미 떠 있다 */
    }
    const view = window.visualViewport;
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    view?.addEventListener('resize', place);
    view?.addEventListener('scroll', place);
    return () => {
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
      view?.removeEventListener('resize', place);
      view?.removeEventListener('scroll', place);
    };
  }, [chat, open, place]);

  // 목록이 오거나 칸이 늘면 높이가 달라지므로 그릴 때마다 자리를 맞춘다
  useLayoutEffect(() => {
    if (chat && open) place();
  });

  useEffect(() => {
    if (!chat || !open) return;
    panelRef.current?.querySelector<HTMLElement>('[aria-pressed="true"]:not([disabled]), button:not([disabled])')?.focus();
    const outside = (event: Event) => {
      const target = event.target as Node | null;
      if (target && !triggerRef.current?.contains(target) && !panelRef.current?.contains(target)) close(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.isComposing) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      close(true);
    };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('focusin', outside);
    window.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('focusin', outside);
      window.removeEventListener('keydown', escape, true);
    };
  }, [chat, open, close]);

  const onPanelKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    // 포털이어도 React 이벤트는 채팅 칸으로 올라간다. 채팅의 단축키가 함께 눌리지 않게 막는다
    event.stopPropagation();
    if (event.key !== 'Tab') return;
    const nodes = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>('button:not([disabled]), select:not([disabled]), input:not([disabled])')
    );
    const edge = event.shiftKey ? nodes[0] : nodes[nodes.length - 1];
    if (!nodes.length || document.activeElement !== edge) return;
    event.preventDefault();
    (event.shiftKey ? nodes[nodes.length - 1] : nodes[0]).focus();
  };

  const known = list.some((m) => m.id === value.model);
  const groups = SECTION_LABELS.map(([section, label]) => ({
    label,
    items: list.filter((m) => (SECTION_LABELS.some(([s]) => s === m.section) ? m.section : 'main') === section),
  })).filter((group) => group.items.length);
  const effortOptions = fixed ? [fixed] : ['', ...efforts];
  let effortNote = effortNow ? EFFORTS[effortNow]?.desc || ''
    : custom ? '이 AI가 정한 기본 세기로 보내요.' : DEFAULT_EFFORT[aid].desc;
  if (fixed) effortNote = '이 모델은 세기가 정해져 있어요. 다른 세기는 모델에서 골라 주세요.';
  else if (stray) effortNote = `지금 값 ‘${EFFORTS[effortNow]?.label || effortNow}’은 이 모델이 받지 않아요. 다시 골라 주세요.`;
  else if (!efforts.length) effortNote = '이 모델은 세기를 따로 고를 수 없어요.';

  const panel = (
    <>
      <div className="aic-head">
        <span id={`${id}-title`} className="aic-title">AI 모델과 세기</span>
        <span className="aic-scope">{scopeLabel}</span>
        {chat && (
          <button type="button" className="aic-icon" aria-label="AI 고르기 닫기" onClick={() => close(true)}>
            <X size={15} aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="aic-seg" role="group" aria-label="AI" onKeyDown={moveFocus}>
        {AGENT_IDS.map((a) => (
          <button
            key={a}
            type="button"
            className="aic-seg-btn"
            aria-pressed={a === aid}
            disabled={disabled || !isInstalled(a)}
            onClick={() => pickAgent(a)}
          >
            <span>{SHORT_NAMES[a]}</span>
            {!isInstalled(a) && <small>설치 안 됨</small>}
          </button>
        ))}
      </div>
      {!ready && (
        <p className="aic-note is-warn" role="status">
          이 컴퓨터에서 {AGENT_LABELS[aid]}를 찾지 못했어요. 다른 AI를 고르거나 설정에서 연결을 확인해 주세요.
        </p>
      )}

      <div className="aic-field">
        <div className="aic-row">
          <label htmlFor={`${id}-model`} className="aic-label">모델</label>
          <span className="aic-source" role="status">{cliSourceText(aid, models?.[aid], loading, failed)}</span>
          <button
            type="button"
            className="aic-icon"
            aria-label="모델 목록 새로고침"
            title="모델 목록 새로고침"
            disabled={disabled || loading}
            onClick={() => onLoad(true, aid)}
          >
            {loading ? <Activity variant="icon" label="목록 불러오는 중" /> : <RefreshCw size={14} aria-hidden="true" />}
          </button>
        </div>
        <span className="aic-select">
          <select
            ref={modelRef}
            id={`${id}-model`}
            value={typing ? CUSTOM : value.model}
            disabled={locked}
            onChange={(e) => pickModel(e.target.value)}
          >
            <option value="">{`기본 (${AGENT_LABELS[aid]}가 정한 모델)`}</option>
            {value.model && !known && <option value={value.model}>{`${value.model} (직접 입력)`}</option>}
            {groups.map((group) => (
              <optgroup key={group.label} label={group.label}>
                {group.items.map((m) => <option key={m.id} value={m.id}>{cliModelText(m)}</option>)}
              </optgroup>
            ))}
            <option value={CUSTOM}>모델 이름 직접 입력…</option>
          </select>
          <ChevronDown size={15} aria-hidden="true" />
        </span>
        {typing && (
          <>
            <div className="aic-row">
              <input
                className="aic-input"
                type="text"
                aria-label="직접 쓸 모델 이름"
                aria-invalid={Boolean(draftError)}
                aria-describedby={`${id}-draft`}
                value={draft}
                disabled={locked}
                autoFocus
                autoComplete="off"
                autoCapitalize="off"
                spellCheck={false}
                onChange={(e) => {
                  setDraft(e.target.value);
                  setDraftError('');
                }}
                onKeyDown={(e) => {
                  if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
                  e.preventDefault();
                  applyDraft();
                }}
              />
              <button type="button" className="aic-apply" disabled={locked} onClick={applyDraft}>적용</button>
            </div>
            <p id={`${id}-draft`} className={`aic-note${draftError ? ' is-warn' : ''}`} role={draftError ? 'alert' : undefined}>
              {draftError || '‘적용’을 눌러야 바뀌어요.'}
            </p>
          </>
        )}
        {failed && !loading && (
          <p className="aic-note">지금 값은 그대로예요. 기본 모델이나 직접 입력은 계속 쓸 수 있어요.</p>
        )}
      </div>

      <div className="aic-field">
        <span id={`${id}-effort`} className="aic-label">생각하는 세기</span>
        <div className="aic-seg is-wrap" role="group" aria-labelledby={`${id}-effort`} aria-describedby={`${id}-effort-note`} onKeyDown={moveFocus}>
          {effortOptions.map((effort) => (
            <button
              key={effort || 'default'}
              type="button"
              className="aic-seg-btn"
              aria-pressed={effort === effortNow}
              disabled={locked || Boolean(fixed)}
              onClick={() => commit({ ...value, effort })}
            >
              {effort ? EFFORTS[effort]?.label || effort : '기본'}
            </button>
          ))}
        </div>
        <p id={`${id}-effort-note`} className={`aic-note${stray ? ' is-warn' : ''}`}>{effortNote}</p>
      </div>

      <div className="aic-foot">
        <span className="aic-note">{custom ? '이 창을 새로고침할 때까지 써요.' : '설정에 저장한 값을 쓰고 있어요.'}</span>
        {custom && (
          <button
            type="button"
            className="aic-reset"
            disabled={disabled}
            onClick={() => {
              // 이 단추는 곧 사라지므로 초점을 남는 자리로 먼저 옮긴다
              (chat ? panelRef.current?.querySelector<HTMLElement>('button') : triggerRef.current)?.focus();
              setTyping(false);
              usedRef.current = document.activeElement as HTMLElement | null;
              onChange(null);
            }}
          >
            설정 값으로 되돌리기
          </button>
        )}
      </div>
      <span className="aic-sr" aria-live="polite">{`지금 적용: ${summary}`}</span>
    </>
  );

  const host = chat && open && typeof document !== 'undefined'
    ? triggerRef.current?.closest<HTMLElement>('dialog, [aria-modal="true"]') || document.body
    : null;

  return (
    <div className={`aic aic--${variant}`}>
      <button
        ref={triggerRef}
        type="button"
        className="aic-trigger"
        aria-haspopup={chat ? 'dialog' : undefined}
        aria-expanded={open}
        aria-controls={open ? `${id}-panel` : undefined}
        aria-label={`${summary}, ${scopeLabel}${custom ? ', 따로 정함' : ''}, ${disabled ? disabledReason : 'AI 모델과 세기 바꾸기'}`}
        title={disabled ? `${summary} (${disabledReason})` : `보낼 AI · ${summary}`}
        disabled={disabled}
        onClick={toggle}
      >
        {custom && <span className="aic-dot" aria-hidden="true" />}
        <span className="aic-t-agent">{text.agent}</span>
        <span className="aic-t-model">{text.model}</span>
        <span className="aic-t-effort">{text.effort}</span>
        {disabled ? <Lock size={13} aria-hidden="true" /> : <ChevronDown size={14} className="aic-chevron" aria-hidden="true" />}
      </button>
      {!chat && open && (
        <div ref={panelRef} id={`${id}-panel`} className="aic-panel aic-panel--inline" role="group" aria-labelledby={`${id}-title`}>
          {panel}
        </div>
      )}
      {host && createPortal(
        <div
          ref={panelRef}
          {...{ popover: 'manual' }}
          id={`${id}-panel`}
          className="aic-panel aic-panel--float"
          role="dialog"
          aria-labelledby={`${id}-title`}
          onKeyDown={onPanelKeyDown}
          onClick={(e) => e.stopPropagation()}
        >
          {panel}
        </div>,
        host
      )}
    </div>
  );
}
