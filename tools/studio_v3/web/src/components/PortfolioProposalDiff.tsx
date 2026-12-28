import React, { useMemo } from 'react';
import { ArrowRightLeft, MinusCircle, Pencil, PlusCircle } from 'lucide-react';
import {
  buildPortfolioSlideDiff,
  type SlideDiffStatus,
  type SlideFieldDiff,
} from '../utils/portfolioDiff';
import { visiblePicture } from '../utils/portfolioImageScope';
import { portfolioProjection } from '../utils/portfolioProjection';
import './PortfolioProposalDiff.css';

interface Props {
  currentContent: Record<string, any>;
  proposedData: Record<string, any>;
  sourceTitleMap: Record<string, string>;
  attachmentNameMap: Record<string, string>;
}

function statusBadgeLabel(status: SlideDiffStatus): string {
  if (status === 'removed') return '빠짐';
  if (status === 'added') return '새로 추가';
  if (status === 'moved') return '순서 바뀜';
  if (status === 'moved_and_changed') return '순서 · 내용 바뀜';
  return '내용 바뀜';
}

function StatusIcon({ status }: { status: SlideDiffStatus }) {
  if (status === 'removed') return <MinusCircle size={13} aria-hidden="true" style={{ color: 'var(--bad)' }} />;
  if (status === 'added') return <PlusCircle size={13} aria-hidden="true" style={{ color: 'var(--ok)' }} />;
  if (status === 'moved' || status === 'moved_and_changed') {
    return <ArrowRightLeft size={13} aria-hidden="true" style={{ color: 'var(--accent)' }} />;
  }
  return <Pencil size={13} aria-hidden="true" style={{ color: 'var(--accent)' }} />;
}

const FieldDiffGrid: React.FC<{ field: SlideFieldDiff }> = ({ field }) => (
  <div className="port-diff-field-block">
    <div className="port-diff-field-name">{field.label}</div>
    <div className="prop-diff-grid">
      <div className="prop-diff-col">
        <span className="prop-diff-tag">지금</span>
        <div className={`prop-diff-val ${field.before ? '' : 'prop-diff-empty'}`}>
          {field.before || '없음'}
          {field.beforeImageUrl && (
            <img className="port-diff-thumb" src={field.beforeImageUrl} alt={field.before || '지금 그림'} />
          )}
        </div>
      </div>
      <div className="prop-diff-col">
        <span className="prop-diff-tag after">제안</span>
        <div className={`prop-diff-val after ${field.after ? '' : 'prop-diff-empty'}`}>
          {field.after || '없음'}
          {field.afterImageUrl && (
            <img className="port-diff-thumb" src={field.afterImageUrl} alt={field.after || '제안 그림'} />
          )}
        </div>
      </div>
    </div>
  </div>
);

