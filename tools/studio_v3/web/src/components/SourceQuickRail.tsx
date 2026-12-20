import React, { useEffect, useMemo, useState } from 'react';
import { PanelLeftClose, Search } from 'lucide-react';
import type { SourceItem } from '../types';
import { filterAndSortSources } from '../utils/sourceSearch';
import './SourceFix4a.css';

interface Props {
  sources: SourceItem[];
  activeId: string;
  kindLabel: string;
  onSelect: (id: string) => void;
  onCollapse: () => void;
}

const RAIL_PAGE_SIZE = 50;

export const SourceQuickRail: React.FC<Props> = React.memo(({ sources, activeId, kindLabel, onSelect, onCollapse }) => {
  const [query, setQuery] = useState('');
  const [visibleLimit, setVisibleLimit] = useState(RAIL_PAGE_SIZE);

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

  const remaining = Math.max(0, visible.length - sliced.length);

  return (
    <aside className="fix4a-quick-rail" aria-label="경험 빠른 목록">
      <div className="fix4a-quick-rail-head">
        <div className="fix4a-quick-rail-top">
          <span className="fix4a-quick-rail-title">
            {kindLabel} ({sources.length})
          </span>
          <button
            type="button"
            className="fix4a-nav-btn"
            aria-label="목록 접기"
            title="왼쪽 목록 접기"
            onClick={onCollapse}
          >
            <PanelLeftClose size={13} aria-hidden="true" />
          </button>
        </div>

        <div className="fix3b-search-wrap">
          <label htmlFor="fix4a-rail-search" className="fix3b-sr-only">
            경험 빠른 찾기
          </label>
          <Search size={12} className="fix3b-search-icon" aria-hidden="true" />
          <input
            id="fix4a-rail-search"
            className="fix3b-search-input"
            value={query}
            placeholder="이름·내용 찾기"
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div className="fix4a-quick-rail-list" role="list">
        {visible.length === 0 ? (
          <div style={{ padding: '14px 8px', fontSize: 12, color: 'var(--mute)', textAlign: 'center' }}>
            찾는 경험이 없어요.
          </div>
        ) : (
          <>
            {sliced.map((s) => {
              const isAct = s.id === activeId;
              return (
                <button
                  key={s.id}
                  type="button"
                  role="listitem"
                  aria-current={isAct ? 'true' : undefined}
                  className={`fix4a-rail-item ${isAct ? 'is-active' : ''}`}
                  onClick={() => {
                    if (!isAct) onSelect(s.id);
                  }}
                >
                  <span className="fix4a-rail-item-title" title={s.title}>
                    {s.title}
                  </span>
                  <span className="fix4a-rail-item-meta">
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {s.org || '소속 미입력'}
                    </span>
                    <span
                      style={{
                        fontWeight: 700,
                        color: s.status === 'confirmed' ? 'var(--ok)' : 'var(--mute)',
                        flexShrink: 0,
                      }}
                    >
                      {s.status === 'confirmed' ? '확정됨' : '정리 중'}
                    </span>
                  </span>
                </button>
              );
            })}
            {remaining > 0 && (
              <button
                type="button"
                className="btn sm"
                style={{ width: '100%', marginTop: 4 }}
                onClick={() => setVisibleLimit((n) => n + RAIL_PAGE_SIZE)}
              >
                {remaining}개 더 보기
              </button>
            )}
          </>
        )}
      </div>
    </aside>
  );
});

SourceQuickRail.displayName = 'SourceQuickRail';
