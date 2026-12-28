import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { checkPostedLimits, countUnit, type CoverCountRule } from '../utils/charCount';

interface Props {
  content: { limit_unread?: boolean } | null | undefined;
  limit: number;
  question?: string;
  countRule?: CoverCountRule;
  onApply?: (rule: CoverCountRule, limit: number) => void;
  onUndo?: () => void;
  disabled?: boolean;
}

export const CoverLimitNotice: React.FC<Props> = ({
  content, limit, question = '', countRule = '공백 포함', onApply, onUndo, disabled,
}) => {
  const { maximum, minimum, rule, review, suggest } = checkPostedLimits(question, limit, countRule);
  const size = maximum ? '최대 ' + maximum : '최소 ' + minimum;
  const label = size + countUnit(rule) + (rule === '바이트' ? '' : ' · ' + rule);
  if (onUndo && !suggest && !review) return (
    <div className="fc-posted" role="status">
      <span>문항에서 {label} 조건을 적용했어요.</span>
      <button type="button" disabled={disabled} onClick={onUndo}>되돌리기</button>
    </div>
  );
  if (suggest && onApply) return (
    <div className="fc-posted">
      <span>문항에 적힌 조건과 달라요.</span>
      <button type="button" disabled={disabled} onClick={() => onApply(rule, maximum)}>{label} 적용</button>
    </div>
  );
  if (!review && !suggest && (!content?.limit_unread || limit > 0 || minimum > 0)) return null;
  return (
    <div className="fc-posted" role="status">
      <AlertTriangle size={14} aria-hidden="true" />
      <span>공고에서 이 문항의 분량과 세는 기준을 확인해 주세요. 상한이 없으면 비워 두세요.</span>
    </div>
  );
};
