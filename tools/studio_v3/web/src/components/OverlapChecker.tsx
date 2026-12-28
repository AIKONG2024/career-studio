import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, RefreshCw, SearchCheck, X } from 'lucide-react';
import { Activity } from './motion/Activity';
import { checkOverlap } from '../api_overlap';
import { styleTypesApi } from '../api_style_types';
import type { OverlapCheckResult, OverlapSpan } from '../types_overlap';
import './OverlapChecker.css';

export interface OverlapCheckerProps {
  outputId: string;
  text: string;
  savedText?: string;
  docKind?: 'cover' | 'resume' | 'portfolio' | 'career' | 'project';
  editorRef?: React.RefObject<HTMLTextAreaElement | null>;
}

const MIN_CHECK_NORM_CHARS = 20;

let cachedCorpusAvailable: boolean | null = null;
let corpusProbePromise: Promise<boolean | null> | null = null;

function probeCorpusAvailable(): Promise<boolean | null> {
  if (cachedCorpusAvailable !== null) {
    return Promise.resolve(cachedCorpusAvailable);
  }
  if (!corpusProbePromise) {
    corpusProbePromise = styleTypesApi
      .recommend({ title: '' })
      .then(async (res) => {
        if (res?.corpus_available === true) {
          cachedCorpusAvailable = true;
          return true;
        }
        // --root 로 별도 폴더에 합격 글이 놓인 경우도 정확히 판별하기 위해 빈 글로 1회 확인(합격 글이 없으면 1ms 내 반환)
        try {
          const ov = await checkOverlap({ text: '' });
          const avail = Boolean(ov?.corpus_available);
          cachedCorpusAvailable = avail;
          return avail;
        } catch {
          if (typeof res?.corpus_available === 'boolean') {
            cachedCorpusAvailable = res.corpus_available;
            return res.corpus_available;
          }
          return null;
        }
      })
      .catch(() => null);
  }
  return corpusProbePromise;
}

function countNormChars(s: string): number {
  return (s || '').replace(/\s+/g, '').length;
}

function formatSourceLabel(span: OverlapSpan): string {
  const parts: string[] = [];
  if (span.source.company && span.source.company !== '회사 미상') {
    parts.push(span.source.company);
  }
  if (span.source.pass_year) {
    parts.push(`${span.source.pass_year}년`);
  }
  if (span.source.q_type && span.source.q_type !== '기타') {
    parts.push(span.source.q_type);
  }
  if (parts.length === 0 && span.source.role_group) {
    parts.push(span.source.role_group);
  }
  const base = parts.length > 0 ? parts.join(' · ') : '합격 글';
  return span.match_count > 1 ? `${base} 외 ${span.match_count - 1}편` : base;
}

