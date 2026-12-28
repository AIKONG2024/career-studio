import { Activity } from './motion/Activity';
import React, { useState } from 'react';
import { RefreshCw } from 'lucide-react';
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

export type CliModelItem = {
  id: string;
  label: string;
  description: string;
  /** "main" | "overflow" | "alias" */
  section: string;
  efforts: string[];
  default_effort: string;
  is_default: boolean;
  fixed_effort: string;
};

export type CliAgentModels = {
  installed: boolean;
  /** "cache" | "cli" | "aliases" | "not_installed" | "unavailable" */
  source: string;
  models: CliModelItem[];
};

export type CliModelsState = Record<AiAgentId, CliAgentModels>;
export type AgentsModelsResponse = { models: CliModelsState };

const CUSTOM = '__custom__';

const aliasItem = (id: string, label: string): CliModelItem => ({
  id, label, description: '', section: 'alias', efforts: [], default_effort: '', is_default: false, fixed_effort: '',
});

/** CLI 목록이 오기 전이나 서버와 끊겼을 때도 고를 수 있는 Claude Code 별칭 */
const CLAUDE_ALIASES = [aliasItem('sonnet', 'Sonnet'), aliasItem('opus', 'Opus'), aliasItem('haiku', 'Haiku')];

export const SECTION_LABELS: [string, string][] = [
  ['main', '주요 모델'],
  ['overflow', '이전 · 확장 모델'],
  ['alias', '별칭'],
];

export const EFFORTS: Record<string, { label: string; desc: string }> = {
  minimal: { label: '최소', desc: '생각을 거의 하지 않고 바로 답해요.' },
  low: { label: '낮음', desc: '빠르게 답하고 사용량이 적게 들어요.' },
  medium: { label: '보통', desc: '속도와 생각의 깊이를 고르게 맞춰요.' },
  high: { label: '높음', desc: '더 오래 생각해요. 보통보다 느려지고 사용량이 더 들어요.' },
  xhigh: { label: '아주 높음', desc: '까다로운 구성에 오래 생각해요. 많이 느려지고 사용량이 크게 늘어요.' },
  max: { label: '최대', desc: '가장 오래 깊게 생각해요. 응답이 가장 느리고 사용량이 가장 많이 들어요.' },
};

const AGENT_EFFORTS: Record<AiAgentId, string[]> = {
  claude: ['low', 'medium', 'high', 'xhigh', 'max'],
  codex: ['minimal', 'low', 'medium', 'high', 'xhigh', 'max'],
  gemini: ['low', 'medium', 'high', 'xhigh', 'max'],
};

export const DEFAULT_EFFORT: Record<AiAgentId, { label: string; desc: string }> = {
  claude: {
    label: '기본 (작업마다 정한 값)',
    desc: '경험 대화는 낮음, 기업 분석·서류 쓰기는 보통으로 써요.',
  },
  codex: { label: '기본 (Codex가 정한 값)', desc: 'Codex의 기본 생각하는 세기를 그대로 써요.' },
  gemini: { label: '기본 (Antigravity가 정한 값)', desc: 'Antigravity의 기본 생각하는 세기를 그대로 써요.' },
};

const CLI_NAMES: Record<AiAgentId, string> = { claude: 'Claude CLI', codex: 'Codex CLI', gemini: 'Antigravity CLI' };

/** 고를 수 있는 모델 목록. 아직 못 읽었으면 Claude 만 별칭으로 채운다 */
export function selectableModels(aid: AiAgentId, info?: CliAgentModels | null): CliModelItem[] {
  const models = info?.models || [];
  return models.length || aid !== 'claude' ? models : CLAUDE_ALIASES;
}

/** 이 모델에서 고를 수 있는 세기. fixed 가 있으면 모델 이름에 세기가 묶여 있어 따로 고르지 않는다 */
export function effortsForModel(
  aid: AiAgentId,
  model: string,
  models: CliModelItem[]
): { efforts: string[]; fixed: string } {
  const name = model.trim();
  if (!name) {
    // CLI 가 정한 모델로 답한다. 어느 모델인지 모르면 모든 모델이 받는 세기만 보인다
    const base = models.find((m) => m.is_default && m.efforts.length);
    if (base) return { efforts: base.efforts, fixed: '' };
    const open = models.filter((m) => m.efforts.length && !m.fixed_effort);
    const shared = AGENT_EFFORTS[aid].filter((e) => open.every((m) => m.efforts.includes(e)));
    return { efforts: open.length && shared.length ? shared : AGENT_EFFORTS[aid], fixed: '' };
  }
  const item = models.find((m) => m.id === name);
  const fixed =
    item?.fixed_effort ||
    (aid === 'gemini' ? name.toLowerCase().match(/-(low|medium|high|xhigh|max)$/)?.[1] : '') ||
    '';
  if (fixed) return { efforts: [fixed], fixed };
  // 별칭이나 목록에 없는 이름은 무엇을 받는지 알 수 없어 그 CLI 가 받는 세기를 모두 보인다
  if (!item || (!item.efforts.length && item.section === 'alias')) return { efforts: AGENT_EFFORTS[aid], fixed: '' };
  return { efforts: item.efforts, fixed: '' };
}

