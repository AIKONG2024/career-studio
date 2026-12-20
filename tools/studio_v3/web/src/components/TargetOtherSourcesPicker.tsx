import React, { useDeferredValue, useEffect, useMemo, useState } from 'react';
import { CheckSquare, ChevronDown, ChevronRight, Square } from 'lucide-react';
import type { SourceItem, SourceStatus } from '../types';
import { filterAndSortSources } from '../utils/sourceSearch';
import { SourceSearchBar } from './SourceSearchBar';
import './Fix3bControls.css';
import './TargetOtherSourcesPicker.css';

const VISIBLE_STEP = 36;
const STATUS_OPTIONS: { value: 'all' | SourceStatus; label: string }[] = [
  { value: 'all', label: '전체' },
  { value: 'confirmed', label: '확정됨' },
  { value: 'draft', label: '정리 중' },
];

const BLOCK_LABELS: Record<string, string> = {
  summary: '한 줄 핵심',
  context: '배경 · 문제',
  decision: '핵심 선택과 이유',
  action: '내가 직접 한 행동',
  result_qual: '바뀐 모습',
  result_metric: '바뀐 모습 (숫자)',
  insight: '배운 점 · 직무 연결',
  topic: '주제',
  stance: '핵심 관점',
  story: '근거 경험',
  future: '현업 적용 방향',
  raw_text: '가져온 원문 · 내 말',
};

interface Props {
  sources: SourceItem[];
  citedIds: string[];
  onToggle: (id: string) => void;
}

export const TargetOtherSourcesPicker: React.FC<Props> = React.memo(({ sources, citedIds, onToggle }) => {
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const [status, setStatus] = useState<'all' | SourceStatus>('all');
  const [visibleCount, setVisibleCount] = useState(VISIBLE_STEP);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const citedSet = useMemo(() => new Set(citedIds), [citedIds]);

  const matched = useMemo(() => {
    const filtered = status === 'all' ? sources : sources.filter((s) => s.status === status);
    return filterAndSortSources(filtered, deferredQuery, 'updated').sort(
      (a, b) => Number(b.status === 'confirmed') - Number(a.status === 'confirmed')
    );
  }, [sources, deferredQuery, status]);

  useEffect(() => {
    setVisibleCount(VISIBLE_STEP);
  }, [deferredQuery, status]);

  const visibleItems = useMemo(() => matched.slice(0, visibleCount), [matched, visibleCount]);
  const remaining = Math.max(0, matched.length - visibleItems.length);
  const trimmed = query.trim();

  return (
    <div id="cover-other-sources" className="cover-other-sources">
      <div className="cover-other-search">
        <SourceSearchBar
          id="cover-other-source-search"
          label="다른 내 경험 찾기"
          value={query}
          onChange={setQuery}
          placeholder="제목 · 소속 · 원문으로 찾기"
        />
        <div className="cover-other-status-controls" role="group" aria-label="경험 상태">
          {STATUS_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              className={`btn sm${status === option.value ? ' solid' : ''}`}
              aria-pressed={status === option.value}
              onClick={() => setStatus(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      <div className="fix3b-status-line" aria-live="polite">
        {matched.length}개 · 전체 {sources.length}개
        {status === 'all' && ' · 확정된 경험 먼저'}
      </div>

      {matched.length === 0 ? (
        <div className="fix3b-empty-box">
          <span>조건에 맞는 다른 경험이 없어요.</span>
          {(trimmed || status !== 'all') && (
            <button type="button" className="btn sm fix3b-focusable" onClick={() => { setQuery(''); setStatus('all'); }}>
              모두 보기
            </button>
          )}
        </div>
      ) : (
        <div className="cover-other-list">
          {visibleItems.map((s) => {
            const selected = citedSet.has(s.id);
            const expanded = expandedId === s.id;
            const blocks = expanded ? Object.entries(s.blocks || {}).filter(([, value]) => value.trim()) : [];
            return (
              <div key={s.id} className={`cover-other-item${selected ? ' is-selected' : ''}`}>
                <div className="cover-other-row">
                  <button
                    type="button"
                    aria-pressed={selected}
                    title={s.title}
                    onClick={() => onToggle(s.id)}
                    className="cover-other-select fix3b-focusable"
                  >
                    {selected ? <CheckSquare size={15} aria-hidden="true" /> : <Square size={15} aria-hidden="true" />}
                    <span className="cover-other-name">
                      <strong>{s.title}</strong>
                      <span>{s.status === 'confirmed' ? '확정됨' : '정리 중'}{selected && ' · 선택됨'}</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="btn sm cover-other-preview"
                    aria-expanded={expanded}
                    aria-controls={`cover-other-original-${s.id}`}
                    aria-label={`${s.title} 원문 ${expanded ? '접기' : '보기'}`}
                    onClick={() => setExpandedId(expanded ? null : s.id)}
                  >
                    {expanded ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                    원문
                  </button>
                </div>
                {expanded && (
                  <div id={`cover-other-original-${s.id}`} className="cover-other-original">
                    {(s.org || s.period) && <div>{[s.org, s.period].filter(Boolean).join(' · ')}</div>}
                    {blocks.length === 0 && <p>아직 적어 둔 글이 없어요.</p>}
                    {blocks.map(([key, value]) => (
                      <div key={key}>
                        <strong>{BLOCK_LABELS[key] || '예전에 적어 둔 내용'}</strong>
                        <p>{value}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          {remaining > 0 && (
            <button type="button" className="btn sm fix3b-focusable" onClick={() => setVisibleCount((c) => Math.min(matched.length, c + VISIBLE_STEP))}>
              더 보기 ({remaining}개 남음)
            </button>
          )}
        </div>
      )}
    </div>
  );
});
TargetOtherSourcesPicker.displayName = 'TargetOtherSourcesPicker';
