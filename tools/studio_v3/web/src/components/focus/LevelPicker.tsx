import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, X } from 'lucide-react';
import './LevelPicker.css';

export type LevelValue = '' | 'entry' | 'experienced';

interface LevelOption {
  value: 'entry' | 'experienced';
  shortLabel: string;
  fullLabel: string;
  description: string;
}

const LEVEL_OPTIONS: readonly LevelOption[] = [
  {
    value: 'entry',
    shortLabel: '신입',
    fullLabel: '신입 채용',
    description: '실제로 시도하고 배운 일에 초점을 맞춰요.',
  },
  {
    value: 'experienced',
    shortLabel: '경력',
    fullLabel: '경력 채용',
    description: '책임 범위와 실제로 바꾼 일에 초점을 맞춰요.',
  },
] as const;

const GUIDE_COPY: Record<LevelValue, string> = {
  '': '신입은 직접 시도한 일, 경력은 맡은 범위와 바꾼 일을 먼저 보여 줘요.',
  entry: '실제로 시도하고 배운 일부터 보여 줘요. 나중에 바꿀 수 있어요.',
  experienced: '맡은 범위와 바꾼 일을 먼저 보여 줘요. 나중에 바꿀 수 있어요.',
};

const COMPACT_TRIGGER_LABEL: Record<LevelValue, string> = {
  '': '신입 · 경력',
  entry: '신입 채용',
  experienced: '경력 채용',
};

const COMPACT_TRIGGER_ARIA: Record<LevelValue, string> = {
  '': '지원 구분 선택 (비어 있음)',
  entry: '지원 구분: 신입 채용 (눌러서 변경 또는 해제)',
  experienced: '지원 구분: 경력 채용 (눌러서 변경 또는 해제)',
};

const useIsomorphicLayoutEffect = typeof window !== 'undefined' ? useLayoutEffect : useEffect;

function normalizeLevel(raw: string): LevelValue {
  return raw === 'entry' || raw === 'experienced' ? raw : '';
}

function getFocusableButtons(container: HTMLElement | null): HTMLButtonElement[] {
  if (!container) return [];
  return Array.from(container.querySelectorAll<HTMLButtonElement>('button:not([disabled])'));
}

