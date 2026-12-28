import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import './SourceFix4a.css';
import { AUTOSAVE_PAUSE_MS, PauseTimer, sameText } from '../utils/autosave';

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

// 누르고 있는 동안에는 열린 칸을 접지 않는다. 누르는 순간 위 칸이 접히면 아래 대상이 위로 밀려,
// 뗄 때는 다른 것 위에 있게 되어 '누름'이 사라진다(다음 칸이 안 열리고 이어 친 글이 없어진다).
let pointerIsDown = false;
if (typeof window !== 'undefined') {
  window.addEventListener('pointerdown', () => { pointerIsDown = true; }, true);
  window.addEventListener('pointerup', () => { pointerIsDown = false; }, true);
  window.addEventListener('pointercancel', () => { pointerIsDown = false; }, true);
}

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
  const [saveTimer] = useState(() => new PauseTimer());
  const baseRef = useRef(value); // Esc 로 돌아갈 글: 칸을 열었을 때, 또는 그 뒤 다른 길로 바뀐 글
  const mineRef = useRef<string[]>([]); // 이 칸을 연 뒤 내가 저장한 글
  const shownRef = useRef(value); // 바로 앞에 받은 값
  const rowsRef = useRef(3);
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
      saveTimer.stop();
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

  const save = () => {
    saveTimer.stop();
    onDraftChangeRef.current?.(false, draftRef.current);
    if (draftRef.current !== valueRef.current) {
      mineRef.current.push(draftRef.current);
      onChangeRef.current(draftRef.current);
      valueRef.current = draftRef.current;
    }
  };

  const close = () => {
    saveTimer.stop();
    setEditing(false);
    editingRef.current = false;
  };

  const commit = (restoreFocus = false) => {
    save();
    close();
    if (restoreFocus) {
      window.setTimeout(() => blockBtnRef.current?.focus(), 0);
    }
  };

  const enterEdit = () => {
    if (editing) return;
    baseRef.current = value;
    mineRef.current = [];
    rowsRef.current = isLong ? 8 : 3; // 치는 동안 저장돼도 칸 높이가 바뀌지 않게
    setEditing(true);
  };

  // 치다가 멈추면 칸을 연 채로 저장한다(커서를 둔 채 끄거나 창을 닫아도 남게).
  useEffect(() => {
    if (!editing || draft === valueRef.current) saveTimer.stop();
    else saveTimer.start(save, AUTOSAVE_PAUSE_MS);
  }, [draft, editing]);

  // 여는 동안 다른 길(AI 초안 받기, 다른 창의 글 불러오기)로 바뀐 값은 Esc 가 돌아갈 글이 된다.
  // 치지 않고 열어만 둔 칸은 새 글을 보인다(옛 글이 남으면 칸을 벗어날 때 새 글을 덮는다). 치던 글은 그대로 두고 저장을 잇는다.
  useEffect(() => {
    const before = shownRef.current;
    shownRef.current = value;
    if (!editing || sameText(value, baseRef.current) || mineRef.current.some((t) => sameText(t, value))) return;
    baseRef.current = value;
    if (sameText(draftRef.current, before)) {
      saveTimer.stop();
      updateDraft(value);
    } else if (!sameText(draftRef.current, value)) {
      saveTimer.start(save, AUTOSAVE_PAUSE_MS);
    }
  }, [value, editing]);

  const cancelEdit = () => {
    const back = baseRef.current;
    setDraft(back);
    draftRef.current = back;
    close();
    onDraftChangeRef.current?.(false, back);
    // 그 사이 스스로 저장한 것이 있으면 돌아갈 글을 다시 저장한다.
    if (!sameText(back, valueRef.current)) {
      onChangeRef.current(back);
      valueRef.current = back;
    }
    window.setTimeout(() => blockBtnRef.current?.focus(), 0);
  };

  // 저장은 바로 하고, 누르는 중이었다면 접기만 뗀 뒤(누름이 전해진 뒤)로 미룬다.
  const handleBlur = (e: React.FocusEvent<HTMLElement>) => {
    if (!pointerIsDown) {
      commit(false);
      return;
    }
    save();
    const field = e.currentTarget;
    const release = () => {
      window.removeEventListener('pointerup', release);
      window.removeEventListener('pointercancel', release);
      window.setTimeout(() => {
        // 저장은 위에서 끝났다. 여기서 또 저장하면, 방금 누른 것(다른 창의 글 불러오기 등)이 바꾼 값을 덮는다.
        if (document.activeElement !== field) close();
      }, 0);
    };
    window.addEventListener('pointerup', release);
    window.addEventListener('pointercancel', release);
  };

  // 이어 쓰기 좋게 커서를 글 끝에 둔다.
  useLayoutEffect(() => {
    if (!editing) return;
    const el = document.getElementById(inputId) as HTMLTextAreaElement | HTMLInputElement | null;
    if (!el) return;
    el.setSelectionRange(el.value.length, el.value.length);
    el.scrollTop = el.scrollHeight;
  }, [editing, inputId]);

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
            rows={rowsRef.current}
            autoFocus
            value={draft}
            placeholder={hint}
            onChange={(e) => updateDraft(e.target.value)}
            onBlur={handleBlur}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'Escape') {
                e.preventDefault();
                cancelEdit();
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
            onBlur={handleBlur}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === 'Escape') {
                e.preventDefault();
                cancelEdit();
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
