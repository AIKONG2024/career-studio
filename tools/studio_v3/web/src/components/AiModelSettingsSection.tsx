import React, { useEffect, useState } from 'react';
import type { AiAgentOptions } from '../types';
import './AiModelSettingsSection.css';

export type AiAgentId = 'claude' | 'codex' | 'gemini';

export type AiOptionsState = {
  claude: AiAgentOptions;
  codex: AiAgentOptions;
  gemini: AiAgentOptions;
};

export type LastUsedModelsState = {
  claude: string;
  codex: string;
  gemini: string;
};

const SAFE_MODEL_RE = /^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}$/;

export function normalizeAiOptions(raw?: {
  claude?: Partial<AiAgentOptions>;
  codex?: Partial<AiAgentOptions>;
  gemini?: Partial<AiAgentOptions>;
}): AiOptionsState {
  return {
    claude: {
      model: String(raw?.claude?.model || '').trim(),
      effort: String(raw?.claude?.effort || '').trim(),
    },
    codex: {
      model: String(raw?.codex?.model || '').trim(),
      effort: String(raw?.codex?.effort || '').trim(),
    },
    gemini: {
      model: String(raw?.gemini?.model || '').trim(),
      effort: String(raw?.gemini?.effort || '').trim(),
    },
  };
}

export function validateAiModelName(raw: string): string | null {
  const s = raw.trim();
  if (!s) return null;
  if (!SAFE_MODEL_RE.test(s)) {
    return '모델 이름은 영문이나 숫자로 시작하고, 영문·숫자·._:/@-만 넣을 수 있어요.';
  }
  return null;
}

const CLAUDE_MODEL_PRESETS = [
  { value: '', label: '기본 (Claude Code가 정한 모델)' },
  { value: 'sonnet', label: 'sonnet — 균형 잡힌 별칭' },
  { value: 'opus', label: 'opus — 깊은 추론·문장력 우선 별칭' },
  { value: 'haiku', label: 'haiku — 빠른 응답·가벼운 작업 별칭' },
  { value: 'fable', label: 'fable — Claude Code 별칭' },
  { value: '__custom__', label: '직접 입력 (전체 모델 이름)' },
];

const CLAUDE_PRESET_VALUES = new Set(['', 'sonnet', 'opus', 'haiku', 'fable']);

const CLAUDE_EFFORT_OPTIONS = [
  {
    value: '',
    label: '기본 (작업마다 정한 값)',
    desc: '지금처럼 경험 대화는 낮음, 기업 분석·서류 쓰기는 보통으로 써요.',
  },
  {
    value: 'low',
    label: '낮음',
    desc: '가장 빠르게 답하고 사용량이 적게 들어요.',
  },
  {
    value: 'medium',
    label: '보통',
    desc: '속도와 생각의 깊이를 고르게 맞춰요.',
  },
  {
    value: 'high',
    label: '높음',
    desc: '더 오래 생각해요. 보통보다 느려지고 사용량이 더 들어요.',
  },
  {
    value: 'xhigh',
    label: '아주 높음',
    desc: '까다로운 구성에 오래 생각해요. 많이 느려지고 사용량이 크게 늘어요.',
  },
  {
    value: 'max',
    label: '최대',
    desc: '가장 오래 깊게 생각해요. 응답이 가장 느리고 사용량이 가장 많이 들어요.',
  },
];

const CODEX_EFFORT_OPTIONS = [
  {
    value: '',
    label: '기본 (Codex가 정한 값)',
    desc: 'Codex의 기본 생각하는 세기를 그대로 써요.',
  },
  {
    value: 'low',
    label: '낮음',
    desc: '가장 빠르게 답하고 사용량이 적게 들어요.',
  },
  {
    value: 'medium',
    label: '보통',
    desc: '속도와 생각의 깊이를 고르게 맞춰요.',
  },
  {
    value: 'high',
    label: '높음',
    desc: '더 오래 생각해요. 더 느려지고 사용량이 더 들어요.',
  },
];

const GEMINI_EFFORT_OPTIONS = [
  {
    value: '',
    label: '기본 (Antigravity가 정한 값)',
    desc: 'Antigravity의 기본 생각하는 세기를 그대로 써요.',
  },
  {
    value: 'low',
    label: '낮음',
    desc: '가장 빠르게 답하고 사용량이 적게 들어요.',
  },
  {
    value: 'medium',
    label: '보통',
    desc: '속도와 생각의 깊이를 고르게 맞춰요.',
  },
  {
    value: 'high',
    label: '높음',
    desc: '더 오래 생각해요. 보통보다 느려지고 사용량이 더 들어요.',
  },
  {
    value: 'xhigh',
    label: '아주 높음',
    desc: '까다로운 구성에 오래 생각해요. 많이 느려지고 사용량이 크게 늘어요.',
  },
  {
    value: 'max',
    label: '최대',
    desc: '가장 오래 깊게 생각해요. 응답이 가장 느리고 사용량이 가장 많이 들어요.',
  },
];

