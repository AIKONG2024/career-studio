import React, { useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Sparkles, X } from 'lucide-react';
import type { ReferenceDetail } from './ReferencePicker';
import type { ApplicationLevel } from '../../types';
import { isBlankCoverTitle, questionSignals } from '../../utils/companyPoints';
import { comparisonParagraphs, pairGuides, sentenceBeats, readingQuestion, type MyPage, type ParagraphGuide } from './pairPages';
import { sameQuestion } from './compareQuestion';
import './ReadingPair.css';

interface AnalyzedParagraph {
  idx: number;
  text: string;
  sentences: Array<{ idx: number; from: number; end: number; length: number }>;
}

interface SideAnalysis {
  paragraphs: AnalyzedParagraph[];
  beats: Array<{ idx: number; length: number; paraIdx: number }>;
  avgLen: number;
  maxLen: number;
  truncated: boolean;
}

function analyzeSide(text: string, short: boolean, paragraphEnds?: number[]): SideAnalysis {
  if (short) {
    const raw = sentenceBeats(text, 2);
    const part = raw.length === 2 ? text.slice(0, raw[1].end) : text;
    const truncated = part.trimEnd() !== text.trimEnd();
    const beats = raw.map((b, idx) => ({ idx, length: b.length, paraIdx: 0 }));
    const sentences = raw.map((b, idx) => ({ idx, from: b.from, end: b.end, length: b.length }));
    const maxLen = beats.reduce((m, b) => Math.max(m, b.length), 1);
    const avgLen = beats.length ? Math.round(beats.reduce((s, b) => s + b.length, 0) / beats.length) : 0;
    return {
      paragraphs: part.trim() ? [{ idx: 0, text: part, sentences }] : [],
      beats,
      avgLen,
      maxLen,
      truncated,
    };
  }
  const paras = comparisonParagraphs(text, paragraphEnds);
  const paragraphs: AnalyzedParagraph[] = [];
  const beats: Array<{ idx: number; length: number; paraIdx: number }> = [];
  let nextIdx = 0;
  for (let pIdx = 0; pIdx < paras.length; pIdx += 1) {
    const pText = paras[pIdx];
    const raw = sentenceBeats(pText, 16);
    const sentences = raw.map((b) => {
      const idx = nextIdx++;
      beats.push({ idx, length: b.length, paraIdx: pIdx });
      return { idx, from: b.from, end: b.end, length: b.length };
    });
    paragraphs.push({ idx: pIdx, text: pText, sentences });
  }
  const maxLen = beats.reduce((m, b) => Math.max(m, b.length), 1);
  const avgLen = beats.length ? Math.round(beats.reduce((s, b) => s + b.length, 0) / beats.length) : 0;
  return { paragraphs, beats, avgLen, maxLen, truncated: false };
}

function padIdx(n: number): string {
  return String(n + 1).padStart(2, '0');
}

