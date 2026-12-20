import { useEffect, useRef } from 'react';
import type { OutputItem, SourceItem, TargetItem } from '../types';

export type StudioSpace = 'sources' | 'targets' | 'style';
export type TargetStep = 'dashboard' | 'write';
export type DocTab = 'cover' | 'resume' | 'portfolio';

export interface StudioLocationState {
  space: StudioSpace;
  sourceId: string | null;
  targetId: string | null;
  targetStep: TargetStep;
  docTab: DocTab;
  coverIdByTarget: Record<string, string>;
}

const STORAGE_KEY = 'jaso_studio_v3_location_v1';

const DEFAULT_LOCATION: StudioLocationState = {
  space: 'sources',
  sourceId: null,
  targetId: null,
  targetStep: 'dashboard',
  docTab: 'cover',
  coverIdByTarget: {},
};

function validSpace(v: any): StudioSpace {
  return v === 'sources' || v === 'targets' || v === 'style' ? v : 'sources';
}

function validStep(v: any): TargetStep {
  return v === 'dashboard' || v === 'write' ? v : 'dashboard';
}

function validDocTab(v: any): DocTab {
  return v === 'cover' || v === 'resume' || v === 'portfolio' ? v : 'cover';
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

function writeLocation(next: StudioLocationState): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // ignore storage quota/privacy errors
  }
}

export function saveLocationPatch(patch: Partial<StudioLocationState>): void {
  const cur = loadLocation();
  const next: StudioLocationState = {
    ...cur,
    ...patch,
    coverIdByTarget: patch.coverIdByTarget ? { ...patch.coverIdByTarget } : cur.coverIdByTarget,
  };
  writeLocation(next);
}

export function saveCoverIdForTarget(targetId: string, coverId: string | null): void {
  if (!targetId) return;
  const cur = loadLocation();
  const nextMap = { ...cur.coverIdByTarget };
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
  writeLocation({ ...cur, coverIdByTarget: nextMap });
}

export function useTargetLocationSync(params: {
  targets: TargetItem[];
  activeId: string | null;
  step: TargetStep;
  setStep: (s: TargetStep) => void;
  loadDetail: (id: string) => Promise<void>;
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
    const saved = loadLocation();
    if (!saved.targetId) {
      hydratedRef.current = true;
      return;
    }
    const exists = targets.some((t) => t.id === saved.targetId);
    if (!exists) {
      // 지워진 지원할 곳을 가리키면 조용히 처음으로
      saveLocationPatch({ targetId: null, targetStep: 'dashboard' });
      hydratedRef.current = true;
      return;
    }
    restoringRef.current = true;
    const desiredStep = saved.targetStep;
    const desiredId = saved.targetId;
    setStep(desiredStep);
    void loadDetailRef
      .current(desiredId)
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

export function getInitialDocTab(): DocTab {
  return loadLocation().docTab;
}

export function resolveSavedCoverId(targetId: string, covers: OutputItem[]): string | null {
  if (!covers || covers.length === 0) return null;
  if (!targetId) return covers[0]?.id || null;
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
  const { targetId, docTab, activeCoverId } = params;
  useEffect(() => {
    if (!targetId) return;
    saveLocationPatch({ docTab });
    saveCoverIdForTarget(targetId, activeCoverId);
  }, [targetId, docTab, activeCoverId]);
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
