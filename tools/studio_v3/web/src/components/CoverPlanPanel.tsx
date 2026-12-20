import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Edit3, PenLine, RotateCcw, Sparkles, Trash2, X } from 'lucide-react';
import type { SourceItem } from '../types';
import type { CompareStats, CoverPlanData, PlanAskAnswer, PlanFieldSpec, PlanSpec } from '../types_decisions';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { countUnansweredQuestions, hasAnyAnswerText } from '../utils/planQuestions';
import { registerSaveGuard } from '../utils/saveGuard';
import { NumberCheckBadge } from './NumberCheckBadge';
import { AutoGrowTextarea } from './AutoGrowTextarea';
import { PlanAskAnswersSection } from './PlanAskAnswersSection';
import { ProposalModelTag } from './ProposalModelTag';
import './CoverPlanPanel.css';

interface Props {
  outputId?: string;
  planSpec?: PlanSpec | null;
  savedPlan: CoverPlanData | null;
  pendingPlanProposal: PendingProposalItem | null;
  selectedSources: SourceItem[];
  compareStats?: CompareStats | null;
  streaming?: boolean;
  showCompareButton?: boolean;
  canUndoClear?: boolean;
  onUndoClearPlan?: () => Promise<void>;
  onOpenSource?: (sourceTitle: string, shownNumber?: string) => void;
  onRequestPlan: () => void;
  onRequestDraftFromPlan?: () => void;
  onReplanWithAnswers?: (planWithAnswers: CoverPlanData) => void;
  onRequestCompare: () => void;
  onSaveManualPlan: (plan: CoverPlanData) => Promise<void>;
  onClearPlan: () => Promise<void>;
  onDecidePlanProposal: (action: 'accept' | 'edit' | 'discard', edited?: CoverPlanData) => Promise<void>;
}

const EMPTY_PLAN: CoverPlanData = {
  claim: '',
  scene: '',
  scene_source_id: '',
  scene_source_title: '',
  link: '',
  leave_out: '',
  ask_me: '',
};

function hasPlanContent(p: CoverPlanData | null | undefined): boolean {
  if (!p) return false;
  return Boolean(
    (p.claim || '').trim() ||
      (p.scene || '').trim() ||
      (p.link || '').trim() ||
      (p.leave_out || '').trim() ||
      (p.ask_me || '').trim()
  );
}

