import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Building2, Layers, Moon, Settings, Sun } from 'lucide-react';
import { api, nativeBridge, setOutboundApprovalHandler, translateClientError } from './api';
import { ErrorNoticeStack, type NoticeToastItem } from './components/ErrorNoticeStack';
import { confirmAndFlushBeforeLeave, formatSaveError, installGlobalSaveListeners } from './utils/saveGuard';
import { loadLocation, saveLocationPatch } from './utils/locationMemory';
import { AiConnectionHelper } from './components/AiConnectionHelper';
import { OutboundApprovalModal } from './components/OutboundApprovalModal';
import { SettingsModal } from './components/SettingsModal';
import { StudioUpdateButton, StudioUpdateRestart, useStudioUpdate } from './components/StudioUpdate';
import { TrashDrawerButton } from './components/TrashModal';
import { ToolsMenu } from './components/ToolsMenu';
import { EmptyStartGuide } from './components/EmptyStartGuide';
import { BackgroundRunsIndicator } from './components/BackgroundRunsIndicator';
import { BackgroundRunsToast } from './components/BackgroundRunsToast';
import { emitNavigateToRun } from './utils/bgRunsStore';
import type { BackgroundRunItem } from './api_runs';
import {
  applyResolvedThemeToDom,
  normalizeThemePref,
  readStoredThemePref,
  resolveThemePref,
  subscribeSystemThemeChange,
  writeStoredThemePref,
  type ThemePref,
} from './utils/themePreference';
import {
  applyFontSizeToDom,
  normalizeFontSize,
  readStoredFontSize,
  writeStoredFontSize,
  type FontSizePref,
  type SettingsWithFontSize,
} from './utils/fontSizePreference';
import { SourcesSpace } from './components/SourcesSpace';
import { StyleRlhfSpace } from './components/StyleRlhfSpace';
import { TargetsSpace } from './components/TargetsSpace';
import type { AgentInfo, SourceItem, TargetItem, ThemeMode, V3Settings } from './types';
import type { OutboundPreview } from './types_outbound';

type Space = 'sources' | 'targets' | 'style';

const DEFAULT_SETTINGS: V3Settings = {
  agent: 'claude',
  theme: 'tomoshibi',
  dart_api_key: '',
  profile: { name: '', role: '', contact: '', link: '' },
};

