import React, { useEffect, useRef, useState } from 'react';
import { BookOpenCheck, ChevronDown, Wrench } from 'lucide-react';
import './ToolsMenu.css';

interface Props {
  active: boolean;
  onSelectStyle: () => void;
}

export const ToolsMenu: React.FC<Props> = ({ active, onSelectStyle }) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const firstItemRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', onOutside);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onOutside);
      window.removeEventListener('keydown', onKey);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      window.requestAnimationFrame(() => firstItemRef.current?.focus());
    }
  }, [open]);

  const handleOpenAndSelect = () => {
    setOpen(false);
    onSelectStyle();
  };

  return (
    <div className="tools-menu-wrap" ref={wrapRef}>
      <button
        ref={triggerRef}
        type="button"
        className={`tools-menu-trigger ${active ? 'is-active' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={active ? '도구 메뉴 (문체 고르기 열림)' : '도구 메뉴 열기'}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setOpen(true);
          }
        }}
      >
        <Wrench size={13} aria-hidden="true" />
        <span>도구</span>
        {active && <span className="tools-menu-active-tag">문체</span>}
        <ChevronDown size={13} aria-hidden="true" className={open ? 'is-open' : ''} />
      </button>

      {open && (
        <div className="tools-menu-dropdown" role="menu" aria-label="선택 도구">
          <button
            ref={firstItemRef}
            type="button"
            role="menuitem"
            className={`tools-menu-item ${active ? 'is-current' : ''}`}
            onClick={handleOpenAndSelect}
          >
            <span className="tools-menu-item-head">
              <BookOpenCheck size={14} aria-hidden="true" />
              <strong>문체 고르기</strong>
              {active && <span className="tools-menu-now">지금 보는 중</span>}
            </span>
            <span className="tools-menu-item-desc">
              합격 글에서 마음에 드는 문체 기준을 골라요 (선택 기능)
            </span>
          </button>
        </div>
      )}
    </div>
  );
};