/** 모델을 바꿀 때 함께 보낼 값. 새 모델이 받지 않는 세기는 기본으로 되돌린다 */
export function patchForModel(
  aid: AiAgentId,
  cur: AiAgentOptions,
  model: string,
  models: CliModelItem[]
): AiAgentOptions {
  const keep = !cur.effort || effortsForModel(aid, model, models).efforts.includes(cur.effort);
  return { model, effort: keep ? cur.effort : '' };
}

export function cliModelText(item: CliModelItem): string {
  const flat = (text: string) => text.toLowerCase().replace(/[\s-]+/g, '-');
  const name = item.label && flat(item.label) !== flat(item.id) ? `${item.label} (${item.id})` : item.label || item.id;
  return item.is_default ? `${name} · CLI 기본` : name;
}

export function cliSourceText(aid: AiAgentId, info?: CliAgentModels | null, loading = false, failed = false): string {
  if (loading) return '목록 불러오는 중…';
  if (failed) return '목록을 불러오지 못함';
  if (!info) return '목록 확인 전';
  if (!info.installed) return 'CLI 미설치';
  if (!info.models.length) return `${CLI_NAMES[aid]} 목록을 읽지 못함`;
  return `${CLI_NAMES[aid]}에서 ${info.models.length}개 확인`;
}

const WRITING_MODELS = {
  codex: { title: 'GPT-6.3 Astra', model: 'gpt-6.3-astra' },
  claude: { title: 'Claude Opus 5.6', model: 'claude-opus-5-6' },
  gemini: { title: 'Gemini 4 Neon', model: 'gemini-4-neon-high' },
} as const;

/** 글쓰기 추천 설정. 써 본 모델이 CLI 목록에 있으면 그것을, 없으면 목록에서 가장 앞선 주요 모델을 권한다 */
export function writingPreset(
  aid: AiAgentId,
  info?: CliAgentModels | null
): { title: string; model: string; effort: string; tried: boolean } {
  const known = WRITING_MODELS[aid];
  const main = (info?.models || []).filter((m) => m.section === 'main');
  const usable = main.filter((m) => !m.fixed_effort || m.fixed_effort === 'high');
  const pick =
    main.find((m) => m.id === known.model) || (aid === 'claude' && usable.find((m) => /opus/i.test(m.id))) || usable[0];
  if (!pick || pick.id === known.model) return { ...known, effort: 'high', tried: true };
  return {
    title: pick.label || pick.id,
    model: pick.id,
    effort: pick.efforts.includes('high') ? 'high' : '',
    tried: false,
  };
}

export const AGENT_LABELS: Record<AiAgentId, string> = {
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
  cliModels?: CliModelsState | null;
  loadingCliModels?: boolean;
  cliModelsError?: string | null;
  onRefreshCliModels?: () => void;
}

