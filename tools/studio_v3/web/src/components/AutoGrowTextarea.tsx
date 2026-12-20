import React, { useEffect, useRef } from 'react';

interface Props extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  minRows?: number;
  maxHeight?: number;
}

/**
 * 글이 늘어나면 함께 높이가 늘어나는 입력칸.
 * 최소 minRows 줄을 보장하고 maxHeight 를 넘으면 내부 스크롤로 전환한다.
 */
export const AutoGrowTextarea: React.FC<Props> = ({
  minRows = 3,
  maxHeight = 360,
  value,
  onChange,
  style,
  ...rest
}) => {
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const cs = window.getComputedStyle(el);
    const lineHeight = parseFloat(cs.lineHeight) || 21;
    const padTop = parseFloat(cs.paddingTop) || 0;
    const padBot = parseFloat(cs.paddingBottom) || 0;
    const borderTop = parseFloat(cs.borderTopWidth) || 0;
    const borderBot = parseFloat(cs.borderBottomWidth) || 0;
    const minPx = Math.ceil(lineHeight * minRows + padTop + padBot + borderTop + borderBot);

    el.style.height = 'auto';
    const nextHeight = Math.min(maxHeight, Math.max(minPx, el.scrollHeight + borderTop + borderBot));
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight + borderTop + borderBot > maxHeight ? 'auto' : 'hidden';
  }, [value, minRows, maxHeight]);

  return (
    <textarea
      ref={ref}
      rows={minRows}
      value={value}
      onChange={onChange}
      style={{
        resize: 'vertical',
        ...style,
      }}
      {...rest}
    />
  );
};