export function LevelPicker({
  value,
  onChange,
  compact = false,
  disabled = false,
}: {
  value: '' | 'entry' | 'experienced';
  onChange: (next: '' | 'entry' | 'experienced') => void;
  compact?: boolean;
  disabled?: boolean;
}) {
  const level = normalizeLevel(value);
  const baseId = useId();
  const labelId = `${baseId}-label`;
  const guideId = `${baseId}-guide`;
  const popoverId = `${baseId}-popover`;
  const popTitleId = `${baseId}-pop-title`;
  const popDescId = `${baseId}-pop-desc`;

  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number; width: number; ready: boolean }>({
    top: 0,
    left: 0,
    width: 304,
    ready: false,
  });

  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const optionRefs = useRef<Record<'entry' | 'experienced', HTMLButtonElement | null>>({
    entry: null,
    experienced: null,
  });

  const commitChange = useCallback(
    (next: LevelValue) => {
      if (disabled) return;
      onChange(next);
    },
    [disabled, onChange]
  );

  const closeAndReturnFocus = useCallback(() => {
    setOpen(false);
    const trigger = triggerRef.current;
    if (trigger && !trigger.disabled) {
      trigger.focus();
    }
  }, []);

  const handleCompactPick = useCallback(
    (next: LevelValue) => {
      if (disabled) return;
      onChange(next);
      closeAndReturnFocus();
    },
    [disabled, onChange, closeAndReturnFocus]
  );

  useEffect(() => {
    if (disabled && open) {
      setOpen(false);
    }
  }, [disabled, open]);

  const updatePosition = useCallback(() => {
    if (typeof window === 'undefined') return;
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      setOpen(false);
      return;
    }

    const margin = 10;
    const gap = 6;
    const vw = window.visualViewport?.width ?? window.innerWidth;
    const vh = window.visualViewport?.height ?? window.innerHeight;
    const width = Math.min(308, Math.max(240, vw - margin * 2));
    const measuredHeight = popoverRef.current?.offsetHeight || 248;

    let left: number;
    if (vw <= 520) {
      left = Math.max(margin, Math.round((vw - width) / 2));
    } else {
      left = Math.min(Math.max(margin, rect.left), Math.max(margin, vw - width - margin));
    }

    const spaceBelow = vh - rect.bottom - margin;
    const spaceAbove = rect.top - margin;
    let top: number;
    if (spaceBelow >= measuredHeight + gap || spaceBelow >= spaceAbove) {
      top = Math.min(rect.bottom + gap, Math.max(margin, vh - measuredHeight - margin));
    } else {
      top = Math.max(margin, rect.top - measuredHeight - gap);
    }

    setCoords({
      top: Math.round(top),
      left: Math.round(left),
      width: Math.round(width),
      ready: true,
    });
  }, []);

  useIsomorphicLayoutEffect(() => {
    if (!compact || !open) return;
    updatePosition();
    window.addEventListener('resize', updatePosition);
    window.addEventListener('scroll', updatePosition, true);
    return () => {
      window.removeEventListener('resize', updatePosition);
      window.removeEventListener('scroll', updatePosition, true);
    };
  }, [compact, open, updatePosition, level]);

  useEffect(() => {
    if (!compact || !open) return;
    const targetOption = level ? optionRefs.current[level] : optionRefs.current.entry;
    if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
      const rafId = window.requestAnimationFrame(() => {
        targetOption?.focus();
      });
      return () => window.cancelAnimationFrame(rafId);
    }
    targetOption?.focus();
    return undefined;
  }, [compact, open]);

  useEffect(() => {
    if (!compact || !open) return;

    const handleOutside = (event: MouseEvent | TouchEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        closeAndReturnFocus();
      }
    };

    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('touchstart', handleOutside, { passive: true });
    window.addEventListener('keydown', handleKeyDown, true);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('touchstart', handleOutside);
      window.removeEventListener('keydown', handleKeyDown, true);
    };
  }, [compact, open, closeAndReturnFocus]);

  if (!compact) {
    return (
      <div
        className={`focus-lp${disabled ? ' is-disabled' : ''}`}
        data-level={level || 'unset'}
      >
        <div className="focus-lp-row">
          <div className="focus-lp-heading">
            <span id={labelId} className="focus-lp-label">
              지원 구분
            </span>
            <span className="focus-lp-optional">선택</span>
          </div>

          <div className="focus-lp-controls">
            <div
              className="focus-lp-seg"
              role="group"
              aria-labelledby={labelId}
              aria-describedby={guideId}
            >
              {LEVEL_OPTIONS.map((opt) => {
                const active = level === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    className={`focus-lp-btn${active ? ' is-active' : ''}`}
                    aria-pressed={active}
                    disabled={disabled}
                    onClick={() => commitChange(active ? '' : opt.value)}
                  >
                    {opt.shortLabel}
                  </button>
                );
              })}
            </div>

            {level !== '' && (
              <button
                type="button"
                className="focus-lp-clear"
                disabled={disabled}
                aria-label="지원 구분 선택 해제"
                onClick={() => commitChange('')}
              >
                해제
              </button>
            )}
          </div>
        </div>

        <p id={guideId} className="focus-lp-guide">
          {GUIDE_COPY[level]}
        </p>
      </div>
    );
  }

  const handlePopoverKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Tab') {
      const focusables = getFocusableButtons(popoverRef.current);
      if (focusables.length === 0) return;
      event.preventDefault();
      const activeIndex = focusables.indexOf(document.activeElement as HTMLButtonElement);
      const delta = event.shiftKey ? -1 : 1;
      const nextIndex =
        activeIndex === -1
          ? event.shiftKey
            ? focusables.length - 1
            : 0
          : (activeIndex + delta + focusables.length) % focusables.length;
      focusables[nextIndex].focus();
      return;
    }

    if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      const menuButtons = Array.from(
        popoverRef.current?.querySelectorAll<HTMLButtonElement>('[data-focus-lp-item="true"]:not([disabled])') || []
      );
      if (menuButtons.length === 0) return;
      event.preventDefault();
      const activeIndex = menuButtons.indexOf(document.activeElement as HTMLButtonElement);
      let nextIndex = 0;
      if (event.key === 'Home') {
        nextIndex = 0;
      } else if (event.key === 'End') {
        nextIndex = menuButtons.length - 1;
      } else if (event.key === 'ArrowDown') {
        nextIndex = activeIndex === -1 ? 0 : (activeIndex + 1) % menuButtons.length;
      } else {
        nextIndex = activeIndex <= 0 ? menuButtons.length - 1 : activeIndex - 1;
      }
      menuButtons[nextIndex].focus();
    }
  };

  const portalHost =
    typeof document !== 'undefined'
      ? (triggerRef.current?.closest('dialog') as HTMLElement | null) || document.body
      : null;

  const popoverNode =
    open && portalHost ? (
      <div
        ref={popoverRef}
        id={popoverId}
        className="focus-lp-popover"
        role="dialog"
        aria-modal="false"
        aria-labelledby={popTitleId}
        aria-describedby={popDescId}
        data-level={level || 'unset'}
        style={{
          top: `${coords.top}px`,
          left: `${coords.left}px`,
          width: `${coords.width}px`,
          opacity: coords.ready ? 1 : 0,
        }}
        onKeyDown={handlePopoverKeyDown}
      >
        <div className="focus-lp-pop-head">
          <span id={popTitleId} className="focus-lp-pop-title">
            지원 구분
          </span>
          <button
            type="button"
            className="focus-lp-pop-close"
            aria-label="지원 구분 창 닫기"
            onClick={closeAndReturnFocus}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <p id={popDescId} className="focus-lp-pop-note">
          이 지원서의 강조 기준만 잡아요. 내 이력을 정하거나 적은 글을 바로 바꾸지 않아요.
        </p>

        <div className="focus-lp-pop-options" role="group" aria-label="지원 구분 선택">
          {LEVEL_OPTIONS.map((opt) => {
            const active = level === opt.value;
            return (
              <button
                key={opt.value}
                ref={(el) => {
                  optionRefs.current[opt.value] = el;
                }}
                type="button"
                data-focus-lp-item="true"
                className={`focus-lp-pop-option${active ? ' is-selected' : ''}`}
                aria-pressed={active}
                disabled={disabled}
                onClick={() => handleCompactPick(active ? '' : opt.value)}
              >
                <span className="focus-lp-pop-option-head">
                  <span className="focus-lp-pop-option-title">{opt.fullLabel}</span>
                  {active && <Check size={14} aria-hidden="true" className="focus-lp-pop-check" />}
                </span>
                <span className="focus-lp-pop-option-desc">{opt.description}</span>
              </button>
            );
          })}
        </div>

        <div className="focus-lp-pop-foot">
          {level !== '' ? (
            <button
              type="button"
              data-focus-lp-item="true"
              className="focus-lp-pop-clear"
              disabled={disabled}
              onClick={() => handleCompactPick('')}
            >
              선택 해제 · 비워 두기
            </button>
          ) : (
            <p className="focus-lp-pop-hint">고르지 않아도 지원서를 그대로 작성할 수 있어요.</p>
          )}
        </div>
      </div>
    ) : null;

  return (
    <div className="focus-lp-compact" data-level={level || 'unset'}>
      <button
        ref={triggerRef}
        type="button"
        className={`focus-lp-trigger${level ? ' is-set' : ''}${open ? ' is-open' : ''}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-label={COMPACT_TRIGGER_ARIA[level]}
        disabled={disabled}
        onClick={() => {
          if (disabled) return;
          setOpen((v) => !v);
        }}
        onKeyDown={(event) => {
          if (disabled) return;
          if (event.key === 'ArrowDown' && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        <span className="focus-lp-trigger-label">{COMPACT_TRIGGER_LABEL[level]}</span>
        <ChevronDown size={13} aria-hidden="true" className="focus-lp-chevron" />
      </button>

      {popoverNode && portalHost ? createPortal(popoverNode, portalHost) : null}
    </div>
  );
}
