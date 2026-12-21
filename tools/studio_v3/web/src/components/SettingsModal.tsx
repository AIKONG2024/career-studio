import React, { useEffect, useRef, useState } from 'react';
import { Check, Database, KeyRound, Sparkles, User, X } from 'lucide-react';
import { api } from '../api';
import { StudioUpdate, type StudioUpdateController } from './StudioUpdate';
import { formatSaveError } from '../utils/saveGuard';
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
  type AiOptionsState,
  type LastUsedModelsState,
} from './AiModelSettingsSection';
import { AiAgentPickerSection, emitAgentsUpdated } from './AiSetupGuidePanel';

interface Props {
  open: boolean;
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

// Draft fields belong to a single opening of the dialog. Screen preferences
// are saved immediately and may update settings while that draft is being edited.
export const SettingsModal: React.FC<Props> = (props) =>
  props.open ? <SettingsDialog {...props} /> : null;

const SettingsDialog: React.FC<Props> = ({
  open,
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
  const prevFocusRef = useRef<HTMLElement | null>(null);
  const [agent, setAgent] = useState(settings.agent);
  const [localAgents, setLocalAgents] = useState<AgentInfo[]>(agents);
  const [serverPlatform, setServerPlatform] = useState<'mac' | 'windows' | 'other' | undefined>(undefined);
  const [refreshingAgents, setRefreshingAgents] = useState(false);
  const [refreshAgentsMsg, setRefreshAgentsMsg] = useState<string | null>(null);
  const [refreshAgentsErr, setRefreshAgentsErr] = useState<string | null>(null);
  const [aiOptions, setAiOptions] = useState<AiOptionsState>(() => normalizeAiOptions(settings.ai_options));
  const [lastUsedModels, setLastUsedModels] = useState<LastUsedModelsState>({
    claude: settings.last_used_models?.claude || '',
    codex: settings.last_used_models?.codex || '',
    gemini: settings.last_used_models?.gemini || '',
  });
  const [loadingLastUsed, setLoadingLastUsed] = useState(false);
  const [lastUsedErr, setLastUsedErr] = useState<string | null>(null);
  const [dartKey, setDartKey] = useState('');
  const [editingDartKey, setEditingDartKey] = useState(false);
  const [name, setName] = useState(settings.profile?.name || '');
  const [role, setRole] = useState(settings.profile?.role || '');
  const [contact, setContact] = useState(settings.profile?.contact || '');
  const [link, setLink] = useState(settings.profile?.link || '');
  const [careerPivot, setCareerPivot] = useState<CareerPivotState>(() =>
    normalizeCareerPivot((settings as SettingsWithCareerPivot).career_pivot)
  );
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);

  useEffect(() => {
    let alive = true;
    setLoadingLastUsed(true);
    setLastUsedErr(null);
    api
      .health()
      .then((h) => {
        if (!alive) return;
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
  }, []);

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
        if (!savingRef.current) onClose();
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
  }, [onClose]);

  const hasSavedDartKey = Boolean((settings as SettingsWithDartFlag).has_dart_api_key);

  const handleRefreshAgents = async () => {
    if (refreshingAgents) return;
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
      setRefreshingAgents(false);
    }
  };

