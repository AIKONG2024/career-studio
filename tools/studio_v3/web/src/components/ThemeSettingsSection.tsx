import React, { useEffect, useState } from 'react';
import { Monitor, Moon, Sun } from 'lucide-react';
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

export const ThemeSettingsSection: React.FC<Props> = ({ value, onChange }) => {
  const [osDark, setOsDark] = useState<boolean>(() => systemPrefersDark());

  useEffect(() => {
    setOsDark(systemPrefersDark());
    return subscribeSystemThemeChange(() => setOsDark(systemPrefersDark()));
  }, []);

  return (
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
  );
};
