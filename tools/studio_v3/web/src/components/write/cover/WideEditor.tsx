import React, { useLayoutEffect, useRef, useState } from 'react';
import { Maximize2, Minimize2 } from 'lucide-react';
import type { SaveStatus } from '../../../utils/saveGuard';
import { isImeComposing } from '../../../utils/chatInputGuard';
import { CoverCharCounter, type CoverCountRule } from '../../CoverCharCounter';
import { SaveStatusBadge } from '../../SaveStatusBadge';
import './WideEditor.css';

interface Props {
  editor: React.RefObject<HTMLTextAreaElement>;
  company: string;
  number: number;
  question: string;
  focus?: string;
  text: string;
  countRule: CoverCountRule;
  limit: number;
  onEdit: (text: string) => void;
  onFlush: () => Promise<boolean>;
  status: SaveStatus;
  error: string;
  conflict: boolean;
}

// 자동 저장과 충돌 판정은 본문 편집기 하나에서 처리한다. 닫을 때 복사해 덮어쓰는 사본은 없다.
export function WideEditor({ editor, company, number, question, focus, text, countRule, limit,
  onEdit, onFlush, status, error, conflict }: Props) {
  const [open, setOpen] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const composing = useRef(false);

  useLayoutEffect(() => {
    const d = dialog.current;
    const area = field.current;
    if (!open || !d || !area) return;
    const prev = editor.current;
    const adjust = () => {
      const v = window.visualViewport;
      if (v && v.scale === 1) {
        d.style.setProperty('--visible-height', v.height + 'px');
        d.style.setProperty('--visible-top', v.offsetTop + 'px');
      }
    };
    d.showModal();
    adjust();
    area.focus({ preventScroll: true });
    if (prev) {
      area.setSelectionRange(prev.selectionStart, prev.selectionEnd, prev.selectionDirection);
      area.scrollTop = prev.scrollTop;
    }
    window.visualViewport?.addEventListener('resize', adjust);
    window.visualViewport?.addEventListener('scroll', adjust);
    return () => {
      window.visualViewport?.removeEventListener('resize', adjust);
      window.visualViewport?.removeEventListener('scroll', adjust);
      d.close();
    };
  }, [open, editor]);

  function close() {
    const prev = editor.current;
    const area = field.current;
    if (prev && area && prev.value === area.value) {
      prev.setSelectionRange(area.selectionStart, area.selectionEnd, area.selectionDirection);
    }
    composing.current = false;
    // 네이티브 모달이 열린 동안에는 바깥 버튼에 초점을 줄 수 없다.
    dialog.current?.close();
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
    if (!conflict) void onFlush();
  }

  return <>
    <button ref={trigger} type="button" className="btn sm" aria-haspopup="dialog"
      onClick={() => setOpen(true)}><Maximize2 size={13} aria-hidden="true"/>넓게 쓰기</button>
    {open && <dialog ref={dialog} className="wide-writing" aria-labelledby="wide-heading"
      onCancel={e => { e.preventDefault(); if (!composing.current) close(); }}
      onKeyDown={e => {
        if (e.key === 'Escape' && (composing.current || isImeComposing(e))) e.preventDefault();
        e.stopPropagation();
      }}>
      <div className="wide-sheet">
        <div className="wide-toolbar">
          <span title={company}>{company} · 문항 {number}</span>
          {!conflict && <SaveStatusBadge status={status} errorHint={error} onRetry={() => void onFlush()}/>}
          <button type="button" className="btn sm" onClick={close}>
            <Minimize2 size={14} aria-hidden="true"/>돌아가기
          </button>
        </div>
        <div className="wide-context">
          <h2 id="wide-heading">{question.trim() || '자기소개서'}</h2>
          {!!focus?.trim() && <p>보여 줄 점 · {focus}</p>}
        </div>
        {conflict && <p role="alert">다른 창에서 이 문항이 바뀌었어요. 돌아가서 두 글을 비교해 주세요.</p>}
        <textarea ref={field} value={text} className="wide-prose" aria-label="넓게 쓰는 자소서 본문"
          placeholder={editor.current?.placeholder}
          onCompositionStart={() => { composing.current = true; }}
          onCompositionEnd={() => { composing.current = false; }}
          onChange={e => onEdit(e.currentTarget.value)}/>
        <CoverCharCounter question={question} text={text} countRule={countRule} limit={limit}/>
      </div>
    </dialog>}
  </>;
}
