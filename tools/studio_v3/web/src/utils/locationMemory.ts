import { useEffect, useRef } from 'react';
import type { OutputItem, SourceItem, TargetBrief } from '../types';

export type StudioSpace = 'home' | 'sources' | 'targets' | 'style';
export type TargetStep = 'dashboard' | 'match' | 'write';
export type DocTab = 'cover' | 'resume' | 'portfolio';
export type DeskTab = DocTab | 'career' | 'project' | 'submit';

export interface StudioLocationState {
  space: StudioSpace;
  sourceId: string | null;
  targetId: string | null;
  targetStep: TargetStep;
  docTab: DeskTab;
  coverIdByTarget: Record<string, string>;
}

export interface ReferenceCoverOpening {
  targetId: string;
  coverId: string;
}

// 서재에서 이번에 고른 문항은 현재 창의 이동에만 쓴다.
let referenceCoverOpening: ReferenceCoverOpening | undefined;

export function setReferenceCoverOpening(opening?: ReferenceCoverOpening): void {
  referenceCoverOpening = opening;
  if (opening) restoringCover = undefined;
}

export function getReferenceCoverOpening(): ReferenceCoverOpening | undefined {
  return referenceCoverOpening;
}

export function hasReferenceOpeningCover(
  opening: ReferenceCoverOpening, targetId: string, outputs: OutputItem[] = []
): boolean {
  return opening.targetId === targetId && outputs.some(output =>
    output.kind === 'cover' && output.target_id === targetId && output.id === opening.coverId);
}

const STORAGE_KEY = 'jaso_studio_v3_location_v1';

const DEFAULT_LOCATION: StudioLocationState = {
  space: 'home',
  sourceId: null,
  targetId: null,
  targetStep: 'dashboard',
  docTab: 'cover',
  coverIdByTarget: {},
};

function validSpace(v: any): StudioSpace {
  return v === 'sources' || v === 'targets' || v === 'style' ? v : 'home';
}

function validStep(v: any): TargetStep {
  return v === 'dashboard' || v === 'match' || v === 'write' ? v : 'dashboard';
}

function validDocTab(v: any): DeskTab {
  return v === 'cover' || v === 'resume' || v === 'portfolio' || v === 'career' || v === 'project' || v === 'submit' ? v : 'cover';
}

export function loadLocation(): StudioLocationState {
  if (typeof window === 'undefined') return { ...DEFAULT_LOCATION, coverIdByTarget: {} };
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_LOCATION, coverIdByTarget: {} };
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return { ...DEFAULT_LOCATION, coverIdByTarget: {} };
    const rawMap = parsed.coverIdByTarget;
    const coverIdByTarget: Record<string, string> = {};
    if (rawMap && typeof rawMap === 'object') {
      for (const [k, v] of Object.entries(rawMap)) {
        if (typeof k === 'string' && typeof v === 'string' && k && v) {
          coverIdByTarget[k] = v;
        }
      }
    }
    return {
      space: validSpace(parsed.space),
      sourceId: typeof parsed.sourceId === 'string' && parsed.sourceId ? parsed.sourceId : null,
      targetId: typeof parsed.targetId === 'string' && parsed.targetId ? parsed.targetId : null,
      targetStep: validStep(parsed.targetStep),
      docTab: validDocTab(parsed.docTab),
      coverIdByTarget,
    };
  } catch {
    return { ...DEFAULT_LOCATION, coverIdByTarget: {} };
  }
}

// 창 사이의 공용 '마지막 위치'와 별도로, 이 창에서 마지막으로 본 자리만 기억한다.
// 탭을 처음 열 때는 공용 값, 다녀올 때는 이 창에서 보던 자료/지원서·문항이 우선이다.
let lastTarget: StudioLocationState | undefined;
let lastSource: StudioLocationState | undefined;
let windowLocation: StudioLocationState | undefined;

export function loadWindowLocation(): StudioLocationState {
  return windowLocation ?? loadLocation();
}

const onCoverRestore = new Set<(targetId: string, coverId: string | null) => void>();
let restoringCover: { targetId: string; coverId: string | null } | undefined;

export function restoreHistoryLocation(patch: Partial<StudioLocationState>, coverId?: string | null): void {
  restoringCover = patch.space === 'targets' && patch.targetStep === 'write' && patch.docTab === 'cover'
    && patch.targetId && coverId !== undefined ? { targetId: patch.targetId, coverId } : undefined;
  saveLocationPatch(patch);
  if (!restoringCover) return;
  const question = restoringCover;
  saveCoverIdForTarget(question.targetId, question.coverId);
  for (const restore of onCoverRestore) restore(question.targetId, question.coverId);
}