  const save = async () => {
    if (savingRef.current) return;
    const claudeErr = validateAiModelName(aiOptions.claude.model);
    const codexErr = validateAiModelName(aiOptions.codex.model);
    const geminiErr = validateAiModelName(aiOptions.gemini.model);
    if (claudeErr || codexErr || geminiErr) {
      onNotify(claudeErr || codexErr || geminiErr || '모델 이름을 다시 확인해 주세요.', true);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    try {
      const patch: Partial<V3Settings> = {
        agent,
        ai_options: {
          claude: {
            model: aiOptions.claude.model.trim(),
            effort: aiOptions.claude.effort,
          },
          codex: {
            model: aiOptions.codex.model.trim(),
            effort: aiOptions.codex.effort,
          },
          gemini: {
            model: aiOptions.gemini.model.trim(),
            effort: aiOptions.gemini.effort,
          },
        },
        profile: {
          name: name.trim(),
          role: role.trim(),
          contact: contact.trim(),
          link: link.trim(),
        },
        ...( {
          career_pivot: {
            current_role: careerPivot.current_role.trim(),
            target_role: careerPivot.target_role.trim(),
          },
        } as SettingsWithCareerPivot ),
      };
      if (dartKey.trim()) {
        patch.dart_api_key = dartKey.trim();
      }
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

  return (
    <div className="modal-backdrop" onClick={() => { if (!savingRef.current) onClose(); }} role="dialog" aria-modal="true" aria-label="스튜디오 설정">
      <div ref={modalBoxRef} className="modal-box settings-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h2 style={{ margin: 0, fontSize: 15, fontWeight: 800 }}>스튜디오 설정</h2>
          <button ref={closeBtnRef} type="button" className="icon-btn" onClick={onClose} disabled={saving} aria-label="설정 창 닫기">
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="modal-body">
          {/* AI 연결 */}
          <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800 }}>
              <Sparkles size={14} style={{ color: 'var(--accent)' }} /> AI 연결
            </div>
            <AiAgentPickerSection
              agents={localAgents}
              selectedAgent={agent}
              onSelect={setAgent}
              onRefresh={handleRefreshAgents}
              refreshing={refreshingAgents}
              refreshMsg={refreshAgentsMsg}
              refreshErr={refreshAgentsErr}
              serverPlatform={serverPlatform}
            />
            <AiModelSettingsSection
              selectedAgent={agent}
              options={aiOptions}
              lastUsedModels={lastUsedModels}
              loadingLastUsed={loadingLastUsed}
              loadError={lastUsedErr}
              onChange={setAiOptions}
            />
          </section>

          {/* 내 기본 프로필 (이력서 · 포트폴리오 머리말) */}
          <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 800 }}>
              <User size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" /> 기본 프로필 (이력서 · 포트폴리오 자동 조립용)
            </h3>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <div>
                <label htmlFor="settings-profile-name" style={{ display: 'block', fontSize: 12, color: 'var(--mute)', marginBottom: 4 }}>이름</label>
                <input id="settings-profile-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="홍길동" />
              </div>
              <div>
                <label htmlFor="settings-profile-role" style={{ display: 'block', fontSize: 12, color: 'var(--mute)', marginBottom: 4 }}>대표 직무 · 한 줄 소개</label>
                <input id="settings-profile-role" className="input" value={role} onChange={(e) => setRole(e.target.value)} placeholder="예: 서비스 기획 지원자, 백엔드 개발자" />
              </div>
              <div>
                <label htmlFor="settings-profile-contact" style={{ display: 'block', fontSize: 12, color: 'var(--mute)', marginBottom: 4 }}>연락처 · 이메일</label>
                <input id="settings-profile-contact" className="input" value={contact} onChange={(e) => setContact(e.target.value)} placeholder="이력서에 표시할 전화번호와 이메일" />
              </div>
              <div>
                <label htmlFor="settings-profile-link" style={{ display: 'block', fontSize: 12, color: 'var(--mute)', marginBottom: 4 }}>포트폴리오 · 개인 링크</label>
                <input id="settings-profile-link" className="input" value={link} onChange={(e) => setLink(e.target.value)} placeholder="예: https://portfolio.example.com" />
              </div>
            </div>
          </section>

          <CareerPivotSettingsSection value={careerPivot} onChange={setCareerPivot} />
          {/* 화면 밝기 (밝게 · 어둡게 · 컴퓨터 따라) */}
          {onChangeThemePref && (
            <ThemeSettingsSection
              value={themePref || normalizeThemePref(settings.theme)}
              onChange={onChangeThemePref}
            />
          )}

          {/* 글자 크기 (작게 13 · 보통 15 · 크게 17) */}
          {onChangeFontSize && (
            <FontSizeSettingsSection
              value={fontSize || normalizeFontSize((settings as SettingsWithFontSize).font_size)}
              onChange={onChangeFontSize}
            />
          )}

          {/* 승인한 작업 목록 · 취소 */}
          <ApprovedWorkSection open={open} onNotify={onNotify} />

          {studioUpdate && <StudioUpdate update={studioUpdate} />}

          {/* 내 자료 자동 백업 */}
          <BackupSettingsSection open={open} onNotify={onNotify} />

          {/* OpenDART 선택 연동 */}
          <DartKeySection
            hasSavedKey={hasSavedDartKey}
            value={dartKey}
            editing={editingDartKey}
            onEditingChange={setEditingDartKey}
            onChange={setDartKey}
            onCleared={(next) => onSaved(next)}
            onNotify={onNotify}
          />

          {/* 내 자료 저장 위치 */}
          <section
            style={{
              padding: '10px 12px',
              border: '1px solid var(--rule)',
              background: 'var(--soft-bg)',
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
              fontSize: 12,
              color: 'var(--mute)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color: 'var(--ink)' }}>
              <Database size={13} aria-hidden="true" /> 이 컴퓨터의 저장 폴더
            </div>
            <code style={{ fontSize: 12, wordBreak: 'break-all' }}>{dbDir || 'career_db/'}</code>
            <span>내 경험과 첨부 파일은 이 컴퓨터의 폴더에만 저장돼요. 파일 이름은 영문과 숫자로 정리해 한글 경로 오류를 막아요.</span>
          </section>

        </div>
        <div className="settings-dialog-footer">
          <span>화면 밝기와 글자 크기는 바로 저장돼요.</span>
          <button type="button" className="btn" onClick={onClose} disabled={saving}>
            취소
          </button>
          <button type="button" className="btn solid" disabled={saving} onClick={save}>
            <Check size={14} aria-hidden="true" /> {saving ? '저장 중…' : '설정 저장'}
          </button>
        </div>
      </div>
    </div>
  );
};
