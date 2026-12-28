import React, { useEffect, useMemo, useRef, useState } from 'react';
import { req } from '../../../api';
import { ProposalArrivalDock } from '../../ProposalArrivalDock';
import { ProposalCard, type AcceptGuard } from '../../ProposalCard';
import { NumberCheckBadge } from '../../NumberCheckBadge';
import { MissingNameBanner } from '../../MissingNameBanner';
import { ExportProgressBanner } from '../../ExportProgressBanner';
import { DocResetUndoBanner } from '../../DocResetUndoBanner';
import { ProposalUndoBanner } from '../../ProposalUndoBanner';
import {
  ArrowDown, ArrowUp, ChevronDown, Copy, Layers, Paperclip,
  Plus, RotateCcw, Settings2, Trash2,
} from 'lucide-react';
import { PortfolioSlideExtras, type PdfAttachmentItem } from '../../PortfolioSlideExtras';
import { OverlapChecker } from '../../OverlapChecker';
import { KoreanReview } from '../../desk/KoreanReview';
import type { AttachmentItem, ChatMessage, OutputItem, SourceItem, TargetItem } from '../../../types';
import type { NumberCheckReport, PendingProposalItem } from '../../../types_proposals';
import { type ResetDocScope } from '../../../api_docs';
import { type DocTab } from '../../write/constants';
import type { UndoInfo } from '../types';
import { slidePrinted } from '../pure';
import { getSlideDisplayName } from '../../../utils/portfolioDiff';
import type { ExportBannerState } from '../../ExportProgressBanner';
import { captionAfterPick, slideImageChoices, visiblePicture } from '../../../utils/portfolioImageScope';
import './PortfolioPaper.css';
import './Responsive.css';

interface Props {
  examplePanel?: React.ReactNode;
  docTab: DocTab;
  portOut: OutputItem | null;
  deckTheme: string;
  onThemeChange: (theme: string) => void;
  pendingProposals: PendingProposalItem[];
  splitRightRef: React.RefObject<HTMLElement>;
  portfolioProposalAnchorRef: React.RefObject<HTMLDivElement>;
  target: TargetItem;
  sources: SourceItem[];
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setPendingProposals: React.Dispatch<React.SetStateAction<PendingProposalItem[]>>;
  setResetUndo: React.Dispatch<React.SetStateAction<Record<ResetDocScope, UndoInfo | null>>>;
  onReload: () => Promise<void>;
  docNumberCheck: NumberCheckReport | null;
  profile: { name: string; role: string; contact: string; link: string; };
  exportBanner: ExportBannerState;
  dismissExportBanner: () => void;
  resetUndo: Record<ResetDocScope, UndoInfo | null>;
  resetBusy: boolean;
  handleUndoDocReset: (scope: ResetDocScope) => Promise<void>;
  slidesDraft: any[];
  slidesDirtyRef: React.MutableRefObject<boolean>;
  outputUpdatedAtRef: React.MutableRefObject<Record<string, string>>;
  activeSlideIdx: number;
  setActiveSlideIdx: React.Dispatch<React.SetStateAction<number>>;
  addSlide: () => void;
  openDocumentImport: (scope: ResetDocScope) => Promise<void>;
  handleScopedDocReset: (scope: ResetDocScope) => Promise<void>;
  curSlide: any;
  portPreviewMode: "compact" | "full" | "hidden";
  setPortPreviewMode: React.Dispatch<React.SetStateAction<"compact" | "full" | "hidden">>;
  moveCurrentSlide: (delta: 1 | -1) => void;
  deleteCurrentSlide: () => void;
  updateCurrentSlide: (patch: Record<string, any>, immediate?: boolean) => void;
  allImages: AttachmentItem[];
  allPdfAttachments: PdfAttachmentItem[];
  portfolioOverlapText: string;
  portfolioSavedOverlapText: string;
  cardGuard: (out: OutputItem | null) => AcceptGuard | undefined;
}

const DECK_THEMES = [
  ['accent-navy', '코발트 블루'],
  ['clean-light', '화이트'],
  ['editorial-paper', '페이퍼'],
  ['slate-dark', '슬레이트'],
  ['tomoshibi', '웜 블랙'],
] as const;