export function resumeSpace(space: StudioSpace): void {
  if (space === 'targets' && lastTarget) {
    const { targetId, targetStep, docTab, coverIdByTarget } = lastTarget;
    const coverId = targetId && coverIdByTarget[targetId];
    const covers = targetId && coverId ? { ...loadLocation().coverIdByTarget, [targetId]: coverId } : undefined;
    saveLocationPatch({ space, targetId, targetStep, docTab, ...(covers && { coverIdByTarget: covers }) });
  } else if (space === 'sources' && lastSource) {
    saveLocationPatch({ space, sourceId: lastSource.sourceId });
  } else {
    saveLocationPatch({ space });
  }
}

function writeLocation(next: StudioLocationState, sharedCovers = next.coverIdByTarget): void {
  if (typeof window === 'undefined') return;
  windowLocation = next;
  if (next.space === 'targets') lastTarget = next;
  if (next.space === 'sources') lastSource = next;
  if (restoringCover && (next.space !== 'targets' || next.targetId !== restoringCover.targetId || next.targetStep !== 'write' || next.docTab !== 'cover')) {
    restoringCover = undefined;
  }
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...next, coverIdByTarget: sharedCovers }));
  } catch {
    // ignore storage quota/privacy errors
  }
  window.dispatchEvent(new Event('jaso:location'));
}

export function saveLocationPatch(patch: Partial<StudioLocationState>): void {
  const cur = loadWindowLocation();
  const next: StudioLocationState = {
    ...cur,
    ...patch,
    coverIdByTarget: patch.coverIdByTarget ? { ...patch.coverIdByTarget } : cur.coverIdByTarget,
  };
  writeLocation(next, patch.coverIdByTarget ?? loadLocation().coverIdByTarget);
}

function withCover(covers: Record<string, string>, targetId: string, coverId: string | null): Record<string, string> {
  const nextMap = { ...covers };
  if (coverId) {
    nextMap[targetId] = coverId;
  } else {
    delete nextMap[targetId];
  }
  // 보관 개수 상한(최근 60개 지원할 곳)
  const keys = Object.keys(nextMap);
  if (keys.length > 60) {
    for (const k of keys.slice(0, keys.length - 60)) delete nextMap[k];
  }
  return nextMap;
}

export function saveCoverIdForTarget(targetId: string, coverId: string | null): void {
  if (!targetId) return;
  if (restoringCover?.targetId === targetId && restoringCover.coverId !== coverId) restoringCover = undefined;
  const cur = loadWindowLocation();
  writeLocation({ ...cur, coverIdByTarget: withCover(cur.coverIdByTarget, targetId, coverId) },
    withCover(loadLocation().coverIdByTarget, targetId, coverId));
}

export function useTargetLocationSync(params: {
  targets: TargetBrief[];
  activeId: string | null;
  step: TargetStep;
  setStep: (s: TargetStep) => void;
  loadDetail: (id: string, opening?: ReferenceCoverOpening) => Promise<void>;
  onReloadActive?: () => Promise<void>;
}): void {
  const { targets, activeId, step, setStep, loadDetail, onReloadActive } = params;
  const hydratedRef = useRef(false);
  const restoringRef = useRef(false);
  const loadDetailRef = useRef(loadDetail);
  loadDetailRef.current = loadDetail;
  const reloadActiveRef = useRef(onReloadActive);
  reloadActiveRef.current = onReloadActive;

  useEffect(() => {
    const onRestored = () => {
      if (activeId && reloadActiveRef.current) {
        void reloadActiveRef.current().catch(() => {});
      }
    };
    window.addEventListener('jaso:data-restored', onRestored);
    return () => window.removeEventListener('jaso:data-restored', onRestored);
  }, [activeId]);

  useEffect(() => {
    if (hydratedRef.current || restoringRef.current) return;
    const opening = getReferenceCoverOpening();
    const saved = loadWindowLocation();
    const desiredId = opening?.targetId ?? saved.targetId;
    if (!desiredId) {
      hydratedRef.current = true;
      return;
    }
    if (!opening && !targets.some((t) => t.id === desiredId)) {
      // 지워진 지원할 곳을 가리키면 조용히 처음으로
      saveLocationPatch({ targetId: null, targetStep: 'dashboard' });
      hydratedRef.current = true;
      return;
    }
    restoringRef.current = true;
    if (!opening) setStep(saved.targetStep);
    void loadDetailRef
      .current(desiredId, opening)
      .catch(() => {
        saveLocationPatch({ targetId: null, targetStep: 'dashboard' });
      })
      .finally(() => {
        restoringRef.current = false;
        hydratedRef.current = true;
      });
  }, [targets, setStep]);

  useEffect(() => {
    if (!hydratedRef.current || restoringRef.current) return;
    if (activeId) {
      saveLocationPatch({ targetId: activeId, targetStep: step });
    } else {
      saveLocationPatch({ targetId: null, targetStep: 'dashboard' });
    }
  }, [activeId, step]);
}

