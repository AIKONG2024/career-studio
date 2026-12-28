import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ClipboardCopy,
  Copy,
  FileSpreadsheet,
  Info,
  RefreshCw,
  X,
} from 'lucide-react';
import { safetyApi, type AppSheetData, type AppSheetQuestionItem } from '../api_safety';
import { copyToClipboard } from '../utils/text';
import { AiPolicyNotice } from './AiPolicyNotice';
import './AppSheetModal.css';

interface Props {
  targetId: string;
  watchKey: string;
  onBeforeOpen?: () => Promise<boolean>;
  onSelectQuestion: (outputId: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

function formatDday(dday: number | null, deadline: string): string {
  if (typeof dday === 'number') {
    if (dday < 0) return '마감 지남';
    if (dday === 0) return '오늘 마감';
    return `마감 ${dday}일 남음`;
  }
  return deadline ? `마감 ${deadline}` : '';
}

export function buildAllCopyText(items: AppSheetQuestionItem[]): string {
  return items
    .map((it) => {
      const head = it.title ? `문항 ${it.index}. ${it.title}` : `문항 ${it.index}`;
      const body = it.text || '';
      return body.trim() ? `${head}\n${body}` : head;
    })
    .join('\n\n');
}

export const AppSheetButton: React.FC<Props> = ({
  targetId,
  watchKey,
  onBeforeOpen,
  onSelectQuestion,
  onNotify,
}) => {
  const [openedTarget, setOpenedTarget] = useState<string>();
  const open = openedTarget === targetId;
  const close = () => setOpenedTarget(undefined);
  const [opening, setOpening] = useState(false);
  const openingRef = useRef(false);
  const foreground = useRef<symbol | null>(null);
  const targetRef = useRef(targetId);
  targetRef.current = targetId;
  const [sheetState, setSheetState] = useState<{ targetId: string; data: AppSheetData }>();
  const sheet = sheetState?.targetId === targetId ? sheetState.data : null;
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [copiedAll, setCopiedAll] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const triggerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  const loadSheet = useCallback(async () => {
    if (!targetId || foreground.current) return;
    const run = Symbol();
    foreground.current = run;
    setLoading(true);
    setError('');
    try {
      const data = await safetyApi.getAppSheet(targetId);
      if (foreground.current === run) setSheetState({ targetId, data });
    } catch (e: any) {
      if (foreground.current === run) setError(e?.message || '지원서 한 장을 불러오지 못했어요.');
    } finally {
      if (foreground.current === run) {
        foreground.current = null;
        setLoading(false);
      }
    }
  }, [targetId]);

  // 창을 열어 볼 때만 작업을 알린다. 닫혀 있으면 잠깐 기다려 단추의 경고를 갱신한다.
  useEffect(() => {
    if (open) {
      void loadSheet();
      return () => { foreground.current = null; };
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      if (!alive || !targetId) return;
      safetyApi.getAppSheet(targetId).then(data => {
        if (alive) setSheetState({ targetId, data });
      }).catch(() => {});
    }, 250);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [open, loadSheet, targetId, watchKey]);

  // 모달 열릴 때 초점 이동 · Esc 닫기 · Tab 순환
  useEffect(() => {
    if (!open) return;
    const prevFocus = document.activeElement as HTMLElement | null;
    const focusTimer = window.setTimeout(() => {
      const first = dialogRef.current?.querySelector<HTMLElement>(
        'button:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      first?.focus();
    }, 0);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        close();
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const focusables = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', onKeyDown);
      (prevFocus || triggerRef.current)?.focus?.();
    };
  }, [open]);

  const handleOpen = async () => {
    if (openingRef.current || open || !targetId) return;
    openingRef.current = true;
    if (onBeforeOpen) setOpening(true);
    try {
      if (onBeforeOpen && !await onBeforeOpen()) return;
      if (targetRef.current !== targetId) return;
      setLoading(true);
      setOpenedTarget(targetId);
    } catch (e) {
      onNotify(e instanceof Error ? e.message : '지원서 한 장을 열지 못했어요.', true);
    } finally {
      openingRef.current = false;
      setOpening(false);
    }
  };

  const handleCopyAll = async () => {
    const items = sheet?.items || [];
    const hasAnyBody = items.some((it) => (it.text || '').trim().length > 0);
    if (!items.length || !hasAnyBody) {
      onNotify('복사할 글이 아직 없어요.', true);
      return;
    }
    const text = buildAllCopyText(items);
    const ok = await copyToClipboard(text);
    if (ok) {
      setCopiedAll(true);
      window.setTimeout(() => setCopiedAll(false), 1800);
      onNotify(`모든 문항을 한꺼번에 복사했어요 (문항 ${items.length}개 · ${Array.from(text).length}자).`);
    } else {
      onNotify('복사하지 못했어요. 문항마다 열어 복사해 주세요.', true);
    }
  };

  const handleCopyOne = async (item: AppSheetQuestionItem) => {
    const body = item.text || '';
    if (!body.trim()) {
      onNotify(`문항 ${item.index}에 복사할 글이 아직 없어요.`, true);
      return;
    }
    const ok = await copyToClipboard(body);
    if (ok) {
      setCopiedId(item.id);
      window.setTimeout(() => setCopiedId((cur) => (cur === item.id ? null : cur)), 1800);
      onNotify(`문항 ${item.index} 글을 복사했어요 (${item.chars_with_space}자).`);
    } else {
      onNotify('복사하지 못했어요. 직접 선택해 복사해 주세요.', true);
    }
  };

  const otherCoCnt = sheet?.other_company_question_count || 0;
  const overCnt = sheet?.over_count || 0;

  return (
    <div className="appsheet-trigger-wrap">
      {otherCoCnt > 0 && (
        <span className="appsheet-trigger-alert" role="status">
          <AlertTriangle size={12} aria-hidden="true" /> 다른 회사 이름 {otherCoCnt}건
        </span>
      )}
      <button
        ref={triggerRef}
        type="button"
        className="appsheet-trigger-btn"
        aria-label={overCnt > 0 ? `지원서 한 장, 글자 수 초과 ${overCnt}건` : '지원서 한 장'} title="지원서 한 장"
        onClick={() => void handleOpen()}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-busy={opening}
        disabled={opening}
      >
        {opening ? <Activity variant="button" label="저장된 글 확인 중"/>
          : <><FileSpreadsheet size={13} aria-hidden="true" /><span className="fc-sheet-label">지원서 한 장</span></>}
        {overCnt > 0 && <span aria-label={`글자 수 초과 ${overCnt}건`}>({overCnt}건 초과)</span>}
      </button>

      {open && (
        <div
          className="appsheet-backdrop"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div
            ref={dialogRef}
            className="appsheet-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="appsheet-dialog-title"
          >
            <header className="appsheet-head">
              <div className="appsheet-head-top">
                <div className="appsheet-title-box">
                  <h2 id="appsheet-dialog-title" className="appsheet-title display-title">
                    지원서 한 장 · {sheet?.company || '지원할 곳'}
                    {sheet?.role ? ` (${sheet.role})` : ''}
                  </h2>
                  <p className="appsheet-guide">
                    이 지원할 곳의 모든 문항을 한눈에 보고, 다른 회사 이름이 남아 있지 않은지 확인한 뒤 채용 사이트에 붙이기 좋게 복사할 수 있어요.
                  </p>
                </div>
                <div className="appsheet-head-actions">
                  <button
                    type="button"
                    className="appsheet-btn primary"
                    disabled={loading || !sheet || sheet.filled_count === 0}
                    onClick={() => void handleCopyAll()}
                  >
                    {copiedAll ? <Check size={14} aria-hidden="true" /> : <ClipboardCopy size={14} aria-hidden="true" />}
                    {copiedAll ? '복사했어요' : '모든 문항 한꺼번에 복사'}
                  </button>
                  <button
                    type="button"
                    className="appsheet-btn"
                    disabled={loading}
                    onClick={() => void loadSheet()}
                    aria-label="지원서 한 장 다시 검사"
                    aria-busy={loading}
                  >
                    <RefreshCw size={13} aria-hidden="true" /> 다시 검사
                  </button>
                  <button
                    type="button"
                    className="appsheet-btn"
                    onClick={() => close()}
                    aria-label="지원서 한 장 닫기"
                  >
                    <X size={14} aria-hidden="true" /> 닫기
                  </button>
                </div>
              </div>

              {sheet && (
                <div className="appsheet-summary-row">
                  <span className="appsheet-pill">
                    문항 {sheet.question_count}개 · 작성 {sheet.filled_count}/{sheet.question_count}
                  </span>
                  <span className="appsheet-pill">
                    전체 {sheet.total_chars_with_space.toLocaleString()}자
                  </span>
                  {formatDday(sheet.dday, sheet.deadline) && (
                    <span className="appsheet-pill">{formatDday(sheet.dday, sheet.deadline)}</span>
                  )}
                  {sheet.other_company_question_count > 0 ? (
                    <span className="appsheet-pill bad">
                      <AlertTriangle size={12} aria-hidden="true" /> 다른 회사 이름 {sheet.other_company_question_count}개 문항
                    </span>
                  ) : sheet.company_known ? (
                    <span className="appsheet-pill ok">
                      <CheckCircle2 size={12} aria-hidden="true" /> 다른 회사 이름 없음
                    </span>
                  ) : null}
                  {sheet.over_count > 0 && (
                    <span className="appsheet-pill bad">
                      <AlertTriangle size={12} aria-hidden="true" /> 글자 수 초과 {sheet.over_count}개
                    </span>
                  )}
                </div>
              )}
            </header>

            <div className="appsheet-body">
              {loading && (
                <div className="appsheet-state-box" role="status">
                  <Activity variant="panel" label="문항과 회사 이름 확인 중" live={false}/>
                </div>
              )}

              {!loading && error && (
                <div className="appsheet-notice bad" role="alert">
                  <span className="appsheet-notice-title">
                    <AlertTriangle size={14} aria-hidden="true" /> 지원서 한 장을 불러오지 못했어요
                  </span>
                  <span>{error}</span>
                  <div>
                    <button type="button" className="appsheet-btn" onClick={() => void loadSheet()}>
                      다시 불러오기
                    </button>
                  </div>
                </div>
              )}

              {!loading && !error && sheet && (
                <>
                  {!sheet.company_known && (
                    <div className="appsheet-notice warn" role="status">
                      <span className="appsheet-notice-title">
                        <Info size={14} aria-hidden="true" /> 회사 이름을 적으면 다른 회사 이름도 검사해 드려요
                      </span>
                      <span>
                        지금 회사 이름이 비어 있거나 임시 이름이에요. 기업 분석에서 실제 회사 이름을 적으면 다른 회사 이름이 섞여 있는지 자동으로 확인해요.
                      </span>
                    </div>
                  )}

                  <AiPolicyNotice sentences={sheet.ai_notice} />

                  {(sheet.interview_questions || sheet.items.some((it) => it.interview_notes)) && (
                    <details className="appsheet-notice">
                      <summary className="appsheet-notice-title" style={{ cursor: 'pointer', minHeight: 24, display: 'list-item' }}>
                        면접 준비: 예상 질문과 낸 글의 방어 메모
                      </summary>
                      <ul className="appsheet-notice-list">
                        {(sheet.interview_questions || []).map((q, i) => (
                          <li key={`q${i}`}>
                            {q.question}
                            {q.hint ? ` (답변 방향: ${q.hint})` : ''}
                          </li>
                        ))}
                        {sheet.items.flatMap((it) =>
                          (it.interview_notes || []).map((n, i) => <li key={`${it.id}-${i}`}>문항 {it.index}: {n}</li>)
                        )}
                      </ul>
                    </details>
                  )}

                  {sheet.uncovered_requirements && (
                    <div className="appsheet-notice warn" role="status">
                      <span className="appsheet-notice-title">
                        <Info size={14} aria-hidden="true" /> 근거 경험을 고른 문항이 아직 없는 공고 요건이에요
                      </span>
                      <ul className="appsheet-notice-list">
                        {sheet.uncovered_requirements.map((r, i) => (
                          <li key={i}>
                            [{r.kind}] {r.text}
                            {r.source_title ? ` (근거로 ‘${r.source_title}’이 있어요)` : ' (연결된 경험이 없어요)'}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {sheet.repeated_sources.length > 0 && (
                    <div className="appsheet-notice warn" role="status">
                      <span className="appsheet-notice-title">
                        <Info size={14} aria-hidden="true" /> 같은 경험을 두 문항 이상에 썼어요
                      </span>
                      <ul className="appsheet-notice-list">
                        {sheet.repeated_sources.map((rs) => (
                          <li key={rs.id}>
                            ‘{rs.title}’ — {rs.question_indices.map((n) => `문항 ${n}`).join(', ')}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {sheet.items.length === 0 ? (
                    <div className="appsheet-state-box">
                      <span>아직 만든 자소서 문항이 없어요. 문항을 추가한 뒤 다시 열어 주세요.</span>
                    </div>
                  ) : (
                    <ul className="appsheet-list">
                      {sheet.items.map((item) => {
                        const isLong = item.chars_with_space > 420;
                        const expanded = Boolean(expandedIds[item.id]);
                        const shownText =
                          isLong && !expanded ? Array.from(item.text).slice(0, 420).join('') + '…' : item.text;
                        const hasBad = item.has_other_company || item.over_chars > 0;
                        return (
                          <li key={item.id} className={`appsheet-card ${hasBad ? 'has-bad' : ''}`}>
                            <div className="appsheet-card-head">
                              <div className="appsheet-q-meta">
                                <span className="appsheet-q-no">문항 {item.index}</span>
                                {item.status === 'empty' ? (
                                  <span className="appsheet-pill">아직 비어 있음</span>
                                ) : item.status === 'over' ? (
                                  <span className="appsheet-pill bad">
                                    <AlertTriangle size={12} aria-hidden="true" /> {item.over_chars}{item.unit || '자'} 넘었어요
                                  </span>
                                ) : (
                                  <span className="appsheet-pill ok">
                                    <CheckCircle2 size={12} aria-hidden="true" /> 작성됨
                                  </span>
                                )}
                                <span className={`appsheet-q-chars ${item.over_chars > 0 ? 'is-over' : ''}`}>
                                  {item.unit === '바이트'
                                    ? `${(item.counted ?? 0).toLocaleString()}${item.limit_chars ? ` / ${item.limit_chars.toLocaleString()}` : ''}바이트 어림 (공백 포함 ${item.chars_with_space.toLocaleString()}자)`
                                    : item.limit_chars
                                    ? `공백 포함 ${item.chars_with_space.toLocaleString()} / ${item.limit_chars.toLocaleString()}자 (공백 제외 ${item.chars_no_space.toLocaleString()}자)`
                                    : `공백 포함 ${item.chars_with_space.toLocaleString()}자 (공백 제외 ${item.chars_no_space.toLocaleString()}자)`}
                                </span>
                              </div>

                              <div className="appsheet-q-actions">
                                <button
                                  type="button"
                                  className="appsheet-btn"
                                  disabled={item.status === 'empty'}
                                  onClick={() => void handleCopyOne(item)}
                                >
                                  {copiedId === item.id ? (
                                    <Check size={13} aria-hidden="true" />
                                  ) : (
                                    <Copy size={13} aria-hidden="true" />
                                  )}
                                  {copiedId === item.id ? '복사했어요' : '이 문항 복사'}
                                </button>
                                <button
                                  type="button"
                                  className="appsheet-btn"
                                  onClick={() => {
                                    close();
                                    onSelectQuestion(item.id);
                                  }}
                                >
                                  <ArrowUpRight size={13} aria-hidden="true" /> 이 문항 열기
                                </button>
                              </div>
                            </div>

                            <h3 className={`appsheet-q-title ${item.title_blank ? 'is-blank' : ''}`}>
                              {item.title_blank ? '문항 제목이 비어 있어요.' : item.title}
                            </h3>

                            {item.has_other_company && (
                              <div className="appsheet-notice bad" role="alert">
                                <span className="appsheet-notice-title">
                                  <AlertTriangle size={14} aria-hidden="true" /> 다른 회사 이름이 들어 있어요:{' '}
                                  {item.company_check.other.join(', ')}
                                </span>
                                <span>
                                  다른 지원서에서 옮겨 온 회사 이름이 남아 있는지 확인해 주세요. (회사 사전과 내 다른 지원할 곳 이름에서 찾았어요.)
                                </span>
                              </div>
                            )}

                            {item.has_kin_company && (
                              <div className="appsheet-notice warn" role="status">
                                <span className="appsheet-notice-title">
                                  <Info size={14} aria-hidden="true" /> 같은 그룹의 다른 회사 이름:{' '}
                                  {item.company_check.kin.join(', ')}
                                </span>
                                <span>일부러 적은 것인지만 한 번 확인해 주세요.</span>
                              </div>
                            )}

                            {item.text.trim() ? (
                              <div>
                                <p className="appsheet-q-text">{shownText}</p>
                                {isLong && (
                                  <div style={{ marginTop: 6 }}>
                                    <button
                                      type="button"
                                      className="appsheet-btn"
                                      onClick={() =>
                                        setExpandedIds((prev) => ({ ...prev, [item.id]: !prev[item.id] }))
                                      }
                                    >
                                      {expanded ? '짧게 접기' : `전체 글 보기 (${item.chars_with_space.toLocaleString()}자)`}
                                    </button>
                                  </div>
                                )}
                              </div>
                            ) : (
                              <p className="appsheet-q-empty">아직 작성된 글이 없어요.</p>
                            )}

                            {item.cited_sources.length > 0 && (
                              <div className="appsheet-sources-row">
                                <span>고른 경험:</span>
                                {item.cited_sources.map((cs) => (
                                  <span
                                    key={cs.id}
                                    className={`appsheet-pill ${cs.deleted ? 'bad' : ''}`}
                                  >
                                    {cs.deleted
                                      ? `지운 경험이에요${cs.title ? ` (${cs.title})` : ''}`
                                      : cs.title}
                                  </span>
                                ))}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