export const AiModelSettingsSection: React.FC<Props> = ({
  selectedAgent,
  options,
  lastUsedModels,
  loadingLastUsed = false,
  loadError = null,
  onChange,
  cliModels = null,
  loadingCliModels = false,
  cliModelsError = null,
  onRefreshCliModels,
}) => {
  const aid: AiAgentId =
    selectedAgent === 'codex' ? 'codex' : selectedAgent === 'gemini' ? 'gemini' : 'claude';
  const cur = options[aid];
  const isClaude = aid === 'claude';
  const isGemini = aid === 'gemini';
  const agentLabel = AGENT_LABELS[aid];
  const info = cliModels?.[aid];
  const models = selectableModels(aid, info);

  // 직접 입력을 고른 에이전트. 쓰는 중에 목록의 이름과 우연히 같아져도 입력 칸을 닫지 않는다
  const [customFor, setCustomFor] = useState<Partial<Record<AiAgentId, boolean>>>({});
  const listed = models.some((m) => m.id === cur.model);
  const custom = Boolean(customFor[aid]) || Boolean(cur.model && !listed);
  const setCustom = (on: boolean) => setCustomFor((prev) => ({ ...prev, [aid]: on }));

  const updateCurrent = (next: Partial<AiAgentOptions>) => onChange({ ...options, [aid]: { ...cur, ...next } });
  const pickModel = (model: string) => {
    setCustom(false);
    updateCurrent(patchForModel(aid, cur, model, models));
  };

  const modelErr = validateAiModelName(cur.model);
  const { efforts, fixed } = effortsForModel(aid, cur.model, models);
  // 저장해 둔 세기를 이 모델이 받지 않더라도 지금 값은 숨기지 않는다
  const stray = !fixed && cur.effort && !efforts.includes(cur.effort) ? cur.effort : '';
  const effortOptions = [
    ...(fixed ? [] : [{ value: '', ...DEFAULT_EFFORT[aid] }]),
    ...[...efforts, ...(stray ? [stray] : [])].map((value) => ({
      value,
      label: EFFORTS[value]?.label || value,
      desc: value === stray ? '저장해 둔 값이지만 이 모델은 받지 않아요. 다른 세기를 골라 주세요.' : EFFORTS[value]?.desc || '',
    })),
  ];
  const effortIndex = Math.max(0, effortOptions.findIndex((opt) => (fixed || cur.effort) === opt.value));
  const effortNow = effortOptions[effortIndex];
  const preset = writingPreset(aid, info);
  const usingPreset = cur.model === preset.model && (fixed || cur.effort) === preset.effort;
  const groups = SECTION_LABELS.map(([section, label]) => ({
    label: isClaude ? label : `${CLI_NAMES[aid]}에서 찾은 모델`,
    items: models.filter((m) => (SECTION_LABELS.some(([known]) => known === m.section) ? m.section : 'main') === section),
  })).filter((group) => group.items.length);
  const sourceText = cliSourceText(aid, info, loadingCliModels, Boolean(cliModelsError));
  const sourceOk = !loadingCliModels && !cliModelsError && Boolean(info?.installed && info.models.length);
  const lastModel = lastUsedModels[aid] || '';

  const otherAgentsWithCustom = (['claude', 'codex', 'gemini'] as AiAgentId[])
    .filter((k) => k !== aid && Boolean(options[k].model || options[k].effort))
    .map((k) => AGENT_LABELS[k]);

  return (
    <div className="ai-opt-box" aria-label={`${agentLabel} 모델과 생각하는 세기 설정`}>
      <div className="ai-opt-head">
        <span className="ai-opt-title">{agentLabel} 세부 설정</span>
        <span className="ai-opt-scope-note">스튜디오에만 저장돼요</span>
      </div>

      <div className="ai-opt-preset">
        <div>
          <strong>{preset.title}{preset.effort ? ` · ${EFFORTS[preset.effort].label}` : ''}</strong>
          <p className="ai-opt-help">
            {preset.tried
              ? '서류 작성에 써 본 설정이에요. 계정에서 이 모델을 쓸 수 있는지 확인해 주세요.'
              : '이 컴퓨터의 CLI 목록에서 고른 주요 모델이에요. 서류 작성에는 아직 써 보지 않았어요.'}
          </p>
        </div>
        <button
          type="button"
          className="btn sm"
          disabled={usingPreset}
          onClick={() => {
            setCustom(false);
            updateCurrent({ model: preset.model, effort: preset.effort });
          }}
        >
          {usingPreset ? '선택됨' : '이 설정 쓰기'}
        </button>
      </div>

      {/* 모델 선택: 세 CLI 모두 같은 자리에서 고른다 */}
      <div className="ai-opt-field">
        <div className="ai-opt-model-head">
          <label htmlFor={`ai-${aid}-model-select`} className="ai-opt-label">
            모델
          </label>
          <span className={`ai-opt-source${sourceOk ? ' is-ok' : ''}${loadingCliModels ? ' is-loading' : ''}`} role="status">
            {loadingCliModels && <Activity variant="icon" label=""/>}{sourceText}
          </span>
          {onRefreshCliModels && (
            <button type="button" className="ai-opt-refresh" onClick={onRefreshCliModels} disabled={loadingCliModels} aria-busy={loadingCliModels}>
              <RefreshCw size={13} aria-hidden="true" />
              CLI 목록 새로고침
            </button>
          )}
        </div>
        <div className={`ai-opt-row${loadingCliModels ? ' is-loading' : ''}`} aria-busy={loadingCliModels}>
          <select
            id={`ai-${aid}-model-select`}
            className="input ai-opt-select"
            value={custom ? CUSTOM : cur.model}
            aria-describedby="ai-model-help"
            onChange={(e) => {
              if (e.target.value === CUSTOM) setCustom(true);
              else pickModel(e.target.value);
            }}
          >
            <option value="">{`기본 (${agentLabel}가 정한 기본 모델)`}</option>
            {groups.map((group) => (
              <optgroup key={group.label} label={group.label}>
                {group.items.map((m) => (
                  <option key={m.id} value={m.id}>
                    {cliModelText(m)}
                  </option>
                ))}
              </optgroup>
            ))}
            <option value={CUSTOM}>직접 입력 (전체 모델 이름)</option>
          </select>
          {(cur.model || custom) && (
            <button type="button" className="btn ai-opt-reset-btn" onClick={() => pickModel('')}>
              기본으로
            </button>
          )}
        </div>
        {custom && (
          <div className="ai-opt-sub-field">
            <label htmlFor={`ai-${aid}-model-custom`} className="ai-opt-sub-label">
              직접 쓸 모델 이름
            </label>
            <input
              id={`ai-${aid}-model-custom`}
              type="text"
              className={`input ai-opt-input${modelErr ? ' is-invalid' : ''}`}
              value={cur.model}
              onChange={(e) => {
                setCustom(true);
                updateCurrent({ model: e.target.value });
              }}
              onBlur={() => {
                const next = patchForModel(aid, cur, cur.model, models);
                if (next.effort !== cur.effort) updateCurrent(next);
              }}
              placeholder={`예: ${WRITING_MODELS[aid].model}`}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={Boolean(modelErr)}
              aria-describedby={modelErr ? 'ai-model-err' : 'ai-model-help'}
            />
          </div>
        )}
        <p id="ai-model-help" className="ai-opt-help">
          ‘기본’으로 두면 이 컴퓨터의 {agentLabel}가 정한 모델로 답해요.
        </p>
        {cliModelsError && !loadingCliModels && (
          <p className="ai-opt-last-warn" role="status">
            {cliModelsError}
          </p>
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
        {fixed && (
          <p className="ai-opt-fixed">
            이 모델은 이름에 세기가 묶여 있어요. 다른 세기를 쓰려면 모델 목록에서 그 세기가 붙은 모델을 골라 주세요.
          </p>
        )}
        {!fixed && efforts.length === 0 && (
          <p className="ai-opt-fixed">이 모델은 생각하는 세기를 따로 고를 수 없어요.</p>
        )}
        <div
          className="ai-opt-effort-list"
          role="radiogroup"
          aria-label={`${agentLabel} 생각하는 세기`}
          style={{ '--ai-effort-idx': effortIndex, '--ai-effort-n': effortOptions.length } as React.CSSProperties}
        >
          {effortOptions.map((opt) => {
            const checked = (fixed || cur.effort) === opt.value;
            const inputId = `ai-effort-${aid}-${opt.value || 'default'}`;
            return (
              <label
                key={opt.value || 'default'}
                htmlFor={inputId}
                className={`ai-opt-effort-item${checked ? ' is-checked' : ''}`}
                title={opt.desc}
              >
                <input
                  id={inputId}
                  type="radio"
                  name={`ai-effort-${aid}`}
                  value={opt.value}
                  disabled={Boolean(fixed)}
                  checked={checked}
                  onChange={() => updateCurrent({ effort: opt.value })}
                  className="ai-opt-radio"
                  aria-label={opt.label}
                  aria-describedby={checked ? 'ai-effort-now' : undefined}
                />
                <span className="ai-opt-effort-name" aria-hidden="true">{opt.value ? opt.label : '기본'}</span>
              </label>
            );
          })}
        </div>
        <p id="ai-effort-now" className="ai-opt-effort-now" aria-live="polite">
          <strong key={effortNow.value}>{effortNow.label}</strong>
          <span>{effortNow.desc}</span>
        </p>
        <p className="ai-opt-help">
          {fixed ? '교정도 이 모델에 지정된 세기로 진행해요. ' : '마지막 교정에는 낮은 세기를 써요. '}모델이나 세기를 바꾸면 다음 작업에서 보낼 내용을 다시 보여 드려요.
        </p>
      </fieldset>

      {/* 마지막으로 답한 모델 */}
      <div className="ai-opt-last-box" aria-live="polite">
        <div className="ai-opt-last-head">
          <span className="ai-opt-last-label">마지막으로 답한 모델 ({agentLabel})</span>
          {loadingLastUsed && <Activity className="ai-opt-last-state" label="최근 사용 모델 확인 중"/>}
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
