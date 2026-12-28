import { useEffect, useId, useMemo, useState } from 'react';
import { ArrowRight, Check, ExternalLink, Link2, Plus, X } from 'lucide-react';
import type { RequirementCoverage, SourceItem, TargetItem } from '../../types';
import {
  buildSourceEvidence,
  findCandidateSources,
  findPostingExcerpt,
  type PostingCheck,
  type SourceEvidence,
} from './evidenceMatch';
import { Activity } from '../motion/Activity';
import './EvidenceMap.css';

const POSTING_LABEL: Record<PostingCheck['status'], string> = {
  exact: '공고 원문 일치',
  partial: '공고 원문 관련 구절',
  unverified: '공고 원문에서 그대로 찾지 못함 · AI 정리',
  no_posting: '공고 원문 없음 · AI 정리',
};

type CardOrigin = 'ai' | 'match';

interface RowCardEntry {
  evidence: SourceEvidence;
  origin: CardOrigin;
  linked: boolean;
}

export interface EvidenceMapProps {
  target: TargetItem;
  sources: SourceItem[];
  onLink: (sourceId: string) => Promise<void>;
  onOpen: (sourceId: string) => void;
  onWrite: () => void;
  onUnlink?: (sourceId: string) => Promise<void>;
  onGoSources?: () => void;
  onOpenSourcePicker?: () => void;
  onOpenPosting?: () => void;
  hideWriteButton?: boolean;
}

