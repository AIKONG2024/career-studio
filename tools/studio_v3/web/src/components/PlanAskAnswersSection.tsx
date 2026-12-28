import { Activity } from './motion/Activity';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Check, HelpCircle, Sparkles } from 'lucide-react';
import type { CoverPlanData, PlanAskAnswer } from '../types_decisions';
import { activeQuestion, buildAnswerRows, hasAnyAnswerText, questionLabel, serializeAnswers } from '../utils/planQuestions';
import { registerSaveGuard } from '../utils/saveGuard';
import { AutoGrowTextarea } from './AutoGrowTextarea';
import './PlanAskAnswersSection.css';

interface Props {
  guardId: string;
  plan: CoverPlanData;
  isProposal?: boolean;
  streaming?: boolean;
  busy?: boolean;
  onAnswersDraftChange?: (answers: PlanAskAnswer[] | null) => void;
  onSaveAnswersOnly?: (answers: PlanAskAnswer[]) => Promise<void>;
  onReplanWithAnswers: (planWithAnswers: CoverPlanData) => void;
}

export const PlanAskAnswersSection: React.FC<Props> = ({
  guardId,
  plan,
  isProposal = false,
  streaming = false,
  busy = false,
  onAnswersDraftChange,
  onSaveAnswersOnly,
  onReplanWithAnswers,
}) => {
  const initialRows = useMemo(
    () => buildAnswerRows(plan.ask_me, plan.ask_answers),
    [plan.ask_me, JSON.stringify(plan.ask_answers || [])]
  );

  const [rows, setRows] = useState<PlanAskAnswer[]>(initialRows);
  const [saving, setSaving] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  // 계획 원문이나 저장된 답이 바뀌면 입력 목록을 동기화한다
  const syncKey = `${guardId}|${plan.ask_me || ''}|${JSON.stringify(plan.ask_answers || [])}`;
  const prevSyncKeyRef = useRef(syncKey);
  useEffect(() => {
    if (prevSyncKeyRef.current !== syncKey) {
      prevSyncKeyRef.current = syncKey;
      setRows(initialRows);
      setExpanded(false);
      setErrorMsg('');
    }
  }, [syncKey, initialRows]);

  const isDirty = useMemo(() => {
    const a = serializeAnswers(rows);
    const b = serializeAnswers(initialRows);
    return JSON.stringify(a) !== JSON.stringify(b);
  }, [rows, initialRows]);

  const isDirtyRef = useRef(false);
  isDirtyRef.current = isDirty;

  useEffect(() => {
    return registerSaveGuard(`plan-ask-answers:${guardId}`, {
      isDirty: () => false,
      hasProposalEdit: () => isDirtyRef.current,
    });
  }, [guardId]);

  const saveLock = useRef(false);
  if (rows.length === 0) return null;

  // 입력 도중에는 답을 접거나 순서를 바꾸지 않는다. 재저장한 뒤에만 묶는다.
  const savedCount = initialRows.filter(row => row.answer.trim()).length;
  // 답 없이 구성을 받았으면 선택한 건너뛰기를 존중한다. 원할 때 다시 펼쳐 보탤 수 있다.
  const current = isProposal ? activeQuestion(initialRows) : -1;
  const historyCount = initialRows.length - (current === -1 ? 0 : 1);
  const hasAnswer = hasAnyAnswerText(rows);
  const canSubmit = isDirty && hasAnswer;
  const disabled = streaming || busy || saving;

  const updateRow = (idx: number, nextAns: string) => {
    setErrorMsg('');
    const next = rows.map((r, i) => (i === idx ? { ...r, answer: nextAns } : r));
    setRows(next);
    const entered = serializeAnswers(next);
    onAnswersDraftChange?.(JSON.stringify(entered) === JSON.stringify(serializeAnswers(initialRows)) ? null : entered);
  };

  const handleSaveOnly = async () => {
    if (!onSaveAnswersOnly || disabled || saveLock.current) return;
    saveLock.current = true;
    setSaving(true);
    setErrorMsg('');
    try {
      await onSaveAnswersOnly(serializeAnswers(rows));
    } catch (e: any) {
      setErrorMsg(e?.message || '답을 저장하지 못했어요. 다시 시도해 주세요.');
    } finally {
      saveLock.current = false;
      setSaving(false);
    }
  };

  const handleReplan = () => {
    if (disabled || !canSubmit) return;
    setErrorMsg('');
    onReplanWithAnswers({
      ...plan,
      ask_answers: serializeAnswers(rows),
    });
  };

  const renderAnswer = (row: PlanAskAnswer, idx: number) => {
    const inputId = `${guardId}-ask-answer-${idx}`;
    return (
      <div className="ask-ans-item" key={inputId}>
        <label htmlFor={inputId} className="ask-ans-q">{questionLabel(row.question) || '추가로 적은 답'}</label>
        <AutoGrowTextarea
          id={inputId}
          className="ask-ans-input"
          minRows={2}
          maxHeight={240}
          disabled={disabled}
          value={row.answer}
          onChange={(e) => updateRow(idx, e.target.value)}
          placeholder="직접 겪은 일이나 생각을 적어 주세요."
        />
      </div>
    );
  };

  return (
    <div className="ask-ans-box" role="region" aria-label="구성에 담을 내 답">
      {historyCount > 0 && (
        <details className="ask-ans-saved" open={expanded} onToggle={e => setExpanded(e.currentTarget.open)}>
          <summary>{savedCount > 0 && `적어 둔 답 ${savedCount}개`}{historyCount > savedCount
            ? (savedCount ? ' · 이전 질문 보기' : isProposal ? '이전 질문 보기' : '건너뛴 질문에 답하기 · 선택') : ' 보기'}</summary>
          {expanded && <div className="ask-ans-list">
            {rows.map((row, idx) => idx !== current ? renderAnswer(row, idx) : null)}
          </div>}
        </details>
      )}
      {current >= 0 && rows[current] && <>
        <div className="ask-ans-head">
          <span className="ask-ans-status"><HelpCircle size={14} aria-hidden="true" /> 한 번만 확인할게요</span>
          <span className="ask-ans-hint">선택 사항</span>
        </div>
        <div className="ask-ans-list">
          {renderAnswer(rows[current], current)}
        </div>
      </>}
      {(current >= 0 || expanded || isDirty) && <span className="ask-ans-hint">
        {hasAnswer && (current === -1 || canSubmit)
          ? '적은 답을 반영해 추가 질문 없이 초안을 쓸 수 있어요.'
          : '비워 두어도 초안을 쓸 수 있어요. 모르는 내용은 지어내지 않아요.'}
      </span>}
      {errorMsg && <div className="ask-ans-err" role="alert">
        <AlertCircle size={14} aria-hidden="true" /> {errorMsg}
      </div>}
      {isDirty && <div className="ask-ans-actions">
        <span className="ask-ans-dirty">저장 전</span>
        {!isProposal && onSaveAnswersOnly && <button type="button" className="ask-ans-btn"
          disabled={disabled} onClick={handleSaveOnly} aria-busy={saving}>
          {saving ? <Activity variant="button" label="답 저장 중" /> : <><Check size={13} aria-hidden="true" /> 답 저장</>}
        </button>}
        {canSubmit && <button type="button" className="ask-ans-btn" disabled={disabled} onClick={handleReplan}>
          <Sparkles size={13} aria-hidden="true" /> 답으로 구성만 다시 짜기
        </button>}
      </div>}
    </div>
  );
};
