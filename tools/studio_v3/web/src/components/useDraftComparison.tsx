import { useEffect, useMemo, useState } from 'react';
import { comparePhrases } from '../utils/sentenceDiff';
import './CompareDraftsCard.css';

// 두 안의 작성 경로나 평가를 노출하지 않고, 사용자가 읽는 글에서 달라진 어절만 보인다.
export function useDraftComparison(
  id: string | undefined,
  a = '',
  b = '',
  editing = false,
  requestVariants?: () => void,
  busy = false,
) {
  const diff = useMemo(() => comparePhrases(a, b), [a, b]);
  const [highlight, setHighlight] = useState(false);
  useEffect(() => setHighlight(false), [id]);
  const controls = !editing && a && b && (diff.similar || diff.highlight) ? (
    <div className="cmp-differences">
      {diff.similar && (
        <p>
          {diff.same ? '두 초안의 문장이 같아요.' : '두 초안에 같은 표현이 많아요.'}
          {requestVariants
            ? ' 겪은 일로 시작한 글과 판단한 이유로 시작한 글을 새로 받아 볼 수 있어요.'
            : ' 어느 쪽이든 마음에 드는 부분을 살려 직접 고쳐 받을 수 있어요.'}
        </p>
      )}
      {diff.highlight && (
        <button type="button" className="cmp-btn" aria-pressed={highlight} onClick={() => setHighlight(old => !old)}>
          {highlight ? '강조 끄기' : '다른 표현 표시'}
        </button>
      )}
      {diff.similar && requestVariants && (
        <button type="button" className="cmp-btn" disabled={busy} onClick={requestVariants}>
          전개를 바꿔 두 글 요청하기
        </button>
      )}
    </div>
  ) : null;

  function body(side: 'a' | 'b') {
    if (editing || !highlight || !diff.highlight) return side === 'a' ? a : b;
    return diff.sides[side].map((part, index) =>
      part.changed ? <mark className="cmp-changed" key={index}>{part.text}</mark> : part.text,
    );
  }
  return { controls, body };
}