function RhythmTrack({
  tone,
  label,
  analysis,
  activeSent,
  activePara,
  onHoverSent,
}: {
  tone: 'ref' | 'mine';
  label: string;
  analysis: SideAnalysis;
  activeSent: number;
  /** 나란히 보는 문단. 두 글에서 그 문단의 막대가 함께 밝아진다 */
  activePara: number;
  onHoverSent: (idx: number, paraIdx: number) => void;
}) {
  const shown = analysis.beats.slice(0, 14);
  const active = activeSent >= 0 ? analysis.beats.find((b) => b.idx === activeSent) ?? null : null;
  const maxRef = Math.max(analysis.maxLen, 60);
  const ariaDesc =
    `${label} 문장 길이, 공백 제외 ` + shown.map((b) => `${b.length}자`).join(', ');

  return (
    <div
      className={`pair-rhythm-col pair-rhythm-col--${tone}`}
      onPointerLeave={() => onHoverSent(-1, -1)}
    >
      <div className="pair-rhythm-meta">
        <span className="pair-rhythm-name">{label}</span>
        <span className={`pair-rhythm-stat${active ? ' is-live' : ''}`}>
          {/* 문단 안내의 말투 줄은 그 문단 안의 순번이다. 이 줄은 글 전체에서 센 순번이라 섞이지 않게 밝혀 적는다 */}
          {active
            ? `전체 ${active.idx + 1}번째 · ${active.length}자`
            : analysis.beats.length > 0
              ? `평균 ${analysis.avgLen}자 · ${analysis.beats.length}문장`
              : '문장 없음'}
        </span>
      </div>
      <div className="pair-rhythm-bars" role="img" aria-label={ariaDesc} title={ariaDesc}>
        {shown.map((b, i) => {
          const h = Math.max(20, Math.min(100, Math.round((b.length / maxRef) * 100)));
          const isLit = activeSent === b.idx;
          return (
            <span
              key={b.idx}
              className={`pair-rhythm-bar${isLit ? ' is-lit' : ''}${activePara === b.paraIdx ? ' is-near' : ''}`}
              onPointerEnter={() => onHoverSent(b.idx, b.paraIdx)}
            >
              <i style={{ height: `${h}%`, '--i': i } as React.CSSProperties} />
            </span>
          );
        })}
      </div>
    </div>
  );
}

function GuideNote({ guide }: { guide: ParagraphGuide }) {
  return (
    <div className="pair-guide">
      {guide.question && (
        <p className="pair-para-aim"><span>{guide.questionLabel}</span>{guide.question}</p>
      )}
      {guide.facts.length > 0 && (
        <dl className="pair-guide-facts">
          {guide.facts.map(fact => {
            // 문장마다 한 줄씩 받은 말투 차이는 줄을 나눠 모두 보인다.
            const lines = fact.text.split('\n');
            return (
              <div key={fact.label}>
                <dt>{fact.label}</dt>
                <dd>
                  {fact.label === '말투' && fact.text.length > 80 ? (
                    <details className="pair-voice">
                      <summary>문장별 표현</summary>
                      {fact.text.split(' / ').map((group, index) => <p key={index}>{group}</p>)}
                    </details>
                  ) : lines.length > 1
                    ? lines.map((line, i) => <span key={i} className="pair-guide-line">{line}</span>)
                    : fact.text}
                </dd>
              </div>
            );
          })}
        </dl>
      )}
      {guide.caution && <p className="pair-guide-caution">{guide.caution}</p>}
      {guide.history && (
        <details className="pair-guide-history">
          <summary>{guide.history.summary}</summary>
          {guide.history.lines.map(line => <p key={line}>{line}</p>)}
        </details>
      )}
    </div>
  );
}

