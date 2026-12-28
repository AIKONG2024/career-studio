import React from 'react';

const YEAR_MS = 365 * 24 * 3600 * 1000;

/** 모은 자료의 글 날짜 · 받은 날. 글 날짜가 1년을 넘었으면 표시한다. 모르는 날짜는 적지 않는다. */
export const SourceDates: React.FC<{ published?: string; received?: string }> = ({ published, received }) => {
  if (!published && !received) return null;
  const old = Boolean(published) && Date.now() - new Date(published as string).getTime() > YEAR_MS;
  return (
    <span style={{ color: 'var(--soft)', fontSize: 12, display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
      {published && <span>글 날짜 {published}</span>}
      {old && <span className="pill pill-warn">1년 넘음</span>}
      {received && <span>받은 날 {received}</span>}
    </span>
  );
};