const AGENT_LABELS: Record<AiAgentId, string> = {
  claude: 'Claude Code',
  codex: 'Codex',
  gemini: 'Gemini (Antigravity)',
};

interface Props {
  selectedAgent: string;
  options: AiOptionsState;
  lastUsedModels: LastUsedModelsState;
  loadingLastUsed?: boolean;
  loadError?: string | null;
  onChange: (next: AiOptionsState) => void;
}

export const AiModelSettingsSection: React.FC<Props> = ({
  selectedAgent,
  options,
  lastUsedModels,
  loadingLastUsed = false,
  loadError = null,
  onChange,
}) => {
  const aid: AiAgentId =
    selectedAgent === 'codex' ? 'codex' : selectedAgent === 'gemini' ? 'gemini' : 'claude';
  const cur = options[aid];
  const isClaude = aid === 'claude';
  const isGemini = aid === 'gemini';

  const [claudeCustomMode, setClaudeCustomMode] = useState<boolean>(
    () => Boolean(options.claude.model && !CLAUDE_PRESET_VALUES.has(options.claude.model))
  );

  useEffect(() => {
    if (options.claude.model && !CLAUDE_PRESET_VALUES.has(options.claude.model)) {
      setClaudeCustomMode(true);
    }
  }, [options.claude.model]);

  const updateCurrent = (patch: Partial<AiAgentOptions>) => {
    onChange({
      ...options,
      [aid]: {
        ...cur,
        ...patch,
      },
    });
  };

  const claudeSelectValue = claudeCustomMode
    ? '__custom__'
    : CLAUDE_PRESET_VALUES.has(options.claude.model)
      ? options.claude.model
      : '__custom__';

  const modelErr = validateAiModelName(cur.model);
  const effortOptions = isClaude
    ? CLAUDE_EFFORT_OPTIONS
    : isGemini
      ? GEMINI_EFFORT_OPTIONS
      : CODEX_EFFORT_OPTIONS;
  const lastModel = lastUsedModels[aid] || '';
  const agentLabel = AGENT_LABELS[aid];

  const otherAgentsWithCustom = (['claude', 'codex', 'gemini'] as AiAgentId[])
    .filter((k) => k !== aid && Boolean(options[k].model || options[k].effort))
    .map((k) => AGENT_LABELS[k]);

  return (
    <div className="ai-opt-box" aria-label={`${agentLabel} 모델과 생각하는 세기 설정`}>
      <div className="ai-opt-head">
        <span className="ai-opt-title">{agentLabel} 세부 설정</span>
        <span className="ai-opt-scope-note">스튜디오에만 저장돼요</span>
      </div>

      {/* 모델 선택 */}
      <div className="ai-opt-field">
        {isClaude ? (
          <>
            <label htmlFor="ai-claude-model-select" className="ai-opt-label">
              모델
            </label>
            <div className="ai-opt-row">
              <select
                id="ai-claude-model-select"
                className="input ai-opt-select"
                value={claudeSelectValue}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === '__custom__') {
                    setClaudeCustomMode(true);
                  } else {
                    setClaudeCustomMode(false);
                    updateCurrent({ model: v });
                  }
                }}
              >
                {CLAUDE_MODEL_PRESETS.map((p) => (
                  <option key={p.value || '__default__'} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
              {options.claude.model && (
                <button
                  type="button"
                  className="btn ai-opt-reset-btn"
                  onClick={() => {
                    setClaudeCustomMode(false);
                    updateCurrent({ model: '' });
                  }}
                >
                  기본으로
                </button>
              )}
            </div>
            {claudeCustomMode && (
              <div className="ai-opt-sub-field">
                <label htmlFor="ai-claude-model-custom" className="ai-opt-sub-label">
                  직접 쓸 모델 이름
                </label>
                <input
                  id="ai-claude-model-custom"
                  type="text"
                  className={`input ai-opt-input${modelErr ? ' is-invalid' : ''}`}
                  value={options.claude.model}
                  onChange={(e) => updateCurrent({ model: e.target.value })}
                  placeholder="예: claude-sonnet-4-5"
                  aria-invalid={Boolean(modelErr)}
                  aria-describedby={modelErr ? 'ai-model-err' : 'ai-model-help'}
                />
              </div>
            )}
            <p id="ai-model-help" className="ai-opt-help">
              ‘기본’으로 두면 이 컴퓨터의 Claude Code가 정한 기본 모델로 지금처럼 답해요.
            </p>
          </>
        ) : isGemini ? (
          <>
            <label htmlFor="ai-gemini-model-input" className="ai-opt-label">
              모델
            </label>
            <div className="ai-opt-row">
              <input
                id="ai-gemini-model-input"
                type="text"
                className={`input ai-opt-input${modelErr ? ' is-invalid' : ''}`}
                value={options.gemini.model}
                onChange={(e) => updateCurrent({ model: e.target.value })}
                placeholder="비워 두면 기본 (Antigravity가 정한 모델)"
                aria-invalid={Boolean(modelErr)}
                aria-describedby={modelErr ? 'ai-model-err' : 'ai-model-help'}
              />
              {options.gemini.model && (
                <button
                  type="button"
                  className="btn ai-opt-reset-btn"
                  onClick={() => updateCurrent({ model: '' })}
                >
                  기본으로
                </button>
              )}
            </div>
            <p id="ai-model-help" className="ai-opt-help">
              비워 두면 Antigravity(`agy`)가 정한 기본 모델을 써요. 특정 모델을 쓰려면 `agy models`에 나오는 이름을 적어 주세요(예: gemini-4-neon-high).
            </p>
          </>
        ) : (
          <>
            <label htmlFor="ai-codex-model-input" className="ai-opt-label">
              모델
            </label>
            <div className="ai-opt-row">
              <input
                id="ai-codex-model-input"
                type="text"
                className={`input ai-opt-input${modelErr ? ' is-invalid' : ''}`}
                value={options.codex.model}
                onChange={(e) => updateCurrent({ model: e.target.value })}
                placeholder="비워 두면 기본 (Codex가 정한 모델)"
                aria-invalid={Boolean(modelErr)}
                aria-describedby={modelErr ? 'ai-model-err' : 'ai-model-help'}
              />
              {options.codex.model && (
                <button
                  type="button"
                  className="btn ai-opt-reset-btn"
                  onClick={() => updateCurrent({ model: '' })}
                >
                  기본으로
                </button>
              )}
            </div>
            <p id="ai-model-help" className="ai-opt-help">
              비워 두면 Codex가 정한 기본 모델을 써요. 특정 모델을 쓰려면 이름을 적어 주세요(예: gpt-5.4).
            </p>
          </>
        )}
        {modelErr && (
          <p id="ai-model-err" className="ai-opt-error" role="alert">
            {modelErr}
          </p>
        )}
      </div>

      {/* 생각하는 세기 */}
      <fieldset className="ai-opt-fieldset">
        <legend className="ai-opt-label">생각하는 세기</legend>
        <p className="ai-opt-help">
          세기가 높을수록 답하기 전에 더 오래 생각해서 느려지고 사용량이 더 들어요.
        </p>
        <div className="ai-opt-effort-list" role="radiogroup" aria-label={`${agentLabel} 생각하는 세기`}>
          {effortOptions.map((opt) => {
            const checked = cur.effort === opt.value;
            const inputId = `ai-effort-${aid}-${opt.value || 'default'}`;
            return (
              <label
                key={opt.value || 'default'}
                htmlFor={inputId}
                className={`ai-opt-effort-item${checked ? ' is-checked' : ''}`}
              >
                <input
                  id={inputId}
                  type="radio"
                  name={`ai-effort-${aid}`}
                  value={opt.value}
                  checked={checked}
                  onChange={() => updateCurrent({ effort: opt.value })}
                  className="ai-opt-radio"
                />
                <span className="ai-opt-effort-body">
                  <span className="ai-opt-effort-name">{opt.label}</span>
                  <span className="ai-opt-effort-desc">{opt.desc}</span>
                </span>
              </label>
            );
          })}
        </div>
        <p className="ai-opt-help">
          글을 다듬는 뒤쪽 보정 단계는 기존처럼 낮은 세기를 유지해요. 모델이나 세기를 바꾸면 다음 작업에서 승인 창이 다시 열려요.
        </p>
      </fieldset>

      {/* 마지막으로 답한 모델 */}
      <div className="ai-opt-last-box" aria-live="polite">
        <div className="ai-opt-last-head">
          <span className="ai-opt-last-label">마지막으로 답한 모델 ({agentLabel})</span>
          {loadingLastUsed && <span className="ai-opt-last-state">확인하는 중…</span>}
        </div>
        {lastModel ? (
          <code className="ai-opt-last-value">{lastModel}</code>
        ) : (
          <p className="ai-opt-last-empty">
            {isClaude
              ? '아직 기록이 없어요. AI와 한 번 대화하면 실제로 답한 모델 이름이 여기에 표시돼요.'
              : isGemini
                ? '아직 기록이 없어요. Antigravity가 응답에 모델 이름을 담아 보내지 않으면 빈 채로 남아요(지어내지 않아요).'
                : '아직 기록이 없어요. Codex가 응답에 모델 이름을 담아 보내지 않으면 빈 채로 남아요(지어내지 않아요).'}
          </p>
        )}
        {loadError && (
          <p className="ai-opt-last-warn" role="status">
            {loadError}
          </p>
        )}
      </div>

      <p className="ai-opt-foot-note">
        이 설정은 커리어 스튜디오 안에만 저장되고, 이 컴퓨터의 Claude Code · Codex · Gemini (Antigravity) 설정 파일은 건드리지 않아요.
        {otherAgentsWithCustom.length > 0
          ? ` (${otherAgentsWithCustom.join(', ')} 쪽에도 따로 정해 둔 값이 저장돼 있어요.)`
          : ''}
      </p>
    </div>
  );
};
