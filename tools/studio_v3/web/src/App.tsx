import { startLocalJob } from './utils/localActivity';
import type { ShelfDraft } from './utils/newDraftRequest';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { StudioSymbol, WorkspaceNav, WorkspaceSearch, type Jump } from './components/workspace/WorkspaceNav';
import { Home } from './components/workspace/Home';
import { blankStart, runResearchStart, startInProgress } from './components/workspace/homeDesk';
import { requestPosting } from './utils/postingSession';
import { PostingWorkspace } from './components/intelligence/PostingWorkspace';
import { saveExample } from './components/reference/referenceApi';
import { droppedQuestionsNote } from './utils/droppedQuestions';
import { api, nativeBridge, req, setOutboundApprovalHandler, translateClientError } from './api';
import { ErrorNoticeStack, needsDismissal, type NoticeToastItem } from './components/ErrorNoticeStack';
import { ServerDownBanner } from './components/ServerDownBanner';
import { RestoredElsewhereNotice } from './components/RestoredElsewhereNotice';
import { isConflictNotice, useConflictShowing } from './components/ConflictBanner';
import { useServerDown } from './utils/serverAlive';
import { confirmAndFlushBeforeLeave, formatSaveError, installGlobalSaveListeners, registerSaveGuard, retryAllFailed } from './utils/saveGuard';
import { useOnSavedAgain } from './utils/savedAgain';
import { loadLocation, loadWindowLocation, resumeSpace, saveCoverIdForTarget, saveLocationPatch, setReferenceCoverOpening, type StudioSpace as Space } from './utils/locationMemory';
import {
  buildReturnLocationPatch,
  captureLiveWriteContext,
  clearWriteReturn,
  installWriteCursorTracker,
  loadWriteReturn,
  nextWriteReturnOnMove,
  resolveWriteReturn,
  saveWriteReturn,
  scheduleWritePositionRestore,
  shouldCaptureWriteReturn,
  type WriteReturnState,
} from './utils/writeReturn';
import { ReturnToWrite } from './components/focus/ReturnToWrite';
import { applyCurrentView, requestList, useNavApply, useNavHistory, useNavMoved } from './utils/navHistory';
import { AiConnectionHelper } from './components/AiConnectionHelper';
import { AiChoiceProvider } from './components/ScopedAiPicker';
import { OutboundApprovalModal } from './components/OutboundApprovalModal';
import { SettingsModal } from './components/SettingsModal';
import { StudioUpdateButton, StudioUpdateRestart, useStudioUpdate } from './components/StudioUpdate';
import { TrashDrawerButton } from './components/TrashModal';
import { EmptyStartGuide } from './components/EmptyStartGuide';
import { DamagedDataBanner, type DamagedNotice } from './components/DamagedDataBanner';
import { Activity } from './components/motion/Activity';
import { BackgroundRunsIndicator } from './components/BackgroundRunsIndicator';
import { BackgroundRunsToast } from './components/BackgroundRunsToast';
import { emitNavigateToRun, useAnyAiRunning } from './utils/bgRunsStore';
import { followGlassPref } from './utils/glassPreference';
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
import { ReferenceLibrary } from './components/reference/ReferenceLibrary';
import { TargetsSpace, madeBeforeStop } from './components/TargetsSpace';
import { SETTINGS_SAVED_EVENT } from './components/MissingNameBanner';
import type { SettingsWithDartFlag } from './components/DartKeySection';
import type { AgentInfo, SourceItem, TargetBrief, ThemeMode, V3Settings } from './types';
import { createApprovalQueue, type ApprovalRequest } from './utils/approvalQueue';
import type { OutboundPreview } from './types_outbound';


const DEFAULT_SETTINGS: V3Settings = {
  agent: 'claude',
  theme: 'tomoshibi',
  dart_api_key: '',
  profile: { name: '', role: '', contact: '', link: '' },
};

// 미리보기는 분리된 연습 서버에만 배포하는 별도 빌드다. 일반 서버와 개발 화면은 그대로 둔다.
const isPractice = typeof document !== 'undefined' && document.documentElement?.dataset?.studio === 'practice';

