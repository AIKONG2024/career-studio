// 서류 쓰는 방의 화면 조각(BriefDrawer). 상태와 처리 함수는 TargetWriteView 가 갖고 있어요
import React from 'react';
import { BriefMoreHint } from '../../BriefMoreHint';
import { CheckSquare, ChevronDown, ChevronRight, Square } from 'lucide-react';
import { TargetOtherSourcesPicker } from '../../TargetOtherSourcesPicker';
import { BrokenSourceRefsBanner } from '../../BrokenSourceRefsBanner';
import { isBlankCoverTitle, recommendDefaultPointIds } from '../../../utils/companyPoints';
import type { OutputItem, SourceItem, TargetItem } from '../../../types';
import { type AppealStopValue, type DocTab } from '../../write/constants';
import type { CompanyPoint } from '../../../utils/companyPoints';

interface Props {
  showBrief: boolean;
  docTab: DocTab;
  showMoreSources: boolean;
  briefTab: "sources" | "company";
  target: TargetItem;
  setChatInput: React.Dispatch<React.SetStateAction<string>>;
  setBriefTab: React.Dispatch<React.SetStateAction<"sources" | "company">>;
  citedIds: string[];
  selectedPointIds: string[];
  companyPoints: CompanyPoint[];
  saveCoverCitation: (nextIds: string[], nextIncCreds: boolean, nextPointIds: string[], nextAppeal?: AppealStopValue) => Promise<void>;
  includeCreds: boolean;
  extraCoverSources: SourceItem[];
  setShowMoreSources: React.Dispatch<React.SetStateAction<boolean>>;
  toggleCitedSourceStable: (sid: string) => void;
  coverLinkedSources: SourceItem[];
  linkedVisibleLimit: number;
  citedIdSet: Set<string>;
  toggleCitedSource: (sid: string) => void;
  setLinkedVisibleLimit: React.Dispatch<React.SetStateAction<number>>;
  selectedExtraCoverSources: SourceItem[];
  activeCover: OutputItem | null;
  sources: SourceItem[];
  citedIdsRef: React.MutableRefObject<string[]>;
  includeCredsRef: React.MutableRefObject<boolean>;
  selectedPointIdsRef: React.MutableRefObject<string[]>;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  credentials: SourceItem[];
  coverTitle: string;
  toggleCompanyPoint: (pid: string) => void;
  linkedSources: SourceItem[];
  chatInputRef: React.RefObject<HTMLTextAreaElement>;
}

