// 글의 유형과 쓰기 전 계획을 한 줄로 접어 두고, 소제목을 켜고 끄는 자리예요. 본문을 쓰는 칸이 화면 위쪽에서 시작하게 해요.
// 접어도 안의 화면은 지우지 않고 감추기만 해요(적던 계획과 저장 지킴이가 남아야 해요).
import React, { useEffect, useState } from 'react';
import { Check, ChevronDown, ChevronRight, Sparkles } from 'lucide-react';

interface Props {
  outputId: string;
  typeLabel: string;
  hasPlan: boolean;
  hasExample?: boolean;
  ready: boolean;
  needsPlanReview: boolean;
  /** 받기를 기다리는 계획 초안이 있으면 접지 않아요 */
  forceOpen: boolean;
  disabled: boolean;
  onRequestPlan: () => void;
  onRequestDraft: () => void;
  /** 이 문항의 AI 초안에 소제목을 붙일지 */
  subtitle: boolean;
  onToggleSubtitle: () => void;
  children: React.ReactNode;
}

export const CoverSetupLine: React.FC<Props> = ({
  outputId,
  typeLabel,
  hasPlan,
  hasExample,
  ready,
  needsPlanReview,
  forceOpen,
  disabled,
  onRequestPlan,
  onRequestDraft,
  subtitle,
  onToggleSubtitle,
  children,
}) => {
  const [userOpen, setUserOpen] = useState(false);
  useEffect(() => {
    setUserOpen(false);
  }, [outputId]);
  // 초안이 와서 펼쳐진 뒤 받거나 버려도 펼친 채로 둬요(받은 계획을 바로 확인할 수 있게)
  useEffect(() => {
    if (forceOpen) setUserOpen(true);
  }, [forceOpen]);
  const open = userOpen || forceOpen;

  return (
    <div className="cover-setup" data-inline={hasExample && !open && !needsPlanReview}>
      <div className="cover-setup-line">
        <button
          type="button"
          className="cover-setup-toggle"
          aria-expanded={open}
          disabled={forceOpen}
          onClick={() => setUserOpen((v) => !v)}
        >
          {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
          <span className="cover-setup-text">
            {needsPlanReview ? '이전 계획 확인' : hasPlan ? '내 계획' : '작성 계획'}
          </span>
        </button>
        {!open && ready && ((!hasPlan && !hasExample) || needsPlanReview) && (
          <button type="button" className={needsPlanReview ? 'plan-btn primary' : 'plan-btn'} disabled={disabled} onClick={onRequestPlan}>
            <Sparkles size={13} aria-hidden="true" /> {needsPlanReview ? '계획 다시 짜기' : '계획 짜기'}
          </button>
        )}
        {!open && hasPlan && !hasExample && !needsPlanReview && (
          <button type="button" className="plan-btn primary" disabled={disabled} onClick={onRequestDraft}>
            <Sparkles size={13} aria-hidden="true" /> 이 계획대로 초안 쓰기
          </button>
        )}
      </div>
      <div className="cover-setup-body" hidden={!open}>
        <div className="fc-plan-preferences">
          <span>{typeLabel === '아직 안 고름' ? '글의 유형은 선택 사항이에요' : typeLabel}</span>
          <button
            type="button"
            className={`plan-btn cover-subtitle-toggle${subtitle ? ' on' : ''}`}
            disabled={disabled}
            aria-pressed={subtitle}
            title={subtitle ? '다음 AI 초안의 첫 줄에 [소제목]을 붙여요. 지금 글은 바뀌지 않아요.' : '다음 AI 초안에 소제목을 붙이지 않아요. 지금 글은 바뀌지 않아요.'}
            onClick={onToggleSubtitle}
          >
            {subtitle && <Check size={13} aria-hidden="true" />} 소제목 {subtitle ? '켬' : '끔'}
          </button>
        </div>
        {children}
      </div>
    </div>
  );
};