export const App: React.FC = () => {
  const [space, setSpace] = useState<Space>(() => loadLocation().space);
  const [themePref, setThemePref] = useState<ThemePref>(() => readStoredThemePref());
  const [theme, setTheme] = useState<ThemeMode>(() => resolveThemePref(readStoredThemePref()));
  const [fontSize, setFontSize] = useState<FontSizePref>(() => readStoredFontSize());
  const [settings, setSettings] = useState<V3Settings>(DEFAULT_SETTINGS);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [jobGroups, setJobGroups] = useState<{ name: string; meaning: string }[]>([]);
  const [dbDir, setDbDir] = useState('');
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [targets, setTargets] = useState<TargetItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [emptyGuideDismissed, setEmptyGuideDismissed] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const closeSettings = useCallback(() => setSettingsOpen(false), []);
  const [toasts, setToasts] = useState<NoticeToastItem[]>([]);
  const [approvalReq, setApprovalReq] = useState<{
    preview: OutboundPreview;
    resolve: (approved: boolean) => void;
  } | null>(null);
  const approvalQueueRef = useRef<{ preview: OutboundPreview; resolve: (approved: boolean) => void }[]>([]);

  const studioUpdate = useStudioUpdate(() => {
    if (loading) return '자료를 불러오고 있어요.';
    if (settingsOpen) return '설정을 저장하거나 닫아 주세요.';
    if (approvalReq || approvalQueueRef.current.length) return 'AI 작업 승인 창을 먼저 마무리해 주세요.';
    if (space === 'style') return '문체 화면을 마무리한 뒤 다시 시도해 주세요.';
    return '';
  });

  const settleApproval = useCallback((approved: boolean) => {
    setApprovalReq((cur) => {
      if (cur) cur.resolve(approved);
      return approvalQueueRef.current.shift() || null;
    });
  }, []);

  useEffect(() => {
    setOutboundApprovalHandler(
      (preview) =>
        new Promise<boolean>((resolve) => {
          const item = { preview, resolve };
          setApprovalReq((cur) => {
            if (!cur) return item;
            approvalQueueRef.current.push(item);
            return cur;
          });
        })
    );
    return () => {
      setOutboundApprovalHandler(null);
    };
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const notify = useCallback((msg: string, isErr = false) => {
    const id = Date.now() + Math.random();
    const cleanMsg = isErr ? translateClientError(msg, '요청을 처리하지 못했어요. 잠시 뒤 다시 해 보기를 눌러 주세요.') : msg;
    setToasts((prev) => [...prev.slice(-3), { id, msg: cleanMsg, isErr }]);
    if (!isErr) {
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 4200);
    }
  }, []);

  const syncTitle = useCallback((title: string) => {
    document.title = title;
    nativeBridge.post({ action: 'title', title });
  }, []);

  useEffect(() => {
    return installGlobalSaveListeners({ enableUnloadGuard: true, enableAutoRetry: true });
  }, []);

  const switchSpace = useCallback(async (next: Space) => {
    if (next === space && !(!emptyGuideDismissed && sources.length === 0 && targets.length === 0)) return;
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return;
    setEmptyGuideDismissed(true);
    setSpace(next);
  }, [space, emptyGuideDismissed, sources.length, targets.length]);

  const handleNavigateRun = useCallback(async (run: BackgroundRunItem) => {
    const nextSpace: Space = run.mode === 'source_chat' ? 'sources' : 'targets';
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return;
    emitNavigateToRun(run);
    setSpace(nextSpace);
  }, []);

  const applyThemePref = useCallback((nextPref: ThemePref, persist = false) => {
    const resolved = resolveThemePref(nextPref);
    setThemePref(nextPref);
    setTheme(resolved);
    writeStoredThemePref(nextPref);
    applyResolvedThemeToDom(resolved);
    nativeBridge.post({ action: 'theme', theme: resolved });
    if (persist) {
      api.saveSettings({ theme: nextPref as any }).then(setSettings).catch((e) => {
        notify(formatSaveError(e, '화면 밝기 설정을 저장하지 못했어요.'), true);
      });
    }
  }, [notify]);

  const applyTheme = useCallback((next: ThemeMode, persist = false) => {
    applyThemePref(next, persist);
  }, [applyThemePref]);

  const applyFontSize = useCallback((nextSize: FontSizePref, persist = false) => {
    const safe = normalizeFontSize(nextSize);
    setFontSize(safe);
    writeStoredFontSize(safe);
    applyFontSizeToDom(safe);
    if (persist) {
      api.saveSettings({ font_size: safe } as any).then(setSettings).catch((e) => {
        notify(formatSaveError(e, '글자 크기 설정을 저장하지 못했어요.'), true);
      });
    }
  }, [notify]);

  useEffect(() => {
    applyFontSizeToDom(fontSize);
  }, [fontSize]);

  useEffect(() => {
    if (themePref !== 'system') return;
    return subscribeSystemThemeChange(() => {
      const resolved = resolveThemePref('system');
      setTheme(resolved);
      applyResolvedThemeToDom(resolved);
      nativeBridge.post({ action: 'theme', theme: resolved });
    });
  }, [themePref]);

  const refreshSources = useCallback(async () => {
    const res = await api.listSources();
    setSources(res.items || []);
  }, []);

  const refreshTargets = useCallback(async () => {
    const res = await api.listTargets();
    setTargets(res.items || []);
  }, []);

  const reloadWorkspace = useCallback(async () => {
    try {
      const [h, s, t] = await Promise.all([api.health(), api.listSources(), api.listTargets()]);
      setSettings(h.settings || DEFAULT_SETTINGS);
      setAgents(h.agents || []);
      setJobGroups(h.job_groups || []);
      setDbDir(h.db_dir || '');
      setSources(s.items || []);
      setTargets(t.items || []);
      const initPref = normalizeThemePref(h.settings?.theme);
      applyThemePref(initPref, false);
      const initFs = normalizeFontSize((h.settings as SettingsWithFontSize | undefined)?.font_size);
      applyFontSize(initFs, false);
    } catch (e: any) {
      notify(translateClientError(e?.message, '서버와 연결하지 못했어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.'), true);
    }
  }, [applyFontSize, applyThemePref, notify]);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [h, s, t] = await Promise.all([api.health(), api.listSources(), api.listTargets()]);
        if (!alive) return;
        setSettings(h.settings || DEFAULT_SETTINGS);
        setAgents(h.agents || []);
        setJobGroups(h.job_groups || []);
        setDbDir(h.db_dir || '');
        setSources(s.items || []);
        setTargets(t.items || []);
        const initPref = normalizeThemePref(h.settings?.theme);
        applyThemePref(initPref, false);
        const initFs = normalizeFontSize((h.settings as SettingsWithFontSize | undefined)?.font_size);
        applyFontSize(initFs, false);
      } catch (e: any) {
        if (alive) notify(translateClientError(e?.message, '서버와 연결하지 못했어요. 커리어 스튜디오가 켜져 있는지 확인해 주세요.'), true);
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [applyFontSize, applyThemePref, notify]);

  useEffect(() => {
    saveLocationPatch({ space });
    if (space === 'sources') {
      syncTitle('내 경험 — 커리어 스튜디오');
    } else if (space === 'style') {
      syncTitle('문체 고르기 — 커리어 스튜디오');
    } else {
      syncTitle('지원할 곳 — 커리어 스튜디오');
    }
  }, [space, syncTitle]);

  return (
    <>
    <div className="v3-root">
      {/* 초심플 상단 바 (46px): 브랜드 | 2공간 전환 | 도구 + 테마 + 설정 */}
      <header className="v3-topbar">
        <div className="v3-top-left">
          <span className="v3-brand">※ 커리어 스튜디오</span>
          <span className="v3-vsep" />
          <nav className="seg" aria-label="작업 공간 전환">
            <button
              className={space === 'sources' ? 'active' : ''}
              onClick={() => void switchSpace('sources')}
            >
              <Layers size={13} /> 내 경험 ({sources.length})
            </button>
            <button
              className={space === 'targets' ? 'active' : ''}
              onClick={() => void switchSpace('targets')}
            >
              <Building2 size={13} /> 지원할 곳 ({targets.length})
            </button>
          </nav>
        </div>

        <div className="v3-top-right">
          <ToolsMenu
            active={space === 'style'}
            onSelectStyle={() => void switchSpace('style')}
          />
          <div className="seg" role="group" aria-label="화면 밝기">
            <button
              type="button"
              className={theme === 'paper' ? 'active' : ''}
              aria-pressed={theme === 'paper'}
              onClick={() => applyTheme('paper', true)}
              title="밝은 화면으로 전환해요"
            >
              <Sun size={12} aria-hidden="true" /> 밝게
            </button>
            <button
              type="button"
              className={theme === 'tomoshibi' ? 'active' : ''}
              aria-pressed={theme === 'tomoshibi'}
              onClick={() => applyTheme('tomoshibi', true)}
              title="어두운 화면으로 전환해요"
            >
              <Moon size={12} aria-hidden="true" /> 어둡게
            </button>
          </div>
          <BackgroundRunsIndicator onNavigateRun={(run) => void handleNavigateRun(run)} onNotify={notify} />
          <TrashDrawerButton
            watchCount={sources.length + targets.length}
            onRestored={async () => {
              await Promise.all([refreshSources(), refreshTargets()]);
            }}
            onNotify={notify}
          />
          <StudioUpdateButton update={studioUpdate} />
          <button
            type="button"
            className="icon-btn"
            onClick={() => setSettingsOpen(true)}
            title="AI 연결 · 기본 정보 · 화면 · OpenDART 설정"
            aria-label="설정 열기"
          >
            <Settings size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      <AiConnectionHelper agents={agents} settings={settings} loading={loading} onAgentsChange={setAgents} onSettingsChange={setSettings} onOpenSettings={() => setSettingsOpen(true)} onNotify={notify} />

      {/* 메인 공간 */}
      <main className="v3-main">
        {loading ? (
          <div
            style={{
              height: '100%',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexDirection: 'column',
              gap: 10,
              color: 'var(--mute)',
            }}
          >
            <span className="display-title" style={{ fontSize: 22, color: 'var(--ink)' }}>
              ※
            </span>
            <span style={{ fontSize: 13 }}>내 경험을 불러오는 중이에요…</span>
          </div>
        ) : sources.length === 0 && targets.length === 0 && !emptyGuideDismissed ? (
          <EmptyStartGuide
            agents={agents}
            onGoSources={() => {
              setEmptyGuideDismissed(true);
              setSpace('sources');
            }}
            onGoTargets={() => {
              setEmptyGuideDismissed(true);
              setSpace('targets');
            }}
            onGoWrite={() => {
              setEmptyGuideDismissed(true);
              setSpace('targets');
            }}
            onOpenSettings={() => setSettingsOpen(true)}
            onDismiss={() => setEmptyGuideDismissed(true)}
          />
        ) : space === 'sources' ? (
          <SourcesSpace
            sources={sources}
            agentId={settings.agent}
            onRefresh={refreshSources}
            onNotify={notify}
          />
        ) : space === 'style' ? (
          <StyleRlhfSpace onNotify={notify} />
        ) : (
          <TargetsSpace
            targets={targets}
            sources={sources}
            jobGroups={jobGroups}
            profile={settings.profile}
            agentId={settings.agent}
            theme={theme}
            onRefreshTargets={refreshTargets}
            onGoSources={() => void switchSpace('sources')}
            onTitleChange={syncTitle}
            onNotify={notify}
          />
        )}
      </main>

      <SettingsModal
        open={settingsOpen}
        studioUpdate={studioUpdate}
        settings={settings}
        agents={agents}
        dbDir={dbDir}
        themePref={themePref}
        onChangeThemePref={(nextPref) => applyThemePref(nextPref, true)}
        fontSize={fontSize}
        onChangeFontSize={(nextSize) => applyFontSize(nextSize, true)}
        onClose={closeSettings}
        onSaved={(next) => {
          setSettings(next);
          if (next.theme) {
            const p = normalizeThemePref(next.theme);
            if (p !== themePref) applyThemePref(p, false);
          }
          const nextFs = (next as SettingsWithFontSize).font_size;
          if (nextFs !== undefined) {
            const nf = normalizeFontSize(nextFs);
            if (nf !== fontSize) applyFontSize(nf, false);
          }
        }}
        onNotify={notify}
      />

      <OutboundApprovalModal
        preview={approvalReq?.preview || null}
        onApproved={() => settleApproval(true)}
        onDeclined={() => settleApproval(false)}
      />

      <BackgroundRunsToast onNavigateRun={(run) => void handleNavigateRun(run)} />

      <ErrorNoticeStack
        items={toasts}
        onDismiss={dismissToast}
        onDefaultRetry={reloadWorkspace}
      />
    </div>
    <StudioUpdateRestart update={studioUpdate} />
    </>
  );
};