const PREVIEW_MODES = [
  ['compact', '작게'],
  ['full', '크게'],
  ['hidden', '접기'],
] as const;

function slideKindLabel(kind?: string) {
  if (kind === 'cover') return '표지';
  if (kind === 'closing') return '마무리';
  return '프로젝트';
}

export const PortfolioPane: React.FC<Props> = ({
  docTab,
  examplePanel,
  portOut,
  deckTheme, onThemeChange,
  pendingProposals,
  splitRightRef,
  portfolioProposalAnchorRef,
  target,
  sources,
  onNotify,
  setMessages,
  setPendingProposals,
  setResetUndo,
  onReload,
  docNumberCheck,
  profile,
  exportBanner,
  dismissExportBanner,
  resetUndo,
  resetBusy,
  handleUndoDocReset,
  slidesDraft,
  slidesDirtyRef,
  outputUpdatedAtRef,
  activeSlideIdx,
  setActiveSlideIdx,
  addSlide,
  openDocumentImport,
  handleScopedDocReset,
  curSlide,
  portPreviewMode,
  setPortPreviewMode,
  moveCurrentSlide,
  deleteCurrentSlide,
  updateCurrentSlide,
  allImages,
  allPdfAttachments,
  portfolioOverlapText,
  portfolioSavedOverlapText,
  cardGuard,
}) => {
  const [colors, setColors] = useState<Record<string, Record<string, string>>>({});
  const slideListRef = useRef<HTMLOListElement>(null);
  const titleInputRef = useRef<HTMLInputElement>(null);
  const addingFromCount = useRef<number | null>(null);
  const imageNamesByUrl = useMemo(
    () => Object.fromEntries(allImages.map(a => [a.url, a.name || ''])),
    [allImages],
  );
  const slides = useMemo(() => {
    let printedCount = 0;
    const items = slidesDraft.map(slide => {
      const picture = visiblePicture(slide, imageNamesByUrl);
      return {
        displayName: getSlideDisplayName(slide),
        kind: slideKindLabel(slide.kind),
        isCover: slide.kind === 'cover' || slide.kind === 'closing',
        picture,
        printedPage: slidePrinted(slide) ? ++printedCount : 0,
      };
    });
    return { items, printedCount };
  }, [slidesDraft, imageNamesByUrl]);

  useEffect(() => {
    if (docTab !== 'portfolio') return;
    let live = true;
    req<Record<string, Record<string, string>>>('GET', '/portfolio/themes')
      .then(t => { if (live) setColors(t); }).catch(() => {});
    return () => { live = false; };
  }, [docTab]);

  useEffect(() => {
    if (docTab !== 'portfolio') return;
    // 빈 자료에서 부모 추가 동작이 1번 인덱스를 고르면 실제 추가된 첫 장을 가리킨다.
    if (slidesDraft.length && activeSlideIdx >= slidesDraft.length) {
      setActiveSlideIdx(slidesDraft.length - 1);
      return;
    }

    const list = slideListRef.current;
    const selected = list?.querySelector('[aria-current="step"]');
    if (list && selected) {
      const bounds = list.getBoundingClientRect();
      const row = selected.getBoundingClientRect();
      const margin = 4;
      // 목록 안에서만 선택 장을 드러내서 작성 중인 문서 스크롤은 건드리지 않는다.
      list.scrollBy({
        top: Math.min(0, row.top - bounds.top - margin) + Math.max(0, row.bottom - bounds.bottom + margin),
        left: Math.min(0, row.left - bounds.left - margin) + Math.max(0, row.right - bounds.right + margin),
      });
    }

    if (addingFromCount.current !== null && slidesDraft.length > addingFromCount.current) {
      addingFromCount.current = null;
      titleInputRef.current?.focus();
    }
  }, [docTab, portOut?.id, activeSlideIdx, slidesDraft.length, setActiveSlideIdx]);

  if (docTab !== 'portfolio' || !portOut) return null;

  const theme = deckTheme === 'paper' ? 'editorial-paper' : deckTheme;
  const palette = colors[theme] || colors['editorial-paper'];
  const deckColors = palette ? {
    '--port-paper': palette.bg,
    '--port-deck-ink': palette.text,
    '--port-deck-mute': palette.muted,
    '--port-deck-line': palette.border,
    '--port-deck-accent': palette.accent,
    '--port-deck-wash': palette.accent_soft,
    '--port-cover': palette.cover_bg,
    '--port-cover-ink': palette.cover_text,
    '--port-cover-mute': palette.cover_muted,
    '--port-cover-accent': palette.cover_accent,
  } as React.CSSProperties : undefined;

  const selectedSlide = slides.items[activeSlideIdx] || slides.items[0];
  const selectedIdx = slides.items[activeSlideIdx] ? activeSlideIdx : 0;
  const portfolioProposals = pendingProposals.filter(pp => pp.kind === 'v3-portfolio-patch');
  const slideImages = slideImageChoices(sources, target, curSlide)
    .filter(choice => Object.prototype.hasOwnProperty.call(imageNamesByUrl, choice.url));
  const pickedImage = slideImages.findIndex(choice => choice.url === curSlide?.image_url);
  const isProject = Boolean(curSlide && (curSlide.kind || 'project') === 'project');
  const hiddenImage = Boolean(curSlide?.image_url) && !selectedSlide?.picture.image_url;
  const previewSubtitle = curSlide?.subtitle ||
    (curSlide?.kind === 'cover' && profile.name && !curSlide.title?.includes(profile.name) ? profile.name : '');
  const eyebrow = selectedSlide?.isCover
    ? [target.company, target.role]
        .filter(v => v && !curSlide?.title?.includes(v) && !curSlide?.subtitle?.includes(v)).join(' · ')
    : '';
  const bullets = (curSlide?.bullets || []).filter(Boolean);
  const hasPreviewBody = Boolean(curSlide?.metric || curSlide?.decision || bullets.length || selectedSlide?.picture.image_url);
  const previewFootnote = [
    (curSlide?.tags || []).filter(Boolean).join(' · '),
    curSlide?.ref_pdf_name ? `참고 자료: ${curSlide.ref_pdf_name}` : '',
  ].filter(Boolean).join('  |  ');

  const navigateSlides = (e: React.KeyboardEvent<HTMLOListElement>) => {
    if (!(e.target instanceof HTMLButtonElement) || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    let next = selectedIdx;
    switch (e.key) {
      case 'ArrowUp':
      case 'ArrowLeft': next -= 1; break;
      case 'ArrowDown':
      case 'ArrowRight': next += 1; break;
      case 'Home': next = 0; break;
      case 'End': next = slides.items.length - 1; break;
      default: return;
    }
    e.preventDefault();
    next = Math.max(0, Math.min(next, slides.items.length - 1));
    setActiveSlideIdx(next);
    e.currentTarget.querySelectorAll('button')[next]?.focus({ preventScroll: true });
  };

  return (
    <div className="port-pane-root" style={deckColors}>
      <div className="port-workspace-head">
        <h2>슬라이드 편집</h2>
        <button
          type="button"
          className="port-button port-add-slide"
          onClick={() => {
            addingFromCount.current = slidesDraft.length;
            addSlide();
          }}
        >
          <Plus size={17} aria-hidden="true" /> 슬라이드 추가
        </button>
      </div>

      {examplePanel}
      <ProposalArrivalDock
        proposalIds={portfolioProposals.map(pp => pp.proposal_id)}
        containerRef={splitRightRef}
        anchorRef={portfolioProposalAnchorRef}
      />
      <div
        ref={portfolioProposalAnchorRef}
        tabIndex={-1}
        className="proposal-anchor-wrap port-proposals"
        hidden={!portfolioProposals.length}
      >
        {portfolioProposals.map(pp => (
          <ProposalCard
            key={pp.proposal_id}
            proposal={pp}
            currentTarget={target}
            currentOutput={portOut}
            sources={sources}
            guard={cardGuard(portOut)}
            onError={(msg) => onNotify(msg, true)}
            onDecided={async (action, res) => {
              if (res?.chat?.messages) setMessages(res.chat.messages);
              setPendingProposals(prev => prev.filter(x => x.proposal_id !== pp.proposal_id));
              if (action === 'discard') {
                onNotify('포트폴리오 AI 초안을 버렸어요.');
                return;
              }
              setResetUndo(prev => (prev.portfolio ? { ...prev, portfolio: null } : prev));
              await onReload();
              onNotify(action === 'edit' ? '고친 대로 포트폴리오에 저장했어요.' : 'AI 초안을 포트폴리오에 저장했어요.');
            }}
          />
        ))}
      </div>
      <NumberCheckBadge report={docNumberCheck} />
      <ExportProgressBanner state={exportBanner} onDismiss={dismissExportBanner} />
      <DocResetUndoBanner
        docLabel="16:9 포트폴리오"
        backupId={resetUndo.portfolio?.backupId || null}
        reason={resetUndo.portfolio?.reason}
        fromCompany={resetUndo.portfolio?.fromCompany}
        busy={resetBusy}
        onUndo={() => void handleUndoDocReset('portfolio')}
      />
      <ProposalUndoBanner
        scopeKey={`target:${target.id}:${portOut.id}`}
        watchKey={portOut.updated_at || ''}
        localDraftKey={JSON.stringify(slidesDraft)}
        onUndone={async (res) => {
          slidesDirtyRef.current = false;
          if (res.result?.updated_at) outputUpdatedAtRef.current[portOut.id] = res.result.updated_at;
          await onReload();
        }}
        onNotify={onNotify}
      />

      <div className={`port-workbench${selectedSlide ? '' : ' is-empty'}`}>
        {selectedSlide && (
          <nav className="port-filmstrip" aria-label="슬라이드 목록">
            <div className="port-filmstrip-head">
              <h3>슬라이드</h3>
              <span>{slides.items.length}장</span>
            </div>
            {/* 작성 위치 복원이 이 목록과 aria-current를 사용한다. */}
            <ol ref={slideListRef} className="port-slide-strip" role="list" onKeyDown={navigateSlides}>
              {slides.items.map((slide, i) => (
                <li key={slidesDraft[i].id || i}>
                  <button
                    type="button"
                    className="port-slide-link"
                    tabIndex={i === selectedIdx ? 0 : -1}
                    aria-current={i === selectedIdx ? 'step' : undefined}
                    aria-label={`${i + 1}장, ${slide.displayName}`}
                    title={slide.displayName}
                    onClick={() => setActiveSlideIdx(i)}
                  >
                    <span
                      aria-hidden="true"
                      className={`port-thumbnail${slide.isCover ? ' is-cover' : ''}`}
                    >
                      <span className="port-thumbnail-lines"><i /><i /><i /></span>
                      {slide.picture.image_url && <img src={slide.picture.image_url} alt="" loading="lazy" />}
                    </span>
                    <span className="port-slide-link-text">
                      <span className="port-slide-link-index">{i + 1}장</span>
                      <span className="port-slide-link-title">{slide.displayName}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </nav>
        )}

        <div className="port-stage">
          {curSlide && selectedSlide ? (
            <>
              <div className="port-stage-head">
                <h3>{selectedIdx + 1}장 <span>{selectedSlide.kind}</span></h3>
                <div className="port-order-actions" role="group" aria-label="슬라이드 순서와 삭제">
                  <button type="button" className="port-button port-icon-button" disabled={selectedIdx === 0} onClick={() => moveCurrentSlide(-1)} title="앞으로 이동" aria-label="앞으로 이동">
                    <ArrowUp size={16} aria-hidden="true" />
                  </button>
                  <button type="button" className="port-button port-icon-button" disabled={selectedIdx >= slidesDraft.length - 1} onClick={() => moveCurrentSlide(1)} title="뒤로 이동" aria-label="뒤로 이동">
                    <ArrowDown size={16} aria-hidden="true" />
                  </button>
                  <button type="button" className="port-button port-icon-button port-delete-slide" disabled={slidesDraft.length <= 1} onClick={deleteCurrentSlide} title="슬라이드 삭제" aria-label="슬라이드 삭제">
                    <Trash2 size={16} aria-hidden="true" />
                  </button>
                </div>
              </div>

              <div className="port-preview-toolbar">
                <span>편집용 미리보기</span>
                <div className="port-preview-switch" role="group" aria-label="미리보기 크기">
                  {PREVIEW_MODES.map(([mode, label]) => (
                    <button
                      type="button"
                      key={mode}
                      aria-pressed={portPreviewMode === mode}
                      onClick={() => setPortPreviewMode(mode)}
                    >{label}</button>
                  ))}
                </div>
              </div>

              <div className={`port-edit-layout is-${portPreviewMode}`}>
                {portPreviewMode !== 'hidden' && (
                  <figure className="port-preview">
                    <div className="port-preview-board">
                      <div className={`port-sheet${selectedSlide.isCover ? ' is-cover' : ''}${hasPreviewBody ? '' : ' is-title-only'}`}>
                        <div className="port-sheet-inner">
                          <div className="port-sheet-heading">
                            {eyebrow && <div className="port-sheet-eyebrow">{eyebrow}</div>}
                            <div className="port-sheet-title">{selectedSlide.displayName}</div>
                            {previewSubtitle && <div className="port-sheet-subtitle">{previewSubtitle}</div>}
                          </div>
                          {hasPreviewBody && (
                            <div className="port-sheet-content">
                              {(curSlide.metric || curSlide.decision || bullets.length > 0) && (
                                <div className="port-sheet-copy">
                                  {curSlide.metric && <div className="port-sheet-metric">{curSlide.metric}</div>}
                                  {curSlide.decision && <div className="port-sheet-decision">핵심 결정: {curSlide.decision}</div>}
                                  {bullets.length > 0 && <ul>{bullets.map((b: string, i: number) => <li key={i}>{b}</li>)}</ul>}
                                </div>
                              )}
                              {selectedSlide.picture.image_url && (
                                <div className="port-sheet-image">
                                  <img src={selectedSlide.picture.image_url} alt={selectedSlide.picture.image_caption ? '' : '증빙 이미지'} />
                                  {selectedSlide.picture.image_caption && <span>{selectedSlide.picture.image_caption}</span>}
                                </div>
                              )}
                            </div>
                          )}
                          <div className="port-sheet-footer">
                            <span>{previewFootnote}</span>
                            <span>{selectedSlide.printedPage ? `${selectedSlide.printedPage} / ${slides.printedCount}` : 'PDF에 없음'}</span>
                          </div>
                        </div>
                      </div>
                    </div>
                    <figcaption>제출본의 줄바꿈과 쪽 나눔은 PDF 미리보기에서 확인하세요.</figcaption>
                  </figure>
                )}

                <div className="port-fields">
                  <div className="port-fields-grid">
                    <label className="port-field">
                      <span>헤드라인</span>
                      <input
                        ref={titleInputRef}
                        id="port-slide-title-input"
                        className="input"
                        value={curSlide.title || ''}
                        onChange={e => updateCurrentSlide({ title: e.target.value })}
                      />
                    </label>
                    <label className="port-field">
                      <span>부제</span>
                      <input
                        id="port-slide-subtitle-input"
                        className="input"
                        value={curSlide.subtitle || ''}
                        onChange={e => updateCurrentSlide({ subtitle: e.target.value })}
                      />
                    </label>
                    {isProject && (
                      <>
                        <label className="port-field">
                          <span>대표 성과</span>
                          <input
                            id="port-slide-metric-input"
                            className="input"
                            value={curSlide.metric || ''}
                            onChange={e => updateCurrentSlide({ metric: e.target.value })}
                          />
                        </label>
                        <label className="port-field">
                          <span>핵심 선택과 이유</span>
                          <input
                            id="port-slide-decision-input"
                            className="input"
                            value={curSlide.decision || ''}
                            onChange={e => updateCurrentSlide({ decision: e.target.value })}
                          />
                        </label>
                      </>
                    )}
                  </div>

                  {isProject && (
                    <label className="port-field">
                      <span>핵심 내용 <small>한 줄에 하나씩</small></span>
                      <textarea
                        id="port-slide-bullets-input"
                        className="textarea"
                        rows={4}
                        value={(curSlide.bullets || []).join('\n')}
                        onChange={e => updateCurrentSlide({ bullets: e.target.value.split('\n') })}
                      />
                    </label>
                  )}
                </div>
              </div>

              <details className="port-fold">
                <summary>
                  <Paperclip size={15} aria-hidden="true" />
                  {isProject ? '첨부 자료와 꼬리표' : '꼬리표'}
                  <ChevronDown className="port-fold-chevron" size={15} aria-hidden="true" />
                </summary>
                <div className="port-supplement">
                  {isProject && (
                    <div className="port-field">
                      {slideImages.length > 0 || curSlide.image_url ? (
                        <>
                          <label htmlFor="port-slide-image-input">증빙 이미지</label>
                          <select
                            id="port-slide-image-input"
                            className="select"
                            value={pickedImage >= 0 ? String(pickedImage) : curSlide.image_url ? 'previous' : ''}
                            onChange={e => {
                              const choice = e.target.value ? slideImages[Number(e.target.value)] : undefined;
                              const url = choice?.url || '';
                              updateCurrentSlide({
                                image_url: url,
                                image_caption: captionAfterPick(url, curSlide.image_caption, Object.values(imageNamesByUrl)),
                              }, true);
                            }}
                          >
                            {pickedImage < 0 && curSlide.image_url && (
                              <option value="previous" disabled>{hiddenImage ? '연결 범위 밖의 이미지' : '기존 이미지'}</option>
                            )}
                            <option value="">이미지 없음</option>
                            {slideImages.map((img, i) => <option key={img.id} value={i}>{img.label}</option>)}
                          </select>
                        </>
                      ) : <p>이 장에 쓸 수 있는 경험 첨부 이미지가 없어요.</p>}
                    </div>
                  )}
                  <PortfolioSlideExtras
                    key={curSlide.id || selectedIdx}
                    slideKind={curSlide.kind || 'project'}
                    imageUrl={selectedSlide.picture.image_url || ''}
                    imageCaption={curSlide.image_caption || ''}
                    tags={Array.isArray(curSlide.tags) ? curSlide.tags : []}
                    refPdfName={curSlide.ref_pdf_name || ''}
                    refPdfUrl={curSlide.ref_pdf_url || ''}
                    pdfAttachments={allPdfAttachments}
                    onChangeCaption={(cap) => updateCurrentSlide({ image_caption: cap })}
                    onChangeTags={(nextTags) => updateCurrentSlide({ tags: nextTags }, true)}
                    onSelectRefPdf={(name, url) => updateCurrentSlide({ ref_pdf_name: name, ref_pdf_url: url }, true)}
                  />
                </div>
              </details>
            </>
          ) : (
            <div className="port-empty">
              <div className="port-empty-icon"><Layers size={26} strokeWidth={1.55} aria-hidden="true" /></div>
              <h3>아직 슬라이드가 없어요</h3>
            </div>
          )}

          <details className="port-fold">
            <summary>
              <Settings2 size={15} aria-hidden="true" /> 포트폴리오 설정
              <ChevronDown className="port-fold-chevron" size={15} aria-hidden="true" />
            </summary>
            <div className="port-deck-actions">
              {curSlide && (
                <label className="port-deck-theme">
                  테마
                  <select className="select" value={theme} onChange={e => onThemeChange(e.target.value)}>
                    {DECK_THEMES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                </label>
              )}
              <button type="button" className="port-button" disabled={resetBusy} onClick={() => void openDocumentImport('portfolio')}>
                <Copy size={15} aria-hidden="true" /> 다른 지원서에서 가져오기
              </button>
              <button type="button" className="port-button" disabled={resetBusy} onClick={() => void handleScopedDocReset('portfolio')}>
                <RotateCcw size={15} aria-hidden="true" /> 경험으로 다시 채우기
              </button>
            </div>
          </details>
        </div>
      </div>

      <MissingNameBanner name={profile.name} onNotify={onNotify} />
      <KoreanReview text={portfolioOverlapText} kind="portfolio" />
      <OverlapChecker
        outputId={portOut.id}
        text={portfolioOverlapText}
        savedText={portfolioSavedOverlapText}
        docKind="portfolio"
      />
    </div>
  );
};