export const App: React.FC = () => {
  const [space, setSpace] = useState<Space>('home');
  const [libraryVisited, setLibraryVisited] = useState(false);
  useEffect(() => { if (space === 'style') setLibraryVisited(true); }, [space]);
  const [themePref, setThemePref] = useState<ThemePref>(() => readStoredThemePref());
  const [theme, setTheme] = useState<ThemeMode>(() => resolveThemePref(readStoredThemePref()));
  const [fontSize, setFontSize] = useState<FontSizePref>(() => readStoredFontSize());
  const [settings, setSettings] = useState<V3Settings>(DEFAULT_SETTINGS);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [jobGroups, setJobGroups] = useState<{ name: string; meaning: string }[]>([]);
  const [dbDir, setDbDir] = useState('');
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [targets, setTargets] = useState<TargetBrief[]>([]);
  const [targetsLoaded, setTargetsLoaded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [showGuide, setShowGuide] = useState(false);
  const [writeReturn, setWriteReturn] = useState<WriteReturnState | null>(() =>
    loadLocation().space === 'sources' ? loadWriteReturn() : null
  );
  const [returningToWrite, setReturningToWrite] = useState(false);
  const returningLockRef = useRef(false);
  const cancelRestoreRef = useRef<(() => void) | null>(null);

  const commitWriteReturn = useCallback((next: WriteReturnState | null) => {
    setWriteReturn(next);
    saveWriteReturn(next);
  }, []);

  const dismissWriteReturn = useCallback(() => {
    commitWriteReturn(null);
  }, [commitWriteReturn]);

  const captureBeforeLeaveToSources = useCallback((): WriteReturnState | null => {
    const loc = loadWindowLocation();
    if (!shouldCaptureWriteReturn(space, 'sources', loc)) return null;
    return captureLiveWriteContext(loc, targets);
  }, [space, targets]);

  useEffect(() => {
    if (space !== 'targets') return;
    return installWriteCursorTracker(loadWindowLocation);
  }, [space]);

  useEffect(() => () => {
    cancelRestoreRef.current?.();
  }, []);

  useEffect(() => {
    if (space !== 'sources' || showGuide) {
      if (writeReturn) commitWriteReturn(null);
      else if (loadWriteReturn()) clearWriteReturn();
    }
  }, [space, showGuide, writeReturn, commitWriteReturn]);

  useEffect(() => {
    if (loading || !targetsLoaded) return;
    // 읽기 전용 색인만 준비한다. 실패해도 서재 자체가 다시 조회한다.
    const prepare = () => { void req('POST', '/rlhf/references/warm', {}).catch(() => {}); };
    if (typeof window.requestIdleCallback === 'function') {
      const task = window.requestIdleCallback(prepare, {timeout: 3500});
      return () => window.cancelIdleCallback(task);
    }
    const task = window.setTimeout(prepare, 1250);
    return () => window.clearTimeout(task);
  }, [loading, targetsLoaded]);

  const activeWriteReturn =
    !loading && targetsLoaded && space === 'sources' && !showGuide
      ? resolveWriteReturn(writeReturn, targets)
      : null;

  useEffect(() => {
    if (!loading && targetsLoaded && writeReturn && !resolveWriteReturn(writeReturn, targets)) {
      commitWriteReturn(null);
    }
  }, [loading, targetsLoaded, writeReturn, targets, commitWriteReturn]);

  const openGuide = async () => {
    if (await confirmAndFlushBeforeLeave()) {
      cancelRestoreRef.current?.();
      cancelRestoreRef.current = null;
      commitWriteReturn(null);
      setSpace('home');
      setShowGuide(true);
    }
  };
  const [searchOpen, setSearchOpen] = useState(false);
  const [start, setStart] = useState(blankStart);
  const [starting, setStarting] = useState(false);
  const startAbort = useRef<AbortController>();
  const openingDraft = useRef<ShelfDraft>();
  // 사용자가 홈에서 시작한 조사를 지원서별로 보관한다. 해당 화면에서 준비를 마쳐야 꺼낸다.
  const [autoResearch, setAutoResearch] = useState<ReadonlySet<string>>(() => new Set());
  const requestResearch = (id: string) => setAutoResearch(prev => new Set(prev).add(id));
  const takeResearch = (id: string) => setAutoResearch(prev => {
    if (!prev.has(id)) return prev;
    const next = new Set(prev);
    next.delete(id);
    return next;
  });
  const spaceRef = useRef(space);
  spaceRef.current = space;
  useEffect(() => registerSaveGuard('new-page', {
    keptOnMove:true, place:'홈에서 적던 새 지원서', isDirty: () => starting||startInProgress(start),
  }), [start,starting]);
  useEffect(() => {
    const listen = (e:KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k' || e.isComposing) return;
      if (document.querySelector('dialog[open], [aria-modal="true"]')) return;
      e.preventDefault();
      setSearchOpen(true);
    };
    window.addEventListener('keydown',listen);
    return () => window.removeEventListener('keydown',listen);
  }, []);
  const [pendingImport, setPendingImport] = useState<File[] | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [openRestore, setOpenRestore] = useState(false);
  const [damaged, setDamaged] = useState<DamagedNotice | null>(null);
  useEffect(() => {
    req<{ notice: DamagedNotice | null }>('GET', '/backup/damaged')
      .then((r) => setDamaged(r.notice))
      .catch(() => {});
  }, []);
  const closeSettings = useCallback(() => {
    setSettingsOpen(false);
    setOpenRestore(false);
  }, []);
  const [toasts, setToasts] = useState<NoticeToastItem[]>([]);
  const [approvalReq, setApprovalReq] = useState<ApprovalRequest<OutboundPreview> | null>(null);
  const [approvalQueue] = useState(() => createApprovalQueue<OutboundPreview>(setApprovalReq));

  const studioUpdate = useStudioUpdate(() => {
    if (loading) return '자료를 불러오고 있어요.';
    if (settingsOpen) return '설정을 저장하거나 닫아 주세요.';
    if (approvalQueue.pending()) return 'AI 작업 승인 창을 먼저 마무리해 주세요.';
    if (starting) return '새 지원서를 만들고 있어요.';
    if (space === 'style') return '참고 서재에서 하던 일을 마무리한 뒤 다시 시도해 주세요.';
    return '';
  });

  useEffect(() => {
    setOutboundApprovalHandler(approvalQueue.enqueue);
    return () => {
      setOutboundApprovalHandler(null);
      approvalQueue.clear();
    };
  }, [approvalQueue]);

  // 서버가 꺼져 있는 동안의 실패 알림은 '다시 해 보기'를 눌러도 소용없다: 감추고, 다시 켜지면 버린다
  const serverDown = useServerDown();
  const wasDown = useRef(false);
  useEffect(() => {
    if (wasDown.current && !serverDown) setToasts((prev) => prev.filter((t) => !t.isErr));
    wasDown.current = serverDown;
  }, [serverDown]);

  // 충돌은 배너가 말하고 고를 것을 준다: 같은 내용의 알림은 버린다
  const conflictShowing = useConflictShowing();
  useEffect(() => {
    if (conflictShowing && toasts.some((t) => t.isErr && isConflictNotice(t.msg))) {
      setToasts((prev) => prev.filter((t) => !(t.isErr && isConflictNotice(t.msg))));
    }
  }, [conflictShowing, toasts]);

  // 저장하지 못했던 글이 다시 저장되면 그 실패를 알리던 말은 거둔다
  useOnSavedAgain(() => setToasts((prev) => prev.filter((t) => !(t.isErr && /저장하지 못했어요|이어서 저장할 수 있어요/.test(t.msg)))));

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const notify = useCallback((msg: string, isErr = false) => {
    const id = Date.now() + Math.random();
    const cleanMsg = isErr ? translateClientError(msg, '요청을 처리하지 못했어요. 잠시 뒤 다시 해 보기를 눌러 주세요.') : msg;
    // '다시 해 보기'는 목록을 다시 읽는 것뿐이다: 불러오기 · 연결 실패에만 붙인다(입력이나 파일 탓은 다시 해도 같다)
    const canRetry = /불러오지 못|연결|응답|다시 해 보기/.test(cleanMsg);
    const leaveOnMove = /개 파일을 가져오지 못|개는 실패했어요/.test(cleanMsg);
    // '먼저 골라 · 적어 주세요'는 실패가 아니라 할 일이다: 한 뒤에도 빨갛게 남지 않게 잠시 뒤 스스로 사라진다
    const guide = isErr && /먼저 [^.]*(골라|적어) 주세요\.$/.test(cleanMsg);
    // 같은 말은 겹쳐 쌓지 않는다
    setToasts((prev) => [...prev.filter((t) => t.msg !== cleanMsg).slice(-3), { id, msg: cleanMsg, isErr, canRetry, leaveOnMove, guide }]);
    if (!isErr || guide) {
      const expire = () => {
        // 알림을 펼쳐 읽거나, 마우스를 올려 두거나, 키보드로 살피는 동안에는 자리를 지킨다.
        if (document.querySelector('.notice-stack[data-reading], .notice-stack[data-brief]:hover, .notice-stack[data-brief] :focus-visible')) {
          window.setTimeout(expire, 1500);
          return;
        }
        dismissToast(id);
      };
      window.setTimeout(expire, guide ? 8000 : 4200);
    }
  }, [dismissToast]);

  const syncTitle = useCallback((title: string) => {
    const caption = isPractice ? '연습용 · ' + title : title;
    document.title = caption;
    nativeBridge.post({ action: 'title', title: caption });
  }, []);

  useEffect(() => {
    return installGlobalSaveListeners({ enableUnloadGuard: true, enableAutoRetry: true });
  }, []);

  const switchSpace = useCallback(async (next: Space) => {
    if (next === space && !showGuide) {
      requestList();
      return;
    }
    const captured = next === 'sources' ? captureBeforeLeaveToSources() : null;
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return;
    cancelRestoreRef.current?.();
    cancelRestoreRef.current = null;
    commitWriteReturn(
      nextWriteReturnOnMove({
        current: writeReturn,
        fromSpace: space,
        toSpace: next,
        captured,
        leaveConfirmed: true,
      })
    );
    setReferenceCoverOpening();
    resumeSpace(next);
    setShowGuide(false);
    setSpace(next);
  }, [space, showGuide, captureBeforeLeaveToSources, commitWriteReturn, writeReturn]);

  const jump = useCallback(async (where: Parameters<Jump>[0], coverId?: string, draft?: ShelfDraft) => {
    const { startResearch, ...loc } = where;
    const captured = loc.space === 'sources' ? captureBeforeLeaveToSources() : null;
    if (!await confirmAndFlushBeforeLeave()) return;
    cancelRestoreRef.current?.();
    cancelRestoreRef.current = null;
    commitWriteReturn(
      nextWriteReturnOnMove({
        current: writeReturn,
        fromSpace: space,
        toSpace: loc.space,
        captured,
        leaveConfirmed: true,
        preserveInSources: !showGuide,
      })
    );
    setShowGuide(false);
    if (startResearch && loc.targetId) requestResearch(loc.targetId);
    const referenceOpening = coverId && loc.targetId && loc.space === 'targets' &&
      loc.targetStep === 'write' && loc.docTab === 'cover' ? { targetId: loc.targetId, coverId } : undefined;
    openingDraft.current = space === 'style' && loc.space === 'targets' && loc.targetStep === 'write' &&
      draft?.target === loc.targetId && draft?.kind === loc.docTab ? draft : undefined;
    setReferenceCoverOpening(referenceOpening);
    if (!referenceOpening) saveLocationPatch(loc);
    if (loc.space === space && !showGuide) {
      await applyCurrentView();
      return;
    }
    setSpace(loc.space);
  }, [space, showGuide, captureBeforeLeaveToSources, commitWriteReturn, writeReturn]);
  const importFiles = (files: File[]) => {
    setPendingImport(files);
    jump({space:'sources',sourceId:null});
  };

  useNavHistory(!loading);
  useNavApply((view) => {
    setReferenceCoverOpening();
    cancelRestoreRef.current?.();
    cancelRestoreRef.current = null;
    setShowGuide(false);
    setSpace(view.space);
  });
  // 가져오기 결과처럼 그 화면에서만 뜻이 있는 알림은 다른 화면으로 옮기면 거둔다
  useNavMoved(() => setToasts((prev) => prev.filter((t) => !t.leaveOnMove)));

  const handleNavigateRun = useCallback(async (run: BackgroundRunItem) => {
    const nextSpace: Space = run.mode === 'source_chat' ? 'sources' : 'targets';
    const captured = nextSpace === 'sources' ? captureBeforeLeaveToSources() : null;
    const ok = await confirmAndFlushBeforeLeave();
    if (!ok) return false;
    cancelRestoreRef.current?.();
    cancelRestoreRef.current = null;
    commitWriteReturn(
      nextWriteReturnOnMove({
        current: writeReturn,
        fromSpace: space,
        toSpace: nextSpace,
        captured,
        leaveConfirmed: true,
        preserveInSources: !showGuide,
      })
    );
    setShowGuide(false);
    setReferenceCoverOpening();
    emitNavigateToRun(run);
    setSpace(nextSpace);
    return true;
  }, [space, showGuide, captureBeforeLeaveToSources, commitWriteReturn, writeReturn]);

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

  useEffect(followGlassPref, []);
  const aiRunning = useAnyAiRunning();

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

  const sourceRead = useRef(0);
  const targetRead = useRef(0);
  const refreshSources = useCallback(async (saved?: SourceItem) => {
    const seq = ++sourceRead.current;
    if (saved) setSources(items => {
      const current = items.find(item => item.id === saved.id);
      if (current && current.updated_at >= saved.updated_at) return items;
      return [saved, ...items.filter(item => item.id !== saved.id)];
    });
    const res = await api.listSources();
    if (seq !== sourceRead.current) return;
    setSources(res.items || []);
  }, []);

  const refreshTargets = useCallback(async () => {
    const seq = ++targetRead.current;
    const res = await api.listTargets();
    if (seq !== targetRead.current) return;
    setTargets(res.items || []);
    setTargetsLoaded(true);
  }, []);

  const handleReturnToWrite = useCallback(async () => {
    if (returningLockRef.current || !activeWriteReturn) return;
    returningLockRef.current = true;
    setReturningToWrite(true);
    try {
      const ret = activeWriteReturn;
      (document.activeElement as HTMLElement | null)?.blur?.();
      if (!await confirmAndFlushBeforeLeave()) return;
      let latestTargets = targets;
      try {
        const seq = ++targetRead.current;
        const [res] = await Promise.all([
          api.listTargets(),
          refreshSources().catch(() => {}),
        ]);
        if (targetRead.current !== seq) return;
        latestTargets = res.items || [];
        setTargets(latestTargets);
        setTargetsLoaded(true);
      } catch (e: any) {
        notify(translateClientError(e?.message, '지원서 목록을 확인하지 못했어요. 잠시 뒤 다시 눌러 주세요.'), true);
        return;
      }
      const verified = resolveWriteReturn(ret, latestTargets);
      if (!verified) {
        commitWriteReturn(null);
        notify('돌아갈 지원서가 삭제되어 목록에서 찾을 수 없어요.', true);
        return;
      }
      const patch = buildReturnLocationPatch(verified);
      commitWriteReturn(null);
      if (patch.coverId) {
        saveCoverIdForTarget(verified.targetId, patch.coverId);
      }
      saveLocationPatch(patch.location);
      cancelRestoreRef.current?.();
      cancelRestoreRef.current = scheduleWritePositionRestore(verified, loadWindowLocation);
      setShowGuide(false);
      setSpace('targets');
    } finally {
      returningLockRef.current = false;
      setReturningToWrite(false);
    }
  }, [activeWriteReturn, targets, commitWriteReturn, notify, refreshSources]);

  // 홈에서 새 지원서를 만든다. 공고 확인 창을 띄운 동안 다른 화면으로 가도 끊지 않고, 끝났을 때 홈에 있으면 1단계로 연다.
  const startResearch = async (images = false) => {
    if (startAbort.current) return;
    const abort = startAbort.current = new AbortController();
    const finish = startLocalJob({ label: '홈에서 지원서 만드는 중', where: { space: 'home' } });
    setStarting(true);
    try {
      const { style } = start;
      const result = await runResearchStart(start, {
        signal: abort.signal, create: api.createTarget, posting: requestPosting,
        madeBefore: sent => madeBeforeStop(sent, targets),
      }, images);
      if (result.kind === 'kept') {
        if (result.why === 'stopped') notify('새 지원서 만들기를 중단했어요. 적은 내용은 그대로 있어요.');
        return;
      }
      setStart(blankStart());
      const reloaded = await refreshTargets().then(() => true, () => false);
      if (result.kind === 'made') {
        notify(`'${result.company}' 지원서는 중단하기 전에 이미 만들어졌어요. 지원서에서 열 수 있어요.`);
        return;
      }
      const { target, research } = result;
      if (research) requestResearch(target.id);
      const doc = style && target.outputs?.find(output => output.kind === style.kind);
      const styled = !style || (doc && await saveExample(doc.id, target.id, style.choice, doc.updated_at).then(() => true, () => false));
      if (!styled) notify('참고 서재에서 고른 것은 저장하지 못했어요. 참고 서재에서 이 지원서를 골라 다시 저장해 주세요.', true);
      const dropped = droppedQuestionsNote(target);
      if (!reloaded) {
        notify('새 지원서를 저장했어요. 다시 열면 목록에 보여요.' + dropped, true);
      } else if (spaceRef.current !== 'home') {
        notify(`${target.company} 지원서를 만들었어요. ` + (research ? '기업 조사 화면을 열면 이어서 조사해요.' : '지원서에서 열 수 있어요.') + dropped);
      } else {
        notify((research ? `${target.company} 지원서를 만들었어요. 1단계 AI 기업조사를 바로 시작해요.`
          : `${target.company} 지원서를 저장했어요. 기업조사는 원할 때 시작할 수 있어요.`) + dropped);
        await jump({ space: 'targets', targetId: target.id, targetStep: 'dashboard' });
      }
    } catch (e) {
      const message = formatSaveError(e, '지원서를 만들지 못했어요. 적은 내용은 그대로 있어요.');
      if (spaceRef.current !== 'home') notify(message, true);
      throw new Error(message);
    } finally {
      startAbort.current = undefined;
      finish();
      setStarting(false);
    }
  };

  // 설정 창 밖(서류의 이름 칸)에서 저장한 설정도 화면에 반영해요
  useEffect(() => {
    const onSaved = (e: Event) => setSettings((e as CustomEvent<V3Settings>).detail);
    window.addEventListener(SETTINGS_SAVED_EVENT, onSaved);
    return () => window.removeEventListener(SETTINGS_SAVED_EVENT, onSaved);
  }, []);

  const reloadWorkspace = useCallback(async () => {
    try {
      const sourceSeq = ++sourceRead.current;
      const targetSeq = ++targetRead.current;
      const [h, s, t] = await Promise.all([api.health(), api.listSources(), api.listTargets()]);
      setSettings(h.settings || DEFAULT_SETTINGS);
      setAgents(h.agents || []);
      setJobGroups(h.job_groups || []);
      setDbDir(h.db_dir || '');
      if (sourceSeq === sourceRead.current) setSources(s.items || []);
      if (targetSeq === targetRead.current) {
        setTargets(t.items || []);
        setTargetsLoaded(true);
      }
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
        setTargetsLoaded(true);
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
    if (space !== 'targets') { setReferenceCoverOpening(); openingDraft.current = undefined; }
    saveLocationPatch({ space });
    if (space === 'home') {
      syncTitle('홈 — 커리어 스튜디오 v5');
    } else if (space === 'sources') {
      syncTitle('내 자료 — 커리어 스튜디오');
    } else if (space === 'style') {
      syncTitle('참고 서재 — 커리어 스튜디오');
    } else {
      syncTitle('지원서 — 커리어 스튜디오');
    }
  }, [space, syncTitle]);

  const visibleToasts = serverDown ? toasts.filter((t) => !t.isErr) : toasts;
  const showPersistent = needsDismissal(visibleToasts);
  const notices = (
    <ErrorNoticeStack items={visibleToasts} onDismiss={dismissToast} onDefaultRetry={reloadWorkspace} />
  );

  return (
    <AiChoiceProvider settings={settings} agents={agents}>
    <div className={'v3-root studio-shell space-' + space} data-generating={aiRunning || undefined}>
      <WorkspaceNav space={space} name={settings.profile.name || ''}
        settings={() => setSettingsOpen(true)} search={() => setSearchOpen(true)} help={openGuide}
        practice={isPractice} navigate={switchSpace}
        dark={theme!=='paper'} toggleTheme={()=>applyTheme(theme==='paper'?'tomoshibi':'paper', true)}
        connected={agents.some(a => a.installed && a.id === settings.agent)}
        agent={agents.find(a => a.id === settings.agent)?.name || 'AI'}
        actions={<>
          <BackgroundRunsIndicator onNavigateRun={handleNavigateRun} jump={jump} onNotify={notify} />
          <StudioUpdateButton update={studioUpdate} />
        </>}>
          <TrashDrawerButton
            watchCount={sources.length + targets.length}
            onRestored={async () => {
              await Promise.all([refreshSources(), refreshTargets()]);
              void retryAllFailed(); // 지워진 동안 치던 글이 있으면 바로 이어 저장한다
            }}
            onNotify={notify}
          />
      </WorkspaceNav>
      <div className="studio-body">
        {activeWriteReturn && (
          <ReturnToWrite
            target={activeWriteReturn}
            busy={returningToWrite}
            onReturn={() => void handleReturnToWrite()}
            onDismiss={dismissWriteReturn}
          />
        )}
        {!showPersistent && notices}

      <AiConnectionHelper agents={agents} settings={settings} loading={loading} onAgentsChange={setAgents} onSettingsChange={setSettings} onOpenSettings={() => setSettingsOpen(true)} onNotify={notify} />

      {/* 메인 공간 */}
      <RestoredElsewhereNotice onNotify={notify} />
      <main className="v3-main">
        {damaged && !loading && (
          <DamagedDataBanner notice={damaged} onClose={() => setDamaged(null)} onNotify={notify} />
        )}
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
              <StudioSymbol size={40}/>
            </span>
            <Activity variant="panel" label="내 경험을 불러오는 중이에요" />
          </div>
        ) : showGuide ? (
          <EmptyStartGuide agents={agents} onGoHome={()=>void jump({space:'home'})}
            onGoSources={() => jump({space:'sources',sourceId:null})} onImportFiles={importFiles}
            onGoTargets={() => jump({space:'targets',targetId:null,targetStep:'dashboard'})}
            onOpenSettings={() => setSettingsOpen(true)}
            onOpenRestore={() => { setOpenRestore(true); setSettingsOpen(true); }}
            onDismiss={() => setShowGuide(false)}/>
        ) : space === 'home' ? (
          <Home sources={sources} targets={targets} jump={jump} form={start} update={setStart}
            start={startResearch} busy={starting} stop={() => startAbort.current?.abort()}/>
        ) : space === 'sources' ? (
          <SourcesSpace
            pendingImport={pendingImport}
            onImportStarted={() => setPendingImport(null)}
            sources={sources}
            agentId={settings.agent}
            onRefresh={refreshSources}
            onNotify={notify}
          />
        ) : space === 'style' ? null : (
          <TargetsSpace openingDraft={openingDraft} autoResearch={autoResearch} onAutoResearchTaken={takeResearch} onAutoResearchRequested={requestResearch}
            targets={targets}
            sources={sources}
            jobGroups={jobGroups}
            profile={settings.profile}
            agentId={settings.agent}
            hasDartKey={(settings as SettingsWithDartFlag).has_dart_api_key}
            theme={theme}
            onRefreshTargets={refreshTargets}
            onRefreshSources={refreshSources}
            onGoSources={async sourceId => {
              const captured = captureBeforeLeaveToSources();
              if (!await confirmAndFlushBeforeLeave()) return;
              cancelRestoreRef.current?.();
              cancelRestoreRef.current = null;
              commitWriteReturn(captured);
              saveLocationPatch({ space: 'sources', sourceId: sourceId || null });
              setSpace('sources');
            }}
            onTitleChange={syncTitle}
            onNotify={notify}
          />
        )}
        {!loading && (space === 'style' || libraryVisited) && (
          <ReferenceLibrary active={!showGuide && space === 'style'} notify={notify} targets={targets} jump={jump} refresh={refreshTargets} compose={pick=>{
            setStart(form=>({...form,style:pick}));void switchSpace('home');
          }}/>
        )}
      </main>
      </div>
      {searchOpen && (
        <WorkspaceSearch
          sources={sources}
          targets={targets}
          jump={jump}
          close={() => setSearchOpen(false)}
          dark={theme === 'tomoshibi'}
          toggleTheme={() => applyThemePref(theme === 'tomoshibi' ? 'paper' : 'tomoshibi', true)}
          openSettings={() => setSettingsOpen(true)}
        />
      )}
      <SettingsModal
        open={settingsOpen}
        openRestore={openRestore}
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

      <PostingWorkspace />

      <OutboundApprovalModal
        key={approvalReq?.id || 0}
        signal={approvalReq?.signal}
        preview={approvalReq?.preview || null}
        onApproved={() => approvalQueue.settle(approvalReq, true)}
        onDeclined={() => approvalQueue.settle(approvalReq, false)}
      />

      <BackgroundRunsToast onNavigateRun={handleNavigateRun} />

      {showPersistent && notices}
    </div>
    <StudioUpdateRestart update={studioUpdate} />
    {serverDown && !studioUpdate.restarting && <ServerDownBanner />}
    </AiChoiceProvider>
  );
};
