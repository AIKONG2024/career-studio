import React, { useMemo } from 'react';
import {
  ArrowRight,
  ArrowRightLeft,
  CheckCircle2,
  Copy,
  Info,
  Link2,
  Link2Off,
  MinusCircle,
  Pencil,
  PlusCircle,
  Star,
} from 'lucide-react';
import type { SourceItem } from '../types';
import {
  buildResumeImportDiff,
  type ExperienceDiffStatus,
  type ResumeExperienceDiffItem,
  type ResumeImportCandidate,
} from '../utils/importPreview';
import './DocImportDiff.css';

interface Props {
  currentSnapshot?: ResumeImportCandidate | null;
  candidate: ResumeImportCandidate;
  currentContent: Record<string, any>;
  currentCompany: string;
  sources: SourceItem[];
}

function statusLabel(item: ResumeExperienceDiffItem): string {
  if (item.status === 'added') return '새로 포함';
  if (item.status === 'removed') {
    return item.beforeIndex ? `빠짐 · 원래 ${item.beforeIndex}번` : '빠짐';
  }
  if (item.status === 'moved_and_changed') {
    if (item.beforeIndex && item.afterIndex && item.beforeIndex !== item.afterIndex) {
      return `순서·내용 바뀜 (${item.beforeIndex}번 → ${item.afterIndex}번)`;
    }
    return '대표·내용 바뀜';
  }
  if (item.status === 'moved') {
    if (item.beforeIndex && item.afterIndex && item.beforeIndex !== item.afterIndex) {
      return `순서 바뀜 (${item.beforeIndex}번 → ${item.afterIndex}번)`;
    }
    return '대표 배치 바뀜';
  }
  if (item.status === 'changed') return '내용 바뀜';
  return '그대로';
}

function StatusIcon({ status }: { status: ExperienceDiffStatus }) {
  if (status === 'added') return <PlusCircle size={12} aria-hidden="true" className="did-ico-ok" />;
  if (status === 'removed') return <MinusCircle size={12} aria-hidden="true" className="did-ico-bad" />;
  if (status === 'moved' || status === 'moved_and_changed') {
    return <ArrowRightLeft size={12} aria-hidden="true" className="did-ico-accent" />;
  }
  if (status === 'changed') return <Pencil size={12} aria-hidden="true" className="did-ico-accent" />;
  return <CheckCircle2 size={12} aria-hidden="true" className="did-ico-mute" />;
}

const BulletListPreview: React.FC<{
  bullets: string[];
  explicitEmpty: boolean;
  emptyText?: string;
}> = ({ bullets, explicitEmpty, emptyText = '작성된 문장이 없어요.' }) => {
  if (bullets.length === 0) {
    return (
      <div className="did-empty-cell">
        {explicitEmpty ? '직접 비워 둔 칸 (문장 없음)' : emptyText}
      </div>
    );
  }
  return (
    <ul className="did-bullet-list">
      {bullets.map((line, idx) => (
        <li key={`${idx}:${line.slice(0, 24)}`}>{line}</li>
      ))}
    </ul>
  );
};

