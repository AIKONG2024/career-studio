import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Check, HelpCircle, Sparkles } from 'lucide-react';
import type { CoverPlanData, PlanAskAnswer } from '../types_decisions';
import { buildAnswerRows, hasAnyAnswerText, serializeAnswers } from '../utils/planQuestions';
import { registerSaveGuard } from '../utils/saveGuard';
import { AutoGrowTextarea } from './AutoGrowTextarea';
import './PlanAskAnswersSection.css';

interface Props {
  guardId: string;
  plan: CoverPlanData;
  isProposal?: boolean;
  streaming?: boolean;
  busy?: boolean;
  onAnswersDraftChange?: (answers: PlanAskAnswer[]) => void;
  onSaveAnswersOnly: (answers: PlanAskAnswer[]) => Promise<void>;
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
  const [errorMsg, setErrorMsg] = useState('');

  // 계획 원문이나 저장된 답이 바뀌면 입력 목록을 동기화한다
  const syncKey = `${guardId}|${plan.ask_me || ''}|${JSON.stringify(plan.ask_answers || [])}`;
  const prevSyncKeyRef = useRef(syncKey);
  useEffect(() => {
    if (prevSyncKeyRef.current !== syncKey) {
      prevSyncKeyRef.current = syncKey;
      setRows(initialRows);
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

  if (rows.length === 0) return null;

  const answeredCount = rows.filter((r) => Boolean(r.answer.trim())).length;
  const unansweredCount = rows.length - answeredCount;
  const canSubmit = hasAnyAnswerText(rows);
  const disabled = streaming || busy || saving;

  const updateRow = (idx: number, nextAns: string) => {
    setErrorMsg('');
    setRows((prev) => {
      const next = prev.map((r, i) => (i === idx ? { ...r, answer: nextAns } : r));
      onAnswersDraftChange?.(serializeAnswers(next));
      return next;
    });
  };

  const handleSaveOnly = async () => {
    if (disabled) return;
    setSaving(true);
    setErrorMsg('');
    try {
      await onSaveAnswersOnly(serializeAnswers(rows));
    } catch (e: any) {
      setErrorMsg(e?.message || '답을 저장하지 못했어요. 다시 시도해 주세요.');
    } finally {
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

  return (
    <div className="ask-ans-box" role="region" aria-label="나에게 물어볼 것에 답하기">
      <div className="ask-ans-head">
        <span className="ask-ans-status">
          <HelpCircle size={14} aria-hidden="true" />
          {unansweredCount === 0
            ? `물음 ${rows.length}개에 모두 답했어요`
            : answeredCount > 0
            ? `물음 ${rows.length}개 가운데 ${answeredCount}개 답함 · 남은 물음 ${unansweredCount}개`
            : `답하지 않은 물음 ${unansweredCount}개 — 답하지 않은 부분은 빼고 써요`}
        </span>
        {isDirty && <span className="ask-ans-dirty">아직 저장 전이에요</span>}
      </div>

      <div className="ask-ans-list">
        {rows.map((row, idx) => {
          const inputId = `${guardId}-ask-answer-${idx}`;
          const isFilled = Boolean(row.answer.trim());
          return (
            <div className="ask-ans-item" key={`${idx}-${row.question.slice(0, 24)}`}>
              <label htmlFor={inputId} className="ask-ans-q">
                {rows.length > 1 && <span className="ask-ans-num">물음 {idx + 1}.</span>}
                <span>{row.question}</span>
                {isFilled && <span className="ask-ans-done-tag">답함</span>}
              </label>
              <AutoGrowTextarea
                id={inputId}
                className="ask-ans-input"
                minRows={2}
                maxHeight={240}
                disabled={disabled}
                value={row.answer}
                onChange={(e) => updateRow(idx, e.target.value)}
                placeholder="알고 있는 사실이나 생각을 적어 주세요. 비워 두면 그 부분은 쓰지 않아요."
              />
            </div>
          );
        })}
      </div>

      {errorMsg && (
        <div className="ask-ans-err" role="alert">
          <AlertCircle size={14} aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      <div className="ask-ans-actions">
        <button
          type="button"
          className="ask-ans-btn primary"
          disabled={disabled || !canSubmit}
          onClick={handleReplan}
        >
          <Sparkles size={13} aria-hidden="true" />
          {streaming ? '계획 다시 짜는 중…' : '답을 넣어 계획 다시 짜기'}
        </button>
        <button
          type="button"
          className="ask-ans-btn"
          disabled={disabled || (!isDirty && !isProposal && !canSubmit)}
          onClick={handleSaveOnly}
        >
          <Check size={13} aria-hidden="true" />
          {saving ? '저장하는 중…' : '답만 적어 두기'}
        </button>
        <span className="ask-ans-hint">
          {isProposal
            ? "'답을 넣어 계획 다시 짜기'는 새 계획 카드로 오고, '답만 적어 두기'는 이 계획을 받으며 답을 함께 저장해요."
            : '적어 둔 답은 초안을 쓸 때 내 기록과 같은 무게의 사실로 반영돼요.'}
        </span>
      </div>
    </div>
  );
};
