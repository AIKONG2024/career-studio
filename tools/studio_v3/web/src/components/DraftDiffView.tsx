import React, { useState } from 'react';
import { diffSentences } from '../utils/sentenceDiff';
import './DraftDiffView.css';

interface Props {
  current: string; // 지금 글
  proposed: string; // AI 초안
  children: React.ReactNode; // 처음에 보이는 읽기 좋은 초안
}

// AI 초안에서 바뀐 문장을 눌러 본다(C-03). 색뿐 아니라 줄 긋기·밑줄과 '새 문장'·'뺀 문장' 글자로 알린다.
export const DraftDiffView: React.FC<Props> = ({ current, proposed, children }) => {
  const [show, setShow] = useState(false);
  const parts = React.useMemo(() => current.trim() ? diffSentences(current, proposed) : [], [current, proposed]);
  if (!current.trim()) return <>{children}</>;
  const added = parts.filter((p) => p.type === 'add').length;
  const removed = parts.filter((p) => p.type === 'del').length;
  if (!added && !removed) return <>{children}</>;
  return (
    <>
      <div className="draft-diff-bar">
        <button type="button" className="btn sm" aria-pressed={show} onClick={() => setShow((v) => !v)}>
          {show ? '초안만 보기' : '바뀐 곳 보기'}
        </button>
        <span>{parts[0]?.grouped ? '긴 글은 바뀐 범위를 묶어서 보여 드려요.' : `새 문장 ${added}개 · 뺀 문장 ${removed}개`}</span>
      </div>
      <div hidden={show}>{children}</div>
      {show && (
        <div className="draft-diff" data-testid="draft-diff">
          {parts.map((p, i) => {
            const text = p.text.trimEnd();
            const gap = p.text.slice(text.length);
            return (
              <React.Fragment key={i}>
                {p.type === 'same' ? (
                  text
                ) : p.type === 'add' ? (
                  <ins>
                    <span className="draft-diff-tag">{p.grouped ? '새 글' : '새 문장'}</span>
                    {text}
                  </ins>
                ) : (
                  <del>
                    <span className="draft-diff-tag">{p.grouped ? '이전 글' : '뺀 문장'}</span>
                    {text}
                  </del>
                )}
                {p.type === 'del' ? ' ' : gap || ' '}
              </React.Fragment>
            );
          })}
        </div>
      )}
    </>
  );
};
