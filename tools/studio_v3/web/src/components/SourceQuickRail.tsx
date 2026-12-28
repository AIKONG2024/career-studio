import React, { useEffect, useMemo, useRef, useState } from 'react';
import type { SourceItem } from '../types';
import { firstLine } from '../utils/experienceDesk';
import { filterAndSortSources } from '../utils/sourceSearch';
import { SourceSearchBar } from './SourceSearchBar';
import { KindMark } from './SourceCardItem';
import { Activity } from './motion/Activity';

interface Props {
  sources: SourceItem[];
  activeId: string;
  kindLabel: string;
  openingId?: string | null;
  runningSourceIds?: ReadonlySet<string>;
  onSelect: (id: string) => void;
  onCollapse: () => void;
}

const RAIL_PAGE_SIZE = 50;

/** 쓰던 화면을 떠나지 않고 다른 기록으로 옮겨 가는 목록. 부를 때만 위에 겹쳐 열린다. */
export const SourceQuickRail: React.FC<Props> = React.memo(({ sources, activeId, kindLabel, openingId, runningSourceIds, onSelect, onCollapse }) => {
  const [query, setQuery] = useState('');
  const [visibleLimit, setVisibleLimit] = useState(RAIL_PAGE_SIZE);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    setVisibleLimit(RAIL_PAGE_SIZE);
  }, [query, kindLabel]);

  const visible = useMemo(() => {
    if (!query.trim()) return sources;
    return filterAndSortSources(sources, query, 'updated');
  }, [sources, query]);

  const sliced = useMemo(() => {
    if (visible.length <= visibleLimit) return visible;
    const head = visible.slice(0, visibleLimit);
    if (!activeId || head.some((s) => s.id === activeId)) return head;
    const activeItem = visible.find((s) => s.id === activeId);
    return activeItem ? [activeItem, ...head] : head;
  }, [visible, visibleLimit, activeId]);

  const remaining = Math.max(0, visible.length - visibleLimit);

  return (
    <div id="xp-switcher" className="xp-switcher" role="region" aria-label={`다른 기록 열기: ${kindLabel}`}>
      <SourceSearchBar
        id="fix4a-rail-search"
        className="xp-search"
        label="다른 기록 찾기"
        placeholder="다른 기록 찾기"
        iconSize={17}
        value={query}
        onChange={setQuery}
        inputRef={inputRef}
      />
      {visible.length === 0 ? (
        <p className="xp-switcher-none">찾는 기록이 없어요.</p>
      ) : (
        <ul>
          {sliced.map((s) => {
            const isOpening = openingId === s.id;
            const isRunning = Boolean(runningSourceIds?.has(s.id));
            return (
              <li key={s.id}>
                <button
                  type="button"
                  aria-current={s.id === activeId ? 'true' : undefined}
                  aria-busy={isOpening || undefined}
                  onClick={() => {
                    onCollapse();
                    if (s.id !== activeId) onSelect(s.id);
                  }}
                >
                  <KindMark kind={s.kind} size={17} />
                  <span className="xp-text">
                    <span className="xp-title">{s.title || '제목 없는 기록'}</span>
                    <span className="xp-line">
                      {isOpening ? (
                        <Activity label="여는 중" live={false} />
                      ) : isRunning ? (
                        <Activity label="AI 답하는 중" live={false} />
                      ) : (
                        s.org || firstLine(s)
                      )}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {remaining > 0 && (
        <button type="button" className="xp-quiet" onClick={() => setVisibleLimit((n) => n + RAIL_PAGE_SIZE)}>
          {remaining}개 더 보기
        </button>
      )}
    </div>
  );
});

SourceQuickRail.displayName = 'SourceQuickRail';