export function getInitialDocTab(): DeskTab {
  return referenceCoverOpening ? 'cover' : loadWindowLocation().docTab;
}

function availableCoverId(covers: OutputItem[], coverId: string | null): string | null {
  return covers.find(c => c.id === coverId)?.id ?? covers[0]?.id ?? null;
}

export function resolveSavedCoverId(targetId: string, covers: OutputItem[]): string | null {
  if (!covers || covers.length === 0) return null;
  if (!targetId) return covers[0]?.id || null;
  const opening = getReferenceCoverOpening();
  if (opening && hasReferenceOpeningCover(opening, targetId, covers)) return opening.coverId;
  if (restoringCover?.targetId === targetId) return availableCoverId(covers, restoringCover.coverId);
  const saved = loadLocation();
  const savedId = saved.coverIdByTarget[targetId] || null;
  if (savedId && covers.some((c) => c.id === savedId)) {
    return savedId;
  }
  if (savedId) {
    saveCoverIdForTarget(targetId, covers[0]?.id || null);
  }
  return covers[0]?.id || null;
}

export function useWriteLocationSync(params: {
  targetId: string;
  covers: OutputItem[];
  docTab: DocTab;
  setDocTab: (t: DocTab) => void;
  activeCoverId: string | null;
  setActiveCoverId: (id: string | null) => void;
}): void {
  const { targetId, covers, docTab, activeCoverId, setActiveCoverId } = params;
  const current = useRef(params);
  current.current = params;
  useEffect(() => {
    const restore = (id: string, coverId: string | null) => {
      const editor = current.current;
      if (id !== editor.targetId) return;
      const next = availableCoverId(editor.covers, coverId);
      if (next !== editor.activeCoverId) editor.setActiveCoverId(next);
      else if (editor.docTab === 'cover') {
        restoringCover = undefined;
        saveCoverIdForTarget(id, next);
      }
    };
    onCoverRestore.add(restore);
    return () => { onCoverRestore.delete(restore); };
  }, []);
  const next = availableCoverId(covers, restoringCover?.targetId === targetId ? restoringCover.coverId : activeCoverId);
  useEffect(() => {
    if (!targetId) return;
    let historyFallback = false;
    if (restoringCover) {
      if (restoringCover.targetId !== targetId || docTab !== 'cover') return;
      if (activeCoverId !== next) {
        setActiveCoverId(next);
        return;
      }
      historyFallback = restoringCover.coverId !== next;
      restoringCover = undefined;
    }
    const opening = getReferenceCoverOpening();
    const place = loadWindowLocation();
    if (place.space === 'targets' && place.targetId === targetId && place.targetStep === 'write') {
      saveLocationPatch({ docTab });
    } else if (docTab === 'cover' && opening?.targetId === targetId && opening.coverId === activeCoverId) {
      saveLocationPatch({ space: 'targets', targetId, targetStep: 'write', docTab });
    }
    saveCoverIdForTarget(targetId, next);
    // 상세를 늦게 받아도 지워진 문항은 이번 방문 기록에서만 고친다.
    if (historyFallback) window.dispatchEvent(new Event('jaso:history-cover-resolved'));
    if (docTab === 'cover' && opening?.targetId === targetId && opening.coverId === activeCoverId) {
      setReferenceCoverOpening();
    }
  }, [targetId, docTab, activeCoverId, next]);
}

export function useSourceLocationSync(params: {
  sources: SourceItem[];
  activeId: string | null;
  openSource: (id: string) => Promise<void>;
}): void {
  const { sources, activeId, openSource } = params;
  const hydratedRef = useRef(false);
  const restoringRef = useRef(false);
  const openSourceRef = useRef(openSource);
  openSourceRef.current = openSource;

  useEffect(() => {
    if (hydratedRef.current || restoringRef.current) return;
    const saved = loadLocation();
    if (!saved.sourceId) {
      hydratedRef.current = true;
      return;
    }
    const exists = sources.some((s) => s.id === saved.sourceId);
    if (!exists) {
      // 지워진 소스면 조용히 목록으로
      saveLocationPatch({ sourceId: null });
      hydratedRef.current = true;
      return;
    }
    restoringRef.current = true;
    void openSourceRef
      .current(saved.sourceId)
      .catch(() => {
        saveLocationPatch({ sourceId: null });
      })
      .finally(() => {
        restoringRef.current = false;
        hydratedRef.current = true;
      });
  }, [sources]);

  useEffect(() => {
    if (!hydratedRef.current || restoringRef.current) return;
    saveLocationPatch({ sourceId: activeId });
  }, [activeId]);
}
