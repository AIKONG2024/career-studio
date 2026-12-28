// 유리의 투명도: 비치는 유리(glass) 또는 단단한 판(solid). 첫 그림 전에는 public/first-paint.js 가 같은 값을 입힌다.
export type GlassPref = 'glass' | 'solid';

export const GLASS_KEY = 'jaso_studio_glass';
/** 설정 화면이 고른 값을 알리는 신호. detail 에 값을 실어도 되고, 비우면 저장된 값을 읽는다. */
export const GLASS_CHANGE_EVENT = 'jaso:glass-change';

export const normalizeGlassPref = (value: unknown): GlassPref => (value === 'solid' ? 'solid' : 'glass');

export function readGlassPref(): GlassPref {
  try { return normalizeGlassPref(window.localStorage.getItem(GLASS_KEY)); } catch { return 'glass'; }
}

export function applyGlassPref(pref: GlassPref): void {
  if (typeof document !== 'undefined') document.documentElement.dataset.glass = pref;
}

/** 저장하고 바로 입힌 뒤 열린 화면에 알린다 */
export function writeGlassPref(pref: GlassPref): void {
  try { window.localStorage.setItem(GLASS_KEY, pref); } catch { /* 저장하지 못해도 이번 화면에는 입힌다 */ }
  applyGlassPref(pref);
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(GLASS_CHANGE_EVENT, { detail: pref }));
}

/** 지금 값을 입히고, 설정 화면이나 다른 창에서 바꾸면 따라간다 */
export function followGlassPref(): () => void {
  applyGlassPref(readGlassPref());
  const change = (e: Event) => {
    const told = (e as CustomEvent<unknown>).detail;
    applyGlassPref(told === 'glass' || told === 'solid' ? told : readGlassPref());
  };
  const stored = (e: StorageEvent) => { if (e.key === GLASS_KEY || e.key === null) applyGlassPref(readGlassPref()); };
  window.addEventListener(GLASS_CHANGE_EVENT, change);
  window.addEventListener('storage', stored);
  return () => {
    window.removeEventListener(GLASS_CHANGE_EVENT, change);
    window.removeEventListener('storage', stored);
  };
}
