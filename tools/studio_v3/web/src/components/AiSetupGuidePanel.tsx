import { Activity } from './motion/Activity';
import React, { useMemo, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  RefreshCw,
  Terminal,
} from 'lucide-react';
import type { AgentInfo, AgentInstallGuide } from '../types';
import './AiSetupGuidePanel.css';

export const FALLBACK_INSTALL_GUIDES: Record<string, AgentInstallGuide> = {
  claude: {
    id: 'claude',
    name: 'Claude Code',
    mac: [
      '터미널에서 Claude Code를 설치한 뒤 `claude` 명령으로 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    windows: [
      'PowerShell(또는 터미널)에서 Claude Code를 설치한 뒤 `claude` 명령으로 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    login_cmd: 'claude',
    login_guide: '터미널에서 `claude` 를 실행해 Anthropic 계정으로 로그인해 주세요.',
    docs_url: 'https://code.claude.com/docs/en/setup',
  },
  codex: {
    id: 'codex',
    name: 'Codex',
    mac: [
      '터미널에서 `npm install -g @openai/codex` 로 설치한 뒤 `codex login` 으로 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    windows: [
      'PowerShell에서 Node.js 설치 후 `npm install -g @openai/codex` 로 설치하고 `codex login` 으로 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    login_cmd: 'codex login',
    login_guide: '터미널에서 `codex login` 을 실행해 ChatGPT 계정으로 로그인해 주세요.',
    docs_url: 'https://developers.openai.com/codex/windows',
  },
  gemini: {
    id: 'gemini',
    name: 'Gemini (Antigravity)',
    mac: [
      'Antigravity CLI(`agy`)를 이 컴퓨터에 설치한 뒤 터미널에서 `agy login` 으로 Google 계정에 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    windows: [
      'Antigravity CLI(`agy`)를 Windows에 설치하고 PATH에 등록한 뒤 PowerShell에서 `agy login` 으로 로그인해 주세요.',
      '설치 뒤 위 ‘다시 찾기’를 누르면 바로 연결돼요.',
    ],
    login_cmd: 'agy login',
    login_guide: '터미널에서 `agy login` 을 실행해 Google 계정으로 로그인해 주세요.',
    docs_url: '',
  },
};

export function detectDefaultOs(serverPlatform?: string): 'mac' | 'windows' {
  if (serverPlatform === 'windows') return 'windows';
  if (serverPlatform === 'mac') return 'mac';
  if (typeof navigator !== 'undefined' && /win/i.test(navigator.platform || navigator.userAgent || '')) {
    return 'windows';
  }
  return 'mac';
}

export function getAgentGuide(agent?: AgentInfo | null, fallbackId = 'claude'): AgentInstallGuide {
  if (agent?.install_guide) return agent.install_guide;
  const id = agent?.id || fallbackId;
  return FALLBACK_INSTALL_GUIDES[id] || FALLBACK_INSTALL_GUIDES.claude;
}

export function emitAgentsUpdated(nextAgents: AgentInfo[]): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('jaso-agents-updated', { detail: nextAgents }));
  }
}

interface GuideBoxProps {
  agent?: AgentInfo | null;
  fallbackId?: string;
  installed?: boolean;
  serverPlatform?: string;
}

export const AgentInstallGuideBox: React.FC<GuideBoxProps> = ({
  agent,
  fallbackId = 'claude',
  installed = false,
  serverPlatform,
}) => {
  const [osTab, setOsTab] = useState<'mac' | 'windows'>(() => detectDefaultOs(serverPlatform));
  const guide = getAgentGuide(agent, fallbackId);
  const steps = osTab === 'windows' ? guide.windows : guide.mac;

  return (
    <div className={`ai-guide-card${installed ? '' : ' is-warn'}`} aria-label={`${guide.name} 설치 및 로그인 안내`}>
      <div className="ai-guide-head">
        <span className="ai-guide-title">
          <Terminal size={14} aria-hidden="true" />
          {installed
            ? `${guide.name} 로그인했는지 보기`
            : `${guide.name} 설치 · 로그인 방법`}
        </span>
        <div className="ai-setup-os-tabs" role="tablist" aria-label="운영체제 선택">
          <button
            type="button"
            role="tab"
            aria-selected={osTab === 'mac'}
            className={`ai-setup-os-tab${osTab === 'mac' ? ' is-active' : ''}`}
            onClick={() => setOsTab('mac')}
          >
            Mac
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={osTab === 'windows'}
            className={`ai-setup-os-tab${osTab === 'windows' ? ' is-active' : ''}`}
            onClick={() => setOsTab('windows')}
          >
            Windows
          </button>
        </div>
      </div>

      <p className="ai-guide-intro">
        터미널(명령을 입력하는 창)에서 각자 설치하고 로그인해요. 설치한 뒤에는 ‘다시 찾기’를 눌러 주세요.
      </p>

      {!installed && (
        <ol className="ai-guide-steps">
          {steps.map((line, idx) => (
            <li key={idx}>{line}</li>
          ))}
        </ol>
      )}

      <div className="ai-guide-login-box">
        <span className="ai-guide-login-label">로그인했는지 보기</span>
        <p className="ai-guide-login-text">
          {guide.login_guide}{' '}
          <code className="ai-guide-code">{guide.login_cmd}</code>
        </p>
      </div>

      {guide.docs_url ? (
        <p className="ai-guide-url-row">
          공식 안내 주소(직접 복사해 브라우저에 열어 주세요):{' '}
          <code className="ai-guide-code">{guide.docs_url}</code>
        </p>
      ) : (
        <p className="ai-guide-url-row">
          Antigravity CLI(<code className="ai-guide-code">agy</code>)는 Google Antigravity 공식 설치 안내에 따라 설치한 뒤 터미널에서{' '}
          <code className="ai-guide-code">agy login</code>으로 로그인해 주세요.
        </p>
      )}

      <p className="ai-guide-manual-note">
        AI가 깔려 있지 않아도 경험을 정리하고 다섯 종류의 지원 서류를 직접 작성해 저장할 수 있어요.
      </p>
    </div>
  );
};