function Leaf({
  tone,
  title,
  sub,
  analysis,
  short,
  guides,
  hoveredParaIdx,
  onHoverPara,
  activeSent,
  onHoverSent,
}: {
  tone: 'ref' | 'mine';
  title: string;
  sub: string;
  analysis: SideAnalysis;
  short: boolean;
  guides?: (ParagraphGuide | undefined)[];
  hoveredParaIdx: number;
  onHoverPara: (idx: number) => void;
  activeSent: number;
  onHoverSent: (idx: number) => void;
}) {
  const id = useId();
  const shownBeats = analysis.beats.slice(0, short ? 2 : 12);
  const active = activeSent >= 0 ? analysis.beats.find((b) => b.idx === activeSent) ?? null : null;
  const caption = short
    ? shownBeats.map((b) => `${b.length}자`).join(' · ')
    : active
      ? `${active.length}자`
      : `${analysis.paragraphs.length}문단`;

  return (
    <section aria-labelledby={id} className={`pair-leaf pair-leaf--${tone}`}>
      <div className="pair-label">
        <h3 id={id}>{title}</h3>
        <span className="pair-sub">{sub}</span>
        {shownBeats.length > 0 && (
          <span className={`pair-meter${active ? ' is-live' : ''}`}>
            <span className="pair-meter-val">{caption}</span>
          </span>
        )}
      </div>
      <div
        tabIndex={0}
        role="region"
        aria-label={`${title} 본문`}
        className="pair-prose"
        onPointerLeave={() => {
          onHoverPara(-1);
          onHoverSent(-1);
        }}
      >
        {analysis.paragraphs.length > 0 ? (
          <div className="pair-paras">
            {analysis.paragraphs.map((para) => {
              const isSynced = hoveredParaIdx === para.idx;
              return (
                <div
                  key={para.idx}
                  className={`pair-para${isSynced ? ' is-synced' : ''}`}
                  data-para-idx={para.idx}
                  tabIndex={0}
                  onPointerEnter={() => onHoverPara(para.idx)}
                  onFocus={() => onHoverPara(para.idx)}
                  onBlur={() => onHoverPara(-1)}
                >
                  <span className="pair-para-num" aria-hidden="true">
                    {padIdx(para.idx)}
                  </span>
                  <div className="pair-para-copy">
                    {!short && guides?.[para.idx] && <GuideNote guide={guides[para.idx]!} />}
                    <p className="pair-para-text">
                    {para.sentences.length > 0 ? (
                      <>
                        {para.sentences.map((s, sIdx) => (
                          <React.Fragment key={s.idx}>
                            {para.text.slice(sIdx ? para.sentences[sIdx - 1].end : 0, s.from)}
                            <span
                              className={activeSent === s.idx ? 'pair-sentence is-active' : 'pair-sentence'}
                              onPointerEnter={() => {
                                onHoverPara(para.idx);
                                onHoverSent(s.idx);
                              }}
                              onPointerLeave={() => onHoverSent(-1)}
                            >
                              {para.text.slice(s.from, s.end)}
                            </span>
                          </React.Fragment>
                        ))}
                        {para.text.slice(para.sentences[para.sentences.length - 1].end)}
                      </>
                    ) : (
                      para.text
                    )}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="pair-empty">비교할 본문이 아직 없어요.</p>
        )}
        {analysis.truncated && <span className="pair-rest">이하 생략</span>}
      </div>
    </section>
  );
}

export function ReadingPair({
  detail,
  pages,
  level,
  question = '',
  close,
  onMatch,
  onWrite,
  writeText,
}: {
  onMatch?: () => void;
  onWrite?: () => void;
  writeText?: string;
  detail: ReferenceDetail;
  pages: MyPage[];
  question?: string;
  level?: ApplicationLevel;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [index, setIndex] = useState(0);
  const [short, setShort] = useState(false);
  const [hovered, setHovered] = useState({ ref: -1, mine: -1 });
  const [refSentIdx, setRefSentIdx] = useState(-1);
  const [mineSentIdx, setMineSentIdx] = useState(-1);
  const mine = pages[index] || pages[0];
  const outside = useRef(false);

  const refAnalysis = useMemo(() => analyzeSide(detail.answer || '', short, detail.paragraph_ends), [detail.answer, detail.paragraph_ends, short]);
  const mineAnalysis = useMemo(() => analyzeSide(mine?.text || '', short, mine?.paragraphEnds), [mine?.text, mine?.paragraphEnds, short]);

  useLayoutEffect(() => {
    const previous = document.activeElement;
    const dialog = ref.current!;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);

  // 생략·합침이 있으면 화면의 같은 순번 대신 실제로 가져온 문단을 짝짓는다.
  const guides = useMemo(() => pairGuides({
    refCount: refAnalysis.paragraphs.length,
    mineCount: mineAnalysis.paragraphs.length,
    lines: !short && mine?.comparison?.choice === detail.choice ? mine?.comparison?.lines : undefined,
    sequence: short ? undefined : detail.sequence,
    argument: short ? undefined : detail.argument,
    mainQuestion: detail.question,
  }), [detail, mine, short, refAnalysis, mineAnalysis]);
  const hoveredParaIdx = hovered.ref;
  const mineIndex = hovered.mine;
  const hoverRef = (i: number) => setHovered({ ref: i, mine: i < 0 ? -1 : guides.toRef.indexOf(i) });
  const hoverMine = (i: number) => setHovered({ ref: guides.toRef[i] ?? -1, mine: i });

  const refTask = detail.question?.trim() || '';
  const ownTask = isBlankCoverTitle(question) ? '' : question.trim();
  const myTask = ownTask && !(refTask && sameQuestion(refTask, ownTask)) ? ownTask : '';
  const guideNote = short ? ''
    : guides.mine.some(g => g?.questionLabel === '같은 질문으로 읽어 보기')
      ? '예전 초안이라 합격 글의 질문을 읽는 기준으로만 보여 줘요. 이 질문으로 썼다는 기록은 없어요.'
      : !guides.matched && !mine.notice && guides.ref.some(g => g?.question)
        ? '문단별로 맞춰 본 기록이 없어 질문은 합격 글에만 표시해요.' : '';
  const refHeading = detail.company || '고른 합격 글';
  const refSub = [detail.company, detail.pass_year > 0 && `${detail.pass_year}년`].filter(Boolean).join(' · ');
  const ctaLabel = writeText || '이 스타일로 다시 쓰기';

  return (
    <dialog
      ref={ref}
      className={`rp reading-pair${short ? ' first-only' : ''}`}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onPointerDown={(e) => {
        outside.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (outside.current && e.target === e.currentTarget) close();
      }}
    >
      <div className="pair-page">
        <header className="pair-header">
          <button type="button" className="pair-return" onClick={close} aria-label="작성 화면으로 돌아가기">
            <ArrowLeft size={15} aria-hidden="true" />
            <kbd className="rp-kbd pair-kbd" aria-hidden="true">Esc</kbd>
          </button>
          <h2 id={titleId} className="pair-title">
            <span className="pair-title-ref">{refHeading}</span>
            <span className="pair-title-arrow" aria-hidden="true">↔</span>
            <span className="pair-title-mine">{mine.name}</span>
          </h2>
          <div className="pair-header-actions">
            <div className="pair-toggle" role="group" aria-label="읽을 분량" style={{ '--pair-idx': short ? 0 : 1 } as React.CSSProperties}>
              <button
                type="button"
                aria-pressed={short}
                onClick={() => {
                  setShort(true);
                  setHovered({ ref: -1, mine: -1 });
                  setRefSentIdx(-1);
                  setMineSentIdx(-1);
                }}
              >
                첫 두 문장
              </button>
              <button
                type="button"
                aria-pressed={!short}
                onClick={() => {
                  setShort(false);
                  setHovered({ ref: -1, mine: -1 });
                  setRefSentIdx(-1);
                  setMineSentIdx(-1);
                }}
              >
                전체
              </button>
            </div>
            {onWrite && (
              <button type="button" className="pair-head-cta" aria-haspopup="dialog" onClick={onWrite}>
                <Sparkles size={14} aria-hidden="true" />
                <span>{ctaLabel}</span>
              </button>
            )}
            <button type="button" className="pair-close" aria-label="나란히 읽기 닫기" onClick={close}>
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        </header>

        {(refTask || myTask) && (
          <section className="pair-task" aria-label="두 글을 견줄 문항" tabIndex={0}>
            {refTask && <p className="pair-task-main"><span>{myTask ? '합격 글이 답한 문항' : '함께 견줄 문항'}</span>{refTask}</p>}
            {myTask && <p className={refTask ? 'pair-task-mine' : 'pair-task-main'}><span>내 문항</span>{myTask}</p>}
            {guideNote && <p className="pair-task-note">{guideNote}</p>}
          </section>
        )}
        {mine.notice && (
          <div className="pair-reference-notice" role="status">
            {mine.notice}{onWrite && ` ‘${ctaLabel}’를 누르면 지금 고른 구성으로 새 초안을 요청해요.`}
          </div>
        )}
        {pages.length > 1 && (
          <div className="pair-draft-bar">
            <div className="pair-toggle" role="group" aria-label="견주어 볼 초안"
              style={{ '--pair-idx': Math.max(0, pages.indexOf(mine)) } as React.CSSProperties}>
              {pages.map((p, i) => (
                <button
                  type="button"
                  key={p.name}
                  aria-pressed={mine === p}
                  onClick={() => {
                    setIndex(i);
                    setHovered({ ref: -1, mine: -1 });
                    setMineSentIdx(-1);
                  }}
                >
                  {p.name}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="pair-spread">
          <Leaf
            tone="ref"
            title="고른 합격 글"
            sub={refSub}
            analysis={refAnalysis}
            guides={guides.ref}
            short={short}
            hoveredParaIdx={hoveredParaIdx}
            onHoverPara={hoverRef}
            activeSent={refSentIdx}
            onHoverSent={setRefSentIdx}
          />
          <Leaf
            tone="mine"
            title={mine.name}
            sub={short ? '첫머리' : '전문'}
            analysis={mineAnalysis}
            guides={guides.mine}
            short={short}
            hoveredParaIdx={mineIndex}
            onHoverPara={hoverMine}
            activeSent={mineSentIdx}
            onHoverSent={setMineSentIdx}
          />
        </div>

        <div className="pair-rhythm-strip" aria-label="두 글의 문장 길이 리듬 비교">
          <RhythmTrack
            tone="ref"
            label="합격 글 리듬"
            analysis={refAnalysis}
            activeSent={refSentIdx}
            activePara={hoveredParaIdx}
            onHoverSent={(sIdx, pIdx) => {
              setRefSentIdx(sIdx);
              hoverRef(pIdx);
            }}
          />
          <RhythmTrack
            tone="mine"
            label={`${mine.name} 리듬`}
            analysis={mineAnalysis}
            activeSent={mineSentIdx}
            activePara={mineIndex}
            onHoverSent={(sIdx, pIdx) => {
              setMineSentIdx(sIdx);
              hoverMine(pIdx);
            }}
          />
        </div>

        <footer className="pair-footer">
          <div className="pair-footer-copy">
            <strong>{guides.mine.some(g => g?.question)
              ? '문단마다 적힌 질문에 내 근거로 답했는지 살펴보세요.'
              : readingQuestion(level, short, questionSignals(refTask || question))}</strong>
            {!short && (
              <span className="pair-sync-hint">
                {hoveredParaIdx >= 0
                  ? mineIndex < 0
                    ? guides.matched ? '내 초안에서 따로 두지 않은 문단이에요.' : `${mine.name}에는 같은 순번의 문단이 없어요.`
                    : `합격 글 ${padIdx(hoveredParaIdx)}문단과 ${mine.name} ${padIdx(mineIndex)}문단을 보고 있어요`
                  : mineIndex >= 0
                    ? guides.matched ? '합격 글에 짝이 되는 문단이 없어요.' : '합격 글에는 같은 순번의 문단이 없어요.'
                    : guides.matched
                      ? '문단을 짚으면 두 글의 짝이 되는 문단이 함께 밝아져요'
                      : '문단을 짚으면 같은 순번의 문단이 함께 밝아져요. 내용까지 맞춰 본 짝은 아니에요'}
              </span>
            )}
          </div>
          {onMatch && <button type="button" className="pair-match" onClick={onMatch}>문단별 근거 맞추기</button>}
          {onWrite && (
            <button type="button" className="example-write" aria-haspopup="dialog" onClick={onWrite}>
              <Sparkles size={15} aria-hidden="true" />
              <span>{ctaLabel}</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          )}
        </footer>
      </div>
    </dialog>
  );
}
