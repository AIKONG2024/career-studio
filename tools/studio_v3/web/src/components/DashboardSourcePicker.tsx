import React, { useDeferredValue, useMemo, useState } from 'react';
import { ArrowRight, CheckSquare, Square } from 'lucide-react';
import type { SourceItem } from '../types';
import { filterAndSortSources, orderSelectedFirst } from '../utils/sourceSearch';
import { SourceSearchBar } from './SourceSearchBar';
import './Fix3bControls.css';

interface Props {
  sources: SourceItem[];
  linkedIds: string[];
  onToggle: (id: string) => void;
  onGoWrite: () => void;
  onGoSources?: () => void;
}

export const DashboardSourcePicker: React.FC<Props> = ({
  sources,
  linkedIds,
  onToggle,
  onGoWrite,
  onGoSources,
}) => {
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);

  const linkedSet = useMemo(() => new Set(linkedIds || []), [linkedIds]);
  const projectAll = useMemo(() => sources.filter((s) => s.kind === 'experience'), [sources]);
  const perspectiveAll = useMemo(() => sources.filter((s) => s.kind === 'perspective'), [sources]);
  const selectableTotal = projectAll.length + perspectiveAll.length;

  const projectShown = useMemo(
    () => orderSelectedFirst(filterAndSortSources(projectAll, deferredQuery, 'updated'), linkedSet),
    [projectAll, deferredQuery, linkedSet]
  );
  const perspectiveShown = useMemo(
    () => orderSelectedFirst(filterAndSortSources(perspectiveAll, deferredQuery, 'updated'), linkedSet),
    [perspectiveAll, deferredQuery, linkedSet]
  );

  const selectedSources = useMemo(
    () => sources.filter((s) => linkedSet.has(s.id) && (s.kind === 'experience' || s.kind === 'perspective')),
    [sources, linkedSet]
  );

  const matchedTotal = projectShown.length + perspectiveShown.length;
  const trimmed = query.trim();

  return (
    <section id="sec-sources" className="panel">
      <div className="panel-title" style={{ flexWrap: 'wrap', gap: 8 }}>
        <span>이 회사에 꺼내 쓸 내 경험 ({linkedIds.length}개 선택됨)</span>
        <button type="button" className="btn sm solid fix3b-focusable" style={{ fontSize: 12, minHeight: 28 }} onClick={onGoWrite}>
          선택한 경험으로 서류 쓰기 →
        </button>
      </div>

      {sources.length === 0 || selectableTotal === 0 ? (
        <div className="fix3b-empty-box">
          <div style={{ fontWeight: 700, color: 'var(--ink)' }}>
            {sources.length === 0 ? '아직 경험이 없어요.' : '연결할 경험이나 내 관점이 아직 없어요.'}
          </div>
          <div style={{ color: 'var(--soft)' }}>
            내 경험과 관점을 먼저 만들어 두면 이 회사에 바로 꺼내 쓸 수 있어요.
          </div>
          {onGoSources ? (
            <button
              type="button"
              className="btn solid fix3b-focusable"
              style={{ fontSize: 12.5, minHeight: 32 }}
              onClick={onGoSources}
            >
              내 경험으로 가기 <ArrowRight size={13} aria-hidden="true" />
            </button>
          ) : (
            <div style={{ fontSize: 12, color: 'var(--mute)' }}>
              위쪽 ‘내 경험’ 탭으로 이동해 먼저 경험을 만들어 주세요.
            </div>
          )}
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <SourceSearchBar
              id="dashboard-source-search"
              label="이 회사에 꺼내 쓸 내 경험 찾기"
              value={query}
              onChange={setQuery}
              placeholder="제목 · 소속 · 기간 · 내용 · 태그로 찾기 (띄어쓰기로 여러 말 검색)"
              style={{ maxWidth: 440 }}
            />
            <span className="fix3b-status-line" aria-live="polite">
              {trimmed
                ? `${matchedTotal}개 찾았어요 · 전체 ${selectableTotal}개`
                : `전체 ${selectableTotal}개 · 고른 경험이 먼저 모여요`}
            </span>
          </div>

          {selectedSources.length > 0 && trimmed && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: '8px 10px', border: '1px solid var(--accent)', background: 'var(--accent-soft)' }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--accent)' }}>
                이 회사에 고른 경험 ({selectedSources.length}개 · 검색과 상관없이 유지돼요)
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {selectedSources.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    aria-pressed={true}
                    title={`${s.title} — 누르면 선택 해제`}
                    className="btn sm fix3b-focusable"
                    style={{
                      minHeight: 28,
                      fontSize: 12,
                      borderColor: 'var(--accent)',
                      background: 'var(--bg)',
                      color: 'var(--ink)',
                      maxWidth: 320,
                    }}
                    onClick={() => onToggle(s.id)}
                  >
                    <CheckSquare size={13} style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden="true" />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{s.title}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {matchedTotal === 0 ? (
            <div className="fix3b-empty-box">
              <span>‘{trimmed}’에 맞는 경험이 없어요. 다른 낱말로 찾거나 검색어를 지워 보세요.</span>
              <button
                type="button"
                className="btn sm fix3b-focusable"
                style={{ fontSize: 12, minHeight: 28 }}
                onClick={() => setQuery('')}
              >
                검색어 지우기
              </button>
            </div>
          ) : (
            <>
              {projectShown.length > 0 && (
                <div>
                  <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 6 }}>
                    경험 · 프로젝트 ({trimmed ? `${projectShown.length} / ${projectAll.length}` : projectAll.length})
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 8 }}>
                    {projectShown.map((s) => {
                      const on = linkedSet.has(s.id);
                      return (
                        <button
                          key={s.id}
                          type="button"
                          aria-pressed={on}
                          className="sub-card fix3b-focusable"
                          title={s.title}
                          style={{
                            cursor: 'pointer',
                            textAlign: 'left',
                            borderColor: on ? 'var(--accent)' : 'var(--rule-strong)',
                            background: on ? 'var(--accent-soft)' : 'var(--soft-bg)',
                            color: 'var(--ink)',
                          }}
                          onClick={() => onToggle(s.id)}
                        >
                          <div style={{ display: 'flex', gap: 6, alignItems: 'flex-start', fontWeight: 700, fontSize: 13 }}>
                            {on ? (
                              <CheckSquare size={15} style={{ color: 'var(--accent)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                            ) : (
                              <Square size={15} style={{ color: 'var(--mute)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                            )}
                            <span className="clamp-2">{s.title}</span>
                          </div>
                          <div style={{ fontSize: 12, color: 'var(--mute)', paddingLeft: 21, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                            <span>{s.org || '개인'}</span>
                            <span>·</span>
                            <span>{s.status === 'confirmed' ? '확정' : '정리 중'}</span>
                            {on && (
                              <>
                                <span>·</span>
                                <strong style={{ color: 'var(--accent)' }}>선택됨</strong>
                              </>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {perspectiveShown.length > 0 && (
                <div>
                  <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--mute)', marginBottom: 6 }}>
                    내 관점 · 생각 ({trimmed ? `${perspectiveShown.length} / ${perspectiveAll.length}` : perspectiveAll.length})
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: 8 }}>
                    {perspectiveShown.map((s) => {
                      const on = linkedSet.has(s.id);
                      return (
                        <button
                          key={s.id}
                          type="button"
                          aria-pressed={on}
                          className="sub-card fix3b-focusable"
                          title={s.title}
                          style={{
                            cursor: 'pointer',
                            textAlign: 'left',
                            borderColor: on ? 'var(--accent)' : 'var(--rule-strong)',
                            background: on ? 'var(--accent-soft)' : 'var(--soft-bg)',
                            color: 'var(--ink)',
                          }}
                          onClick={() => onToggle(s.id)}
                        >
                          <div style={{ display: 'flex', gap: 6, alignItems: 'flex-start', fontWeight: 700, fontSize: 12.5 }}>
                            {on ? (
                              <CheckSquare size={15} style={{ color: 'var(--accent)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                            ) : (
                              <Square size={15} style={{ color: 'var(--mute)', flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                            )}
                            <span className="clamp-2">{s.title}</span>
                          </div>
                          {on && (
                            <div style={{ fontSize: 12, color: 'var(--accent)', fontWeight: 700, paddingLeft: 21 }}>
                              선택됨
                            </div>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
};