interface PickerProps {
  agents: AgentInfo[];
  selectedAgent: string;
  onSelect: (agentId: string) => void;
  onRefresh: () => Promise<void>;
  refreshing: boolean;
  initializing?: boolean;
  refreshMsg: string | null;
  refreshErr: string | null;
  serverPlatform?: string;
}

export const AiAgentPickerSection: React.FC<PickerProps> = ({
  agents,
  selectedAgent,
  onSelect,
  onRefresh,
  refreshing,
  initializing,
  refreshMsg,
  refreshErr,
  serverPlatform,
}) => {
  const [showInstalledGuide, setShowInstalledGuide] = useState(false);

  const list = useMemo<AgentInfo[]>(() => {
    if (agents.length > 0) return agents;
    return [
      { id: 'claude', name: 'Claude Code', how: 'Anthropic 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.claude },
      { id: 'codex', name: 'Codex', how: 'ChatGPT 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.codex },
      { id: 'gemini', name: 'Gemini (Antigravity)', how: 'Google Antigravity 로컬 로그인', installed: false, install_guide: FALLBACK_INSTALL_GUIDES.gemini },
    ];
  }, [agents]);

  const currentAgent = list.find((a) => a.id === selectedAgent) || list[0];
  const currentInstalled = Boolean(currentAgent?.installed);

  return (
    <div className="ai-setup-wrap">
      <div className="ai-setup-toolbar">
        <span className="ai-setup-heading">연결할 AI 에이전트</span>
        <button
          type="button"
          className="ai-setup-refresh-btn"
          onClick={() => void onRefresh()}
          disabled={refreshing}
          aria-busy={refreshing}
        >
          {refreshing ? <Activity variant="button" label="설치된 AI 찾는 중"/>
            : <><RefreshCw size={13} aria-hidden="true" /> 다시 찾기</>}
        </button>
      </div>

      {initializing && <Activity label="AI 연결 상태 확인 중"/>}
      <div className="ai-agent-grid" role="radiogroup" aria-label="연결할 AI 에이전트 선택">
        {list.map((a) => {
          const selected = selectedAgent === a.id;
          return (
            <button
              key={a.id}
              type="button"
              role="radio"
              aria-checked={selected}
              className={`ai-agent-card${selected ? ' is-selected' : ''}`}
              onClick={() => onSelect(a.id)}
            >
              <div className="ai-agent-card-top">
                <strong className="ai-agent-card-name">{a.name}</strong>
                <span className={`ai-agent-status ${a.installed ? 'is-ok' : 'is-missing'}`}>
                  {a.installed ? (
                    <>
                      <CheckCircle2 size={12} aria-hidden="true" /> 깔려 있어요
                    </>
                  ) : (
                    <>
                      <AlertCircle size={12} aria-hidden="true" /> 깔려 있지 않아요
                    </>
                  )}
                </span>
              </div>
              <span className="ai-agent-card-how">{a.how}</span>
            </button>
          );
        })}
      </div>

      {refreshMsg && (
        <p className="ai-setup-status-msg" role="status" aria-live="polite">
          {refreshMsg}
        </p>
      )}
      {refreshErr && (
        <p className="ai-setup-status-msg is-err" role="alert">
          {refreshErr}
        </p>
      )}

      {!currentInstalled ? (
        <AgentInstallGuideBox
          agent={currentAgent}
          fallbackId={selectedAgent}
          installed={false}
          serverPlatform={serverPlatform}
        />
      ) : (
        <>
          <button
            type="button"
            className="ai-setup-toggle-btn"
            aria-expanded={showInstalledGuide}
            onClick={() => setShowInstalledGuide((v) => !v)}
          >
            {showInstalledGuide ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
            로그인했는지 보기 ({currentAgent?.name})
          </button>
          {showInstalledGuide && (
            <AgentInstallGuideBox
              agent={currentAgent}
              fallbackId={selectedAgent}
              installed={true}
              serverPlatform={serverPlatform}
            />
          )}
        </>
      )}
    </div>
  );
};
