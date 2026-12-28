import React from 'react';
import { Search, X } from 'lucide-react';
import './Fix3bControls.css';

interface Props {
  id: string;
  label: string;
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  style?: React.CSSProperties;
  className?: string;
  iconSize?: number;
  inputRef?: React.Ref<HTMLInputElement>;
  onKeyDown?: React.KeyboardEventHandler<HTMLInputElement>;
}

export const SourceSearchBar: React.FC<Props> = ({
  id,
  label,
  value,
  onChange,
  placeholder = '제목 · 소속 · 내용 · 태그 검색',
  style,
  className = '',
  iconSize = 14,
  inputRef,
  onKeyDown,
}) => {
  return (
    <div className={`fix3b-search-wrap ${className}`.trim()} style={style}>
      <label htmlFor={id} className="fix3b-sr-only">
        {label}
      </label>
      <Search size={iconSize} className="fix3b-search-icon" aria-hidden="true" />
      <input
        ref={inputRef}
        id={id}
        type="text"
        className="fix3b-search-input"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        aria-label={label}
      />
      {value && (
        <button
          type="button"
          className="fix3b-search-clear"
          onClick={() => onChange('')}
          aria-label="검색어 지우기"
          title="검색어 지우기"
        >
          <X size={iconSize} aria-hidden="true" />
        </button>
      )}
    </div>
  );
};
