import React, { useEffect, useState } from 'react';
import { Layers, Monitor, Moon, Square, Sun } from 'lucide-react';
import { subscribeSystemThemeChange, systemPrefersDark, type ThemePref } from '../utils/themePreference';
import './ThemeSettingsSection.css';

interface Props {
  value: ThemePref;
  onChange: (next: ThemePref) => void;
}

const OPTIONS: { id: ThemePref; label: string; desc: string; icon: 'sun' | 'moon' | 'system' }[] = [
  { id: 'paper', label: '밝게', desc: '환한 밝은 화면으로 봐요', icon: 'sun' },
  { id: 'tomoshibi', label: '어둡게', desc: '눈이 편안한 어두운 화면으로 봐요', icon: 'moon' },
  { id: 'system', label: '컴퓨터 따라', desc: '운영체제 밝기 설정을 따라요', icon: 'system' },
];

export type GlassPref = 'glass' | 'solid';
export const GLASS_KEY = 'jaso_studio_glass';
export const GLASS_EVENT = 'jaso:glass-change';

const GLASS_OPTIONS: { id: GlassPref; label: string; desc: string }[] = [
  { id: 'glass', label: '투명 유리 (기본)', desc: '애플 글래스 반투명 흐림과 빛 반사를 켜요' },
  { id: 'solid', label: '단단하게 (고대비)', desc: '흐림 없이 선명한 단색 판으로 보여 줘요' },
];

export function readGlassPref(): GlassPref {
  try {
    return window.localStorage.getItem(GLASS_KEY) === 'solid' ? 'solid' : 'glass';
  } catch {
    return 'glass';
  }
}

/** 화면에 바로 입히고, 이 브라우저에 남기고, 다른 자리에 알린다 */
export function applyGlassPref(next: GlassPref): void {
  document.documentElement.dataset.glass = next;
  try {
    window.localStorage.setItem(GLASS_KEY, next);
  } catch {
    /* 저장이 막힌 브라우저에서는 이번 화면에만 입힌다 */
  }
  window.dispatchEvent(new CustomEvent(GLASS_EVENT, { detail: next }));
}

// 설정을 열지 않아도 지난번에 고른 재질로 시작한다. 이 파일은 앱과 함께 읽혀 첫 그림보다 먼저 돈다
if (typeof document !== 'undefined' && document.documentElement) {
  document.documentElement.dataset.glass = readGlassPref();
}

export const ThemeSettingsSection: React.FC<Props> = ({ value, onChange }) => {
  const [osDark, setOsDark] = useState<boolean>(() => systemPrefersDark());

  useEffect(() => {
    setOsDark(systemPrefersDark());
    return subscribeSystemThemeChange(() => setOsDark(systemPrefersDark()));
  }, []);

  const [glass, setGlass] = useState<GlassPref>(readGlassPref);
  useEffect(() => {
    const onGlass = (e: Event) => setGlass((e as CustomEvent).detail === 'solid' ? 'solid' : 'glass');
    window.addEventListener(GLASS_EVENT, onGlass);
    return () => window.removeEventListener(GLASS_EVENT, onGlass);
  }, []);

  return (
    <>
    <section className="theme-pref-sec" aria-label="화면 밝기">
      <div className="theme-pref-head">
        <span className="theme-pref-title">화면 밝기</span>
        <span className="theme-pref-hint">
          지금 컴퓨터 설정은 {osDark ? '어두운 화면' : '밝은 화면'}이에요.
        </span>
      </div>
      <div className="theme-pref-grid" role="radiogroup" aria-label="화면 밝기 선택">
        {OPTIONS.map((opt) => {
          const active = value === opt.id;
          return (
            <button
              key={opt.id}
              type="button"
              role="radio"
              aria-checked={active}
              className={`theme-pref-opt ${active ? 'is-active' : ''}`}
              onClick={() => onChange(opt.id)}
            >
              <span className="theme-pref-opt-top">
                {opt.icon === 'sun' ? (
                  <Sun size={14} aria-hidden="true" />
                ) : opt.icon === 'moon' ? (
                  <Moon size={14} aria-hidden="true" />
                ) : (
                  <Monitor size={14} aria-hidden="true" />
                )}
                <strong>{opt.label}</strong>
              </span>
              <span className="theme-pref-opt-desc">{opt.desc}</span>
            </button>
          );
        })}
      </div>
    </section>
    <section className="theme-pref-sec" aria-label="유리 재질 효과">
      <div className="theme-pref-head">
        <span className="theme-pref-title">유리 재질 효과</span>
      </div>
      <div className="theme-pref-grid is-glass" role="radiogroup" aria-label="유리 재질 효과 선택">
        {GLASS_OPTIONS.map((opt) => {
          const active = glass === opt.id;
          const Icon = opt.id === 'glass' ? Layers : Square;
          return (
            <button
              key={opt.id}
              type="button"
              role="radio"
              aria-checked={active}
              className={`theme-pref-opt ${active ? 'is-active' : ''}`}
              data-glass-opt={opt.id}
              onClick={() => {
                setGlass(opt.id);
                applyGlassPref(opt.id);
              }}
            >
              <span className="theme-pref-opt-top">
                <Icon size={14} aria-hidden="true" />
                <strong>{opt.label}</strong>
              </span>
              <span className="theme-pref-opt-desc">{opt.desc}</span>
            </button>
          );
        })}
      </div>
    </section>
    </>
  );
};
