import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import type { SourceKind } from '../types';
import { Activity } from './motion/Activity';
import './SourceFix4a.css';

interface Props {
  open: boolean;
  defaultKind: SourceKind;
  busy?: boolean;
  onSelect: (kind: SourceKind) => void;
  onClose: () => void;
}

export const SOURCE_KIND_OPTIONS: { id: SourceKind; label: string; desc: string; defaultTitle: string }[] = [
  {
    id: 'experience',
    label: '경험 · 프로젝트',
    desc: '문제 해결, 협업, 프로젝트처럼 자소서에 이야기로 풀 일화를 적어요.',
    defaultTitle: '새 경험',
  },
  {
    id: 'credential',
    label: '이력 · 자격',
    desc: '학력, 경력, 교육, 수상, 자격증을 한 줄씩 정리해 둬요.',
    defaultTitle: '새 이력',
  },
  {
    id: 'perspective',
    label: '내 관점 · 생각',
    desc: '일하는 원칙, 직무에 끌린 이유, 앞으로의 방향을 정리해요.',
    defaultTitle: '새 관점',
  },
  {
    id: 'artifact',
    label: '증빙 · 자료',
    desc: '포트폴리오나 면접에 꺼내 쓸 이미지, 보고서, 링크를 모아 둬요.',
    defaultTitle: '새 자료',
  },
];

export const SourceKindCreateDialog: React.FC<Props> = ({ open, defaultKind, busy = false, onSelect, onClose }) => {
  const [selectedKind, setSelectedKind] = useState<SourceKind | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const defaultBtnRef = useRef<HTMLButtonElement>(null);
  const busyRef = useRef(busy);
  busyRef.current = busy;

  useEffect(() => {
    if (!open || !busy) setSelectedKind(null);
  }, [open, busy]);

  useEffect(() => {
    if (!open) return;
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusTimer = window.setTimeout(() => defaultBtnRef.current?.focus(), 0);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        if (!busyRef.current) onClose();
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (focusables.length === 0) {
          e.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const outside = !dialogRef.current.contains(document.activeElement);
        if (e.shiftKey && (document.activeElement === first || outside)) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (document.activeElement === last || outside)) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKey);
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fix4a-modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div
        ref={dialogRef}
        className="fix4a-kind-dialog"
        role="dialog"
        aria-modal="true"
        aria-busy={busy || undefined}
        aria-labelledby="fix4a-kind-dialog-title"
      >
        <div className="fix4a-kind-dialog-head">
          <h2 id="fix4a-kind-dialog-title" className="fix4a-kind-dialog-title">
            어떤 종류의 경험을 만들까요?
          </h2>
          <button
            type="button"
            className="icon-btn fix4a-focus-btn"
            style={{ width: 28, height: 28 }}
            aria-label="종류 선택 닫기"
            disabled={busy}
            onClick={onClose}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>

        <p className="fix4a-kind-dialog-sub">
          만든 뒤에도 카드 안에서 언제든 종류를 바꿀 수 있어요. 아무것도 적지 않고 목록으로 나오면 빈 카드는 자동으로 정리돼요.
        </p>

        <div className="fix4a-kind-options">
          {SOURCE_KIND_OPTIONS.map((opt) => {
            const isCurrent = opt.id === defaultKind;
            const creatingThis = busy && selectedKind === opt.id;
            return (
              <button
                key={opt.id}
                ref={isCurrent ? defaultBtnRef : undefined}
                type="button"
                className={`fix4a-kind-option-btn ${isCurrent ? 'is-current' : ''}`}
                disabled={busy}
                aria-busy={creatingThis || undefined}
                onClick={() => {
                  setSelectedKind(opt.id);
                  onSelect(opt.id);
                }}
              >
                <span className="fix4a-kind-option-name">
                  {creatingThis ? (
                    <Activity variant="button" label={`${opt.label} 만드는 중`} />
                  ) : (
                    <>
                      {opt.label}
                      {isCurrent && <span className="pill pill-accent">현재 탭</span>}
                    </>
                  )}
                </span>
                <span className="fix4a-kind-option-desc">{opt.desc}</span>
              </button>
            );
          })}
        </div>
        {busy && !selectedKind && <Activity label="새 기록 만드는 중" />}
      </div>
    </div>
  );
};