export const OverlapChecker: React.FC<OverlapCheckerProps> = ({
  outputId,
  text,
  savedText = '',
  docKind = 'cover',
  editorRef,
}) => {
  const [checking, setChecking] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [corpusAvailable, setCorpusAvailable] = useState<boolean | null>(cachedCorpusAvailable);
  const [result, setResult] = useState<OverlapCheckResult | null>(null);
  const [checkedText, setCheckedText] = useState<string>('');
  const [expanded, setExpanded] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const reqSeqRef = useRef(0);
  const checkingRef = useRef(false);
  const mountedRef = useRef(true);
  const prevOutputIdRef = useRef<string>(outputId);
  const prevTextRef = useRef<string>(text);
  const hydratedRef = useRef<boolean>(text === savedText);
  const toggleBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    mountedRef.current = true;
    void probeCorpusAvailable().then((avail) => {
      if (mountedRef.current && avail !== null) {
        setCorpusAvailable(avail);
      }
    });
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!checking) {
      setElapsedSec(0);
      return;
    }
    const started = Date.now();
    const id = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 500);
    return () => window.clearInterval(id);
  }, [checking]);

  const corpusMissing = corpusAvailable === false || Boolean(result && !result.corpus_available);

  const runCheck = useCallback(
    async (targetText: string, autoTriggered = false) => {
      if (cachedCorpusAvailable === false || (checkingRef.current && !autoTriggered)) return;
      checkingRef.current = true;
      const seq = ++reqSeqRef.current;
      setChecking(true);
      setErrorMsg('');
      try {
        const res = await checkOverlap({ output_id: outputId, text: targetText });
        if (!mountedRef.current || reqSeqRef.current !== seq) return;
        cachedCorpusAvailable = Boolean(res.corpus_available);
        setCorpusAvailable(Boolean(res.corpus_available));
        setResult(res);
        setCheckedText(targetText);
        if (!res.corpus_available) {
          setExpanded(false);
        } else if (res.overlap_count > 0) {
          setExpanded(true);
        } else if (!autoTriggered) {
          setExpanded(res.short_count > 0);
        }
      } catch (e: any) {
        if (!mountedRef.current || reqSeqRef.current !== seq) return;
        setErrorMsg(e?.message || '겹침 검사를 끝내지 못했어요. 잠시 뒤 다시 눌러 주세요.');
      } finally {
        if (mountedRef.current && reqSeqRef.current === seq) {
          checkingRef.current = false;
          setChecking(false);
        }
      }
    },
    [outputId]
  );

  // 문항 전환 시 상태 초기화 · 같은 문항에서 외부(AI 초안 받기 등)로 글이 바뀌면 자동 재검사
  useEffect(() => {
    if (prevOutputIdRef.current !== outputId) {
      reqSeqRef.current += 1;
      prevOutputIdRef.current = outputId;
      prevTextRef.current = text;
      hydratedRef.current = text === savedText;
      checkingRef.current = false;
      setChecking(false);
      setResult(null);
      setCheckedText('');
      setExpanded(false);
      setErrorMsg('');
      return;
    }

    if (!hydratedRef.current) {
      if (text === savedText) {
        hydratedRef.current = true;
        prevTextRef.current = text;
        return;
      }
      hydratedRef.current = true;
    }

    if (text !== prevTextRef.current) {
      prevTextRef.current = text;
      // 글을 고치면 예전 결과 카드는 즉시 접어 오래된 겹침 조각이 남지 않게 한다
      setExpanded(false);
      const activeTag = document.activeElement?.tagName;
      const isEditorFocused =
        Boolean(editorRef?.current && document.activeElement === editorRef.current) ||
        (docKind !== 'cover' && (activeTag === 'INPUT' || activeTag === 'TEXTAREA'));
      if (!isEditorFocused && !corpusMissing && countNormChars(text) >= MIN_CHECK_NORM_CHARS) {
        runCheck(text, true);
      }
    }
  }, [outputId, text, savedText, docKind, editorRef, runCheck, corpusMissing]);

  const handlePanelKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape' && expanded) {
      e.preventDefault();
      setExpanded(false);
      toggleBtnRef.current?.focus();
    }
  };

  const handleJumpToSpan = (span: OverlapSpan) => {
    const el = editorRef?.current;
    if (!el) return;
    el.focus();
    const start = Math.max(0, Math.min(span.start, el.value.length));
    const end = Math.max(start, Math.min(span.end, el.value.length));
    el.setSelectionRange(start, end);
    const ratio = el.value.length > 0 ? start / el.value.length : 0;
    el.scrollTop = Math.max(0, el.scrollHeight * ratio - el.clientHeight * 0.35);
  };

  const normLen = countNormChars(text);
  const canCheck = !corpusMissing && normLen >= MIN_CHECK_NORM_CHARS && !checking;
  const isStale = Boolean(result && result.corpus_available && checkedText !== text);
  const hasDetails = Boolean(
    !isStale && result && result.corpus_available && (result.overlap_count > 0 || result.short_count > 0)
  );

  const renderSpanCard = (span: OverlapSpan, idx: number) => {
    const srcText = text;
    const before = srcText.slice(Math.max(0, span.start - 18), span.start);
    const after = srcText.slice(span.end, Math.min(srcText.length, span.end + 18));
    const isOverlap = span.level === 'overlap';
    return (
      <div key={`${span.level}-${span.start}-${span.end}-${idx}`} className="ov-card">
        <div className="ov-card-head">
          <div className="ov-card-tags">
            <span className={`ov-badge ${isOverlap ? 'is-bad' : 'is-warn'}`}>
              {isOverlap ? `겹침 ${span.norm_len}자` : `짧게 겹침(참고) ${span.norm_len}자`}
            </span>
            {span.is_common && <span className="ov-badge is-common">흔한 말</span>}
            <span className="ov-source">{formatSourceLabel(span)}</span>
          </div>
          {editorRef && (
            <button type="button" className="ov-jump-btn" onClick={() => handleJumpToSpan(span)}>
              내 글에서 보기
            </button>
          )}
        </div>
        {span.is_common && span.common_reason && <div className="ov-reason">{span.common_reason}</div>}
        <div className={`ov-snippet ${isOverlap ? 'is-overlap' : ''}`}>
          {span.start > 18 ? '…' : ''}
          {before}
          <mark>{span.excerpt}</mark>
          {after}
          {span.end + 18 < srcText.length ? '…' : ''}
        </div>
      </div>
    );
  };

  return (
    <div className="ov-wrap" aria-label="합격 글 겹침 검사" onKeyDown={handlePanelKeyDown}>
      <div className="ov-bar">
        <div className="ov-status" aria-live="polite">
          {checking ? (
            <span className="ov-checking">
              <Activity variant="icon" label="" />
              <span>
                합격 글과 겹치는 곳을 찾고 있어요.
                {elapsedSec >= 1 && <span aria-hidden="true"> ({elapsedSec}초째)</span>}
              </span>
            </span>
          ) : errorMsg ? (
            <span className="ov-err">{errorMsg}</span>
          ) : corpusMissing ? (
            <span className="ov-note">
              {result?.message || '이 컴퓨터에 견줄 합격 글이 없어 겹침 검사를 껐어요.'}
            </span>
          ) : !result ? (
            <span className="ov-note">
              {normLen >= MIN_CHECK_NORM_CHARS
                ? docKind === 'resume'
                  ? '이력서 글이 이 컴퓨터의 합격 글과 공백 빼고 30자 이상 글자 그대로 겹치는지 확인해 보세요.'
                  : docKind === 'portfolio'
                  ? '포트폴리오 글이 이 컴퓨터의 합격 글과 공백 빼고 30자 이상 글자 그대로 겹치는지 확인해 보세요.'
                  : '쓸 글이 이 컴퓨터의 합격 글과 공백 빼고 30자 이상 글자 그대로 겹치는지 확인해 보세요.'
                : '공백 빼고 20자 이상 쓰면 합격 글과 겹치는지 검사할 수 있어요.'}
            </span>
          ) : isStale ? (
            <span className="ov-note">
              검사한 뒤 글이 바뀌었어요. 오른쪽 ‘다시 검사’를 눌러 새 결과를 확인해 주세요.
            </span>
          ) : result.overlap_count === 0 ? (
            hasDetails ? (
              <button
                ref={toggleBtnRef}
                type="button"
                className="ov-summary-btn is-ok"
                aria-expanded={expanded}
                onClick={() => setExpanded((v) => !v)}
              >
                <CheckCircle2 size={14} aria-hidden="true" />
                <span>
                  합격 글과 겹치는 곳 없음 (30자 이상 0건) · 짧게 겹침(참고) {result.short_count}군데
                </span>
                {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
              </button>
            ) : (
              <span className="ov-summary-btn is-ok" style={{ cursor: 'default' }}>
                <CheckCircle2 size={14} aria-hidden="true" />
                <span>합격 글과 겹치는 곳 없음 (30자 이상 그대로 같은 곳 0건)</span>
              </span>
            )
          ) : (
            <button
              ref={toggleBtnRef}
              type="button"
              className={`ov-summary-btn ${result.overlap_count > result.common_count ? 'is-bad' : 'is-warn'}`}
              aria-expanded={expanded}
              onClick={() => setExpanded((v) => !v)}
            >
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                합격 글과 같은 곳 {result.overlap_count}군데 · 가장 긴 곳 {result.max_overlap_chars}자
                {result.common_count > 0 ? ` (흔한 말 ${result.common_count}군데 포함)` : ''}
              </span>
              {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            </button>
          )}
        </div>

        <div className="ov-actions">
          <button
            type="button"
            className={`ov-btn ${isStale ? 'is-stale' : ''}`}
            disabled={!canCheck}
            aria-busy={checking}
            title={corpusMissing ? '이 컴퓨터에 견줄 합격 글이 없어 검사할 수 없어요.' : undefined}
            onClick={() => runCheck(text, false)}
          >
            {checking ? null : isStale ? (
              <RefreshCw size={13} aria-hidden="true" />
            ) : (
              <SearchCheck size={13} aria-hidden="true" />
            )}
            {checking
              ? '검사 중…'
              : corpusMissing
              ? '합격 글 없음'
              : isStale
              ? '글이 바뀌었어요 · 다시 검사'
              : '겹침 검사'}
          </button>
        </div>
      </div>

      {expanded && !isStale && result && result.corpus_available && hasDetails && (
        <div className="ov-panel" role="region" aria-label="겹침 검사 상세">
          <div className="ov-panel-head">
            <span>
              내 글과 합격 글이 공백을 빼고 {result.thresholds.overlap}자 이상 같으면 겹침, {result.thresholds.short}~
              {result.thresholds.overlap - 1}자는 참고로 보여 드려요. 겹친 문장은 내 경험과 표현으로 고쳐 쓰는 것이 좋아요. 저장은 막지 않아요.
            </span>
            <button
              type="button"
              className="ov-jump-btn"
              aria-label="겹침 검사 상세 닫기"
              onClick={() => {
                setExpanded(false);
                toggleBtnRef.current?.focus();
              }}
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>

          {result.overlaps.length > 0 && (
            <>
              <h3 className="ov-section-title">
                겹침 ({result.thresholds.overlap}자 이상 · {result.overlaps.length}군데)
              </h3>
              <div className="ov-list">{result.overlaps.map((sp, i) => renderSpanCard(sp, i))}</div>
            </>
          )}

          {result.shorts.length > 0 && (
            <>
              <h3 className="ov-section-title">
                짧게 겹침 참고 ({result.thresholds.short}~{result.thresholds.overlap - 1}자 · {result.shorts.length}군데)
              </h3>
              <div className="ov-list">{result.shorts.map((sp, i) => renderSpanCard(sp, i))}</div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
