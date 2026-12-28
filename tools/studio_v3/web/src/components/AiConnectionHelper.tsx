import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  RefreshCw,
  Settings,
  X,
} from 'lucide-react';
import { api, setMissingAgentHandler, type MissingAgentInfo } from '../api';
import type { AgentInfo, V3Settings } from '../types';
import { AgentInstallGuideBox, FALLBACK_INSTALL_GUIDES } from './AiSetupGuidePanel';
import './AiConnectionHelper.css';

interface Props {
  agents: AgentInfo[];
  settings: V3Settings;
  loading: boolean;
  onAgentsChange: (next: AgentInfo[]) => void;
  onSettingsChange: (next: V3Settings) => void;
  onOpenSettings: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export const AiConnectionHelper: React.FC<Props> = ({
  agents,
  settings,
  loading,
  onAgentsChange,
  onSettingsChange,
  onOpenSettings,
  onNotify,
}) => {
  const [dismissed, setDismissed] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [platform, setPlatform] = useState<'mac' | 'windows' | 'other' | undefined>(undefined);
  const [modalReq, setModalReq] = useState<{
    info: MissingAgentInfo;
    resolve: (recovered: boolean) => void;
  } | null>(null);
  const [modalMsg, setModalMsg] = useState<string | null>(null);
  const [modalSwitching, setModalSwitching] = useState(false);
  const installedCheck = useRef(false);
  const switchingAgent = useRef(false);
  const modalVersion = useRef(0);

  const modalBoxRef = useRef<HTMLDivElement>(null);
  const primaryBtnRef = useRef<HTMLButtonElement>(null);
  const prevFocusRef = useRef<HTMLElement | null>(null);

  const closeModal = useCallback((recovered: boolean) => {
    modalVersion.current++;
    setModalMsg(null);
    setModalReq((cur) => {
      if (cur) cur.resolve(recovered);
      return null;
    });
  }, []);

  useEffect(() => {
    setMissingAgentHandler(
      (info) =>
        new Promise<boolean>((resolve) => {
          modalVersion.current++;
          setModalMsg(null);
          if (info.platform) setPlatform(info.platform);
          setModalReq((cur) => {
            if (cur) cur.resolve(false);
            return { info, resolve };
          });
        })
    );
    return () => {
      setMissingAgentHandler(null);
    };
  }, []);

  useEffect(() => {
    const onUpdated = (e: Event) => {
      const next = (e as CustomEvent<AgentInfo[]>).detail;
      if (Array.isArray(next)) onAgentsChange(next);
    };
    window.addEventListener('jaso-agents-updated', onUpdated);
    return () => window.removeEventListener('jaso-agents-updated', onUpdated);
  }, [onAgentsChange]);

  useEffect(() => {
    if (!modalReq) return;
    prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const t = window.setTimeout(() => {
      primaryBtnRef.current?.focus();
    }, 10);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeModal(false);
        return;
      }
      if (e.key === 'Tab' && modalBoxRef.current) {
        const nodes = Array.from(modalBoxRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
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
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener('keydown', onKeyDown, true);
      if (prevFocusRef.current && document.contains(prevFocusRef.current)) {
        prevFocusRef.current.focus();
      }
    };
  }, [modalReq, closeModal]);

  const list = useMemo<AgentInfo[]>(() => {
    if (agents.length > 0) return agents;
    return [
      { id: 'claude', name: 'Claude Code', how: 'Anthropic 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.claude },
      { id: 'codex', name: 'Codex', how: 'ChatGPT 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.codex },
      { id: 'gemini', name: 'Gemini (Antigravity)', how: 'Google Antigravity 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.gemini },
    ];
  }, [agents]);

  const selectedAgentInfo = list.find((a) => a.id === settings.agent) || list[0];
  const installedList = list.filter((a) => a.installed);
  const selectedMissing = !loading && Boolean(selectedAgentInfo && !selectedAgentInfo.installed);

  const handleRefresh = async (fromModal = false) => {
    if (installedCheck.current) return;
    installedCheck.current = true;
    const version = modalVersion.current;
    setRefreshing(true);
    setModalMsg(null);
    try {
      const res = await api.refreshAgents();
      const next = res.agents || [];
      if (res.platform) setPlatform(res.platform);
      onAgentsChange(next);
      const foundCount = next.filter((a) => a.installed).length;
      if (fromModal && modalReq) {
        if (version !== modalVersion.current) return;
        const matched = next.find((a) => a.id === modalReq.info.agent_id && a.installed);
        if (matched) {
          onNotify(`${matched.name}를 찾았어요. 바로 이어서 진행할게요.`);
          closeModal(true);
          return;
        }
        setModalMsg(
          foundCount > 0
            ? `아직 ${modalReq.info.agent_name}는 찾지 못했어요. 아래에서 이미 깔린 AI로 바꾸거나 설치 후 다시 눌러 주세요.`
            : '아직 깔린 AI를 찾지 못했어요. 설치한 뒤 터미널을 새로 열고 다시 눌러 주세요.'
        );
      } else {
        onNotify(
          foundCount > 0
            ? `깔린 AI ${foundCount}개를 찾았어요.`
            : '아직 깔린 AI를 찾지 못했어요. AI 없이 손으로 계속 쓰실 수 있어요.'
        );
      }
    } catch {
      const errMsg = 'AI 설치 상태를 다시 확인하지 못했어요. 잠시 뒤 다시 눌러 주세요.';
      if (fromModal) { if (version === modalVersion.current) setModalMsg(errMsg); }
      else onNotify(errMsg, true);
    } finally {
      installedCheck.current = false;
      setRefreshing(false);
    }
  };

  const handleQuickSwitch = async (targetAgent: { id: string; name: string }, fromModal = false) => {
    if (switchingAgent.current) return;
    switchingAgent.current = true;
    const version = modalVersion.current;
    setModalSwitching(true);
    try {
      const saved = await api.saveSettings({ agent: targetAgent.id });
      onSettingsChange(saved);
      onNotify(`${targetAgent.name}로 바꿨어요.`);
      if (fromModal && version === modalVersion.current) {
        closeModal(true);
      }
    } catch {
      onNotify('AI 설정을 바꾸지 못했어요. 설정 창에서 다시 골라 주세요.', true);
    } finally {
      switchingAgent.current = false;
      setModalSwitching(false);
    }
  };

  const modalAgent = modalReq
    ? list.find((a) => a.id === modalReq.info.agent_id) || {
        id: modalReq.info.agent_id,
        name: modalReq.info.agent_name,
        how: '',
        installed: false,
        install_guide: modalReq.info.install_guide,
      }
    : null;

  const modalAlts = modalReq
    ? modalReq.info.installed_alternatives && modalReq.info.installed_alternatives.length > 0
      ? modalReq.info.installed_alternatives
      : installedList.map((a) => ({ id: a.id, name: a.name }))
    : [];

  return (
    <>
      {selectedMissing && !dismissed && (
        <aside className="ai-first-banner" aria-label="AI 연결 상태 안내" data-testid="ai-first-banner">
          <div className="ai-first-banner-row">
            <div className="ai-first-banner-left">
              <span className="ai-first-banner-lead">
                <AlertCircle size={15} style={{ color: 'var(--warn)' }} aria-hidden="true" />
                {installedList.length === 0
                  ? '아직 깔린 AI가 없어요'
                  : `고른 AI(${selectedAgentInfo.name})가 깔려 있지 않아요`}
              </span>
              <div className="ai-first-banner-chips" aria-label="AI 에이전트별 설치 상태">
                {list.map((a) => (
                  <span
                    key={a.id}
                    className={`ai-first-chip ${a.installed ? 'is-ok' : 'is-missing'}`}
                  >
                    {a.installed ? (
                      <CheckCircle2 size={12} aria-hidden="true" />
                    ) : (
                      <AlertCircle size={12} aria-hidden="true" />
                    )}
                    {a.name} · {a.installed ? '깔려 있어요' : '깔려 있지 않아요'}
                  </span>
                ))}
              </div>
            </div>

            <div className="ai-first-banner-actions">
              {installedList.length > 0 && (
                <button
                  type="button"
                  className="ai-first-btn is-accent"
                  disabled={modalSwitching}
                  aria-busy={modalSwitching}
                  onClick={() => void handleQuickSwitch(installedList[0], false)}
                >
                  {modalSwitching ? <Activity variant="button" label="AI 설정 바꾸는 중"/> : installedList[0].name + '로 바로 쓰기'}
                </button>
              )}
              <button
                type="button"
                className="ai-first-btn"
                disabled={refreshing}
                aria-busy={refreshing}
                onClick={() => void handleRefresh(false)}
              >
                {refreshing ? <Activity variant="button" label="설치된 AI 찾는 중"/>
                  : <><RefreshCw size={12} aria-hidden="true" /> 다시 찾기</>}
              </button>
              <button
                type="button"
                className="ai-first-btn"
                aria-expanded={guideOpen}
                onClick={() => setGuideOpen((v) => !v)}
              >
                {guideOpen ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                설치 · 로그인 보기
              </button>
              <button type="button" className="ai-first-btn" onClick={onOpenSettings}>
                <Settings size={12} aria-hidden="true" /> 설정
              </button>
              <button
                type="button"
                className="ai-first-btn"
                aria-label="안내 접어 두기"
                onClick={() => setDismissed(true)}
              >
                접어 두기
              </button>
            </div>
          </div>

          <p className="ai-first-banner-sub">
            AI가 없어도 경험을 정리하고 다섯 종류의 지원 서류를 직접 작성해 저장할 수 있어요.
          </p>

          {guideOpen && (
            <div className="ai-first-guide-wrap">
              {list.map((a) => (
                <AgentInstallGuideBox
                  key={a.id}
                  agent={a}
                  fallbackId={a.id}
                  installed={a.installed}
                  serverPlatform={platform}
                />
              ))}
            </div>
          )}
        </aside>
      )}

      {modalReq && modalAgent && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="ai-missing-modal-title"
          data-testid="ai-missing-modal"
          onClick={() => closeModal(false)}
        >
          <div
            ref={modalBoxRef}
            className="ai-missing-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="ai-missing-head">
              <h2 id="ai-missing-modal-title" className="ai-missing-title">
                <AlertCircle size={17} style={{ color: 'var(--bad)' }} aria-hidden="true" />
                고른 AI가 아직 깔려 있지 않아요
              </h2>
              <button
                type="button"
                className="ai-missing-close"
                aria-label="닫기"
                onClick={() => closeModal(false)}
              >
                <X size={16} />
              </button>
            </div>

            <div className="ai-missing-body">
              <p className="ai-missing-summary">
                <strong>{modalAgent.name}</strong>가 이 컴퓨터에서 보이지 않아 보내기 승인 창을 열지 않았어요.
                설치하고 로그인한 뒤 ‘다시 찾기’를 누르거나, AI 없이 손으로 계속 쓰실 수 있어요.
              </p>

              {modalMsg && (
                <p className="ai-setup-status-msg is-err" role="alert">
                  {modalMsg}
                </p>
              )}

              {modalAlts.length > 0 && (
                <div className="ai-missing-alt-box">
                  <span className="ai-missing-alt-text">
                    이미 깔려 있는 {modalAlts[0].name}로 바로 바꿀 수 있어요.
                  </span>
                  <button
                    type="button"
                    className="ai-first-btn is-accent"
                    disabled={modalSwitching}
                    aria-busy={modalSwitching}
                    onClick={() => void handleQuickSwitch(modalAlts[0], true)}
                  >
                    {modalSwitching ? <Activity variant="button" label="AI 설정 바꾸는 중"/> : modalAlts[0].name + '로 바꾸고 계속하기'}
                  </button>
                </div>
              )}

              <AgentInstallGuideBox
                agent={modalAgent}
                fallbackId={modalAgent.id}
                installed={false}
                serverPlatform={modalReq.info.platform || platform}
              />
            </div>

            <div className="ai-missing-foot">
              <button
                type="button"
                className="ai-first-btn"
                disabled={refreshing}
                aria-busy={refreshing}
                onClick={() => void handleRefresh(true)}
              >
                {refreshing ? <Activity variant="button" label="설치된 AI 찾는 중"/>
                  : <><RefreshCw size={12} aria-hidden="true" /> 다시 찾기</>}
              </button>
              <button
                type="button"
                className="ai-first-btn"
                onClick={() => {
                  closeModal(false);
                  onOpenSettings();
                }}
              >
                <Settings size={12} aria-hidden="true" /> AI 연결 설정 열기
              </button>
              <button
                ref={primaryBtnRef}
                type="button"
                className="ai-first-btn is-accent"
                onClick={() => closeModal(false)}
              >
                AI 없이 손으로 계속 쓰기
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
