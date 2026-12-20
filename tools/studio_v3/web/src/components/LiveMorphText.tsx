import React, { useEffect, useId, useRef, useState } from 'react';
import './SourceFix4a.css';

interface LiveMorphProps {
  text: string;
  initialText?: string; // 마운트 직후 이 문장에서 text로 즉시 글자별 모핑을 시작할 때 지정
  animateKey?: number; // 증가할 때만 이전 문장에서 새 문장으로 글자 하나하나 모핑
  animate?: boolean; // false면 저장·재열람 초안처럼 타이핑 효과 없이 바로 전체를 보인다
  speedMs?: number;
  placeholder?: string;
  className?: string;
}

/**
 * 글자 하나하나 실시간 모핑(Live Character-by-Character Ink Morph).
 * - Aside 레퍼런스(Coffee, Ellipsus, Monkeytype, Codrops Text Highlight) 기반.
 * - 공통 접두/접미는 고정해 깜빡임을 없애고, 바뀐 구간만 삭제 → 글자 단위 타이핑 + 따뜻한 호박빛 잔광 캐럿으로 자연스럽게 안착한다.
 * - 클릭하면 즉시 완료되며, prefers-reduced-motion 환경에서는 애니메이션을 생략한다.
 */
export const LiveMorphText: React.FC<LiveMorphProps> = ({
  text,
  initialText,
  animateKey = 0,
  animate = true,
  speedMs = 14,
  placeholder = '',
  className = '',
}) => {
  const startFromInitial = animate && initialText !== undefined;
  const prevTextRef = useRef<string>(startFromInitial ? initialText! : text);
  const lastKeyRef = useRef<number>(startFromInitial ? -1 : animateKey);

  const [prefix, setPrefix] = useState<string>(startFromInitial ? initialText! : text);
  const [freshMid, setFreshMid] = useState<string>('');
  const [suffix, setSuffix] = useState<string>('');
  const [morphing, setMorphing] = useState<boolean>(false);
  const timerRef = useRef<number | null>(null);

  const finishImmediately = (target: string) => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setPrefix(target);
    setFreshMid('');
    setSuffix('');
    setMorphing(false);
    prevTextRef.current = target;
  };

  useEffect(() => {
    const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const oldText = prevTextRef.current;

    if (!animate || animateKey === lastKeyRef.current || reduced || oldText === text) {
      lastKeyRef.current = animateKey;
      finishImmediately(text);
      return;
    }
    lastKeyRef.current = animateKey;

    // 1) 공통 접두/접미 길이 계산 (안 바뀐 글자는 그대로 유지!)
    let pre = 0;
    const minLen = Math.min(oldText.length, text.length);
    while (pre < minLen && oldText[pre] === text[pre]) pre++;

    let suf = 0;
    while (
      suf < minLen - pre &&
      oldText[oldText.length - 1 - suf] === text[text.length - 1 - suf]
    ) {
      suf++;
    }

    const commonPre = text.slice(0, pre);
    const commonSuf = suf > 0 ? text.slice(text.length - suf) : '';
    const oldMid = oldText.slice(pre, oldText.length - suf);
    const newMid = text.slice(pre, text.length - suf);

    let delRemain = oldMid.length;
    let addIdx = 0;
    // 너무 긴 문장도 1.8초 안팎으로 시원하게 끝나도록 동적 스텝 계산
    const delStep = Math.max(1, Math.ceil(oldMid.length / 26));
    const addStep = Math.max(1, Math.ceil(newMid.length / 110));

    setMorphing(true);
    setPrefix(commonPre);
    setSuffix(commonSuf);
    setFreshMid(oldMid);

    const tick = () => {
      if (delRemain > 0) {
        delRemain = Math.max(0, delRemain - delStep);
        setFreshMid(oldMid.slice(0, delRemain));
        timerRef.current = window.setTimeout(tick, Math.max(6, Math.round(speedMs * 0.45)));
        return;
      }
      if (addIdx < newMid.length) {
        addIdx = Math.min(newMid.length, addIdx + addStep);
        setFreshMid(newMid.slice(0, addIdx));
        timerRef.current = window.setTimeout(tick, speedMs);
        return;
      }
      // 완료 후 짧은 잔광 유지 뒤 차분한 기본 잉크로 안착
      prevTextRef.current = text;
      setMorphing(false);
      timerRef.current = window.setTimeout(() => {
        setPrefix(text);
        setFreshMid('');
        setSuffix('');
      }, 650);
    };

    timerRef.current = window.setTimeout(tick, 18);
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [text, animateKey, animate, speedMs]);

  if (!text && !morphing) {
    return <span className={`morph-placeholder ${className}`}>{placeholder}</span>;
  }

  return (
    <span
      className={`morph-root ${className}`}
      onClick={() => morphing && finishImmediately(text)}
      title={morphing ? '누르면 바로 완성돼요' : undefined}
    >
      <span>{prefix}</span>
      {freshMid && <span className="morph-fresh">{freshMid}</span>}
      {morphing && <span className="morph-caret" aria-hidden="true" />}
      <span>{suffix}</span>
    </span>
  );
};

interface LiveBlockEditorProps {
  label: string;
  hint: string;
  value: string;
  morphKey: number;
  highlighted?: boolean;
  onChange: (next: string) => void;
  onDraftChange?: (dirty: boolean, draftValue: string) => void;
  multiline?: boolean;
  collapseThreshold?: number;
}

