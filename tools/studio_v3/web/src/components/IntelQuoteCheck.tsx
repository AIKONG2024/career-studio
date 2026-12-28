import React from 'react';
import { AlertTriangle } from 'lucide-react';
import type { IntelCheckReport } from '../api_intel_check';

// 요건과 내 근거로 AI 가 옮겨 적은 대목 가운데 실제 글에 없는 것(서버의 intel_check.py). 막지 않고 알리기만 한다.
export const IntelQuoteCheck: React.FC<{ report: IntelCheckReport }> = ({ report }) => {
  const unfound = report.quotes_unfound ?? [];
  if (unfound.length === 0) return null;
  return (
    <div className="num-check-box" role="status">
      <div className="num-check-bar">
        <span className="num-check-summary">
          <AlertTriangle size={14} aria-hidden="true" />
          <span>원문에서 못 찾은 대목 {unfound.length}개</span>
        </span>
      </div>
      <div className="num-check-details">
        <ul className="intel-ctx-list">
          {unfound.map((q) => (
            <li key={`${q.kind}-${q.item_index}-${q.field}`} className="intel-ctx-item">
              <div className="intel-ctx-where">
                {q.kind === 'must' ? '필수' : '우대'} · {q.text} ·{' '}
                {q.field === 'quote' ? '공고·기업 자료에서 못 찾았어요' : '내 경험 글에서 못 찾았어요'}
              </div>
              <div className="intel-ctx-sentence">“{q.quote}”</div>
            </li>
          ))}
        </ul>
        <div className="num-check-hint">
          AI가 바꿔 말했거나 지어냈을 수 있어요. 받기 전에 그 요건과 근거를 직접 확인해 주세요.
        </div>
      </div>
    </div>
  );
};