function EvidenceCard({
  entry,
  busy,
  canUnlink,
  onToggle,
  onOpen,
}: {
  entry: RowCardEntry;
  busy: boolean;
  canUnlink: boolean;
  onToggle: (source: SourceItem, nextLink: boolean) => void;
  onOpen: (sourceId: string) => void;
}) {
  const { evidence, origin, linked } = entry;
  const { source, quotes, verifiedNumbers, hasHiddenNumbers, matchedTerms } = evidence;
  const meta = [source.org, source.period].filter((v) => v && v.trim()).join(' · ');
  const name = source.title || '제목 없는 경험';

  const cardClass = linked
    ? 'ev-source is-linked'
    : origin === 'ai'
      ? 'ev-source is-ai'
      : 'ev-source is-match';

  return (
    <div className={cardClass}>
      <div className="ev-source-head">
        <div className="ev-source-title-wrap">
          <div className="ev-badges">
            {linked ? (
              <span className="ev-badge is-linked">내가 연결함</span>
            ) : origin === 'ai' ? (
              <span className="ev-badge is-ai">AI 추천</span>
            ) : (
              <span className="ev-badge is-match">표현 겹침</span>
            )}
            {linked && origin === 'ai' && (
              <span className="ev-badge is-subtle">AI 추천 포함</span>
            )}
          </div>
          <strong className="ev-source-title">{name}</strong>
          {meta && <span className="ev-meta">{meta}</span>}
        </div>
        <div className="ev-actions">
          <button
            type="button"
            className="ev-btn"
            aria-label={`${name} 원본 보기`}
            onClick={() => onOpen(source.id)}
          >
            <ExternalLink size={12} aria-hidden="true" /> 원본
          </button>
          {linked ? (
            canUnlink ? (
              <button
                type="button"
                className="ev-btn ev-btn-remove"
                disabled={busy}
                aria-busy={busy}
                aria-pressed={true}
                aria-label={`${name} 연결 제외`}
                onClick={() => onToggle(source, false)}
              >
                {busy ? <Activity variant="button" label="빼는 중" /> : <><X size={12} aria-hidden="true" /> 제외</>}
              </button>
            ) : (
              <span className="ev-btn ev-btn-static" aria-label={`${name} 연결됨`}>
                <Check size={12} aria-hidden="true" /> 연결됨
              </span>
            )
          ) : (
            <button
              type="button"
              className="ev-btn ev-btn-solid"
              disabled={busy}
              aria-busy={busy}
              aria-pressed={false}
              aria-label={`${name} 연결`}
              onClick={() => onToggle(source, true)}
            >
              {busy ? <Activity variant="button" label="연결 중" /> : <><Link2 size={12} aria-hidden="true" /> 연결</>}
            </button>
          )}
        </div>
      </div>
      {matchedTerms && matchedTerms.length > 0 && (
        <p className="ev-terms">겹친 표현 · {matchedTerms.join(', ')}</p>
      )}
      {quotes.length > 0 ? (
        <dl className="ev-quotes">
          {quotes.map((q) => (
            <div key={q.label} className="ev-quote-row">
              <dt>{q.label}</dt>
              <dd>{q.text}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="ev-muted">상황·행동·결과 칸이 아직 비어 있어요.</p>
      )}
      {verifiedNumbers.length > 0 && (
        <p className="ev-verified-nums">확인된 숫자 · {verifiedNumbers.join(' · ')}</p>
      )}
      {hasHiddenNumbers && (
        <p className="ev-num-warn">확인 전 숫자는 가렸어요. 원본에서 확인한 뒤 써 주세요.</p>
      )}
    </div>
  );
}

export function EvidenceMap({
  target,
  sources,
  onLink,
  onOpen,
  onWrite,
  onUnlink,
  onGoSources,
  onOpenSourcePicker,
  onOpenPosting,
  hideWriteButton = false,
}: EvidenceMapProps) {
  const headingId = useId();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState('');

  useEffect(() => {
    setBusyId(null);
    setStatusNote('');
  }, [target.id]);

  const byId = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources]);

  const linkedIds = useMemo(
    () => new Set<string>(target.linked_source_ids || []),
    [target.linked_source_ids],
  );

  const linkedSources = useMemo(() => {
    const seen = new Set<string>();
    const list: SourceItem[] = [];
    for (const id of target.linked_source_ids || []) {
      if (seen.has(id)) continue;
      const found = byId.get(id);
      if (found) {
        seen.add(id);
        list.push(found);
      }
    }
    return list;
  }, [target.linked_source_ids, byId]);

  const unlinkedAiRecommended = useMemo(() => {
    const breakdown = target.intel?.posting_breakdown;
    const rawIds: string[] = [
      ...(target.intel?.strategy?.recommended_source_ids || []),
      ...(breakdown?.must_haves || []).map((i) => (typeof i === 'string' ? '' : i?.source_id || '')),
      ...(breakdown?.nice_to_haves || []).map((i) => (typeof i === 'string' ? '' : i?.source_id || '')),
    ];
    const seen = new Set<string>();
    const list: SourceItem[] = [];
    for (const id of rawIds) {
      if (!id || seen.has(id) || linkedIds.has(id)) continue;
      const found = byId.get(id);
      if (found) {
        seen.add(id);
        list.push(found);
      }
    }
    return list;
  }, [target.intel, linkedIds, byId]);

  const coverageByReq = useMemo(() => {
    const map = new Map<string, RequirementCoverage>();
    for (const c of target.requirement_coverage || []) {
      const k = (c.text || '').trim();
      if (k && !map.has(k)) map.set(k, c);
    }
    return map;
  }, [target.requirement_coverage]);

  const rows = useMemo(() => {
    const breakdown = target.intel?.posting_breakdown;
    if (!breakdown) return [];
    const items = [
      ...(breakdown.must_haves || []).map((i) => ({ raw: i, tier: '필수' as const })),
      ...(breakdown.nice_to_haves || []).map((i) => ({ raw: i, tier: '우대' as const })),
    ];
    return items.flatMap(({ raw, tier }, idx) => {
      const obj = typeof raw === 'string' ? { text: raw, source_id: '', evidence: '' } : raw || { text: '' };
      const text = String(obj.text || '').trim();
      if (!text) return [];
      const designatedSource = obj.source_id ? byId.get(obj.source_id) : undefined;
      const candidates = sources.length > 0 ? findCandidateSources(text, sources, linkedIds) : [];

      const cards: RowCardEntry[] = [];
      const seenCardIds = new Set<string>();

      if (designatedSource) {
        seenCardIds.add(designatedSource.id);
        cards.push({
          evidence: buildSourceEvidence(designatedSource),
          origin: 'ai',
          linked: linkedIds.has(designatedSource.id),
        });
      }

      for (const cand of candidates) {
        if (seenCardIds.has(cand.source.id)) continue;
        const isLinked = linkedIds.has(cand.source.id);
        if (designatedSource && !isLinked) continue;
        seenCardIds.add(cand.source.id);
        cards.push({
          evidence: cand,
          origin: 'match',
          linked: isLinked,
        });
      }

      cards.sort((a, b) => Number(b.linked) - Number(a.linked));

      const cov = coverageByReq.get(text);
      const questions = cov?.questions || [];

      return [
        {
          key: `${tier}-${idx}-${text.slice(0, 24)}`,
          tier,
          text,
          aiNote: String(obj.evidence || '').trim(),
          posting: findPostingExcerpt(target.posting_text || '', text),
          cards,
          hasLinked: cards.some((c) => c.linked),
          questions,
        },
      ];
    });
  }, [target.intel, target.posting_text, sources, byId, linkedIds, coverageByReq]);

  if (!target.intel) return null;
  if (rows.length === 0 && linkedSources.length === 0 && unlinkedAiRecommended.length === 0) {
    return null;
  }

  const handleToggle = async (source: SourceItem, nextLink: boolean) => {
    if (busyId) return;
    if (!nextLink && !onUnlink) return;
    setBusyId(source.id);
    setStatusNote('');
    const title = source.title || '선택한 경험';
    try {
      if (nextLink) {
        await onLink(source.id);
        setStatusNote(`'${title}' 경험을 연결했어요.`);
      } else {
        await onUnlink!(source.id);
        setStatusNote(`'${title}' 경험을 연결에서 뺐어요.`);
      }
    } catch {
      setStatusNote(
        nextLink
          ? '경험을 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.'
          : '경험 연결을 빼지 못했어요. 잠시 뒤 다시 시도해 주세요.',
      );
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="ev-map" aria-labelledby={headingId}>
      <header className="ev-head">
        <div>
          <h2 id={headingId} className="ev-title">공고 요건과 내 실제 근거</h2>
          <p className="ev-subtitle">
            공고 원문과 내 경험을 나란히 확인하고, 서류에 쓸 근거만 직접 연결해요.
          </p>
        </div>
        {!hideWriteButton && linkedIds.size > 0 && (
          <button type="button" className="ev-btn ev-btn-accent" onClick={onWrite}>
            서류 작성 <ArrowRight size={13} aria-hidden="true" />
          </button>
        )}
      </header>

      <div className="ev-live" role="status" aria-live="polite">
        {statusNote}
      </div>

      {/* 내 선택(연결됨)과 AI 추천(미연결) 분리 표시 */}
      <div className="ev-selection-board">
        <div className="ev-sel-group is-mine">
          <div className="ev-sel-label">
            <strong>내가 연결한 경험</strong>
            <span>{linkedSources.length}개</span>
          </div>
          {linkedSources.length > 0 ? (
            <ul className="ev-chip-list">
              {linkedSources.map((src) => {
                const name = src.title || '제목 없는 경험';
                const busy = busyId === src.id;
                return (
                  <li key={src.id} className="ev-sel-chip is-mine">
                    <button
                      type="button"
                      className="ev-chip-open"
                      aria-label={`${name} 원본 보기`}
                      onClick={() => onOpen(src.id)}
                    >
                      {name}
                    </button>
                    {onUnlink && (
                      <button
                        type="button"
                        className="ev-chip-act"
                        disabled={busy}
                        aria-busy={busy}
                        aria-label={`${name} 연결 제외`}
                        onClick={() => void handleToggle(src, false)}
                      >
                        {busy ? <Activity variant="button" label="빼는 중" /> : <><X size={12} aria-hidden="true" /><span>제외</span></>}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="ev-sel-empty">
              아직 연결한 경험이 없어요. 아래에서 맞는 경험을 고르거나 직접 찾아 연결해 주세요.
            </p>
          )}
        </div>

        {unlinkedAiRecommended.length > 0 && (
          <div className="ev-sel-group is-ai">
            <div className="ev-sel-label">
              <strong>AI 추천 경험</strong>
              <span>미연결 {unlinkedAiRecommended.length}개 · 확인 후 직접 연결</span>
            </div>
            <ul className="ev-chip-list">
              {unlinkedAiRecommended.map((src) => {
                const name = src.title || '제목 없는 경험';
                const busy = busyId === src.id;
                return (
                  <li key={src.id} className="ev-sel-chip is-ai">
                    <button
                      type="button"
                      className="ev-chip-open"
                      aria-label={`${name} 원본 보기`}
                      onClick={() => onOpen(src.id)}
                    >
                      {name}
                    </button>
                    <button
                      type="button"
                      className="ev-chip-act is-add"
                      disabled={busy}
                      aria-busy={busy}
                      aria-label={`${name} 연결`}
                      onClick={() => void handleToggle(src, true)}
                    >
                      {busy ? <Activity variant="button" label="연결 중" /> : <><Plus size={12} aria-hidden="true" /><span>연결</span></>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>

      {sources.length === 0 && (
        <div className="ev-no-sources">
          <div>
            <strong>아직 적어 둔 내 경험이 없어요.</strong>
            <p>경험을 하나 이상 적어 두면 공고 요건과 바로 연결할 수 있어요.</p>
          </div>
          {onGoSources && (
            <button type="button" className="ev-btn ev-btn-solid" onClick={onGoSources}>
              내 경험 적으러 가기
            </button>
          )}
        </div>
      )}

      {rows.length > 0 && (
        <table className="ev-table">
          <thead>
            <tr>
              <th scope="col">공고 요건과 원문</th>
              <th scope="col">내 실제 근거</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className={`ev-row${row.hasLinked ? ' is-covered' : ''}`}>
                <td>
                  <div className="ev-req-top">
                    <span className={`ev-tier${row.tier === '필수' ? ' is-must' : ''}`}>
                      {row.tier}
                    </span>
                    <span className="ev-req-text">{row.text}</span>
                  </div>
                  <div className={`ev-posting is-${row.posting.status}`}>
                    <div className="ev-posting-bar">
                      <span className="ev-posting-label">{POSTING_LABEL[row.posting.status]}</span>
                      {row.posting.status === 'no_posting' && onOpenPosting && (
                        <button type="button" className="ev-inline-link" onClick={onOpenPosting}>
                          원문 넣기
                        </button>
                      )}
                    </div>
                    {(row.posting.status === 'exact' || row.posting.status === 'partial') && (
                      <blockquote className="ev-excerpt">
                        {row.posting.before}
                        <mark>{row.posting.match}</mark>
                        {row.posting.after}
                      </blockquote>
                    )}
                  </div>
                  {row.aiNote && (
                    <p className="ev-ai-note">
                      <span>AI 메모</span> {row.aiNote}
                    </p>
                  )}
                  {row.questions.length > 0 && (
                    <p className="ev-used-q">
                      서류 문항 {row.questions.join(', ')}에서 쓰는 중
                    </p>
                  )}
                </td>
                <td>
                  {row.cards.length > 0 ? (
                    <div className="ev-candidates">
                      {row.cards.map((entry) => (
                        <EvidenceCard
                          key={entry.evidence.source.id}
                          entry={entry}
                          busy={busyId === entry.evidence.source.id}
                          canUnlink={Boolean(onUnlink)}
                          onToggle={(src, next) => void handleToggle(src, next)}
                          onOpen={onOpen}
                        />
                      ))}
                    </div>
                  ) : (
                    <div className="ev-none">
                      <strong>연결된 근거 없음</strong>
                      <span>
                        {sources.length === 0
                          ? '내 경험을 먼저 적으면 여기서 연결할 수 있어요.'
                          : '자동으로 겹친 경험이 없어요. 맞는 경험이 있다면 직접 골라 연결해 주세요.'}
                      </span>
                      {sources.length > 0 && onOpenSourcePicker && (
                        <div>
                          <button type="button" className="ev-btn" onClick={onOpenSourcePicker}>
                            다른 경험 고르기
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
