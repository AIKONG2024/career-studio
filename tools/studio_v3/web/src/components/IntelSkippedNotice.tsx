import React from 'react';

/** 기업 자료를 모을 때 읽지 않았거나 받지 못한 것을 알린다(뺀 주소 수, OpenDART 의 까닭). */
export const IntelSkippedNotice: React.FC<{ count?: number; note?: string; pdfs?: { reason: string }[] }> = ({ count, note, pdfs }) => (
  <>
    {[
      count ? `안전 검사에서 주소 ${count}개를 빼고 읽지 않았어요. 이 컴퓨터나 내부망을 가리키는 주소는 읽지 않아요.` : '',
      note || '',
      // 같은 까닭은 한 줄로 묶어요
      ...Array.from(new Set((pdfs || []).map((p) => p.reason)),
        (why) => `PDF ${(pdfs || []).filter((p) => p.reason === why).length}건을 뺐어요. ${why}`),
    ].filter(Boolean).map((line) => (
      <p key={line} role="status" style={{ margin: 0, padding: '8px 16px', borderTop: '1px solid var(--rule)', fontSize: 13, color: 'var(--ink)' }}>
        {line}
      </p>
    ))}
  </>
);
