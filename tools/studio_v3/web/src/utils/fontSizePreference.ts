import type { V3Settings } from '../types';

export type FontSizePref = 13 | 15 | 17;

export interface SettingsWithFontSize extends V3Settings {
  font_size?: FontSizePref | number;
}

export const DEFAULT_FONT_SIZE: FontSizePref = 15;
export const FONT_SIZE_OPTIONS: { value: FontSizePref; label: string; desc: string }[] = [
  { value: 13, label: '작게', desc: '13px · 한 화면에 더 많이 보기' },
  { value: 15, label: '보통', desc: '15px · 기본 크기' },
  { value: 17, label: '크게', desc: '17px · 편안하게 크게 읽기' },
];

export const FONT_SIZE_STORAGE_KEY = 'jaso_studio_v3_font_size';

export function normalizeFontSize(raw: unknown): FontSizePref {
  const n = Number(raw);
  if (n === 13) return 13;
  if (n === 17) return 17;
  return 15;
}

export function readStoredFontSize(): FontSizePref {
  try {
    const raw = window.localStorage.getItem(FONT_SIZE_STORAGE_KEY);
    if (raw) return normalizeFontSize(raw);
  } catch {
    // ignore storage restriction
  }
  return DEFAULT_FONT_SIZE;
}

export function writeStoredFontSize(size: FontSizePref): void {
  try {
    window.localStorage.setItem(FONT_SIZE_STORAGE_KEY, String(size));
  } catch {
    // ignore storage restriction
  }
}

export function applyFontSizeToDom(size: FontSizePref): void {
  const safe = normalizeFontSize(size);
  document.documentElement.dataset.fontSize = String(safe);
  document.documentElement.style.setProperty('--font-base', `${safe}px`);
}
