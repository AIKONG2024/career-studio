import React from 'react';
import { ShieldAlert } from 'lucide-react';

/** 공고에 AI 사용을 제한하는 문장이 있으면 그대로 보여 준다. 막지 않는다. */
export const AiPolicyNotice: React.FC<{ sentences?: string[] | null }> = ({ sentences }) => {
  if (!sentences || sentences.length === 0) return null;
  return (
    <div className="watchout-box" role="note" style={{ marginBottom: 10 }}>
      <div className="watchout-title">
        <ShieldAlert size={14} aria-hidden="true" /> 이 공고에는 AI 사용에 관한 문장이 있어요. 내기 전에 확인해 주세요.
      </div>
      <ul>
        {sentences.map((s, i) => (
          <li key={i}>“{s}”</li>
        ))}
      </ul>
    </div>
  );
};