export const CoverPlanPanel: React.FC<Props> = ({
  outputId = '',
  planSpec,
  savedPlan,
  pendingPlanProposal,
  selectedSources,
  compareStats,
  streaming = false,
  showCompareButton = false,
  canUndoClear = false,
  onUndoClearPlan,
  onOpenSource,
  onRequestPlan,
  onRequestDraftFromPlan,
  onReplanWithAnswers,
  onRequestCompare,
  onSaveManualPlan,
  onClearPlan,
  onDecidePlanProposal,
}) => {
  const [editingProposal, setEditingProposal] = useState(false);
  const [proposalDraft, setProposalDraft] = useState<CoverPlanData>(EMPTY_PLAN);
  const [manualEditing, setManualEditing] = useState(false);
  const [manualDraft, setManualDraft] = useState<CoverPlanData>(EMPTY_PLAN);
  const [busy, setBusy] = useState(false);
  const propAnswersDraftRef = useRef<PlanAskAnswer[] | null>(null);

  const fields: PlanFieldSpec[] = planSpec?.fields || [];
  const isProposalModified = Boolean(
    editingProposal &&
      pendingPlanProposal?.data &&
      JSON.stringify(proposalDraft) !== JSON.stringify({ ...EMPTY_PLAN, ...pendingPlanProposal.data })
  );
  const isManualModified = Boolean(
    manualEditing &&
      JSON.stringify(manualDraft) !== JSON.stringify({ ...EMPTY_PLAN, ...(savedPlan || {}) })
  );
  const isModifiedRef = useRef(false);
  isModifiedRef.current = isProposalModified || isManualModified;

  const cancelProposalEdit = () => {
    if (isProposalModified) {
      if (!window.confirm('고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setEditingProposal(false);
  };

  const cancelAnyEdit = () => {
    if (isModifiedRef.current) {
      if (!window.confirm('수정 중인 계획 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setEditingProposal(false);
    setManualEditing(false);
  };

  useEffect(() => {
    return registerSaveGuard('cover-plan-edit', {
      isDirty: () => false,
      hasProposalEdit: () => isModifiedRef.current,
    });
  }, []);

  useEffect(() => {
    setEditingProposal(false);
    propAnswersDraftRef.current = null;
    if (pendingPlanProposal?.data) {
      setProposalDraft({
        ...EMPTY_PLAN,
        ...pendingPlanProposal.data,
      });
    }
  }, [pendingPlanProposal?.proposal_id]);

  useEffect(() => {
    if (!editingProposal && !manualEditing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelAnyEdit();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editingProposal, manualEditing]);

  const openManualEdit = () => {
    setManualDraft({
      ...EMPTY_PLAN,
      ...(savedPlan || {}),
    });
    setManualEditing(true);
  };

  const handleProposalAction = async (action: 'accept' | 'edit' | 'discard', explicitEdited?: CoverPlanData) => {
    if (busy) return;
    setBusy(true);
    try {
      if (action === 'edit') {
        await onDecidePlanProposal('edit', explicitEdited || proposalDraft);
      } else if (
        action === 'accept' &&
        propAnswersDraftRef.current &&
        hasAnyAnswerText(propAnswersDraftRef.current) &&
        pendingPlanProposal?.data
      ) {
        await onDecidePlanProposal('edit', {
          ...EMPTY_PLAN,
          ...pendingPlanProposal.data,
          ask_answers: propAnswersDraftRef.current,
        });
      } else {
        await onDecidePlanProposal(action);
      }
      propAnswersDraftRef.current = null;
      setEditingProposal(false);
    } finally {
      setBusy(false);
    }
  };

  const handleManualSave = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await onSaveManualPlan(manualDraft);
      setManualEditing(false);
    } finally {
      setBusy(false);
    }
  };

  const renderEditFields = (
    val: CoverPlanData,
    setVal: (next: CoverPlanData) => void,
    prefix: string
  ) => (
    <div className="plan-edit-form">
      {fields.map((f) => {
        const k = f.key as keyof CoverPlanData;
        return (
          <div className="plan-field" key={f.key}>
            <label htmlFor={`${prefix}-${f.key}`}>{f.label}</label>
            {f.ask && <div className="plan-field-ask">{f.ask}</div>}
            {f.key === 'scene' && selectedSources.length > 0 && (
              <select
                className="plan-select"
                aria-label="근거로 쓸 장면의 경험"
                value={val.scene_source_id || ''}
                onChange={(e) => {
                  const sid = e.target.value;
                  const matched = selectedSources.find((s) => s.id === sid);
                  setVal({
                    ...val,
                    scene_source_id: sid,
                    scene_source_title: matched ? matched.title : '',
                  });
                }}
              >
                <option value="">고른 경험에서 장면 출처 고르기 (선택)</option>
                {selectedSources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title}
                  </option>
                ))}
              </select>
            )}
            <AutoGrowTextarea
              id={`${prefix}-${f.key}`}
              className="plan-textarea"
              minRows={3}
              maxHeight={340}
              value={String(val[k] || '')}
              onChange={(e) => setVal({ ...val, [f.key]: e.target.value })}
              placeholder={f.ask || ''}
            />
            {f.why && <div className="plan-field-why">까닭: {f.why}</div>}
          </div>
        );
      })}
    </div>
  );

  const propData: CoverPlanData | null = pendingPlanProposal?.data || null;
  const propNumbers: NumberCheckReport | null = pendingPlanProposal?.number_check ?? null;
  const planSaved = hasPlanContent(savedPlan);
  const savedUnansweredCount = planSaved ? countUnansweredQuestions(savedPlan) : 0;

  return (
    <section className="plan-panel" aria-label="쓰기 전 계획">
      <div className="plan-head">
        <div className="plan-head-left">
          <span className="plan-title">쓰기 전 계획</span>
          {planSaved && <span className="plan-source-tag">계획 저장됨</span>}
        </div>
        <div className="plan-actions">
          <button
            type="button"
            className={planSaved ? 'plan-btn' : 'plan-btn primary'}
            disabled={streaming || busy}
            onClick={onRequestPlan}
          >
            <Sparkles size={13} aria-hidden="true" /> 먼저 짜기
          </button>
          {planSaved && onRequestDraftFromPlan && (
            <button
              type="button"
              className="plan-btn primary"
              disabled={streaming || busy}
              onClick={onRequestDraftFromPlan}
            >
              <Sparkles size={13} aria-hidden="true" /> 이 계획대로 초안 쓰기
            </button>
          )}
          {planSaved && showCompareButton && (
            <button
              type="button"
              className="plan-btn"
              disabled={streaming || busy}
              onClick={onRequestCompare}
            >
              계획 방식과 지금 방식 견주기
            </button>
          )}
          <button
            type="button"
            className="plan-btn"
            disabled={streaming || busy}
            onClick={openManualEdit}
          >
            <PenLine size={13} aria-hidden="true" /> {planSaved ? '계획 고치기' : '직접 적기'}
          </button>
          {planSaved && (
            <button
              type="button"
              className="plan-btn"
              disabled={streaming || busy}
              onClick={() => {
                if (!window.confirm('저장된 쓰기 전 계획을 지울까요? 지운 직후에는 한 번 되돌릴 수 있어요.')) {
                  return;
                }
                void onClearPlan();
              }}
            >
              <Trash2 size={13} aria-hidden="true" /> 계획 지우기
            </button>
          )}
        </div>
      </div>

      {canUndoClear && !planSaved && onUndoClearPlan && (
        <div className="plan-undo-bar" role="status" aria-live="polite">
          <span>방금 저장된 계획을 지웠어요.</span>
          <button
            type="button"
            className="plan-btn"
            disabled={busy || streaming}
            onClick={async () => {
              if (busy) return;
              setBusy(true);
              try {
                await onUndoClearPlan();
              } finally {
                setBusy(false);
              }
            }}
          >
            <RotateCcw size={13} aria-hidden="true" /> 방금 지운 계획 되돌리기
          </button>
        </div>
      )}

      {planSpec?.intro && <div className="plan-intro">{planSpec.intro}</div>}
      {showCompareButton && compareStats?.summary && (
        <div className="plan-intro" style={{ fontWeight: 700, color: 'var(--ink)' }}>
          {compareStats.summary}
        </div>
      )}

      {/* AI가 짜 온 계획 초안 카드 (받기 · 고쳐서 받기 · 버리기) */}
      {pendingPlanProposal && propData && (
        <div className="plan-proposal" role="region" aria-label="AI 초안 — 쓰기 전 계획">
          <div className="plan-proposal-head">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                <span className="plan-badge">
                  <Sparkles size={12} aria-hidden="true" /> AI 초안
                </span>
                <strong style={{ fontSize: 'max(12px, 0.86rem)' }}>먼저 짠 글의 계획</strong>
                <ProposalModelTag agent={pendingPlanProposal.agent} model={pendingPlanProposal.model} />
              </div>
              <span style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                받기 전에는 저장되지 않아요. 고치고 받으시면 다음 초안이 이 계획대로 쓰여요.
              </span>
            </div>
            <div className="plan-actions">
              {!editingProposal ? (
                <>
                  <button
                    type="button"
                    className="plan-btn solid"
                    disabled={busy}
                    onClick={() => handleProposalAction('accept')}
                  >
                    <Check size={13} aria-hidden="true" /> 받기
                  </button>
                  <button
                    type="button"
                    className="plan-btn"
                    disabled={busy}
                    onClick={() => {
                      setProposalDraft({ ...EMPTY_PLAN, ...propData });
                      setEditingProposal(true);
                    }}
                  >
                    <Edit3 size={13} aria-hidden="true" /> 고쳐서 받기
                  </button>
                  <button
                    type="button"
                    className="plan-btn"
                    disabled={busy}
                    onClick={() => handleProposalAction('discard')}
                  >
                    <X size={13} aria-hidden="true" /> 버리기
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="plan-btn solid"
                    disabled={busy}
                    onClick={() => handleProposalAction('edit')}
                  >
                    <Check size={13} aria-hidden="true" /> 고친 대로 받기
                  </button>
                  <button
                    type="button"
                    className="plan-btn"
                    disabled={busy}
                    onClick={cancelProposalEdit}
                  >
                    편집 취소
                  </button>
                </>
              )}
            </div>
          </div>

          {propData.scene_source_valid === false && (
            <div className="plan-warn" role="alert">
              <AlertTriangle size={14} aria-hidden="true" />
              {propData.scene_warning || '고른 경험에 없는 장면이에요'} — 고른 경험의 장면으로 고쳐서 받거나 버려 주세요.
            </div>
          )}

          <NumberCheckBadge report={propNumbers} compact onOpenSource={onOpenSource} />

          {editingProposal ? (
            <>
              {renderEditFields(proposalDraft, setProposalDraft, 'prop-plan')}
              <div className="plan-edit-footer">
                <button
                  type="button"
                  className="plan-btn"
                  disabled={busy}
                  onClick={cancelProposalEdit}
                >
                  편집 취소
                </button>
                <button
                  type="button"
                  className="plan-btn solid"
                  disabled={busy}
                  onClick={() => handleProposalAction('edit')}
                >
                  <Check size={13} aria-hidden="true" /> 고친 대로 받기
                </button>
              </div>
            </>
          ) : (
            <div className="plan-grid">
              {fields.map((f) => {
                const v = String((propData as any)[f.key] || '').trim();
                const isAskField = f.key === 'ask_me';
                const hasAskAnswers = Boolean(isAskField && (v || hasAnyAnswerText(propData.ask_answers || [])));
                return (
                  <div className={`plan-row ${isAskField && v ? 'is-ask' : ''}`} key={f.key}>
                    <div className="plan-row-label">
                      <span>{f.label}</span>
                      {f.key === 'scene' && propData.scene_source_title && propData.scene_source_valid !== false && (
                        <span className="plan-source-tag">고른 경험: {propData.scene_source_title}</span>
                      )}
                    </div>
                    {hasAskAnswers ? (
                      <PlanAskAnswersSection
                        guardId={`prop-${pendingPlanProposal.proposal_id}`}
                        plan={propData}
                        isProposal
                        streaming={streaming}
                        busy={busy}
                        onAnswersDraftChange={(ans) => {
                          propAnswersDraftRef.current = ans;
                        }}
                        onSaveAnswersOnly={async (ans) => {
                          await handleProposalAction('edit', {
                            ...EMPTY_PLAN,
                            ...propData,
                            ask_answers: ans,
                          });
                        }}
                        onReplanWithAnswers={(planWithAnswers) => {
                          onReplanWithAnswers?.(planWithAnswers);
                        }}
                      />
                    ) : v ? (
                      <div className="plan-row-val">{v}</div>
                    ) : (
                      <div className="plan-row-empty">비어 있음</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* 사용자가 직접 적거나 고치는 편집 폼 */}
      {manualEditing && (
        <div role="region" aria-label="계획 직접 적기">
          {renderEditFields(manualDraft, setManualDraft, 'manual-plan')}
          <div className="plan-edit-footer" style={{ marginTop: 8 }}>
            <button
              type="button"
              className="plan-btn"
              disabled={busy}
              onClick={() => setManualEditing(false)}
            >
              취소
            </button>
            <button
              type="button"
              className="plan-btn solid"
              disabled={busy}
              onClick={handleManualSave}
            >
              <Check size={13} aria-hidden="true" /> 계획 저장
            </button>
          </div>
        </div>
      )}

      {/* 이미 받아 둔 계획 보기 */}
      {!manualEditing && planSaved && savedPlan && (
        <div className="plan-grid" aria-label="저장된 글의 계획">
          {fields.map((f) => {
            const v = String((savedPlan as any)[f.key] || '').trim();
            const isAskField = f.key === 'ask_me';
            const hasSavedAnswers = Boolean(isAskField && hasAnyAnswerText(savedPlan.ask_answers || []));
            if (!v && isAskField && !hasSavedAnswers) return null;
            return (
              <div className={`plan-row ${isAskField && savedUnansweredCount > 0 ? 'is-ask' : ''}`} key={f.key}>
                <div className="plan-row-label">
                  <span>{f.label}</span>
                  {f.key === 'scene' && savedPlan.scene_source_title && (
                    <span className="plan-source-tag">경험: {savedPlan.scene_source_title}</span>
                  )}
                </div>
                {isAskField && (v || hasSavedAnswers) ? (
                  <PlanAskAnswersSection
                    guardId={`saved-${outputId || 'cover'}`}
                    plan={savedPlan}
                    streaming={streaming}
                    busy={busy}
                    onSaveAnswersOnly={async (ans) => {
                      await onSaveManualPlan({
                        ...savedPlan,
                        ask_answers: ans,
                      });
                    }}
                    onReplanWithAnswers={(planWithAnswers) => {
                      onReplanWithAnswers?.(planWithAnswers);
                    }}
                  />
                ) : v ? (
                  <div className="plan-row-val">{v}</div>
                ) : (
                  <div className="plan-row-empty">아직 적지 않았어요</div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