/**
 * 실시간 조립 소스 카드의 1블록:
 * - 비어 있으면 은은한 점선 초대 칸
 * - AI가 채우면 점선 → 실선으로 전환되며 글자 하나하나 LiveMorphText로 채워짐
 * - 클릭하거나 자판(Tab → Enter/Space)으로 바로 수정할 수 있는 인라인 에디터로 전환
 * - 긴 글은 읽기 모드에서 접기/전체 보기로 화면 스크롤 부담을 줄임
 */
export const LiveBlockEditor: React.FC<LiveBlockEditorProps> = ({
  label,
  hint,
  value,
  morphKey,
  highlighted = false,
  onChange,
  onDraftChange,
  multiline = true,
  collapseThreshold = 420,
}) => {
  const inputId = useId();
  const [editing, setEditing] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [draft, setDraft] = useState(value);
  const editingRef = useRef(editing);
  const draftRef = useRef(draft);
  const valueRef = useRef(value);
  const onChangeRef = useRef(onChange);
  const onDraftChangeRef = useRef(onDraftChange);
  const blockBtnRef = useRef<HTMLDivElement>(null);
  editingRef.current = editing;
  draftRef.current = draft;
  valueRef.current = value;
  onChangeRef.current = onChange;
  onDraftChangeRef.current = onDraftChange;

  useEffect(() => {
    if (!editing) {
      setDraft(value);
      onDraftChangeRef.current?.(false, value);
    }
  }, [value, editing]);

  useEffect(() => {
    return () => {
      if (editingRef.current && draftRef.current !== valueRef.current) {
        onChangeRef.current(draftRef.current);
      }
      onDraftChangeRef.current?.(false, valueRef.current);
    };
  }, []);

  const isEmpty = !value.trim();
  const charCount = Array.from(value || '').length;
  const lineCount = (value || '').split('\n').length;
  const isLong = !isEmpty && (charCount > collapseThreshold || lineCount > 7);

  const updateDraft = (next: string) => {
    setDraft(next);
    draftRef.current = next;
    onDraftChangeRef.current?.(next !== valueRef.current, next);
  };

  const commit = (restoreFocus = false) => {
    setEditing(false);
    editingRef.current = false;
    onDraftChangeRef.current?.(false, draftRef.current);
    if (draftRef.current !== valueRef.current) onChange(draftRef.current);
    if (restoreFocus) {
      window.setTimeout(() => blockBtnRef.current?.focus(), 0);
    }
  };

  const enterEdit = () => {
    if (!editing) setEditing(true);
  };

  return (
    <div
      className={`story-block ${isEmpty ? 'is-empty' : 'is-filled'} ${highlighted ? 'is-flash' : ''} ${editing ? 'is-editing' : ''}`}
      onClick={(e) => {
        if (editing) return;
        const target = e.target as HTMLElement | null;
        if (target?.closest('button')) return;
        enterEdit();
      }}
    >
      <div className="story-block-head">
        {editing ? (
          <label htmlFor={inputId} className="story-block-label fix4a-block-edit-label">
            <span className={`story-dot ${isEmpty ? 'empty' : 'filled'}`} aria-hidden="true" />
            {label}
          </label>
        ) : (
          <span className="story-block-label">
            <span className={`story-dot ${isEmpty ? 'empty' : 'filled'}`} aria-hidden="true" />
            {label}
          </span>
        )}
        {!editing && (
          <div className="fix4a-block-head-right">
            {isLong && (
              <button
                type="button"
                className="fix4a-collapse-btn"
                aria-expanded={expanded}
                onClick={(e) => {
                  e.stopPropagation();
                  setExpanded((v) => !v);
                }}
              >
                {expanded ? '접기' : `전체 보기 (${charCount.toLocaleString()}자)`}
              </button>
            )}
            <span className="story-block-action" aria-hidden="true">
              {isEmpty ? '눌러서 적기 · 또는 왼쪽 대화로 채우기' : '눌러서 수정'}
            </span>
          </div>
        )}
      </div>

      {editing ? (
        multiline ? (
          <textarea
            id={inputId}
            aria-label={label}
            className="story-inline-input"
            rows={isLong ? 8 : 3}
            autoFocus
            value={draft}
            placeholder={hint}
            onChange={(e) => updateDraft(e.target.value)}
            onBlur={() => commit(false)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'Escape') {
                e.preventDefault();
                setDraft(value);
                draftRef.current = value;
                setEditing(false);
                editingRef.current = false;
                onDraftChangeRef.current?.(false, value);
                window.setTimeout(() => blockBtnRef.current?.focus(), 0);
              }
              if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                e.preventDefault();
                commit(true);
              }
            }}
          />
        ) : (
          <input
            id={inputId}
            aria-label={label}
            className="story-inline-input"
            autoFocus
            value={draft}
            placeholder={hint}
            onChange={(e) => updateDraft(e.target.value)}
            onBlur={() => commit(false)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'Escape') {
                e.preventDefault();
                setDraft(value);
                draftRef.current = value;
                setEditing(false);
                editingRef.current = false;
                onDraftChangeRef.current?.(false, value);
                window.setTimeout(() => blockBtnRef.current?.focus(), 0);
              }
              if (e.key === 'Enter') {
                e.preventDefault();
                commit(true);
              }
            }}
          />
        )
      ) : (
        <div
          ref={blockBtnRef}
          role="button"
          tabIndex={0}
          aria-label={`${label} ${isEmpty ? '적기' : '수정하기'}`}
          className={`story-block-body fix4a-block-body-btn ${isLong && !expanded ? 'fix4a-block-body-collapsed' : ''}`}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              enterEdit();
            }
          }}
        >
          <LiveMorphText text={value} animateKey={morphKey} placeholder={hint} />
        </div>
      )}
    </div>
  );
};
