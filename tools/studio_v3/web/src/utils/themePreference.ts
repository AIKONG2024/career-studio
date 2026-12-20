import type { ThemeMode } from '../types';

export type ThemePref = 'paper' | 'tomoshibi' | 'system';

export const THEME_PREF_STORAGE_KEY = 'jaso_studio_v3_theme_pref';

export function normalizeThemePref(raw: unknown): ThemePref {
  if (raw === 'paper' || raw === 'light') return 'paper';
  if (raw === 'tomoshibi' || raw === 'dark') return 'tomoshibi';
  return 'system';
}

export function systemPrefersDark(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

export function resolveThemePref(pref: ThemePref): ThemeMode {
  if (pref === 'paper') return 'paper';
  if (pref === 'tomoshibi') return 'tomoshibi';
  return systemPrefersDark() ? 'tomoshibi' : 'paper';
}

export function readStoredThemePref(): ThemePref {
  try {
    const raw = window.localStorage.getItem(THEME_PREF_STORAGE_KEY);
    if (raw) return normalizeThemePref(raw);
  } catch {
    // ignore storage restriction
  }
  return 'system';
}

export function writeStoredThemePref(pref: ThemePref): void {
  try {
    window.localStorage.setItem(THEME_PREF_STORAGE_KEY, pref);
  } catch {
    // ignore storage restriction
  }
}

export function applyResolvedThemeToDom(resolved: ThemeMode): void {
  document.documentElement.dataset.theme = resolved;
  document.documentElement.style.backgroundColor = resolved === 'tomoshibi' ? '#121110' : '#FFFFFF';
}

export function subscribeSystemThemeChange(cb: () => void): () => void {
  if (typeof window === 'undefined' || !window.matchMedia) return () => {};
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const handler = () => cb();
  if (typeof mq.addEventListener === 'function') {
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }
  mq.addListener(handler);
  return () => mq.removeListener(handler);
}