export const BriefDrawer: React.FC<Props> = ({
  showBrief,
  docTab,
  showMoreSources,
  briefTab,
  target,
  setChatInput,
  setBriefTab,
  citedIds,
  selectedPointIds,
  companyPoints,
  saveCoverCitation,
  includeCreds,
  extraCoverSources,
  setShowMoreSources,
  toggleCitedSourceStable,
  coverLinkedSources,
  linkedVisibleLimit,
  citedIdSet,
  toggleCitedSource,
  setLinkedVisibleLimit,
  selectedExtraCoverSources,
  activeCover,
  sources,
  citedIdsRef,
  includeCredsRef,
  selectedPointIdsRef,
  onReload,
  onNotify,
  credentials,
  coverTitle,
  toggleCompanyPoint,
  linkedSources,
  chatInputRef,
}) => (
  <>
        {showBrief && (
          <div
            className={docTab === 'cover' ? `cover-brief-drawer${showMoreSources && briefTab === 'sources' ? ' is-expanded' : ''}` : undefined}
            role="region"
            aria-label="내 경험과 기업 포인트 목록"
            tabIndex={0}
            style={
              docTab === 'cover'
                ? undefined
                : { padding: '10px 14px', borderBottom: '1px solid var(--rule)', background: 'var(--soft-bg)', display: 'flex', flexDirection: 'column', gap: 8, maxHeight: '46%', overflowY: 'auto' }
            }
          >
            {target.intel?.strategy?.one_sentence && (
              <div style={{ fontSize: 'max(12px, 0.82rem)', lineHeight: 1.5, color: 'var(--ink)', borderLeft: '3px solid var(--accent)', paddingLeft: 9 }}>
                {target.intel.strategy.one_sentence}
              </div>
            )}

            {(target.intel?.company_summary?.official_terms || []).length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {target.intel!.company_summary!.official_terms!.slice(0, 5).map((t, i) => (
                  <button
                    key={i}
                    type="button"
                    className="chip"
                    style={{ fontSize: 'max(12px, 0.8rem)' }}
                    onClick={() => setChatInput((p) => (p ? `${p} '${t}'` : `'${t}' 용어를 자연스럽게 녹여서 `))}
                  >
                    + {t}
                  </button>
                ))}
              </div>
            )}

            {docTab === 'cover' ? (
              <>
                {/* 자소서 전용 2탭 선택기: [이 문항에 쓸 경험] | [녹일 기업 포인트] */}
                <div className="seg" style={{ width: '100%' }} role="tablist" aria-label="문항 반영 재료 선택">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={briefTab === 'sources'}
                    style={{ flex: 1, justifyContent: 'center' }}
                    className={briefTab === 'sources' ? 'active' : ''}
                    onClick={() => setBriefTab('sources')}
                  >
                    이 문항에 쓸 경험 ({citedIds.length})
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={briefTab === 'company'}
                    style={{ flex: 1, justifyContent: 'center' }}
                    className={briefTab === 'company' ? 'active' : ''}
                    onClick={() => setBriefTab('company')}
                  >
                    기업 포인트 ({selectedPointIds.length}/{companyPoints.length})
                  </button>
                </div>

                {briefTab === 'sources' ? (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                      <span>
                        {citedIds.length > 0
                          ? `고른 경험 ${citedIds.length}개만 이 문항에 반영돼요.`
                          : '이 문항에 쓸 경험을 눌러 골라 주세요. 고르지 않은 경험은 반영되지 않아요.'}
                      </span>
                      {citedIds.length > 0 && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          style={{ minHeight: 28, padding: '0 8px', fontSize: 'max(12px, 0.8rem)' }}
                          onClick={() => saveCoverCitation([], includeCreds, selectedPointIds)}
                        >
                          전체 해제
                        </button>
                      )}
                    </div>

                    {extraCoverSources.length > 0 && (
                      <button
                        type="button"
                        className="btn sm cover-other-toggle"
                        aria-expanded={showMoreSources}
                        aria-controls="cover-other-sources"
                        onClick={() => setShowMoreSources((v) => !v)}
                      >
                        {showMoreSources ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                        다른 내 경험 ({extraCoverSources.length})
                      </button>
                    )}
                    {showMoreSources && (
                      <TargetOtherSourcesPicker
                        sources={extraCoverSources}
                        citedIds={citedIds}
                        onToggle={toggleCitedSourceStable}
                      />
                    )}

                    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                      {coverLinkedSources.slice(0, linkedVisibleLimit).map((s) => {
                        const selected = citedIdSet.has(s.id);
                        return (
                          <button
                            key={s.id}
                            type="button"
                            data-cover-source-id={s.id}
                            onClick={() => toggleCitedSource(s.id)}
                            style={{
                              padding: '7px 9px',
                              border: selected ? '1.5px solid var(--accent)' : '1px solid var(--rule)',
                              background: selected ? 'var(--accent-soft)' : 'var(--bg)',
                              fontSize: 'max(12px, 0.82rem)',
                              textAlign: 'left',
                              cursor: 'pointer',
                              width: '100%',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                {selected ? (
                                  <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden="true" />
                                ) : (
                                  <Square size={14} style={{ color: 'var(--faint)', flexShrink: 0 }} aria-hidden="true" />
                                )}
                                <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{s.title}</strong>
                              </span>
                              <span className={`pill ${selected ? 'pill-accent' : ''}`} style={{ flexShrink: 0 }}>
                                {selected ? '인용 중' : '선택'}
                              </span>
                            </div>
                            {(s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary) && (
                              <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 3, paddingLeft: 20 }} className="clamp-2">
                                {s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary}
                              </div>
                            )}
                          </button>
                        );
                      })}
                      {coverLinkedSources.length > linkedVisibleLimit && (
                        <button
                          type="button"
                          className="btn sm"
                          onClick={() => setLinkedVisibleLimit((n) => n + 30)}
                        >
                          연결한 경험 더 보기 ({coverLinkedSources.length - linkedVisibleLimit}개 남음)
                        </button>
                      )}

                      {selectedExtraCoverSources.map((s) => (
                          <button
                            key={s.id}
                            type="button"
                            data-cover-source-id={s.id}
                            onClick={() => toggleCitedSource(s.id)}
                            style={{
                              padding: '7px 9px',
                              border: '1.5px solid var(--accent)',
                              background: 'var(--accent-soft)',
                              fontSize: 'max(12px, 0.8rem)',
                              textAlign: 'left',
                              cursor: 'pointer',
                              width: '100%',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden="true" />
                                <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{s.title}</strong>
                              </span>
                              <span className="pill pill-accent" style={{ flexShrink: 0 }}>인용 중</span>
                            </div>
                          </button>
                        ))}
                    </div>

                    <BrokenSourceRefsBanner
                      rawCitedIds={activeCover?.content?.cited_source_ids}
                      sources={sources}
                      onChangeCitedIds={async (nextIds) => {
                        await saveCoverCitation(nextIds, includeCredsRef.current, selectedPointIdsRef.current);
                      }}
                      onReload={onReload}
                      onNotify={onNotify}
                    />

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6, paddingTop: 2 }}>
                      {credentials.length > 0 && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          style={{ minHeight: 28, padding: '0 6px', fontSize: 'max(12px, 0.8rem)', color: includeCreds ? 'var(--accent)' : 'var(--mute)' }}
                          onClick={() => saveCoverCitation(citedIdsRef.current, !includeCreds, selectedPointIds)}
                        >
                          {includeCreds ? <CheckSquare size={13} aria-hidden="true" /> : <Square size={13} aria-hidden="true" />}
                          이력·자격도 함께 참고
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)' }}>
                      <span>
                        {isBlankCoverTitle(coverTitle)
                          ? '자소서 문항을 적으면 문항에 맞는 기업 포인트를 추천해 드려요.'
                          : selectedPointIds.length > 0
                          ? `고른 ${selectedPointIds.length}개 기업 분석 포인트만 이 문항에 반영해요.`
                          : '고른 기업 포인트가 없어 기본 공고 맥락과 내 경험 중심으로 써요.'}
                      </span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                        {companyPoints.length > 0 && !isBlankCoverTitle(coverTitle) && (
                          <button
                            type="button"
                            className="btn ghost sm"
                            style={{ minHeight: 28, padding: '0 7px', fontSize: 'max(12px, 0.8rem)', color: 'var(--accent)' }}
                            onClick={() => {
                              const rec = recommendDefaultPointIds(target.intel, coverTitle || activeCover?.title || '');
                              saveCoverCitation(citedIdsRef.current, includeCreds, rec);
                              onNotify(rec.length > 0 ? `이 문항에 맞는 핵심 기업 포인트 ${rec.length}개를 골랐어요.` : '경험 중심 문항이라 기업 포인트를 비워 두었어요.');
                            }}
                          >
                            추천 선택
                          </button>
                        )}
                        {selectedPointIds.length > 0 && (
                          <button
                            type="button"
                            className="btn ghost sm"
                            style={{ minHeight: 28, padding: '0 7px', fontSize: 'max(12px, 0.8rem)' }}
                            onClick={() => saveCoverCitation(citedIdsRef.current, includeCreds, [])}
                          >
                            전체 해제
                          </button>
                        )}
                      </div>
                    </div>

                    {companyPoints.length === 0 ? (
                      <div style={{ padding: '12px 10px', border: '1px dashed var(--rule-strong)', background: 'var(--bg)', fontSize: 'max(12px, 0.8rem)', color: 'var(--mute)', lineHeight: 1.55 }}>
                        아직 기업 분석에서 뽑힌 포인트가 없어요. 위쪽 <strong>1. 기업 분석</strong>에서 기업 분석을 실행하면 공고 요건·재무·공시·직무 핵심 포인트가 여기에 자동으로 모여요.
                      </div>
                    ) : (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                        {companyPoints.map((pt) => {
                          const selected = selectedPointIds.includes(pt.id);
                          return (
                            <button
                              key={pt.id}
                              type="button"
                              onClick={() => toggleCompanyPoint(pt.id)}
                              style={{
                                padding: '7px 9px',
                                border: selected ? '1.5px solid var(--accent)' : '1px solid var(--rule)',
                                background: selected ? 'var(--accent-soft)' : 'var(--bg)',
                                fontSize: 'max(12px, 0.8rem)',
                                textAlign: 'left',
                                cursor: 'pointer',
                                width: '100%',
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                                  {selected ? (
                                    <CheckSquare size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                                  ) : (
                                    <Square size={14} style={{ color: 'var(--faint)', flexShrink: 0 }} />
                                  )}
                                  <span className="pill" style={{ fontSize: 'max(12px, 0.8rem)', padding: '1px 5px', flexShrink: 0 }}>{pt.category}</span>
                                  <strong style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{pt.title}</strong>
                                </span>
                                <span className={`pill ${selected ? 'pill-accent' : ''}`} style={{ flexShrink: 0 }}>
                                  {selected ? '반영 중' : '선택'}
                                </span>
                              </div>
                              {pt.detail && (
                                <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 3, paddingLeft: 20 }} className="clamp-2">
                                  {pt.detail}
                                </div>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </>
                )}
              </>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                {linkedSources.length === 0 ? (
                  <div style={{ fontSize: 'max(12px, 0.8rem)', color: 'var(--soft)', padding: '6px 2px', lineHeight: 1.5 }}>
                    {docTab === 'resume' ? '이력서 위에서 경험을 골라 보세요.' : '포트폴리오의 경험 연결하기를 눌러 보세요.'}
                  </div>
                ) : (
                  <div className="left-highlight-hint">
                    &apos;AI에게 강조 요청&apos;을 누르면 아래 대화 입력칸에 이 경험을 중심으로 다듬어 달라는 문장이 들어가요.
                  </div>
                )}
                {linkedSources.slice(0, linkedVisibleLimit).map((s) => (
                  <div key={s.id} style={{ padding: '7px 9px', border: '1px solid var(--rule)', background: 'var(--bg)', fontSize: 'max(12px, 0.8rem)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                      <strong style={{ overflowWrap: 'anywhere' }}>{s.title}</strong>
                      <button
                        type="button"
                        className="left-highlight-btn"
                        aria-label={`${s.title} 경험을 중심으로 AI에게 다듬기 요청 문장 넣기`}
                        title="누르면 아래 AI 대화 입력칸에 이 경험을 중심으로 다듬어 달라는 요청이 들어가요"
                        onClick={() => {
                          setChatInput((p) => `${p ? p + ' ' : ''}'${s.title}' 경험을 중심으로 `);
                          window.setTimeout(() => chatInputRef.current?.focus(), 0);
                          onNotify(`'${s.title}' 강조 요청을 아래 대화 입력칸에 넣었어요. 필요한 말을 덧붙여 전송해 주세요.`);
                        }}
                      >
                        AI에게 강조 요청
                      </button>
                    </div>
                    {(s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary) && (
                      <div style={{ color: 'var(--mute)', fontSize: 'max(12px, 0.8rem)', marginTop: 2 }} className="clamp-2">
                        {s.blocks.result_metric || s.blocks.result_qual || s.blocks.summary}
                      </div>
                    )}
                  </div>
                ))}
                {linkedSources.length > linkedVisibleLimit && (
                  <button
                    type="button"
                    className="btn sm"
                    onClick={() => setLinkedVisibleLimit((n) => n + 30)}
                  >
                    연결한 경험 더 보기 ({linkedSources.length - linkedVisibleLimit}개 남음)
                  </button>
                )}
              </div>
            )}
            <BriefMoreHint key={docTab} />
          </div>
        )}
  </>
);