export const PortfolioProposalDiff: React.FC<Props> = ({
  currentContent,
  proposedData,
  sourceTitleMap,
  attachmentNameMap,
}) => {
  const projection = useMemo(()=>portfolioProjection(currentContent, proposedData), [currentContent, proposedData]);
  const metaRows = useMemo(() => {
    if (projection.hasCover) return [];
    const out: { key: string; label: string; before: string; after: string }[] = [];
    if (proposedData.title !== undefined && String(proposedData.title) !== String(currentContent.title || '')) {
      out.push({
        key: 'ptitle',
        label: '포트폴리오 제목',
        before: String(currentContent.title || ''),
        after: String(proposedData.title || ''),
      });
    }
    if (proposedData.subtitle !== undefined && String(proposedData.subtitle) !== String(currentContent.subtitle || '')) {
      out.push({
        key: 'psub',
        label: '문서 부제 · 표지가 없어 제출할 때는 보이지 않아요',
        before: String(currentContent.subtitle || ''),
        after: String(proposedData.subtitle || ''),
      });
    }
    return out;
  }, [currentContent, proposedData, projection.hasCover]);

  const slideDiff = useMemo(() =>
    buildPortfolioSlideDiff(projection.before.map(s => visiblePicture(s, attachmentNameMap)),
      projection.next.map(s => visiblePicture(s, attachmentNameMap)), sourceTitleMap, attachmentNameMap),
    [projection, sourceTitleMap, attachmentNameMap]);

  if (metaRows.length === 0 && slideDiff.items.length === 0) {
    return (
      <div className="port-diff-empty-state" role="status">
        지금 포트폴리오와 바뀌는 내용이 없어요.
      </div>
    );
  }

  const { counts } = slideDiff;

  return (
    <div className="port-diff-wrap">
      {projection.hasCover && !projection.before.some(s => s.kind === 'cover') && (
        <p>받으면 첫 장에 표지가 추가돼요.</p>
      )}
      {slideDiff.items.length > 0 && (
        <div className="port-diff-summary" role="status" aria-label="슬라이드 바뀜 요약">
          <strong>슬라이드 바뀜 요약</strong>
          {counts.removed > 0 && (
            <span className="port-diff-chip is-removed">
              <MinusCircle size={12} aria-hidden="true" style={{ color: 'var(--bad)' }} /> 빠짐 {counts.removed}장
            </span>
          )}
          {counts.added > 0 && (
            <span className="port-diff-chip is-added">
              <PlusCircle size={12} aria-hidden="true" style={{ color: 'var(--ok)' }} /> 새로 추가 {counts.added}장
            </span>
          )}
          {counts.moved > 0 && (
            <span className="port-diff-chip is-moved">
              <ArrowRightLeft size={12} aria-hidden="true" style={{ color: 'var(--accent)' }} /> 순서 바뀜 {counts.moved}장
            </span>
          )}
          {counts.changed > 0 && (
            <span className="port-diff-chip is-changed">
              <Pencil size={12} aria-hidden="true" style={{ color: 'var(--accent)' }} /> 내용 바뀜 {counts.changed}장
            </span>
          )}
        </div>
      )}

      {metaRows.map((row) => (
        <div className="prop-diff-row" key={row.key}>
          <div className="prop-diff-label">{row.label}</div>
          <div className="prop-diff-grid">
            <div className="prop-diff-col">
              <span className="prop-diff-tag">지금 글</span>
              <div className={`prop-diff-val ${row.before ? '' : 'prop-diff-empty'}`}>{row.before || '비어 있음'}</div>
            </div>
            <div className="prop-diff-col">
              <span className="prop-diff-tag after">제안 글</span>
              <div className={`prop-diff-val after ${row.after ? '' : 'prop-diff-empty'}`}>{row.after || '비어 있음'}</div>
            </div>
          </div>
        </div>
      ))}

      {slideDiff.items.map((item) => (
        <div className={`port-diff-card is-${item.status}`} key={item.key}>
          <div className="port-diff-head">
            <div className="port-diff-head-left">
              <span className={`port-diff-chip is-${item.status === 'moved_and_changed' ? 'moved' : item.status}`}>
                <StatusIcon status={item.status} /> {statusBadgeLabel(item.status)}
              </span>
              <span className="port-diff-title">{item.headline}</span>
            </div>
            <span className="port-diff-order">{item.orderNote}</span>
          </div>

          {item.status === 'removed' && item.removedPreview && item.removedPreview.length > 0 && (
            <div className="prop-diff-col">
              <span className="prop-diff-tag">빠지는 슬라이드에 있던 내용</span>
              <div className="prop-diff-val">
                {item.removedPreview.map((f) => `${f.label}: ${f.before}`).join('\n')}
              </div>
            </div>
          )}

          {item.status === 'added' && item.addedPreview && item.addedPreview.length > 0 && (
            <div className="prop-diff-col">
              <span className="prop-diff-tag after">새로 들어가는 내용</span>
              <div className="prop-diff-val after">
                {item.addedPreview.map((f) => `${f.label}: ${f.after}`).join('\n')}
              </div>
            </div>
          )}

          {item.changedFields.map((field) => (
            <FieldDiffGrid key={`${item.key}:${field.key}`} field={field} />
          ))}
        </div>
      ))}
    </div>
  );
};
