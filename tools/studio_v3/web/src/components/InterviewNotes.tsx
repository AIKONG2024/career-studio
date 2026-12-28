import React from 'react';

/** 초안을 받을 때 함께 온 면접 준비 메모. 글을 고치면 낡을 수 있다고 적는다. */
export const InterviewNotes: React.FC<{ notes?: unknown }> = ({ notes }) => {
  if (!Array.isArray(notes) || notes.length === 0) return null;
  return (
    <details className="watchout-box interview-notes">
      <summary>면접 준비 메모 {notes.length}개</summary>
      <p>처음 초안에 붙은 메모예요. 제출할 글에는 들어가지 않아요.</p>
      <ul>
        {notes.map((n, i) => (
          <li key={i}>{String(n)}</li>
        ))}
      </ul>
    </details>
  );
};
