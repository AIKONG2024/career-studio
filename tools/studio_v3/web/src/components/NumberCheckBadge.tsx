import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, ExternalLink, Info } from 'lucide-react';
import type { NumberCheckReport } from '../types_proposals';
import './NumberCheckBadge.css';
import './NumberCheckExtra.css';
import { IntelCheckBadge } from './IntelCheckBadge';

interface Props {
  report: NumberCheckReport | null | undefined;
  compact?: boolean;
  forDraft?: boolean;
  onOpenSource?: (sourceTitle: string, shownNumber?: string, sourceId?: string) => void;
  /** 무엇과 견줬는지가 다른 자리에서 '기록에 없는 숫자' 아래에 보일 말 */
  unrecordedHint?: string;
}

const SCOPE_HONESTY_NOTE =
  '숫자만 맞춰 봐요. 숫자가 아닌 사실(직함, 기간, 도구 이름, 상)은 직접 확인해 주세요. 받기나 저장은 막지 않아요.';

export const NumberCheckBadge: React.FC<Props> = ({ report, compact = false, forDraft = false, onOpenSource, unrecordedHint }) => {
  const [open, setOpen] = useState(false);

  if (report && report.basis === 'intel') return <IntelCheckBadge report={report} />;
  if (!report) return null;

  const fromCompany: string[] = Array.isArray((report as any).from_company)
    ? ((report as any).from_company as string[])
    : [];
  const hasFlag = report.total_flagged > 0;
  if (!hasFlag && fromCompany.length === 0) return null;

  const parts: string[] = [];
  if (report.needs_check_count > 0) parts.push(`확인 필요 숫자 ${report.needs_check_count}개`);
  if (report.unrecorded_count > 0) parts.push(`기록에 없는 숫자 ${report.unrecorded_count}개`);
  const summaryText = hasFlag
    ? parts.join(' · ')
    : `공고 · 기업 자료에 있는 숫자 ${fromCompany.length}개 (경고가 아니에요)`;

  return (
    <div className={`num-check-box${hasFlag ? '' : ' ok'}`} role="status" aria-live="polite">
      <div className="num-check-bar">
        <span className="num-check-summary">
          {hasFlag ? <AlertTriangle size={14} aria-hidden="true" /> : <Info size={14} aria-hidden="true" />}
          <span>{summaryText}</span>
        </span>
        <button
          type="button"
          className="num-check-toggle"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
          {open ? '접기' : '어떤 숫자인지 보기'}
        </button>
      </div>

      {open && (
        <div className="num-check-details">
          {report.needs_check.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">확인이 필요한 숫자 ({report.needs_check.length}개)</div>
              <ul className="num-check-list">
                {report.needs_check.map((item, idx) => (
                  <li key={`${item.shown}-${idx}`} className="num-check-item">
                    <span>
                      <strong>{item.shown}</strong>
                      {item.source_title ? ` — ${item.source_title}` : ''}
                      {item.meaning ? ` (${item.meaning})` : ''}
                    </span>
                    {onOpenSource && (item.source_title || item.source_id) && (
                      <button
                        type="button"
                        className="num-check-jump"
                        aria-label={`${item.source_title || '이 수치가 나온'} 경험에서 ${item.shown} 확인하기`}
                        onClick={() => onOpenSource(item.source_title, item.shown, item.source_id)}
                      >
                        <ExternalLink size={12} aria-hidden="true" /> 경험에서 확인
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              <div className="num-check-hint">
                {forDraft
                  ? '초안을 부탁할 때의 자료로 확인했어요. 나중에 숫자를 고쳤다면 최신 경험으로 다시 부탁하거나 본문에서 확인해 주세요.'
                  : compact
                  ? '경험 카드에서 ‘확인됨’으로 바꾸거나 글에서 빼면 사라져요.'
                  : '경험 카드에서 숫자를 ‘확인됨’으로 바꾸거나 글에서 빼면 표시가 사라져요.'}
              </div>
            </div>
          )}

          {report.unrecorded.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">기록에 없는 숫자 ({report.unrecorded.length}개)</div>
              <div className="num-check-chips">
                {report.unrecorded.map((num, idx) => (
                  <span key={`${num}-${idx}`} className="num-check-chip">
                    {num}
                  </span>
                ))}
              </div>
              {!compact && (
                <div className="num-check-hint">
                  {unrecordedHint || '고른 경험의 글과 숫자, 공고·기업 분석 어디에도 없는 값이에요. 실제 숫자가 맞는지 확인하거나 글에서 빼면 사라져요.'}
                </div>
              )}
            </div>
          )}

          {fromCompany.length > 0 && (
            <div className="num-check-group">
              <div className="num-check-group-title">공고 · 기업 자료에 있는 숫자 ({fromCompany.length}개 · 경고 아님)</div>
              <div className="num-check-chips">
                {fromCompany.map((num, idx) => (
                  <span key={`co-${num}-${idx}`} className="num-check-chip-neutral">
                    {num}
                  </span>
                ))}
              </div>
              <div className="num-check-hint">
                내 기록에는 없지만 이 지원할 곳의 공고 원문이나 받은 기업 분석에 있는 숫자예요.
              </div>
            </div>
          )}
        </div>
      )}

      <div className="num-check-scope-note">{SCOPE_HONESTY_NOTE}</div>
    </div>
  );
};
