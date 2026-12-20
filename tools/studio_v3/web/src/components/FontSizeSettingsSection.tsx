import React from 'react';
import { Type } from 'lucide-react';
import { FONT_SIZE_OPTIONS, type FontSizePref } from '../utils/fontSizePreference';
import './FontSizeSettingsSection.css';

interface Props {
  value: FontSizePref;
  onChange: (next: FontSizePref) => void;
}

export const FontSizeSettingsSection: React.FC<Props> = ({ value, onChange }) => {
  return (
    <section className="font-size-sec" aria-label="글자 크기">
      <div className="font-size-head">
        <span className="font-size-title">
          <Type size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" /> 글자 크기
        </span>
        <span className="font-size-hint">바꾸면 화면 전체에 바로 적용돼요.</span>
      </div>
      <div className="font-size-grid" role="radiogroup" aria-label="글자 크기 선택">
        {FONT_SIZE_OPTIONS.map((opt) => {
          const active = value === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              role="radio"
              aria-checked={active}
              className={`font-size-opt ${active ? 'is-active' : ''}`}
              onClick={() => onChange(opt.value)}
            >
              <span className="font-size-opt-top">
                <strong>{opt.label}</strong>
                <span className="font-size-px" style={{ fontSize: opt.value }}>
                  가나다
                </span>
              </span>
              <span className="font-size-opt-desc">{opt.desc}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
};