export const DocImportDiff: React.FC<Props> = ({
  currentSnapshot,
  candidate,
  currentContent,
  currentCompany,
  sources,
}) => {
  const diff = useMemo(
    () =>
      buildResumeImportDiff({
        currentSnapshot,
        candidate,
        currentContent,
        currentCompany,
        sources,
      }),
    [currentSnapshot, candidate, currentContent, currentCompany, sources]
  );

  const {
    targetComparison,
    linkBoundary,
    leadComparison,
    textFieldDiffs,
    experienceDiff,
    excludedRetained,
    legacyNotices,
    hasAnyContentChange,
  } = diff;

  return (
    <div className="did-wrap">
      {/* 1. 가져올 곳 vs 지금 쓰는 곳 (회사 · 직무 · 지원 구분) */}
      <section className="did-card did-context-card" aria-label="지원할 곳 비교">
        <div className="did-context-grid">
          <div className="did-context-col is-from">
            <span className="did-mini-tag is-new">가져올 곳</span>
            <div className="did-context-name">
              <strong>{targetComparison.from.company}</strong>
              {targetComparison.from.applicationLevelLabel && (
                <span className="did-pill is-accent">{targetComparison.from.applicationLevelLabel}</span>
              )}
            </div>
            <div className="did-context-role">
              {targetComparison.from.role || '직무 미입력'}
            </div>
          </div>

          <div className="did-context-arrow" aria-hidden="true">
            <ArrowRight size={15} />
          </div>

          <div className="did-context-col is-to">
            <span className="did-mini-tag">지금 쓰는 곳 (회사·직무 유지)</span>
            <div className="did-context-name">
              <strong>{targetComparison.to.company}</strong>
              {targetComparison.to.applicationLevelLabel && (
                <span className="did-pill">{targetComparison.to.applicationLevelLabel}</span>
              )}
            </div>
            <div className="did-context-role">
              {targetComparison.to.role || '직무 미입력'}
            </div>
          </div>
        </div>

        <p className="did-context-note">
          이력서 본문과 경험 순서만 가져와요. 지금 지원할 곳의 회사 이름, 직무, 지원 구분은 바뀌지 않아요.
        </p>

        {targetComparison.contextHints.length > 0 && (
          <ul className="did-hint-list">
            {targetComparison.contextHints.map((hint) => (
              <li key={hint}>{hint}</li>
            ))}
          </ul>
        )}
      </section>

      {/* 2. 복사와 원자료 연결은 다름 안내 */}
      <section className="did-card did-boundary-card" aria-label="복사와 원자료 연결 안내">
        <div className="did-boundary-head">
          <Copy size={14} aria-hidden="true" className="did-ico-accent" />
          <strong>글 복사와 원자료 연결은 달라요</strong>
        </div>
        <ul className="did-boundary-list">
          <li>
            이력서의 제목·요약·역량·경험 문장과 순서만 독립 복사해요. 원래 지원할 곳과 이 곳의 자소서·포트폴리오는 바뀌지 않아요.
          </li>
          <li>
            이 지원할 곳에 연결해 둔 원자료(경험 목록)도 자동으로 바뀌지 않아요.
          </li>
          {linkBoundary.hasLinkInfo && linkBoundary.unlinkedIncomingIds.length > 0 && (
            <li className="did-boundary-emphasis">
              가져올 경험 중 <strong>{linkBoundary.unlinkedIncomingIds.length}개</strong>는 이 지원할 곳에 아직 연결되지 않았어요. 이력서 본문과 인쇄 순서에는 그대로 실리지만 원자료로 자동 연결되지는 않아요.
            </li>
          )}
          {linkBoundary.hasLinkInfo && linkBoundary.removedLinkedIds.length > 0 && (
            <li>
              이력서에서 빠지는 경험 중 <strong>{linkBoundary.removedLinkedIds.length}개</strong>는 이 지원할 곳의 원자료 연결은 그대로 남아요.
            </li>
          )}
        </ul>
      </section>

      {/* 구판 / fallback 안내 */}
      {legacyNotices.length > 0 && (
        <div className="did-info-box" role="status">
          <Info size={14} aria-hidden="true" className="did-ico-accent" />
          <div className="did-info-lines">
            {legacyNotices.map((notice) => (
              <p key={notice}>{notice}</p>
            ))}
          </div>
        </div>
      )}

      {/* 변경점 없음 안내 */}
      {!hasAnyContentChange && (
        <div className="did-same-state" role="status">
          지금 이력서와 제목, 요약, 역량, 대표 배치, 포함 경험이 모두 같아요.
        </div>
      )}

      {/* 3. 대표 경험 배치 비교 */}
      {(leadComparison.currentLeadId || leadComparison.incomingLeadId || experienceDiff.incomingCount > 0) && (
        <section className="did-card did-lead-card" aria-label="대표 경험 배치 비교">
          <div className="did-block-head">
            <span className="did-block-title">
              <Star size={14} aria-hidden="true" className="did-ico-accent" /> 대표 경험 배치
            </span>
            <span className={`did-pill ${leadComparison.changed ? 'is-accent' : ''}`}>
              {leadComparison.changed ? '대표 바뀜' : '그대로'}
            </span>
          </div>

          <div className="did-two-col">
            <div className="did-col">
              <span className="did-mini-tag">지금 대표 경험</span>
              <div className={leadComparison.currentLeadId ? 'did-col-val' : 'did-empty-cell'}>
                {leadComparison.currentLeadTitle || '지정 안 함'}
              </div>
            </div>
            <div className="did-col is-new">
              <span className="did-mini-tag is-new">가져올 대표 경험</span>
              <div className={leadComparison.incomingLeadId ? 'did-col-val did-lead-row' : 'did-empty-cell'}>
                {leadComparison.incomingLeadId ? (
                  <>
                    <strong>{leadComparison.incomingLeadTitle}</strong>
                    {leadComparison.incomingLeadIndex !== null && (
                      <span className="did-pill is-accent">맨 앞 {leadComparison.incomingLeadIndex}번 배치</span>
                    )}
                  </>
                ) : (
                  '지정 안 함'
                )}
              </div>
            </div>
          </div>

          {linkBoundary.unlinkedLead && (
            <p className="did-sub-note">
              가져온 대표 경험은 이 지원할 곳의 원자료로 자동 연결되지 않아도 이력서와 인쇄의 첫 자리에 그대로 놓여요.
            </p>
          )}
        </section>
      )}

      {/* 4. 제목 · 핵심 요약 · 보여 줄 점 · 핵심 역량 비교 */}
      {textFieldDiffs.length > 0 && (
        <section className="did-fields-wrap" aria-label="제목과 요약, 역량 변경점">
          {textFieldDiffs.map((field) => (
            <div className="did-card did-field-card" key={field.key}>
              <div className="did-block-head">
                <span className="did-block-title">{field.label}</span>
                {field.afterEmpty && <span className="did-pill is-warn">빈칸으로 바뀜</span>}
              </div>

              <div className="did-two-col">
                <div className="did-col">
                  <span className="did-mini-tag">지금 이력서</span>
                  <div className={field.beforeEmpty ? 'did-empty-cell' : 'did-col-val'}>
                    {field.beforeEmpty ? '비어 있음' : field.before}
                  </div>
                </div>
                <div className="did-col is-new">
                  <span className="did-mini-tag is-new">가져올 이력서</span>
                  <div className={field.afterEmpty ? 'did-empty-cell' : 'did-col-val'}>
                    {field.afterEmpty ? '비어 있음 (직접 비워 둔 칸)' : field.after}
                  </div>
                </div>
              </div>

              {field.key === 'skills' &&
                ((field.addedItems && field.addedItems.length > 0) ||
                  (field.removedItems && field.removedItems.length > 0)) && (
                  <div className="did-skill-delta">
                    {field.addedItems && field.addedItems.length > 0 && (
                      <span className="did-pill is-ok">추가: {field.addedItems.join(', ')}</span>
                    )}
                    {field.removedItems && field.removedItems.length > 0 && (
                      <span className="did-pill is-bad">빠짐: {field.removedItems.join(', ')}</span>
                    )}
                  </div>
                )}

              {field.note && <p className="did-sub-note">{field.note}</p>}
            </div>
          ))}
        </section>
      )}

      {/* 5. 실제 포함될 경험 순서 & 빠질 경험 */}
      <section className="did-card did-exp-section" aria-label="포함될 경험과 빠질 경험 비교">
        <div className="did-exp-summary" role="status">
          <strong>
            포함 경험: 지금 {experienceDiff.currentCount}개 → 가져오면 {experienceDiff.incomingCount}개
          </strong>
          <div className="did-chip-row">
            {experienceDiff.counts.added > 0 && (
              <span className="did-pill is-ok">
                <PlusCircle size={12} aria-hidden="true" /> 새로 포함 {experienceDiff.counts.added}개
              </span>
            )}
            {experienceDiff.counts.removed > 0 && (
              <span className="did-pill is-bad">
                <MinusCircle size={12} aria-hidden="true" /> 빠짐 {experienceDiff.counts.removed}개
              </span>
            )}
            {experienceDiff.counts.reordered > 0 && (
              <span className="did-pill is-accent">
                <ArrowRightLeft size={12} aria-hidden="true" /> 순서·대표 바뀜 {experienceDiff.counts.reordered}개
              </span>
            )}
            {experienceDiff.counts.textChanged > 0 && (
              <span className="did-pill is-accent">
                <Pencil size={12} aria-hidden="true" /> 문장 바뀜 {experienceDiff.counts.textChanged}개
              </span>
            )}
          </div>
        </div>

        {/* 5-1. 가져온 뒤 실제 포함될 경험 (최종 순서 그대로) */}
        <div className="did-sub-heading">
          가져온 뒤 이력서에 포함될 경험 ({experienceDiff.included.length}개)
        </div>
        {experienceDiff.included.length === 0 ? (
          <div className="did-empty-cell">가져올 이력서에 포함된 경험이 없어요.</div>
        ) : (
          <ol className="did-exp-list">
            {experienceDiff.included.map((item) => {
              const showBeforeAfter = item.status === 'changed' || item.status === 'moved_and_changed';
              return (
                <li
                  key={item.sourceId}
                  className={`did-exp-item is-${item.status}`}
                >
                  <div className="did-exp-head">
                    <div className="did-exp-head-main">
                      <span className={`did-order-badge ${item.isLead ? 'is-lead' : ''}`}>
                        {item.isLead && <Star size={11} aria-hidden="true" fill="currentColor" />}
                        {item.isLead ? `대표 · ${item.afterIndex}번` : `${item.afterIndex}번`}
                      </span>
                      <span className="did-exp-title">{item.title}</span>
                      {item.meta && <span className="did-exp-meta">{item.meta}</span>}
                    </div>
                    <div className="did-exp-badges">
                      <span className={`did-pill is-status-${item.status}`}>
                        <StatusIcon status={item.status} /> {statusLabel(item)}
                      </span>
                      {item.excludedInCurrent && (
                        <span className="did-pill">지금은 제외됨</span>
                      )}
                      {item.linkedToDestination === false && (
                        <span className="did-pill is-warn">
                          <Link2Off size={11} aria-hidden="true" /> 본문만 복사 · 원자료 미연결
                        </span>
                      )}
                      {item.linkedToDestination === true && (
                        <span className="did-pill">
                          <Link2 size={11} aria-hidden="true" /> 원자료 연결됨
                        </span>
                      )}
                    </div>
                  </div>

                  {showBeforeAfter ? (
                    <div className="did-two-col">
                      <div className="did-col">
                        <span className="did-mini-tag">지금 문장</span>
                        <BulletListPreview
                          bullets={item.beforeBullets}
                          explicitEmpty={item.beforeExplicitEmpty}
                        />
                      </div>
                      <div className="did-col is-new">
                        <span className="did-mini-tag is-new">가져올 문장</span>
                        <BulletListPreview
                          bullets={item.afterBullets}
                          explicitEmpty={item.afterExplicitEmpty}
                        />
                      </div>
                    </div>
                  ) : (
                    <div className={`did-single-col ${item.status === 'added' ? 'is-new' : ''}`}>
                      <BulletListPreview
                        bullets={item.afterBullets}
                        explicitEmpty={item.afterExplicitEmpty}
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        )}

        {/* 5-2. 지금 이력서에서 빠질 경험 */}
        {experienceDiff.removed.length > 0 && (
          <>
            <div className="did-sub-heading is-removed">
              지금 이력서에서 빠질 경험 ({experienceDiff.removed.length}개)
            </div>
            <ul className="did-exp-list">
              {experienceDiff.removed.map((item) => (
                <li key={item.sourceId} className="did-exp-item is-removed">
                  <div className="did-exp-head">
                    <div className="did-exp-head-main">
                      {item.wasLead && (
                        <span className="did-pill">
                          <Star size={11} aria-hidden="true" /> 원래 대표
                        </span>
                      )}
                      <span className="did-exp-title">{item.title}</span>
                      {item.meta && <span className="did-exp-meta">{item.meta}</span>}
                    </div>
                    <div className="did-exp-badges">
                      <span className="did-pill is-bad">
                        <MinusCircle size={12} aria-hidden="true" /> {statusLabel(item)}
                      </span>
                      {item.excludedInIncoming && (
                        <span className="did-pill">가져올 이력서에서 제외됨</span>
                      )}
                      {item.linkedToDestination === true && (
                        <span className="did-pill">
                          <Link2 size={11} aria-hidden="true" /> 원자료 연결 유지
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="did-single-col">
                    <BulletListPreview
                      bullets={item.beforeBullets}
                      explicitEmpty={item.beforeExplicitEmpty}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}

        {/* 5-3. 제외 상태가 유지되는 경험 안내 (제외 본문 노출 없음) */}
        {excludedRetained.count > 0 && (
          <p className="did-excluded-note">
            이력서에서 뺀 경험 {excludedRetained.count}개는 가져온 뒤에도 제외된 상태로 유지돼요
            {excludedRetained.titles.length > 0 ? ` (${excludedRetained.titles.join(', ')})` : ''}.
          </p>
        )}
      </section>
    </div>
  );
};
