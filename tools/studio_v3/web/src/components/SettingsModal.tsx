import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRightLeft,
  Check,
  ChevronDown,
  Database,
  FolderOpen,
  HardDrive,
  KeyRound,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  User,
  X,
} from 'lucide-react';
import { api, req } from '../api';
import { StudioUpdate, type StudioUpdateController } from './StudioUpdate';
import { formatSaveError, registerSaveGuard } from '../utils/saveGuard';
import { DartKeySection, type SettingsWithDartFlag } from './DartKeySection';
import {
  CareerPivotSettingsSection,
  normalizeCareerPivot,
  type CareerPivotState,
  type SettingsWithCareerPivot,
} from './CareerPivotSettingsSection';
import { ApprovedWorkSection } from './ApprovedWorkSection';
import { BackupSettingsSection } from './BackupSettingsSection';
import { ThemeSettingsSection } from './ThemeSettingsSection';
import { FontSizeSettingsSection } from './FontSizeSettingsSection';
import { normalizeThemePref, type ThemePref } from '../utils/themePreference';
import { normalizeFontSize, type FontSizePref, type SettingsWithFontSize } from '../utils/fontSizePreference';
import type { AgentInfo, V3Settings } from '../types';
import {
  AiModelSettingsSection,
  normalizeAiOptions,
  validateAiModelName,
  type AgentsModelsResponse,
  type AiOptionsState,
  type CliModelsState,
  type LastUsedModelsState,
} from './AiModelSettingsSection';
import { AiAgentPickerSection, emitAgentsUpdated } from './AiSetupGuidePanel';
import './SettingsDesk.css';

export type SettingsTabId = 'connections' | 'general' | 'data';

export const SETTINGS_TABS: readonly { id: SettingsTabId; label: string }[] = [
  { id: 'connections', label: '연결' },
  { id: 'general', label: '화면 · 내 정보' },
  { id: 'data', label: '자료 관리' },
];

export function resolveInitialSettingsTab(openRestore?: boolean): SettingsTabId {
  return openRestore ? 'data' : 'connections';
}

export function stepSettingsTab(current: SettingsTabId, key: string): SettingsTabId | null {
  const order = SETTINGS_TABS.map((t) => t.id);
  const idx = order.indexOf(current);
  if (idx < 0) return null;
  if (key === 'ArrowRight') return order[(idx + 1) % order.length];
  if (key === 'ArrowLeft') return order[(idx - 1 + order.length) % order.length];
  if (key === 'Home') return order[0];
  if (key === 'End') return order[order.length - 1];
  return null;
}

/** 갈래 줄에서 손가락이 놓인 칸. 손을 떼면 언제나 그 자리의 탭을 고른다 */
export function settingsTabAt(x: number, left: number, width: number): number {
  const count = SETTINGS_TABS.length;
  if (!(width > 0)) return 0;
  return Math.min(count - 1, Math.max(0, Math.floor(((x - left) / width) * count)));
}

/** 끄는 동안 알약이 설 자리(칸 단위). 줄 밖으로 나가지 않는다 */
export function settingsPillAt(x: number, left: number, width: number): number {
  const count = SETTINGS_TABS.length;
  if (!(width > 0)) return 0;
  return Math.min(count - 1, Math.max(0, ((x - left) / width) * count - 0.5));
}

/** 이만큼 옆으로 움직여야 끌기로 본다. 누르다 조금 밀린 것은 누르기다 */
const TAB_DRAG_PX = 6;

const AGENT_NAMES: Record<string, string> = {
  claude: 'Claude Code',
  codex: 'Codex',
  gemini: 'Gemini (Antigravity)',
};

const EFFORT_LABELS: Record<string, string> = {
  '': '기본 세기',
  minimal: '최소',
  low: '낮음',
  medium: '보통',
  high: '높음',
  xhigh: '아주 높음',
  max: '최대',
};

export function summarizeAiModelOption(selectedAgent: string, options: AiOptionsState): string {
  const aid = selectedAgent === 'codex' ? 'codex' : selectedAgent === 'gemini' ? 'gemini' : 'claude';
  const cur = options[aid];
  const agentLabel = AGENT_NAMES[aid];
  const modelText = cur.model ? cur.model : '기본 모델';
  const fixedEffort =
    aid === 'gemini' ? cur.model.trim().toLowerCase().match(/-(low|medium|high|xhigh|max)$/)?.[1] : undefined;
  const effortKey = fixedEffort || cur.effort || '';
  const effortText = EFFORT_LABELS[effortKey] || effortKey;
  return `${agentLabel} · ${modelText} · ${effortText}`;
}

export function summarizeCareerPivot(pivot: CareerPivotState): { active: boolean; text: string } {
  const cur = pivot.current_role.trim();
  const tgt = pivot.target_role.trim();
  const active = Boolean(cur && tgt && cur.replace(/\s+/g, '').toLowerCase() !== tgt.replace(/\s+/g, '').toLowerCase());
  if (active) return { active: true, text: `${cur} → ${tgt}` };
  if (cur || tgt) return { active: false, text: '입력 중 · 두 칸을 모두 채우면 켜져요' };
  return { active: false, text: '선택 · 미설정' };
}

export function summarizeDartStatus(hasSavedKey: boolean, draftKey: string): { connected: boolean; text: string } {
  if (draftKey.trim()) return { connected: true, text: '새 인증키 입력됨 · 저장 필요' };
  if (hasSavedKey) return { connected: true, text: '인증키 저장됨' };
  return { connected: false, text: '선택 · 키 없이도 공개 검색 작동' };
}

interface Props {
  open: boolean;
  openRestore?: boolean;
  studioUpdate?: StudioUpdateController;
  settings: V3Settings;
  agents: AgentInfo[];
  dbDir: string;
  themePref?: ThemePref;
  onChangeThemePref?: (next: ThemePref) => void;
  fontSize?: FontSizePref;
  onChangeFontSize?: (next: FontSizePref) => void;
  onClose: () => void;
  onSaved: (next: V3Settings) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const MODAL_FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** 이 창에서 고치는 칸 */
export interface SettingsFormState {
  agent: string;
  ai_options: AiOptionsState;
  profile: V3Settings['profile'];
  career_pivot: CareerPivotState;
}

export function formOf(settings: V3Settings): SettingsFormState {
  const { name = '', role = '', contact = '', link = '' } = settings.profile || {};
  return {
    agent: settings.agent,
    ai_options: normalizeAiOptions(settings.ai_options),
    profile: { name, role, contact, link },
    career_pivot: normalizeCareerPivot((settings as SettingsWithCareerPivot).career_pivot),
  };
}

/** form 에서 base 와 다른 칸만 같은 모양으로 남긴다. 없으면 undefined */
function changedOnly(base: any, form: any, clean = (text: string) => text): any {
  if (typeof form === 'string') return clean(form) === clean(base) ? undefined : clean(form);
  const found = Object.entries(form).flatMap(([key, value]) => {
    const changed = changedOnly(base[key], value, clean);
    return changed === undefined ? [] : [[key, changed]];
  });
  return found.length ? Object.fromEntries(found) : undefined;
}

/** base 에 changed 의 칸만 얹는다 */
function putOver(base: any, changed: any): any {
  if (changed === undefined || typeof changed === 'string') return changed ?? base;
  return Object.fromEntries(Object.entries(base).map(([key, value]) => [key, putOver(value, changed[key])]));
}

const trimmed = (text: string) => text.trim();

export function diffSettingsPatch(
  base: SettingsFormState,
  form: SettingsFormState,
  dartKey: string
): Partial<V3Settings> {
  const patch: Partial<V3Settings> = changedOnly(base, form, trimmed) || {};
  if (dartKey.trim()) {
    patch.dart_api_key = dartKey.trim();
  }
  return patch;
}

// Draft fields belong to a single opening of the dialog. Screen preferences
// are saved immediately and may update settings while that draft is being edited.
export const SettingsModal: React.FC<Props> = (props) =>
  props.open ? <SettingsDialog {...props} /> : null;

const SettingsDialog: React.FC<Props> = ({
  open,
  openRestore,
  studioUpdate,
  settings,
  agents,
  dbDir,
  themePref,
  onChangeThemePref,
  fontSize,
  onChangeFontSize,
  onClose,
  onSaved,
  onNotify,
}) => {
  const modalBoxRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const tabRefs = useRef<Partial<Record<SettingsTabId, HTMLButtonElement | null>>>({});
  const prevFocusRef = useRef<HTMLElement | null>(null);

  const [activeTab, setActiveTab] = useState<SettingsTabId>(() => resolveInitialSettingsTab(openRestore));
  const [modelOpen, setModelOpen] = useState(false);
  const [dartOpen, setDartOpen] = useState(false);
  const [approvedOpen, setApprovedOpen] = useState(false);

  // 저장된 설정(base)과 이 창의 칸(form). 저장할 때는 둘이 다른 칸만 보낸다: 다른 창이나 처음 읽기 전의 빈칸으로 덮지 않게
  const [{ base, form }, setFields] = useState(() => ({ base: formOf(settings), form: formOf(settings) }));
  const [pivotOpen, setPivotOpen] = useState(() =>
    Boolean(form.career_pivot.current_role.trim() || form.career_pivot.target_role.trim())
  );

  const edit = (patch: Partial<SettingsFormState>) =>
    setFields((prev) => ({ ...prev, form: { ...prev.form, ...patch } }));
  const editProfile = (patch: Partial<SettingsFormState['profile']>) =>
    edit({ profile: { ...form.profile, ...patch } });
  const { agent, ai_options: aiOptions, profile, career_pivot: careerPivot } = form;
  const [hasSavedDartKey, setHasSavedDartKey] = useState(Boolean((settings as SettingsWithDartFlag).has_dart_api_key));

  // 새로 읽은 설정은 아직 고치지 않은 칸에만 들어간다
  const takeSaved = useCallback((saved: V3Settings) => {
    setHasSavedDartKey(Boolean((saved as SettingsWithDartFlag).has_dart_api_key));
    setFields((prev) => {
      const nextBase = formOf(saved);
      if (changedOnly(prev.base, nextBase) === undefined) return prev;
      return { base: nextBase, form: putOver(nextBase, changedOnly(prev.base, prev.form)) };
    });
  }, []);
  useEffect(() => takeSaved(settings), [settings, takeSaved]);

  useEffect(() => {
    if (openRestore) setActiveTab('data');
  }, [openRestore]);

  // 탭을 바꾸면 새 갈래의 맨 위부터 보여 준다: 앞 탭에서 내려 둔 자리가 남으면 바뀐 줄 모른다
  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
  }, [activeTab]);

  const [dataFolder, setDataFolder] = useState<{ path: string; sync: string | null } | null>(null);
  const [folderErr, setFolderErr] = useState('');
  const [readingFolder, setReadingFolder] = useState(false);
  const [openingFolder, setOpeningFolder] = useState(false);
  const folderRequest = useRef(false);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setReadingFolder(true);
    setFolderErr('');
    req<{ path: string; sync: string | null }>('GET', '/backup/data-folder', undefined, controller.signal)
      .then(data => { if (!controller.signal.aborted) setDataFolder(data); })
      .catch(() => { if (!controller.signal.aborted) setDataFolder(null); })
      .finally(() => { if (!controller.signal.aborted) setReadingFolder(false); });
    return () => controller.abort();
  }, [open]);

  const openDataFolder = async () => {
    if (folderRequest.current) return;
    folderRequest.current = true;
    setOpeningFolder(true);
    setFolderErr('');
    try {
      await req('POST', '/backup/data-folder/open', {});
    } catch (e: any) {
      setFolderErr(e?.message || '폴더를 열지 못했어요.');
    } finally {
      folderRequest.current = false;
      setOpeningFolder(false);
    }
  };

  const [localAgents, setLocalAgents] = useState<AgentInfo[]>(agents);
  const [serverPlatform, setServerPlatform] = useState<'mac' | 'windows' | 'other' | undefined>(undefined);
  const [refreshingAgents, setRefreshingAgents] = useState(false);
  const agentRequest = useRef(false);
  const [refreshAgentsMsg, setRefreshAgentsMsg] = useState<string | null>(null);
  const [refreshAgentsErr, setRefreshAgentsErr] = useState<string | null>(null);
  const [lastUsedModels, setLastUsedModels] = useState<LastUsedModelsState>({
    claude: settings.last_used_models?.claude || '',
    codex: settings.last_used_models?.codex || '',
    gemini: settings.last_used_models?.gemini || '',
  });
  const [loadingLastUsed, setLoadingLastUsed] = useState(false);
  const [lastUsedErr, setLastUsedErr] = useState<string | null>(null);
  const [cliModels, setCliModels] = useState<CliModelsState | null>(null);
  const [loadingCliModels, setLoadingCliModels] = useState(false);
  const [cliModelsErr, setCliModelsErr] = useState<string | null>(null);
  const cliRequestRef = useRef(0);

  // 이 컴퓨터의 CLI 가 실제로 쓸 수 있는 모델 목록. 늦게 온 앞선 응답은 버린다
  const loadCliModels = useCallback(async (refresh = false) => {
    cliRequestRef.current += 1;
    const token = cliRequestRef.current;
    setLoadingCliModels(true);
    setCliModelsErr(null);
    try {
      const res = await req<AgentsModelsResponse>('GET', refresh ? '/agents/models?refresh=1' : '/agents/models');
      if (token !== cliRequestRef.current) return;
      if (!res?.models) throw new Error('모델 목록이 비어 있어요.');
      setCliModels(res.models);
    } catch {
      if (token === cliRequestRef.current) {
        setCliModelsErr('CLI 모델 목록을 불러오지 못했어요. 모델 이름을 직접 입력하거나 잠시 뒤 새로고침해 주세요.');
      }
    } finally {
      if (token === cliRequestRef.current) setLoadingCliModels(false);
    }
  }, []);

  useEffect(() => {
    void loadCliModels();
    return () => {
      cliRequestRef.current += 1;
    };
  }, [loadCliModels]);

  const [dartKey, setDartKey] = useState('');
  const [editingDartKey, setEditingDartKey] = useState(false);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);

  const connectionsDirty =
    Boolean(changedOnly({ agent: base.agent, ai_options: base.ai_options }, { agent: form.agent, ai_options: form.ai_options }, trimmed)) ||
    Boolean(dartKey.trim());
  const generalDirty = Boolean(
    changedOnly({ profile: base.profile, career_pivot: base.career_pivot }, { profile: form.profile, career_pivot: form.career_pivot }, trimmed)
  );
  const isDirty = connectionsDirty || generalDirty;

  const dirtyRef = useRef(false);
  dirtyRef.current = isDirty;

  const closeRef = useRef(onClose);
  closeRef.current = () => {
    if (savingRef.current) return;
    if (dirtyRef.current && !window.confirm('바꾼 설정을 아직 저장하지 않았어요. 저장하지 않고 닫을까요?')) return;
    onClose();
  };
  useEffect(() => registerSaveGuard('settings', { isDirty: () => dirtyRef.current }), []);

  useEffect(() => {
    let alive = true;
    setLoadingLastUsed(true);
    setLastUsedErr(null);
    api
      .health()
      .then((h) => {
        if (!alive) return;
        if (h?.settings) takeSaved(h.settings);
        if (h?.agents) setLocalAgents(h.agents);
        if (h?.platform) setServerPlatform(h.platform);
        const lm = h?.settings?.last_used_models;
        if (lm) {
          setLastUsedModels({
            claude: lm.claude || '',
            codex: lm.codex || '',
            gemini: lm.gemini || '',
          });
        }
      })
      .catch(() => {
        if (!alive) return;
        setLastUsedErr('최신 모델 기록을 불러오지 못했어요. 마지막으로 알고 있는 값을 보여 드려요.');
      })
      .finally(() => {
        if (alive) setLoadingLastUsed(false);
      });
    return () => {
      alive = false;
    };
  }, [takeSaved]);

  useEffect(() => {
    prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusTimer = window.setTimeout(() => {
      const target =
        closeBtnRef.current ||
        modalBoxRef.current?.querySelector<HTMLElement>(MODAL_FOCUSABLE_SELECTOR) ||
        null;
      target?.focus();
    }, 10);

    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeRef.current();
        return;
      }
      if (e.key === 'Tab' && modalBoxRef.current) {
        const nodes = Array.from(modalBoxRef.current.querySelectorAll<HTMLElement>(MODAL_FOCUSABLE_SELECTOR))
          .filter((node) => node.tabIndex >= 0 && node.getClientRects().length > 0);
        if (nodes.length === 0) {
          e.preventDefault();
          return;
        }
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || !modalBoxRef.current.contains(active)) {
            e.preventDefault();
            last.focus();
          }
        } else if (active === last || !modalBoxRef.current.contains(active)) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKey, true);
      if (prevFocusRef.current && document.contains(prevFocusRef.current)) {
        prevFocusRef.current.focus();
      }
    };
  }, []);

  const handleRefreshAgents = async () => {
    if (agentRequest.current) return;
    agentRequest.current = true;
    setRefreshingAgents(true);
    setRefreshAgentsMsg(null);
    setRefreshAgentsErr(null);
    try {
      const res = await api.refreshAgents();
      const next = res.agents || [];
      setLocalAgents(next);
      if (res.platform) setServerPlatform(res.platform);
      emitAgentsUpdated(next);
      const cnt = next.filter((a) => a.installed).length;
      setRefreshAgentsMsg(
        cnt > 0
          ? `다시 확인했어요. 깔려 있는 AI ${cnt}개를 찾았어요.`
          : '다시 확인했지만 아직 깔린 AI가 없어요. 설치 후 다시 눌러 주세요.'
      );
    } catch {
      setRefreshAgentsErr('AI 설치 상태를 다시 확인하지 못했어요. 잠시 뒤 다시 눌러 주세요.');
    } finally {
      // 설치 상태를 다시 찾은 다음에 읽어야 방금 깐 CLI 의 모델도 나온다.
      await loadCliModels(true);
      agentRequest.current = false;
      setRefreshingAgents(false);
    }
  };

  const save = async () => {
    if (savingRef.current) return;
    const claudeErr = validateAiModelName(aiOptions.claude.model);
    const codexErr = validateAiModelName(aiOptions.codex.model);
    const geminiErr = validateAiModelName(aiOptions.gemini.model);
    if (claudeErr || codexErr || geminiErr) {
      setActiveTab('connections');
      setModelOpen(true);
      onNotify(claudeErr || codexErr || geminiErr || '모델 이름을 다시 확인해 주세요.', true);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    try {
      const patch = diffSettingsPatch(base, form, dartKey);
      const next = await api.saveSettings(patch);
      onSaved(next);
      onNotify('설정을 저장했어요.');
      onClose();
    } catch (e: any) {
      onNotify(formatSaveError(e, '설정을 저장하지 못했어요.'), true);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, tabId: SettingsTabId) => {
    const next = stepSettingsTab(tabId, e.key);
    if (!next) return;
    e.preventDefault();
    setActiveTab(next);
    tabRefs.current[next]?.focus();
  };

  const tabDrag = useRef<{ x: number; moved: boolean } | null>(null);
  const tabIndex = SETTINGS_TABS.findIndex((t) => t.id === activeTab);

  const startTabDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    tabDrag.current = e.button === 0 ? { x: e.clientX, moved: false } : null;
  };
  const moveTabDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    const drag = tabDrag.current;
    if (!drag || (!drag.moved && Math.abs(e.clientX - drag.x) < TAB_DRAG_PX)) return;
    const el = e.currentTarget;
    if (!drag.moved) {
      drag.moved = true;
      el.setPointerCapture(e.pointerId);
      el.classList.add('is-dragging');
    }
    const { left, width } = el.getBoundingClientRect();
    el.style.setProperty('--sd-tab-idx', settingsPillAt(e.clientX, left, width).toFixed(3));
  };
  const endTabDrag = (e: React.PointerEvent<HTMLDivElement>, cancelled = false) => {
    const drag = tabDrag.current;
    tabDrag.current = null;
    if (!drag?.moved) return;
    const el = e.currentTarget;
    const { left, width } = el.getBoundingClientRect();
    const next = cancelled ? tabIndex : settingsTabAt(e.clientX, left, width);
    el.classList.remove('is-dragging');
    // 같은 탭으로 돌아오면 다시 그리지 않으므로 알약의 자리를 여기서 맞춘다
    el.style.setProperty('--sd-tab-idx', String(next));
    setActiveTab(SETTINGS_TABS[next].id);
    if (!cancelled) tabRefs.current[SETTINGS_TABS[next].id]?.focus();
  };

  const modelSummary = summarizeAiModelOption(agent, aiOptions);
  const pivotSummary = summarizeCareerPivot(careerPivot);
  const dartSummary = summarizeDartStatus(hasSavedDartKey, dartKey);
  const selectedAgentMissing = localAgents.length > 0 && !localAgents.some((a) => a.id === agent && a.installed);
  const showDisplaySection = Boolean(onChangeThemePref || onChangeFontSize);

  return (
    <div
      className="modal-backdrop sd-backdrop"
      // 누르기 시작한 자리가 바깥일 때만 닫는다: 칸의 글을 끌어 고르다 바깥에서 손을 떼도 닫히지 않게
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) closeRef.current();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="settings-dialog-title"
    >
      <div ref={modalBoxRef} className="modal-box settings-dialog sd-dialog">
        <header className="sd-head">
          <div className="sd-head-row">
            <h2 id="settings-dialog-title" className="sd-title">
              스튜디오 설정
            </h2>
            <button
              ref={closeBtnRef}
              type="button"
              className="sd-close"
              onClick={() => closeRef.current()}
              disabled={saving}
              aria-label="설정 창 닫기"
            >
              <X size={18} aria-hidden="true" />
            </button>
          </div>

          <div
            className="sd-tabs"
            role="tablist"
            aria-label="설정 분류"
            style={{ '--sd-tab-idx': tabIndex } as React.CSSProperties}
            onPointerDown={startTabDrag}
            onPointerMove={moveTabDrag}
            onPointerUp={(e) => endTabDrag(e)}
            onPointerCancel={(e) => endTabDrag(e, true)}
          >
            {SETTINGS_TABS.map((t) => {
              const selected = activeTab === t.id;
              const Icon = t.id === 'connections' ? Sparkles : t.id === 'general' ? SlidersHorizontal : HardDrive;
              const hasDot =
                (t.id === 'connections' && (connectionsDirty || selectedAgentMissing)) ||
                (t.id === 'general' && generalDirty);
              const dotWarn = t.id === 'connections' && !connectionsDirty && selectedAgentMissing;
              return (
                <button
                  key={t.id}
                  ref={(el) => {
                    tabRefs.current[t.id] = el;
                  }}
                  id={`sd-tab-${t.id}`}
                  type="button"
                  role="tab"
                  className="sd-tab"
                  aria-selected={selected}
                  aria-controls={`sd-panel-${t.id}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setActiveTab(t.id)}
                  onKeyDown={(e) => handleTabKeyDown(e, t.id)}
                >
                  <Icon size={16} aria-hidden="true" />
                  <span>{t.label}</span>
                  {hasDot && <i className={`sd-tab-dot${dotWarn ? ' is-warn' : ''}`} aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        </header>

        <div ref={bodyRef} className="sd-body">
          {/* 1. 연결: AI 에이전트 · 세부 모델 · OpenDART · 외부 전송 승인 */}
          <div
            id="sd-panel-connections"
            role="tabpanel"
            aria-labelledby="sd-tab-connections"
            className="sd-panel"
            hidden={activeTab !== 'connections'}
            style={activeTab !== 'connections' ? { display: 'none' } : undefined}
          >
            <section className="sd-card" aria-label="AI 연결">
              <AiAgentPickerSection
                agents={localAgents}
                selectedAgent={agent}
                onSelect={(next) => edit({ agent: next })}
                onRefresh={handleRefreshAgents}
                refreshing={refreshingAgents}
                initializing={loadingLastUsed && !refreshingAgents && !localAgents.length}
                refreshMsg={refreshAgentsMsg}
                refreshErr={refreshAgentsErr}
                serverPlatform={serverPlatform}
              />

              <hr className="sd-divider" />

              <div className="sd-fold">
                <button
                  type="button"
                  className="sd-fold-trigger"
                  aria-expanded={modelOpen}
                  aria-controls="sd-fold-model"
                  onClick={() => setModelOpen((v) => !v)}
                >
                  <span className="sd-fold-left">
                    <span className="sd-icon-mark" aria-hidden="true">
                      <SlidersHorizontal size={15} />
                    </span>
                    <span className="sd-fold-text">
                      <span className="sd-fold-title">세부 모델 · 생각하는 세기</span>
                      <span className="sd-fold-summary">{modelSummary}</span>
                    </span>
                  </span>
                  <ChevronDown size={17} className="sd-fold-chevron" aria-hidden="true" />
                </button>

                <div id="sd-fold-model" className="sd-fold-body" hidden={!modelOpen}>
                  <AiModelSettingsSection
                    selectedAgent={agent}
                    options={aiOptions}
                    lastUsedModels={lastUsedModels}
                    loadingLastUsed={loadingLastUsed}
                    loadError={lastUsedErr}
                    cliModels={cliModels}
                    loadingCliModels={loadingCliModels}
                    cliModelsError={cliModelsErr}
                    onRefreshCliModels={() => void loadCliModels(true)}
                    onChange={(next) => edit({ ai_options: next })}
                  />
                </div>
              </div>
            </section>

            <section className="sd-card sd-fold-group" aria-label="외부 연동과 전송 승인">
              <div className="sd-fold">
                <button
                  type="button"
                  className="sd-fold-trigger"
                  aria-expanded={dartOpen}
                  aria-controls="sd-fold-dart"
                  onClick={() => setDartOpen((v) => !v)}
                >
                  <span className="sd-fold-left">
                    <span className="sd-icon-mark is-sky" aria-hidden="true">
                      <KeyRound size={15} />
                    </span>
                    <span className="sd-fold-text">
                      <span className="sd-fold-title">OpenDART 기업 공시 연동</span>
                      <span className={`sd-fold-summary${dartSummary.connected ? ' is-ok' : ''}`}>
                        {dartSummary.text}
                      </span>
                    </span>
                  </span>
                  <ChevronDown size={17} className="sd-fold-chevron" aria-hidden="true" />
                </button>

                <div id="sd-fold-dart" className="sd-fold-body sd-fold-dart" hidden={!dartOpen}>
                  <DartKeySection
                    hasSavedKey={hasSavedDartKey}
                    value={dartKey}
                    editing={editingDartKey}
                    onEditingChange={setEditingDartKey}
                    onChange={setDartKey}
                    onCleared={(next) => {
                      takeSaved(next);
                      onSaved(next);
                    }}
                    onNotify={onNotify}
                  />
                </div>
              </div>

              <hr className="sd-divider" />

              <div className="sd-fold">
                <button
                  type="button"
                  className="sd-fold-trigger"
                  aria-expanded={approvedOpen}
                  aria-controls="sd-fold-approved"
                  onClick={() => setApprovedOpen((v) => !v)}
                >
                  <span className="sd-fold-left">
                    <span className="sd-icon-mark is-violet" aria-hidden="true">
                      <ShieldCheck size={15} />
                    </span>
                    <span className="sd-fold-text">
                      <span className="sd-fold-title">외부 전송 승인 목록</span>
                      <span className="sd-fold-summary">AI · 기업 조사에 열어 둔 작업 확인 · 취소</span>
                    </span>
                  </span>
                  <ChevronDown size={17} className="sd-fold-chevron" aria-hidden="true" />
                </button>

                <div id="sd-fold-approved" className="sd-fold-body" hidden={!approvedOpen}>
                  <ApprovedWorkSection open={open} onNotify={onNotify} />
                </div>
              </div>
            </section>
          </div>

          {/* 2. 화면 · 내 정보: 테마 · 글자 크기 · 기본 프로필 · 직무 전환 */}
          <div
            id="sd-panel-general"
            role="tabpanel"
            aria-labelledby="sd-tab-general"
            className="sd-panel"
            hidden={activeTab !== 'general'}
            style={activeTab !== 'general' ? { display: 'none' } : undefined}
          >
            {showDisplaySection && (
              <section className="sd-card" aria-label="화면 설정">
                <div className="sd-card-head">
                  <h3 className="sd-card-title">
                    <span className="sd-icon-mark is-violet" aria-hidden="true">
                      <SlidersHorizontal size={15} />
                    </span>
                    화면
                  </h3>
                  <span className="sd-caption">누르면 바로 저장돼요</span>
                </div>

                {onChangeThemePref && (
                  <ThemeSettingsSection
                    value={themePref || normalizeThemePref(settings.theme)}
                    onChange={onChangeThemePref}
                  />
                )}

                {onChangeThemePref && onChangeFontSize && <hr className="sd-divider" />}

                {onChangeFontSize && (
                  <FontSizeSettingsSection
                    value={fontSize || normalizeFontSize((settings as SettingsWithFontSize).font_size)}
                    onChange={onChangeFontSize}
                  />
                )}
              </section>
            )}

            <section className="sd-card" aria-label="내 기본 정보">
              <div className="sd-card-head">
                <h3 className="sd-card-title">
                  <span className="sd-icon-mark" aria-hidden="true">
                    <User size={15} />
                  </span>
                  내 기본 프로필
                </h3>
                <span className="sd-caption">이력서 · 포트폴리오 머리말에 쓰여요</span>
              </div>

              <div className="sd-profile-grid">
                <div className="sd-field">
                  <label htmlFor="settings-profile-name" className="sd-label">
                    이름
                  </label>
                  <input
                    id="settings-profile-name"
                    className="input"
                    value={profile.name}
                    onChange={(e) => editProfile({ name: e.target.value })}
                    placeholder="홍길동"
                  />
                </div>
                <div className="sd-field">
                  <label htmlFor="settings-profile-role" className="sd-label">
                    대표 직무 · 한 줄 소개
                  </label>
                  <input
                    id="settings-profile-role"
                    className="input"
                    value={profile.role}
                    onChange={(e) => editProfile({ role: e.target.value })}
                    placeholder="예: 서비스 기획 지원자, 백엔드 개발자"
                  />
                </div>
                <div className="sd-field">
                  <label htmlFor="settings-profile-contact" className="sd-label">
                    연락처 · 이메일
                  </label>
                  <input
                    id="settings-profile-contact"
                    className="input"
                    value={profile.contact}
                    onChange={(e) => editProfile({ contact: e.target.value })}
                    placeholder="이력서에 표시할 전화번호와 이메일"
                  />
                </div>
                <div className="sd-field">
                  <label htmlFor="settings-profile-link" className="sd-label">
                    포트폴리오 · 개인 링크
                  </label>
                  <input
                    id="settings-profile-link"
                    className="input"
                    value={profile.link}
                    onChange={(e) => editProfile({ link: e.target.value })}
                    placeholder="예: https://portfolio.example.com"
                  />
                </div>
              </div>

              <hr className="sd-divider" />

              <div className="sd-fold">
                <button
                  type="button"
                  className="sd-fold-trigger"
                  aria-expanded={pivotOpen}
                  aria-controls="sd-fold-pivot"
                  onClick={() => setPivotOpen((v) => !v)}
                >
                  <span className="sd-fold-left">
                    <span className="sd-icon-mark is-peach" aria-hidden="true">
                      <ArrowRightLeft size={15} />
                    </span>
                    <span className="sd-fold-text">
                      <span className="sd-fold-title">직무 전환 설정</span>
                      <span className={`sd-fold-summary${pivotSummary.active ? ' is-accent' : ''}`}>
                        {pivotSummary.text}
                      </span>
                    </span>
                  </span>
                  <ChevronDown size={17} className="sd-fold-chevron" aria-hidden="true" />
                </button>

                <div id="sd-fold-pivot" className="sd-fold-body" hidden={!pivotOpen}>
                  <CareerPivotSettingsSection value={careerPivot} onChange={(next) => edit({ career_pivot: next })} />
                </div>
              </div>
            </section>
          </div>

          {/* 3. 자료 관리: 자동 백업 · 복구 · 내 자료 폴더 · 프로그램 업데이트 */}
          <div
            id="sd-panel-data"
            role="tabpanel"
            aria-labelledby="sd-tab-data"
            className="sd-panel"
            hidden={activeTab !== 'data'}
            style={activeTab !== 'data' ? { display: 'none' } : undefined}
          >
            <div className="sd-card">
              <BackupSettingsSection
                open={open}
                onNotify={onNotify}
                openRestore={openRestore}
                sync={dataFolder?.sync}
              />
            </div>

            <section className="sd-card" aria-label="내 자료 폴더">
              <div className="sd-folder-row">
                <div className="sd-folder-info">
                  <h3 className="sd-card-title">
                    <span className="sd-icon-mark is-sky" aria-hidden="true">
                      <Database size={15} />
                    </span>
                    내 자료 폴더
                  </h3>
                  {readingFolder && !dataFolder ? <Activity label="내 자료 폴더 확인 중"/>
                    : <code className="sd-folder-path">{dataFolder?.path || dbDir || 'career_db/'}</code>}
                  <span className="sd-caption">내 경험과 첨부 파일은 이 컴퓨터 폴더에 저장돼요.</span>
                </div>
                {dataFolder && (
                  <button type="button" className="sd-btn sd-btn-soft" disabled={openingFolder}
                    aria-busy={openingFolder} onClick={() => void openDataFolder()}>
                    {openingFolder ? <Activity variant="button" label="자료 폴더 여는 중"/>
                      : <><FolderOpen size={15} aria-hidden="true" /> 폴더 열기</>}
                  </button>
                )}
              </div>
              {folderErr && (
                <p className="sd-err" role="alert">
                  {folderErr}
                </p>
              )}
            </section>

            {studioUpdate && (
              <div className="sd-card sd-update-card">
                <StudioUpdate update={studioUpdate} />
              </div>
            )}
          </div>
        </div>

        <footer className="settings-dialog-footer sd-foot">
          <span className={`sd-foot-note${isDirty ? ' is-dirty' : ''}`}>
            {isDirty ? (
              <>
                <i className="sd-dirty-dot" aria-hidden="true" />
                저장하지 않은 변경이 있어요.
              </>
            ) : activeTab === 'data' ? (
              '백업 · 복구 · 폴더 동작은 바로 적용돼요.'
            ) : (
              '화면 밝기 · 유리 효과 · 글자 크기 · 백업은 누르면 바로 적용돼요.'
            )}
          </span>
          <div className="sd-foot-actions">
            <button type="button" className="sd-btn" onClick={() => closeRef.current()} disabled={saving}>
              {isDirty ? '취소' : '닫기'}
            </button>
            <button type="button" className="sd-btn sd-btn-primary" disabled={saving} aria-busy={saving} onClick={save}>
              {saving ? <Activity variant="button" label="설정 저장 중"/> : <><Check size={15} aria-hidden="true" /> 설정 저장</>}
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
};
